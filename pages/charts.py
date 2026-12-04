# Charts page: TPM violin plot (one gene) or heatmap (several genes) driven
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
from sqlalchemy import and_, func, or_

from components.footer import footer
from components.page_header import create_page_header
from components.section_header import section_header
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
    stat_result,
    stat_summary,
)
from db.connection import SessionLocal
from db.models import Dataset, Gene, Sample, SampleGene

dash.register_page(__name__, path="/charts")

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
    "Select at least one group, sample type, sex and age to plot."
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


def _get_all_underlying_variants() -> list[str]:
    """Return sorted list of distinct known underlying_variant values.

    Excludes null, Not provided, and Not applicable; those are handled by
    include_unknown_variant.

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
    """Return the (min, max) age in days from all non-null age_range values.

    Uses PostgreSQL lower() and upper() to extract the bounds of the NUMRANGE
    column. Falls back to (0, 365) if no age data exists.
    """
    session = SessionLocal()
    try:
        min_val = (
            session.query(func.min(func.lower(Sample.age_range)))
            .filter(Sample.age_range.isnot(None))
            .scalar()
        )
        max_val = (
            session.query(func.max(func.upper(Sample.age_range)))
            .filter(Sample.age_range.isnot(None))
            .scalar()
        )
        if min_val is None or max_val is None:
            return 0, 365
        return int(min_val), int(max_val)
    finally:
        session.close()


def _get_datasets_by_filters(
    scientific_names: list[str],
    underlying_variants: list[str],
    sample_types: list[str],
    sexes: list[str],
    age_range: tuple[int, int],
    include_unknown_age: bool,
    include_unknown_sex: bool,
    include_unknown_variant: bool,
    require_wildtype: bool,
) -> list[str]:
    """Return sorted bioproject accessions matching all active filters.

    A dataset qualifies when it contains at least one sample whose
    scientific_name, underlying_variant, sample_type, and sex are all in
    the respective selected sets AND whose age satisfies the age condition.
    When include_unknown_age is True, samples with a null age_range pass
    the age condition unconditionally. When include_unknown_sex is True,
    samples with a null or 'Not provided' sex also pass the sex condition.
    When include_unknown_variant is True, samples with a null or 'Not
    provided' underlying_variant also pass the variant condition.
    When require_wildtype is True, only datasets that contain at least one
    wild-type sample are included.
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
    if include_unknown_variant:
        variant_cond = or_(
            Sample.underlying_variant.in_(underlying_variants),
            Sample.underlying_variant.is_(None),
            Sample.underlying_variant.in_(["Not provided", "Not applicable"]),
        )
    else:
        variant_cond = Sample.underlying_variant.in_(underlying_variants)
    session = SessionLocal()
    try:
        rows = (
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
        result = [r[0] for r in rows]
        if require_wildtype:
            wt_bps = {
                r[0]
                for r in session.query(Dataset.bioproject)
                .join(Sample, Sample.dataset_id == Dataset.id)
                .filter(Sample.underlying_variant == _WILDTYPE_VALUE)
                .distinct()
                .all()
            }
            result = [bp for bp in result if bp in wt_bps]
        return result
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
    if include_unknown_variant:
        variant_cond = or_(
            Sample.underlying_variant.in_(underlying_variants),
            Sample.underlying_variant.is_(None),
            Sample.underlying_variant.in_(["Not provided", "Not applicable"]),
        )
    else:
        variant_cond = Sample.underlying_variant.in_(underlying_variants)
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


def _search_genes(search: str) -> list[str]:
    """Return up to 50 gene names matching the search prefix.

    All datasets share the same Ensembl annotation, so no dataset filter is
    needed. Querying the gene table directly avoids an expensive join against
    the 21M-row sample_gene table.
    """
    session = SessionLocal()
    try:
        query = session.query(Gene.gene_name).filter(Gene.gene_name.isnot(None))
        if search:
            query = query.filter(Gene.gene_name.ilike(f"{search}%"))
        return [
            r[0] for r in query.order_by(Gene.gene_name).limit(_GENE_SEARCH_LIMIT).all()
        ]
    finally:
        session.close()


def _url_gene_candidates(url_search: str | None) -> list[str]:
    """Return the gene names written in a charts URL, in order, deduplicated.

    Accepts ?gene=Pkd1, ?gene=Pkd1,Pkd2 and repeated ?gene= parameters.
    """
    params = parse_qs((url_search or "").lstrip("?"))
    names = [
        name.strip()
        for raw in params.get("gene", [])
        for name in raw.split(",")
        if name.strip()
    ]
    return list(dict.fromkeys(names))


def _resolve_url_genes(url_search: str | None) -> list[str]:
    """Return the '?gene=...' URL genes that match real genes in the database.

    Matching is case-insensitive and exact; results keep the URL order and
    the database spelling. Used to pre-select genes when the landing-page
    search box or a shared link opens this page.
    """
    return _resolve_gene_names(_url_gene_candidates(url_search))


# Separators in a pasted gene list: commas, semicolons and any whitespace
# (spaces, tabs). The dropdown's search box is a one-line input, so the
# browser would delete line breaks from pasted text; assets/gene_paste.js
# turns them into spaces first.
_GENE_LIST_SEPARATORS = re.compile(r"[,;\s]+")


# Added to "not found" reports: names run together without a separator
# (e.g. "AppApoe") are the likeliest cause, and are not split by guessing
# because human symbols (all capitals) give no boundary to split on.
_SEPARATOR_HINT = "Separate gene names with spaces, commas or line breaks."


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


def _resolve_gene_names(candidates: list[str]) -> list[str]:
    """Return the candidates that match real genes in the database.

    Matching is case-insensitive and exact; results keep the candidate order
    and the database spelling.
    """
    if not candidates:
        return []
    session = SessionLocal()
    try:
        rows = (
            session.query(Gene.gene_name)
            .filter(func.lower(Gene.gene_name).in_([c.lower() for c in candidates]))
            .all()
        )
    finally:
        session.close()
    by_lower = {name.lower(): name for (name,) in rows if name}
    return [by_lower[c.lower()] for c in candidates if c.lower() in by_lower]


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
# chart links (built by components.chat_assistant.build_chart_link). Each may
# repeat, e.g. ?sex=female&sex=male.
_URL_LIST_FILTERS = ("scientific_name", "sex", "underlying_variant", "sample_type")


def _parse_url_number(raw: str | None) -> float | None:
    """Return raw as a finite float, or None if missing or not a number."""
    try:
        number = float(raw) if raw is not None else None
    except ValueError:
        return None
    return number if number is not None and math.isfinite(number) else None


def _parse_url_filters(url_search: str | None) -> dict:
    """Return the dataset-filter settings carried in a charts URL query.

    Keys: "datasets" (upper-cased BioProject accessions from the
    comma-separated ?datasets= list, in the order given), one list per name
    in _URL_LIST_FILTERS, and "min_age_days"/"max_age_days" (float or None).
    Absent or malformed parameters come back empty or None.
    """
    params = parse_qs((url_search or "").lstrip("?"))
    accessions = [
        accession.strip().upper()
        for raw in params.get("datasets", [])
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
            session.query(Sample.genotype, SampleGene.tpm)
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
                Sample.run,
                Gene.gene_name,
                SampleGene.tpm,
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
        rows = query.all()
    finally:
        session.close()
    return pd.DataFrame(
        [
            {
                "run": run,
                "gene": gene,
                "TPM": tpm,
                "genotype": genotype,
                "sex": sex,
                "age": _age_label(age_lo, age_hi, age_raw),
            }
            for run, gene, tpm, genotype, sex, age_lo, age_hi, age_raw in rows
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
            session.query(SampleGene.tpm)
            .join(Gene, Gene.id == SampleGene.gene_id)
            .join(Sample, Sample.id == SampleGene.sample_id)
            .join(Dataset, Dataset.id == Sample.dataset_id)
            .filter(
                Dataset.bioproject == bioproject,
                Gene.gene_name == gene_name,
                Sample.genotype.isnot(None),
                SampleGene.tpm.isnot(None),
            )
            .all()
        )
    finally:
        session.close()
    if not rows:
        return 0.0, 1.0
    values = [math.log10(r[0] + 1) for r in rows]
    return min(values), max(values)


# ---------------------------------------------------------------------------
# Pre-load initial state so dropdowns are populated on first render
# ---------------------------------------------------------------------------

try:
    _all_scientific_names = _get_all_scientific_names()
except Exception as exc:
    log.warning("Could not load scientific names from database: %s", exc)
    _all_scientific_names = []

try:
    _all_underlying_variants = _get_all_underlying_variants()
except Exception as exc:
    log.warning("Could not load underlying variants from database: %s", exc)
    _all_underlying_variants = []

try:
    _all_sample_types = _get_all_sample_types()
except Exception as exc:
    log.warning("Could not load sample types from database: %s", exc)
    _all_sample_types = []

try:
    _all_sexes = _get_all_sexes()
except Exception as exc:
    log.warning("Could not load sex values from database: %s", exc)
    _all_sexes = []

try:
    _age_min, _age_max = _get_age_range_bounds()
except Exception as exc:
    log.warning("Could not load age range bounds from database: %s", exc)
    _age_min, _age_max = 0, 365

try:
    _datasets = _get_datasets()
except Exception as exc:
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
    except Exception as exc:
        log.warning("Could not load initial plot parameter options: %s", exc)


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
                        html.Section(
                            [
                                section_header(
                                    title="Dataset Filter",
                                    tooltip_text=(
                                        "Use the dataset filters to control which "
                                        "data are included in your results."
                                    ),
                                    header_id="dataset-filter",
                                    heading_id="dataset-filter-title",
                                ),
                                html.P(
                                    [
                                        "Some values are shown as Not provided or Not "
                                        "applicable. Learn what Not provided and Not "
                                        "applicable mean ",
                                        html.A(
                                            "here",
                                            href="/about#missing-values",
                                            **{"aria-label": "here: what Not provided and Not applicable mean (About page)"},
                                        ),
                                        ".",
                                    ],
                                    id="missing-values-note",
                                    className="small",
                                ),
                                # Row 1: Scientific Name | Sex | Age Range (wider)
                                dbc.Row(
                                    [
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Scientific name",
                                                    id="scientific-name-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="scientific-name-select",
                                                    options=[
                                                        {
                                                            "label": name,
                                                            "value": name,
                                                        }
                                                        for name in (
                                                            _all_scientific_names
                                                        )
                                                    ],
                                                    value=_all_scientific_names,
                                                    multi=True,
                                                ),
                                            ],
                                            md=3,
                                        ),
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Sex",
                                                    id="sex-select-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="sex-select",
                                                    options=[
                                                        {"label": s, "value": s}
                                                        for s in _all_sexes
                                                    ],
                                                    value=_all_sexes,
                                                    multi=True,
                                                ),
                                                dbc.Checklist(
                                                    id="include-unknown-sex",
                                                    options=[
                                                        {
                                                            "label": (
                                                                "Include datasets with sex "
                                                                "Not provided or "
                                                                "Not applicable"
                                                            ),
                                                            "value": "include",
                                                        }
                                                    ],
                                                    value=["include"],
                                                    className="mt-2",
                                                ),
                                            ],
                                            md=3,
                                        ),
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Age range",
                                                    className="fw-semibold",
                                                ),
                                                html.Div(
                                                    [
                                                        # Minimum – maximum stay on one line;
                                                        # the unit wraps below them when narrow.
                                                        html.Div(
                                                            [
                                                                html.Label(
                                                                    "Minimum",
                                                                    htmlFor="age-min-input",
                                                                    className="visually-hidden",
                                                                ),
                                                                dcc.Input(
                                                                    id="age-min-input",
                                                                    type="text",
                                                                    inputMode="numeric",
                                                                    debounce=True,
                                                                    value=_age_min,
                                                                    style={
                                                                        "flex": "1 1 0",
                                                                        "minWidth": "3rem",
                                                                    },
                                                                ),
                                                                html.Span(
                                                                    "–",
                                                                    className="px-1",
                                                                ),
                                                                html.Label(
                                                                    "Maximum",
                                                                    htmlFor="age-max-input",
                                                                    className="visually-hidden",
                                                                ),
                                                                dcc.Input(
                                                                    id="age-max-input",
                                                                    type="text",
                                                                    inputMode="numeric",
                                                                    debounce=True,
                                                                    value=_age_max,
                                                                    style={
                                                                        "flex": "1 1 0",
                                                                        "minWidth": "3rem",
                                                                    },
                                                                ),
                                                            ],
                                                            className=(
                                                                "d-flex align-items-center gap-2"
                                                            ),
                                                            style={"flex": "1 1 8rem"},
                                                        ),
                                                        # Unit label and dropdown wrap together
                                                        # (label above dropdown if narrower).
                                                        html.Div(
                                                            [
                                                                html.Label(
                                                                    "Unit",
                                                                    id="age-unit-label",
                                                                    className=(
                                                                        "fw-semibold "
                                                                        "text-nowrap"
                                                                    ),
                                                                ),
                                                                dcc.Dropdown(
                                                                    id="age-unit",
                                                                    options=[
                                                                        {
                                                                            "label": "days",
                                                                            "value": "days",
                                                                        },
                                                                        {
                                                                            "label": "weeks",
                                                                            "value": "weeks",
                                                                        },
                                                                        {
                                                                            "label": "months",
                                                                            "value": "months",
                                                                        },
                                                                        {
                                                                            "label": "years",
                                                                            "value": "years",
                                                                        },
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
                                                                "d-flex flex-wrap "
                                                                "align-items-center gap-2"
                                                            ),
                                                            style={
                                                                "flex": "1.3 1 9rem"
                                                            },
                                                        ),
                                                    ],
                                                    className=(
                                                        "d-flex flex-wrap align-items-center "
                                                        "gap-2 mt-1"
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
                                                                "Not provided or "
                                                                "Not applicable"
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
                                    ],
                                    className="g-3 mb-3",
                                ),
                                # Row 2: Underlying Variant | Sample Type
                                dbc.Row(
                                    [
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
                                                        {
                                                            "label": v,
                                                            "value": v,
                                                        }
                                                        for v in (
                                                            _all_underlying_variants
                                                        )
                                                    ],
                                                    value=_all_underlying_variants,
                                                    multi=True,
                                                ),
                                                dbc.Checklist(
                                                    id="include-unknown-variant",
                                                    options=[
                                                        {
                                                            "label": (
                                                                "Include datasets with underlying variant "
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
                                                            "label": (
                                                                _readable_sample_type(
                                                                    st
                                                                )
                                                            ),
                                                            "value": st,
                                                        }
                                                        for st in (_all_sample_types)
                                                    ],
                                                    value=_all_sample_types,
                                                    multi=True,
                                                ),
                                            ],
                                            md=6,
                                        ),
                                    ],
                                    className="g-3 mb-3",
                                ),
                            ],
                            className="section-card",
                        ),
                        html.Div(
                            [
                                html.Div(
                                    [
                                        section_header(
                                            "Found Dataset(s)",
                                            header_id="found-dataset-heading",
                                        ),
                                        html.Label("Dataset", id="dataset-table-label"),
                                        html.Span(
                                            id="dataset-count",
                                            style={
                                                "marginLeft": "8px",
                                                "color": "#555",
                                                "fontSize": "0.9em",
                                            },
                                        ),
                                        # Same muted style as the count, so the
                                        # (n) explanation reads as part of that line.
                                        html.Span(
                                            " · Values in parentheses, (n), are "
                                            "sample counts.",
                                            id="sample-count-note",
                                            style={
                                                "color": "#555",
                                                "fontSize": "0.9em",
                                            },
                                        ),
                                    ],
                                    style={"marginBottom": "4px"},
                                ),
                                html.Div(
                                    [
                                        html.Span(
                                            "Showing only the datasets from the "
                                            "data assistant's answer. "
                                        ),
                                        html.Button(
                                            "Show all datasets",
                                            id="clear-dataset-limit",
                                            n_clicks=0,
                                            className=(
                                                "btn btn-link btn-sm p-0 align-baseline"
                                            ),
                                        ),
                                    ],
                                    id="dataset-limit-notice",
                                    hidden=True,
                                    className="small mb-2",
                                ),
                                html.Div(
                                    html.Table(
                                        [
                                            html.Thead(
                                                html.Tr(
                                                    [
                                                        html.Th("Select", scope="col"),
                                                        html.Th(
                                                            "BioProject ID", scope="col"
                                                        ),
                                                        html.Th(
                                                            "Scientific Name (n)",
                                                            scope="col",
                                                        ),
                                                        html.Th(
                                                            "Underlying Variant (n)",
                                                            scope="col",
                                                        ),
                                                        html.Th(
                                                            "Sample Type (n)",
                                                            scope="col",
                                                        ),
                                                        html.Th("Sex (n)", scope="col"),
                                                        html.Th(
                                                            "Groups (n)", scope="col"
                                                        ),
                                                        html.Th("Age (n)", scope="col"),
                                                    ]
                                                )
                                            ),
                                            html.Tbody(id="dataset-table-body"),
                                        ],
                                        id="dataset-table",
                                        **{"aria-labelledby": "dataset-table-label"},
                                    ),
                                    id="dataset-table-wrapper",
                                    style={"maxHeight": "650px", "overflowY": "auto"},
                                    role="region",
                                    tabIndex=0,
                                    **{"aria-label": "Dataset selection table"},
                                ),
                                dcc.Store(
                                    id="dataset-selected",
                                    data=_datasets[0] if _datasets else None,
                                ),
                                dcc.Store(id="url-gene-applied", data=False),
                                # Datasets a chat link limited the table to
                                # (None = no limit).
                                dcc.Store(id="url-datasets", data=None),
                            ],
                            className="section-card",
                            style={"marginBottom": "16px"},
                        ),
                    ],
                    className="section-card",
                    **{"aria-labelledby": "dataset-filters-heading"},
                    style={"marginBottom": "32px"},
                ),
                html.Section(
                    [
                        html.Section(
                            [
                                section_header(
                                    title="Edit Plot Parameters",
                                    tooltip_text=(
                                        "Customize how your selected dataset "
                                        "is displayed by adjusting the plotting"
                                        " options below."
                                    ),
                                    header_id="edit-plot-parameters",
                                    heading_id="edit-plot-parameters-title",
                                ),
                                # Row 1: Gene | Group | Sample Type
                                dbc.Row(
                                    [
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Gene selection",
                                                    id="gene-select-label",
                                                    htmlFor="gene-select",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="gene-select",
                                                    # Empty until the user types:
                                                    # the first genes alphabetically
                                                    # are unannotated (e.g.
                                                    # 0610005C13Rik) and look like
                                                    # nothing is annotated.
                                                    options=[],
                                                    value=[],
                                                    placeholder=(
                                                        "Type a gene name, e.g. Pkd1"
                                                    ),
                                                    multi=True,
                                                    # The x button clears every
                                                    # selected gene at once.
                                                    clearable=True,
                                                ),
                                                html.Small(
                                                    "Type to search, then pick "
                                                    "one or more genes, or "
                                                    "paste a list separated by "
                                                    "spaces, commas or line "
                                                    "breaks. One "
                                                    "gene shows a violin "
                                                    "plot; 2 to "
                                                    f"{_MAX_HEATMAP_GENES} "
                                                    "genes show a heatmap.",
                                                    id="gene-select-help",
                                                    className="form-text",
                                                ),
                                                # Result of a pasted gene list
                                                # (genes added, names not
                                                # found); announced politely.
                                                html.Div(
                                                    id="gene-paste-status",
                                                    role="status",
                                                    className="form-text",
                                                ),
                                            ],
                                            md=4,
                                            # Hook for the CSS that hides the
                                            # dropdown's "Select all" button.
                                            className="gene-select-col",
                                        ),
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Groups",
                                                    id="group-select-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="group-select",
                                                    options=[
                                                        {"label": g, "value": g}
                                                        for g in _initial_genotypes
                                                    ],
                                                    value=_initial_genotypes,
                                                    multi=True,
                                                ),
                                            ],
                                            md=4,
                                        ),
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Sample type",
                                                    id="plot-sample-type-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="plot-sample-type-select",
                                                    options=[
                                                        {
                                                            "label": _readable_sample_type(
                                                                st
                                                            ),
                                                            "value": st,
                                                        }
                                                        for st in (
                                                            _initial_sample_types_for_plot
                                                        )
                                                    ],
                                                    value=(
                                                        _initial_sample_types_for_plot
                                                    ),
                                                    multi=True,
                                                ),
                                            ],
                                            md=4,
                                        ),
                                    ],
                                    className="g-3 mb-3",
                                ),
                                # Row 2: Sex | Age | Add statistics
                                dbc.Row(
                                    [
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Sex",
                                                    id="plot-sex-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="plot-sex-select",
                                                    options=[
                                                        {"label": s, "value": s}
                                                        for s in _initial_sexes_for_plot
                                                    ],
                                                    value=_initial_sexes_for_plot,
                                                    multi=True,
                                                ),
                                            ],
                                            md=4,
                                        ),
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Age",
                                                    id="plot-age-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="plot-age-select",
                                                    options=(
                                                        _initial_age_ranges_for_plot
                                                    ),
                                                    value=[
                                                        opt["value"]
                                                        for opt in (
                                                            _initial_age_ranges_for_plot
                                                        )
                                                    ],
                                                    multi=True,
                                                ),
                                            ],
                                            md=4,
                                        ),
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Add statistics",
                                                    id="stat-test-label",
                                                    className="fw-semibold",
                                                ),
                                                dcc.Dropdown(
                                                    id="stat-test",
                                                    options=[
                                                        {"label": "No", "value": "no"},
                                                        {
                                                            "label": "Yes",
                                                            "value": "yes",
                                                        },
                                                    ],
                                                    value="no",
                                                    clearable=False,
                                                ),
                                                html.Small(
                                                    "Mann-Whitney U for 2 groups, "
                                                    "Kruskal-Wallis for 3 or more.",
                                                    id="stat-test-help",
                                                    className="text-muted",
                                                ),
                                            ],
                                            md=4,
                                        ),
                                        # Heatmap only: which annotation tracks
                                        # to draw. Separate from the Sex and
                                        # Age filters above, which choose the
                                        # samples. Hidden for a single gene.
                                        dbc.Col(
                                            [
                                                html.Label(
                                                    "Heatmap tracks",
                                                    id="heatmap-tracks-label",
                                                    className="fw-semibold",
                                                ),
                                                html.Div(
                                                    dbc.Checklist(
                                                        id="heatmap-tracks",
                                                        options=[
                                                            {
                                                                "label": "Sex",
                                                                "value": "sex",
                                                            },
                                                            {
                                                                "label": "Age",
                                                                "value": "age",
                                                            },
                                                        ],
                                                        value=["sex", "age"],
                                                        inline=True,
                                                    ),
                                                    role="group",
                                                    **{
                                                        "aria-labelledby": (
                                                            "heatmap-tracks-label"
                                                        )
                                                    },
                                                ),
                                                html.Small(
                                                    "Group is always shown. "
                                                    "Untick a track to leave it "
                                                    "off the heatmap.",
                                                    id="heatmap-tracks-help",
                                                    className="text-muted",
                                                ),
                                            ],
                                            md=4,
                                            id="heatmap-tracks-col",
                                            style={"display": "none"},
                                        ),
                                    ],
                                    className="g-3 mb-3",
                                ),
                            ],
                            className="section-card",
                        ),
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
                            className="my-4 d-flex justify-content-center",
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
                                    ],
                                    id="table-container",
                                    style={"display": "none"},
                                ),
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
    className="charts-page",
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
    variants_exhausted = not selected_variants and not bool(include_unknown_variant)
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
    a filter also unticks its "include not provided" box, since the answer
    was about samples that have that value.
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
    return None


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
    State("gene-select", "value"),
    State("url", "search"),
    prevent_initial_call="initial_duplicate",
)
def update_gene_search(search, current_genes, url_search):
    """Handle the gene search box: list matches, or add a pasted gene list.

    One callback sets the options and the value together: Dash 4's dropdown
    drops any selected value that is not among its options, so pasted genes
    sent without matching options were removed again on the client.
    """
    value, new_search, status = add_pasted_genes(search, current_genes)
    genes = current_genes if value is no_update else value
    shown_search = search if new_search is no_update else new_search
    options = filter_gene_options(shown_search, genes, url_search)
    return options, value, new_search, status


