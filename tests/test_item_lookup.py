"""Typing a code on Additions / Issues fills the line from the catalogue."""

import pytest

from stock_manager.models import Item, ItemGroup

pytestmark = pytest.mark.django_db


class TestTheLookup:
    def test_an_oracle_code_returns_names_unit_and_stock(
        self, client, manager, make_item
    ):
        item = make_item(
            sku="LAP-1", description="Laptop Dell", quantity=7, unit="PCS"
        )
        Item.objects.filter(pk=item.pk).update(arabic_name="لاب توب ديل")
        client.force_login(manager)

        response = client.get("/api/items/lookup/", {"code": "LAP-1"})

        assert response.status_code == 200
        data = response.json()
        assert data["code"] == "LAP-1"
        assert data["description"] == "Laptop Dell"
        assert data["arabic_name"] == "لاب توب ديل"
        assert data["unit"] == "PCS"
        assert data["quantity"] == 7

    def test_an_internal_code_answers_with_the_oracle_code_that_moves(
        self, client, manager, make_item
    ):
        first = make_item(sku="ORA-A", quantity=2)
        second = make_item(sku="ORA-B", quantity=9)
        group = ItemGroup.objects.create(code="00077")
        Item.objects.filter(pk__in=[first.pk, second.pk]).update(internal_group=group)
        client.force_login(manager)

        response = client.get("/api/items/lookup/", {"code": "00077"})

        assert response.status_code == 200
        data = response.json()
        assert data["code"] == "ORA-B"
        assert data["internal_code"] == "00077"

    def test_a_scanner_that_adds_spaces_still_finds_the_item(
        self, client, manager, make_item
    ):
        make_item(sku="CBL-3X25", unit="m")
        client.force_login(manager)

        response = client.get("/api/items/lookup/", {"code": "cbl 3x25"})

        assert response.status_code == 200
        assert response.json()["code"] == "CBL-3X25"

    def test_an_unknown_code_says_so_with_the_code(self, client, manager):
        client.force_login(manager)

        response = client.get("/api/items/lookup/", {"code": "NOPE-9"})

        assert response.status_code == 404
        assert "NOPE-9" in response.json()["detail"]

    def test_a_missing_code_is_refused(self, client, manager):
        client.force_login(manager)

        assert client.get("/api/items/lookup/").status_code == 400

    def test_the_lookup_needs_a_signed_in_user(self, client, make_item):
        make_item()

        response = client.get("/api/items/lookup/", {"code": "SKU-1"})

        assert response.status_code in (401, 403)


class TestTheFormUsesIt:
    def test_both_forms_load_the_module_and_carry_the_hint(self, client, manager):
        client.force_login(manager)

        for url in ("/receipts/", "/issues/"):
            html = client.get(url).content.decode()
            assert "js/document-form.js" in html
            assert "sap-line__hint" in html
            assert "data-msg-unknown=" in html
