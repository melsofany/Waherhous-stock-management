"""One item, two units: the stock unit, the units it is written in, and Oracle's unit.

A pipe is stocked in metres and written in 6 m or 9 m pieces; a brick is stocked in
pieces, written in pallets, and Oracle counts pieces. These tests pin the rules, not
the items: any article that defines its units gets the same behaviour.
"""

from decimal import Decimal

import pytest

from stock_manager import documents as service
from stock_manager import spending
from stock_manager.models import (
    GoodsReceipt,
    Item,
    ItemUnit,
    ShopItem,
    SpendingSheet,
    StockDocument,
    StockDocumentLine,
)
from stock_manager.units import UnitError, oracle_unit_of, to_oracle, to_stock


@pytest.fixture
def pipe(make_item):
    """Stocked in metres; written as 6 m or 9 m pieces; Oracle counts metres."""
    item = make_item(sku="PIPE-1", quantity=100, unit="متر")
    ItemUnit.objects.create(item=item, name="ماسورة 6م", base_per_unit=6)
    ItemUnit.objects.create(item=item, name="ماسورة 9م", base_per_unit=9)
    return item


@pytest.fixture
def brick(make_item):
    """Stocked in pieces; written in pallets of 120; Oracle counts pieces."""
    item = make_item(sku="BRICK-1", quantity=1000, unit="قطعة")
    ItemUnit.objects.create(item=item, name="بالتة", base_per_unit=120)
    return item


class TestToStock:
    def test_the_stock_unit_needs_no_conversion(self, pipe):
        assert to_stock(pipe, 7, "متر") == 7

    def test_a_blank_unit_is_taken_as_the_stock_unit(self, pipe):
        assert to_stock(pipe, 7, "") == 7

    def test_a_defined_unit_becomes_stock_units(self, pipe):
        assert to_stock(pipe, 2, "ماسورة 9م") == 18
        assert to_stock(pipe, 2, "ماسورة 6م") == 12

    def test_an_undefined_unit_is_refused_not_guessed(self, pipe):
        with pytest.raises(UnitError):
            to_stock(pipe, 2, "ماسورة 3م")

    def test_an_item_with_no_stock_unit_yet_takes_any_unit(self, make_item):
        """Older additions never stated a unit; they keep working as before."""
        item = make_item(sku="OLD-1", quantity=5, unit="")
        assert to_stock(item, 4, "كرتونة") == 4


class TestToOracle:
    def test_oracle_on_the_stock_unit_is_the_same_figure(self, pipe):
        assert to_oracle(pipe, 18) == Decimal("18")
        assert oracle_unit_of(pipe) == "متر"

    def test_oracle_counts_a_bigger_unit_by_division(self, brick):
        brick.oracle_unit = "بالتة"
        brick.save()
        assert to_oracle(brick, 240) == Decimal("2.000")

    def test_a_fraction_is_kept_to_three_places(self, brick):
        brick.oracle_unit = "بالتة"
        brick.save()
        assert to_oracle(brick, 100) == Decimal("0.833")

    def test_an_undefined_oracle_unit_is_refused(self, brick):
        brick.oracle_unit = "كرتونة"
        brick.save()
        with pytest.raises(UnitError):
            to_oracle(brick, 10)


class TestMovingStock:
    def test_an_issue_in_a_defined_unit_takes_the_converted_stock(self, manager, shop_user, pipe):
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "PIPE-1", "quantity": 2, "unit": "ماسورة 9م"}],
            site=shop_user,
            created_by=manager,
        )

        pipe.refresh_from_db()
        assert pipe.quantity == 100 - 18
        assert ShopItem.objects.get(item=pipe, shop_user=shop_user).quantity == 18

    def test_an_undefined_unit_stops_the_document_and_moves_nothing(self, manager, shop_user, pipe):
        with pytest.raises(service.DocumentError):
            service.create_document(
                doc_type=StockDocument.SITE_ISSUE,
                lines=[{"sku": "PIPE-1", "quantity": 2, "unit": "ماسورة 3م"}],
                site=shop_user,
                created_by=manager,
            )

        pipe.refresh_from_db()
        assert pipe.quantity == 100
        assert not ShopItem.objects.filter(item=pipe).exists()
        assert not StockDocument.objects.exists()

    def test_a_return_is_converted_the_same_way(self, manager, shop_user, pipe):
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "PIPE-1", "quantity": 1, "unit": "ماسورة 6م"}],
            site=shop_user,
            created_by=manager,
        )
        service.create_document(
            doc_type=StockDocument.SITE_RETURN,
            lines=[{"sku": "PIPE-1", "quantity": 1, "unit": "ماسورة 6م"}],
            site=shop_user,
            created_by=manager,
        )

        pipe.refresh_from_db()
        assert pipe.quantity == 100
        assert ShopItem.objects.get(item=pipe, shop_user=shop_user).quantity == 0


