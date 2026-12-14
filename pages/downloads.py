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
import re  

from dash import (
    ALL,
    Input,
    Output,
    State,
    callback,
    ctx,
    dcc,
    html,
    register_page,
)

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


def _clean_markdown_cell(value: str) -> str:
    """Remove Markdown formatting and return plain cell text."""
    value = re.sub(r"\\([^\w\s])", r"\1", value)
    value = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", value)
    return value.strip()


def _load_dataset_records() -> list[dict]:
    """Parse the datasets Markdown table into structured records."""
    markdown = _load_markdown("datasets")

    table_lines = [
        line.strip().replace(r"\|", "|")
        for line in markdown.splitlines()
        if line.strip().replace(r"\|", "|").startswith("|")
    ]

    if len(table_lines) < 3:
        raise ValueError("The datasets Markdown table is missing or empty.")

    records = []

    for line in table_lines[2:]:
        cells = [
            cell.strip()
            for cell in line.strip("|").split("|")
        ]

        if len(cells) != 7:
            raise ValueError(
                f"Expected 7 columns in dataset row, found {len(cells)}."
            )

        project_cell = re.sub(
            r"\\([^\w\s])", r"\1", cells[0]
        )

        project_link = re.fullmatch(
            r"\[([^\]]+)\]\((https?://[^)]+)\)",
            project_cell,
        )

        if not project_link:
            raise ValueError(
                f"Invalid BioProject link in dataset row: {cells[0]}"
            )

        records.append(
            {
                "bioproject": project_link.group(1),
                "bioproject_url": project_link.group(2),
                "organism": _clean_markdown_cell(cells[1]),
                "publication": _clean_markdown_cell(cells[2]),
                "variant": _clean_markdown_cell(cells[3]),
                "sample_type": _clean_markdown_cell(cells[4]),
                "age": _clean_markdown_cell(cells[5]),
                "samples": int(_clean_markdown_cell(cells[6])),
            }
        )

    return records

DATASET_RECORDS = _load_dataset_records()

log.info(
    "Loaded %d datasets containing %d samples.",
    len(DATASET_RECORDS),
    sum(record["samples"] for record in DATASET_RECORDS),
)


def _create_dataset_rows(records: list[dict]) -> list:
    """Create table rows from the supplied dataset records."""
    if not records:
        return [
            html.Tr(
                html.Td(
                    "No datasets match your search.",
                    colSpan=7,
                    className="text-center text-muted py-4",
                )
            )
        ]

    return [
        html.Tr(
            [
                html.Td(
                    html.A(
                        record["bioproject"],
                        href=record["bioproject_url"],
                    )
                ),
                html.Td(record["organism"]),
                html.Td(record["publication"]),
                html.Td(record["variant"]),
                html.Td(record["sample_type"]),
                html.Td(record["age"]),
                html.Td(str(record["samples"])),
            ]
        )
        for record in records
    ]
    

SORTABLE_COLUMNS = [
    ("bioproject", "BioProject"),
    ("organism", "Organism"),
    ("publication", "Original publication"),
    ("variant", "Underlying variant"),
    ("sample_type", "Sample type"),
    ("age", "Age"),
    ("samples", "Samples (n)"),
]

PAGE_SIZE = 10

def _age_sort_key(value: str) -> tuple:
    """Sort postnatal ages and culture ages meaningfully."""
    value = value.strip()
    numbers = [int(number) for number in re.findall(r"\d+", value)]

    if value.casefold() == "not provided":
        return (2, float("inf"))

    postnatal_ages = re.findall(
        r"\bP(\d+)", value, flags=re.IGNORECASE
    )

    if postnatal_ages:
        return (0, min(map(int, postnatal_ages)))

    if numbers:
        multiplier = 7 if "week" in value.casefold() else 1
        return (1, min(numbers) * multiplier)

    return (1, float("inf"))


def _dataset_sort_key(record: dict, column: str):
    """Return the appropriate sort key for a dataset column."""
    value = record[column]

    if column == "samples":
        return int(value)

    if column == "age":
        return _age_sort_key(value)

    return str(value).casefold()


def _sort_dataset_records(
    records: list[dict],
    sort_state: dict,
) -> list[dict]:
    """Sort records while keeping unavailable values at the bottom."""
    column = sort_state.get("column")

    if not column:
        return records

    direction = sort_state.get("direction", "asc")

    available = [
        record
        for record in records
        if str(record[column]).casefold() != "not provided"
    ]

    unavailable = [
        record
        for record in records
        if str(record[column]).casefold() == "not provided"
    ]

    available.sort(
        key=lambda record: _dataset_sort_key(record, column),
        reverse=direction == "desc",
    )

    return available + unavailable


