"""The warehouse views, grouped by the job they serve.

Each submodule owns one part of the app; this package re-exports the names the
URL configuration and the other apps use, so ``from stock_manager.views import
x`` keeps working. Nothing here holds logic.

- ``items``          the stock table API (items, shop stock)
- ``transfers``      moving stock to the sites, and the site list
- ``receipts``       goods receipts against a supplier PO
- ``issues``         approving site requests, the issues report, company permits
- ``spending``       spending sheets, issue vouchers and the Oracle hand-off
- ``document_pages`` the stock document pages and the helpers they share
- ``document_api``   the stock documents API
- ``attachments``    the pages attached to a document (permits, scans)
- ``reconcile``      missing paperwork: the reconciliation page and its export
- ``oracle``         the daily Oracle sheet and the balance comparison
- ``labels``         barcodes, the label picker and the item cards
- ``spreadsheet``    Excel export and import
- ``config``         app configuration and the edit lock
- ``session``        sign-in, language, the signed-in user and the overview
"""

from .config import app_config, get_edit_lock_status, set_edit_lock_status
from .document_api import (
    decide_stock_document_api,
    item_lookup_api,
    stock_documents_api,
)
from .document_pages import (
    decide_document,
    document_detail,
    document_paper,
    document_photo,
    stock_page,
)
from .attachments import attach_pages, attachment_file, remove_page
from .addition_changes import addition_amend, addition_edit, amendment_decide
from .ledger import item_ledger_export, item_ledger_page
from .issues import (
    issue_permits_page,
    issue_to_site,
    issues_page,
    issues_report_page,
    release_site_requests,
)
from .items import ItemViewSet, ShopItemViewSet
from .labels import (
    MAX_COPIES,
    item_barcode,
    item_card_settings,
    manual_item_cards,
    print_item_cards,
    print_labels,
)
from .receipts import list_receipts, receipts_page, receive_from_supplier
from .oracle import oracle_balance_page
from .custody import custody_page, custody_receipt
from .reconcile import (
    reconciliation_export,
    reconciliation_page,
    reconciliation_set_permit,
    reconciliation_set_receipt_permit,
)
from .session import WarehouseLoginView, get_user, index, switch_language
from .spending import (
    post_voucher,
    spending_page,
    spending_sheet_page,
    spending_sheet_print,
)
from .spreadsheet import (
    export_balances_excel,
    export_data_excel,
    import_data_excel,
)
from .transfers import (
    TransferItemViewSet,
    complete_transfer,
    list_sites,
    submit_transfer_request,
    transfer_item,
)

__all__ = [
    "post_voucher",
    "release_site_requests",
    "spending_page",
    "spending_sheet_page",
    "spending_sheet_print",
    "ItemViewSet",
    "ShopItemViewSet",
    "TransferItemViewSet",
    "WarehouseLoginView",
    "app_config",
    "complete_transfer",
    "custody_page",
    "custody_receipt",
    "decide_document",
    "decide_stock_document_api",
    "document_detail",
    "document_paper",
    "document_photo",
    "export_balances_excel",
    "export_data_excel",
    "get_edit_lock_status",
    "get_user",
    "import_data_excel",
    "index",
    "issue_permits_page",
    "issue_to_site",
    "issues_page",
    "issues_report_page",
    "item_barcode",
    "item_card_settings",
    "manual_item_cards",
    "MAX_COPIES",
    "list_receipts",
    "list_sites",
    "oracle_balance_page",
    "print_item_cards",
    "print_labels",
    "receipts_page",
    "receive_from_supplier",
    "reconciliation_export",
    "reconciliation_page",
    "reconciliation_set_permit",
    "reconciliation_set_receipt_permit",
    "set_edit_lock_status",
    "stock_documents_api",
    "item_lookup_api",
    "stock_page",
    "item_ledger_export",
    "item_ledger_page",
    "addition_edit",
    "addition_amend",
    "amendment_decide",
    "submit_transfer_request",
    "switch_language",
    "transfer_item",
]
