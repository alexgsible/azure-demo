# Azure self-service platform (Terraform)

Dev teams describe what they need in `teams/<team>/dev.json`. The platform
team owns the modules and the schema.

| Folder | Owner | Purpose |
|---|---|---|
| `bootstrap/` | Platform | State storage, GitHub identities, budget (run once) |
| `modules/` | Platform | Reusable building blocks |
| `schemas/` | Platform | The contract |
| `platform/` | Platform | Reads a team's JSON and calls the modules |
| `teams/` | Dev teams | Requests |
| `apps/` | Dev teams | Function code, database tables and web apps, by team |

## What a team can request

| JSON key | Creates | Connects to |
|---|---|---|
| `storage_accounts` | Storage account and containers | |
| `databases` | Azure SQL database on the free offer | |
| `function_apps` | Function app, identity, monitoring | `uses`: storage accounts and databases it may read and write. `on_upload`: a container whose new CSVs start it |
| `web_apps` | Static Web App for a front end such as React | `api`: the function app its pages may call |

A function finds its resources through app settings named after them, such as
`STORAGE_NFLDATA_URL`, `SQL_STATS_SERVER` and `SQL_STATS_DATABASE`.

The web app has no access to storage or SQL. Its code runs in the visitor's
browser, so it goes through the function app instead.

## Loading player stats

Upload a `stats_player_week_<season>.csv` file to the `raw` container. Event Grid
puts a message on a queue, and the function loads the file into `player_stats`.
Uploading a newer copy updates the same rows. A file that fails 5 times leaves
its message on the queue `uploads-processor-poison`.

Data from [nflverse](https://github.com/nflverse/nflverse-data), licensed under
CC BY 4.0. Loaded into a database without changing the values.

## The web pages

`apps/football/frontend` is a React site that reads four endpoints of the
function app: `/api/filters`, `/api/players`, `/api/players/{player_id}` and
`/api/projections`.
The pipeline builds it with the function app's address and publishes it.

`/projections/` projects each player's fantasy points against a chosen opponent:

1. Average the player's last 8 games.
2. Average what the opponent allowed to that position in its last 8 games. Only
   the top 2 scores per game count for RB and WR, and the top score for QB and TE.
3. Compare that with the average of all teams, and move the projection by a
   quarter of the difference. `MATCHUP_WEIGHT` in `stats_api.py` sets the share.

## Setup

You need Terraform 1.9+, the Azure CLI, and Owner on a personal subscription.

1. Run `terraform fmt -recursive`, then push this folder to a new GitHub repository.
   The first `apply` run will fail until steps 3-5 are done.
2. Find the OIDC subject prefix. New repositories use
   `repo:OWNER@OWNER_ID/REPO@REPO_ID`; older ones may use `repo:OWNER/REPO`.
   Check the repository's OIDC settings. The IDs are also returned by
   `https://api.github.com/repos/OWNER/REPO` (`id` and `owner.id`; public repos).
3. Bootstrap:

       az login
       cd bootstrap
       cp terraform.tfvars.example terraform.tfvars   # then edit it
       terraform init
       terraform apply

4. Add each value from the `github_variables` output as a repository
   **variable** (Settings > Secrets and variables > Actions > Variables).
5. Create a GitHub **environment** named `dev`, limit its deployment branches to
   `main`, and add yourself as a required reviewer.
6. Protect `main`, then open a pull request to see a plan. Merge to apply.
7. Commit the `.terraform.lock.hcl` files that `init` creates.

If the first run fails with a 403, wait a few minutes for role assignments to
take effect and re-run.

## Decisions to explain in the demo

- **Separate bootstrap:** the backend must exist before anything can use it.
- **No storage keys or client secrets:** managed identity and OIDC.
- **Two pipeline identities:** pull requests cannot change resources.
- **No SQL passwords:** only Microsoft Entra identities can sign in. The pipeline
  adds each function as a database user after apply.
- **Limited role granting:** the pipeline can only assign listed data roles.
- **Cost limits:** max instances, log cap, budget alert (alerts do not stop spend).

## Known limits

- The apply identity has Contributor on the whole subscription, because the
  platform creates resource groups. Use a dedicated subscription.
- The plan identity can read all blobs, including state.
- No private endpoints and one environment, by choice. The SQL firewall admits
  any Azure service, so access depends on identity alone.
- Removing a database from the JSON deletes it and its data.
- Functions can read and write rows but not create tables.
- The stats API is public and read-only. Add sign-in before serving anything private.
- The API reuses answers for 2 minutes and limits each visitor to 120 database
  queries a minute, per instance. Use API Management or Front Door in production.
- The database script only creates missing tables. Changing a column needs an
  `ALTER TABLE` in the same file.

## Cleanup

From `platform/`, with `ARM_SUBSCRIPTION_ID` set:

    cp backend.hcl.example backend.hcl   # fill in the state account name
    terraform init -backend-config=backend.hcl
    terraform destroy

This keeps the state storage and pipeline identities, so you can redeploy.
