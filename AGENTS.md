# Waherhous stock management — repository notes

Orascom Construction (أوراسكوم) warehouse app. Django 6.1.3 + DRF, SAP-Fiori-style
UI (Arabic RTL / English LTR), deployed on Render as `ssm-warehouse`
(`https://ssm-warehouse.onrender.com`). Android app consumes the same API.

## Running it locally

`ssm/settings.py` requires several env vars — a bare `manage.py` fails:

```bash
export DJANGO_DEBUG=True ALLOW_PW_CHANGE=False DJANGO_SECRET_KEY=dev-secret \
       DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
       AXES_FAILURE_LIMIT=50 AXES_COOLOFF_TIME=1 LOG_FILE=/tmp/dev.log \
       DB_NAME=dev.sqlite3
python manage.py migrate --run-syncdb --fake-initial --noinput
python manage.py runserver 127.0.0.1:8911 --noreload
```

- `DJANGO_DEBUG=False` turns on `SECURE_SSL_REDIRECT`, so a browser against the
  plain-HTTP dev port fails with `ERR_SSL_PROTOCOL_ERROR`. Use `True` locally.
- Templates/static changes are **not** picked up by a `--noreload` server that was
  started before the edit — restart it before measuring or screenshotting
  (this bit twice: a CSS/template edit "did nothing" until the restart).

## Migrations and the live database

- `migrations/` used to be gitignored, so the live database has **no
  `stock_manager` rows in `django_migrations`**; its tables were created by
  `--run-syncdb`. A new column can only arrive through a migration, so the
  directory is now committed.
- The Render build therefore runs
  `python manage.py migrate --run-syncdb --fake-initial --noinput`:
  `--fake-initial` records `0001_initial` as applied instead of trying to CREATE
  tables that already exist, and later migrations still run.
  **Verified** against a database built from the previous release: `0001 FAKED`,
  `0002 OK`, existing rows kept with an empty unit.
- Never put a `#` comment inside the folded `buildCommand: >-` YAML block — it
  becomes literal shell text and comments out the rest of the command. Put notes
  above the key.
- `--run-syncdb` creates **new tables** only; it never alters an existing one.

## Unit of measure (وحدة القياس)

`Item.unit` + `StockDocumentLine.unit` (+ `GoodsReceiptLine.unit`), free text with
suggestions (`COMMON_UNITS` in `documents.py`). Rules that the tests pin:

- a line that states no unit inherits the item's,
- an addition for an unknown SKU **teaches** the new item its unit,
- a booked line is a snapshot: changing the catalogue later never rewrites it,
- the unit is shown on stock/site tables, the issues list, the report screen and
  the Excel `Unit` column.

## Tests

`python -m pytest -q tests/` — 1010 pass, 41 skip (a user-supplied, gitignored
`spreadsheet_convert.py`). `pip install Pillow` and
`python -m playwright install chromium` are needed for the full run; the e2e
suites skip themselves when Chromium is missing.

## Git / push

`$GITHUB_TOKEN` in this sandbox is a `ghu_` OAuth token with read-only access:
`git push` returns `403 Permission … denied` even though `/repos/...` reports
`permissions.push: true`. `$OH_GIT_CREDENTIAL_ACCESS_TOKEN_GITHUB` is invalid
(401). A fresh user-issued `ghp_` token with `repo` scope is required to push and
open a PR.

## One menu, five pages (users, Android app, audit log, label picker)

The sidebar used to differ per shell: the dashboard listed four pages, every
other page listed five, and the two sets overlapped. It is now **ten entries
from one partial** (`templates/partials/sidenav.html`), included by both shells,
with the current entry chosen by URL name in `stock_manager/context.py`
(`NAV_SECTIONS`). A new page means one entry in `NAV_SECTIONS` and one line in
the partial — never a copy per shell.

- **A `{# … #}` comment is single-line in Django.** A multi-line one is *not* a
  comment: it is printed as text on the page. Use `{% comment %}`.
- **`_()` at module level freezes the language.** `ROLE_LABELS` is built at
  import time, so its `_()` calls captured English for every request — the
  Arabic UI showed "Warehouse manager". Module-level labels need `gettext_lazy`.
- **The shellbar states the reader's role**, so `is_manager` is supplied by the
  context processor now: a page whose view forgot to pass it showed "Site user"
  to a manager. Views may still override it.
- **Dates stay left-to-right** (`<td dir="ltr">`): in an RTL page a bare
  `2026-11-21 15:41` is re-ordered into `15:41 2026-11-21`.
- **The dashboard keeps its in-page jump list**, but under «أقسام هذه الصفحة»
  and styled quieter (`.sap-sidenav__nav--sections`), so it does not read as a
  second site menu.
- **Roles are named, not exposed**: `managers`/`shop_users`/`receive_mail` show
  as Warehouse manager / Site user / Mail receiver, and a group added later
  still shows under its own name.
- **The audit log records what a person can read**: sign-in, sign-out, refused
  sign-in, document decisions, password changes (including a self-service one,
  via `AuditedPasswordChangeView`), and a setting change written as
  «Edit lock: on/off» rather than `edit_lock=False`.
- `python -m pytest -q` — 886 pass, 3 skip.

## A deploy onto a database older than the migrations (the "already exists" build)

The first deploy of this branch died in the build:

```
django.db.utils.ProgrammingError: relation "stock_manager_admin" already exists
```

- **`--fake-initial` only looks at the top level of a migration.** It fakes an
  initial migration when every `CreateModel` table **and** every `AddField`
  column already exists; anything else (`AddIndex`, `AlterUniqueTogether`) is
  ignored. The live database was built by `--run-syncdb` at several points in the
  project's life, so one table or column added later was missing — the check
  returned False, Django fell back to creating everything, and the first table it
  tried was already there.
- **Do not chase the flag.** The fix is for the migrations to *adopt* the schema:
  `stock_manager/migrations/_adopt.py` → `ensure_models()` creates a table only
  when it is absent and adds only the columns a table lacks. Each migration wraps
  its state operations in `SeparateDatabaseAndState(state_operations=[…],
  database_operations=[RunPython(adopt…)])`, so the recorded state stays exact
  and the database work is idempotent. That is why the build now works with or
  without `--fake-initial` — worth knowing, because the Render dashboard may hold
  its own copy of the build command.
- **0002 is state-only on purpose**: its `unit` columns are created by 0001's
  adoption step, so a real `AddField` would fail with "duplicate column" on a
  database that already has them.
- **`python manage.py makemigrations --check --dry-run` must still say
  "No changes detected"** after such a change — the state is what the models
  describe, only the DDL is conditional.
- **Reproduce it locally instead of guessing**: build a database from the code
  that predates the migrations (`git worktree add /tmp/old 88ff826`, then
  `migrate --run-syncdb`), drop one table and one column, and run the current
  `migrate`. Before the fix this prints the production error; after it, the table
  and column come back and the audit tables are created.
- **Guard**: `tests/test_migrations_adopt_existing_db.py` (4 tests) drives
  `manage.py migrate` in a subprocess against a real SQLite file. Two of them
  fail against the previous migrations, so they guard the behaviour rather than
  the code path.

## The shell, the pages and the scripts have one definition each

The dashboard used to be a 1,900-line template that re-implemented the sidebar,
the item tables and the label picker, while `stock.html`, `receipts.html` and
`issues.html` carried their own copies of the same markup. The result was the
defect class this repository keeps recording: the same fact stated twice, and
the copies drifting.

- **The order is the operator's, and it is the daily loop**: لوحة التحكم · الأصناف ·
  الإضافة · الصرف · العهد · الصرفيات · الحركات الناقصة · رصيد الأوراكل — then the
  reading tools (أكواد الأصناف الداخلية · تقرير الصرف · طباعة الباركود), then
  الإدارة. `tests/test_navigation.py::EXPECTED` pins it entry by entry, so a
  reorder is a deliberate edit there too, never a side effect.
- **`stock_manager/navigation.py` is the only menu.** `NAV_GROUPS` holds the
  order, the group titles, the icon and the manager-only flag; `URL_SECTIONS`
  maps a URL name to the entry key, so the active entry follows the page being
  rendered instead of a value each view must remember to pass. A test asserts
  `reverse(url_name) == url` for every entry, so the menu cannot point at a
  route that moved.
- **`templates/partials/sidenav.html` renders it once**, and only
  `base_app.html` includes that partial. A page that renders its own menu is a
  second definition — `tests/test_navigation.py` fails if one appears.
- **`stock_manager/permissions.py` is the only role check.** `is_warehouse_manager`
  replaced a dozen copies of `groups.filter(name="managers").exists()`; the group
  name is spelled once.
- **`stock_manager/ordering.py` is the only table ordering.** Three viewsets had
  byte-identical branches (natural sort on the code, numeric sort on quantities,
  case-insensitive text, stable default). `tests/test_ordering.py` drives the
  helper and then asserts the branches are gone from the `views` package, because a
  helper nobody calls fixes nothing.
- **The dashboard is an overview, not a second copy of the items page**: KPI
  tiles, the site-request queue, and quick links. The tables that do the work
  live on `/stock/`, `/receipts/`, `/issues/` and `/labels/`. The E2E test
  `test_the_dashboard_is_an_overview_not_a_second_copy` fails if the item tables
  come back.
- **`stock_manager/ui_strings.py` had two string maps.** `JS_STRINGS`/`js_strings()`
  were dead once the dashboard stopped being the whole app (nothing imported
  them) while `JS_TEXTS`/`js_messages()` are the live ones: the second map reads
  the `.po` catalog of the active language, so a template message is translatable
  from the script with no second list. Deleting the dead map is safe because the
  catalog is collected from templates, not from that dict.
- **Page scripts are four modules in `stock_manager/static/js/`** (tracked and
  loaded after jQuery): `warehouse-core.js` (state, AJAX, notifications, edit
  lock, paging/sorting, role tailoring), `warehouse-tables.js` (the table
  renderer), `warehouse-items.js` (only `/stock/`) and
  `warehouse-dashboard.js` (only `/`). `tests/test_ui_theme.py` reads all four
  and checks each page loads the modules it owns. The files were untracked
  before the split, so a static-file check that passes locally can still 404 in
  production if one is not committed.
- **`ssm-sap.css` is written in logical properties** (`border-inline-*`,
  `inset-inline-*`, `margin-inline-*`, `text-align: start/end`), so one rule
  serves both `dir="ltr"` and `dir="rtl"`. The only `[dir="rtl"]` overrides left
  are transforms that have no logical equivalent (the switch thumb and the
  phone drawer). Reintroducing physical `left`/`right` or a duplicate RTL block
  is the drift this refactor removed.
- **The phone shell bar keeps the logo whole.** At `max-width: 640px` the
  product title is hidden, the language icon goes, gaps shrink and the logo
  image is capped at `5rem`; otherwise the flex row clips the wordmark to its
  last few letters (measured in a 390px viewport).
- **`sap-msgstrip-error` vs `sap-msgstrip--error`**: the shell template emitted
  the single-dash class for error messages while the stylesheet defines the BEM
  double-dash one, so an error rendered unstyled. Any modifier class in
  `base_app.html` must match `ssm-sap.css`.
- **Printing the label sheet opens a new tab** (`target="_blank"` on the picker
  form): navigating away from the picker to a print page loses the selection the
  operator just made.

## The balances sheet: one row per Oracle code, under the company's name

The operator asked to *pull the balances* as an Excel sheet that can be handed to
management: the company logo, the project name, and a serial, internal code,
Oracle code, description, unit and quantity. The existing `/api/export_data/`
workbook is a data-exchange file, not a report, so this is a second export rather
than a restyled one.

- **`stock_manager/balances.py` is the sheet.** `balance_rows()` reads active
  items ordered by internal code then Oracle code; `workbook_bytes()` draws the
  logo in `A1`, the project name in the merged `B1:G1`, the title in `B2`, and
  the Arabic headers in row 4.
- **The columns are one tuple** (`COLUMNS`: header, width, kind — `index`,
  `code`, `text`, `center`, `number`). A new column is one entry, and the
  merges, widths, filter and print area follow `LAST_COLUMN`; adding one by
  hand is how `F`/`G` drift apart.
- **التوصيف العربي has its own column** (E, beside the English description):
  the sheet is handed to Arabic readers who know the article by its Arabic name.
  `Item.arabic_name` is exported as text (`escape_formula` included), and an item
  without one leaves the cell empty rather than repeating the English text.
- **One row per Oracle code, never a joined cell.** A group with two Oracle codes
  is two rows with the internal code repeated, so the sheet stays filterable by
  Oracle code. `tests/test_balance_export.py` pins the row count, the repeated
  internal code, the quantities and the individual cells.
