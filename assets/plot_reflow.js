/*
 * Charts violin plot: narrow-screen layout (WCAG 1.4.10 Reflow, 400% zoom).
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
    function wrapLabel(name, maxWidth) {
        maxWidth = maxWidth || 24;

        var text = String(name);
        var countMatch = text.match(/ \(n=\d+\)$/);
        var count = countMatch ? countMatch[0] : "";

        if (count) {
            text = text.slice(0, -count.length);
        }

        var words = text.split(" ");
        var lines = [];
        var currentLine = "";

        words.forEach(function (word) {
            // Break unusually long words without removing any characters.
            while (word.length > maxWidth) {
                if (currentLine) {
                    lines.push(currentLine);
                    currentLine = "";
                }
                lines.push(word.slice(0, maxWidth));
                word = word.slice(maxWidth);
            }

            if (!word) { return; }

            var candidate = currentLine
                ? currentLine + " " + word
                : word;

            if (candidate.length > maxWidth && currentLine) {
                lines.push(currentLine);
                currentLine = word;
            } else {
                currentLine = candidate;
            }
        });

        if (currentLine) {
            lines.push(currentLine);
        }

        if (count) {
            lines.push(count.trim());
        }

        return lines.join("<br>");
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

    window.violinWideData = function (plotEl) {
        return (plotEl.data || []).map(function (trace) {
            var copy = Object.assign({}, trace);

            if (trace.type === "violin") {
                copy.name = wrapLabel(trace.name, 28);
            }

            return copy;
        });
    };

        // Restore the original layout first if the browser is in narrow mode.
        if (isNarrow(plotEl)) {
            var saved = plotEl._reflowSaved;
            Object.keys(saved).forEach(function (k) {
                setPath(layout, k, saved[k]);
            });
        }

        // Use the accessible, wrapped-label layout for PNG exports.
        var violins = (plotEl.data || []).filter(function (trace) {
            return trace.type === "violin";
        });

        var ticktext = violins.map(function (trace) {
            return wrapLabel(trace.name);
        });

        var maxLines = ticktext.reduce(function (max, label) {
            return Math.max(max, label.split("<br>").length);
        }, 1);

        layout.xaxis = layout.xaxis || {};
        layout.xaxis.tickmode = "array";
        layout.xaxis.tickvals = violins.map(function (_, index) {
            return index;
        });
        layout.xaxis.ticktext = ticktext;
        layout.xaxis.tickangle = 0;
        layout.xaxis.title = {
            text: layout.xaxis.title && layout.xaxis.title.text
                ? layout.xaxis.title.text
                : "Group",
            standoff: 15
        };

        layout.showlegend = true;
        layout.legend = Object.assign({}, layout.legend, {
            orientation: "h",
            x: 0,
            xanchor: "left",
            y: -0.35,
            yanchor: "top"
        });

        layout.margin = Object.assign({}, layout.margin, {
            b: Math.max(150, 100 + maxLines * 22)
        });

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
