"""The item record as a workbook: the same movements the page lists.

The operator asked for the item's record — every addition and issue with its
paper numbers — and for it to come out as an Excel sheet. The sheet reads
`ledger.item_movements`, so a download cannot disagree with the page.
"""

from io import BytesIO

import pytest
from openpyxl import load_workbook

from stock_manager import ledger, ledger_export

pytestmark = pytest.mark.django_db

HEADER_ROW = 5
FIRST_ROW = HEADER_ROW + 1


@pytest.fixture
def pipe(make_item):
    item = make_item(sku="PIPE-1", description="Steel pipe", quantity=0, unit="متر")
    item.arabic_name = "ماسورة حديد"
    item.save()
    return item


@pytest.fixture
def history(manager, pipe, shop_user):
    from stock_manager import documents as service

    addition = service.create_document(
        doc_type=service.StockDocument.PO_RECEIPT,
        lines=[{"sku": "PIPE-1", "quantity": 10}],
        counterparty="Elsewedy",
        reference="PO-2026-500",
        created_by=manager,
    )
    issue = service.create_document(
        doc_type=service.StockDocument.SITE_ISSUE,
        lines=[{"sku": "PIPE-1", "quantity": 4}],
        site=shop_user,
        created_by=manager,
    )
    return {"addition": addition, "issue": issue}


def _sheet(item):
    return load_workbook(BytesIO(ledger_export.workbook_bytes(item))).active


class TestTheSheet:
    def test_one_row_per_movement_with_both_directions(self, pipe, history):
        sheet = _sheet(pipe)

        numbers = [sheet.cell(row=FIRST_ROW + i, column=2).value for i in range(2)]
        directions = [sheet.cell(row=FIRST_ROW + i, column=4).value for i in range(2)]
        quantities = [sheet.cell(row=FIRST_ROW + i, column=5).value for i in range(2)]

        assert sorted(numbers) == sorted(
            [history["addition"].number, history["issue"].number]
        )
        assert sorted(directions) == sorted(["وارد", "صادر"])
        assert sorted(quantities) == [4, 10]

    def test_the_headers_name_the_papers_the_operator_holds(
        self, pipe, history
    ):
        sheet = _sheet(pipe)

        headers = [sheet.cell(row=HEADER_ROW, column=c).value for c in range(1, 13)]

        assert headers == [
            "التاريخ",
            "رقم المستند",
            "النوع",
            "وارد / صادر",
            "الكمية",
            "الوحدة",
            "بالوحدة المخزنية",
            "إذن صرف الشركة",
            "إذن الصرف",
            "ورقة الصرف",
            "الطرف",
            "الحالة",
        ]

    def test_the_item_identity_is_on_the_sheet(self, pipe, history):
        sheet = _sheet(pipe)

        identity = sheet["A3"].value

        assert "PIPE-1" in identity
        assert "Steel pipe" in identity
        assert "ماسورة حديد" in identity
        assert "متر" in identity

    def test_the_totals_are_the_pages_totals(self, pipe, history):
        sheet = _sheet(pipe)
        summary = ledger.totals(ledger.item_movements(pipe))
        totals_row = FIRST_ROW + 2 + 1

        labels = [sheet.cell(row=totals_row + i, column=1).value for i in range(3)]
        values = [sheet.cell(row=totals_row + i, column=5).value for i in range(3)]

        assert labels[0].startswith("إجمالي الوارد")
        assert labels[1].startswith("إجمالي الصادر")
        assert labels[2] == "الرصيد الحالي"
        assert values == [int(summary["in"]), int(summary["out"]), pipe.quantity]

    def test_the_kind_and_the_status_are_arabic_on_the_arabic_sheet(
        self, pipe, history
    ):
        """A label stored as a plain string stays English whatever the page."""
        import re

        from django.utils import translation

        with translation.override("ar"):
            sheet = _sheet(pipe)

        kinds = [sheet.cell(row=FIRST_ROW + i, column=3).value for i in range(2)]
        statuses = [sheet.cell(row=FIRST_ROW + i, column=12).value for i in range(2)]

        assert all(not re.search(r"[A-Za-z]", text) for text in kinds), kinds
        assert all(not re.search(r"[A-Za-z]", text) for text in statuses), statuses

    def test_the_sheet_is_rtl_and_prints_landscape(self, pipe, history):
        sheet = _sheet(pipe)

        assert sheet.sheet_view.rightToLeft is True
        assert sheet.page_setup.orientation == "landscape"
        assert sheet.freeze_panes == f"A{FIRST_ROW}"

    def test_a_description_cannot_become_a_formula(self, make_item):
        item = make_item(sku="X-1", description="=cmd|' /C calc'!A0", quantity=0)

        sheet = _sheet(item)

        assert not str(sheet["A3"].value).startswith("=")


    def test_an_item_with_no_movements_says_so(self, make_item):
        item = make_item(sku="EMPTY-1", description="Nothing yet", quantity=0)

        sheet = _sheet(item)

        assert sheet.cell(row=FIRST_ROW, column=1).value == "لا توجد حركة مسجّلة للصنف."


class TestTheDownload:
    def test_a_manager_gets_the_workbook(self, client, manager, pipe, history):
        client.force_login(manager)

        response = client.get("/stock/ledger/export/", {"q": "PIPE-1"})

        assert response.status_code == 200
        assert response["Content-Type"].startswith(
            "application/vnd.openxmlformats-officedocument"
        )
        assert "PIPE-1" in response["Content-Disposition"]
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        assert workbook.active.max_row > HEADER_ROW

    def test_an_unknown_code_returns_to_the_page_with_a_sentence(
        self, client, manager, pipe
    ):
        client.force_login(manager)

        response = client.get("/stock/ledger/export/", {"q": "NOPE-9"}, follow=True)

        assert response.redirect_chain[-1][0].endswith("/stock/ledger/")
        assert "No item matches that." in response.content.decode()

    def test_a_site_user_is_refused(self, client, shop_user, pipe):
        client.force_login(shop_user)

        response = client.get("/stock/ledger/export/", {"q": "PIPE-1"})

        assert response.status_code == 302
        assert response["Location"] == "/"

    def test_the_download_is_audited(self, client, manager, pipe, history):
        from stock_manager.models import AuditEvent

        client.force_login(manager)
        client.get("/stock/ledger/export/", {"q": "PIPE-1"})

        event = AuditEvent.objects.filter(
            action=AuditEvent.DATA_EXPORTED, entity="item_record"
        ).latest("id")
        assert event.entity_id == "PIPE-1"

    def test_the_page_offers_the_download(self, client, manager, pipe, history):
        client.force_login(manager)

        page = client.get("/stock/ledger/", {"q": "PIPE-1"}).content.decode()

        assert 'id="downloadItemRecord"' in page
        assert "/stock/ledger/export/?q=PIPE-1" in page

    def test_the_items_row_links_to_the_record(self):
        from pathlib import Path

        tables = (
            Path(__file__).resolve().parent.parent
            / "stock_manager/static/js/warehouse-tables.js"
        ).read_text(encoding="utf-8")

        assert "/stock/ledger/?q=" in tables
