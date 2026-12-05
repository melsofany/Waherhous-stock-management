"""Correcting the quantities of an approved addition with a correction document."""

import pytest

from stock_manager import documents as service
from stock_manager.models import Item, StockDocument

pytestmark = pytest.mark.django_db


@pytest.fixture
def stock_item(make_item):
    return make_item(sku="SKU-1", quantity=5, unit="قطعة")


@pytest.fixture
def approved(manager, stock_item):
    """An approved addition of 4 pieces: the stock goes from 5 to 9."""
    return service.create_document(
        doc_type=StockDocument.PO_RECEIPT,
        lines=[{"sku": "SKU-1", "quantity": 4}],
        counterparty="Elsewedy",
        reference="PO-500",
        created_by=manager,
    )


def line_of(document):
    return document.lines.get()


class TestCorrections:
    def test_more_received_is_booked_as_a_correction_in(self, manager, approved):
        line = line_of(approved)

        made = service.correct_addition(approved, user=manager, changes={line.pk: "6"}, reason="recount")

        assert len(made) == 1
        correction = made[0]
        assert correction.doc_type == StockDocument.CORRECTION_IN
        assert correction.direction == StockDocument.IN
        assert correction.status == StockDocument.APPROVED
        assert correction.corrects_id == approved.pk
        assert correction.reference == approved.number
        assert correction.lines.get().quantity == 2
        assert Item.objects.get(pk="SKU-1").quantity == 11

    def test_less_received_is_booked_as_a_correction_out(self, manager, approved):
        line = line_of(approved)

        made = service.correct_addition(approved, user=manager, changes={line.pk: "1"}, reason="damaged")

        correction = made[0]
        assert correction.doc_type == StockDocument.CORRECTION_OUT
        assert correction.direction == StockDocument.OUT
        assert correction.lines.get().quantity == 3
        assert Item.objects.get(pk="SKU-1").quantity == 6

    def test_the_original_addition_is_not_changed(self, manager, approved):
        line = line_of(approved)

        service.correct_addition(approved, user=manager, changes={line.pk: "6"}, reason="recount")

        approved.refresh_from_db()
        assert approved.status == StockDocument.APPROVED
        assert line_of(approved).quantity == 4
        assert list(approved.corrections.values_list("doc_type", flat=True)) == [StockDocument.CORRECTION_IN]

    def test_a_line_that_is_right_books_nothing(self, manager, approved):
        line = line_of(approved)

        with pytest.raises(service.DocumentError, match="Nothing changed"):
            service.correct_addition(approved, user=manager, changes={line.pk: "4"}, reason="checked")

        assert not approved.corrections.exists()
        assert Item.objects.get(pk="SKU-1").quantity == 9

    def test_a_reason_is_required(self, manager, approved):
        line = line_of(approved)

        with pytest.raises(service.DocumentError, match="reason"):
            service.correct_addition(approved, user=manager, changes={line.pk: "6"}, reason="   ")

        assert not approved.corrections.exists()

    def test_a_negative_or_unreadable_quantity_is_refused(self, manager, approved):
        line = line_of(approved)

        with pytest.raises(service.DocumentError, match="negative"):
            service.correct_addition(approved, user=manager, changes={line.pk: "-2"}, reason="x")
        with pytest.raises(service.DocumentError, match="whole quantity"):
            service.correct_addition(approved, user=manager, changes={line.pk: "two"}, reason="x")

        assert Item.objects.get(pk="SKU-1").quantity == 9

    def test_a_line_of_another_addition_is_refused(self, manager, approved, stock_item):
        other = service.create_document(
            doc_type=StockDocument.PO_RECEIPT, lines=[{"sku": "SKU-1", "quantity": 1}], counterparty="X", created_by=manager
        )
        foreign = line_of(other)

        with pytest.raises(service.DocumentError, match="not in this addition"):
            service.correct_addition(approved, user=manager, changes={foreign.pk: "3"}, reason="x")

    def test_a_pending_addition_is_edited_not_corrected(self, manager, stock_item):
        pending = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            created_by=manager,
            pending=True,
        )
        line = line_of(pending)

        with pytest.raises(service.DocumentError, match="pending one is edited"):
            service.correct_addition(pending, user=manager, changes={line.pk: "6"}, reason="x")

    def test_an_issue_cannot_be_corrected_here(self, manager, stock_item, shop_user):
        issue = service.create_document(
            doc_type=StockDocument.SITE_ISSUE, lines=[{"sku": "SKU-1", "quantity": 1}], site=shop_user, created_by=manager
        )
        line = line_of(issue)

        with pytest.raises(service.DocumentError, match="Only an addition"):
            service.correct_addition(issue, user=manager, changes={line.pk: "2"}, reason="x")

    def test_a_correction_out_that_the_stock_cannot_cover_books_nothing(self, manager, approved):
        line = line_of(approved)
        Item.objects.filter(pk="SKU-1").update(quantity=1)  # the stock was used since

        with pytest.raises(service.DocumentError):
            service.correct_addition(approved, user=manager, changes={line.pk: "0"}, reason="x")

        assert not approved.corrections.exists()
        assert Item.objects.get(pk="SKU-1").quantity == 1

    def test_a_correction_cannot_be_turned_into_a_pending_addition(self, manager, stock_item):
        pending = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 1}],
            counterparty="Elsewedy",
            created_by=manager,
            pending=True,
        )

        with pytest.raises(service.DocumentError, match="corrects"):
            service.edit_addition(pending, user=manager, header={"doc_type": StockDocument.CORRECTION_IN})


