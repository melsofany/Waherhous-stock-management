"""Custody (عهدة): long-life items that go out to a holder and come back.

A laptop, a tractor or a set of tools is not consumed by the site, so it is not
an issue (صرف): the warehouse hands it over, the holder keeps it, and it returns
to the shelf when the work is done. The stock movement is still a
:class:`~stock_manager.models.StockDocument` — ``custody_out`` deducts and
``custody_in`` adds back — so the shelf check and the audit trail are the ones
every other movement uses. What is new here is the holder and the balance
between what was handed over and what came back.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from . import documents as stock_documents
from .audit import record
from .models import (
    AuditEvent,
    CustodyHandover,
    CustodyReturn,
    Item,
    StockDocument,
)


class CustodyError(ValueError):
    """A refusal the operator can act on."""


NATIONAL_ID_DIGITS = 14


def _digits(raw) -> str:
    """Every digit in the text as ASCII: ٠١٢ and ۰۱۲ count as digits too."""
    return "".join(str(int(ch)) for ch in str(raw or "") if ch.isdigit())


def national_id(raw) -> str:
    """The holder's national ID: 14 digits, however they were typed."""
    value = _digits(raw)
    if not value:
        raise CustodyError(_("Enter the holder's national ID."))
    if len(value) != NATIONAL_ID_DIGITS:
        raise CustodyError(
            _("The national ID must be 14 digits, not %(count)s.")
            % {"count": len(value)}
        )
    return value


def _whole_number(raw, message):
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        raise CustodyError(message)
    return value


def handover(
    *,
    item,
    quantity,
    holder_name,
    holder_national_id="",
    site=None,
    handed_at=None,
    note="",
    paper_no="",
    user=None,
):
    """Hand a custody item to a holder, deducting it from the warehouse."""
    if item is None or not item.is_custody:
        raise CustodyError(_("Choose an item marked as custody."))
    if not item.is_active:
        raise CustodyError(_("This item is closed; it cannot be handed over."))
    quantity = _whole_number(
        quantity, _("The quantity must be a whole number.")
    )
    if quantity < 1:
        raise CustodyError(_("The quantity must be at least 1."))
    holder_name = (holder_name or "").strip()[:150]
    if not holder_name:
        raise CustodyError(_("Enter the name of the person receiving the custody."))
    holder_national_id = national_id(holder_national_id)
    handed_at = handed_at or timezone.localdate()

    with transaction.atomic():
        document = stock_documents.create_document(
            doc_type=StockDocument.CUSTODY_OUT,
            lines=[{"sku": item.sku, "quantity": quantity, "unit": item.unit}],
            site=site,
            counterparty=holder_name,
            external_ref=paper_no,
            notes=note,
            created_by=user,
            pending=False,
            document_date=handed_at,
        )
        handover_row = CustodyHandover.objects.create(
            item=item,
            quantity=quantity,
            holder_name=holder_name,
            national_id=holder_national_id,
            site=site,
            handed_at=handed_at,
            note=(note or "").strip()[:250],
            document=document,
            created_by=user,
        )
    record(
        user=user,
        action=AuditEvent.CUSTODY_HANDED,
        entity="custody",
        entity_id=handover_row.pk,
        description=f"{item.sku} ×{quantity} → {holder_name}",
    )
    return handover_row