class TestSpendingSheetFigures:
    def test_each_row_carries_the_site_figure_and_the_oracle_figure(self, manager, shop_user, brick):
        brick.oracle_unit = "قطعة"
        brick.save()
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "BRICK-1", "quantity": 2, "unit": "بالتة"}],
            site=shop_user,
            created_by=manager,
        )
        line = StockDocumentLine.objects.get()

        (row,) = spending.group_lines([line])

        assert row["quantity"] == 2 and row["unit"] == "بالتة"
        assert row["oracle_quantity"] == Decimal("240.000")
        assert row["oracle_unit"] == "قطعة"
        assert row["unit_error"] == ""

    def test_a_row_without_its_conversion_says_why(self, manager, shop_user, brick):
        """Created before the unit existed on the item: the sheet cannot book it."""
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "BRICK-1", "quantity": 2, "unit": "بالتة"}],
            site=shop_user,
            created_by=manager,
        )
        ItemUnit.objects.filter(item=brick).delete()
        line = StockDocumentLine.objects.get()

        (row,) = spending.group_lines([line])

        assert "بالتة" in row["unit_error"]


class TestPrintingWithAnUnbookableRow:
    def test_the_printed_sheet_is_refused_until_the_row_has_its_unit(
        self, client, manager, shop_user, brick
    ):
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "BRICK-1", "quantity": 2, "unit": "بالتة"}],
            site=shop_user,
            created_by=manager,
        )
        ItemUnit.objects.filter(item=brick).delete()
        line = StockDocumentLine.objects.get()
        sheet = spending.create_sheet(line_ids=[line.pk], user=manager)
        client.force_login(manager)

        response = client.get(f"/spending/{sheet.pk}/print/")

        assert response.status_code == 302
        assert response["Location"] == f"/spending/{sheet.pk}/"

    def test_the_printed_sheet_shows_both_figures_when_every_row_converts(
        self, client, manager, shop_user, brick
    ):
        brick.oracle_unit = "قطعة"
        brick.save()
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "BRICK-1", "quantity": 2, "unit": "بالتة"}],
            site=shop_user,
            created_by=manager,
        )
        line = StockDocumentLine.objects.get()
        sheet = spending.create_sheet(line_ids=[line.pk], user=manager)
        client.force_login(manager)

        response = client.get(f"/spending/{sheet.pk}/print/")

        html = response.content.decode()
        assert response.status_code == 200
        # The Oracle figure is printed beside the site figure: 2 pallets = 240 pieces.
        assert 'class="number" dir="ltr">240</td>' in html


