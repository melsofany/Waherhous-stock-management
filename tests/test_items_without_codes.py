"""An article Oracle has not coded yet: the addition takes it and codes it TMP-n."""

import pytest

from stock_manager import amendments
from stock_manager import documents as service
from stock_manager.models import Item, StockDocument

pytestmark = pytest.mark.django_db


def named_line(description="Widget", arabic_name="ودجت", quantity=3, sku=""):
    return {
        "sku": sku,
        "quantity": quantity,
        "description": description,
        "arabic_name": arabic_name,
        "unit": "قطعة",
    }


def addition(manager, lines, **extra):
    return service.create_document(
        doc_type=StockDocument.PO_RECEIPT,
        lines=lines,
        counterparty=extra.pop("counterparty", "Elsewedy"),
        reference=extra.pop("reference", "PO-700"),
        created_by=manager,
        **extra,
    )


class TestTheAdditionTakesIt:
    def test_a_line_named_without_a_code_is_booked_under_a_temporary_one(self, manager):
        doc = addition(manager, [named_line()])

        line = doc.lines.get()
        assert line.sku == "TMP-00001"
        item = Item.objects.get(pk="TMP-00001")
        assert item.description == "Widget"
        assert item.arabic_name == "ودجت"
        assert item.unit == "قطعة"
        assert item.quantity == 3

    def test_each_article_gets_its_own_number(self, manager):
        doc = addition(
            manager,
            [
                named_line(description="Widget", arabic_name="ودجت"),
                named_line(description="Bolt", arabic_name="مسمار", quantity=10),
            ],
        )

        assert sorted(l.sku for l in doc.lines.all()) == ["TMP-00001", "TMP-00002"]
        second = addition(manager, [named_line(description="Nut", arabic_name="صامولة")])

        assert second.lines.get().sku == "TMP-00003"

    def test_a_coded_line_and_a_codeless_line_share_the_document(self, manager, make_item):
        make_item(sku="SKU-1", quantity=5, unit="قطعة")

        doc = addition(
            manager, [{"sku": "SKU-1", "quantity": 2}, named_line(quantity=4)]
        )

        assert sorted((l.sku, l.quantity) for l in doc.lines.all()) == [
            ("SKU-1", 2),
            ("TMP-00001", 4),
        ]
        assert Item.objects.get(pk="SKU-1").quantity == 7
        assert Item.objects.get(pk="TMP-00001").quantity == 4

    def test_a_named_article_without_a_code_still_needs_its_two_names(self, manager):
        with pytest.raises(service.DocumentError, match="English and the Arabic name"):
            addition(manager, [named_line(arabic_name="")])

        assert not Item.objects.filter(sku__startswith="TMP-").exists()

    def test_a_row_with_a_quantity_and_nothing_else_is_refused(self, manager):
        with pytest.raises(service.DocumentError, match="item code"):
            addition(manager, [{"sku": "", "quantity": 5, "description": ""}])

        assert not StockDocument.objects.exists()

    def test_an_issue_cannot_take_an_article_that_has_no_code(self, manager, shop_user):
        with pytest.raises(service.DocumentError, match="only an addition"):
            service.create_document(
                doc_type=StockDocument.SITE_ISSUE,
                lines=[named_line()],
                site=shop_user,
                created_by=manager,
            )

        assert not Item.objects.filter(sku__startswith="TMP-").exists()


class TestThePendingEditAndTheCorrection:
    def test_a_pending_addition_takes_a_named_line_without_a_code(self, manager, make_item):
        make_item(sku="SKU-1", quantity=5, unit="قطعة")
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 2}], pending=True)

        service.edit_addition(
            doc,
            user=manager,
            header={},
            lines=[
                {"sku": "SKU-1", "quantity": 2, "description": "", "unit": "", "arabic_name": ""},
                named_line(quantity=4),
            ],
        )

        doc.refresh_from_db()
        assert sorted((l.sku, l.quantity) for l in doc.lines.all()) == [
            ("SKU-1", 2),
            ("TMP-00001", 4),
        ]
        # Pending: the stock has not moved, and the article does not exist yet.
        assert not Item.objects.filter(sku="TMP-00001").exists()

    def test_a_missing_article_without_a_code_is_added_to_an_approved_addition(
        self, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=5, unit="قطعة")
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])

        change = amendments.request_change(
            doc, user=manager, changes={}, reason="line forgotten", new_lines=[named_line(quantity=2)]
        )
        amendments.approve_change(change, user=manager)

        assert doc.lines.get(sku="TMP-00001").quantity == 2
        assert Item.objects.get(pk="TMP-00001").quantity == 2

    def test_the_page_takes_a_named_line_without_a_code(self, client, manager):
        client.force_login(manager)

        response = client.post(
            "/receipts/",
            {
                "doc_type": StockDocument.PO_RECEIPT,
                "counterparty": "Elsewedy",
                "reference": "PO-800",
                "receipt_permit_no": "RCV-800",
                "document_date": "2026-11-03",
                "representative": "المستلم",
                "sku": [""],
                "quantity": ["3"],
                "description": ["Widget"],
                "arabic_name": ["ودجت"],
                "unit": ["قطعة"],
            },
        )

        assert response.status_code == 302
        assert Item.objects.get(pk="TMP-00001").quantity == 3

    def test_the_additions_page_explains_the_empty_code(self, client, manager):
        client.force_login(manager)

        html = client.get("/receipts/").content.decode()

        assert 'id="additionNoCodeHint"' in html
        assert "TMP-00001" in html


class TestTheTemporaryCodeIsReplacedLater:
    def test_the_oracle_code_takes_the_temporary_one_over(
        self, manager_client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 1}, named_line(quantity=3)])
        line = doc.lines.get(sku="TMP-00001")

        response = manager_client.patch(
            "/api/items/TMP-00001/", {"sku": "ORA-500"}, format="json"
        )

        assert response.status_code == 200
        item = Item.objects.get(pk="ORA-500")
        assert item.quantity == 3
        assert not Item.objects.filter(pk="TMP-00001").exists()
        # The live line now names the real article...
        line.refresh_from_db()
        assert line.item_id == "ORA-500"
        # ...while the paper keeps the code it was written with.
        assert line.sku == "TMP-00001"
        assert doc.lines.get(sku="TMP-00001").quantity == 3

    def test_a_number_is_never_reused_not_even_after_a_rename(
        self, manager_client, manager
    ):
        addition(manager, [named_line(quantity=1)])
        manager_client.patch("/api/items/TMP-00001/", {"sku": "ORA-1"}, format="json")

        second = addition(manager, [named_line(description="Bolt", arabic_name="مسمار")])

        # The old paper still says TMP-00001; a new article must not take it.
        assert second.lines.get().sku == "TMP-00002"

    def test_two_pending_additions_do_not_share_a_temporary_code(self, manager):
        first = addition(manager, [named_line(quantity=1)], pending=True)
        second = addition(
            manager, [named_line(description="Bolt", arabic_name="مسمار")], pending=True
        )

        assert first.lines.get().sku == "TMP-00001"
        assert second.lines.get().sku == "TMP-00002"