- **The sheet is RTL with LTR-safe codes.** `sheet_view.rightToLeft = True` puts
  the serial on the right; code cells use `Consolas` and text number format, and
  `escape_formula` neutralises a description beginning with `=`, `+`, `-` or `@`.
- **The logo is embedded via `openpyxl.drawing.image`, which needs Pillow.**
  `Pillow==13.0.0` is in `requirements.txt`; without it the workbook cannot be
  built, and the production build would fail at request time rather than at
  install time.
- **`GET /api/export_balances/`** is open to managers and shop users, matching
  the existing data export; it is audited as `data_exported` with
  `entity="balances"`. The button `#downloadBalances` lives in the Items page's
  Data import / export card and is revealed by the same role tailoring.
- **The sheet prints A4 portrait**: fit-to-width, rows 4 repeated, header row
  frozen, filter across the table.

## رصيد الأوراكل: the daily Oracle sheet, matched by Oracle code

The operator uploads Oracle's stock export every day and compares it with the
warehouse. Oracle code is the only join key: descriptions change, codes do not.

- **The page is `/oracle/`** (`oracle_balance_page`, menu entry
  ``oracle_balance`` after Items). Everyone may read it; only a warehouse
  manager sees the upload form and may POST a sheet.
- **A snapshot per upload, never an overwrite.**
  ``OracleSnapshot`` stores the balance date, uploader, source file name,
  row/duplicate counts and the Oracle value; ``OracleBalanceLine`` stores each
  code. The page reads the latest snapshot (date, then upload time), so a
  corrected upload for the same day wins while history stays available.
- **The parser accepts `.xlsx` and `.csv`** (`.xls` is refused with a sentence).
  It finds the header row in the first 20 rows, so a blank/title row above the
  columns is harmless. Required columns are ``CODE`` and ``ON_HAND`` (aliases
  ``QUANTITY``/``QTY``); the other sheet columns (``DESCRIPTION``, ``UOM``,
  ``SUB_INV``, ``UNIT_COST``, ``VALUE``, ``ORGANIZATION_NAME``) are optional.
- **Arabic numbers are data.** `961٫164` is `961.164`, `1,250.50` is 1250.50,
  and a decimal comma `1250,50` is 1250.50; a malformed number names its row and
  is refused before anything is written. This is the same trap the permit
  amounts hit — stripping every comma silently inflates the value.
- **Duplicate codes are summed, not rejected.** A code can appear once per
  sub-inventory; those rows are one article. The snapshot records how many rows
  were merged, and the page shows that count.
- **An internal code is compared as a whole, not only code by code.** The
  per-code table still shows which Oracle code moved, and an internal-code card
  sums every member code of a group (`grouped_rows`). A split such as A=5 and
  B=5 in Oracle against A=0 and B=10 in the warehouse reads as a matched
  article even though the two per-code rows differ — that is the reason the
  internal code exists. Groups of one code are not repeated in that card.
- **Both missing directions are visible.** The comparison has four statuses:
  matched, quantity differs, in Oracle but not the warehouse, and in the
  warehouse but not Oracle. A warehouse item with zero quantity is not listed
  (there is nothing to reconcile); an Oracle line is always listed.
- **Quantities are compared as Decimals, not floats**, and the table shows the
  warehouse, Oracle, and the signed difference (`warehouse - Oracle`) with
  ``dir="ltr"`` so `961.164` cannot re-order in an RTL page. Mixed units are
  never summed into one quantity tile; the money total does have meaning and is
  shown on the snapshot card.
- **An upload never moves stock.** `save_snapshot` only inserts the snapshot
  and its lines; `build_rows` only reads `Item`. A guard uploads a sheet whose
  description, unit and quantity all differ from the item and then asserts the
  item's fields, `StockDocument` and `GoodsReceipt` counts are unchanged. The
  Oracle page is a comparison, not a stock correction.
- **Uploads are audited** as `DATA_IMPORTED` / `entity="oracle_balance"`, and
  bad files create no snapshot.
- Tests: `tests/test_oracle_balance.py` (21) covers the real sheet's Arabic
  decimals, headers, duplicate summing, both missing directions, filters,
  manager-only upload, audit and Arabic rendering. The full suite is
  **886 passed, 3 skipped**.

## Missing paperwork: one page that is also the place you fix it

The operator's rule is a loop, not a report: every line that moved without its
document is listed **until it is completed from the list**, then it disappears.

- **One row per LINE, never per document.** `stock_manager/reconciliation.py`
  builds rows from `StockDocument` lines and from `GoodsReceipt` lines, so a
  ten-line order with one undocumented line shows one row. A guard
  (`test_a_multi_line_document_shows_one_row_per_line`) fails if the loop is
  collapsed to one row per document.
- **Four reasons, each a real gap**: a pending issue (the issues report reads
  APPROVED only, so it can never appear there), a pending addition (the stock was
  never increased), an approved document with no voucher, and a delivery booked
  by the receipts screen — which writes no stock document at all — with no
  voucher.
- **A delivery covered by a proper addition is not listed.** Otherwise booking
  the addition the normal way would leave the delivery on the page forever and
  report the same goods twice. The coverage lookup is scoped to the orders on the
  page (a page load must not walk every addition ever booked); it can only ever
  miss a coverage (a duplicate row), never hide a real gap.
- **Completing is one transaction**: `record_permit(..., approve=True)` approves
  the document (moving the stock) and writes the voucher together, so a document
  can never carry paper for a movement that did not happen. The docstring said
  this before the code did — fix the code, not the sentence.
- **A voucher is booked once across documents AND deliveries** (`_assert_permit_free`
  plus unique indexes on both `external_ref` columns). The check is the message;
  the index is the referee.
- **`GoodsReceipt.external_ref` is optional on purpose**: the goods are on the
  shelf either way, and a delivery that cannot be paid is exactly what this page
  exists to chase.
- **Short labels for the table, long sentences for the filter and the export.**
  A full sentence in a pill squeezed the columns beside it and pushed the voucher
  input out of view; the sentence is now a `title` tooltip.
- **The page URLs are built once in the view** (`next_url`, `export_url`,
  `page_url_prefix`), so no link can grow a stray `?` or lose the filters.
- **The Arabic catalog is collected by globbing every module.** The old
  hand-kept list omitted `navigation.py`, so the sidebar group titles
  («Operations» / «Administration») had shipped in English on the Arabic
  interface and nothing complained. `scripts/build_messages.py` now scans every
  `stock_manager/*.py`.
- **Verify in a real browser, in both directions**: the loop was checked live
  (row listed → voucher saved → banner «Voucher recorded on …» → row gone, count
  16 → 15) and the Arabic RTL layout was checked by setting the
  `django_language` cookie, since the language switcher is a POST form.

## Site request → issue permit → Oracle (the operator's loop)

The warehouse works one loop, not three screens: a site asks for items, the
warehouse collects that site's requests, decides what is released, writes **one
numbered issue permit**, prints its **three carbon copies**, and hands the
Oracle copy to the clerk who posts the deduction.

- **The primitives already existed; the rule set is new.**
  `TransferItem` is a site's requested line, `StockDocument` (type
  `site_issue`) is the numbered permit, and `StockDocumentLine` is what the
  permit released. `stock_manager/issue_workflow.py` is the single place that
  turns a set of requests into a permit; `DocumentPermit` remains the separate
  company-authorisation number and is not the paper permit.
- **One permit belongs to one site.** Requests are grouped by site on
  `/issues/report/` — «الصرفيات» — because that is the desk that owns the
  paper; a crafted POST mixing two sites is refused before anything
  changes. A line may be released in part: the remainder stays on the queue.
  A line released in full is deleted in the same transaction.
- **The number is mandatory and unique.** The manager types the number from the
  paper book into `StockDocument.external_ref`; the existing unique index is
  the referee, and the form refuses a duplicate before stock moves.
- **The stock movement is the existing approval path.** `create_permit` calls
  `documents.create_document(..., pending=False)`, so the conditional
  `Item.quantity` decrement and the site-stock mirror happen once, under the
  same shelf check as every other issue. The request rows and the document are
  one transaction: a failure leaves the queue untouched.
- **The three copies are one template and one loop.**
  `/issues/<pk>/print/` renders `pages/issue_permit_print.html` three times —
  warehouse, site, Oracle — with page breaks. The permit number, site, items,
  quantities, unit and signature lines appear on every copy.
- **Oracle posting is a hand-off, not a second movement.**
  `StockDocument.oracle_posted_at` / `oracle_posted_by` / `oracle_note`
  (migration `0016`) record that the clerk received the copy and posted the
  deduction. The action never touches `Item.quantity`; the release already did.
  «الصرفيات» has the Oracle queue, the document page has the action, and the
  report and the Excel export carry the status.
- **Management is one path**: only a warehouse manager can create a permit or
  mark it posted; a site user sees only their own queue and can print their
  copy. «الصرفيات» posts to `/issues/permits/`, not to the old per-item dispatch
  endpoint, so the paper trail exists from the first click. The dashboard's
  site-request table is read-only: it can cancel a request, never issue it.
- **The migration adopts the live schema.** `0016_issue_permit_workflow`
  uses `ensure_models` like the other migrations: the three new columns are
  added only where absent, so a database built by `--run-syncdb` still deploys.
- Tests: `tests/test_issue_workflow.py` (18) covers grouping, full and partial
  release, mixed sites, insufficient stock, duplicate permit numbers,
  manager-only actions, the three-copy print page and the Oracle hand-off.
  `tests/test_issue_report.py` pins the report status.

## Company permits (إذن صرف): one issue, several permits, each with its items

The operator's case: an issue dated 1/7 is paid against **three** company
permits (050340604, 0503537228, 05245322) and the report must say **which items
each permit covers**. A company permit is not a second kind of document — it is
a way of covering part of an issue.

- **`DocumentPermit`** (document FK, `permit_no`, `amount`, `note`) plus
  `StockDocumentLine.permit` (`SET_NULL`). A line belongs to **one** permit, so
  the paper trail is a simple FK, not a join table. The permit table sits
  **before** `StockDocumentLine` in `models.py` because the line references it.
- **A permit number is unique across documents** (unique index) and checked in
  code first so the operator gets a sentence naming the other document instead of
  a raw integrity error. The check is the message; the index is the referee —
  the mutation check showed the save still refuses with the check removed,
  because the database refuses it.
- **`stock_manager/permits.py` is the one rule set**: `parse_form` (indexed
  fields `permit_no_<i>` / `permit_amount_<i>` / `items_<i>`, so a permit and its
  items stay together even with a blank row in the middle), `save_permits`
  (update existing rows in place, delete only the rows the operator removed —
  **never delete-and-reinsert**, the lines point at these rows),
  `line_value`/`coverage` (issue value, permits total, difference, uncovered
  lines, `documented`).
- **A comma is a thousands separator or nothing.** The first cut stripped every
  comma, so the Arabic-localised `1250,50` became **125050.00** — a silent 100×
  inflation. `THOUSANDS` accepts `1,250.50` and refuses `1250,50`.