class TestOracleComparison:
    """The Oracle page compares the warehouse figure in the Oracle unit."""

    def _snapshot(self, code, quantity):
        from tests.test_oracle_balance import snapshot_with

        return snapshot_with((code, Decimal(quantity)))

    def test_a_figure_is_compared_in_the_oracle_unit(self, make_item):
        from stock_manager import oracle_balance

        item = make_item(sku="BRICK-2", quantity=240, unit="قطعة")
        ItemUnit.objects.create(item=item, name="بالتة", base_per_unit=120)
        item.oracle_unit = "بالتة"
        item.save()

        rows = oracle_balance.build_rows(self._snapshot("BRICK-2", "2"))

        assert rows[0].status == oracle_balance.MATCHED
        assert rows[0].warehouse_quantity == Decimal("2.000")
        assert rows[0].unit == "بالتة"

    def test_an_undefined_oracle_unit_is_refused_not_guessed(self, make_item):
        from stock_manager import oracle_balance

        item = make_item(sku="PIPE-1", quantity=18, unit="متر")
        item.oracle_unit = "كرتونة"
        item.save()

        rows = oracle_balance.build_rows(self._snapshot("PIPE-1", "18"))

        assert rows[0].status == oracle_balance.UNIT_UNDEFINED
        assert rows[0].warehouse_quantity is None
        assert "كرتونة" in rows[0].problem

    def test_an_item_without_oracle_unit_is_compared_as_before(self, make_item):
        from stock_manager import oracle_balance

        make_item(sku="SKU-9", quantity=5, unit="قطعة")

        rows = oracle_balance.build_rows(self._snapshot("SKU-9", "4"))

        assert rows[0].status == oracle_balance.DIFFERENT
        assert rows[0].difference == Decimal("1")
        assert rows[0].unit == "قطعة"

    def test_a_warehouse_only_item_is_shown_in_the_oracle_unit(self, make_item):
        from stock_manager import oracle_balance

        item = make_item(sku="BRICK-3", quantity=240, unit="قطعة")
        ItemUnit.objects.create(item=item, name="بالتة", base_per_unit=120)
        item.oracle_unit = "بالتة"
        item.save()

        rows = oracle_balance.build_rows(None)

        assert rows == []
        rows = oracle_balance.build_rows(self._snapshot("OTHER", "1"))
        by_code = {row.oracle_code: row for row in rows}
        assert by_code["BRICK-3"].status == oracle_balance.MISSING_ORACLE
        assert by_code["BRICK-3"].warehouse_quantity == Decimal("2.000")
        assert by_code["BRICK-3"].unit == "بالتة"


class TestReceivingInAnotherUnit:
    """A delivery may name a unit the item defines; the stock takes the stock unit."""

    def _receive(self, client, *lines):
        return client.post(
            "/api/receiving/",
            {"po_number": "PO-2026-000777", "supplier": "Pipes Co", "lines": list(lines)},
            format="json",
        )

    def test_a_delivery_in_pipes_is_booked_in_metres(
        self, manager_client, app_config, make_item
    ):
        item = make_item(sku="PIPE-20", quantity=10, unit="متر")
        ItemUnit.objects.create(item=item, name="ماسورة", base_per_unit=9)

        response = self._receive(
            manager_client, {"sku": "PIPE-20", "quantity": 2, "unit": "ماسورة"}
        )

        assert response.status_code == 201
        item.refresh_from_db()
        assert item.quantity == 28
        line = response.data["lines"][0]
        assert line["quantity"] == 18
        assert line["received_quantity"] == 2
        assert line["received_unit"] == "ماسورة"

    def test_an_undefined_unit_refuses_the_whole_delivery(
        self, manager_client, app_config, make_item
    ):
        item = make_item(sku="PIPE-21", quantity=10, unit="متر")

        response = self._receive(
            manager_client,
            {"sku": "PIPE-21", "quantity": 1, "unit": "كرتونة"},
        )

        assert response.status_code == 400
        assert "كرتونة" in response.data["detail"]
        item.refresh_from_db()
        assert item.quantity == 10
        assert not GoodsReceipt.objects.exists()

    def test_a_blank_unit_is_the_stock_unit(
        self, manager_client, app_config, make_item
    ):
        item = make_item(sku="PIPE-22", quantity=10, unit="متر")

        response = self._receive(manager_client, {"sku": "PIPE-22", "quantity": 5})

        assert response.status_code == 201
        item.refresh_from_db()
        assert item.quantity == 15


class TestNewItemNames:
    """A new item is added with its English and its Arabic name, both."""

    def test_a_receipt_for_a_new_item_without_an_arabic_name_is_refused(
        self, manager_client, app_config
    ):
        response = manager_client.post(
            "/api/receiving/",
            {
                "po_number": "PO-2026-000888",
                "supplier": "Cables Co",
                "lines": [{"sku": "NEW-9", "quantity": 2, "description": "Cable"}],
            },
            format="json",
        )

        assert response.status_code == 400
        assert "NEW-9" in response.data["detail"]
        assert not Item.objects.filter(sku="NEW-9").exists()
        assert not GoodsReceipt.objects.exists()
