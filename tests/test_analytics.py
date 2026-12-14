"""Tests for the production-only Google Analytics tag (components/analytics.py)."""

import pytest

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
    ["UA-12345-1", "g-abc123", "G-ABC');alert(1);//", "G-ABC 123"],
)
def test_rejects_ids_that_are_not_ga4(bad_id):
    """Only G-XXXX IDs are written into the script tag."""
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


def test_app_has_no_analytics_outside_production():
    """The test run is not production, so the live app has no tag."""
    from app import app  # pylint: disable=import-outside-toplevel

    assert "googletagmanager" not in app.index_string
    assert '<html lang="en">' in app.index_string
