"""Tests for the ARIA patches in assets/accessibility.js (Analysis page)."""

from dash.testing.wait import until

from app import app

# Dropdown id -> id of its visible label.
DROPDOWN_LABELS = {
    "age-unit": "age-unit-label",
    "gene-select": "gene-select-label",
    "group-select": "group-select-label",
    "plot-age-select": "plot-age-label",
    "plot-sample-type-select": "plot-sample-type-label",
    "plot-sex-select": "plot-sex-label",
    "sample-type-select": "sample-type-label",
    "scientific-name-select": "scientific-name-label",
    "sex-select": "sex-select-label",
    "stat-test": "stat-test-label",
    "underlying-variant-select": "underlying-variant-label",
}


def _open_analysis(dash_duo):
    dash_duo.start_server(app)
    dash_duo.driver.get(dash_duo.server_url + "/analysis")


def _assert_named_by_label(dash_duo, dropdown_id, label_id):
    """The browser exposes a combobox whose name is its visible label."""
    dropdown = dash_duo.wait_for_element(f"#{dropdown_id}")
    label = dash_duo.find_element(f"#{label_id}").get_attribute("textContent")
    until(lambda: dropdown.aria_role == "combobox", timeout=5)
    until(lambda: dropdown.accessible_name == label.strip(), timeout=5)


def test_dropdowns_are_comboboxes_named_by_their_label(dash_duo):
    """Every dropdown: label as the name, selection as the value (2.5.3)."""
    _open_analysis(dash_duo)
    for dropdown_id, label_id in DROPDOWN_LABELS.items():
        _assert_named_by_label(dash_duo, dropdown_id, label_id)


def test_dropdown_name_survives_a_new_multi_selection(dash_duo):
    """React rewrites aria-labelledby when the value changes; the patch must
    be applied again, also for a selection too long to fit."""
    _open_analysis(dash_duo)
    _assert_named_by_label(dash_duo, "sample-type-select", "sample-type-label")
    values = ["Cell Line", "In Vivo Tissue", "iPSC-derived", "Primary Cells"]
    dash_duo.driver.execute_script(
        "window.dash_clientside.set_props("
        "'sample-type-select', {options: arguments[0], value: arguments[0]});",
        values,
    )
    dash_duo.wait_for_text_to_equal("#sample-type-select-value-count", "4 selected")
    _assert_named_by_label(dash_duo, "sample-type-select", "sample-type-label")
    # The clear (x) icon's text must not be read as part of the selection.
    clear = dash_duo.find_element("#sample-type-select .dash-dropdown-clear")
    until(lambda: clear.get_attribute("aria-hidden") == "true", timeout=5)