- **A localised number breaks a number input, and the browser then posts an empty
  field.** `{{ row.amount }}` renders `1250,50` in Arabic; `<input type=
  "number">` rejects it and comes back blank, so a plain save **zeroed every
  amount** (found in the browser, not by the tests). The input value must be
  `|unlocalize`; display text uses `format_amount` (`1,250.50` in both
  languages, because an accountant compares this page with the company's paper).
  The guard reads the rendered value back and posts it again — a unit test that
  posts a literal string cannot see this.
- **The report gains a «إذن الصرف» column per line, a permits card (number,
  amount, items, note) and a «صرفيات بلا إذن صرف» table** whose links carry the
  report window as `?next=` (URL-encoded, or the `to` date is lost). The Excel
  export gains a **Company permits** sheet with one row per permit-item, so the
  workbook can be filtered by permit like the page.
- **`permit_missing` in `reconciliation.py` is now per line**: a line the permit
  covers is documented even while the document is split across several permits.
  An issue with **no** permit at all keeps behaving exactly as before, and a
  document voucher (`external_ref`) still documents every line.
- **The difference between the permits total and the issue value is shown, not
  chased.** It is a reconciliation question for the accountant, not a missing
  paper: treating it as a gap would list documents whose paper is complete.
- Tests: `tests/test_document_permits.py` (26) + `tests/e2e/test_permits.py` (3,
  real browser). The guards were each verified to fail with the behaviour
  removed: the per-line permit filter, the cross-document check (the index still
  refuses it — that is the point), the Arabic round-trip save, and the e2e
  round-trip in Arabic (`'' == '1250.50'` — the browser really does empty the
  field).

## The item card is configured from the app, not from Django admin

The printed stock card needs a project header and per-item text that are not
part of the stock flow, so they live beside the card settings instead of being
retyped for every print.

- **`/labels/card-settings/`** is the page: project name/code once, card
  direction (RTL/LTR), paper orientation (portrait/landscape), then each
  active item's SUB and Arabic name. It is manager-only and appears under
  Administration; the barcode picker also links to it.
- **`Admin.project_name` / `project_code`** already fed the card;
  `card_direction` / `card_orientation` (migration `0017`, adopted with
  `ensure_models`) are new. `Admin.get_project()` keeps its exact two-key
  shape for existing callers; `get_card_settings()` returns all four values.
- **The card reads the settings, not the request**: `item_cards.html` uses the
  saved `dir` and emits `@page { size: A4 <orientation>; }`, and the landscape
  class widens the card. A saved LTR card therefore stays LTR on every print.
- **A SUB is a fact about the item, not the project**: the Oracle upload writes
  `Item.sub_inventory`, and the settings table edits it (and `arabic_name`)
  in bulk for the page's 300 rows. A search reaches the rest of the catalogue.
- **Every save is audited** (`settings_changed` for the header, `item_updated`
  for each changed item). A site user is refused before any row is touched.
- Tests: `tests/test_item_cards.py` covers the saved values reaching the card,
  the direction/orientation, the page fields, the manager check and the picker
  link.

## Printing copies: one ceiling, 400

The operator prints item cards in hundreds, and the form refused more than 60.

- **`MAX_COPIES = 400` in `stock_manager/views/labels.py` is the ceiling** for
  the label sheet, the item-card sheet and the cards typed in for other
  projects. Each of those three endpoints clamps `copies` to it, so a crafted
  URL cannot render an unbounded sheet.
- **The forms read the ceiling from context** (`max_copies`, supplied by
  `labels_page` and `manual_item_cards`), so the input's `max` and the server's
  clamp cannot disagree. `MANUAL_CARD_ROWS = 60` is unrelated: it is how many
  typed rows the manual form shows, not how many copies a row prints.
- `tests/test_item_cards.py::TestCopyLimit` pins 400 and the clamp above it (500 → 400), and
  reads the rendered `max="400"` back; `tests/test_manual_item_cards.py` clamps
  against the constant rather than a literal.

## The phone app (android/) — number or user name, and updates that arrive

The warehouse is operated from phones, so the app is not a nice-to-have: it is
the second face of the same API (`/api/mobile/*`). Three rules live in
`stock_manager/mobile.py` and nowhere else.

### The number is the manager's, the password is the user's

- `canonical_phone` (`stock_manager/phones.py`) folds every spelling of one
  number — `+20 101…`, `0020101…`, `0101…`, and the copy-pasted form that
  carries an invisible bidi mark (U+2066…) — to `2010…`. Two accounts must never
  be creatable for one number, so the fold is used on **write** as well.
- `login()` accepts a **phone number or a user name** (`resolve_user`). The
  number is tried first; a number that belongs to nobody falls through to the
  user name, so a numeric user name still works. The PHONE stays the identity
  either way — signing in with a user name does not create a second identity.
- The app cannot write the number. `POST /api/mobile/phone-change-requests/`
  only records a `PhoneChangeRequest`; a payload containing `phone` is refused
  with `403 phone_locked`. The manager approves on `/users/`, which is also the
  only place the number is written (`mobile.set_phone`).

### The update decision is a number comparison, made by the app

- `AppRelease.latest()` returns the **highest `version_code`**, not the row
  flagged current. The old version returned the current row, so publishing an
  older build **hid the newer one** — a phone on the older build was told there
  was nothing to install.
- Publishing refuses a build number that does not grow. The message names the
  number, because "the update did nothing" is otherwise indistinguishable from
  "the phones never saw it".
- The app decides, not the server's wording: `Update.parseVersionResponse`
  returns null when there is no build number or no address, and `isNewerThan`
  refuses an equal or lower build. A response claiming an update for the build
  the phone already has must not open a dialog forever.
- The APK is downloaded, its **SHA-256 compared with the published one**, and
  only then handed to the installer through a `FileProvider`. A mismatch is
  deleted and reported; installing it would be installing something else.
- `UpdateWorker` repeats the check every six hours so a phone in a drawer is
  told about a mandatory build; the dialog has no "later" for `mandatory`.

### The APK is hosted, never stored

Render's disk is wiped on every deploy, so `/android/` stores the **address**,
the checksum and the size — never the file. The current builds live in
`melsofany/warehouse-app-releases` (public, releases only).

`android/app/keystore/warehouse-release.jks` is **committed on purpose**:
Android refuses an update signed by a different key, so a per-machine debug key
would force every phone to uninstall before each update. Bump `versionCode` on
every build — a build with the same number is never offered.

### Test what a phone does, not what the server says

`tests/test_mobile_app.py` drives the HTTP API: every spelling of a number
resolving to one account, the lock (a `phone` in the payload is refused and the
stored number is unchanged), approval/refusal, and the build-number decision
including "a release without a build number is not an update".
`android/app/src/test/…/VersionDecisionTest.kt` pins the app's own decision;
a server-side test cannot see a client that installs a downgrade.

## The phone is the whole account, and the app cannot be pointed elsewhere

Two operator asks on `/users/`: an account for a warehouse worker who only has
the phone, and no way to type a server address into the app.

- **`MobileProfile.mobile_only`** is the flag, and `stock_manager/auth.py` is the
  single backend that reads it: `WarehouseBackend` replaces django's
  `ModelBackend` so the web form refuses an app-only account while the app admits
  it (`authenticate(..., app_sign_in=True)`). Two backends would each answer for
  one door and drift; the flag travels with the credential check.
- **The refusal is generic on purpose.** Naming which numbers are app-only tells
  an outsider which numbers to attack, so the sign-in page carries a standing
  line instead («حساب عامل المخزن يعمل على تطبيق الهاتف فقط»). Do not "improve"
  this into a per-account message.
- **Creating the account and its phone is ONE step** (`mobile.create_app_user`):
  a user row created first and given a phone later is an account that exists and
  cannot sign in. The phone is canonicalised (`2010…`, no `+`) because that is
  what the webhook and the app send; the display form adds the `+`.
- **`/users/` gained only what the job needs**: a Door column (app only / web
  and app / web only), Close/Reopen beside Edit, and a two-tab New user card
  (App account / Web account). The tabs are `static/js/users.js` + `.sap-tabs`;
  the JS keys panels off `data-panel`, so a third kind of account is one button
  and one form.
- **The last active manager cannot be closed** (`_is_last_manager`). The deployed
  host has no shell, so that click is an unrecoverable lockout — the same reason
  a manager cannot close their own account.
- **`_toggle_active` rejects a non-numeric id before the query**: `filter(pk="abc")`
  raises `ValueError` and a 500, and the id arrives from a form.

### The app: logo, and an address that cannot be typed

- **The app wears the company's mark, taken from the web app's own logo**
  (`stock_manager/static/img/company-logo.png`), not from `logo-mark.png` — that
  file was the old raven, and the operator asked for the logo the web shows. The
  emblem is the right-hand glyph of the wordmark (bbox `(600,6)-(783,122)`), and
  `scripts/make_app_icons.py` draws it in its **own colours on a white tile**:
  white-on-blue was tried first and the grey figure turned to mush, so the mark
  keeps its ink and only the tile is white. Legacy `mipmap-*/ic_launcher.png` are
  rounded white tiles; `mipmap-anydpi-v26/ic_launcher.xml` is the adaptive icon
  (white background, `drawable-*/ic_launcher_foreground.png`, plus `monochrome`);
  `drawable-*/app_logo.png` is the **full wordmark** (4.6:1) on the sign-in
  screen, shown with `adjustViewBounds` rather than a fixed square — a square box
  would either crop the name or shrink it to nothing.
- `tests/test_app_brand_assets.py` reads the **pixels**: each launcher icon must
  carry the brand blue (`#003D7D`, measured 11.3% of the tile — the raven has
  0.0%), the adaptive foreground must have nothing painted on its outer ring,
  `app_logo.png` must be wider than 4:1, and the layout must not pin it to `96dp`.
  A build succeeds with any image in `mipmap-*/`, so nothing else notices a swap.
- `scripts/publish_app.py` is the whole release: bump `versionCode` in
  `android/app/build.gradle.kts`, then
  `GITHUB_TOKEN=… python scripts/publish_app.py --notes "…"`. It builds, hashes,
  creates release `v{versionCode}` on `APP_RELEASES_REPO` and uploads
  `warehouse-{code}.apk`. It **refuses a number that is already published** —
  the phones compare numbers, so republishing the same one would be a release
  nobody receives.
- **`Session.baseUrl` is `val = BuildConfig.DEFAULT_BASE_URL`** — no setter, no
  stored copy, and `forgetStoredServer()` deletes the key an older build saved. A
  field that could repoint the app was a way to send a warehouse password to
  another host, and a phone that remembered a typo could not be fixed by the
  person holding it.
- `tests/test_android_sources.py` guards the two promises as text (no
  `serverInput`/`textUri`, the `val baseUrl` line, the icon files, `versionCode >= 2`).
- **Build 3 (1.2.0) is published** to `melsofany/warehouse-app-releases` as
  release `v3` / `warehouse-3.apk`, sha256
  `334dfbe2f90eea480ec66ae57496aaaa1badee7cccd800bf209c02e9e0c1161e`, 5,801,166
  bytes; build 2 (1.1.0) stays as `v2` for phones that have not caught up. The
  icon inside the built APK was measured, not assumed: the packaged launcher PNG
  is 9.7% brand blue where the previous build was 0%.

## The person, not the login

The operator's rule: a screen that names somebody shows the person's own name —
«Ahmed Youssef» — and `LIFEENDY` is the key he signs in with, not a name to read
in a table. Every table that printed `user.username` printed the key.

- **`stock_manager/people.py` is the one rule**: `person_name(user)` (the name,
  else the user name, else «—»), `person_label(user)` («Ahmed Youssef (LIFEENDY)»
  where the account itself is the subject) and `person_initial(user)` for the
  avatar letter. `stock_manager/templatetags/people.py` exposes them as
  `{{ user|person }}`, `{{ user|account }}`, `{{ user|initial }}`; a template that
  needs one adds `{% load people %}` (a partial included by another template
  needs its own load).
- **`User.__str__` is the person too** (`models.py`), so Django admin and every
  `{{ obj }}` follow the same rule with no template at all.
- **`site_accounts()` carries `name`**: it returns dicts (the `list_sites` API
  payload), not users, so `{{ site|person }}` on a dict read «—» until the dict
  gained its name — the browser caught it, the unit test did not. `person_name`
  also accepts a dict, so a row and a user are the same filter argument.
- **The name lives on the account**: `/users/` already had First/Last name for a
  web account, and the app-account form's «الاسم» is split into first/last
  (`mobile.create_app_user`). Nothing new stores a name; what changed is that the
  screens read it.
- **The audit log stores the person's name** in `actor_name` (a snapshot: deleting
  the account must not erase who did it), and the search still reaches the login
  through the `actor` FK.
- **The accounts page is the exception**: `/users/` keeps a «User name» column
  beside «Name», because that page is about accounts and a support call starts
  with the login. The phone-change table shows `|account` (both).
- **The name collided once**: `bilingual.display_name(english, arabic)` is the
  item's name, so the person helper is called `person_name` and lives in
  `people.py`. Importing `display_name` into `models.py` shadowed the item one and
  `str(user)` recursed — the first run of the suite failed 231 tests on it.
- Tests: `tests/test_people_names.py` (15) — the helper and the dict, the document
  page, the shell bar, the additions table, the site list, the users page, the
  audit snapshot and the issue report.

## Two doors, and a refusal that says which one

A sign-in can be refused for three different reasons that used to produce one
line: a wrong password, an account that is **app-only** (the web form refuses it
by design), and an account that is **closed**. Someone wrote "I cannot sign in"
and nothing on the page answered it.

- **An app-only / closed reason is named only after the password checks out.**
  `WarehouseBackend` sets `request.login_refusal`, and
  `WarehouseLoginView.form_invalid` replaces the "enter a correct username and
  password" line with it. A wrong password says so, and counts the attempts
  left (`lockout.remaining_attempts`, first failure reports 2 of 3). That
  sentence is identical whether the username exists or not, so it still does
  not tell an outsider which accounts exist or which door they use. The phone
  API returns the same sentence, so both doors answer one question one way.
