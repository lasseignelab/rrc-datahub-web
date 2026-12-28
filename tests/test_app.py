"""Tests for the main Dash app layout, rendering, and gene search."""

from app import app


def test_server_is_flask_app():
    """App exposes a Flask server instance."""
    assert app.server is not None


def test_layout_contains_h1():
    """Home page layout includes exactly one H1 element."""
    from dash import html

    from pages import home

    def find_all(node, component_type):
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

    h1_elements = find_all(home.layout, html.H1)
    assert len(h1_elements) == 1
    assert h1_elements[0].children == "PKD RRC DataHub"


def test_heading_renders(dash_duo):
    """The H1 is in the page for screen readers after page load (it is
    visually hidden so the home-page chat gets the space)."""
    dash_duo.start_server(app)
    heading = dash_duo.wait_for_element("h1")
    assert heading.get_attribute("textContent") == "PKD RRC DataHub"
    assert "visually-hidden" in heading.get_attribute("class")


def test_graph_renders(dash_duo):
    """Plotly violin chart renders in the browser on the Analysis page."""
    dash_duo.start_server(app)
    dash_duo.driver.get(dash_duo.server_url + "/analysis")
    dash_duo.wait_for_element(".js-plotly-plot")


def test_lang_attribute(dash_duo):
    """HTML element has lang attribute set to 'en' (WCAG 3.1.1)."""
    dash_duo.start_server(app)
    lang = dash_duo.driver.execute_script("return document.documentElement.lang")
    assert lang == "en"


def test_exposes_flask_server_for_gunicorn():
    """`gunicorn app:server` needs a module-level `server` (the Flask app)."""
    import app as app_module

    assert app_module.server is app_module.app.server


def test_footer_sticks_to_the_bottom_of_a_short_page(dash_duo):
    """On a window taller than the page, the footer ends at the window's
    bottom edge instead of partway up, and the page doesn't scroll."""
    from dash.testing.wait import until

    dash_duo.start_server(app)
    dash_duo.driver.set_window_size(1300, 3000)
    dash_duo.wait_for_element(".info-panel")

    def footer_gap():
        return dash_duo.driver.execute_script(
            "return window.innerHeight -"
            " document.querySelector('.info-panel').getBoundingClientRect().bottom;"
        )

    until(lambda: abs(footer_gap()) < 1, timeout=5)
    assert dash_duo.driver.execute_script(
        "return document.documentElement.scrollHeight <= window.innerHeight;"
    )


def test_home_sections_have_the_page_gutter(dash_duo):
    """The Home page's chat and About cards sit 32px in from the window's
    sides, like the other pages' sections; the footer stays full width."""
    dash_duo.start_server(app)
    dash_duo.driver.set_window_size(1300, 900)
    dash_duo.wait_for_element(".about-card")
    gaps = dash_duo.driver.execute_script(
        "return ['.hero-section', '.about-card', '.info-panel'].map("
        "function (selector) {"
        "  var box = document.querySelector(selector).getBoundingClientRect();"
        "  return [box.left, document.documentElement.clientWidth - box.right];"
        "});"
    )
    hero, about, footer_panel = gaps
    assert [round(gap) for gap in hero] == [32, 32]
    assert [round(gap) for gap in about] == [32, 32]
    assert [round(gap) for gap in footer_panel] == [0, 0]
