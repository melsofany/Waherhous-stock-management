"""Goods receipts: booking a supplier delivery against a PO, listing receipts,
and the receipts page.
"""

import logging
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import (
    Response,
)  # For returning HTTP responses in REST framework

from .. import document_fields
from .. import documents as stock_documents
from ..models import (
    Admin,
    GoodsReceipt,
    GoodsReceiptLine,
    Item,
    StockDocument,
)
from ..people import app_user_names, person_name
from ..permissions import is_warehouse_manager
from ..units import UnitError, to_stock
from .addition_changes import additions_search
from .document_pages import (
    RECENT_DOCUMENTS,
    announce,
    attach_uploaded_pages,
    document_from_form,
)
from .transfers import site_accounts

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Goods receipts (stock in, against a supplier purchase order) and item labels
# ---------------------------------------------------------------------------


def _parse_receipt_lines(raw_lines):
    """Normalise the submitted receipt lines into ``[(sku, quantity, description, unit)]``.

    A line may name the unit it was delivered in (a unit the item defines); a
    blank unit means the item's stock unit. A repeated SKU in one unit is
    summed, so the same item cannot be booked twice from a double click.
    """
    merged = {}
    for raw in raw_lines:
        if not isinstance(raw, dict):
            raise ValueError(_("Each receipt line must be an item and a quantity."))
        sku = str(raw.get("sku") or "").strip()
        if not sku:
            continue
        if sku.isdigit() and not Item.objects.filter(sku=sku).exists():
            member = stock_documents.resolve_internal_code(sku)
            if member is not None:
                sku = member.sku
        try:
            quantity = int(str(raw.get("quantity")))
        except (TypeError, ValueError):
            raise ValueError(_("The received quantity must be a whole number."))
        if quantity <= 0:
            raise ValueError(_("The received quantity must be greater than zero."))
        description = str(raw.get("description") or "").strip()
        arabic = str(raw.get("arabic_name") or "").strip()[:250]
        unit = str(raw.get("unit") or "").strip()
        key = (sku, unit)
        if key in merged:
            merged[key] = (
                merged[key][0] + quantity,
                merged[key][1] or description,
                merged[key][2] or arabic,
            )
        else:
            merged[key] = (quantity, description, arabic)
    if not merged:
        raise ValueError(_("Add at least one item to receive."))
    return [
        (sku, qty, desc, unit, arabic)
        for (sku, unit), (qty, desc, arabic) in merged.items()
    ]


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def receive_from_supplier(request):
    """Book a supplier delivery: stock in against a PO number."""
    if Admin.is_edit_locked():
        return Response(
            {"detail": _("Receiving is disabled while the warehouse is being maintained.")},
            status=status.HTTP_403_FORBIDDEN,
        )

    po_number = str(request.data.get("po_number") or "").strip()
    if not po_number:
        return Response(
            {"detail": _("Enter the purchase order number.")},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        lines = _parse_receipt_lines(request.data.get("lines") or [])
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    supplier = str(request.data.get("supplier") or "").strip()
    notes = str(request.data.get("notes") or "").strip()

    try:
        with transaction.atomic():
            receipt = GoodsReceipt.objects.create(
                po_number=po_number,
                supplier=supplier,
                notes=notes,
                received_by=request.user if request.user.is_authenticated else None,
            )
            booked = []
            for sku, quantity, description, unit, arabic in lines:
                if not Item.objects.filter(sku=sku).exists():
                    # A new item is added with its English and Arabic names.
                    stock_documents._require_new_item_names(sku, description, arabic)
                item, created = Item.objects.get_or_create(
                    sku=sku,
                    defaults={
                        "description": description,
                        "arabic_name": arabic,
                        "retail_price": Decimal("0.00"),
                        "quantity": 0,
                    },
                )
                # The warehouse keeps the stock unit; a delivery in another
                # unit is converted here. An undefined unit refuses the receipt.
                stock_quantity = to_stock(item, quantity, unit)
                Item.objects.filter(pk=item.pk).update(
                    quantity=F("quantity") + stock_quantity
                )
                item.refresh_from_db()
                GoodsReceiptLine.objects.create(
                    receipt=receipt,
                    item=item,
                    sku=sku,
                    description=description or item.description,
                    quantity=stock_quantity,
                    unit=item.unit,
                )
                booked.append(
                    {
                        "sku": sku,
                        "description": description or item.description,
                        "quantity": stock_quantity,
                        "received_quantity": quantity,
                        "received_unit": unit or item.unit,
                        "warehouse_quantity": item.quantity,
                        "created_item": created,
                    }
                )
    except (UnitError, stock_documents.DocumentError) as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.error("Unexpected error while receiving a delivery.", exc_info=True)
        return Response(
            {"detail": _("An unexpected error occurred while receiving the delivery.")},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {
            "id": receipt.id,
            "po_number": receipt.po_number,
            "supplier": receipt.supplier,
            "received_at": receipt.received_at,
            "received_by": person_name(request.user),
            "lines": booked,
            "total_quantity": sum(line["quantity"] for line in booked),
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_receipts(request):
    """Recent goods receipts, newest first, with their lines."""
    try:
        limit = min(max(int(request.query_params.get("limit", 25)), 1), 200)
    except (TypeError, ValueError):
        limit = 25

    queryset = GoodsReceipt.objects.prefetch_related("lines").all()
    po_number = (request.query_params.get("po") or "").strip()
    if po_number:
        queryset = queryset.filter(po_number__icontains=po_number)

    rows = []
    for receipt in queryset[:limit]:
        rows.append(
            {
                "id": receipt.id,
                "po_number": receipt.po_number,
                "supplier": receipt.supplier,
                "received_at": receipt.received_at,
                "received_by": person_name(receipt.received_by)
                if receipt.received_by
                else "",
                "notes": receipt.notes,
                "total_quantity": receipt.total_quantity,
                "lines": [
                    {
                        "sku": line.sku,
                        "description": line.description,
                        "quantity": line.quantity,
                    }
                    for line in receipt.lines.all()
                ],
            }
        )
    return Response({"results": rows, "count": len(rows)})

@ensure_csrf_cookie
@login_required
def receipts_page(request):
    """Additions: PO receipt, transfer in from another project, site return."""
    if request.method == "POST":
        doc_type = request.POST.get("doc_type", "")
        if doc_type not in StockDocument.RECEIPT_TYPES:
            messages.error(request, _("Choose the type of addition."))
            return HttpResponseRedirect("/receipts/")
        try:
            # The paper the type needs is checked before anything is written: a
            # transfer without its permit is not a transfer yet.
            document_fields.validate(doc_type, request.POST)
            document = document_from_form(request, doc_type)
        except (stock_documents.DocumentError, document_fields.PaperError) as exc:
            messages.error(request, str(exc))
            return HttpResponseRedirect("/receipts/")
        announce(request, document)
        attach_uploaded_pages(request, document)
        # The document page is where the paper lives: the operator sees what was
        # booked and can add the rest of the pages there.
        return HttpResponseRedirect(f"/documents/{document.pk}/")

    return render(
        request,
        "pages/receipts.html",
        {
            "sites": site_accounts(),
            "unit_options": stock_documents.COMMON_UNITS,
            "types": [
                (value, _(label))
                for value, label in StockDocument.TYPE_CHOICES
                if value in StockDocument.RECEIPT_TYPES
            ],
            "recent": StockDocument.objects.select_related("site", "created_by")
            .prefetch_related("lines", "amendments")
            .filter(direction=StockDocument.IN)
            .exclude(doc_type__in=StockDocument.CUSTODY_TYPES)[:RECENT_DOCUMENTS],
            "pending": StockDocument.objects.select_related("site", "created_by")
            .prefetch_related("lines")
            .filter(status=StockDocument.PENDING, direction=StockDocument.IN)
            .exclude(doc_type__in=StockDocument.CUSTODY_TYPES),
            "pending_title": _("Additions waiting for approval"),
            "back_url": "/receipts/",
            "is_manager": is_warehouse_manager(request.user),
            "search": request.GET,
            "search_results": additions_search(request.GET),
            "search_types": [
                (value, _(label))
                for value, label in StockDocument.TYPE_CHOICES
                if value in StockDocument.IN_TYPES
            ],
            "search_statuses": [
                (StockDocument.PENDING, _("Waiting for approval")),
                (StockDocument.APPROVED, _("Approved")),
                (StockDocument.REJECTED, _("Rejected")),
            ],
            "form_title": _("New addition"),
            "form_hint": _("Stock goes IN"),
            "submit_label": _("Save the addition"),
            # The paper specification decides which fields a type shows, the site
            # select included: a return names its place in words.
            "site_types": "",
            "show_attachments": True,
            "app_users": app_user_names(),
            "paper_fields": document_fields.template_spec(),
            "action_url": "/receipts/",
        },
    )
