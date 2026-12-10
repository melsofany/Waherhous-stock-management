"""The movement record of one item: every addition, issue and spending line."""

from io import BytesIO

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import audit, ledger
from ..item_search import item_search_q
from ..ledger_export import workbook_bytes
from ..models import AuditEvent, Item
from ..permissions import is_site_user

MAX_MATCHES = 25
ITEM_LEDGER_URL = "/stock/ledger/"
REFUSED = _("Only warehouse staff can open the item record.")


def _resolve(query):
    """The item a query names, and the matches to offer when it names several.

    An exact Oracle code opens that item, one match is enough, and anything
    else is a list — the page and the workbook resolve the query the same way,
    so a download cannot describe a different item from the page beside it.
    """
    query = (query or "").strip()[:100]
    if not query:
        return None, []
    matches = list(
        Item.objects.select_related("internal_group")
        .filter(
            Q(sku__iexact=query)
            | Q(internal_group__code__iexact=query)
            | item_search_q(query)
        )
        .order_by("sku")[: MAX_MATCHES + 1]
    )
    exact = [m for m in matches if m.sku.lower() == query.lower()]
    if exact:
        item = exact[0]
    elif len(matches) == 1:
        item = matches[0]
    else:
        item = None
    return item, matches[:MAX_MATCHES]


def _safe_name(value):
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in value)[:60]


@login_required
def item_ledger_export(request):
    """The item's record as a workbook, read from the same rows as the page."""
    if is_site_user(request.user):
        messages.error(request, REFUSED)
        return HttpResponseRedirect("/")

    item, _matches = _resolve(request.GET.get("q"))
    if item is None:
        messages.error(request, _("No item matches that."))
        return HttpResponseRedirect(ITEM_LEDGER_URL)

    audit.record(
        user=request.user,
        action=AuditEvent.DATA_EXPORTED,
        entity="item_record",
        entity_id=item.sku,
        description=f"{item.sku} · {item.description}",
    )
    return FileResponse(
        BytesIO(workbook_bytes(item)),
        as_attachment=True,
        filename=f"SSM_ITEM_{_safe_name(item.sku)}.xlsx",
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


@ensure_csrf_cookie
@login_required
def item_ledger_page(request):
    """Find an item by code, internal code or name; show its movements."""
    if is_site_user(request.user):
        messages.error(request, REFUSED)
        return HttpResponseRedirect("/")

    query = (request.GET.get("q") or "").strip()[:100]
    item, matches = _resolve(query)

    movements = ledger.item_movements(item) if item else []
    summary = ledger.totals(movements) if item else None
    return render(
        request,
        "pages/item_ledger.html",
        {
            "query": query,
            "item": item,
            "matches": matches if item is None else [],
            "movements": movements,
            "totals": summary,
            "unconverted": summary["unconverted"] if summary else 0,
            "in_total": int(summary["in"]) if summary else 0,
            "out_total": int(summary["out"]) if summary else 0,
            "export_url": f"{ITEM_LEDGER_URL}export/?q={item.sku}" if item else "",
        },
    )