- **A closed account is not a wrong password.** `ModelBackend` refuses both with
  `None`; the backend re-checks the password itself before saying "closed", so
  the answer goes to the person who owns the account.
- **The lockout page promised a reset that did not exist.** `axes` locks a
  username after `AXES_FAILURE_LIMIT` failures, and `registration/lockout.html`
  said "ask the system administrator to reset it" — with no reset in the product.
  `stock_manager/lockout.py` is now the one rule: `states()` (ONE query for the
  page), `state()`, `clear()`. `/users/` shows a «مقفول» pill and a «فتح القفل»
  button, and clearing is audited (`user_unlocked`).
- **A lockout is not an error in the account.** The password may be perfect and
  the person still cannot get in; that is exactly what the badge says.
- **The way back in is a deploy variable.** Accounts are created from `/users/`,
  which is the door that is shut when the last manager is locked out or has
  forgotten the password. `reset_user` (also called from `bootstrap_admin`, the
  command already in the build) resets ONE account from `RESET_USER_USERNAME` /
  `RESET_USER_PASSWORD`, reopens it, puts it in `managers` and clears its lockout
  — and does nothing at all when the variables are unset. Anyone who can set
  those can already set `DATABASE_URL`, so it grants nothing new; the reset is
  audited (`user_reset`).
- **A username is typed from memory — the capitals are not part of the secret.**
  The account was `Lifeendy`; `lifeendy` was typed. Django matches usernames
  EXACTLY, so the account was never found, every attempt failed, and `axes`
  counted them against a name that no account has — eight failures, then a
  lockout of an account that was never reached. `WarehouseBackend` now retries
  the case-insensitive spelling **when it identifies exactly one account** (two
  accounts differing only in capitals keep their own passwords, and the exact
  spelling always wins), and `AXES_USERNAME_CALLABLE` keys the lockout on the
  canonical name so one person has one counter.
- **A bootstrap account, so the first door is never locked.** `bootstrap_admin`
  (in the build command) creates `sysadmin` in `managers` from a **PBKDF2 hash**
  in `stock_manager/bootstrap_account.py` — the plaintext is not in the repo, and
  changing the password from `/users/` replaces the hash and makes the entry
  inert. It only ever CREATES: an existing account is never touched, so a
  redeploy cannot reset a password set in the UI. Remove the module once the
  owner has their own account.
- **Build lazy strings with their own name.** `views.py` already had
  `gettext as _`; a second `from ... import gettext_lazy as _` was shadowed, so
  the refusal dict was evaluated ONCE under English and the Arabic page showed
  English for every request. Use `_lazy` and assert the rendered text (a test
  now does).

## The update is read from where the builds are, not typed into a page

`/api/mobile/version/` used to answer from the `AppRelease` table, so shipping a
build had **two** steps: publish the release, then remember to record it on
`/android/`. Forgetting the second left every phone on the old build while the
new one sat published and unreachable — and nothing anywhere said so.

- **`stock_manager/releases.py`** reads the release list (`APP_RELEASES_REPO`,
  default `melsofany/warehouse-app-releases`) and returns the newest build **by
  version code**. Publishing a GitHub release IS publishing the update.
- **The number is parsed, not guessed**: `parse_version_code` takes `v2`,
  `warehouse-2.apk` and `Warehouse 1.1.0 (build 2)` as 2, and refuses `1.1.0` —
  a dotted version cannot be ordered, and a wrong number either offers an update
  that is not newer or hides one that is. A release with no readable number is
  still SHOWN on the page (with `versionCode: null`) and never offered.
- **Drafts and pre-releases are never offered**, and a release with no `.apk`
  asset is not a build.
- **The manual row survives as the fallback**, because a phone asking "is there
  an update?" must get an answer during a GitHub outage. A manual row with a
  HIGHER code wins (an explicit pin forward); an older one never hides the
  published build.
- **A failed read is not an absence.** The first cut answered `null` when the
  read failed, so a GitHub refusal and a company with no builds looked identical
  — the phone was told there is nothing to install while a build existed. Every
  successful read is now mirrored into `app_releases` (`source="github"`,
  migration `0008`), a failed read is served from that mirror (`source: "cache"`),
  and the failure is classified (`rate_limited` / `unreachable` / `bad_response`)
  and reported as `releaseError` in the payload and on the page. **An error
  object from GitHub must never be read as `[]`** — that is the same defect in
  a different hat. A mirrored row is excluded from `latest_manual()`, so it can
  never act as a manual pin.
- **One request per ten minutes, shared by every phone** (`CACHE_SECONDS`);
  a failure is remembered for 60s so an outage does not turn into a retry storm.
  The fetch is anonymous (the releases repo is public) and `GITHUB_RELEASES_TOKEN`
  only raises the hourly limit.
- **`tests/conftest.py` stubs the fetch for the whole suite** (`no_live_release_list`):
  without it every test that touches the version endpoint would depend on GitHub
  being up. A test that wants releases patches it deliberately.
- The `/android/` page now shows the build the server actually discovered
  (version, build number, date, size, SHA-256, link) with a card saying the
  update arrives by itself, and the manual form is labelled a fallback. A page
  that shows one build while the app is told about another is the same defect
  class as a log naming an engine that is not running.

## The Android page is the app's control room

The operator asked for one screen that answers both questions a warehouse
manager has about the phones — *which build is on them?* and *who signs in from
them?* — and asked for the noise to go. The page had been a build table plus a
manual publish form, with the people who actually use the app nowhere on it.

- **The list is "accounts with a phone", and that is the honest definition**: a
  `MobileProfile` is what makes an account usable from the app, so
  `User.objects.filter(mobile_profile__isnull=False)` is the roster. An account
  with no phone cannot open the app and is therefore not listed — showing every
  web user would fill the table with people who can never appear on it.
- **The actions are the users page's own handlers, posted with `next`**: the
  create / close / unlock forms post to `/users/` and `_redirect_users(request)`
  honours a **local** `next` path (`startswith("/")` and not `//`). Re-implementing
  the account rules here would let one door accept a password the other refuses.
  A crafted `next` that leaves the site falls back to `/users/`.
- **The manual publish form is behind `<details>` and managers only.** It is a
  fallback for pinning a build that is not a release yet; the normal path is a
  GitHub release, and the page says so in one sentence instead of asking the
  reader to understand two mechanisms.
