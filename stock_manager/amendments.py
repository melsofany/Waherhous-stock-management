"""A change to an approved addition: requested on the document, applied on approval.

The operator's rule is one sheet of paper, one number. An addition that was
approved and then turns out to be wrong must therefore not produce a second
document number: the change is a set of lines attached to the *same* addition,
shown on its page, and a manager approves it. Nothing moves until that approval,
and approval moves only the **difference** between what the document says now and
what the change asks for — the stock is never moved twice for one paper.

Two consequences the code has to keep:

* the requested quantity is absolute (what the line should read), not a delta,
  so approval can check it against the shelf and against the paper;
* a correction document booked before this existed is folded into the addition
  when a change is approved. Otherwise the addition would say 4, the correction
  +2, and a change asking for 6 would add two more.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .audit import record
from .documents import (
    SITE_TYPES,
    DocumentError,
    _arabic_names,
    _item_for_line,
    _move_site_stock,
    _require_new_item_names,
    parse_lines,
    with_temp_codes,
)
from .models import (
    AdditionAmendment,
    AdditionAmendmentLine,
    AuditEvent,
    Item,
    StockDocument,
    StockDocumentLine,
)
from .units import UnitError, to_stock

PENDING = AdditionAmendment.PENDING


def pending(document) -> AdditionAmendment | None:
    """The change waiting for approval, if any. One at a time."""
    return document.amendments.filter(status=PENDING).first()


def effective_quantities(document) -> dict[str, int]:
    """What each article reads as now, corrections included.

    The addition's own line says what the paper said; an applied correction says
    what changed afterwards. The form shows the sum, or a manager editing a
    corrected addition would type against a number that is no longer true.
    """
    totals: dict[str, int] = {}
    for line in document.lines.all():
        totals[line.sku] = totals.get(line.sku, 0) + line.quantity
    for correction in document.corrections.all():
        sign = 1 if correction.doc_type == StockDocument.CORRECTION_IN else -1
        for line in correction.lines.all():
            totals[line.sku] = totals.get(line.sku, 0) + sign * line.quantity
    return totals


def _assert_changeable(document) -> None:
    if document.direction != StockDocument.IN:
        raise DocumentError("Only an addition can be changed here.")
    if document.doc_type in StockDocument.CORRECTION_TYPES:
        raise DocumentError("A correction is made from the addition it corrects.")
    if document.status != StockDocument.APPROVED or document.applied_at is None:
        raise DocumentError(
            "Only an approved addition takes a change; a pending one is edited."
        )
    if document.oracle_posted_at is not None:
        raise DocumentError(
            "This addition is already posted to Oracle and cannot be changed."
        )


def _whole(raw_quantity, sku: str) -> int:
    try:
        quantity = int(str(raw_quantity).strip())
    except (TypeError, ValueError):
        raise DocumentError(f"Enter a whole quantity for {sku}.")
    if quantity < 0:
        raise DocumentError(f"The quantity of {sku} cannot be negative.")
    return quantity


def request_change(document, *, user, changes, new_lines, reason: str):
    """Record what the manager asks for. Nothing moves here.

    ``changes`` maps each of the addition's line ids to the quantity it should
    read (0 removes the line); ``new_lines`` are articles the addition never had.
    A second request replaces the first, so a manager still editing does not
    leave two changes waiting for the same paper.
    """
    reason = str(reason or "").strip()[:500]
    if not reason:
        raise DocumentError("Write the reason for the change.")
    with transaction.atomic():
        current = StockDocument.objects.select_for_update().get(pk=document.pk)
        _assert_changeable(current)
        lines = {line.pk: line for line in current.lines.all()}
        # The requested quantity is compared with what the lines read now,
        # corrections included, because that is the figure the form showed.
        effective = effective_quantities(current)

        rows = []
        for raw_id, raw_quantity in (changes or {}).items():
            try:
                line = lines[int(raw_id)]
            except (KeyError, TypeError, ValueError):
                raise DocumentError("That line is not in this addition.")
            quantity = _whole(raw_quantity, line.sku)
            if quantity == effective.get(line.sku, line.quantity):
                continue
            rows.append(
                {
                    "line": line,
                    "sku": line.sku,
                    "quantity": quantity,
                    "description": line.description,
                    "arabic_name": line.arabic_name,
                    "unit": line.unit,
                }
            )

        typed = [
            row
            for row in with_temp_codes(new_lines or [])
            if isinstance(row, dict) and str(row.get("sku") or "").strip()
        ]
        added = parse_lines(typed) if typed else []
        named = {line.sku for line in lines.values()} | {row["sku"] for row in rows}
        repeated = sorted({sku for sku, _qty, _desc, _unit in added} & named)
        if repeated:
            raise DocumentError(
                "%(codes)s is already a line of this addition: change its quantity instead of adding it again."
                % {"codes": "، ".join(repeated)}
            )
        # After with_temp_codes: a named line without a code is now keyed by the
        # temporary code it will be booked under.
        arabic = _arabic_names(typed)
        for sku, quantity, description, unit in added:
            if _item_for_line(sku) is None:
                _require_new_item_names(sku, description, arabic.get(sku, ""))
            rows.append(
                {
                    "line": None,
                    "sku": sku,
                    "quantity": quantity,
                    "description": description,
                    "arabic_name": arabic.get(sku, ""),
                    "unit": unit,
                }
            )
        if not rows:
            raise DocumentError("Nothing changed: enter a different quantity or a new line.")

        current.amendments.filter(status=PENDING).delete()
        amendment = AdditionAmendment.objects.create(
            document=current, reason=reason, requested_by=user
        )
        for row in rows:
            AdditionAmendmentLine.objects.create(amendment=amendment, **row)
    record(
        user=user,
        action=AuditEvent.AMENDMENT_REQUESTED,
        entity="stock_document",
        entity_id=current.pk,
        description=f"{current.number}: {_describe_change(amendment)} — {reason}",
    )
    return amendment


def _describe_change(amendment) -> str:
    parts = []
    for row in amendment.lines.select_related("line"):
        if row.line_id is None:
            parts.append(f"+{row.sku} ×{row.quantity}")
        else:
            parts.append(f"{row.sku} {row.line.quantity}→{row.quantity}")
    return "، ".join(parts)


def approve_change(amendment, *, user, note: str = "") -> AdditionAmendment:
    """Apply the change: the difference moves, and the document says the new figures."""
    with transaction.atomic():
        locked = AdditionAmendment.objects.select_for_update().get(pk=amendment.pk)
        if locked.status != PENDING:
            raise DocumentError("This change was already decided.")
        document = StockDocument.objects.select_for_update().get(pk=locked.document_id)
        _assert_changeable(document)
        described = _describe_change(locked)
        # A correction booked earlier is part of what the stock holds; folding it
        # in is what keeps the addition's lines equal to the movements behind them.
        _fold_corrections(document, user=user)
        for row in locked.lines.all():
            if row.line_id is None:
                _add_line(document, row)
                continue
            line = (
                StockDocumentLine.objects.select_related("item")
                .filter(pk=row.line_id)
                .first()
            )
            if line is None:
                # The fold removed the line (its correction took it to zero).
                if row.quantity:
                    _add_line(document, row)
                continue
            _set_quantity(document, line, row.quantity)
        locked.status = AdditionAmendment.APPROVED
        locked.decided_by = user
        locked.decided_at = timezone.now()
        locked.decision_note = (note or "").strip()[:200]
        locked.save(
            update_fields=["status", "decided_by", "decided_at", "decision_note"]
        )
    record(
        user=user,
        action=AuditEvent.AMENDMENT_APPROVED,
        entity="stock_document",
        entity_id=document.pk,
        description=f"{document.number}: {described}",
    )
    return locked


def reject_change(amendment, *, user, note: str = "") -> AdditionAmendment:
    """Refuse the change: nothing moved, and the addition keeps what it had."""
    with transaction.atomic():
        locked = AdditionAmendment.objects.select_for_update().get(pk=amendment.pk)
        if locked.status != PENDING:
            raise DocumentError("This change was already decided.")
        described = _describe_change(locked)
        locked.status = AdditionAmendment.REJECTED
        locked.decided_by = user
        locked.decided_at = timezone.now()
        locked.decision_note = (note or "").strip()[:200]
        locked.save(
            update_fields=["status", "decided_by", "decided_at", "decision_note"]
        )
    record(
        user=user,
        action=AuditEvent.AMENDMENT_REJECTED,
        entity="stock_document",
        entity_id=locked.document_id,
        description=f"{locked.document.number}: {described}",
    )
    return locked


def _set_quantity(document, line: StockDocumentLine, wanted: int) -> None:
    """Move the stock by the difference between the paper and the requested figure."""
    item = _item_for(line)
    delta = wanted - line.quantity
    if delta > 0:
        _move_in(document, line, item, delta)
    elif delta < 0:
        _move_out(document, line, item, -delta)
    if wanted == 0:
        line.delete()
        return
    line.quantity = wanted
    line.save(update_fields=["quantity"])


def _item_for(line):
    """The line's item, created from the line when the addition never made one."""
    if line.item_id:
        return line.item
    item = _item_for_line(line.sku)
    if item is None:
        item, _created = Item.objects.get_or_create(
            pk=line.sku,
            defaults={
                "description": line.description or line.sku,
                "arabic_name": line.arabic_name,
                "retail_price": 0,
                "quantity": 0,
            },
        )
        if line.unit and not item.unit:
            Item.objects.filter(pk=item.pk).update(unit=line.unit)
            item.refresh_from_db(fields=["unit"])
    line.item = item
    line.save(update_fields=["item"])
    return item


