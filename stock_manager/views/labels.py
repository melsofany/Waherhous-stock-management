"""Item labels: the barcode image, the label picker and the printable item cards."""

from collections import defaultdict
from types import SimpleNamespace

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import (
    Response,
)  # For returning HTTP responses in REST framework

from .. import audit
from ..barcodes import BarcodeError, barcode_value, render_barcode_svg
from ..models import (
    Admin,
    AuditEvent,
    Item,
)
from ..permissions import is_warehouse_manager

#: The most copies one print request may ask for.
MAX_COPIES = 400


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def item_barcode(request, sku):
    """The Code 128 barcode for one item, as a standalone SVG document.

    A grouped item answers with its internal code, so the same barcode covers
    every Oracle code of the article. An unknown value is still rendered as
    given, which keeps the endpoint usable for a code that is not in the
    catalogue yet.
    """
    item = Item.objects.filter(sku=sku).select_related("internal_group").first()
    try:
        svg = render_barcode_svg(barcode_value(item) if item else sku)
    except BarcodeError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    response = HttpResponse(svg, content_type="image/svg+xml")
    response["Cache-Control"] = "private, max-age=86400"
    return response


@login_required
def print_labels(request):
    """Printable label sheet: one barcode per selected item, ``copies`` each.

    The barcode carries the internal code, so one label covers every Oracle code
    of the article; the Oracle codes themselves are printed under it.
    """
    raw = request.GET.get("skus") or request.GET.get("sku") or ""
    skus = [value.strip() for value in raw.split(",") if value.strip()]
    try:
        copies = min(max(int(request.GET.get("copies", 1)), 1), MAX_COPIES)
    except (TypeError, ValueError):
        copies = 1

    items, errors = [], []
    if skus:
        selected = list(
            Item.objects.filter(sku__in=skus).select_related("internal_group")
        )
        found = {item.sku: item for item in selected}
        group_ids = {
            item.internal_group_id for item in selected if item.internal_group_id
        }
        codes_by_group = defaultdict(list)
        for group_id, code in (
            Item.objects.filter(internal_group_id__in=group_ids, is_active=True)
            .order_by("sku")
            .values_list("internal_group_id", "sku")
        ):
            codes_by_group[group_id].append(code)

        for sku in skus:
            item = found.get(sku)
            if item is None:
                errors.append(_("Item %(sku)s was not found.") % {"sku": sku})
                continue
            value = barcode_value(item)
            try:
                svg = render_barcode_svg(value)
            except BarcodeError as exc:
                errors.append(f"{sku}: {exc}")
                continue
            items.append(
                {
                    "item": item,
                    "internal_code": item.internal_code,
                    "oracle_codes": codes_by_group.get(item.internal_group_id)
                    or [item.sku],
                    "svg": svg,
                }
            )

    return render(
        request,
        "labels.html",
        {"items": items, "copies": copies, "copies_range": range(copies), "errors": errors},
    )


@login_required
def print_item_cards(request):
    """Printable item cards, laid out like the stock card sheet.

    ``/labels/cards/?cards=SKU:COPIES,…`` renders each selected Oracle code as
    many cards as it has copies; ``?skus=…`` is one copy each. The card shows the
    project from the App Configuration page, the internal code with its own
    barcode, every Oracle code that belongs to that internal code, the unit, the
    description and the Arabic name. The browser's print dialog prints them or
    saves them as a PDF.
    """
    requested = []  # [(sku, copies)] in the order the operator picked them
    spec = (request.GET.get("cards") or "").strip()
    if spec:
        for part in spec.split(","):
            sku, _sep, count = part.strip().rpartition(":")
            if not sku:
                continue
            try:
                copies = min(max(int(count), 0), MAX_COPIES)
            except ValueError:
                copies = 1
            requested.append((sku.strip(), copies))
    else:
        raw = request.GET.get("skus") or request.GET.get("sku") or ""
        requested = [(v.strip(), 1) for v in raw.split(",") if v.strip()]

    skus = [sku for sku, _copies in requested]
    cards, errors = [], []
    if skus:
        selected = list(
            Item.objects.filter(sku__in=skus).select_related("internal_group")
        )
        found = {item.sku: item for item in selected}
        group_ids = {
            item.internal_group_id for item in selected if item.internal_group_id
        }
        codes_by_group = defaultdict(list)
        for group_id, code in (
            Item.objects.filter(internal_group_id__in=group_ids, is_active=True)
            .order_by("sku")
            .values_list("internal_group_id", "sku")
        ):
            codes_by_group[group_id].append(code)

        for sku, copies in requested:
            item = found.get(sku)
            if item is None:
                errors.append(_("Item %(sku)s was not found.") % {"sku": sku})
                continue
            if copies == 0:
                continue
            try:
                svg = render_barcode_svg(barcode_value(item))
            except BarcodeError as exc:
                errors.append(f"{sku}: {exc}")
                continue
            card = {
                "item": item,
                "internal_code": item.internal_code,
                "oracle_codes": codes_by_group.get(item.internal_group_id)
                or [item.sku],
                "barcode_svg": svg,
            }
            cards.extend([card] * copies)

    settings = Admin.get_card_settings()
    return render(
        request,
        "item_cards.html",
        {
            "cards": cards,
            "errors": errors,
            "project": settings,
            "card_direction": settings["direction"],
            "card_orientation": settings["orientation"],
        },
    )


