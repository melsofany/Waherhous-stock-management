"""Stock documents: the one place a stock movement is created and applied.

Every addition (PO receipt, transfer in from another project, return from a
site) and every issue (issue to a site, transfer out to another project,
return/rejection to a supplier) is a :class:`StockDocument`. The document is
the audit record; the movement happens exactly once, in :func:`_apply`, and
only for an APPROVED document.

Two rules this module exists to enforce:

* **A mobile submission moves nothing.** Documents created from the Android
  app are ``pending`` until a warehouse manager approves them on the web.
* **A paper is booked once.** ``external_ref`` is the number printed on the
  paper that moved the stock (for a site issue, the request-book number); a
  repeated mobile retry or an import of the same paper is refused instead of
  deducting the quantity a second time.
"""

from __future__ import annotations

import re
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from .audit import record
from .models import AuditEvent, Item, ItemGroup, ShopItem, StockDocument, StockDocumentLine
from .units import UnitError, to_stock

IN = StockDocument.IN
OUT = StockDocument.OUT

TYPE_DIRECTION = {
    StockDocument.PO_RECEIPT: IN,
    StockDocument.PROJECT_TRANSFER_IN: IN,
    StockDocument.SITE_RETURN: IN,
    StockDocument.CORRECTION_IN: IN,
    StockDocument.CORRECTION_OUT: OUT,
    StockDocument.SITE_ISSUE: OUT,
    StockDocument.PROJECT_TRANSFER_OUT: OUT,
    StockDocument.SUPPLIER_RETURN: OUT,
    StockDocument.CUSTODY_OUT: OUT,
    StockDocument.CUSTODY_IN: IN,
}

# Types that move stock to or from a site's own stock as well as the warehouse.
SITE_TYPES = (StockDocument.SITE_ISSUE, StockDocument.SITE_RETURN)
# Types where a counterparty name is required (supplier, or the other project).
COUNTERPARTY_REQUIRED = (
    StockDocument.PO_RECEIPT,
    StockDocument.PROJECT_TRANSFER_IN,
    StockDocument.PROJECT_TRANSFER_OUT,
    StockDocument.SUPPLIER_RETURN,
)

MAX_NUMBER_ATTEMPTS = 5

#: A photographed voucher: big enough for a readable A4 sheet, small enough
#: that a phone on a bad line is not stuck for minutes. The app compresses
#: before sending; this is the server's own ceiling, so a hand-rolled client
#: cannot fill the database with camera originals.
MAX_PHOTO_BYTES = 6 * 1024 * 1024
PHOTO_TYPES = ("image/jpeg", "image/jpg", "image/png", "image/webp", "image/heic")


# Offered as suggestions in the unit box. Free text is allowed: the catalogue
# mixes Arabic and English articles and a unit is data, not an enum.
COMMON_UNITS = [
    "قطعة", "متر", "كجم", "لفة", "كرتونة", "لتر", "عبوة", "طن", "متر مربع",
    "PCS", "MTR", "KG", "ROLL", "BOX", "LTR", "SET",
]


class DocumentError(ValueError):
    """A refusal the operator can act on (never an internal error)."""


def direction_of(doc_type: str) -> str:
    try:
        return TYPE_DIRECTION[doc_type]
    except KeyError:
        raise DocumentError(f"Unknown document type: {doc_type}")


def _arabic_names(raw_lines) -> dict[str, str]:
    """The Arabic name typed on each line, keyed by the SKU as typed."""
    names = {}
    for raw in raw_lines or []:
        if isinstance(raw, dict):
            sku = str(raw.get("sku") or "").strip()
            name = str(raw.get("arabic_name") or "").strip()[:250]
            if sku and name and sku not in names:
                names[sku] = name
    return names


def _require_new_item_names(sku: str, english: str, arabic: str) -> None:
    """A new item needs its English and Arabic names, both, when it is added."""
    if not (english or "").strip() or not (arabic or "").strip():
        raise DocumentError(
            _("Enter the English and the Arabic name of the new item %(sku)s.") % {"sku": sku}
        )


TEMP_CODE_PREFIX = "TMP-"


