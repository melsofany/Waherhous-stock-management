/*
 * The items page: update/delete/transfer, the Excel export and the
 * maintenance-mode switch. Loaded only by /stock/.
 */
(() => {
    'use strict';

    const W = window.Warehouse;

    // --- One item, one dialog ---------------------------------------------
    // The table is read-only. Opening an item copies its values into the
    // dialog, and Save writes the fields that changed — for that item only.
    const EDITABLE = ['sku', 'description', 'arabic_name', 'retail_price', 'quantity', 'unit'];
    let editingSku = null;

    const editorField = name => document.getElementById('itemEdit' + name);

    const closeEditor = () => {
        document.getElementById('itemEditBackdrop').classList.add('d-none');
        editingSku = null;
    };

    const openEditor = sku => {
        const row = W.tablesOnPage().length
            ? $(`#itemTable1 tr`).filter((i, tr) => $(tr).data('item') && $(tr).data('item').sku === sku).first()
            : $();
        const item = row.data('item');
        if (!item) return;
        editingSku = item.sku;
        document.getElementById('itemEditMeta').textContent =
            [item.internal_code, item.sku].filter(Boolean).join(' · ');
        editorField('Sku').value = item.sku;
        editorField('Description').value = item.description || '';
        editorField('Arabic').value = item.arabic_name || '';
        editorField('Price').value = parseFloat(item.retail_price).toFixed(2);
        editorField('Quantity').value = item.quantity;
        editorField('Unit').value = item.unit || '';
        document.getElementById('itemEditBackdrop').classList.remove('d-none');
        editorField('Description').focus();
    };

    const saveEditor = event => {
        if (event) event.preventDefault();
        if (!editingSku) return;
        const values = {
            sku: editorField('Sku').value.trim(),
            description: editorField('Description').value.trim(),
            arabic_name: editorField('Arabic').value.trim(),
            retail_price: editorField('Price').value.trim(),
            quantity: editorField('Quantity').value.trim(),
            unit: editorField('Unit').value.trim()
        };
        if (!values.sku) {
            W.notify(W.tr('The item code is required.'), 'warning');
            return;
        }
        if (!/^\d+(\.\d{1,2})?$/.test(values.retail_price)) {
            W.notify(W.tr('Retail price must be a valid number with up to 2 decimal places.'), 'warning');
            return;
        }
        if (!/^\d+$/.test(values.quantity)) {
            W.notify(W.tr('Quantity must be a valid integer.'), 'warning');
            return;
        }
        const data = {};
        EDITABLE.forEach(field => { data[field] = values[field]; });
        $.ajax({
            url: `/api/items/${encodeURIComponent(editingSku)}/`,
            type: 'PUT',
            contentType: 'application/json',
            data: JSON.stringify(data),
            success: () => {
                closeEditor();
                W.fetchItems(1);
                W.notify(W.tr('Item saved.'), 'success');
            },
            error: xhr => {
                W.notify(W.errorDetail(xhr, W.tr('Could not update the item.')), 'error');
            }
        });
    };

    // Delete an item using AJAX DELETE.
    const deleteItem = async (sku, tableNum) => {
        const confirmed = await W.confirmDialog({
            title: W.tr('Delete item?'),
            message: `Remove "${sku}" from the active warehouse catalogue?\n\nExisting transfer records are unaffected.`,
            confirmLabel: W.tr('Delete'),
            cancelLabel: 'Cancel',
            destructive: true
        });
        if (!confirmed) return;

        const apiUrl = tableNum === 1 ?
            `/api/items/${encodeURIComponent(sku)}/` :
            `/api/shop_items/${encodeURIComponent(sku)}/`;
        $.ajax({
            url: apiUrl,
            type: 'DELETE',
            success: () => {
                W.fetchItems(tableNum);
                W.notify(W.tr('Item deleted.'), 'success');
            },
            error: xhr => {
                W.notify(W.errorDetail(xhr, W.tr('Could not delete the item.')), 'error');
            }
        });
    };

    // Transfer an item using AJAX POST.
    const transferItem = (sku, xfer_qnt) => {
        $.ajax({
            url: '/api/transfer/',
            type: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ sku, transfer_quantity: xfer_qnt }),
            success: () => {
                W.fetchItems(3);
            },
            error: xhr => {
                W.notify(W.errorDetail(xhr, W.tr('Could not add the transfer.')), 'error');
                W.fetchItems(1);
            }
        });
    };
    // Download stock data.
    const downloadStockData = () => {
        const url = '/api/export_data/';
        window.location.href = url;
    };

    // Download the printable balances sheet (logo, project, one row per code).
    const downloadBalances = () => {
        window.location.href = '/api/export_balances/';
    };

    // Mark edited fields so unsaved changes are visible.
    const attachQntChangeColorUpdateListener = () => {
        W.tablesOnPage().forEach(tableNum => {
            $(`#itemTable${tableNum}`).on('input', 'input[type="number"]', function () {
                $(this).addClass('is-dirty');
            });
        });
    };

    // Toggle update mode.
    const updateModeChangeHandler = () => {
        let current_lock_status = $('#updateModeToggle').prop('checked');
        W.setEditLockStatus(current_lock_status);
    };

    W.openItemEditor = openEditor;
    W.deleteItem = deleteItem;
    W.transferItem = transferItem;
    W.updateModeChangeHandler = updateModeChangeHandler;

    window.openItemEditor = openEditor;
    window.deleteItem = deleteItem;
    window.transferItem = transferItem;
    window.updateModeChangeHandler = updateModeChangeHandler;

    // The only live field left on a row is the site's transfer quantity: it
    // creates a request, it does not edit the catalogue.
    $(document).on("blur", ".xferQntField", function () {
        const sku = $(this).data("sku");
        const newValue = $(this).val();
        if (Number.isInteger(parseInt(newValue), 10)) {
            newValue > 0 ? transferItem(sku, newValue) : console.log(W.tr('Enter more than 0!'));
        }
    });

    $(document).on("click", ".edit-item-btn", function () {
        openEditor($(this).attr('data-sku'));
    });
    $(document).on("click", "#itemEditCancel", closeEditor);
    $(document).on("submit", "#itemEditForm", saveEditor);
    $(document).on("click", "#itemEditBackdrop", function (event) {
        if (event.target === this) closeEditor();
    });
    $(document).on("keydown", function (event) {
        if (event.key === 'Escape' && editingSku) closeEditor();
    });

    $(document).on("click", ".delete-item-btn", function () {
        deleteItem($(this).attr('data-sku'), 1);
    });

    $(document).ready(() => {
        $('#updateModeToggle').change(updateModeChangeHandler);
        attachQntChangeColorUpdateListener();
        $('#refreshWarehouse').click(() => W.fetchItems(1));
        $('#downloadStockData').click(() => downloadStockData());
        $('#downloadBalances').click(() => downloadBalances());
    });
})();
