import dash_bootstrap_components as dbc
from dash import Dash, html, page_container

from components.analytics import build_index_string
from components.navbar import navbar

app = Dash(
    __name__,
    use_pages=True,
    external_stylesheets=[
        dbc.themes.FLATLY,
        (
            "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/"
            "font/bootstrap-icons.min.css"
        ),
    ],
)

# Page template with lang="en"; adds the Google Analytics tag only on the
# production Render deploy (see components/analytics.py).
app.index_string = build_index_string()

app.layout = html.Div(
    [
        # Focused by assets/page_focus.js after a link opens a page, so
        # the next Tab reaches the skip link. Not a tab stop itself.
        html.Div(id="page-top", tabIndex=-1, className="visually-hidden"),
        html.A("Skip to main content", href="#main-content", className="skip-nav"),
        navbar(),
        html.Main(page_container, id="main-content"),
    ]
)

# The underlying Flask app, which `gunicorn app:server` serves in production.
server = app.server

if __name__ == "__main__":
    app.run(debug=True, dev_tools_ui=False)
