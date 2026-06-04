# data-quality-management

Databricks Asset Bundle for a **data quality triage + metadata change-request app**. Stewards review rows quarantined by Lakeflow Declarative Pipeline expectations, then **correct**, **reject**, or **escalate** them. Decisions are written to a Delta event log; a dispatcher job fans them out to UC writes, Slack, and email.

```
┌──────────────────────┐    ┌───────────────────────┐    ┌──────────────────────┐
│ FastAPI + React App  │───▶│ Lakebase Postgres     │    │ UC tables            │
│ (Databricks Apps)    │    │  - change requests    │    │  - events            │
│                      │    │  - triage decisions   │    │  - customers         │
└──────────┬───────────┘    └──────────┬────────────┘    │  - dq_quarantine     │
           │ writes triage events       │                │  - triage_decision   │
           ▼                            │                │    _events           │
┌──────────────────────┐                │                │  - slack_outbox      │
│ UC: triage_decision  │◀───────────────┘                └──────────┬───────────┘
│       _events        │                                            │
└──────────┬───────────┘                                            │
           │ scheduled                                              │
           ▼                                                        ▼
┌──────────────────────┐    ┌───────────────────────┐    ┌──────────────────────┐
│ Dispatcher Job       │───▶│ Escalation Email Job  │    │ Slack webhook        │
└──────────────────────┘    └───────────────────────┘    └──────────────────────┘
```

## What gets deployed

- **Databricks App** (`data-quality-management`) — FastAPI server + Preact/Tailwind frontend
- **Lakebase Postgres instance** (`dqm-app-lb` by default) — change-request + triage state
- **2 Jobs**: `dqm-triage-dispatcher` (hourly, applies decisions) + `dqm-escalation-email` (triggered per escalation)
- **UC schema** with `events`, `customers`, `dq_quarantine`, `triage_decision_events`, `slack_outbox` + ~50 seeded bad rows

## Prerequisites

- Databricks CLI ≥ 0.240 (`brew install databricks/tap/databricks`)
- A workspace where you can create Databricks Apps, Lakebase instances, jobs, and UC schemas
- `terraform` on `PATH` (`brew install hashicorp/tap/terraform`) — works around a CLI bundled-Terraform GPG issue
- `psql` for Lakebase bootstrap (`brew install libpq && export PATH="/opt/homebrew/opt/libpq/bin:$PATH"`)
- `jq` (`brew install jq`)

## Configure (one-time)

1. **Authenticate** to your workspace:
   ```bash
   databricks auth login <your-workspace-url> --profile <your-profile>
   ```

2. **Copy and fill in `.env`**:
   ```bash
   cp .env.example .env
   $EDITOR .env
   ```
   You need:
   | Variable | Where to find it |
   |---|---|
   | `DATABRICKS_PROFILE` | Whatever you used above |
   | `DATABRICKS_HOST` | Your workspace URL |
   | `UC_CATALOG` | Any UC catalog you can `CREATE SCHEMA` in (e.g. `main`) |
   | `UC_SCHEMA` | Suggested: `data_quality_management` |
   | `DBSQL_WAREHOUSE_ID` | Workspace → SQL Warehouses → pick one → copy ID from URL |
   | `LAKEBASE_INSTANCE` | A name for the new Postgres instance (default `dqm-app-lb`) |
   | `NOTIFICATION_EMAIL` | Your email — receives escalation notifications |
   | `APP_SERVICE_PRINCIPAL_ID` | **Leave empty for now**; populate after step 4 |
   | `APP_URL` | **Leave empty for now**; populate after step 4 |

3. **Render `app.yaml`** from the template:
   ```bash
   bash scripts/render_app_yaml.sh
   ```

## Install

