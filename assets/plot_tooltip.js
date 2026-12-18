/*
 * Analysis page plot: hover tooltip that stays readable when zoomed in
 * (WCAG 1.4.10 Reflow).
 *
 * Plotly draws its own hover labels inside the plot's SVG and never wraps
 * them, so on a narrow plot (e.g. 400% zoom) their ends were cut off. This
 * shows the details in one HTML box instead, which wraps and is kept inside
 * the browser window, below the sticky navbar. style.css hides Plotly's
 * labels.
 *
 * Heatmap: the text comes from the figure (tpm_heatmap_plotly.py): the
 * cell's "text", or a significance star's "hovertext".
 * Violin plot: a sample's value when its point is hovered, otherwise the
 * group's summary statistics (Plotly draws a separate label for each).
 * Both start with the group's name.
 */
(function () {
    "use strict";

    var EDGE_PX = 8;  // smallest gap to the window's edges and the navbar
    var GAP_PX = 10;  // gap between the tooltip and what is hovered
    var DECIMALS = 4; // for violin statistics, as in the summary table

    var tooltip = null;

    function getTooltip() {
        if (!tooltip) {
            tooltip = document.createElement("div");
            tooltip.id = "plot-tooltip";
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

    // Beside the target if there is room, else below or above it, else over
    // it: at 400% zoom the window can be too small to avoid it, and the
    // full text matters more. target is in window coordinates.
    function place(box, target) {
        var width = box.offsetWidth;
        var height = box.offsetHeight;
        var minTop = navbarBottom() + EDGE_PX;
        var maxLeft = document.documentElement.clientWidth - EDGE_PX - width;
        var maxTop = window.innerHeight - EDGE_PX - height;
        var left = (target.left + target.right - width) / 2;
        var top = (target.top + target.bottom - height) / 2;
        if (target.right + GAP_PX <= maxLeft) {
            left = target.right + GAP_PX;
        } else if (target.left - GAP_PX - width >= EDGE_PX) {
            left = target.left - GAP_PX - width;
        } else if (target.bottom + GAP_PX <= maxTop) {
            top = target.bottom + GAP_PX;
        } else if (target.top - GAP_PX - height >= minTop) {
            top = target.top - GAP_PX - height;
        }
        box.style.left = clamp(left, EDGE_PX, maxLeft) + "px";
        box.style.top = clamp(top, minTop, maxTop) + "px";
    }

    function show(text, target) {
        var box = getTooltip();
        fill(box, text);
        box.hidden = false;
        // Measure from the left edge, where the box has its full width.
        box.style.left = "0px";
        place(box, target);
    }

    function heatmapText(point) {
        // pointIndex is [row, column] for a heatmap.
        var row = (point.data.text || [])[point.pointIndex[0]] || [];
        return row[point.pointIndex[1]];
    }

    // Each group is drawn as a violin trace, then its box and its points;
    // return the index of the violin that the hovered trace belongs to.
    function violinIndex(plotEl, curveNumber) {
        for (var i = curveNumber; i >= 0; i--) {
            if (plotEl.data[i].type === "violin") { return i; }
        }
        return -1;
    }

    // The group's full name. On narrow plots plot_reflow.js numbers the
    // groups and wraps their names; keep the number, since the axis shows
    // it, but not the wrapping.
    function groupName(plotEl, index) {
        var original = (plotEl._reflowNames || {})[index];
        if (original === undefined) { return plotEl.data[index].name; }
        var number = plotEl.data.slice(0, index + 1).filter(function (trace) {
            return trace.type === "violin";
        }).length;
        return number + ". " + original;
    }

    function violinText(plotEl, point) {
        var index = violinIndex(plotEl, point.curveNumber);
        if (index < 0) { return ""; }
        var axis = (plotEl.layout.yaxis || {}).title || {};
        var lines = [groupName(plotEl, index)];
        if (point.data.type === "scatter") {
            lines.push((axis.text || "Value") + ": " + point.y.toFixed(DECIMALS));
            return lines.join("<br>");
        }
        // Max and min come from the violin. The quartiles come from its box,
        // the next trace: Python sets them (tpm_violin_plot_plotly.py) to match
        // the summary table, while the violin's own use Plotly's method.
        var calc = plotEl.calcdata || [];
        var stats = (calc[index] || [])[0];
        var box = (calc[index + 1] || [])[0];
        if (!stats || !box) { return ""; }
        lines.push(axis.text);
        [
            ["Max", stats.max], ["Q3", box.q3], ["Median", box.med],
            ["Q1", box.q1], ["Min", stats.min]
        ].forEach(function (stat) {
            if (typeof stat[1] === "number") {
                lines.push(stat[0] + ": " + stat[1].toFixed(DECIMALS));
            }
        });
        return lines.filter(Boolean).join("<br>");
    }

    // Window coordinates of everything hovered: one cell or sample, or all
    // the statistics of a violin.
    function hoveredArea(plotEl, points) {
        var origin = plotEl.getBoundingClientRect();
        function edge(pick, key) {
            return pick.apply(null, points.map(function (p) { return p.bbox[key]; }));
        }
        return {
            left: origin.left + edge(Math.min, "x0"),
            right: origin.left + edge(Math.max, "x1"),
            top: origin.top + edge(Math.min, "y0"),
            bottom: origin.top + edge(Math.max, "y1")
        };
    }

    function onHover(plotEl, event) {
        var points = ((event && event.points) || []).filter(function (p) {
            return p.data && p.bbox;
        });
        var text = "";
        if (points.length) {
            text = points[0].data.type === "heatmap"
                ? heatmapText(points[0])
                : violinText(plotEl, points[0]);
        }
        if (text) {
            show(text, hoveredArea(plotEl, points));
        } else {
            hide();
        }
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
        // A redraw (new figure or layout change) moves or removes the target.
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

    // The box is fixed to the window, so it would drift off its target.
    window.addEventListener("scroll", hide, { capture: true, passive: true });
    window.addEventListener("resize", hide);
    // Dismissible without moving the pointer (WCAG 1.4.13).
    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") { hide(); }
    });
}());
