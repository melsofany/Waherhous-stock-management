"""The three ways goods arrive, and the paper each one carries.

The operator's rule: choosing the state of an addition changes the questions the
form asks. A transfer from another project carries a transfer permit and the name
of the keeper who handed the goods over; a supplier delivery carries a purchase
order and the date it was received; a site return carries the place it came back
and its own permit. The permit number and its date may be filled after saving —
the clerk often does not have the paper when the goods are on the shelf.
"""

import json
import re
from datetime import date

import pytest

from stock_manager import document_fields
from stock_manager import documents as stock_documents
from stock_manager.models import StockDocument

pytestmark = pytest.mark.django_db

RECEIPT = "/receipts/"


def spec(page):
    """The specification the page script reads."""
    found = re.search(
        r'<script id="paperFieldsSpec" type="application/json">(.*?)</script>',
        page,
        re.S,
    )
    assert found, "the page does not carry the paper specification"
    return json.loads(found.group(1).replace("\\u0026", "&"))


def labels(entries):
    return [entry["label"] for entry in entries]


class TestTheSpecification:
    def test_a_transfer_asks_for_the_transfer_permit_and_the_keeper(
        self, client, manager, app_config
    ):
        client.force_login(manager)

        fields = spec(client.get(RECEIPT).content.decode())["project_transfer_in"]

        assert labels(fields) == [
            "Project transferred from",
            "Transfer permit number",
            "Transfer permit date",
            "Warehouse keeper who handed it over",
            "Receiver name",
            "Addition permit number",
            "Addition permit date",
            "Notes",
        ]
        assert [f["name"] for f in fields] == [
            "counterparty",
            "reference",
            "reference_date",
            "handed_by",
            "representative",
            "external_ref",
            "permit_date",
            "notes",
        ]

    def test_a_purchase_order_asks_for_the_supplier_and_the_po(
        self, client, manager, app_config
    ):
        client.force_login(manager)

        fields = spec(client.get(RECEIPT).content.decode())["po_receipt"]

        assert labels(fields)[:5] == [
            "Supplier name",
            "Purchase order number (PO)",
            # The store's own paper for the delivery, beside the order number.
            "Receipt permit number",
            "Receipt date",
            "Receiver name",
        ]
        receipt = fields[2]
        assert receipt["required"] is True
        assert "إذن الاستلام" in receipt["hint"]

    def test_every_spec_field_has_an_input_on_the_page(
        self, client, manager, app_config
    ):
        """The script shows the spec's fields, but it can only show an input that
        exists in the template: a spec field with no block is invisible, and the
        server then refuses a document the operator cannot fill."""
        client.force_login(manager)

        page = client.get(RECEIPT).content.decode()

        missing = []
        for doc_type, fields in document_fields.FIELDS_BY_TYPE.items():
            for field in fields:
                if f'data-field="{field.name}"' not in page:
                    missing.append(f"{doc_type}.{field.name}")

        assert missing == []

    def test_a_site_return_asks_for_the_place_and_the_engineer(
        self, client, manager, app_config
    ):
        """«الموقع المرتجع منه» is the place of installation, not a user account."""
        client.force_login(manager)

        fields = spec(client.get(RECEIPT).content.decode())["site_return"]

        assert [f["name"] for f in fields] == [
            "location",
            "site",
            "engineer_name",
            "document_date",
            "external_ref",
            "permit_date",
            "notes",
        ]
        place = fields[0]
        assert place["required"] is True
        assert place["kind"] == "text"
        assert place["label"] == "Returned from — place of installation in the project"
        # A registered site is offered, never demanded: the goods come back from
        # a block or a floor, and a permit typed by hand names it in words.
        assert fields[1]["required"] is False

    def test_the_permit_number_and_its_date_may_be_filled_later(self):
        # Both doors have somewhere to write a number after saving: the addition
        # edit page, and the paper card on a saved document.
        for doc_type in document_fields.FIELDS_BY_TYPE:
            later = {
                field.name for field in document_fields.fields_for(doc_type) if field.later
            }
            assert later, doc_type
            assert {"external_ref", "permit_date", "exit_permit_no"} & later

    def test_the_issues_form_keeps_the_generic_fields(self, client, manager, app_config):
        """An issue carries its own paper, and the generic fields stay as the base."""
        client.force_login(manager)

        page = client.get("/issues/").content.decode()

        assert "paperFieldsSpec" in page
        assert "Purchase order / reference" in page


