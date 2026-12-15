/*
 * Analysis page heatmap: hover tooltip that stays readable when zoomed in
 * (WCAG 1.4.10 Reflow).
 *
 * Plotly draws its own hover label inside the plot's SVG and never wraps
 * it, so on a narrow plot (e.g. 400% zoom) both ends of the label were cut
 * off. This shows the same text in an HTML box instead, which wraps and is
 * kept inside the browser window, below the sticky navbar. style.css hides
 * Plotly's label for the heatmap only.
 *
 * The text comes from the figure (components/tpm_heatmap_plotly.py): the
 * cell's "text", or a significance star's "hovertext".
 */
(function () {
    "use strict";

    var EDGE_PX = 8;  // smallest gap to the window's edges and the navbar
    var GAP_PX = 10;  // gap between the tooltip and the hovered cell

    var tooltip = null;

    function getTooltip() {
        if (!tooltip) {
            tooltip = document.createElement("div");
            tooltip.id = "heatmap-tooltip";
            // Mouse-only extra: screen readers get the figure caption and
            // the data table, which hold the same values.
            tooltip.setAttribute("aria-hidden", "true");
            tooltip.hidden = true;
            document.body.appendChild(tooltip);
        }
        return tooltip;
    }

    function hide() {
        if (tooltip) { tooltip.hidden = true; }
    }

    // One line per "<br>"; "<i>" (gene names) is the only other tag used.
    // Built from text nodes so nothing from the data is parsed as HTML.
    function fill(box, text) {
        box.textContent = "";
        String(text).split(/<br\s*\/?>/i).forEach(function (line) {
            var row = document.createElement("div");
            line.split(/<i>(.*?)<\/i>/i).forEach(function (part, i) {
                if (!part) { return; }
                // split() puts the captured italic text at odd positions.
                var node = i % 2
                    ? document.createElement("i")
                    : document.createTextNode(part);
                if (i % 2) { node.textContent = part; }
                row.appendChild(node);
            });
            box.appendChild(row);
        });
    }

    // Lowest value wins if the box is larger than the space.
    function clamp(value, low, high) {
        return Math.max(low, Math.min(value, high));
    }

    // Bottom edge of the sticky navbar, or 0 when it is not on screen.
    function navbarBottom() {
        var nav = document.querySelector(".site-nav");
        return nav ? Math.max(0, nav.getBoundingClientRect().bottom) : 0;
    }

    // Beside the cell if there is room, else below or above it, else over
    // it: at 400% zoom the window can be too small to avoid the cell, and
    // the full text matters more. cell is in window coordinates.
    function place(box, cell) {
        var width = box.offsetWidth;
        var height = box.offsetHeight;
        var minTop = navbarBottom() + EDGE_PX;
        var maxLeft = document.documentElement.clientWidth - EDGE_PX - width;
        var maxTop = window.innerHeight - EDGE_PX - height;
        var left = (cell.left + cell.right - width) / 2;
        var top = (cell.top + cell.bottom - height) / 2;
        if (cell.right + GAP_PX <= maxLeft) {
            left = cell.right + GAP_PX;
        } else if (cell.left - GAP_PX - width >= EDGE_PX) {
            left = cell.left - GAP_PX - width;
        } else if (cell.bottom + GAP_PX <= maxTop) {
            top = cell.bottom + GAP_PX;
        } else if (cell.top - GAP_PX - height >= minTop) {
            top = cell.top - GAP_PX - height;
        }
        box.style.left = clamp(left, EDGE_PX, maxLeft) + "px";
        box.style.top = clamp(top, minTop, maxTop) + "px";
    }

    function show(text, cell) {
        var box = getTooltip();
        fill(box, text);
        box.hidden = false;
        // Measure from the left edge, where the box has its full width.
        box.style.left = "0px";
        place(box, cell);
    }

    function onHover(plotEl, event) {
        var point = event && event.points && event.points[0];
        if (!point || !point.data || point.data.type !== "heatmap" || !point.bbox) {
            hide();
            return;
        }
        // pointIndex is [row, column] for a heatmap.
        var row = (point.data.text || [])[point.pointIndex[0]] || [];
        var text = row[point.pointIndex[1]];
        if (!text) {
            hide();
            return;
        }
        var origin = plotEl.getBoundingClientRect();
        show(text, {
            left: origin.left + point.bbox.x0,
            right: origin.left + point.bbox.x1,
            top: origin.top + point.bbox.y0,
            bottom: origin.top + point.bbox.y1
        });
    }

    // Significance stars are annotations, which have no hover event.
    function starAt(target) {
        return target && target.closest ? target.closest(".annotation") : null;
    }

    function onStarOver(plotEl, event) {
        var star = starAt(event.target);
        if (!star) { return; }
        var notes = (plotEl.layout || {}).annotations || [];
        var note = notes[Number(star.getAttribute("data-index"))];
        if (note && note.hovertext) {
            show(note.hovertext, star.getBoundingClientRect());
        }
    }

    function attach(plotEl) {
        if (plotEl._tooltipAttached || typeof plotEl.on !== "function") { return; }
        plotEl._tooltipAttached = true;
        plotEl.on("plotly_hover", function (event) { onHover(plotEl, event); });
        plotEl.on("plotly_unhover", hide);
        // A redraw (new figure or layout change) moves or removes the cell.
        plotEl.on("plotly_afterplot", hide);
        plotEl.addEventListener("mouseover", function (event) {
            onStarOver(plotEl, event);
        });
        plotEl.addEventListener("mouseout", function (event) {
            if (starAt(event.target)) { hide(); }
        });
        plotEl.addEventListener("mouseleave", hide);
    }

    new MutationObserver(function () {
        var plotEl = document.querySelector("#expression-plot .js-plotly-plot");
        if (plotEl) {
            attach(plotEl);
        } else {
            hide();  // left the Analysis page
        }
    }).observe(document.documentElement, { childList: true, subtree: true });

    // The box is fixed to the window, so it would drift off its cell.
    window.addEventListener("scroll", hide, { capture: true, passive: true });
    window.addEventListener("resize", hide);
    // Dismissible without moving the pointer (WCAG 1.4.13).
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") { hide(); }
    });
}());
