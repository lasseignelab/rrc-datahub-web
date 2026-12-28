# Analysis page: TPM violin plot (one gene) or heatmap (several genes) driven
# by the PostgreSQL database.
# flake8: noqa: E501

import logging
import math
import re
from collections import Counter
from urllib.parse import parse_qs

import dash
import dash_bootstrap_components as dbc
import pandas as pd
import plotly.graph_objects as go
from dash import (
    Input,
    Output,
    State,
    callback,
    clientside_callback,
    ctx,
    dcc,
    html,
    no_update,
)
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from components.collapsible_section import collapsible_section
from components.footer import footer
from components.page_header import create_page_header
from components.tpm_heatmap_plotly import (
    MISSING_LABELS,
    SEX_PALETTE,
    build_expression_matrix,
    constant_genes,
    gene_stats,
    informative_annotations,
    join_and,
    ordered_palette,
    plot_tpm_heatmap_plotly,
    sample_annotations,
)
from components.tpm_violin_plot_plotly import (
    DEFAULT_COLORS,
    SUBTITLE_SEPARATOR,
    plot_tpm_violin_plotly,
    quartiles,
    stat_result,
    stat_summary,
)
from db.connection import SessionLocal
from db.models import Dataset, Gene, Run, Sample, SampleGene

# Joins the run accessions of a sample sequenced in several runs, for display
# only (the heatmap's sample labels). Not a comma, because the labels are
# shown in tables downloaded as CSV.
RUN_SEPARATOR = "; "


def _run_labels(session, sample_ids) -> dict[int, str]:
    """Return each sample's run accessions joined for display ("SRR1; SRR2")."""
    runs: dict[int, list[str]] = {}
    for sample_id, run in (
        session.query(Run.sample_id, Run.run)
        .filter(Run.sample_id.in_(set(sample_ids)))
        .order_by(Run.run)
    ):
        runs.setdefault(sample_id, []).append(run)
    return {sample_id: RUN_SEPARATOR.join(acc) for sample_id, acc in runs.items()}


dash.register_page(
    __name__,
    path="/analysis",
    name="Analysis",
    title="Analysis | PKD RRC DataHub",
)

log = logging.getLogger(__name__)

# --- Update these two values whenever a new version ships ---
VERSION = "0.1"
UPDATED = "2026-08-24"
# --------------------------------------------------------------

GITHUB_URL = "https://github.com/lasseignelab/rrc-datahub"


def logo(src, alt, extra_class=""):
    css_class = f"logo {extra_class}".strip()
    return html.Img(src=f"/assets/{src}", alt=alt, className=css_class)


_GENE_SEARCH_LIMIT = 50
# Most genes one heatmap shows; beyond this, rows get too thin to read.
_MAX_HEATMAP_GENES = 50
# Shown in place of the plot when every gene has been cleared.
_NO_GENES_MESSAGE = "Type a gene name in Gene selection to plot it."
# Shown in place of the plot when a plot filter has nothing selected.
_NO_FILTER_VALUES_MESSAGE = (
    "Select at least one group, sample type, sex, and age to plot."
)
# Graph size for the violin plot; the heatmap sets its own height.
_VIOLIN_GRAPH_STYLE = {"width": "100%", "minHeight": "450px"}
_WILDTYPE_VALUE = "wild-type"


def _get_all_scientific_names() -> list[str]:
    """Return sorted list of distinct non-null scientific_name values in the database.

    Queries the entire sample table so the checklist reflects all organisms.
    """
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.scientific_name)
            .filter(Sample.scientific_name.isnot(None))
            .distinct()
            .order_by(Sample.scientific_name)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _in_wildtype_only_dataset():
    """Return the SQL condition for samples of datasets that are all wild-type."""
    other = aliased(Sample)
    return Sample.dataset_id.not_in(
        select(other.dataset_id).where(
            or_(
                other.underlying_variant.is_(None),
                other.underlying_variant != _WILDTYPE_VALUE,
            )
        )
    )


def _variant_condition(
    underlying_variants: list[str],
    include_unknown: bool,
    include_wildtype_only: bool,
):
    """Return the SQL condition for samples matching the variant filter.

    Wild-type is not a variant, so wild-type samples match only through
    include_wildtype_only, and only in datasets that are all wild-type:
    wild-type controls must not make every dataset match.
    """
    conditions = [Sample.underlying_variant.in_(underlying_variants)]
    if include_wildtype_only:
        conditions.append(_in_wildtype_only_dataset())
    if include_unknown:
        conditions += [
            Sample.underlying_variant.is_(None),
            Sample.underlying_variant.in_(["Not provided", "Not applicable"]),
        ]
    return or_(*conditions)


def _get_all_underlying_variants() -> list[str]:
    """Return sorted list of distinct known underlying_variant values.

    Excludes null, Not provided, and Not applicable; those are handled by
    include_unknown_variant. Excludes wild-type, which is not a variant;
    include_wildtype_only handles datasets with only wild-type samples.

    Queries the entire sample table so the checklist reflects all variants.
    """
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.underlying_variant)
            .filter(
                Sample.underlying_variant.isnot(None),
                Sample.underlying_variant != "Not provided",
                Sample.underlying_variant != "Not applicable",
                Sample.underlying_variant != _WILDTYPE_VALUE,
            )
            .distinct()
            .order_by(Sample.underlying_variant)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _get_all_sample_types() -> list[str]:
    """Return sorted list of distinct non-null sample_type values across all datasets.

    Used only during pre-load; subsequent narrowing is done via callbacks.
    """
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.sample_type)
            .filter(Sample.sample_type.isnot(None))
            .distinct()
            .order_by(Sample.sample_type)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _get_all_sexes() -> list[str]:
    """Return sorted list of distinct known sex values, excluding null, Not provided,
    and Not applicable; those are handled by the include_unknown_sex filter.
    """
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.sex)
            .filter(
                Sample.sex.isnot(None),
                Sample.sex != "Not provided",
                Sample.sex != "Not applicable",
            )
            .distinct()
            .order_by(Sample.sex)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _get_age_range_bounds() -> tuple[int, int]:
    """Return the minimum and maximum age in days."""

    session = SessionLocal()
    try:
        min_val, max_val = (
            session.query(
                func.min(func.lower(Sample.age_range)),
                func.max(func.upper(Sample.age_range)),
            )
            .filter(Sample.age_range.isnot(None))
            .one()
        )

        if min_val is None or max_val is None:
            return 0, 365

        return int(min_val), int(max_val)
    finally:
        session.close()


_DAYS_PER_UNIT: dict[str, float] = {
    "days": 1.0,
    "weeks": 7.0,
    "months": 30.44,
    "years": 365.25,
}


def _to_days(value: float, unit: str) -> int:
    """Convert value in the given unit to whole days (rounded)."""
    return round(value * _DAYS_PER_UNIT.get(unit, 1.0))


def _from_days(days: int, unit: str) -> float:
    """Convert days to the given unit, rounded to 1 decimal place."""
    return round(days / _DAYS_PER_UNIT.get(unit, 1.0), 1)


def _days_to_readable(n: int) -> tuple[int, str]:
    """Convert a day count to (value, unit_singular) in the most appropriate unit.

    Thresholds: <14 days → days, <84 days → weeks, <730 days → months, else years.
    """
    if n < 14:
        return n, "day"
    if n < 84:
        return round(n / 7), "week"
    if n < 730:
        return round(n / 30.44), "month"
    return round(n / 365.25), "year"


def _plural(n: int, unit: str) -> str:
    """Return '{n} {unit}' with the unit pluralised when n != 1."""
    return f"{n} {unit if n == 1 else unit + 's'}"


def _fmt(lo: int | None, hi: int | None) -> str:
    """Format a (lower, upper) day-range pair as a human-readable string."""
    if lo is not None and hi is not None:
        if lo == hi:
            return _plural(*_days_to_readable(lo))
        lo_n, lo_u = _days_to_readable(lo)
        hi_n, hi_u = _days_to_readable(hi)
        if lo_u == hi_u:
            return f"{lo_n}–{hi_n} {hi_u if hi_n == 1 else hi_u + 's'}"
        return f"{_plural(lo_n, lo_u)}–{_plural(hi_n, hi_u)}"
    if lo is not None:
        n, u = _days_to_readable(lo)
        return f"{_plural(n, u)}+"
    if hi is not None:
        n, u = _days_to_readable(hi)
        return f"–{_plural(n, u)}"
    return "Not provided"


def _get_dataset_table(
    scientific_names: list[str],
    underlying_variants: list[str],
    sample_types: list[str],
    sexes: list[str],
    age_range: tuple[int, int],
    include_unknown_age: bool,
    include_unknown_sex: bool,
    include_unknown_variant: bool,
    include_wildtype_only: bool,
    require_wildtype: bool,
) -> list[dict]:
    """Return one summary row per matching bioproject for the dataset table.

    Applies the same filter logic as _get_datasets_by_filters then aggregates
    distinct scientific_name, underlying_variant, sample_type, and sex values
    across all samples in each qualifying bioproject.
    """
    min_age, max_age = age_range
    overlap = and_(
        func.lower(Sample.age_range) <= max_age,
        func.upper(Sample.age_range) >= min_age,
    )
    if include_unknown_age:
        age_cond = or_(Sample.age_range.is_(None), overlap)
    else:
        age_cond = and_(Sample.age_range.isnot(None), overlap)
    if include_unknown_sex:
        sex_cond = or_(
            Sample.sex.in_(sexes),
            Sample.sex.is_(None),
            Sample.sex.in_(["Not provided", "Not applicable"]),
        )
    else:
        sex_cond = Sample.sex.in_(sexes)
    variant_cond = _variant_condition(
        underlying_variants, include_unknown_variant, include_wildtype_only
    )
    session = SessionLocal()
    try:
        matching = [
            r[0]
            for r in (
                session.query(Dataset.bioproject)
                .join(Sample, Sample.dataset_id == Dataset.id)
                .filter(
                    Sample.scientific_name.in_(scientific_names),
                    variant_cond,
                    Sample.sample_type.in_(sample_types),
                    sex_cond,
                    age_cond,
                )
                .distinct()
                .order_by(Dataset.bioproject)
                .all()
            )
        ]
        if require_wildtype:
            wt_bps = {
                r[0]
                for r in session.query(Dataset.bioproject)
                .join(Sample, Sample.dataset_id == Dataset.id)
                .filter(Sample.underlying_variant == _WILDTYPE_VALUE)
                .distinct()
                .all()
            }
            matching = [bp for bp in matching if bp in wt_bps]
        if not matching:
            return []
        samples = (
            session.query(
                Dataset.bioproject,
                Sample.scientific_name,
                Sample.underlying_variant,
                Sample.sample_type,
                Sample.sex,
                Sample.genotype,
                func.lower(Sample.age_range),
                func.upper(Sample.age_range),
                Sample.age_raw,
            )
            .join(Sample, Sample.dataset_id == Dataset.id)
            .filter(Dataset.bioproject.in_(matching))
            .all()
        )
        agg: dict[str, dict] = {
            bp: {
                "scientific_names": Counter(),
                "underlying_variants": Counter(),
                "sample_types": Counter(),
                "sexes": Counter(),
                "genotypes": Counter(),
                "age_ranges": Counter(),
                "age_null_labels": Counter(),
            }
            for bp in matching
        }
        for bp, sci, var, stype, sex, genotype, age_lo, age_hi, age_raw in samples:
            if sci:
                agg[bp]["scientific_names"][sci] += 1
            if var:
                agg[bp]["underlying_variants"][var] += 1
            if stype:
                agg[bp]["sample_types"][stype] += 1
            if sex:
                agg[bp]["sexes"][sex] += 1
            if genotype:
                agg[bp]["genotypes"][genotype] += 1
            if age_lo is not None or age_hi is not None:
                pair = (
                    int(age_lo) if age_lo is not None else None,
                    int(age_hi) if age_hi is not None else None,
                )
                agg[bp]["age_ranges"][pair] += 1
            else:
                label = (
                    age_raw
                    if age_raw and age_raw not in ("Not provided", "")
                    else "Not provided"
                )
                agg[bp]["age_null_labels"][label] += 1

        def _sort_key(pair: tuple) -> tuple:
            lo, hi = pair
            return (
                lo if lo is not None else float("inf"),
                hi if hi is not None else float("inf"),
            )

        return [
            {
                "bioproject": bp,
                "scientific_names": [
                    f"{name} ({cnt})"
                    for name, cnt in sorted(agg[bp]["scientific_names"].items())
                ],
                "underlying_variants": [
                    f"{var} ({cnt})"
                    for var, cnt in sorted(agg[bp]["underlying_variants"].items())
                ],
                "sample_types": [
                    f"{_readable_sample_type(st)} ({cnt})"
                    for st, cnt in sorted(agg[bp]["sample_types"].items())
                ],
                "sexes": [
                    f"{sex} ({cnt})" for sex, cnt in sorted(agg[bp]["sexes"].items())
                ],
                "genotypes": [
                    f"{g} ({cnt})" for g, cnt in sorted(agg[bp]["genotypes"].items())
                ],
                "age_ranges": (
                    [
                        f"{_fmt(lo, hi)} ({cnt})"
                        for (lo, hi), cnt in sorted(
                            agg[bp]["age_ranges"].items(),
                            key=lambda x: _sort_key(x[0]),
                        )
                    ]
                    + [
                        f"{label} ({cnt})"
                        for label, cnt in sorted(agg[bp]["age_null_labels"].items())
                    ]
                )
                or ["Not provided"],
            }
            for bp in matching
        ]
    finally:
        session.close()


