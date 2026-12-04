/*
 * Analysis page plot: narrow-screen layout (WCAG 1.4.10 Reflow, 400% zoom).
 *
 * Violin plot: below NARROW_PX the plot's tick labels wrap onto several
 * lines and carry each group's n, the legend is hidden (the axis now names
 * every group), the title subtitle breaks onto separate lines, and
 * margins/font shrink.
 *
 * Heatmap (several genes): the subtitle is wrapped to the plot's width and
 * the font shrinks; the colour bar widens to most of the plot width; the
 * legend stays, since it is the only key to the annotation-track colours,
 * stacked vertically under the colour bar, and the graph grows taller to
 * fit it. On wider screens the colour bar and legend share one row, which
 * is centred under the heatmap after each draw (the legend's width is only
 * known once Plotly has drawn it).
 *
 * Above NARROW_PX the server-built layout is restored. The PNG download
 * always uses the full desktop layout (see violinWideLayout, used in
 * accessibility.js).
 */
(function () {
    "use strict";

    var NARROW_PX = 576;
    var SEP = " · ";
    // Layout keys this file changes; their server values are saved before
    // the narrow layout is applied so they can be restored.
    var KEYS = [
        "xaxis.ticktext", "xaxis.tickangle", "showlegend", "font.size",
        "title.text", "margin.l", "margin.r", "margin.t", "margin.b",
        "legend.yref", "legend.orientation", "meta"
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

    // Violin x-axis labels: px per character at the narrow layout's 11px
    // font, the fewest characters per line worth wrapping to (below that
    // the axis shows numbers and a numbered key lists the groups), and the
    // width each group needs before the server (desktop) layout is used.
    var NARROW_CHAR_PX = 6.5;
    var MIN_WRAP_CHARS = 8;
    var MIN_WIDE_SLOT_PX = 120;
    // Narrow violin height besides the x-axis labels and key: top margin
    // and title (110), a usable plot area (260) and the axis title (60).
    var NARROW_VIOLIN_FIXED_PX = 430;
    // Height of one line of the numbered key, and of its title row, in px.
    var KEY_LINE_PX = 16;
    var KEY_TITLE_PX = 30;
    // Class that drops the 16:9 plot box while the narrow violin layout
    // sets the graph's height (see style.css).
    var TALL_CLASS = "plot-tall";
    // Horizontal room the y axis and margins take, in px.
    var NARROW_SIDE_PX = 65;
    var WIDE_SIDE_PX = 110;

    function violinTraces(plotEl) {
        return (plotEl.data || []).filter(function (t) {
            return t.type === "violin";
        });
    }

    // Width each group gets on the x axis, from the box width (not the
    // drawn plot, whose margins change with the layout).
    function slotWidth(plotEl, sidePx) {
        var n = violinTraces(plotEl).length;
        return n ? (plotEl.clientWidth - sidePx) / n : Infinity;
    }

    // Too little room per group to wrap the labels readably (e.g. many
    // groups at 400% zoom)?
    function needsKey(plotEl) {
        return Math.floor(slotWidth(plotEl, NARROW_SIDE_PX) / NARROW_CHAR_PX) <
            MIN_WRAP_CHARS;
    }

    // Original violin names (before any numbering), by trace index.
    function violinOriginalName(plotEl, t, i) {
        var previous = plotEl._reflowNames || {};
        return String(previous[i] !== undefined ? previous[i] : t.name);
    }

    function narrowLayout(plotEl) {
        var violins = violinTraces(plotEl);
        var keyed = needsKey(plotEl);
        var chars = Math.floor(slotWidth(plotEl, NARROW_SIDE_PX) / NARROW_CHAR_PX);
        // Wrap each label to the width its group gets, so neighbouring
        // labels never overlap. With no room to wrap, number the groups on
        // the axis; the legend becomes a numbered key of the full names.
        var ticktext = violins.map(function (t, i) {
            return keyed
                ? String(i + 1)
                : wrapLabel(violinOriginalName(plotEl, t, (plotEl.data || []).indexOf(t)), chars);
        });
        var title = getPath(plotEl.layout, "title.text") || "";
        var extraPx = keyed
            ? KEY_TITLE_PX + violinKeyNames(plotEl).values.reduce(function (n, v) {
                return n + v.split("<br>").length;
            }, 0) * KEY_LINE_PX
            : ticktext.reduce(function (m, t) {
                return Math.max(m, t.split("<br>").length * 14);
            }, 0);
        plotEl._narrowViolinHeight = Math.round(NARROW_VIOLIN_FIXED_PX + extraPx);
        // The server layout turns on x-axis automargin, so the bottom margin
        // grows to fit the labels and the axis title below them; the key is
        // anchored to the bottom of the figure, below the axis title.
        return {
            "xaxis.ticktext": ticktext,
            "xaxis.tickangle": 0,
            "showlegend": keyed,
            "legend.orientation": "v",
            "legend.yref": keyed ? "container" : "paper",
            "font.size": 11,
            "title.text": title.split(SEP).join("</sup><br><sup>"),
            "margin.l": 55,
            "margin.r": 10,
            "margin.t": 110,
            "margin.b": 40,
            "meta": NARROW_META
        };
    }

    // Numbered key entries ("1. name", wrapped to the plot's width) for the
    // violin traces, or the original names back when no key is needed.
    function violinKeyNames(plotEl) {
        var keyed = needsKey(plotEl);
        var maxChars = legendMaxChars(plotEl);
        var indices = [];
        var values = [];
        var originals = {};
        var number = 0;
        (plotEl.data || []).forEach(function (t, i) {
            if (t.type !== "violin") { return; }
            number += 1;
            var name = violinOriginalName(plotEl, t, i);
            originals[i] = name;
            indices.push(i);
            values.push(keyed
                ? number + ". " + wrapLabel(name, maxChars - 4).split("<br>")
                    .join("<br>    ")
                : name);
        });
        return { indices: indices, values: values, originals: originals, keyed: keyed };
    }

    // Heatmap layout keys this file changes (saved and restored as above).
    var HEATMAP_KEYS = [
        "font.size", "title.text", "margin.l", "margin.r", "margin.t",
        "margin.b", "legend.orientation", "legend.x", "legend.xanchor",
        "legend.y", "height", "meta", "title.x"
    ];
    // Marks a heatmap layout as narrow; a new figure from Dash drops it.
    var NARROW_META = "reflow-narrow";
    // Marks a heatmap layout whose colour bar and legend were joined into
    // one row (the server draws them as two centred rows).
    var ONE_ROW_META = "reflow-one-row";
    // px under the heatmap for the axis title, then for the horizontal
    // colour bar (match AXIS_TITLE_PX and COLORBAR_PX in
    // components/tpm_heatmap_plotly.py); the legend goes below both.
    var AXIS_TITLE_PX = 45;
    var COLORBAR_PX = 70;
    // Extra space between the colour bar's tick labels and the stacked
    // legend on narrow screens.
    var NARROW_LEGEND_GAP_PX = 20;
    // Colour bar length in px (match COLORBAR_LEN_PX in the component) and
    // the gap between it and the legend when they share one row.
    var COLORBAR_LEN_PX = 180;
    var LEGEND_GAP_PX = 30;
    // Rough widths of one character, in px, at the narrow layout's sizes:
    // subtitle (small), main title, and axis labels (font size 11).
    var SUBTITLE_CHAR_PX = 5.5;
    var TITLE_CHAR_PX = 9;
    var LABEL_CHAR_PX = 6.2;

    function isHeatmap(plotEl) {
        return (plotEl.data || []).some(function (t) { return t.type === "heatmap"; });
    }

    // Index of the main heatmap trace, the one with the colour bar.
    function colorbarIndex(plotEl) {
        var data = plotEl.data || [];
        for (var i = data.length - 1; i >= 0; i--) {
            if (data[i].type === "heatmap" && data[i].showscale !== false) { return i; }
        }
        return -1;
    }

    // Split text into lines of at most maxChars, breaking at spaces.
    function wrapWords(text, maxChars) {
        var lines = [];
        var line = "";
        String(text).split(" ").forEach(function (word) {
            if (line && (line + " " + word).length > maxChars) {
                lines.push(line);
                line = word;
            } else {
                line = line ? line + " " + word : word;
            }
        });
        if (line) { lines.push(line); }
        return lines;
    }

    // "Main<br><sup>A</sup><br><sup>B · C</sup>" -> the main line wrapped to
    // mainChars, then each subtitle piece (one per <sup> line, also split at
    // " · ") wrapped to subChars (Plotly does not wrap titles).
    function wrapTitle(title, mainChars, subChars) {
        // A title that is only a subtitle has no main line.
        if (title.indexOf("<sup>") === 0) { title = "<br>" + title; }
        var marker = "<br><sup>";
        var at = title.indexOf(marker);
        var main = at < 0 ? title : title.slice(0, at);
        var out = main ? wrapWords(main, mainChars).join("<br>") : "";
        if (at < 0) { return out; }
        var pieces = [];
        title.slice(at + "<br>".length).split("<br>").forEach(function (line) {
            var text = line.replace(/^<sup>/, "").replace(/<\/sup>$/, "");
            pieces = pieces.concat(text.split(SEP));
        });
        var lines = [];
        pieces.forEach(function (piece) {
            lines = lines.concat(wrapWords(piece, subChars));
        });
        var sub = lines.map(function (l) { return "<sup>" + l + "</sup>"; }).join("<br>");
        return out ? out + "<br>" + sub : sub;
    }

    // Narrow-screen margins: left fits the longest gene or track label,
    // right fits the significance stars if there are any. Returns px.
    function narrowMargins(plotEl) {
        var longest = 0;
        (plotEl.data || []).forEach(function (t) {
            if (t.type !== "heatmap") { return; }
            (t.y || []).forEach(function (y) {
                longest = Math.max(longest, String(y).length);
            });
        });
        var stars = ((plotEl.layout || {}).annotations || []).some(function (a) {
            return a.yref !== "paper";
        });
        return {
            left: Math.min(120, Math.round(14 + LABEL_CHAR_PX * longest)),
            right: stars ? 30 : 10
        };
    }

    // Narrow-screen colour bar: as wide as the figure (less a small inset),
    // starting at its left edge, so its tick labels have room. Plotly
    // places it in plot-area fractions, hence the negative x.
    function narrowColorbar(plotEl, margins) {
        var plotW = Math.max(1, plotEl.clientWidth - margins.left - margins.right);
        return {
            "colorbar.lenmode": "pixels",
            "colorbar.len": Math.max(80, plotEl.clientWidth - 30),
            "colorbar.xanchor": "left",
            "colorbar.x": -(margins.left - 10) / plotW
        };
    }

    function narrowHeatmapLayout(plotEl) {
        var layout = plotEl.layout;
        var entries = (plotEl.data || []).filter(function (t) {
            return t.type === "scatter" && t.showlegend;
        });
        var groups = {};
        entries.forEach(function (t) { groups[t.legendgroup] = true; });
        // Approximate px for a vertical legend: one line per entry plus a
        // title line per group.
        var legendPx = 20 * entries.length + 26 * Object.keys(groups).length + 20;
        // Wrapped legend labels (see narrowNames) take an extra line each.
        var originalLabels = plotEl._reflowNames || {};
        (plotEl.data || []).forEach(function (t, i) {
            if (t.type !== "scatter" || !t.showlegend) { return; }
            var name = String(originalLabels[i] !== undefined ? originalLabels[i] : t.name || "");
            legendPx += 16 * (wrapWords(name, legendMaxChars(plotEl)).length - 1);
        });
        // Fall back to the drawn height if layout.height is not set.
        var height = getPath(layout, "height") ||
            (plotEl._fullLayout && plotEl._fullLayout.height) || 600;
        var top = getPath(layout, "margin.t") || 90;
        var bottom = getPath(layout, "margin.b") || 80;
        var plotPx = height - top - bottom;
        var newTop = 130;
        var newBottom = AXIS_TITLE_PX + COLORBAR_PX + NARROW_LEGEND_GAP_PX + 15 + legendPx;
        // Wrap the server title, not one already wrapped for another width.
        var saved = plotEl._reflowSaved || {};
        var title = (isNarrow(plotEl) && saved["title.text"]) ||
            getPath(layout, "title.text") || "";
        var width = plotEl.clientWidth;
        var wrapped = wrapTitle(
            title,
            Math.max(12, Math.floor((width - 20) / TITLE_CHAR_PX)),
            Math.max(20, Math.floor((width - 20) / SUBTITLE_CHAR_PX))
        );
        // The title is pinned to the top edge (pad 30 px to the first
        // baseline), so the margin only needs its lines plus a gap.
        newTop = 50 + 19 * wrapped.split("<br>").length;
        var margins = narrowMargins(plotEl);
        var plotW = Math.max(1, width - margins.left - margins.right);
        return {
            "font.size": 11,
            "title.text": wrapped,
            "title.x": 0.02,
            "margin.l": margins.left,
            "margin.r": margins.right,
            "margin.t": newTop,
            "margin.b": newBottom,
            "legend.orientation": "v",
            // Start at the figure's left edge, like the colour bar, so long
            // group names have the full width.
            "legend.x": -(margins.left - 10) / plotW,
            "legend.xanchor": "left",
            "legend.y": -(AXIS_TITLE_PX + COLORBAR_PX + NARROW_LEGEND_GAP_PX) / plotPx,
            "height": newTop + plotPx + newBottom,
            "meta": NARROW_META
        };
    }

    function isNarrow(plotEl) {
        if (!plotEl.layout || plotEl._reflowSaved === undefined) { return false; }
        if (isHeatmap(plotEl)) {
            return getPath(plotEl.layout, "meta") === NARROW_META;
        }
        return getPath(plotEl.layout, "meta") === NARROW_META;
    }

    // Narrow violin layout: drop the 16:9 box and give the graph the height
    // its labels need; on leaving it, hand the size back to the CSS.
    function setViolinBox(plotEl, narrow) {
        var wrapper = document.getElementById("expression-plot");
        var box = document.getElementById("plot-container");
        if (box) { box.classList.toggle(TALL_CLASS, narrow); }
        if (wrapper) {
            wrapper.style.height = narrow && plotEl._narrowViolinHeight
                ? plotEl._narrowViolinHeight + "px"
                : "";
        }
    }

    // The graph's wrapper has an inline height for the heatmap; keep it in
    // step with the layout height, since the plot is sized to fill it.
    function setWrapperHeight(height) {
        var wrapper = document.getElementById("expression-plot");
        if (wrapper && height) { wrapper.style.height = height + "px"; }
    }

    // Run one Plotly change at a time. Colour bar settings live on the
    // heatmap trace and the rest on the layout, so heatmap changes use a
    // single Plotly.update for both (two separate calls raced each other and
    // broke the plot). Until the change has drawn, further checks are
    // skipped; one more check runs afterwards.
    function apply(plotEl, traceUpdate, layoutUpdate, names, redraw) {
        var idx = colorbarIndex(plotEl);
        plotEl._reflowBusy = true;
        var done = function () {
            plotEl._reflowBusy = false;
            schedule(plotEl);
        };
        var call = traceUpdate && idx >= 0
            ? window.Plotly.update(plotEl, traceUpdate, layoutUpdate, [idx])
            : window.Plotly.relayout(plotEl, layoutUpdate);
        // Legend labels are trace names on several traces; change them once
        // the first call has drawn, never at the same time.
        Promise.resolve(call).then(function () {
            if (names && names.indices.length) {
                return window.Plotly.restyle(plotEl, { name: names.values }, names.indices);
            }
            return null;
        }).then(function () {
            // A layout change keeps Plotly's previous width; if the box has
            // since changed size (e.g. the narrow/wide switch), re-measure
            // now rather than in a separate check.
            if (isHeatmap(plotEl) &&
                (needsResize(plotEl) || !getPath(plotEl.layout, "width"))) {
                plotEl._reflowResizeTries = (plotEl._reflowResizeTries || 0) + 1;
                return window.Plotly.relayout(plotEl, sizeUpdate(plotEl));
            }
            // The violin box may have changed height (setViolinBox); fit it.
            if (!isHeatmap(plotEl) && window.Plotly.Plots) {
                return window.Plotly.Plots.resize(plotEl);
            }
            return null;
        }).then(function () {
            // After a narrow/wide switch with statistics on, Plotly drew the
            // colour bar and legend over the heatmap even though the layout
            // values were right; a full redraw places them correctly.
            return redraw ? window.Plotly.redraw(plotEl) : null;
        }).then(done, done);
    }

    // True when Plotly's drawn width no longer matches the graph's box, e.g.
    // after the window or zoom changed (Plotly keeps its last width across
    // relayouts, and the CSS then clips the drawing).
    function needsResize(plotEl) {
        var full = plotEl._fullLayout;
        var stale = !!full && plotEl.clientWidth > 0 &&
            Math.abs(full.width - plotEl.clientWidth) > 2;
        if (!stale) { plotEl._reflowResizeTries = 0; }
        // Give up after a few tries rather than resizing in a loop.
        return stale && (plotEl._reflowResizeTries || 0) < 3;
    }

    // Size the figure to the graph's box with an explicit width and height.
    // Plotly.Plots.resize (automatic sizing) is not used: after it, Plotly
    // placed the colour bar and legend as if the plot were about half its
    // drawn height, on top of the heatmap. With the width set here, the
    // resize listeners below keep it following the page.
    function sizeUpdate(plotEl) {
        var wrapper = document.getElementById("expression-plot");
        var height = getPath(plotEl.layout, "height") ||
            (wrapper && parseFloat(wrapper.style.height)) ||
            (plotEl._fullLayout && plotEl._fullLayout.height);
        return { width: plotEl.clientWidth, height: height };
    }

    function resizePlot(plotEl) {
        plotEl._reflowBusy = true;
        plotEl._reflowResizeTries = (plotEl._reflowResizeTries || 0) + 1;
        var done = function () {
            plotEl._reflowBusy = false;
            schedule(plotEl);
        };
        Promise.resolve(window.Plotly.relayout(plotEl, sizeUpdate(plotEl))).then(done, done);
    }

    // Legend entries (scatter traces) whose labels are too long for the
    // narrow figure, wrapped at spaces. Saves the original names so the
    // wide layout and the PNG export can restore them.
    // Longest legend label, in characters, that fits the narrow figure.
    function legendMaxChars(plotEl) {
        return Math.max(12, Math.floor((plotEl.clientWidth - 60) / LABEL_CHAR_PX));
    }

    function narrowNames(plotEl) {
        var maxChars = legendMaxChars(plotEl);
        var indices = [];
        var values = [];
        var originals = {};
        var previous = plotEl._reflowNames || {};
        (plotEl.data || []).forEach(function (t, i) {
            if (t.type !== "scatter" || !t.showlegend || !t.name) { return; }
            // Start from the original label if it was wrapped before.
            var name = String(previous[i] !== undefined ? previous[i] : t.name);
            if (name.length <= maxChars && previous[i] === undefined) { return; }
            originals[i] = name;
            indices.push(i);
            values.push(name.length <= maxChars
                ? name : wrapWords(name, maxChars).join("<br>"));
        });
        plotEl._reflowNames = originals;
        return { indices: indices, values: values };
    }

    function originalNames(plotEl) {
        var originals = plotEl._reflowNames || {};
        var indices = Object.keys(originals).map(Number);
        return {
            indices: indices,
            values: indices.map(function (i) { return originals[i]; })
        };
    }

    // Check the layout soon, outside Plotly's own draw (calling Plotly from
    // inside its plotly_afterplot handler re-entered the draw and crashed).
    function schedule(plotEl) {
        if (plotEl._reflowScheduled) { return; }
        plotEl._reflowScheduled = true;
        setTimeout(function () {
            plotEl._reflowScheduled = false;
            update(plotEl);
        }, 0);
    }

    // Width of the drawn legend box, in px (0 if not drawn yet).
    function legendWidth(plotEl) {
        var bg = plotEl.querySelector ? plotEl.querySelector("g.legend rect.bg") : null;
        return bg ? parseFloat(bg.getAttribute("width")) || 0 : 0;
    }

    // Plot-area width the legend row must fit in: the drawn left margin
    // (gene labels) and the requested right margin. Plotly's own margin
    // growth is left out on purpose: an overflowing legend grows the margin,
    // which would shrink this width and feed back into the placement.
    function rowAreaWidth(plotEl) {
        var full = plotEl._fullLayout;
        if (isNarrow(plotEl)) {
            var saved = plotEl._reflowSaved || {};
            var right = saved["margin.r"] === null || saved["margin.r"] === undefined
                ? 20 : saved["margin.r"];
            return plotEl.clientWidth - (plotEl._wideLeft || 80) - right;
        }
        return full.width - full._size.l - full.margin.r;
    }

    // The server layout values (two centred rows) that the one-row layout
    // is worked out from, captured once per figure.
    function rowBase(plotEl) {
        if (!plotEl._rowBase) {
            var idx = colorbarIndex(plotEl);
            plotEl._rowBase = {
                barY: idx >= 0 ? getPath(plotEl.data[idx], "colorbar.y") : 0,
                legendY: getPath(plotEl.layout, "legend.y"),
                marginB: getPath(plotEl.layout, "margin.b"),
                height: getPath(plotEl.layout, "height") ||
                    (plotEl._fullLayout && plotEl._fullLayout.height)
            };
        }
        return plotEl._rowBase;
    }

    // Where the colour bar and legend go, for a plot area plotW px wide
    // (both are centre-anchored). One centred row when both fit, with the
    // figure COLORBAR_PX shorter; otherwise the server's two centred rows.
    // Nothing is placed outside the plot area, so Plotly never grows the
    // margins or wraps the legend.
    function rowPlan(plotW, legendW, base) {
        var rowW = COLORBAR_LEN_PX + LEGEND_GAP_PX + legendW;
        if (rowW > plotW) {
            return {
                oneRow: false,
                barX: 0.5,
                legendX: 0.5,
                legendY: base.legendY,
                marginB: base.marginB,
                height: base.height
            };
        }
        var start = (plotW - rowW) / 2;
        return {
            oneRow: true,
            barX: (start + COLORBAR_LEN_PX / 2) / plotW,
            legendX: (start + COLORBAR_LEN_PX + LEGEND_GAP_PX + legendW / 2) / plotW,
            legendY: base.barY,
            marginB: base.marginB - COLORBAR_PX,
            height: base.height - COLORBAR_PX
        };
    }

    // True when even the legend on its own does not fit the plot area, so
    // only the stacked narrow layout works. A legend Plotly had to wrap
    // fills (nearly) the whole width, so that counts too. 10 px of slack
    // in narrow mode stops it flipping back and forth at the boundary.
    function legendTooWide(plotEl) {
        var legendW = plotEl._wideLegendW;
        if (!legendW || !plotEl._fullLayout) { return false; }
        var slack = isNarrow(plotEl) ? 10 : 0;
        return legendW >= rowAreaWidth(plotEl) - 5 - slack;
    }

    function placeLegendRow(plotEl) {
        var full = plotEl._fullLayout;
        var idx = colorbarIndex(plotEl);
        var legendW = legendWidth(plotEl);
        if (!full || !full._size || idx < 0 || !legendW) { return; }
        plotEl._wideLegendW = legendW;
        plotEl._wideLeft = full._size.l;
        if (legendTooWide(plotEl)) {
            schedule(plotEl);
            return;
        }
        var plan = rowPlan(rowAreaWidth(plotEl), legendW, rowBase(plotEl));
        var bar = plotEl.data[idx].colorbar || {};
        var meta = getPath(plotEl.layout, "meta") || null;
        var wantMeta = plan.oneRow ? ONE_ROW_META : null;
        // Keep the graph's box as tall as the figure. Dash only rewrites the
        // inline height when its own value changes, so a height set here
        // earlier can outlive a new figure and clip it.
        setWrapperHeight(plan.height);
        // Already placed (also stops afterplot from looping).
        if (Math.abs((bar.x || 0) - plan.barX) < 0.005 &&
            Math.abs((getPath(plotEl.layout, "legend.x") || 0) - plan.legendX) < 0.005 &&
            Math.abs((getPath(plotEl.layout, "legend.y") || 0) - plan.legendY) < 0.005 &&
            meta === wantMeta) { return; }
        setWrapperHeight(plan.height);
        apply(plotEl, { "colorbar.x": plan.barX }, {
            "legend.x": plan.legendX,
            "legend.y": plan.legendY,
            "margin.b": plan.marginB,
            "height": plan.height,
            "meta": wantMeta
        });
    }

    // Message figures (no data, one annotation named "plot-message", e.g.
    // "Type a gene name in Gene selection to plot it."): Plotly does not wrap
    // text, so at 400% zoom the line ran past both edges. Rewrap each line to
    // the plot's width; keep the server text to rewrap from when it widens.
    var MESSAGE_CHAR_PX = 9;  // Arial 16 px, a little over its average width
    function messageIndex(plotEl) {
        var notes = (plotEl.layout || {}).annotations || [];
        if ((plotEl.data || []).length || notes.length !== 1) { return -1; }
        return notes[0].name === "plot-message" ? 0 : -1;
    }

    function fitMessage(plotEl) {
        var note = plotEl.layout.annotations[0];
        if (note.text !== plotEl._messageWrapped) {
            plotEl._messageOriginal = note.text;  // a new message from Dash
        }
        var maxChars = Math.max(10,
            Math.floor((plotEl.clientWidth - 40) / MESSAGE_CHAR_PX));
        var wrapped = plotEl._messageOriginal.split("<br>").map(function (line) {
            return wrapWords(line, maxChars).join("<br>");
        }).join("<br>");
        plotEl._messageWrapped = wrapped;
        if (wrapped === note.text || plotEl.clientWidth <= 0) { return; }
        plotEl._reflowBusy = true;
        Promise.resolve(window.Plotly.relayout(plotEl,
            { "annotations[0].text": wrapped })).then(function () {
            plotEl._reflowBusy = false;
        }, function () {
            plotEl._reflowBusy = false;
        });
    }

    // Apply the narrow violin layout (labels or numbered key) for the
    // current width.
    function applyNarrowViolin(plotEl, narrow) {
        var key = violinKeyNames(plotEl);
        plotEl._narrowWidth = plotEl.clientWidth;
        setViolinBox(plotEl, true);
        // Plotly keeps the bottom room it reserved for a legend anchored to
        // the figure (legend.yref "container") after the legend is hidden.
        // Re-anchor the legend to the plot first, while it is still shown,
        // which releases that room; the narrow layout then hides it or
        // shows the key.
        plotEl._reflowBusy = true;
        Promise.resolve(
            window.Plotly.relayout(plotEl, { "legend.yref": "paper" })
        ).then(function () {
            plotEl._reflowBusy = false;
            plotEl._reflowNames = key.keyed ? key.originals : undefined;
            apply(plotEl, null, narrow, key);
        }, function () {
            plotEl._reflowBusy = false;
        });
    }

    function update(plotEl) {
        if (!plotEl || !plotEl.layout || !window.Plotly || plotEl._reflowBusy) { return; }
        if (messageIndex(plotEl) === 0) {
            fitMessage(plotEl);
            return;
        }
        var heatmap = isHeatmap(plotEl);
        var wantNarrow = plotEl.clientWidth > 0 &&
            (plotEl.clientWidth < NARROW_PX ||
             (heatmap && legendTooWide(plotEl)) ||
             (!heatmap && slotWidth(plotEl, WIDE_SIDE_PX) < MIN_WIDE_SLOT_PX));
        var narrowNow = isNarrow(plotEl);
        if (wantNarrow && !narrowNow) {
            // Save the server values (null = Plotly default) before changing.
            var saved = {};
            (heatmap ? HEATMAP_KEYS : KEYS).forEach(function (k) {
                var v = getPath(plotEl.layout, k);
                saved[k] = v === undefined ? null : v;
            });
            plotEl._reflowSaved = saved;
            var narrow = heatmap ? narrowHeatmapLayout(plotEl) : narrowLayout(plotEl);
            if (heatmap) {
                // The wide height to go back to; layout.height may already
                // have been cleared by a resize.
                plotEl._reflowWideHeight = saved.height ||
                    (plotEl._fullLayout && plotEl._fullLayout.height);
                setWrapperHeight(narrow.height);
                plotEl._narrowWidth = plotEl.clientWidth;
                apply(
                    plotEl,
                    narrowColorbar(plotEl, narrowMargins(plotEl)),
                    narrow,
                    narrowNames(plotEl),
                    true
                );
            } else {
                // The wide height to go back to (the box takes its height
                // from the plot, so it would keep the narrow height).
                plotEl._violinWideHeight =
                    plotEl._fullLayout && plotEl._fullLayout.height;
                applyNarrowViolin(plotEl, narrow);
            }
        } else if (!wantNarrow && narrowNow) {
            var restore = plotEl._reflowSaved;
            plotEl._reflowSaved = undefined;
            if (heatmap) {
                setWrapperHeight(restore.height || plotEl._reflowWideHeight);
                if (!restore.height && plotEl._reflowWideHeight) {
                    restore.height = plotEl._reflowWideHeight;
                }
                var names = originalNames(plotEl);
                plotEl._reflowNames = undefined;
                apply(plotEl, {
                    "colorbar.lenmode": "pixels",
                    "colorbar.len": COLORBAR_LEN_PX,
                    "colorbar.xanchor": "center",
                    "colorbar.x": 0.5
                }, restore, names, true);
            } else {
                setViolinBox(plotEl, false);
                setWrapperHeight(plotEl._violinWideHeight);
                var violinNames = originalNames(plotEl);
                plotEl._reflowNames = undefined;
                apply(plotEl, null, restore, violinNames);
            }
        } else if (!heatmap && narrowNow && wantNarrow &&
                   Math.abs(plotEl.clientWidth - (plotEl._narrowWidth || 0)) > 4) {
            // Still narrow, but at a different width: re-wrap the labels
            // (or switch between wrapped labels and the numbered key).
            applyNarrowViolin(plotEl, narrowLayout(plotEl));
        } else if (heatmap && narrowNow &&
                   Math.abs(plotEl.clientWidth - (plotEl._narrowWidth || 0)) > 4) {
            // Still narrow, but at a different width (e.g. zooming from 200%
            // to 400%): redo the title wrapping, margins, colour bar and
            // legend labels for this width.
            var refit = narrowHeatmapLayout(plotEl);
            plotEl._narrowWidth = plotEl.clientWidth;
            setWrapperHeight(refit.height);
            apply(
                plotEl,
                narrowColorbar(plotEl, narrowMargins(plotEl)),
                refit,
                narrowNames(plotEl),
                true
            );
        } else if (heatmap && (needsResize(plotEl) || !getPath(plotEl.layout, "width"))) {
            // Also pin the width of each new figure, which makes Dash's own
            // automatic resize (Plotly.Plots.resize) skip this graph.
            resizePlot(plotEl);
        } else if (heatmap && !wantNarrow) {
            placeLegendRow(plotEl);
        }
    }

    // Return a copy of the plot's layout with the server (desktop) values,
    // for the PNG download.
    window.violinWideLayout = function (plotEl) {
        var layout = JSON.parse(JSON.stringify(plotEl.layout || {}));

        // Restore the original layout first if the browser is in narrow mode.
        if (isNarrow(plotEl)) {
            var saved = plotEl._reflowSaved;
            Object.keys(saved).forEach(function (k) {
                setPath(layout, k, saved[k]);
            });
        }

        // Use the accessible, wrapped-label layout for violin PNG exports.
        // The heatmap export (heatmapExportFigure) also starts from this
        // layout, so leave a figure with no violins unchanged.
        var violins = (plotEl.data || []).filter(function (trace) {
            return trace.type === "violin";
        });
        if (violins.length === 0) {
            return layout;
        }

        // Full group names, even while the narrow numbered key is shown.
        var ticktext = violins.map(function (trace) {
            return wrapLabel(
                violinOriginalName(plotEl, trace, plotEl.data.indexOf(trace))
            );
        });

        layout.xaxis = layout.xaxis || {};
        layout.xaxis.tickmode = "array";
        layout.xaxis.tickvals = violins.map(function (_, index) {
            return index;
        });
        layout.xaxis.ticktext = ticktext;
        layout.xaxis.tickangle = 0;
        layout.xaxis.automargin = true;
        // The server layout anchors the legend to the bottom of the figure
        // and x-axis automargin makes room for the labels and axis title.
        layout.showlegend = true;

        return layout;
    };

    // Copy of the plot's data with wrapped violin names, for the PNG
    // download (matches the wrapped x-axis labels from violinWideLayout).
    window.violinWideData = function (plotEl) {
        return (plotEl.data || []).map(function (trace, i) {
            var copy = Object.assign({}, trace);

            if (trace.type === "violin") {
                copy.name = wrapLabel(violinOriginalName(plotEl, trace, i), 28);
            }

            return copy;
        });
    };

    // Figure for the heatmap PNG download: the desktop layout, with the
    // colour bar and legend row centred for an export exportW px wide. If
    // the screen is narrow (legend stacked, so its row width is unknown),
    // the row starts at the left edge as the server built it.
    window.heatmapExportFigure = function (plotEl, exportW) {
        var layout = window.violinWideLayout(plotEl);
        var data = JSON.parse(JSON.stringify(plotEl.data || []));
        // Undo the narrow layout's wrapped legend labels.
        var originals = isNarrow(plotEl) ? (plotEl._reflowNames || {}) : {};
        Object.keys(originals).forEach(function (i) { data[i].name = originals[i]; });
        var idx = colorbarIndex(plotEl);
        var full = plotEl._fullLayout;
        var base = plotEl._rowBase;
        if (idx >= 0) {
            data[idx].colorbar = data[idx].colorbar || {};
            data[idx].colorbar.lenmode = "pixels";
            data[idx].colorbar.len = COLORBAR_LEN_PX;
            data[idx].colorbar.xanchor = "center";
            data[idx].colorbar.x = 0.5;
        }
        // Start from the server's two centred rows, then join them into one
        // row if they fit the export width.
        if (base) {
            setPath(layout, "legend.x", 0.5);
            setPath(layout, "legend.xanchor", "center");
            setPath(layout, "legend.y", base.legendY);
            setPath(layout, "margin.b", base.marginB);
            setPath(layout, "height", base.height);
        }
        if (plotEl._wideLegendW && full && full._size && base) {
            var right = getPath(layout, "margin.r") || 20;
            var plan = rowPlan(
                exportW - (plotEl._wideLeft || full._size.l) - right,
                plotEl._wideLegendW,
                base
            );
            if (idx >= 0) { data[idx].colorbar.x = plan.barX; }
            setPath(layout, "legend.x", plan.legendX);
            setPath(layout, "legend.y", plan.legendY);
            setPath(layout, "margin.b", plan.marginB);
            setPath(layout, "height", plan.height);
        }
        setPath(layout, "meta", null);
        // The on-screen width is pinned (see sizeUpdate); export at exportW.
        setPath(layout, "width", null);
        return { data: data, layout: layout };
    };

    function findPlot() {
        var wrapper = document.getElementById("expression-plot");
        if (!wrapper) { return null; }
        return wrapper.querySelector(".js-plotly-plot") ||
            (wrapper.classList.contains("js-plotly-plot") ? wrapper : null);
    }

    // The graph's box can change size without a window resize (e.g. the
    // page layout reflowing); the figure's width is set explicitly, so
    // follow the box.
    var observedWrappers = [];
    function watchBox(plotEl) {
        var wrapper = document.getElementById("expression-plot");
        if (!wrapper || typeof ResizeObserver === "undefined" ||
            observedWrappers.indexOf(wrapper) >= 0) { return; }
        observedWrappers.push(wrapper);
        new ResizeObserver(function () { schedule(plotEl); }).observe(wrapper);
    }

    // Each new figure from Dash (Plotly.react) resets the layout to the
    // server's; re-check after every render. Plotly.react drops our saved
    // state's meaning, so clear it when the legend is back on.
    function attach(plotEl) {
        if (plotEl._reflowAttached || typeof plotEl.on !== "function") { return; }
        plotEl._reflowAttached = true;
        watchBox(plotEl);
        plotEl.on("plotly_afterplot", function () {
            // A new figure from Dash carries the server layout again: no
            // narrow marker.
            var meta = getPath(plotEl.layout, "meta");
            var serverLayout = meta !== NARROW_META && meta !== ONE_ROW_META;
            if (serverLayout && !plotEl._reflowBusy) {
                plotEl._reflowSaved = undefined;
                // A new figure: its legend and server values may differ.
                plotEl._rowBase = undefined;
                plotEl._wideLegendW = undefined;
                plotEl._reflowNames = undefined;
                plotEl._narrowWidth = undefined;
            }
            schedule(plotEl);
        });
        schedule(plotEl);
    }

    new MutationObserver(function () {
        var plotEl = findPlot();
        if (plotEl) { attach(plotEl); }
    }).observe(document.documentElement, { childList: true, subtree: true });

    window.addEventListener("resize", function () {
        var plotEl = findPlot();
        if (plotEl) { schedule(plotEl); }
    });

    // Browsers slow timers in hidden tabs (to about once a minute after a
    // while), so a check scheduled while hidden can wait; run it as soon as
    // the page is shown again.
    document.addEventListener("visibilitychange", function () {
        var plotEl = findPlot();
        if (plotEl && !document.hidden) {
            plotEl._reflowScheduled = false;
            update(plotEl);
        }
    });
}());
