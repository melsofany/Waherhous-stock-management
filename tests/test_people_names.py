"""The name a person is read by.

The operator's rule: a screen that names somebody shows the person's own name —
«Ahmed Youssef» — and the user name (`LIFEENDY`) is the key he signs in with.
A screen that showed `LIFEENDY` in a table was showing the key instead.
"""

import pytest

from stock_manager import documents as stock_documents
from stock_manager.models import AuditEvent, StockDocument
from stock_manager.people import person_initial, person_label, person_name

pytestmark = pytest.mark.django_db


@pytest.fixture
def named(manager):
    """The operator's own example: the login LIFEENDY, the person Ahmed Youssef."""
    manager.username = "LIFEENDY"
    manager.first_name = "Ahmed"
    manager.last_name = "Youssef"
    manager.save(update_fields=["username", "first_name", "last_name"])
    return manager


def a_receipt(user, make_item, reference="PO-1"):
    make_item(sku="SKU-1", quantity=0)
    return stock_documents.create_document(
        doc_type=StockDocument.PO_RECEIPT,
        lines=[{"sku": "SKU-1", "quantity": 2, "unit": ""}],
        created_by=user,
        source=StockDocument.WEB,
        pending=False,
        counterparty="شركة الأسمنت",
        reference=reference,
        document_date="2026-11-03",
        representative="المستلم",
    )


class TestTheHelper:
    def test_the_name_wins(self, named):
        assert person_name(named) == "Ahmed Youssef"

    def test_the_user_name_is_the_fallback(self, manager):
        assert person_name(manager) == manager.get_username()

    def test_no_account_is_a_dash(self):
        assert person_name(None) == "—"

    def test_a_site_row_is_a_dict_and_still_names_itself(self):
        row = {"id": 3, "username": "LIFEENDY", "name": "Ahmed Youssef"}
        assert person_name(row) == "Ahmed Youssef"
        assert person_name({"id": 3, "username": "LIFEENDY"}) == "LIFEENDY"

    def test_the_account_label_keeps_the_login(self, named):
        assert person_label(named) == f"Ahmed Youssef ({named.get_username()})"

    def test_a_person_without_a_name_has_no_doubled_label(self, manager):
        assert person_label(manager) == manager.get_username()

    def test_the_avatar_letter_is_the_persons(self, named):
        assert person_initial(named) == "A"

    def test_the_account_prints_as_the_person(self, named):
        assert str(named) == "Ahmed Youssef"


class TestTheScreens:
    def test_the_document_names_the_person_who_entered_it(
        self, client, named, make_item
    ):
        document = a_receipt(named, make_item)
        client.force_login(named)

        html = client.get(f"/documents/{document.pk}/").content.decode()

        assert "Ahmed Youssef" in html
        assert named.get_username() not in html

    def test_the_shell_bar_names_the_reader(self, client, named):
        client.force_login(named)

        html = client.get("/stock/").content.decode()

        assert "Ahmed Youssef" in html
        assert named.get_username() not in html

    def test_the_additions_table_names_the_person(
        self, client, named, make_item
    ):
        a_receipt(named, make_item)
        client.force_login(named)

        html = client.get("/receipts/").content.decode()

        assert "Ahmed Youssef" in html
        assert named.get_username() not in html

    def test_the_site_list_names_the_person(
        self, client, named, shop_user, app_config
    ):
        shop_user.first_name = "Mahmoud"
        shop_user.last_name = "Ali"
        shop_user.save(update_fields=["first_name", "last_name"])
        client.force_login(named)

        html = client.get("/issues/").content.decode()

        assert "Mahmoud Ali" in html
        assert ">shop1<" not in html

    def test_the_users_page_states_both(self, client, named, app_config):
        client.force_login(named)

        html = client.get("/users/").content.decode()

        # The accounts table is about accounts: the login stays its own column.
        assert "Ahmed Youssef" in html
        assert named.get_username() in html

    def test_the_audit_log_names_the_person(self, client, named, make_item):
        client.force_login(named)
        a_receipt(named, make_item)

        event = AuditEvent.objects.filter(action=AuditEvent.DOCUMENT_CREATED).first()

        assert event is not None
        assert event.actor_name == "Ahmed Youssef"

    def test_the_issue_report_names_the_person(self, named, make_item, shop_user):
        from datetime import date, timedelta

        from stock_manager import issue_report

        make_item(sku="SKU-1", quantity=10)
        stock_documents.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "SKU-1", "quantity": 2, "unit": ""}],
            created_by=named,
            site=shop_user,
            source=StockDocument.WEB,
            pending=False,
            location="بلوك 3",
            document_date="2026-11-04",
        )

        # The report reads the day the stock moved, not the paper's date.
        today = date.today()
        report = issue_report.build_report(today - timedelta(days=1), today + timedelta(days=1))

        assert report["rows"]
        assert report["rows"][0]["issued_by"] == "Ahmed Youssef"
