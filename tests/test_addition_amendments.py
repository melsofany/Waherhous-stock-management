"""A change to an approved addition: same document, needs approval, one movement.

The operator's rule is one sheet of paper, one number. An amendment is shown on
the addition itself, a manager approves it, and approval moves only the
difference — so the stock, the ledger and the paper keep saying the same thing.
"""

import pytest

from stock_manager import amendments, ledger
from stock_manager import documents as service
from stock_manager.models import (
    AdditionAmendment,
    AuditEvent,
    Item,
    StockDocument,
)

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


def stock(sku="SKU-1"):
    return Item.objects.get(pk=sku).quantity


def net_movement(sku="SKU-1"):
    """What the applied documents say moved, in the stock unit."""
    totals = ledger.totals(ledger.item_movements(Item.objects.get(pk=sku)))
    return totals[ledger.IN] - totals[ledger.OUT]


def ask(document, manager, changes=None, new_lines=None, reason="recount"):
    return amendments.request_change(
        document,
        user=manager,
        changes=changes or {},
        new_lines=new_lines or [],
        reason=reason,
    )


class TestTheChangeWaitsOnTheSameDocument:
    def test_a_requested_change_moves_nothing(self, manager, approved):
        line = line_of(approved)

        change = ask(approved, manager, {str(line.pk): "6"})

        assert change.status == AdditionAmendment.PENDING
        assert stock() == 9
        assert line_of(approved).quantity == 4

    def test_the_change_is_not_a_new_document(self, manager, approved):
        line = line_of(approved)
        before = StockDocument.objects.count()

        ask(approved, manager, {str(line.pk): "6"})

        assert StockDocument.objects.count() == before
        assert StockDocument.objects.filter(corrects=approved).count() == 0

    def test_the_addition_keeps_its_status(self, manager, approved):
        line = line_of(approved)

        ask(approved, manager, {str(line.pk): "6"})

        approved.refresh_from_db()
        assert approved.status == StockDocument.APPROVED

    def test_a_second_request_replaces_the_first(self, manager, approved):
        line = line_of(approved)
        ask(approved, manager, {str(line.pk): "6"})

        ask(approved, manager, {str(line.pk): "8"})

        assert approved.amendments.count() == 1
        assert approved.amendments.get().lines.get().quantity == 8

    def test_an_unchanged_quantity_is_not_a_change(self, manager, approved):
        line = line_of(approved)

        with pytest.raises(service.DocumentError, match="Nothing changed"):
            ask(approved, manager, {str(line.pk): "4"})

    def test_the_reason_is_required(self, manager, approved):
        line = line_of(approved)

        with pytest.raises(service.DocumentError, match="reason"):
            ask(approved, manager, {str(line.pk): "6"}, reason="   ")

    def test_a_pending_addition_is_edited_not_amended(self, manager, make_item):
        make_item(sku="SKU-1", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-1", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-501",
            created_by=manager,
            pending=True,
        )

        with pytest.raises(service.DocumentError, match="approved addition"):
            ask(doc, manager, {str(doc.lines.get().pk): "6"})

    def test_an_oracle_posted_addition_takes_no_change(self, manager, approved):
        approved.oracle_posted_at = approved.created_at
        approved.save(update_fields=["oracle_posted_at"])

        with pytest.raises(service.DocumentError, match="Oracle"):
            ask(approved, manager, {str(line_of(approved).pk): "6"})


