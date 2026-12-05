"""The paper attached to a document: storing it, reading it, removing it.

The operator photographs or scans the permits and attaches them to the movement,
at the moment it is booked or weeks later, so the file lives beside the document
rather than in a folder someone has to remember. It is kept IN the database:
Render wipes the disk on every deploy, so a file under ``MEDIA_ROOT`` becomes a
broken link within a week — the same reason the voucher photo is a BinaryField.
"""

from django.utils.translation import gettext as _

from .audit import record
from .models import AuditEvent, DocumentAttachment
from .permissions import is_warehouse_manager

#: A browser that does not know the type sends this; the extension decides.
UNKNOWN_TYPES = ("", "application/octet-stream", "binary/octet-stream")


class AttachmentError(ValueError):
    """The file cannot be attached: too large, wrong kind, or too many."""


def may_attach(user, document):
    """Who may put paper on a document.

    The warehouse manager, and the person the document belongs to: the clerk who
    entered it, or the site it was issued to. Nobody else can reach the document
    page in the first place, so this is the same rule, stated once.
    """
    if is_warehouse_manager(user):
        return True
    pk = getattr(user, "pk", None)
    return bool(pk) and (document.created_by_id == pk or document.site_id == pk)


def may_remove(user, document):
    """Only a manager removes a page: a missing page is a missing permit."""
    return is_warehouse_manager(user)


def _content_type(upload):
    """The type of the page, read from the browser and checked against the name."""
    from pathlib import Path

    declared = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if declared not in UNKNOWN_TYPES and declared in DocumentAttachment.ALLOWED:
        return declared
    suffix = Path(getattr(upload, "name", "") or "").suffix.lower()
    for content_type, extension in DocumentAttachment.ALLOWED.items():
        if suffix == extension:
            return content_type
    raise AttachmentError(
        _("Only a photo (JPG, PNG, WEBP) or a PDF can be attached: %(name)s is neither.")
        % {"name": getattr(upload, "name", "") or "—"}
    )


def save_files(document, files, user):
    """Store the uploaded pages on the document, and return the rows created."""
    uploads = [upload for upload in files if getattr(upload, "name", "")]
    if not uploads:
        raise AttachmentError(_("Choose the page to attach."))
    room = DocumentAttachment.MAX_PER_DOCUMENT - document.attachments.count()
    if room <= 0:
        raise AttachmentError(
            _("A document holds at most %(count)s pages.")
            % {"count": DocumentAttachment.MAX_PER_DOCUMENT}
        )
    if len(uploads) > room:
        raise AttachmentError(
            _("Only %(room)s more pages fit on this document.") % {"room": room}
        )

    created = []
    for upload in uploads:
        content_type = _content_type(upload)
        data = upload.read()
        if not data:
            raise AttachmentError(_("%(name)s is empty.") % {"name": upload.name})
        if len(data) > DocumentAttachment.MAX_BYTES:
            raise AttachmentError(
                _("%(name)s is larger than %(size)s MB.")
                % {
                    "name": upload.name,
                    "size": DocumentAttachment.MAX_BYTES // (1024 * 1024),
                }
            )
        row = DocumentAttachment.objects.create(
            document=document,
            name=(upload.name or "page")[:160],
            content_type=content_type,
            size=len(data),
            file=data,
            uploaded_by=user if getattr(user, "pk", None) else None,
        )
        created.append(row)
        record(
            user=user,
            action=AuditEvent.ATTACHMENT_ADDED,
            entity="stock_document",
            entity_id=document.pk,
            description=f"{document.number}: {row.name} ({row.size} bytes)",
        )
    return created


def remove(attachment, user):
    """Delete one page and record who removed it."""
    document = attachment.document
    name = attachment.name
    record(
        user=user,
        action=AuditEvent.ATTACHMENT_REMOVED,
        entity="stock_document",
        entity_id=document.pk,
        description=f"{document.number}: {name}",
    )
    attachment.delete()