class TestThePaperIsRequired:
    def test_a_transfer_without_the_project_is_refused_and_named(
        self, client, manager, app_config, make_item, settings
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        response = client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PROJECT_TRANSFER_IN,
                "reference": "TR-1",
                "reference_date": "2026-11-01",
                "handed_by": "أمين المخزن",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["5"],
                "unit": [""],
            },
            follow=True,
        )

        assert StockDocument.objects.count() == 0
        assert "المشروع المحوّل منه" in response.content.decode()

    def test_an_unreadable_permit_date_counts_as_missing(self):
        from django.utils import translation

        with translation.override("en"):
            with pytest.raises(document_fields.PaperError) as refused:
                document_fields.validate(
                    StockDocument.PROJECT_TRANSFER_IN,
                    {
                        "counterparty": "مشروع أ",
                        "reference": "TR-1",
                        "reference_date": "31/11/2026",
                        "handed_by": "أمين",
                        "representative": "مستلم",
                    },
                )

        # A date the browser cannot read is not a date: the paper is incomplete.
        assert "Transfer permit date" in str(refused.value)

    def test_a_site_return_without_a_site_is_refused(
        self, client, manager, app_config, settings
    ):
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        response = client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.SITE_RETURN,
                "engineer_name": "م. أحمد",
                "document_date": "2026-11-02",
                "sku": ["SKU-1"],
                "quantity": ["1"],
            },
            follow=True,
        )

        assert StockDocument.objects.count() == 0
        assert "الموقع المرتجع منه" in response.content.decode()


