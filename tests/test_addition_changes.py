"""Changing an addition, and finding one."""

from datetime import date

import pytest

from stock_manager import additions
from stock_manager import documents as service
from stock_manager.models import AuditEvent, Item, StockDocument

pytestmark = pytest.mark.django_db


@pytest.fixture
def stock_item(make_item):
    return make_item(sku="SKU-1", quantity=5, unit="قطعة")


def addition(manager, lines, **extra):
    return service.create_document(
        doc_type=extra.pop("doc_type", StockDocument.PO_RECEIPT),
        lines=lines,
        counterparty=extra.pop("counterparty", "Elsewedy"),
        reference=extra.pop("reference", "PO-100"),
        created_by=manager,
        **extra,
    )


def new_item_line(sku="SKU-NEW", quantity=3):
    return {"sku": sku, "quantity": quantity, "description": "New widget", "arabic_name": "ودجت"}


class TestEditPending:
    def test_a_pending_addition_changes_its_lines_and_details(self, manager, stock_item):
        doc = addition(manager, [new_item_line()], pending=True)

        service.edit_addition(
            doc,
            user=manager,
            header={"counterparty": "Orascom", "reference": "PO-200"},
            lines=[{"sku": "SKU-1", "quantity": 7, "description": "", "arabic_name": "", "unit": ""}],
        )

        doc.refresh_from_db()
        assert doc.counterparty == "Orascom"
        assert doc.reference == "PO-200"
        assert [(l.sku, l.quantity) for l in doc.lines.all()] == [("SKU-1", 7)]
        assert doc.status == StockDocument.PENDING
        assert Item.objects.get(pk="SKU-1").quantity == 5  # nothing moved yet

    def test_a_pending_addition_can_change_its_type_within_additions(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 2}], pending=True)

        service.edit_addition(
            doc,
            user=manager,
            header={"doc_type": StockDocument.PROJECT_TRANSFER_IN, "counterparty": "Project B"},
        )

        doc.refresh_from_db()
        assert doc.doc_type == StockDocument.PROJECT_TRANSFER_IN

    def test_a_new_item_without_both_names_is_refused_and_nothing_changes(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 2}], pending=True)

        with pytest.raises(service.DocumentError, match="SKU-NEW"):
            service.edit_addition(
                doc,
                user=manager,
                header={},
                lines=[{"sku": "SKU-NEW", "quantity": 1, "description": "X", "arabic_name": ""}],
            )

        doc.refresh_from_db()
        assert [(l.sku, l.quantity) for l in doc.lines.all()] == [("SKU-1", 2)]

    def test_a_site_return_cannot_change_to_a_type_that_needs_no_site_without_a_location(
        self, manager, stock_item, shop_user
    ):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 1}], pending=True, doc_type=StockDocument.SITE_RETURN, site=shop_user)

        service.edit_addition(doc, user=manager, header={"location": ""}, lines=None)

        doc.refresh_from_db()
        assert doc.site == shop_user  # the site stays, so the return is still valid
        assert doc.location == ""

    def test_changing_to_a_site_type_without_a_site_is_refused(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 1}], pending=True)

        with pytest.raises(service.DocumentError, match="site"):
            service.edit_addition(doc, user=manager, header={"doc_type": StockDocument.SITE_RETURN, "location": ""})

        doc.refresh_from_db()
        assert doc.doc_type == StockDocument.PO_RECEIPT


