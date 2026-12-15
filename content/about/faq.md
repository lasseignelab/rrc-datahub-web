#### Frequently asked questions

**Can I compare results across datasets?**
Not yet. Each plot shows one dataset at a time (see Future directions).

**Why can't I find my gene?**
Gene names use symbols from GENCODE: release M37 for mouse and release 50
for human. Try the official symbol for the dataset's species (for example,
*Pkd2* in mouse or *PKD2* in human, rather than *polycystin-2*). Only genes
measured in the selected dataset are listed.

**Can I download the full processed datasets?**
Yes. The processed data for each release are archived on Zenodo
(v0.2.0: [doi:10.5281/zenodo.25104712](https://doi.org/10.5281/zenodo.25104712); v0.1.0: [doi:10.5281/zenodo.24325117](https://doi.org/10.5281/zenodo.24325117); see also Code and data availability).
You can also download the data behind any plot as CSV from the Analysis page.

#### Glossary

- **TPM (transcripts per million):** expression normalized for gene length
  and sequencing depth, so values within a sample are comparable across genes.
- **log₁₀(TPM + 1):** the scale used in violin plots. Adding 1 keeps
  unexpressed genes (TPM = 0) on the plot at 0. Heatmaps use log₂(TPM + 1)
  instead, converted to z-scores (see Heatmap).
- **BioProject:** the NCBI accession grouping all samples from one study.
- **Group:** the experimental condition (genotype, treatment, or both) that
  samples are plotted by.
- **Underlying variant:** the PKD-related gene variant modeled in a dataset.
- **Violin plot:** a plot that shows the full distribution of values in each
  group. Wider sections mean more samples at that expression level.
- **Heatmap:** a grid of genes (rows) by samples (columns), colored by
  z-score: how many standard deviations a sample's log₂(TPM + 1) is above or
  below that gene's average across the plotted samples.
- **iPSC-derived:** cells or tissue grown in the lab from induced
  pluripotent stem cells (iPSCs).
- **Not provided:** the depositor did not supply this value, or it was
  missing from the record. See [Missing values](#missing-values) for more
  detail.
- **Not applicable:** the source record states that the field does not
  apply to the sample. See [Missing values](#missing-values) for more detail.
- **(n):** in a table column or group label, the number of samples with that
  value.
- **Wild-type:** a mouse, or a human cell line or organoid, that does not
  carry the genetic modification under investigation (here, a PKD-related
  variant). Wild-type samples serve as healthy controls; other genotypes can also be used as
  controls in a study. Wild-type samples are labeled as such, not as Not
  provided.
