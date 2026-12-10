"""Stock document pages and the helpers they share.

The stock page, the document detail, photo and decision views, and the form
helpers the adding pages share. A document is the audit record of a movement; the
movement itself is applied once, and only after approval.
"""


from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User  # For accessing the User model
from django.db.models import Sum
from django.db.models.functions import Lower
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .. import attachments as pages
from .. import document_fields
from .. import documents as stock_documents
from ..attachments import may_attach as pages_may_attach
from ..models import (
    AdditionAmendment,
    Item,
    ItemGroup,
    ShopItem,
    StockDocument,
)
from ..permissions import is_warehouse_manager
from ..ui_strings import js_messages

# Stock documents: separate pages for adding, issuing, the warehouse and the
# issues report. A document is the audit record of a movement; the movement
# itself is applied once, and only after approval.
# ---------------------------------------------------------------------------

RECENT_DOCUMENTS = 25


def _form_lines(request):
    """Read the repeated sku/quantity inputs of a document form."""
    skus = request.POST.getlist("sku")
    quantities = request.POST.getlist("quantity")
    descriptions = request.POST.getlist("description")
    units = request.POST.getlist("unit")
    arabic_names = request.POST.getlist("arabic_name")
    rows = []
    for index, (sku, quantity) in enumerate(zip(skus, quantities)):
        description = descriptions[index] if index < len(descriptions) else ""
        # A line named but not coded is an article Oracle has not coded yet: it
        # is kept, and the service gives it a temporary code.
        if not str(sku).strip() and not str(description).strip():
            continue
        rows.append(
            {
                "sku": sku,
                "quantity": quantity,
                "description": description,
                "unit": units[index] if index < len(units) else "",
                "arabic_name": arabic_names[index] if index < len(arabic_names) else "",
            }
        )
    return rows


def document_from_form(request, doc_type, *, pending=None):
    site_id = request.POST.get("site") or None
    site = (
        User.objects.filter(id=site_id, groups__name="shop_users").first()
        if site_id
        else None
    )
    return stock_documents.create_document(
        doc_type=doc_type,
        lines=_form_lines(request),
        site=site,
        counterparty=request.POST.get("counterparty", ""),
        reference=request.POST.get("reference", ""),
        external_ref=request.POST.get("external_ref", ""),
        notes=request.POST.get("notes", ""),
        created_by=request.user,
        source=StockDocument.WEB,
        # Only a warehouse manager may move stock without approval.
        pending=not is_warehouse_manager(request.user) if pending is None else pending,
        # The same paper the phone records: the date on it, where the goods go,
        # who signed it and who carried it. Typed on the web, these were
        # previously lost.
        document_date=form_date(request.POST.get("document_date")),
        location=request.POST.get("location", ""),
        engineer_name=request.POST.get("engineer_name", ""),
        representative=request.POST.get("representative", ""),
        # The rest of the paper: the permit the goods arrived on, who handed
        # them over, and the addition permit written after the delivery.
        reference_date=form_date(request.POST.get("reference_date")),
        permit_date=form_date(request.POST.get("permit_date")),
        handed_by=request.POST.get("handed_by", ""),
        # The gate's own number on an issue (رقم تصريح إذن الخروج).
        exit_permit_no=request.POST.get("exit_permit_no", ""),
        # The store's receipt permit on a delivery (رقم إذن الاستلام).
        receipt_permit_no=request.POST.get("receipt_permit_no", ""),
    )