class TestCorrectionPage:
    def test_the_manager_books_a_correction_from_the_edit_page(self, client, manager, approved):
        line = line_of(approved)
        client.force_login(manager)

        response = client.post(
            f"/documents/{approved.pk}/correct/",
            {"line_id": [str(line.pk)], "new_quantity": ["6"], "reason": "recount"},
        )

        assert response.status_code == 302
        assert approved.corrections.count() == 1
        assert Item.objects.get(pk="SKU-1").quantity == 11

    def test_a_site_user_cannot_book_a_correction(self, client, shop_user, approved):
        line = line_of(approved)
        client.force_login(shop_user)

        response = client.post(
            f"/documents/{approved.pk}/correct/",
            {"line_id": [str(line.pk)], "new_quantity": ["6"], "reason": "x"},
        )

        assert response.status_code == 302
        assert not approved.corrections.exists()

    def test_the_edit_page_lists_the_corrections(self, client, manager, approved):
        line = line_of(approved)
        service.correct_addition(approved, user=manager, changes={line.pk: "6"}, reason="recount")
        client.force_login(manager)

        response = client.get(f"/documents/{approved.pk}/edit/")
        html = response.content.decode()

        assert 'id="additionCorrectForm"' in html
        assert 'id="additionCorrections"' in html