class TestEditApproved:
    def test_an_approved_addition_changes_its_details_only(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        assert Item.objects.get(pk="SKU-1").quantity == 9

        service.edit_addition(doc, user=manager, header={"reference": "PO-FIXED", "notes": "checked"})

        doc.refresh_from_db()
        assert doc.reference == "PO-FIXED"
        assert doc.notes == "checked"
        assert Item.objects.get(pk="SKU-1").quantity == 9

    def test_an_approved_addition_refuses_a_line_change(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])

        with pytest.raises(service.DocumentError, match="lines"):
            service.edit_addition(doc, user=manager, header={}, lines=[{"sku": "SKU-1", "quantity": 1}])

        assert Item.objects.get(pk="SKU-1").quantity == 9

    def test_the_change_is_recorded_in_the_audit_trail(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])

        service.edit_addition(doc, user=manager, header={"reference": "PO-AUDIT"})

        event = AuditEvent.objects.get(action=AuditEvent.DOCUMENT_EDITED)
        assert event.entity_id == str(doc.pk)
        assert "reference" in event.description

    def test_the_document_number_can_be_typed_on_an_approved_addition(
        self, manager, stock_item
    ):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        assert doc.external_ref is None

        service.edit_addition(doc, user=manager, header={"external_ref": " 6042 "})

        doc.refresh_from_db()
        assert doc.external_ref == "6042"
        assert Item.objects.get(pk="SKU-1").quantity == 9  # the stock is untouched
        event = AuditEvent.objects.get(action=AuditEvent.DOCUMENT_EDITED)
        assert "external_ref" in event.description

    def test_a_document_number_already_on_another_document_is_refused(
        self, manager, stock_item
    ):
        first = addition(manager, [{"sku": "SKU-1", "quantity": 1}], external_ref="6042")
        second = addition(manager, [{"sku": "SKU-1", "quantity": 1}])

        with pytest.raises(service.DocumentError, match=first.number):
            service.edit_addition(second, user=manager, header={"external_ref": "6042"})

        second.refresh_from_db()
        assert second.external_ref is None

    def test_the_same_document_keeps_its_own_number(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 1}], external_ref="6042")

        service.edit_addition(doc, user=manager, header={"external_ref": "6042"})

        doc.refresh_from_db()
        assert doc.external_ref == "6042"
        assert not AuditEvent.objects.filter(action=AuditEvent.DOCUMENT_EDITED).exists()

    def test_a_document_number_can_be_cleared(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 1}], external_ref="6042")

        service.edit_addition(doc, user=manager, header={"external_ref": ""})

        doc.refresh_from_db()
        assert doc.external_ref is None

    def test_nothing_changed_is_not_recorded(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])

        service.edit_addition(doc, user=manager, header={"reference": "PO-100"})

        assert not AuditEvent.objects.filter(action=AuditEvent.DOCUMENT_EDITED).exists()

    def test_a_rejected_addition_cannot_change(self, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}], pending=True)
        StockDocument.objects.filter(pk=doc.pk).update(status=StockDocument.REJECTED)

        with pytest.raises(service.DocumentError, match="rejected"):
            service.edit_addition(doc, user=manager, header={"reference": "NO"})

    def test_an_issue_is_not_an_addition(self, manager, stock_item, shop_user):
        issue = service.create_document(
            doc_type=StockDocument.SITE_ISSUE, lines=[{"sku": "SKU-1", "quantity": 1}], site=shop_user, created_by=manager
        )

        with pytest.raises(service.DocumentError, match="addition"):
            service.edit_addition(issue, user=manager, header={"reference": "NO"})


class TestSearch:
    @pytest.fixture
    def three(self, manager, stock_item, make_item):
        make_item(sku="SKU-2", quantity=0, unit="متر")
        first = addition(
            manager, [{"sku": "SKU-1", "quantity": 1}], reference="PO-AAA", receipt_permit_no="RCV-AAA"
        )
        second = addition(
            manager,
            [{"sku": "SKU-2", "quantity": 1}],
            reference="PO-BBB",
            counterparty="Orascom",
            receipt_permit_no="RCV-BBB",
        )
        pending = addition(
            manager, [{"sku": "SKU-1", "quantity": 2}], reference="PO-CCC", pending=True
        )
        StockDocument.objects.filter(pk=first.pk).update(document_date=date(2026, 11, 1))
        StockDocument.objects.filter(pk=second.pk).update(document_date=date(2026, 11, 20))
        StockDocument.objects.filter(pk=pending.pk).update(document_date=date(2026, 11, 25))
        return {"first": first, "second": second, "pending": pending}

    def numbers(self, params):
        return [d.number for d in additions.search(params)]

    def test_by_reference(self, three):
        assert self.numbers({"q": "PO-BBB"}) == [three["second"].number]

    def test_by_supplier(self, three):
        assert self.numbers({"q": "orascom"}) == [three["second"].number]

    def test_by_receipt_permit_number_in_the_text_box(self, three):
        assert self.numbers({"q": "RCV-BBB"}) == [three["second"].number]

    def test_by_the_receipt_permit_field(self, three):
        assert self.numbers({"receipt_permit": "RCV-AAA"}) == [three["first"].number]

    def test_by_item_code_finds_every_addition_of_that_item(self, three):
        found = self.numbers({"q": "SKU-2"})
        assert found == [three["second"].number]

    def test_by_number(self, three):
        assert self.numbers({"q": three["first"].number}) == [three["first"].number]

    def test_by_status(self, three):
        assert self.numbers({"status": StockDocument.PENDING}) == [three["pending"].number]

    def test_by_date_range(self, three):
        found = self.numbers({"date_from": "2026-11-15", "date_to": "2026-11-30"})
        assert set(found) == {three["second"].number, three["pending"].number}

    def test_an_issue_never_shows_up(self, three, manager, shop_user):
        issue = service.create_document(
            doc_type=StockDocument.SITE_ISSUE, lines=[{"sku": "SKU-1", "quantity": 1}], site=shop_user, created_by=manager
        )

        found = self.numbers({"q": "SKU-1"})
        assert set(found) == {three["first"].number, three["pending"].number}
        assert issue.number not in found

    def test_no_filter_means_no_search(self):
        assert additions.has_filter({}) is False
        assert additions.has_filter({"q": "  "}) is False


