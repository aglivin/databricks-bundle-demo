# Databricks bundle demo: change one line, follow it

A small demo shop with sample data. One Databricks job loads orders, cleans them and makes a report
every day at 06:00 (Europe/Vienna). We change one line, so that it starts at 05:00, and follow that
line through VS Code, the terminal, GitHub and Databricks.

All data is sample data: the table `samples.tpch.orders` that Databricks provides. There is no real
customer data here.

## What it shows

- A Declarative Automation Bundle (formerly known as Databricks Asset Bundles): one job in YAML with
  three tasks.
- Two targets: `dev` (your own copy, schedule paused) and `prod` (deployed from `main`).
- `validate --strict`, `plan` and `deploy`.
- GitHub Actions that log in with OIDC. No password and no token is stored in GitHub. Only the
  workspace address is a masked secret, because the logs of a public repository are public.
- Terraform builds the SQL warehouse. The bundle finds it by its name.

| Path | Content |
|---|---|
| `databricks.yml` | Bundle name, variables, targets |
| `resources/daily_orders.job.yml` | The job. Line 6 is the schedule |
| `src/` | Two notebooks and one SQL file |
| `.github/workflows/dev.yml` | Pull request: validate, plan, deploy to dev, run |
| `.github/workflows/prod.yml` | Push to `main`: validate, plan to a file, deploy that file |
| `platform/warehouse/` | Terraform for one SQL warehouse |
| `platform/azure-example/` | Azure network and workspace. An example, not run in the video |

This demo can run with one workspace and two targets. Teams usually use two workspaces.

## What you need

- A Databricks workspace with Unity Catalog and serverless compute for jobs.
- Databricks CLI 1.34.0, Terraform 1.5 or newer, Git, and a GitHub account.
- GitHub CLI (`gh`) for the repository ids, and `uv` for the tests.
- An account admin, once, for the service principals and the federation policies.

Type the commands in PowerShell 7 or in a macOS or WSL terminal: they are the same. Only setting a
variable is different, so those steps have one block for each. Replace every `<...>` with your own
value.

## Cost