```bash
# 1. Seed the UC schema, source tables, and 50 dirty quarantine rows
bash scripts/seed_uc.sh
bash scripts/seed_uc_v2.sh    # adds audit tables + resolution columns

# 2. Deploy the bundle (creates the App, Lakebase instance, and Jobs)
export DATABRICKS_TF_EXEC_PATH=$(which terraform) DATABRICKS_TF_VERSION=1.15.2
source .env
databricks bundle deploy -p "$DATABRICKS_PROFILE"
databricks bundle run dqm -p "$DATABRICKS_PROFILE"

# 3. Grab the App's service principal ID + URL and put them in .env
databricks apps get data-quality-management -p "$DATABRICKS_PROFILE" --output json \
  | jq '{sp_id: .service_principal_client_id, url: .url}'
# → paste into APP_SERVICE_PRINCIPAL_ID and APP_URL in .env

# 4. Re-deploy so the Jobs pick up the SP ID + app_url
source .env
databricks bundle deploy -p "$DATABRICKS_PROFILE"

# 5. Grant the App SP UC privileges (USE CATALOG/SCHEMA, SELECT, MODIFY)
bash scripts/grant_uc.sh

# 6. Bootstrap Lakebase tables and grant DML to the App SP
bash scripts/init_lakebase.sh
```

## Walkthrough

Open the app URL (printed by `databricks bundle deploy`). Two pages:

- **Business User** — submit a metadata change request (propose a new column comment with rationale). Saved to Lakebase `app_dqm.metadata_change_requests`.
- **Steward** — review quarantined rows. Pick one and choose:
  - **Correct** — type the fixed value; dispatcher will INSERT the corrected row into the source table.
  - **Reject** — drop the row; quarantine marked resolved.
  - **Escalate** — fires the email job and posts to Slack (if `SLACK_WEBHOOK_URL` is set on the dispatcher).

The dispatcher job runs hourly (`0 0 * * * UTC`). Trigger it manually for demos:
```bash
databricks bundle run dqm_dispatcher -p "$DATABRICKS_PROFILE"
```

## Teardown

```bash
source .env
export DATABRICKS_TF_EXEC_PATH=$(which terraform) DATABRICKS_TF_VERSION=1.15.2
databricks bundle destroy -p "$DATABRICKS_PROFILE"

# Lakebase instances aren't owned by the bundle — delete separately if desired:
databricks api delete "/api/2.0/database/instances/$LAKEBASE_INSTANCE" -p "$DATABRICKS_PROFILE"

# UC schema:
databricks api post /api/2.0/sql/statements -p "$DATABRICKS_PROFILE" --json "{
  \"warehouse_id\": \"$DBSQL_WAREHOUSE_ID\",
  \"statement\": \"DROP SCHEMA $UC_CATALOG.$UC_SCHEMA CASCADE\"
}"
```

## Troubleshooting

- **`bundle deploy` complains about Terraform GPG** — make sure `terraform` is on `PATH` and set `DATABRICKS_TF_EXEC_PATH=$(which terraform) DATABRICKS_TF_VERSION=1.15.2`.
- **Grant script can't find SP** — wait until `databricks bundle run dqm` finishes; the SP only exists after the App is created.
- **Lakebase script fails on `psql`** — `brew install libpq && export PATH="/opt/homebrew/opt/libpq/bin:$PATH"`.
- **App logs**: `databricks apps logs data-quality-management -p "$DATABRICKS_PROFILE"` or append `/logz` to the app URL.

## Repo layout

```
.
├── databricks.yml          # Bundle: app + 2 jobs + variables block
├── app.yaml.template       # Renders to app.yaml via scripts/render_app_yaml.sh
├── app.py                  # FastAPI entrypoint
├── server/                 # Backend (routes, UC client, Lakebase pool)
├── frontend/dist/          # Prebuilt Preact + Tailwind UI (no build step at deploy)
├── frontend/src/           # Source for the UI (rebuild → frontend/dist/)
├── pipelines/              # Dispatcher + escalation-email notebooks
├── scripts/                # seed / grant / init Lakebase / render app.yaml
└── .env.example            # Copy → .env, fill in 8 values
```