class TestApprovalMovesOnlyTheDifference:
    def test_more_received_adds_the_difference(self, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})

        amendments.approve_change(change, user=manager)

        assert stock() == 11  # 5 + 4 + 2
        assert line_of(approved).quantity == 6

    def test_less_received_takes_the_difference_back(self, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "1"})

        amendments.approve_change(change, user=manager)

        assert stock() == 6  # 5 + 1
        assert line_of(approved).quantity == 1

    def test_a_zero_removes_the_line_and_returns_the_stock(self, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "0"})

        amendments.approve_change(change, user=manager)

        assert stock() == 5
        assert approved.lines.count() == 0

    def test_a_new_article_is_added_to_the_same_addition(self, manager, approved, make_item):
        make_item(sku="SKU-2", quantity=0, unit="شيكارة")

        change = ask(
            approved,
            manager,
            new_lines=[{"sku": "SKU-2", "quantity": 7, "unit": "شيكارة"}],
        )
        amendments.approve_change(change, user=manager)

        assert stock("SKU-2") == 7
        assert approved.lines.get(sku="SKU-2").quantity == 7
        assert StockDocument.objects.count() == 1

    def test_an_unknown_article_is_created_by_the_approval(self, manager, approved):
        change = ask(
            approved,
            manager,
            new_lines=[
                {
                    "sku": "TMP-00001",
                    "quantity": 2,
                    "description": "Widget",
                    "arabic_name": "ودجت",
                    "unit": "قطعة",
                }
            ],
        )

        amendments.approve_change(change, user=manager)

        assert Item.objects.get(pk="TMP-00001").quantity == 2

    def test_the_ledger_keeps_saying_what_the_stock_says(self, manager, approved):
        """The guard the operator asked for: no mix-up between paper and balance."""
        before_stock, before_ledger = stock(), net_movement()
        amendments.approve_change(
            ask(approved, manager, {str(line_of(approved).pk): "6"}), user=manager
        )
        amendments.approve_change(
            ask(approved, manager, {str(line_of(approved).pk): "2"}, reason="again"),
            user=manager,
        )

        assert stock() - before_stock == net_movement() - before_ledger == -2
        assert stock() == 7

    def test_the_shelf_is_a_ceiling_on_a_reduction(self, manager, approved, make_item):
        # The goods were received and then issued away: the reduction cannot
        # take the balance below zero.
        make_item(sku="SKU-3", quantity=0, unit="قطعة")
        doc = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "SKU-3", "quantity": 4}],
            counterparty="Elsewedy",
            reference="PO-502",
            created_by=manager,
        )
        service.create_document(
            doc_type=StockDocument.SITE_ISSUE,
            lines=[{"sku": "SKU-3", "quantity": 4}],
            site=None,
            location="Site A",
            created_by=manager,
        )
        change = ask(doc, manager, {str(doc.lines.get().pk): "0"})

        with pytest.raises(service.DocumentError, match="Not enough stock"):
            amendments.approve_change(change, user=manager)

        assert stock("SKU-3") == 0
        assert doc.lines.count() == 1
        change.refresh_from_db()
        assert change.status == AdditionAmendment.PENDING

    def test_an_approved_change_cannot_be_applied_twice(self, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})
        amendments.approve_change(change, user=manager)

        with pytest.raises(service.DocumentError, match="already decided"):
            amendments.approve_change(change, user=manager)

        assert stock() == 11


class TestRefusal:
    def test_a_refused_change_moves_nothing_and_stays_in_the_history(self, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})

        amendments.reject_change(change, user=manager, note="paper is right")

        change.refresh_from_db()
        assert change.status == AdditionAmendment.REJECTED
        assert stock() == 9
        assert line_of(approved).quantity == 4
        assert amendments.pending(approved) is None


class TestAnOlderCorrectionIsFoldedIn:
    def test_a_correction_booked_earlier_is_part_of_the_figure(self, manager, approved):
        """The form must show 4 + 2, or a change asking for 6 would add two more."""
        line = line_of(approved)
        correction = service.create_document(
            doc_type=StockDocument.CORRECTION_IN,
            lines=[{"sku": "SKU-1", "quantity": 2}],
            counterparty="Elsewedy",
            reference=approved.number,
            created_by=manager,
        )
        StockDocument.objects.filter(pk=correction.pk).update(corrects=approved)

        assert amendments.effective_quantities(approved)["SKU-1"] == 6

        # Asking for the figure the stock already holds is not a change: the
        # correction is part of it, so nothing would be moved twice.
        with pytest.raises(service.DocumentError, match="Nothing changed"):
            ask(approved, manager, {str(line.pk): "6"})

        amendments.approve_change(ask(approved, manager, {str(line.pk): "8"}), user=manager)

        assert stock() == 13  # 5 + 4 + 2 + 2
        assert line_of(approved).quantity == 8
        assert StockDocument.objects.filter(corrects=approved).count() == 0

    def test_the_fold_keeps_the_ledger_equal_to_the_stock(self, manager, approved):
        line = line_of(approved)
        correction = service.create_document(
            doc_type=StockDocument.CORRECTION_IN,
            lines=[{"sku": "SKU-1", "quantity": 2}],
            counterparty="Elsewedy",
            reference=approved.number,
            created_by=manager,
        )
        StockDocument.objects.filter(pk=correction.pk).update(corrects=approved)
        before_stock, before_ledger = stock(), net_movement()

        amendments.approve_change(ask(approved, manager, {str(line.pk): "8"}), user=manager)

        # The correction is no longer a document of its own, but the stock did
        # not move by folding it: the two still agree.
        assert stock() - before_stock == net_movement() - before_ledger == 2
        assert stock() == 13


