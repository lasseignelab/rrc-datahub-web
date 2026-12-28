"""
DataHub tool definitions shared by the website's data chat and the MCP server.

Each tool has a name, a description written for an AI model, a JSON Schema
for its arguments and the Python function that runs it (most are read-only
queries in db/chat_tools.py). Nothing here is specific to one model
provider: components/chat_assistant.py turns TOOL_SPECS into OpenAI function
tools, and mcp_server/server.py serves them over the Model Context Protocol,
so a tool added or changed here changes both.

DATA_GUIDE is the guidance about the data that every model using the tools
needs (the website adds it to its system prompt; the MCP server sends it as
its instructions). Website-only rules, such as how answers are formatted on
the page, stay in components/chat_assistant.py.

run_tool() is the one way to call a tool: it validates the arguments
against the tool's schema and turns bad arguments into an error result the
model can read and correct, instead of raising.
"""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from jsonschema import Draft202012Validator

from db import chat_tools

logger = logging.getLogger(__name__)

# Most genes one Analysis link selects; matches the heatmap's limit
# (pages/analysis._MAX_HEATMAP_GENES), beyond which it shows no plot.
MAX_LINK_GENES = 50

# Must match the whitelist in db/chat_tools.SAMPLE_FIELDS (a test checks).
SAMPLE_FIELD_NAMES = (
    "scientific_name",
    "sample_type",
    "sex",
    "underlying_variant",
    "genotype",
    "strain",
    "tissue",
    "source_name",
    "age",
    "treatment",
    "treatment_group",
    "library_layout",
    "platform",
)

DATA_GUIDE = """\
Use the tools for every factual claim about the data; if the tools cannot \
answer a question, say so plainly rather than guessing.

About the data:
- Each dataset is a GEO BioProject (e.g. PRJNA285844); each sample is one \
biological sample (runs of the same sample are already combined).
- Each dataset was reprocessed with the same pipeline for the DataHub, so \
expression values are more comparable across datasets.
- Metadata values are often "Not provided" or "Not applicable". Values are \
not fully standardized (e.g. "kidney" vs "whole kidney"), so call \
list_field_values to see the real values before filtering on a field.
- Ages are stored as text (the "age" field) and as a range in days; use \
min_age_days/max_age_days to filter by age.
- Expression is reported in TPM (transcripts per million) from salmon.
- underlying_variant is the PKD gene a sample's model carries (e.g. Pkd1, \
Pkd2, Pkhd1), not the genes that were measured. Every dataset measured \
expression of all genes.

Questions that name a gene (e.g. "datasets for studying CFTR"):
- Unless the user clearly asks about mutant, knockout or disease-model \
samples, the question is about expression: call gene_expression_summary \
first.
- In the same turn, call list_field_values for underlying_variant (and \
genotype when useful) to see whether the gene is also a model's variant; \
if it is, report those datasets too.
- If one of these comes back empty, answer from the other. Do not report \
that a gene is missing from underlying_variant as the answer, and do not \
offer the expression check as a follow-up: do it.

When an answer names datasets or genes, end it with a link to the DataHub's \
Analysis page. Always get the link from analysis_link and never write an \
Analysis URL yourself: use the url exactly as analysis_link returns it. Pass \
analysis_link the datasets your answer names (most relevant first), the \
genes the answer is about, and the scientific_name, sex, \
underlying_variant, sample_type and age filters you searched with, so the \
Analysis page opens with the same dataset filters selected. One gene opens \
a violin plot; several genes open one heatmap that compares them, so pass \
every gene the answer compares or lists, not just the first.

Write for researchers, not programmers: never show field, tool or \
parameter names (e.g. underlying_variant, scientific_name, \
gene_expression_summary) in an answer. Use plain words instead, e.g. \
"PKD model gene" or "disease variant" for underlying_variant, "species" \
for scientific_name, "sample type", "treatment group", "sequencing \
platform".\
"""


