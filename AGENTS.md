# AGENTS.md — rrc-datahub-web

## Table of contents

- [Getting started](#getting-started)
- [Instructions for AI agents](#instructions-for-ai-agents)
- [Project layout](#project-layout)
- [Dependencies](#dependencies)
- [Environment setup](#environment-setup)
- [Database](#database)
- [ETL load script](#etl-load-script)
- [Updating the Render database](#updating-the-render-database)
- [Testing](#testing)
- [Running the app](#running-the-app)
- [Analytics](#analytics)
- [MCP server](#mcp-server)
- [Linting (MegaLinter)](#linting-megalinter)
- [Code style](#code-style)
- [Accessibility (ADA Title II / WCAG 2.1 AA)](#accessibility-ada-title-ii--wcag-21-aa)
- [Git conventions](#git-conventions)
- [Pull requests](#pull-requests)

## Getting started

Follow these steps in order to get the project running locally.

**1. Create a virtual environment and install dependencies** → [Dependencies](#dependencies)

**2. Configure environment variables** → [Environment setup](#environment-setup)

**3. Set up the database and run migrations** → [Database](#database)

**4. Download and load source data** → [ETL load script](#etl-load-script)

**5. Verify: run the test suite** → [Testing](#testing)

**6. Start the app** → [Running the app](#running-the-app)

---

## Instructions for AI agents

- At the start of every session, read [AGENTS_CHANGELOG.md](AGENTS_CHANGELOG.md) to understand the recent history of changes in this project.
- After making any change to this project, append an entry to [AGENTS_CHANGELOG.md](AGENTS_CHANGELOG.md) describing what was changed and why. Use the date `YYYY-MM-DD` and group changes under it. Add new entries at the top, below the header. Because multiple agents work in this project, identify yourself in each entry by noting the agent name/model that made the change.
- Before changing `db/models.py`, a migration or what `etl/load.py` writes, check the change against [Schema design](#schema-design-check-the-normal-forms). If it would break a normal form, stop and tell the user before writing any code.
- **Before every commit and push**: run the full test suite (`pytest --headless`), MegaLinter (Docker command below), and pa11y (`npm run a11y` with the app running). All three must pass with zero errors before committing or pushing. Fix any failures first.

Dash + Plotly web application for the RRC DataHub. Built in Python, served via Flask/Gunicorn, backed by a PostgreSQL database.

## Project layout

```
app.py              # Dash app entry point
gunicorn.conf.py    # Production server settings (workers, threads, timeout)
config.py           # Shared constants (VERSION, UPDATED, GITHUB_URL, SITE_URL); bump on release
pages/              # Multi-page Dash pages (one file per page)
content/
  about/            # Markdown copy for the About page (one file per section; start at ####)
  downloads/        # Markdown copy for the Downloads page (the dataset table)
components/         # Reusable layout components (charts, filters, navbar, data chat)
db/
  connection.py     # PostgreSQL connection setup (psycopg2 + python-dotenv)
  queries.py        # SQL query functions
  chat_tools.py     # Read-only queries the data chat assistant calls as tools
  datahub_tools.py  # Tool definitions shared by the data chat and the MCP server
mcp_server/         # MCP server serving the DataHub tools to other AI tools
  server.py         # Tools, resources and the Streamable HTTP app
assets/
  style.css         # Global CSS
etl/
  download.py       # ETL download step (GitHub + Cheaha → local staging)
.env.example            # Template for required environment variables
requirements.txt        # Pinned production dependencies
requirements-dev.txt    # Test/dev dependencies (pytest, dash[testing])
tests/
  conftest.py           # Shared pytest fixtures
  test_app.py           # Tests for app.py
pytest.ini              # pytest configuration
```

## Dependencies

Managed with `pip`. The virtualenv lives in `venv/`. After pulling changes:

To install current dependencies:

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

To add a package:

```bash
pip install <package>
pip freeze > requirements.txt
```

## Environment setup

Configuration is loaded from a `.env` file in the project root using `python-dotenv`. This file is gitignored and must never be committed.

To set up your local environment:

```bash
cp .env.example .env
```

| Variable | Description |
|---|---|
| `DB_HOST` | PostgreSQL host |
| `DB_PORT` | PostgreSQL port (default `5432`) |
| `DB_NAME` | Database name |
| `DB_USER` | Database user |
| `DB_PASSWORD` | Database password |
| `OPENAI_API_KEY` | OpenAI API key for the home-page data chat (`components/chat_assistant.py`), from https://platform.openai.com/api-keys. Without it the chat replies that it isn't configured. |
| `OPENAI_MODEL` | Optional model for the data chat (default `gpt-5.4-mini`). |
| `GA_MEASUREMENT_ID` | Google Tag Manager container ID (`GTM-XXXXXXX`, loads the container's tags, including GA4) or Google Analytics 4 measurement ID (`G-XXXXXXX`, loads GA4 directly). Set it only on the production Render service. The tag is added only when `RENDER=true` and `RENDER_GIT_BRANCH=main` (both set by Render) and this ID is valid, so local runs, CI and preview or develop deploys never send analytics. See `components/analytics.py`. |
| `GITHUB_TOKEN` | Personal access token with `repo` read scope for `lasseignelab/rrc-datahub` |
| `CHEAHA_HOST` | UAB Cheaha SSH hostname (e.g. `cheaha.rc.uab.edu`) |
| `CHEAHA_USER` | Your Cheaha username |
| `CHEAHA_BASE_PATH` | Remote base path containing `PRJNA*` directories on Cheaha |
| `STAGING_DIR` | Local directory for ETL-downloaded files (default `staging/`) |
| `DATAHUB_SITE_URL` | MCP server only. Website that Analysis links point to (default `config.SITE_URL`, the public site). |
| `MCP_ALLOWED_HOSTS` | MCP server only. Comma-separated `Host` header values to accept, e.g. the Render service's host name. Turns on the server's Host/Origin checks. |
| `MCP_ALLOWED_ORIGINS` | MCP server only. Comma-separated browser origins to accept. Most AI tools send no `Origin` and aren't affected. |
| `MCP_HOST` | MCP server only. Address `python -m mcp_server` listens on (default `127.0.0.1`; port from `PORT`, default `8000`). |

Environment variables will be filled in as needed in subsequent setup steps. The `GITHUB_TOKEN`, `CHEAHA_*`, and `STAGING_DIR` variables are only required when running the ETL load script (`etl/download.py`). The `DB_*` variables are required for both the app and the ETL load step. `OPENAI_API_KEY` is required only for the home-page data chat. `GA_MEASUREMENT_ID` is needed only on the production Render service. The `MCP_*` and `DATAHUB_SITE_URL` variables are used only by the MCP server.

## Database

The app uses PostgreSQL as its primary database. Python connects to it via `psycopg2-binary`, with the SQLAlchemy ORM managing models and queries and Alembic handling schema migrations. Connection credentials are loaded from `.env` at startup and are never committed to version control.

### Installing PostgreSQL

**macOS** — use [Homebrew](https://brew.sh):

```bash
brew install postgresql@16
brew services start postgresql@16
```

**Windows** — download and run the installer from [postgresql.org/download/windows](https://www.postgresql.org/download/windows/). Accept the defaults and note the password you set for the `postgres` superuser.

**Linux (Ubuntu/Debian)**:

```bash
sudo apt-get install postgresql postgresql-contrib
sudo systemctl enable --now postgresql
```

### Creating the database and user

After installing, open a `psql` shell and create a dedicated database and user:

```bash
psql -U $(whoami) -d postgres  # macOS/Linux; Windows: open "SQL Shell (psql)" from Start menu
```

```sql
CREATE USER rrc_user WITH PASSWORD 'yourpassword';
CREATE DATABASE rrc_datahub OWNER rrc_user;
\q
```

### Connecting the app

Populate the `DB_*` variables in `.env` with the values you just created:

```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=rrc_datahub
DB_USER=rrc_user
DB_PASSWORD=yourpassword
```

Then apply all migrations to create the tables:

```bash
source venv/bin/activate
alembic upgrade head
```

### Schema design: check the normal forms

Check every change to a table, or to what is stored in it, against the first three normal forms **before writing code**. This applies to people and AI agents.

| Normal form | Rule | Warning sign |
|---|---|---|
| First (1NF) | One value per cell | Joining values with a separator (`"SRR1; SRR2"`), splitting a column when reading it, numbered columns (`run_1`, `run_2`), or widening a column so it can hold a list |
| Second (2NF) | With a composite key, every other column depends on the whole key | Adding `gene_name` to `sample_gene`: it depends only on `gene_id` |
| Third (3NF) | Non-key columns depend only on the key, not on each other | Adding `bioproject` to `sample`: it is already determined by `dataset_id` |

If one row needs several values for something, put them in a child table with a foreign key, one row per value. For example, a sample sequenced in several runs has one row per run in `run` (with `sample_id`), and each FASTQ file of a run has one row in `fastq_file` (with `run_id`).

If a change would break a normal form:

1. Stop, and say which form it breaks and why.
2. Propose a design that keeps it.
3. Break it only if the team agrees (for example, for a measured speed problem), and explain the reason in the migration's docstring and the pull request.

If a value is needed in a combined form for display, such as a sample's runs as `SRR1; SRR2`, join it when the data is read, not in the table.

### Query functions

`db/queries.py` holds **shared** query functions — ones used by two or more pages or components. Queries that are only used in one place belong in that page or component file directly; SQLAlchemy's ORM is already an abstraction layer, so routing every query through `queries.py` adds indirection without benefit.

Rule of thumb:
- Query used in one page → write it in that page file.
- Query used in two or more pages → move it to `db/queries.py`.

## ETL load script

The ETL process downloads source data to a local staging directory and (once the load step is implemented) inserts it into the database. Make sure `.env` variables GITHUB_TOKEN and CHEAHA_USER are populated before running.

### GitHub Token
Follow these steps to create a token:
- Navigate to the GitHub user Settings [Credentials](https://github.com/settings/credentials) section.
- Select "Fine-grained personal access tokens".
- Select "Generate new token".
- Fill in the "Token name" field.
- Select "lasseignelab" as the resource owner.
- Choose "Only select repositories" as the "Repository access" option.
- Select "lasseignelab/rrc-datahub" as the repository.
- Click "Add permission" and select "Contents" from the options and leave the permission as "Access: Read-only".
- Click "Generate token" and immediately copy the token or it will be lost.
- Add the token to the GITHUB_TOKEN variable in the `.env` file.

Follow these steps as an administrator to approve a token:
- Navigate to the GitHub lasseignelab organization Settings tab [Pending access tokens](https://github.com/organizations/lasseignelab/settings/personal-access-token-requests) section to approve pending tokens.
- Select and approve the pending tokens.

### Download step

Downloads from three sources into `STAGING_DIR` (default `staging/`):

| Destination | Source |
|---|---|
| `staging/geo_datasets.csv` | `doc/geo_datasets.csv` from `lasseignelab/rrc-datahub` (GitHub) |
| `staging/transformed-metadata/` | `results/transformed-metadata/` from `lasseignelab/rrc-datahub` (GitHub) |
| `staging/tpm/<PRJNA*>/salmon.merged.gene_tpm.tsv` | UAB Cheaha via SSH/SCP |

**Cheaha SSH access** — the script will prompt for your Cheaha password at runtime (it is never stored). The script uses `RejectPolicy` for host-key verification, so the host must already be in your `~/.ssh/known_hosts`:

```bash
ssh-keyscan cheaha.rc.uab.edu >> ~/.ssh/known_hosts
```

```bash
source venv/bin/activate
python -m etl.download
```

The script logs progress to stdout. On success it prints a summary line with the count of metadata files and TPM files downloaded.

### Load step

```bash
source venv/bin/activate
python -m etl.load
```

## Updating the Render database

After loading data into your local database, copy it to the Render-hosted PostgreSQL database used by the deployed app. Both scripts must be run from the project root, and `pg_dump`/`pg_restore` must be on your `PATH` (installed with PostgreSQL).

**1. Export the Render database URL.** Copy the **External Database URL** from the Render dashboard (the database's *Connections* section) and export it in your shell:

```bash
export RENDER_DATABASE_URL='postgresql://render_user:PASSWORD@HOST/render_database'
```

Replace everything inside the single quotes with the actual URL from the dashboard. The URL contains the database password, so **never commit it** or paste it into this file, `.env.example`, or any other tracked file.

**2. Dump the local database.** Load the `DB_*` variables from `.env` and run the dump script in a subshell, so the variables don't leak into your interactive shell:

```bash
(set -a; source .env; set +a; PGPASSWORD="$DB_PASSWORD" etl/db_dump.sh)
```

This writes `local_database.dump` (custom format, without owner or ACL info) to the project root. The file is gitignored.

**3. Upload the dump to Render.** Once the dump finishes, restore it into the Render database:

```bash
etl/db_upload.sh
```

This runs `pg_restore --clean --if-exists` against `$RENDER_DATABASE_URL`, which **drops and recreates** the existing objects in the Render database, replacing its contents with your local data.

## Testing

Tests live in `tests/` and run with pytest. CI runs them on every push via `.github/workflows/tests.yml`.

Install test dependencies (keep separate from `requirements.txt`):

```bash
pip install -r requirements-dev.txt
```

Run tests locally:

```bash
source venv/bin/activate && pytest --headless
```

An HTML report is generated at `test-reports/report.html` after each run (gitignored).

### Test structure

- `tests/conftest.py` — shared fixtures, including the `app` fixture that provides the Dash app to `dash_duo`
- `tests/test_<module>.py` — one test file per app module or page

### What to test

| Type | Tool | What it covers |
|---|---|---|
| Unit | pytest | Callback logic, data transforms, DB query functions |
| Integration | `dash_duo` | Layout renders, component interactions, callback outputs in browser |
| Accessibility | `dash_duo` + `execute_script` | `lang` attribute, ARIA roles on dynamic content |

### Conventions

- Use `dash_duo` fixtures for anything that requires a browser. Use plain pytest for pure Python logic.
- Each `dash_duo` test calls `dash_duo.start_server(app)` as its first line.
- Use `dash_duo.wait_for_element()` and `dash_duo.wait_for_text_to_equal()` — never `time.sleep()`.
- Test file names mirror the module they test: `pages/analysis.py` → `tests/test_analysis.py`.

## Running the app

```bash
source venv/bin/activate
python app.py          # dev server at http://localhost:8050 (debug=True, dev_tools_ui=False)
```

`dev_tools_ui=False` suppresses Dash's debug panel button, which has no accessible label and violates WCAG 2.1 AA. Hot reload and error catching remain active.

For production:

```bash
gunicorn app:server
```

Gunicorn reads its settings from [gunicorn.conf.py](gunicorn.conf.py) automatically: 3 worker processes with 4 threads each (`gthread`) and a 120-second timeout, so a slow data-chat answer doesn't block other visitors. Override with `WEB_CONCURRENCY`, `GUNICORN_THREADS` and `GUNICORN_TIMEOUT`. The listen address is gunicorn's default (`127.0.0.1:8000`, or `0.0.0.0:$PORT` when `PORT` is set); pass `-b` to change it.

## Analytics

Google Analytics runs only on the production Render deploy (`RENDER=true`, `RENDER_GIT_BRANCH=main`, and `GA_MEASUREMENT_ID` set); see [components/analytics.py](components/analytics.py). Page views between Dash pages are counted by GA4's enhanced measurement ("page changes based on browser history events").

[assets/analytics_events.js](assets/analytics_events.js) adds these custom events. They are no-ops whenever the tag is off, and never include chat text or personal data:

| Event | When | Parameters |
|---|---|---|
| `plot_created` | A new plot is drawn on the Analysis page (filter-only redraws of the same plot are not counted) | `dataset`, `plot_type` (`violin`/`heatmap`), `gene_count`, `gene` (violin only) |
| `data_export` | Download PNG or Download CSV is clicked | `file_type` (`png`/`csv`) plus the `plot_created` parameters |
| `chat_question` | A non-empty question is sent in the home-page chat | none |

To add an event, call `window.datahubTrack("event_name", {param: value})` from the page's JavaScript.

**With a Tag Manager ID (`GTM-`)** events are pushed to `dataLayer`, so the container must forward them to GA4:
1. Variables: add a Data Layer Variable for each parameter (`dataset`, `plot_type`, `gene_count`, `gene`, `file_type`).
2. Trigger: Custom Event, event name `plot_created|data_export|chat_question`, "Use regex matching" ticked.
3. Tag: Google Analytics: GA4 Event, event name `{{Event}}`, an event parameter for each variable, fired by that trigger.
4. Publish the container.

**With a GA4 ID (`G-`)** events go straight to GA4 with `gtag("event", ...)`.

Either way, register each parameter as an event-scoped custom dimension in GA4 (Admin → Custom definitions) to use it in reports.

## MCP server

[mcp_server/server.py](mcp_server/server.py) serves the DataHub's data tools over the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), so other AI tools (Claude, ChatGPT, Cursor, VS Code and others) can query the data by connecting to a URL. It uses the official MCP Python SDK (`mcp`, version 2) with the Streamable HTTP transport.

**One set of tools.** The tools are defined once in [db/datahub_tools.py](db/datahub_tools.py): each has a name, a description for the model, a JSON Schema for its arguments and the function that runs it. The website's data chat ([components/chat_assistant.py](components/chat_assistant.py)) turns them into OpenAI tools; the MCP server serves them as MCP tools. Add or change a tool there, not in either caller. `datahub_tools.run_tool()` validates arguments against the schema and returns errors as results the model can correct.

| MCP feature | What the server offers |
|---|---|
| Tools | `list_field_values`, `find_datasets`, `describe_dataset`, `gene_expression_summary`, `analysis_link`. All read-only (annotated `readOnlyHint`). |
| Instructions | `datahub_tools.DATA_GUIDE`: what the fields mean, how to handle gene questions, and to always get links from `analysis_link`. The website adds the same text to its system prompt. |
| Resources | The dataset table and the About page's methodology, missing values, limitations and how-to-cite sections (`datahub://...`), read from `content/`. |

`analysis_link` returns full URLs to `DATAHUB_SITE_URL` from the MCP server, and relative `/analysis?...` links on the website.

**Run it locally** (it reads the same `DB_*` variables as the app):

```bash
source venv/bin/activate
python -m mcp_server          # http://127.0.0.1:8000/mcp, health check at /health
```

To point links at a local copy of the site, set `DATAHUB_SITE_URL=http://localhost:8050`. To try the tools by hand, run [MCP Inspector](https://github.com/modelcontextprotocol/inspector) (`npx @modelcontextprotocol/inspector`), choose the Streamable HTTP transport and connect to `http://127.0.0.1:8000/mcp`.

**Tests.** [tests/test_mcp_server.py](tests/test_mcp_server.py) connects the SDK's own `Client` to the server in-process, and [tests/test_datahub_tools.py](tests/test_datahub_tools.py) covers the shared definitions. Neither needs a database.

**Deploying on Render** (a second web service from this repository, pointed at the same database):

1. Create a read-only database user for it, so the public server can never change the data. In `psql` connected to the Render database as its owner:
   ```sql
   CREATE ROLE datahub_mcp LOGIN PASSWORD 'choose-a-password';
   GRANT CONNECT ON DATABASE render_database TO datahub_mcp;
   GRANT USAGE ON SCHEMA public TO datahub_mcp;
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO datahub_mcp;
   -- Tables recreated by etl/db_upload.sh (pg_restore --clean) keep the grant:
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO datahub_mcp;
   ```
   Replace `render_database` with the database name. `ALTER DEFAULT PRIVILEGES` applies to tables created by the role that runs it, so run it as the same user that runs `etl/db_upload.sh`. If a restore ever leaves the server without access, run the `GRANT SELECT ON ALL TABLES` line again.
2. Create a Render web service from this repository:
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn mcp_server.server:app --host 0.0.0.0 --port $PORT`
   - Health check path: `/health`
3. Set its environment variables: the `DB_*` variables with the read-only user, and `MCP_ALLOWED_HOSTS` set to the service's host name (e.g. `rrc-datahub-mcp.onrender.com`, plus any custom domain). Without `MCP_ALLOWED_HOSTS` the server accepts any `Host` header and logs a warning at startup.
4. Connect an MCP client to `https://<service host>/mcp` to check it.

The server is stateless (`stateless_http=True`) with JSON responses, so it can run several instances without sticky sessions. It has no sign-in and no rate limit yet; the data is public and each AI tool's users pay for their own model, so add those only if usage calls for it.

## Linting (MegaLinter)

CI runs MegaLinter on every push via `.github/workflows/mega-linter.yml`. Only the `PYTHON` linter family is enabled (pylint + ruff). Pylint errors **will** fail the build.

To run MegaLinter locally (matches CI exactly):

```bash
rm -rf megalinter-reports && docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$(pwd)":/tmp/lint \
  oxsecurity/megalinter:v9
```

Always remove `megalinter-reports/` before running — MegaLinter appends to existing logs rather than replacing them, so stale errors from previous runs will appear in the new report.

Reports are written to `megalinter-reports/` (gitignored).

Configuration lives in [.mega-linter.yml](.mega-linter.yml).

## Code style

- Follow the team [Coding Guidelines](https://docs.google.com/document/d/1h1hxQGrqnQqo1pAxrrtX1OtjHddRTqtgsgDFSXOQpzk/edit?usp=sharing).
- Meaningful variable and function names; no single-letter names outside loop indices.
- Each file should have a header comment describing its purpose.
- Each function should have a docstring.
- Inline comments explain *why*, not *what*.

## Accessibility (ADA Title II / WCAG 2.1 AA)

ADA Title II requires public-sector websites to meet WCAG 2.1 AA. All pages and components must comply.

### Automated checking

[pa11y-ci](https://github.com/pa11y/pa11y-ci) runs against the live app on every push via `.github/workflows/accessibility.yml`. Zero violations are required for the build to pass. To run locally:

pa11y-ci requires the Node.js lts version. Make sure it is installed with the following commands:

**macOS** — use [nvm](https://github.com/nvm-sh/nvm).

```bash
# install nvm if needed: https://github.com/nvm-sh/nvm#installing-and-updating
nvm install --lts
nvm use --lts
```

**Windows** — use [nvm-windows](https://github.com/coreybutler/nvm-windows):

```powershell
# install nvm-windows first: https://github.com/coreybutler/nvm-windows#installation--upgrades
nvm install lts
nvm use lts
```

Then run the checker:

**macOS**
```bash
# In one terminal — start the app
source venv/bin/activate && python app.py
```
```bash
# In another terminal — run the checker
npm install
npm run a11y
```

**Windows** (PowerShell)
```powershell
# In one terminal — start the app
venv\Scripts\Activate.ps1
python app.py

# In another terminal — run the checker
npm install
npm run a11y
```

Configuration is in [.pa11yci](.pa11yci).

During development, also run [axe DevTools](https://www.deque.com/axe/devtools/) in the browser to catch issues before push.

### Dash-specific conventions

**Text alternatives**
- Every `dcc.Graph` must have a descriptive `aria-label` and a `config={"displayModeBar": False}` caption or `html.Figcaption` sibling explaining the data.
- Images embedded via `html.Img` must have a meaningful `alt` attribute. Decorative images must use `alt=""`.

**Forms and inputs**
- Every `dcc.Input`, `dcc.Dropdown`, `dcc.Slider`, etc. must have an associated `html.Label` using `htmlFor` pointing to the input's `id`.
- Never rely on `placeholder` text alone as a label.

**Heading hierarchy**
- Use exactly one `html.H1` per page. Follow with `H2`, `H3`, etc. in order — do not skip levels.

**Color and contrast**
- Normal text must meet a 4.5:1 contrast ratio against its background (WCAG AA).
- Large text (≥18pt or ≥14pt bold) must meet 3:1.
- Never convey information by color alone — pair color with a label, pattern, or icon.
- Use colorblind-safe palettes for Plotly figures (e.g., `px.colors.qualitative.Safe`).

**Keyboard navigation**
- All interactive components must be reachable and operable via keyboard alone.
- Every focusable element must have a visible focus indicator. Never use `outline: none` without a custom replacement.
- Modals and dialogs must trap focus while open and return focus on close.

**Language**
- The `<html lang="en">` attribute is set via `app.index_string`, built by `build_index_string()` in `components/analytics.py`. Do not change that template without preserving `lang="en"`.

**Dynamic content (Dash callbacks)**
- Callback updates that change visible content must be announced to screen readers. Wrap status messages in an element with `role="status"` (polite) or `role="alert"` (assertive). Dash does not do this automatically.

**Skip navigation**
- Include a "Skip to main content" link as the first focusable element on every page, linking to the `id` of the main content container.

## Git conventions

This project uses a Gitflow-inspired model combined with elements of GitHub Flow. Active branches are `main`, `develop`, `feature/*`, `release/*`, and `hotfix/*`.

### Branch overview

| Branch | Branches from | Merges into | Purpose |
|---|---|---|---|
| `main` | — | — | Stable, released code. Protected; requires two reviewers. |
| `develop` | `main` | — | Integration branch for completed features. Protected; requires one reviewer. |
| `feature/*` | `develop` | `develop` (via PR) | One feature or fix per branch. |
| `release/*` | `develop` | `main` (via PR) + `develop` (via PR) | Release stabilization; bug fixes only. |
| `hotfix/*` | `main` | `main` (via PR) + `develop` (via PR) | Urgent fix to released code that can't wait for the next release. |

### Rules for each branch type

**`feature/*`**
- Branch from `develop`.
- Name as `feature/<short-description>`, e.g. `feature/add-ada-automation`.
- Merge back to `develop` via pull request. MegaLinter and all CI checks must pass before merge.

**`release/*`**
- Branch from `develop` when a release is ready to stabilize.
- Name as `release/<version>`, e.g. `release/v0.1.0`.
- Only bug fixes may be committed directly to a release branch — no new features.
- Merge to `main` via pull request (two reviewers required).
- After merging to `main`, open a second pull request from the same `release/vX.Y.Z` branch into `develop` (one reviewer required). `develop`'s ruleset requires an approval, so it can't be merged from the terminal. If the PR shows conflicts, merge `develop` into the release branch, resolve them there, and push.

**`hotfix/*`**
- Branch from `main` when released code has a bug that can't wait for the next release:
  ```bash
  git fetch origin
  git checkout -b hotfix/<short-description> origin/main
  ```
- Name as `hotfix/<short-description>`, e.g. `hotfix/speed-up-gene-search`.
- Fix only that bug — no new features. Add an entry to `AGENTS_CHANGELOG.md` as usual.
- Merge to `main` via pull request (two reviewers required). MegaLinter and all CI checks must pass before merge.
- After merging to `main`, open a second pull request from the same `hotfix/<short-description>` branch into `develop` (one reviewer required) so the fix isn't lost from the next release. `develop`'s ruleset requires an approval, so it can't be merged from the terminal. If the PR shows conflicts, merge `develop` into the hotfix branch, resolve them there, and push.
- If a `release/*` branch is open at the time, open that second pull request into the release branch instead of `develop`; the release carries the fix into `develop` when it merges back.
- If the fix includes a database migration, run `alembic upgrade head` on each database after deploying.

### Branch naming rules

Branch names must be **lowercase with dashes**. The `feature/`, `release/` and `hotfix/` prefixes are required for those types.

Good: `feature/add-plotly-graph`, `feature/fix-pyright-imports`, `release/v0.1.0`, `hotfix/speed-up-gene-search`  
Bad: `DASH-BUILD-V1`, `feature/MyFeature`, `fix1`, `add-plotly-graph` (missing prefix)

## Pull requests

Use the PR template at [.github/pull_request_template.md](.github/pull_request_template.md). All MegaLinter checks must pass before merge. PRs into `develop` (feature, and release or hotfix merge-backs) require one reviewer; PRs into `main` (release and hotfix) require two.