def _create_sort_headers() -> html.Tr:
    """Create clickable headers for sorting dataset columns."""
    return html.Tr(
        [
            html.Th(
                html.Button(
                    [
                        html.Span(label),
                        html.Span(
                            "↕",
                            id=f"downloads-sort-indicator-{column}",
                            className="downloads-sort-indicator",
                            **{"aria-hidden": "true"},
                        ),
                    ],
                    id={
                        "type": "downloads-sort",
                        "column": column,
                    },
                    n_clicks=0,
                    type="button",
                    className="downloads-sort-button",
                    **{"aria-label": f"Sort by {label}"},
                )
            )
            for column, label in SORTABLE_COLUMNS
        ]
    )


def _create_dataset_table():
    """Create the sortable dataset table."""
    return html.Div(
        html.Table(
            [
                html.Thead(_create_sort_headers()),
                html.Tbody(
                    _create_dataset_rows(DATASET_RECORDS),
                    id="downloads-table-body",
                ),
            ]
        ),
        className="downloads-markdown",
    )



def _load_dataset_notes() -> str:
    """Load the explanatory notes below the Markdown dataset table."""
    lines = _load_markdown("datasets").splitlines()

    table_indexes = [
        index
        for index, line in enumerate(lines)
        if line.strip().replace(r"\|", "|").startswith("|")
    ]

    if not table_indexes:
        return ""

    return "\n".join(lines[table_indexes[-1] + 1:]).strip()


