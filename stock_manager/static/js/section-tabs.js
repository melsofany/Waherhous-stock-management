/**
 * Section tabs: one page, several jobs, one panel visible at a time.
 *
 * A page marks the group with `data-section-tabs`, every button with
 * `data-tab="<name>"` and every panel with `data-tab-panel="<name>"`. The
 * first active button wins; a matching URL hash opens that panel directly so
 * a link can point at the import card without a second page.
 */
(function () {
    "use strict";

    function activate(group, name) {
        const tabs = Array.from(group.querySelectorAll("[data-tab]"));
        const panels = Array.from(group.querySelectorAll("[data-tab-panel]"));

        tabs.forEach(function (tab) {
            const active = tab.dataset.tab === name;
            tab.classList.toggle("is-active", active);
            tab.setAttribute("aria-selected", active ? "true" : "false");
            tab.tabIndex = active ? 0 : -1;
        });

        panels.forEach(function (panel) {
            const active = panel.dataset.tabPanel === name;
            panel.classList.toggle("is-hidden", !active);
            panel.hidden = !active;
        });
    }

    document.querySelectorAll("[data-section-tabs]").forEach(function (group) {
        const tabs = Array.from(group.querySelectorAll("[data-tab]"));
        if (!tabs.length) {
            return;
        }

        const hash = window.location.hash.replace("#", "");
        const requested = tabs.find(function (tab) {
            return tab.dataset.tab === hash;
        });
        const initial =
            requested ||
            tabs.find(function (tab) {
                return tab.classList.contains("is-active");
            }) ||
            tabs[0];

        activate(group, initial.dataset.tab);

        tabs.forEach(function (tab, index) {
            tab.addEventListener("click", function () {
                activate(group, tab.dataset.tab);
            });

            tab.addEventListener("keydown", function (event) {
                if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
                    return;
                }
                event.preventDefault();
                const step = event.key === "ArrowRight" ? 1 : -1;
                const next = tabs[(index + step + tabs.length) % tabs.length];
                activate(group, next.dataset.tab);
                next.focus();
            });
        });
    });
})();