- **The server address is shown to everyone** (a support fact: "read me the
  address in the app"), while the build form is not.
- `tests/test_android_page_users.py` guards the roster, the counts, the lock
  badge (written as axes writes it), the three actions returning to `/android/`,
  the `next` guard, and that a shop user sees the table with **no** forms.

### The API rate limit hid a published build — the public pages do not

Measured in production minutes after publishing build 3: `/api/mobile/version/`
answered `releaseSource: "cache"`, `releaseError: "rate_limited"` and offered
**build 2**. GitHub's anonymous API allows 60 requests an hour **per IP**, and
Render's egress is shared, so the server could not read the list at all — the
release existed and no phone was told about it. That is the operator's exact
complaint ("the update must arrive by itself") failing silently.

- `_feed_release()` reads the **atom feed** (`releases.atom`) plus the asset
  list (`releases/expanded_assets/<tag>`): neither is the API, and the feed body
  carries the notes — which is where `scripts/publish_app.py` writes `SHA-256:`
  and `Size:`, so the checksum survives the fallback.
- The API still wins whenever it answers (`test_a_working_api_is_never_second_guessed`);
  the feed is a fallback, and its result is mirrored into `app_releases` like any
  other successful read. Only when **both** fail does the mirror answer, and the
  page keeps saying so.
- Verified live against the real repository: `_feed_release()` returned
  `Warehouse 1.2.0 (build 3)`, code 3, the `v3/warehouse-3.apk` URL,
  `334dfbe2…` and `5801166` bytes. Two of `tests/test_release_feed.py`'s cases
  fail when the fallback is removed (checked by reverting it).
- The durable fix is still an authenticated read (`GITHUB_RELEASES_TOKEN` raises
  the limit to 5000/hour); the feed fallback is what keeps the promise when that
  variable is missing.

## One account, one phone — and what must never be retried

The mobile app can be installed on any phone by anyone holding a password, so
an account open on two phones is two people moving stock in one name and an
audit trail that cannot tell them apart.

- **Binding lives in `MobileProfile.device_id` / `bound_at`** (migration
  `0010`), written by `mobile.login(..., device_id=…)` on the FIRST sign-in
  only. A second phone is refused with `409 {code:"device_locked"}` and a
  sentence naming the device that holds it — the person can take that sentence
  to their manager, which a generic "sign-in failed" does not allow.
- **Clearing revokes the sessions**, not just the binding
  (`pages._clear_device`): a lost phone must stop working at once, not when its
  token expires. The action is `clear-device` on `/users/`, reachable from the
  «مسح الجهاز» button on `/android/`, which now shows **which** phone holds the
  account (otherwise the manager frees the wrong one).
- **A device id is generated per install and kept** (`Session.deviceId`), so a
  reinstall looks like a new phone — that is correct: the manager clears the
  old one.

### Retrying a cold start is only safe for calls that can be repeated

Render stops an idle service after fifteen minutes and the first request after
that used to read as "the app is broken". The client retries with backoff
(`Api.retrying`), but **what may be retried is the safety-critical part**
(`Retry.shouldRetry`):

| Failure | Read | Document submission |
|---|---|---|
| Connection refused | retry | retry — nothing reached the app |
| 502 / 503 / 504 | retry | retry — the proxy answered, not the app |
| Read timeout | retry | **no** — it may already be recorded |
| 400 / 401 / 409 | no | no — an answer, not a transport fault |

Retrying a submission whose fate is unknown puts **two stock movements on the
books for one sheet of paper**. `RetryRuleTest` pins all four rows; a sign-in is
declared repeatable explicitly because it only opens a session.

### The shelf is the ceiling, on both ends

`DraftLine.exceedsShelf` refuses a scan beyond the stock on hand and the review
button refuses to continue; the server refuses the same document at submission
**and** at approval, where the balance moves through a conditional update — two
managers approving at once can never oversell.

### Publishing a build

`scripts/publish_app.py` (needs a `ghp_` token with `repo`) builds, tags `v{versionCode}`
and uploads `warehouse-{code}.apk` to **`melsofany/warehouse-app-releases`** —
that repository, not this one, is what `/api/mobile/version/` reads.

**The feed is cached for ten minutes per process**, so right after publishing one
worker may still answer with the previous build while another already serves the
new one. Observed: `v5` then `v4` then `v5` across three requests within a
minute. Wait out the cache before concluding the release was not picked up.

**`versionCode` must grow** or the phone is never offered the build; the script
refuses a tag that already exists.

### The app's screens

- **Sign in asks for the password alone** — the account stays on the phone, so
  the number is not retyped every morning; «الدخول بحساب آخر» reveals the
  identifier field.
- **No phone number on any screen**: the settings card shows the last four
  digits (`Session.maskedPhone`), which identifies the account without printing
  it for whoever is standing nearby.
- **The update check lives behind the gear** (`SettingsActivity`), together with
  the version, a connection test and sign-out; the dashboard is two tiles and a
  count. `Updates.offer` is the single prompt for both doors.

## One internal code (كود داخلي) over several Oracle codes

Oracle carries the same article under more than one item code; the warehouse
reads one balance for it. The internal code is a **grouping**, not a second
item: every Oracle code keeps its own row, quantity, movements and documents.

- **`ItemGroup` + `Item.internal_group`** (migration `0012`) hold the grouping.
  `Item.internal_code` is a property (`""` when there is no group), so nothing
  duplicates the code on the item row.
- **Every item gets its own code on creation** (`Item.save()` calls
  `ItemGroup.create_next()`), starting at `00001`. The code is generated, never
  typed; `create_next` retries on the unique index, so two requests cannot take
  the same number. `python manage.py internal_codes [--apply] [--show-groups]`
  is the review/repair path for rows that arrived without one.
- **The migration adopts the live database**: `0012` creates the table/column
  only where missing (`_adopt.ensure_models`) and then gives every existing item
  a distinct code. `--fake-initial` is not needed; `makemigrations --check`
  must still say "No changes detected".
- **Merging never moves stock or paper.** `stock_manager/item_codes.py` changes
  only `internal_group`; `merge_codes` / `move_code` delete the old group when
  it becomes empty, and audit `item_grouped` / `item_ungrouped`. Documents keep
  the Oracle code on every line.
- **The total is read from the member rows, never stored**
  (`group_totals()` / `groups_overview()` / an `OuterRef` subquery in
  `ItemViewSet`). Summing the total as if it were a quantity double-counts.
  Only **active** members count.
- **A typed internal code resolves to one member**: `resolve_internal_code`
  picks the active member with the most stock (lowest Oracle code breaks a
  tie), so the line still names the code whose balance moves. Exact Oracle codes
  always win over the group.
- **The stock table stacks a group**: `?grouped=1` paginates by internal code,
  not by row, so a group can never be split across pages and print its total
  twice; `warehouse-tables.js` draws the internal code and the total as two `rowspan`
  cells. The total belongs in its **own column** (after warehouse qty), not
  beside the code — putting it beside the code shifted every cell after it (the
  browser caught this; the API tests could not).
- **`/items/groups/`** is manager-only: tick Oracle codes, then either group
  them under a new code or move them to an existing one. `navigation.py` maps
  the page to `item_groups`.
- **Reports carry the internal code**: the issues page and workbook (Issues and
  Company permits sheets), missing paperwork, document detail, labels, the
  stock page and the mobile item payload (`internalCode`, `groupTotal`,
  `groupSize`).
- **The label's barcode is the internal code** (`barcodes.barcode_value`), and
  every active Oracle code of the article is printed under it. The barcode
  endpoint answers with the same internal barcode for every member, so one
  label covers the group; an ungrouped item falls back to its Oracle code.
  Selecting two members prints two labels with the same barcode — the label is
  per article, not per Oracle code.
- **An ungrouped row is not a zero**: the `OuterRef` annotation returns 0 when
  `internal_group_id` is NULL, so `ItemSerializer` checks for no group **first**
  and reports the row's own quantity and size 1. Reversing that order made a
  legacy row read as quantity 0.
- **The printed card keeps English labels and an RTL layout** (`{% language 'en' %}`
  plus `dir="rtl"`). Its own CSS uses `--card-*` tokens and `@page` A4; codes sit
  in `direction: ltr` blocks aligned with `text-align: end`, so `ORA-1001` and the
  internal number stay on the right under an Arabic page without re-ordering
  their punctuation. The barcode follows the internal code instead of sitting at
  the far edge.
- Tests: `tests/test_item_codes.py` (18), `tests/test_barcodes.py` (17) + the
  migration cases in `tests/test_migrations_adopt_existing_db.py` (5). Full run:
  **886 passed, 3 skipped** (Chromium installed, so the E2E suites ran).

## العهد: an item that comes back is a handover, not an issue

The operator's rule: a laptop, a tractor or a tool is **عهدة** — it leaves the
warehouse with a person and comes back. Recording it as صرف consumed it, so the
shelf lost an asset that was still the company's.

- **`Item.is_custody`** is the catalogue mark, and **`/custody/`** is its own
  page (menu entry ``custody`` after Issues). `stock_manager/custody.py` is the
  one rule set: `handover`, `return_custody`, `open_handovers`, `catalogue`,
  `summary`, `recent_returns`, `set_custody`.
- **A handover is a real stock movement, recorded once.** `handover()` writes a
  `StockDocument` of type `CUSTODY_OUT` through `create_document(...,
  pending=False)`, so the same conditional shelf check as every other issue
  deducts `Item.quantity`. `CustodyHandover` holds the holder, site, date and
  paper number; the document is the movement.
- **A return is the other direction, not a deletion.** `return_custody()` writes
  `CUSTODY_IN` and adds the quantity back, and refuses more than
  ``quantity - returned_quantity`` — the row's own arithmetic is the ceiling.
  The row stays as history; `is_open` is false once fully returned.
- **Custody is never an issue.** `StockDocument.ISSUE_TYPES` (used by the issues
  page, report and reconciliation) excludes both custody types, and
  `create_document` refuses a `SITE_ISSUE` line whose item is marked custody.
  The message names the custody page. The issues report and missing paperwork
  therefore never list a handover.
- **The holder is a person with a national ID (الرقم القومي), not just a name.**
  `CustodyHandover.national_id` (migration `0025`, adopted with `ensure_models`)
  is required by `custody.handover()`, which stores digits only: `290-0101
  1201234` and `٢٩٠٠١٠١١٢٠١٢٣٤` both become `29001011201234`, and anything that
  is not exactly 14 digits is refused **before** the document exists. Rows
  booked before the column existed keep an empty value and print `—`; the form
  is the place that insists, so a legacy sheet can still be printed.
- **A paper number is booked once** (`external_ref`, the existing unique index):
  a second handover with the same number is refused before stock moves.
- **The catalogue cannot hide a held item.** Unticking a row with an open
  handover is refused; otherwise the balance on the page and the mark in the
  catalogue would disagree. `set_custody` audits `item_updated`.
- **A site user sees only their own custody**: `open_handovers(site)` filters by
  the holder's site, the receipt is 404 for a stranger, and the handover,
  return and catalogue forms are manager-only.
- **The receipt** (`/custody/<pk>/print/`) prints the holder, the national ID,
  site, dates, the paper number and the item lines plus every return, with
  signature lines for the person handing over and the person receiving. The
  open-custody and returns tables carry the ID in a `dir="ltr"` cell, because a
  14-digit number re-orders in an RTL row.
- Migration `0021_custody` adds the column and the two tables through
  `_adopt.ensure_models`, so a database built by `--run-syncdb` still deploys;
  the two `AlterField`s are state-only (choices are not a constraint).
- Tests: `tests/test_custody.py` (36) covers the deduction, both refusal paths,
  the national ID (required, 14 digits, spaced and Arabic-Indic digits folded),
  partial/full/over return, the unique paper number, the catalogue guard, the
  issue refusal, the report/reconciliation exclusion, site scoping and the
  receipt. Full run: **1010 passed, 41 skipped**.

## Spending sheets: approval, draft sheet, voucher number, Oracle

The paper trail follows the company's own order; keep the code matching it.

- **A site request is approved against its paper.** The warehouse keeps the
  request book's number (`external_ref`, unique). Approving deducts stock at
  once (`stock_manager/issue_workflow.py::release_requests`). The request is a
  site-issue `StockDocument`; `representative` records who carried it (المندوب).
- **Nothing here moves stock after approval.** Spending sheets, voucher numbers
  and the Oracle hand-off only record which paper an issued line is on.
- **Draft sheet (`SpendingSheet`, `SH-YYYY-NNNN`).** It freezes the lines it
  holds, so an issue approved after printing cannot change the printed paper.
  It prints as DRAFT with the quantities, Oracle code and place; the operator
  copies it by hand into the three-copy voucher book (the app never replaces it).
- **The printed book is per item, so the rows are too.** `spending.group_lines`
  groups by site, SKU, unit and voucher — **not** by the written location, which
  is a column value. Two requests for one site, one of them under «ZONE C», are
  one row with the summed quantity, both request numbers and the locations
  listed (`site — ZONE C`); the operator was printing the same article twice and
  adding it up by hand. Two sites stay two rows, and a row split across vouchers
  stays split, because the voucher column has to name one number.
- **Voucher number (`IssueVoucher`).** Typed back against the chosen sheet lines.
  One sheet spans several vouchers; one voucher may cover several sites. A
  number already in use needs "add to the existing voucher" ticked; a posted
  voucher takes no more lines and cannot be cleared.
- **Open lines** are approved site issues with no sheet, no voucher, no company
  permit and no per-document Oracle post, so the Oracle balance is never
  deducted twice.
- **Oracle** is marked per voucher (`IssueVoucher.oracle_posted_at`). The older
  per-document Oracle columns stay for documents posted before this change.
- Pages: `/issues/` (queue + manual paper), `/spending/` (open lines, sheets,
  Oracle hand-off), `/spending/<id>/` (rows and vouchers),
  `/spending/<id>/print/` (the DRAFT). `/issues/report/` is the read-only report.
- The handwritten voucher is «إذن الصرف»; the older company permits keep their
  wording («إذن مسجّل على المستند») so the two are never confused.

## A typed code fills the line (الإضافة / الصرف)

The operator types the code once; the line completes itself.

- **One endpoint resolves every spelling**: ``GET /api/items/lookup/?code=…``
  (``views/document_api.py::item_lookup_api``) uses
  ``documents.find_item_by_code``, so an Oracle code, our internal code and a
  scanned label answer with the same item. An internal code answers with the
  member Oracle code whose balance moves, and the form replaces the typed code
  with it.
- **One script for both pages**: ``static/js/document-form.js`` owns the site
  field, adding/removing a line and the lookup; ``receipts.html`` and
  ``issues.html`` load it instead of their two identical inline copies.
- **It fills the catalogue, never a guess**: English description, Arabic name,
  unit and a stock hint. An unknown code leaves the fields for a new item (the
  additions flow) and says so; a custody item says it is handed over on the
  Custody page, not issued.
- **The hint is its own grid row** (``.sap-line__hint``, ``grid-column: 1 / -1``)
  and is hidden while empty, so it never shifts the five inputs beside it.
- Tests: ``tests/test_item_lookup.py`` (7) covers names/unit/stock, internal
  code → Oracle code, a scanner's extra spaces, an unknown code, the sign-in
  requirement, and both pages loading the module with the hint.
  Full run: **1010 passed, 41 skipped**.

## The document number is typed on the addition's edit page

The operator photographs the paper, and the number on it arrives late or wrong.
`/documents/<pk>/edit/` now carries **رقم المستند** (`external_ref`) beside the
reference, and the manager can type it on an addition that is already approved.

- **It is paper, not stock.** `external_ref` joined
  `documents.EDITABLE_ADDITION_FIELDS`, so the same path that changes the
  supplier and the date changes the number, and `_apply` is never called —
  approving is what moved the stock.
- **Unique across documents, and the message names the holder.** A taken number
  is refused before the save with «رقم المستند X مسجَّل بالفعل على RCV-…»; the
  unique index stays the referee, the check is the sentence.
- **Empty clears it** (`None`, not `""`), so a number typed on the wrong
  document can be moved: clear it here, then type it on the right one. The value
  is capped at the column's 80 characters.
- The audit line carries `external_ref` like every other edited field.
- Tests: `tests/test_addition_changes.py` (+6) — typed on an approved addition
  with the stock untouched, the duplicate refused naming the other document,
  the same number kept without an audit row, cleared to NULL, the field on the
  page, and the page saving it. Full run: **1016 passed, 41 skipped**.

## The phone types the quantity and reads the Arabic name

Two operator asks on the entry screen: a pallet of 240 is typed, not tapped 240
times, and the article is read in Arabic.

- **The quantity is an `EditText` between the − and + buttons**
  (`row_draft_line.xml`), `inputType="number"`, six digits. The buttons stay:
  one tap for a single piece is still the common case.
- **Typing follows the field, never a rebuild.** `renderLines()` re-inflates the
  row, so a keystroke that called it would take the cursor away mid-number: the
  watcher updates the draft, the total and the row colour in place. The +/−
  buttons still rebuild, because a tap has no cursor to lose.
- **A blank field is not zero** (`QuantityText.parse`): typing over a number
  passes through an empty field, and reading that as 0 would wipe the quantity
  being typed. Blank/unreadable leaves the draft alone and `commitQuantity`
  puts the number back when the field is left.
- **Arabic-Indic digits need no translation table.** `toIntOrNull` goes through
  `Character.digit`, which reads any Unicode decimal digit, so `٤٢` is 42. A
  folding table was written first and removed after measuring: the Kotlin test
  passed with it deleted. The test stays — it pins the operator's keyboard, not
  the table.
- **A typed number above the shelf is kept and reported**, not trimmed: the row
  turns red, leaving the field says «المتاح في المخزن …» and the review button
  refuses with the same sentence. Trimming would send a document that lies.
- **The Arabic name is the catalogue's** (`ItemInfo.arabicName` ←
  `arabic_name` in the lookup payload), shown under the English name on the
  entry row, in the scan toast, and on the review screen. An item with no
  Arabic name hides the line rather than showing an empty bold one.
- Tests: `DocumentDraftTest` (+7, `gradle :app:testDebugUnitTest` — 50 pass),
  `tests/test_android_sources.py` (+7 text guards), and
  `tests/test_mobile_documents.py` (+1: the lookup answers with `arabic_name`).
  Full Python run: **1034 passed, 41 skipped**.
- **Build 7 (1.5.0) is published**: `v7` / `warehouse-7.apk`, sha256
  `ad42b0c81e517572d71db5469d637e38a466a4d7542095f9c762bbd6da0a315c`,
  6,177,551 bytes. The packaged layout was checked with `aapt2 dump xmltree`
  (EditText with `inputType=number` between the two buttons), not assumed, and
  `/api/mobile/version/?code=6` on the live host answers `build 7`.

