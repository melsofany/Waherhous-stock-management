"""The paper each kind of document arrives on, in one place.

Goods reach the warehouse in three ways, and each way carries different paper:

* a transfer from another project carries a transfer permit and the name of the
  keeper who handed the goods over,
* a supplier delivery carries a purchase order and the date it was received,
* a site return carries the site, the engineer who returned it and its own permit.

Stock leaves it in three ways, and the operator's three cases are as distinct:

* a site issue carries the request number and its date, the receiver (المندوب),
  the keeper who released it (القائم بالصرف — typed, or picked from the app's
  users), where the goods are used, the engineer who signed, and the exit permit
  the gate keeps (رقم توقيع إذن الخروج),
* a transfer to another project carries the project it went to, the transfer
  permit and its date, the keeper, the receiver and the exit permit,
* a rejection / return to a supplier carries the supplier, the PO, the keeper,
  the receiver and the exit permit.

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
from .people import person_name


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
    # The store's own paper for the delivery: the PO says what was ordered, the
    # receipt permit says what arrived.
    PaperField(
        "receipt_permit_no",
        _("Receipt permit number"),
        required=True,
        placeholder="RCV-2026-000123",
        hint=_("The number on the store's receipt permit (إذن الاستلام)."),
    ),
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

SITE_ISSUE_FIELDS = (
    # The site is offered, not demanded: an issue can name its place in words
    # («بلوك 3») when the site has no account, and the server already accepts
    # either. Choosing one is what moves that site's issued total.
    PaperField(
        "site",
        _("Registered site"),
        kind="select",
        hint=_("Choose a site to take the quantity off its issued total."),
    ),
    PaperField(
        "external_ref",
        _("Issue request number"),
        required=True,
        placeholder="REQ-2026-000123",
        hint=_("The number printed on the request. The same number cannot deduct stock twice."),
    ),
    PaperField("document_date", _("Request date"), required=True, kind="date"),
    PaperField("representative", _("Receiver / representative"), required=True),
    # The operator asked for this one to be optional twice over: a name typed by
    # hand, or one of the app's users picked from the list.
    PaperField(
        "handed_by",
        _("Released by"),
        placeholder=_("Type a name, or pick an app user"),
        hint=_("Optional: type the name, or choose the person from the app's users."),
    ),
    PaperField(
        "location",
        _("Place of use / installation"),
        required=True,
        placeholder=_("Project / block / floor"),
    ),
    PaperField("engineer_name", _("Engineer who signed")),
    PaperField(
        "exit_permit_no",
        _("Exit permit signature number"),
        hint=_("The gate's number on the paper. It can be filled after saving."),
        later=True,
    ),
    PaperField("notes", _("Notes")),
)

TRANSFER_OUT_FIELDS = (
    PaperField(
        "counterparty",
        _("Project transferred to"),
        required=True,
        placeholder=_("The project the goods went to"),
    ),
    PaperField("reference", _("Transfer permit number"), required=True, placeholder="TR-2026-000123"),
    PaperField("reference_date", _("Transfer permit date"), required=True, kind="date"),
    PaperField("handed_by", _("Warehouse keeper who released it"), required=True),
    PaperField("representative", _("Receiver / representative"), required=True),
    PaperField(
        "exit_permit_no",
        _("Exit permit number"),
        hint=_("The gate's number on the paper. It can be filled after saving."),
        later=True,
    ),
    PaperField("notes", _("Notes")),
)

SUPPLIER_RETURN_FIELDS = (
    PaperField("counterparty", _("Supplier name"), required=True),
    PaperField("reference", _("Purchase order number (PO)"), required=True, placeholder="PO-2026-000123"),
    PaperField("handed_by", _("Warehouse keeper who released it"), required=True),
    PaperField("representative", _("Receiver / representative"), required=True),
    PaperField(
        "exit_permit_no",
        _("Exit permit number"),
        hint=_("The gate's number on the paper. It can be filled after saving."),
        later=True,
    ),
    PaperField("notes", _("Notes")),
)

#: Types with their own paper. A type that is not here (a correction, a custody
#: move) keeps the form it always had.
FIELDS_BY_TYPE = {
    StockDocument.PROJECT_TRANSFER_IN: TRANSFER_IN_FIELDS,
    StockDocument.PO_RECEIPT: PO_RECEIPT_FIELDS,
    StockDocument.SITE_RETURN: SITE_RETURN_FIELDS,
    StockDocument.SITE_ISSUE: SITE_ISSUE_FIELDS,
    StockDocument.PROJECT_TRANSFER_OUT: TRANSFER_OUT_FIELDS,
    StockDocument.SUPPLIER_RETURN: SUPPLIER_RETURN_FIELDS,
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
    spec = fields_for(document.doc_type) or ()
    labels = {field.name: str(field.label) for field in spec}

    def label(name, fallback):
        return labels.get(name, str(fallback))

    rows = {}

    def add(name, fallback, value, ltr=False):
        if value:
            rows[name] = {
                "name": name,
                "label": label(name, fallback),
                "value": value,
                "ltr": ltr,
            }

    if document.site_id:
        add("site", _("Site"), person_name(document.site))
    add("counterparty", _("Supplier / other project"), document.counterparty)
    add("location", _("Used at / installed at"), document.location)
    add("reference", _("Reference"), document.reference, ltr=True)
    add("receipt_permit_no", _("Receipt permit number"), document.receipt_permit_no, ltr=True)
    if document.reference_date:
        add("reference_date", _("Permit date"), document.reference_date.isoformat(), ltr=True)
    if document.document_date:
        add("document_date", _("Document date"), document.document_date.isoformat(), ltr=True)
    add("handed_by", _("Handed over by"), document.handed_by)
    add("engineer_name", _("Signed by (engineer)"), document.engineer_name)
    if document.permit_date:
        add("permit_date", _("Permit date"), document.permit_date.isoformat(), ltr=True)
    add("representative", _("Representative"), document.representative)
    add("exit_permit_no", _("Exit permit number"), document.exit_permit_no, ltr=True)

    # The type's own order, so the page reads like the form that filled it. A
    # type with no spec (a correction, a custody move) keeps the order above.
    ordered = [rows.pop(field.name) for field in spec if field.name in rows]
    return ordered + list(rows.values())


#: The paper fields the document page lets the office correct. The site is not
#: one of them: moving an issue to another site moves that site's issued total,
#: which is a different question from correcting a number.
CORRECTABLE = (
    "external_ref",
    "counterparty",
    "reference",
    "receipt_permit_no",
    "reference_date",
    "document_date",
    "permit_date",
    "handed_by",
    "representative",
    "engineer_name",
    "location",
    "exit_permit_no",
    "notes",
)


def current_values(document):
    """What the saved document already answers, as the form would post it."""
    values = {}
    for field in fields_for(document.doc_type) or ():
        if field.name == "site":
            values["site"] = str(document.site_id or "")
            continue
        value = getattr(document, field.name, "")
        values[field.name] = (
            value.isoformat() if hasattr(value, "isoformat") else str(value or "")
        )
    return values


def edit_rows(document):
    """The paper as the document page shows it for correction, in its order."""
    values = current_values(document)
    return [
        {
            "name": field.name,
            "label": str(field.label),
            "kind": field.kind,
            "required": field.required,
            "hint": str(field.hint),
            "value": values.get(field.name, ""),
        }
        for field in fields_for(document.doc_type) or ()
        if field.name in CORRECTABLE
    ]


def validate(doc_type, data):
    """Refuse an addition whose required paper is missing, naming the fields."""
    absent = missing(doc_type, data)
    if absent:
        raise PaperError(
            _("The document needs: %(fields)s.") % {"fields": "، ".join(absent)}
        )
