"""The Excel-style column filter is wired into the shell and the tables it may filter."""

import re

import pytest


class TestWiring:
    def test_the_shell_loads_the_filter_and_its_labels(self, client, manager, app_config):
        client.force_login(manager)
        html = client.get("/stock/").content.decode()

        assert "js/table-filter.js" in html
        assert 'id="tableFilterStrings"' in html
        assert 'data-clear-all="Clear all filters"' in html

    def test_the_labels_are_translated_for_arabic(self, client, manager, app_config):
        client.force_login(manager)
        client.cookies["django_language"] = "ar"
        html = client.get("/stock/").content.decode()

        assert 'data-clear-all="مسح كل الفلاتر"' in html
        assert 'data-blanks="(فارغ)"' in html

    def test_server_paged_and_script_refreshed_tables_are_left_out(
        self, client, manager, app_config
    ):
        client.force_login(manager)
        stock = client.get("/stock/").content.decode()
        dashboard = client.get("/").content.decode()

        # The warehouse table is refreshed page by page by the script.
        assert re.search(r'<table class="sap-table whTable" data-no-filter>', stock)
        # The dashboard's request queue is paged the same way.
        assert re.search(r'<table class="sap-table" data-no-filter>', dashboard)

    def test_the_site_stock_table_is_filterable(self, client, manager, app_config):
        client.force_login(manager)
        stock = client.get("/stock/").content.decode()

        assert re.search(r'<table class="sap-table" id="siteStockTable">', stock)