def filter_gene_options(search, current_genes, url_search):
    """Return matching genes while keeping the selected genes visible.

    Nothing is listed until the user types: an empty search returns only the
    genes already selected (or from the URL), not the first 50 alphabetically.

    Genes supplied in the URL are also included so that genes selected
    from the landing-page search or a shared link remain visible in the
    dropdown when the charts page loads.
    """
    # A pasted list ("Pkd1, Pkd2") is handled by add_pasted_genes; it is not
    # a prefix of any gene name, so skip the search query.
    is_query = bool(search) and not _has_gene_separator(search)
    genes = _search_genes(search) if is_query else []

    genes_to_keep = list(
        dict.fromkeys(_as_gene_list(current_genes) + _resolve_url_genes(url_search))
    )

    genes = genes_to_keep + [gene for gene in genes if gene not in genes_to_keep]

    return [{"label": gene, "value": gene} for gene in genes]


def add_pasted_genes(search, current_genes):
    """Add the genes in a pasted space- or comma-separated list.

    Text with no separator is an ordinary search and is left alone. A list
    adds every name that matches a gene (case-insensitive, exact) after the
    genes already selected and clears the search box; names that match no
    gene are reported in the status line below the help text. A single name
    followed by a space or comma (e.g. typing "Pkd1 ") that matches no gene
    is left in the box so the user can keep typing.
    """
    if not search:
        # Empty box (including the clear after a paste): keep the report.
        return no_update, no_update, no_update
    if not _has_gene_separator(search):
        # Ordinary typing: clear any earlier paste report.
        return no_update, no_update, ""

    names = _split_gene_list(search)
    found = _resolve_gene_names(names)
    found_lower = {g.lower() for g in found}
    missing = [n for n in names if n.lower() not in found_lower]

    if not found:
        if len(names) <= 1:
            return no_update, no_update, ""
        return (
            no_update,
            no_update,
            f"No genes found for: {', '.join(missing)}. {_SEPARATOR_HINT}",
        )

    current = _as_gene_list(current_genes)
    new_genes = [g for g in found if g not in current]
    status = (
        f"Added {len(new_genes)} gene{'' if len(new_genes) == 1 else 's'}"
        if new_genes
        else "All pasted genes were already selected"
    )
    if missing:
        status += f". Not found: {', '.join(missing)}. {_SEPARATOR_HINT}"
    else:
        status += "."
    return current + new_genes, "", status


