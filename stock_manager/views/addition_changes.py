"""Changing an addition, and finding one."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import additions
from .. import amendments
from .. import documents as stock_documents
from ..models import StockDocument
from ..permissions import is_warehouse_manager
from .document_pages import _form_lines, form_date

HEADER_FIELDS = (
    "counterparty",
    "reference",
    "external_ref",
    "receipt_permit_no",
    "notes",
    "location",
    "engineer_name",
    "representative",
    "handed_by",
)


@ensure_csrf_cookie
@login_required
def addition_edit(request, pk):
    """Edit an addition. Only the warehouse manager changes what has been booked."""
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only the warehouse manager can change an addition."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    document = StockDocument.objects.filter(pk=pk, direction=StockDocument.IN).first()
    if document is None:
        messages.error(request, _("Addition not found."))
        return HttpResponseRedirect("/receipts/")

    if request.method == "POST":
        header = {key: request.POST.get(key, "") for key in HEADER_FIELDS if key in request.POST}
        for date_field in ("document_date", "reference_date", "permit_date"):
            if date_field in request.POST:
                header[date_field] = form_date(request.POST.get(date_field))
        if document.status == StockDocument.PENDING:
            header["doc_type"] = request.POST.get("doc_type", document.doc_type)
            lines = _form_lines(request)
        else:
            lines = None
        try:
            stock_documents.edit_addition(document, user=request.user, header=header, lines=lines)
        except stock_documents.DocumentError as exc:
            messages.error(request, str(exc))
            return HttpResponseRedirect(f"/documents/{pk}/edit/")
        messages.success(request, _("The addition was saved."))
        return HttpResponseRedirect(f"/documents/{pk}/")

    lines = list(document.lines.all())
    effective = amendments.effective_quantities(document)
    return render(
        request,
        "pages/addition_edit.html",
        {
            "document": document,
            "is_pending": document.status == StockDocument.PENDING,
            "lines": lines,
            # What each line reads now (an applied correction included), which is
            # the figure the change form shows and the manager edits.
            "change_rows": [
                {"line": line, "quantity": effective.get(line.sku, line.quantity)}
                for line in lines
            ],
            "pending_change": amendments.pending(document),
            "types": [
                (value, _(label))
                for value, label in StockDocument.TYPE_CHOICES
                if value in StockDocument.IN_TYPES
                and value not in StockDocument.CORRECTION_TYPES
                and value not in StockDocument.CUSTODY_TYPES
            ],
            "corrections": document.corrections.all(),
            "unit_options": stock_documents.COMMON_UNITS,
            "blank_rows": range(3),
        },
    )


def additions_search(params):
    """The additions matching the search form, or None when no filter is set."""
    if not additions.has_filter(params):
        return None
    return additions.search(params)


@login_required
def addition_amend(request, pk):
    """Ask for a change to an approved addition: same document, needs approval."""
    if request.method != "POST":
        return HttpResponseRedirect(f"/documents/{pk}/edit/")
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only the warehouse manager can change an addition."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    document = StockDocument.objects.filter(pk=pk, direction=StockDocument.IN).first()
    if document is None:
        messages.error(request, _("Addition not found."))
        return HttpResponseRedirect("/receipts/")

    changes = dict(zip(request.POST.getlist("line_id"), request.POST.getlist("new_quantity")))
    try:
        amendments.request_change(
            document,
            user=request.user,
            changes=changes,
            reason=request.POST.get("reason", ""),
            new_lines=_form_lines(request),
        )
    except stock_documents.DocumentError as exc:
        messages.error(request, str(exc))
        return HttpResponseRedirect(f"/documents/{pk}/edit/")
    messages.success(
        request,
        _("The change is saved on the addition and waits for approval."),
    )
    return HttpResponseRedirect(f"/documents/{pk}/#additionAmendment")


@login_required
def amendment_decide(request, pk):
    """Approve or refuse the change waiting on an addition."""
    if request.method != "POST":
        return HttpResponseRedirect(f"/documents/{pk}/")
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only the warehouse manager approves a change."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    document = StockDocument.objects.filter(pk=pk).first()
    if document is None:
        messages.error(request, _("Document not found."))
        return HttpResponseRedirect("/receipts/")
    amendment = document.amendments.filter(
        pk=request.POST.get("amendment") or 0, status=amendments.PENDING
    ).first()
    if amendment is None:
        messages.error(request, _("There is no change waiting for approval."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    try:
        if request.POST.get("action") == "reject":
            amendments.reject_change(
                amendment, user=request.user, note=request.POST.get("note", "")
            )
            messages.success(request, _("The change was refused; nothing moved."))
        else:
            amendments.approve_change(
                amendment, user=request.user, note=request.POST.get("note", "")
            )
            messages.success(
                request,
                _("The change is approved and the stock is corrected on this addition."),
            )
    except stock_documents.DocumentError as exc:
        messages.error(request, str(exc))
    return HttpResponseRedirect(f"/documents/{pk}/#additionAmendment")
