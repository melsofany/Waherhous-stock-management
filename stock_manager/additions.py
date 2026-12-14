"""Finding an addition: by its number, its receipt permit, its reference, its
supplier or project, the item it brings in, its type, its status and its date."""

from datetime import date

from django.db.models import Q

from .models import StockDocument

MAX_RESULTS = 200
STATUSES = (StockDocument.PENDING, StockDocument.APPROVED, StockDocument.REJECTED)


def _date(raw: str) -> date | None:
    try:
        return date.fromisoformat((raw or "").strip())
    except ValueError:
        return None


def search(params):
    """Additions matching every filter that is set in ``params``."""
    documents = (
        StockDocument.objects.select_related("site", "created_by")
        .prefetch_related("lines")
        .filter(direction=StockDocument.IN)
    )
    text = (params.get("q") or "").strip()[:100]
    if text:
        documents = documents.filter(
            Q(number__icontains=text)
            | Q(reference__icontains=text)
            | Q(external_ref__icontains=text)
            | Q(receipt_permit_no__icontains=text)
            | Q(counterparty__icontains=text)
            | Q(lines__sku__icontains=text)
            | Q(lines__description__icontains=text)
            | Q(lines__arabic_name__icontains=text)
        ).distinct()
    receipt_permit = (params.get("receipt_permit") or "").strip()[:80]
    if receipt_permit:
        documents = documents.filter(receipt_permit_no__icontains=receipt_permit)
    doc_type = params.get("doc_type") or ""
    if doc_type in StockDocument.IN_TYPES:
        documents = documents.filter(doc_type=doc_type)
    status = params.get("status") or ""
    if status in STATUSES:
        documents = documents.filter(status=status)
    start = _date(params.get("date_from", ""))
    end = _date(params.get("date_to", ""))
    if start:
        documents = documents.filter(
            Q(document_date__gte=start) | Q(document_date__isnull=True, created_at__date__gte=start)
        )
    if end:
        documents = documents.filter(
            Q(document_date__lte=end) | Q(document_date__isnull=True, created_at__date__lte=end)
        )
    return documents.order_by("-created_at")[:MAX_RESULTS]


def has_filter(params) -> bool:
    keys = ("q", "receipt_permit", "doc_type", "status", "date_from", "date_to")
    return any((params.get(key) or "").strip() for key in keys)
