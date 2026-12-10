"""The items page: one item at a time, and nothing written until Save.

The table used to render a live input in every cell of every row, so a stray
keystroke changed a price or a balance with no save and no confirmation. The
operator's rule is that editing opens **for the requested item only**.
"""

import re
from pathlib import Path

import pytest

from stock_manager.models import Item

ROOT = Path(__file__).resolve().parent.parent
STOCK = "/stock/"


@pytest.fixture
def manager_page(client, manager, app_config):
    client.force_login(manager)
    return client


class TestTheTableIsReadOnly:
    def test_the_renderer_emits_no_item_inputs(self):
        script = (ROOT / "stock_manager/static/js/warehouse-tables.js").read_text(
            encoding="utf-8"
        )

        for field in ("sku", "description", "retail_price", "quantity"):
            assert f'data-field="{field}"' not in script, field
        # The site's transfer quantity is a request, not a catalogue edit.
        assert 'data-field="xfer_qnt"' in script

    def test_the_row_carries_the_edit_button_and_the_delete_button(self):
        script = (ROOT / "stock_manager/static/js/warehouse-tables.js").read_text(
            encoding="utf-8"
        )

        assert "edit-item-btn" in script
        assert "delete-item-btn" in script

    def test_the_page_holds_one_dialog_for_the_whole_table(self, manager_page, make_item):
        make_item(sku="SKU-1")
        page = manager_page.get(STOCK).content.decode()

        assert page.count('id="itemEditDialog"') == 1
        assert 'id="itemEditBackdrop"' in page


class TestTheDialog:
    def test_it_offers_the_arabic_name(self, manager_page, make_item):
        make_item(sku="SKU-1")
        page = manager_page.get(STOCK).content.decode()

        assert 'name="arabic_name"' in page
        assert 'id="itemEditArabic"' in page
        assert 'dir="rtl"' in page

    def test_it_names_the_item_it_is_editing(self, manager_page, make_item):
        make_item(sku="SKU-1")
        page = manager_page.get(STOCK).content.decode()

        # The caption is filled by the script from the row it was opened on.
        assert 'id="itemEditMeta"' in page
        assert "itemEditMeta" in (
            ROOT / "stock_manager/static/js/warehouse-items.js"
        ).read_text(encoding="utf-8")

    def test_the_script_writes_only_on_submit(self, manager_page):
        script = (ROOT / "stock_manager/static/js/warehouse-items.js").read_text(
            encoding="utf-8"
        )

        # One writer: the dialog's submit. No blur handler on a catalogue field.
        assert script.count("type: 'PUT'") == 1
        assert 'submit", "#itemEditForm"' in script
        assert '"blur", ".wh_editable-field"' not in script

    def test_it_sends_the_fields_it_offers(self, manager_page):
        script = (ROOT / "stock_manager/static/js/warehouse-items.js").read_text(
            encoding="utf-8"
        )

        for field in ("sku", "description", "arabic_name", "retail_price", "quantity", "unit"):
            assert f"'{field}'" in script, field


class TestTheLabel:
    def test_the_price_column_is_called_the_price(self, manager_page, make_item, settings):
        make_item(sku="SKU-1")
        manager_page.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"

        page = manager_page.get(STOCK).content.decode()

        assert "السعر" in page
        assert "سعر البيع" not in page

    def test_the_edit_button_is_named(self, manager_page):
        from stock_manager.ui_strings import js_messages

        assert js_messages().get("Edit") == "تعديل"


class TestTheWrite:
    def test_the_dialog_writes_one_item(self, manager_page, make_item):
        make_item(sku="SKU-1", description="Widget", arabic_name="ودجت")
        make_item(sku="SKU-2", description="Gadget", arabic_name="جادجت")

        response = manager_page.put(
            "/api/items/SKU-1/",
            {
                "sku": "SKU-1",
                "description": "Widget",
                "arabic_name": "قطعة",
                "retail_price": "12.50",
                "quantity": 7,
                "unit": "قطعة",
            },
            content_type="application/json",
        )

        assert response.status_code == 200
        first = Item.objects.get(sku="SKU-1")
        assert (first.arabic_name, str(first.retail_price), first.quantity) == (
            "قطعة",
            "12.50",
            7,
        )
        second = Item.objects.get(sku="SKU-2")
        assert (second.description, second.arabic_name) == ("Gadget", "جادجت")

    def test_a_shop_user_cannot_write(self, client, shop_user, app_config, make_item):
        make_item(sku="SKU-1", arabic_name="قديم")
        client.force_login(shop_user)

        response = client.put(
            "/api/items/SKU-1/",
            {"sku": "SKU-1", "arabic_name": "جديد"},
            content_type="application/json",
        )

        assert response.status_code == 403
        assert Item.objects.get(sku="SKU-1").arabic_name == "قديم"
