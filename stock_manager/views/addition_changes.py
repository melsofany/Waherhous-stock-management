"""Changing an addition, and finding one."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import additions
from .. import documents as stock_documents
from ..models import StockDocument
from ..permissions import is_warehouse_manager
from .document_pages import _form_lines, form_date

HEADER_FIELDS = (
    "counterparty",
    "reference",
    "external_ref",
    "notes",
    "location",
    "engineer_name",
    "representative",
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
        if "document_date" in request.POST:
            header["document_date"] = form_date(request.POST.get("document_date"))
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

    return render(
        request,
        "pages/addition_edit.html",
        {
            "document": document,
            "is_pending": document.status == StockDocument.PENDING,
            "lines": document.lines.all(),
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


@ensure_csrf_cookie
@login_required
def addition_correct(request, pk):
    """Book the quantities an approved addition should have had, as a correction."""
    if request.method != "POST":
        return HttpResponseRedirect(f"/documents/{pk}/edit/")
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only the warehouse manager can correct an addition."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    document = StockDocument.objects.filter(pk=pk, direction=StockDocument.IN).first()
    if document is None:
        messages.error(request, _("Addition not found."))
        return HttpResponseRedirect("/receipts/")

    line_ids = request.POST.getlist("line_id")
    quantities = request.POST.getlist("new_quantity")
    changes = dict(zip(line_ids, quantities))
    try:
        made = stock_documents.correct_addition(
            document,
            user=request.user,
            changes=changes,
            reason=request.POST.get("reason", ""),
            # The blank rows on the same card: a line the addition was missing.
            new_lines=_form_lines(request),
        )
    except stock_documents.DocumentError as exc:
        messages.error(request, str(exc))
        return HttpResponseRedirect(f"/documents/{pk}/edit/")
    numbers = ", ".join(doc.number for doc in made)
    messages.success(request, _("Correction booked: %(numbers)s.") % {"numbers": numbers})
    # Land on the card that lists it: the operator opens the page to find what he
    # just entered, and the card is below the table.
    return HttpResponseRedirect(f"/documents/{pk}/#documentCorrections")