def next_temp_number() -> int:
    """One past the highest temporary code in use.

    Goods arrive before Oracle issues its item code, and refusing the line left
    the goods on the shelf and off the books. The code is allocated here, never
    typed; the manager replaces it with the Oracle code on the items page, and
    that rename moves every reference (``views.items._rename_oracle_code``).
    """
    # The catalogue AND the documents: a pending addition already carries its
    # temporary code, and a number is never reused — not even after the article
    # was renamed — so an old paper can never point at a new article.
    codes = list(
        Item.objects.filter(sku__startswith=TEMP_CODE_PREFIX).values_list("sku", flat=True)
    ) + list(
        StockDocumentLine.objects.filter(sku__startswith=TEMP_CODE_PREFIX).values_list(
            "sku", flat=True
        )
    )
    last = 0
    for code in codes:
        digits = code[len(TEMP_CODE_PREFIX):]
        if digits.isdigit():
            last = max(last, int(digits))
    return last + 1


def with_temp_codes(raw_lines) -> list:
    """Give every named line that has no code yet the temporary one it is booked under.

    A row with neither a code nor a name is a blank row of the form and is left
    alone; a row with a quantity and nothing to identify it is refused, because
    dropping it silently is a document that lies about what it moved.
    """
    rows = []
    number = None
    for raw in raw_lines or []:
        if not isinstance(raw, dict):
            rows.append(raw)
            continue
        row = dict(raw)
        if not str(row.get("sku") or "").strip():
            name = str(row.get("description") or "").strip()
            if name:
                # Two named lines in one document are two articles: the number
                # is counted here, because neither is in the catalogue yet.
                number = next_temp_number() if number is None else number + 1
                row["sku"] = f"{TEMP_CODE_PREFIX}{number:05d}"
            elif str(row.get("quantity") or "").strip():
                raise DocumentError(
                    "Enter the item code, or its name to give it a temporary one."
                )
        rows.append(row)
    return rows


def parse_lines(raw_lines) -> list[tuple[str, int, str, str]]:
    """Normalise submitted lines into ``[(sku, quantity, description)]``.

    A repeated SKU is summed, so a double-submitted line cannot be booked
    twice, and a line without a quantity is refused rather than dropped: a
    silently dropped line is a document that lies about what it moved.
    """
    merged: dict[str, tuple[int, str, str]] = {}
    for raw in raw_lines or []:
        if not isinstance(raw, dict):
            raise DocumentError("Each line must be an item and a quantity.")
        sku = str(raw.get("sku") or "").strip()
        if not sku:
            if str(raw.get("description") or "").strip():
                raise DocumentError(
                    "Enter the item code: only an addition can take an article that has no code yet."
                )
            continue
        # A typed internal code is resolved to the Oracle code it stands for,
        # so the document keeps naming an Oracle code (and its own balance).
        if sku.isdigit() and not Item.objects.filter(sku=sku).exists():
            member = resolve_internal_code(sku)
            if member is not None:
                sku = member.sku
        try:
            quantity = int(str(raw.get("quantity")))
        except (TypeError, ValueError):
            raise DocumentError("The quantity must be a whole number.")
        if quantity <= 0:
            raise DocumentError("The quantity must be greater than zero.")
        description = str(raw.get("description") or "").strip()
        unit = str(raw.get("unit") or "").strip()[:20]
        if sku in merged:
            merged[sku] = (
                merged[sku][0] + quantity,
                merged[sku][1] or description,
                merged[sku][2] or unit,
            )
        else:
            merged[sku] = (quantity, description, unit)
    if not merged:
        raise DocumentError("Add at least one item.")
    return [(sku, qty, desc, unit) for sku, (qty, desc, unit) in merged.items()]


def resolve_internal_code(code: str) -> Item | None:
    """The member item an internal code stands for, or None.

    An internal code can cover several Oracle codes, so a document cannot store
    it: the line still has to name the Oracle code whose balance moves. When
    the operator types our code, the member holding the most stock answers;
    the lowest code breaks a tie, so the choice is stable.
    """
    raw = (code or "").strip()
    if not raw:
        return None
    group = ItemGroup.objects.filter(code__iexact=raw).first()
    if group is None:
        return None
    return (
        group.items.filter(is_active=True).order_by("-quantity", "sku").first()
        or group.items.order_by("sku").first()
    )


