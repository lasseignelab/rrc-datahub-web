"""Tests for the skip link (app.py, assets/page_focus.js): it is the first Tab
stop on every page, however the page was reached (WCAG 2.4.1)."""

import pytest
from dash.testing.wait import until
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

from app import app

# (page, a page to start from, text in the page's H1)
PAGES = [
    ("/", "/downloads", "PKD RRC DataHub"),
    ("/analysis", "/downloads", "Gene Expression Explorer"),
    ("/downloads", "/about", "Dataset Library"),
    ("/about", "/downloads", "About the PKD RRC DataHub"),
]


def _press(dash_duo, key):
    ActionChains(dash_duo.driver).send_keys(key).perform()


def _focused(dash_duo, attribute):
    return dash_duo.driver.switch_to.active_element.get_attribute(attribute)


def _wait_for_page(dash_duo, heading):
    until(
        lambda: dash_duo.driver.execute_script(
            "const h = document.querySelector('#main-content h1');"
            "return h && h.textContent;"
        )
        == heading,
        timeout=10,
    )


def _open(dash_duo, path):
    dash_duo.driver.set_window_size(1280, 900)
    dash_duo.driver.get(dash_duo.server_url + path)
    _wait_for_page(dash_duo, {page: h1 for page, _, h1 in PAGES}[path])


def _assert_tab_shows_skip_link(dash_duo):
    """Tab focuses the skip link, on screen, and Enter moves to the content."""
    _press(dash_duo, Keys.TAB)
    link = dash_duo.driver.switch_to.active_element
    assert link.get_attribute("class") == "skip-nav"
    assert link.rect["x"] >= 0
    _press(dash_duo, Keys.ENTER)
    until(lambda: _focused(dash_duo, "id") == "main-content", timeout=5)


@pytest.mark.parametrize("path, _start, _heading", PAGES)
def test_skip_link_is_first_on_direct_load(dash_duo, path, _start, _heading):
    """Opening the URL directly."""
    dash_duo.start_server(app)
    _open(dash_duo, path)
    _assert_tab_shows_skip_link(dash_duo)


@pytest.mark.parametrize("use_keyboard", [False, True], ids=["click", "enter"])
@pytest.mark.parametrize("path, start, heading", PAGES)
def test_skip_link_is_first_after_navbar_link(
    dash_duo, path, start, heading, use_keyboard
):
    """Opening the page from the navbar, by mouse or keyboard."""
    dash_duo.start_server(app)
    _open(dash_duo, start)
    link = dash_duo.find_element(f'.desktop-nav-links a[href="{path}"]')
    if use_keyboard:
        link.send_keys(Keys.ENTER)
    else:
        link.click()
    _wait_for_page(dash_duo, heading)
    _assert_tab_shows_skip_link(dash_duo)


@pytest.mark.parametrize("path, _start, _heading", PAGES)
def test_skip_link_is_first_after_link_to_open_page(dash_duo, path, _start, _heading):
    """Clicking the navbar link of the page that is already open."""
    dash_duo.start_server(app)
    _open(dash_duo, path)
    dash_duo.find_element(f'.desktop-nav-links a[href="{path}"]').click()
    _assert_tab_shows_skip_link(dash_duo)


def test_about_menu_link_still_focuses_its_section(dash_duo):
    """Links to a section keep their own focus target."""
    dash_duo.start_server(app)
    _open(dash_duo, "/downloads")
    dash_duo.find_element(".about-menu-toggle").click()
    anchor = "about-group-methods-and-reuse"
    dash_duo.wait_for_element(f'a[href="/about#{anchor}"]').click()
    until(lambda: _focused(dash_duo, "id") == anchor, timeout=10)
