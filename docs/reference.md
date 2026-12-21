# Reference

Flags, permissions, output fields and exit codes in full. For the short version, see the [README](../README.md).

## Setup

Run any script through `launch.sh`. It checks for Python 3.10 or later, creates a `.venv`, and installs `requirements.txt` on the first run.

```bash
./launch.sh count_aws_resources.py [args...]
```

To manage the environment yourself, run `pip install -r requirements.txt` and call the scripts with `python3`.

---

## AWS: `count_aws_resources.py`

### Auth
The script uses the ambient AWS credential chain (env vars, `~/.aws/credentials`, instance profile). To use a named profile, pass `--profile`, for example an AWS SSO profile from `~/.aws/config`. No credentials are hardcoded.

For an SSO profile, run `aws sso login --profile <name>` first to get a valid token.

### Usage
```bash
python count_aws_resources.py [--region us-east-1] [--skip-region eu-west-1 ...] \
    [--profile my-sso-profile] [--scan-profiles profile-a profile-b] \
    [--account-id 111111111111 222222222222 [--role-name MyRole]] [--all-accounts [--role-name MyRole]] \
    [--exclude-account 333333333333 ...] [--output-dir ./output] [--dry-run] [--verbose] \
    [--diagnostics] [--encoded-output]
```

- Omitting `--region` queries all enabled regions.
- S3 is global and queried once regardless of `--region`.
- The VM average from Cost Explorer follows `--region` and `--skip-region`. A region dropped as
  unreachable still counts there. Its instances still ran, and Cost Explorer can still see them.
- Omitting `--profile` uses the default credential chain (env vars, `~/.aws/credentials` default profile, instance profile).
- `--skip-region` excludes regions from the scan. There is no built-in skip list. A region is excluded
  only when you name it.
- `--verbose`/`-v` adds per-resource-type and per-region timing to stderr. The per-category progress
  lines print either way. This flag is AWS only. Azure and GCP have no equivalent.
