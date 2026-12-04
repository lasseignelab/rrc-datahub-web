// Keep line breaks as separators when a gene list is pasted into the
// Gene selection search box (Charts page).
//
// The Dash 4 dropdown's search box is a one-line <input>, and browsers
// delete line breaks from text pasted into one, so a list copied one gene
// per line (e.g. a column from Excel or R output) arrived as "Pkd1Pkd2".
// This listener replaces line breaks with spaces before the text is
// inserted; the server callback (update_gene_search) then splits the list.
(function () {
    "use strict";

    document.addEventListener(
        "paste",
        function (event) {
            var target = event.target;
            if (!target || !target.classList ||
                !target.classList.contains("dash-dropdown-search")) {
                return;
            }
            // The search box opens in a popover outside #gene-select, so
            // check which dropdown is open via its trigger's aria-expanded.
            var trigger = document.getElementById("gene-select");
            if (!trigger || trigger.getAttribute("aria-expanded") !== "true") {
                return;
            }
            var text = (event.clipboardData || window.clipboardData)
                .getData("text");
            if (!/[\r\n]/.test(text)) {
                return;
            }
            event.preventDefault();
            var flat = text.replace(/[\r\n]+/g, " ").trim();
            // insertText fires a real input event, so React (and Dash's
            // search_value) see the change; setting .value would not.
            document.execCommand("insertText", false, flat);
        },
        true
    );
})();
