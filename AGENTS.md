# Repo guidance

## What this is

Read-only scripts that count cloud resources per FortiCNAPP licensing category. Customers run them in a cloud shell and send back the JSON.

## Project structure

```
README.md                  # Quick start for the person running a script
docs/reference.md          # Every flag, permission, output field and exit code
launch.sh                  # Picks Python 3.10+, builds .venv, runs a script
check_permissions.py       # Live read-only checks of every call the count scripts make
count_aws_resources.py     # AWS
count_azure_resources.py   # Azure
count_gcp_resources.py     # GCP
requirements.txt
AGENTS.md                  # This file. CLAUDE.md points here.
LICENSE                    # MIT
```

## What goes in

- Counting only. A script reports what exists. A customer can then check it against their own console.
- Never add license weights, ratios, prices or a calculator. They change. A stale one must never reach a customer through a script run.
- Never collect resource names, ARNs, resource IDs, IPs or tags. Account, subscription and project IDs stay in the per-account sections only. The diagnostics block holds counts, booleans and error codes.
- Every call stays read-only. When a count script makes a new call, add the permission to `docs/reference.md` and a check to `check_permissions.py`.
- Bump `SCRIPT_VERSION` in a script whenever a change can move a count.
- Comments and docs refer only to public sources. Describe a counting rule in plain words.

## Style

- Write in STE-Lite: the ASD-STE100 writing rules, without its approved-word dictionary.
  - One instruction per sentence.
  - Active voice, present tense.
  - Procedure sentences of 20 words or fewer. Descriptive sentences of 25 words or fewer.
  - Positive commands. For a real prohibition, put "never" or "do not" directly before the verb.
  - One term for each concept in a file.
  - Plain, common technical words. Product, API and CLI names stay as they are.
- Casual tone. Contractions are fine.
- Make sure no example identifies a customer.
- Make sure each shell example runs in bash, which is the default in AWS CloudShell, Azure Cloud Shell and GCP Cloud Shell.
