"""The paper each kind of issue leaves on.

The operator named three cases and the fields of each: an issue to a site, a
transfer to another project, and a rejection / return to a supplier. The form
used to ask one generic set of questions whatever the case, so the clerk had to
guess where the transfer permit number belonged and the gate's number
(رقم تصريح إذن الخروج) had nowhere to go at all.
"""

import pytest

from stock_manager import document_fields
from stock_manager.models import MobileProfile, StockDocument
from stock_manager.people import app_user_names

pytestmark = pytest.mark.django_db


ISSUE = "/issues/"

SITE_PAPER = {
    "external_ref": "REQ-2026-0101",
    "document_date": "2026-11-20",
    "representative": "المندوب علي",
    "location": "بلوك 3 — الدور الثاني",
}


class TestTheThreeCases:
    def test_a_site_issue_asks_the_operators_own_questions(self):
        names = [field.name for field in document_fields.fields_for(StockDocument.SITE_ISSUE)]

        assert names == [
            "site",
            "external_ref",
            "document_date",
            "representative",
            "handed_by",
            "location",
            "engineer_name",
            "exit_permit_no",
            "notes",
        ]

    def test_a_transfer_out_asks_the_projects_paper(self):
        names = [
            field.name
            for field in document_fields.fields_for(StockDocument.PROJECT_TRANSFER_OUT)
        ]

        assert names == [
            "counterparty",
            "reference",
            "reference_date",
            "handed_by",
            "representative",
            "exit_permit_no",
            "notes",
        ]

    def test_a_supplier_return_asks_the_suppliers_paper(self):
        names = [
            field.name
            for field in document_fields.fields_for(StockDocument.SUPPLIER_RETURN)
        ]

        assert names == [
            "counterparty",
            "reference",
            "handed_by",
            "representative",
            "exit_permit_no",
            "notes",
        ]

    def test_the_released_by_field_is_optional(self):
        field = next(
            field
            for field in document_fields.fields_for(StockDocument.SITE_ISSUE)
            if field.name == "handed_by"
        )

        # The operator: a name typed by hand, or one of the app's users picked.
        assert field.required is False
        assert "app" in str(field.hint)

    def test_the_gate_number_may_be_written_after_saving(self):
        # The document page carries the paper edit, so the promise is kept.
        for doc_type in StockDocument.ISSUE_TYPES:
            field = next(
                field
                for field in document_fields.fields_for(doc_type)
                if field.name == "exit_permit_no"
            )
            assert field.required is False
            assert field.later is True


class TestTheForm:
    def test_the_issue_form_reads_the_spec(self, client, manager, app_config):
        client.force_login(manager)

        page = client.get(ISSUE).content.decode()

        assert "paperFieldsSpec" in page
        assert "exit_permit_no" in page

    def test_the_released_by_field_offers_the_apps_users(
        self, client, manager, app_config
    ):
        from django.contrib.auth.models import User

        worker = User.objects.create_user(
            "warehouse1", password="x", first_name="Hassan", last_name="Fathy"
        )
        MobileProfile.objects.create(user=worker, phone="201000000001")
        client.force_login(manager)

        page = client.get(ISSUE).content.decode()

        assert 'id="appUserOptions"' in page
        assert "Hassan Fathy" in page
        assert "Hassan Fathy" in app_user_names()

    def test_an_account_without_the_app_is_not_offered(self, manager, app_config):
        assert manager.get_username() not in app_user_names()


