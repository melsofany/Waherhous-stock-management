"""The papers attached to a document: upload, read, remove.

The operator's rule: the permits are attached to the movement, at the moment it
is booked or weeks later, and they live with the document. They are kept in the
database because Render wipes the disk on every deploy.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from stock_manager import documents as stock_documents
from stock_manager.models import AuditEvent, DocumentAttachment, StockDocument

pytestmark = pytest.mark.django_db

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def a_document(manager, make_item, doc_type=StockDocument.PO_RECEIPT, **header):
    make_item(sku="SKU-1", quantity=0)
    payload = {
        "counterparty": "شركة الأسمنت",
        "reference": "PO-1",
        "document_date": "2026-11-03",
        "representative": "المستلم",
    }
    payload.update(header)
    return stock_documents.create_document(
        doc_type=doc_type,
        lines=[{"sku": "SKU-1", "quantity": 2, "unit": ""}],
        created_by=manager,
        source=StockDocument.WEB,
        pending=False,
        **payload,
    )


def a_page(name="permit.png", content=PNG, content_type="image/png"):
    return SimpleUploadedFile(name, content, content_type=content_type)


class TestAttaching:
    def test_two_pages_are_stored_and_listed(self, client, manager, make_item):
        document = a_document(manager, make_item)
        client.force_login(manager)

        client.post(
            f"/documents/{document.pk}/attachments/",
            {"documents": [a_page("permit.png"), a_page("addition.pdf", b"%PDF-1.4\n%", "application/pdf")]},
        )

        stored = DocumentAttachment.objects.filter(document=document)
        assert stored.count() == 2
        assert sorted(stored.values_list("name", flat=True)) == ["addition.pdf", "permit.png"]
        page = client.get(f"/documents/{document.pk}/").content.decode()
        assert "permit.png" in page
        assert "addition.pdf" in page

    def test_the_upload_is_audited(self, client, manager, make_item):
        document = a_document(manager, make_item)
        client.force_login(manager)

        client.post(f"/documents/{document.pk}/attachments/", {"documents": a_page()})

        event = AuditEvent.objects.get(action=AuditEvent.ATTACHMENT_ADDED)
        assert event.entity_id == str(document.pk)
        assert "permit.png" in event.description

    def test_a_page_can_be_attached_after_the_document_was_approved(
        self, client, manager, make_item
    ):
        """The paper often arrives after the goods: the upload is not a booking."""
        document = a_document(manager, make_item)
        assert document.status == StockDocument.APPROVED
        item_before = document.lines.first().item.quantity
        client.force_login(manager)

        client.post(f"/documents/{document.pk}/attachments/", {"documents": a_page()})

        document.refresh_from_db()
        assert document.attachments.count() == 1
        assert document.status == StockDocument.APPROVED
        assert document.lines.first().item.quantity == item_before

    def test_the_site_that_owns_the_document_may_attach(self, client, shop_user, manager, make_item):
        make_item(sku="SKU-1", quantity=10)
        document = stock_documents.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "SKU-1", "quantity": 1, "unit": ""}],
            site=shop_user,
            external_ref="REQ-1",
            created_by=manager,
            source=StockDocument.WEB,
            pending=False,
        )
        client.force_login(shop_user)

        client.post(f"/documents/{document.pk}/attachments/", {"documents": a_page()})

        assert document.attachments.count() == 1

    def test_another_site_cannot_attach(self, client, other_shop_user, manager, shop_user, make_item):
        make_item(sku="SKU-1", quantity=10)
        document = stock_documents.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "SKU-1", "quantity": 1, "unit": ""}],
            site=shop_user,
            external_ref="REQ-1",
            created_by=manager,
            source=StockDocument.WEB,
            pending=False,
        )
        client.force_login(other_shop_user)

        client.post(f"/documents/{document.pk}/attachments/", {"documents": a_page()})

        assert document.attachments.count() == 0


class TestRefusals:
    def test_an_exe_is_refused_and_named(self, client, manager, make_item):
        document = a_document(manager, make_item)
        client.force_login(manager)

        response = client.post(
            f"/documents/{document.pk}/attachments/",
            {"documents": a_page("virus.exe", b"MZ", "application/x-msdownload")},
            follow=True,
        )

        assert document.attachments.count() == 0
        assert "virus.exe" in response.content.decode()

    def test_a_page_over_the_limit_is_refused(self, client, manager, make_item, monkeypatch):
        document = a_document(manager, make_item)
        client.force_login(manager)
        monkeypatch.setattr(DocumentAttachment, "MAX_BYTES", 4)

        response = client.post(
            f"/documents/{document.pk}/attachments/",
            {"documents": a_page("big.png", PNG)},
            follow=True,
        )

        assert document.attachments.count() == 0
        assert "big.png" in response.content.decode()

    def test_the_eleventh_page_is_refused(self, client, manager, make_item):
        document = a_document(manager, make_item)
        for index in range(DocumentAttachment.MAX_PER_DOCUMENT):
            DocumentAttachment.objects.create(
                document=document,
                name=f"page{index}.png",
                content_type="image/png",
                size=len(PNG),
                file=PNG,
            )
        client.force_login(manager)

        client.post(f"/documents/{document.pk}/attachments/", {"documents": a_page("extra.png")})

        assert document.attachments.count() == DocumentAttachment.MAX_PER_DOCUMENT

    def test_an_empty_upload_is_refused(self, client, manager, make_item):
        document = a_document(manager, make_item)
        client.force_login(manager)

        client.post(f"/documents/{document.pk}/attachments/", {})

        assert document.attachments.count() == 0


class TestReading:
    def test_the_page_is_served_with_its_own_type(self, client, manager, make_item):
        document = a_document(manager, make_item)
        attachment = DocumentAttachment.objects.create(
            document=document,
            name="permit.png",
            content_type="image/png",
            size=len(PNG),
            file=PNG,
        )
        client.force_login(manager)

        response = client.get(f"/documents/{document.pk}/attachments/{attachment.pk}/")

        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert response.content == PNG

    def test_an_outsider_cannot_read_the_page(self, client, other_shop_user, manager, make_item):
        document = a_document(manager, make_item)
        attachment = DocumentAttachment.objects.create(
            document=document,
            name="permit.png",
            content_type="image/png",
            size=len(PNG),
            file=PNG,
        )
        client.force_login(other_shop_user)

        assert client.get(f"/documents/{document.pk}/attachments/{attachment.pk}/").status_code == 404


class TestRemoving:
    def test_the_manager_removes_a_page_and_it_is_audited(self, client, manager, make_item):
        document = a_document(manager, make_item)
        attachment = DocumentAttachment.objects.create(
            document=document,
            name="wrong.png",
            content_type="image/png",
            size=len(PNG),
            file=PNG,
        )
        client.force_login(manager)

        client.post(f"/documents/{document.pk}/attachments/{attachment.pk}/delete/")

        assert not DocumentAttachment.objects.filter(pk=attachment.pk).exists()
        assert AuditEvent.objects.filter(action=AuditEvent.ATTACHMENT_REMOVED).exists()

    def test_a_site_user_cannot_remove_a_page(self, client, shop_user, manager, make_item):
        make_item(sku="SKU-1", quantity=10)
        document = stock_documents.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "SKU-1", "quantity": 1, "unit": ""}],
            site=shop_user,
            external_ref="REQ-1",
            created_by=manager,
            source=StockDocument.WEB,
            pending=False,
        )
        attachment = DocumentAttachment.objects.create(
            document=document,
            name="permit.png",
            content_type="image/png",
            size=len(PNG),
            file=PNG,
        )
        client.force_login(shop_user)

        client.post(f"/documents/{document.pk}/attachments/{attachment.pk}/delete/")

        assert DocumentAttachment.objects.filter(pk=attachment.pk).exists()

    def test_deleting_the_document_takes_its_pages(self, manager, make_item):
        document = a_document(manager, make_item)
        DocumentAttachment.objects.create(
            document=document,
            name="permit.png",
            content_type="image/png",
            size=len(PNG),
            file=PNG,
        )

        document.delete()

        assert DocumentAttachment.objects.count() == 0


class TestThePaperComesWithTheForm:
    """The operator asked where to upload: on the form he books the goods with."""

    def test_the_addition_form_carries_the_upload(self, client, manager, app_config):
        client.force_login(manager)

        html = client.get("/receipts/").content.decode()

        assert 'name="documents"' in html
        assert 'enctype="multipart/form-data"' in html
        assert "Attached documents" in html

    def test_the_issue_form_carries_the_upload(self, client, manager, app_config):
        client.force_login(manager)

        html = client.get("/issues/").content.decode()

        assert 'name="documents"' in html
        assert "Attached documents" in html

    def test_booking_an_addition_with_its_photo_stores_it(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)

        response = client.post(
            "/receipts/",
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "شركة الأسمنت",
                "reference": "PO-77",
                "receipt_permit_no": "RCV-77",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["2"],
                "documents": a_page("addition.png"),
            },
        )

        document = StockDocument.objects.get(reference="PO-77")
        # The operator lands on the page that holds the paper, not on an empty form.
        assert response["Location"] == f"/documents/{document.pk}/"
        assert DocumentAttachment.objects.filter(document=document).count() == 1

    def test_a_refused_file_does_not_undo_the_booking(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)

        response = client.post(
            "/receipts/",
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "شركة الأسمنت",
                "reference": "PO-78",
                "receipt_permit_no": "RCV-77",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["2"],
                "documents": a_page("virus.exe", b"MZ", "application/x-msdownload"),
            },
            follow=True,
        )

        document = StockDocument.objects.get(reference="PO-78")
        assert document.status == StockDocument.APPROVED
        assert DocumentAttachment.objects.filter(document=document).count() == 0
        assert "virus.exe" in response.content.decode()

    def test_an_issue_books_with_its_request_photo(
        self, client, manager, app_config, make_item, shop_user
    ):
        make_item(sku="SKU-1", quantity=10)
        client.force_login(manager)

        response = client.post(
            "/issues/",
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "site": str(shop_user.pk),
                "external_ref": "REQ-1",
                "representative": "المندوب",
                "location": "بلوك 3",
                "document_date": "2026-11-04",
                "sku": ["SKU-1"],
                "quantity": ["3"],
                "documents": a_page("request.png"),
            },
        )

        document = StockDocument.objects.get(doc_type=StockDocument.SITE_ISSUE)
        assert response["Location"] == f"/documents/{document.pk}/"
        assert DocumentAttachment.objects.filter(document=document).count() == 1