### Building the app in this sandbox (no JDK, no SDK by default)

The container has no Java at all, so the APK is built from user-space downloads:

```bash
curl -sL -o jdk.tar.gz "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
curl -sL -o cmdline-tools.zip https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
chmod -R +x sdk/cmdline-tools/latest/bin        # the zip's modes are lost
sdkmanager --sdk_root=$SDK --licenses          # yes | sdkmanager
sdkmanager --sdk_root=$SDK "platform-tools" "platforms;android-34" "build-tools;34.0.0"
curl -sL -o gradle.zip https://services.gradle.org/distributions/gradle-8.7-bin.zip
```

Then `android/local.properties` holds `sdk.dir=…` (gitignored) and
`scripts/publish_app.py` is pointed at them with `JAVA_HOME`, `ANDROID_HOME`,
`GRADLE_BIN`, `GRADLE_USER_HOME`. `unzip` is missing — `python -c "import
zipfile…"` unpacks both archives.

## تعديل الإضافة: بنود تُضاف وبنود تُحذف

The operator asked for one thing on the addition's edit page: a line can be
added and a line can be removed — not only the details retyped.

- **A pending addition is edited in place.** `/documents/<pk>/edit/` now draws
  its lines as `.sap-lines` rows (the same markup as the create form) with an
  «إضافة بند» button, a remove button on every row, and the catalogue lookup:
  typing a code fills the names and the unit and shows the stock. Saving
  replaces the lines with the submitted ones, so a row that is gone from the
  page is gone from the document — nothing has moved yet.
- **An approved addition is corrected, never rewritten.** Its lines are what
  `ledger.py` reads an item's movements from, so editing them in place would
  make the record disagree with the stock it moved. The card is now
  «إضافة بنود أو حذف بنود»: each booked line shows what was booked, a right
  quantity (0 removes it) and a remove toggle, plus blank rows to add a line
  that was missing, and a reason. `correct_addition(..., new_lines=…)` books
  the increases and the additions as one correction-in document and the
  decreases as one correction-out, both pointing at the addition.
- **The remove button zeroes the quantity and says so** (`data-booked` keeps the
  number for the undo, a second click restores it). A booked row cannot leave
  the DOM: a row that is not submitted is a line the server never hears about,
  so it would silently stay.
- **A line already on the addition cannot be added again** — the refusal names
  the code and points at the quantity field instead. Two lines for one article
  would be counted twice in the record.
- **`document-form.js` serves every form on the page** (`form[data-document-form]`,
  `[data-document-lines]`, `[data-add-line]`, `template[data-line-template]`),
  because the approved page carries two forms. Binding only the first one left
  the correction card's buttons dead — found in a browser, not by the tests.
- **A blank row is cloned from a `<template>`**, never from the first row: the
  first row of a correction card is a booked line, and cloning it carried its
  `line_id` and quantity into the new line.
- Tests: `tests/test_addition_corrections.py` (adding, removing, both at once,
  a repeated code, a new item's two names, the page's controls and both saves)
  and `tests/test_addition_changes.py` (a pending addition adds and removes
  lines from the page, nothing moves). Full run: **1084 passed, 3 skipped**
  (Chromium installed, so the E2E suites ran).

## صنف ليس له كود أوراكل بعد: الإضافة تقبله بكود مؤقت TMP-n

Goods reach the shelf before Oracle issues the item code, and the form demanded
a code, so the line could not be entered at all: the goods were on the shelf and
off the books. An addition now takes a line with a name and no code.

- **`with_temp_codes()` in `documents.py` is the one place that allocates.** It
  runs for an addition — `create_document` when the direction is IN, the pending
  edit, and `correct_addition`'s added lines — and nowhere else: an issue of an
  article that is not in the catalogue is refused (`parse_lines`), because
  nothing can leave a shelf it was never booked onto.
- **A blank row stays blank; a row with a quantity and nothing else is
  refused.** `_form_lines` keeps a row that has a name even without a code, so
  the name reaches the service; a row with a quantity but no code and no name is
  an error, because dropping it silently is a document that lies.
- **The number is never reused.** `next_temp_number()` counts the codes in the
  catalogue **and** in the document lines, so a pending addition already holds
  its number, and a code whose article was renamed stays spent. An old paper
  must never point at a new article. Two named lines in one document get
  TMP-00001 and TMP-00002.
- **The exit is the existing rename.** The manager types the Oracle code over
  `TMP-…` on the Items page; `views.items._rename_oracle_code` moves the item
  and every live reference (`StockDocumentLine.item`, `ShopItem`,
  `TransferItem`, `GoodsReceiptLine`) and keeps the line's `sku` snapshot, so
  the paper still says what was written on it when it was booked.
- **The pages say so**: the additions page and both edit cards carry one
  sentence («صنف ليس له كود أوراكل بعد: اكتب اسمه واترك الكود فارغًا…»), so the
  operator does not have to know the rule from a conversation.
- Tests: `tests/test_items_without_codes.py` (13) — the temporary code, one
  number per article, a coded and a codeless line in one document, both names
  still required, the quantity-only row refused, the issue refused, the pending
  edit, the correction card, the page post, the hint, and the rename that takes
  the code over. Full run: **1097 passed, 3 skipped**.

## الأزرار الجديدة لا تعمل: الملف الثابت كان قديمًا في المتصفح

The operator reported that «إضافة بند» on the edit-addition page did nothing:
only the three blank rows that the page ships with, and no way to add another.
The page was new; the **script it loaded was not**.

- **`WHITENOISE_MAX_AGE` is thirty days**, and the storage was
  `CompressedStaticFilesStorage` — the file name never changes, so a browser
  that loaded `/static/js/document-form.js` once kept it for a month. The old
  script began with `document.getElementById("documentForm"); if (!form) return;`,
  and the edit page has no `#documentForm`, so it returned at the first line and
  nothing on the page was wired. Locally it never showed: every Playwright run
  starts with an empty cache.
- **The fix is the name, not the cache header**:
  `stock_manager/static_files.py` → `WarehouseStaticFilesStorage`, a
  `CompressedManifestStaticFilesStorage` whose name carries the content hash
  (`document-form.6d1234b5da5c.js`). A changed file is a new URL, so a
  thirty-day cache is correct. `tests/test_static_cache.py` pins the pair
  (hashed backend + a long max-age) and that `manifest_strict` is off.
- **`manifest_strict = False` alone is not enough**: without a manifest Django
  hashes the file by reading it from disk, and with nothing collected that
  raises `ValueError: The file 'img/favicon.png' could not be found` on every
  page. `stored_name()` now falls back to the plain name, which is the name the
  finders serve.
- **`static/` (STATIC_ROOT) left git.** It was collected output committed by
  accident, and with hashed names it would churn on every asset change. The
  build runs `collectstatic`, so nothing needs it in the repository. The e2e
  harness now reads jQuery from `django/contrib/admin/static/…` instead of the
  collected copy.
- **The suite must not depend on a collectstatic run**: a developer who ran it
  has a manifest in `static/`, the pages then ask for hashed names, and the test
  live server serves from the app finders — every stylesheet 404s and the
  browser tests fail for a reason unrelated to the code. `tests/conftest.py`
  points `STATIC_ROOT` at an empty temporary directory for the whole session.
- **Verify it where it broke**: `DEBUG=True` short-circuits `url()` and returns
  the plain name, so a local screenshot proves nothing about the hashed name.
  Check `staticfiles_storage.url("js/document-form.js")` with `DJANGO_DEBUG=False`,
  and on the live host read the login page's `<link rel=stylesheet>`.
- Full run: **1100 passed, 3 skipped**.

## A change to an addition stays on the addition and waits for approval

The first cut booked an edit of an approved addition as a **correction document**
(`RCV-…`, a `corrects` FK) and showed it on the addition's page. The operator
refused it: «المفروض يظهر في نفس المستند وياخد اعتماد للتعديل الجديد… كده هيعمل
لخبطة جامدة للمستخدمين». One sheet of paper, one number.

- **`stock_manager/amendments.py` is the rule set.** `AdditionAmendment` +
  `AdditionAmendmentLine` (migration `0026`, adopted with `ensure_models`) hold
  what the manager asks for; `request_change` writes it and moves nothing;
  `approve_change` moves the **difference**; `reject_change` moves nothing. The
  document never leaves `approved`, keeps its number and its lines until the
  approval.
- **The requested quantity is absolute, not a delta** — what the line should
  read — so approval can check it against the shelf and against the paper. A
  line set to 0 is removed on approval and its stock returned.
- **The form shows what the stock holds, corrections included**
  (`effective_quantities`): an addition that already carries a correction of +2
  reads 6, and asking for 6 is refused as «nothing changed». Typing against the
  paper's 4 would add the two again — the double count the operator asked about.
- **A correction booked before this existed is folded in at approval**
  (`_fold_corrections`): its lines are applied to the addition's lines and the
  correction document is deleted, with an audit sentence. Its movement is
  already in the stock, so folding moves nothing — it only makes the lines and
  the movements behind them say the same thing again.
- **The ledger stays equal to the balance** after every approval: the movement
  is the difference between the old and the new line, and the line is what the
  ledger reads. `test_the_ledger_keeps_saying_what_the_stock_says` compares the
  two deltas, and `test_the_fold_keeps_the_ledger_equal_to_the_stock` does the
  same across a fold.
- **One pending change per document**: a second save replaces the first, so a
  manager still editing does not leave two changes on one paper.
- **The pending change is visible where the manager looks**: a card on
  `/documents/<pk>/` (code, description, what the addition says, what is asked,
  the difference, the reason, who asked) with «اعتماد التعديل وتصحيح الرصيد» /
  «رفض التعديل» for a manager, and a «تعديل في انتظار الاعتماد» pill on the
  additions list. The edit page posts to `/documents/<pk>/amend/`; the decision
  posts to `/documents/<pk>/amend/decide/`.
- **`documents.correct_addition` and its view are gone**: the old path created
  the second number the operator refused. Old correction documents in the live
  database still render (the «تصحيحات مسجّلة قبل تعديل الإضافة» card).
- Tests: `tests/test_addition_amendments.py` (30) — nothing moves on request, no
  second document, replacement, the reason, refusal, the shelf ceiling,
  removal returns the stock, the fold, the ledger guard, both pages, the list
  pill, manager-only, the audit trail. Full run: **1106 passed, 3 skipped**.

## «مصروفات المواقع», not «مخزون المواقع»

The card at the bottom of `/stock/` was called «مخزون المواقع» (site stock) and the
operator corrected the name: «يبقى كده مش مخزون يبقى اسمه مصروفات الموقع». What the
number is: what the warehouse **issued** to a site, less what that site **returned**.

- **`ShopItem.quantity` is that net figure** and it moves only through approved
  documents — `site_issue` adds, `site_return` subtracts (`_move_site_stock` in
  `documents.py`). Nothing on the page edits it, and a row disappears at zero.
- **The card carries the arithmetic in its subtitle** («اللي خرج من المخزن لكل موقع
  ناقص اللي رجع منه»): a site that received 240 and returned 40 reads 200, and
  without that sentence 200 could be read as "spent", which is the opposite of
  what the warehouse needs to know.
- **The label is «مصروفات المواقع» / "Issued to sites"**, and the KPI tile
  «سطور مصروفات المواقع» / "Site issue lines" on both `/stock/` and the dashboard.
  The words «مخزون المواقع» / "Site stock" must not come back on that card.
- `tests/test_balance_export.py::TestTheSiteTableIsNamedForWhatItHolds` pins the
  English title, the subtitle and the Arabic wording.
- **The API keys are untouched** (`site_stock`/`ShopItem`): only the visible labels
  changed, so the installed Android builds keep working.

## إضافة إلى المخزن: three cases, three papers — and the permits can arrive later

The operator described how goods actually arrive and what paper each way carries.
The form asked one generic set of questions («Supplier / other project», «Purchase
order / reference») whatever the type, so a clerk filing a transfer had to guess
where the transfer number belonged.

- **`stock_manager/document_fields.py` is the one definition.** `PaperField`
  (name, label, required, kind, placeholder, hint, `later`) and three tuples —
  `TRANSFER_IN_FIELDS`, `PO_RECEIPT_FIELDS`, `SITE_RETURN_FIELDS` — held in
  `FIELDS_BY_TYPE`. A type that is not there (an issue, a correction, custody)
  keeps the form it always had; `tests/test_addition_paper_fields.py` pins that the
  issues page carries no specification.
