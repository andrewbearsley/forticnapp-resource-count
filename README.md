# FortiCNAPP resource count

![License](https://img.shields.io/badge/license-MIT-blue)

Scripts that count the resources in your AWS, Azure or GCP estate for <a href="https://www.fortinet.com/products/forticnapp" target="_blank">FortiCNAPP</a> license sizing.

The scripts only read. They write the counts to a local JSON file and don't change your cloud or send data anywhere.

## Categories

A run prints a totals table, plus a table per account when it scans more than one:

```
Category             |  Count | Time Range | Method
---------------------|--------|------------|--------------
VM                   |    130 | 30d        | cost-explorer
VM Image             |     12 | 30d        | config
Serverless Container |      4 | mixed      | mixed
Bucket Storage       |     31 | now        | point-in-time
...
```

| Category | Examples |
|---|---|
| VM | EC2 instances, Azure VMs and scale set instances, GCE instances |
| VM Image | AMIs, Azure images and gallery image versions |
| Serverless Container | ECS on Fargate, App Runner, Azure Container Apps, Cloud Run |
| Container Image | Images in ECR and Artifact Registry. On Azure, container registries |
| Serverless Function | Lambda, Azure Function Apps, Cloud Functions |
| Managed DB (PaaS) | RDS, DynamoDB, Azure SQL, Cosmos DB, Cloud SQL |
| Data Warehouse | Redshift, EMR, Databricks, Synapse, BigQuery |
| Bucket Storage | S3 buckets, blob containers, GCS buckets, backup vaults |
| Non-OS Disk | Data disks, and the disks of stopped VMs |

Where the cloud keeps history, the count is an average over the last 30 days (14 days on Azure). Elsewhere it's a count of what exists now. The `Time Range` and `Method` columns say which one you got.

## Quick start

Open the cloud shell in your console, then clone the repo:

```bash
git clone https://github.com/andrewbearsley/forticnapp-resource-count.git
cd forticnapp-resource-count
```

Run the scripts through `launch.sh`. On the first run it creates a Python virtual environment and installs the dependencies. Nothing is installed system-wide.

### Azure (Azure Cloud Shell, Bash)

1. Check the permissions:

   ```bash
   ./launch.sh check_permissions.py azure --all-subscriptions
   ```

2. Count the resources:

   ```bash
   ./launch.sh count_azure_resources.py --all-subscriptions
   ```

One run covers every subscription your login can read. To scan one management group instead, use `--management-group <MG_ID>`. For named subscriptions, use `--subscription <ID> [<ID> ...]`.

Permissions: `Reader` and `Resource Graph Reader`, at the scope you scan. Assign them on the management group to cover the subscriptions below it. The script names any subscription it can't read.

If your login spans several tenants and the check fails with `InvalidAuthenticationTokenTenant`, select a subscription in the right tenant first:

```bash
az account set --subscription <ID>
```

### AWS (AWS CloudShell)

1. Check the permissions:

   ```bash
   ./launch.sh check_permissions.py aws
   ```

2. Count the resources in this account:

   ```bash
   ./launch.sh count_aws_resources.py
   ```

To scan all accounts in your AWS Organization in one run, add `--all-accounts` and run it from the management account. The script assumes `OrganizationAccountAccessRole` in the member accounts. With Control Tower, add `--role-name AWSControlTowerExecution`.

Accounts outside an Organization need a run of their own. Open CloudShell in each one, run the script, and send back each file.

Permissions: the `ReadOnlyAccess` managed policy, or the custom policy in the [reference](docs/reference.md#minimum-iam-permissions).

If `launch.sh` says Python 3.10+ is required, install a newer Python and run it again:

```bash
sudo dnf install -y python3.11
```

### GCP (Cloud Shell)

```bash
./launch.sh check_permissions.py gcp --scope organizations/<ORG_ID>
./launch.sh count_gcp_resources.py --scope organizations/<ORG_ID>
```

Permissions: `roles/cloudasset.viewer` at the scope you scan. The Cloud Asset API must be enabled in the project the calls are billed to. The [reference](docs/reference.md#the-project-the-calls-are-billed-to) explains which project that is.

## What to send back

Each run writes one file to the repo folder:

| Cloud | File |
|---|---|
| AWS | `aws_resource_counts.json` |
| Azure | `azure_resource_counts.json` |
| GCP | `gcp_resource_counts.json` |

Download it from the cloud shell and send it to your Fortinet contact. If you can't download files, add `--encoded-output` to the run. The script then prints the JSON as one text block that you can copy and paste.

Also tell your contact two numbers the cloud can't report:

- How many hosts run the FortiCNAPP agent, in the cloud and on-premises.
- How many developers will use FortiCNAPP Code Security.

## Data in the output

The JSON holds counts, error codes and the script version. It holds no resource names, resource IDs, IP addresses or tags. The per-account sections show the account, subscription or project ID. Use them to check a count against your console. Read the JSON before you send it.

## Related

- [Reference](docs/reference.md): every flag, permission, output field and exit code
- <a href="https://docs.fortinet.com/product/forticnapp" target="_blank">FortiCNAPP documentation</a>

## Disclaimer

This is an unofficial community project. It is not affiliated with, endorsed by, or sponsored by Fortinet. "FortiCNAPP" is a trademark of its owner and is used here for descriptive purposes only.

The scripts make read-only API calls with the credentials you give them. You're responsible for those credentials and for where you run the scripts. Cloud APIs change without notice. A count can drift from what your console shows. The counts are an estimate for sizing, not a quote.

See [LICENSE](LICENSE) for the warranty disclaimer.

## License

MIT. See [LICENSE](LICENSE).
