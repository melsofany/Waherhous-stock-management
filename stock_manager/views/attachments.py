"""The pages attached to a document: upload, download, remove."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.utils.http import content_disposition_header
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import attachments as pages
from ..models import DocumentAttachment, StockDocument


def _document(pk):
    document = StockDocument.objects.filter(pk=pk).first()
    if document is None:
        raise Http404("Document not found")
    return document


@ensure_csrf_cookie
@login_required
def attach_pages(request, pk):
    """Attach photographed or scanned pages to a document.

    Any time after the document is saved — the operator's rule — so this is a
    separate post from the form that books the movement: the stock is already
    right, and a failed upload must not look like a failed booking.
    """
    document = _document(pk)
    if request.method != "POST":
        return HttpResponseRedirect(f"/documents/{pk}/")
    if not pages.may_attach(request.user, document):
        messages.error(request, _("You cannot attach a page to this document."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    try:
        created = pages.save_files(
            document, request.FILES.getlist("documents"), request.user
        )
    except pages.AttachmentError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            _("%(count)s page(s) attached to %(number)s.")
            % {"count": len(created), "number": document.number},
        )
    return HttpResponseRedirect(f"/documents/{pk}/")


@login_required
def attachment_file(request, pk, attachment_id):
    """One page, straight from the database."""
    document = _document(pk)
    if not pages.may_attach(request.user, document):
        raise Http404("No such page")
    attachment = DocumentAttachment.objects.filter(
        pk=attachment_id, document=document
    ).only("file", "content_type", "name").first()
    if attachment is None:
        raise Http404("No such page")
    response = HttpResponse(
        bytes(attachment.file), content_type=attachment.content_type or "application/octet-stream"
    )
    response["Content-Disposition"] = content_disposition_header(
        True, attachment.name or "page"
    )
    response["Cache-Control"] = "private, max-age=3600"
    return response


@login_required
def remove_page(request, pk, attachment_id):
    """Remove a page. A manager only: a missing page is a missing permit."""
    document = _document(pk)
    if request.method != "POST":
        return HttpResponseRedirect(f"/documents/{pk}/")
    if not pages.may_remove(request.user, document):
        messages.error(request, _("Only the warehouse manager can remove a page."))
        return HttpResponseRedirect(f"/documents/{pk}/")
    attachment = DocumentAttachment.objects.filter(
        pk=attachment_id, document=document
    ).first()
    if attachment is not None:
        name = attachment.name
        pages.remove(attachment, request.user)
        messages.success(request, _("%(name)s was removed.") % {"name": name})
    return HttpResponseRedirect(f"/documents/{pk}/")
