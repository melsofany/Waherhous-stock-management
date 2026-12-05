/* The document forms: additions, issues, and the lines of an existing addition.
 *
 * One module for every page that edits lines: the site field, adding and
 * removing lines, and the catalogue answer that fills a line when its code is
 * typed. The code may be an Oracle code, our internal code or a scanned label;
 * the server resolves all three to the item whose names, unit and stock are
 * shown. The page marks its form with data-document-form, the rows container
 * with data-document-lines and the add button with data-add-line.
 */
(function () {
    "use strict";

    // A page can carry more than one of these forms (an addition's details and
    // its correction card), so every one of them is wired, not just the first.
    Array.prototype.forEach.call(
        document.querySelectorAll("form[data-document-form]"),
        wire
    );

    function wire(form) {
        var lines = form.querySelector("[data-document-lines]");
        var addButton = form.querySelector("[data-add-line]");
        // A blank row to copy, when the page has one: cloning a booked row would
        // carry its line id, its quantity and its name into the new line.
        var rowTemplate = form.querySelector("template[data-line-template]");
        if (!lines) {
            return;
        }
        var docType = form.querySelector("#docType");
        var siteField = form.querySelector("#siteField");
        var siteSelect = form.querySelector("#siteSelect");
        var siteTypes = (form.dataset.siteTypes || "").split(",");
        var text = {
            custody: form.dataset.msgCustody || "",
            closed: form.dataset.msgClosed || "",
            unknown: form.dataset.msgUnknown || "",
            stock: form.dataset.msgStock || "",
            remove: form.dataset.msgRemoveLine || "",
            restore: form.dataset.msgRestore || ""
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

        function blankRow() {
            var row = rowTemplate
                ? rowTemplate.content.firstElementChild.cloneNode(true)
                : lines.querySelector(".sap-line").cloneNode(true);
            row.querySelectorAll("input").forEach(function (input) {
                if (input.type !== "hidden") {
                    input.value = "";
                }
            });
            row.removeAttribute("data-looked-up");
            row.classList.remove("is-removed");
            hint(row, "");
            return row;
        }

        if (addButton) {
            addButton.addEventListener("click", function () {
                var row = blankRow();
                lines.appendChild(row);
                row.querySelector('input[name="sku"]').focus();
            });
        }

        lines.addEventListener("click", function (event) {
            var remove = event.target.closest(".remove-line");
            if (remove) {
                remove.closest(".sap-line").remove();
                return;
            }
            // A booked line cannot leave the page: only the correction document
            // removes it. The button zeroes its quantity and says so, and a second
            // click puts the booked number back.
            var toggle = event.target.closest(".remove-booked");
            if (!toggle) {
                return;
            }
            var row = toggle.closest(".sap-line");
            var input = row.querySelector('input[name="new_quantity"]');
            var removed = row.classList.toggle("is-removed");
            input.value = removed ? "0" : (row.getAttribute("data-booked") || "");
            toggle.textContent = removed ? text.restore : text.remove;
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
    }
})();