class TestAddingAndRemovingLines:
    """A line the addition was missing, and a line it should not have.

    The addition is approved and its lines are what the item's record is read
    from, so both are booked as corrections rather than written over it.
    """

    def test_a_missing_line_is_added_by_a_correction_in(self, manager, approved, make_item):
        make_item(sku="SKU-2", quantity=0, unit="قطعة")

        made = service.correct_addition(
            approved,
            user=manager,
            changes={},
            reason="a line was forgotten",
            new_lines=[{"sku": "SKU-2", "quantity": 3, "unit": "قطعة"}],
        )

        assert len(made) == 1
        correction = made[0]
        assert correction.doc_type == StockDocument.CORRECTION_IN
        assert correction.corrects_id == approved.pk
        assert [(l.sku, l.quantity) for l in correction.lines.all()] == [("SKU-2", 3)]
        assert Item.objects.get(pk="SKU-2").quantity == 3
        # The addition itself keeps the lines it was booked with.
        assert [l.sku for l in approved.lines.all()] == ["SKU-1"]

    def test_a_line_removed_with_zero_is_booked_as_a_correction_out(self, manager, approved):
        line = line_of(approved)

        made = service.correct_addition(
            approved, user=manager, changes={line.pk: "0"}, reason="entered by mistake"
        )

        assert [doc.doc_type for doc in made] == [StockDocument.CORRECTION_OUT]
        assert made[0].lines.get().quantity == 4
        assert Item.objects.get(pk="SKU-1").quantity == 5
        assert line_of(approved).quantity == 4  # the paper is not rewritten

    def test_adding_and_removing_in_one_save_books_both_documents(
        self, manager, approved, make_item
    ):
        make_item(sku="SKU-2", quantity=0, unit="قطعة")
        line = line_of(approved)

        made = service.correct_addition(
            approved,
            user=manager,
            changes={line.pk: "0"},
            reason="swapped the article",
            new_lines=[{"sku": "SKU-2", "quantity": 4, "unit": "قطعة"}],
        )

        assert sorted(doc.doc_type for doc in made) == sorted(
            [StockDocument.CORRECTION_IN, StockDocument.CORRECTION_OUT]
        )
        assert Item.objects.get(pk="SKU-1").quantity == 5
        assert Item.objects.get(pk="SKU-2").quantity == 4

    def test_a_new_line_that_the_addition_already_has_is_refused(self, manager, approved):
        line = line_of(approved)

        with pytest.raises(service.DocumentError, match="SKU-1"):
            service.correct_addition(
                approved,
                user=manager,
                changes={line.pk: "4"},
                reason="x",
                new_lines=[{"sku": "SKU-1", "quantity": 2, "unit": "قطعة"}],
            )

        assert not approved.corrections.exists()
        assert Item.objects.get(pk="SKU-1").quantity == 9

    def test_a_new_item_still_needs_its_two_names(self, manager, approved):
        with pytest.raises(service.DocumentError, match="English and the Arabic name"):
            service.correct_addition(
                approved,
                user=manager,
                changes={},
                reason="x",
                new_lines=[{"sku": "SKU-NEW", "quantity": 2, "unit": "قطعة"}],
            )

        assert not approved.corrections.exists()

    def test_a_new_item_is_created_with_the_names_typed_for_it(
        self, manager, approved
    ):
        service.correct_addition(
            approved,
            user=manager,
            changes={},
            reason="x",
            new_lines=[
                {
                    "sku": "SKU-NEW",
                    "quantity": 2,
                    "description": "Widget",
                    "arabic_name": "ودجت",
                    "unit": "قطعة",
                }
            ],
        )

        item = Item.objects.get(pk="SKU-NEW")
        assert item.description == "Widget"
        assert item.arabic_name == "ودجت"
        assert item.quantity == 2


class TestTheLineControlsOnThePage:
    """The approved page offers add and remove, and books them as corrections."""

    def test_the_page_offers_a_way_to_add_and_to_remove_a_line(self, client, manager, approved):
        client.force_login(manager)

        html = client.get(f"/documents/{approved.pk}/edit/").content.decode()

        assert 'id="additionCorrectLines"' in html
        assert "remove-booked" in html
        assert "data-add-line" in html
        assert "data-line-template" in html
        assert 'name="new_quantity"' in html
        assert "js/document-form.js" in html

    def test_the_booked_row_keeps_its_quantity_for_the_undo(self, client, manager, approved):
        client.force_login(manager)

        html = client.get(f"/documents/{approved.pk}/edit/").content.decode()

        assert 'data-booked="4"' in html

    def test_the_manager_adds_a_missing_line_from_the_page(self, client, manager, approved, make_item):
        make_item(sku="SKU-2", quantity=0, unit="قطعة")
        line = line_of(approved)
        client.force_login(manager)

        response = client.post(
            f"/documents/{approved.pk}/correct/",
            {
                "line_id": [str(line.pk)],
                "new_quantity": ["4"],
                "sku": ["SKU-2"],
                "quantity": ["3"],
                "description": [""],
                "arabic_name": [""],
                "unit": [""],
                "reason": "a line was forgotten",
            },
        )

        assert response.status_code == 302
        correction = approved.corrections.get()
        assert correction.doc_type == StockDocument.CORRECTION_IN
        assert Item.objects.get(pk="SKU-2").quantity == 3
        assert Item.objects.get(pk="SKU-1").quantity == 9

    def test_the_manager_removes_a_line_from_the_page(self, client, manager, approved):
        line = line_of(approved)
        client.force_login(manager)

        response = client.post(
            f"/documents/{approved.pk}/correct/",
            {
                "line_id": [str(line.pk)],
                "new_quantity": ["0"],
                "reason": "entered by mistake",
            },
        )

        assert response.status_code == 302
        assert approved.corrections.get().doc_type == StockDocument.CORRECTION_OUT
        assert Item.objects.get(pk="SKU-1").quantity == 5


