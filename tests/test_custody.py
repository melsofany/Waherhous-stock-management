"""Custody (عهدة): long-life items leave as a handover, not as an issue.

The stock arithmetic is checked on the actual Item row, and the two promises
the operator cares about are pinned: a custody item cannot be issued as
consumption, and a return puts the quantity back on the shelf.
"""

from datetime import date

import pytest

from stock_manager import custody, documents, issue_report, reconciliation
from stock_manager.models import (
    AuditEvent,
    CustodyHandover,
    CustodyReturn,
    StockDocument,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def laptop(make_item):
    return make_item(
        sku="LAP-1", description="Laptop", quantity=10, unit="PCS", is_custody=True
    )


NATIONAL_ID = "29001011201234"


def hand_over(laptop, *, quantity=2, holder="Eng. Ali", **kwargs):
    kwargs.setdefault("holder_national_id", NATIONAL_ID)
    return custody.handover(
        item=laptop, quantity=quantity, holder_name=holder, **kwargs
    )


class TestHandover:
    def test_a_handover_deducts_the_shelf_and_records_the_holder(self, laptop, manager):
        row = custody.handover(
            item=laptop,
            quantity=2,
            holder_name="Eng. Ali",
            holder_national_id=NATIONAL_ID,
            paper_no="CUS-9001",
            user=manager,
        )

        laptop.refresh_from_db()
        assert laptop.quantity == 8
        assert row.quantity_held == 2
        assert row.holder_name == "Eng. Ali"
        assert row.document.doc_type == StockDocument.CUSTODY_OUT
        assert row.document.status == StockDocument.APPROVED
        assert row.document.external_ref == "CUS-9001"
        assert AuditEvent.objects.filter(action=AuditEvent.CUSTODY_HANDED).exists()

    def test_a_non_custody_item_is_refused(self, make_item):
        item = make_item(sku="WIDGET-1", quantity=5)
        with pytest.raises(custody.CustodyError):
            custody.handover(
                item=item,
                quantity=1,
                holder_name="Eng. Ali",
                holder_national_id=NATIONAL_ID,
            )
        item.refresh_from_db()
        assert item.quantity == 5
        assert StockDocument.objects.count() == 0

    def test_a_handover_needs_a_holder(self, laptop):
        with pytest.raises(custody.CustodyError):
            custody.handover(
                item=laptop,
                quantity=1,
                holder_name="  ",
                holder_national_id=NATIONAL_ID,
            )
        laptop.refresh_from_db()
        assert laptop.quantity == 10

    def test_a_handover_needs_the_holder_national_id(self, laptop):
        with pytest.raises(custody.CustodyError) as exc:
            custody.handover(item=laptop, quantity=1, holder_name="Eng. Ali")
        assert "national ID" in str(exc.value)
        laptop.refresh_from_db()
        assert laptop.quantity == 10
        assert StockDocument.objects.count() == 0

    def test_the_national_id_must_be_fourteen_digits(self, laptop):
        with pytest.raises(custody.CustodyError) as exc:
            custody.handover(
                item=laptop,
                quantity=1,
                holder_name="Eng. Ali",
                holder_national_id="2900101120",
            )
        assert "14" in str(exc.value)
        assert CustodyHandover.objects.count() == 0

    def test_the_national_id_is_stored_as_digits(self, laptop):
        spaced = hand_over(laptop, quantity=1, holder_national_id="290-0101 1201234")
        arabic = hand_over(laptop, quantity=1, holder_national_id="٢٩٠٠١٠١١٢٠١٢٣٤")

        assert spaced.national_id == NATIONAL_ID
        assert arabic.national_id == NATIONAL_ID

    def test_a_handover_cannot_exceed_the_shelf(self, laptop):
        with pytest.raises(documents.DocumentError):
            custody.handover(
                item=laptop,
                quantity=11,
                holder_name="Eng. Ali",
                holder_national_id=NATIONAL_ID,
            )
        laptop.refresh_from_db()
        assert laptop.quantity == 10

    def test_a_paper_number_is_booked_once(self, laptop):
        hand_over(laptop, quantity=1, paper_no="CUS-1")
        with pytest.raises(documents.DocumentError):
            hand_over(laptop, quantity=1, paper_no="CUS-1")
        laptop.refresh_from_db()
        assert laptop.quantity == 9

    def test_the_holder_and_the_site_are_kept(self, laptop, shop_user):
        row = hand_over(laptop, site=shop_user)
        assert row.site_id == shop_user.pk
        assert row.site.username == "shop1"


class TestReturn:
    def test_a_return_puts_the_quantity_back(self, laptop, manager):
        row = hand_over(laptop, quantity=2)
        custody.return_custody(handover=row, quantity=1, user=manager)

        laptop.refresh_from_db()
        row.refresh_from_db()
        assert laptop.quantity == 9
        assert row.returned_quantity == 1
        assert row.quantity_held == 1
        assert CustodyReturn.objects.get(handover=row).document.doc_type == (
            StockDocument.CUSTODY_IN
        )
        assert AuditEvent.objects.filter(action=AuditEvent.CUSTODY_RETURNED).exists()

    def test_a_full_return_closes_the_row(self, laptop):
        row = hand_over(laptop, quantity=2)
        custody.return_custody(handover=row, quantity=2)

        laptop.refresh_from_db()
        row.refresh_from_db()
        assert laptop.quantity == 10
        assert row.quantity_held == 0
        assert not row.is_open
        assert list(custody.open_handovers()) == []

    def test_an_over_return_is_refused(self, laptop):
        row = hand_over(laptop, quantity=2)
        with pytest.raises(custody.CustodyError):
            custody.return_custody(handover=row, quantity=3)
        laptop.refresh_from_db()
        assert laptop.quantity == 8
        assert CustodyReturn.objects.count() == 0

    def test_a_return_must_be_positive(self, laptop):
        row = hand_over(laptop, quantity=2)
        with pytest.raises(custody.CustodyError):
            custody.return_custody(handover=row, quantity=0)


class TestCatalogue:
    def test_an_item_is_marked_and_unmarked(self, make_item, manager):
        item = make_item(sku="TOOL-1")
        custody.set_custody(item, True, manager)
        item.refresh_from_db()
        assert item.is_custody is True

        custody.set_custody(item, False, manager)
        item.refresh_from_db()
        assert item.is_custody is False

    def test_a_held_item_cannot_lose_the_mark(self, laptop):
        hand_over(laptop, quantity=1)
        with pytest.raises(custody.CustodyError):
            custody.set_custody(laptop, False)
        laptop.refresh_from_db()
        assert laptop.is_custody is True

    def test_the_page_saves_the_ticked_rows(self, make_item, client, manager):
        item = make_item(sku="TOOL-2")
        client.force_login(manager)

        client.post(
            "/custody/",
            {"action": "catalogue", "item_0": item.pk, "custody_0": "on"},
        )

        item.refresh_from_db()
        assert item.is_custody is True

    def test_a_site_user_cannot_mark_items(self, make_item, client, shop_user):
        item = make_item(sku="TOOL-3")
        client.force_login(shop_user)

        client.post(
            "/custody/",
            {"action": "catalogue", "item_0": item.pk, "custody_0": "on"},
        )

        item.refresh_from_db()
        assert item.is_custody is False

    def test_the_catalogue_shows_what_is_held(self, laptop):
        hand_over(laptop, quantity=3)
        rows = custody.catalogue("LAP")
        assert rows[0]["held"] == 3

    def test_the_catalogue_lists_items_not_yet_marked(self, make_item):
        make_item(sku="WID-9", description="Widget")
        rows = custody.catalogue("WID-9")
        assert rows and rows[0]["item"].is_custody is False

    def test_the_picker_offers_only_marked_items(self, make_item, laptop):
        make_item(sku="WID-9", description="Widget")
        assert [row["item"].sku for row in custody.custody_items()] == ["LAP-1"]


class TestTheIssuePath:
    def test_a_custody_item_cannot_be_issued_as_consumption(self, laptop):
        with pytest.raises(documents.DocumentError):
            documents.create_document(
                doc_type=StockDocument.SITE_ISSUE,
                lines=[{"sku": laptop.pk, "quantity": 1}],
                location="Site A",
            )
        laptop.refresh_from_db()
        assert laptop.quantity == 10
        assert StockDocument.objects.count() == 0

    def test_the_issues_page_refuses_it_and_moves_nothing(
        self, laptop, client, manager
    ):
        client.force_login(manager)
        response = client.post(
            "/issues/",
            {
                "doc_type": StockDocument.SITE_ISSUE,
                "external_ref": "REQ-5",
                "document_date": "2026-11-01",
                "representative": "المندوب",
                "sku": [laptop.pk],
                "quantity": ["1"],
                "location": "Site A",
            },
            follow=True,
        )

        laptop.refresh_from_db()
        assert laptop.quantity == 10
        assert StockDocument.objects.count() == 0
        assert any(
            "custody" in str(message).lower()
            for message in response.context["messages"]
        )

    def test_the_issue_form_does_not_offer_a_custody_type(self, client, manager):
        client.force_login(manager)
        response = client.get("/issues/")
        assert b"custody_out" not in response.content
        assert b"custody_in" not in response.content

    def test_the_issues_report_does_not_list_custody(self, laptop):
        hand_over(laptop, quantity=1)
        today = date.today()
        report = issue_report.build_report(today, today)
        assert report["rows"] == []

    def test_missing_paperwork_ignores_custody(self, laptop):
        hand_over(laptop, quantity=1)
        assert reconciliation.build_rows() == []


class TestThePage:
    def test_a_manager_sees_the_open_handover(self, laptop, client, manager):
        hand_over(laptop, quantity=2, holder="Eng. Mona")
        client.force_login(manager)
        response = client.get("/custody/")
        assert response.status_code == 200
        assert "Eng. Mona" in response.content.decode()
        assert "LAP-1" in response.content.decode()

    def test_a_site_user_sees_only_their_own_custody(
        self, laptop, client, shop_user, other_shop_user
    ):
        hand_over(laptop, quantity=1, holder="Eng. Mine", site=shop_user)
        hand_over(laptop, quantity=1, holder="Eng. Other", site=other_shop_user)

        client.force_login(shop_user)
        body = client.get("/custody/").content.decode()
        assert "Eng. Mine" in body
        assert "Eng. Other" not in body

    def test_a_site_user_does_not_get_the_forms(self, laptop, client, shop_user):
        client.force_login(shop_user)
        body = client.get("/custody/").content.decode()
        assert "Record the handover" not in body
        assert "Save the catalogue" not in body

    def test_the_receipt_prints_the_holder_and_the_quantity(
        self, laptop, client, manager
    ):
        row = hand_over(laptop, quantity=2, holder="Eng. Mona", paper_no="CUS-77")
        client.force_login(manager)
        response = client.get(f"/custody/{row.pk}/print/")
        body = response.content.decode()
        assert response.status_code == 200
        assert "Eng. Mona" in body
        assert "CUS-77" in body
        assert "LAP-1" in body
        assert NATIONAL_ID in body

    def test_the_open_custody_table_shows_the_national_id(
        self, laptop, client, manager
    ):
        hand_over(laptop, quantity=1, holder="Eng. Mona")
        client.force_login(manager)
        body = client.get("/custody/").content.decode()
        assert NATIONAL_ID in body

    def test_a_stranger_cannot_read_the_receipt(
        self, laptop, client, shop_user, other_shop_user
    ):
        row = hand_over(laptop, quantity=1, site=shop_user)
        client.force_login(other_shop_user)
        assert client.get(f"/custody/{row.pk}/print/").status_code == 404

    def test_the_page_records_a_handover(self, laptop, client, manager):
        client.force_login(manager)
        client.post(
            "/custody/",
            {
                "action": "handover",
                "sku": laptop.pk,
                "quantity": "3",
                "holder_name": "Eng. Omar",
                "national_id": NATIONAL_ID,
                "handed_at": date.today().isoformat(),
            },
        )

        laptop.refresh_from_db()
        assert laptop.quantity == 7
        assert CustodyHandover.objects.get().holder_name == "Eng. Omar"

    def test_the_page_records_a_return(self, laptop, client, manager):
        row = hand_over(laptop, quantity=3)
        client.force_login(manager)
        client.post(
            "/custody/",
            {
                "action": "return",
                "handover": row.pk,
                "quantity": "2",
                "returned_at": date.today().isoformat(),
            },
        )

        laptop.refresh_from_db()
        row.refresh_from_db()
        assert laptop.quantity == 9
        assert row.returned_quantity == 2

    def test_the_page_accepts_the_oracle_code(self, laptop, client, manager):
        client.force_login(manager)
        client.post(
            "/custody/",
            {
                "action": "handover",
                "sku": "LAP-1",
                "quantity": "1",
                "holder_name": "Eng. Omar",
                "national_id": NATIONAL_ID,
            },
        )

        laptop.refresh_from_db()
        assert laptop.quantity == 9
        assert CustodyHandover.objects.count() == 1

    def test_the_confirmation_names_the_code_not_the_id(
        self, laptop, client, manager
    ):
        client.force_login(manager)
        response = client.post(
            "/custody/",
            {
                "action": "handover",
                "sku": "LAP-1",
                "quantity": "1",
                "holder_name": "Eng. Omar",
                "national_id": NATIONAL_ID,
            },
            follow=True,
        )

        assert any(
            "LAP-1" in str(message) for message in response.context["messages"]
        )

    def test_a_bogus_handover_id_does_not_crash_the_page(
        self, laptop, client, manager
    ):
        client.force_login(manager)
        response = client.post(
            "/custody/",
            {"action": "return", "handover": "abc", "quantity": "1"},
            follow=True,
        )

        assert response.status_code == 200
        assert CustodyReturn.objects.count() == 0