class TestBooking:
    def test_a_site_issue_keeps_the_whole_paper(
        self, client, manager, shop_user, make_item
    ):
        item = make_item(sku="SKU-1", quantity=20, unit="قطعة")
        client.force_login(manager)

        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "site": str(shop_user.pk),
                "handed_by": "Hassan Fathy",
                "engineer_name": "م. سارة",
                "exit_permit_no": "GATE-7788",
                "notes": "صرف أسمنت",
                "sku": ["SKU-1"],
                "quantity": ["7"],
                **SITE_PAPER,
            },
        )

        document = StockDocument.objects.get()
        assert document.external_ref == "REQ-2026-0101"
        assert str(document.document_date) == "2026-11-20"
        assert document.representative == "المندوب علي"
        assert document.handed_by == "Hassan Fathy"
        assert document.location == "بلوك 3 — الدور الثاني"
        assert document.engineer_name == "م. سارة"
        assert document.exit_permit_no == "GATE-7788"
        item.refresh_from_db()
        assert item.quantity == 13

    def test_a_transfer_out_keeps_the_project_and_the_gate_number(
        self, client, manager, make_item
    ):
        item = make_item(sku="SKU-1", quantity=10)
        client.force_login(manager)

        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.PROJECT_TRANSFER_OUT,
                "counterparty": "مشروع العلمين",
                "reference": "TR-2026-0202",
                "reference_date": "2026-11-21",
                "handed_by": "حسن فتحي",
                "representative": "مندوب العلمين",
                "exit_permit_no": "GATE-9900",
                "sku": ["SKU-1"],
                "quantity": ["4"],
            },
        )

        document = StockDocument.objects.get()
        assert document.counterparty == "مشروع العلمين"
        assert document.reference == "TR-2026-0202"
        assert str(document.reference_date) == "2026-11-21"
        assert document.exit_permit_no == "GATE-9900"
        item.refresh_from_db()
        assert item.quantity == 6

    def test_a_supplier_return_keeps_the_supplier_and_the_po(
        self, client, manager, make_item
    ):
        item = make_item(sku="SKU-1", quantity=10)
        client.force_login(manager)

        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.SUPPLIER_RETURN,
                "counterparty": "الأسمنت المصرية",
                "reference": "PO-2026-0303",
                "handed_by": "حسن فتحي",
                "representative": "مندوب المورد",
                "exit_permit_no": "GATE-9911",
                "sku": ["SKU-1"],
                "quantity": ["2"],
            },
        )

        document = StockDocument.objects.get()
        assert document.counterparty == "الأسمنت المصرية"
        assert document.reference == "PO-2026-0303"
        assert document.exit_permit_no == "GATE-9911"
        item.refresh_from_db()
        assert item.quantity == 8


class TestTheRefusal:
    def test_an_issue_without_its_request_number_is_refused_in_arabic(
        self, client, manager, shop_user, make_item, settings
    ):
        make_item(sku="SKU-1", quantity=20)
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        response = client.post(
            ISSUE,
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "site": str(shop_user.pk),
                "sku": ["SKU-1"],
                "quantity": ["1"],
            },
            follow=True,
        )

        assert StockDocument.objects.count() == 0
        assert "رقم طلب الصرف" in response.content.decode()

    def test_a_transfer_without_the_project_is_refused(self):
        from django.utils import translation

        with translation.override("en"):
            with pytest.raises(document_fields.PaperError) as refused:
                document_fields.validate(
                    StockDocument.PROJECT_TRANSFER_OUT,
                    {"reference": "TR-1", "reference_date": "2026-11-01"},
                )

            assert "Project transferred to" in str(refused.value)


