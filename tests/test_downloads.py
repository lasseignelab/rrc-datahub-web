"""Tests for the Downloads page (/downloads): heading structure, the dataset table
and its accessible scroll region."""

from dash import dcc, html

from app import app
from config import DATASET_COUNT, SAMPLE_COUNT
from pages import downloads


def find_all(node, component_type):
    """Recursively collect every component of component_type under node."""
    found = []
    if isinstance(node, component_type):
        found.append(node)
    children = getattr(node, "children", None)
    if children is None:
        return found
    if not isinstance(children, list):
        children = [children]
    for child in children:
        found.extend(find_all(child, component_type))
    return found


def test_layout_has_one_h1_then_h2():
    """One H1 (the page header) followed by the Datasets H2."""
    assert [h1.children for h1 in find_all(downloads.layout, html.H1)] == [
        "Dataset Library"
    ]
    assert "Datasets" in [h2.children for h2 in find_all(downloads.layout, html.H2)]


def test_dataset_table_lists_every_dataset():
    """The markdown table has one BioProject link per dataset in config."""
    table = downloads._load_markdown("datasets")
    rows = [line for line in table.splitlines() if line.startswith("| [PRJNA")]
    assert len(rows) == DATASET_COUNT
    # It sits under the page's H2, so it must not add headings of its own.
    assert not [line for line in table.splitlines() if line.startswith("#")]


def test_dataset_table_samples_add_up_to_sample_count():
    """The Samples (n) column agrees with the total shown above the table."""
    table = downloads._load_markdown("datasets")
    rows = [line for line in table.splitlines() if line.startswith("| [PRJNA")]
    counts = [int(row.strip("| ").split("|")[-1]) for row in rows]
    assert sum(counts) == SAMPLE_COUNT


def test_table_scroll_region_is_focusable_and_labelled():
    """The wide table scrolls inside a region keyboard users can reach."""
    regions = [
        div
        for div in find_all(downloads.layout, html.Div)
        if "table-scroll" in (getattr(div, "className", None) or "")
    ]
    assert len(regions) == 1
    region = regions[0]
    assert region.tabIndex == "0"
    assert region.role == "region"
    assert "Dataset table" in getattr(region, "aria-label")
    assert find_all(region, dcc.Markdown)


def test_downloads_page_renders_table(dash_duo):
    """The table renders in the browser with a header row and every dataset."""
    dash_duo.start_server(app)
    dash_duo.driver.get(dash_duo.server_url + "/downloads")
    dash_duo.wait_for_element(".downloads-datasets-table table")
    assert dash_duo.find_element("h1").text == "Dataset Library"
    headers = [th.text for th in dash_duo.find_elements(".downloads-datasets-table th")]
    assert headers[0] == "BioProject"
    rows = dash_duo.find_elements(".downloads-datasets-table tbody tr")
    assert len(rows) == DATASET_COUNT


def test_description_does_not_mention_future_filters():
    """Filters and search aren't built yet, so the header doesn't promise them."""
    descriptions = [
        p.children
        for p in find_all(downloads.layout, html.P)
        if getattr(p, "className", None) == "page-header-description"
    ]
    assert descriptions == ["Browse and explore all available PKD research datasets."]
