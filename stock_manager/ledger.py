"""Every movement of one item, with the numbers of its papers.

An item's record lists what moved in (additions, receipts from suppliers,
returns) and out (issues to a site), each with its date, its document number,
the company permit, the issue voucher and the spending sheet it was collected
on. Only applied documents move the stock; pending ones are listed so the
operator can see what is still waiting, but are not counted.

Movements are read from the same rows the balance was moved by, so the record
cannot drift from the stock.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from .people import person_name
from .models import GoodsReceiptLine, StockDocument, StockDocumentLine
from .units import UnitError, to_stock

IN = "in"
OUT = "out"


@dataclass(frozen=True)
class Movement:
    day: date | None
    number: str
    kind: str
    direction: str  # IN, OUT or "" for a receipt that is not a document
    quantity: int  # in the unit written on the paper
    unit: str
    stock_quantity: int | None  # in the stock unit; None when it cannot be converted
    status: str
    applied: bool
    permit_no: str
    voucher_no: str
    sheet_no: str
    party: str


def _day(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
    return value


def _document_movement(item, line) -> Movement:
    document = line.document
    applied = document.applied_at is not None
    try:
        stock_quantity = to_stock(item, line.quantity, line.unit)
    except UnitError:
        stock_quantity = None
    party = document.counterparty or (
        person_name(document.site) if document.site_id else ""
    ) or document.location
    return Movement(
        day=document.document_date or _day(document.applied_at or document.created_at),
        number=document.number,
        kind=document.get_doc_type_display(),
        direction=IN if document.direction == StockDocument.IN else OUT,
        quantity=line.quantity,
        unit=line.unit,
        stock_quantity=stock_quantity,
        status=document.get_status_display(),
        applied=applied,
        permit_no=line.permit.permit_no if line.permit_id else "",
        voucher_no=line.voucher.number if line.voucher_id else "",
        sheet_no=line.sheet.number if line.sheet_id else "",
        party=party,
    )


def _receipt_movement(item, line) -> Movement:
    receipt = line.receipt
    return Movement(
        day=_day(receipt.received_at),
        number=f"PO {receipt.po_number}" if receipt.po_number else f"#{receipt.pk}",
        kind=_("Goods receipt"),
        direction=IN,
        quantity=line.quantity,
        unit=line.unit,
        stock_quantity=line.quantity,  # a receipt is booked in the stock unit
        status="",
        applied=True,
        permit_no="",
        voucher_no="",
        sheet_no="",
        party=receipt.supplier,
    )


def item_movements(item) -> list[Movement]:
    """Every movement of ``item``, oldest first."""
    document_lines = (
        StockDocumentLine.objects.select_related(
            "document", "document__site", "permit", "voucher", "sheet"
        )
        .filter(Q(item=item) | Q(item__isnull=True, sku=item.sku))
        .order_by("document__created_at", "id")
    )
    receipt_lines = (
        GoodsReceiptLine.objects.select_related("receipt")
        .filter(item=item)
        .order_by("receipt__received_at", "id")
    )
    movements = [_document_movement(item, line) for line in document_lines]
    movements += [_receipt_movement(item, line) for line in receipt_lines]
    movements.sort(key=lambda m: (m.day or date.min, m.number))
    return movements


def totals(movements) -> dict:
    """What has moved in and out of the stock, in the stock unit (applied only)."""
    summary = {IN: Decimal("0"), OUT: Decimal("0"), "unconverted": 0}
    for movement in movements:
        if not movement.applied:
            continue
        if movement.stock_quantity is None:
            summary["unconverted"] += 1
            continue
        summary[movement.direction] += Decimal(movement.stock_quantity)
    return summary