class TestTheDocumentPage:
    def test_the_page_labels_the_paper_the_way_its_type_does(
        self, client, manager, shop_user, make_item, settings
    ):
        shop_user.first_name = "Mahmoud"
        shop_user.last_name = "Ali"
        shop_user.save(update_fields=["first_name", "last_name"])
        make_item(sku="SKU-1", quantity=20)
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "site": str(shop_user.pk),
                "handed_by": "Hassan Fathy",
                "engineer_name": "م. سارة",
                "exit_permit_no": "GATE-7788",
                "sku": ["SKU-1"],
                "quantity": ["2"],
                **SITE_PAPER,
            },
        )
        document = StockDocument.objects.get()

        page = client.get(f"/documents/{document.pk}/").content.decode()

        for label in (
            "رقم طلب الصرف",
            "تاريخ الطلب",
            "المستلم / المندوب",
            "القائم بالصرف",
            "مكان الاستخدام أو التركيب",
            "المهندس القائم بالتوقيع",
            "رقم توقيع إذن الخروج",
        ):
            assert label in page, label
        assert "GATE-7788" in page
        # The site is the person, not the login.
        assert "Mahmoud Ali" in page
        assert f'>{shop_user.get_username()}<' not in page

    def test_a_transfer_names_the_project_not_a_supplier(
        self, client, manager, make_item, settings
    ):
        make_item(sku="SKU-1", quantity=10)
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.PROJECT_TRANSFER_OUT,
                "counterparty": "مشروع العلمين",
                "reference": "TR-2026-0202",
                "reference_date": "2026-11-21",
                "handed_by": "حسن فتحي",
                "representative": "مندوب العلمين",
                "sku": ["SKU-1"],
                "quantity": ["1"],
            },
        )
        document = StockDocument.objects.get()

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert "المشروع المحوّل له" in page
        # The generic twin is not printed beside the type's own label.
        assert "المورد / المشروع الآخر" not in page


    def test_the_page_reads_the_paper_in_the_forms_order(
        self, manager, shop_user, make_item
    ):
        from datetime import date

        make_item(sku="SKU-1", quantity=20)
        document = StockDocument.objects.create(
            doc_type=StockDocument.SITE_ISSUE,
            direction=StockDocument.OUT,
            site=shop_user,
            external_ref="REQ-ORDER-1",
            document_date=date(2026, 11, 20),
            representative="المندوب",
            handed_by="Hassan Fathy",
            location="بلوك 3",
            engineer_name="م. سارة",
            exit_permit_no="GATE-1",
            created_by=manager,
        )

        names = [row["name"] for row in document_fields.paper_rows(document)]

        # The request number is the page's own first row (it is the document's
        # number); the rest follow the order of the form that filled them.
        assert names == [
            "site",
            "document_date",
            "representative",
            "handed_by",
            "location",
            "engineer_name",
            "exit_permit_no",
        ]


class TestThePaperAfterSaving:
    def test_a_page_can_be_attached_to_a_booked_issue(
        self, client, manager, shop_user, make_item, settings
    ):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from stock_manager.models import DocumentAttachment

        make_item(sku="SKU-1", quantity=20)
        client.force_login(manager)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "site": str(shop_user.pk),
                "sku": ["SKU-1"],
                "quantity": ["1"],
                **SITE_PAPER,
            },
        )
        document = StockDocument.objects.get()

        page = client.get(f"/documents/{document.pk}/").content.decode()
        assert "المستندات المرفقة" in page

        client.post(
            f"/documents/{document.pk}/attachments/",
            {
                "documents": SimpleUploadedFile(
                    "gate.png", b"\x89PNG\r\n\x1a\n" + b"0" * 32, content_type="image/png"
                )
            },
        )

        assert DocumentAttachment.objects.filter(document=document).count() == 1


