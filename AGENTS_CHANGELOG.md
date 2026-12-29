# Agent Changelog

A log of changes made by AI agents in this project, newest first.

---

## 2026-12-29

### MCP server answers resource template listings (branch `feature/add-mcp-server`)
- Problem: MCP Inspector reported `-32601 Method not found` for `resources/templates/list`. It asks for resource templates whenever a server offers resources, and the server registered no handler for it.
- `mcp_server/server.py`: new `list_resource_templates` handler returns an empty list, since every resource has a fixed URI.
- `tests/test_mcp_server.py`: the in-process client gets an empty template list, not an error.
- Checked over HTTP with `python -m mcp_server` and the SDK's client.
- (Agent: Claude Opus 5.5)

---

## 2026-12-28

### MCP server for the DataHub tools, sharing one set of tool definitions with the website chat (branch `feature/add-mcp-server`, from `feature/fix-chat-link-filter-mismatch`)
- Goal: one MCP server that other AI tools can use (for future plugins), serving the same tools as the home-page data chat. This is steps 1 and 2 of the plan: shared tool definitions, then the server. The website chat still calls the tools directly; switching it to call the MCP server is the next step.
- Step 1, `db/datahub_tools.py` (new): the tool definitions, moved out of `components/chat_assistant.py` and made provider-neutral. Each `ToolSpec` has a name, title, description, JSON Schema and function. Also moved: `build_analysis_link`, the filter-dropping link logic (`filters_hiding_datasets`, `analysis_link`), `SAMPLE_FIELD_NAMES`, `MAX_LINK_GENES` and `FILTERS_SCHEMA`. New `DATA_GUIDE`: the part of the system prompt every model needs (what the data and fields mean, gene questions, always using analysis_link's url, plain words). New `run_tool()` validates arguments with `jsonschema` (after dropping nulls, also inside `filters`) and returns `{"error": ...}` for unknown tools, schema errors and the queries' ValueError/TypeError. `analysis_link` takes a `site_url` for absolute links.
- `components/chat_assistant.py`: builds its OpenAI `TOOLS` from `TOOL_SPECS` and calls `datahub_tools.run_tool`. `SYSTEM_PROMPT` is the website's intro, `DATA_GUIDE`, and the website-only rules (relative Markdown link, short answers, no headings). Links stay relative. Checked with one live question (GLIS2 in the largest human dataset): same tools used, relative `?gene=` link.
- Step 2, `mcp_server/` (new): `server.py` uses the MCP Python SDK's low-level `Server` (mcp 2.3.0; `FastMCP` is `MCPServer` in version 2, which would rebuild schemas from Python signatures and lose the enums and descriptions). It offers the five tools (annotated read-only), `DATA_GUIDE` as its instructions, and five Markdown resources from `content/` (dataset table, methodology, missing values, limitations, how to cite). Tool calls run in a worker thread; unexpected errors are logged and returned as a generic error result; an unknown resource is an invalid-params error. `analysis_link` returns full URLs to `DATAHUB_SITE_URL` (default new `config.SITE_URL`, https://datahub.pkdrrc.lasseigne.org). Streamable HTTP at `/mcp`, stateless with JSON responses, plus `/health`. Host/Origin checks: `MCP_ALLOWED_HOSTS` and `MCP_ALLOWED_ORIGINS`; localhost gets the SDK's checks, and a public address without a list logs a warning. Run with `python -m mcp_server` or `uvicorn mcp_server.server:app`.
- `requirements.txt`: `mcp==2.3.0` and the dependencies it adds. The newest releases of several were days old (e.g. `sse-starlette` 5.0.0 from 2026-12-27), so each is pinned to its newest release from before 2026-12-14: `python-multipart==0.0.34`, `rpds-py==2026.9.1`, `sse-starlette==3.8.0`, `starlette==1.10.0`, `uvicorn==0.56.0`. `mcp` 2.3.0 is from 2026-10-02 (2.4.1 was five days old).
- `AGENTS.md`: new "MCP server" section (what it offers, running locally, MCP Inspector, tests, Render deployment with a read-only database user); project layout and environment variable table updated. `.env.example`: the MCP variables. `pages/analysis.py` comments and `tests/test_analysis.py` now point to `db.datahub_tools.build_analysis_link`.
- Tests: `tests/test_datahub_tools.py` (new; the link and filter tests moved from `test_chat_assistant.py`, plus schema checks, null handling, error results and `site_url`). `tests/test_mcp_server.py` (new): the SDK's `Client` connected in-process (server info and instructions, tools equal the shared definitions, text and structured results, full links and `DATAHUB_SITE_URL`, schema errors, a failure that doesn't leak details, resources, unknown resource), the Host/Origin settings, and `/health` plus a refused Host over HTTP with Starlette's test client. No database needed. `tests/test_chat_assistant.py` keeps the prompt and tool-loop tests and checks its tools equal the shared definitions.
- `pyproject.toml` and `.mega-linter.yml`: `mcp_server` and `etl` added to isort's first-party packages, so MegaLinter sorts their imports like local isort does (this also clears the old isort warning on `tests/test_load.py`).
- Checked by hand: `python -m mcp_server` on port 8070 and the SDK's `Client` connecting by URL (server info, `find_datasets` found 10 human datasets, a full Analysis link); a request with a wrong `Host` got 421.
- (Agent: Claude Opus 5.5)

### Analysis links with `?genes=` or `?dataset=` work (branch `feature/fix-chat-link-filter-mismatch`)
- Problem: a chat answer about GLIS2 in PRJNA1225177 linked `/analysis?genes=GLIS2&...`, which opened the page with no gene selected. `build_analysis_link` always writes `?gene=`, so the model had written the URL itself (despite the prompt's rule to use analysis_link's url exactly) and used the tool's `genes` argument name.
- `pages/analysis.py`: `_url_gene_candidates` also reads `?genes=`, and `_parse_url_filters` also reads `?dataset=` (`_GENE_PARAMS`, `_DATASET_PARAMS`, `_url_values`). With both names, the standard one comes first and duplicates are kept once.
- `tests/test_analysis.py`: the alternative names alone and together with the standard ones.
- Checked in a headless browser: `/analysis?genes=GLIS2&datasets=PRJNA1225177` selects GLIS2 and draws its violin plot.
- (Agent: Claude Opus 5.5)

### Merge `develop` (New chat button, Ask button, Home page gutter, sticky footer, About footer) into `feature/fix-chat-link-filter-mismatch`
- Conflict in this changelog only: both sides kept. No code conflicts.
- (Agent: Claude Opus 5.5)

---

## 2026-12-22

