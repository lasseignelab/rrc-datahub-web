"""Tests for the site navbar (components/navbar.py): tab order and names."""

from dash import dcc, html
from dash.testing.wait import until

from app import app
from components.navbar import navbar

EXPECTED_TABS = [
    ("Home", "/"),
    ("Analysis", "/analysis"),
    ("Downloads", "/downloads"),
    ("About", "/about"),
]


def _links_in(nav, class_name):
    """(label, href) of the dcc.Links inside the element with class_name."""

    def find(node):
        if isinstance(node, html.Div) and class_name in (node.className or ""):
            return node
        children = getattr(node, "children", None) or []
        for child in children if isinstance(children, list) else [children]:
            found = find(child)
            if found is not None:
                return found
        return None

    container = find(nav)
    assert container is not None, class_name
    links = []
    for child in container.children:
        link = child
        if not isinstance(link, dcc.Link):
            # About is a split button on desktop; its first child is the link.
            link = child.children[0]
        links.append((link.children, link.href))
    return links


def test_desktop_and_mobile_tabs_are_in_order_with_new_names():
    """Home, Analysis, Downloads, About, in both menus."""
    nav = navbar()
    assert _links_in(nav, "desktop-nav-links") == EXPECTED_TABS
    assert _links_in(nav, "mobile-menu-links") == EXPECTED_TABS


def test_browser_tab_titles_match_the_new_names(dash_duo):
    """The renamed pages' browser titles use the tab names."""
    dash_duo.start_server(app)
    for path, title in (
        ("/analysis", "Analysis | PKD RRC DataHub"),
        ("/downloads", "Downloads | PKD RRC DataHub"),
    ):
        dash_duo.driver.get(dash_duo.server_url + path)
        # Dash shows "Updating..." as the title while callbacks run.
        until(lambda expected=title: dash_duo.driver.title == expected, timeout=10)