- **The cases, as the operator listed them**
  - `project_transfer_in` — المشروع المحوّل منه · رقم إذن التحويل · تاريخ إذن
    التحويل · أمين المخزن القائم بالتحويل · اسم المستلم · رقم إذن الإضافة · تاريخ
    إذن الإضافة · الملاحظات,
  - `po_receipt` — اسم المورد · رقم أمر الشراء (PO) · تاريخ الاستلام · اسم
    المستلم · رقم إذن الإضافة · تاريخ إذن الإضافة · الملاحظات,
  - `site_return` — الموقع المرتجع منه (مكان التركيب في المشروع، نص حر) · الموقع
    المسجّل في القائمة (اختياري) · المهندس القائم بالارتجاع · تاريخ الارتجاع · رقم
    إذن الارتجاع · تاريخ إذن الارتجاع · الملاحظات.
  The addition permit and its date are `later=True`: the clerk often does not have
  the paper when the goods are on the shelf, and the operator asked for them to be
  fillable after saving.
- **Three new columns on `StockDocument`** (migration `0027`, adopted with
  `ensure_models`): `reference_date` (the date on the permit named in `reference`),
  `permit_date` (the date on the addition permit) and `handed_by`. All nullable or
  blank — a database that refuses the entry until the paper is found pushes the
  work onto a note on the desk.