# ---------------------------------------------------------------------------
# Callback 4: dataset -> reset group/sample-type/sex/age selections;
# gene selection is preserved across dataset changes (except on first load,
# where a valid ?gene=<name> URL param takes priority)
# ---------------------------------------------------------------------------


@callback(
    Output("gene-select", "value"),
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
)
def update_selectors(bioproject, current_genes, url_search, url_gene_applied):
    """Reset group, sample type, sex, and age selections when the dataset
    changes. The gene selection is handled specially:

    - On the very first load, valid ?gene=<name> URL params (from the
      landing-page search box or a shared link) take priority as the default.
    - On every subsequent dataset change, whatever genes the user currently
      has selected are preserved, rather than resetting to the first
      alphabetical gene or re-applying the original URL params.
    - With neither, the gene box stays empty until the user types a gene.
    """
    if not bioproject:
        return [], [], [], [], [], [], [], [], [], url_gene_applied

    genotypes = _get_genotypes(bioproject)
    sample_types = _get_sample_types_for_dataset(bioproject)
    sexes = _get_sexes_for_dataset(bioproject)
    age_range_opts = _get_age_ranges_for_dataset(bioproject)

    # No default gene: the box stays empty unless the URL (home-page search
    # or chat link) or the user's current choice supplies genes.
    current = _as_gene_list(current_genes)
    if not url_gene_applied:
        default_genes = _resolve_url_genes(url_search) or current
        gene_applied = True
    else:
        default_genes = current
        gene_applied = url_gene_applied

    return (
        default_genes,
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
    Input("gene-select", "value"),
    Input("group-select", "value"),
    Input("plot-sample-type-select", "value"),
    Input("plot-sex-select", "value"),
    Input("plot-age-select", "value"),
    Input("stat-test", "value"),
    Input("heatmap-tracks", "value"),
    State("group-select", "options"),
    State("plot-age-select", "options"),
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
    fig.update_layout(yaxis=dict(range=[y_min - pad, y_max + pad]))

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
        " are clustered. Colour tracks above the heatmap show each sample's"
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
    Input("gene-select", "value"),
    Input("group-select", "value"),
    Input("plot-sample-type-select", "value"),
    Input("plot-sex-select", "value"),
    Input("plot-age-select", "value"),
    Input("stat-test", "value"),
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
        return "No data to display. Select a dataset, gene, and groups.", [], [], ""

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
        return "No expression data found for the current selection.", [], [], ""

    df = df[df["genotype"].isin(selected_groups)]

    df["log_tpm"] = df["TPM"].apply(lambda x: math.log10(x + 1))
    summary = (
        df.groupby("genotype")
        .agg(
            n=("log_tpm", "count"),
            Max=("log_tpm", "max"),
            Q3=("log_tpm", lambda x: x.quantile(0.75)),
            Median=("log_tpm", "median"),
            Q1=("log_tpm", lambda x: x.quantile(0.25)),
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