### New chat button moved to the chat card's left edge (branch `feature/new-chat-pen-icon`)
- `assets/style.css`: from 1240px the New chat button is placed against the Home page's chat card (`.hero-section`, now `position: relative`) instead of just left of the log: 1rem in from the card's left edge, and 1.5rem from its top (the card's top padding), so it stays level with the top of the log. `.data-chat-log-area` is `position: static` at that width so the card is the button's containing block. Narrower windows are unchanged (above the log, at its left).
- `tests/test_data_chat.py`: the placement test also checks that the button is 16px in from the card's border at 1300px.
- Checked in a headless browser at 1300, 1240, 1000 and 390px.
- (Agent: Claude Opus 5.5)

### Footer on the About page (branch `feature/new-chat-pen-icon`)
- `pages/about.py`: the layout ends with `footer()`, like the Home, Analysis and Downloads pages.
- `tests/test_about.py`: the layout's last child is the footer. `test_toc_links_point_to_existing_ids` now checks only the table of contents' links, since the footer's email and GitHub links aren't in-page anchors.
- Checked in a headless browser at 1300px and 390px: the footer is full width at the bottom, and the sticky "On this page" sidebar stops above it. pa11y: 0 errors on all four pages.
- (Agent: Claude Opus 5.5)

### Home page sections get the same gutter as the other pages (branch `feature/new-chat-pen-icon`)
- `assets/style.css`: the Home page's chat section (`.hero-section`) and About section (`.about-card`) are now white cards like the other pages' `.page-header` and `.section-card`: 24px below the navbar and between them, 32px from the window's sides, 8px rounded corners, a light border and the same soft shadow, on the grey page background. The footer stays full width. Removed `overflow: hidden` from `.hero-section` (left from the dot pattern), so it can't clip the New chat button.
- `assets/style.css`: the New chat button now sits beside the log from 1240px (was 1100px), since the card's padding and the gutter leave less room beside the 850px chat; the log's height allows for the gutter above the card (336px and 296px instead of 310px and 270px).
- `tests/test_app.py`: browser test that both Home cards are 32px from each side and the footer is full width.
- Checked in a headless browser at 1300, 1240, 1000 and 390px: the button stays inside the card at every width, and there is no horizontal scroll.
- (Agent: Claude Opus 5.5)

### Footer sticks to the bottom of short pages (branch `feature/new-chat-pen-icon`)
- `assets/style.css`: `#main-content` fills the window under the 68px navbar (`min-height: calc(100vh - 68px)`), and Dash's page container, `#_pages_content` and the page's root div are flex columns that stretch to fill it, so the footer (`.info-panel`, the last thing on each page) is pushed to the window's bottom with `margin-top: auto` when the page is shorter than the window. Longer pages are unchanged.
- `assets/style.css`: removed `min-height: 100vh` from `.home-page`. It didn't allow for the navbar, so the Home page was always 68px taller than the window and scrolled even when its content fit.
- `tests/test_app.py`: browser test that on a 3000px-tall window the Home page's footer ends at the window's bottom edge and the page doesn't scroll (fails without the fix).
- Checked Home, Analysis, Downloads and About at 2000px and 700px window heights: on the tall window Home and Downloads end with the footer at the bottom edge; the longer pages are unchanged; no horizontal scroll. The About page has no footer.
- (Agent: Claude Opus 5.5)

### Up-arrow Ask button in the chat question field (branch `feature/new-chat-pen-icon`)
- `components/data_chat.py`: new `data-chat-ask` button after the question field, with a Bootstrap Icons up arrow (`bi-arrow-up`, `aria-hidden`) and `aria-label="Ask"`, since it has no visible text. `type="button"`. The "Press Enter to ask" hint stays for keyboard users.
- `assets/data_chat_input.js`: Enter and the button share a new `send()` (sets `data-chat-send`, shrinks the field once cleared, counts `chat_question`). A click, or Enter/Space on the focused button, asks the question and puts focus back in the field.
- `assets/style.css`: a 28px round UAB-green button with a white arrow, inside the field's bottom-right corner so it stays by the last line as the field grows; the field has 48px right padding so text never runs under it. Darker on hover; focus outline.
- `tests/test_data_chat.py`: the button's name and icon; a browser test that it sits inside the field's right edge, sends the question, clears the field and refocuses it.
- Checked in a headless browser with an empty field and a two-line question.
- (Agent: Claude Opus 5.5)

### Writing-assistant extensions off in the chat question field (branch `feature/new-chat-pen-icon`)
- `assets/data_chat_input.js`: sets `data-gramm`, `data-gramm_editor`, `data-enable-grammarly` (Grammarly) and `data-lt-active` (LanguageTool) to `"false"` on `#data-chat-input`, so their buttons and underlines don't cover the question text. Set from the script's existing MutationObserver (renamed `prepareField`), since `dcc.Textarea` has no props for them, so a field Dash re-creates gets them again before it can be focused. The browser's own spell check is left on.
- `tests/test_data_chat.py`: browser test that the field has all four attributes.
- (Agent: Claude Opus 5.5)

### "Started a new chat." no longer shown under the chat box (branch `feature/new-chat-pen-icon`)
- `components/data_chat.py`: the `data-chat-status` line now has `visually-hidden`, so the message is still announced to screen readers (`role="status"`, needed because New chat clears the conversation) but is not shown under the question box. It was the line's only message.
- `assets/style.css`: removed the `.data-chat-status` rule (its height and margin left a gap); the log-height comments no longer count the status line.
- `assets/data_chat_scroll.js`: scrolls to show the question form's bottom instead of the hidden status line.
- `tests/test_data_chat.py`: the status line is `visually-hidden`; the New chat browser test reads the message's text content and checks the line takes no space.
- (Agent: Claude Opus 5.5)

### Home page hero is plain white (branch `feature/new-chat-pen-icon`)
- `assets/style.css`: removed the mint-green `linear-gradient` background and the faint teal dot pattern (`.hero-motif`, a `radial-gradient` with a mask) from the Home page's top section, so it is white like the sections below. Removed the `position`/`isolation` on `.hero-section` and the `z-index` on its `.search-section`, which only kept the chat above the dots.
- `pages/home.py`: removed the decorative `hero-motif` div.
- `assets/style.css`: `.hero-section` bottom padding cut from 80px to 24px (the same as its top), so the gap between the chat and the About section is 88px instead of 144px (the About section's own 64px top padding is unchanged).
- (Agent: Claude Opus 5.5)

### Data chat New chat button: pen icon, beside the answers (branch `feature/new-chat-pen-icon`)
- `components/data_chat.py`: the New chat button moved from the right of the question field to the conversation. The button and the log share a new `data-chat-log-area` wrapper. The button shows a Bootstrap Icons pen (`bi-pencil-square`, `aria-hidden`) before its visible "New chat" text, so its accessible name is unchanged. It is still hidden until there is a conversation.
- `assets/style.css`: on windows at least 1100px wide the button sits to the left of the log, level with its top, outside the 850px chat so the log and question field stay the same width and lined up. On narrower windows and phones there is no room beside the chat, so it sits above the log at its left, and the log's height allows 40px more for that row. It is a quiet text button (no border; light grey on hover; green focus outline) instead of an outlined Bootstrap button. Rules left over for buttons next to the question field (gap, phone wrap) were removed.
- `assets/data_chat_scroll.js`: when the page scrolls to show the chat, it keeps the New chat button in view.
- `tests/test_data_chat.py`: the icon and text; the button is with the log and not in the question form; a browser test that it is left of the log and level with its top at 1300px, and above the log at its left edge at 400px. The layout-order tests now look for the log inside `data-chat-log-area`.
- Checked in a headless browser at 1300px, 1000px and phone widths, with and without keyboard focus.
- (Agent: Claude Opus 5.5)

### Merge `develop` (runs and FASTQ files in their own tables) into `feature/fix-chat-link-filter-mismatch`
- Conflict in this changelog only: both sides kept. `components/chat_assistant.py` merged without conflicts.
- (Agent: Claude Opus 5.5)

---

## 2026-12-18

### Data chat links no longer hide the datasets they name (branch `feature/fix-chat-link-filter-mismatch`)
- Problem: the chat sometimes linked a dataset with a filter it does not match, e.g. `/analysis?gene=AAMP&datasets=PRJNA1225177&scientific_name=Mus+musculus` (a human dataset with a mouse filter). The Analysis table shows a dataset only if one of its samples matches every filter, so the page opened with an empty table and no plot.
- `db/chat_tools.py`: new `datasets_with_matching_samples()` returns which of the given datasets have a sample matching all the filters (case-insensitive) and age bounds, the same rule as the Analysis table.
- `components/chat_assistant.py`: the `analysis_link` tool keeps the answer's datasets and leaves out filters that would hide any of them. A filter is dropped if some named dataset has no sample matching it; if the remaining filters still hide a dataset together, they are all dropped. The result then includes a note naming the dropped filters so the answer does not claim them; the tool description says so. No query runs when a link has no filters.
- `tests/test_chat_tools.py`, `tests/test_chat_assistant.py`: the query's conditions, and link cases (the reported link, matching filters kept, only the hiding filter dropped, no query without filters).
- Checked on the local database and in a browser: the reported link opened with an empty table; the corrected link (`/analysis?gene=AAMP&datasets=PRJNA1225177`) shows PRJNA1225177 and draws the AAMP plot.
- (Agent: Claude Opus 5.5)

### Merge `develop` (multi-gene chat links, `?gene=` separators and first-load plotting, chat headings) into `feature/fix-automatic-sample-counts`
- Conflict in this changelog only: both sides kept. `components/chat_assistant.py`, `pages/analysis.py` and `tests/test_analysis.py` merged without conflicts.
- (Agent: Claude Opus 5.5)

### Merge `develop` (wild-type-only datasets, violin quartiles, heatmap gene updates) into `feature/fix-automatic-sample-counts`
- Conflicts: this changelog (both kept), the `pages/analysis.py` imports, and `tests/test_analysis.py` (both sides' tests kept).
- `develop` now sums TPM per gene symbol with `group_by(Sample.id, Gene.gene_name)`, so the heatmap's run labels moved out of that query into a second one (see the next entry).
- (Agent: Claude Opus 5.5)

### Runs and FASTQ files in their own tables (branch `feature/fix-automatic-sample-counts`)
- Problem: the first version of this fix (2026-12-15) stored all runs of a sample in one cell (`sample.run` = "SRR1; SRR2", same for the hashes and FASTQ columns), which breaks first normal form. `sample.fastq_ftp` and `sample.fastq_md5` already broke it on `develop`: 293 of 458 runs listed 2 or 3 files in one cell.
- `migrations/versions/e5f6a7b8c9d0_*.py` replaces `d4e5f6a7b8c9` (widen run columns), which was never deployed. New `run` table (`id`, `sample_id`, `run`, `run_hash`, `read_hash`; one row per SRA run) and `fastq_file` table (`id`, `run_id`, `ftp`, `md5`; one row per file). Existing rows are moved before the five columns are dropped from `sample`. The downgrade moves them back, and stops with an error if a sample has several runs.
- `db/models.py`: `Run` and `FastqFile` models with relationships; `RUN_SEPARATOR` moved to `pages/analysis.py`, since runs are only joined for display.
- `etl/load.py`: one `sample` row per BioSample with one `run` row per run and one `fastq_file` row per file (the load stops if a run lists a different number of files and checksums). `bases`, `spots`, `size_mb`, `avg_length` and the dates stay in `sample`, combined across runs as before; the app does not read them. TPM is still the read-weighted mean of a sample's runs.
- `pages/analysis.py`: heatmap sample labels are the sample's runs, read with a second query and joined for display ("SRR1; SRR2"), so they work with `develop`'s per-gene TPM sums and its SQLite tests; the combined-runs note counts samples with more than one `run` row. `tests/test_analysis.py`: `develop`'s SQLite fixture adds a `run` row per sample.
- `AGENTS.md`: the FASTQ exception is removed; combined values for display are joined in the query, not stored.
- `tests/test_load.py`: per-run columns are left out of the sample row; FASTQ files are split and paired with their checksums.
- Deploy: `alembic upgrade head`, then `python -m etl.load` (a reload is required to combine the runs), then copy the database to Render.
- (Agent: Claude Opus 5.5)

### Data chat replies no longer add headings to the home page (branch `feature/multiple-url-genes`)
- Problem: axe DevTools reported "Heading levels should only increase by one" on the home page after a chat answer. The model wrote Markdown headings (e.g. `### Best overall options`), `dcc.Markdown` rendered them as real `<h3>`s, and the only heading before the chat is the page's hidden `<h1>`. Any level would also have put chat sections into screen readers' list of page headings.
- `components/data_chat.py`: new `headings_as_bold()` turns Markdown headings in assistant replies (`#`–`######`, and text over `===`/`---` underlines) into bold lines before rendering. Fenced and indented code, horizontal rules, lists and tables are left alone.
- `components/chat_assistant.py`: the system prompt asks for bold lead-in lines instead of Markdown headings.
- `tests/test_data_chat.py`: conversion cases, cases that must not change, and a browser test that a reply with `###` and `##` leaves no `h1`–`h6` in the chat log (fails without the fix). `tests/test_chat_assistant.py`: the prompt rule.
- Checked with a live answer in the browser: no headings in the chat log, the model used bold lead-ins, and the page outline reads H1, H2, H3.
- (Agent: Claude Opus 5.5)

### Data chat links open several genes when an answer compares them (branch `feature/multiple-url-genes`)
- `components/chat_assistant.py`: `build_analysis_link` and the `analysis_link` tool take `genes` (a list) instead of one `gene`. Several genes go in one comma-separated `?gene=` parameter, which the Analysis page opens as a heatmap; names are deduplicated ignoring case and capped at `MAX_LINK_GENES` (50, the heatmap's limit). The system prompt tells the model to pass every gene the answer compares or lists, and gives a "Compare Pkd1, Pkd2 and Lcn2…" link example.
- `tests/test_chat_assistant.py`: tests for a multi-gene link (order, deduplication, blanks), the 50-gene cap, and the prompt rule; existing tests use `genes=`. `tests/test_analysis.py`: the chat-link round-trip test now checks two genes parse back from the URL.
- Checked with two live questions on the local database: "Compare Pkd1, Pkd2 and Lcn2 expression in PRJNA342113" linked `?gene=Pkd1%2CPkd2%2CLcn2`, and a VCAM1-only question linked just `?gene=VCAM1`.
- (Agent: Claude Opus 5.5)

### Merge `develop` (plot-genes pause, wild-type-only datasets, violin quartiles, combobox fixes) into `feature/multiple-url-genes`
- `pages/analysis.py`: `update_selectors` conflicted. Develop added a `plot-genes` output (the genes sent straight to the plot after a dataset change); this branch added the gene dropdown's options. Both are kept, in the order value, options, `plot-genes`. Both are needed: if the dropdown cleared a value that arrived before its options, develop's pick-pause callback would copy the empty selection to `plot-genes` and empty the plot.
- `tests/test_analysis.py`: import conflict resolved to develop's list (which already includes `pytest`); develop's `plot-genes` test unpacks the new options output.
- `AGENTS_CHANGELOG.md`: both sides kept.
- (Agent: Claude Opus 5.5)

---

## 2026-12-17

### Normal form check added to AGENTS.md (branch `feature/fix-automatic-sample-counts`)
- Problem: combining sequencing runs stored several run accessions in one `sample.run` cell, which breaks first normal form. Nothing in the project guidance warned about it.
- `AGENTS.md`: new "Schema design: check the normal forms" section under Database (1NF-3NF, warning signs, what to do instead), and a rule for AI agents to stop and tell the user before writing code that would break a normal form.
- The joined run columns on this branch are not fixed yet.
- (Agent: Claude Opus 5.5)

### Analysis page lists wild-type-only datasets (issue #89, branch `feature/fix-missing-human-dataset`)
- Problem: the Analysis table showed 23 of 24 datasets (9 of 10 human) with no filters changed. PRJNA1207576 was loaded correctly, but all 6 of its samples are `wild-type`, a value deliberately left out of the Underlying variant options (nearly every dataset has wild-type controls, so it would match almost everything). No option or "Include datasets with..." box could match it, and chat links to it opened an empty table.
- `pages/analysis.py`: new checkbox "Include datasets only containing wild-type samples" (`include-wildtype-only`) under the Underlying variant filter, checked by default. It matches datasets in which every sample is wild-type, so the variant options behave as before. It is a checkbox, not a dropdown option, because wild-type is not a variant. The filter's SQL condition moved to `_variant_condition()`. Chat links that name a variant uncheck it, like the "Not provided" box.
- `assets/accessibility.js`: the new checkbox gets the same role and accessible-name fixes as the other single checkboxes.
- `content/about/user-guide.md`: describes the checkbox.
- `tests/test_analysis.py`: the variant filter on an in-memory SQLite table (CI has no database), clearing all variants, and chat links.
- `assets/accessibility.js`, `tests/test_accessibility.py`: dropdown fix copied unchanged from `feature/add-skip-to-main-content-links` (see "Analysis page dropdowns exposed as comboboxes" there) so this branch also passes axe DevTools' `label-content-name-mismatch` check.
- `assets/style.css`: the "Show all datasets" link-style button, shown after opening a chat link, uses the same color as the site's other links. The theme's color had 2.4:1 contrast on white (WCAG AA needs 4.5:1).
- (Agent: Claude Opus 5.5)

### Violin plot quartiles match the summary table and CSV (branch `feature/fix-violin-quartiles`, issue #115)
- Problem: Plotly calculated the violin plot's Q1 and Q3 in the browser with its default method (R's `quantile(type = 5)`), while the table and CSV used pandas (type 7). For values 1 and 2 the plot showed 1.00 and 2.00, the table 1.25 and 1.75.
- `components/tpm_violin_plot_plotly.py`: new `quartiles()` (pandas' default method), used by the plot and by `update_table` in `pages/analysis.py`. The box is now drawn from these values instead of from the samples. Whiskers keep Plotly's 1.5 IQR rule but use the new quartiles, so in small groups they can end at a different sample. Table and CSV values, p-values, max, median and min are unchanged.
- `assets/plot_tooltip.js`: the hover box takes Q3, median and Q1 from the box trace, because the violin trace still holds Plotly's own quartiles.
- `content/about/methodology.md`: documents the quartile method and the whisker rule.
- `assets/style.css`: inline code takes the color of the surrounding text. The new text has the first inline code on the About page, and Bootstrap's pink failed pa11y's contrast check there (3.82:1; 4.5:1 is needed).
- `tests/test_tpm_violin_plot_plotly.py`, `tests/test_analysis.py`: box quartiles against pandas for n = 2 and n = 5, table against plot, whiskers with an outlier, a group without samples, and Q1/Q3 in the hover box (browser test). They fail on the old code.
- `assets/accessibility.js`, `tests/test_accessibility.py`: copied unchanged from `feature/add-skip-to-main-content-links` (see "Analysis page dropdowns exposed as comboboxes" there) so this branch also passes axe DevTools' `label-content-name-mismatch` check.
- (Agent: Claude Opus 5.5)

---

## 2026-12-16

### Heatmap redraws when genes are added (branch `feature/fix-heatmap-gene-updates`)
- Problem: adding ABCA11P, ABCA12 and ABCA13 to a heatmap of ABAT and ABCA1 (PRJNA1091688) left the old two-gene heatmap in place, and picking 30 or more genes from the dropdown never drew one. Two causes, both in `pages/analysis.py`:
  - **Symbols with several Ensembl IDs.** 484 human and 311 mouse gene symbols have more than one Ensembl gene ID (e.g. ABCA11P, CD99), so each sample has several TPM rows for them. `build_expression_matrix` raised "Each sample must have one TPM value per gene", the plot and table callbacks returned HTTP 500, and the page kept the old plot without a message. `_get_heatmap_data`, `_get_tpm_data` and `_get_tpm_range` now sum TPM per sample and symbol in SQL (`_symbol_tpm`). Violin plots, their table and p-values change for these symbols: they used to count each sample once per Ensembl ID.
  - **One redraw per click.** Every pick queued a full heatmap and table, and the final plot waited behind the outdated ones (about 15 seconds for 45 genes on the 110 runs of PRJNA1225177 with the development server; now under 2). The plot and table read the new `plot-genes` store, which a clientside callback sets once the gene selection has been unchanged for 0.6 seconds (`_GENE_PICK_PAUSE_MS`). `update_selectors` sets it directly, so dataset changes and links draw at once.
- `tests/test_analysis.py`: query tests on an in-memory SQLite database with a two-ID symbol, a test that a dataset change passes the genes straight to the plot, and a browser test that 30 quick picks give one redraw. All four new tests fail on the old code.
- `assets/accessibility.js`, `tests/test_accessibility.py`: copied unchanged from `feature/add-skip-to-main-content-links` (see "Analysis page dropdowns exposed as comboboxes" there) so this branch also passes axe DevTools' `label-content-name-mismatch` check.
- Not changed: `gene_expression_summary` in `db/chat_tools.py` still counts each Ensembl ID as a sample for these symbols.
- (Agent: Claude Opus 5.5)

### Analysis page dropdowns exposed as comboboxes (branch `feature/add-skip-to-main-content-links`)
- Problem: axe DevTools reported `label-content-name-mismatch` (WCAG 2.5.3) on five multi-select dropdowns (Scientific name, Sex, Underlying variant, Sample type, Groups). Their accessible name listed the selection, which can't match the visible text: Dash puts the count in a different order and long selections are cut off with an ellipsis. The rule is off by default in axe-core, so pa11y and default axe runs don't report it.
- `assets/accessibility.js`: `applyLabels()` gives every Analysis dropdown `role="combobox"` with its visible label as the name; the selection is exposed as the value. The clear (x) icon is `aria-hidden` so "Clear selection" isn't read as part of the value.
- `tests/test_accessibility.py` (new): role and name of all 11 dropdowns, and that they survive a new, long multi-selection.
- Verified: 270/270 tests; with dropdowns closed, axe WCAG 2.0-2.2 A/AA and HTML_CodeSniffer WCAG2AA report no errors on the running Analysis page.
- (Agent: Claude Opus 5.5)

### Skip link is the first Tab stop after navbar navigation (branch `feature/add-skip-to-main-content-links`)
- Problem: the skip link was on every page, but it was the first Tab stop only when a page was opened by URL. Dash swaps pages without a reload, so after a navbar click focus stayed on the clicked link, past the skip link (WCAG 2.4.1).
- `assets/page_focus.js` (new): when an internal link opens a page (including the one already open), focus moves to `#page-top`. Links to a section (`/about#...`) are still focused by `anchor-scroll.js`; back/forward is left to the browser.
- `app.py`: `#page-top`, an empty, visually hidden focus target before the skip link (not a tab stop itself).
- `tests/test_skip_link.py` (new): the skip link is first, visible and works on all four pages, by URL, navbar click, navbar Enter and a click on the open page's own navbar link; About menu links still focus their section.
- Verified: 268/268 tests; axe 0 violations on all four pages (without the Bootstrap theme, which was unavailable in the test environment). MegaLinter and pa11y still need a run before committing.
- (Agent: Claude Opus 5.5)

---

## 2026-12-15

### Sequencing runs combined into biological samples (branch `feature/fix-automatic-sample-counts`)
- Problem: the `sample` table held one row per SRA run, so PRJNA1225177 (55 samples) and PRJNA891209 (6 samples), with two runs per sample, were counted, plotted and tested twice over.
- `etl/load.py`: runs sharing a BioSample within a BioProject become one `sample` row. Run accessions, FASTQ links and hashes are listed with "; "; bases, spots and size are summed. TPM is the mean across runs weighted by each run's read count (`spots`), which approximates quantifying the pooled reads. The load stops with an error if such runs differ in any sample or library field (genotype, experiment, ...) or if a TPM file holds only some of a sample's runs.
- `migrations/versions/d4e5f6a7b8c9_*.py` (new), `db/models.py`: `run`, `run_hash` and `read_hash` widened to text. No page queries changed: counts, plots, tests, CSV and chat all read the `sample` table.
- `config.py`: SAMPLE_COUNT 458 -> 397 (148 human, 249 mouse); same in `content/about/datasets.md` and the Samples (n) column of `content/downloads/datasets.md`. The v0.2.0 entry in `release-history.md` is unchanged. VERSION not bumped.
- `content/about/limitations.md`: run-counting limitation removed. `methodology.md`: how runs are combined. `components/chat_assistant.py`: prompt says a sample is a biological sample.
- `pages/analysis.py`: a note below the plot and table, linking to Research methodology, when the selected dataset has samples combined from several runs (read from the database, so future datasets are covered). The run separator is now `RUN_SEPARATOR` in `db/models.py`, shared with `etl/load.py`. Test in `tests/test_analysis.py`.
- `tests/test_load.py` (new); `tests/test_downloads.py`: Samples (n) must add up to SAMPLE_COUNT.
- Checked with a full load into a scratch PostgreSQL database: 397 samples (61 combined), stored TPM matches the source files, pytest passes (259). Not run: MegaLinter, pa11y.
- Deploy: `alembic upgrade head`, then `python -m etl.load` (a reload is required), then copy the database to Render.
- Superseded on 2026-12-18: runs and FASTQ files now have their own tables (see that entry); migration `d4e5f6a7b8c9` was replaced.
- (Agent: Claude Opus 5.5)

### Merge `develop` (zoomed plot hover tooltips) into `feature/multiple-url-genes`
- Conflict in this changelog only: both sides kept.
- (Agent: Claude Opus 5.5)

### Analysis page `?gene=` accepts any gene list separator (branch `feature/multiple-url-genes`)
- `pages/analysis.py`: `_url_gene_candidates` already took comma lists and repeated `?gene=` parameters; it now splits with `_split_gene_list`, the same splitter as a list pasted into the gene search box, so commas, semicolons and spaces (`?gene=Pkd1+Pkd2`, `?gene=Pkd1%20Pkd2`, `?gene=Pkd1;Pkd2`) all work, and a name repeated in another casing is kept once.
- `tests/test_analysis.py`: parametrized test covering each separator, mixed separators with repeated parameters, empty entries, and casing duplicates.
- Checked in a browser on the local database: each form selects the genes and draws the heatmap.
- (Agent: Claude Opus 5.5)

### Analysis page plots `?gene=` links on the first load (branch `feature/multiple-url-genes`)
- Problem: opening an Analysis link with `?gene=` often showed the genes in Gene selection but no plot ("Type a gene name…"), usually on the first load after the server started; reloading plotted it. Logging the callbacks showed `update_selectors` returned the URL genes, yet the one `update_plot` call that followed got an empty gene list.
- Cause: on load, `update_selectors` sets the gene dropdown's value and `update_gene_search` sets its options, as separate requests. Dash 4's dropdown drops a value that is not among its options, so when the value arrived first the browser cleared it, and the plot ran with no genes.
- `pages/analysis.py`: `update_selectors` now also sends the gene options (the genes it selects) with the value (`allow_duplicate`, `prevent_initial_call="initial_duplicate"`), so the value never arrives without its options.
- `tests/test_analysis.py`: the value and options are returned together, on first load from a link and on a later dataset change.
- Checked on six cold starts of the local app: `?gene=Pkd2` and `?gene=Pkd1+Pkd2` plotted on the first load every time, with no browser console errors (before the fix, three of four cold starts failed).
- (Agent: Claude Opus 5.5)

### Merge `develop` (About page wording, then zoomed plot hover tooltips) into `feature/fix-chat-gene-case`
- Conflicts in this changelog only, both times: both sides kept.
- (Agent: Claude Opus 5.5)

### Data chat looks up a named gene's expression first (branch `feature/fix-chat-gene-case`)
- Problem: "What dataset for studying CFTR" filtered `underlying_variant = CFTR`, reported no match, and only offered to check expression as a follow-up. The filters example in the tool schema was `{"underlying_variant": "Pkd1"}`, the only place a gene symbol appeared, and the system prompt said nothing about questions that name a gene.
- `components/chat_assistant.py`: the system prompt explains that `underlying_variant` is the PKD gene a model carries, not the genes measured, and adds rules for questions that name a gene: call `gene_expression_summary` first unless the user asks about mutant or model samples, check `underlying_variant`/`genotype` in the same turn, and answer from whichever has results instead of offering the other as a follow-up. The filters example is now `{"sex": "female", "tissue": "kidney"}`, and `find_datasets` says its filters match metadata only.
- `components/chat_assistant.py`: the system prompt also tells the model to write for researchers and never show field, tool or parameter names (e.g. `underlying_variant`) in answers, with plain-word replacements ("PKD model gene", "species", "sample type").
- `tests/test_chat_assistant.py`: tests for the prompt rules and the filters example.
- Checked with one live question on the local database: the model called `gene_expression_summary`, then `list_field_values` for `underlying_variant` and `genotype`, and answered with the CFTR expression table and a note that no dataset models CFTR. After the plain-words rule, the CFTR answer and a "Pkd2 models in female mice" answer contained no field names.
- (Agent: Claude Opus 5.5)

### Data chat finds human genes whose mouse symbol differs only in case (branch `feature/fix-chat-gene-case`)
- Problem: on Render the chat said VCAM1 had no human expression, while locally it answered. `db/gene_search.py` `resolve_gene` matched case-insensitively through `{name.lower(): name}` built from a set, so human `VCAM1` and mouse `Vcam1` collided and the winner depended on set order, which changes with each process's hash seed. A gunicorn worker that picked `Vcam1` then filtered on "Homo sapiens" and found nothing, even when the exact human symbol was typed. 17,235 gene names have case variants like this.
- `db/gene_search.py`: an exact spelling is used as typed; other casings resolve to the first variant in sorted order; the typo fallback also searches in sorted order. Answers no longer differ between processes.
- `db/chat_tools.py`: `gene_expression_summary` matches every case variant (`lower(gene_name) = ...`, served by the `ix_gene_gene_name_lower` index), groups by spelling too, and names the spelling in each group, so a species filter narrows the result instead of emptying it. `components/chat_assistant.py`: the tool description says so.
- `tests/test_chat_tools.py`: tests for the exact spelling, case-variant resolution, agreement across six hash seeds in separate processes, and the summary's case-insensitive filter. The three that target the bug fail on the old code.
- (Agent: Claude Opus 5.5)

### Plot hover details no longer cut off when zoomed (branch `feature/improve-zoomed-plot-legibility`)
- Problem: Plotly draws its hover labels inside the plot's SVG and never wraps them. At 400% zoom the heatmap's label was about twice as wide as the plot, so both ends of every line were cut off. The violin plot's six separate labels and group name were cut off too.
- `assets/plot_tooltip.js` (new): one HTML tooltip for both plots. It wraps, stays inside the window and below the sticky navbar, and hides on mouse-out, scroll, resize, redraw or Escape. Text is added as text nodes, never as HTML.
  - Heatmap: the same text as before, for cells, annotation tracks and significance stars.
  - Violin plot: hovering a point shows only that sample's value; hovering the rest of the violin shows max, Q3, median, Q1 and min. Both start with the full group name (and its number when the narrow axis shows numbers). Plotly's x position and density (kde) are no longer shown.
- `components/tpm_violin_plot_plotly.py`: `hoverdistance` is 3 px instead of Plotly's 20, so points no longer claim most of the violin and the summary stays reachable.
- `assets/style.css`: styles for `#plot-tooltip`; Plotly's own labels are hidden.
- `tests/test_tpm_heatmap_plotly.py`, `tests/test_tpm_violin_plot_plotly.py`: browser tests on a 176 px wide plot (the width at 400% zoom) that the whole text shows inside the window and Plotly's labels are hidden.
- (Agent: Claude Opus 5.5)

### About page wording: abbreviations, American spelling, Oxford commas (branch `feature/improve-about-page`)
- Abbreviations: NCBI spelled out at first use on the About page (`content/about/datasets.md`) and on the Downloads page (`pages/downloads.py`); HPC introduced and TPM no longer re-introduced in `methodology.md`; GEO and ENA abbreviations removed because they were never used (`methodology.md`, `limitations.md`); heading is now "Quality control (QC)" and later mentions use QC (`methodology.md`, `future-directions.md`).
- `acknowledgments.md`: "UAB/CHOP PKD group" is now "UAB/Children's Hospital PKD group". CHOP here means Children's Hospital, not Children's Hospital of Philadelphia; the abbreviation is dropped because it was used only once.
- `content/about/contact.md`: support line now credits the Lasseigne and Mrug labs (the rest of IDAR); the department, school, and university affiliation was removed from it. The Lasseigne Lab link is kept.
- Left unchanged on purpose: the UAB IT-Research Computing acknowledgment (their recommended wording) and the publisher name in the suggested citation (`how-to-cite.md`).
- `content/about/faq.md`: the glossary said log10(TPM + 1) is the scale used in plots, but only violin plots use it. It now says heatmaps use log2(TPM + 1) converted to z-scores, and the Heatmap entry defines the z-score.
- Example chat question is in quotation marks on the Home page (`components/data_chat.py`) and in `user-guide.md`.
- User-visible British spellings ("colour", "tick"/"untick") and missing serial commas fixed in the About copy, `pages/analysis.py`, and `assets/accessibility.js`; `join_and()` in `components/tpm_heatmap_plotly.py` now adds the serial comma for 3 or more items (with a test). Code comments were left as they are.
- (Agent: Claude Opus 5.5)

---

## 2026-12-14

### Merge `develop` (Heersink funding hotfix) into `feature/add-google-analytics`
- Conflict in this changelog only: both sides kept.
- (Agent: Claude Opus 5.5)

### Custom Google Analytics events (branch `feature/add-google-analytics`)
- `assets/analytics_events.js` (new): `window.datahubTrack(name, params)` pushes `{event, ...}` to `dataLayer` for a Tag Manager ID or calls `gtag("event", ...)` for a GA4 ID, and does nothing unless the production tag set `window.DATAHUB_ANALYTICS`. Empty values are dropped and strings capped at 100 characters (the GA4 limit).
- Events: `plot_created` (dataset, plot type, gene count, gene for violin plots; sent once per new dataset/genes/plot type, not on filter-only redraws or message figures), `data_export` (CSV or PNG, with the same plot fields) and `chat_question` (no parameters; the question text is never sent).
- `pages/analysis.py`: a no-output clientside callback on the plot figure calls `datahubPlotShown`. `assets/accessibility.js`: the PNG and CSV download handlers call `datahubTrackExport`. `assets/data_chat_input.js`: Enter on a non-empty question calls `datahubTrack("chat_question")`.
- `components/analytics.py`: the head snippet sets `window.DATAHUB_ANALYTICS` to `gtm` or `gtag`.
- `AGENTS.md`: new Analytics section listing the events and the Tag Manager setup (variables, Custom Event trigger, GA4 Event tag, GA4 custom dimensions).
- `tests/test_analytics.py`: browser tests for off mode, Tag Manager and GA4 modes, plot de-duplication, export parameters, and that chat text is not sent. Checked by hand on the local database that the plot callback fires on the real Analysis page.
- (Agent: Claude Opus 5.5)

### Google Tag Manager container IDs accepted (branch `feature/add-google-analytics`)
- The site's Google tag is a Tag Manager container (`GTM-…`), not a GA4 measurement ID (`G-…`). `components/analytics.py` now accepts either: `GTM-` IDs get Tag Manager's standard `<head>` snippet (which pushes the `gtm.js` start event that fires the container's page-load triggers; the `<noscript>` iframe is left out because Dash needs JavaScript), and `G-` IDs keep the gtag.js snippet. Other formats are still rejected before being written into the script.
- `tests/test_analytics.py`, `.env.example`, `AGENTS.md`: updated for both ID types.
- (Agent: Claude Opus 5.5)

### Google Analytics on the production site only (branch `feature/add-google-analytics`)
- `components/analytics.py` (new): adds the GA4 `gtag.js` tag to the page `<head>` only when `RENDER=true`, `RENDER_GIT_BRANCH=main` and `GA_MEASUREMENT_ID` holds a valid `G-` ID, so local runs, tests, CI and preview or develop deploys send nothing. The ID is checked against a pattern before it is written into the script tag. Page changes inside the app are counted by GA4's enhanced measurement (browser history events), so no callback was needed.
- `app.py`: `app.index_string` now comes from `build_index_string()`, which keeps `lang="en"` and every Dash placeholder.
- `.env.example`, `AGENTS.md`: document `GA_MEASUREMENT_ID` and where `lang="en"` now lives.
- `tests/test_analytics.py` (new): on only when all three conditions hold, rejects non-GA4 IDs, tag inside `<head>`, template keeps `lang="en"` and the Dash placeholders, and the test app has no tag.
- (Agent: Claude Opus 5.5)

### Heersink institutional support added to Funding (branch `hotfix/add-heersink-funding`)
- `content/about/funding.md`: new paragraph acknowledging UAB Heersink School of Medicine Institutional Support, placed after the NIDDK/NIH grant and before the NIH disclaimer (which applies only to the NIH funding).
- (Agent: Claude Opus 5.5)

---

## 2026-12-11

### Merge `main` (v0.2.0 release metadata hotfix) into `hotfix/speed-up-gene-search`
- Conflict in this changelog only: both sides kept, with main's 2026-12-10 entry placed between this branch's 2026-12-11 and 2026-12-09 entries.
- (Agent: Claude Opus 5.5)

### Release and hotfix branches merge back into develop by PR (branch `hotfix/speed-up-gene-search`)
- `AGENTS.md` Git conventions: `release/*` and `hotfix/*` now merge back into `develop` through a second pull request (one reviewer) instead of `git merge` from the terminal, because `develop`'s ruleset requires one approval. Added how to handle conflicts on that PR, and updated the branch table and the Pull requests reviewer counts to match.
- (Agent: Claude Opus 5.5)

### Hotfix branches documented (branch `hotfix/speed-up-gene-search`)
- `AGENTS.md` Git conventions: added Gitflow `hotfix/*` branches (branch from `main`, merge to `main` via PR with two reviewers, then back into `develop` via the terminal, or into an open `release/*` branch instead), the naming rule and example, and a note to run migrations after deploying. Pull requests section: hotfix PRs need two reviewers.
- The gene-search speed-up below moved from uncommitted changes on `release/v0.2.0` (already merged to `main`) to this hotfix branch from `main`.
- (Agent: Claude Opus 5.5)

---

## 2026-12-10

### v0.2.0 release patch: release date, contact email, Zenodo DOI (branch `hotfix/v0.2.0-release-metadata`, from `main`)
- `config.py`: `UPDATED` set to `2026-12-10`, the v0.2.0 release date (feeds the footer, About header and version tile).
- `content/about/release-history.md`: v0.2.0 dated 2026-12-10.
- `components/footer.py`, `content/about/contact.md`, `content/about/feedback.md`: contact email changed from the temporary bnp0001@uab.edu to the DataHub address pkddatahub@uab.edu. Closes the 2026-11 TODO to replace the temporary address.
- `content/about/code-availability.md`, `faq.md`, `how-to-cite.md`, `methodology.md`: "[Zenodo DOI pending]" replaced with the v0.2.0 processed-data DOI [doi:10.5281/zenodo.25104712](https://doi.org/10.5281/zenodo.25104712).
- (Agent: Claude Opus 5.5)

---

## 2026-12-09

### Faster gene search on the Analysis page (branch `hotfix/speed-up-gene-search`)
- Problem: typing in Gene selection took about 2 seconds per search (3.5 s for one letter). `gene.gene_name` had no index, so `ILIKE 'pkd2%'` read all ~157,000 genes, and Postgres underestimated the dataset's samples (1 vs 110) so it repeated that scan once per sample.
- `migrations/versions/c3d4e5f6a7b8_index_gene_name_lower.py` (new): btree index `ix_gene_gene_name_lower` on `lower(gene_name) text_pattern_ops`. No extension needed (pg_trgm was the alternative). `db/models.py`: the same index declared on `Gene`.
- `pages/analysis.py`: `_search_genes` filters with `lower(gene_name) LIKE lower(term) || '%'` instead of `ILIKE`, so the index is used. New `_like_prefix` escapes `%`, `_` and `\` so typed characters match literally. Results are unchanged.
- Measured on the local database: "pkd2" 7 ms, "PKD" 54 ms, "p" 19 ms (were 2.0 to 3.5 s). An empty search is still slow but the page never runs one.
- `tests/test_analysis.py`: test for `_like_prefix`.
- Deploy: run `alembic upgrade head` on each database (the index builds in a few seconds).
- (Agent: Claude Opus 5.5)

---

## 2026-12-08

### Merge `develop` (v0.2.0 content, data chat, gunicorn, Analysis/Downloads rename) into `feature/render-db-upload`
- Conflict resolved in this changelog only: both sides kept; this branch's "Document Render database update procedure" entry moved under develop's existing 2026-11-11 heading so the log stays newest first. `AGENTS.md` merged without conflict (this branch's "Updating the Render database" section and develop's layout, env-var and gunicorn edits touch different parts).
- (Agent: Claude Opus 5.5)

### Merge `develop` (v0.2.0 About and Downloads content) into `feature/allow-pasting-multiple-genes`
- Conflicts resolved in `content/about/user-guide.md` (Step 3 keeps this branch's Enter and paste instructions and develop's sentence on species-specific gene symbols) and this changelog (both sides kept).
- (Agent: Claude Opus 5.5)

### About page: Heersink School of Medicine and IDAR grant number (branch `feature/v0.2.0-about-and-downloads`)
- `content/about/overview.md`, `content/about/contact.md`: Lasseigne Lab now placed in the UAB Heersink School of Medicine (contact: department, school, university).
- `content/about/funding.md`: grant cited as U54DK126087-07, attributed to the Informatic and Data Analytics Resource (IDAR), the DataHub's own portion of the UAB Childhood Cystic Kidney Disease Core Center U54, instead of the core project number U54DK126087 to the center as a whole.
- Left unchanged: how-to-cite publisher (institution), acknowledgments (lab list and UAB IT-Research Computing), footer logo alt text, Cheaha mentions.
- (Agent: Claude Opus 5.5)

---

## 2026-12-07

### Age range: boxes level with the Unit, Sex and Scientific name dropdowns (Claude Opus 5.5)
- Bug: since the visible "Minimum"/"Maximum" labels were added above the age boxes, the boxes sat about 28 px below the Sex and Scientific name dropdowns, and the row's `align-items-center` lifted the Unit label and dropdown above the boxes.
- `pages/analysis.py`: the "Minimum"/"Maximum" labels now sit below their boxes (still `<label htmlFor>`, so each box keeps its accessible name); "Age range" stays the visible heading. The boxes' group and the row use `align-items-start`, the row lost its `mt-1`, and the "–" is centred on the 32 px boxes (`lineHeight: 32px`, `pb-1` removed). `assets/style.css`: `.age-bound-label` has a top margin instead of a bottom one.
- Checked in the browser: at 1440 px the Scientific name, Sex and Unit dropdowns all start at the same height and the age boxes are centred on them (boxes 32 px, dropdowns 34 px); at 320 px (400% zoom) the labels stay under their boxes, Unit wraps below, no horizontal scrolling.

### Gene selection: Enter adds an exact name; genes are added only on paste or Enter (Claude Opus 5.5, branch `feature/allow-pasting-multiple-genes`)
Addresses PR review comments.
- Enter: Dash 4's own Enter handler toggled the first option shown, so it could deselect an already-selected gene listed first (e.g. Pkd1l1 while typing "Pkd1"), pick a partial match, or do nothing before the server's matches arrived. `assets/gene_paste.js` now blocks it (capturing `keyup` listener at `document`, so React's listener never sees Enter in the gene search box) and sends the box text to a new `dcc.Store` `gene-text-submit` (`{"text", "source": "enter", "n"}`) via `dash_clientside.set_props`. The server adds only exact names (case-insensitive) in the selected dataset; a gene already selected stays selected ("Pkd1 is already selected."); a partial name adds nothing and is reported as unknown.
- Typing no longer adds genes: typing a name followed by a space or comma used to add it and clear the box, because the server could not tell typing from pasting. Pastes now also go through `gene-text-submit` (`"source": "paste"`; the paste itself is cancelled and the text around the cursor is included), and `gene_search_update` adds genes only when that store triggers. Typed text with separators is only a search. A single pasted name that is no gene is put in the box as a search, without a report; when nothing is added the text stays in the box.
- `pages/analysis.py`: `update_gene_search` gains the `gene-text-submit` input and delegates to `gene_search_update(trigger, ...)` (testable without a callback context); `add_pasted_genes(text, bioproject, current_genes, source)` no longer checks for separators. Help text: "Type a gene name and press Enter or pick it from the list, or paste a list...".
- Removed `_SEPARATOR_HINT` ("Separate gene names with spaces, commas or line breaks." after unknown names): reviewer found it redundant with the help text; run-together names such as "AppApoe" are visible in the unknown list.
- `tests/test_analysis.py`: tests for typing never adding genes, Enter on an exact name, on a partial name, on a selected gene, and a single pasted non-gene; hint removed from expected messages.
- `content/about/user-guide.md`: Step 3 mentions Enter.

### v0.2.0 release content: human datasets on Downloads, About page updated (uncommitted; intended branch `feature/v0.2.0-about-and-downloads`)
- `content/downloads/datasets.md`: new Organism column; 10 human bulk RNA-seq datasets added from `lasseignelab/rrc-datahub` branch `add-human-data` (`README.md` publications, `results/transformed-metadata/*` for variant, sample type, age and run counts). Age column renamed "Age" (P = postnatal day; iPSC-derived ages marked as time in culture). PRJNA805542 and PRJNA805547 underlying variant corrected from "Not applicable" to "Not provided" to match the metadata. Note explains that Samples (n) counts runs (PRJNA1225177 and PRJNA891209 have two runs per biological sample).
- `config.py`: VERSION 0.2.0, DATASET_COUNT 24, SAMPLE_COUNT 458 (runs, matching the app's sample table). UPDATED 2026-12-14 (release date).
- `pages/downloads.py`: summary line says "mouse and human bulk RNA-seq datasets".
- `pages/analysis.py`: `_SAMPLE_TYPE_LABELS` maps `ipsc_derived` to "iPSC-derived" (title-casing gave "Ipsc Derived").
- About copy: overview, datasets, release history (new v0.2.0 entry; "Planned" points to Future directions), future directions (human data and multi-gene views done; cross-dataset comparisons added), FAQ (GENCODE release 50 for human, species-specific symbols, Heatmap and iPSC-derived glossary entries, wild-type definition covers human models), limitations (heatmap BH scope, human model systems, no ortholog matching, sex 1 of 24, run counting), methodology (human reference GRCh38 / GENCODE 50, heatmap statistics, age units), how to cite and code availability (v0.2.0). The v0.2.0 Zenodo DOI is a visible "[Zenodo DOI pending]" placeholder.
- Run counting kept for v0.2.0 (pipeline fix not possible before release): `content/about/limitations.md` and `content/downloads/datasets.md` say tests in PRJNA1225177 and PRJNA891209 count each sample twice and that runs will be combined per sample in v0.2.1.
- `assets/style.css` (glossary rows): a term that wrapped to more lines than its definition (e.g. "TPM (transcripts per million):" on wide screens) overlapped the next row, because the term was absolutely positioned and did not count toward the row height. The term is now floated into the left padding (`float: left; margin-left: -14rem`) and the row is `display: flow-root`, so the row grows to the taller of term and definition; the narrow-screen (<576px) stacked layout is unchanged. Checked in Chrome at 1400 and 700 px. Pre-existing on `develop`.
- Not run yet: pytest, MegaLinter, pa11y.
- (Agent: Claude Opus 5.5)

---

## 2026-12-04

### `?gene=` links use the selected dataset's spelling (branch `feature/allow-pasting-multiple-genes`)
- Bug: a link such as `/analysis?datasets=<human dataset>&gene=pkd1` (from the home-page data chat or typed by hand) could open with no gene selected. `_resolve_url_genes` matched the whole gene table, could return the mouse "Pkd1", and `update_selectors` then dropped it for the human dataset without a message.
- `pages/analysis.py`: `_resolve_url_genes` takes an optional `bioproject` and passes it to `_resolve_gene_names`, so URL genes match only genes in the selected dataset ("pkd1" → "PKD1" in a human dataset). `update_selectors` (first-load pre-selection) and `filter_gene_options` (URL genes kept as options) pass the selected dataset.
- `tests/test_analysis.py`: `_resolve_url_genes` stubs take the new argument; new tests for a mouse-cased link opening a human dataset, for pre-selection and for the dropdown options.
- (Agent: Claude Opus 5.5)

### Pasted gene lists use the selected dataset's spelling (human datasets) (branch `feature/allow-pasting-multiple-genes`)
- Bug: pasting into a human dataset often reported genes as "Not in this dataset". The `gene` table holds mouse and human genes, so "Pkd1" and "PKD1" are both rows; `_resolve_gene_names` matched case-insensitively across the whole table and kept whichever spelling the database returned last, and a mouse spelling was then dropped by the dataset filter.
- `pages/analysis.py`: `_resolve_gene_names` takes an optional `bioproject` and then matches only genes with data in that dataset; a candidate spelled exactly like a gene keeps that spelling (also helps `?gene=` URLs). `add_pasted_genes` matches within the dataset first, then looks the leftover names up in the whole table to split "Not in this dataset" (shown in database spelling) from "Unknown gene names".
- `tests/test_analysis.py`: `_stub_gene_table` models dataset genes and the bioproject argument; new tests for a human dataset ("pkd1" → "PKD1") and for the exact-spelling preference.
- (Agent: Claude Opus 5.5)

### Pasted gene lists separate dataset misses from unknown names (branch `feature/allow-pasting-multiple-genes`)
- `pages/analysis.py`: `add_pasted_genes` now reports names that were not added in two groups: real genes with no data in the selected dataset ("Not in this dataset: ...") and names that match no gene ("Unknown gene names: ..."). The separator hint follows only the unknown names, since run-together names such as "AppApoe" land there. With nothing added the status starts "No genes added." and the text stays in the box. Report text built by the new helper `_pasted_genes_not_added_report`.
- `tests/test_analysis.py`: expected messages updated; new tests for a mixed paste (added, not in dataset, unknown) and for a paste with only dataset misses.
- `content/about/user-guide.md`: Step 3 says the two groups are listed separately.
- (Agent: Claude Opus 5.5)

### Merge `develop` (Analysis/Downloads rename, dataset-based gene filtering) into the gene-list paste (branch `feature/allow-pasting-multiple-genes`)
- Conflicts resolved in `pages/analysis.py`, `tests/test_analysis.py` and this changelog. Develop rebuilt the plot controls (`create_plot_selection_row`), so the paste help text and the `gene-paste-status` line were moved into the new layout.
- Develop's gene search lists only genes with data in the selected dataset (`bioproject`). `update_gene_search`, `filter_gene_options` and `add_pasted_genes` now take `bioproject`; pasted genes are also passed through `_genes_in_dataset`, because a gene outside the dataset would not be among the dropdown options and Dash 4 would drop it. Such genes are reported as "Not found in this dataset". The callback also reruns when the dataset changes (develop's `dataset-selected` input).
- Tests: the paste tests use the `analysis` module and the new signatures; new test that a pasted gene outside the dataset is reported and not added.
- (Agent: Claude Opus 5.5)

### Paste a gene list into Gene selection (Claude Opus 5.5)
- `pages/analysis.py`: The gene search box now has one callback, `update_gene_search` (on `gene-select` `search_value`), which returns options, value, search text and paste status together, using the helpers `add_pasted_genes` and `filter_gene_options`. Value and options must arrive in the same response: Dash 4's dropdown drops selected values that are not among its options, so pasted genes sent by a separate callback were removed again (only genes already in the options survived). In `add_pasted_genes`, when the search text contains commas, semicolons or whitespace, it is split (`_split_gene_list`), matched case-insensitively and exactly against the gene table (`_resolve_gene_names`, factored out of `_resolve_url_genes`), and matching genes are appended to the selection in database spelling; the search box is cleared. Names with no match are reported, followed by "Separate gene names with spaces, commas or line breaks." (`_SEPARATOR_HINT`; run-together names such as "AppApoe" are deliberately not split, since all-capital human symbols give no boundary), in a new `role="status"` line (`gene-paste-status`) under the help text. A list with no match keeps its text; a single partial name followed by a space (ordinary typing) is left alone. `filter_gene_options` skips the prefix query for list text. Output `gene-select.value` uses `allow_duplicate=True` (also set by `update_selectors`) with `prevent_initial_call="initial_duplicate"`. Checked in the browser: pasting 6 genes plus one bad name selects all 6 and reports the bad name. Help text mentions pasting.
- `assets/gene_paste.js` (new): the dropdown's search box is a one-line input, and browsers delete line breaks on paste, so a one-gene-per-line list (e.g. Apoe / App copied from a spreadsheet) arrived as "ApoeApp". A capturing `paste` listener on `.dash-dropdown-search`, active only while `#gene-select` is open (`aria-expanded`), replaces line breaks with spaces and inserts the text with `execCommand("insertText")` so React sees an input event. Checked in the browser: pasting five genes one per line selects all five. Help text and user guide now say line breaks work.
- `tests/test_analysis.py`: tests for splitting, adding, not-found reporting, no-match, ordinary typing, and skipping the search query.
- `content/about/user-guide.md`: Step 3 explains pasting a list.

### pa11y checks the Downloads page (branch `feature/move-dataset-table-to-library`)
- `.pa11yci`: added `http://localhost:8050/downloads` (screenshot `pa11y-reports/downloads.png`), so CI checks all four navbar pages. It had been checked by hand only.
- (Agent: Claude Opus 5.5)

### Merge `develop` (multi-gene heatmap) into the Analysis/Downloads rename (branch `feature/move-dataset-table-to-library`)
- Conflicts resolved in `pages/analysis.py` (header comment and gene-options docstring), `assets/plot_reflow.js` (header comment), `content/about/user-guide.md` (multi-gene sentence now links to [Analysis](/analysis)) and this changelog (both sides kept).
- Develop's new code still used the old names, now renamed: `tests/test_analysis.py` (`charts.` module references → `analysis.`; three lines rewrapped to stay under 88 characters), `components/tpm_heatmap_plotly.py` and `assets/accessibility.js` comments ("Charts page" / `pages/charts.py` → Analysis page / `pages/analysis.py`), and a `pages/analysis.py` docstring ("charts URL" → "Analysis URL").
- Verified: pytest 198 passed; pa11y 0 errors on /, /analysis, /downloads and /about; MegaLinter clean apart from the existing black/isort notes on `components/footer.py` and `pages/analysis.py`.
- (Agent: Claude Opus 5.5)

---

## 2026-12-03

### File and code names follow the Analysis and Downloads page names (branch `feature/move-dataset-table-to-library`)
- Files renamed with `git mv`: `pages/charts.py` → `pages/analysis.py`, `pages/library.py` → `pages/downloads.py`, `content/library/` → `content/downloads/`, `tests/test_charts.py` → `tests/test_analysis.py`, `tests/test_library.py` → `tests/test_downloads.py`.
- Data chat link tool: `chart_link` → `analysis_link`, `build_chart_link()` → `build_analysis_link()`, `_chart_link()` → `_analysis_link()` (`components/chat_assistant.py`, its system prompt and tool list, and the tests).
- CSS classes and ids: `.library-*` → `.downloads-*` (`downloads-header-wrapper`, `downloads-content`, `downloads-markdown`, `downloads-datasets`, `downloads-datasets-table`, `downloads-page`), `library-datasets-heading` → `downloads-datasets-heading`, and the Analysis page wrapper `charts-page` → `analysis-page`.
- Comments and docstrings that named the Charts or Library page now say Analysis or Downloads (`pages/analysis.py`, `pages/downloads.py`, `components/data_chat.py`, `components/tpm_violin_plot_plotly.py`, `assets/plot_reflow.js`, `assets/style.css` section headings, `assets/hexcode.txt`, test docstrings and test names).
- `AGENTS.md`: the test-naming example is now `pages/analysis.py` → `tests/test_analysis.py`, and the project layout lists `content/downloads/`.
- Left alone: the `library_layout` sample field (sequencing library type, unrelated), generic "Plotly charts" wording, and the Downloads page H1 ("Dataset Library"). (Agent: Claude Opus 5.5)

### Home-page chat disclaimer wording (branch `feature/move-dataset-table-to-library`)
- `components/data_chat.py`: the disclaimer under the chat now ends "Check important results with further analysis." instead of "Check important results in the plots.", and says "generated by AI" without "(OpenAI)". (Agent: Claude Opus 5.5)
- `content/about/limitations.md` and `content/about/user-guide.md`: the same wording on the About page ("with further analysis"; "(OpenAI)" removed from limitations.md). (Agent: Claude Opus 5.5)

### Downloads page description no longer mentions filters or search (branch `feature/move-dataset-table-to-library`)
- `pages/library.py`: removed "Use the filters or search bar to find datasets based on organism, variant, sample type, and more." from the page header description, since filters and search are future functionality. It now reads "Browse and explore all available PKD research datasets." `tests/test_library.py` checks the description. (Agent: Claude Opus 5.5)

### Charts → Analysis (`/analysis`) and Library → Downloads (`/downloads`); Analysis now first (branch `feature/move-dataset-table-to-library`)
- `components/navbar.py`: tabs are now Home, Analysis, Downloads, About (desktop and mobile menus).
- Web addresses changed to match: `pages/charts.py` registers `/analysis` (name and title "Analysis | PKD RRC DataHub") and `pages/library.py` registers `/downloads` ("Downloads | PKD RRC DataHub"). The old `/charts` and `/library` addresses now show the 404 page; the site is new, so breaking bookmarks was accepted. Module and file names (`pages/charts.py`, `pages/library.py`, `content/library/`) and page H1s ("Gene Expression Explorer", "Dataset Library") are unchanged.
- Every in-app reference uses the new addresses and names: the data chat's `build_chart_link()` now returns `/analysis?...`, and its system prompt and `chart_link` tool description say "Analysis page (/analysis)" (the model repeats the page name to users); `content/about/user-guide.md`, `missing-values.md`, `faq.md` (Charts → Analysis) and `datasets.md` (Dataset Library → Downloads); `.pa11yci` checks `/analysis` (screenshot `analysis.png`). Chat conversations saved in a browser tab before this change keep their old `/charts` links.
- Tests: new `tests/test_navbar.py` (tab order, names and addresses in both menus, and the two browser titles); `test_app.py`, `test_library.py`, `test_about.py`, `test_charts.py` and `test_chat_assistant.py` use the new addresses. (Agent: Claude Opus 5.5)

### Dataset table moves from the About page to the Library page (branch `feature/move-dataset-table-to-library`)
- `content/library/datasets.md` (new): the dataset table and its note on the "Underlying variant" and "Not provided" values, moved unchanged from `content/about/datasets.md`.
- `content/about/datasets.md`: keeps the release summary and the "please also cite the original study" note, and now links to the [Dataset Library](/library) for the full list.
- `pages/library.py`: renders a "Datasets" section card (H2) under the page header, with a summary line built from `config` (`VERSION`, `DATASET_COUNT`, `SAMPLE_COUNT`) and the table in a focusable, labelled `.table-scroll` region (`role="region"`, "Dataset table, scrolls horizontally"), so it scrolls inside its own box on phones and at 400% zoom (WCAG 1.4.10). Added a page title ("Dataset Library | PKD RRC DataHub"), a file header comment, and docstrings. Removed unused copies of `VERSION`/`UPDATED`/`GITHUB_URL`/`logo()` left over from the home page; the local `VERSION = "0.1"` was out of date and would have shadowed `config.VERSION`.
- `assets/style.css`: the dataset-table rules (monospace accession links, centred sample counts, striped rows) move from `#datasets ~ .about-markdown` to `.library-markdown`, which also gets the base table borders and header shading. `.library-content` aligns the content with the page header.
- Tests: new `tests/test_library.py` (one H1 then the H2, one table row per dataset in `config.DATASET_COUNT`, no markdown headings, focusable labelled scroll region, and a browser check that the table renders); `tests/test_about.py` checks the About section no longer has the table and links to `/library`.
- (Agent: Claude Opus 5.5)

---

## 2026-12-02

### Plot message wraps at 400% zoom
- `pages/charts.py`: `_message_figure` names its annotation "plot-message".
- `assets/plot_reflow.js`: `fitMessage` rewraps that annotation's text to the plot's width (about 9 px per character at Arial 16 px, words kept whole) whenever the figure or its size changes, and restores the server text when wider. Plotly does not wrap text, so at 400% zoom (plot about 140 px wide) messages such as "Type a gene name in Gene selection to plot it." were cut off at both edges.

### Gene selection starts empty
- `pages/charts.py`: The Gene selection box no longer preloads the first 50 genes alphabetically or selects the first one; those are unannotated (e.g. 0610005C13Rik) and made the data look unannotated. The box starts empty (placeholder "Type a gene name, e.g. Pkd1") unless genes come from the URL (home-page search or chat link); `filter_gene_options` lists up to 50 prefix matches only once the user types, plus genes already selected; `update_selectors` keeps URL or current genes but adds no default; `_initial_genes` removed. The empty plot reads "Type a gene name in Gene selection to plot it." and the help text says "Type to search, then pick one or more genes."
- `tests/test_charts.py`: tests for empty options before typing, no default gene, and URL genes still preselected.
- `content/about/user-guide.md`: Step 3 says to type a gene name and pick from the matches, and that home-page genes are preselected.

### Age range filter reflow at 400% zoom
- `pages/charts.py` (Dataset Filter, Age range): at 320 px wide the minimum and maximum boxes shrank to zero width because the row could not wrap (`minWidth: 0`) and the 110 px Unit dropdown kept its space. The row now wraps (`flex-wrap`); minimum – maximum are one group (boxes at least 3rem wide) and the Unit label plus dropdown another, which moves below them, with the label above the dropdown if still too narrow. Desktop layout is unchanged (one row). Pre-existing on `main`, found during the #65 accessibility check (WCAG 1.4.10 Reflow).

### Issue #65: multi-gene heatmap on the Charts page
- `components/tpm_heatmap_plotly.py`: New `plot_tpm_heatmap_plotly()` builds a ComplexHeatmap-style figure: one thin annotation track per metadata column (group, sex and age for now; sample type left out) stacked above a genes x samples heatmap with a shared x axis (`make_subplots`). Values are log2(TPM + 1), row z-scored by default (`scale="zscore"`, sample SD like R's `scale()`; `scale="log"` shows log2 values). Genes with no variation are left blank (grey) rather than divided by zero, and `constant_genes()` lists them for a caption.
  - Columns: `split_col`/`split_order` keep groups in contiguous blocks with white gaps (like `column_split`); average-linkage clustering (scipy, `optimal_ordering=True`) orders samples within each block and orders genes unless the caller passes `gene_order`.
  - Annotation tracks are categorical heatmaps with stepped colourscales; categories are listed in the legend under their track name (not colour alone); "Not provided"/"Not applicable" are always grey and last. Track colours avoid blue and red entirely so no track reads as part of the z-score scale: `ANNOTATION_COLORS` is a colorblind-safe set from the Okabe-Ito and Tol palettes (orange, near-black, olive, purple, sand, green) and continues across tracks so two tracks never share colours; `ordered_palette()` gives light-to-dark greens for ordered categories such as age. The split column's legend follows `split_order`. The group track is the exception to the no-blue/red rule: the Charts page will pass the violin plot's group palette (`stable_palette` from `DEFAULT_COLORS`) so each group has the same colour in both plots.
  - `SEX_PALETTE` (female purple `#AA4499`, male sand `#DDCC77`, keyed to the lowercase database values) keeps the sex track off the z-score's blue-red scale, which the earlier default colours (light blue / rose) blended into.
  - Legends: the z-score colour bar is a short horizontal bar with a fixed pixel length (`COLORBAR_LEN_PX` = 180; a fraction of the plot width became too short to draw on narrow screens, and Plotly then failed with "axis scaling" and kept the old figure) instead of a full-height bar on the right. The figure draws the bar and the track/stats legends as two centred rows (legend centred so Plotly does not wrap it); `assets/plot_reflow.js` joins them into one centred row when they fit.
  - Title: each subtitle piece on its own `<sup>` line (`heatmap_title`: dataset; "Statistics (stars): Group differences only (Sex and Age not tested)"; "<test>, BH-adjusted across N genes"; small-sample warning) instead of one line joined with dots, which ran past the figure's right edge on mid-width screens. The title is pinned to the figure's top edge (`yref="container"`, `pad.t` 30 px) and the top margin grows with the number of lines, so it never drifts into the tracks when the figure's height changes.
  - Tracks with no information: `drop_missing_annotations` (default on) leaves out an annotation track that is "Not provided"/"Not applicable" for every sample (`informative_annotations`), e.g. sex in many datasets; the split and stats columns are always kept, and the subtitle only names shown tracks as not tested. On the Charts page the caption says which tracks are hidden and why ("Sex is not shown because it is not provided for any of these samples.") and the stats sentence names only shown tracks (`_shown_tracks`).
  - Hover shows gene, sample, TPM, the plotted value and the sample's metadata. Height grows with the number of genes. Title reuses `build_title()` from the violin module.
  - Statistics (`stats_col`, e.g. genotype): `gene_stats()` tests each gene with the violin plot's own `stat_result()` (Mann-Whitney U for 2 groups, Kruskal-Wallis for 3+, where a star means some group differs), then BH-adjusts (`scipy.stats.false_discovery_control`) across the genes plotted. Genes with no variation are not tested and not counted in the adjustment. Stars (* < 0.05, ** < 0.01, *** < 0.001, adjusted) sit in a column to the right of the rows with no column title; a "Statistics: <variable> only" legend group next to the track legends lists the cut-offs (transparent markers, so no colour implies a meaning), and the subtitle names the tested variable, the tracks that were not tested ("Statistics (stars): Group differences only (Sex and Age not tested)"), the test, adjustment and gene count, so stars aren't read as sex or age effects. When two groups are too small for Mann-Whitney U ever to reach p < 0.05 (`min_attainable_p()`, e.g. 3 vs 3 -> 0.1), the subtitle says so, so a missing star isn't read as "no difference". Each cell's hover shows its gene's test, p and adjusted p.
- `pages/charts.py`: Wired the heatmap into the Charts page.
  - Gene dropdown (`gene-select`) is now multi-select, labelled "Gene selection", with a clear-all button (`clearable=True`; cleared = caption "Select one or more genes to plot.") and help text (one gene = violin plot, 2 to 50 = heatmap). `_as_gene_list()` normalises its value. URLs accept `?gene=Pkd1`, `?gene=Pkd1,Pkd2` or repeated `gene=` (`_url_gene_candidates`, `_resolve_url_genes`; `_resolve_url_gene` kept and returns the first); `filter_gene_options` and `update_selectors` keep all selected/URL genes.
  - `update_plot` keeps the violin path for one gene and calls `_update_heatmap` for several: new `_get_heatmap_data()` query (run, gene, TPM, genotype, sex, age label matching the age filter via `_age_label`), age filter conditions shared through new `_age_conditions()` (pulled out of `_get_tpm_data`, unchanged). Group colours come from `_stable_palette()` (same as the violin), sex from `SEX_PALETTE`, age greens in age-filter order; stars follow the "Add statistics" toggle; at most `_MAX_HEATMAP_GENES` (50): over the limit nothing is plotted or tabled and the caption and table status say how many genes are selected and to remove some (no silent trimming). The dropdown's built-in "Select all" (Dash 4) selects only the 50 loaded search results, so it is hidden for the gene dropdown via `.gene-select-col` in `assets/style.css`; "Deselect all" and the clear-all x remain. The graph keeps id `violin-plot`; for the heatmap, update_plot sets its height and adds class `plot-heatmap` to `#plot-container`.
  - "Heatmap tracks" checklist (`heatmap-tracks`, Sex and Age, both ticked by default; shown only when 2+ genes are selected via `toggle_heatmap_tracks`): unticking a track leaves it off the heatmap without changing which samples are plotted (the Sex and Age dropdowns stay sample filters). Group is always drawn (`_chosen_tracks`). The caption explains only tracks hidden for lack of data, not ones the user unticked. A checkbox is removed when the selected Sex or Age filter values are all "Not provided"/"Not applicable" (`_available_tracks`, so the track would be dropped anyway); with neither left, the checklist column is hidden. `assets/accessibility.js` links its help text (`DESCRIBED_BY_MAP`); the checklist sits in a `role="group"` labelled by "Heatmap tracks".
  - `_heatmap_caption()` is the figure's text description: genes plotted, samples and groups, how rows/columns are ordered, blank (no-variation) and missing genes, and with stats which genes differ, that BH covers only the genes tested here (not genome-wide), and that only groups were tested (not sex or age). The CSV method line says the same.
  - `update_table` for several genes (`_update_heatmap_table`): wide table, one row per sample (Sample, Group, Sex, Age, then `<gene> TPM` columns), so the CSV holds the values behind every heatmap cell; heading mirrors the heatmap title and, with stats on, counts genes that differ; CSV `#` lines add the method and each gene's p / adjusted p (comma-free).
  - Download file names: one gene keeps `<dataset>_<gene>`; a heatmap is `<dataset>_heatmap_<n>_genes` however many genes, so names stay short (`_download_name`).
- When nothing can be plotted (no genes, over the gene limit, a plot filter with nothing selected, or no matching samples), `update_plot` shows the message in place of the plot (`_message_figure`: no traces, axes hidden, centred text) instead of an empty grid; the caption repeats it for screen readers.
- `assets/style.css`: `#plot-container.plot-heatmap` drops the 16:9 box so the heatmap's own height is used.
- `assets/plot_reflow.js`: Heatmap layout handling. All Plotly calls go through `apply`/`resizePlot`: one change at a time (busy flag), never from inside Plotly's own `plotly_afterplot` handler (`schedule` defers with setTimeout; calling Plotly there re-entered the draw and crashed it), and trace + layout changes in a single `Plotly.update`. Wide screens: `placeLegendRow` measures the drawn legend and joins the colour bar and legend into one centred row when bar + gap + legend fit the plot area (`rowPlan`), otherwise keeps the server's two centred rows; nothing is placed outside the plot area, because Plotly otherwise grows the margins and squeezes the heatmap. Narrow screens (below 576 px, or when the legend alone does not fit): title and subtitle wrapped to the width (`wrapTitle`; Plotly does not wrap titles), margins fitted to the longest label (`narrowMargins`), colour bar and legend use the full figure width, legend stacked vertically, long legend labels wrapped (`narrowNames`), graph box grown to fit; restored on wider screens. Width: the heatmap's width is set explicitly (`sizeUpdate`) and kept in step with the box on window resize, box resize (ResizeObserver) and page visibility; `Plotly.Plots.resize` is not used (after it, Plotly drew the colour bar and legend as if the plot were half its height, over the heatmap), and each narrow/wide switch ends with `Plotly.redraw` for the same reason. While narrow, the layout is redone whenever the width changes (e.g. zooming from 200% to 400%; it used to keep the first narrow width's title wrapping and colour-bar length, so both ran off the screen), always from the server title and original legend labels. Tested in the browser at window widths from 360 to 960 px, shrinking and growing, with statistics on and off: no title, colour bar or legend outside the figure or overlapping the heatmap. The violin path is unchanged. `violinWideLayout` restores the desktop layout for both plot types; `heatmapExportFigure` restores the colour bar and legend labels and joins/centres the legend row for the 1000 px export.
- `assets/accessibility.js`: PNG download exports the heatmap at its own height (violin stays 1000x600). The graph's aria-label follows the plot type (violin, heatmap, or "No plot shown" for a message figure) instead of always saying violin.
- `tests/test_charts.py`: Tests for URL gene parsing, gene-list handling, download names, age labels, group palette, heatmap caption and stats sentence, `update_plot` routing (violin vs heatmap, colours, stats toggle, gene cap, empty selection) and the wide table, heading and CSV header.
- Graph id renamed `violin-plot` -> `expression-plot` (it shows a violin plot or a heatmap) in `pages/charts.py`, `assets/plot_reflow.js`, `assets/accessibility.js` and `assets/style.css`. Internal JS names (`violinWideLayout`, `labelViolinPlot`) are unchanged.
- Charts page header now says one gene gives a violin plot and several give a heatmap.
- `content/about/user-guide.md`: Steps 1, 3 and 4 cover multi-gene selection (Gene selection, clear-all, 2 to 50 genes), Heatmap tracks, heatmap statistics (per-gene test, BH adjustment across the selected genes only, star cut-offs, groups only, small-sample note), reading the heatmap (z-scored log2(TPM + 1), clustering, colour tracks, hidden empty tracks) and the per-sample table.
- `tests/test_tpm_heatmap_plotly.py`: 52 tests (including a check that no track colour is blue or red, statistics against scipy and a hand-computed BH; matrix building, z-scoring, constant genes, metadata cleaning, split/cluster ordering, track encoding and colours, figure structure, hover, errors).
- (Agent: Claude Opus 5.5)

---

## 2026-12-01

### Issue #59: stats result on the Charts table and in the CSV download
- `components/tpm_violin_plot_plotly.py`: New `stat_result()` returns `(test name, p-value)`; `stat_summary()` now builds its text from it so the plot title, captions and CSV always agree.
- `pages/charts.py`: `update_table` takes the "Add statistics" choice. The table title now mirrors the plot title: a main line (`{gene} expression by group`) and a smaller subtitle (`Dataset PRJNA… · 10 samples · 3 groups · Kruskal-Wallis, p=0.0349`), the stats part only when stats are on; the subtitle has `role="status"`. A hidden `#csv-header` div carries the lines for the top of the CSV.
- 400% zoom / WCAG 1.4.10 Reflow fixes on the Charts page:
  - Table: title and subtitle moved out of `<caption>` into `#table-heading` (the table is named by `aria-labelledby`), and the table sits in a focusable, labelled `.table-scroll` region so it scrolls inside its own box instead of running off the card.
  - Plot: new `assets/plot_reflow.js`. Below 576px the tick labels wrap and carry each group's n, the legend is hidden (the axis names every group), the subtitle breaks onto separate lines, and margins/font shrink; the server layout is restored above 576px. `assets/style.css` drops the 16:9 box below 576px and gives the graph (not the figure) a 520px height, so the figure grows to fit its caption.
  - Plot caption: group names are now in quotes, since names like `Pkhd1Cre; Pkd2 F/F` contain semicolons and made the comma-separated list hard to read.
  - Mobile (hamburger) menu: capped at the screen height below the sticky navbar (`max-height: calc(100dvh - 60px)`) and scrolls inside itself, so every page link can be reached at 400% zoom.
  - PNG download (`assets/accessibility.js`) always exports the desktop layout via `window.violinWideLayout`.
- `assets/style.css`: `.table-title` / `.table-subtitle` style the two heading lines.
- `assets/accessibility.js`: The CSV download starts with full-sentence `# ` lines (title, plus the stats line when stats are on), then a blank line, then the table. Lines are comma-free so each stays in one spreadsheet cell; the `#` lets R (`comment.char = "#"`) and pandas (`comment="#"`) skip them. The file name is unchanged.
- Tests: `stat_result()` (two groups, one group, not computable), `_csv_header()` and `_table_heading()` (stats off, stats on, one group).
- (Agent: Claude Opus 5.5)

---

## 2026-11-30

### Issue #63: wild-type glossary definition
- `content/about/faq.md`: Rewrote the glossary "Wild-type" entry to define it
  on its own terms (a mouse of a given strain without the genetic
  modification under investigation) rather than as a generic control, and to
  note that wild-type animals are healthy controls while other genotypes can
  also serve as controls. Requested by Cameron McPhail on PR #62.
- `pages/charts.py`, `content/about/user-guide.md`: Renamed the
  `require-wildtype` filter label from "Only include datasets with matching
  controls" to "Only include datasets with matching wild-type samples", since
  the filter checks for wild-type samples, not controls in general.
- (Agent: Claude Opus 5.5)

---

## 2026-11-25

### Issues #25 and #42: missing-value terminology
- Clarified missing-value terminology. Added an About-page "Missing values"
  section (`#missing-values`) and glossary entries (Not provided, Not
  applicable, (n), wild-type); aligned wording in methodology, user guide and
  limitations; added `assets/anchor_scroll.js` so cross-page hash links scroll
  to their target.
- Labels are always spelled out ("Not provided", "Not applicable"), capitalized
  as stored in the data; NP/NA abbreviations removed from the Charts filters,
  the About sidebar and every About section.
- `pages/charts.py`: Dataset Filter note links to `/about#missing-values`; the
  (n) sample-count note sits on the Found Dataset(s) count line.
- `assets/style.css`: glossary rows pin the term in a left column instead of a
  grid, so inline links stay on the definition line.
- (Agent: Claude Opus 5.5)

### Issue #33: dataset accession and p-value in the TPM plot title
- `components/tpm_violin_plot_plotly.py`: New `dataset_accession` argument and `build_title()`. The title is now a main line plus a smaller subtitle line (`<sup>`), e.g. `Dataset PRJNA123456 · Mann-Whitney U, p=0.012`, so the p-value no longer sits in the heading. Title is left-aligned. With no accession and no stats the title is unchanged.
- `pages/charts.py`: Plot title is now `"{gene} expression by group"` (was just the gene) and passes the selected BioProject as `dataset_accession`.
- `tests/test_tpm_violin_plot_plotly.py`: Updated the stats-title assertions for the subtitle format; added tests for the accession subtitle.
- Built on the `feature/automatic-stats-test-selection` branch (PR #57).
- (Agent: Claude Sonnet 5.5)

---

## 2026-11-23

### Dropdowns: site focus ring
- `assets/style.css`: Dash 4 dropdowns (`button.dash-dropdown`) showed only a 1px dark outline over their gray border on keyboard focus. Added `button.dash-dropdown:focus-visible` with the site ring (2px `--uab-green`, 2px offset). Verified with a real Tab press on the Charts page: computed outline `rgb(37, 89, 89) solid 2px`, offset 2px.
- (Agent: Claude Opus 5.5)

### Charts: dropdown accessible names include their visible label
- Dash 4 renders `dcc.Dropdown` as a `<button>` whose own `aria-labelledby` points only at its value spans, so screen readers announced e.g. "Yes, button" / "0610005C13Rik, button" without the label. `applyLabels()` in `assets/accessibility.js` skipped any element that already had `aria-labelledby`, so the label was never added.
- `assets/accessibility.js`: `applyLabels()` now prepends the label id to Dash's `aria-labelledby` (e.g. "stat-test-label stat-test-value-count stat-test-value" -> "Add statistics Yes"). `LABEL_MAP` extended from 6 to all 11 Charts dropdowns (added gene, sample type, scientific name, sex, underlying variant). The MutationObserver also watches `aria-labelledby` so a React re-render can't drop the label; `applyLabels()` writes only when the label id is missing, so no loop.
- `pages/charts.py`: Gene label gets `id="gene-select-label"` (it only had `htmlFor`, which an explicit `aria-labelledby` overrides).
- Verified in the browser: all 11 dropdowns named "<label> <value>" on load and after a keyboard value change; keyboard open/select/close unchanged (checked against the committed version); no console errors. Charts is the only page with dropdowns.
- (Agent: Claude Opus 5.5)

### Charts: plot caption, announced stats result, ARIA for the plot and stats help
- `pages/charts.py`: Plot container is now an `html.Figure` (same id, so the plot/table toggle still works) with an `html.Figcaption` holding `#plot-caption` (`role="status"`). `update_plot` writes a text description, e.g. "Violin plot of log₁₀(TPM + 1) for Pkd2 across 2 groups: KO, WT. Mann-Whitney U, p=0.00794.", so the stats result reaches screen readers and updates are announced. New helper `_plot_caption`. No-match state says "No samples match the current filters for <gene>."
- `components/tpm_violin_plot_plotly.py`: `_stat_annotation` -> public `stat_summary`, shared by the plot title and the caption; now runs on raw TPM (same p-value, both tests are rank-based).
- `assets/accessibility.js`: `dcc.Graph` accepts no aria-* props, so `#violin-plot` gets `role="img"` and an `aria-label` from JS; `#stat-test` (and its focusable descendants) get `aria-describedby="stat-test-help"`.
- `assets/style.css`: `.plot-caption` style (#212529 on white).
- `tests/test_charts.py`: 3 caption tests.
- Verified: non-browser tests 69/69; black, isort clean; no new pylint/pyright findings on changed lines. Browser tests, pa11y, axe and MegaLinter still to run.
- (Agent: Claude Opus 5.5)

### Charts: higher-resolution PNG download
- `assets/accessibility.js`: "Download plot as PNG" now exports at `width: 1000, height: 600, scale: 3` (3000x1800 px) instead of 1200x700 at scale 1, which looked soft once placed in documents. Plotly writes no DPI metadata; resolution comes from pixel count.
- (Agent: Claude Opus 5.5)

### Charts: automatic statistical test selection; test name in plot title
- `pages/charts.py`: Replaced the "Statistical test" dropdown (None / Mann-Whitney / Kruskal-Wallis) with "Add statistics" (No / Yes, default No, not clearable) plus a short help line. The callback passes `show_stats=add_stats == "yes"`. Kept the `stat-test` / `stat-test-label` ids so the ARIA patches in `assets/accessibility.js` still apply.
- `components/tpm_violin_plot_plotly.py`: `stat_test` parameter replaced by `show_stats: bool`. New `select_stat_test(n_groups)` picks the test from the number of groups plotted (2 -> Mann-Whitney U, 3+ -> Kruskal-Wallis, <2 -> none). Title now reads e.g. "Pkd2  (Mann-Whitney U, p=0.0122)"; one group shows "(statistics need 2 or more groups)"; if scipy cannot compute a p-value (e.g. all values identical, where Kruskal-Wallis raised ValueError and broke the plot) the title says "p-value not computable".
- `tests/test_tpm_violin_plot_plotly.py`: New unit tests for test selection and title text (10 tests).
- `content/about/user-guide.md`, `content/about/methodology.md`: Describe the Yes/No choice and automatic test selection.
- Verified: non-browser tests 66/66 (browser tests and pa11y not run: no Chrome in the agent shell); black, isort, pylint, pyright clean on changed files; flake8 only E501 at its default 79 columns (lines up to 88, as elsewhere in the file). MegaLinter not run (no Docker).
- (Agent: Claude Opus 5.5)

### Footer: partner logos are now links
- `components/footer.py`: Lasseigne Lab, PKD RRC and UAB logos each link to their site (`https://www.lasseigne.org/`, `https://www.pkd-rrc.org`, `https://www.uab.edu/`) via new `logo_link()`. Opens in a new tab with `rel="noopener noreferrer"`; link name comes from `aria-label` and the image alt is empty, so screen readers don't announce it twice.
- `assets/style.css`: The link is now the flex item and carries the width cap (and the Lab logo's `translateY`), so the focus ring hugs the logo and the layout is unchanged.
- (Agent: Claude Sonnet 5.5)

---

## 2026-11-20

### About page: match the Home page AI chat
- After merging `develop` (AI chat replaced the Home gene search), updated About copy that described the old search box.
- `content/about/user-guide.md`: Step 1 is now "Ask a question or pick a gene" (chat usage, chart links, AI caveat, or pick a gene on Charts).
- `content/about/overview.md`: "search for a gene" → "ask questions about the data in plain language".
- `content/about/future-directions.md`: Removed the AI-assisted gene search bullet (now built).
- `content/about/faq.md`: "Searches use" → "Gene names use".
- `content/about/limitations.md`: New "AI chat answers can be wrong" limitation.
- (Agent: Claude Opus 5.5)

### About page: UAB/CHOP group name
- `content/about/acknowledgments.md`: Use the group's own name, "UAB/CHOP PKD group", instead of expanding CHOP.
- (Agent: Claude Opus 5.5)

## 2026-11-19

### Navbar: focus ring on the About menu button
- `assets/style.css`: The About caret button had no visible keyboard focus indicator (Bootstrap `.btn` removes the outline and the toggle also removed its box-shadow). Restored the site focus ring (2px `--uab-green` outline) on `.about-menu-toggle:focus-visible`, and widened the gap between "About" and the caret (2px -> 6px) so the ring doesn't touch the text. About page audit: 42/42 focus stops show a visible indicator; skip link is the first Tab stop; `<html lang="en">`; no form fields or Dash callbacks on the page; axe 0 violations.
- (Agent: Claude Opus 5.5)

### Sticky navbar; About header matches Charts/Library
- `assets/style.css`: `.site-nav` is `position: sticky; top: 0` on every page. `html { scroll-padding-top: calc(68px + 1rem) }` keeps in-page jumps and keyboard focus clear of it (WCAG 2.4.11); removed the per-heading `scroll-margin-top` it replaces. About sidebar sticks below the navbar. Skip link, when focused, is now fixed top-left above the navbar (it previously rendered just above the viewport and was never visible).
- `assets/toc-scrollspy.js`: Active line measured from the bottom of the sticky navbar (+120px), so group jumps highlight the group's first section.
- `components/page_header.py`: Optional `title_id` (H1 id) and `aside` (content beside the title at >=1200px, below it otherwise). Existing callers unchanged.
- `pages/about.py`: Header now uses `create_page_header` (same style as Charts and Library) with the stat tiles as `aside`; H1 keeps `id="about-title"` for Back to top. Stat tiles restyled as white cards on the teal header.
- `components/navbar.py`: Mobile hamburger `<summary>` gets `aria-label="Menu"` (axe `summary-name`, serious, from the develop navbar redesign).
- Verified: all earlier About behaviors re-tested (Overview jumps 6/6, scroll-spy, pinned clicks 10/10, release-pin 7/7, split button 16/16); skip link visible on top at any scroll position (1288/320px); axe 0 violations at 1288px and 320px; pa11y 4/4; 19/19 tests; black, isort, flake8, pylint, ruff, mypy, pyright clean.
- (Agent: Claude Opus 5.5)

### About page: Overview jumps show the page header
- `assets/anchor-scroll.js`: Jumps to the first group heading or its first section (`#about-group-overview`, `#overview`) scroll to the top of the page instead of aligning the heading to the viewport top, so the page header and stat tiles stay visible. Focus still moves to the target heading. Applies to the navbar menu, sidebar links, and direct links. Verified 6 scenarios (incl. other sections unchanged); 19/19 tests.
- (Agent: Claude Opus 5.5)

### Navbar: About as a split button
- `components/navbar.py`: "About" is now a normal link to /about; the caret beside it is a separate button (`dbc.DropdownMenu`, hidden label "Show About sections", `align_end=True`) that opens the section menu. Replaced deprecated `toggleClassName` with `toggle_class_name`.
- `assets/style.css`: Split-button layout; hovering either part (or the menu being open) underlines "About"; hover-to-open selector updated for the nested menu.
- Verified: click About -> /about; hover opens menu (also after click use); caret click and keyboard (Tab to caret, Enter, arrows, Escape) work; menu entries jump to sections; mobile menu unchanged; axe 0 violations (menu open/closed); 19/19 tests; linters clean; pa11y 4/4.
- (Agent: Claude Opus 5.5)

### Home: fix "geneexpression" typo; modality-neutral wording
- `pages/home.py`: Fixed the joined "geneexpression" heading, and replaced data-type-specific wording with modality-neutral wording (as on the About page, since future releases add other data types): heading "A simpler way to explore PKD datasets.", description "...makes public polycystic kidney disease (PKD) datasets easier to access and analyze.", Visualize card "Explore results with charts and tables".
- (Agent: Claude Opus 5.5)

### Merge develop (Library page, new navbar/footer) into feature/add-about-tab
- `pages/home.py`: Took develop's version (Home no longer shows version/GitHub; moved to footer).
- `components/navbar.py`: Took develop's navbar (brand, Library link, mobile hamburger) and re-added the About dropdown on desktop plus an "About" link in the mobile menu; restored the `dash_bootstrap_components` import the dropdown needs.
- `components/footer.py`: Imports `VERSION`, `UPDATED`, `GITHUB_URL` from `config.py` instead of its own copies (which still said 0.1 / 2026-08-24).
- `assets/style.css`: About toggle vertically centered to line up with the new nav links; hover-opened About menu right-aligned so it stays on screen now that About is the last nav item.
- Verified on the merged tree: 19/19 tests; black, isort, flake8, pylint, ruff, mypy, pyright, bandit clean; pa11y 0 errors on /, /library, /charts, /about; axe 0 violations on /about (menu open); mobile menu has Home, Library, Charts, About with no horizontal overflow.
- (Agent: Claude Opus 5.5)

### About page: release sidebar highlight on other in-page jumps
- `assets/toc-scrollspy.js`: A clicked sidebar item no longer stays highlighted after Back to top, a sidebar group link, the navbar About menu, or browser back/forward. Clicks on any other in-page link, and URL hash changes to a different section, hand highlighting back to the scroll position. Verified 7 scenarios in headless Chrome (incl. the earlier near-bottom pin); 19/19 tests; pa11y 3/3.
- (Agent: Claude Opus 5.5)

### Home page: "Search" feature becomes "AI Chat" (branch `feature/add-ai-chat-openai`)
- `pages/home.py`: the first About feature card now reads "AI Chat" ("Ask questions about the data in plain language") with the `lucide:bot-message-square` icon, in place of "Search" ("Find genes, datasets, and studies", `lucide:search`), since the chat replaced the gene search box. (Agent: Claude Opus 5.5)

### Home page: title and tagline make way for the chat (branch `feature/add-ai-chat-openai`)
- `pages/home.py`: removed the visible "PKD RRC DataHub" title and the tagline above the chat. The H1 stays for screen readers and the heading order, with the existing `.visually-hidden` class; the navbar already shows the name. The `.hero` wrapper section is gone. (Agent: Claude Opus 5.5)
- `assets/style.css`: removed the now-unused `.hero`, `.hero-title` and `.hero-tagline` rules. `.data-chat-log` max-height goes from a fixed 420px to `max(320px, calc(100vh - 270px))`, so the conversation fills the window under the navbar while the disclaimer, question field and status line stay on the same screen. `.hero-section .search-section` gets `position: relative; z-index: 1`: without the title section, the absolutely positioned dot pattern was drawn over the chat box and question field. (Agent: Claude Opus 5.5)
- `tests/test_app.py`: the H1 tests check its text content and `visually-hidden` class, since it no longer has visible text. (Agent: Claude Opus 5.5)

### Merge `develop` into `feature/add-ai-chat-openai`
- Resolved conflicts from develop's new home page, library page, navbar and footer. `pages/home.py` takes develop's layout (two-colour title, "About the DataHub" with feature cards, `footer()`) with `data_chat.layout` in place of the gene search box. `components/landing_search.py` stays removed (develop had only restyled it), and so do its `TestGeneSearch` tests and the `.gene-search-input` CSS. `assets/style.css` takes develop's `.hero`/`.hero-section` and title styles, keeping this branch's compact hero padding (24px 16px 20px) and halving develop's new title size (5.5rem → 2.75rem). The chat styles follow develop's footer media query. The changelog keeps both sides. (Agent: Claude Opus 5.5)

### Searching message moves into the conversation (branch `feature/add-ai-chat-openai`)
- `components/data_chat.py`: "Searching the data, this can take a few seconds…" is no longer shown in the status line under the question field, where it was easy to miss. `render_log()` now also takes the pending store and, while a question is pending, adds a "Data assistant" entry with that message at the bottom of the log; the answer replaces it in the same redraw. `answer_pending`'s `running` now only disables New chat. The log's aria-live region announces the message. (Agent: Claude Opus 5.5)
- `assets/data_chat_scroll.js`: the answer replacing the searching message leaves the message count unchanged, so the scroll now also starts when the searching message goes away. (Agent: Claude Opus 5.5)
- `assets/style.css`: `.data-chat-searching`: italic text at full contrast with a small pulsing dot in front of it (decorative; the pulse is off under prefers-reduced-motion). (Agent: Claude Opus 5.5)
- `tests/test_data_chat.py`: unit test for the searching entry and a browser test that it shows at the bottom of the log and is replaced by the answer. (Agent: Claude Opus 5.5)

## 2026-11-18

### About page: PI title and developer role
- `content/about/contact.md`: Lasseigne listed as Associate Professor — Principal Investigator; Developer added to Crumley's roles.
- (Agent: Claude Opus 5.5)

### About page: future directions additions
- `content/about/future-directions.md`: Added transfer learning (e.g. relating findings across species) and an "And more!" bullet.
- (Agent: Claude Opus 5.5)

### About page: team titles and roles
- `content/about/contact.md`: Core team now listed as name, degree, job title — role(s): Soelter (Computational Biologist — Project Manager, Team Lead, and Developer), Crumley (Computational Scientist — Team Lead and Software Architect), Casper and Okunbor (Research Assistant — Developer, data pipeline / web application). Dropped "Undergraduate".
- (Agent: Claude Opus 5.5)

### About page: header layout and sample-count alignment
- `pages/about.py`: Header card gets `about-header`; release date in the version tile kept on one line (`text-nowrap`).
- `assets/style.css`: Header split layout at >=1200px (title/subtitle left, stat tiles right); below that the tiles sit in one row under the subtitle, sized by content, with smaller tiles under 576px (wraps 2 + 1 on phones). Datasets "Samples (n)" column centered instead of right-aligned.
- Verified at 1288, 1000, 768, and 375px: no horizontal overflow; axe 0 violations at 1288px and 320px; 19/19 tests; linters clean.
- (Agent: Claude Opus 5.5)

### About page: visual polish, header stats, group headings
- `pages/about.py`: Header stat tiles (datasets, samples, version/release date) via `_stat_tiles()` as a labelled list; group H2 headings now show the shared icons (`GROUP_ICONS`, from `components.navbar.ABOUT_MENU`); "Back to top" link at the end of each group card (targets the H1, now `id="about-title"`); Known limitations rendered as a callout (`CALLOUT_SLUGS`).
- `config.py`: `DATASET_COUNT` (14) and `SAMPLE_COUNT` (249) for the header tiles; update per release alongside `VERSION` (also stated in `content/about/datasets.md`).
- `assets/style.css`: Larger group headings with icon and divider; stat tiles; back-to-top link; amber callout; Datasets table with monospace accessions, right-aligned tabular sample counts, zebra rows; Glossary as a two-column term/definition grid (stacks below 576px).
- `content/about/limitations.md`: Removed the blank line that split the list (extra gap above "Sex is rarely reported").
- `tests/test_about.py`: Anchor test also accepts H1 ids (back-to-top target).
- Verified: axe 0 violations at 1288px and 320px; no horizontal page scroll at 320px; back-to-top lands on and focuses the H1; 19/19 tests; black, isort, flake8, pylint, ruff, mypy, pyright, bandit clean.
- (Agent: Claude Opus 5.5)

### About page: scroll-spy keeps clicked section highlighted
- `assets/toc-scrollspy.js`: A clicked sidebar link stays the active one until the user scrolls themselves (wheel, touch, or scroll keys). Fixes sections near the end of the page (e.g. Feedback and issues), which cannot scroll up to the active line and were highlighting a neighbouring section. Verified: all 10 tested links stay highlighted after the pointer leaves; wheel scrolling releases the pin; keyboard Enter works.
- (Agent: Claude Opus 5.5)

### About page: sidebar scroll-spy
- `assets/toc-scrollspy.js` (new): Sets `aria-current="location"` on the sidebar link for the section currently in view (last H3 above 120px from the top; last section when scrolled to the bottom). Never moves focus, no live-region announcements, and only scrolls the sidebar (not the page) to keep the active link visible on short screens. rAF-throttled scroll/resize listeners plus a MutationObserver for Dash's async rendering; no-op on other pages.
- `assets/style.css`: The current section keeps the hover look (light teal background + dark left bar) while it is in view; the left bar is the non-color cue (WCAG 1.4.1).
- Verified in headless Chrome with Flatly loaded: correct section highlighted when scrolled to User guide / Research methodology / Funding, at the top and bottom of the page, and after clicking a sidebar link; focus unchanged by scrolling; no JS errors on /, /charts, /about; axe 0 violations.
- (Agent: Claude Opus 5.5)

### About page: sidebar restyle
- `pages/about.py`: Sidebar group links now show the same Bootstrap icons as the navbar About dropdown (looked up from `components.navbar.ABOUT_MENU` by anchor id, so both stay in sync); group/item links get `about-toc-group` / `about-toc-item` classes.
- `assets/style.css`: Replaced default list styling (bullets, underlines, large heading) with a small uppercase "On this page" label, icon + bold group links, and sub-items on a thin guide line with a teal hover bar. Keyboard focus ring unchanged. axe: 0 violations at 1288px and 320px.
- (Agent: Claude Opus 5.5)

### About page: team degree
- `content/about/contact.md`: Added Anthony B. Crumley's degree (BS).
- (Agent: Claude Opus 5.5)

### Chat questions on light grey (branch `feature/add-ai-chat-openai`)
- `assets/style.css`: `.data-chat-user` background changed from light green (`--teal-pale`, #E6F2F0) to light grey (#f0f0f0, already used elsewhere on the site). (Agent: Claude Opus 5.5)

### Remove the Ask button; "New conversation" becomes "New chat" (branch `feature/add-ai-chat-openai`)
- `components/data_chat.py`: Ask button removed. Enter now sends by setting a new `data-chat-send` store (a fresh timestamp) through `dash_clientside.set_props`, which starts `submit_question`. The Enter/Shift+Enter hint is now visible text under the field (`data-chat-hint`), since there is no button to show how to send. Button relabelled "New chat"; its status message is "Started a new chat."
- `start_new_conversation` now also clears the pending question when one is set. In one of about 20 full test runs a queued question was sent but never answered, and I couldn't reproduce it to find the cause; a question stuck as pending would make every later question wait in the queue. New chat now always gets the chat going again. It is still disabled while an answer is running, and it only writes pending when something is pending, because any write starts `answer_pending`, whose `running` would blank the status message.
- `assets/data_chat_input.js`: Enter calls `set_props` instead of clicking Ask. `assets/style.css`: Ask styles removed; hint style added.
- `tests/test_data_chat.py`: Checks there is no Ask button and the hint is shown; New chat tests updated, including clearing a stuck pending question. (Agent: Claude Opus 5.5)

### Question field grows as the user types (branch `feature/add-ai-chat-openai`)
- `components/data_chat.py`: The question field is now a one-row `dcc.Textarea` instead of a single-line `dcc.Input`. A textarea has no `n_submit`, so `submit_question` is triggered by Ask's `n_clicks` only and Enter is handled in JS. A visually hidden hint (`data-chat-input-hint`) tells screen-reader users that Enter asks and Shift+Enter adds a line.
- `assets/data_chat_input.js` (new): Grows the field with its text up to 200px, then it scrolls; shrinks it back once the server clears it after a question is sent (that change fires no input event, so it watches briefly after Ask). Enter clicks Ask; Shift+Enter adds a line; Enter during IME composition is left alone. Sets `aria-describedby` to the hint, which `dcc.Textarea` has no prop for. Listeners are on the document so they survive page navigation.
- `assets/style.css`: Textarea styling (40px one-line height matching the buttons, no resize handle), focus outline moved to the textarea, buttons aligned to the field's bottom edge, and user messages keep their line breaks (`white-space: pre-wrap`).
- `tests/test_data_chat.py`: Browser tests that Shift+Enter adds lines and grows the field, Enter asks the multi-line question (shown with its line breaks) and the field shrinks back, and the hint is linked; the New conversation test presses Enter on the button instead of clicking, because a click could land mid-scroll. (Agent: Claude Opus 5.5)

### New conversation button (branch `feature/add-ai-chat-openai`)
- `components/data_chat.py`: "New conversation" button (`data-chat-new`, `btn-outline-primary`) next to Ask, shown only when there is a conversation (`render_log` outputs its `hidden`). `start_new_conversation` clears the history (session storage, so it stays cleared after a reload) and the question queue, and announces "Started a new conversation." in the status line. The button is disabled while an answer runs (via `answer_pending`'s `running`), and the callback also ignores clicks while a question is pending, because the arriving answer is appended to the history read when it started and would bring the old conversation back. A clientside callback moves focus to the question field, since the button hides itself after clearing.
- `assets/style.css`: Button sizing, `[hidden]` override for Bootstrap's `.btn` display, and on screens ≤640px the question field takes its own line with the buttons under it.
- `tests/test_data_chat.py`: Unit tests for clearing and for ignoring a clear mid-answer; browser test that the button appears, clears the chat, returns focus to the field, and stays cleared after a reload. (Agent: Claude Opus 5.5)

### Enter (or Ask) during an answer queues the question instead of ignoring it (branch `feature/add-ai-chat-openai`)
- Enter already submitted a question, but while an answer was on its way it was silently ignored (the typed text stayed in the box). Real OpenAI answers take several seconds, so typing a follow-up and pressing Enter looked broken.
- `components/data_chat.py`: `submit_question` now queues a question asked during an answer (new `data-chat-queue` store) and clears the box; an "Up next: …" line (`data-chat-queued`, `role="status"`) shows the queue. `ask_next_queued` sends the oldest queued question once the current answer has arrived. It is driven by a `dcc.Interval` that runs only while questions are queued: Dash won't start a callback again from changes its own run set off, so "answer arrived → ask next → answer it" can't be a plain callback chain (tried triggering on the pending store, the history store, and a separate request store; none started the second answer). The Ask button is no longer disabled during an answer, since a click now queues too. `answer_pending` catches any unexpected error and replies with an error message, so a question can never stay pending and block the queue.
- `assets/style.css`: Style for the "Up next" line.
- `tests/test_data_chat.py`: Unit tests for queuing, dequeuing, the queue line/timer and the error fallback; browser test that a question entered with Enter during a slow answer is answered next, in order. (Agent: Claude Opus 5.5)

### Smaller hero title; AI disclaimer under the answers (branch `feature/add-ai-chat-openai`)
- `assets/style.css`: Hero title halved from 6rem to 3rem. Log bottom margin 16px → 6px and disclaimer margin moved below it (0 0 16px) so the disclaimer sits tight under the answers.
- `components/data_chat.py`: The disclaimer (now `id="data-chat-disclaimer"`) moved to directly under the conversation log and starts `hidden`; `render_log` also outputs its `hidden` prop, so it shows only once a question has been asked, together with the log.
- `tests/test_data_chat.py`: `render_log` tests check the disclaimer's visibility; new test checks it follows the log and starts hidden. (Agent: Claude Opus 5.5)

### Chat results above the question box; compact hero (branch `feature/add-ai-chat-openai`)
- `components/data_chat.py`: The conversation log now comes first, with the question field, status line and disclaimer under it, as in a typical chat. The log is a fixed-height scroll box, so the field doesn't move down the page as the conversation grows.
- `assets/style.css`: Hero padding reduced from 64px/48px to 24px/20px and the title's bottom margin from 0.75rem to 0.25rem, so the chat has more room on the first screen. The log's gap moved from above it to below it.
- `assets/data_chat_scroll.js`: When a message is added, the page scroll now brings the log's top and the question field and status line under it into view (the log's top wins if both don't fit).
- `tests/test_data_chat.py`: Tests for the log coming before the question field and for both staying on screen after an answer. (Agent: Claude Opus 5.5)

### Chat log scrolls to the newest exchange (branch `feature/add-ai-chat-openai`)
- `assets/data_chat_scroll.js` (new): A MutationObserver keeps the fixed-height chat log scrolled to the newest exchange: the newest question at the top of the box with its answer under it, or the start of the answer when the two don't fit together. When a message is added it also scrolls the page just enough to bring the log into view; restoring a saved conversation on load doesn't move the page. The scroll is re-applied for 1.5 s while the answer finishes drawing and stops as soon as the user scrolls, clicks or types. Smooth scrolling is skipped under `prefers-reduced-motion`; focus is never moved.
- A first version used a Dash clientside callback that measured two animation frames after the log update. It didn't scroll in real use: the answer's Markdown (loaded on demand) is drawn later than that on a normal machine, so it measured the old content. Reproduced with Chrome CPU throttling; the observer approach scrolls once the answer is actually drawn.
- `tests/test_data_chat.py`: Browser tests for a long answer (shown from its start), many short exchanges (newest question and answer in view), and a slow first answer with a Markdown table under 6× CPU throttling. (Agent: Claude Opus 5.5)

### Gunicorn concurrency settings and a chat that survives page changes (branch `feature/add-ai-chat-openai`)
- `gunicorn.conf.py` (new): 3 workers × 4 threads (`gthread`), 120 s timeout, `preload_app = False` so each worker opens its own DB connections; each overridable by env var (`WEB_CONCURRENCY`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT`). Gunicorn's default single sync worker would make every visitor wait while one chat answer runs. The bind address is left at gunicorn's default rather than opening `0.0.0.0`.
- `components/data_chat.py`: `data-chat-history` store now uses `storage_type="session"`, so the conversation survives going to the charts page and back, or a reload, within the same tab. `data-chat-pending` stays in memory: restoring it after a reload mid-answer would block new questions.
- `components/chat_assistant.py`: Moved a stray line-continuation backslash in the system prompt (from af171cc) to the end of its line; it was sent to the model as a literal `\ ` and failed flake8 (W605, E501). Prompt wording unchanged.
- `app.py`: Added `server = app.server`. The documented production command `gunicorn app:server` failed before this because `app.py` had no `server` attribute.
- `AGENTS.md`: documents the gunicorn settings. Tests: `tests/test_app.py` checks `server`; `tests/test_gunicorn_conf.py` (defaults, env overrides); `tests/test_data_chat.py` checks the store types and that a conversation survives a browser reload. (Agent: Claude Opus 5.5)

### OpenAI version of the data chat (branch `feature/add-ai-chat-openai`, from `feature/add-ai-chat`)
- `components/chat_assistant.py`: Rewritten on the OpenAI SDK (`openai==3.55.1`) with Chat Completions function calling. Default model `gpt-5.4-mini`, overridable with `OPENAI_MODEL`. The module runs the tool loop itself (max 8 tool rounds; the last request sets `tool_choice="none"` so the model must answer). Tools are JSON-schema definitions dispatched to `db/chat_tools.py` and `build_chart_link`; bad tool arguments are returned to the model as an error result instead of raised. Rejected keys show the not-configured message, rate limits/quota show "busy", network errors show "couldn't be reached", refusals and content filtering show a polite refusal.
- Env var is now `OPENAI_API_KEY` (+ optional `OPENAI_MODEL`) in `.env.example` and `AGENTS.md`. `requirements.txt`: replaced `anthropic` with `openai`; removed `docstring_parser` and `opentelemetry-api` (only `anthropic` used them). Verified with a dry-run install into a clean venv.
- `components/data_chat.py`: Disclaimer names OpenAI. `db/chat_tools.py`: docstring no longer names Claude.
- `tests/test_chat_assistant.py`: Rewritten for a fake Chat Completions client: tool dispatch and result round trip, loop cap, bad arguments, refusal, empty reply, auth/rate-limit/connection errors, model override, field whitelist and tool/function parity. (Agent: Claude Opus 5.5)

## 2026-11-17

### About page: future directions finalized
- `content/about/future-directions.md`: Replaced cross-dataset comparisons with multi-gene views within one dataset (planned first); added AI-assisted gene search (chatbot for the search bar); removed the last placeholder. The About page now has no placeholders.
- `content/about/faq.md`: Removed "Cross-dataset comparison is planned" to stay consistent with Future directions.
- (Agent: Claude Opus 5.5)

### About page: Age column header wrapping
- `content/about/datasets.md`: Non-breaking space (U+00A0) in "postnatal day" so the header wraps as "Age" / "(postnatal day)" instead of splitting the parenthetical.
- (Agent: Claude Opus 5.5)

### About page: grant number format, nf-core acknowledgment
- `content/about/funding.md`: Grant cited by core project number U54DK126087 (NIH acknowledgment convention) instead of 2U54DK126087-06.
- `content/about/acknowledgments.md`: Removed the nf-core sentence (cited elsewhere, e.g. How to cite and Methodology).
- (Agent: Claude Opus 5.5)

### About page: funding and acknowledgments
- `content/about/funding.md`: NIDDK/NIH grant 2U54DK126087-06 (UAB Childhood Cystic Kidney Disease Core Center, PKD RRC); institute confirmed by the DK activity code and NIH RePORTER listings for U54DK126087. Additional-funding placeholder removed; NIH disclaimer kept.
- `content/about/acknowledgments.md`: PKD RRC feedback/beta-testing acknowledgment adapted from the author's poster (duplicate "PKD RRC" mention merged; CHOP spelled out); UAB IT-Research Computing Cheaha statement from docs.rc.uab.edu/grants/publications (Globus statement omitted); nf-core and dataset depositors kept.
- (Agent: Claude Opus 5.5)

### About page: team, contact, data license
- `content/about/contact.md`: Rewritten: single contact email (bnp0001@uab.edu, temporary until the DataHub-specific UAB address exists); core team (Lasseigne, Soelter, Crumley, Casper, Okunbor) with roles, no individual emails, "with support from the other members of the Lasseigne Lab" linking to the lab website.
- `content/about/feedback.md`: Contact email set to bnp0001@uab.edu (same temporary address).
- `content/about/license.md`: Processed data licensed CC BY 4.0 (Zenodo default, per author).
- TODO when the DataHub email exists: replace bnp0001@uab.edu in `content/about/contact.md` and `content/about/feedback.md` (and decide whether `pages/home.py` should switch too).
- (Agent: Claude Opus 5.5)

### About page: how to cite
- `content/about/how-to-cite.md`: Preprint expected in 2027; interim citation of the website with version (https://datahub.pkdrrc.lasseigne.org/) and author list (Soelter, Crumley, Casper, Okunbor, Lasseigne; Last, F.M. format), Zenodo DOI for processed data (v0.1.0), and existing dataset/nf-core citation guidance. BibTeX placeholder removed. No placeholders remain.
- (Agent: Claude Opus 5.5)

### About page: methodology dataset selection and QC
- `content/about/methodology.md`: Dataset selection (NCBI GEO and PubMed search for mouse kidney bulk RNA-seq in PKD; all v0.1.0 runs Illumina, verified in curated metadata `platform` column) and QC (MultiQC metrics compiled per dataset; no QC-based exclusions; not yet in the app) filled per author. No placeholders remain in this section.
- (Agent: Claude Opus 5.5)

### About page: methodology filled from the pipeline repo
- `content/about/methodology.md`: Processing pipeline and Metadata curation rewritten from `lasseignelab/rrc-datahub` (README, `.caprc`, `src/01_geo_download.sh`, `src/04_run_nfcore_rnaseq.sh`, `src/05_transform_metadata.R`, `src/functions/get_bioproject_metadata.R`): ENA FASTQ download with MD5 verification; nf-core/rnaseq v3.25.0, STAR + Salmon (`--aligner star_salmon`), GRCm39 primary assembly, GENCODE M37; Zenodo DOI for processed outputs; Entrez SRA + BioSample metadata and the harmonization rules. Dataset selection and QC placeholders remain (need author input).
- (Agent: Claude Opus 5.5)

### About page: repository links, licenses, limitations
- Linked the pipeline (`lasseignelab/rrc-datahub`) and web app (`lasseignelab/rrc-datahub-web`) repos where relevant: `overview.md` ("pipeline"), `methodology.md` (processing pipeline), `license.md`, `feedback.md`. Code stays on GitHub, so removed the "Archived code (Zenodo)" line from `code-availability.md`.
- `license.md`: Corrected licenses per repo: pipeline is MIT (`rrc-datahub/LICENSE`), web app is GPL-3.0. Previously stated GPL-3.0 for all source code.
- `feedback.md`: Website problems → `rrc-datahub-web` issues; metadata errors/dataset requests → `rrc-datahub` issues.
- `limitations.md`: "Bulk tissue only" corrected to "Bulk RNA-seq only" (v0.1.0 includes cell lines and organoids); added sex-reporting limitation (only PRJNA857739 of 14 reports sex). Placeholder removed.
- (Agent: Claude Opus 5.5)

### About page: FAQ downloads and gene annotation
- `content/about/faq.md`: Gene search answer now names the GENCODE mouse annotation (release M37), matching the pipeline (`lasseignelab/rrc-datahub` README and `src/02_ref_genome_download.sh`), instead of Ensembl. Download answer points to the Zenodo archive of each release's processed data (v0.1.0: doi:10.5281/zenodo.24325117) and to per-plot CSV downloads.
- `content/about/code-availability.md`: Split the Zenodo line into processed data (v0.1.0, doi:10.5281/zenodo.24325117) and archived code (link pending).
- (Agent: Claude Opus 5.5)

### About page: user guide checked against release-0.1 Charts
- `content/about/user-guide.md`: Button name corrected to **Search Datahub** (matches `components/landing_search.py`); added Age range instructions (min/max + unit: days, weeks, months, years) reflecting the release-0.1 age filter; Q1/Q3 spelled out; removed screenshot placeholder (text-only for now).
- `content/about/release-history.md`: fixed a remaining two-part version ("v0.1." at sentence end → v0.1.0).
- (Agent: Claude Opus 5.5)

### About page: release date and future directions
- `config.py`: `UPDATED` set to `2026-11-17`, the v0.1.0 release date (release-0.1 merged to main/develop today).
- `content/about/release-history.md`: v0.1.0 dated 2026-11-17.
- `content/about/future-directions.md`: v0.2.0 human bulk RNA-seq marked as in code review; added single-cell datasets (human and mouse) being processed for ingestion; QC abbreviation introduced.
- (Agent: Claude Opus 5.5)

### About page: sticky sidebar layout
- `pages/about.py`: "On this page" moved into a left sidebar (`dbc.Col(lg=3)`) beside the content (`lg=9`); stacks into one column below 992px.
- `assets/style.css`: Sidebar is `position: sticky` on ≥992px. Removed the 80ch cap on `.about-markdown` (content column now ~110 characters wide). `.about-markdown` gets `overflow-x: auto` so wide tables scroll inside the card on narrow screens / 400% zoom instead of overflowing (WCAG 1.4.10). Table of contents is single-column.
- Verified with axe-core (WCAG 2.0/2.1/2.2 A+AA + best practice) with Flatly loaded: 0 violations on /about at 1288px and 320px, and with the About dropdown open; keyboard order skip link → nav → sidebar → content; no horizontal page scroll at 320px.
- Found, not fixed (pre-existing, Charts page): axe `button-name` (critical) on 8 dropdown filters (`#scientific-name-select`, `#sex-select`, `#underlying-variant-select`, `#sample-type-select`, `#group-select`, `#plot-sample-type-select`, `#plot-sex-select`, `#plot-age-select`).
- (Agent: Claude Opus 5.5)

### About page: dataset publications
- `content/about/datasets.md`: Filled the publication column (author, year) for all 14 BioProjects from the pipeline repo's dataset table; column renamed "Original publication" to match that table. No DOIs/links yet.
- (Agent: Claude Opus 5.5)

### About page: centered table headers
- `assets/style.css`: `.about-markdown th` now `text-align: center; vertical-align: middle` (body cells stay left-aligned).
- (Agent: Claude Opus 5.5)

### About page: Datasets table filled from curated metadata
- `content/about/datasets.md`: Filled Underlying variant, Sample type, Age (postnatal day), and Samples (n) for all 14 BioProjects from `staging/transformed-metadata/*_transformed.tsv`, counting each run once (same de-duplication as `etl/load.py`, so PRJNA805541 super-series rows map to PRJNA805542/PRJNA805547). Total 249 samples, added to the intro. Tissue and Treatment columns omitted (tissue is uniformly kidney or not provided; Treatment dropped to reduce wrapping). Added a note that wild-type controls are not listed and that "Not provided" means not reported in the source record. Source publication remains a placeholder.
- (Agent: Claude Opus 5.5)

### Version format MAJOR.MINOR.PATCH; About overview rewrite
- `config.py`: `VERSION` is now `"0.1.0"`; comment documents the MAJOR.MINOR.PATCH format. Home and About pick this up automatically.
- `content/about/*.md`: All version references now use three parts (v0.1.0, v0.2.0). Release-history intro replaced with a one-line statement of the format.
- `content/about/overview.md`: RRC and PKD abbreviations now introduced in the first sentence; added "no account or login required"; added a mission paragraph adapted from the grant; UAB abbreviation introduced.
- Abbreviations introduced at first appearance in page order: TPM in `release-history.md`, GEO in `limitations.md`.
- (Agent: Claude Opus 5.5)

### About page: modality-neutral wording
- `content/about/{overview,datasets,faq,limitations,methodology}.md`: General descriptions of the DataHub no longer say "gene expression"/"expression data", since future releases add other data modalities; text now says "datasets"/"results". Wording specific to the current v0.1 bulk RNA-seq data (TPM, violin plots, release notes) is unchanged. Methodology now opens by stating it describes v0.1 and that methods for new data types will be added per release.
- (Agent: Claude Opus 5.5)

### Fix unresolvable pins in requirements.txt (branch `feature/add-ai-chat`)
- `requirements.txt`: Bumped `typing_extensions` 4.15.0 → 4.16.0 (required by the pinned `anyio` and `pydantic`) and `idna` 3.11 → 3.20 (required by `httpx2`). The packages added for the chat made `pip install -r requirements.txt` fail with ResolutionImpossible; it went unnoticed locally because the venv already had newer versions. Verified with a dry-run install into a clean venv. (Agent: Claude Opus 5.5)

### Chat links open the charts page filtered to the answer's datasets (branch `feature/add-ai-chat`)
- `components/chat_assistant.py`: New `chart_link` tool (backed by `build_chart_link`) that builds the URL-encoded `/charts` link: `gene`, `datasets` (comma-separated, answer order), and repeatable `scientific_name`, `sex`, `underlying_variant`, `sample_type` plus `min_age_days`/`max_age_days`. The system prompt now requires every charts link to come from this tool, so the model never hand-writes URLs.
- `pages/charts.py`: New `apply_url_filters` callback reads those parameters on load and sets the matching dataset filters (case-insensitive match against dropdown options; unmatched values leave the filter at its default; a named filter unticks its "not provided" box). A new `url-datasets` store limits the Found Dataset(s) table to the answer's datasets, and the first one the answer named is selected. A notice with a "Show all datasets" button clears the limit. Helpers `_parse_url_filters`, `_match_options`, `_limit_rows`, `_choose_selected`.
- Tests: `tests/test_charts.py` (new; URL round-trip, matching, limiting, selection, filter callback) and link-encoding tests in `tests/test_chat_assistant.py`. Verified live: chat answers produce links that open with the expected filters and datasets. (Agent: Claude Opus 5.5)

### Move the chat conversation below the question box (branch `feature/add-ai-chat`)
- `components/data_chat.py`: The conversation log now comes after the input, status line and disclaimer, so the question box stays in place as the conversation grows. `assets/style.css`: `.data-chat-log` margin moved from bottom to top to match. (Agent: Claude Opus 5.5)

### Replace home-page gene search with an AI data chat (branch `feature/add-ai-chat`)
- `components/data_chat.py` (new): Chat box that replaces the gene search on the home page. A question is appended to a `dcc.Store` history immediately (so it shows at once), then a second callback asks the assistant and appends the reply. While waiting, the Ask button is disabled and a `role="status"` message announces progress; the conversation container is `role="log"` with `aria-live="polite"`. Replies render with `dcc.Markdown` (no raw HTML). Enter while an answer is pending is ignored so turns cannot interleave.
- `components/chat_assistant.py` (new): Answers questions with Claude (`claude-opus-5-5`, effort `medium`) through the Anthropic SDK's beta tool runner, capped at 8 tool round-trips and the last 20 history messages. History between turns is text-only, which is always valid under the API's thinking-block history check. Uses top-level prompt caching for the stable system prompt and tools, and server-side refusal fallbacks (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`). Missing credentials, auth, rate-limit, API and connection errors become short user-facing messages instead of exceptions. One `# pyright: ignore[reportCallIssue]` on the `tool_runner` call: the MegaLinter image bundles anthropic 0.84, which predates `fallbacks`; against the pinned SDK the call type-checks cleanly.
- `db/chat_tools.py` (new): Read-only query functions the assistant calls as tools — `list_field_values`, `find_datasets` (field filters + age-in-days overlap), `describe_dataset`, and `gene_expression_summary` (n/mean/median/min/max TPM per dataset and group, gene names resolved with `db.gene_search.resolve_gene`). Filter and group-by fields are whitelisted in `SAMPLE_FIELDS`; results are capped at 200 rows.
- Removed `components/landing_search.py` and its tests in `tests/test_app.py`; removed the now-unused `.search-input-wrapper`, `.search-icon`, `.gene-search-input` CSS. `db/gene_search.py` is kept (used by the chat's gene tool).
- `pages/home.py`: Renders `data_chat.layout` in place of the search box. `assets/style.css`: chat styles using existing color tokens; the inner `.dash-input-element` is styled because Dash 4 wraps `dcc.Input` in a container div.
- `requirements.txt`: Added `anthropic==2.9.0` and its pinned dependencies. `.env.example` and `AGENTS.md`: documented `ANTHROPIC_API_KEY`; added the new files to the project layout.
- Tests: `tests/test_chat_tools.py`, `tests/test_chat_assistant.py` (Anthropic client mocked), `tests/test_data_chat.py` (callbacks, ARIA roles, label association, and a `dash_duo` check that the chat renders on the home page). No test needs a database or API key. (Agent: Claude Opus 5.5)

## 2026-11-16

### Fix About dropdown: section jumps, hover position, icon spacing
- `assets/anchor-scroll.js`: Jumps landed ~3000px off because `dcc.Markdown` renders asynchronously after the headings exist, pushing sections down after the scroll. The script now re-aligns the target on every DOM mutation / body resize until the layout is stable for 1.5 s (max 8 s), focuses the heading once, and stops immediately on user wheel/touch/key/mouse input. Also handles direct loads of `/about#...`.
- `assets/style.css`: Hover-opened menu now overrides the inline Popper position left behind after a click-open (`inset`/`transform` with `!important`, only for `:not(.show)`), so it no longer opens offset and closes before the pointer reaches it. Icon spacing uses `margin-left: auto` + `padding-left` instead of flex `gap` for consistent rendering across browsers.
- Verified with Flatly + Bootstrap Icons loaded and Markdown JS delayed 1.2 s: click from `/charts`, click on `/about`, hover-after-click, direct hash load, and user-scroll-not-hijacked all pass; pa11y 0 errors.
- (Agent: Claude Opus 5.5)

### About dropdown menu in navbar
- `components/navbar.py`: Replaced the plain "About" link with a `dbc.DropdownMenu` listing the four About sections (Overview; Using the DataHub; Methods and reuse; People and support), each linking to `/about#<group id>` with a Bootstrap icon (`aria-hidden`). Entries live in `ABOUT_MENU`; ids must match `pages/about.py` `_group_id`.
- `assets/anchor-scroll.js` (new): Scrolls to and focuses the element named in the URL hash once Dash renders it (browser anchor-jumping fails because pages render after navigation). Re-runs on `hashchange`, `popstate`, and Dash's `_dashprivate_pushstate`.
- `assets/style.css`: Dropdown styles matching `.nav-link`; opens on hover for mouse users via `@media (hover: hover)`, while click, keyboard (Enter + arrow keys), and touch use Bootstrap's toggle. Added `scroll-margin-top` to About H2 headings.
- `tests/test_about.py`: Navbar test now also checks dropdown items; new test asserts `ABOUT_MENU` anchors equal the About page group ids.
- Verified in headless Chrome: hover opens menu; selecting an entry from `/charts` lands on and focuses the section; keyboard navigation works. pa11y WCAG2AA: 0 errors on `/`, `/charts`, `/about`, and `/charts` with the menu open.
- (Agent: Claude Opus 5.5)

### Add About page
- `pages/about.py` (new): Registers `/about` ("About"). Renders one H1, an "On this page" in-page navigation, and four H2 group cards (Overview; Using the DataHub; Methods and reuse; People and support), each holding H3 subsections. Section order and titles come from the `SECTIONS` list; each slug is both the anchor id and the name of its markdown file. The Version and release history subsection also shows the live `VERSION`/`UPDATED` from `config.py`. No database access, so the page renders in CI without PostgreSQL.
- `content/about/*.md` (new, 15 files): Page copy kept outside Python so it can be edited without touching layout code. Bodies start at `####` because the page supplies H1–H3. Unknown details are marked `\[PLACEHOLDER: ...\]` (brackets escaped so Markdown does not render them as links); `grep -rn PLACEHOLDER content/about` lists what is left to fill in.
- `config.py` (new): Moved `VERSION`, `UPDATED`, and `GITHUB_URL` out of `pages/home.py` so Home and About show the same version from one place. `pages/home.py` now imports them; no other change to Home.
- `components/navbar.py`: Added an "About" link after "Charts".
- `assets/style.css`: Added an "About page" block (table of contents, group/item headings, markdown tables, version line).
- `.pa11yci`: Added `http://localhost:8050/about`.
- `tests/test_about.py` (new): Checks single H1, a non-empty markdown file per section, no markdown heading above level 4, every table-of-contents link targets an existing id, one Markdown block per section, navbar link, and a `dash_duo` render test.
- `AGENTS.md`: Documented `config.py` contents and the `content/about/` folder in Project layout.
- (Agent: Claude Opus 5.5)

## 2026-11-11

### Document Render database update procedure
- `AGENTS.md`: Added an "Updating the Render database" section (and table-of-contents entry) after "ETL load script", describing how to export `RENDER_DATABASE_URL` from the Render dashboard (never committed, since it contains secrets), dump the local database with `etl/db_dump.sh`, and restore it to Render with `etl/db_upload.sh`. The dump command passes `PGPASSWORD` as a command prefix so it is exported to `pg_dump`. (Agent: Claude Opus 5.5)

### Clear outstanding black/isort MegaLinter findings
- Applied black to `components/section_header.py`, `db/gene_search.py`, `pages/charts.py`, and `tests/test_app.py`, and isort (MegaLinter's `--profile black` args) to `tests/test_app.py`. In `pages/charts.py`, wrapped the "Edit Plot Parameters" tooltip string in parentheses so the implicit concatenation reads cleanly. Formatting only; no behavior change. MegaLinter now reports zero errors for every Python linter, including the non-blocking black and isort. (Agent: Claude Opus 5.5)

### Fix: age range filter not filtering, and wrong values after unit change
- `pages/charts.py`: Commit `7c4e47f` changed `age-min-input`/`age-max-input` from `type="number"` to `type="text"`, so Dash delivers strings and `_update_age_days_store` raised `TypeError` (`str * float`). The `age-range-days` store never updated, so the dataset filter ignored typed ages, and a unit change converted the stale store instead of the typed values. Added `_parse_age_input()` to parse text (blank/non-numeric falls back to defaults, negatives clamp to 0). `_update_age_days_store` now also reads the store as State and returns `no_update` when the inputs equal the store re-expressed in the current unit, so a unit change no longer round-trips through 1-decimal rounding and drifts the stored day range. (Agent: Claude Opus 5.5)

## 2026-09-10

### Require agents to identify themselves in changelog entries
- `AGENTS.md`: Extended the changelog instruction so each entry notes the agent name/model that made the change, since multiple agents work in this project. (Agent: Claude Sonnet 4.6)

### Rename agent files from CLAUDE* to AGENTS*
- Renamed `CLAUDE.md` → `AGENTS.md` and `CLAUDE_CHANGELOG.md` → `AGENTS_CHANGELOG.md` (via `git mv` to preserve history).
- Created a `CLAUDE.md` symlink pointing to `AGENTS.md` so tools that look for `CLAUDE.md` still resolve.
- `AGENTS.md`: Updated the document title and the two changelog-pointer instruction lines to reference `AGENTS_CHANGELOG.md`. Generalized the "Instructions for Claude Code" section heading (and its table-of-contents link/anchor) to "Instructions for AI agents".
- `AGENTS_CHANGELOG.md`: Generalized the "Claude Changelog" title and "made by Claude Code" description to refer to AI agents.
- `README.md` and `.github/pull_request_template.md`: Updated their `CLAUDE.md` links to `AGENTS.md`. In the PR template, replaced the hardcoded GitHub URL that pointed at a since-deleted branch with an absolute link to the `develop` branch: `[Getting Started](https://github.com/lasseignelab/rrc-datahub-web/blob/develop/AGENTS.md#getting-started)`. A relative link does not resolve when the template text is rendered in a PR description, so an absolute URL to a permanent branch is used.
- Historical changelog entries below that mention `CLAUDE.md`/`CLAUDE_CHANGELOG.md` or Claude Code were left unchanged as an accurate record of the time.

## 2026-09-09

### Clear staging directory before ETL download
- `etl/download.py`: Added `_clear_staging(staging)` which deletes all files and subdirectories inside the staging directory (removing contents, not the directory itself). Called at the start of `run_download` right after the staging directory is resolved/logged, so stale data from a previous download no longer lingers alongside fresh files. Added `import shutil` for `shutil.rmtree`.

## 2026-09-03

### Switch MegaLinter GitHub Action to Python flavor image
- `.github/workflows/mega-linter.yml`: Changed `uses: oxsecurity/megalinter@v9` to `uses: oxsecurity/megalinter/flavors/python@v9`. The all-linters image was exhausting GitHub Actions runner disk space; the Python flavor ships only the Python linter family (pylint, ruff, black, flake8, isort, bandit, mypy, pyright) and is significantly smaller.

## 2026-08-27

### Fix: "Not applicable" not excluded from dropdowns or covered by unknown filters
- `pages/charts.py`: Added `"Not applicable"` to the exclusion list in `_get_all_sexes()` and `_get_all_underlying_variants()` so it no longer appears in the dropdown options (same treatment as "Not provided"). Updated both `_get_datasets_by_filters` and `_get_dataset_table` to include `Sample.sex.in_(["Not provided", "Not applicable"])` and `Sample.underlying_variant.in_(["Not provided", "Not applicable"])` in the respective unknown-filter conditions. The age filter already covered both via `age_range IS NULL`. Updated all three checkbox labels to read "…not provided or not applicable".

### Fix: "Not applicable" age shown as "Not provided" in dataset table and plot filters
- `pages/charts.py`: In the dataset table query, added `Sample.age_raw` so null age_range rows can be labeled correctly. Null-range samples are now grouped separately by their `age_raw` value — "Not applicable" appears as "Not applicable" and anything else (null, empty, "Not provided") appears as "Not provided". Both appear in the Age column alongside numeric ranges. In `_get_age_ranges_for_dataset`, also added `age_raw` to the query so the plot parameter Age checklist produces a separate option for each distinct null-range label (e.g., "Not applicable" and "Not provided" as separate entries) with values encoded as `"raw:<label>"`. In `_get_tpm_data`, updated the age filter to handle `"raw:..."` values: "Not provided" matches rows where `age_range IS NULL` and `age_raw` is null, empty, or "Not provided"; other labels (e.g., "Not applicable") match rows where `age_range IS NULL` and `age_raw` equals that label exactly.

## 2026-08-21

### Fix group colors to be stable when plot filters change
- `components/tpm_violin_plot_plotly.py`: Renamed `_DEFAULT_COLORS` to `DEFAULT_COLORS` so it can be imported by callers.
- `pages/charts.py`: Imports `DEFAULT_COLORS`. Added `State("group-select", "options")` to `update_plot` to access the full group list without an extra DB call. Builds a stable `{group: color}` dict keyed on the full options list and passes it as `palette` to `plot_tpm_violin_plotly`. Colors are now assigned by group identity so removing a group from the filter does not shift the colors of the remaining groups.

### Fix y-axis range to unfiltered dataset extent for consistent plot comparison
- `pages/charts.py`: Added `_get_tpm_range(bioproject, gene_name)` which queries the global min/max of log10(TPM+1) for all samples in a dataset for a given gene, with no plot-parameter filters applied. In `update_plot`, after building the figure, calls `_get_tpm_range` and pins the y-axis with 5% padding via `fig.update_layout(yaxis=dict(range=[...]))`. The scale now stays fixed while Group, Sample type, Sex, and Age filters change.

### Fix: accessible name missing on single-option checklist containers
- `assets/accessibility.js`: Added `include-unknown-sex`, `include-unknown-variant`, and `require-wildtype` to `OPTION_CONTAINERS` so they receive the `role="listbox"` → `role="group"` fix. Added `SINGLE_OPTION_CONTAINERS` list and `fixSingleOptionContainerLabels()` function, which reads each container's first option label text and sets it as `aria-label` on the container — giving screen readers an accessible name without adding extra DOM elements to the layout.

### Rename Genotype to Group in plot and data table
- `components/tpm_violin_plot_plotly.py`: Added `group_label` parameter to `plot_tpm_violin_plotly`. When provided, it replaces `group_col` as the x-axis title and legend title, while leaving tick labels (the actual group values) unchanged.
- `pages/charts.py`: Passed `group_label="Group"` to `plot_tpm_violin_plotly`. Changed the data table column header from "Genotype" to "Group (n)". Added `n` (sample count per group) to the `groupby` aggregation and displays it beside each group name as `"{genotype} (n)"`. Updated caption wording from "genotype(s)" to "group(s)".

### Add Age filter to Plot Parameters
- `pages/charts.py`: Moved `_plural(n, unit)` and `_fmt(lo, hi)` helpers from local scope inside `_get_dataset_table` to module level so they are available to the new `_get_age_ranges_for_dataset(bioproject)` function. Added `_get_age_ranges_for_dataset` which queries distinct age range bounds, returns human-readable labels (matching the Datasets table "Age" column format) with encoded values (`"{lo}:{hi}"` or `"none"` for null). Added `age_ranges` parameter to `_get_tpm_data()` using `or_()` of exact `and_(func.lower==lo, func.upper==hi)` conditions. Added `_initial_age_ranges_for_plot` to the pre-load block. Added `dcc.Checklist(id="plot-age-select")` to the Plot Parameters layout below Sex, defaulting to all age ranges selected. Extended `update_selectors` with two new Outputs for `plot-age-select`. Added `plot-age-select` as an Input to both `update_plot` and `update_table`, with an early-exit guard when nothing is selected.
- `assets/accessibility.js`: Added `plot-age-select` to `LABEL_MAP` and `OPTION_CONTAINERS` to apply the same ARIA fixes as other checklists.

### Add Sex filter to Plot Parameters
- `pages/charts.py`: Added `_get_sexes_for_dataset(bioproject)` query function. Added `sexes` parameter to `_get_tpm_data()`. Added `_initial_sexes_for_plot` to pre-load block. Added `dcc.Checklist(id="plot-sex-select")` below Sample type in the Plot Parameters layout, defaulting to all sex values selected. Extended `update_selectors` with two new Outputs for `plot-sex-select`. Added `plot-sex-select` as an Input to both `update_plot` and `update_table`.
- `assets/accessibility.js`: Added `plot-sex-select` to `LABEL_MAP` and `OPTION_CONTAINERS`.

### Add Sample type filter to Plot Parameters
- `pages/charts.py`: Added `_get_sample_types_for_dataset(bioproject)` query function. Added `sample_types` parameter to `_get_tpm_data()` so the DB query filters by sample type before returning rows. Added `_initial_sample_types_for_plot` to the pre-load block. Added `dcc.Checklist(id="plot-sample-type-select")` to the Plot Parameters layout between Groups and Statistical test, defaulting to all types selected. Extended `update_selectors` with two new Outputs to repopulate and reset the checklist when the dataset changes. Added `plot-sample-type-select` as an Input to both `update_plot` and `update_table`, with an early-exit guard when nothing is selected.
- `assets/accessibility.js`: Added `plot-sample-type-select` to `LABEL_MAP` and `OPTION_CONTAINERS` to apply the same ARIA fixes as the Groups checklist.

### Convert four filter checklists to multi-select dropdowns
- `pages/charts.py`: Replaced `dcc.Checklist` with `dcc.Dropdown(multi=True)` for the Scientific name, Underlying variant, Sample type, and Sex filters. The "Include datasets…" and "Only include datasets…" checklists below each dropdown remain unchanged. Added `or []` guards throughout the `filter_datasets` callback because `dcc.Dropdown` returns `None` (not `[]`) when cleared. Applied `black` auto-formatting.
- `assets/accessibility.js`: Removed the four now-unused dropdown IDs from `LABEL_MAP` and `OPTION_CONTAINERS` (they were for the old checklists). Added `fixDropdownClearButtons()` to inject a visually-hidden text span into each `<a class="dash-dropdown-clear">` element — Dash's multi-select clear button is an anchor with an SVG-only icon that HTML_CodeSniffer flags as having no link content despite the `aria-label`.

### Remove wild-type from variant checklist; add matching controls filter
- `pages/charts.py`: Added `_WILDTYPE_VALUE = "wild-type"` constant. Excluded wild-type from `_get_all_underlying_variants()` so it no longer appears as a checklist option. Added `dcc.Checklist(id="require-wildtype")` labeled "Only include datasets with matching controls", defaulting to unchecked. When checked, both `_get_dataset_table` and `_get_datasets_by_filters` post-filter to bioprojects that contain at least one wild-type sample. Wired into `filter_datasets`.

### Fix: datasets with Not provided variant hidden when all variants unchecked
- `pages/charts.py`: The `filter_datasets` early-exit guard tested `not selected_variants` unconditionally, so unchecking all variants returned an empty list even when "Include datasets with underlying variant not provided" was checked. Fixed by only exiting early when `selected_variants` is empty AND `include_unknown_variant` is also unchecked.

### Add "Include datasets with underlying variant not provided" checkbox
- `pages/charts.py`: Removed `"Not provided"` from `_get_all_underlying_variants()` results. Added `dcc.Checklist(id="include-unknown-variant")` below the underlying variant checklist, defaulting to checked. Added `include_unknown_variant` parameter to `_get_dataset_table` and `_get_datasets_by_filters` with matching `or_` logic for null/Not provided values. Wired the new input into `filter_datasets`.

### Add "Include datasets with sex not provided" checkbox to sex filter
- `pages/charts.py`: Removed `"Not provided"` from `_get_all_sexes()` results so it no longer appears as a checklist option. Added `dcc.Checklist(id="include-unknown-sex")` below the sex checklist, defaulting to checked. Added `include_unknown_sex` parameter to `_get_dataset_table` and `_get_datasets_by_filters`; when checked, the sex filter condition expands to `sex IN (...) OR sex IS NULL OR sex = 'Not provided'`. Wired the new input into `filter_datasets`.

### Force dataset table scrollbar always visible on macOS
- `pages/charts.py`: Added `id="dataset-table-wrapper"` to the scrollable div around the dataset table.
- `assets/style.css`: Added `::-webkit-scrollbar` rules targeting `#dataset-table-wrapper` to force the scrollbar to always render. macOS hides `overflow:scroll` bars until interaction regardless of CSS; explicit webkit scrollbar styling bypasses that system setting.

### Add Groups column to dataset selection table
- `pages/charts.py`: Added `Sample.genotype` to the `_get_dataset_table` query. Aggregates distinct genotypes per bioproject via `Counter` alongside the existing columns. Renders as a `"Groups (n)"` column between Sex and Age in the table header and rows.

### Remove NP/NA sentinel handling now that source data uses "Not provided"
- `pages/charts.py`: Deleted `_display_value()` helper and the `NP` guard in `_readable_sample_type()`. All call sites in `_get_dataset_table()` and the filter checklists now use the raw DB value directly, which is already stored as `"Not provided"`.
- `etl/load.py`: Removed `"NP"` and `"NA"` from `_NUMERIC_NULLS`; only `""` and `"Not provided"` are now treated as missing for numeric/range fields.

### Handle "Not provided" sentinel in age_range numeric parser
- `etl/load.py`: Added `"Not provided"` to `_NUMERIC_NULLS` so `_opt_numrange` treats it as a missing value. Source TSVs now use this string instead of `"NP"` for datasets with no age data.

### Add --branch option to ETL download script
- `etl/download.py`: Added a `ref` parameter (default `"develop"`) to `_download_github_file`, `_download_github_directory`, `download_geo_datasets`, `download_transformed_metadata`, and `run_download`. All GitHub Contents API requests now pass `?ref=<branch>`. The `__main__` block exposes this as `--branch` via `argparse`.

### Reset database before ETL reload with sequence restart
- `etl/load.py`: Added `reset_database()` which issues `TRUNCATE dataset, gene, sample, sample_gene RESTART IDENTITY CASCADE` to delete all rows and reset autoincrement sequences to 1 before each full reload. Called at the top of `__main__` before the four load functions.

## 2026-08-12

### Add page description below Charts heading
- `pages/charts.py`: Added `html.P` immediately after `html.H1("TPM Expression")` describing how to use the page. Gives screen reader users orientation before they reach any interactive controls.

### Name download files `<dataset>_<gene>_tpm_expression.*`
- `pages/charts.py`: Added `html.Div(id="download-meta")` (hidden) to the layout. Added `Output("download-meta", "children")` to `update_plot`; writes `"{bioproject}_{gene}"` on every selection change.
- `assets/accessibility.js`: Both PNG and CSV download handlers now read `download-meta.textContent` as the filename prefix, producing e.g. `PRJNA285844_Pkd1_tpm_expression.png` / `.csv`. Falls back to `tpm_expression_plot` / `tpm_expression_data` when the div is empty.

### Improve screen reader announcement of decimal table values
- `pages/charts.py`: Added `_aria_decimal(value)` helper that formats a 4-decimal float for screen readers by reading post-decimal digits individually (e.g. `"1 point 5 6 8 3"`). Each of the five numeric cells in the summary table (`Max`, `Q3`, `Median`, `Q1`, `Min`) now contains two `html.Span` elements: the visible value with `aria-hidden="true"` and a `visually-hidden` span with the spoken form, replacing the earlier `aria-label` on the `<td>` which caused double-reading.
- `assets/style.css`: Added `user-select: none` to `.visually-hidden` so the hidden spoken text is excluded from clipboard copies when a user selects and pastes table content.

## 2026-08-07

### Display NP sentinel as "Not provided" in filters and dataset table
- `pages/charts.py`: Added `_display_value(raw)` helper that maps the raw DB value `"NP"` to `"Not provided"` and passes all other values through unchanged. Applied to scientific name, underlying variant, and sex checklist labels and the corresponding dataset table columns. Updated `_readable_sample_type` with an early `"NP"` guard. Also changed the age column fallback and the "include unknown age" checkbox label from "Unknown"/"unknown age" to "Not provided"/"age not provided". The raw `"NP"` value is preserved as the checklist `value` prop so filter callbacks continue to query the database correctly.

### Replace age RangeSlider with unit-aware min/max inputs
- `pages/charts.py`: Removed `dcc.RangeSlider(id="age-range-slider")`. Added `html.Fieldset` containing two `dcc.Input` fields (min/max, id `age-min-input`/`age-max-input`) and a `dcc.Dropdown` unit selector (id `age-unit`, options: days/weeks/months/years). A `dcc.Store(id="age-range-days")` holds the current range in days. Two new callbacks handle the round-trip: `_convert_age_inputs_on_unit_change` re-expresses the stored days in the new unit when the dropdown changes; `_update_age_days_store` converts displayed values back to days when inputs change. `filter_datasets` updated to read from `age-range-days` store instead of the slider. Added `_DAYS_PER_UNIT` constant, `_to_days()`, and `_from_days()` module-level helpers.
- `assets/accessibility.js`: Added `"age-unit": "age-unit-label"` to LABEL_MAP. Removed `labelRangeSliderInputs()` function (slider no longer present).

## 2026-08-07

### Format age column values as human-readable time units
- `pages/charts.py`: Added module-level `_days_to_readable(n)` converting integer day counts to `(value, unit_singular)` in the most appropriate unit: <14 days→days, <84 days→weeks, <730 days→months, else years. Updated `_fmt` inside `_get_dataset_table` to use it: same-unit ranges collapse to `"2–3 weeks"`, cross-unit ranges label each side `"9 weeks–6 months"`. `humanize.naturaldelta` was evaluated but not used — it misclassifies 21 days as "a month". Column header changed from `"Age (days) (n)"` to `"Age (n)"` since the unit now appears inline with each value.

### Add per-value sample counts to dataset table columns
- `pages/charts.py`: Changed `_get_dataset_table()` to count samples per distinct value using `Counter` instead of `set`. Each grouped column (Scientific Name, Underlying Variant, Sample Type, Sex, Age) now returns strings like `"Pkd1 (6)"` rather than just `"Pkd1"`. `_readable_sample_type()` is applied inside `_get_dataset_table()` for sample types so `_build_table_rows()` just joins pre-formatted strings. Column headers updated to include `(n)` suffix (e.g. `"Scientific Name (n)"`).

### Enable SQL query logging in development
- `db/connection.py`: Added `_is_debug()` helper that reads the `DEBUG` env var (truthy values: `"1"`, `"true"`, `"yes"`). Passes `echo=_is_debug()` to `create_engine()` so SQLAlchemy logs all queries in development and stays silent in production.
- `.env.example`: Added `DEBUG=true` with a comment explaining it should be omitted or set to false in production.

---

## 2026-08-05

### Add dataset count below the Dataset label
- `pages/charts.py`: Added `html.Span(id="dataset-count")` inline with the Dataset label. Added `Output("dataset-count", "children")` to `filter_datasets`; returns `"N dataset(s)"` (pluralised) on each filter change, or `"0 datasets"` on the early-exit path.

### Replace per-sample TPM table with per-genotype log10(TPM+1) summary
- `pages/charts.py`: Rewrote `update_table` to group by genotype and show Max, Q3, Median, Q1, Min of log10(TPM+1) — matching the five-number summary displayed by the violin plot. Removed the raw TPM column. Computes `log_tpm` via `df["TPM"].apply(lambda x: math.log10(x + 1))` then uses pandas named aggregation with `quantile(0.75)` and `quantile(0.25)` for Q3/Q1. Caption still reports total sample count and number of genotypes.

### Tighten Age column header and collapse equal-bound ranges
- `pages/charts.py`: Renamed table header from `"Age Range (days)"` to `"Age (days)"`. In `_fmt`, when both bounds are present and equal, returns just the single value as a string instead of `"lo–lo"`.

### Show distinct age ranges in dataset table column
- `pages/charts.py`: Changed `_get_dataset_table()` to accumulate distinct `(lower, upper)` integer pairs per bioproject into `age_ranges` (a set of tuples) instead of tracking a single min/max span. Added nested helpers `_fmt(lo, hi)` and `_sort_key(pair)` to format each pair as `"lo–hi"`, `"lo+"`, or `"–hi"`, and to sort by lower bound then upper bound. The returned dict key is now `"age_ranges"` (list of formatted strings, `["Unknown"]` when empty). Updated `_build_table_rows` to join the list with `", "`.

### Add Age Range (days) column to dataset table
- `pages/charts.py`: Extended `_get_dataset_table()` to also select `func.lower(Sample.age_range)` and `func.upper(Sample.age_range)` for each sample. The aggregation loop now tracks `age_min` and `age_max` per bioproject (min of all lower bounds, max of all upper bounds). The returned dict includes `"age_range"` formatted as `"X–Y"` (en-dash), or `"Unknown"` when all samples have a null age. Added `html.Th("Age Range (days)")` to the table header and `html.Td(row["age_range"])` to `_build_table_rows`.

### Apply human-readable sample type labels in dataset table
- `pages/charts.py`: In `_build_table_rows`, the Sample Type column now passes each raw value through `_readable_sample_type()` before joining, matching the labels shown in the filter checklist.

### Style dataset table selector buttons as radio buttons
- `pages/charts.py`: Changed the Select button label from `"Select"` to `""` (empty); visual content is now provided entirely by CSS.
- `assets/style.css`: Added radio-button CSS for `#dataset-table td:first-child button` — circular border, `::before` filled dot when `aria-pressed="true"`, and a visible `:focus-visible` ring. The button is 18 × 18 px with a 50% border-radius so it appears as a circle.

### Replace dataset dropdown with scrollable selection table
- `pages/charts.py`: Added `_get_dataset_table()` which applies the same filter logic as `_get_datasets_by_filters()` then aggregates distinct `scientific_name`, `underlying_variant`, `sample_type`, and `sex` values per bioproject. Added `_build_table_rows()` to render `html.Tr` elements with a Select button, BioProject ID, and the four aggregated columns. Replaced `dcc.Dropdown(id="dataset-select")` with a fixed-height (280 px) scrollable `html.Div` containing `html.Table(id="dataset-table")` with a sticky header and `html.Tbody(id="dataset-table-body")` populated by callbacks. Added `dcc.Store(id="dataset-selected")` to hold the selected bioproject. Replaced the old `filter_datasets` callback (which output dropdown options/value) with one that outputs `dataset-table-body.children` and `dataset-selected.data`. Added a new `select_dataset` pattern-matching callback (using `ALL`) that fires when any row Select button is clicked and updates `dataset-selected.data` with `allow_duplicate=True`. Updated `update_selectors`, `update_plot`, and `update_table` callbacks to use `Input("dataset-selected", "data")` instead of `Input("dataset-select", "value")`. Added `ALL`, `ctx` and `PreventUpdate` imports.
- `assets/style.css`: Added `#dataset-table` styles (border-collapse, sticky `th`, even-row stripe, `.dataset-row-selected` highlight in `#cce5ff`, hover state).
- `assets/accessibility.js`: Added event delegation listener on `[data-bp]` buttons to immediately apply `aria-pressed="true"` and `dataset-row-selected` class to the clicked row, giving instant visual feedback before the Dash callback round-trip completes.

### Add sex filter between sample type and age range
- `pages/charts.py`: Added `_get_all_sexes()` to query all distinct non-null `sex` values. Pre-loads `_all_sexes`. Added `sex-select` `dcc.Checklist` to the layout between Sample type and Age range. Extended `_get_datasets_by_filters()` with a `sexes` parameter filtered via `Sample.sex.in_(sexes)`. Updated `filter_datasets` callback with the new `Input("sex-select", "value")`.
- `assets/accessibility.js`: Added `"sex-select": "sex-select-label"` to `LABEL_MAP` and `"sex-select"` to `OPTION_CONTAINERS`.

### Add checkbox to control whether unknown-age samples are included in dataset filter
- `pages/charts.py`: Added `dcc.Checklist(id="include-unknown-age")` with a single option "Include samples with unknown age", checked by default, placed below the age range slider. Extended `_get_datasets_by_filters()` with `include_unknown_age: bool`; when True the age condition is `age_range IS NULL OR overlaps`; when False it is `age_range IS NOT NULL AND overlaps`. Updated `filter_datasets` callback with the new input, passing `bool(include_unknown_age)` (converts empty list to False).
- `assets/accessibility.js`: Added `"include-unknown-age"` to `OPTION_CONTAINERS` to apply the same role=group fix as other checklists.

### Add age range (days) filter to dataset filters section
- `pages/charts.py`: Added `from sqlalchemy import and_, func, or_`. Added `_get_age_range_bounds()` which uses PostgreSQL `lower()`/`upper()` on the NUMRANGE column to find the global min/max age in days (falls back to 0–365 if no data). Pre-loads `_age_min` and `_age_max` at startup. Extended `_get_datasets_by_filters()` with an `age_range` parameter; the filter includes samples where `age_range` is null (unknown age always passes) OR the sample's age_range overlaps the selected range. Added `dcc.RangeSlider(id="age-range-slider")` to the layout after Sample type with tooltips always visible. Updated `filter_datasets` callback with the new `Input("age-range-slider", "value")`.
- `assets/accessibility.js`: Added `labelRangeSliderInputs()` which uses `MutationObserver` (via `applyAll`) to set `aria-label` on the slider's two bare `<input type="number">` elements, fixing the WCAG 4.1.2 violation that pa11y detected.

### Add underlying variant filter to dataset filters section
- `pages/charts.py`: Added `_get_all_underlying_variants()` to query all distinct non-null `underlying_variant` values from the sample table. Added `underlying-variant-select` `dcc.Checklist` to the layout between scientific name and sample type. Extended `_get_datasets_by_filters()` to accept a third `underlying_variants` parameter and filter the dataset query against it. Updated `filter_datasets` callback with the new `Input("underlying-variant-select", "value")`.
- `assets/accessibility.js`: Added `"underlying-variant-select": "underlying-variant-label"` to `LABEL_MAP` and `"underlying-variant-select"` to `OPTION_CONTAINERS`.

### Remove cascade from scientific name to sample type
- `pages/charts.py`: Removed `filter_sample_types_by_scientific_name` callback and the `_get_sample_types_by_scientific_names` query function. Sample type options are now fixed (all types always visible). Scientific name and sample type still both feed into `filter_datasets` to narrow the dataset dropdown.

---

## 2026-08-04

### Organize Charts page into "Dataset filters" and "Plot parameters" sections
- `pages/charts.py`: Wrapped the scientific name, sample type, and dataset controls in an `html.Section` with heading "Dataset filters" (`id="dataset-filters-heading"`, `aria-labelledby="dataset-filters-heading"`). Wrapped the gene, groups, statistical test, buttons, and output area in a second `html.Section` with heading "Plot parameters" (`id="plot-parameters-heading"`, `aria-labelledby="plot-parameters-heading"`). Sections use `aria-labelledby` pointing to their H2 headings so screen readers can identify each landmark.

### Add scientific name filter above sample type; both filters narrow the dataset dropdown
- `pages/charts.py`: Added `_get_all_scientific_names()` to query all distinct non-null `scientific_name` values from the sample table. Added `_get_sample_types_by_scientific_names(scientific_names)` to return only the sample types present in samples of the selected organisms. Replaced `_get_datasets_by_sample_types()` with `_get_datasets_by_filters(scientific_names, sample_types)` which requires samples to match both filters simultaneously. Layout: added `scientific-name-select` `dcc.Checklist` above the existing `sample-type-select`, with all names selected by default. Added callback 1 (`filter_sample_types_by_scientific_name`) wired `scientific-name-select.value → sample-type-select.options + value`; updated callback 2 (`filter_datasets`) to take both `scientific-name-select.value` and `sample-type-select.value` as inputs so datasets reflect both active filters.
- `assets/accessibility.js`: Added `"scientific-name-select": "scientific-name-label"` to `LABEL_MAP` and `"scientific-name-select"` to `OPTION_CONTAINERS`.

### Add sample type filter that narrows the dataset dropdown
- `pages/charts.py`: Added `_get_all_sample_types()` to query all distinct non-null `sample_type` values across the entire database. Added `_get_datasets_by_sample_types(sample_types)` to return only bioproject accessions that contain at least one sample matching the selected types. Added `_SAMPLE_TYPE_LABELS` dict and `_readable_sample_type()` to convert raw database values to human-readable labels (underscores/hyphens → spaces, title-cased; with an override dict for values like "iPSC" that must not be title-cased). Layout: added `sample-type-select` `dcc.Checklist` above the dataset dropdown, showing all available sample types from the database with all selected by default. Added callback 1 (`filter_datasets_by_sample_type`) that takes the checklist value as input and updates `dataset-select.options` and `dataset-select.value`, preserving the current dataset if it is still in the filtered list.
- `assets/accessibility.js`: Added `"sample-type-select": "sample-type-label"` to `LABEL_MAP` and `"sample-type-select"` to `OPTION_CONTAINERS` so the checklist gets the same ARIA role fix as the groups checklist.

## 2026-07-31

### Fix pa11y CI failure: move no-data message out of table caption
- `pages/charts.py`: axe-core's "layout-table-caption" rule fired in CI because when no DB is available, `update_table` returned `[html.Caption("No data...")]` — a table containing only a caption and no `<th>` elements, which axe classifies as a layout table (layout tables must not have captions). Fix: added `html.P(id="table-status")` as a sibling above the table in `table-container`. The callback now outputs both `table-status.children` (the message string) and `tpm-data-table.children` (the table rows). No-data states write the message to the paragraph and return `[]` for the table, leaving the table empty rather than caption-only. When data is present the message is cleared and the table gets its normal caption + thead + tbody.

### Remove subscript Unicode from table column header
- `pages/charts.py`: Changed `log₁₀(TPM + 1)` → `log10(TPM + 1)` in the table `<th>`. The subscript Unicode characters rendered inconsistently and also appeared verbatim in the CSV export.

### Reorder button bar: toggle button left, download button right
- `pages/charts.py`: Moved `toggle-view-btn` ("Show table / Show plot") to the left of the download buttons. Added `marginRight: "8px"` to the toggle button for spacing. Removed `marginRight` from download buttons (now the last elements in the row).

### Add "Download table as CSV" button, sync download buttons with view toggle
- `pages/charts.py`: Added `html.Button("Download table as CSV", id="download-csv-btn")` (initially hidden) alongside the existing PNG download button. Extended the view-toggle `clientside_callback` with two additional outputs — `download-png-btn.style` and `download-csv-btn.style` — so the correct download button is always visible for the active view: PNG download when the plot is shown, CSV download when the table is shown.
- `assets/accessibility.js`: Added event-delegation click handler for `download-csv-btn`. Reads headers and rows directly from the rendered `tpm-data-table` DOM, builds a properly-escaped CSV string (double-quotes all fields, escapes internal quotes), derives the filename from the table caption, and triggers a client-side blob download — no server round-trip required.

### Fix table toggle: replace DOM event delegation with clientside_callback
- `pages/charts.py`: Replaced the `toggle-view-btn` click handler in `accessibility.js` with a Dash `clientside_callback`. The previous handler used direct DOM manipulation (`el.style.display = "none"`), which React's reconciler overwrites whenever any sibling callback (e.g., `update_table`) fires and re-renders part of the component tree. The `clientside_callback` updates `plot-container.style` and `table-container.style` through React's component prop system, so the toggle state persists across server callback re-renders. Button text and `aria-expanded` are still set via DOM manipulation inside the callback function — safe because `toggle-view-btn` is not a callback output and React does not reconcile it. Added `clientside_callback` to the Dash import.
- `assets/accessibility.js`: Removed the `toggle-view-btn` click event listener (now handled by the clientside callback). Download handler is unchanged.

### Add accessible toggleable table view for TPM expression data
- `pages/charts.py`: Added a "Show table / Show plot" toggle button (`id="toggle-view-btn"`, `aria-expanded`) alongside the download button. Added `id="plot-container"` wrapper around the graph and `id="table-container"` div (initially hidden) containing `html.Table(id="tpm-data-table")`. Added `id="view-status"` polite ARIA live region for screen-reader announcements. Added callback 4 (`update_table`) which builds an accessible HTML table of per-sample raw TPM and log₁₀(TPM+1) values for the current gene/group selection; the table is always populated in the background so toggling the view requires no server round-trip. Added `import math` for the log10 calculation.
- `assets/accessibility.js`: Added click event listener for `toggle-view-btn` that switches `display` on the two containers, updates `aria-expanded`, updates the button label, and writes a polite status message to the live region.
- `assets/style.css`: Added `.visually-hidden` CSS class (clip + position: absolute) for the live region. Added table styles: border-collapse, padding, header background, zebra-stripe rows, and `:focus-within` outline for keyboard navigation.

## 2026-07-29

### Fix download button appearing/disappearing due to graph layout reflow
- `pages/charts.py`: `dcc.Graph` with `responsive=True` (which unsets `figure.layout.height`) collapses its container to near-zero height when `figure={}` during a callback update, then re-expands to ~450 px when the figure loads. The button was positioned below the graph, so it shifted by ~450 px on every figure update — going off-screen and back, which the user saw as appearing/disappearing on every other interaction (open dropdown = one interaction, select value = next). Fix: moved the button above the graph so it is always in the upper viewport regardless of graph height, and added `minHeight: 450px` to the graph container to prevent the collapse reflow.

### Fix download button flicker by moving handler out of Dash callback system
- `assets/accessibility.js`: Added a document-level click event listener (event delegation) that handles the PNG download directly. The button was flickering because being a Dash `Input` causes Dash 4 to apply a loading-state lifecycle (unmount/remount) on every click. Wiring the handler in plain JavaScript bypasses that mechanism entirely.
- `pages/charts.py`: Removed the `clientside_callback` and the `html.Div(id="download-trigger")` that were no longer needed. The button (`id="download-png-btn"`) is now a plain HTML element with no Dash callback wiring.

### Fix blank PNG export and initial button-disappear attempt
- `pages/charts.py`: Removed the server-side `toggle_download_button` callback (callback 4) that controlled `download-png-btn.disabled`. That callback fired on every figure update, including transient `{}` states during dataset/gene selection changes, causing Dash to remount the button and making it visually disappear. The button is now always enabled; the clientside callback already guards against empty figures.
- `pages/charts.py`: Fixed blank PNG download. `dcc.Graph` renders a wrapper `<div id="violin-plot">` containing the actual Plotly element `<div class="js-plotly-plot">`. `Plotly.toImage` requires the inner element (which carries `_fullData`), not the wrapper. Updated clientside callback to `querySelector(".js-plotly-plot")` and check `_fullData.length` for data presence. Removed `State("violin-plot", "figure")` from the clientside callback — figure presence is now determined from the DOM element directly, avoiding the server round-trip.

## 2026-07-24

### Add accessible PNG download button for violin plot
- `pages/charts.py`: Replaced the inaccessible Plotly mode bar download icon (hidden via `displayModeBar: False`) with an `html.Button("Download plot as PNG")`. The button is disabled until a figure is rendered (callback 4) and calls `Plotly.downloadImage` via a clientside callback (callback 5). The filename is derived from the figure title (the selected gene name).

### Fix chart layout at 400% zoom (WCAG 1.4.10 Reflow)
- `pages/charts.py`: Added `config={"responsive": True}` and `style={"width": "100%"}` to `dcc.Graph` so Plotly resizes the SVG when the container width changes at high zoom levels. Also set `displayModeBar: False` (the mode bar has no accessible label).
- `components/tpm_violin_plot_plotly.py`: Moved legend below the chart (`orientation="h"`, `y=-0.25`, `margin.b=160`). At narrow viewports the long genotype labels previously occupied most of the horizontal space, leaving almost no room for the plot area.

### Wrap navbar in html.Nav landmark (WCAG region)
- `components/navbar.py`: Changed `html.Div` to `html.Nav` with `aria-label="Site navigation"`. The navbar content was outside any landmark, failing the axe region check. With this and the `<main>` added previously, all page content is now contained within landmarks.

### Add main landmark and skip navigation link (WCAG 2.4.1)
- `app.py`: Wrapped `page_container` in `html.Main(id="main-content")` so the page has a `<main>` landmark. Added a visually-hidden skip-to-main-content `html.A` as the first focusable element so keyboard users can bypass the repeated navbar.
- `assets/style.css`: Added `.skip-nav` CSS — off-screen when unfocused (`position:absolute; left:-9999px`), visible when focused (`position:static`).

### Extend nested-interactive fix to dcc.RadioItems (#stat-test)
- `assets/accessibility.js`: `dcc.RadioItems` uses the same `role="listbox"` / `role="option"` rendering pattern as `dcc.Checklist`. Renamed and generalized `fixChecklistARIA()` to `fixOptionContainerARIA()`, which now iterates both `#group-select` and `#stat-test` and applies the same `role="group"` substitution and `role="option"` removal.

### Fix nested-interactive: replace role=listbox with role=group on checklist (WCAG 4.1.2)
- `assets/accessibility.js`: Previous fix (`aria-hidden` + `tabindex=-1` on checkboxes) did not satisfy the axe nested-interactive rule, which tests DOM structure — any focusable element inside an interactive ARIA role fails regardless of those attributes. `fixChecklistARIA()` now replaces `role="listbox"` on `#group-select` with `role="group"` (correct grouping role for a set of related checkboxes) and removes `role="option"` / `aria-selected` from each label, restoring the native `<label>`+`<input>` pattern. `role="group"` is not an interactive role, so nested checkboxes are permitted.

### Fix nested-interactive violation in dcc.Checklist (WCAG 4.1.2)
- `assets/accessibility.js`: Added `fixNestedInteractives()`. Dash 4 renders `dcc.Checklist` as `role="listbox"` with each option as `<label role="option">` wrapping `<input type="checkbox">`. The checkbox is a focusable descendant inside an interactive ARIA role, violating WCAG nested-interactive. The fix sets `aria-hidden="true"` and `tabindex="-1"` on each checkbox so the `role="option"` + `aria-selected` pair is the sole AT interface — the correct ARIA listbox pattern.

### Fix missing ARIA accessible names on group-select and stat-test (WCAG 4.1.2)
- `assets/accessibility.js`: Created. A `MutationObserver` watches the DOM and patches `aria-labelledby` onto `#group-select` (role=listbox) and `#stat-test` (role=radiogroup) after Dash renders them. Dash 4's `dcc.Checklist` and `dcc.RadioItems` do not expose ARIA props in their component API, so the attribute must be applied via JavaScript. The observer handles both initial page load and multi-page navigation.
- `pages/charts.py`: Added `id="group-select-label"` to the "Groups" label and `id="stat-test-label"` to the "Statistical test" label so the observer has valid targets to reference.
- `.pa11yci`: Added `http://localhost:8050/charts` to the URL list so CI catches accessibility violations on the charts page.

## 2026-07-17

### Pin Python version to 3.13
- `.python-version`: Created with `3.13` so pyenv, uv, and other local tooling pin to Python 3.13 automatically.
- `.github/workflows/tests.yml`, `.github/workflows/accessibility.yml`: Changed `python-version: "3.13"` to `python-version-file: .python-version` so CI reads from the single source of truth.

## 2026-07-15

### Fix pyright reportOptionalMemberAccess on get_engine()
- `db/connection.py`: Pyright couldn't narrow the type of the global `_engine` after `_get_factory()` set it, so `get_engine()` appeared to return `Engine | None`. Switched to a local variable pattern with an explicit `-> Engine` return annotation so pyright can confirm the return is always non-None.

### Add get_engine() and fix etl/load.py import after lazy refactor
- `db/connection.py`: Added `get_engine()` public function that returns the lazily-created engine. The lazy refactor had removed the module-level `engine` name, breaking any caller that needed the raw engine (mypy, pylint, and pyright all caught this).
- `etl/load.py`: Updated import from `engine` to `get_engine` and changed the `engine.raw_connection()` call to `get_engine().raw_connection()`.

### Make DB engine lazy to fix CI import crash
- `db/connection.py`: Engine and session factory were built at module level, causing `KeyError: 'DB_HOST'` whenever the module was imported without database env vars present (CI, fresh checkouts). Deferred creation to the first `SessionLocal()` call so the module imports cleanly in all environments. Tests relying on the Dash app import now pass without a live database.

### Fix percy version conflict breaking CI
- `requirements.txt`: Updated `percy==1.1.1` to `percy==2.0.2` — `dash[testing]==4.1.0` declares a `percy>=2.0.2` dependency, so the old pin made the combined install impossible.
- `requirements-dev.txt`: Removed the redundant explicit `percy==1.1.1` pin; `dash[testing]` already pulls the correct version via its own dependency declaration.

### Pin dash[testing] version in requirements-dev.txt
- `requirements-dev.txt`: Pinned `dash[testing]==4.1.0` to match `dash==4.1.0` in `requirements.txt`. Without a version pin, CI was upgrading dash to 4.4.0 when installing dev dependencies, pulling in new transitive requirements (`janus`, `pydantic`, `percy-python-selenium`) not present in `requirements.txt` and breaking the test environment.

### Server-side gene search in charts dropdown
- `pages/charts.py`: Replaced full 78k-gene dropdown with server-side search. New `_search_genes(search)` queries the `gene` table directly (no sample_gene join) with an ILIKE prefix filter and a limit of 50 results. The gene dropdown now fires a callback on each keystroke and returns only matching genes, eliminating browser lag from rendering thousands of options. Split the previous single selector callback into two: one for gene options (search-driven) and one for group reset (dataset-driven).

---

### Connect charts page to PostgreSQL; remove file-based data loading
- `pages/charts.py`: Rewrote to query the database instead of reading CSV/TSV files. Dataset list, gene list, genotype list, and per-gene TPM values all come from the `dataset`, `sample`, `gene`, and `sample_gene` tables via SQLAlchemy ORM queries. Module-level startup queries are wrapped with logged fallbacks so the page degrades gracefully if the database is unavailable.
- `config.py`: Deleted. Dataset discovery was the only consumer; that logic now lives inline in `pages/charts.py` as a DB query.
- `components/data_utils.py`: Deleted. `melt_nfcore_tpm()` is no longer needed; the database returns data already in long format.
- `db/PRJNA285844/`: Deleted. The CSV/TSV staging files (`salmon.merged.gene_tpm.tsv`, `samplesheet.csv`, `extended_metadata.csv`) are replaced by the PostgreSQL database.

---

## 2026-07-14

### Move Testing before Running the app in Getting Started and section order
- `CLAUDE.md`: Swapped steps 5 and 6 in Getting Started so the test suite runs before starting the app. Moved the Testing section before Running the app in the document body and Table of Contents to match.

### Update CLAUDE.md: streamline Getting Started, expand ETL and Dependencies sections
- `CLAUDE.md`: Condensed Getting Started to step titles with links only (detail moved to the referenced sections). Expanded Dependencies section to include the full venv creation and install commands. Expanded Environment setup to clarify variables are filled in progressively across setup steps. Added GitHub Token instructions (fine-grained PAT creation and org admin approval steps) to the ETL load script section.

### Reorder CLAUDE.md sections to match Getting Started sequence
- `CLAUDE.md`: Reordered sections so the detailed reference sections appear in the same order as the Getting Started steps: Dependencies → Environment setup → Database → ETL load script → Running the app → Testing. Contributor sections (Linting, Code style, Accessibility, Git conventions, Pull requests) remain grouped at the end. Updated Table of Contents to match.

---

## 2026-07-10

### Document query function placement convention in CLAUDE.md
- `CLAUDE.md`: Added "Query functions" subsection under Database explaining when to use `db/queries.py` vs. writing queries inline in page/component files. Rule: shared queries (used in 2+ places) go in `db/queries.py`; single-use queries stay in the page or component that needs them.

---

### Centralize linter import suppression in config files; add pa11y to pre-commit gate
A MegaLinter image update introduced pylint `E0401` (import-error) and pyright `reportMissingImports` failures across all files that import third-party packages not installed in the Docker image. Rather than scattering inline `# pylint: disable=import-error` and `# type: ignore[import-untyped]` comments across 14 source files, suppression was moved to central config:
- `.mega-linter.yml`: Added `PYTHON_PYLINT_ARGUMENTS: "--disable=import-error"` and `PYTHON_MYPY_ARGUMENTS: "--disable-error-code=import-untyped"`.
- `pyproject.toml`: Added `[tool.pyright]` section with `reportMissingImports = "none"` and `reportMissingModuleSource = "none"`.
- Removed all `# pylint: disable=import-error` and `# type: ignore[import-untyped]` from every source file (`app.py`, `components/`, `pages/`, `db/`, `etl/`, `migrations/`, `tests/`).
- `CLAUDE.md`: Updated "Instructions for Claude Code" to require `npm run a11y` (with the app running) alongside `pytest --headless` and MegaLinter before every commit and push.

### Expand Database section in CLAUDE.md with PostgreSQL install instructions
- `CLAUDE.md`: Added "Installing PostgreSQL" subsection covering macOS (Homebrew), Windows (official installer), and Linux (apt-get). Added "Creating the database and user" subsection with `psql` commands. Added "Connecting the app" subsection showing how to populate `.env` and run `alembic upgrade head`.
- `.env.example`: Updated `DB_USER` to `rrc_user` and `DB_PASSWORD` to `yourpassword` to match the credentials shown in the CLAUDE.md Database section.

---

## 2026-07-09

### Add gene model, sample_gene mapping table, and TPM load functions
- `db/models.py`: Added `Gene` (Ensembl gene_id + gene_name) and `SampleGene` (composite PK on sample_id + gene_id, secondary index on gene_id for gene-centric queries) ORM models. Named `SampleGene` rather than `SampleGeneTpm` so additional expression metrics can be added as columns in the future.
- `migrations/versions/a1b2c3d4e5f6_create_gene_table.py`: Alembic migration to create the `gene` table.
- `migrations/versions/b2c3d4e5f6a7_create_sample_gene_table.py`: Alembic migration to create the `sample_gene` table with FKs to `sample` and `gene`.
- `etl/load.py`: Added `load_genes()` — reads gene_id and gene_name from the first TPM reference file (all 14 files share the same 78,317-row Ensembl annotation) and bulk-inserts new genes. Added `load_tpm()` — for each `staging/tpm/PRJNA*/salmon.merged.gene_tpm.tsv`, maps SRR column headers to sample IDs, then bulk-inserts (sample_id, gene_id, tpm) rows via psycopg2 `execute_values` in 10,000-row batches for performance. Samples already present in `sample_gene` are skipped (idempotent). Both functions are called from `__main__`.

### Fixed urllib3 version conflict in requirements.txt
- `requirements.txt`: Pinned `urllib3==1.26.20` (was `2.6.3` from a prior `pip freeze` that captured the locally upgraded version). `selenium==4.2.0` requires `urllib3~=1.26` (1.x only); the 2.x pin caused CI `pip install` to fail with a dependency conflict.

---

## 2026-07-08

### Fixed CI pa11y failure — scipy missing from requirements.txt and percy version wrong
- `requirements.txt`: Added `scipy==1.15.3` (used by `components/tpm_violin_plot_plotly.py`; omission caused `ModuleNotFoundError` in CI and prevented the app from starting). Downgraded `percy` to `1.1.1` (was `2.0.2` from a previous `pip freeze`; v2 removes `percy.Runner` which `dash[testing]` requires).

### Fixed all MegaLinter errors and suppressed Flask teardown warning in pytest
- `app.py`: Removed unused imports (`plotly.express as px`, `dash.dcc.Graph.Graph`).
- `components/tpm_violin_plot_plotly.py`: Added `# pylint: disable=import-error` and `# type: ignore[import-untyped]` to numpy, pandas, plotly, and scipy imports for MegaLinter Docker compatibility.
- `etl/load.py`: Fixed isort (third-party before first-party); fixed pyright `Decimal`-to-`float` type mismatch with `# type: ignore[arg-type]`; shortened log message to stay within 88-char line limit.
- `migrations/env.py`: Fixed isort (moved `from db.models import Base` to first-party section with blank line separator).
- `migrations/versions/bd35225208f8_widen_fastq_md5_to_text.py`: Reformatted `op.alter_column` calls per black; fixed isort; added `# pylint: disable=no-member` to silence false-positive alembic.op member errors; switched string literals to double-quotes.
- `tests/conftest.py`: Fixed isort and missing blank line before first function (E302).
- `pytest.ini`: Added `filterwarnings` entry to suppress `PytestUnhandledThreadExceptionWarning` from Flask's `process_request_thread` during test server teardown — a known dash[testing] shutdown issue, not a bug in app code.

## 2026-07-08 (original entries below)

### Fixed percy AttributeError breaking dash_duo tests
- `requirements-dev.txt`: Pinned `percy==1.1.1`. dash[testing] uses `percy.Runner` which was removed in percy v2. Without the pin, pip installs the latest percy (2.x), causing `AttributeError: module 'percy' has no attribute 'Runner'` on all browser-driven tests.

### Fixed all MegaLinter linter errors; added pre-commit gate to CLAUDE.md
- `app.py`, `pages/home.py`, `components/navbar.py`, `components/data_utils.py`, `components/tpm_violin_plot_plotly.py`, `pages/charts.py`: Applied black and isort formatting (black prefers expanded function-call style; isort alphabetizes within sections).
- `pages/__init__.py`: Created empty file so mypy resolves `pages.home` without the "source file found twice" error.
- `tests/test_app.py`: Fixed pyright error (`home.layout.children or []`); added blank line between `from dash` and `from pages` imports so isort's first-party/third-party separator is preserved.
- `tests/conftest.py`: Reordered imports — `selenium` (third-party) before `app` (first-party) with blank line separator.
- `.mega-linter.yml`: Added `PYTHON_ISORT_ARGUMENTS` with `-p` flags for first-party modules (`app`, `components`, `config`, `db`, `pages`) because MegaLinter's Docker isort does not reliably pick up `pyproject.toml` `known_first_party`.
- `pyproject.toml`: Added `config` to `known_first_party` so local isort matches Docker isort behavior.
- `CLAUDE.md`: Added pre-commit instruction — run `pytest --headless` and MegaLinter before every commit/push. Added `rm -rf megalinter-reports` reminder and expanded Docker command.

### Fixed pytest tests broken by multi-page app refactor
- `tests/test_app.py`: Updated `test_layout_contains_h1` to check `pages.home.layout` directly instead of `app.layout.children` (H1 now lives in the home page module, not the root layout). Updated `test_graph_renders` to navigate to `/charts` where the `dcc.Graph` lives.

### Fixed WCAG 2.1 AA: missing lang attribute on html element
- `app.py`: Added `app.index_string` to set `lang="en"` on the `<html>` element (WCAG 3.1.1). pa11y-ci now passes with 0 errors.

## 2026-07-07

### Simplified Node.js/pa11y-ci setup instructions
- `CLAUDE.md`: Streamlined the accessibility automated checking section — remove the version-check step and go straight to install, drop the Node.js installer as an alternative (nvm/nvm-windows only), split the two-terminal run steps into separate code blocks.

## 2026-07-01

### Suppress selenium DeprecationWarnings in pytest output
- `pytest.ini`: Added `filterwarnings = ignore::DeprecationWarning:selenium` to silence urllib3 deprecation warnings emitted by selenium internals on every test run.

### Added Windows instructions to accessibility automated checking section
- `CLAUDE.md`: Expanded Node.js install and pa11y-ci run instructions to cover both macOS (nvm) and Windows (nvm-windows + PowerShell venv activation).

### Added Node.js install instructions to accessibility section
- `CLAUDE.md`: Added `node --version` check and nvm-based install instructions before the pa11y-ci local run steps, so developers know how to get Node.js if it is not already present.

## 2026-06-26

### Fixed fastq_md5 column overflow for paired-end reads
- `db/models.py`: Changed `fastq_md5` from `String(32)` to `Text`. Paired-end runs store two MD5 hashes joined by `;` (65 chars), exceeding the original 32-char limit.
- `migrations/versions/bd35225208f8_widen_fastq_md5_to_text.py`: Migration to ALTER the column type.

### Added load_samples ETL function
- `etl/load.py`: Added `load_samples()` — scans `staging/transformed-metadata/**/*_transformed.tsv`, looks up `dataset_id` by bioproject, and inserts new rows into the `sample` table. Idempotent (skips runs already present). Added helper functions `_opt_str`, `_opt_int`, `_opt_datetime`, and `_opt_numrange` to handle type conversion and "NP"/"NA" sentinels. `age_range_lower` + `age_range_upper` TSV columns are combined into a `psycopg2.extras.NumericRange` with closed bounds. Added `# pylint: disable=import-error` for MegaLinter compatibility. `__main__` now runs `load_datasets()` then `load_samples()`.

### Added Sample ORM model and migration
- `db/models.py`: Added `Sample` model — 34 columns matching the TSV schema. Surrogate integer PK; `dataset_id` integer FK to `dataset.id` (indexed); `run` unique constraint. Date columns use `DateTime`, large counts use `BigInteger`, `age_range` uses PostgreSQL `NUMRANGE` (replaces separate lower/upper columns), long URL uses `Text`; all non-key columns nullable.
- `migrations/versions/8e767ddb148f_create_sample_table.py`: Creates `sample` table with `ix_sample_dataset_id` index; downgrade drops both.

### Updated Git conventions to Gitflow-inspired branching model
- `CLAUDE.md`: Replaced single-line branch naming rule with a full branching model section documenting `main`, `develop`, `feature/*`, and `release/*` branches — when to branch, where to merge, reviewer requirements, and the terminal commands for merging a release branch back into `develop`.

## 2026-06-25

### Fixed Cheaha SSH auth — switch from password-auth to keyboard-interactive via Transport
- `etl/download.py`: Cheaha rejects the SSH `password` protocol method and closes the connection, preventing fallback to keyboard-interactive. Fixed by using `paramiko.Transport` directly and calling `transport.auth_interactive()` with a handler that responds to prompts with the user's password. Host key is still verified against `~/.ssh/known_hosts` using `paramiko.HostKeys`. Also fixed pyright errors: `makefile()` returns bytes so output is now decoded with `.decode("utf-8")`; `SFTPClient.from_transport()` can return `None` so a guard was added.

### Added Dataset ORM model, Alembic migration, and ETL load script
- `db/__init__.py`: Added package marker with header comment.
- `db/models.py`: Created `Base` (declarative base) and `Dataset` ORM model with integer surrogate primary key `id` and unique `bioproject` varchar column.
- `db/connection.py`: Implemented `_db_url()`, `engine`, and `SessionLocal` using env vars via `python-dotenv`.
- `alembic.ini`: Initialized Alembic config; URL intentionally left blank (set dynamically in env.py).
- `migrations/env.py`: Configured Alembic environment to read DB URL from env vars and use `Base.metadata` for autogenerate support.
- `migrations/versions/4df4fc616701_create_dataset_table.py`: Initial migration — creates `dataset` table with `id` (integer PK) and `bioproject` (varchar 20, unique, not null).
- `etl/load.py`: New ETL load script — reads `staging/geo_datasets.csv`, upserts bioproject accessions into the `dataset` table, skipping rows already present. Safe to run repeatedly.

### Fixed ETL Cheaha auth — password prompt instead of SSH key
- `etl/download.py`: Replaced SSH key authentication with `getpass.getpass()` interactive password prompt. Cheaha uses username/password rather than SSH key auth. Password is never stored.
- `etl/download.py`: Added `import getpass`; removed `CHEAHA_SSH_KEY` env var usage.
- `.env.example`: Removed `CHEAHA_SSH_KEY` variable; added note that password is prompted at runtime.
- `CLAUDE.md`: Updated Cheaha access instructions to reflect password prompt instead of SSH key.

### Fixed MegaLinter linter failures (pylint/mypy/pyright) caused by Docker SSL errors
- `app.py`: Added `# pylint: disable=import-error` and `# type: ignore[import-untyped]` on third-party imports. MegaLinter's Docker container cannot reach PyPI due to SSL errors, so PRE_COMMANDS fail to install packages; linters then report all third-party imports as unresolvable.
- `etl/download.py`: Added `# pylint: disable=import-error` and `# type: ignore[import-untyped]` on paramiko, requests, and dotenv imports.
- `tests/conftest.py`: Added `# type: ignore[import-untyped]` to selenium import (was missing the suppress comment).
- `tests/test_app.py`: Added `# pylint: disable=import-error` at module level and `# type: ignore[import-untyped]` to the `from dash import html` import inside the test function. All 8 MegaLinter linters now pass ✅.

### Added SQLAlchemy and Alembic
- Installed `sqlalchemy==2.0.51`, `alembic==1.18.5`, and `Mako==1.3.12` (alembic dependency).
- Updated `requirements.txt` via `pip freeze`.

### Fixed CI browser tests — Chrome crashes without display
- `.github/workflows/tests.yml`: Added `--headless` to the pytest command. `ubuntu-latest` runners have no display server; Chrome launched in windowed mode crashes immediately with "session not created: Chrome instance exited".

### Restricted all CI workflows to push events only
- `.github/workflows/accessibility.yml` and `tests.yml`: Changed `on: [push, pull_request]` to `on: [push]`. MegaLinter was already push-only.

## 2026-06-24

### Fixed dash_duo Chrome crash in GitHub Actions CI
- `tests/conftest.py`: Added `pytest_setup_options` hook that passes `--no-sandbox`, `--disable-dev-shm-usage`, and `--disable-setuid-sandbox` to Chrome. GitHub Actions containers do not support Chrome's sandbox, causing all three browser-driven tests to fail with `SessionNotCreatedException`.

### Fixed MegaLinter black/isort formatting conflicts
- `tests/conftest.py`: Collapsed webdriver_manager import to a single 82-char line so black and isort agree without needing to wrap it; removed extraneous blank line between import groups.
- `pyproject.toml`: Added `profile = "black"` to isort config so the two formatters stay compatible going forward.
- `CLAUDE.md`: Updated local linting section to document the full docker command.

### Fixed remaining MegaLinter errors (second pass)
- `tests/conftest.py`: Added `# pylint: disable=import-error` module-level directive and `# type: ignore[import-untyped]` on pytest and webdriver_manager imports — pylint/pyright use isolated environments in MegaLinter and cannot resolve dev-only packages via PRE_COMMANDS.
- `.mega-linter.yml`: Added `PYTHON_BANDIT_FILTER_REGEX_EXCLUDE: "tests/"` — `pyproject.toml` `exclude_dirs` is not read by MegaLinter's bandit runner.
- `pyproject.toml`: Added `[tool.isort] known_first_party` so isort correctly separates first-party app imports from third-party ones with a blank line.

### Fixed MegaLinter errors from test infrastructure addition
- `app.py`, `tests/test_app.py`, `tests/conftest.py`: Applied black and isort formatting.
- `.mega-linter.yml`: Added `pip install -r requirements-dev.txt` to PRE_COMMANDS so pylint and pyright can resolve `pytest` and `webdriver_manager` imports.
- `pyproject.toml`: Added `[tool.bandit] exclude_dirs = ["tests"]` to suppress B101 (assert_used) false positives in pytest test files.

### Fixed ChromeDriver setup and restored lang="en" (caught by test)
Added `webdriver-manager` to `requirements-dev.txt` and wired it into `conftest.py` via `pytest_configure` so ChromeDriver is auto-downloaded when not already in PATH. `test_lang_attribute` revealed that `app.index_string` (which sets `lang="en"`) had been removed — restored it. All 5 tests now pass.

### Set up dash[testing] + pytest infrastructure
Added automated testing with dash[testing] and pytest:
- `requirements-dev.txt` — test dependencies (dash[testing], pytest, pytest-html)
- `tests/conftest.py` — shared `app` fixture
- `tests/test_app.py` — 5 initial tests: server sanity, layout structure, H1 render, graph render, and `lang="en"` WCAG check
- `pytest.ini` — configures testpath and HTML report output
- `.github/workflows/tests.yml` — CI job that installs deps and runs pytest on every push
- Updated `.gitignore` to exclude `test-reports/`
- Updated `CLAUDE.md` with testing conventions, structure, and what-to-test guidance

### Aligned CLAUDE.md accessibility conventions with PR template checklist
- Fixed stale Language section — now correctly documents `app.index_string` as the mechanism for `lang="en"`, not the removed `html.Html()` approach.
- Fixed alt text rule — decorative images must use `alt=""`, not a non-empty value.
- Added focus indicator convention — never remove `outline` without a replacement.
- Added Dynamic content section — Dash callbacks require `role="status"` or `role="alert"` for screen reader announcements.
- Added axe DevTools to the automated checking guidance.

### Added ADA accessibility checklist to PR template
Added a focused WCAG 2.1 AA checklist to `.github/pull_request_template.md` covering automated scans, content (alt text, chart descriptions, contrast), interaction (keyboard nav, focus, labels, skip link), and structure (heading hierarchy, ARIA live regions, lang attribute).

## 2026-06-23

### Fixed WCAG 2.1 AA: Dash debug button has no accessible label
Set `dev_tools_ui=False` in `app.run()` to suppress Dash's debug panel button, which has no text or ARIA label (axe DevTools critical issue). Hot reload and error catching remain active. Removed the `hideElements` workaround from `.pa11yci` since the element no longer renders. Updated CLAUDE.md to document this requirement.

### Fixed pa11y-ci CI failure — Chromium sandbox and Node.js version
- `.pa11yci`: Added `chromeLaunchConfig.args: ["--no-sandbox", "--disable-setuid-sandbox"]` — required for Puppeteer to launch Chromium in GitHub Actions' containerized environment.
- `.github/workflows/accessibility.yml`: Bumped Node.js from 20 (deprecated on Actions) to 22.

### Fixed WCAG 2.1 AA violations found by pa11y-ci
- `app.py`: Added `app.index_string` to set `lang="en"` on the `<html>` element (WCAG 3.1.1).
- `.pa11yci`: Added `hideElements: "#_dash-global-error-container"` to exclude Dash's dev-only debug button, which has no accessible name but is absent in production.

### Fixed pa11y-ci config — renamed to `.pa11yci` and corrected format
pa11y-ci looks for `.pa11yci` by default, not `.pa11yrc.json`. Renamed via `git mv` and restructured config to use the `defaults` key for shared options, which is required by pa11y-ci's config schema. Updated CLAUDE.md reference.

### Set up ADA Title II / WCAG 2.1 AA accessibility linting
Added `pa11y-ci` to test the running Dash app against WCAG 2.1 AA on every push. Created:
- `package.json` — pa11y-ci dev dependency and `npm run a11y` script
- `.pa11yrc.json` — pa11y config targeting WCAG2AA with 2s wait for React rendering
- `.github/workflows/accessibility.yml` — CI job that starts the app and runs pa11y-ci
- Updated `CLAUDE.md` with Dash-specific WCAG 2.1 AA conventions (text alternatives, form labels, heading hierarchy, color contrast, keyboard nav, skip links)
- Updated `.gitignore` to exclude `pa11y-reports/` and `node_modules/`

### Added Git conventions section to CLAUDE.md
Documented branch naming convention: lowercase with dashes, descriptive of functionality.

### Fixed pyright `reportPrivateImportUsage` error in `app.py` (second attempt)
Updated import to `from dash.dcc.Graph import Graph` per pyright's suggested path.

### Fixed pyright `reportPrivateImportUsage` error in `app.py`
Replaced `dcc.Graph` with a direct import of `Graph` from `dash.dcc` to satisfy pyright's public export check. Removed unused `dcc` import.

### Fixed `.gitignore` linter directory name
Changed `linter_logs` to `megalinter-reports` to match the actual directory name generated by MegaLinter.

### Updated CLAUDE.md — startup and changelog instructions
Added instructions telling Claude Code to read `CLAUDE_CHANGELOG.md` at session start and to log all changes after making them.

### Created CLAUDE.md
Initial project documentation file covering layout, run instructions, dependency management, linting, code style, PR process, and database setup.

### Committed .gitignore update
Added `linter_logs` to `.gitignore` under a "Project specific" section.

### Removed `PYTHON_PYLINT_DISABLE_ERRORS` from `.mega-linter.yml`
Re-enabled pylint errors so they will fail CI builds, restoring enforcement of lint quality checks.
