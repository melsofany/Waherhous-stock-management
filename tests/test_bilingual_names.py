"""An item's name is shown in English and Arabic wherever it appears."""

import pytest
from django.template import Context, Template

from stock_manager import bilingual
from stock_manager import documents as service
from stock_manager.models import StockDocument, StockDocumentLine

pytestmark = pytest.mark.django_db


class TestDisplayName:
    def test_both_names_join_with_a_dash(self):
        assert bilingual.display_name("Steel pipe", "ماسورة حديد") == "Steel pipe — ماسورة حديد"

    def test_english_alone_when_there_is_no_arabic(self):
        assert bilingual.display_name("Steel pipe", "") == "Steel pipe"

    def test_arabic_alone_when_english_is_missing(self):
        assert bilingual.display_name("", "ماسورة") == "ماسورة"

    def test_the_item_exposes_it(self, make_item):
        item = make_item(sku="PIPE-1", description="Steel pipe")
        item.arabic_name = "ماسورة حديد"
        assert item.display_name == "Steel pipe — ماسورة حديد"


class TestWithArabicFilter:
    def render(self, english, arabic):
        return Template('{% load bilingual %}{{ e|with_arabic:a }}').render(Context({"e": english, "a": arabic}))

    def test_the_arabic_sits_on_its_own_right_to_left_line(self):
        html = self.render("Steel pipe", "ماسورة حديد")
        assert 'Steel pipe<br><span dir="rtl" class="sap-arabic">ماسورة حديد</span>' in html

    def test_no_arabic_leaves_only_the_english(self):
        assert self.render("Steel pipe", "") == "Steel pipe"

    def test_names_are_escaped(self):
        html = self.render("<b>x</b>", "")
        assert "<b>" not in html
        assert "&lt;b&gt;" in html


class TestDocumentLineArabic:
    def test_the_catalogue_name_wins_once_the_item_exists(self, make_item, manager):
        item = make_item(sku="PIPE-1", description="Steel pipe")
        item.arabic_name = "ماسورة حديد"
        item.save()
        document = service.create_document(
            doc_type=StockDocument.PO_RECEIPT,
            lines=[{"sku": "PIPE-1", "quantity": 2, "arabic_name": "اسم قديم"}],
            counterparty="Supplier",
            reference="PO-1",
            created_by=manager,
        )
        line = StockDocumentLine.objects.get(document=document)
        assert line.arabic == "ماسورة حديد"


class TestPagesAndApi:
    def test_the_item_serializer_carries_the_arabic_name(self, make_item):
        from stock_manager.serializers import ItemSerializer

        item = make_item(sku="PIPE-3", description="Steel pipe")
        item.arabic_name = "ماسورة"
        item.save()

        assert ItemSerializer(item).data["arabic_name"] == "ماسورة"