#: How many typed rows one submission prints. A project's items are printed in
#: one go, so the sheet takes 400 rows — and says so when the submission carries
#: more, instead of quietly dropping the rest, which is what the old limit of 60
#: did (the operator typed 80 and got 60 cards).
MANUAL_CARD_ROWS = 400
#: A row may ask for up to ``MAX_COPIES`` copies of the same card, so 400 rows
#: could mean 160,000 pages. Past this many cards the sheet refuses and names the
#: number, rather than handing a browser a page that never finishes printing.
MANUAL_CARD_LIMIT = 4000


@login_required
def manual_item_cards(request):
    """Cards for items that are not in the catalogue, typed in by the operator.

    Used for other projects and stores: the card carries whatever the operator
    types, and nothing is saved. No item is created, no stock balance is
    touched and no audit event is written. The barcode is drawn from the typed
    internal code, the same way the catalogue cards draw it.
    """
    if request.method != "POST":
        return render(
            request,
            "pages/manual_item_cards.html",
            {
                "form": _manual_form_defaults(),
                "errors": [],
                "max_copies": MAX_COPIES,
                "max_rows": MANUAL_CARD_ROWS,
                "max_cards": MANUAL_CARD_LIMIT,
            },
        )

    data = request.POST
    project_name = (data.get("project_name") or "").strip()[:120]
    project_code = (data.get("project_code") or "").strip()[:20]
    direction = data.get("card_direction") or "rtl"
    orientation = data.get("card_orientation") or "portrait"
    if direction not in {"rtl", "ltr"}:
        direction = "rtl"
    if orientation not in {"portrait", "landscape"}:
        orientation = "portrait"

    columns = {
        name: data.getlist(name)
        for name in (
            "internal_code",
            "oracle_codes",
            "sub_inventory",
            "unit",
            "description",
            "arabic_name",
            "copies",
        )
    }
    # The longest column is the number of rows typed: a row that names only an
    # internal code is still a row, and counting the descriptions alone would
    # drop it.
    posted_rows = max((len(values) for values in columns.values()), default=0)
    row_count = min(posted_rows, MANUAL_CARD_ROWS)

    cards, errors = [], []
    if posted_rows > MANUAL_CARD_ROWS:
        errors.append(
            _("%(extra)s rows were not printed: one sheet takes at most %(limit)s rows.")
            % {"extra": posted_rows - MANUAL_CARD_ROWS, "limit": MANUAL_CARD_ROWS}
        )
    for index in range(row_count):
        def field(name, limit):
            values = columns[name]
            return (values[index] if index < len(values) else "").strip()[:limit]

        internal_code = field("internal_code", 100)
        description = field("description", 250)
        if not (internal_code or description):
            continue  # a blank row
        arabic = field("arabic_name", 250)
        if not (description and arabic):
            # A card carries both names: the English one and the Arabic one.
            errors.append(
                f"{internal_code or description}: "
                + _("enter the English and the Arabic name of the item.")
            )
            continue
        try:
            copies = min(max(int(field("copies", 3) or 1), 0), MAX_COPIES)
        except ValueError:
            copies = 1
        if copies == 0:
            continue

        svg = ""
        if internal_code:
            try:
                svg = render_barcode_svg(internal_code)
            except BarcodeError as exc:
                errors.append(f"{internal_code}: {exc}")
                continue
        oracle_codes = [
            code.strip()[:100]
            for code in field("oracle_codes", 1000).replace("\n", ",").split(",")
            if code.strip()
        ]
        if len(cards) + copies > MANUAL_CARD_LIMIT:
            errors.append(
                _("The sheet prints at most %(limit)s cards at once: %(code)s and the rows after it were not printed.")
                % {
                    "limit": MANUAL_CARD_LIMIT,
                    "code": internal_code or description,
                }
            )
            break
        card = {
            "item": SimpleNamespace(
                sub_inventory=field("sub_inventory", 120),
                unit=field("unit", 20),
                description=description,
                arabic_name=field("arabic_name", 250),
            ),
            "internal_code": internal_code,
            "oracle_codes": oracle_codes,
            "barcode_svg": svg,
        }
        cards.extend([card] * copies)

    if not cards:
        errors.append(_("Fill in at least one item card: an internal code or a description."))
        return render(
            request,
            "pages/manual_item_cards.html",
            {
                "form": {
                    "project_name": project_name,
                    "project_code": project_code,
                    "direction": direction,
                    "orientation": orientation,
                    "rows": _rows_from_post(columns, row_count),
                },
                "errors": errors,
                "max_copies": MAX_COPIES,
                "max_rows": MANUAL_CARD_ROWS,
                "max_cards": MANUAL_CARD_LIMIT,
            },
        )

    return render(
        request,
        "item_cards.html",
        {
            "cards": cards,
            "errors": errors,
            "project": {"name": project_name, "code": project_code},
            "card_direction": direction,
            "card_orientation": orientation,
        },
    )


