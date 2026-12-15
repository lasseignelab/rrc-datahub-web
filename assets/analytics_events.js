// Custom Google Analytics events for the DataHub.
//
// window.datahubTrack(name, params) sends one event. It does nothing unless
// the page <head> set window.DATAHUB_ANALYTICS, which components/analytics.py
// only does on the production Render deploy:
//   "gtm"  - Google Tag Manager container: pushes {event: name, ...params}
//            to dataLayer for a Custom Event trigger in the container.
//   "gtag" - GA4 measurement ID: calls gtag("event", name, params).
//
// Events sent (no personal data; chat question text is never sent):
//   plot_created   dataset, plot_type ("violin" | "heatmap"), gene_count,
//                  gene (violin plots only)
//   data_export    file_type ("csv" | "png") plus the plot fields above
//   chat_question  (no parameters)
(function () {
    "use strict";

    // GA4 drops parameter values longer than 100 characters.
    var MAX_VALUE_LENGTH = 100;

    function cleanParams(params) {
        var cleaned = {};
        Object.keys(params || {}).forEach(function (key) {
            var value = params[key];
            if (value === null || value === undefined || value === "") {
                return;
            }
            if (typeof value === "string" && value.length > MAX_VALUE_LENGTH) {
                value = value.slice(0, MAX_VALUE_LENGTH);
            }
            cleaned[key] = value;
        });
        return cleaned;
    }

    window.datahubTrack = function (name, params) {
        var mode = window.DATAHUB_ANALYTICS;
        if (!mode) { return; }
        var cleaned = cleanParams(params);
        try {
            if (mode === "gtm") {
                window.dataLayer = window.dataLayer || [];
                window.dataLayer.push(Object.assign({event: name}, cleaned));
            } else if (mode === "gtag" && typeof window.gtag === "function") {
                window.gtag("event", name, cleaned);
            }
        } catch (err) {
            // Analytics must never break the page.
        }
    };

    // Describe the plot currently shown, or null when the figure is only a
    // message (no traces) such as "Type a gene name...".
    function plotInfo(figure, dataset, genes) {
        var traces = (figure && figure.data) || [];
        if (!dataset || !traces.length) { return null; }
        var geneList = Array.isArray(genes) ? genes : (genes ? [genes] : []);
        var heatmap = traces.some(function (trace) {
            return trace.type === "heatmap";
        });
        var info = {
            dataset: dataset,
            plot_type: heatmap ? "heatmap" : "violin",
            gene_count: geneList.length
        };
        if (!heatmap && geneList.length === 1) { info.gene = geneList[0]; }
        return info;
    }

    var lastPlotKey = null;

    // Called by the Analysis page's clientside callback whenever the plot
    // figure changes. Filter changes redraw the same plot, so an event is
    // sent only when the dataset, genes or plot type change.
    window.datahubPlotShown = function (figure, dataset, genes) {
        var info = plotInfo(figure, dataset, genes);
        window.datahubLastPlot = info;
        if (!info) { return; }
        var geneList = Array.isArray(genes) ? genes.slice() : [genes];
        var key = [info.dataset, info.plot_type, geneList.sort().join(",")]
            .join("|");
        if (key === lastPlotKey) { return; }
        lastPlotKey = key;
        window.datahubTrack("plot_created", info);
    };

    // Called by the download buttons' handlers in accessibility.js.
    window.datahubTrackExport = function (fileType) {
        window.datahubTrack(
            "data_export",
            Object.assign({file_type: fileType}, window.datahubLastPlot || {})
        );
    };
}());