class TestPages:
    def test_the_edit_page_opens_for_the_manager(self, client, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        client.force_login(manager)

        response = client.get(f"/documents/{doc.pk}/edit/")

        assert response.status_code == 200
        assert 'id="additionEditLines"' in response.content.decode()

    def test_a_site_user_is_sent_back_from_the_edit_page(self, client, shop_user, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        client.force_login(shop_user)

        response = client.get(f"/documents/{doc.pk}/edit/")

        assert response.status_code == 302
        assert response["Location"] == f"/documents/{doc.pk}/"

    def test_saving_an_approved_addition_updates_its_reference(self, client, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        client.force_login(manager)

        response = client.post(
            f"/documents/{doc.pk}/edit/",
            {"counterparty": "Elsewedy", "reference": "PO-NEW", "document_date": "2026-11-02", "notes": ""},
        )

        assert response.status_code == 302
        doc.refresh_from_db()
        assert doc.reference == "PO-NEW"
        assert doc.document_date == date(2026, 11, 2)

    def test_the_edit_page_carries_the_document_number(self, client, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}], external_ref="6042")
        client.force_login(manager)

        body = client.get(f"/documents/{doc.pk}/edit/").content.decode()

        assert 'name="external_ref"' in body
        assert 'value="6042"' in body

    def test_the_page_saves_a_typed_document_number(self, client, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        client.force_login(manager)

        response = client.post(
            f"/documents/{doc.pk}/edit/",
            {
                "counterparty": "Elsewedy",
                "reference": "PO-100",
                "external_ref": "D/N 6042",
                "notes": "",
            },
        )

        assert response.status_code == 302
        doc.refresh_from_db()
        assert doc.external_ref == "D/N 6042"

    def test_the_additions_page_finds_an_addition_by_number(self, client, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}], reference="PO-FIND")
        client.force_login(manager)

        response = client.get("/receipts/", {"q": "PO-FIND"})
        html = response.content.decode()

        assert 'id="additionSearchResults"' in html
        assert doc.number in html

    def test_the_additions_page_finds_an_addition_by_its_receipt_permit(
        self, client, manager, stock_item
    ):
        doc = addition(
            manager,
            [{"sku": "SKU-1", "quantity": 4}],
            reference="PO-PERMIT",
            receipt_permit_no="RCV-2026-777",
        )
        client.force_login(manager)

        response = client.get("/receipts/", {"receipt_permit": "RCV-2026-777"})
        html = response.content.decode()

        assert 'id="additionSearchResults"' in html
        assert doc.number in html
        assert "RCV-2026-777" in html
        assert 'name="receipt_permit"' in html
        # A submitted search opens on its own tab; the form is not the landing panel.
        assert 'data-tab="search" aria-selected="true"' in html

    def test_the_document_page_links_to_edit_for_the_manager(self, client, manager, stock_item):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}])
        client.force_login(manager)

        response = client.get(f"/documents/{doc.pk}/")

        assert f"/documents/{doc.pk}/edit/" in response.content.decode()


class TestLinesOnThePage:
    """Adding and removing lines from the edit page, not only from the service."""

    def test_a_pending_addition_adds_and_removes_lines_from_the_page(
        self, client, manager, stock_item, make_item
    ):
        make_item(sku="SKU-2", quantity=1, unit="قطعة")
        doc = addition(
            manager,
            [{"sku": "SKU-1", "quantity": 4}, {"sku": "SKU-2", "quantity": 2}],
            pending=True,
        )
        client.force_login(manager)

        # SKU-2's row is gone, SKU-1's quantity is changed, SKU-3 is a new line.
        response = client.post(
            f"/documents/{doc.pk}/edit/",
            {
                "counterparty": "Elsewedy",
                "reference": "PO-100",
                "sku": ["SKU-1", "SKU-3", ""],
                "quantity": ["6", "5", ""],
                "description": ["", "New article", ""],
                "arabic_name": ["", "صنف جديد", ""],
                "unit": ["", "قطعة", ""],
            },
        )

        assert response.status_code == 302
        doc.refresh_from_db()
        assert sorted((l.sku, l.quantity) for l in doc.lines.all()) == [
            ("SKU-1", 6),
            ("SKU-3", 5),
        ]
        # Nothing moved: the addition is still waiting for approval.
        assert Item.objects.get(pk="SKU-1").quantity == 5
        assert not Item.objects.filter(pk="SKU-3").exists()

    def test_the_pending_page_offers_the_add_and_remove_controls(
        self, client, manager, stock_item
    ):
        doc = addition(manager, [{"sku": "SKU-1", "quantity": 4}], pending=True)
        client.force_login(manager)

        html = client.get(f"/documents/{doc.pk}/edit/").content.decode()

        assert "data-add-line" in html
        assert "remove-line" in html
        assert "data-line-template" in html
        assert 'data-document-lines' in html
        assert "js/document-form.js" in html