class TestThePages:
    def test_the_document_page_shows_the_change_waiting(self, client, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})
        client.force_login(manager)

        html = client.get(f"/documents/{approved.pk}/").content.decode()

        assert 'id="additionAmendment"' in html
        assert "recount" in html
        assert f'name="amendment" value="{change.pk}"' in html
        assert "Approve the change and correct the stock" in html

    def test_the_document_page_has_no_card_without_a_change(self, client, manager, approved):
        client.force_login(manager)

        html = client.get(f"/documents/{approved.pk}/").content.decode()

        assert 'id="additionAmendment"' not in html

    def test_the_edit_page_posts_to_the_amendment_endpoint(self, client, manager, approved):
        client.force_login(manager)

        html = client.get(f"/documents/{approved.pk}/edit/").content.decode()

        assert f'action="/documents/{approved.pk}/amend/"' in html
        assert f'action="/documents/{approved.pk}/correct/"' not in html

    def test_the_form_shows_the_figure_the_stock_holds(self, client, manager, approved):
        line = line_of(approved)
        correction = service.create_document(
            doc_type=StockDocument.CORRECTION_IN,
            lines=[{"sku": "SKU-1", "quantity": 2}],
            counterparty="Elsewedy",
            reference=approved.number,
            created_by=manager,
        )
        StockDocument.objects.filter(pk=correction.pk).update(corrects=approved)
        client.force_login(manager)

        html = client.get(f"/documents/{approved.pk}/edit/").content.decode()

        assert 'name="new_quantity" min="0" step="1"\n                    value="6"' in html

    def test_the_web_request_creates_the_change_and_moves_nothing(self, client, manager, approved):
        line = line_of(approved)
        client.force_login(manager)

        response = client.post(
            f"/documents/{approved.pk}/amend/",
            {"line_id": [str(line.pk)], "new_quantity": ["6"], "reason": "counted 6"},
        )

        assert response.status_code == 302
        assert response["Location"] == f"/documents/{approved.pk}/#additionAmendment"
        assert stock() == 9
        assert amendments.pending(approved) is not None

    def test_the_web_decision_approves_it(self, client, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})
        client.force_login(manager)

        response = client.post(
            f"/documents/{approved.pk}/amend/decide/",
            {"amendment": str(change.pk), "action": "approve"},
        )

        assert response.status_code == 302
        assert stock() == 11

    def test_the_web_decision_refuses_it(self, client, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})
        client.force_login(manager)

        client.post(
            f"/documents/{approved.pk}/amend/decide/",
            {"amendment": str(change.pk), "action": "reject"},
        )

        assert stock() == 9
        change.refresh_from_db()
        assert change.status == AdditionAmendment.REJECTED

    def test_a_site_user_cannot_ask_for_or_approve_a_change(self, client, shop_user, manager, approved):
        change = ask(approved, manager, {str(line_of(approved).pk): "6"})
        client.force_login(shop_user)

        refused_request = client.post(
            f"/documents/{approved.pk}/amend/",
            {"line_id": [str(line_of(approved).pk)], "new_quantity": ["9"], "reason": "mine"},
        )
        refused_decision = client.post(
            f"/documents/{approved.pk}/amend/decide/",
            {"amendment": str(change.pk), "action": "approve"},
        )

        assert refused_request.status_code == 302
        assert refused_decision.status_code == 302
        assert stock() == 9
        assert approved.amendments.get().lines.get().quantity == 6


class TestTheAuditTrail:
    def test_the_request_the_approval_and_the_refusal_are_recorded(self, manager, approved):
        line = line_of(approved)
        first = ask(approved, manager, {str(line.pk): "6"})
        amendments.approve_change(first, user=manager)
        second = ask(approved, manager, {str(line.pk): "2"}, reason="again")
        amendments.reject_change(second, user=manager)

        actions = list(
            AuditEvent.objects.filter(
                action__in=[
                    AuditEvent.AMENDMENT_REQUESTED,
                    AuditEvent.AMENDMENT_APPROVED,
                    AuditEvent.AMENDMENT_REJECTED,
                ]
            ).values_list("action", flat=True)
        )
        assert actions.count(AuditEvent.AMENDMENT_REQUESTED) == 2
        assert actions.count(AuditEvent.AMENDMENT_APPROVED) == 1
        assert actions.count(AuditEvent.AMENDMENT_REJECTED) == 1


class TestTheListSaysSomethingWaits:
    def test_the_additions_list_marks_the_document(self, client, manager, approved):
        ask(approved, manager, {str(line_of(approved).pk): "6"})
        client.force_login(manager)

        html = client.get("/receipts/").content.decode()

        assert "Change waiting for approval" in html

    def test_the_list_is_quiet_without_a_change(self, client, manager, approved):
        client.force_login(manager)

        html = client.get("/receipts/").content.decode()

        assert "Change waiting for approval" not in html