def _create_pagination_controls(
    total_records: int,
    current_page: int,
) -> html.Div:
    """Create Previous, numbered-page, and Next controls."""
    total_pages = max(1, (total_records + PAGE_SIZE - 1) // PAGE_SIZE)

    buttons = [
        html.Button(
            "‹ Previous",
            id="downloads-prev-page",
            n_clicks=0,
            type="button",
            disabled=current_page <= 1,
            className="downloads-page-button downloads-page-nav",
            **{"aria-label": "Previous page"},
        )
    ]

    for page in range(1, total_pages + 1):
        buttons.append(
            html.Button(
                str(page),
                id={"type": "downloads-page", "page": page},
                n_clicks=0,
                type="button",
                className=(
                    "downloads-page-button downloads-page-number"
                    + (" active" if page == current_page else "")
                ),
                **{"aria-label": f"Page {page}"},
                **({"aria-current": "page"} if page == current_page else {}),
            )
        )

    buttons.append(
        html.Button(
            "Next ›",
            id="downloads-next-page",
            n_clicks=0,
            type="button",
            disabled=current_page >= total_pages or total_records == 0,
            className="downloads-page-button downloads-page-nav",
            **{"aria-label": "Next page"},
        )
    )

    return html.Div(
        buttons,
        className="downloads-pagination",
    )


def _datasets_section() -> html.Div:
    """Render the dataset information banner and searchable table."""
    
    info_banner = html.Div(
        [
            html.Div(
                html.I(
                    className="bi bi-info-circle",
                    **{"aria-hidden": "true"},
                ),
                className="downloads-info-icon",
            ),
            html.Div(className="downloads-info-divider"),
            html.Div(
                [
                    html.H2(
                        "Dataset Information",
                        id=DATASETS_HEADING_ID,
                        className="downloads-info-title",
                    ),
                    html.P(
                        [
                            "This release includes ",
                            html.Strong(
                                f"{DATASET_COUNT} publicly available "
                                "mouse and human bulk RNA-seq datasets"
                            ),
                            f" ({SAMPLE_COUNT} samples) from the NCBI "
                            "Sequence Read Archive (SRA). Each dataset "
                            "is identified by its BioProject accession.",
                        ],
                        className="downloads-info-description",
                    ),
                ],
                className="downloads-info-content",
            ),
            html.Span(
                f"Version {VERSION}",
                className="downloads-version-badge",
            ),
        ],
        className="downloads-info-banner",
        role="note",
    )

    table_content = [
        dcc.Store(
            id="downloads-sort-state",
            data={
                "column": None,
                "direction": "asc",
            },
        ),
        
        dcc.Store(
            id="downloads-page-state",
            data={"page": 1},
        ),
        # Dataset Information banner INSIDE the table card
        info_banner,

        # Search bar
        html.Div(
            [
                html.Div(
                    [
                        html.I(
                            className="bi bi-search downloads-search-icon",
                            **{"aria-hidden": "true"},
                        ),
                        dcc.Input(
                            id="downloads-search",
                            type="search",
                            placeholder=(
                                "Search BioProject, publication, "
                                "organism, variant..."
                            ),
                            value="",
                            debounce=False,
                            className="form-control downloads-search-input",
                        ),
                    ],
                    className="downloads-search-control",
                ),
            ],
            className="downloads-table-toolbar",
        ),

        # Dataset table
        html.Div(
            _create_dataset_table(),
            className="table-scroll downloads-datasets-table",
            tabIndex="0",
            role="region",
            **{"aria-label": "Dataset table, scrolls horizontally"},
        ),

        # Result count
        html.Div(
            [
                html.P(
                    f"Showing 1–{min(PAGE_SIZE, len(DATASET_RECORDS))} "
                    f"of {len(DATASET_RECORDS)} datasets",
                    id="downloads-result-count",
                    className="downloads-result-count",
                    **{"aria-live": "polite"},
                ),
                html.Div(
                    _create_pagination_controls(
                        len(DATASET_RECORDS),
                        current_page=1,
                    ),
                    id="downloads-pagination-controls",
                ),
            ],
            className="downloads-table-footer",
        ),
    ]

    return html.Section(
        table_content,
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

# ---------------------------------------------------------------------------
# Callback functions
# ---------------------------------------------------------------------------

@callback(
    Output("downloads-table-body", "children"),
    Output("downloads-result-count", "children"),
    Output("downloads-pagination-controls", "children"),
    Output("downloads-page-state", "data"),
    Input("downloads-search", "value"),
    Input("downloads-sort-state", "data"),
    Input(
        {"type": "downloads-page", "page": ALL},
        "n_clicks",
    ),
    Input("downloads-prev-page", "n_clicks"),
    Input("downloads-next-page", "n_clicks"),
    State("downloads-page-state", "data"),
)
def search_downloads(
    search_value,
    sort_state,
    _page_clicks,
    _prev_clicks,
    _next_clicks,
    page_state,
):
    """Search, sort, and paginate dataset records."""
    query = (search_value or "").strip().casefold()

    # 1. Search
    if query:
        searchable_fields = [
            "bioproject",
            "organism",
            "publication",
            "variant",
            "sample_type",
            "age",
            "samples",
        ]

        filtered_records = [
            record
            for record in DATASET_RECORDS
            if any(
                query in str(record[field]).casefold()
                for field in searchable_fields
            )
        ]
    else:
        filtered_records = DATASET_RECORDS.copy()

    # 2. Sort
    filtered_records = _sort_dataset_records(
        filtered_records,
        sort_state or {},
    )

    # 3. Determine the current page
    total_records = len(filtered_records)
    total_pages = max(
        1,
        (total_records + PAGE_SIZE - 1) // PAGE_SIZE,
    )

    current_page = (page_state or {}).get("page", 1)
    triggered_id = ctx.triggered_id

    if isinstance(triggered_id, dict):
        if triggered_id.get("type") == "downloads-page":
            current_page = triggered_id["page"]

    elif triggered_id == "downloads-prev-page":
        current_page -= 1

    elif triggered_id == "downloads-next-page":
        current_page += 1

    elif triggered_id in ("downloads-search", "downloads-sort-state"):
        current_page = 1

    current_page = max(1, min(current_page, total_pages))

    # 4. Display only the records for the current page
    start_index = (current_page - 1) * PAGE_SIZE
    page_records = filtered_records[
        start_index:start_index + PAGE_SIZE
    ]

    # 5. Update the result count
    if total_records:
        first_record = start_index + 1
        last_record = start_index + len(page_records)
        result_text = (
            f"Showing {first_record}–{last_record} "
            f"of {total_records} datasets"
        )
    else:
        result_text = "No matching datasets found."

    # 6. Return updated table, count, pagination, and page state
    return (
        _create_dataset_rows(page_records),
        result_text,
        _create_pagination_controls(
            total_records,
            current_page,
        ),
        {"page": current_page},
    )


# ---------------------------------------------------------------------------

@callback(
    Output("downloads-sort-state", "data"),
    Input(
        {"type": "downloads-sort", "column": ALL},
        "n_clicks",
    ),
    State("downloads-sort-state", "data"),
    prevent_initial_call=True,
)
def update_download_sort(_clicks, current_sort):
    """Toggle the selected column between ascending and descending."""
    triggered_id = ctx.triggered_id

    if not isinstance(triggered_id, dict):
        return current_sort

    clicked_column = triggered_id["column"]

    if (
        current_sort
        and current_sort.get("column") == clicked_column
    ):
        direction = (
            "desc"
            if current_sort.get("direction") == "asc"
            else "asc"
        )
    else:
        direction = "asc"

    return {
        "column": clicked_column,
        "direction": direction,
    }

# ---------------------------------------------------------------------------

@callback(
    *[
        Output(
            f"downloads-sort-indicator-{column}",
            "children",
        )
        for column, _ in SORTABLE_COLUMNS
    ],
    Input("downloads-sort-state", "data"),
)
def update_sort_indicators(sort_state):
    """Show the active sorting direction in the table headings."""
    sort_state = sort_state or {}

    return tuple(
        (
            "↑"
            if sort_state.get("direction") == "asc"
            else "↓"
        )
        if sort_state.get("column") == column
        else "↕"
        for column, _ in SORTABLE_COLUMNS
    )


