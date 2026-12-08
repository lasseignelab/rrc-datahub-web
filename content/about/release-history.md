Versions are numbered MAJOR.MINOR.PATCH (for example, 0.1.0).

#### v0.2.0 — 2026-12-14

- 10 human bulk RNA-seq datasets (209 samples), processed with the same
  pipeline as the mouse data and aligned to the human reference genome
  (GRCh38, GENCODE release 50). The DataHub now holds 24 datasets
  (458 samples).
- AI chat on the Home page: ask about the data in plain language and open
  matching plots.
- Multi-gene heatmaps: select 2 to 50 genes to see z-scored expression with
  group, sex, and age tracks, and per-gene tests adjusted for the number of
  genes plotted (Benjamini-Hochberg).
- Gene selection lists only genes measured in the selected dataset.
- Statistical tests are on by default and are added to the data table and
  CSV download; the plot subtitle names the dataset accession.
- New Downloads page with the full dataset table, and a new About page.
  The Charts and Library pages are now Analysis (/analysis) and
  Downloads (/downloads).
- Missing values are spelled out as Not provided and Not applicable, with
  clearer definitions.

#### v0.1.0 — 2026-11-17

- Initial public release.
- 14 mouse bulk RNA-seq datasets, reprocessed with a standardized pipeline.
- Gene search from the home page, with typo-tolerant matching.
- Dataset filters for organism, underlying variant, sample type, sex, and age.
- Interactive transcripts per million (TPM) violin plots by experimental
  group, with optional Mann-Whitney or Kruskal-Wallis tests.
- Accessible data-table view of each plot, plus PNG and CSV downloads.

#### Planned

See [Future directions](#future-directions).