def _build_table_rows(rows: list[dict], selected: str | None) -> list:
    """Build html.Tr list for the dataset selection table."""
    return [
        html.Tr(
            [
                html.Td(
                    html.Button(
                        "",
                        **{
                            "aria-pressed": (
                                "true" if row["bioproject"] == selected else "false"
                            ),
                            "aria-label": f"Select dataset {row['bioproject']}",
                            "data-bp": row["bioproject"],
                        },
                    )
                ),
                html.Td(row["bioproject"]),
                html.Td(", ".join(row["scientific_names"])),
                html.Td(", ".join(row["underlying_variants"])),
                html.Td(", ".join(row["sample_types"])),
                html.Td(", ".join(row["sexes"])),
                html.Td(", ".join(row["genotypes"])),
                html.Td(", ".join(row["age_ranges"])),
            ],
            className=("dataset-row-selected" if row["bioproject"] == selected else ""),
        )
        for row in rows
    ]


def _get_datasets() -> list[str]:
    """Return sorted list of bioproject accessions from the database."""
    session = SessionLocal()
    try:
        rows = session.query(Dataset.bioproject).order_by(Dataset.bioproject).all()
        return [r[0] for r in rows]
    finally:
        session.close()


def _like_prefix(term: str) -> str:
    """Return a LIKE pattern matching names that start with term.

    Escapes %, _ and backslash so a typed "_" or "%" matches that character
    rather than acting as a wildcard.
    """
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%"


def _search_genes(
    search: str,
    bioproject: str | None,
) -> list[str]:
    """Return genes with expression data for the selected dataset."""

    if not bioproject:
        return []

    session = SessionLocal()
    try:
        query = (
            session.query(Gene.gene_name)
            .join(SampleGene, SampleGene.gene_id == Gene.id)
            .join(Sample, Sample.id == SampleGene.sample_id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(
                Dataset.bioproject == bioproject,
                Gene.gene_name.isnot(None),
            )
        )

        if search:
            # lower() LIKE (not ILIKE) so Postgres can use the
            # ix_gene_gene_name_lower index; ILIKE read the whole gene table
            # for each sample and took about 2 seconds.
            query = query.filter(
                func.lower(Gene.gene_name).like(
                    _like_prefix(search.lower()), escape="\\"
                )
            )

        return [
            row[0]
            for row in (
                query.distinct()
                .order_by(Gene.gene_name)
                .limit(_GENE_SEARCH_LIMIT)
                .all()
            )
        ]
    finally:
        session.close()


def _genes_in_dataset(genes: list[str], bioproject: str | None) -> list[str]:
    """Return the genes that have expression data in a dataset, in input order.

    Used to drop selected or URL genes that do not exist in the dataset the
    user switched to (e.g. a human gene after switching to a mouse dataset).
    """
    if not genes or not bioproject:
        return []
    session = SessionLocal()
    try:
        rows = (
            session.query(Gene.gene_name)
            .join(SampleGene, SampleGene.gene_id == Gene.id)
            .join(Sample, Sample.id == SampleGene.sample_id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(
                Dataset.bioproject == bioproject,
                Gene.gene_name.in_(genes),
            )
            .distinct()
            .all()
        )
    finally:
        session.close()
    found = {name for (name,) in rows}
    return [gene for gene in genes if gene in found]


# Other names a hand-written link may use for ?gene= and ?datasets=. The
# chat's links are built by components.chat_assistant.build_analysis_link,
# but the model sometimes writes the URL itself and guesses the name (e.g.
# ?genes=GLIS2, after the analysis_link tool's "genes" argument).
_GENE_PARAMS = ("gene", "genes")
_DATASET_PARAMS = ("datasets", "dataset")


def _url_values(params: dict[str, list[str]], names: tuple[str, ...]) -> list[str]:
    """Return the values of every parameter in names, in the order of names."""
    return [value for name in names for value in params.get(name, [])]


def _url_gene_candidates(url_search: str | None) -> list[str]:
    """Return the gene names written in an Analysis URL, in order, deduplicated.

    Accepts one gene (?gene=Pkd1), a list separated by commas, semicolons
    or spaces (?gene=Pkd1,Pkd2, ?gene=Pkd1;Pkd2, ?gene=Pkd1+Pkd2 or
    ?gene=Pkd1%20Pkd2), and repeated parameters (?gene=Pkd1&gene=Pkd2), the
    same separators the gene search box accepts for a pasted list. Names
    repeated in any casing are kept once. ?genes= is accepted too
    (_GENE_PARAMS).
    """
    params = parse_qs((url_search or "").lstrip("?"))
    return _split_gene_list(" ".join(_url_values(params, _GENE_PARAMS)))


def _resolve_url_genes(
    url_search: str | None, bioproject: str | None = None
) -> list[str]:
    """Return the '?gene=...' URL genes that match real genes in the database.

    Matching is case-insensitive and exact; results keep the URL order and
    the database spelling. Used to pre-select genes when the landing-page
    search box or a shared link opens this page. With a bioproject, only
    genes in that dataset match, so "?gene=pkd1" gives "PKD1" in a human
    dataset and "Pkd1" in a mouse one.
    """
    return _resolve_gene_names(_url_gene_candidates(url_search), bioproject)


# Separators in a pasted gene list: commas, semicolons and any whitespace
# (spaces, tabs). The dropdown's search box is a one-line input, so the
# browser would delete line breaks from pasted text; assets/gene_paste.js
# turns them into spaces before sending the text (see gene-text-submit).
_GENE_LIST_SEPARATORS = re.compile(r"[,;\s]+")


def _has_gene_separator(text: str | None) -> bool:
    """Return True if text looks like a list of genes rather than one name."""
    if not text:
        return False
    return bool(_GENE_LIST_SEPARATORS.search(text))


def _split_gene_list(text: str | None) -> list[str]:
    """Split a pasted gene list on commas, semicolons or whitespace.

    Returns the names in order, deduplicated case-insensitively.
    """
    names = [n for n in _GENE_LIST_SEPARATORS.split(text or "") if n]
    seen: dict[str, str] = {}
    for name in names:
        seen.setdefault(name.lower(), name)
    return list(seen.values())


def _resolve_gene_names(
    candidates: list[str], bioproject: str | None = None
) -> list[str]:
    """Return the candidates that match real genes in the database.

    Matching is case-insensitive and exact; results keep the candidate order
    and the database spelling. With a bioproject, only genes with expression
    data in that dataset match.

    The gene table holds mouse and human genes, so one name can match
    several spellings (mouse "Pkd1", human "PKD1"). A candidate spelled
    exactly like a gene keeps that spelling; otherwise one of the matches is
    used. Within one dataset (one species) a name has a single spelling.
    """
    if not candidates:
        return []
    session = SessionLocal()
    try:
        query = session.query(Gene.gene_name).filter(
            func.lower(Gene.gene_name).in_([c.lower() for c in candidates])
        )
        if bioproject:
            query = (
                query.join(SampleGene, SampleGene.gene_id == Gene.id)
                .join(Sample, Sample.id == SampleGene.sample_id)
                .join(Dataset, Dataset.id == Sample.dataset_id)
                .filter(Dataset.bioproject == bioproject)
                .distinct()
            )
        rows = query.all()
    finally:
        session.close()
    names = {name for (name,) in rows if name}
    by_lower = {name.lower(): name for name in sorted(names)}
    return [
        c if c in names else by_lower[c.lower()]
        for c in candidates
        if c.lower() in by_lower
    ]


def _resolve_url_gene(url_search: str | None) -> str | None:
    """Return the first valid '?gene=...' URL gene, or None."""
    genes = _resolve_url_genes(url_search)
    return genes[0] if genes else None


def _as_gene_list(value) -> list[str]:
    """Return the gene dropdown value as a list of unique gene names.

    The dropdown is multi-select, but its value can still arrive as a single
    string (e.g. from an older saved state) or None.
    """
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(dict.fromkeys(v for v in value if v))


# Dataset-filter query parameters that the home-page data chat puts in its
# Analysis page links (built by components.chat_assistant.build_analysis_link).
# Each may repeat, e.g. ?sex=female&sex=male.
_URL_LIST_FILTERS = ("scientific_name", "sex", "underlying_variant", "sample_type")


def _parse_url_number(raw: str | None) -> float | None:
    """Return raw as a finite float, or None if missing or not a number."""
    try:
        number = float(raw) if raw is not None else None
    except ValueError:
        return None
    return number if number is not None and math.isfinite(number) else None


def _parse_url_filters(url_search: str | None) -> dict:
    """Return the dataset-filter settings carried in an Analysis page URL query.

    Keys: "datasets" (upper-cased BioProject accessions from the
    comma-separated ?datasets= list, in the order given), one list per name
    in _URL_LIST_FILTERS, and "min_age_days"/"max_age_days" (float or None).
    Absent or malformed parameters come back empty or None. ?dataset= is
    accepted too (_DATASET_PARAMS).
    """
    params = parse_qs((url_search or "").lstrip("?"))
    accessions = [
        accession.strip().upper()
        for raw in _url_values(params, _DATASET_PARAMS)
        for accession in raw.split(",")
        if accession.strip()
    ]
    parsed: dict = {"datasets": list(dict.fromkeys(accessions))}
    for name in _URL_LIST_FILTERS:
        parsed[name] = [
            value.strip() for value in params.get(name, []) if value.strip()
        ]
    for name in ("min_age_days", "max_age_days"):
        parsed[name] = _parse_url_number(params.get(name, [None])[0])
    return parsed


def _match_options(requested: list[str], available: list[str]) -> list[str]:
    """Return the available values that match requested ones, ignoring case.

    Results keep the database spelling so they equal the dropdown values.
    """
    wanted = {value.lower() for value in requested}
    return [value for value in available if value.lower() in wanted]


def _limit_rows(rows: list[dict], limit: list[str] | None) -> list[dict]:
    """Keep only table rows whose bioproject is in limit (if a limit is set)."""
    if not limit:
        return rows
    allowed = set(limit)
    return [row for row in rows if row["bioproject"] in allowed]


def _choose_selected(
    bioprojects: list[str],
    current: str | None,
    limit: list[str] | None,
    limit_just_set: bool,
) -> str | None:
    """Pick the dataset to select after the table is rebuilt.

    When a chat link has just limited the table, select the first dataset
    the answer named (the limit keeps the answer's order), so the plot opens
    on it. Otherwise keep the current selection if it is still listed.
    """
    if limit and (limit_just_set or current not in bioprojects):
        for bioproject in limit:
            if bioproject in bioprojects:
                return bioproject
    if current in bioprojects:
        return current
    return bioprojects[0] if bioprojects else None


def _get_genotypes(bioproject: str) -> list[str]:
    """Return sorted list of distinct genotypes for a dataset."""
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.genotype)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(Dataset.bioproject == bioproject, Sample.genotype.isnot(None))
            .distinct()
            .order_by(Sample.genotype)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _get_sample_types_for_dataset(bioproject: str) -> list[str]:
    """Return sorted list of distinct non-null sample types for a dataset."""
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.sample_type)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(Dataset.bioproject == bioproject, Sample.sample_type.isnot(None))
            .distinct()
            .order_by(Sample.sample_type)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _get_sexes_for_dataset(bioproject: str) -> list[str]:
    """Return sorted list of distinct non-null sex values for a dataset."""
    session = SessionLocal()
    try:
        rows = (
            session.query(Sample.sex)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(Dataset.bioproject == bioproject, Sample.sex.isnot(None))
            .distinct()
            .order_by(Sample.sex)
            .all()
        )
        return [r[0] for r in rows]
    finally:
        session.close()


def _get_age_ranges_for_dataset(bioproject: str) -> list[dict]:
    """Return checklist options for distinct age ranges in a dataset.

    Labels match the Age column format in the dataset table. Values encode
    the (lower, upper) day bounds as 'lo:hi'. Null age_range rows are
    grouped by their age_raw label and encoded as 'raw:<label>' so that
    'Not applicable' and 'Not provided' appear as separate options.
    Options are sorted by lower bound then upper bound, with null last.
    """
    session = SessionLocal()
    try:
        rows = (
            session.query(
                func.lower(Sample.age_range),
                func.upper(Sample.age_range),
                Sample.age_raw,
            )
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(Dataset.bioproject == bioproject)
            .distinct()
            .all()
        )
    finally:
        session.close()

    null_labels: set[str] = set()
    pairs: set[tuple[int, int]] = set()
    for age_lo, age_hi, age_raw in rows:
        if age_lo is None and age_hi is None:
            label = (
                age_raw
                if age_raw and age_raw not in ("Not provided", "")
                else "Not provided"
            )
            null_labels.add(label)
        elif age_lo is not None and age_hi is not None:
            pairs.add((int(age_lo), int(age_hi)))

    def _age_sort_key(pair: tuple) -> tuple:
        return (pair[0], pair[1])

    options = [
        {"label": _fmt(lo, hi), "value": f"{lo}:{hi}"}
        for lo, hi in sorted(pairs, key=_age_sort_key)
    ]
    for label in sorted(null_labels):
        options.append({"label": label, "value": f"raw:{label}"})
    return options