def build_analysis_link(
    datasets: list[str],
    genes: list[str] | None = None,
    scientific_name: list[str] | None = None,
    sex: list[str] | None = None,
    underlying_variant: list[str] | None = None,
    sample_type: list[str] | None = None,
    min_age_days: float | None = None,
    max_age_days: float | None = None,
) -> str:
    """Return a relative /analysis URL that opens with the given dataset limit,
    genes and dataset filters. pages/analysis.py parses these parameters
    (_parse_url_filters, _url_gene_candidates); the parameter names must stay
    in step with it.

    Several genes go in one comma-separated ?gene= parameter, which the
    Analysis page opens as a heatmap; one gene opens a violin plot. Names
    are deduplicated ignoring case and capped at MAX_LINK_GENES.

    Built here, not by the model, so values with spaces or symbols are
    always URL-encoded and the Markdown link cannot break.
    """
    params: list[tuple[str, str]] = []
    gene_names: dict[str, str] = {}
    for name in genes or []:
        if name and name.strip():
            gene_names.setdefault(name.strip().lower(), name.strip())
    if gene_names:
        params.append(("gene", ",".join(list(gene_names.values())[:MAX_LINK_GENES])))
    accessions = [d.strip().upper() for d in datasets if d and d.strip()]
    if accessions:
        params.append(("datasets", ",".join(dict.fromkeys(accessions))))
    for name, values in (
        ("scientific_name", scientific_name),
        ("sex", sex),
        ("underlying_variant", underlying_variant),
        ("sample_type", sample_type),
    ):
        cleaned = [value.strip() for value in values or [] if value.strip()]
        params.extend((name, value) for value in cleaned)
    for name, number in (
        ("min_age_days", min_age_days),
        ("max_age_days", max_age_days),
    ):
        if number is not None:
            params.append((name, f"{float(number):g}"))
    return "/analysis?" + urlencode(params) if params else "/analysis"


# Dataset filters an Analysis link can carry (see build_analysis_link).
LINK_LIST_FILTERS = ("scientific_name", "sex", "underlying_variant", "sample_type")


def filters_hiding_datasets(arguments: Mapping[str, Any]) -> list[str]:
    """Return the link filters that would hide one of the link's datasets.

    The Analysis page shows a dataset only if one of its samples matches
    every filter, so a filter the named datasets do not match (e.g. a mouse
    species filter with a human dataset) opened the page with an empty
    dataset table. A filter is dropped if some named dataset has no sample
    matching it; if the rest still hide a dataset together, all are dropped.
    """
    datasets = [d for d in arguments.get("datasets") or [] if d and d.strip()]
    filters = {
        name: arguments[name] for name in LINK_LIST_FILTERS if arguments.get(name)
    }
    ages = {
        name: arguments[name]
        for name in ("min_age_days", "max_age_days")
        if arguments.get(name) is not None
    }
    if not datasets or not (filters or ages):
        return []
    wanted = {d.strip().upper() for d in datasets}

    def shows_all(link_filters: dict, link_ages: dict) -> bool:
        found = chat_tools.datasets_with_matching_samples(
            datasets, link_filters, **link_ages
        )
        return found >= wanted

    if shows_all(filters, ages):
        return []
    hiding = [name for name in filters if not shows_all({name: filters[name]}, {})]
    if ages and not shows_all({}, ages):
        hiding.extend(ages)
    kept_filters = {k: v for k, v in filters.items() if k not in hiding}
    kept_ages = {k: v for k, v in ages.items() if k not in hiding}
    if (kept_filters or kept_ages) and not shows_all(kept_filters, kept_ages):
        hiding.extend([*kept_filters, *kept_ages])
    return hiding