- `--diagnostics` adds the heavier diagnostics bundle to the JSON. `--encoded-output` prints a gzip+base64
  copy of the JSON that you can copy and paste. See [Diagnostics](#diagnostics). Canaries run either way.

Before it scans an account, the script probes each candidate region once with `DescribeAvailabilityZones`,
using a short timeout and a single attempt. A region that fails at the transport level gets a warning and
is dropped from that account's scan. A region that returns an API error (for example `AccessDenied`) is
alive and stays in. Dropped regions are recorded under `accounts[].regions.unreachable`. If a network blip
drops a healthy region, the output shows it. The probe replaces the old hardcoded `me-south-1` exclusion,
which undercounted customers who had opted into that region.

Account selection (mutually exclusive):

| Flag | Behavior |
|---|---|
| *(none)* | scans the single account the base session (`--profile` or default credential chain) resolves to |
| `--scan-profiles P1 P2 ...` | scans each named AWS CLI profile independently, no role assumption |
| `--account-id ID1 ID2 ...` | assumes `--role-name` in each target account from the base session |
| `--all-accounts` | discovers every active account in the AWS Organization (via the base session) and assumes `--role-name` in each |

`--role-name` defaults to `OrganizationAccountAccessRole` and applies only to `--account-id`/`--all-accounts`.
The script scans the base session's own account with the base credentials directly. It doesn't assume a
role into itself. Organizations creates `OrganizationAccountAccessRole` only in *member* accounts. Assuming
it in the management account would fail with a misleading `AccessDenied` and leave that account out of the totals.

`--exclude-account ID [ID ...]` removes accounts from an org-wide or multi-account run. Excluded IDs are
recorded under `scope.excluded`. A count means little without the list of accounts it covers. The flag has
no effect with `--scan-profiles` (which selects profiles, not account IDs) or on a single-account run. In
those cases the script prints a warning.

### Minimum IAM permissions
Attach the `ReadOnlyAccess` AWS managed policy, or a custom policy with:

```json
{
  "Effect": "Allow",
  "Action": [
    "sts:GetCallerIdentity",
    "sts:AssumeRole",
    "organizations:ListAccounts",
    "ec2:DescribeRegions",
    "ec2:DescribeAvailabilityZones",
    "ec2:DescribeInstances",
    "ec2:DescribeImages",
    "ec2:DescribeVolumes",
    "lightsail:GetInstances",
    "lightsail:GetContainerServices",
    "sagemaker:ListNotebookInstances",
    "sagemaker:ListSpaces",
    "sagemaker:ListApps",
    "apprunner:ListServices",
    "eks:ListClusters",
    "eks:ListFargateProfiles",
    "ecs:ListClusters",
    "ecs:ListServices",
    "ecs:DescribeServices",
    "ecs:ListTasks",
    "ecs:DescribeTasks",
    "ecr:DescribeRepositories",
    "ecr:DescribeImages",
    "lambda:ListFunctions",
    "rds:DescribeDBInstances",
    "rds:DescribeDBClusters",
    "rds:DescribeGlobalClusters",
    "dynamodb:ListTables",
    "dynamodb:DescribeTable",
    "dynamodb:ListGlobalTables",
    "elasticache:DescribeCacheClusters",
    "elasticache:DescribeReplicationGroups",
    "memorydb:DescribeClusters",
    "es:ListDomainNames",
    "cassandra:Select",
    "timestream:DescribeEndpoints",
    "timestream:ListDatabases",
    "timestream-influxdb:ListDbClusters",
    "timestream-influxdb:ListDbInstances",
    "timestream-influxdb:ListDbInstancesForCluster",
    "redshift:DescribeClusters",
    "redshift-serverless:ListNamespaces",
    "elasticmapreduce:ListClusters",
    "emr-serverless:ListApplications",
    "s3:ListAllMyBuckets",
    "glacier:ListVaults",
    "backup:ListBackupVaults"
  ],
  "Resource": "*"
}
```

#### Optional: the measurement ladder

These permissions are optional. Without them, each AWS row is a point-in-time count of what exists. With
them, the script reports a 30-day average instead and names the method in the `Method` column. Grant them
if the customer agrees and a smoothed number is wanted:

```json
{
  "Effect": "Allow",
  "Action": [
    "ce:GetCostAndUsage",
    "config:DescribeConfigurationRecorders",
    "config:DescribeConfigurationRecorderStatus",
    "config:SelectResourceConfig",
    "config:ListDiscoveredResources",
    "config:GetResourceConfigHistory"
  ],
  "Resource": "*"
}
```

| Action | What it buys | If denied |
|---|---|---|
| `ce:GetCostAndUsage` | A 30-day average VM count from metered instance-hours | VM falls to Config, then to point-in-time |
| `config:Describe*` | Whether Config records each type, per region (the probe) | The Config rung is skipped |
| `config:SelectResourceConfig` | Creation times for what exists now | as above |
| `config:ListDiscoveredResources` | Deletion times for what has gone | as above |
| `config:GetResourceConfigHistory` | Creation time and configuration for deleted resources | Deleted resources are omitted, and `config_arrivals_dated` reports it |

A denied permission doesn't stop the run. Each rung probes before it measures, and the script skips an
unavailable instrument without a warning. The `Method` column shows which instrument answered. With none
of these granted, a run behaves as it did before the ladder existed.

Only the base session identity uses `sts:AssumeRole` and `organizations:ListAccounts`, and only with
`--account-id`/`--all-accounts`. The role assumed in each target account (`--role-name`, default
`OrganizationAccountAccessRole`) needs the rest of this policy, attached in that account. A plain
`--profile` or default-credentials run doesn't need `sts:AssumeRole`. When the base session's own account
is in scope (always the case with `--all-accounts`), the base identity scans it. That identity then needs
the counting permissions too.

Some counted resources use an IAM prefix that differs from the service name. When you hand-build this
policy, these are the usual cause of an unexpected `AccessDenied`:

| Counted resource | IAM prefix | Note |
|---|---|---|
| `docdb:cluster`, `neptune:db-cluster` | `rds:` | DocumentDB and Neptune authorize against the RDS control plane. `rds:DescribeDBClusters` covers all three engines. There are no `docdb:`/`neptune:` actions to add |
| `opensearch:domain` | `es:` | OpenSearch Service kept the legacy Elasticsearch prefix |
| `emr:cluster` | `elasticmapreduce:` | EMR Serverless is separate and does use `emr-serverless:` |
| `timestream:database` | `timestream:` | `DescribeEndpoints` is required as well as `ListDatabases`. The SDK runs endpoint discovery before each call, and the request fails without it |
| `timestream-influxdb:db-cluster`, `timestream-influxdb:db-instance` | `timestream-influxdb:` | Timestream for InfluxDB is a separate service with its own prefix. The `timestream:` actions above do not cover it |

`cassandra:Select` is a data-plane action. Listing keyspaces reads the `system_schema` tables, which needs
it. The script reads no customer rows.

### Output
- Stdout: totals table, plus a per-account table when more than one was scanned
- File: `aws_resource_counts.json` in `--output-dir`

The JSON shape is the same for single-account and multi-account runs. It matches the Azure script:

```
{
  "csp": "aws",
  "scope": {
    "mode":         "default" | "profiles" | "accounts" | "all-accounts",
    "role_name":    role assumed, or null when no role was used,
    "scanned":      account IDs included in these counts,
    "excluded":     account IDs removed via --exclude-account,
    "inaccessible": account IDs that could not be scanned
  },
  "script_version": hand-set release, plus the git SHA when run from a clone,
  "generated_at": ...,
  "diagnostics": { canaries, measures, and the --diagnostics bundle when asked for },
  "totals":   [ per-category counts summed across every scanned account ],
  "accounts": [ { "account_id", "regions": {scanned, skipped, unreachable}, "categories" } ]
}
```

A `breakdown` entry is `null` when a resource type could not be measured anywhere. `null` and `0` mean
different things. In `totals`, a type stays `null` only if it failed in *every* account. A failure in one
account then can't reduce a real count to a plausible-looking zero.

Exit codes:

- `0`: every targeted account was scanned.
- `2`: some accounts were skipped (role assumption failed, or the account errored). The counts are
  incomplete. The skipped accounts are named on stderr and listed under `scope.inaccessible`.
- `1`: nothing could be scanned.

Treat `2` as an undercount. A sizing that leaves out accounts without a warning is worse than one that fails.

---

## Azure: `count_azure_resources.py`

### Auth
The script uses `DefaultAzureCredential` from `azure-identity` (env vars, managed identity, Azure CLI, etc.).

### Prerequisites
Only needed when no scope flag is passed:
```bash
export AZURE_SUBSCRIPTION_ID=<your-subscription-id>
```

### Usage
```bash
python count_azure_resources.py [scope] [--exclude-subscription ID ...] \
    [--location eastus] [--output-dir ./output] [--dry-run] \
    [--diagnostics] [--encoded-output]
```

Scope flags, mutually exclusive:

| Flag | Scope |
|---|---|
| *(none)* | the single subscription in `AZURE_SUBSCRIPTION_ID` |
| `--all-subscriptions` | every enabled subscription the credential can see in the tenant |
| `--management-group MG_ID` | every enabled subscription under a management group, recursively |
| `--subscription ID [ID ...]` | one or more named subscriptions |

`--exclude-subscription ID [ID ...]` drops subscriptions from the set the scope flag resolves to. It works
with all four scope options. An exclusion that matches nothing prints a warning. The usual cause is a
mistyped GUID.

- Omitting `--location` queries all locations.
- The script uses Azure Resource Graph batch queries, with no per-resource-group iteration. The selected
  subscriptions go into one query per resource type, not one query per subscription. A large tenant
  costs about the same to scan as one subscription. Subscriptions are batched at 1000 per request, the
  Resource Graph maximum.
- Resource Graph resolves management-group scope itself. The script doesn't walk the hierarchy, and
  deeply nested management groups add no cost.

### Minimum IAM permissions
Assign both roles:
- `Reader`
- `Resource Graph Reader` (`Microsoft.ResourceGraph/resources/read`)

Assign them at the scope you intend to scan. For a single-subscription run, that is the subscription. For
`--all-subscriptions` and `--management-group`, it is the management group (or tenant root group). Roles
assigned at a management group inherit down to the subscriptions beneath it. One assignment at the tenant
root group covers a run across the tenant.

> **Resource Graph returns no error for a subscription you cannot read.** It returns no rows for it. A
> missing role assignment looks the same as an empty subscription. The script probes access before it
> counts. It prints a warning that names each subscription that returned no data, and records those IDs
> under `scope.inaccessible` in the JSON. If `inaccessible` is not empty, the sizing is not yet complete.
>
> Resource Graph can also truncate a result set without a continuation token. The script then prints a
> warning that names the affected table. A run that prints one has counts that are too low.

#### Counts from Resource Manager

Resource Graph does not index blob containers or Azure ML compute instances. The script lists them through
Azure Resource Manager (`management.azure.com`), with one call per storage account and one per ML workspace.
These calls use the same credential and need no extra role. Both are control-plane reads that `Reader`
covers. Storage firewalls and private endpoints apply only to the data plane and don't block them. On an
estate with thousands of storage accounts, this is the slowest part of an Azure run.

#### Measurement ladder: no extra permissions

Azure has no optional permission block. The history rung reads the Resource Graph `resourcechanges` table
under the same two roles. An identity that can produce a point-in-time count gets the smoothed count too.
The limits come from Azure itself. Change data is kept for 14 days, and only 5 of the 9 categories can be
rebuilt from it (see [The measurement ladder](#the-measurement-ladder)). Extra permissions change neither limit.

### Output
- Stdout: totals table, plus a per-subscription table when more than one was scanned
- File: `azure_resource_counts.json` in `--output-dir`

---

## GCP: `count_gcp_resources.py`

### Auth
The script uses Application Default Credentials (ADC) via `google-auth`. Run `gcloud auth application-default login` or set `GOOGLE_APPLICATION_CREDENTIALS`.

### Prerequisites
Set one of:
```bash
export GOOGLE_CLOUD_PROJECT=<your-project-id>
# or
gcloud config set project <your-project-id>
```

### Usage
```bash
python count_gcp_resources.py [--scope organizations/ORG_ID projects/OTHER ...] \
    [--exclude-project acme-dev 123456789012 ...] [--region us-central1] [--output-dir ./output] [--dry-run] \
    [--diagnostics] [--encoded-output]
```

- `--scope` accepts one or more of `projects/PROJECT_ID`, `folders/FOLDER_ID`, or `organizations/ORG_ID`.
  A folder or organization scope covers the projects underneath it in a single Cloud Asset Inventory call.
  There is no per-project iteration and no separate run per project. Several scopes are queried separately
  and combined. One run can count an organization plus a project outside it. Scopes may overlap (an
  organization and a folder or project inside it). An asset then counts once, from the first listed scope
  that holds it and was read. `assets_in_overlapping_scopes` reports how many repeats were skipped. A
  project scope given by ID is matched through the project lookup below. If that lookup fails, the run
  warns that it can't detect overlap with that scope.
- Omitting `--scope` falls back to the active project from `GOOGLE_CLOUD_PROJECT` or `gcloud config`.
- `--exclude-project` drops projects from the counts. It takes project IDs or project numbers, mixed freely.
- `--region` filters results post-fetch (Cloud Asset Inventory does not support server-side location filtering).

Results are attributed per project and shown by project ID. Each asset carries its project *number* in
`ancestors`. The number stays the key, in `account_id` and `scope.scanned`. Once per run, the script also
reads Cloud Asset Inventory's own Project asset (`cloudresourcemanager.googleapis.com/Project`) to map each
number to its project ID. Table headings read `acme-prod (482913756201)`, and the JSON carries the ID next
to the number. `roles/cloudasset.viewer` covers that lookup, and no Resource Manager role is needed. If the
lookup is refused, the run warns and shows numbers only. The counts don't change. A project deleted during
the smoothing window can't be looked up and stays a number.

Per-project attribution has these effects:

- Projects in scope that own nothing counted are listed under `scope.empty`. You can tell an empty
  project from one outside the scope.
- Exclusions are applied after fetching. `--exclude-project` reduces the counts but not the runtime.

### Minimum IAM permissions
- `roles/cloudasset.viewer`

Grant it at the level you intend to scan: on the project for a project-scoped run, or on the folder or
organization for `--scope folders/...` / `--scope organizations/...`. A project-level grant does not satisfy
an organization-scoped query. With several scopes, the role is needed on **each** of them. A scope the
caller can't read is reported under `scope.inaccessible`, and the run continues with the rest. Check that
field before you trust a multi-scope count.

If a scope fails for one category, only that scope's share is lost. The other scopes' counts stand.
Projects held only by the failed scope show that category as `null` (not measured) rather than 0. The
totals heading is marked `[incomplete: ...]`, and those projects' headings are marked `[not fully read]`.
A category is `null` in the totals only when every scope failed for it.

No Cloud Resource Manager role is required. Project IDs come from Cloud Asset Inventory itself (see the
attribution note under Usage).

#### Measurement ladder: no extra permissions

GCP has no optional permission block. The 30-day average makes the same `ListAssets` call as a
point-in-time count, with `read_time` set to a past instant. `roles/cloudasset.viewer` covers both. The
history costs API calls instead: about seven times as many, charged against the rate limit on the
consumer project (see below). For a scope large enough to hit that limit, `--no-smoothing` turns the
history off.

#### The project the calls are billed to

The role above is not the only requirement. Each Cloud Asset Inventory call is also charged to a
*consumer* project. For a service account, that is its own project. For user credentials, it is the ADC
quota project. These conditions apply to the consumer project, not to the scope being scanned:

- **The Cloud Asset API must be enabled in it** (`cloudasset.googleapis.com`). Enabling it needs
  `serviceusage.services.enable`, which `roles/cloudasset.viewer` does not include. Someone with that
  permission may need to run this once:
  ```bash
  gcloud services enable cloudasset.googleapis.com --project <consumer-project-id>
  ```
- **With user credentials** (`gcloud auth application-default login`, including Cloud Shell), the caller
  needs `roles/serviceusage.serviceUsageConsumer` on the quota project. `gcloud` sets the quota project to the
  configured project when it can. If it can't, set it yourself:
  ```bash
  gcloud auth application-default set-quota-project <consumer-project-id>
  ```
  A service-account key does not need this.

If either one is missing, every call fails. The run then reports every scope under `scope.inaccessible`
and prints no usable counts. The failure is reported, not shown as zeros.

The `ListAssets` rate limit is also charged to this project: 100 requests per minute when measured on
2026-09-22, plus 800 per minute per organization. A smoothed run makes about seven times the calls of a
`--no-smoothing` run. The script keeps that limit from ending a run. It asks for 1,000 assets per page,
the maximum, instead of the default 100. When it hits the limit, it backs off and retries for up to about
two minutes, from the page that was refused. Each retry is counted in the diagnostics as
`cai_quota_retries`. A category fails only if the limit stays exhausted for that whole time. It then fails
the same way as above. Runs that share one consumer project at the same time share its limit. Run large
scopes one after another, not side by side.

### Output
- Stdout: totals table, plus a per-project table when more than one project was found
- File: `gcp_resource_counts.json` in `--output-dir`

---

## Output format

The three scripts print the same stdout table:

```
Category             |  Count | Time Range | Method
---------------------|--------|------------|--------------
VM                   |    130 | 30d        | cost-explorer
VM Image             |     12 | 30d        | config
Serverless Container |      4 | mixed      | mixed
Bucket Storage       |     31 | now        | point-in-time
...
```

`Time Range` is the window a count covers. `Method` is the instrument that produced it. Both vary per
category and per account. The scripts probe for the best instrument available and fall back when it is
missing. `mixed` means the resource types inside that category were not all measured the same way. The
per-type detail is in the JSON under `provenance`.

### The measurement ladder

FortiCNAPP measures usage as a daily snapshot averaged over the month. The scripts try to report the same
average, not a single instant. The instrument that can do it depends on the cloud, the resource type, the
account and the permissions granted. The script picks it per *(resource type, account)*, not once per run,
and labels the result.

| Method | Window | What it is |
|---|---|---|
| `cost-explorer` | `30d` | AWS metered instance-hours ÷ 24, averaged. Counts running instances only. Stopped instances are counted on the disk line instead. Filtered to the scanned account (`LINKED_ACCOUNT`): a management account does not also count its members' usage |
| `config` | `30d` | AWS Config existence history: when each resource was created and deleted, averaged across the window |
| `cai-read-time` | `30d` | GCP Cloud Asset Inventory sampled at 7 instants and averaged |
| `resource-changes` | `14d` | Azure Resource Graph change feed, walked backwards from the present |
| `point-in-time` | `now` | A live enumeration of what exists at the moment of the run. Always available, and the fallback when no other method applies |
| `mixed` | `mixed` | The category's resource types did not all resolve the same way |

A point-in-time answer is a complete count of what exists at run time. It can't show how the estate
changed over the month. Some resource types always use it, because no historical instrument covers them.
For example, `ecs:standalone-task` and `ecr:image` have no AWS Config resource type.

Azure's window is 14 days, not 30. Resource Graph keeps change data for 14 days, and that can't be
widened. `resource-changes` is a lesser rung by design. A labelled 14-day average is still more useful
than an unlabelled snapshot. An Azure row and an AWS row in the same sizing cover different windows, and
the `Time Range` column shows which.

Azure also smooths fewer categories than the other clouds. A change record identifies a resource only by
type. Microsoft documents that Create and Delete records carry no properties. The change feed can
therefore replace only a count whose rule is "resources of these types". **VM** (filtered on power state,
joined against AVD session hosts) and **Non-OS Disk** (filtered on disk state, joined to stopped VMs)
stay point-in-time. The feed knows a disk went away, but not whether it was an OS disk. **Serverless
Function** stays point-in-time because it is `microsoft.web/sites` filtered on `kind`. The feed would
count each web app created or deleted as a function app. Until 2026-12-07 it was smoothed that way.
**Bucket Storage** stays point-in-time because its blob containers are listed through Resource Manager.
Resource Graph does not index them, and the change feed has no history for most of the row.

GCP samples instead of enumerating 30 times. `read_time` returns one instant per call. A literal daily
average would need 30 full enumerations of the organization. The scripts take 7 samples 5 days apart.
They span the 30 days and land on each day of the week once, including two weekend days, whichever day
the run starts. Workloads move with the day of the week. A *weekly* interval would put every sample on the
same weekday and bias the average. `--sample-every` overrides the interval and warns if the new one does
not cover the week evenly. `--no-smoothing` skips the window, which is much faster on a large organization.

Resource types are not in the stdout table, because the column was too wide. They are in the JSON under `resource_types`.

The three scripts can scan many accounts in one run: AWS with `--scan-profiles`/`--account-id`/
`--all-accounts`, Azure with `--all-subscriptions`/`--management-group`/`--subscription`, GCP with
`--scope organizations/ORG_ID` or `folders/FOLDER_ID`.

### Categories the scripts do not count

The customer supplies the counts for these FortiCNAPP billing categories. The scripts don't discover them:

| Category | Why it is not queryable |
|---|---|
| **Deployed Agent** | A count of agent installations, not a cloud-provisioned resource |
| **Developer** | A count of developers using the Code Security product |

Neither has a resource type on any CSP. Neither appears in the stdout table or the JSON. Send both values
with the script output.

The scripts see only what the cloud APIs report. Count on-prem hosts and on-prem container images separately.

### JSON: `scope`, `totals`, `accounts`

The three scripts write this shape for single-account and multi-account runs alike. A consumer doesn't
need to know how the script was invoked:

```json
{
  "csp": "azure",
  "scope": {
    "mode": "all-subscriptions",
    "management_group": null,
    "scanned": ["<sub-a>", "<sub-b>"],
    "excluded": ["<sub-c>"],
    "inaccessible": [],
    "partial_read": []
  },
  "script_version": "2026.09.17+abc1234",
  "generated_at": "2026-08-13T12:00:00+00:00",
  "diagnostics": { "canaries": [...], "canaries_failed": 0, "measures": {...} },
  "totals": [
    {
      "category": "VM", "count": 142,
      "time_range": "now", "method": "point-in-time",
      "resource_types": [...], "breakdown": {...}
    }
  ],
  "accounts": [
    {
      "account_id": "<sub-a>",
      "display_name": "prod",
      "categories": [
        {
          "category": "VM", "count": 100,
          "time_range": "now", "method": "point-in-time",
          "resource_types": [...], "breakdown": {...}
        }
      ]
    }
  ]
}
```

`totals` sums the scanned accounts. An `accounts[]` entry carries that account's own counts. A `breakdown`
value of `null` means "could not be measured", which is different from `0`. In `totals`, a type stays
`null` only if it failed in *every* account.

Where the three differ, inside the same shape:

| | `scope` extras | `accounts[]` extras | `account_id` holds |
|---|---|---|---|
| AWS | `role_name` | `regions`: `scanned`/`skipped`/`unreachable` | account ID |
| Azure | `management_group` | `display_name` | subscription ID |
| GCP | `requested`: the scopes passed to `--scope`; `empty`; `project_ids` (number → ID) | `project_id` (null if unresolved) | **project number** |

GCP's `scope.scanned` lists the project numbers discovered. Those differ from the scopes requested, which
go in the extra `requested` field. Assets with no project ancestor are grouped under `unattributed` and
counted, with a warning.

## Diagnostics

Each run writes a `diagnostics` block to the JSON. Most ways these counts go wrong produce a plausible
number, not an error: a filter that stops matching, a join that finds nothing, a scope that returns empty
instead of refusing.

### Canaries: always on, silent unless failing

Canaries are assertions checked on each run. A passing canary prints nothing. A failing one prints a
`CANARY FAIL [name]` line to stderr and is recorded with its observed value.

Canaries have no flag. An opt-in check gets switched on only by engineers who already suspect a problem.
That sample says little about how often filters break in real estates.

| Canary | Fails when |
|---|---|
| `resource_types_all_measured` | a resource type could not be measured anywhere. Its category is an undercount |
| `accounts_all_scanned` / `scopes_all_readable` / `subscriptions_all_readable` | something in scope could not be read at all |
| `subscriptions_read_whole` (Azure) | the credential holds no role granting read on the whole subscription (Reader or broader, at the subscription or above). The counts may cover only the resource groups it can see. Such subscriptions are listed in `scope.partial_read` and marked `[partial read access]` |
| `regions_all_reachable` (AWS) | a region failed the reachability probe and was dropped |
| `resource_graph_not_truncated` (Azure) | Resource Graph dropped rows with no continuation token |
| `change_reconstruction_consistent` (Azure) | walking the change feed back from the present went below zero for some resource type, and the smoothed counts have drifted. `change_reconstruction_negative_types` names the types |
| `power_state_readable_*` (Azure) | VM power state was unreadable. Stopped VMs count as running |
| `boot_disks_identified` (GCP) | the boot-disk scan failed. OS disks are counted in Non-OS Disk |
| `instance_status_readable` (GCP) | instance status was unreadable. Stopped instances count as running |
| `sql_replica_shape_readable` (GCP) | Cloud SQL read replicas could not be identified |
| `cloudfunctions_label_firing` (GCP) | functions and Cloud Run services both exist but the gen2 label matched nothing |
| `dynamodb_replicas_readable` (AWS) | a DynamoDB table listed in several regions could not be described. A global table among them counts once per replica region |
| `dynamodb_item_counts_readable` (AWS) | a DynamoDB table could not be described. It was counted without checking whether it is empty |
| `global_database_members_readable` (AWS) | `rds:DescribeGlobalClusters` was refused. The secondary clusters of an Aurora or Neptune global database each count as a database |
| `bigquery_dataset_locations_readable` (GCP) | a BigQuery dataset carried no location. Warehouses could not be split by location |
| `avd_session_host_exclusion_firing` (Azure) | AVD session hosts exist but matched no VM. Session hosts may be counted as VMs |
| `storage_containers_all_listed` (Azure) | a storage account's containers could not be listed. It was counted as 1 |
| `ml_computes_all_listed` (Azure) | an ML workspace's computes could not be listed. Its compute instances are missing |
| `nonos_disks_per_instance` (`nonos_disks_per_vm` on Azure) | there is roughly a disk per instance, which is what boot disks leaking into the count looks like |

A canary with too small a sample reports `skipped`, not `pass`. An unevaluated check must not look like a
clean one.

The disk-ratio canary counts running plus stopped instances in its denominator. A stopped instance leaves
the VM line, and its boot disk joins Non-OS Disk. In a mostly-stopped fleet, disks then outnumber VMs.
A test against running VMs alone would fire on correct numbers.

A disk-heavy estate also fires it on correct numbers: SQL or SAP VMs with several data disks, orphaned
disks left behind, Kubernetes persistent volumes. For that reason, the scripts on all three clouds report
`nonos_disk_reasons`. It classifies the disks with the same test the count uses:

- **Azure:** `data_disk_vm`, `data_disk_scale_set`, `data_disk_unattached`, `data_disk_other`,
  `os_disk_stopped_vm` and `os_disk_unowned` are counted, and `os_disk_excluded` is not.
- **AWS and GCP:** `boot_disk_stopped_instance`, `kubernetes_volume`, `data_disk_attached`,
  `unattached_from_snapshot` (AWS) or `unattached_from_image` (GCP), and `data_disk_unattached` are
  counted, and `boot_disk_excluded` is not. An unattached disk made from a snapshot or an image is most
  likely a boot disk left behind by a deleted instance. Kubernetes volumes are recognised by the tags (AWS)
  or description (GCP) their provisioner writes. A volume it misses lands under another counted reason.

The reasons describe the disks present at run time. The counted reasons sum to the point-in-time disk
figure. When the reported figure is a smoothed average, the two can differ by however much the estate
changed over the window. AWS makes one extra `DescribeVolumes` walk per region to classify, because the
count itself keeps no tags. If part of the breakdown can't be read (a refused call on AWS or Azure, or a
failed GCP boot-disk scan), the breakdown is `null`, not partial.

### Measures: always on

Measures are observations with no assertion attached. They let real runs check filters that a test
estate can't exercise.

- **General:** the stopped-instance fraction, how many Fargate services were reachable only through a
  capacity provider, Azure power-state buckets per table, and run duration.
- **Azure exclusions:** `avd_session_hosts` and `avd_vms_excluded` for the virtual desktop join.
  `sql_master_databases_excluded` for the SQL `master` database. `managed_db_copies_excluded` for the
  database copies the count-once rule removes (geo-replicas, read replicas, secondaries). Of those,
  `redis_linked_copies_excluded` are the second cache of a geo-replicated Redis pair.
- **Azure disks:** `os_disk_marker_disagreements` counts disks whose own `properties.osType` disagrees
  with the VM that owns them (a data disk carrying it, an OS disk lacking it). The count follows the VM.
- **Azure smoothing:** when a smoothed series goes below zero, `change_reconstruction_negative_types`
  counts the occurrences by resource type.
- **AWS databases:** `managed_db_copies_excluded`, by resource type, for the same count-once rule.
  `dynamodb_replicas_excluded` is the global-table replicas that rule removed.
  `dynamodb_replicas_unreadable` is the tables it could not check.
- **AWS empty DynamoDB tables:** empty tables are not counted. The script describes each table, one call
  per table, on both rungs (on the Config rung, each table that still exists).
  `dynamodb_tables_empty_excluded` is how many were dropped, against `dynamodb_item_counts_read`.
  `dynamodb_item_counts_unread` is how many were counted because their item count could not be read. The
  item count is always read live, never from Config. Config's configuration item records it at the last
  configuration change. AWS refreshes the live figure about every six hours. A table created in that time
  can still read as empty.
- **GCP:** `project_ids_resolved` and `project_ids_unresolved`. `bigquery_datasets_seen` against
  `bigquery_warehouses_counted`, the datasets-per-warehouse figure behind the warehouse unit.
  `bigquery_hidden_datasets_seen` shows whether Cloud Asset Inventory returns `_`-prefixed datasets.
  `functions_listed_under_both_types` counts gen1 Cloud Functions that the v2 asset type also listed.
  Those are counted once.

Azure also checks, per subscription, that the credential can read all of it. Resource Graph returns what
the caller may see and doesn't flag a partial answer. A login with Reader on one resource group looks like
a small, complete subscription. The run lists the caller's own role assignments at each subscription (at
that scope and above, following group membership; `Reader` already allows this). It looks for a role that
grants `*/read`. `subscription_read_scope` counts subscriptions as `whole`, `partial` or `unknown`. The
check warns but doesn't stop the run. Access delegated through Azure Lighthouse is not listed. A
Lighthouse login reads as partial even when it covers the whole subscription.

### `--diagnostics`: the heavier bundle

Adds a failure ledger keyed by `(where, error code)` and the environment: Python version, cloud SDK
versions, script version.

### Data not collected

The diagnostics block holds counts, ratios, booleans and error codes only. It holds no resource names,
ARNs, resource IDs, account, subscription or project identifiers, and no region detail that would
fingerprint a customer. You can read the block before you share it. The scripts transmit nothing. They
write the JSON locally and stop there.

## `--encoded-output`

Prints the JSON a second time as a gzip+base64 block. Use it where you can't easily retrieve the written
file: a cloud shell, a locked-down jump host, a screen-share-only session.

```
Encoded copy of the JSON above: gzip, then base64. Decode it with:
  python3 -c "import base64,gzip,sys;print(gzip.decompress(base64.b64decode(sys.stdin.read())).decode())"
--- BEGIN FORTICNAPP RESOURCE COUNTS (6851 bytes) ---
H4sIAAAAAAAC/+2d3XLbOJaA...
--- END FORTICNAPP RESOURCE COUNTS ---
```

Gzip compresses the JSON about tenfold. Its checksum also protects a pasted count: a truncated paste
raises an error on decode instead of producing a plausible partial document. The script prints the decode
command with the block. A customer can read their own data before it leaves.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Fatal error (missing credentials, invalid region, nothing could be scanned) |
| 2 | AWS only. Some accounts were skipped and the counts are incomplete |

An API error on one resource type is logged as a warning and doesn't cause a non-zero exit. The affected
type records `null`, not `0`.

Treat `2` as an undercount. The skipped accounts are named on stderr and listed under
`scope.inaccessible`. Azure and GCP have no equivalent exit code yet. Both record what they could not
reach in `scope.inaccessible` (subscriptions for Azure, scopes for GCP), but still exit `0`. On those
clouds, check the output for an incomplete run. The exit status won't show it.
