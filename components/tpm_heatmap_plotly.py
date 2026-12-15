"""
tpm_heatmap_plotly.py

Multi-gene heatmap for the Analysis page (issue #65), in the style of R's
ComplexHeatmap: coloured column annotation tracks (group, sex, age, ...)
stacked above a genes x samples expression heatmap.

Returns a go.Figure, so it drops into a dcc.Graph like the violin plot.
Input is long-format TPM data (one row per sample and gene) with the sample
metadata repeated on each row, which is the shape a SQL join returns.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
import plotly.colors as pc
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.special import comb
from scipy.stats import false_discovery_control

from components.tpm_violin_plot_plotly import stat_result

# Spelled-out missing-value labels, matching the database values.
MISSING_LABELS = ("Not provided", "Not applicable")
MISSING_COLOR = "#bdbdbd"
# Background shows through NaN cells (genes with no variation when z-scored).
NO_VARIATION_COLOR = "#e5e5e5"
# Default colours for annotation categories: colorblind-safe picks from the
# Okabe-Ito and Tol palettes with every blue and red left out, so no track
# can be mistaken for the z-score's blue-red scale. The group track is the
# exception: the Analysis page passes the violin plot's group palette so a
# group has the same colour in both plots.
ANNOTATION_COLORS = [
    "#E69F00",  # orange
    "#222222",  # near-black
    "#999933",  # olive
    "#AA4499",  # purple
    "#DDCC77",  # sand
    "#009E73",  # green
]
# Sex colours sit outside the z-score's blue-red scale so the track does not
# read as expression. Keys match the lowercase values stored in the database.
SEX_PALETTE = {"female": "#AA4499", "male": "#DDCC77"}

SCALES = ("zscore", "log")
SCALE_LABELS = {"zscore": "Row z-score", "log": "log2(TPM + 1)"}

TRACK_HEIGHT_PX = 18
GENE_ROW_HEIGHT_PX = 22
MIN_HEATMAP_HEIGHT_PX = 160
TRACK_GAP_PX = 3
# Space for the title above and the annotation legend below the plot.
TOP_MARGIN_PX = 90
# The title is pinned TITLE_PAD_PX below the figure's top edge (Plotly
# measures that to the first line's baseline, so the text itself starts
# about 15 px from the top); the top margin fits the rest of the main line
# plus SUBTITLE_LINE_PX per subtitle line and a gap before the tracks.
TITLE_PAD_PX = 30
TITLE_MAIN_PX = 10
SUBTITLE_LINE_PX = 19
TITLE_GAP_PX = 16
BOTTOM_MARGIN_PX = 60
LEGEND_ROW_PX = 34
SAMPLE_LABELS_PX = 90
# Room to the right of the heatmap for the significance column.
STATS_COLUMN_PX = 70
# Adjusted p-value cut-offs for the significance stars, strictest first.
STAR_THRESHOLDS = ((0.001, "***"), (0.01, "**"), (0.05, "*"))
ALPHA = 0.05
AXIS_TITLE_PX = 45
# Horizontal colour bar under the heatmap: title, bar and tick labels.
COLORBAR_PX = 70
# Colour bar length in px. A fixed length, not a fraction of the plot
# width: on a narrow screen the plot area can shrink to Plotly's minimum
# (64 px), and a fractional bar then becomes too short to draw (Plotly
# fails with "axis scaling" and keeps the old figure).
COLORBAR_LEN_PX = 180
COLORBAR_THICKNESS_PX = 12


def plot_tpm_heatmap_plotly(
    data: pd.DataFrame,
    sample_col: str = "run",
    gene_col: str = "gene",
    value_col: str = "TPM",
    annotation_cols: Sequence[str] = ("genotype",),
    annotation_labels: Mapping[str, str] | None = None,
    annotation_palettes: Mapping[str, Mapping[str, str]] | None = None,
    gene_order: Sequence[str] | None = None,
    split_col: str | None = None,
    split_order: Sequence[str] | None = None,
    scale: str = "zscore",
    pseudocount: float = 1.0,
    cluster_rows: bool = True,
    cluster_columns: bool = True,
    zlim: float = 2.0,
    show_sample_labels: bool = False,
    drop_missing_annotations: bool = True,
    stats_col: str | None = None,
    title: str | None = None,
    dataset_accession: str | None = None,
) -> go.Figure:
    """Build a genes x samples heatmap with annotation tracks above it.

    Values are log2(TPM + pseudocount); with ``scale="zscore"`` each gene
    is then centred and scaled across samples (like R's ``t(scale(t(x)))``),
    and genes with no variation are left blank. ``split_col`` puts samples
    into contiguous blocks (ComplexHeatmap's ``column_split``), in
    ``split_order`` when given; clustering then only reorders samples within
    a block. A ``gene_order`` turns off row clustering, since the caller has
    asked for that order.

    With ``stats_col`` (e.g. the genotype column), each gene is tested for a
    difference between the levels of that column with the same test as the
    violin plot (Mann-Whitney U for 2 levels, Kruskal-Wallis for 3+),
    p-values are BH-adjusted across the genes plotted, and stars go in a
    column headed with the tested variable. The subtitle says what was
    tested, and warns when the groups are too small to ever reach p < 0.05.
    Other annotation tracks are shown, not tested.

    With ``drop_missing_annotations``, a track whose value is "Not provided"
    or "Not applicable" for every sample is left out, since it would be one
    grey bar. The split and stats columns are always kept.
    """
    annotation_cols = list(annotation_cols)
    annotation_labels = dict(annotation_labels or {})
    annotation_palettes = dict(annotation_palettes or {})
    if scale not in SCALES:
        raise ValueError(f"Unknown scale: {scale!r}. Use 'zscore' or 'log'.")
    extra_cols = [c for c in (split_col, stats_col) if c]
    meta_cols = list(dict.fromkeys(annotation_cols + extra_cols))
    _check_columns(data, [sample_col, gene_col, value_col, *meta_cols])
    if data.empty:
        raise ValueError("No TPM values to plot.")

    log_matrix = build_expression_matrix(
        data, sample_col, gene_col, value_col, pseudocount, gene_order
    )
    annotations = sample_annotations(data, sample_col, meta_cols)
    if drop_missing_annotations:
        annotation_cols = informative_annotations(
            annotations, annotation_cols, keep=extra_cols
        )
    shown = scale_rows(log_matrix) if scale == "zscore" else log_matrix

    if gene_order is None and cluster_rows:
        shown = shown.loc[order_rows(shown)]
    blocks = order_columns(shown, annotations, split_col, split_order, cluster_columns)
    samples = [s for block in blocks for s in block]
    shown = shown[samples]
    log_matrix = log_matrix.loc[shown.index, samples]

    stats_table = None
    stats_lines: list[str] = []
    stats_label = ""
    if stats_col is not None:
        stats_label = annotation_labels.get(stats_col, stats_col)
        stats_table = gene_stats(
            data[data[gene_col].isin(shown.index)],
            gene_col,
            value_col,
            stats_col,
            split_order if stats_col == split_col else None,
        )
        stats_lines = _stats_subtitle(
            stats_table,
            stats_label,
            annotations.loc[samples, stats_col],
            [annotation_labels.get(c, c) for c in annotation_cols if c != stats_col],
        )

    labels = [annotation_labels.get(col, col) for col in annotation_cols]
    n_tracks = len(annotation_cols)
    n_genes = len(shown.index)
    heat_px = max(MIN_HEATMAP_HEIGHT_PX, n_genes * GENE_ROW_HEIGHT_PX)
    plot_px = n_tracks * (TRACK_HEIGHT_PX + TRACK_GAP_PX) + heat_px

    fig = make_subplots(
        rows=n_tracks + 1,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=TRACK_GAP_PX / plot_px,
        row_heights=[TRACK_HEIGHT_PX] * n_tracks + [heat_px],
    )
    x_positions = list(range(len(samples)))
    sample_hover = _sample_hover(annotations.loc[samples], annotation_cols, labels)

    color_offset = 0
    for row, (col, label) in enumerate(zip(annotation_cols, labels), start=1):
        values = annotations.loc[samples, col].tolist()
        palette = annotation_palettes.get(col)
        # The split column's legend follows the block order on the plot.
        order = split_order if col == split_col else None
        codes, categories, colors = encode_track(values, palette, color_offset, order)
        color_offset += sum(
            1
            for c in categories
            if c not in MISSING_LABELS and c not in (palette or {})
        )
        fig.add_trace(
            go.Heatmap(
                z=[codes],
                x=x_positions,
                y=[label],
                colorscale=discrete_colorscale(colors),
                zmin=-0.5,
                zmax=len(categories) - 0.5,
                showscale=False,
                text=[[f"Sample: {s}<br>{h}" for s, h in zip(samples, sample_hover)]],
                hovertemplate="%{text}<extra></extra>",
                xgap=0,
            ),
            row=row,
            col=1,
        )
        for category, color in zip(categories, colors):
            fig.add_trace(
                go.Scatter(
                    x=[None],
                    y=[None],
                    mode="markers",
                    marker=dict(symbol="square", size=12, color=color),
                    name=category,
                    legendgroup=col,
                    legendgrouptitle_text=label,
                    showlegend=True,
                    hoverinfo="skip",
                ),
                row=1,
                col=1,
            )
        fig.update_yaxes(fixedrange=True, ticks="", row=row, col=1)

    main_row = n_tracks + 1
    fig.add_trace(
        go.Heatmap(
            z=shown.to_numpy(),
            x=x_positions,
            y=list(shown.index),
            text=_cell_hover(
                shown,
                log_matrix,
                pseudocount,
                scale,
                sample_hover,
                _gene_stat_lines(stats_table, stats_label),
            ),
            hovertemplate="%{text}<extra></extra>",
            **_main_colors(shown, scale, zlim),
        ),
        row=main_row,
        col=1,
    )

    # Paper y is the plot area, so px below it become negative fractions.
    below_axis_px = AXIS_TITLE_PX + (SAMPLE_LABELS_PX if show_sample_labels else 0)
    # A short horizontal bar centred under the heatmap, rather than a bar
    # stretched down the whole right side. The legends sit centred below
    # it; assets/plot_reflow.js moves them up beside the bar into one
    # centred row when the page is wide enough (only the drawn legend's
    # width tells whether they fit).
    fig.data[-1].colorbar = dict(
        title=dict(text=SCALE_LABELS[scale], side="top"),
        orientation="h",
        lenmode="pixels",
        len=COLORBAR_LEN_PX,
        x=0.5,
        xanchor="center",
        y=-below_axis_px / plot_px,
        yanchor="top",
        thickness=COLORBAR_THICKNESS_PX,
    )
    fig.update_yaxes(
        autorange="reversed",
        tickmode="array",
        tickvals=list(shown.index),
        ticktext=[f"<i>{g}</i>" for g in shown.index],
        ticks="",
        row=main_row,
        col=1,
    )

    if stats_table is not None:
        _add_star_column(
            fig,
            stats_table.loc[shown.index],
            stats_label,
            "y" if main_row == 1 else f"y{main_row}",
        )

    # White gaps between split blocks, like ComplexHeatmap's column_split.
    boundary = 0
    for block in blocks[:-1]:
        boundary += len(block)
        fig.add_shape(
            type="line",
            xref="x",
            yref="paper",
            x0=boundary - 0.5,
            x1=boundary - 0.5,
            y0=0,
            y1=1,
            line=dict(color="white", width=3),
        )

    fig.update_xaxes(showgrid=False, zeroline=False, showticklabels=False, ticks="")
    fig.update_xaxes(
        title_text=f"Samples (n={len(samples)})",
        showticklabels=show_sample_labels,
        tickmode="array",
        tickvals=x_positions,
        ticktext=samples,
        tickangle=-90,
        row=main_row,
        col=1,
    )
    fig.update_yaxes(showgrid=False, zeroline=False)

    # Room for the title (pinned to the top, see the layout below): main
    # line, each subtitle line, and a gap before the tracks.
    n_subtitle = (1 if dataset_accession else 0) + len(stats_lines)
    top_px = max(
        TOP_MARGIN_PX,
        TITLE_PAD_PX + TITLE_MAIN_PX + SUBTITLE_LINE_PX * n_subtitle + TITLE_GAP_PX,
    )
    bottom_px = (
        BOTTOM_MARGIN_PX
        + COLORBAR_PX
        + LEGEND_ROW_PX * max(n_tracks, 1)
        + (SAMPLE_LABELS_PX if show_sample_labels else 0)
    )
    fig.update_layout(
        title=dict(
            text=heatmap_title(title, dataset_accession, stats_lines),
            x=0.05,
            xanchor="left",
            # Pinned to the figure's top edge in px, so the title does not
            # drift into the tracks when the figure's height changes.
            yref="container",
            y=1,
            yanchor="top",
            pad={"t": TITLE_PAD_PX},
        ),
        height=top_px + plot_px + bottom_px,
        margin=dict(
            t=top_px,
            b=bottom_px,
            r=20 + (STATS_COLUMN_PX if stats_table is not None else 0),
        ),
        plot_bgcolor=NO_VARIATION_COLOR,
        paper_bgcolor="white",
        font=dict(family="Arial", size=13),
        legend=dict(
            orientation="h",
            yanchor="top",
            # Centred below the colour bar. Centred (not starting partway
            # across) so Plotly does not wrap it, which also lets the page
            # script measure its full one-line width.
            y=-(below_axis_px + COLORBAR_PX) / plot_px,
            xanchor="center",
            x=0.5,
            itemclick=False,
            itemdoubleclick=False,
        ),
        autosize=True,
    )
    return fig


def gene_stats(
    data: pd.DataFrame,
    gene_col: str,
    value_col: str,
    group_col: str,
    group_order: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Test each gene for a difference between groups; BH-adjust across genes.

    Uses ``stat_result`` from the violin module, so the test and raw p-value
    for a gene match its violin plot. Genes with no variation, or whose test
    cannot be computed, get no p-value and are left out of the adjustment.
    Returns one row per gene with ``test``, ``p_value``, ``p_adjusted`` and
    ``stars``, indexed by gene.
    """
    present = set(data[group_col].dropna())
    groups = [g for g in (group_order or []) if g in present]
    groups += sorted(present - set(groups))
    rows = []
    for gene, gene_data in data.groupby(gene_col, sort=True):
        test, pval = stat_result(gene_data, group_col, value_col, groups)
        # A gene with no variation can't differ; leaving it out of the BH
        # count keeps it from making every other gene's adjustment harsher.
        if gene_data[value_col].nunique() <= 1:
            pval = None
        rows.append(
            {
                gene_col: gene,
                "test": test,
                "p_value": np.nan if pval is None else pval,
            }
        )
    table = pd.DataFrame(rows, columns=[gene_col, "test", "p_value"])
    table["p_adjusted"] = np.nan
    computable = table["p_value"].notna()
    if computable.any():
        table.loc[computable, "p_adjusted"] = false_discovery_control(
            table.loc[computable, "p_value"].to_numpy(dtype=float), method="bh"
        )
    table["stars"] = table["p_adjusted"].map(significance_stars)
    return table.set_index(gene_col)


def significance_stars(p_adjusted: float) -> str:
    """Return "***", "**", "*" or "" for an adjusted p-value."""
    if p_adjusted is None or np.isnan(p_adjusted):
        return ""
    for cutoff, stars in STAR_THRESHOLDS:
        if p_adjusted < cutoff:
            return stars
    return ""


def min_attainable_p(group_sizes: Sequence[int]) -> float | None:
    """Return the smallest two-sided Mann-Whitney U p-value possible.

    With two groups of n1 and n2 samples and no ties, the most extreme
    ranking has probability 1 / C(n1 + n2, n1) per side. Returns None for
    other than two groups, where the plot gives no small-sample warning.
    """
    if len(group_sizes) != 2 or min(group_sizes) < 1:
        return None
    return min(1.0, 2.0 / comb(sum(group_sizes), group_sizes[0], exact=True))


def build_expression_matrix(
    data: pd.DataFrame,
    sample_col: str = "run",
    gene_col: str = "gene",
    value_col: str = "TPM",
    pseudocount: float = 1.0,
    gene_order: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Pivot long TPM data to a genes x samples matrix of log2(TPM + pc).

    Rows follow ``gene_order`` (genes not in the data are skipped), or are
    sorted. A gene missing for a sample is left NaN rather than set to 0.
    """
    if data.duplicated([gene_col, sample_col]).any():
        raise ValueError("Each sample must have one TPM value per gene.")
    matrix = data.pivot(index=gene_col, columns=sample_col, values=value_col)
    matrix = matrix.sort_index(axis=1)
    if gene_order is not None:
        present = [g for g in gene_order if g in matrix.index]
        if not present:
            raise ValueError("None of the requested genes are in the data.")
        matrix = matrix.loc[present]
    else:
        matrix = matrix.sort_index()
    matrix.index.name = gene_col
    matrix.columns.name = sample_col
    return np.log2(matrix.astype(float) + pseudocount)


def scale_rows(matrix: pd.DataFrame) -> pd.DataFrame:
    """Z-score each row across samples (sample SD, ddof=1, like R's scale()).

    Rows with no variation (or one value) become all NaN instead of
    dividing by zero; the plot shows them blank.
    """
    mean = matrix.mean(axis=1)
    std = matrix.std(axis=1, ddof=1).replace(0, np.nan)
    return matrix.sub(mean, axis=0).div(std, axis=0)


def constant_genes(matrix: pd.DataFrame) -> list[str]:
    """Return the genes whose values do not vary across samples.

    These cannot be z-scored, so the Analysis page caption can name them.
    """
    return [g for g, row in matrix.iterrows() if row.dropna().nunique() <= 1]


def order_rows(matrix: pd.DataFrame) -> list[str]:
    """Return the row labels in hierarchical-clustering leaf order."""
    order = _cluster_order(matrix.to_numpy())
    return list(matrix.index[order])


def order_columns(
    matrix: pd.DataFrame,
    annotations: pd.DataFrame,
    split_col: str | None = None,
    split_order: Sequence[str] | None = None,
    cluster: bool = True,
) -> list[list[str]]:
    """Return the samples as a list of blocks, one block per split level.

    Without ``split_col`` there is one block. Levels follow ``split_order``;
    any level missing from it is appended in sorted order so no sample is
    dropped. With ``cluster``, samples are clustered within each block.
    """
    samples = list(matrix.columns)
    if split_col is None:
        blocks = [samples]
    else:
        levels_present = annotations.loc[samples, split_col]
        wanted = [lvl for lvl in (split_order or []) if lvl in set(levels_present)]
        rest = sorted(set(levels_present) - set(wanted))
        blocks = [
            [s for s in samples if levels_present[s] == level]
            for level in wanted + rest
        ]
    if not cluster:
        return blocks
    ordered = []
    for block in blocks:
        order = _cluster_order(matrix[block].T.to_numpy())
        ordered.append([block[i] for i in order])
    return ordered


def informative_annotations(
    annotations: pd.DataFrame,
    columns: Sequence[str],
    keep: Sequence[str] = (),
) -> list[str]:
    """Return the columns that have a real value for at least one sample.

    A column that is "Not provided"/"Not applicable" for every sample adds
    only a grey bar, so it is dropped; columns in ``keep`` always stay.
    """
    return [
        col
        for col in columns
        if col in keep or (~annotations[col].isin(MISSING_LABELS)).any()
    ]


def sample_annotations(
    data: pd.DataFrame, sample_col: str, columns: Sequence[str]
) -> pd.DataFrame:
    """Return one row of metadata per sample, indexed by sample.

    Empty values become "Not provided" so they get the missing colour.
    Raises if a sample carries two different values for one column.
    """
    columns = list(columns)
    meta = data[[sample_col, *columns]].copy()
    for col in columns:
        meta[col] = meta[col].astype(object).where(meta[col].notna(), "Not provided")
        meta[col] = meta[col].astype(str).replace("", "Not provided")
    meta = meta.drop_duplicates()
    if meta[sample_col].duplicated().any():
        raise ValueError("Each sample must have one value per annotation column.")
    return meta.set_index(sample_col)


def encode_track(
    values: Sequence[str],
    palette: Mapping[str, str] | None = None,
    color_offset: int = 0,
    category_order: Sequence[str] | None = None,
) -> tuple[list[int], list[str], list[str]]:
    """Turn category labels into integer codes plus categories and colours.

    Categories follow ``category_order``, then the palette's key order,
    then sorted order; missing labels always go last and grey.
    Categories the palette lacks get the next default colour, starting at
    ``color_offset`` so separate tracks do not reuse the same colours.
    """
    present = list(dict.fromkeys(values))
    preferred = list(category_order or palette or [])
    known = [c for c in preferred if c in present]
    categories = known + sorted(c for c in present if c not in known)
    categories = [c for c in categories if c not in MISSING_LABELS] + [
        c for c in categories if c in MISSING_LABELS
    ]
    colors = []
    default_index = color_offset
    for category in categories:
        if palette and category in palette:
            colors.append(palette[category])
        elif category in MISSING_LABELS:
            colors.append(MISSING_COLOR)
        else:
            colors.append(ANNOTATION_COLORS[default_index % len(ANNOTATION_COLORS)])
            default_index += 1
    codes = [categories.index(v) for v in values]
    return codes, categories, colors


def discrete_colorscale(colors: Sequence[str]) -> list[list]:
    """Return a stepped colourscale with one solid band per colour.

    Pair with ``zmin=-0.5`` and ``zmax=len(colors) - 0.5`` so code ``i``
    lands in the middle of band ``i``.
    """
    colors = list(colors)
    if len(colors) == 1:
        return [[0.0, colors[0]], [1.0, colors[0]]]
    n = len(colors)
    scale = []
    for i, color in enumerate(colors):
        scale.append([i / n, color])
        scale.append([(i + 1) / n, color])
    return scale


def ordered_palette(
    categories: Sequence[str],
    colorscale: str = "Greens",
    low: float = 0.3,
    high: float = 0.9,
) -> dict[str, str]:
    """Return light-to-dark colours for ordered categories such as age.

    Pass categories in their natural order (youngest first); missing
    labels are grey and do not use up a shade. Greens by default, since
    blues and reds would read as z-scores.
    """
    ordered = [c for c in categories if c not in MISSING_LABELS]
    if len(ordered) == 1:
        positions = [high]
    else:
        positions = list(np.linspace(low, high, len(ordered)))
    shades = pc.sample_colorscale(colorscale, positions) if ordered else []
    palette = dict(zip(ordered, shades))
    for category in categories:
        if category in MISSING_LABELS:
            palette[category] = MISSING_COLOR
    return palette


def _cluster_order(observations: np.ndarray) -> np.ndarray:
    """Return leaf order from average-linkage Euclidean clustering.

    NaN (no variation) is treated as 0, i.e. the row mean after z-scoring.
    Fewer than three observations have only one possible order.
    """
    n = observations.shape[0]
    if n < 3:
        return np.arange(n)
    filled = np.nan_to_num(observations, nan=0.0)
    tree = linkage(filled, method="average", metric="euclidean", optimal_ordering=True)
    return leaves_list(tree)


def _main_colors(shown: pd.DataFrame, scale: str, zlim: float) -> dict:
    """Return the colour settings for the main heatmap trace."""
    if scale == "zscore":
        # Reversed RdBu: blue = below the gene's mean, red = above.
        return dict(colorscale="RdBu_r", zmid=0, zmin=-zlim, zmax=zlim)
    return dict(colorscale="Viridis", zmin=0, zmax=float(np.nanmax(shown.to_numpy())))


def _sample_hover(
    annotations: pd.DataFrame, columns: Sequence[str], labels: Sequence[str]
) -> list[str]:
    """Return one hover line block of annotation values per sample."""
    return [
        "<br>".join(f"{label}: {row[col]}" for col, label in zip(columns, labels))
        for _, row in annotations.iterrows()
    ]


def heatmap_title(
    title: str | None,
    dataset_accession: str | None = None,
    stats_lines: Sequence[str] = (),
) -> str:
    """Return the title: a main line, then each subtitle piece on its own line.

    Separate short lines (dataset; what the stars test; the test used)
    rather than one long line joined with dots, which ran past the figure's
    right edge on mid-width screens (Plotly does not wrap titles).
    """
    lines = []
    if dataset_accession:
        lines.append(f"Dataset {dataset_accession}")
    lines.extend(stats_lines)
    subtitle = "<br>".join(f"<sup>{line}</sup>" for line in lines)
    main = title or ""
    if not subtitle:
        return main
    return f"{main}<br>{subtitle}" if main else subtitle


def _stats_subtitle(
    stats_table: pd.DataFrame,
    label: str,
    sample_groups: pd.Series,
    untested_labels: Sequence[str] = (),
) -> list[str]:
    """Return the subtitle lines saying what the stars test.

    Names the other annotation tracks as not tested, so a star is not read
    as a sex or age effect.
    """
    tests = stats_table["test"].dropna()
    if tests.empty:
        return [f"{label} statistics need 2 or more groups"]
    n_genes = int(stats_table["p_value"].notna().sum())
    first = f"Statistics (stars): {label} differences only"
    if untested_labels:
        first += f" ({join_and(untested_labels)} not tested)"
    lines = [
        first,
        f"{tests.iloc[0]}, BH-adjusted across"
        f" {n_genes} gene{'s' if n_genes != 1 else ''}",
    ]
    floor = min_attainable_p(sample_groups.value_counts().tolist())
    if floor is not None and floor >= ALPHA:
        lines.append(f"Too few samples per group to reach p < {ALPHA}")
    return lines


def join_and(items: Sequence[str]) -> str:
    """Join words as "A", "A and B" or "A, B, and C"."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return f"{', '.join(items[:-1])}, and {items[-1]}"


def _gene_stat_lines(
    stats_table: pd.DataFrame | None, label: str | None
) -> dict[str, str]:
    """Return one hover line per gene describing its test result."""
    if stats_table is None:
        return {}
    lines = {}
    for gene, row in stats_table.iterrows():
        if row["test"] is None:
            lines[gene] = f"{label} test: needs 2 or more groups"
        elif np.isnan(row["p_value"]):
            lines[gene] = f"{label} test: not tested (no variation)"
        else:
            lines[gene] = (
                f"{label} test: {row['test']}, p={row['p_value']:.3g},"
                f" BH-adjusted p={row['p_adjusted']:.3g}"
            )
    return lines


def _add_star_column(
    fig: go.Figure,
    stats_table: pd.DataFrame,
    label: str,
    yref: str,
) -> None:
    """Add the significance stars to the right of each gene row.

    The stars are explained in a legend group ("Statistics: <label> only") next
    to the annotation tracks rather than by a column title.
    """
    for cutoff, stars in reversed(STAR_THRESHOLDS):
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                # Transparent marker: the entry is the star text alone, so
                # no colour suggests a meaning it doesn't have.
                marker={"color": "rgba(0,0,0,0)", "size": 1},
                name=f"{stars}  adj. p < {cutoff}",
                legendgroup="stats",
                legendgrouptitle_text=f"Statistics: {label} only",
                showlegend=True,
                hoverinfo="skip",
            ),
            row=1,
            col=1,
        )
    for gene, row in stats_table.iterrows():
        if not row["stars"]:
            continue
        fig.add_annotation(
            text=row["stars"],
            xref="paper",
            yref=yref,
            x=1.005,
            y=gene,
            xanchor="left",
            yanchor="middle",
            showarrow=False,
            font={"size": 16},
            hovertext=(
                f"{label} test: {row['test']}, p={row['p_value']:.3g},"
                f" BH-adjusted p={row['p_adjusted']:.3g}"
            ),
        )


def _cell_hover(
    shown: pd.DataFrame,
    log_matrix: pd.DataFrame,
    pseudocount: float,
    scale: str,
    sample_hover: Sequence[str],
    gene_lines: Mapping[str, str] | None = None,
) -> list[list[str]]:
    """Return the hover text for every cell of the main heatmap."""
    tpm = np.power(2.0, log_matrix.to_numpy()) - pseudocount
    text = []
    for i, gene in enumerate(shown.index):
        row = []
        for j, sample in enumerate(shown.columns):
            value = shown.iat[i, j]
            if np.isnan(tpm[i, j]):
                shown_line = "TPM: not available"
            elif np.isnan(value):
                shown_line = f"TPM: {tpm[i, j]:.2f}<br>no variation across samples"
            else:
                shown_line = (
                    f"TPM: {tpm[i, j]:.2f}<br>{SCALE_LABELS[scale]}: {value:.2f}"
                )
            lines = [f"Gene: <i>{gene}</i>", f"Sample: {sample}", shown_line]
            if sample_hover[j]:
                lines.append(sample_hover[j])
            if gene_lines and gene in gene_lines:
                lines.append(gene_lines[gene])
            row.append("<br>".join(lines))
        text.append(row)
    return text


def _check_columns(data: pd.DataFrame, columns: Sequence[str]) -> None:
    """Raise a clear error naming any column missing from ``data``."""
    missing = [c for c in columns if c not in data.columns]
    if missing:
        raise ValueError(f"Missing column(s) in data: {', '.join(missing)}")