def _manual_form_defaults():
    settings = Admin.get_card_settings()
    return {
        "project_name": settings["name"],
        "project_code": settings["code"],
        "direction": settings["direction"],
        "orientation": settings["orientation"],
        "rows": [_blank_row()],
    }


def _blank_row():
    return {
        "internal_code": "",
        "oracle_codes": "",
        "sub_inventory": "",
        "unit": "",
        "description": "",
        "arabic_name": "",
        "copies": "1",
    }


def _rows_from_post(columns, row_count):
    rows = []
    for index in range(row_count):
        row = _blank_row()
        for name in row:
            values = columns.get(name, [])
            if index < len(values):
                row[name] = values[index]
        rows.append(row)
    return rows or [_blank_row()]


CARD_SETTINGS_URL = "/labels/card-settings/"


@login_required
def item_card_settings(request):
    """The project header, card direction and the per-item SUB/Arabic name."""
    if not is_warehouse_manager(request.user):
        messages.error(request, _("Only a warehouse manager can change the item card."))
        return HttpResponseRedirect("/labels/")

    config = Admin.objects.first()
    if config is None:
        config = Admin.objects.create(id=1)

    if request.method == "POST":
        config.project_name = (request.POST.get("project_name") or "").strip()[:120]
        config.project_code = (request.POST.get("project_code") or "").strip()[:20]
        direction = request.POST.get("card_direction") or "rtl"
        orientation = request.POST.get("card_orientation") or "portrait"
        if direction not in {"rtl", "ltr"}:
            direction = "rtl"
        if orientation not in {"portrait", "landscape"}:
            orientation = "portrait"
        config.card_direction = direction
        config.card_orientation = orientation
        config.save(
            update_fields=[
                "project_name",
                "project_code",
                "card_direction",
                "card_orientation",
            ]
        )
        audit.record(
            user=request.user,
            action=AuditEvent.SETTINGS_CHANGED,
            entity="settings",
            entity_id="item_card",
            description=f"{config.project_code or '—'} · {direction} · {orientation}",
        )

        changed = 0
        for key, item_id in request.POST.items():
            if not key.startswith("item_"):
                continue
            index = key.removeprefix("item_")
            item = Item.objects.filter(pk=item_id).first()
            if item is None:
                continue
            sub_inventory = (request.POST.get(f"sub_{index}") or "").strip()[:120]
            arabic_name = (request.POST.get(f"arabic_{index}") or "").strip()[:250]
            if (item.sub_inventory, item.arabic_name) == (sub_inventory, arabic_name):
                continue
            item.sub_inventory = sub_inventory
            item.arabic_name = arabic_name
            item.save(update_fields=["sub_inventory", "arabic_name"])
            changed += 1
            audit.record(
                user=request.user,
                action=AuditEvent.ITEM_UPDATED,
                entity="item",
                entity_id=item.pk,
                description=_("Item card fields: SUB and Arabic name"),
            )
        messages.success(
            request,
            _("The item card settings were saved. %(count)s items were updated.")
            % {"count": changed},
        )
        return HttpResponseRedirect(CARD_SETTINGS_URL)

    query = (request.GET.get("q") or "").strip()
    items = Item.objects.filter(is_active=True)
    if query:
        items = items.filter(
            Q(sku__icontains=query)
            | Q(description__icontains=query)
            | Q(sub_inventory__icontains=query)
            | Q(arabic_name__icontains=query)
        )
    return render(
        request,
        "pages/item_card_settings.html",
        {
            "config": config,
            "items": items.order_by("sku")[:300],
            "query": query,
            "directions": [
                (value, _(label))
                for value, label in Admin._meta.get_field("card_direction").choices
            ],
            "orientations": [
                (value, _(label))
                for value, label in Admin._meta.get_field("card_orientation").choices
            ],
        },
    )