class TestCorrectingThePaper:
    """The gate's number is written when the truck leaves, after the filing."""

    def _booked_issue(self, client, manager, shop_user, make_item, **paper):
        make_item(sku="SKU-1", quantity=20)
        client.force_login(manager)
        client.post(
            ISSUE,
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "site": str(shop_user.pk),
                "sku": ["SKU-1"],
                "quantity": ["3"],
                **SITE_PAPER,
                **paper,
            },
        )
        return StockDocument.objects.get()

    def test_the_gate_number_is_written_after_saving(
        self, client, manager, shop_user, make_item, settings
    ):
        document = self._booked_issue(client, manager, shop_user, make_item)
        assert document.exit_permit_no == ""
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        client.post(
            f"/documents/{document.pk}/paper/",
            {**SITE_PAPER, "exit_permit_no": "GATE-9000", "handed_by": "Hassan Fathy"},
        )

        document.refresh_from_db()
        assert document.exit_permit_no == "GATE-9000"
        assert document.handed_by == "Hassan Fathy"
        # The paper changed; nothing else did.
        assert document.lines.count() == 1
        assert document.total_quantity == 3
        item = document.lines.get().item
        assert item.quantity == 17

    def test_the_change_is_on_the_audit_trail(
        self, client, manager, shop_user, make_item
    ):
        from stock_manager.models import AuditEvent

        document = self._booked_issue(client, manager, shop_user, make_item)

        client.post(f"/documents/{document.pk}/paper/", {**SITE_PAPER, "exit_permit_no": "G-1"})

        event = AuditEvent.objects.filter(action=AuditEvent.DOCUMENT_EDITED).first()
        assert event is not None
        assert document.number in event.description
        assert "exit_permit_no" in event.description

    def test_the_form_opens_with_what_the_document_says(
        self, client, manager, shop_user, make_item
    ):
        document = self._booked_issue(
            client, manager, shop_user, make_item, exit_permit_no="GATE-1"
        )

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert f'action="/documents/{document.pk}/paper/"' in page
        assert 'value="GATE-1"' in page
        assert 'value="REQ-2026-0101"' in page
        assert 'value="2026-11-20"' in page

    def test_a_site_user_cannot_change_the_paper(
        self, client, manager, shop_user, make_item
    ):
        document = self._booked_issue(client, manager, shop_user, make_item)
        client.force_login(shop_user)

        client.post(f"/documents/{document.pk}/paper/", {**SITE_PAPER, "exit_permit_no": "X"})

        document.refresh_from_db()
        assert document.exit_permit_no == ""

    def test_the_site_user_does_not_see_the_form(
        self, client, manager, shop_user, make_item
    ):
        document = self._booked_issue(client, manager, shop_user, make_item)
        client.force_login(shop_user)

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert f'action="/documents/{document.pk}/paper/"' not in page

    def test_a_required_field_cannot_be_blanked(
        self, client, manager, shop_user, make_item, settings
    ):
        document = self._booked_issue(client, manager, shop_user, make_item)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        response = client.post(
            f"/documents/{document.pk}/paper/",
            {**SITE_PAPER, "external_ref": "", "exit_permit_no": "GATE-2"},
            follow=True,
        )

        document.refresh_from_db()
        assert document.external_ref == "REQ-2026-0101"
        assert document.exit_permit_no == ""
        assert "رقم طلب الصرف" in response.content.decode()

    def test_the_number_of_another_document_is_refused(
        self, client, manager, shop_user, make_item, settings
    ):
        document = self._booked_issue(client, manager, shop_user, make_item)
        other = StockDocument.objects.create(
            doc_type=StockDocument.SITE_ISSUE,
            direction=StockDocument.OUT,
            external_ref="REQ-OTHER",
            created_by=manager,
        )
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        response = client.post(
            f"/documents/{document.pk}/paper/",
            {**SITE_PAPER, "external_ref": "REQ-OTHER"},
            follow=True,
        )

        document.refresh_from_db()
        assert document.external_ref == "REQ-2026-0101"
        assert other.number in response.content.decode()

    def test_a_document_posted_to_oracle_is_closed_to_correction(
        self, client, manager, shop_user, make_item
    ):
        from django.utils import timezone

        document = self._booked_issue(client, manager, shop_user, make_item)
        StockDocument.objects.filter(pk=document.pk).update(oracle_posted_at=timezone.now())

        page = client.get(f"/documents/{document.pk}/").content.decode()
        assert f'action="/documents/{document.pk}/paper/"' not in page

        client.post(f"/documents/{document.pk}/paper/", {**SITE_PAPER, "exit_permit_no": "X"})
        document.refresh_from_db()
        assert document.exit_permit_no == ""

    def test_the_page_prints_no_template_comment(
        self, client, manager, shop_user, make_item
    ):
        # A multi-line `{# … #}` is not a comment in Django: it is printed. The
        # page must not show the note that explains the card.
        document = self._booked_issue(client, manager, shop_user, make_item)

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert "{#" not in page
        assert "correctable" not in page

    def test_a_type_without_its_own_paper_has_no_form(
        self, client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=10)
        document = StockDocument.objects.create(
            doc_type=StockDocument.CORRECTION_OUT,
            direction=StockDocument.OUT,
            created_by=manager,
        )
        client.force_login(manager)

        page = client.get(f"/documents/{document.pk}/").content.decode()

        assert f'action="/documents/{document.pk}/paper/"' not in page
