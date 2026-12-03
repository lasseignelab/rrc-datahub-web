# Dataset Library page: lists every dataset in the current release with its
# original publication, underlying variant, sample type, age and sample count.
#
# The table lives in content/library/datasets.md so it can be updated without
# touching layout code; the count line above it comes from config, so the
# Library, Home and About pages agree.

import logging
from pathlib import Path

import dash_bootstrap_components as dbc
from dash import dcc, html, register_page

from components.footer import footer
from components.page_header import create_page_header
from config import DATASET_COUNT, SAMPLE_COUNT, VERSION

register_page(__name__, path="/library", title="Dataset Library | PKD RRC DataHub")

log = logging.getLogger(__name__)

CONTENT_DIR = Path(__file__).resolve().parent.parent / "content" / "library"
DATASETS_HEADING_ID = "library-datasets-heading"


def _load_markdown(slug: str) -> str:
    """Read a markdown body for the Library page from content/library/."""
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
                        f"{DATASET_COUNT} publicly available mouse bulk "
                        "RNA-seq datasets"
                    ),
                    f" ({SAMPLE_COUNT} samples) from the NCBI Sequence Read "
                    "Archive (SRA). Each dataset is identified by its "
                    "BioProject accession.",
                ]
            ),
            # The table is wider than a phone screen; it scrolls sideways
            # inside this box, which keyboard users can focus and scroll
            # (WCAG 1.4.10 allows two-direction scrolling for data tables).
            html.Div(
                dcc.Markdown(_load_markdown("datasets"), className="library-markdown"),
                className="table-scroll library-datasets-table",
                tabIndex="0",
                role="region",
                **{"aria-label": "Dataset table, scrolls horizontally"},
            ),
        ],
        className="section-card library-datasets",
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
                description=(
                    "Browse and explore all available PKD research datasets. "
                    "Use the filters or search bar to find datasets based on "
                    "organism, variant, sample type, and more."
                ),
            ),
            className="library-header-wrapper",
        ),
        # Main page content - contained
        dbc.Container(
            [_datasets_section()],
            fluid=True,
            className="library-content",
        ),
        # Footer
        footer(),
    ],
    className="library-page",
)
