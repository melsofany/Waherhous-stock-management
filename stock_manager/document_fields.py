"""The paper each kind of addition arrives on, in one place.

Goods reach the warehouse in three ways, and each way carries different paper:

* a transfer from another project carries a transfer permit and the name of the
  keeper who handed the goods over,
* a supplier delivery carries a purchase order and the date it was received,
* a site return carries the site, the engineer who returned it and its own permit.

The form used to ask one generic set of questions («Supplier / other project»,
«Purchase order / reference») whatever the type, so a clerk filing a transfer had
to guess where the transfer number belonged. Two facts now live here and nowhere
else: which fields a type asks for, and which of them the paper cannot be booked
without. The template renders the inputs, the page script shows and labels them
per type, and the view refuses a document whose required paper is missing.
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

from .models import StockDocument


@dataclass(frozen=True)
class PaperField:
    """One question the form asks, and the column that keeps the answer."""

    name: str
    label: object
    required: bool = False
    kind: str = "text"
    placeholder: object = ""
    hint: object = ""
    # The permit number and its date are written by hand after the goods are on
    # the shelf: the operator asked for them to be fillable after saving.
    later: bool = False


_PERMIT_HINT = _("The number written on the paper. It can be filled after saving.")

TRANSFER_IN_FIELDS = (
    PaperField(
        "counterparty",
        _("Project transferred from"),
        required=True,
        placeholder=_("The project the goods came from"),
    ),
    PaperField("reference", _("Transfer permit number"), required=True, placeholder="TR-2026-000123"),
    PaperField("reference_date", _("Transfer permit date"), required=True, kind="date"),
    PaperField("handed_by", _("Warehouse keeper who handed it over"), required=True),
    PaperField("representative", _("Receiver name"), required=True),
    PaperField("external_ref", _("Addition permit number"), hint=_PERMIT_HINT, later=True),
    PaperField("permit_date", _("Addition permit date"), kind="date", later=True),
    PaperField("notes", _("Notes")),
)

PO_RECEIPT_FIELDS = (
    PaperField("counterparty", _("Supplier name"), required=True),
    PaperField("reference", _("Purchase order number (PO)"), required=True, placeholder="PO-2026-000123"),
    PaperField("document_date", _("Receipt date"), required=True, kind="date"),
    PaperField("representative", _("Receiver name"), required=True),
    PaperField("external_ref", _("Addition permit number"), hint=_PERMIT_HINT, later=True),
    PaperField("permit_date", _("Addition permit date"), kind="date", later=True),
    PaperField("notes", _("Notes")),
)

SITE_RETURN_FIELDS = (
    # The operator reads «الموقع المرتجع منه» as the place of installation in the
    # project, not as a user account: the goods come back from a block or a floor,
    # and the permit names it in words. A registered site is offered beside it and
    # is optional — choosing one is what moves that site's issued quantity down.
    PaperField(
        "location",
        _("Returned from — place of installation in the project"),
        required=True,
        placeholder=_("Project / block / floor"),
        hint=_("The place written on the return permit."),
    ),
    PaperField(
        "site",
        _("Registered site (optional)"),
        kind="select",
        hint=_("Choose a site to take the quantity off its issued total."),
    ),
    PaperField("engineer_name", _("Engineer who returned it"), required=True),
    PaperField("document_date", _("Return date"), required=True, kind="date"),
    PaperField("external_ref", _("Return permit number"), hint=_PERMIT_HINT, later=True),
    PaperField("permit_date", _("Return permit date"), kind="date", later=True),
    PaperField("notes", _("Notes")),
)

#: Types with their own paper. A type that is not here (an issue, a correction,
#: a custody move) keeps the form it always had.
FIELDS_BY_TYPE = {
    StockDocument.PROJECT_TRANSFER_IN: TRANSFER_IN_FIELDS,
    StockDocument.PO_RECEIPT: PO_RECEIPT_FIELDS,
    StockDocument.SITE_RETURN: SITE_RETURN_FIELDS,
}


class PaperError(ValueError):
    """The document cannot be booked: the paper it needs is not filled in."""


def fields_for(doc_type):
    """The fields this type asks for, or None when it has no paper of its own."""
    return FIELDS_BY_TYPE.get(doc_type)


def template_spec():
    """The specification the page script reads, in the reader's language."""
    spec = {}
    for doc_type, fields in FIELDS_BY_TYPE.items():
        spec[doc_type] = [
            {
                "name": field.name,
                "label": str(field.label),
                "required": field.required,
                "kind": field.kind,
                "placeholder": str(field.placeholder),
                "hint": str(field.hint),
                "later": field.later,
            }
            for field in fields
        ]
    return spec


def _filled(field, data):
    """Whether the answer counts as given: a date must be a readable date."""
    value = (data.get(field.name) or "").strip() if hasattr(data, "get") else ""
    if not value:
        return False
    if field.kind == "date":
        from datetime import date

        try:
            date.fromisoformat(value)
        except ValueError:
            return False
    return True


def missing(doc_type, data):
    """The required answers this submission did not give, as labels."""
    fields = fields_for(doc_type)
    if not fields:
        return []
    return [str(field.label) for field in fields if field.required and not _filled(field, data)]


def paper_rows(document):
    """The paper of a saved document as rows, labelled the way its type names it.

    A transfer's ``reference`` is «رقم إذن التحويل», a delivery's is «رقم أمر
    الشراء»: the document page says which paper it is looking at instead of
    showing one generic word for three different sheets. ``name`` is the form
    field the row came from, so the page can leave out its generic twin.
    """
    labels = {field.name: str(field.label) for field in (fields_for(document.doc_type) or ())}

    def label(name, fallback):
        return labels.get(name, str(fallback))

    rows = []

    def add(name, fallback, value, ltr=False):
        if value:
            rows.append({"name": name, "label": label(name, fallback), "value": value, "ltr": ltr})

    if document.site_id:
        add("site", _("Site"), document.site.get_username())
    add("location", _("Used at / installed at"), document.location)
    add("reference", _("Reference"), document.reference, ltr=True)
    if document.reference_date:
        add("reference_date", _("Permit date"), document.reference_date.isoformat(), ltr=True)
    add("handed_by", _("Handed over by"), document.handed_by)
    add("engineer_name", _("Signed by (engineer)"), document.engineer_name)
    if document.permit_date:
        add("permit_date", _("Permit date"), document.permit_date.isoformat(), ltr=True)
    add("representative", _("Representative"), document.representative)
    return rows


def validate(doc_type, data):
    """Refuse an addition whose required paper is missing, naming the fields."""
    absent = missing(doc_type, data)
    if absent:
        raise PaperError(
            _("The addition needs: %(fields)s.") % {"fields": "، ".join(absent)}
        )