class TestTheDocumentPageShowsTheCorrection:
    """The operator edits an addition, opens it, and must find what he added."""

    def test_an_added_line_is_on_the_addition_page(self, client, manager, make_item):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-1",
            created_by=manager,
        )
        made = service.correct_addition(
            doc,
            user=manager,
            changes={},
            reason="line forgotten",
            new_lines=[
                {
                    "sku": "SKU-2",
                    "quantity": 7,
                    "description": "Steel bar",
                    "arabic_name": "قطعة",
                    "unit": "قطعة",
                }
            ],
        )
        client.force_login(manager)

        html = client.get(f"/documents/{doc.pk}/").content.decode()

        # The page names the correction and the article it carried.
        assert 'id="documentCorrections"' in html
        assert made[0].number in html
        assert "SKU-2" in html
        assert "line forgotten" in html

    def test_the_table_says_what_each_line_reads_after_the_correction(
        self, client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-1",
            created_by=manager,
        )
        line = doc.lines.get()
        service.correct_addition(
            doc,
            user=manager,
            changes={str(line.pk): 6},
            reason="counted 6",
        )
        client.force_login(manager)

        html = client.get(f"/documents/{doc.pk}/").content.decode()

        # 4 on the paper, +2 from the correction, 6 as it stands.
        assert "After the corrections" in html
        assert "+2" in html

    def test_a_document_without_corrections_has_no_such_card(
        self, client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-1",
            created_by=manager,
        )
        client.force_login(manager)

        html = client.get(f"/documents/{doc.pk}/").content.decode()

        assert 'id="documentCorrections"' not in html

    def test_a_correction_names_the_addition_it_corrects(
        self, client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-1",
            created_by=manager,
        )
        line = doc.lines.get()
        made = service.correct_addition(
            doc, user=manager, changes={str(line.pk): 6}, reason="counted 6"
        )
        client.force_login(manager)

        html = client.get(f"/documents/{made[0].pk}/").content.decode()

        assert "This document is a correction of" in html
        assert f'href="/documents/{doc.pk}/"' in html


class TestTheCorrectionIsAnnouncedWhereTheOperatorLands:
    def test_saving_a_correction_lands_on_the_corrections_card(
        self, client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-1",
            created_by=manager,
        )
        line = doc.lines.get()
        client.force_login(manager)

        response = client.post(
            f"/documents/{doc.pk}/correct/",
            {"line_id": [str(line.pk)], "new_quantity": ["6"], "reason": "counted 6"},
        )

        assert response.status_code == 302
        assert response["Location"] == f"/documents/{doc.pk}/#documentCorrections"

    def test_the_total_tile_reads_after_the_corrections(
        self, client, manager, make_item
    ):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-1",
            created_by=manager,
        )
        line = doc.lines.get()
        service.correct_addition(
            doc, user=manager, changes={str(line.pk): 6}, reason="counted 6"
        )
        client.force_login(manager)

        html = client.get(f"/documents/{doc.pk}/").content.decode()

        # The tile sits beside the paper total, so 4 and 6 are both visible.
        assert html.count("After the corrections") == 2
