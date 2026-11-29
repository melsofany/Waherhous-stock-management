/*
 * Excel-style column filters for the static tables.
 *
 * Each header cell of a .sap-table gets a small ▾ button. Its popover lists
 * the distinct values of that column with a checkbox each, a search box, and
 * "Select all" / "Clear filter" / "OK". Columns filter together, as in a sheet:
 * a row shows only when it passes every active column filter.
 *
 * Not filtered:
 * - tables marked data-no-filter. Their rows are paged by the server, or
 *   refreshed by a script one page at a time, so a filter would only see part
 *   of the data;
 * - tables with merged cells (rowspan / colspan), because hiding a row would
 *   hide the wrong cells.
 * Placeholder rows (an empty-state message, class sap-empty) are never hidden.
 */
(() => {
    'use strict';

    const labels = (() => {
        const source = document.getElementById('tableFilterStrings');
        const read = (key, fallback) => (source && source.dataset[key]) || fallback;
        return {
            column: read('column', 'Filter column'),
            search: read('search', 'Search values'),
            selectAll: read('selectAll', 'Select all'),
            clear: read('clear', 'Clear filter'),
            ok: read('ok', 'OK'),
            blanks: read('blanks', '(Blanks)'),
            clearAll: read('clearAll', 'Clear all filters'),
            shown: read('shown', 'Rows shown'),
            none: read('none', 'No rows match the filters.')
        };
    })();

    const CHECK = '✔';
    const CROSS = '✘';

    // table -> { filters: Map<column, Set<value>>, buttons, status, count, none }
    const state = new WeakMap();

    const el = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    };

    const hasMergedCells = (row) =>
        [...row.cells].some((cell) => cell.rowSpan > 1 || cell.colSpan > 1);

    // A row that is not one of the table's data rows: an empty-state message,
    // or a row whose cell count does not match the header.
    const isPlaceholder = (row, columns) =>
        row.cells.length !== columns || row.querySelector('.sap-empty') !== null;

    const dataRows = (table) => {
        const columns = table.tHead.rows[table.tHead.rows.length - 1].cells.length;
        return [...table.tBodies]
            .flatMap((body) => [...body.rows])
            .filter((row) => !isPlaceholder(row, columns));
    };

    const canFilter = (table) => {
        if (table.hasAttribute('data-no-filter') || !table.tHead || !table.tHead.rows.length) {
            return false;
        }
        const heads = [...table.tHead.rows[table.tHead.rows.length - 1].cells];
        if (heads.some((th) => th.colSpan > 1 || th.rowSpan > 1)) return false;
        const columns = heads.length;
        return [...table.tBodies].every((body) =>
            [...body.rows].every((row) => isPlaceholder(row, columns) || !hasMergedCells(row))
        );
    };

    // What the reader sees in a cell: the text, or the value of its field.
    const valueOf = (cell) => {
        const field = cell.querySelector('input:not([type="hidden"]), select, textarea');
        if (!field) return cell.textContent.replace(/\s+/g, ' ').trim();
        if (field.type === 'checkbox') return field.checked ? CHECK : CROSS;
        if (field.tagName === 'SELECT') {
            const option = field.selectedOptions[0];
            return option ? option.textContent.trim() : '';
        }
        return String(field.value).trim();
    };

    const sortValues = (a, b) =>
        a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' });

    const distinctValues = (table, column) => {
        const counts = new Map();
        dataRows(table).forEach((row) => {
            const value = valueOf(row.cells[column]);
            counts.set(value, (counts.get(value) || 0) + 1);
        });
        return new Map([...counts.entries()].sort((a, b) => sortValues(a[0], b[0])));
    };

    const headerName = (th, column) => th.textContent.replace(/[↕]/g, '').trim() || `#${column + 1}`;

    /* ----------------------------------------------------------------
       Filtering
       ---------------------------------------------------------------- */

    const refresh = (table) => {
        const entry = state.get(table);
        if (!entry) return;
        const rows = dataRows(table);
        let shown = 0;
        rows.forEach((row) => {
            const visible = [...entry.filters].every(([column, allowed]) =>
                allowed.has(valueOf(row.cells[column]))
            );
            row.classList.toggle('sap-tfilter-hidden', !visible);
            if (visible) shown += 1;
        });

        entry.buttons.forEach((button, column) =>
            button.classList.toggle('sap-tfilter-btn--active', entry.filters.has(column))
        );

        const active = entry.filters.size > 0;
        entry.status.hidden = !active;
        if (active) {
            entry.count.textContent = `${labels.shown}: ${shown} / ${rows.length}`;
            entry.none.hidden = shown > 0;
        }
    };

    const buildStatus = (table, entry) => {
        const box = el('div', 'sap-tfilter-status');
        box.hidden = true;
        const count = el('span');
        const none = el('span', 'sap-tfilter-status__none', labels.none);
        none.hidden = true;
        const clear = el('button', 'sap-btn sap-btn--ghost sap-btn--sm', labels.clearAll);
        clear.type = 'button';
        clear.addEventListener('click', () => {
            entry.filters.clear();
            refresh(table);
        });
        box.append(count, none, clear);
        table.parentNode.insertBefore(box, table);
        entry.status = box;
        entry.count = count;
        entry.none = none;
    };

    const buildButton = (table, column, th) => {
        const button = el('button', 'sap-tfilter-btn', '▾');
        button.type = 'button';
        button.setAttribute('aria-haspopup', 'dialog');
        button.setAttribute('aria-expanded', 'false');
        button.setAttribute('aria-label', `${labels.column}: ${headerName(th, column)}`);
        button.title = labels.column;
        button.addEventListener('click', (event) => {
            // The header cell may carry a sort handler; the filter must not sort.
            event.stopPropagation();
            openPopover(table, column, button);
        });
        th.appendChild(button);
        return button;
    };

    const setup = (table) => {
        if (!canFilter(table)) return;
        const headRow = table.tHead.rows[table.tHead.rows.length - 1];
        const entry = { filters: new Map(), buttons: new Map(), status: null, count: null, none: null };
        state.set(table, entry);
        buildStatus(table, entry);
        [...headRow.cells].forEach((th, column) => {
            entry.buttons.set(column, buildButton(table, column, th));
        });
        // Rows the page renders later (or replaces) get the same filter.
        [...table.tBodies].forEach((body) =>
            new MutationObserver(() => refresh(table)).observe(body, { childList: true })
        );
        refresh(table);
    };

    /* ----------------------------------------------------------------
       The popover
       ---------------------------------------------------------------- */

    let popover = null;
    let open = null; // { table, column, button, items }

    const buildPopover = () => {
        popover = el('div', 'sap-tfilter-pop');
        popover.hidden = true;
        popover.setAttribute('role', 'dialog');

        const search = el('input', 'sap-input sap-tfilter-pop__search');
        search.type = 'search';
        search.placeholder = labels.search;
        search.setAttribute('aria-label', labels.search);
        search.addEventListener('input', () => {
            const query = search.value.trim().toLowerCase();
            open.items.forEach((item) => {
                item.row.hidden = !item.text.toLowerCase().includes(query);
            });
        });

        const tools = el('div', 'sap-tfilter-pop__tools');
        const all = el('button', 'sap-btn sap-btn--ghost sap-btn--sm', labels.selectAll);
        all.type = 'button';
        all.addEventListener('click', () => {
            open.items.forEach((item) => {
                if (!item.row.hidden) item.box.checked = true;
            });
        });
        const clear = el('button', 'sap-btn sap-btn--ghost sap-btn--sm', labels.clear);
        clear.type = 'button';
        clear.addEventListener('click', () => {
            const entry = state.get(open.table);
            entry.filters.delete(open.column);
            refresh(open.table);
            closePopover();
        });
        tools.append(all, clear);

        const list = el('div', 'sap-tfilter-pop__list');
        const foot = el('div', 'sap-tfilter-pop__foot');
        const ok = el('button', 'sap-btn sap-btn--emphasized sap-btn--sm', labels.ok);
        ok.type = 'button';
        ok.addEventListener('click', () => commit());
        foot.append(ok);

        popover.append(search, tools, list, foot);
        popover.list = list;
        popover.search = search;
        document.body.appendChild(popover);
    };

    const commit = () => {
        const { table, column, items } = open;
        const entry = state.get(table);
        const chosen = items.filter((item) => item.box.checked).map((item) => item.value);
        if (chosen.length === items.length) {
            entry.filters.delete(column);
        } else {
            entry.filters.set(column, new Set(chosen));
        }
        refresh(table);
        closePopover();
    };

    // Below the button when there is room, otherwise above it: the popover is
    // fixed to the viewport, so a table near the bottom would push it off screen.
    const place = (button) => {
        const rect = button.getBoundingClientRect();
        const width = popover.offsetWidth || 256;
        const height = popover.offsetHeight || 320;
        const below = rect.bottom + 4;
        const above = rect.top - height - 4;
        const preferred = below + height <= window.innerHeight - 8 || above < 8 ? below : above;
        // Never off screen, even when the button itself is scrolled out of view.
        const top = Math.min(Math.max(8, preferred), window.innerHeight - height - 8);
        const left = Math.min(Math.max(8, rect.left), window.innerWidth - width - 8);
        popover.style.top = `${Math.max(8, top)}px`;
        popover.style.left = `${left}px`;
    };

    function openPopover(table, column, button) {
        if (open && open.button === button) {
            closePopover();
            return;
        }
        closePopover();
        if (!popover) buildPopover();

        const entry = state.get(table);
        const values = distinctValues(table, column);
        const selected = entry.filters.get(column);

        popover.list.textContent = '';
        popover.search.value = '';
        const items = [...values.entries()].map(([value, count]) => {
            const row = el('label', 'sap-tfilter-pop__item');
            const box = el('input');
            box.type = 'checkbox';
            box.checked = selected ? selected.has(value) : true;
            const text = value === '' ? labels.blanks : value;
            row.append(box, el('span', '', text), el('span', 'sap-tfilter-pop__count', String(count)));
            popover.list.appendChild(row);
            return { value, text, box, row };
        });

        open = { table, column, button, items };
        button.setAttribute('aria-expanded', 'true');
        popover.hidden = false;
        button.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        place(button);
        popover.search.focus();
    }

    function closePopover() {
        if (!open) return;
        open.button.setAttribute('aria-expanded', 'false');
        popover.hidden = true;
        open = null;
    }

    document.addEventListener('click', (event) => {
        if (!open) return;
        if (popover.contains(event.target)) return;
        closePopover();
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && open) {
            const button = open.button;
            closePopover();
            button.focus();
        }
    });
    // The popover stays attached to its button when the page moves; scrolling
    // its own list does not move it.
    const follow = (event) => {
        if (!open || popover.contains(event.target)) return;
        if (!open.button.isConnected) {
            closePopover();
            return;
        }
        place(open.button);
    };
    window.addEventListener('resize', follow);
    window.addEventListener('scroll', follow, true);

    const init = () => document.querySelectorAll('table.sap-table').forEach(setup);
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
