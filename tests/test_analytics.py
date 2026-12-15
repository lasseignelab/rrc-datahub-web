"""Tests for the production-only Google Analytics tag (components/analytics.py)."""

import json

import pytest
from dash.testing.wait import until
from selenium.webdriver.common.keys import Keys

from components.analytics import analytics_head, build_index_string, measurement_id

PRODUCTION = {
    "RENDER": "true",
    "RENDER_GIT_BRANCH": "main",
    "GA_MEASUREMENT_ID": "G-ABC123XYZ",
}


def test_enabled_on_render_main_with_id():
    """Render + main branch + a valid ID turns analytics on."""
    assert measurement_id(PRODUCTION) == "G-ABC123XYZ"
    head = analytics_head(PRODUCTION)
    assert "https://www.googletagmanager.com/gtag/js?id=G-ABC123XYZ" in head
    assert "gtag('config', 'G-ABC123XYZ');" in head


def test_tag_manager_id_uses_gtm_snippet():
    """A GTM- container ID loads gtm.js and pushes the gtm.js start event."""
    env = {**PRODUCTION, "GA_MEASUREMENT_ID": "GTM-M6898BVK"}
    assert measurement_id(env) == "GTM-M6898BVK"
    head = analytics_head(env)
    assert "https://www.googletagmanager.com/gtm.js?id=" in head
    assert "event:'gtm.js'" in head
    assert "'dataLayer','GTM-M6898BVK'" in head
    assert "gtag/js" not in head
    assert head.count("<script") == 2 and head.endswith("</script>")
    assert 'window.DATAHUB_ANALYTICS = "gtm";' in head


def test_ga4_id_does_not_use_gtm_snippet():
    """A G- measurement ID still gets the gtag.js snippet."""
    head = analytics_head(PRODUCTION)
    assert "gtm.js" not in head
    assert 'window.DATAHUB_ANALYTICS = "gtag";' in head


@pytest.mark.parametrize(
    "overrides",
    [
        {"RENDER": None},  # local run or CI
        {"RENDER": "false"},
        {"RENDER_GIT_BRANCH": "develop"},  # develop or preview deploy
        {"RENDER_GIT_BRANCH": "feature/add-google-analytics"},
        {"RENDER_GIT_BRANCH": None},
        {"GA_MEASUREMENT_ID": None},  # production without an ID
        {"GA_MEASUREMENT_ID": "  "},
    ],
)
def test_disabled_unless_every_condition_holds(overrides):
    """Any missing condition leaves the tag out entirely."""
    env = {**PRODUCTION, **overrides}
    env = {key: value for key, value in env.items() if value is not None}
    assert measurement_id(env) is None
    assert analytics_head(env) == ""
    assert "googletagmanager" not in build_index_string(env)


@pytest.mark.parametrize(
    "bad_id",
    [
        "UA-12345-1",
        "g-abc123",
        "gtm-abc123",
        "GT-ABC123",
        "G-ABC');alert(1);//",
        "GTM-ABC');alert(1);//",
        "G-ABC 123",
    ],
)
def test_rejects_ids_that_are_not_gtm_or_ga4(bad_id):
    """Only GTM-XXXX and G-XXXX IDs are written into the script tag."""
    assert measurement_id({**PRODUCTION, "GA_MEASUREMENT_ID": bad_id}) is None


def test_measurement_id_whitespace_is_trimmed():
    """A pasted ID with surrounding spaces still works."""
    env = {**PRODUCTION, "GA_MEASUREMENT_ID": " G-ABC123XYZ \n"}
    assert measurement_id(env) == "G-ABC123XYZ"


def test_index_string_keeps_dash_placeholders_and_lang():
    """The template keeps lang="en" and every placeholder Dash requires."""
    for env in (PRODUCTION, {}):
        template = build_index_string(env)
        assert '<html lang="en">' in template
        for placeholder in (
            "{%metas%}",
            "{%title%}",
            "{%favicon%}",
            "{%css%}",
            "{%app_entry%}",
            "{%config%}",
            "{%scripts%}",
            "{%renderer%}",
        ):
            assert placeholder in template


def test_tag_is_in_head():
    """The gtag script sits inside <head>, as Google recommends."""
    template = build_index_string(PRODUCTION)
    head = template.split("</head>", 1)[0]
    assert "googletagmanager.com/gtag/js" in head


def test_app_uses_analytics_index_string():
    """app.py takes its template from build_index_string.

    Compared with the current environment rather than asserting "no tag",
    because a developer's .env may set RENDER/RENDER_GIT_BRANCH to try the
    tag locally.
    """
    from app import app  # pylint: disable=import-outside-toplevel

    assert app.index_string == build_index_string()
    assert '<html lang="en">' in app.index_string


# --- Custom events (assets/analytics_events.js) -----------------------------
# CI has no database, so these drive the event helpers directly in the
# browser instead of drawing a real plot.

