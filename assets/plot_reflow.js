/*
 * Analysis page violin plot: narrow-screen layout (WCAG 1.4.10 Reflow, 400% zoom).
 *
 * Below NARROW_PX the plot's tick labels wrap onto several lines and carry
 * each group's n, the legend is hidden (the axis now names every group), the
 * title subtitle breaks onto separate lines, and margins/font shrink. Above it
 * the server-built layout is restored. The PNG download always uses the full
 * desktop layout (see wideLayoutFor, used in accessibility.js).
 */
(function () {
    "use strict";

    var NARROW_PX = 576;
    var SEP = " · ";
    // Layout keys this file changes; their server values are saved before
    // the narrow layout is applied so they can be restored.
    var KEYS = [
        "xaxis.ticktext", "xaxis.tickangle", "showlegend", "font.size",
        "title.text", "margin.l", "margin.r", "margin.t", "margin.b"
    ];

    function getPath(obj, path) {
        return path.split(".").reduce(function (o, k) {
            return o === undefined || o === null ? undefined : o[k];
        }, obj);
    }

    function setPath(obj, path, value) {
        var keys = path.split(".");
        var last = keys.pop();
        var target = keys.reduce(function (o, k) {
            if (o[k] === undefined || o[k] === null) { o[k] = {}; }
            return o[k];
        }, obj);
        if (value === null) { delete target[last]; } else { target[last] = value; }
    }

    // "Pkhd1Cre; Pkd2 F/F (n=3)" -> "Pkhd1Cre;<br>Pkd2 F/F<br>(n=3)"
    function wrapLabel(name) {
        return String(name).replace(/; /g, ";<br>").replace(/ \(n=/, "<br>(n=");
    }

    function narrowLayout(plotEl) {
        var violins = (plotEl.data || []).filter(function (t) {
            return t.type === "violin";
        });
        var ticktext = violins.map(function (t) { return wrapLabel(t.name); });
        var maxLines = ticktext.reduce(function (m, t) {
            return Math.max(m, t.split("<br>").length);
        }, 1);
        var title = getPath(plotEl.layout, "title.text") || "";
        return {
            "xaxis.ticktext": ticktext,
            "xaxis.tickangle": 0,
            "showlegend": false,
            "font.size": 11,
            "title.text": title.split(SEP).join("</sup><br><sup>"),
            "margin.l": 55,
            "margin.r": 10,
            "margin.t": 110,
            "margin.b": 45 + 14 * maxLines
        };
    }

    function isNarrow(plotEl) {
        return plotEl.layout && getPath(plotEl.layout, "showlegend") === false &&
            plotEl._reflowSaved !== undefined;
    }

    function update(plotEl) {
        if (!plotEl || !plotEl.layout || !window.Plotly) { return; }
        var wantNarrow = plotEl.clientWidth > 0 && plotEl.clientWidth < NARROW_PX;
        var narrowNow = isNarrow(plotEl);
        if (wantNarrow && !narrowNow) {
            // Save the server values (null = Plotly default) before changing.
            var saved = {};
            KEYS.forEach(function (k) {
                var v = getPath(plotEl.layout, k);
                saved[k] = v === undefined ? null : v;
            });
            plotEl._reflowSaved = saved;
            window.Plotly.relayout(plotEl, narrowLayout(plotEl));
        } else if (!wantNarrow && narrowNow) {
            var restore = plotEl._reflowSaved;
            plotEl._reflowSaved = undefined;
            window.Plotly.relayout(plotEl, restore);
        }
    }

    // Return a copy of the plot's layout with the server (desktop) values,
    // for the PNG download.
    window.violinWideLayout = function (plotEl) {
        var layout = JSON.parse(JSON.stringify(plotEl.layout || {}));
        if (isNarrow(plotEl)) {
            var saved = plotEl._reflowSaved;
            Object.keys(saved).forEach(function (k) { setPath(layout, k, saved[k]); });
        }
        return layout;
    };

    function findPlot() {
        var wrapper = document.getElementById("violin-plot");
        if (!wrapper) { return null; }
        return wrapper.querySelector(".js-plotly-plot") ||
            (wrapper.classList.contains("js-plotly-plot") ? wrapper : null);
    }

    // Each new figure from Dash (Plotly.react) resets the layout to the
    // server's; re-check after every render. Plotly.react drops our saved
    // state's meaning, so clear it when the legend is back on.
    function attach(plotEl) {
        if (plotEl._reflowAttached || typeof plotEl.on !== "function") { return; }
        plotEl._reflowAttached = true;
        plotEl.on("plotly_afterplot", function () {
            if (getPath(plotEl.layout, "showlegend") !== false) {
                plotEl._reflowSaved = undefined;
            }
            update(plotEl);
        });
        update(plotEl);
    }

    new MutationObserver(function () {
        var plotEl = findPlot();
        if (plotEl) { attach(plotEl); }
    }).observe(document.documentElement, { childList: true, subtree: true });

    window.addEventListener("resize", function () {
        var plotEl = findPlot();
        if (plotEl) { update(plotEl); }
    });
}());