# Override title-casing for values where automatic conversion would be wrong.
# Extend this dict as new sample_type values are added to the database.
_SAMPLE_TYPE_LABELS: dict[str, str] = {
    "iPSC": "iPSC",
    "hiPSC": "hiPSC",
    "ipsc_derived": "iPSC-derived",
}


def _aria_decimal(value: float) -> str:
    """Return a screen-reader-friendly label for a 4-decimal-place float.

    Reads post-decimal digits individually so "1.5683" is announced as
    "1 point 5 6 8 3" rather than "1 point five thousand six hundred...".
    """
    integer_part, decimal_part = f"{value:.4f}".split(".")
    return f"{integer_part} point {' '.join(decimal_part)}"


def _readable_sample_type(raw: str) -> str:
    """Return a human-readable label for a raw sample_type database value."""
    if raw in _SAMPLE_TYPE_LABELS:
        return _SAMPLE_TYPE_LABELS[raw]
    return raw.replace("_", " ").replace("-", " ").title()


def _age_conditions(age_ranges: list[str]) -> list:
    """Return SQL conditions matching the selected age-filter values.

    Values are 'lo:hi' day bounds, or 'raw:<label>' for samples with no
    parsed age range (grouped by their age_raw label).
    """
    age_conds = []
    for val in age_ranges:
        if val.startswith("raw:"):
            label = val[4:]
            if label == "Not provided":
                age_conds.append(
                    and_(
                        Sample.age_range.is_(None),
                        or_(
                            Sample.age_raw.is_(None),
                            Sample.age_raw.in_(["", "Not provided"]),
                        ),
                    )
                )
            else:
                age_conds.append(
                    and_(
                        Sample.age_range.is_(None),
                        Sample.age_raw == label,
                    )
                )
        else:
            lo, hi = (int(x) for x in val.split(":"))
            age_conds.append(
                and_(
                    func.lower(Sample.age_range) == lo,
                    func.upper(Sample.age_range) == hi,
                )
            )
    return age_conds


def _symbol_tpm():
    """Return the SQL expression for one gene symbol's TPM in one sample.

    Use it with group_by(Sample.id) (plus the gene name when querying several
    genes). A few hundred symbols per species have more than one Ensembl gene
    ID (e.g. ABCA11P, or CD99 with its X and Y copies), so a sample has several
    TPM rows for them. TPM is additive, so they are summed. Unsummed, they
    made the heatmap fail and counted each sample more than once in the
    violin plot and its test.
    """
    return func.sum(SampleGene.tpm)


