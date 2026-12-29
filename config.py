# App-wide constants shared by more than one page (version, links).

# --- Update these values whenever a new version ships ---
# VERSION is the DataHub release shown on the Home and About pages.
# Format: MAJOR.MINOR.PATCH (e.g. "0.1.0").
VERSION = "0.2.0"
UPDATED = "2026-12-10"
# Release contents shown as stat tiles on the About page header.
DATASET_COUNT = 24
# Biological samples (BioSamples), not sequencing runs.
SAMPLE_COUNT = 397
# ----------------------------------------------------------

GITHUB_URL = "https://github.com/lasseignelab/rrc-datahub"
# Public address of the DataHub website. The MCP server (mcp_server/) builds
# full Analysis page links with it; set DATAHUB_SITE_URL to point them at a
# preview or local copy instead.
SITE_URL = "https://datahub.pkdrrc.lasseigne.org"