def find_item_by_code(code: str) -> Item | None:
    """The item a scanned label points at.

    A label carries the SKU (``barcodes.py``), but a scanner may add spaces or
    change the case, and an operator may type the code by hand. The exact key
    is tried first; failing that, spaces/dashes/underscores are ignored on both
    sides — ``CBL 3X25`` and ``CBL-3X25`` are the same article — with the scan
    bounded by a prefix so a lookup never walks the whole catalogue.
    """
    raw = (code or "").strip()
    if not raw:
        return None
    item = Item.objects.filter(pk=raw).first()
    if item is not None:
        return item
    item = Item.objects.filter(sku__iexact=raw).first()
    if item is not None:
        return item

    # Our own code names a group, not one Oracle code. The operator typed it
    # into the scan box, so answer with a member that can be issued.
    member = resolve_internal_code(raw)
    if member is not None:
        return member

    def loose(value):
        return re.sub(r"[\s\-_]", "", value or "").upper()

    wanted = loose(raw)
    head = loose(raw.split()[0].split("-")[0])[:6]
    if not wanted or not head.isalnum():
        return None
    for candidate in Item.objects.filter(sku__istartswith=head)[:500]:
        if loose(candidate.sku) == wanted:
            return candidate
    return None


def check_photo(data, content_type: str = "", name: str = ""):
    """Refuse a voucher photo that cannot be read later, and say why."""
    if not data:
        raise DocumentError("صوّر المستند أولًا: لا يمكن اعتماد مستند بلا صورته.")
    if len(data) > MAX_PHOTO_BYTES:
        raise DocumentError(
            "صورة المستند أكبر من المسموح (٦ ميجابايت). صوّرها بدقة أقل."
        )
    kind = (content_type or "").split(";")[0].strip().lower()
    if kind and kind not in PHOTO_TYPES:
        raise DocumentError("صيغة صورة المستند غير مدعومة (JPG أو PNG).")
    return data


def _next_number(doc_type: str) -> str:
    if doc_type == StockDocument.CUSTODY_OUT:
        prefix = "CUS"
    elif doc_type == StockDocument.CUSTODY_IN:
        prefix = "CUR"
    else:
        prefix = "RCV" if direction_of(doc_type) == IN else "ISS"
    year = timezone.localdate().year
    stem = f"{prefix}-{year}-"
    last = (
        StockDocument.objects.filter(number__startswith=stem)
        .order_by("-number")
        .values_list("number", flat=True)
        .first()
    )
    sequence = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{stem}{sequence:04d}"


def _existing_by_reference(external_ref: str):
    return StockDocument.objects.filter(external_ref=external_ref).first()


