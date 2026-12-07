// Paste and Enter in the Gene selection search box (Analysis page).
//
// Genes are added only on an explicit action, never while typing:
// - Paste: the pasted text (one name or a list) is sent to the server at
//   once. Browsers delete line breaks from text pasted into a one-line
//   <input>, so a list copied one gene per line (e.g. an Excel column)
//   would arrive as "Pkd1Pkd2"; line breaks become spaces here first.
// - Enter: the text in the box is sent, so an exact gene name (or a typed
//   list) is added without reaching for the mouse. Dash 4's own Enter
//   handler is blocked: it toggled the first option shown, which could
//   deselect a gene or pick a partial match.
// The text goes to the "gene-text-submit" store; the server callback
// update_gene_search matches exact names in the selected dataset.
(function () {
    "use strict";

    // The search box opens in a popover outside #gene-select, so check
    // that the gene dropdown is the open one via its aria-expanded.
    function isGeneSearch(target) {
        if (!target || !target.classList ||
            !target.classList.contains("dash-dropdown-search")) {
            return false;
        }
        var trigger = document.getElementById("gene-select");
        return !!trigger && trigger.getAttribute("aria-expanded") === "true";
    }

    function submit(text, source) {
        var clientside = window.dash_clientside;
        if (!clientside || !clientside.set_props || !text.trim()) {
            return false;
        }
        clientside.set_props("gene-text-submit", {
            // n makes every submission a change, even of the same text.
            data: {text: text, source: source, n: Date.now()}
        });
        return true;
    }

    document.addEventListener(
        "paste",
        function (event) {
            var input = event.target;
            if (!isGeneSearch(input)) {
                return;
            }
            var pasted = (event.clipboardData || window.clipboardData)
                .getData("text").replace(/[\r\n]+/g, " ");
            // Include what was typed around the cursor, as a normal paste
            // would, so "Pkd1, " + paste "Pkd2" sends "Pkd1, Pkd2".
            var start = input.selectionStart || 0;
            var end = input.selectionEnd || 0;
            var text = input.value.slice(0, start) + pasted +
                input.value.slice(end);
            if (submit(text, "paste")) {
                event.preventDefault();
            }
        },
        true
    );

    // Dash's handler is on keyup; stopping the event in the capture phase
    // at document keeps it from reaching React's listener.
    document.addEventListener(
        "keyup",
        function (event) {
            if (event.key !== "Enter" || !isGeneSearch(event.target)) {
                return;
            }
            event.stopPropagation();
            event.preventDefault();
            submit(event.target.value, "enter");
        },
        true
    );
})();