def return_custody(
    *, handover, quantity, returned_at=None, note="", paper_no="", user=None
):
    """Bring a quantity back from one handover and put it on the shelf again."""
    quantity = _whole_number(
        quantity, _("The quantity must be a whole number.")
    )
    returned_at = returned_at or timezone.localdate()

    with transaction.atomic():
        locked = CustodyHandover.objects.select_for_update().get(pk=handover.pk)
        held = locked.quantity_held
        if quantity < 1:
            raise CustodyError(_("The quantity must be at least 1."))
        if quantity > held:
            raise CustodyError(
                _(
                    "You can return at most %(held)s of %(sku)s: that is what is still held."
                )
                % {"held": held, "sku": locked.item.sku}
            )
        document = stock_documents.create_document(
            doc_type=StockDocument.CUSTODY_IN,
            lines=[
                {
                    "sku": locked.item_id,
                    "quantity": quantity,
                    "unit": locked.item.unit,
                }
            ],
            site=locked.site,
            counterparty=locked.holder_name,
            external_ref=paper_no,
            notes=note,
            created_by=user,
            pending=False,
            document_date=returned_at,
        )
        CustodyReturn.objects.create(
            handover=locked,
            quantity=quantity,
            returned_at=returned_at,
            note=(note or "").strip()[:250],
            document=document,
            created_by=user,
        )
        CustodyHandover.objects.filter(pk=locked.pk).update(
            returned_quantity=F("returned_quantity") + quantity
        )
    record(
        user=user,
        action=AuditEvent.CUSTODY_RETURNED,
        entity="custody",
        entity_id=locked.pk,
        description=f"{locked.item.sku} ×{quantity} ← {locked.holder_name}",
    )
    locked.refresh_from_db()
    return locked


def set_custody(item, flag, user=None):
    """Mark an item as custody, or remove the mark when nothing is held."""
    flag = bool(flag)
    if item.is_custody == flag:
        return item
    if not flag:
        held = CustodyHandover.objects.filter(
            item=item, returned_quantity__lt=F("quantity")
        ).exists()
        if held:
            raise CustodyError(
                _(
                    "This item is still held as custody; return it before removing the mark."
                )
            )
    item.is_custody = flag
    item.save(update_fields=["is_custody"])
    record(
        user=user,
        action=AuditEvent.ITEM_UPDATED,
        entity="item",
        entity_id=item.pk,
        description=_("Custody mark: on") if flag else _("Custody mark: off"),
    )
    return item


def open_handovers(site=None):
    """Handovers with a quantity still held, oldest first."""
    queryset = (
        CustodyHandover.objects.select_related(
            "item", "item__internal_group", "site", "document"
        )
        .filter(returned_quantity__lt=F("quantity"))
        .order_by("item_id", "handed_at", "id")
    )
    if site is not None:
        queryset = queryset.filter(site=site)
    return queryset


def _catalogue(queryset, query):
    query = (query or "").strip()
    if query:
        queryset = queryset.filter(sku__icontains=query) | queryset.filter(
            description__icontains=query
        )
    held = dict(
        CustodyHandover.objects.filter(returned_quantity__lt=F("quantity"))
        .values_list("item_id")
        .annotate(total=Sum(F("quantity") - F("returned_quantity")))
    )
    return [
        {"item": item, "held": held.get(item.pk, 0)}
        for item in queryset.order_by("-is_custody", "sku")[:300]
    ]


def catalogue(query=""):
    """Every active item, so an article can be marked here; held is shown too."""
    return _catalogue(
        Item.objects.filter(is_active=True).select_related("internal_group"), query
    )


def custody_items(query=""):
    """Only the marked items: the picker for a handover."""
    return _catalogue(
        Item.objects.filter(is_active=True, is_custody=True).select_related(
            "internal_group"
        ),
        query,
    )


def summary(site=None):
    open_rows = open_handovers(site)
    totals = open_rows.aggregate(
        held=Sum(F("quantity") - F("returned_quantity"))
    )
    if site is None:
        items_count = Item.objects.filter(is_active=True, is_custody=True).count()
    else:
        items_count = open_rows.order_by().values("item_id").distinct().count()
    return {
        "custody_items": items_count,
        "held_quantity": totals["held"] or 0,
        "open_handovers": open_rows.count(),
    }


def recent_returns(site=None, limit=20):
    queryset = CustodyReturn.objects.select_related(
        "handover", "handover__item", "handover__site", "document"
    )
    if site is not None:
        queryset = queryset.filter(handover__site=site)
    return queryset.order_by("-returned_at", "-id")[:limit]
