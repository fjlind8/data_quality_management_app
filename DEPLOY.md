# Deploy

Workspace: https://your-workspace.cloud.databricks.com
CLI profile: `your-profile-name`
App name: `data-quality-management`
App URL: https://data-quality-management-<workspace-id>.aws.databricksapps.com

## What's deployed

- **Frontend**: single `frontend/dist/index.html` — Preact + Tailwind via CDN, no build step.
- **Backend**: FastAPI on port 8000, deps in `requirements.txt`. Lakebase via psycopg pool with OAuth token refresh; UC reads/writes via the SQL Statements API.
- **Bundle**: `databricks.yml` orchestrates sync, app create, and resource attach (Lakebase `dqm-app-lb` + warehouse `<warehouse-id>`).
- **App env**: injected via `app.yaml` (generated from `app.yaml.template` by `scripts/render_app_yaml.sh`). `app.yaml` is gitignored, so `databricks.yml` force-includes it with `sync.include` — without that the app starts with no env and crashes on `UC_CATALOG is not set`.
- **Lakebase schema**: `app_dqm` (created out-of-band so the app SP gets DML rights only).
- **UC grants**: app SP has `USE CATALOG/SCHEMA`, `SELECT` on `events/customers/dq_quarantine`, `MODIFY` on `events/customers`.

## Redeploy after code changes

```bash
cd /Users/eric.lind/data-quality-management
export DATABRICKS_TF_EXEC_PATH=$(which terraform)
export DATABRICKS_TF_VERSION=$(terraform version -json | python3 -c 'import sys,json;print(json.load(sys.stdin)["terraform_version"])')
set -a && source .env && set +a
databricks bundle deploy -p "$DATABRICKS_PROFILE"
databricks bundle run dqm -p "$DATABRICKS_PROFILE"
```

The two TF env vars work around a known issue where the CLI's bundled Terraform download is signed by an expired GPG key. **`DATABRICKS_TF_VERSION` must match the version of the `terraform` binary on PATH exactly** — the snippet above derives it dynamically so they can't drift. (Pinning a stale version, e.g. `1.15.2` against an installed `1.15.5`, makes deploy fail with a version-mismatch error.) Install with `brew install hashicorp/tap/terraform`.

## Tear down

```bash
export DATABRICKS_TF_EXEC_PATH=$(which terraform)
export DATABRICKS_TF_VERSION=$(terraform version -json | python3 -c 'import sys,json;print(json.load(sys.stdin)["terraform_version"])')
databricks bundle destroy -p your-profile-name
# Optional: remove Lakebase too
databricks api delete /api/2.0/database/instances/dqm-app-lb -p your-profile-name
```

## From-scratch bootstrap (per workspace)

Run in this exact order on a fresh workspace (or after blowing away Lakebase).
Validated end-to-end on a fresh workspace.

> **Important — leave `APP_SERVICE_PRINCIPAL_ID` and `APP_URL` blank in `.env`
> for the first deploy.** The jobs grant `CAN_MANAGE_RUN` to that SP, but the
> SP doesn't exist until the app is created. An *empty* value is tolerated
> (the grant is skipped); a *stale/wrong* value makes deploy fail with
> "Principal … does not exist". You fill them in at step 6 and redeploy.

```bash
source .env

# 0. The app attaches to an existing Lakebase instance — create it first.
#    (The bundle does NOT create it; it only references ${var.lakebase_instance}.)
databricks database create-database-instance dqm-app-lb --capacity CU_1 -p "$DATABRICKS_PROFILE"

# 1. Render app.yaml from the template using .env values
bash scripts/render_app_yaml.sh

# 2. Seed UC schema + source tables + 50 quarantine rows
bash scripts/seed_uc.sh
# 2b. REQUIRED: v2 migration — adds resolved/decision/original_row_json columns
#     and creates triage_decision_events + slack_outbox. The app's triage
#     endpoints 500 without this.
bash scripts/seed_uc_v2.sh

# 3. First deploy + run (with SP/URL still blank). This creates the app + its SP.
export DATABRICKS_TF_EXEC_PATH=$(which terraform)
export DATABRICKS_TF_VERSION=$(terraform version -json | python3 -c 'import sys,json;print(json.load(sys.stdin)["terraform_version"])')
databricks bundle deploy -p "$DATABRICKS_PROFILE"
databricks bundle run dqm -p "$DATABRICKS_PROFILE"

# 4. Grant the app SP UC privileges (auto-detects the SP; covers the v2 tables)
bash scripts/grant_uc.sh

# 5. Bootstrap Lakebase tables (requires psql; brew install libpq)
export PATH="/opt/homebrew/opt/libpq/bin:$PATH"
bash scripts/init_lakebase.sh

# 6. Backfill .env, then redeploy so the jobs get CAN_MANAGE_RUN on the SP:
#    APP_SERVICE_PRINCIPAL_ID = `databricks apps get data-quality-management -p $DATABRICKS_PROFILE --output json | jq -r .service_principal_client_id`
#    APP_URL                  = the URL printed by `bundle run`
source .env && databricks bundle deploy -p "$DATABRICKS_PROFILE"
```

Smoke test after step 6 (needs an OAuth token):
```bash
TOKEN=$(databricks auth token -p "$DATABRICKS_PROFILE" | jq -r .access_token)
curl -s -H "Authorization: Bearer $TOKEN" "$APP_URL/api/triage/queue" | head -c 200
```

## App logs

```bash
databricks apps logs data-quality-management -p your-profile-name
```

Or in browser: append `/logz` to the app URL.

## Known constraints

- The `.gitignore` has `!frontend/dist/` because DAB respects `.gitignore` by default and we *do* want `dist/` synced. `app.yaml` is also gitignored (it's generated), so it's force-synced via `sync.include` in `databricks.yml` instead.
- The Lakebase `app_dqm` schema is bootstrapped by you (a workspace admin), not the app — Apps SPs don't have CREATE on the default schema. Tables there are owned by your user; the SP gets DML grants.
- Granting the app SP `SELECT` on `system.information_schema.tables` (in `grant_uc.sh`) requires `MANAGE` on `system`, which a normal user lacks — those grants fail and are skipped (`|| true`). The table-listing feature degrades gracefully without them.
