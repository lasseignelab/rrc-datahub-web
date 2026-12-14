# Google Analytics (GA4) tag for the production site only.
#
# The tag is added to the page <head> only when all of these hold:
#   - RENDER=true             (running on Render, not a laptop)
#   - RENDER_GIT_BRANCH=main  (the production deploy, not a preview or
#                              a develop/feature deploy)
#   - GA_MEASUREMENT_ID is set to a valid GA4 ID such as "G-ABC123XYZ"
# so local runs, tests, CI and preview deploys never send analytics.

import logging
import os
import re
from collections.abc import Mapping

logger = logging.getLogger(__name__)

MEASUREMENT_ID_ENV = "GA_MEASUREMENT_ID"
PRODUCTION_BRANCH = "main"

# GA4 measurement IDs look like "G-" followed by letters and digits. The ID is
# written into a <script> tag, so anything else is rejected rather than
# escaped.
_MEASUREMENT_ID_PATTERN = re.compile(r"^G-[A-Z0-9]{4,20}$")


def measurement_id(environ: Mapping[str, str] | None = None) -> str | None:
    """Return the GA4 measurement ID if analytics should run, else None.

    Args:
        environ: Environment to read; defaults to os.environ. Passed in by
            tests so they don't have to change the real environment.
    """
    env = os.environ if environ is None else environ
    if env.get("RENDER") != "true":
        return None
    if env.get("RENDER_GIT_BRANCH") != PRODUCTION_BRANCH:
        return None
    ga_id = (env.get(MEASUREMENT_ID_ENV) or "").strip()
    if not ga_id:
        logger.warning(
            "Google Analytics is off: %s is not set on the production service.",
            MEASUREMENT_ID_ENV,
        )
        return None
    if not _MEASUREMENT_ID_PATTERN.fullmatch(ga_id):
        logger.warning(
            "Google Analytics is off: %s is not a GA4 ID (expected G-XXXXXXX).",
            MEASUREMENT_ID_ENV,
        )
        return None
    return ga_id


def analytics_head(environ: Mapping[str, str] | None = None) -> str:
    """Return the gtag.js snippet for the page <head>, or "" when disabled.

    Dash pages change the URL with the browser History API, which GA4's
    enhanced measurement (on by default) records as page views, so no
    callback is needed for navigation between pages.
    """
    ga_id = measurement_id(environ)
    if ga_id is None:
        return ""
    return (
        '<script async src="https://www.googletagmanager.com/gtag/js'
        f'?id={ga_id}"></script>\n'
        "        <script>\n"
        "            window.dataLayer = window.dataLayer || [];\n"
        "            function gtag(){dataLayer.push(arguments);}\n"
        "            gtag('js', new Date());\n"
        f"            gtag('config', '{ga_id}');\n"
        "        </script>"
    )


def build_index_string(environ: Mapping[str, str] | None = None) -> str:
    """Return the Dash index_string, with the analytics tag when enabled.

    Keeps lang="en" on <html> (WCAG 3.1.1); see AGENTS.md.
    """
    return f"""<!DOCTYPE html>
<html lang="en">
    <head>
        {{%metas%}}
        <title>{{%title%}}</title>
        {{%favicon%}}
        {{%css%}}
        {analytics_head(environ)}
    </head>
    <body>
        {{%app_entry%}}
        <footer>
            {{%config%}}
            {{%scripts%}}
            {{%renderer%}}
        </footer>
    </body>
</html>"""