def create_document(
    *,
    doc_type: str,
    lines,
    site=None,
    counterparty: str = "",
    reference: str = "",
    external_ref: str | None = None,
    notes: str = "",
    created_by=None,
    source: str = StockDocument.WEB,
    pending: bool | None = None,
    document_date=None,
    location: str = "",
    engineer_name: str = "",
    representative: str = "",
    photo=None,
    photo_type: str = "",
    photo_name: str = "",
) -> StockDocument:
    """Create a document and, when it is a web entry, apply it immediately.

    ``pending`` defaults to False for the web (a manager is entering it) and
    True for the mobile app, so a phone submission can never move stock.
    """
    if doc_type not in TYPE_DIRECTION:
        raise DocumentError("Unknown document type.")
    direction = direction_of(doc_type)
    counterparty = (counterparty or "").strip()
    reference = (reference or "").strip()
    external_ref = (external_ref or "").strip() or None
    location = (location or "").strip()[:200]
    engineer_name = (engineer_name or "").strip()[:120]
    representative = (representative or "").strip()[:120]

    # A site account OR a written location: the voucher names the place, and
    # requiring a registered account would refuse a real permit typed by hand.
    if doc_type in SITE_TYPES and site is None and not location:
        raise DocumentError("Choose the site for this document.")
    if doc_type in COUNTERPARTY_REQUIRED and not counterparty:
        raise DocumentError("Enter the supplier or project name.")

    if direction == IN:
        lines = with_temp_codes(lines)
    parsed = parse_lines(lines)
    arabic_names = _arabic_names(lines)
    if doc_type == StockDocument.SITE_ISSUE:
        custody = []
        for sku, _quantity, _description, _unit in parsed:
            item = _item_for_line(sku)
            if item is not None and item.is_custody:
                custody.append(sku)
        if custody:
            raise DocumentError(
                _(
                    "%(codes)s is a long-life item: hand it over as custody (عهدة) on the custody page, not as an issue."
                )
                % {"codes": "، ".join(custody)}
            )
    if direction == IN:
        for sku, _quantity, description, _unit in parsed:
            if _item_for_line(sku) is None:
                _require_new_item_names(sku, description, arabic_names.get(sku, ""))
    if pending is None:
        pending = source != StockDocument.WEB

    # An issue is checked against the shelf NOW, so the operator reads the
    # shortage while holding the phone instead of after a manager approves it.
    # ``_apply`` re-checks inside the conditional UPDATE — this is the message,
    # that is the guarantee.
    if direction == OUT:
        for sku, quantity, _description, _unit in parsed:
            item = _item_for_line(sku)
            available = item.quantity if item is not None else 0
            if item is None or quantity > available:
                unit = (item.unit if item is not None else "") or ""
                raise DocumentError(
                    f"لا يمكن صرف {quantity} {unit} من {sku} — "
                    f"المتاح في المخزن {available} {unit}".rstrip()
                )

    if external_ref:
        existing = _existing_by_reference(external_ref)
        if existing:
            raise DocumentError(
                f"Voucher {external_ref} is already booked as {existing.number}; "
                "the quantity was not counted twice."
            )

    with transaction.atomic():
        document = _insert_document(
            doc_type=doc_type,
            direction=direction,
            site=site,
            counterparty=counterparty,
            reference=reference,
            external_ref=external_ref,
            notes=notes,
            created_by=created_by,
            source=source,
            pending=pending,
        )
        if photo:
            document.photo = photo
            document.photo_type = (photo_type or "image/jpeg")[:60]
            document.photo_name = (photo_name or "voucher.jpg")[:120]
            document.photo_uploaded_at = timezone.now()
        document.document_date = document_date
        document.location = location
        document.engineer_name = engineer_name
        document.representative = representative
        document.save(
            update_fields=[
                "photo",
                "photo_type",
                "photo_name",
                "photo_uploaded_at",
                "document_date",
                "location",
                "engineer_name",
                "representative",
            ]
        )
        _write_lines(document, parsed, arabic_names)
        if not pending:
            _apply(document, approved_by=created_by)
    document.refresh_from_db()
    # Recorded after the transaction: a failed audit write must not roll back a
    # document that was saved correctly.
    record(
        user=created_by,
        action=AuditEvent.DOCUMENT_CREATED,
        entity="stock_document",
        entity_id=document.pk,
        description=_describe(document),
    )
    return document


def _write_lines(document, parsed, arabic_names) -> None:
    """Store the parsed lines of a document; the unit and names are snapshots."""
    for sku, quantity, description, unit in parsed:
        item = _item_for_line(sku)
        StockDocumentLine.objects.create(
            document=document,
            item=item,
            sku=sku,
            description=description or (item.description if item else sku),
            quantity=quantity,
            # The line states its own unit; an unstated one comes from the
            # catalogue at the moment of booking (a snapshot, not a join).
            unit=unit or (item.unit if item else ""),
            arabic_name=arabic_names.get(sku, "") if item is None else "",
        )


# The details of an addition that can change after it is entered. The lines
# are not among them: an approved addition has already moved the stock.
EDITABLE_ADDITION_FIELDS = (
    "counterparty",
    "reference",
    "external_ref",
    "notes",
    "location",
    "engineer_name",
    "representative",
    "document_date",
)


