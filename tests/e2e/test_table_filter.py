"""Browser tests for the Excel-style column filter, against a live server."""

import pytest
from playwright.sync_api import expect

from stock_manager.models import ShopItem

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


class TestColumnFilter:
    @pytest.fixture
    def site_stock(self, shop_user, app_config, make_item):
        widget = make_item(sku="SKU-1", description="Widget")
        gadget = make_item(sku="SKU-2", description="Gadget")
        ShopItem.objects.create(shop_user=shop_user, item=widget, quantity=4)
        ShopItem.objects.create(shop_user=shop_user, item=gadget, quantity=9)

    def test_unticking_a_value_hides_its_rows_and_clearing_shows_them_again(
        self, page, live_server, login, manager, site_stock
    ):
        login("manager")
        page.goto(f"{live_server.url}/stock/")
        page.click('.sap-tab[data-tab="sites"]')
        visible = page.locator("#siteStockTable tbody tr:not(.sap-tfilter-hidden)")
        expect(visible).to_have_count(2)

        # The Description column is the fourth header cell.
        page.locator("#siteStockTable thead th").nth(3).locator(".sap-tfilter-btn").click()
        popover = page.locator(".sap-tfilter-pop")
        expect(popover).to_be_visible()
        popover.locator(".sap-tfilter-pop__item", has_text="Gadget").locator("input").uncheck()
        popover.locator("button", has_text="OK").click()

        expect(popover).to_be_hidden()
        expect(visible).to_have_count(1)
        expect(visible).to_contain_text("Widget")
        expect(page.locator(".sap-tfilter-status")).to_contain_text("1 / 2")

        page.locator(".sap-tfilter-status button").click()
        expect(visible).to_have_count(2)
        expect(page.locator(".sap-tfilter-status")).to_be_hidden()