VIOLIN_FIGURE = {"data": [{"type": "violin"}]}
HEATMAP_FIGURE = {"data": [{"type": "heatmap"}]}
MESSAGE_FIGURE = {"data": [], "layout": {"annotations": [{"text": "Type a gene"}]}}


def _start(dash_duo, mode):
    """Open the home page and switch the event helpers to the given mode."""
    from app import app  # pylint: disable=import-outside-toplevel

    dash_duo.start_server(app)
    dash_duo.wait_for_element("#data-chat-input")
    until(
        lambda: dash_duo.driver.execute_script(
            "return typeof window.datahubTrack === 'function';"
        ),
        timeout=10,
    )
    dash_duo.driver.execute_script(
        "window.DATAHUB_ANALYTICS = arguments[0]; window.dataLayer = [];"
        "window.gtagCalls = [];"
        "window.gtag = function () { window.gtagCalls.push("
        "Array.prototype.slice.call(arguments)); };",
        mode,
    )


def _events(dash_duo):
    """Return the custom events pushed to dataLayer (Tag Manager mode)."""
    return dash_duo.driver.execute_script(
        "return (window.dataLayer || []).filter(function (e) {"
        " return e && e.event; });"
    )


def test_no_events_when_analytics_off(dash_duo):
    """Without the production tag, datahubTrack sends nothing."""
    _start(dash_duo, None)
    dash_duo.driver.execute_script(
        "window.datahubTrack('chat_question');"
        "window.datahubPlotShown(arguments[0], 'PRJNA1', 'Pkd1');",
        VIOLIN_FIGURE,
    )
    assert _events(dash_duo) == []
    assert dash_duo.driver.execute_script("return window.gtagCalls;") == []


def test_plot_created_once_per_new_plot_in_gtm_mode(dash_duo):
    """New dataset/gene combinations are sent; redraws and messages are not."""
    _start(dash_duo, "gtm")
    show = "window.datahubPlotShown(arguments[0], arguments[1], arguments[2]);"
    run = dash_duo.driver.execute_script
    run(show, VIOLIN_FIGURE, "PRJNA1", "Pkd1")
    run(show, VIOLIN_FIGURE, "PRJNA1", ["Pkd1"])  # filter change: same plot
    run(show, MESSAGE_FIGURE, "PRJNA1", [])  # prompt, not a plot
    run(show, HEATMAP_FIGURE, "PRJNA1", ["Pkd2", "Pkd1"])
    run(show, HEATMAP_FIGURE, "PRJNA1", ["Pkd1", "Pkd2"])  # same genes
    assert _events(dash_duo) == [
        {
            "event": "plot_created",
            "dataset": "PRJNA1",
            "plot_type": "violin",
            "gene_count": 1,
            "gene": "Pkd1",
        },
        {
            "event": "plot_created",
            "dataset": "PRJNA1",
            "plot_type": "heatmap",
            "gene_count": 2,
        },
    ]


def test_data_export_carries_the_plot_fields(dash_duo):
    """CSV and PNG exports name the file type and the plot shown."""
    _start(dash_duo, "gtm")
    dash_duo.driver.execute_script(
        "window.datahubPlotShown(arguments[0], 'PRJNA1', ['Pkd1']);"
        "window.dataLayer = [];"
        "window.datahubTrackExport('csv');",
        VIOLIN_FIGURE,
    )
    assert _events(dash_duo) == [
        {
            "event": "data_export",
            "file_type": "csv",
            "dataset": "PRJNA1",
            "plot_type": "violin",
            "gene_count": 1,
            "gene": "Pkd1",
        }
    ]


def test_gtag_mode_sends_ga4_events(dash_duo):
    """With a G- ID, events go through gtag("event", ...)."""
    _start(dash_duo, "gtag")
    dash_duo.driver.execute_script(
        "window.datahubTrack('data_export', {file_type: 'png', gene: ''});"
    )
    calls = dash_duo.driver.execute_script("return window.gtagCalls;")
    # Empty values are dropped rather than sent.
    assert calls == [["event", "data_export", {"file_type": "png"}]]


def test_chat_question_counted_without_its_text(dash_duo, monkeypatch):
    """Pressing Enter on a question sends chat_question with no text."""
    from components import data_chat  # pylint: disable=import-outside-toplevel

    monkeypatch.setattr(data_chat, "answer_question", lambda _h, q: "ok")
    _start(dash_duo, "gtm")
    box = dash_duo.find_element("#data-chat-input")
    box.send_keys(Keys.ENTER)  # empty question: not counted
    box.send_keys("Which datasets have Pkd1?", Keys.ENTER)
    until(lambda: _events(dash_duo), timeout=5)
    events = _events(dash_duo)
    assert events == [{"event": "chat_question"}]
    assert "Pkd1" not in json.dumps(events)
