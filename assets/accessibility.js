// Patch ARIA issues on Dash components whose rendered HTML violates WCAG but
// whose component APIs do not expose the required props.
// A MutationObserver is used so patches apply on initial load and after
// multi-page navigation (Dash updates the DOM dynamically).
(function () {
    "use strict";

    // Map element id -> id of the sibling label element that names it.
    // Fixes WCAG 4.1.2: role=listbox and role=radiogroup require accessible names.
    var LABEL_MAP = {
        "age-unit": "age-unit-label",
        "gene-select": "gene-select-label",
        "group-select": "group-select-label",
        "plot-age-select": "plot-age-label",
        "plot-sample-type-select": "plot-sample-type-label",
        "plot-sex-select": "plot-sex-label",
        "sample-type-select": "sample-type-label",
        "scientific-name-select": "scientific-name-label",
        "sex-select": "sex-select-label",
        "stat-test": "stat-test-label",
        "underlying-variant-select": "underlying-variant-label",
    };

    // Dash 4 renders dcc.Dropdown as a plain <button> named by its value
    // spans, so it is announced as e.g. "Yes, button". Expose it as a select
    // (role="combobox") instead: the visible label is the name and the
    // selection is the value. A name that lists the selection cannot match
    // the visible text (axe label-content-name-mismatch), because long
    // selections are cut off with an ellipsis (WCAG 1.3.1 / 2.5.3 / 4.1.2).
    function applyLabels() {
        Object.keys(LABEL_MAP).forEach(function (id) {
            var el = document.getElementById(id);
            if (!el) { return; }
            if (el.matches("button.dash-dropdown") &&
                el.getAttribute("role") !== "combobox") {
                el.setAttribute("role", "combobox");
            }
            if (el.getAttribute("aria-labelledby") !== LABEL_MAP[id]) {
                el.setAttribute("aria-labelledby", LABEL_MAP[id]);
            }
        });
    }

    // Fixes nested-interactive on dcc.Checklist and dcc.RadioItems.
    //
    // Both components render their container as role="listbox" with each option
    // as <label role="option" aria-selected="..."> wrapping a focusable input.
    // role="listbox" is an interactive ARIA role; the axe nested-interactive
    // rule rejects focusable descendants inside interactive roles regardless of
    // aria-hidden or tabindex=-1 (the rule tests DOM structure, not ARIA tree).
    //
    // Fix: replace role="listbox" with role="group" (correct ARIA grouping role
    // for a set of related inputs) and remove role="option"/aria-selected from
    // labels, restoring the native <label>+<input> pattern which is fully
    // accessible and contains no nested-interactive violation.
    var OPTION_CONTAINERS = [
        "group-select",
        "include-unknown-age",
        "include-unknown-sex",
        "include-unknown-variant",
        "include-wildtype-only",
        "plot-age-select",
        "plot-sample-type-select",
        "plot-sex-select",
        "require-wildtype",
        "stat-test",
    ];

    // Single-option checklists (acting as checkboxes) whose container needs an
    // accessible name. We derive the name from the option label text so no extra
    // DOM elements are required in the layout.
    var SINGLE_OPTION_CONTAINERS = [
        "include-unknown-age",
        "include-unknown-sex",
        "include-unknown-variant",
        "include-wildtype-only",
        "require-wildtype",
    ];

    function fixOptionContainerARIA() {
        OPTION_CONTAINERS.forEach(function (id) {
            var container = document.getElementById(id);
            if (!container) { return; }

            if (container.getAttribute("role") === "listbox") {
                container.setAttribute("role", "group");
            }

            container.querySelectorAll("[role=\"option\"]").forEach(function (opt) {
                opt.removeAttribute("role");
                opt.removeAttribute("aria-selected");
            });
        });
    }

    function fixSingleOptionContainerLabels() {
        SINGLE_OPTION_CONTAINERS.forEach(function (id) {
            var container = document.getElementById(id);
            if (!container) { return; }
            if (container.getAttribute("aria-label") || container.getAttribute("aria-labelledby")) {
                return;
            }
            var label = container.querySelector("label");
            if (label) {
                container.setAttribute("aria-label", label.textContent.trim());
            }
        });
    }

    // dcc.Dropdown renders its "Clear selection" button as <a class="dash-dropdown-clear">
    // containing only an SVG icon — no text content. HTML_CodeSniffer flags this as a
    // link with no accessible content, even though aria-label is present. Adding a
    // visually-hidden span with the label text satisfies the rule without changing visuals.
    function fixDropdownClearButtons() {
        document.querySelectorAll("a.dash-dropdown-clear").forEach(function (a) {
            if (!a.querySelector(".visually-hidden")) {
                var span = document.createElement("span");
                span.className = "visually-hidden";
                span.textContent = "Clear selection";
                a.appendChild(span);
            }
            // It sits inside the dropdown, so its text would be read as part of
            // the selection. It is mouse-only (not focusable); the opened
            // list's "Deselect All" is the keyboard and screen reader route.
            if (a.getAttribute("aria-hidden") !== "true") {
                a.setAttribute("aria-hidden", "true");
            }
        });
    }

    // Map control id -> id of its help text. Set on the wrapper and on its
    // focusable descendants, since screen readers read the description of
    // the element that has focus (WCAG 1.3.1 / 3.3.2).
    var DESCRIBED_BY_MAP = {
        "heatmap-tracks": "heatmap-tracks-help",
        "stat-test": "stat-test-help",
    };

    function applyDescriptions() {
        Object.keys(DESCRIBED_BY_MAP).forEach(function (id) {
            var el = document.getElementById(id);
            if (!el) { return; }
            var targets = [el].concat(Array.prototype.slice.call(
                el.querySelectorAll("input, button, [role=\"combobox\"], [tabindex]")
            ));
            targets.forEach(function (target) {
                if (!target.getAttribute("aria-describedby")) {
                    target.setAttribute("aria-describedby", DESCRIBED_BY_MAP[id]);
                }
            });
        });
    }

    // dcc.Graph accepts no aria-* props. Expose the plot as a single
    // labelled image; the full text description (incl. stats) is the
    // figcaption (#plot-caption) that follows it (WCAG 1.1.1). The same
    // graph shows a violin plot (one gene) or a heatmap (several genes), so
    // the label follows whichever is drawn.
    function labelViolinPlot() {
        var el = document.getElementById("expression-plot");
        if (!el) { return; }
        var plotEl = el.querySelector(".js-plotly-plot") || el;
        var data = plotEl.data || [];
        var heatmap = data.some(function (t) { return t.type === "heatmap"; });
        // A figure with no traces is a message shown in place of the plot
        // (see _message_figure in pages/analysis.py); the caption repeats it.
        var message = data.length === 0 &&
            ((plotEl.layout || {}).annotations || []).length > 0;
        var label = heatmap
            ? "Heatmap of TPM expression for several genes by sample, with" +
              " group, sex, and age tracks. Description follows."
            : message
                ? "No plot shown. The reason follows."
                : "Violin plot of TPM expression by group. Description follows.";
        if (el.getAttribute("role") !== "img") { el.setAttribute("role", "img"); }
        if (el.getAttribute("aria-label") !== label) {
            el.setAttribute("aria-label", label);
        }
    }

    function applyAll() {
        applyLabels();
        applyDescriptions();
        labelViolinPlot();
        fixOptionContainerARIA();
        fixSingleOptionContainerLabels();
        fixDropdownClearButtons();
    }

    // aria-labelledby is also watched: React rewrites it when a dropdown's
    // value changes, which would undo the label. applyLabels() only writes
    // when the attribute differs, so this cannot loop.
    var observer = new MutationObserver(applyAll);
    observer.observe(document.documentElement, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["aria-labelledby"],
    });

    applyAll();

    // Dataset row selection: apply highlight and aria-pressed immediately on
    // click for instant visual feedback while the Dash callback propagates.
    document.addEventListener("click", function (evt) {
        var btn = evt.target && evt.target.closest
            ? evt.target.closest("[data-bp]")
            : null;
        if (!btn) { return; }
        // Show loading overlay immediately when a dataset is selected.
        var overlay = document.getElementById("plot-loading-overlay");
        if (overlay) {
            overlay.style.display = "flex";
        }
        var tableOverlay = document.getElementById("table-loading-overlay");
        if (tableOverlay) {
            tableOverlay.style.display = "flex";
        }
        var table = document.getElementById("dataset-table");
        if (!table) { return; }
        table.querySelectorAll("[data-bp]").forEach(function (b) {
            b.setAttribute("aria-pressed", "false");
            var row = b.closest("tr");
            if (row) { row.classList.remove("dataset-row-selected"); }
        });
        btn.setAttribute("aria-pressed", "true");
        var selectedRow = btn.closest("tr");
        if (selectedRow) { selectedRow.classList.add("dataset-row-selected"); }
        // Notify Dash so downstream callbacks (plot, table, groups) update.
        if (window.dash_clientside && window.dash_clientside.set_props) {
            window.dash_clientside.set_props(
                "dataset-selected", { data: btn.getAttribute("data-bp") }
            );
        }
    });

    // Download handlers wired via event delegation rather than Dash clientside
    // callbacks. The buttons being Dash callback Inputs causes Dash 4 to apply a
    // loading-state lifecycle (unmount/remount) on every click, making them
    // visually flicker. Using plain DOM listeners bypasses that mechanism entirely.
    document.addEventListener("click", function (evt) {
        if (!evt.target || evt.target.id !== "download-png-btn") { return; }
        if (typeof window.Plotly === "undefined") { return; }
        var wrapper = document.getElementById("expression-plot");
        if (!wrapper) { return; }
        var plotEl = wrapper.querySelector(".js-plotly-plot") || wrapper;
        if (!plotEl._fullData || plotEl._fullData.length === 0) { return; }
        var metaEl = document.getElementById("download-meta");
        var metaPrefix = metaEl ? metaEl.textContent.trim().replace(/[^a-zA-Z0-9_-]/g, "_") : "";
        var filename = metaPrefix ? metaPrefix + "_tpm_expression" : "tpm_expression_plot";
        // scale: 3 renders at 3x pixel density (3000x1800 px) so the PNG stays
        // sharp in documents and slides; the smaller canvas keeps text legible.
        // Always export the desktop layout, even when the on-screen plot is
        // using the narrow (400% zoom) layout from plot_reflow.js.
        // The heatmap's height grows with its gene count; export at that
        // height so rows are not squashed, with its legend row centred for
        // the export width. The violin plot exports at 1600x900 (scale 2)
        // with its wide data so long x-axis labels are not cut off.
        var heatmap = (plotEl.data || []).some(function (t) {
            return t.type === "heatmap";
        });
        var figure = plotEl;
        var width = 1000;
        var height = 600;
        var scale = 3;
        if (heatmap && typeof window.heatmapExportFigure === "function") {
            figure = window.heatmapExportFigure(plotEl, width);
            var exportLayout = figure.layout || plotEl.layout || {};
            height = exportLayout.height || height;
        } else if (typeof window.violinWideLayout === "function") {
            figure = {
                data: window.violinWideData
                    ? window.violinWideData(plotEl)
                    : plotEl.data,
                layout: window.violinWideLayout(plotEl)
            };
            width = 1600;
            height = 900;
            scale = 2;
        }
        if (typeof window.datahubTrackExport === "function") {
            window.datahubTrackExport("png");
        }
        window.Plotly.toImage(figure, {
            format: "png",
            width: width,
            height: height,
            scale: scale
        })
            .then(function (dataUrl) {
                var a = document.createElement("a");
                a.download = filename + ".png";
                a.href = dataUrl;
                a.click();
            });
    });

    document.addEventListener("click", function (evt) {
        if (!evt.target || evt.target.id !== "download-csv-btn") { return; }
        var table = document.getElementById("tpm-data-table");
        if (!table) { return; }
        var headerCells = table.querySelectorAll("thead th");
        if (!headerCells.length) { return; }
        var rows = [];
        // Title and stats lines ("# ..."), then a blank line, above the
        // table. Written comma-free by update_table so each stays one cell.
        var csvHeaderEl = document.getElementById("csv-header");
        var csvHeader = csvHeaderEl ? csvHeaderEl.textContent.trim() : "";
        if (csvHeader) {
            csvHeader.split("\n").forEach(function (line) {
                if (line.trim()) { rows.push(line.trim()); }
            });
            rows.push("");
        }
        var headers = [];
        headerCells.forEach(function (th) {
            headers.push('"' + th.textContent.trim().replace(/"/g, '""') + '"');
        });
        rows.push(headers.join(","));
        table.querySelectorAll("tbody tr").forEach(function (tr) {
            var cells = [];
            tr.querySelectorAll("td").forEach(function (td) {
                var value = td.innerText.trim();

                // Keep only the actual numeric value from the cell.
                var match = value.match(/^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/);
                if (match) {
                    value = match[0];
                }

                cells.push('"' + value.replace(/"/g, '""') + '"');
            });
            rows.push(cells.join(","));
        });
        var metaEl = document.getElementById("download-meta");
        var metaPrefix = metaEl ? metaEl.textContent.trim().replace(/[^a-zA-Z0-9_-]/g, "_") : "";
        var filename = metaPrefix ? metaPrefix + "_tpm_expression" : "tpm_expression_data";
        var blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8;" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.download = filename + ".csv";
        a.href = url;
        a.click();
        URL.revokeObjectURL(url);
        if (typeof window.datahubTrackExport === "function") {
            window.datahubTrackExport("csv");
        }
    });
}());