class TestThePaperIsStored:
    def test_a_transfer_keeps_every_answer_on_the_document(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)

        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PROJECT_TRANSFER_IN,
                "counterparty": "مشروع رأس الحكمة",
                "reference": "TR-2026-11",
                "reference_date": "2026-11-01",
                "handed_by": "أمين مخزن المشروع",
                "representative": "محمد المستلم",
                "sku": ["SKU-1"],
                "quantity": ["7"],
                "unit": [""],
            },
        )

        document = StockDocument.objects.get(doc_type=StockDocument.PROJECT_TRANSFER_IN)
        assert document.counterparty == "مشروع رأس الحكمة"
        assert document.reference == "TR-2026-11"
        assert document.reference_date.isoformat() == "2026-11-01"
        assert document.handed_by == "أمين مخزن المشروع"
        assert document.representative == "محمد المستلم"
        assert document.external_ref is None

    def test_a_purchase_order_books_without_the_addition_permit(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)

        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "شركة الأسمنت",
                "reference": "PO-2026-000123",
                "receipt_permit_no": "RCV-2026-000123",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["3"],
            },
        )

        document = StockDocument.objects.get(doc_type=StockDocument.PO_RECEIPT)
        assert document.reference == "PO-2026-000123"
        assert document.receipt_permit_no == "RCV-2026-000123"
        assert document.document_date.isoformat() == "2026-11-03"
        assert document.external_ref is None

    def test_a_purchase_order_without_the_receipt_permit_is_refused_in_arabic(
        self, client, manager, app_config, make_item, settings
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        response = client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "شركة الأسمنت",
                "reference": "PO-2026-000123",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["3"],
            },
            follow=True,
        )

        assert StockDocument.objects.count() == 0
        assert "رقم إذن الاستلام" in response.content.decode()

    def test_the_receipt_permit_is_written_on_the_document_page(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)
        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "شركة الأسمنت",
                "reference": "PO-2026-000123",
                "receipt_permit_no": "RCV-2026-000123",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["3"],
            },
        )
        document = StockDocument.objects.get(doc_type=StockDocument.PO_RECEIPT)

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert "RCV-2026-000123" in page
        assert "PO-2026-000123" in page
        # The addition permit is a different number and stays empty here.
        assert document.external_ref is None

    def test_the_receipt_permit_is_filled_from_the_edit_page(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)
        document = stock_documents.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 2, "unit": ""}],
            counterparty="شركة الأسمنت",
            reference="PO-2026-000123",
            document_date=date(2026, 11, 3),
            representative="المستلم",
            created_by=manager,
        )

        client.post(
            f"/documents/{document.pk}/edit/",
            {
                "counterparty": "شركة الأسمنت",
                "reference": "PO-2026-000123",
                "receipt_permit_no": "RCV-LATE",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "notes": "",
            },
        )

        document.refresh_from_db()
        assert document.receipt_permit_no == "RCV-LATE"

    def test_the_addition_permit_is_filled_later_from_the_edit_page(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)
        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "شركة الأسمنت",
                "reference": "PO-2026-000123",
                "receipt_permit_no": "RCV-1",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": ["SKU-1"],
                "quantity": ["3"],
            },
        )
        document = StockDocument.objects.get(doc_type=StockDocument.PO_RECEIPT)

        client.post(
            f"/documents/{document.pk}/edit/",
            {
                "counterparty": "شركة الأسمنت",
                "reference": "PO-2026-000123",
                "receipt_permit_no": "RCV-1",
                "external_ref": "ADD-556",
                "permit_date": "2026-11-05",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "notes": "",
            },
        )

        document.refresh_from_db()
        assert document.external_ref == "ADD-556"
        assert document.permit_date.isoformat() == "2026-11-05"

    def test_a_site_return_keeps_its_place_and_its_engineer(
        self, client, manager, app_config, make_item
    ):
        """No user account is needed: the place is typed, and the stock comes back."""
        item = make_item(sku="SKU-1", quantity=5)
        client.force_login(manager)

        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.SITE_RETURN,
                "location": "مشروع العلمين / بلوك 3 / الدور الثاني",
                "engineer_name": "م. سامي",
                "document_date": "2026-11-20",
                "external_ref": "RET-12",
                "permit_date": "2026-11-21",
                "sku": ["SKU-1"],
                "quantity": ["2"],
            },
        )

        document = StockDocument.objects.get(doc_type=StockDocument.SITE_RETURN)
        assert document.location == "مشروع العلمين / بلوك 3 / الدور الثاني"
        assert document.site_id is None
        assert document.engineer_name == "م. سامي"
        assert document.document_date.isoformat() == "2026-11-20"
        assert document.external_ref == "RET-12"
        assert document.permit_date.isoformat() == "2026-11-21"
        item.refresh_from_db()
        assert item.quantity == 7

    def test_a_registered_site_still_takes_the_quantity_off_its_total(
        self, client, manager, shop_user, app_config, make_item
    ):
        """The optional site is what moves «مصروفات المواقع», and it still does."""
        from stock_manager.models import ShopItem

        item = make_item(sku="SKU-1", quantity=5)
        site_item = ShopItem.objects.create(shop_user=shop_user, item=item, quantity=3)
        client.force_login(manager)

        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.SITE_RETURN,
                "location": "بلوك 3",
                "site": str(shop_user.pk),
                "engineer_name": "م. سامي",
                "document_date": "2026-11-20",
                "sku": ["SKU-1"],
                "quantity": ["2"],
            },
        )

        document = StockDocument.objects.get(doc_type=StockDocument.SITE_RETURN)
        assert document.site_id == shop_user.pk
        site_item.refresh_from_db()
        assert site_item.quantity == 1
        item.refresh_from_db()
        assert item.quantity == 7

    def test_the_document_page_shows_the_place_with_the_returns_words(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=5)
        client.force_login(manager)
        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.SITE_RETURN,
                "location": "بلوك 3",
                "engineer_name": "م. سامي",
                "document_date": "2026-11-20",
                "sku": ["SKU-1"],
                "quantity": ["1"],
            },
        )
        document = StockDocument.objects.get(doc_type=StockDocument.SITE_RETURN)

        html = client.get(f"/documents/{document.pk}/").content.decode()

        assert "Returned from — place of installation in the project" in html
        assert "بلوك 3" in html
        assert "Engineer who returned it" in html

    def test_the_document_page_shows_the_paper(
        self, client, manager, app_config, make_item
    ):
        make_item(sku="SKU-1", quantity=0)
        client.force_login(manager)
        client.post(
            RECEIPT,
            {
                "doc_type": StockDocument.PROJECT_TRANSFER_IN,
                "counterparty": "مشروع أ",
                "reference": "TR-1",
                "reference_date": "2026-11-01",
                "handed_by": "أمين أ",
                "representative": "مستلم أ",
                "sku": ["SKU-1"],
                "quantity": ["2"],
            },
        )
        document = StockDocument.objects.get(doc_type=StockDocument.PROJECT_TRANSFER_IN)

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert "TR-1" in page
        assert "2026-11-01" in page
        assert "أمين أ" in page
        assert "مستلم أ" in page


class TestTheArabicForm:
    def test_the_arabic_page_names_each_field_in_arabic(self, client, manager, app_config, settings):
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        fields = spec(client.get(RECEIPT).content.decode())["project_transfer_in"]

        assert labels(fields)[:5] == [
            "المشروع المحوّل منه",
            "رقم إذن التحويل",
            "تاريخ إذن التحويل",
            "أمين المخزن القائم بالتحويل",
            "اسم المستلم",
        ]
