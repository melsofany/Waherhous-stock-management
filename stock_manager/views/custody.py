"""The custody page: hand a long-life item over, and take it back."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from .. import custody
from ..documents import DocumentError
from ..models import Admin, CustodyHandover, Item
from ..permissions import SITE_GROUP, is_warehouse_manager
from .document_pages import form_date
from .transfers import site_accounts

CUSTODY_URL = "/custody/"


def _item_from_post(raw):
    """The form accepts the Oracle code or the row id the picker lists."""
    raw = (raw or "").strip()
    if not raw:
        return None
    item = Item.objects.filter(sku=raw).first()
    if item is not None or not raw.isdigit():
        return item
    return Item.objects.filter(pk=int(raw)).first()


def _site_from_post(request):
    raw = (request.POST.get("site") or "").strip()
    if not raw:
        return None
    if not raw.isdigit():
        return None
    return User.objects.filter(pk=int(raw), groups__name=SITE_GROUP).first()


@ensure_csrf_cookie
@login_required
def custody_page(request):
    """The custody catalogue, the open handovers and the two actions."""
    manager = is_warehouse_manager(request.user)
    if request.method == "POST":
        if not manager:
            messages.error(
                request, _("Only a warehouse manager can record custody.")
            )
            return HttpResponseRedirect(CUSTODY_URL)
        action = request.POST.get("action", "")
        try:
            if action == "handover":
                item = _item_from_post(request.POST.get("sku"))
                if item is None:
                    raise custody.CustodyError(_("Item not found."))
                row = custody.handover(
                    item=item,
                    quantity=request.POST.get("quantity", ""),
                    holder_name=request.POST.get("holder_name", ""),
                    holder_national_id=request.POST.get("national_id", ""),
                    site=_site_from_post(request),
                    handed_at=form_date(request.POST.get("handed_at")),
                    note=request.POST.get("note", ""),
                    paper_no=request.POST.get("paper_no", ""),
                    user=request.user,
                )
                messages.success(
                    request,
                    _("%(sku)s was handed over to %(holder)s as custody.")
                    % {"sku": row.item.sku, "holder": row.holder_name},
                )
            elif action == "return":
                raw = (request.POST.get("handover") or "").strip()
                row = (
                    CustodyHandover.objects.filter(pk=int(raw)).first()
                    if raw.isdigit()
                    else None
                )
                if row is None:
                    raise custody.CustodyError(_("Custody not found."))
                custody.return_custody(
                    handover=row,
                    quantity=request.POST.get("quantity", ""),
                    returned_at=form_date(request.POST.get("returned_at")),
                    note=request.POST.get("note", ""),
                    paper_no=request.POST.get("paper_no", ""),
                    user=request.user,
                )
                messages.success(
                    request,
                    _("The return of %(sku)s from %(holder)s was recorded.")
                    % {"sku": row.item.sku, "holder": row.holder_name},
                )
            elif action == "catalogue":
                changed = 0
                for key, item_id in request.POST.items():
                    if not key.startswith("item_"):
                        continue
                    index = key.removeprefix("item_")
                    item = Item.objects.filter(pk=item_id).first()
                    if item is None:
                        continue
                    flag = bool(request.POST.get(f"custody_{index}"))
                    if item.is_custody != flag:
                        custody.set_custody(item, flag, request.user)
                        changed += 1
                messages.success(
                    request,
                    _("The custody catalogue was saved. %(count)s items changed.")
                    % {"count": changed},
                )
            else:
                messages.error(request, _("Unknown action."))
        except (custody.CustodyError, DocumentError) as exc:
            messages.error(request, str(exc))
        return HttpResponseRedirect(CUSTODY_URL)

    site = None if manager else request.user
    query = (request.GET.get("q") or "").strip()
    rows = custody.catalogue(query) if manager else []
    return render(
        request,
        "pages/custody.html",
        {
            "is_manager": manager,
            "sites": site_accounts() if manager else [],
            "open_rows": custody.open_handovers(site),
            "returns": custody.recent_returns(site),
            "catalogue": rows,
            "custody_items": custody.custody_items() if manager else [],
            "query": query,
            "summary": custody.summary(site),
        },
    )


@login_required
def custody_receipt(request, pk):
    """The signed paper for one handover, ready to print."""
    row = (
        CustodyHandover.objects.select_related("item", "site", "document")
        .prefetch_related("returns")
        .filter(pk=pk)
        .first()
    )
    if row is None:
        raise Http404("Custody not found")
    if not is_warehouse_manager(request.user) and row.site_id != request.user.pk:
        raise Http404("Custody not found")
    return render(
        request,
        "pages/custody_print.html",
        {
            "row": row,
            "project": Admin.get_project(),
            "returns": row.returns.all(),
        },
    )
