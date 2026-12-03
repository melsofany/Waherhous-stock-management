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
