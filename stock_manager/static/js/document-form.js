/* The Additions / Issues document form.
 *
 * One module for both pages: the site field, adding and removing lines, and
 * the catalogue answer that fills a line when its code is typed. The code may
 * be an Oracle code, our internal code or a scanned label; the server resolves
 * all three to the item whose names, unit and stock are shown.
 */
(function () {
    "use strict";

    var form = document.getElementById("documentForm");
    if (!form) {
        return;
    }

    var lines = document.getElementById("documentLines");
    var addButton = document.getElementById("addLine");
    var docType = document.getElementById("docType");
    var siteField = document.getElementById("siteField");
    var siteSelect = document.getElementById("siteSelect");
    var siteTypes = (form.dataset.siteTypes || "").split(",");
    var text = {
        custody: form.dataset.msgCustody || "",
        closed: form.dataset.msgClosed || "",
        unknown: form.dataset.msgUnknown || "",
        stock: form.dataset.msgStock || ""
    };

    function syncSite() {
        var needsSite = siteTypes.indexOf(docType.value) !== -1;
        siteField.classList.toggle("d-none", !needsSite);
        siteSelect.required = needsSite;
    }

    function hint(line, message) {
        var node = line.querySelector(".sap-line__hint");
        if (node) {
            node.textContent = message;
        }
    }

    function fill(line, item) {
        var code = line.querySelector('input[name="sku"]');
        if (item.code && item.code !== code.value.trim()) {
            code.value = item.code;
        }
        line.querySelector('input[name="description"]').value = item.description || "";
        line.querySelector('input[name="arabic_name"]').value = item.arabic_name || "";
        line.querySelector('input[name="unit"]').value = item.unit || "";

        if (item.is_custody) {
            hint(line, text.custody);
        } else if (!item.is_active) {
            hint(line, text.closed);
        } else {
            hint(line, text.stock + " " + item.quantity + " " + (item.unit || ""));
        }
    }

    function lookup(line) {
        var code = line.querySelector('input[name="sku"]');
        var typed = code.value.trim();
        if (!typed || line.dataset.lookedUp === typed) {
            return;
        }

        fetch("/api/items/lookup/?code=" + encodeURIComponent(typed), {
            headers: { Accept: "application/json" },
            credentials: "same-origin"
        })
            .then(function (response) {
                if (response.status === 404) {
                    line.dataset.lookedUp = typed;
                    hint(line, text.unknown);
                    return null;
                }
                return response.ok ? response.json() : null;
            })
            .then(function (item) {
                if (!item || code.value.trim() !== typed) {
                    return;
                }
                fill(line, item);
                line.dataset.lookedUp = code.value.trim();
            })
            .catch(function () {
                /* Offline: the form still submits what was typed. */
            });
    }

    if (addButton) {
        addButton.addEventListener("click", function () {
            var row = lines.querySelector(".sap-line").cloneNode(true);
            row.querySelectorAll("input").forEach(function (input) {
                input.value = "";
            });
            row.removeAttribute("data-looked-up");
            hint(row, "");
            lines.appendChild(row);
            row.querySelector('input[name="sku"]').focus();
        });
    }

    lines.addEventListener("click", function (event) {
        var button = event.target.closest(".remove-line");
        if (!button || lines.children.length === 1) {
            return;
        }
        button.closest(".sap-line").remove();
    });

    lines.addEventListener("change", function (event) {
        if (event.target.matches('input[name="sku"]')) {
            lookup(event.target.closest(".sap-line"));
        }
    });

    lines.addEventListener("keydown", function (event) {
        if (event.key !== "Enter" || !event.target.matches('input[name="sku"]')) {
            return;
        }
        event.preventDefault();
        lookup(event.target.closest(".sap-line"));
    });

    if (docType && siteField && siteSelect) {
        docType.addEventListener("change", syncSite);
        syncSite();
    }
})();