def _add_line(document, row) -> None:
    """A line the addition never had: created and booked in one step."""
    item = _item_for_line(row.sku)
    known = item is not None
    if item is None:
        item, _created = Item.objects.get_or_create(
            pk=row.sku,
            defaults={
                "description": row.description or row.sku,
                "arabic_name": row.arabic_name,
                "retail_price": 0,
                "quantity": 0,
            },
        )
        if row.unit and not item.unit:
            Item.objects.filter(pk=item.pk).update(unit=row.unit)
            item.refresh_from_db(fields=["unit"])
    line = StockDocumentLine.objects.create(
        document=document,
        item=item,
        sku=row.sku,
        description=row.description or item.description,
        quantity=row.quantity,
        unit=row.unit or item.unit,
        arabic_name="" if known else row.arabic_name,
    )
    _move_in(document, line, item, row.quantity)


def _base(item, quantity: int, unit: str) -> int:
    """The quantity in the item's stock unit, or a refusal the operator can act on."""
    try:
        return to_stock(item, quantity, unit)
    except UnitError as exc:
        raise DocumentError(str(exc)) from exc


def _move_in(document, line, item, quantity: int) -> None:
    base = _base(item, quantity, line.unit)
    Item.objects.filter(pk=item.pk).update(quantity=F("quantity") + base)
    if document.doc_type in SITE_TYPES and document.site_id:
        _move_site_stock(document, line, True, base)


