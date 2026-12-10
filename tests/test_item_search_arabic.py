"""A description is searched in both languages.

The operator: «عند البحث بالوصف يجب أن يشمل التوصيف العربي». A person types
«شيكارة أسمنت» where the catalogue says "Cement bag 50kg"; a search that reads
only `description` finds nothing and the stock looks missing.
"""

import pytest

from stock_manager.item_search import item_search_q
from stock_manager.models import Item, ShopItem, TransferItem

pytestmark = pytest.mark.django_db

ARABIC = "شيكارة أسمنت"


@pytest.fixture
def cement(make_item):
    return make_item(
        sku="CEM-1",
        description="Cement bag 50kg",
        arabic_name=ARABIC,
        quantity=40,
        unit="شيكارة",
    )


@pytest.fixture
def brick(make_item):
    return make_item(sku="BRK-1", description="Brick", arabic_name="طوبة")


class TestTheFilter:
    def test_it_matches_the_arabic_name(self, cement, brick):
        found = Item.objects.filter(item_search_q("أسمنت"))

        assert list(found) == [cement]

    def test_it_still_matches_the_english_name_and_the_code(self, cement, brick):
        assert list(Item.objects.filter(item_search_q("cement"))) == [cement]
        assert list(Item.objects.filter(item_search_q("BRK-1"))) == [brick]

    def test_it_matches_the_internal_code(self, cement):
        assert list(Item.objects.filter(item_search_q(cement.internal_code))) == [cement]

    def test_it_takes_a_relation_prefix(self, cement, shop_user):
        TransferItem.objects.create(shop_user=shop_user, item=cement, quantity=2, ordered=True)
        found = TransferItem.objects.filter(item_search_q("أسمنت", prefix="item__"))

        assert found.count() == 1

    def test_a_blank_query_matches_everything(self, cement, brick):
        assert Item.objects.filter(item_search_q("   ")).count() == 2


class TestTheScreens:
    def test_the_items_table_finds_it_by_the_arabic_name(self, manager_client, cement, brick):
        response = manager_client.get("/api/items/", {"search": "أسمنت"})

        assert [row["sku"] for row in response.json()["results"]] == ["CEM-1"]

    def test_the_site_rows_find_it_by_the_arabic_name(self, shop_client, shop_user, cement, brick):
        ShopItem.objects.create(shop_user=shop_user, item=cement, quantity=3)
        ShopItem.objects.create(shop_user=shop_user, item=brick, quantity=3)

        response = shop_client.get("/api/shop_items/", {"search": "أسمنت"})

        rows = response.json()
        rows = rows["results"] if isinstance(rows, dict) else rows
        assert [row["item"]["sku"] for row in rows] == ["CEM-1"]

    def test_the_sites_requests_find_it_by_the_arabic_name(
        self, shop_client, shop_user, cement, brick
    ):
        TransferItem.objects.create(shop_user=shop_user, item=cement, quantity=2, ordered=True)
        TransferItem.objects.create(shop_user=shop_user, item=brick, quantity=2, ordered=True)

        response = shop_client.get("/api/transfer_items/", {"search": "أسمنت"})

        rows = response.json()
        rows = rows["results"] if isinstance(rows, dict) else rows
        assert [row["item"]["sku"] for row in rows] == ["CEM-1"]

    def test_the_label_picker_finds_it_by_the_arabic_name(self, client, manager, cement, brick):
        client.force_login(manager)

        page = client.get("/labels/", {"q": "أسمنت"}).content.decode()

        assert "CEM-1" in page
        assert "BRK-1" not in page

    def test_the_card_settings_page_finds_it_by_the_arabic_name(
        self, client, manager, cement, brick
    ):
        client.force_login(manager)

        page = client.get("/labels/card-settings/", {"q": "أسمنت"}).content.decode()

        assert "CEM-1" in page
        assert "BRK-1" not in page

    def test_the_custody_catalogue_finds_it_by_the_arabic_name(
        self, client, manager, cement, brick
    ):
        client.force_login(manager)

        page = client.get("/custody/", {"q": "أسمنت"}).content.decode()

        assert "CEM-1" in page
        assert "BRK-1" not in page

    def test_the_item_record_page_finds_it_by_the_arabic_name(
        self, client, manager, cement, brick
    ):
        client.force_login(manager)

        page = client.get("/stock/ledger/", {"q": "أسمنت"}).content.decode()

        # One match: the page opens the record instead of offering a list.
        assert "CEM-1" in page
        assert "BRK-1" not in page


class TestTheSearchBox:
    """The box must hear the text however it arrives."""

    def test_it_listens_for_input_not_keyup(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        page = (root / "templates/partials/item_manager.html").read_text(encoding="utf-8")
        core = (root / "stock_manager/static/js/warehouse-core.js").read_text(
            encoding="utf-8"
        )

        # keyup misses a paste and an IME-composed Arabic word.
        assert 'oninput="search(1, this.value)"' in page
        assert 'onkeyup="search(' not in page
        # One request per pause, not one per keystroke.
        assert "setTimeout" in core


class TestOneDefinition:
    """A fifth screen must not copy the filter and forget the Arabic name."""

    def test_the_item_modules_use_the_helper(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent / "stock_manager"
        for name in (
            "views/items.py",
            "views/transfers.py",
            "views/labels.py",
            "views/ledger.py",
            "custody.py",
            "pages.py",
        ):
            text = (root / name).read_text(encoding="utf-8")
            assert "item_search_q" in text, name

    # A document line and an audit event carry their own description, and those
    # are the only two places allowed to search it directly.
    OTHER_DESCRIPTIONS = {
        "additions.py": "a receipt line's own description",
        "pages.py": "an audit event's own description",
    }

    def test_no_screen_filters_an_items_description_by_hand(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent / "stock_manager"
        offenders = []
        for path in root.rglob("*.py"):
            if path.name == "item_search.py" or path.name in self.OTHER_DESCRIPTIONS:
                continue
            if "Q(description__icontains" in path.read_text(encoding="utf-8"):
                offenders.append(str(path.relative_to(root)))

        assert offenders == []