def edit_addition(document, *, user, header: dict, lines=None) -> StockDocument:
    """Change an addition, and record the change.

    A pending addition can change everything, including its type and its
    lines, and it is checked as if it were entered again. An approved one can
    change only its details: its quantities are already in the stock, so a
    wrong quantity is corrected by a new document, never by editing this one.
    """
    with transaction.atomic():
        current = StockDocument.objects.select_for_update().get(pk=document.pk)
        if current.direction != IN:
            raise DocumentError("Only an addition can be changed here.")
        if current.status == StockDocument.REJECTED:
            raise DocumentError("A rejected addition cannot be changed.")
        if current.oracle_posted_at is not None:
            raise DocumentError(
                "This addition is already posted to Oracle and cannot be changed."
            )

        changed = []
        if current.status == StockDocument.PENDING:
            doc_type = header.get("doc_type") or current.doc_type
            if doc_type in StockDocument.CORRECTION_TYPES:
                raise DocumentError("A correction is made from the addition it corrects.")
            if doc_type not in StockDocument.IN_TYPES:
                raise DocumentError("Choose the type of addition.")
            if doc_type != current.doc_type:
                changed.append("type")
            current.doc_type = doc_type
            counterparty = str(header.get("counterparty", current.counterparty) or "").strip()
            location = str(header.get("location", current.location) or "").strip()[:200]
            _check_header(doc_type, current.site, counterparty, location)
            if lines is not None:
                lines = with_temp_codes(lines)
                parsed = parse_lines(lines)
                arabic_names = _arabic_names(lines)
                for sku, _quantity, description, _unit in parsed:
                    if _item_for_line(sku) is None:
                        _require_new_item_names(sku, description, arabic_names.get(sku, ""))
                current.lines.all().delete()
                _write_lines(current, parsed, arabic_names)
                changed.append("lines")
        elif lines is not None:
            raise DocumentError(
                "An approved addition cannot change its lines; its stock has already moved."
            )

        for field in EDITABLE_ADDITION_FIELDS:
            if field not in header:
                continue
            value = header[field]
            if isinstance(value, str):
                value = value.strip()
                if field == "location":
                    value = value[:200]
                elif field in ("engineer_name", "representative"):
                    value = value[:120]
            if field == "external_ref":
                # The paper number is unique across documents: an empty one is
                # stored as NULL, and a taken one names the document holding it.
                value = (value or "")[:80] or None
                if value and value != current.external_ref:
                    other = _existing_by_reference(value)
                    if other is not None and other.pk != current.pk:
                        raise DocumentError(
                            _("Document number %(ref)s is already on %(number)s.")
                            % {"ref": value, "number": other.number}
                        )
            if getattr(current, field) != value:
                setattr(current, field, value)
                changed.append(field)
        if changed:
            current.save()
            record(
                user=user,
                action=AuditEvent.DOCUMENT_EDITED,
                entity="stock_document",
                entity_id=current.pk,
                description=f"{current.number}: " + ", ".join(changed),
            )
    current.refresh_from_db()
    return current


