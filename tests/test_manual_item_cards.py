"""Cards typed in for another store or project: they print, and nothing is saved."""

from django.urls import reverse

from stock_manager.models import AuditEvent, Item, ShopItem
from stock_manager.views.labels import MAX_COPIES

URL = "/labels/manual-cards/"


def _fields(**overrides):
    base = {
        "project_name": ["Other Project"],
        "project_code": ["OP-7"],
        "card_direction": ["ltr"],
        "card_orientation": ["portrait"],
        "internal_code": ["00777"],
        "oracle_codes": ["ORA-1, ORA-2"],
        "sub_inventory": ["SUB-A"],
        "unit": ["PCS"],
        "description": ["Remote valve"],
        "arabic_name": ["صمام"],
        "copies": ["2"],
    }
    base.update(overrides)
    return base


class TestManualCards:
    def test_the_form_is_open_to_a_signed_in_user(self, client, manager, app_config):
        client.force_login(manager)
        response = client.get(URL)
        assert response.status_code == 200
        assert 'name="internal_code"' in response.content.decode()

    def test_anonymous_visitors_are_sent_to_log_in(self, client, app_config):
        response = client.get(URL)
        assert response.status_code == 302
        assert "login" in response["Location"]

    def test_the_cards_print_with_the_typed_fields_and_the_copies(self, client, manager, app_config):
        client.force_login(manager)
        response = client.post(URL, _fields())
        html = response.content.decode()

        assert response.status_code == 200
        assert "Other Project" in html
        assert "OP-7" in html
        assert "Remote valve" in html
        assert "صمام" in html
        assert "ORA-1" in html and "ORA-2" in html
        assert "<svg" in html  # the barcode of the typed internal code
        assert html.count('<section class="card">') == 2  # copies = 2

    def test_saving_nothing(self, client, manager, app_config):
        """The point of the page: a card for another store leaves no trace here."""
        client.force_login(manager)
        items_before = Item.objects.count()
        shop_before = ShopItem.objects.count()
        audit_before = AuditEvent.objects.count()

        client.post(URL, _fields())

        assert Item.objects.count() == items_before
        assert ShopItem.objects.count() == shop_before
        assert AuditEvent.objects.count() == audit_before
        assert not Item.objects.filter(sku="00777").exists()

    def test_blank_rows_are_ignored_and_each_row_gets_its_own_copies(self, client, manager, app_config):
        client.force_login(manager)
        response = client.post(
            URL,
            {
                "project_name": ["P"],
                "project_code": [""],
                "card_direction": ["rtl"],
                "card_orientation": ["portrait"],
                "internal_code": ["", "A-1"],
                "oracle_codes": ["", ""],
                "sub_inventory": ["", ""],
                "unit": ["", ""],
                "description": ["", "First"],
                "arabic_name": ["", "أول"],
                "copies": ["3", "1"],
            },
        )
        html = response.content.decode()
        assert html.count('<section class="card">') == 1

    def test_a_card_without_its_arabic_name_is_not_printed(self, client, manager, app_config):
        client.force_login(manager)
        response = client.post(
            URL,
            _fields(internal_code=[""], description=["Remote valve"], arabic_name=[""]),
        )
        html = response.content.decode()

        assert response.status_code == 200
        assert '<section class="card">' not in html
        assert "Arabic" in html

    def test_no_usable_row_shows_the_form_again_with_a_message(self, client, manager, app_config):
        client.force_login(manager)
        response = client.post(URL, _fields(internal_code=[""], description=[""]))
        html = response.content.decode()

        assert response.status_code == 200
        assert 'name="internal_code"' in html
        assert "Fill in at least one item card" in html
        assert '<section class="card">' not in html

    def test_copies_are_clamped_to_the_sheet_limit(self, client, manager, app_config):
        client.force_login(manager)
        response = client.post(URL, _fields(copies=["500"], internal_code=[""]))
        assert response.content.decode().count('<section class="card">') == MAX_COPIES

    def test_the_picker_links_to_the_form(self, client, manager, app_config):
        client.force_login(manager)
        html = client.get("/labels/").content.decode()
        assert reverse("manual_item_cards") in html