def _move_out(document, line, item, quantity: int) -> None:
    if item is None:
        raise DocumentError(f"Item {line.sku} is not in the warehouse.")
    base = _base(item, quantity, line.unit)
    updated = Item.objects.filter(pk=item.pk, quantity__gte=base).update(
        quantity=F("quantity") - base
    )
    if not updated:
        item.refresh_from_db()
        raise DocumentError(
            f"Not enough stock for {line.sku}: {item.quantity} available, {base} requested."
        )
    if document.doc_type in SITE_TYPES and document.site_id:
        _move_site_stock(document, line, False, base)


def _fold_corrections(document, *, user) -> None:
    """Apply an earlier correction to the addition itself, then drop it.

    A correction document was the old way of changing an addition. Its movement
    is already in the stock, so it is folded into the addition's lines — the
    lines and the movements behind them must keep saying the same thing — and the
    correction document is removed. The audit log keeps what it said.
    """
    for correction in list(document.corrections.all()):
        sign = 1 if correction.doc_type == StockDocument.CORRECTION_IN else -1
        for line in correction.lines.all():
            parent = document.lines.filter(sku=line.sku).first()
            if parent is None:
                if sign < 0:
                    continue
                StockDocumentLine.objects.create(
                    document=document,
                    item=line.item,
                    sku=line.sku,
                    description=line.description,
                    quantity=line.quantity,
                    unit=line.unit,
                    arabic_name=line.arabic_name,
                )
                continue
            wanted = parent.quantity + sign * line.quantity
            if wanted <= 0:
                parent.delete()
            else:
                parent.quantity = wanted
                parent.save(update_fields=["quantity"])
        record(
            user=user,
            action=AuditEvent.DOCUMENT_EDITED,
            entity="stock_document",
            entity_id=document.pk,
            description=f"{document.number}: folded {correction.number} into the addition",
        )
        correction.delete()