def _get_tpm_data(
    bioproject: str,
    gene_name: str,
    sample_types: list[str],
    sexes: list[str],
    age_ranges: list[str],
) -> pd.DataFrame:
    """Return a DataFrame of (genotype, TPM) rows filtered by dataset, gene,
    sample types, sex, and age ranges."""
    session = SessionLocal()
    try:
        query = (
            session.query(Sample.genotype, _symbol_tpm())
            .join(SampleGene, SampleGene.sample_id == Sample.id)
            .join(Gene, Gene.id == SampleGene.gene_id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(
                Dataset.bioproject == bioproject,
                Gene.gene_name == gene_name,
                Sample.genotype.isnot(None),
                Sample.sample_type.in_(sample_types),
                Sample.sex.in_(sexes),
            )
        )
        age_conds = _age_conditions(age_ranges)
        if age_conds:
            query = query.filter(or_(*age_conds))
        query = query.group_by(Sample.id)
        return pd.DataFrame(query.all(), columns=["genotype", "TPM"])
    finally:
        session.close()


def _age_label(age_lo, age_hi, age_raw) -> str:
    """Return a sample's age label, matching the age filter's option labels."""
    if age_lo is not None and age_hi is not None:
        return _fmt(int(age_lo), int(age_hi))
    if age_raw and age_raw not in ("Not provided", ""):
        return age_raw
    return "Not provided"


def _get_heatmap_data(
    bioproject: str,
    gene_names: list[str],
    sample_types: list[str],
    sexes: list[str],
    age_ranges: list[str],
) -> pd.DataFrame:
    """Return long TPM rows for several genes, with each sample's metadata.

    Columns: run, gene, TPM, genotype, sex, age (age as the same label the
    age filter shows). Same dataset and plot filters as _get_tpm_data.
    """
    session = SessionLocal()
    try:
        query = (
            session.query(
                Sample.id,
                Gene.gene_name,
                _symbol_tpm(),
                Sample.genotype,
                Sample.sex,
                func.lower(Sample.age_range),
                func.upper(Sample.age_range),
                Sample.age_raw,
            )
            .join(SampleGene, SampleGene.sample_id == Sample.id)
            .join(Gene, Gene.id == SampleGene.gene_id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(
                Dataset.bioproject == bioproject,
                Gene.gene_name.in_(gene_names),
                Sample.genotype.isnot(None),
                Sample.sample_type.in_(sample_types),
                Sample.sex.in_(sexes),
            )
        )
        age_conds = _age_conditions(age_ranges)
        if age_conds:
            query = query.filter(or_(*age_conds))
        rows = query.group_by(Sample.id, Gene.gene_name).all()
        labels = _run_labels(session, [row[0] for row in rows])
    finally:
        session.close()
    return pd.DataFrame(
        [
            {
                "run": labels[sample_id],
                "gene": gene,
                "TPM": tpm,
                "genotype": genotype,
                "sex": sex,
                "age": _age_label(age_lo, age_hi, age_raw),
            }
            for sample_id, gene, tpm, genotype, sex, age_lo, age_hi, age_raw in rows
        ],
        columns=["run", "gene", "TPM", "genotype", "sex", "age"],
    )


def _get_tpm_range(bioproject: str, gene_name: str) -> tuple[float, float]:
    """Return the global (min, max) of log10(TPM+1) across all samples
    in a dataset for a gene, ignoring plot-parameter filters.

    Used to pin the y-axis so the scale stays fixed while plot filters change.
    Returns (0.0, 1.0) as a safe fallback when no data exists.
    """
    session = SessionLocal()
    try:
        rows = (
            session.query(_symbol_tpm())
            .join(Gene, Gene.id == SampleGene.gene_id)
            .join(Sample, Sample.id == SampleGene.sample_id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(
                Dataset.bioproject == bioproject,
                Gene.gene_name == gene_name,
                Sample.genotype.isnot(None),
                SampleGene.tpm.isnot(None),
            )
            .group_by(Sample.id)
            .all()
        )
    finally:
        session.close()
    if not rows:
        return 0.0, 1.0
    values = [math.log10(r[0] + 1) for r in rows]
    return min(values), max(values)


def filter_group(title, children, label_for=None, label_id=None):
    """A titled card around one or more controls.

    With ``label_for`` the visible title is the control's <label> (WCAG:
    every form field has a visible label whose text is its accessible
    name). With only ``label_id`` the title names a group of controls
    (referenced by aria-labelledby).
    """
    if label_for:
        header = html.Label(
            title, htmlFor=label_for, id=label_id, className="filter-group-header"
        )
    elif label_id:
        header = html.Div(title, id=label_id, className="filter-group-header")
    else:
        header = html.Div(title, className="filter-group-header")
    return html.Div(
        [header, html.Div(children, className="filter-group-body")],
        className="filter-group",
    )


# ============================================================================
# CHARTS PAGE COMPONENTS
# ============================================================================


# ----------------------------------------------------------------------------
# 1. DATASET FILTER
# ----------------------------------------------------------------------------
def create_organism_filter():
    """Create the scientific name filter group."""
    return filter_group(
        "Organism",
        [
            html.Label(
                "Scientific name",
                id="scientific-name-label",
                className="fw-semibold",
            ),
            dcc.Dropdown(
                id="scientific-name-select",
                options=[
                    {"label": name, "value": name} for name in _all_scientific_names
                ],
                value=_all_scientific_names,
                multi=True,
            ),
        ],
    )


def create_sample_characteristics_filter():
    """Create the sex and age filter group."""
    return filter_group(
        "Sample Characteristics",
        [
            dbc.Row(
                [
                    # Sex filter
                    dbc.Col(
                        [
                            html.Label(
                                "Sex",
                                id="sex-select-label",
                                className="fw-semibold",
                            ),
                            dcc.Dropdown(
                                id="sex-select",
                                options=[{"label": s, "value": s} for s in _all_sexes],
                                value=_all_sexes,
                                multi=True,
                            ),
                            dbc.Checklist(
                                id="include-unknown-sex",
                                options=[
                                    {
                                        "label": (
                                            "Include datasets with sex "
                                            "Not provided or Not applicable"
                                        ),
                                        "value": "include",
                                    }
                                ],
                                value=["include"],
                                className="mt-2",
                            ),
                        ],
                        md=6,
                    ),
                    # Age filter
                    dbc.Col(
                        [
                            html.Label(
                                "Age range",
                                className="fw-semibold",
                            ),
                            html.Div(
                                [
                                    # Minimum – maximum stay on one line, each
                                    # with a visible label below its box (so
                                    # the boxes stay level with the Sex and
                                    # Scientific name dropdowns); the unit
                                    # wraps below them when narrow.
                                    html.Div(
                                        [
                                            html.Div(
                                                [
                                                    dcc.Input(
                                                        id="age-min-input",
                                                        type="text",
                                                        inputMode="numeric",
                                                        debounce=True,
                                                        value=_age_min,
                                                        style={"width": "100%"},
                                                    ),
                                                    html.Label(
                                                        "Minimum",
                                                        htmlFor="age-min-input",
                                                        className="age-bound-label",
                                                    ),
                                                ],
                                                className="d-flex flex-column",
                                                style={
                                                    "flex": "1 1 0",
                                                    "minWidth": "3rem",
                                                },
                                            ),
                                            html.Span(
                                                "–",
                                                className="px-1",
                                                # Box height, so the dash sits
                                                # mid-box above the labels.
                                                style={"lineHeight": "32px"},
                                            ),
                                            html.Div(
                                                [
                                                    dcc.Input(
                                                        id="age-max-input",
                                                        type="text",
                                                        inputMode="numeric",
                                                        debounce=True,
                                                        value=_age_max,
                                                        style={"width": "100%"},
                                                    ),
                                                    html.Label(
                                                        "Maximum",
                                                        htmlFor="age-max-input",
                                                        className="age-bound-label",
                                                    ),
                                                ],
                                                className="d-flex flex-column",
                                                style={
                                                    "flex": "1 1 0",
                                                    "minWidth": "3rem",
                                                },
                                            ),
                                        ],
                                        className="d-flex align-items-start gap-2",
                                        style={"flex": "1 1 8rem"},
                                    ),
                                    # Unit label and dropdown wrap together
                                    # (label above dropdown if narrower).
                                    html.Div(
                                        [
                                            html.Label(
                                                "Unit",
                                                id="age-unit-label",
                                                className="fw-semibold text-nowrap",
                                            ),
                                            dcc.Dropdown(
                                                id="age-unit",
                                                options=[
                                                    {
                                                        "label": unit,
                                                        "value": unit,
                                                    }
                                                    for unit in (
                                                        "days",
                                                        "weeks",
                                                        "months",
                                                        "years",
                                                    )
                                                ],
                                                value="days",
                                                clearable=False,
                                                style={
                                                    "flex": "1.3 1 0",
                                                    "minWidth": "110px",
                                                },
                                            ),
                                        ],
                                        className=(
                                            "d-flex flex-wrap align-items-center gap-2"
                                        ),
                                        style={"flex": "1.3 1 9rem"},
                                    ),
                                ],
                                # align-items-start: the boxes' group is taller
                                # than the Unit group (labels below the boxes);
                                # top alignment keeps the Unit dropdown level
                                # with the boxes. No top margin, so the boxes
                                # start right under "Age range", as the Sex
                                # dropdown does under "Sex".
                                className=(
                                    "d-flex flex-wrap align-items-start "
                                    "gap-2 age-range-controls"
                                ),
                            ),
                            dcc.Store(
                                id="age-range-days",
                                data=[_age_min, _age_max],
                            ),
                            dbc.Checklist(
                                id="include-unknown-age",
                                options=[
                                    {
                                        "label": (
                                            "Include datasets with age "
                                            "Not provided or Not applicable"
                                        ),
                                        "value": "include",
                                    }
                                ],
                                value=["include"],
                                className="mt-2",
                            ),
                        ],
                        md=6,
                        className="filter-field-divider",
                    ),
                ],
                className="g-3",
            ),
        ],
    )


def create_genotype_sample_type_filter():
    """Create the underlying variant and sample type group."""
    return filter_group(
        "Genotype & Sample Type",
        [
            dbc.Row(
                [
                    # Underlying variant
                    dbc.Col(
                        [
                            html.Label(
                                "Underlying variant",
                                id="underlying-variant-label",
                                className="fw-semibold",
                            ),
                            dcc.Dropdown(
                                id="underlying-variant-select",
                                options=[
                                    {"label": v, "value": v}
                                    for v in _all_underlying_variants
                                ],
                                value=_all_underlying_variants,
                                multi=True,
                            ),
                            dbc.Checklist(
                                id="include-unknown-variant",
                                options=[
                                    {
                                        "label": (
                                            "Include datasets with "
                                            "underlying variant "
                                            "Not provided or "
                                            "Not applicable"
                                        ),
                                        "value": "include",
                                    }
                                ],
                                value=["include"],
                                className="mt-2",
                            ),
                            dbc.Checklist(
                                id="include-wildtype-only",
                                options=[
                                    {
                                        "label": (
                                            "Include datasets only "
                                            "containing wild-type samples"
                                        ),
                                        "value": "include",
                                    }
                                ],
                                value=["include"],
                                className="mt-1",
                            ),
                            dbc.Checklist(
                                id="require-wildtype",
                                options=[
                                    {
                                        "label": (
                                            "Only include datasets with "
                                            "matching wild-type samples"
                                        ),
                                        "value": "require",
                                    }
                                ],
                                value=[],
                                className="mt-1",
                            ),
                        ],
                        md=6,
                    ),
                    # Sample type
                    dbc.Col(
                        [
                            html.Label(
                                "Sample type",
                                id="sample-type-label",
                                className="fw-semibold",
                            ),
                            dcc.Dropdown(
                                id="sample-type-select",
                                options=[
                                    {
                                        "label": _readable_sample_type(st),
                                        "value": st,
                                    }
                                    for st in _all_sample_types
                                ],
                                value=_all_sample_types,
                                multi=True,
                            ),
                        ],
                        md=6,
                        className="filter-field-divider",
                    ),
                ],
                className="g-3",
            ),
        ],
    )


def create_dataset_filter_content():
    """Create the contents of the Dataset Filter section."""
    missing_values_note = html.P(
        [
            (
                "Some values are shown as Not provided or "
                "Not applicable. Learn what Not provided and "
                "Not applicable mean "
            ),
            html.A(
                "here",
                href="/about#missing-values",
                **{
                    "aria-label": (
                        "here: what Not provided and Not applicable mean (About page)"
                    ),
                },
            ),
            ".",
        ],
        id="missing-values-note",
        className="small",
    )

    return [
        missing_values_note,
        dbc.Row(
            [
                dbc.Col(
                    create_organism_filter(),
                    md=4,
                ),
                dbc.Col(
                    create_sample_characteristics_filter(),
                    md=8,
                ),
            ],
            className="g-3 filter-group-row",
        ),
        dbc.Row(
            [
                dbc.Col(
                    create_genotype_sample_type_filter(),
                    md=12,
                ),
            ],
            className="g-3 filter-group-row",
        ),
    ]


# ----------------------------------------------------------------------------
# 2. FOUND DATASET(S)
# ----------------------------------------------------------------------------
def create_found_dataset_table():
    """Create the dataset selection table."""
    columns = [
        "Select",
        "BioProject ID",
        "Scientific Name (n)",
        "Underlying Variant (n)",
        "Sample Type (n)",
        "Sex (n)",
        "Groups (n)",
        "Age (n)",
    ]

    return html.Div(
        html.Table(
            [
                html.Thead(
                    html.Tr([html.Th(column, scope="col") for column in columns])
                ),
                html.Tbody(id="dataset-table-body"),
            ],
            id="dataset-table",
            **{"aria-labelledby": "dataset-table-label"},
        ),
        id="dataset-table-wrapper",
        style={
            "maxHeight": "650px",
            "overflowY": "auto",
        },
        role="region",
        tabIndex=0,
        **{"aria-label": "Dataset selection table"},
    )


def create_found_datasets_content():
    """Create the contents of the Found Dataset(s) section."""
    return [
        # Dataset count and sample count explanation
        html.Div(
            [
                html.Label(
                    "Dataset",
                    id="dataset-table-label",
                ),
                html.Span(
                    id="dataset-count",
                    style={
                        "marginLeft": "8px",
                        "color": "#555",
                        "fontSize": "0.9em",
                    },
                ),
                html.Span(
                    " · Values in parentheses, (n), are sample counts.",
                    id="sample-count-note",
                    style={
                        "color": "#555",
                        "fontSize": "0.9em",
                    },
                ),
            ],
            style={"marginBottom": "4px"},
        ),
        # Notice when results are limited by the data assistant
        html.Div(
            [
                html.Span(
                    "Showing only the datasets from the data assistant's answer. "
                ),
                html.Button(
                    "Show all datasets",
                    id="clear-dataset-limit",
                    n_clicks=0,
                    className="btn btn-link btn-sm p-0 align-baseline",
                ),
            ],
            id="dataset-limit-notice",
            hidden=True,
            className="small mb-2",
        ),
        # Dataset table
        create_found_dataset_table(),
        # Dataset selection and navigation stores
        dcc.Store(
            id="dataset-selected",
            data=_datasets[0] if _datasets else None,
        ),
        dcc.Store(
            id="selected-gene-store",
            data=None,
        ),
        dcc.Store(
            id="url-gene-applied",
            data=False,
        ),
        # None means no dataset limit.
        dcc.Store(
            id="url-datasets",
            data=None,
        ),
    ]


# ----------------------------------------------------------------------------
# 3. EDIT PLOT PARAMETERS
# ----------------------------------------------------------------------------
def create_plot_selection_row():
    """Create the gene, group, and sample type controls."""
    return dbc.Row(
        [
            dbc.Col(
                filter_group(
                    "Gene selection",
                    label_for="gene-select",
                    label_id="gene-select-label",
                    children=[
                        dcc.Dropdown(
                            id="gene-select",
                            # Empty until the user types: the first genes
                            # alphabetically are unannotated (e.g.
                            # 0610005C13Rik) and look like nothing is
                            # annotated.
                            options=[],
                            value=[],
                            placeholder="Type a gene name, e.g. Pkd1",
                            multi=True,
                            # The x button clears every selected gene at once.
                            clearable=True,
                        ),
                        html.Small(
                            "Type a gene name and press Enter or pick it from "
                            "the list, or paste a list separated by spaces, "
                            "commas, or line breaks. One gene shows a violin "
                            "plot; 2 to "
                            f"{_MAX_HEATMAP_GENES} genes show a heatmap.",
                            id="gene-select-help",
                            className="form-text",
                        ),
                        # Result of a pasted gene list (genes added, names
                        # not found); announced politely.
                        html.Div(
                            id="gene-paste-status",
                            role="status",
                            className="form-text",
                        ),
                        # Text pasted, or typed and entered with Enter, in
                        # the gene search box ({"text", "source", "n"}); set
                        # by assets/gene_paste.js via dash_clientside.set_props.
                        dcc.Store(id="gene-text-submit"),
                        # Genes the plot and table show. Follows gene-select
                        # after a short pause (see _GENE_PICK_PAUSE_MS).
                        dcc.Store(id="plot-genes"),
                    ],
                ),
                md=4,
                # Hook for the CSS that hides the dropdown's "Select all"
                # button.
                className="gene-select-col",
            ),
            dbc.Col(
                filter_group(
                    "Groups",
                    label_for="group-select",
                    label_id="group-select-label",
                    children=[
                        dcc.Dropdown(
                            id="group-select",
                            options=[
                                {"label": group, "value": group}
                                for group in _initial_genotypes
                            ],
                            value=_initial_genotypes,
                            multi=True,
                        ),
                    ],
                ),
                md=4,
            ),
            dbc.Col(
                filter_group(
                    "Sample type",
                    label_for="plot-sample-type-select",
                    label_id="plot-sample-type-label",
                    children=[
                        dcc.Dropdown(
                            id="plot-sample-type-select",
                            options=sample_type_options,
                            value=_sample_types,
                            multi=True,
                        ),
                    ],
                ),
                md=4,
            ),
        ],
        className="g-3 filter-group-row",
    )


def create_plot_options_row():
    """Create the sex, age, and statistical test controls."""
    return dbc.Row(
        [
            dbc.Col(
                filter_group(
                    "Sex",
                    label_for="plot-sex-select",
                    label_id="plot-sex-label",
                    children=[
                        dcc.Dropdown(
                            id="plot-sex-select",
                            options=[
                                {"label": sex, "value": sex}
                                for sex in _initial_sexes_for_plot
                            ],
                            value=_initial_sexes_for_plot,
                            multi=True,
                        ),
                    ],
                ),
                md=4,
            ),
            dbc.Col(
                filter_group(
                    "Age",
                    label_for="plot-age-select",
                    label_id="plot-age-label",
                    children=[
                        dcc.Dropdown(
                            id="plot-age-select",
                            options=_initial_age_ranges_for_plot,
                            value=[
                                option["value"]
                                for option in _initial_age_ranges_for_plot
                            ],
                            multi=True,
                        ),
                    ],
                ),
                md=4,
            ),
            dbc.Col(
                filter_group(
                    "Statistical test",
                    label_for="stat-test",
                    label_id="stat-test-label",
                    children=[
                        dcc.Dropdown(
                            id="stat-test",
                            options=[
                                {"label": "No", "value": "no"},
                                {"label": "Yes", "value": "yes"},
                            ],
                            value="yes",
                            clearable=False,
                        ),
                        html.Small(
                            "Mann-Whitney U for 2 groups, "
                            "Kruskal-Wallis for 3 or more.",
                            id="stat-test-help",
                            className="text-muted d-block mt-2",
                        ),
                    ],
                ),
                md=4,
            ),
            # Heatmap only: which annotation tracks to draw. Separate from
            # the Sex and Age filters above, which choose the samples.
            # Hidden for a single gene.
            dbc.Col(
                filter_group(
                    "Heatmap tracks",
                    label_id="heatmap-tracks-label",
                    children=[
                        html.Div(
                            dbc.Checklist(
                                id="heatmap-tracks",
                                options=[
                                    {"label": "Sex", "value": "sex"},
                                    {"label": "Age", "value": "age"},
                                ],
                                value=["sex", "age"],
                                inline=True,
                            ),
                            role="group",
                            **{"aria-labelledby": "heatmap-tracks-label"},
                        ),
                        html.Small(
                            "Group is always shown. Uncheck a track to leave "
                            "it off the heatmap.",
                            id="heatmap-tracks-help",
                            className="text-muted d-block mt-2",
                        ),
                    ],
                ),
                md=4,
                id="heatmap-tracks-col",
                style={"display": "none"},
            ),
        ],
        className="g-3 filter-group-row",
    )


def create_edit_plot_parameters_content():
    """Create the contents of the Edit Plot Parameters section."""
    return [
        create_plot_selection_row(),
        create_plot_options_row(),
    ]


# ---------------------------------------------------------------------------
# Pre-load initial state so dropdowns are populated on first render
# ---------------------------------------------------------------------------

try:
    _all_scientific_names = _get_all_scientific_names()
except Exception as exc:  # noqa: BLE001
    log.warning("Could not load scientific names from database: %s", exc)
    _all_scientific_names = []

try:
    _all_underlying_variants = _get_all_underlying_variants()
except Exception as exc:  # noqa: BLE001
    log.warning("Could not load underlying variants from database: %s", exc)
    _all_underlying_variants = []

try:
    _all_sample_types = _get_all_sample_types()
except Exception as exc:  # noqa: BLE001
    log.warning("Could not load sample types from database: %s", exc)
    _all_sample_types = []

try:
    _all_sexes = _get_all_sexes()
except Exception as exc:  # noqa: BLE001
    log.warning("Could not load sex values from database: %s", exc)
    _all_sexes = []

try:
    _age_min, _age_max = _get_age_range_bounds()
except Exception as exc:  # noqa: BLE001
    log.warning("Could not load age range bounds from database: %s", exc)
    _age_min, _age_max = 0, 365

try:
    _datasets = _get_datasets()
except Exception as exc:  # noqa: BLE001
    log.warning("Could not load datasets from database: %s", exc)
    _datasets = []

_initial_genotypes: list[str] = []
_initial_sample_types_for_plot: list[str] = []
_initial_sexes_for_plot: list[str] = []
_initial_age_ranges_for_plot: list[dict] = []

if _datasets:
    try:
        _initial_genotypes = _get_genotypes(_datasets[0])
        _initial_sample_types_for_plot = _get_sample_types_for_dataset(_datasets[0])
        _initial_sexes_for_plot = _get_sexes_for_dataset(_datasets[0])
        _initial_age_ranges_for_plot = _get_age_ranges_for_dataset(_datasets[0])
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not load initial plot parameter options: %s", exc)

_sample_types = _initial_sample_types_for_plot
sample_type_options = [
    {
        "label": _readable_sample_type(st),
        "value": st,
    }
    for st in _sample_types
]

# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

layout = html.Div(
    [
        dbc.Container(
            [
                dcc.Location(id="url"),
                create_page_header(
                    title="Gene Expression Explorer",
                    description=(
                        "Explore gene expression across PKD datasets by "
                        "filtering for key research characteristics, then choose"
                        " genes and genotype groups to view a violin plot (one"
                        " gene) or a heatmap (several genes) and a table of the"
                        " values."
                    ),
                ),
                html.Section(
                    [
                        collapsible_section(
                            title="Dataset Filter",
                            section_id="dataset-filter-panel",
                            tooltip_text=(
                                "Use the dataset filters to control which "
                                "data are included in your results."
                            ),
                            header_id="dataset-filter",
                            heading_id="dataset-filter-title",
                            initially_open=True,
                            className="dataset-filter-card",
                            children=create_dataset_filter_content(),
                        ),
                        collapsible_section(
                            title="Found Dataset(s)",
                            section_id="found-datasets-panel",
                            initially_open=True,
                            children=create_found_datasets_content(),
                            className="found-datasets-card",
                        ),
                        collapsible_section(
                            title="Edit Plot Parameters",
                            section_id="edit-plot-parameters-panel",
                            tooltip_text=(
                                "Customize how your selected dataset "
                                "is displayed by adjusting the plotting options below."
                            ),
                            header_id="edit-plot-parameters",
                            heading_id="edit-plot-parameters-title",
                            initially_open=True,
                            className="plot-parameters-card",
                            children=create_edit_plot_parameters_content(),
                        ),
                    ],
                    **{"aria-labelledby": "dataset-filters-heading"},
                    style={"marginBottom": "32px"},
                ),
                html.Section(
                    [
                        html.Div(
                            [
                                dbc.Button(
                                    "Show table",
                                    id="toggle-view-btn",
                                    className="me-2 btn-dark-gray",
                                ),
                                dbc.Button(
                                    "Download plot as PNG",
                                    id="download-png-btn",
                                    className="me-2 btn-dark-gray",
                                ),
                                dbc.Button(
                                    "Download table as CSV",
                                    id="download-csv-btn",
                                    className="me-2 btn-download",
                                    style={"display": "none"},
                                ),
                            ],
                            className="mt-2 mb-4 d-flex justify-content-center",
                        ),
                        html.Section(
                            [
                                # Polite live region — announces view switches
                                # to screen readers.
                                html.Div(
                                    id="view-status",
                                    role="status",
                                    className="visually-hidden",
                                ),
                                # Filename prefix for downloads — written
                                # by update_plot, read by JS.
                                html.Div(id="download-meta", style={"display": "none"}),
                                # Title and stats lines for the top of the
                                # CSV download — written by update_table,
                                # read by JS.
                                html.Div(id="csv-header", style={"display": "none"}),
                                html.Figure(
                                    [
                                        dcc.Graph(
                                            id="expression-plot",
                                            config={
                                                "responsive": True,
                                                "displayModeBar": False,
                                            },
                                            # minHeight prevents collapsing.
                                            # It also prevents reflow when
                                            # figure={} during a callback update.
                                            style={
                                                "width": "100%",
                                                "minHeight": "450px",
                                            },
                                        ),
                                        html.Div(
                                            [
                                                dbc.Spinner(color="#1F7A4D", size="lg"),
                                                html.P(
                                                    "Updating Plot...",
                                                    className=(
                                                        "loading-message mt-2 mb-0"
                                                    ),
                                                ),
                                            ],
                                            id="plot-loading-overlay",
                                            className="plot-loading-overlay",
                                            style={"display": "flex"},
                                        ),
                                        # Text description of the plot, incl.
                                        # the stats result; role=status so
                                        # updates are announced.
                                        html.Figcaption(
                                            html.Span(
                                                id="plot-caption",
                                                role="status",
                                            ),
                                            className="plot-caption",
                                        ),
                                    ],
                                    id="plot-container",
                                ),
                                html.Div(
                                    [
                                        html.P(id="table-status"),
                                        # Title + subtitle sit outside the
                                        # scroll box so they stay in view.
                                        html.Div(id="table-heading"),
                                        # Wide tables scroll inside this box
                                        # at narrow widths / 400% zoom (WCAG
                                        # 1.4.10). Focusable so keyboard users
                                        # can scroll it.
                                        html.Div(
                                            html.Table(
                                                id="tpm-data-table",
                                                **{
                                                    "aria-labelledby": (
                                                        "table-heading-title"
                                                    )
                                                },
                                            ),
                                            className="table-scroll",
                                            tabIndex="0",
                                            role="region",
                                            **{
                                                "aria-label": (
                                                    "TPM expression table, "
                                                    "scrolls horizontally"
                                                )
                                            },
                                        ),
                                        # Table overlay belongs INSIDE table-container.
                                        html.Div(
                                            [
                                                dbc.Spinner(color="#1F7A4D", size="lg"),
                                                html.P(
                                                    "Updating table...",
                                                    className=(
                                                        "loading-message mt-2 mb-0"
                                                    ),
                                                ),
                                            ],
                                            id="table-loading-overlay",
                                            className="plot-loading-overlay",
                                            style={"display": "none"},
                                        ),
                                    ],
                                    id="table-container",
                                    style={"display": "none"},
                                ),
                                # Below both views, because the plot and the
                                # table list the combined run accessions.
                                # role=status so it is announced when the
                                # dataset changes.
                                html.Div(id="combined-runs-note", role="status"),
                            ],
                            className="section-card",
                        ),
                    ],
                    className="section-card",
                    **{"aria-labelledby": "plot-parameters-heading"},
                ),
            ],
            fluid=True,
            className="py-4 narrow-margins",
        ),
        # ---- Contact, partner logos, and version footer ----
        footer(),
    ],
    className="analysis-page",
)

# ---------------------------------------------------------------------------
# Clientside callback: toggle button -> switch plot / table view
# ---------------------------------------------------------------------------
# Updating style props via React (not direct DOM manipulation) is required so
# that subsequent server callbacks don't cause React's reconciler to reset the
# display back to the layout default.  Button text and aria-expanded are set
# via DOM manipulation inside the function — safe because toggle-view-btn is
# not a callback output and React will not reconcile it.
clientside_callback(
    """
    function(n_clicks) {
        if (!n_clicks) { return window.dash_clientside.no_update; }
        var showTable = n_clicks % 2 === 1;
        var btn = document.getElementById("toggle-view-btn");
        if (btn) {
            btn.setAttribute("aria-expanded", showTable ? "true" : "false");
            btn.textContent = showTable ? "Show plot" : "Show table";
        }
        var statusEl = document.getElementById("view-status");
        if (statusEl) {
            statusEl.textContent = showTable ? "Table view shown." : "Plot view shown.";
        }
        return [
            {"display": showTable ? "none" : ""},
            {"display": showTable ? "" : "none"},
            {"display": showTable ? "none" : ""},
            {"display": showTable ? "" : "none"}
        ];
    }
    """,
    Output("plot-container", "style"),
    Output("table-container", "style"),
    Output("download-png-btn", "style"),
    Output("download-csv-btn", "style"),
    Input("toggle-view-btn", "n_clicks"),
    prevent_initial_call=True,
)


# Analytics: report each new plot (assets/analytics_events.js). Runs in the
# browser with no outputs; datahubPlotShown does nothing unless the production
# analytics tag is on.
clientside_callback(
    """
    function(figure, dataset, genes) {
        if (typeof window.datahubPlotShown === "function") {
            window.datahubPlotShown(figure, dataset, genes);
        }
    }
    """,
    Input("expression-plot", "figure"),
    State("dataset-selected", "data"),
    State("plot-genes", "data"),
)


# Pause after the last gene pick before the plot and table are redrawn. Long
# enough to pick several genes in a row, short enough to feel immediate.
_GENE_PICK_PAUSE_MS = 600

# Copy the gene selection to "plot-genes" once it has been unchanged for
# _GENE_PICK_PAUSE_MS. Without the pause every pick queued a full heatmap and
# table, and the final plot waited behind all the outdated ones. Nothing is
# sent when the plot already shows the selected genes, e.g. after a dataset
# change, where update_selectors sets both.
clientside_callback(
    f"""
    function(genes, plotted) {{
        clearTimeout(window.datahubGenePickTimer);
        if (JSON.stringify(genes || []) !== JSON.stringify(plotted || [])) {{
            window.datahubGenePickTimer = setTimeout(function() {{
                window.dash_clientside.set_props(
                    "plot-genes", {{data: genes || []}}
                );
            }}, {_GENE_PICK_PAUSE_MS});
        }}
    }}
    """,
    Input("gene-select", "value"),
    Input("plot-genes", "data"),
)


# ---------------------------------------------------------------------------
# Callback 1: filter inputs -> rebuild dataset table + update selected dataset
# ---------------------------------------------------------------------------


@callback(
    Output("dataset-table-body", "children"),
    Output("dataset-selected", "data"),
    Output("dataset-count", "children"),
    Output("dataset-limit-notice", "hidden"),
    Input("scientific-name-select", "value"),
    Input("underlying-variant-select", "value"),
    Input("include-unknown-variant", "value"),
    Input("include-wildtype-only", "value"),
    Input("require-wildtype", "value"),
    Input("sample-type-select", "value"),
    Input("sex-select", "value"),
    Input("include-unknown-sex", "value"),
    Input("age-range-days", "data"),
    Input("include-unknown-age", "value"),
    Input("url-datasets", "data"),
    State("dataset-selected", "data"),
)
def filter_datasets(
    selected_names,
    selected_variants,
    include_unknown_variant,
    include_wildtype_only,
    require_wildtype,
    selected_types,
    selected_sexes,
    include_unknown_sex,
    age_days,
    include_unknown_age,
    dataset_limit,
    current_dataset,
):
    """Rebuild the dataset table to show only projects matching all active
    filters, further limited to a chat answer's datasets when a chat link
    set one."""
    hide_notice = not dataset_limit
    variants_exhausted = not (
        selected_variants or include_unknown_variant or include_wildtype_only
    )
    if not selected_names or variants_exhausted or not selected_types:
        return [], None, "0 datasets", hide_notice

    effective_age = (
        (int(age_days[0]), int(age_days[1])) if age_days else (_age_min, _age_max)
    )
    rows = _get_dataset_table(
        selected_names or [],
        selected_variants or [],
        selected_types or [],
        selected_sexes or [],
        effective_age,
        bool(include_unknown_age),
        bool(include_unknown_sex),
        bool(include_unknown_variant),
        bool(include_wildtype_only),
        bool(require_wildtype),
    )
    rows = _limit_rows(rows, dataset_limit)
    bioprojects = [r["bioproject"] for r in rows]
    selected = _choose_selected(
        bioprojects,
        current_dataset,
        dataset_limit,
        # A chat link changes several filters at once, so check every
        # triggering input, not just the first.
        limit_just_set="url-datasets.data" in ctx.triggered_prop_ids,
    )
    n = len(rows)
    count = f"{n} dataset{'s' if n != 1 else ''}"
    return _build_table_rows(rows, selected), selected, count, hide_notice


# ---------------------------------------------------------------------------
# Callbacks 1a-b: chat-link URL -> dataset filters; "Show all" clears limit
# ---------------------------------------------------------------------------


@callback(
    Output("scientific-name-select", "value"),
    Output("sex-select", "value"),
    Output("include-unknown-sex", "value"),
    Output("underlying-variant-select", "value"),
    Output("include-unknown-variant", "value"),
    Output("include-wildtype-only", "value"),
    Output("sample-type-select", "value"),
    Output("age-min-input", "value", allow_duplicate=True),
    Output("age-max-input", "value", allow_duplicate=True),
    Output("include-unknown-age", "value"),
    Output("url-datasets", "data"),
    Input("url", "search"),
    prevent_initial_call="initial_duplicate",
)
def apply_url_filters(url_search):
    """Set the dataset filters from a data-chat link's query parameters.

    Only filters named in the URL change. A filter whose requested values
    match none of the dropdown's options is left at its default rather than
    emptied, so a stale or mistyped value cannot hide every dataset. Naming
    a filter also unticks its "include not provided" box (and, for a variant,
    the "only containing wild-type samples" box), since the answer was about
    samples that have that value.
    """
    parsed = _parse_url_filters(url_search)
    settings = {
        "scientific_name": (_all_scientific_names, None),
        "sex": (_all_sexes, "include-unknown-sex"),
        "underlying_variant": (_all_underlying_variants, "include-unknown-variant"),
        "sample_type": (_all_sample_types, None),
    }
    values = {}
    unknown_boxes = {}
    for name, (available, unknown_box) in settings.items():
        matched = _match_options(parsed[name], available)
        values[name] = matched or no_update
        if matched and unknown_box:
            unknown_boxes[unknown_box] = []

    min_days, max_days = parsed["min_age_days"], parsed["max_age_days"]
    has_age = min_days is not None or max_days is not None
    # The age inputs start in days, so the URL's day counts go straight in.
    return (
        values["scientific_name"],
        values["sex"],
        unknown_boxes.get("include-unknown-sex", no_update),
        values["underlying_variant"],
        unknown_boxes.get("include-unknown-variant", no_update),
        # Unticked together with the variant filter's other "include" box.
        unknown_boxes.get("include-unknown-variant", no_update),
        values["sample_type"],
        round(min_days) if min_days is not None else no_update,
        round(max_days) if max_days is not None else no_update,
        [] if has_age else no_update,
        parsed["datasets"] or None,
    )


@callback(
    Output("url-datasets", "data", allow_duplicate=True),
    Input("clear-dataset-limit", "n_clicks"),
    prevent_initial_call=True,
)
def clear_dataset_limit(_n_clicks):
    """Drop the chat answer's dataset limit so every matching dataset shows."""
    return


# ---------------------------------------------------------------------------
# Callbacks 2a-b: age unit / inputs <-> age-range-days store
# ---------------------------------------------------------------------------


@callback(
    Output("age-min-input", "value"),
    Output("age-max-input", "value"),
    Input("age-unit", "value"),
    State("age-range-days", "data"),
    prevent_initial_call=True,
)
def _convert_age_inputs_on_unit_change(unit, age_days):
    """Re-express the stored day range in the newly selected unit."""
    min_days, max_days = age_days if age_days else [_age_min, _age_max]
    return _from_days(int(min_days), unit), _from_days(int(max_days), unit)


def _parse_age_input(raw, default: float) -> float:
    """Parse an age input value to a non-negative float.

    The inputs are ``type="text"`` (for accessibility), so Dash delivers
    strings; blank or non-numeric entries fall back to ``default``.
    """
    if raw is None:
        return default
    try:
        value = float(str(raw).strip().replace(",", ""))
    except ValueError:
        return default
    return max(value, 0.0)


@callback(
    Output("age-range-days", "data"),
    Input("age-min-input", "value"),
    Input("age-max-input", "value"),
    State("age-unit", "value"),
    State("age-range-days", "data"),
    prevent_initial_call=True,
)
def _update_age_days_store(min_val, max_val, unit, age_days):
    """Convert the entered min/max to days and persist in the Store."""
    effective_unit = unit or "days"
    lo_val = _parse_age_input(min_val, 0.0)
    hi_val = _parse_age_input(max_val, _from_days(_age_max, effective_unit))

    # A unit change rewrites the inputs with rounded values; converting those
    # back would drift the stored day range, so keep the exact stored days.
    if age_days:
        stored_lo, stored_hi = int(age_days[0]), int(age_days[1])
        if lo_val == _from_days(stored_lo, effective_unit) and hi_val == _from_days(
            stored_hi, effective_unit
        ):
            return dash.no_update

    lo = _to_days(lo_val, effective_unit)
    hi = _to_days(hi_val, effective_unit)
    return [min(lo, hi), max(lo, hi)]


# ---------------------------------------------------------------------------
# Callback 2: search value -> gene options (server-side filtered)
# ---------------------------------------------------------------------------


@callback(
    Output("gene-select", "options"),
    Output("gene-select", "value", allow_duplicate=True),
    Output("gene-select", "search_value"),
    Output("gene-paste-status", "children"),
    Input("gene-select", "search_value"),
    Input("gene-text-submit", "data"),
    Input("dataset-selected", "data"),
    State("gene-select", "value"),
    State("url", "search"),
    prevent_initial_call="initial_duplicate",
)
def update_gene_search(search, submitted, bioproject, current_genes, url_search):
    """Handle the gene search box: list matches, or add pasted/entered genes.

    One callback sets the options and the value together: Dash 4's dropdown
    drops any selected value that is not among its options, so genes sent
    without matching options were removed again on the client.
    """
    return gene_search_update(
        ctx.triggered_id, search, submitted, bioproject, current_genes, url_search
    )


def gene_search_update(
    trigger, search, submitted, bioproject, current_genes, url_search
):
    """Return (options, value, search_value, status) for update_gene_search.

    Genes are added only when assets/gene_paste.js submits text through the
    gene-text-submit store, i.e. on paste or Enter in the search box. Typing
    only searches, even with spaces or commas, so typing "Pkd1 " no longer
    adds Pkd1 by itself; typing clears an earlier paste report.
    """
    value = new_search = status = no_update
    if trigger == "gene-text-submit" and submitted:
        value, new_search, status = add_pasted_genes(
            submitted.get("text", ""),
            bioproject,
            current_genes,
            submitted.get("source", "paste"),
        )
    elif trigger == "gene-select" and search:
        status = ""
    genes = current_genes if value is no_update else value
    shown_search = search if new_search is no_update else new_search
    options = filter_gene_options(shown_search, bioproject, genes, url_search)
    return options, value, new_search, status


def filter_gene_options(search, bioproject, current_genes, url_search):
    """Return matching genes in the selected dataset, keeping selected genes
    visible.

    Nothing is listed until the user types: an empty search returns only the
    genes already selected (or from the URL), not the first 50 alphabetically.
    Only genes with expression data in the selected dataset are listed.

    Genes supplied in the URL are also included so that genes selected
    from the landing-page search or a shared link remain visible in the
    dropdown when the Analysis page loads.
    """
    # A pasted list ("Pkd1, Pkd2") is handled by add_pasted_genes; it is not
    # a prefix of any gene name, so skip the search query.
    is_query = bool(search) and not _has_gene_separator(search)
    genes = _search_genes(search, bioproject) if is_query else []

    genes_to_keep = _genes_in_dataset(
        list(
            dict.fromkeys(
                _as_gene_list(current_genes)
                + _resolve_url_genes(url_search, bioproject)
            )
        ),
        bioproject,
    )

    genes = genes_to_keep + [gene for gene in genes if gene not in genes_to_keep]

    return [{"label": gene, "value": gene} for gene in genes]


def add_pasted_genes(text, bioproject, current_genes, source="paste"):
    """Add the genes named in pasted or entered text.

    text is split on commas, semicolons and whitespace (one name or a
    list). Every name that matches a gene (case-insensitive, exact) with
    expression data in the selected dataset is added after the genes
    already selected, and the search box is cleared. Only exact names are
    added: pressing Enter on a partial name ("Pkd") adds nothing, unlike
    Dash's own Enter, which picked the first option shown.

    The status line below the help text reports the other names in two
    groups: real genes with no data in the selected dataset, and names that
    match no gene at all. Genes outside the dataset are not added: the
    dropdown only offers dataset genes, so Dash 4 would drop them again.

    When nothing is added the text stays in the search box to fix. A single
    pasted name that is no gene is treated as a search, without a report.
    source is "paste" or "enter" (from assets/gene_paste.js).
    """
    names = _split_gene_list(text)
    if not names:
        return no_update, no_update, no_update
    # A paste never reached the box (gene_paste.js cancels it), so put the
    # text there when it is kept; after Enter it is there already.
    kept_search = " ".join(names) if source == "paste" else no_update

    # Match within the dataset first: the gene table holds mouse and human
    # genes, and only the dataset's own spelling ("PKD1" in a human dataset,
    # "Pkd1" in a mouse one) survives as a dropdown option.
    found = _resolve_gene_names(names, bioproject) if bioproject else []
    found_lower = {g.lower() for g in found}
    rest = [n for n in names if n.lower() not in found_lower]
    # Names left over are real genes of another dataset, or no gene at all.
    elsewhere = _resolve_gene_names(rest)
    elsewhere_lower = {g.lower() for g in elsewhere}
    not_in_dataset = elsewhere
    unknown = [n for n in rest if n.lower() not in elsewhere_lower]

    if not found and not not_in_dataset and len(names) == 1 and source == "paste":
        return no_update, kept_search, ""

    report = _pasted_genes_not_added_report(not_in_dataset, unknown)
    if not found:
        return no_update, kept_search, "No genes added." + report

    current = _as_gene_list(current_genes)
    new_genes = [g for g in found if g not in current]
    if new_genes:
        status = f"Added {len(new_genes)} gene{'' if len(new_genes) == 1 else 's'}."
    elif len(found) == 1:
        status = f"{found[0]} is already selected."
    else:
        status = "All of these genes are already selected."
    return current + new_genes, "", status + report


def _pasted_genes_not_added_report(not_in_dataset, unknown):
    """Describe pasted names that were not added, for the status line.

    Genes that exist but have no data in the selected dataset are listed
    apart from names that match no gene. Run-together names (e.g.
    "AppApoe") show up among the unknown names as typed, which is enough to
    spot the missing separator; they are not split by guessing, since
    all-capital human symbols give no boundary to split on.
    """
    report = ""
    if not_in_dataset:
        report += f" Not in this dataset: {', '.join(not_in_dataset)}."
    if unknown:
        report += f" Unknown gene names: {', '.join(unknown)}."
    return report


# ---------------------------------------------------------------------------
# Callback 4: dataset -> reset group/sample-type/sex/age selections;
# gene selection is preserved across dataset changes (except on first load,
# where a valid ?gene=<name> URL param takes priority)
# ---------------------------------------------------------------------------


@callback(
    Output("gene-select", "value"),
    # Sent with the value, not left to update_gene_search: Dash 4's dropdown
    # drops a value that is not among its options, so when this value
    # reached the browser before update_gene_search's options, the URL genes
    # were removed again and the first plot drew nothing.
    Output("gene-select", "options", allow_duplicate=True),
    Output("plot-genes", "data"),
    Output("group-select", "options"),
    Output("group-select", "value"),
    Output("plot-sample-type-select", "options"),
    Output("plot-sample-type-select", "value"),
    Output("plot-sex-select", "options"),
    Output("plot-sex-select", "value"),
    Output("plot-age-select", "options"),
    Output("plot-age-select", "value"),
    Output("url-gene-applied", "data"),
    Input("dataset-selected", "data"),
    State("gene-select", "value"),
    State("url", "search"),
    State("url-gene-applied", "data"),
    prevent_initial_call="initial_duplicate",
)
def update_selectors(bioproject, current_genes, url_search, url_gene_applied):
    """Reset group, sample type, sex, and age selections when the dataset
    changes. The gene selection is handled specially:

    - On the very first load, valid ?gene=<name> URL params (from the
      landing-page search box or a shared link) take priority as the default.
    - On every subsequent dataset change, whatever genes the user currently
      has selected are preserved, rather than resetting to the first
      alphabetical gene or re-applying the original URL params.
    - Genes with no expression data in the selected dataset are dropped.
    - With neither, the gene box stays empty until the user types a gene.
    """

    if not bioproject:
        return [], no_update, [], [], [], [], [], [], [], [], [], url_gene_applied

    genotypes = _get_genotypes(bioproject)
    sample_types = _get_sample_types_for_dataset(bioproject)
    sexes = _get_sexes_for_dataset(bioproject)
    age_range_opts = _get_age_ranges_for_dataset(bioproject)

    # No default gene: the box stays empty unless the URL (home-page search
    # or chat link) or the user's current choice supplies genes. Genes not
    # in the selected dataset are dropped.
    current = _as_gene_list(current_genes)
    if not url_gene_applied:
        default_genes = _genes_in_dataset(
            _resolve_url_genes(url_search, bioproject) or current, bioproject
        )
        gene_applied = True
    else:
        default_genes = _genes_in_dataset(current, bioproject)
        gene_applied = url_gene_applied

    return (
        default_genes,
        [{"label": gene, "value": gene} for gene in default_genes],
        default_genes,  # plot-genes: draw at once, without the picking pause
        [{"label": g, "value": g} for g in genotypes],
        genotypes,
        [{"label": _readable_sample_type(st), "value": st} for st in sample_types],
        sample_types,
        [{"label": s, "value": s} for s in sexes],
        sexes,
        age_range_opts,
        [opt["value"] for opt in age_range_opts],
        gene_applied,
    )


# ---------------------------------------------------------------------------
# Callback 4b: dataset -> note when its samples combine several runs
# ---------------------------------------------------------------------------


def _count_combined_samples(bioproject: str) -> tuple[int, int]:
    """Return (samples combined from several runs, all samples) in a dataset."""
    session = SessionLocal()
    try:
        run_counts = (
            session.query(func.count(Run.id))
            .select_from(Sample)
            .join(Run, Run.sample_id == Sample.id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(Dataset.bioproject == bioproject)
            .group_by(Sample.id)
            .all()
        )
    finally:
        session.close()
    return sum(count > 1 for (count,) in run_counts), len(run_counts)


@callback(
    Output("combined-runs-note", "children"),
    Input("dataset-selected", "data"),
)
def update_combined_runs_note(bioproject):
    """Explain why samples list several run accessions, when any do."""
    if not bioproject:
        return []
    combined, total = _count_combined_samples(bioproject)
    if not combined:
        return []
    subject = (
        "Each sample in this dataset was"
        if combined == total
        else f"{combined} of the {total} samples in this dataset were"
    )
    return html.P(
        [
            f"{subject} sequenced in more than one run; runs are combined into"
            " one value per sample (see ",
            html.A("Research methodology", href="/about#methodology"),
            ").",
        ],
        className="plot-caption",
    )


# ---------------------------------------------------------------------------
# Callback 5: gene + groups + add-statistics choice -> render plot
# ---------------------------------------------------------------------------


_TRACK_OPTIONS = [
    {"label": "Sex", "value": "sex"},
    {"label": "Age", "value": "age"},
]


@callback(
    Output("heatmap-tracks-col", "style"),
    Output("heatmap-tracks", "options"),
    Input("gene-select", "value"),
    Input("plot-sex-select", "value"),
    Input("plot-age-select", "value"),
)
def toggle_heatmap_tracks(gene_value, selected_sexes, selected_age_ranges):
    """Show the heatmap-track checklist only when a heatmap is drawn.

    A track whose selected filter values are all missing ("Not provided" or
    "Not applicable") is left off the heatmap anyway, so its checkbox is
    removed; with no checkbox left, the whole checklist is hidden.
    """
    available = _available_tracks(selected_sexes, selected_age_ranges)
    options = [o for o in _TRACK_OPTIONS if o["value"] in available]
    if len(_as_gene_list(gene_value)) > 1 and options:
        return {}, options
    return {"display": "none"}, options


def _available_tracks(selected_sexes, selected_age_ranges):
    """Return the tracks ("sex", "age") the current filters can fill.

    An empty selection keeps the track: the plot shows a filter message then.
    """
    age_labels = [
        v[4:] or "Not provided" if v.startswith("raw:") else v
        for v in selected_age_ranges or []
    ]
    tracks = []
    for track, values in (("sex", selected_sexes or []), ("age", age_labels)):
        if not values or any(v not in MISSING_LABELS for v in values):
            tracks.append(track)
    return tracks


@callback(
    Output("expression-plot", "figure"),
    Output("download-meta", "children"),
    Output("plot-caption", "children"),
    Output("expression-plot", "style"),
    Output("plot-container", "className"),
    Input("dataset-selected", "data"),
    Input("plot-genes", "data"),
    Input("group-select", "value"),
    Input("plot-sample-type-select", "value"),
    Input("plot-sex-select", "value"),
    Input("plot-age-select", "value"),
    Input("stat-test", "value"),
    Input("heatmap-tracks", "value"),
    State("group-select", "options"),
    State("plot-age-select", "options"),
    running=[
        (
            Output("plot-loading-overlay", "style"),
            {"display": "flex"},
            {"display": "none"},
        )
    ],
)
def update_plot(
    bioproject,
    gene_value,
    selected_groups,
    selected_sample_types,
    selected_sexes,
    selected_age_ranges,
    add_stats,
    heatmap_tracks,
    all_group_options,
    age_options,
):
    """Render a violin plot for one gene, or a heatmap for several.

    One graph ("expression-plot") shows either, so the page's download and
    accessibility scripts find it; the heatmap sets its own height and drops
    the 16:9 box (class "plot-heatmap").
    """
    genes = _as_gene_list(gene_value)
    meta = _download_name(bioproject, genes)
    if bioproject and not genes:
        # On first load (no gene in the URL) or after the clear-all button,
        # prompt rather than leave a blank box.
        return _message_outputs(meta, _NO_GENES_MESSAGE)
    if not bioproject:
        return {}, meta, "", _VIOLIN_GRAPH_STYLE, ""
    if (
        not selected_groups
        or not selected_sample_types
        or not selected_sexes
        or not selected_age_ranges
    ):
        return _message_outputs(meta, _NO_FILTER_VALUES_MESSAGE)

    stable_palette = _stable_palette(all_group_options)
    show_stats = add_stats == "yes"
    if len(genes) > 1:
        return _update_heatmap(
            bioproject,
            genes,
            selected_groups,
            selected_sample_types,
            selected_sexes,
            selected_age_ranges,
            show_stats,
            stable_palette,
            age_options,
            _chosen_tracks(heatmap_tracks),
        )

    gene = genes[0]
    df = _get_tpm_data(
        bioproject, gene, selected_sample_types, selected_sexes, selected_age_ranges
    )
    if df.empty:
        return _message_outputs(
            meta, f"No samples match the current filters for {gene}."
        )

    all_genotypes = sorted(df["genotype"].unique())
    df = df[df["genotype"].isin(selected_groups)]

    group_order = [g for g in all_genotypes if g in selected_groups]
    fig = plot_tpm_violin_plotly(
        df,
        group_col="genotype",
        group_label="Group",
        group_order=group_order,
        show_stats=show_stats,
        title=f"{gene} expression by group",
        dataset_accession=bioproject,
        palette=stable_palette,
    )

    y_min, y_max = _get_tpm_range(bioproject, gene)
    pad = (y_max - y_min) * 0.05 if y_max > y_min else 0.5
    fig.update_layout(yaxis={"range": [y_min - pad, y_max + pad]})

    caption = _plot_caption(gene, group_order, df, show_stats)
    return fig, meta, caption, _VIOLIN_GRAPH_STYLE, ""


def _message_figure(message: str) -> go.Figure:
    """Return a blank figure showing ``message`` where the plot would be.

    Used instead of an empty figure, which Plotly draws as an empty grid, so
    the reason nothing is plotted is seen where people look for the plot.
    Each sentence starts a new line, since Plotly does not wrap text;
    assets/plot_reflow.js rewraps the annotation named "plot-message" to fit
    narrow plots (e.g. 400% zoom).
    """
    fig = go.Figure()
    fig.add_annotation(
        name="plot-message",
        text=message.replace(". ", ".<br>"),
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"family": "Arial", "size": 16},
    )
    fig.update_layout(
        xaxis={"visible": False},
        yaxis={"visible": False},
        plot_bgcolor="white",
        paper_bgcolor="white",
        margin={"l": 20, "r": 20, "t": 20, "b": 20},
    )
    return fig


def _message_outputs(meta, message):
    """Return update_plot outputs that show ``message`` in place of a plot.

    The caption repeats the message so screen readers announce it.
    """
    return _message_figure(message), meta, message, _VIOLIN_GRAPH_STYLE, ""


def _stable_palette(all_group_options) -> dict:
    """Assign group colours by position in the full group options list.

    Using every option (not just the selected ones) keeps a group's colour
    stable when other groups are removed from the filter, and gives the
    same colour in the violin plot and the heatmap's group track.
    """
    all_option_values = [opt["value"] for opt in (all_group_options or [])]
    return {
        g: DEFAULT_COLORS[i % len(DEFAULT_COLORS)]
        for i, g in enumerate(all_option_values)
    }


def _download_name(bioproject, genes) -> str:
    """Return the file-name stem for the PNG and CSV downloads.

    One gene (violin plot) is named; a heatmap is named by its gene count,
    so the file name stays short however many genes are selected (the
    genes are listed in the CSV and the plot itself).
    """
    if not bioproject or not genes:
        return ""
    if len(genes) == 1:
        return f"{bioproject}_{genes[0]}"
    return f"{bioproject}_heatmap_{len(genes)}_genes"


def _chosen_tracks(heatmap_tracks):
    """Return the annotation columns to draw: group, then the ticked tracks.

    None (e.g. before the checklist has rendered) means the default of all.
    """
    ticked = ["sex", "age"] if heatmap_tracks is None else heatmap_tracks
    return ["genotype"] + [c for c in ("sex", "age") if c in ticked]


def _update_heatmap(
    bioproject,
    genes,
    selected_groups,
    selected_sample_types,
    selected_sexes,
    selected_age_ranges,
    show_stats,
    stable_palette,
    age_options,
    tracks=("genotype", "sex", "age"),
):
    """Build the heatmap outputs of update_plot for two or more genes."""
    meta = _download_name(bioproject, genes)
    if len(genes) > _MAX_HEATMAP_GENES:
        # Plot nothing rather than silently dropping genes the user chose.
        return _message_outputs(meta, _too_many_genes_message(genes))

    df = _get_heatmap_data(
        bioproject, genes, selected_sample_types, selected_sexes, selected_age_ranges
    )
    df = df[df["genotype"].isin(selected_groups)]
    if df.empty:
        return _message_outputs(
            meta, "No samples match the current filters for the selected genes."
        )

    group_order = [g for g in sorted(df["genotype"].unique()) if g in selected_groups]
    # Age shades follow the age filter's order (youngest first).
    selected_ages = set(selected_age_ranges)
    age_order = [
        opt["label"] for opt in (age_options or []) if opt["value"] in selected_ages
    ]
    plotted_genes = [g for g in genes if g in set(df["gene"])]
    fig = plot_tpm_heatmap_plotly(
        df,
        sample_col="run",
        gene_col="gene",
        value_col="TPM",
        annotation_cols=list(tracks),
        annotation_labels=_HEATMAP_LABELS,
        annotation_palettes={
            "genotype": stable_palette,
            "sex": SEX_PALETTE,
            "age": ordered_palette(age_order),
        },
        split_col="genotype",
        split_order=group_order,
        stats_col="genotype" if show_stats else None,
        title=f"Expression of {len(plotted_genes)} genes by group",
        dataset_accession=bioproject,
    )
    caption = _heatmap_caption(genes, df, group_order, show_stats, tracks)
    style = {"width": "100%", "height": f"{fig.layout.height}px"}
    return fig, meta, caption, style, "plot-heatmap"


_HEATMAP_LABELS = {"genotype": "Group", "sex": "Sex", "age": "Age"}


def _too_many_genes_message(genes) -> str:
    """Say that the selection is over the heatmap's gene limit."""
    return (
        f"{len(genes)} genes are selected, which is more than the"
        f" {_MAX_HEATMAP_GENES} the heatmap can show. Remove some genes to plot."
    )


def _heatmap_caption(
    genes, df, group_order, show_stats, tracks=("genotype", "sex", "age")
):
    """Describe the heatmap (and its statistics) in plain text.

    This is the screen-reader description of the figure, so it names what
    each part shows, which genes are blank or missing, and what the stars
    test, including that the adjustment covers only the genes selected.
    """
    plotted = [g for g in genes if g in set(df["gene"])]
    missing = [g for g in genes if g not in set(plotted)]
    shown = _shown_tracks(df, tracks)
    # Tracks the user left ticked but that have no data; unticked tracks are
    # the user's choice and need no explanation.
    hidden = [c for c in tracks if c not in shown]
    n_samples = df["run"].nunique()
    n_groups = len(group_order)
    groups = ", ".join(f'"{g}"' for g in group_order)
    sentences = [
        f"Heatmap of log\u2082(TPM + 1), scaled per gene to a z-score across"
        f" samples, for {len(plotted)} genes ({', '.join(plotted)}) in"
        f" {_plural(n_samples, 'sample')} from {_plural(n_groups, 'group')}:"
        f" {groups}.",
        "Samples are split by group and clustered within each group; genes"
        " are clustered. Color tracks above the heatmap show each sample's"
        f" {join_and([_HEATMAP_LABELS[c].lower() for c in shown])}.",
    ]
    if len(hidden) == 1:
        sentences.append(
            f"{_HEATMAP_LABELS[hidden[0]]} is not shown because it is not"
            " provided for any of these samples."
        )
    elif hidden:
        sentences.append(
            f"{join_and([_HEATMAP_LABELS[c] for c in hidden])} are not shown"
            " because they are not provided for any of these samples."
        )
    blank = constant_genes(build_expression_matrix(df, "run", "gene", "TPM"))
    if blank:
        sentences.append(
            "Left blank because their expression does not vary across these"
            f" samples: {', '.join(blank)}."
        )
    if missing:
        sentences.append(f"No data for: {', '.join(missing)}.")
    if show_stats:
        sentences.append(_heatmap_stats_sentence(df, group_order, shown))
    return " ".join(sentences)


def _shown_tracks(df, tracks=("genotype", "sex", "age")):
    """Return the annotation columns the heatmap draws for these samples.

    Of the chosen ``tracks``, the component leaves out any that is "Not
    provided" for every sample (group is always kept); the caption follows
    the same rule.
    """
    columns = list(tracks)
    meta = sample_annotations(df, "run", columns)
    return informative_annotations(meta, columns, keep=["genotype"])


def _heatmap_stats_sentence(df, group_order, shown=("genotype", "sex", "age")):
    """Summarise which genes differ between groups, and how that was tested."""
    table = gene_stats(df, "gene", "TPM", "genotype", group_order)
    tested = table[table["p_value"].notna()]
    if table["test"].dropna().empty:
        return "Statistics need 2 or more groups."
    test = table["test"].dropna().iloc[0]
    method = (
        f"{test}, Benjamini-Hochberg adjusted across the"
        f" {_plural(len(tested), 'gene')} tested here only, not genome-wide"
    )
    hits = tested[tested["p_adjusted"] < 0.05].sort_values("p_adjusted")
    # Only groups are tested; say so, so a star is not read as a sex or age
    # effect. Name only the other tracks that are shown.
    others = [_HEATMAP_LABELS[c].lower() for c in shown if c != "genotype"]
    if not others:
        scope = "Only groups were tested."
    elif len(others) == 1:
        scope = f"Only groups were tested; {others[0]} was not."
    else:
        scope = f"Only groups were tested; {join_and(others)} were not."
    if hits.empty:
        return (
            f"No gene differs between groups at adjusted p < 0.05 ({method})."
            f" {scope}"
        )
    listed = "; ".join(
        f"{gene} (adjusted p = {row['p_adjusted']:.3g})"
        for gene, row in hits.iterrows()
    )
    return f"Stars mark genes that differ between groups ({method}): {listed}. {scope}"


def _plot_caption(gene, group_order, df, show_stats):
    """Describe the plotted data (and stats result) in plain text."""
    n_groups = len(group_order)
    group_word = "group" if n_groups == 1 else "groups"
    # Quoted, because group names can contain commas and semicolons.
    groups = ", ".join(f'"{g}"' for g in group_order)
    caption = (
        f"Violin plot of log\u2081\u2080(TPM + 1) for {gene} across "
        f"{n_groups} {group_word}: {groups}."
    )
    if show_stats:
        summary = stat_summary(df, "genotype", "TPM", group_order)
        # Capitalised so it reads as its own sentence after the description.
        caption += f" {summary[0].upper()}{summary[1:]}."
    return caption


# ---------------------------------------------------------------------------
# Callback 6: gene + groups -> populate accessible data table
# ---------------------------------------------------------------------------


@callback(
    Output("table-status", "children"),
    Output("table-heading", "children"),
    Output("tpm-data-table", "children"),
    Output("csv-header", "children"),
    Input("dataset-selected", "data"),
    Input("plot-genes", "data"),
    Input("group-select", "value"),
    Input("plot-sample-type-select", "value"),
    Input("plot-sex-select", "value"),
    Input("plot-age-select", "value"),
    Input("stat-test", "value"),
    running=[
        (
            Output("table-loading-overlay", "style"),
            {"display": "flex"},
            {"display": "none"},
        )
    ],
)
def update_table(
    bioproject,
    gene_value,
    selected_groups,
    selected_sample_types,
    selected_sexes,
    selected_age_ranges,
    add_stats,
):
    """Build a per-genotype summary table of log10(TPM+1) statistics.

    No-data states are reported via the sibling #table-status paragraph rather
    than an html.Caption inside the table.  A table that contains only a
    caption (no <th> elements) is misidentified as a layout table by axe-core,
    which then flags the caption as a WCAG violation.
    """
    genes = _as_gene_list(gene_value)
    gene = genes[0] if genes else None
    if (
        not bioproject
        or not gene
        or not selected_groups
        or not selected_sample_types
        or not selected_sexes
        or not selected_age_ranges
    ):
        return (
            "No data to display. Select a dataset, gene, and groups.",
            [],
            [],
            "",
        )

    show_stats = add_stats == "yes"
    if len(genes) > _MAX_HEATMAP_GENES:
        return _too_many_genes_message(genes), [], [], ""
    if len(genes) > 1:
        return _update_heatmap_table(
            bioproject,
            genes,
            selected_groups,
            selected_sample_types,
            selected_sexes,
            selected_age_ranges,
            show_stats,
        )

    df = _get_tpm_data(
        bioproject, gene, selected_sample_types, selected_sexes, selected_age_ranges
    )
    if df.empty:
        return (
            "No expression data found for the current selection.",
            [],
            [],
            "",
        )

    df = df[df["genotype"].isin(selected_groups)]

    df["log_tpm"] = df["TPM"].apply(lambda x: math.log10(x + 1))
    summary = (
        df.groupby("genotype")
        .agg(
            n=("log_tpm", "count"),
            Max=("log_tpm", "max"),
            Q3=("log_tpm", lambda x: quartiles(x)[2]),
            Median=("log_tpm", "median"),
            Q1=("log_tpm", lambda x: quartiles(x)[0]),
            Min=("log_tpm", "min"),
        )
        .reset_index()
    )

    group_order = sorted(df["genotype"].unique())
    csv_header = _csv_header(gene, bioproject, group_order, df, show_stats)

    table = [
        html.Thead(
            html.Tr(
                [
                    html.Th("Group (n)", scope="col"),
                    html.Th("Max log10(TPM+1)", scope="col"),
                    html.Th("Q3 log10(TPM+1)", scope="col"),
                    html.Th("Median log10(TPM+1)", scope="col"),
                    html.Th("Q1 log10(TPM+1)", scope="col"),
                    html.Th("Min log10(TPM+1)", scope="col"),
                ]
            )
        ),
        html.Tbody(
            [
                html.Tr(
                    [
                        html.Td(f"{row['genotype']} ({row['n']})"),
                        html.Td(
                            [
                                html.Span(
                                    f"{row['Max']:.4f}",
                                    **{"aria-hidden": "true"},
                                ),
                                html.Span(
                                    _aria_decimal(row["Max"]),
                                    className="visually-hidden",
                                ),
                            ]
                        ),
                        html.Td(
                            [
                                html.Span(
                                    f"{row['Q3']:.4f}",
                                    **{"aria-hidden": "true"},
                                ),
                                html.Span(
                                    _aria_decimal(row["Q3"]),
                                    className="visually-hidden",
                                ),
                            ]
                        ),
                        html.Td(
                            [
                                html.Span(
                                    f"{row['Median']:.4f}",
                                    **{"aria-hidden": "true"},
                                ),
                                html.Span(
                                    _aria_decimal(row["Median"]),
                                    className="visually-hidden",
                                ),
                            ]
                        ),
                        html.Td(
                            [
                                html.Span(
                                    f"{row['Q1']:.4f}",
                                    **{"aria-hidden": "true"},
                                ),
                                html.Span(
                                    _aria_decimal(row["Q1"]),
                                    className="visually-hidden",
                                ),
                            ]
                        ),
                        html.Td(
                            [
                                html.Span(
                                    f"{row['Min']:.4f}",
                                    **{"aria-hidden": "true"},
                                ),
                                html.Span(
                                    _aria_decimal(row["Min"]),
                                    className="visually-hidden",
                                ),
                            ]
                        ),
                    ]
                )
                for _, row in summary.iterrows()
            ]
        ),
    ]
    heading = _table_heading(gene, bioproject, group_order, df, show_stats)
    return "", heading, table, csv_header


def _update_heatmap_table(
    bioproject,
    genes,
    selected_groups,
    selected_sample_types,
    selected_sexes,
    selected_age_ranges,
    show_stats,
):
    """Build the table outputs of update_table for two or more genes.

    One row per sample (Sample, Group, Sex, Age, then one TPM column per
    gene), so the CSV download holds the values behind every heatmap cell.
    """
    df = _get_heatmap_data(
        bioproject, genes, selected_sample_types, selected_sexes, selected_age_ranges
    )
    df = df[df["genotype"].isin(selected_groups)]
    if df.empty:
        return "No expression data found for the current selection.", [], [], ""
    group_order = sorted(df["genotype"].unique())
    plotted = [g for g in genes if g in set(df["gene"])]
    stats_table = (
        gene_stats(df, "gene", "TPM", "genotype", group_order) if show_stats else None
    )
    heading = _heatmap_table_heading(bioproject, plotted, df, group_order, stats_table)
    table = _heatmap_table_rows(df, plotted, group_order)
    csv_header = _heatmap_csv_header(bioproject, plotted, stats_table)
    return "", heading, table, csv_header


def _heatmap_table_rows(df, genes, group_order):
    """Return the wide table: a header row, then one row per sample.

    Samples are ordered by group, then run accession. A gene with no value
    for a sample gets an empty cell.
    """
    meta = (
        df[["run", "genotype", "sex", "age"]]
        .drop_duplicates("run")
        .assign(_group=lambda d: d["genotype"].map(group_order.index))
        .sort_values(["_group", "run"])
    )
    tpm = df.pivot(index="run", columns="gene", values="TPM")
    header = ["Sample", "Group", "Sex", "Age"] + [f"{g} TPM" for g in genes]
    body = []
    for _, sample in meta.iterrows():
        sample_tpm = tpm.loc[sample["run"]]
        values = [
            "" if pd.isna(sample_tpm.get(g)) else f"{sample_tpm.get(g):.2f}"
            for g in genes
        ]
        cells = [sample["run"], sample["genotype"], sample["sex"], sample["age"]]
        body.append(html.Tr([html.Td(cell) for cell in cells + values]))
    return [
        html.Thead(html.Tr([html.Th(h, scope="col") for h in header])),
        html.Tbody(body),
    ]


def _heatmap_table_heading(bioproject, genes, df, group_order, stats_table):
    """Build the table title and subtitle for the multi-gene table.

    Mirrors the heatmap title; with stats on, the subtitle counts the genes
    that differ between groups after BH adjustment.
    """
    n_samples = df["run"].nunique()
    parts = [
        f"Dataset {bioproject}",
        _plural(n_samples, "sample"),
        _plural(len(group_order), "group"),
        "TPM per sample",
    ]
    if stats_table is not None:
        parts.append(_heatmap_stats_summary(stats_table))
    return [
        html.P(
            f"Expression of {len(genes)} genes by group",
            id="table-heading-title",
            className="table-title",
        ),
        html.P(
            SUBTITLE_SEPARATOR.join(parts),
            className="table-subtitle",
            role="status",
        ),
    ]


def _heatmap_stats_summary(stats_table):
    """Return e.g. "2 of 9 tested genes differ between groups (adjusted p < 0.05)"."""
    tests = stats_table["test"].dropna()
    if tests.empty:
        return "Statistics need 2 or more groups"
    tested = stats_table["p_value"].notna().sum()
    hits = (stats_table["p_adjusted"] < 0.05).sum()
    return (
        f"{hits} of {tested} tested genes differ between groups"
        f" ({tests.iloc[0]} with BH-adjusted p < 0.05)"
    )


def _heatmap_csv_header(bioproject, genes, stats_table):
    """Return the "#" lines for the top of the multi-gene CSV download.

    A title line; with stats on, a method line and one result line per gene.
    Commas are removed so each line stays in one spreadsheet cell.
    """
    lines = [
        f"Expression of {len(genes)} genes in dataset {bioproject} as TPM per sample"
    ]
    if stats_table is not None:
        tests = stats_table["test"].dropna()
        if tests.empty:
            lines.append(
                "Statistical test not applicable because 2 or more groups are needed"
            )
        else:
            tested = int(stats_table["p_value"].notna().sum())
            lines.append(
                "Group differences per gene (sex and age not tested):"
                f" {tests.iloc[0]} test with Benjamini-Hochberg adjustment across"
                f" the {tested} genes tested here only (not genome-wide)"
            )
            for gene in genes:
                row = stats_table.loc[gene]
                if pd.isna(row["p_value"]):
                    lines.append(f"{gene}: not tested (no variation across samples)")
                else:
                    lines.append(
                        f"{gene}: p = {row['p_value']:.3g} adjusted p ="
                        f" {row['p_adjusted']:.3g}"
                    )
    return "\n".join("# " + line.replace(",", "") for line in lines)


def _stats_sentence(df, group_order):
    """Describe the test result as one plain-text sentence (no commas)."""
    test_name, pval = stat_result(df, "genotype", "TPM", group_order)
    if test_name is None:
        return "Statistical test not applicable because 2 or more groups are needed."
    n_groups = len(group_order)
    if pval is None:
        return f"{test_name} test across {n_groups} groups: p-value not computable."
    return f"{test_name} test across {n_groups} groups: p = {pval:.3g}."


def _table_heading(gene, bioproject, group_order, df, show_stats):
    """Build the table title line plus a smaller subtitle line.
    Mirrors the plot title: e.g. "Pkd2 expression by group" over
    "Dataset PRJNA1 · 10 samples · 3 groups · Kruskal-Wallis, p=0.0349".
    The title names the table (aria-labelledby); the subtitle has
    role=status so a stats change is announced. Kept outside the table's
    scroll box so it stays visible at 400% zoom.
    """
    n_samples = len(df)
    n_groups = len(group_order)
    parts = [
        f"Dataset {bioproject}",
        f"{n_samples} sample{'' if n_samples == 1 else 's'}",
        f"{n_groups} group{'' if n_groups == 1 else 's'}",
    ]
    if show_stats:
        summary = stat_summary(df, "genotype", "TPM", group_order)
        parts.append(f"{summary[0].upper()}{summary[1:]}")
    return [
        html.P(
            f"{gene} expression by group",
            id="table-heading-title",
            className="table-title",
        ),
        html.P(
            SUBTITLE_SEPARATOR.join(parts),
            className="table-subtitle",
            role="status",
        ),
    ]


def _csv_header(gene, bioproject, group_order, df, show_stats):
    """Return the "#" lines for the top of the CSV download.

    A title line plus, with stats on, the stats line. Each starts with "#" so
    R (comment.char = "#") and pandas (comment="#") skip them, and commas are
    removed so each line stays in one spreadsheet cell.
    """
    lines = [f"Expression of {gene} in dataset {bioproject} as log10(TPM+1) per group"]
    if show_stats:
        lines.append(_stats_sentence(df, group_order).rstrip("."))
    return "\n".join("# " + line.replace(",", "") for line in lines)