def correct_addition(
    original, *, user, changes, reason: str, new_lines=None
) -> list[StockDocument]:
    """Correct an approved addition, its lines included.

    ``changes`` maps each line of the addition to its right quantity — 0 means
    the line should not be there — and ``new_lines`` are items the addition was
    missing. The difference is booked as a new document: more received
    (correction in) or less received (correction out), each pointing at the
    addition it corrects. The addition itself is never changed: its lines are
    what the item's record is read from, so rewriting them would make the record
    disagree with the stock it moved.
    """
    reason = str(reason or "").strip()[:500]
    if not reason:
        raise DocumentError("Write the reason for the correction.")
    with transaction.atomic():
        current = StockDocument.objects.select_for_update().get(pk=original.pk)
        if current.direction != IN or current.doc_type in StockDocument.CORRECTION_TYPES:
            raise DocumentError("Only an addition can be corrected.")
        if current.status != StockDocument.APPROVED:
            raise DocumentError("Only an approved addition is corrected; a pending one is edited.")
        if current.oracle_posted_at is not None:
            raise DocumentError(
                "This addition is already posted to Oracle and cannot be corrected."
            )

        lines = {line.pk: line for line in current.lines.all()}
        more, less = [], []
        kept = set()
        for raw_id, raw_quantity in changes.items():
            try:
                line = lines[int(raw_id)]
            except (KeyError, TypeError, ValueError):
                raise DocumentError("That line is not in this addition.")
            try:
                right = int(str(raw_quantity).strip())
            except (TypeError, ValueError):
                raise DocumentError(f"Enter a whole quantity for {line.sku}.")
            if right < 0:
                raise DocumentError(f"The quantity of {line.sku} cannot be negative.")
            difference = right - line.quantity
            if right > 0:
                kept.add(line.sku)
            if difference == 0:
                continue
            spec = {
                "sku": line.sku,
                "quantity": abs(difference),
                "description": line.description,
                "unit": line.unit,
            }
            (more if difference > 0 else less).append(spec)

        new_lines = with_temp_codes(new_lines)
        typed = [
            row
            for row in new_lines
            if isinstance(row, dict) and str(row.get("sku") or "").strip()
        ]
        added = parse_lines(typed) if typed else []
        repeated = sorted({sku for sku, _qty, _desc, _unit in added} & kept)
        if repeated:
            raise DocumentError(
                _(
                    "%(codes)s is already a line of this addition: change its quantity instead of adding it again."
                )
                % {"codes": "، ".join(repeated)}
            )
        arabic_names = _arabic_names(new_lines)
        for sku, quantity, description, unit in added:
            more.append(
                {
                    "sku": sku,
                    "quantity": quantity,
                    "description": description,
                    "unit": unit,
                    "arabic_name": arabic_names.get(sku, ""),
                }
            )
        if not more and not less:
            raise DocumentError("Nothing changed: enter a different quantity or a new line.")

        made = []
        for doc_type, specs in ((StockDocument.CORRECTION_IN, more), (StockDocument.CORRECTION_OUT, less)):
            if not specs:
                continue
            document = create_document(
                doc_type=doc_type,
                lines=specs,
                counterparty=current.counterparty,
                reference=current.number,
                notes=reason,
                created_by=user,
            )
            StockDocument.objects.filter(pk=document.pk).update(corrects=current)
            document.refresh_from_db()
            made.append(document)
    return made


def _check_header(doc_type, site, counterparty, location) -> None:
    """The same checks the document was entered with."""
    if doc_type in SITE_TYPES and site is None and not location:
        raise DocumentError("Choose the site for this document.")
    if doc_type in COUNTERPARTY_REQUIRED and not counterparty:
        raise DocumentError("Enter the supplier or project name.")


def _describe(document) -> str:
    """A one-line, language-neutral summary for the audit trail."""
    lines = list(document.lines.all())
    shown = "، ".join(
        f"{line.sku} ×{line.quantity}{(' ' + line.unit) if line.unit else ''}"
        for line in lines[:3]
    )
    more = f" (+{len(lines) - 3})" if len(lines) > 3 else ""
    parts = [document.number, document.get_doc_type_display()]
    if document.counterparty:
        parts.append(document.counterparty)
    if document.site_id:
        parts.append(document.site.get_username())
    return " · ".join(str(part) for part in parts) + (f" — {shown}{more}" if shown else "")


def _insert_document(**kwargs) -> StockDocument:
    """Insert with a unique document number, retrying on a numbering race."""
    pending = kwargs.pop("pending")
    status = StockDocument.PENDING if pending else StockDocument.APPROVED
    for attempt in range(MAX_NUMBER_ATTEMPTS):
        try:
            with transaction.atomic():
                return StockDocument.objects.create(
                    number=_next_number(kwargs["doc_type"]),
                    status=status,
                    **kwargs,
                )
        except IntegrityError:
            if attempt == MAX_NUMBER_ATTEMPTS - 1:
                raise
    raise DocumentError("Could not allocate a document number.")


def _item_for_line(sku: str) -> Item | None:
    """The existing item, or None: an unknown SKU is only created by _apply."""
    return Item.objects.filter(pk=sku).first()


def approve_document(document: StockDocument, user=None, note: str = "") -> StockDocument:
    """Approve a pending document and move the stock, exactly once."""
    with transaction.atomic():
        locked = StockDocument.objects.select_for_update().get(pk=document.pk)
        if locked.status == StockDocument.APPROVED:
            raise DocumentError("This document is already approved.")
        if locked.status == StockDocument.REJECTED:
            raise DocumentError("A rejected document cannot be approved.")
        _apply(locked, approved_by=user, note=note)
        locked.refresh_from_db()
    record(
        user=user,
        action=AuditEvent.DOCUMENT_APPROVED,
        entity="stock_document",
        entity_id=locked.pk,
        description=_describe(locked),
    )
    return locked