The job and the SQL warehouse cost money (or trial credits). The warehouse stops after 10 minutes
without work. The `prod` job has an active schedule: it runs every day until you delete it. When you
are done, go to [Delete everything](#delete-everything).

To pause it, set the variable `PROD_SCHEDULE` to `PAUSED` in the GitHub environment `prod`. The next
deployment to prod uses it. Without the variable, the schedule is on.

## Set up

### 1. Your copy of the repository

Create an empty repository named `databricks-bundle-demo` in your GitHub account. Before the first
push, turn GitHub Actions off (Settings, Actions, General, Disable actions). Then push your copy:

```bash
git clone https://github.com/<owner>/databricks-bundle-demo.git
cd databricks-bundle-demo
git remote set-url origin https://github.com/<your-account>/databricks-bundle-demo.git
git push -u origin main
```

Here `<owner>` is the account you copy from.

### 2. Log in

The workspace address comes from the profile, not from the code.

```bash
databricks auth login --host <your-workspace-url> --profile demo
```

Then choose this profile for the open terminal. macOS or WSL:

```bash
export DATABRICKS_CONFIG_PROFILE=demo
```

PowerShell 7:

```powershell
$env:DATABRICKS_CONFIG_PROFILE = "demo"
```

### 3. Catalogs and schemas

Run in the SQL editor:

```sql
CREATE CATALOG IF NOT EXISTS shop_dev;
CREATE SCHEMA IF NOT EXISTS shop_dev.sales;
CREATE CATALOG IF NOT EXISTS shop_prod;
CREATE SCHEMA IF NOT EXISTS shop_prod.sales;
```

If your metastore has no default storage location, add `MANAGED LOCATION '<storage-path>'` to each
`CREATE CATALOG` statement.

### 4. Warehouse

```bash
terraform -chdir=platform/warehouse init
terraform -chdir=platform/warehouse apply
```

### 5. Two service principals

Create two service principals, so that a pull request can never touch production. As account admin,
open the account console, User management, Service principals, Add service principal. Then add each
one to the workspace and give it the entitlements "Workspace access" and "Databricks SQL access": without them, `bundle validate`
stops with a 403 error. The page of a principal shows its application (client) id. Its numeric id is
the `id` in this list (the account profile is described in step 7):

```bash
databricks account service-principals list --profile account
```

| Name | Used by | Rights |
|---|---|---|
| `demo-shop-ci-dev` | `dev.yml` | `shop_dev`, CAN USE on the warehouse, its own workspace folder |
| `demo-shop-ci-prod` | `prod.yml` | `shop_prod`, CAN USE on the warehouse, CAN MANAGE on `/Workspace/demo-shop` |

Create the folder `/Workspace/demo-shop` first. The dev principal uses its own home folder and needs
no extra folder right. Set the warehouse and folder permissions in the workspace UI.

Grants, with the application (client) id of each principal:

```sql
GRANT USE CATALOG ON CATALOG shop_dev TO `<dev-application-id>`;
GRANT USE SCHEMA, CREATE TABLE, SELECT, MODIFY ON SCHEMA shop_dev.sales TO `<dev-application-id>`;

GRANT USE CATALOG ON CATALOG shop_prod TO `<prod-application-id>`;
GRANT USE SCHEMA, CREATE TABLE, SELECT, MODIFY ON SCHEMA shop_prod.sales TO `<prod-application-id>`;
```

Your laptop and the dev principal write the same tables in `shop_dev.sales`. The job overwrites
them, and the identity that wrote first owns them. Unity Catalog can refuse an overwrite by the
other one. CI creates the tables first, so your user also needs to read, change and manage them:

```sql
GRANT MANAGE ON SCHEMA shop_dev.sales TO `<dev-application-id>`;
GRANT USE CATALOG ON CATALOG shop_dev TO `<your-user-name>`;
GRANT USE SCHEMA, CREATE TABLE ON SCHEMA shop_dev.sales TO `<your-user-name>`;
GRANT SELECT, MODIFY, MANAGE ON SCHEMA shop_dev.sales TO `<your-user-name>`;
```

If this is not enough, give CI its own place. A separate CI schema needs a new bundle variable for
the schema name. Without a code change, use a separate catalog `shop_ci` with a schema `sales`, and
set `BUNDLE_VAR_catalog: shop_ci` in `dev.yml`.

### 6. GitHub settings

Keep this order. Actions is still off and your copy is pushed (step 1).

1. Actions, General, Workflow permissions: read repository contents only.
2. Actions, General: require approval for all external contributors. The `dev` workflow also skips
   pull requests from forks.
3. Create the environments `dev` and `prod`.
4. Environment `prod`: under "Deployment branches and tags" choose selected branches, and add only
   `main`.
5. In each environment, add the secret `DATABRICKS_HOST` (the workspace address) and the variable
   `DATABRICKS_CLIENT_ID` (the client id of the matching principal). The address is a secret only so
   that GitHub masks it in the public logs.
6. Add a ruleset on `main`: require a pull request with 0 required approvals, block force pushes.

Then read the ids and create the federation policies (step 7), and turn Actions on (step 8).

### 7. Federation policies

As account admin, create one policy on each principal. The subject of a repository created after
15 July 2026 contains the numeric ids of the owner and the repository. Read them with:

```bash
gh api repos/<your-account>/databricks-bundle-demo --jq '.owner.id, .id'
```

Account commands need their own login:

```bash
databricks auth login --host <account-console-url> --account-id <databricks-account-id> --profile account
```

```bash
databricks account service-principal-federation-policy create <dev-principal-numeric-id> --profile account --json '{
  "oidc_policy": {
    "issuer": "https://token.actions.githubusercontent.com",
    "audiences": ["<databricks-account-id>"],
    "subject": "repo:<owner>@<owner-id>/databricks-bundle-demo@<repository-id>:environment:dev"
  }
}'
```

Repeat for the prod principal with `<prod-principal-numeric-id>` and `:environment:prod`.

An older repository that did not opt in to the new format has the subject
`repo:<owner>/<repository>:environment:dev`. Databricks compares the subject exactly. See
[GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc) and
[Databricks: GitHub Actions federation](https://docs.databricks.com/aws/en/dev-tools/auth/provider-github).

### 8. Turn Actions on

Turn Actions on only after the environments and the federation policies exist. Turning them on does
not run `prod.yml` for the earlier push. Its first run happens with your first merge to `main`: open
and merge a small pull request, for example a change in this file. This creates the real job at
06:00.

Then create your own dev copy from your laptop, on `main` with 06:00. Without it, the first plan in
the demo shows a new job instead of one changed line:

```bash
git switch main
git pull
databricks bundle deploy -t dev
```

## Repeat the demo

Look at the project:

```bash
databricks --version
cd databricks-bundle-demo
code .
databricks bundle validate
```

Write `shedule` instead of `schedule` on line 5 of the job file. `validate` shows a warning and ends
without an error. With `--strict` it is an error. Then put the letter back.

```bash
databricks bundle validate
databricks bundle validate --strict
```

Make a branch. On line 6 of `resources/daily_orders.job.yml`, change `6` to `5`.

```bash
git switch -c earlier-start
databricks bundle validate --strict -t dev
databricks bundle plan -t dev
databricks bundle deploy -t dev
databricks bundle run daily_orders -t dev
git commit -am "Start daily_orders one hour earlier"
git push -u origin earlier-start
```

Open a pull request on GitHub. The `dev` workflow runs. Merge it. The `prod` workflow runs these
commands, you do not type them:

```bash
databricks bundle validate --strict -t prod
databricks bundle plan -t prod -o json > plan.json
databricks bundle deploy -t prod --plan plan.json
```

Check that the warehouse did not change:

```bash
terraform -chdir=platform/warehouse plan
```

### With clicks

The same steps without a terminal. You need only one way. The Databricks steps follow the
documentation of January 2027 and were not run with this project yet.

| Step | Where | Click |
|---|---|---|
| Get the files | Databricks, Workspace | Create, Git folder, the address of your copy, Create Git folder |
| Make a branch | the Git window of the folder | Create Branch, `earlier-start`, Create |
| Change line 6 | `resources/daily_orders.job.yml` | type `5` instead of `6` |
| Deploy to dev | open `databricks.yml`, the Deployments icon | target `dev`, Deploy, read the check, Deploy |
| Run the copy | the same pane, Bundle resources | the play icon next to `daily_orders` |
| Save and send | the Git window | a message, Commit & Push |
| Ask the team | GitHub | Compare & pull request, Create pull request |
| Bring it to prod | GitHub | Squash and merge, or Merge pull request |
| Take it back | GitHub, the merged pull request | Revert, then merge the new pull request |

Databricks needs write access to your repository for the branch and for Commit & Push: see
[Connect your Git provider](https://docs.databricks.com/aws/en/repos/repos-setup). More about the
Deployments pane:
[Deploy bundles from the workspace](https://docs.databricks.com/aws/en/dev-tools/bundles/workspace-deploy).

### Ask a person before prod

On GitHub, open Settings, Environments, `prod`, and add Required reviewers. Then `prod.yml` waits
until one of them clicks Review deployments, and Approve and deploy. In a team, also turn on Prevent
self-review. On GitHub Free, Pro and Team this works only in public repositories. See the
[GitHub reference](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments).

### Do it again

Revert your merge on GitHub: open the merged pull request, click Revert, and merge the new pull
request. This brings dev (CI copy) and prod back to 06:00. It brings back the job, not the data: rows
that a wrong job has written stay as they are until you repair them. Then update your laptop copy and start a
new branch with a new name:

```bash
git switch main
git pull
databricks bundle deploy -t dev
git switch -c earlier-start-2
```

## Tests

```bash
uvx pytest tests
```

The tests use the Databricks CLI 1.34.0 from your path. Set `DATABRICKS_CLI` to use another binary.

## Delete everything

Turn GitHub Actions off first (Settings, Actions, General, Disable actions), so that no later push
deploys the jobs again.

1. Delete the jobs. Run this on the branch `main`:

```bash
databricks bundle destroy -t prod
databricks bundle destroy -t dev
```

   The second command deletes your own dev copy. The dev copy that GitHub made belongs to the
   dev service principal: delete it in Jobs & Pipelines. The `prod` job belongs to the prod service
   principal. If the first command is refused, delete that job as a workspace admin in
   Jobs & Pipelines too. Then look at the list: no `daily_orders` may be left.
2. Delete the warehouse:

```bash
terraform -chdir=platform/warehouse destroy
```

3. Delete the catalogs `shop_dev` and `shop_prod`, both service principals and their federation
   policies.
4. Check your billing page one day later: the cost of the last runs appears with a delay.

## Azure example

`platform/azure-example/` shows how Terraform can build the network and the workspace on Azure. It
is an example, not run in the video. It costs money if you apply it. It needs `az login` and your
subscription id. macOS or WSL:

```bash
export ARM_SUBSCRIPTION_ID=<your-subscription-id>
```

PowerShell 7:

```powershell
$env:ARM_SUBSCRIPTION_ID = "<your-subscription-id>"
```

Then in both:

```bash
terraform -chdir=platform/azure-example init
terraform -chdir=platform/azure-example plan
```

## License

MIT. See [LICENSE](LICENSE).
