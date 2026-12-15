# Downloads page (/downloads): lists every dataset in the current release
# with its original publication, underlying variant, sample type, age and
# sample count.
#
# The table lives in content/downloads/datasets.md so it can be updated without
# touching layout code; the count line above it comes from config, so the
# Downloads, Home and About pages agree.

import logging
from pathlib import Path

import dash_bootstrap_components as dbc
from dash import dcc, html, register_page

from components.footer import footer
from components.page_header import create_page_header
from config import DATASET_COUNT, SAMPLE_COUNT, VERSION

register_page(
    __name__,
    path="/downloads",
    name="Downloads",
    title="Downloads | PKD RRC DataHub",
)

log = logging.getLogger(__name__)

CONTENT_DIR = Path(__file__).resolve().parent.parent / "content" / "downloads"
DATASETS_HEADING_ID = "downloads-datasets-heading"


def _load_markdown(slug: str) -> str:
    """Read a markdown body for the Downloads page from content/downloads/."""
    return (CONTENT_DIR / f"{slug}.md").read_text(encoding="utf-8")


def _datasets_section() -> html.Section:
    """The table of every dataset in the current release."""
    return html.Section(
        [
            html.H2("Datasets", id=DATASETS_HEADING_ID),
            html.P(
                [
                    f"Version {VERSION} contains ",
                    html.Strong(
                        f"{DATASET_COUNT} publicly available mouse and "
                        "human bulk RNA-seq datasets"
                    ),
                    f" ({SAMPLE_COUNT} samples) from the National Center for "
                    "Biotechnology Information (NCBI) Sequence Read "
                    "Archive (SRA). Each dataset is identified by its "
                    "BioProject accession.",
                ]
            ),
            # The table is wider than a phone screen; it scrolls sideways
            # inside this box, which keyboard users can focus and scroll
            # (WCAG 1.4.10 allows two-direction scrolling for data tables).
            html.Div(
                dcc.Markdown(
                    _load_markdown("datasets"), className="downloads-markdown"
                ),
                className="table-scroll downloads-datasets-table",
                tabIndex="0",
                role="region",
                **{"aria-label": "Dataset table, scrolls horizontally"},
            ),
        ],
        className="section-card downloads-datasets",
        **{"aria-labelledby": DATASETS_HEADING_ID},
    )


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

layout = html.Div(
    [
        html.Div(
            create_page_header(
                title="Dataset Library",
                description="Browse and explore all available PKD research datasets.",
            ),
            className="downloads-header-wrapper",
        ),
        # Main page content - contained
        dbc.Container(
            [_datasets_section()],
            fluid=True,
            className="downloads-content",
        ),
        # Footer
        footer(),
    ],
    className="downloads-page",
)