- **The labels, the required marks and the visibility are one specification with
  three readers.** `template_spec()` renders it into the page with `json_script`
  (in the reader's language), `document-form.js` shows / renames / reorders the
  fields, and `document_fields.validate()` refuses the POST naming what is missing
  («الإضافة ناقصة البيانات دي: …»). A date the browser cannot read counts as
  missing (`31/11/2026` is not a date).
- **A hidden field must not stay `required`.** Switching the type left `required`
  on a field the new type hides, and the browser then refused to submit with no
  message at all — the form simply did nothing. `applyPaper()` clears `required`
  before applying the specification. Found in the browser, not by the tests.
- **The fields the form renders once** are wrapped in `[data-field=…]` inside
  `[data-paper-grid]`; `reference_date`, `handed_by` and `permit_date` are
  `d-none` by default, because an issue form has no transfer permit.
- **«الموقع المرتجع منه» is a place, not a user account.** The operator corrected
  it: the goods come back from a block or a floor in a project, written on the
  return permit, and picking a `shop_users` account to file a return is not the
  job. The required field is now the free-text `location` («الموقع المرتجع منه —
  مكان التركيب في المشروع»); the registered site is offered beside it as
  **optional**, because choosing one is what takes the quantity off that site's
  «مصروفات المواقع». `documents.create_document` already accepted a site **or** a
  written location; its refusal now names both («اكتب مكان التركيب في المشروع، أو
  اختر الموقع المسجّل»).
- **The site rule left the page script.** `document-form.js` carried a hard-coded
  `docType.value !== "site_return"` beside the specification — a second
  definition of which type shows the site. The specification lists `site` where
  it applies, so the special case is gone and `/receipts/` passes `site_types=""`;
  the issues page keeps `site_types` because it has no specification.
- **The validation is on the web form, not inside `create_document`.** The phone's
  payload is simpler and installed builds must keep working; a phone document is
  approved by a manager who can fill the paper from `/documents/<pk>/edit/`.
- **`/documents/<pk>/` says which paper it is showing.** `paper_rows()` labels the
  rows with the words the type uses — «رقم إذن التحويل» on a transfer, «رقم أمر
  الشراء» on a delivery — instead of one generic «المرجع» for three different
  sheets. The empty «مكان الاستخدام» / «اسم المهندس» rows are no longer printed on
  an addition.
- **`/receipts/` now refuses an incomplete delivery.** Supplier, PO, receipt date
  and receiver are required; `tests/test_documents.py`, `tests/test_items_without_codes.py`
  and three e2e cases were updated to fill them, and
  `test_an_incomplete_document_is_refused` now asserts the browser marks the
  supplier required (the server refuses the same thing — both are tested).

### The papers attached to a document (المستندات المرفقة)

- **`DocumentAttachment`** (migration `0027`): document FK, `name`,
  `content_type`, `size`, the bytes in a `BinaryField`, uploader and time. Several
  pages per document — a transfer permit and the addition permit are two sheets of
  one movement. `MAX_BYTES = 8 MB` a page, `MAX_PER_DOCUMENT = 10`, and only JPG /
  PNG / WEBP / PDF (a browser that says `octet-stream` is decided by the extension).
- **Kept in the database, never on disk**: Render wipes the disk on every deploy,
  the same reason the voucher photo is a `BinaryField`.
- **The paper is uploaded on the form that books the goods, and after saving.**
  The operator's first report was «لم أجد شيئًا لرفع المستندات»: the card lived
  only on `/documents/<pk>/`, and the form redirected back to `/receipts/`, so
  nobody met it. `partials/document_form.html` now carries the file input
  (`show_attachments`, on `/receipts/` and `/issues/`), the form is
  `multipart/form-data`, and `attach_uploaded_pages()` stores what was posted —
  then the operator lands on the document page (`/documents/<pk>/`), which is
  where the rest of the pages and the print buttons are.
- **A refused page never undoes the booking**: the file is checked after the
  stock has moved, so the message names the file and the document page still
  takes it later. (`tests/test_document_attachments.py::
  test_a_refused_file_does_not_undo_the_booking`.)
- **Uploaded any time after saving too** — `/documents/<pk>/attachments/` is its
  own POST, so a failed upload cannot look like a failed booking. The card on the
  document page lists each page with its size, uploader and a delete button
  (manager only: a missing page is a missing permit), and the file is served back
  from `/documents/<pk>/attachments/<id>/`.
- **Who may attach**: a warehouse manager, or the person the document belongs to
  (its creator, or the site it was issued to). `stock_manager/attachments.py` is
  the only rule; the download view asks the same question.
- **Audited** as `attachment_added` / `attachment_removed`, with the document
  number and the file name.
- Tests: `tests/test_document_attachments.py` (19) — two pages stored and listed,
  the site owner attaching, another site refused, an `.exe` refused, the size and
  the ten-page limits, download bytes and content type, manager-only removal, and
  "an upload never moves stock".

## كارت الصنف: 400 cards a sheet, not 60

The operator printed a project's item cards and got 60 of them:
`MANUAL_CARD_ROWS = 60` was the number of typed rows the server read, so every row
after the sixtieth vanished without a word.

- **`MANUAL_CARD_ROWS = 400`.** A project's items are printed in one go.
- **The rows are counted as the longest posted column**, not as the number of
  descriptions: a row that names only an internal code is still a row.
- **Rows past the limit are reported, not dropped**: the sheet prints the first
  400 and says «%(extra)s سطر ما اطبعوش: الورقة الواحدة بتاخد %(limit)s سطر كحد
  أقصى.» Silent truncation is the defect, not the limit.
- **`MANUAL_CARD_LIMIT = 4000` cards a sheet.** A row may ask for up to
  `MAX_COPIES` (400) copies, so 400 rows could mean 160,000 pages; past 4000 the
  sheet refuses and names the row it stopped at, rather than handing a browser a
  page that never finishes.
- **`DATA_UPLOAD_MAX_NUMBER_FIELDS = 12000` in `ssm/settings.py`.** Seven fields a
  row × 400 rows is 2,800 parameters, over Django's default of 1,000: without this
  the POST died in `TooManyFieldsSent` before the view ran. The limit stays
  bounded; a form is not an attack surface here, an unbounded POST is.
- The form states the limits in one sentence («الورقة الواحدة بتاخد لحد 400 سطر
  و4000 كارت»), so "why did only some print" has an answer on the page.
- Tests: `tests/test_manual_item_cards.py` (+4) — 400 rows all print, 405 rows
  print 400 and report 5, the 4000-card cap is enforced and named, the form states
  the limits. Full suite: **1166 passed, 3 skipped**.

## الصرف: three cases, each with its own paper — and one page after the movement

The operator named the three ways goods leave the warehouse and the paper each
one arrives on. The issue form used to ask one generic set of questions whatever
the case, so the clerk had to guess where the transfer permit number belonged and
the gate's number (رقم تصريح إذن الخروج) had nowhere to go at all.

- **`SITE_ISSUE` — صرف لموقع**: the registered site (offered, not demanded: an
  issue can name its place in words), رقم طلب الصرف, تاريخ الطلب,
  المستلم/المندوب, القائم بالصرف, مكان الاستخدام أو التركيب, المهندس القائم
  بالتوقيع, رقم توقيع إذن الخروج, ملاحظات.
- **`PROJECT_TRANSFER_OUT` — تحويل لمشروع آخر**: المشروع المحوّل له, رقم إذن
  التحويل, تاريخه, أمين المخزن القائم بالصرف, المستلم/المندوب, رقم تصريح إذن
  الخروج, ملاحظات.
- **`SUPPLIER_RETURN` — مرتجع لمورد**: اسم المورد, رقم أمر الشراء (PO), أمين
  المخزن القائم بالصرف, المستلم/المندوب, رقم تصريح إذن الخروج, ملاحظات.
- **The spec is the form and the page.** `document_fields.SITE_ISSUE_FIELDS` (and
  its two siblings) drive `paperFieldsSpec` in `document_form.html`, so the page
  shows the case's fields in the operator's own order and hides the rest;
  `paper_rows` labels the saved document the same way **in the same order**.
  Adding a field to a case is one `PaperField` **plus one `<label data-field>`
  block** in `document_form.html`: the script can only reveal an input that
  exists, so a spec field with no block is invisible — and the server then
  refuses a document the operator cannot fill. (That is exactly what happened
  to `receipt_permit_no`, and `test_every_spec_field_has_an_input_on_the_page`
  now fails on it.)
- **القائم بالصرف is optional and free text, with the app's users offered.**
  `people.app_user_names()` fills a `<datalist>` (`#appUserOptions`), so a name
  can be typed by hand or picked from the people who carry a phone. The field is
  not a foreign key: the keeper may be someone with no account.
- **`StockDocument.exit_permit_no`** (migration `0028`, adopted with
  `ensure_models`) holds the gate's number. It is `later=True` **because the
  document page now carries «تصحيح الورق»** (below): the hint promises a screen
  that exists.
- **`StockDocument.receipt_permit_no`** (migration `0029`, adopted the same
  way) is **رقم إذن الاستلام** — the store's own paper when a purchase order
  arrives. It is a **different number** from the addition permit in
  `external_ref`: one proves the goods were received, the other that they were
  added to the books. The operator asked for it on `PO_RECEIPT` and it is
  **required** there, because the paper is signed at the counter as the goods
  come in. It is editable afterwards from both the addition's edit page and
  «تصحيح الورق», and the phone payload carries `receiptPermitNo` even though the
  app never books a `PO_RECEIPT` (it books site issues and site returns).
- **The paper is required before the stock moves**: `validate` runs on the issues
  page and names the missing fields in Arabic («المستند ناقص البيانات دي: …»).
  The existing posts in the tests had to grow the paper for that reason.
- **The document page names the site's person, not the login**
  (`person_name`), and does not print the generic «المورد / المشروع الآخر» twin
  beside the type's own label (`paper_names` in the view context).
- **Both doors carry the same paper**: `POST /api/mobile/documents/` accepts
  `handed_by` / `exit_permit_no` and returns `representative`, `handedBy`,
  `exitPermitNo`, so the app can collect them when it is taught to.
- **Uploading a page after saving** is the same attachments card on the document
  page: the paper can be scanned once the truck is gone.
- Tests: `tests/test_issue_paper_fields.py` (27) pins the three field sets and
  their order, the booking of each case, the Arabic refusal, the page labels, the
  row order, the page attached after saving, and the paper correction below.

## سجل الصنف: صفحة من الأصناف، وشيت إكسيل بنفس السطور

The operator asked for two things in one sentence: *how do I get the item's
record — every addition and issue — and can it come out as Excel?*

- **The page is `/stock/ledger/`** (`item_ledger_page`) and it is now an entry in
  the menu (`item_ledger`, right after Items) **and a «سجل» button on every row of
  the items table** (`warehouse-tables.js` → `/stock/ledger/?q=<code>`). It used to
  be reachable only by typing the address, which is why the operator asked.
- **`GET /stock/ledger/export/?q=<code>`** returns the same record as a workbook
  (`stock_manager/ledger_export.py`). Both the page and the sheet read
  `ledger.item_movements()`, and `_resolve()` in `views/ledger.py` resolves the
  typed query once for both — a download cannot describe a different item from
  the page beside it.
- **One row per movement, both directions**: date, document number, kind,
  وارد/صادر, quantity, unit, quantity in the stock unit, company permit, issue
  voucher, spending sheet, party, status. Then the three totals the page shows
  (إجمالي الوارد / إجمالي الصادر / الرصيد الحالي). An item with no movements says
  so in the sheet instead of printing an empty grid.
- **The sheet is RTL, landscape A4, header row repeated and frozen**, and a
  description beginning with `=`/`+`/`-`/`@` is neutralised (`escape_formula`).
- **A download is audited** as `DATA_EXPORTED` / `entity="item_record"`, and a
  site user is refused before any query — the page's own rule.
- **The choice labels were English on the Arabic page.** `get_doc_type_display()`
  and `get_status_display()` read `TYPE_CHOICES` / `STATUS_CHOICES`, which were
  plain strings, so the record table said "Issue to site · Approved" in an Arabic
  page and in the Arabic sheet. They are `gettext_lazy` now, and the three labels
  that had no Arabic entry (`Addition`, `Custody handover`, `Custody return`) were
  added to `scripts/build_messages.py`. `makemigrations --check` still says "No
  changes detected" — a label is not schema.
- Tests: `tests/test_item_record_export.py` (14) reads the workbook back with
  openpyxl: the rows and both directions, the twelve Arabic headers, the item's
  identity line, the totals against `ledger.totals()`, RTL/landscape/freeze,
  formula escaping, the empty-record sentence, the download itself, the unknown
  code returning with a sentence, the site-user refusal, the audit event, the
  page's button, and that the row links to the record. Full suite: **1244 passed,
  3 skipped**.

## البحث بالوصف يشمل التوصيف العربي (and every screen asks one function)

The operator: «عند البحث بالوصف يجب أن يشمل التوصيف العربي». The catalogue carries
an English description and an Arabic name, and the person at the counter types
whichever one is written on the paper in their hand — so a search that read only
`description` found nothing, and the item looked missing from the warehouse.

- **`stock_manager/item_search.py::item_search_q(query, prefix="")` is the one
  filter**: Oracle code, English description, Arabic name, internal code. The
  `prefix` reaches an item through another row (`item__` for a site request or a
  shop row).
- **Every screen that searches an item uses it**: the items table
  (`/api/items/`), the site's own rows (`/api/shop_items/`), the site's requests
  (`/api/transfer_items/`), the label picker, the card settings page, the custody
  catalogue and the item record (`/stock/ledger/`). The card settings and the
  label picker keep `sub_inventory` as an **extra** term on top of the helper.
- **Two descriptions are not an item's**: a receipt line (`additions.py`) and an
  audit event (`pages.py`) search their own text and already include the Arabic
  line name; `tests/test_item_search_arabic.py` whitelists exactly those two, so a
  fifth copy of `Q(description__icontains=…)` fails the suite.
- **The search box listens for `input`, not `keyup`.** Found in the browser:
  typing Arabic through an IME, or pasting a description from the Excel sheet,
  never fired `keyup`, so the box looked dead. `search()` is debounced 250ms, so
  a pause costs one request instead of one per keystroke.
- Tests: `tests/test_item_search_arabic.py` (16) drives the filter and every
  screen, and all seven screen cases fail when `arabic_name` is dropped from the
  helper (checked by reverting it). The e2e
  `test_the_arabic_name_is_searchable` fills the box with an Arabic word and
  expects one row. Full suite: **1229 passed, 3 skipped**.

## الأصناف: the table states the catalogue, one item opens at a time

The operator: «كل البيانات حرة للتعديل وهذه خطر — يجب أن يفتح التعديل للبيانات
للبند المطلوب فقط». Every cell of every row on `/stock/` was a live `<input>` for
a manager, saved on **blur**: a stray Tab or a mis-typed digit changed a price or
a balance with no confirmation, no save, and no record of which row was meant.

- **The rows are read-only for everyone.** `warehouse-tables.js` prints text
  (`td.sap-table__sku`, the Arabic name under the description, `· unit`), and the
  only live input left on a row is the site's transfer quantity — that creates a
  request, it does not edit the catalogue.
- **`#itemEditDialog` is the only way in**, opened by the row's «تعديل»
  (`edit-item-btn`) and naming the item it edits (`#itemEditMeta`: internal code
  and Oracle code). Nothing is written until «حفظ».
- **One writer**: `saveEditor` in `warehouse-items.js` PUTs the six fields the
  dialog offers (`sku`, `description`, `arabic_name`, `retail_price`, `quantity`,
  `unit`) to `/api/items/<sku>/`. The old blur-save `updateItem` is gone, so there
  is no second path that writes an item.
- **الاسم العربي is editable now** — it was displayed but could not be changed
  anywhere on the page, although the API and the audit already accepted it.
- **The price is called «السعر»**, not «سعر البيع»: the operator's word, and one
  price on the page and on the printed paper.
- **The row's record reaches the dialog through jQuery `.data('item')`, never
  through an attribute in the markup**, so a description with quotes cannot break
  out of the HTML (the XSS test now drives the dialog).
- The API was never the problem: `ItemViewSet.update` is partial, manager-only,
  audited as `item_updated` with the changed field names, and refuses a duplicate
  Oracle code. The danger was the UI, which is what changed.
- Tests: `tests/test_items_page_dialog.py` (10) pins the read-only renderer, the
  single dialog, the Arabic-name field, the one PUT, the label, and that one
  item's write leaves the next one alone. The e2e suites were reworked to the
  dialog (`test_only_the_requested_item_opens_for_editing`,
  `test_the_arabic_name_is_saved_from_the_dialog`); removing `arabic_name` from
  the dialog's field list makes the second one fail. Full suite: **1213 passed,
  3 skipped**.

## The version is stated once, so a deploy can be recognised

`v6.2.1` was typed into `base_app.html` **and** `base_auth.html`, so the two
screens could disagree about which build the operator is looking at — and the
number was never bumped, which made "did the deploy land?" unanswerable from the
page.

- `stock_manager/version.py` holds `APP_VERSION`; the context processor exposes
  `app_version`; both templates print `{{ app_version }}`.
- `tests/test_ui_theme.py::TestTheVersionIsStatedOnce` fails if either template
  hardcodes a version again, and prints the current one on the sign-in page.
- Bump it when the operator-visible behaviour changes: the sign-in page footer
  is the deploy check (`curl -s .../accounts/login/ | grep -o "v6\.[0-9.]*"`).

## تصحيح الورق: the gate's number is written after the truck leaves

The operator's second ask on the same screen: «رقم تصريح إذن الخروج» is written at
the gate, which is after the paper is filed — and an issue had no edit page, so a
number that arrived late had nowhere to go.

- **`documents.edit_paper()`** is the only writer of a booked document's paper.
  It shares `_apply_paper()` with `edit_addition()` (one normalization, one
  `external_ref` uniqueness check), and **never touches the lines or the stock**:
  a corrected number must never become a corrected quantity.
- **`POST /documents/<pk>/paper/`**, manager only, refuses a document already
  posted to Oracle. The card on the document page (`#paperCard`, a `<details>`)
  is shown only where the form can work: a manager, not posted, and a type that
  has a spec of its own.
- **`document_fields.edit_rows()`** is the card: the type's own fields, in the
  type's own order, with what the document already says. `CORRECTABLE` excludes
  **the site** — moving an issue to another site moves that site's issued total,
  which is not a correction.
- **A required field cannot be blanked** from the card: the POST is validated
  against the saved values merged with what was submitted, so «رقم طلب الصرف»
  cannot be emptied by saving the card. The whole POST is refused, never half
  applied.
- **`exit_permit_no` is `later=True` again** (it was not, while nothing could
  write it): the hint «يمكن إدخاله بعد الحفظ» is a promise the page now keeps.
  That is the rule to keep — a hint may not promise a screen that does not exist.
- **A multi-line `{# … #}` is printed, not ignored.** The card's note was written
  that way and appeared on the page in Arabic; it is `{% comment %}` now, and
  `test_the_page_prints_no_template_comment` fails if a `{#` reaches the HTML.
- Verified in the browser, Arabic RTL: «تصحيح الورق» opens with the saved values,
  the gate number is typed and saved («تم حفظ ورق المستند ISS-2026-0001.»), the
  row changes, the lines and the item's balance do not.
- Tests: 11 in `TestCorrectingThePaper` (the late gate number, the audit entry,
  the form's values, the shop user refused and shown no form, a required field
  not blanked, another document's number refused, Oracle-posted closed, no card
  for a type without paper, no printed comment, the receipt permit written on a
  PO receipt's page, and the same number filled from the edit page). Two of them
  fail when the manager check or the validation is removed. Full suite:
  **1197 passed, 3 skipped**.

## The UI shell is a design system, not page-by-page paint

`stock_manager/static/css/ssm-sap.css` is the single stylesheet for the signed-in
shell and the sign-in page. The SAP Fiori skeleton owns every box, gap, grid and
breakpoint; the site-office layer at the end of the file changes **colour and
type only** — warm paper, ink navy and safety amber. A page must keep the layout
it had before the palette.

- **A palette change belongs in the final `:root`**, never in a new rule that
  moves, resizes, pads or regrids a component. The earlier tokens are the
  skeleton's defaults; the last layer overrides them so one edit recolours every
  card, table, KPI tile, form and button.
- **Arabic uses a self-hosted family, not a CDN.** `Warehouse Sans` is
  `noto-sans-arabic.woff2` + `noto-sans-latin.woff2` under
  `stock_manager/static/fonts/` (OFL beside them), because the production CSP
  allows `font-src 'self'`. A CDN link works locally and fails on Render.
- **The sign-in page is the upstream single card.** `registration/base_auth.html`
  renders the shell topbar and one centred card; the palette only recolours
  them. Do not reintroduce a split brand aside or a second layout.
- **The dashboard stays the overview it was**: KPI tiles, the site-request
  queue and quick links in the existing grid. The palette does not hide empty
  tables, change their columns or reflow the quick links.
- **The logo is sized by height with `width: auto`** (upstream rule); a fixed
  width and height boxes the wide wordmark. `tests/test_ui_theme.py` pins that
  rule, and `tests/e2e/test_ui_smoke.py` measures the rendered box on a phone.
- **Arabic labels must not be letter-spaced.** The caps-style tracking is reset
  with `:lang(ar)`, not `[dir="rtl"]`: `tests/test_ui_theme.py` allows exactly
  three `[dir="rtl"]` rules and those are transforms.
- **A value that is LTR (a date, a voucher number) is wrapped in a `span` with
  `dir="ltr"` inside a normal `<dd>`**, not put on the `<dd>` itself. Putting the
  attribute on the grid cell changes its `text-align: start`, so the value jumps
  to the far side of the card.

## A page with several jobs gets section tabs

The job pages used to stack every card: the form, the approval queue, the search
and the recent list all on one scroll. The operator asked for the page's own
content to be divided, not a second site menu.

- **`stock_manager/static/js/section-tabs.js` is the one implementation.** A
  group carries `data-section-tabs`, each button `data-tab="<name>"` and each
  panel `data-tab-panel="<name>"`; the script keeps exactly one panel visible,
  sets `aria-selected`/`tabIndex`, handles Left/Right and opens a panel named by
  the URL hash. Do not copy the click handler into a page.
- **The tabs sit below the KPI/filter strip and above the panels**, never in the
  shellbar: they divide the page, not the product.
- **The first tab is the job the page exists for**: warehouse stock on `/stock/`,
  the new document on `/receipts/` and `/issues/`, open lines on `/spending/`.
  The queue and the history are tabs, not the landing panel.
- **A tab may only be rendered when its content exists** (`{% if pending %}` on
  the approval tab). An empty tab is a promise the page does not keep.
- **Links that must stay reachable live in the page header**, not in a hidden
  panel: `/issues/` puts the issues report and spending sheets in
  `{% block actions %}` so they are visible whichever tab is open.
- **E2E tests click the tab before reading a panel**: `#siteStockTable` is on
  the sites tab, `#recentDocuments` on the recent-additions tab. The guards test
  the page a person sees, so hiding a table behind a tab is a real behaviour
  change, not a styling detail.
- **Mobile tabs wrap; they do not scroll away.** Below `640px` the bar uses
  `flex-wrap` with equal-width buttons, because a clipped third label looks like
  a missing section.
- The generic tabs are loaded from `base_app.html`; `users.js` keeps its own
  two-tab new-user card, which is a form switch inside one card, not a page
  section.

## Finding an addition by its receipt permit

The receipt permit number (`StockDocument.receipt_permit_no`) is searchable from
the additions screen: the free-text box matches it, and `?receipt_permit=` is a
dedicated filter. The results table states the permit on each row. A submitted
search opens the search tab (`search_results is not None`) instead of landing on
the new-addition form and hiding the answer.