def reject_document(document: StockDocument, user=None, note: str = "") -> StockDocument:
    """Reject a pending document: nothing moves, and it never will."""
    with transaction.atomic():
        locked = StockDocument.objects.select_for_update().get(pk=document.pk)
        if locked.status != StockDocument.PENDING:
            raise DocumentError("Only a pending document can be rejected.")
        locked.status = StockDocument.REJECTED
        locked.decided_by = user
        locked.decided_at = timezone.now()
        locked.decision_note = (note or "").strip()
        locked.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    record(
        user=user,
        action=AuditEvent.DOCUMENT_REJECTED,
        entity="stock_document",
        entity_id=locked.pk,
        description=_describe(locked)
        + (f" — {locked.decision_note}" if locked.decision_note else ""),
    )
    return locked


def _apply(document: StockDocument, approved_by=None, note: str = "") -> None:
    """Move the stock for an approved document.

    Called inside a transaction. The warehouse decrement is a conditional
    UPDATE (``quantity >= qty``), so two approvals can never oversell.
    """
    if document.applied_at is not None:
        raise DocumentError("This document has already been applied.")

    incoming = document.direction == IN
    for line in document.lines.select_related("item"):
        item = line.item
        if incoming:
            item, _ = Item.objects.get_or_create(
                pk=line.sku,
                defaults={
                    "description": line.description or line.sku,
                    "arabic_name": line.arabic_name,
                    "retail_price": Decimal("0.00"),
                    "quantity": 0,
                },
            )
            if not line.item_id:
                line.item = item
                line.save(update_fields=["item"])
            if line.unit and not item.unit:
                # An addition is where a new article's unit is first learned.
                Item.objects.filter(pk=item.pk).update(unit=line.unit)
                item.refresh_from_db(fields=["unit"])
            base = _stock_quantity(item, line)
            Item.objects.filter(pk=item.pk).update(quantity=F("quantity") + base)
        else:
            if item is None:
                raise DocumentError(f"Item {line.sku} is not in the warehouse.")
            base = _stock_quantity(item, line)
            updated = Item.objects.filter(
                pk=item.pk, quantity__gte=base
            ).update(quantity=F("quantity") - base)
            if not updated:
                item.refresh_from_db()
                raise DocumentError(
                    f"Not enough stock for {line.sku}: "
                    f"{item.quantity} available, {base} requested."
                )

        if document.doc_type in SITE_TYPES and document.site_id:
            _move_site_stock(document, line, incoming, base)

    document.status = StockDocument.APPROVED
    document.applied_at = timezone.now()
    if approved_by is not None:
        document.decided_by = approved_by
    document.decided_at = document.decided_at or timezone.now()
    if note:
        document.decision_note = note.strip()
    document.save(
        update_fields=[
            "status",
            "applied_at",
            "decided_by",
            "decided_at",
            "decision_note",
        ]
    )


def _stock_quantity(item, line) -> int:
    """The line's quantity in the item's stock unit, or a refusal the operator can act on."""
    try:
        return to_stock(item, line.quantity, line.unit)
    except UnitError as exc:
        raise DocumentError(str(exc)) from exc


def _move_site_stock(document: StockDocument, line, incoming: bool, base: int) -> None:
    """Mirror the movement on the site's own stock (issue in, return out).

    ``base`` is the line's quantity in the stock unit, the unit site stock is kept in too.
    """
    item = Item.objects.filter(pk=line.sku).first()
    if item is None:
        return
    site_item, _ = ShopItem.objects.get_or_create(
        shop_user_id=document.site_id, item=item, defaults={"quantity": 0}
    )
    if incoming:  # site_return: the site gives the goods back
        updated = ShopItem.objects.filter(
            pk=site_item.pk, quantity__gte=base
        ).update(quantity=F("quantity") - base)
        if not updated:
            site_item.refresh_from_db()
            raise DocumentError(
                f"The site holds only {site_item.quantity} of {line.sku}."
            )
    else:  # site_issue
        ShopItem.objects.filter(pk=site_item.pk).update(
            quantity=F("quantity") + base
        )
