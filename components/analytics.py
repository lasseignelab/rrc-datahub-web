# Google Analytics tag for the production site only.
#
# The tag is added to the page <head> only when all of these hold:
#   - RENDER=true             (running on Render, not a laptop)
#   - RENDER_GIT_BRANCH=main  (the production deploy, not a preview or
#                              a develop/feature deploy)
#   - GA_MEASUREMENT_ID is set to a valid ID, either
#       a Google Tag Manager container ID ("GTM-XXXXXXX"), which loads
#       whatever tags (including GA4) are configured in that container, or
#       a GA4 measurement ID ("G-XXXXXXX"), which loads GA4 directly
# so local runs, tests, CI and preview deploys never send analytics.

import logging
import os
import re
from collections.abc import Mapping

logger = logging.getLogger(__name__)

MEASUREMENT_ID_ENV = "GA_MEASUREMENT_ID"
PRODUCTION_BRANCH = "main"

# Tag Manager IDs are "GTM-" and GA4 IDs are "G-", each followed by letters
# and digits. The ID is written into a <script> tag, so anything else is
# rejected rather than escaped.
_MEASUREMENT_ID_PATTERN = re.compile(r"^(GTM|G)-[A-Z0-9]{4,20}$")


def measurement_id(environ: Mapping[str, str] | None = None) -> str | None:
    """Return the GTM or GA4 ID if analytics should run, else None.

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
            "Google Analytics is off: %s is not a GTM-XXXXXXX or G-XXXXXXX ID.",
            MEASUREMENT_ID_ENV,
        )
        return None
    return ga_id


def analytics_head(environ: Mapping[str, str] | None = None) -> str:
    """Return the tag snippet for the page <head>, or "" when disabled.

    A GTM- ID gets Google Tag Manager's standard snippet; a G- ID gets the
    GA4 gtag.js snippet. Dash pages change the URL with the browser History
    API, which GA4's enhanced measurement (on by default) records as page
    views, so no callback is needed for navigation between pages.
    """
    ga_id = measurement_id(environ)
    if ga_id is None:
        return ""
    # DATAHUB_ANALYTICS tells assets/analytics_events.js how to send the
    # site's custom events; without it those events are not sent.
    if ga_id.startswith("GTM-"):
        return (
            '<script>window.DATAHUB_ANALYTICS = "gtm";</script>\n'
            "        " + _tag_manager_snippet(ga_id)
        )
    return (
        '<script>window.DATAHUB_ANALYTICS = "gtag";</script>\n'
        '        <script async src="https://www.googletagmanager.com/gtag/js'
        f'?id={ga_id}"></script>\n'
        "        <script>\n"
        "            window.dataLayer = window.dataLayer || [];\n"
        "            function gtag(){dataLayer.push(arguments);}\n"
        "            gtag('js', new Date());\n"
        f"            gtag('config', '{ga_id}');\n"
        "        </script>"
    )


def _tag_manager_snippet(container_id: str) -> str:
    """Return Google Tag Manager's standard <head> snippet for a container.

    The "gtm.js" event it pushes is what fires the container's page-load
    triggers. The <noscript> iframe from Google's install code is left out:
    Dash needs JavaScript, so the site cannot run without it anyway.
    """
    return (
        "<script>(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':\n"
        "        new Date().getTime(),event:'gtm.js'});"
        "var f=d.getElementsByTagName(s)[0],\n"
        "        j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;"
        "j.src=\n"
        "        'https://www.googletagmanager.com/gtm.js?id='+i+dl;"
        "f.parentNode.insertBefore(j,f);\n"
        f"        }})(window,document,'script','dataLayer','{container_id}');"
        "</script>"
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
