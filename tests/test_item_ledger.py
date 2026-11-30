"""The movement record of one item: every addition, issue and spending line,
with the numbers of its papers."""

from decimal import Decimal

import pytest

from stock_manager import documents as service
from stock_manager import ledger, spending
from stock_manager.models import DocumentPermit, GoodsReceipt, IssueVoucher, StockDocument, StockDocumentLine

pytestmark = pytest.mark.django_db


@pytest.fixture
def pipe(make_item):
    item = make_item(sku="PIPE-1", description="Steel pipe", quantity=0, unit="متر")
    item.arabic_name = "ماسورة حديد"
    item.save()
    return item


@pytest.fixture
def history(manager, pipe, shop_user):
    """An addition, an issue with its permit, voucher and sheet, a pending issue, a PO receipt."""
    addition = service.create_document(
        doc_type=StockDocument.PO_RECEIPT,
        lines=[{"sku": "PIPE-1", "quantity": 10, "arabic_name": "ماسورة حديد"}],
        counterparty="Elsewedy",
        reference="PO-2026-500",
        created_by=manager,
    )
    issue = service.create_document(
        doc_type=StockDocument.SITE_ISSUE,
        lines=[{"sku": "PIPE-1", "quantity": 4}],
        site=shop_user,
        created_by=manager,
    )
    line = issue.lines.get()
    # A sheet collects lines that have no permit or voucher yet; the paper
    # numbers are written on the line afterwards, as the office does.
    sheet = spending.create_sheet(line_ids=[line.pk], user=manager)
    line.refresh_from_db()  # the sheet was written on the row after the read
    line.permit = DocumentPermit.objects.create(document=issue, permit_no="050340604")
    line.voucher = IssueVoucher.objects.create(number="V-77")
    line.save()
    pending = service.create_document(
        doc_type=StockDocument.SITE_ISSUE,
        lines=[{"sku": "PIPE-1", "quantity": 2}],
        site=shop_user,
        created_by=manager,
        pending=True,
    )
    receipt = GoodsReceipt.objects.create(po_number="PO-2026-501", supplier="Pipes Co")
    receipt.lines.create(item=pipe, sku="PIPE-1", description="Steel pipe", quantity=1, unit="متر")
    return {"addition": addition, "issue": issue, "sheet": sheet, "pending": pending, "receipt": receipt}


class TestMovements:
    def test_every_kind_is_listed_with_its_paper_numbers(self, pipe, history):
        movements = ledger.item_movements(pipe)

        numbers = {m.number for m in movements}
        assert history["addition"].number in numbers
        assert history["issue"].number in numbers
        assert history["pending"].number in numbers
        assert "PO PO-2026-501" in numbers
        issue = next(m for m in movements if m.number == history["issue"].number)
        assert issue.permit_no == "050340604"
        assert issue.voucher_no == "V-77"
        assert issue.sheet_no == history["sheet"].number
        assert issue.applied is True

    def test_a_pending_document_is_listed_but_not_counted(self, pipe, history):
        movements = ledger.item_movements(pipe)
        pending = next(m for m in movements if m.number == history["pending"].number)

        assert pending.applied is False
        totals = ledger.totals(movements)
        assert totals["in"] == Decimal("11")
        assert totals["out"] == Decimal("4")

    def test_the_dates_are_present(self, pipe, history):
        movements = ledger.item_movements(pipe)

        assert all(m.day is not None for m in movements)

    def test_another_item_has_no_movements(self, make_item, history):
        other = make_item(sku="OTHER-1", quantity=0, unit="متر")

        assert ledger.item_movements(other) == []


class TestPage:
    def test_warehouse_staff_see_the_record_with_its_numbers(self, client, manager, pipe, history):
        client.force_login(manager)

        response = client.get("/stock/ledger/", {"q": "PIPE-1"})
        html = response.content.decode()

        assert response.status_code == 200
        assert 'id="ledgerRows"' in html
        assert history["issue"].number in html
        assert "050340604" in html
        assert "V-77" in html
        assert history["sheet"].number in html

    def test_a_search_by_arabic_name_lists_the_matches(self, client, manager, pipe, history, make_item):
        other = make_item(sku="PIPE-2", description="Plastic pipe", quantity=0, unit="متر")
        other.arabic_name = "ماسورة بلاستيك"
        other.save()
        client.force_login(manager)

        response = client.get("/stock/ledger/", {"q": "ماسورة"})
        html = response.content.decode()

        assert 'id="ledgerMatches"' in html
        assert 'id="ledgerRows"' not in html

    def test_an_unknown_code_says_nothing_matches(self, client, manager, pipe):
        client.force_login(manager)

        response = client.get("/stock/ledger/", {"q": "NOPE-9"})

        assert response.status_code == 200
        assert "ledgerRows" not in response.content.decode()

    def test_site_users_cannot_open_the_record(self, client, shop_user, pipe, history):
        client.force_login(shop_user)

        response = client.get("/stock/ledger/", {"q": "PIPE-1"})

        assert response.status_code == 302
        assert response["Location"] == "/"
