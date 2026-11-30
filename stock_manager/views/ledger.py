"""The movement record of one item: every addition, issue and spending line."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import ledger
from ..models import Item
from ..permissions import is_site_user

MAX_MATCHES = 25


@ensure_csrf_cookie
@login_required
def item_ledger_page(request):
    """Find an item by code, internal code or name; show its movements."""
    if is_site_user(request.user):
        messages.error(request, _("Only warehouse staff can open the item record."))
        return HttpResponseRedirect("/")

    query = (request.GET.get("q") or "").strip()[:100]
    item = None
    matches = []
    if query:
        matches = list(
            Item.objects.select_related("internal_group")
            .filter(
                Q(sku__iexact=query)
                | Q(internal_group__code__iexact=query)
                | Q(sku__icontains=query)
                | Q(description__icontains=query)
                | Q(arabic_name__icontains=query)
            )
            .order_by("sku")[: MAX_MATCHES + 1]
        )
        exact = [m for m in matches if m.sku.lower() == query.lower()]
        if exact:
            item = exact[0]
        elif len(matches) == 1:
            item = matches[0]
        matches = matches[:MAX_MATCHES]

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
        },
    )