def form_date(raw):
    """A date typed in a form, or None when it was left empty or unreadable."""
    from datetime import date

    text = (raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


@ensure_csrf_cookie
@login_required
def stock_page(request):
    """The warehouse and site stock, on their own page."""
    site_rows = (
        ShopItem.objects.select_related("item", "item__internal_group", "shop_user")
        .filter(quantity__gt=0)
        .order_by("shop_user__username", Lower("item__sku"))[:300]
    )
    return render(
        request,
        "pages/stock.html",
        {
            "js_messages": js_messages(),
            "site_rows": site_rows,
            "total_items": Item.objects.filter(is_active=True).count(),
            "internal_count": (
                ItemGroup.objects.filter(items__is_active=True).distinct().count()
                + Item.objects.filter(
                    is_active=True, internal_group__isnull=True
                ).count()
            ),
            "total_quantity": Item.objects.filter(is_active=True).aggregate(
                total=Sum("quantity")
            )["total"]
            or 0,
            "is_manager": is_warehouse_manager(request.user),
        },
    )

@require_POST
@login_required
def decide_document(request, pk, action):
    """Approve or reject a pending document. Managers only."""
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only a warehouse manager can approve documents."))
        return HttpResponseRedirect(request.POST.get("next") or "/issues/")
    document = StockDocument.objects.filter(pk=pk).first()
    if document is None:
        messages.error(request, _("Document not found."))
        return HttpResponseRedirect(request.POST.get("next") or "/issues/")
    note = request.POST.get("note", "")
    try:
        if action == "approve":
            stock_documents.approve_document(document, user=request.user, note=note)
            messages.success(
                request,
                _("Document %(number)s approved and the stock was moved.") % {
                    "number": document.number
                },
            )
        elif action == "reject":
            stock_documents.reject_document(document, user=request.user, note=note)
            messages.success(
                request,
                _("Document %(number)s rejected; nothing was moved.") % {
                    "number": document.number
                },
            )
        else:
            messages.error(request, _("Unknown action."))
    except stock_documents.DocumentError as exc:
        messages.error(request, str(exc))
    return HttpResponseRedirect(request.POST.get("next") or "/issues/")




@ensure_csrf_cookie
@login_required
def document_paper(request, pk):
    """Correct the paper on a booked document.

    The gate's number (رقم تصريح إذن الخروج) is written when the truck leaves,
    which is after the paper is filed, so the office has to be able to write it
    on the saved document. Only the paper changes: the lines are what the stock
    already moved, and nothing here touches them.
    """
    document = StockDocument.objects.filter(pk=pk).first()
    if document is None:
        messages.error(request, _("Document not found."))
        return HttpResponseRedirect("/issues/")
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only the warehouse manager can change the paper."))
        return HttpResponseRedirect(f"/documents/{document.pk}/")
    if request.method != "POST":
        return HttpResponseRedirect(f"/documents/{document.pk}/")

    names = [row["name"] for row in document_fields.edit_rows(document)]
    header = {name: request.POST.get(name, "") for name in names if name in request.POST}
    for date_field in ("document_date", "reference_date", "permit_date"):
        if date_field in header:
            header[date_field] = form_date(header[date_field])
    # The form carries the paper only, so a required field it does not show (the
    # registered site) is answered by what the document already says.
    answers = {**document_fields.current_values(document), **{
        name: (value.isoformat() if hasattr(value, "isoformat") else str(value or ""))
        for name, value in header.items()
    }}
    try:
        document_fields.validate(document.doc_type, answers)
        stock_documents.edit_paper(document, user=request.user, header=header)
    except (stock_documents.DocumentError, document_fields.PaperError) as exc:
        messages.error(request, str(exc))
        return HttpResponseRedirect(f"/documents/{document.pk}/#paperCard")
    messages.success(
        request, _("The paper on %(number)s was saved.") % {"number": document.number}
    )
    return HttpResponseRedirect(f"/documents/{document.pk}/")


@login_required
def document_detail(request, pk):
    """The paper behind a document: what the site wrote, and what it moved.

    A manager deciding on a document needs the voucher itself — the date on it,
    where the goods go, who signed it and the photograph — not just a list of
    quantities. Everything the phone sent is shown here, and approve/reject post
    to the same view the lists use, so there is one decision path.
    """
    document = (
        StockDocument.objects.select_related("site", "created_by", "decided_by")
        .prefetch_related("lines__voucher")
        .filter(pk=pk)
        .first()
    )
    if document is None:
        messages.error(request, _("Document not found."))
        return HttpResponseRedirect("/issues/")
    lines = list(
        document.lines.select_related("item__internal_group", "sheet", "voucher")
    )
    corrections = list(
        document.corrections.select_related("created_by")
        .prefetch_related("lines__item")
        .order_by("created_at", "id")
    )
    pending_change = (
        document.amendments.filter(status=AdditionAmendment.PENDING)
        .select_related("requested_by")
        .prefetch_related("lines__line")
        .first()
    )
    # What each line reads as after its corrections. The page used to show the
    # paper only, so a line added by a correction existed in another document and
    # the operator could not find what he had just entered.
    delta = {}
    for correction in corrections:
        sign = 1 if correction.doc_type == StockDocument.CORRECTION_IN else -1
        for line in correction.lines.all():
            delta[line.sku] = delta.get(line.sku, 0) + sign * line.quantity
    for line in lines:
        line.correction_delta = delta.get(line.sku, 0)
        line.corrected_quantity = line.quantity + line.correction_delta
    corrected_total = sum(line.corrected_quantity for line in lines)
    paper_rows = document_fields.paper_rows(document)
    paper_edit_rows = document_fields.edit_rows(document)
    return render(
        request,
        "pages/document_detail.html",
        {
            "document": document,
            "lines": lines,
            "corrections": corrections,
            "pending_change": pending_change,
            "corrected_total": corrected_total,
            "has_photo": bool(document.photo),
            "paper_rows": paper_rows,
            # The rows the type's own paper covers, so the page does not print a
            # generic twin («Supplier / other project») beside its own label.
            "paper_names": [row["name"] for row in paper_rows],
            "paper_edit_rows": paper_edit_rows,
            # A manager may correct the paper until the document is posted to
            # Oracle; a type with no paper of its own has nothing to correct.
            "can_edit_paper": (
                is_warehouse_manager(request.user)
                and document.oracle_posted_at is None
                and bool(paper_edit_rows)
            ),
            "attachments": list(document.attachments.select_related("uploaded_by")),
            "can_attach": pages_may_attach(request.user, document),
            "can_remove_attachment": is_warehouse_manager(request.user),
            "is_manager": is_warehouse_manager(request.user),
            "back_url": request.GET.get("next")
            or ("/receipts/" if document.direction == StockDocument.IN else "/issues/"),
        },
    )


@login_required
def document_photo(request, pk):
    """The photographed voucher, straight from the database.

    Not a file under MEDIA_ROOT: Render wipes the disk on every deploy, so a
    stored path becomes a broken image within a week.
    """
    document = StockDocument.objects.filter(pk=pk).only("photo", "photo_type").first()
    if document is None or not document.photo:
        raise Http404("No photo")
    response = HttpResponse(bytes(document.photo), content_type=document.photo_type or "image/jpeg")
    response["Cache-Control"] = "private, max-age=3600"
    return response



def attach_uploaded_pages(request, document):
    """Store the pages posted with the booking form, and say what was stored.

    The paper often arrives with the goods, so the form takes the file in the same
    post. A page the server refuses does not undo the booking: the message names
    the file, and the document page still takes it later.
    """
    files = [upload for upload in request.FILES.getlist("documents") if upload.name]
    if not files or not pages.may_attach(request.user, document):
        return 0
    try:
        created = pages.save_files(document, files, request.user)
    except pages.AttachmentError as exc:
        messages.error(request, str(exc))
        return 0
    messages.success(
        request,
        _("%(count)s page(s) attached to %(number)s.")
        % {"count": len(created), "number": document.number},
    )
    return len(created)


def announce(request, document):
    """Tell the operator exactly what happened to their document."""
    if document.status == StockDocument.PENDING:
        messages.warning(
            request,
            _("Document %(number)s was saved and is waiting for a warehouse manager to approve it.")
            % {"number": document.number},
        )
    else:
        messages.success(
            request,
            _("Document %(number)s was saved and the stock was moved.") % {
                "number": document.number
            },
        )