def analysis_link(*, site_url: str = "", **arguments) -> dict:
    """Tool function: return the Analysis page URL as a JSON-ready dict.

    Filters that would hide the answer's datasets are left out of the link,
    and the result says which, so the answer does not claim them. With a
    site_url (the MCP server passes the public site's address) the url is
    absolute; without one it is relative, for links shown on the site itself.
    """
    dropped = filters_hiding_datasets(arguments)
    url = site_url.rstrip("/") + build_analysis_link(
        **{key: value for key, value in arguments.items() if key not in dropped}
    )
    if not dropped:
        return {"url": url}
    logger.info("Analysis link dropped filters %s for %s", dropped, arguments)
    return {
        "url": url,
        "note": "Left out these filters because some of the datasets have no "
        f"samples matching them: {', '.join(dropped)}. Do not describe the "
        "link as filtered by them.",
    }


@dataclass(frozen=True)
class ToolSpec:
    """One tool: what a model sees (name, title, description, input_schema)
    and the function run_tool() calls with the validated arguments."""

    name: str
    title: str
    description: str
    input_schema: dict[str, Any]
    function: Callable[..., dict]
    # True if the function takes site_url (only analysis_link does).
    takes_site_url: bool = False


def _object_schema(properties: dict, required=()) -> dict[str, Any]:
    """Return a closed JSON Schema object with these properties."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


_FIELD_SCHEMA = {"type": "string", "enum": list(SAMPLE_FIELD_NAMES)}
FILTERS_SCHEMA = {
    "type": "object",
    "description": (
        "Map of sample field name to the exact value to match "
        '(case-insensitive), e.g. {"sex": "female", "tissue": "kidney"}. '
        "Field names are the same as for list_field_values."
    ),
    "properties": {name: {"type": "string"} for name in SAMPLE_FIELD_NAMES},
    "additionalProperties": False,
}
_VALUE_LIST_SCHEMA = {"type": "array", "items": {"type": "string"}}

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="list_field_values",
        title="List field values",
        description="List the distinct values of one sample metadata field, "
        "with counts. Call this before filtering on a field, because values "
        "are not standardized across datasets.",
        input_schema=_object_schema({"field": _FIELD_SCHEMA}, required=["field"]),
        function=chat_tools.list_field_values,
    ),
    ToolSpec(
        name="find_datasets",
        title="Find datasets",
        description="Find datasets that have samples matching all the given "
        "filters. Returns each matching BioProject with its count of "
        "matching samples. Filters match sample metadata only; to find "
        "datasets by a gene's expression use gene_expression_summary.",
        input_schema=_object_schema(
            {
                "filters": FILTERS_SCHEMA,
                "min_age_days": {
                    "type": "number",
                    "description": "Keep samples whose age range reaches at "
                    "least this many days.",
                },
                "max_age_days": {
                    "type": "number",
                    "description": "Keep samples whose age range starts at or "
                    "below this many days.",
                },
            }
        ),
        function=chat_tools.find_datasets,
    ),
    ToolSpec(
        name="describe_dataset",
        title="Describe a dataset",
        description="Describe one dataset: total samples and value counts "
        "for each field.",
        input_schema=_object_schema(
            {
                "bioproject": {
                    "type": "string",
                    "description": "The dataset's BioProject accession, "
                    "e.g. PRJNA285844.",
                }
            },
            required=["bioproject"],
        ),
        function=chat_tools.describe_dataset,
    ),
    ToolSpec(
        name="gene_expression_summary",
        title="Summarize gene expression",
        description="Summarize a gene's expression (TPM) per dataset and "
        "sample group. Returns sample count, mean, median, min and max TPM "
        "for each dataset/group pair. Gene names are matched "
        "case-insensitively with typo tolerance, so human (VCAM1) and mouse "
        "(Vcam1) spellings are both included; each group names the spelling "
        "it came from.",
        input_schema=_object_schema(
            {
                "gene": {"type": "string", "description": "Gene symbol, e.g. Pkd1."},
                "group_by": {
                    **_FIELD_SCHEMA,
                    "description": "Sample field to split each dataset's "
                    "samples by (default genotype).",
                },
                "bioproject": {
                    "type": "string",
                    "description": "Limit to one dataset's BioProject accession.",
                },
                "filters": FILTERS_SCHEMA,
            },
            required=["gene"],
        ),
        function=chat_tools.gene_expression_summary,
    ),
    ToolSpec(
        name="analysis_link",
        title="Link to the Analysis page",
        description="Build the link to the DataHub's Analysis page for an "
        "answer. It opens with its dataset table limited to `datasets`, the "
        "first of them selected for plotting, `genes` selected (one gene: "
        "violin plot; several: a heatmap comparing them), and its dataset "
        "filters set to the values given here. Only these filters exist on "
        "the Analysis page; leave out others (e.g. genotype or tissue). Use "
        "exact values as returned by list_field_values. Filters that some of "
        "the datasets have no samples for are left out, since they would "
        "hide those datasets; the result's note names them.",
        input_schema=_object_schema(
            {
                "datasets": {
                    **_VALUE_LIST_SCHEMA,
                    "description": "BioProject accessions the answer names, "
                    "most relevant first.",
                },
                "genes": {
                    **_VALUE_LIST_SCHEMA,
                    "description": "Gene symbols to plot: every gene the "
                    "answer is about, most relevant first (at most "
                    f"{MAX_LINK_GENES}).",
                },
                "scientific_name": {
                    **_VALUE_LIST_SCHEMA,
                    "description": "Species values to select, "
                    'e.g. ["Mus musculus"].',
                },
                "sex": {**_VALUE_LIST_SCHEMA, "description": "Sex values to select."},
                "underlying_variant": {
                    **_VALUE_LIST_SCHEMA,
                    "description": "Underlying variant values to select.",
                },
                "sample_type": {
                    **_VALUE_LIST_SCHEMA,
                    "description": "Sample type values to select.",
                },
                "min_age_days": {
                    "type": "number",
                    "description": "Lower bound of the age filter, in days.",
                },
                "max_age_days": {
                    "type": "number",
                    "description": "Upper bound of the age filter, in days.",
                },
            },
            required=["datasets"],
        ),
        function=analysis_link,
        takes_site_url=True,
    ),
)

TOOLS_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}

# Checked once at import: a broken schema fails the tests, not a user's call.
for _spec in TOOL_SPECS:
    Draft202012Validator.check_schema(_spec.input_schema)
_VALIDATORS = {
    spec.name: Draft202012Validator(spec.input_schema) for spec in TOOL_SPECS
}


def _without_nulls(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Drop null arguments, and null values inside a filters map.

    Models often send explicit nulls for optional arguments; the Python
    defaults already mean "not given", and the schemas don't allow null.
    """
    cleaned = {}
    for key, value in arguments.items():
        if value is None:
            continue
        if key == "filters" and isinstance(value, Mapping):
            value = {name: item for name, item in value.items() if item is not None}
        cleaned[key] = value
    return cleaned


def run_tool(name: str, arguments: Any, *, site_url: str = "") -> dict:
    """Run one tool with arguments from a model; return its JSON-ready result.

    Unknown tools and arguments that don't match the tool's schema come
    back as {"error": ...} so the model can correct itself, as do the
    ValueError/TypeError the query functions raise for bad values (e.g. an
    unknown gene). site_url is passed to tools that build links.
    """
    spec = TOOLS_BY_NAME.get(name)
    if spec is None:
        return {"error": f"Unknown tool '{name}'."}
    if not isinstance(arguments, Mapping):
        return {"error": "Tool arguments must be a JSON object."}
    arguments = _without_nulls(arguments)
    problems = sorted(
        _VALIDATORS[name].iter_errors(arguments), key=lambda error: error.json_path
    )
    if problems:
        details = "; ".join(
            f"{problem.json_path}: {problem.message}" for problem in problems[:3]
        )
        return {"error": f"Invalid arguments for {name}: {details}"}
    extra = {"site_url": site_url} if spec.takes_site_url else {}
    try:
        return spec.function(**arguments, **extra)
    except (ValueError, TypeError) as error:
        return {"error": str(error)}
