#!/usr/bin/env python3
"""Verify that the current cloud credentials can make every call the count scripts make.

Run it before count_aws_resources.py, count_azure_resources.py or count_gcp_resources.py, with
the same scope flags, to find a missing permission in seconds rather than as a null or an
undercount at the end of a long run.

Every check is a live, read-only call: the same API the count script uses, asked for as little
data as the API allows. Live calls are what make the answer trustworthy. They are evaluated the
way the real run will be, so they see SCPs, permission boundaries, conditional role
assignments, disabled APIs and quota-project problems that a policy simulation would miss.

The checks mirror the "Minimum IAM Permissions" sections of docs/reference.md, one check per listed
permission. When a permission is added to a count script, add it to docs/reference.md and here.

Exit codes: 0 every required check passed; 1 at least one required check failed. Optional
checks (the AWS measurement ladder, the Azure and GCP history probes) only ever warn.
"""

import argparse
import base64
import json
import os
import sys
from datetime import datetime, timedelta, timezone

PASS, FAIL, WARN, SKIP = "PASS", "FAIL", "WARN", "SKIP"


class Report:
    """Collects check results and prints them as they arrive, grouped under headings."""

    def __init__(self):
        self.results = []

    def section(self, title):
        print(f"\n== {title}")

    def add(self, status, permission, detail="", required=True):
        # An optional check never fails the run, so a refusal there is downgraded to a warning.
        if status == FAIL and not required:
            status = WARN
        self.results.append((status, permission, required))
        tag = "" if required else " (optional)"
        line = f"  [{status}] {permission}{tag}"
        if detail:
            line += f" - {detail}"
        print(line)

    def summarize(self):
        failed = [p for s, p, req in self.results if s == FAIL and req]
        warned = [p for s, p, _ in self.results if s == WARN]
        passed = sum(1 for s, _, _ in self.results if s == PASS)
        print(f"\nSummary: {passed} passed, {len(failed)} failed, {len(warned)} warnings, "
              f"{len(self.results)} checks")
        if failed:
            print("Missing required permissions:")
            for p in sorted(set(failed)):
                print(f"  - {p}")
            print("The count script will undercount or report null for what these cover. "
                  "See 'Minimum IAM Permissions' in docs/reference.md.")
        else:
            print("All required permissions are in place.")
        return 1 if failed else 0


# --------------------------------------------------------------------------------------------
# AWS
# --------------------------------------------------------------------------------------------

# Error codes that mean "the principal is not allowed", across the services checked. Anything
# else the service returns proves the request got past authorization.
_AWS_DENIED = {
    "AccessDenied", "AccessDeniedException", "UnauthorizedOperation", "UnauthorizedException",
    "AuthorizationError", "AuthorizationErrorException", "Forbidden", "ForbiddenException",
    "UnauthorizedAccess", "InsufficientPrivilegesException", "AccessDeniedFault",
}
# Error codes that mean the credentials themselves are unusable.
_AWS_BAD_CREDS = {
    "InvalidClientTokenId", "UnrecognizedClientException", "ExpiredToken", "ExpiredTokenException",
    "SignatureDoesNotMatch", "InvalidSignatureException",
}

# Placeholder names for checks that need a resource and the account has none. Authorization is
# evaluated before the lookup, so a not-found answer still proves the action is allowed.
_PLACEHOLDER = "forticnapp-permission-check"

# Same fallback as count_aws_resources.py: botocore's endpoint data may not list this service.
_AWS_REGION_FALLBACK = {"timestream-influxdb": {"us-east-1", "us-east-2", "us-west-2", "eu-west-1",
                                                "eu-central-1", "ap-southeast-1", "ap-northeast-1"}}


def _first(resp, key):
    items = resp.get(key) or []
    return items[0] if items else None


def _aws_checks():
    """(permission, client id, call(client, state) -> detail, optional) in README order.

    `state` carries a resource found by an earlier list call to a later call that needs one,
    so the later check runs against a real resource where the account has one.
    """

    def ecs_cluster(s):
        return s.get("ecs_cluster") or _PLACEHOLDER

    def ecs_list_clusters(c, s):
        s["ecs_cluster"] = _first(c.list_clusters(maxResults=1), "clusterArns")

    def ecs_list_services(c, s):
        s["ecs_service"] = _first(c.list_services(cluster=ecs_cluster(s), maxResults=1), "serviceArns")

    def ecs_list_tasks(c, s):
        s["ecs_task"] = _first(c.list_tasks(cluster=ecs_cluster(s), maxResults=1), "taskArns")

    def eks_list_clusters(c, s):
        s["eks_cluster"] = _first(c.list_clusters(maxResults=1), "clusters")

    def ecr_describe_repositories(c, s):
        repo = _first(c.describe_repositories(maxResults=1), "repositories")
        s["ecr_repo"] = repo["repositoryName"] if repo else None

    def influx_list_clusters(c, s):
        cluster = _first(c.list_db_clusters(maxResults=1), "items")
        s["influx_cluster"] = cluster["id"] if cluster else None

    def timestream_list_databases(c, s):
        c.list_databases(MaxResults=1)

    return [
        ("ec2:DescribeRegions", "ec2", lambda c, s: c.describe_regions(
            Filters=[{"Name": "opt-in-status", "Values": ["opt-in-not-required", "opted-in"]}])),
        ("ec2:DescribeAvailabilityZones", "ec2", lambda c, s: c.describe_availability_zones()),
        ("ec2:DescribeInstances", "ec2", lambda c, s: c.describe_instances(MaxResults=5)),
        ("ec2:DescribeImages", "ec2", lambda c, s: c.describe_images(Owners=["self"], MaxResults=5)),
        ("ec2:DescribeVolumes", "ec2", lambda c, s: c.describe_volumes(MaxResults=5)),
        ("lightsail:GetInstances", "lightsail", lambda c, s: c.get_instances()),
        ("lightsail:GetContainerServices", "lightsail", lambda c, s: c.get_container_services()),
        ("sagemaker:ListNotebookInstances", "sagemaker",
         lambda c, s: c.list_notebook_instances(MaxResults=1)),
        ("sagemaker:ListSpaces", "sagemaker", lambda c, s: c.list_spaces(MaxResults=1)),
        ("sagemaker:ListApps", "sagemaker", lambda c, s: c.list_apps(MaxResults=1)),
        ("apprunner:ListServices", "apprunner", lambda c, s: c.list_services(MaxResults=1)),
        ("eks:ListClusters", "eks", eks_list_clusters),
        ("eks:ListFargateProfiles", "eks", lambda c, s: c.list_fargate_profiles(
            clusterName=s.get("eks_cluster") or _PLACEHOLDER, maxResults=1)),
        ("ecs:ListClusters", "ecs", ecs_list_clusters),
        ("ecs:ListServices", "ecs", ecs_list_services),
        ("ecs:DescribeServices", "ecs", lambda c, s: c.describe_services(
            cluster=ecs_cluster(s), services=[s.get("ecs_service") or _PLACEHOLDER])),
        ("ecs:ListTasks", "ecs", ecs_list_tasks),
        ("ecs:DescribeTasks", "ecs", lambda c, s: c.describe_tasks(
            cluster=ecs_cluster(s), tasks=[s.get("ecs_task") or "0" * 32])),
        ("ecr:DescribeRepositories", "ecr", ecr_describe_repositories),
        ("ecr:DescribeImages", "ecr", lambda c, s: c.describe_images(
            repositoryName=s.get("ecr_repo") or _PLACEHOLDER, maxResults=1)),
        ("lambda:ListFunctions", "lambda", lambda c, s: c.list_functions(MaxItems=1)),
        ("rds:DescribeDBInstances", "rds", lambda c, s: c.describe_db_instances(MaxRecords=20)),
        ("rds:DescribeDBClusters", "rds", lambda c, s: c.describe_db_clusters(MaxRecords=20)),
        ("dynamodb:ListTables", "dynamodb", lambda c, s: c.list_tables(Limit=1)),
        ("elasticache:DescribeCacheClusters", "elasticache",
         lambda c, s: c.describe_cache_clusters(MaxRecords=20)),
        ("elasticache:DescribeReplicationGroups", "elasticache",
         lambda c, s: c.describe_replication_groups(MaxRecords=20)),
        ("memorydb:DescribeClusters", "memorydb", lambda c, s: c.describe_clusters()),
        ("es:ListDomainNames", "opensearch", lambda c, s: c.list_domain_names()),
        ("cassandra:Select", "keyspaces", lambda c, s: c.list_keyspaces(maxResults=1)),
        ("timestream:DescribeEndpoints", "timestream-write", lambda c, s: c.describe_endpoints()),
        ("timestream:ListDatabases", "timestream-write", timestream_list_databases),
        ("timestream-influxdb:ListDbClusters", "timestream-influxdb", influx_list_clusters),
        ("timestream-influxdb:ListDbInstances", "timestream-influxdb",
         lambda c, s: c.list_db_instances(maxResults=1)),
        ("timestream-influxdb:ListDbInstancesForCluster", "timestream-influxdb",
         lambda c, s: c.list_db_instances_for_cluster(
             dbClusterId=s.get("influx_cluster") or "a" * 10, maxResults=1)),
        ("redshift:DescribeClusters", "redshift", lambda c, s: c.describe_clusters(MaxRecords=20)),
        ("redshift-serverless:ListNamespaces", "redshift-serverless",
         lambda c, s: c.list_namespaces(maxResults=1)),
        ("elasticmapreduce:ListClusters", "emr",
         lambda c, s: c.list_clusters(ClusterStates=["RUNNING"])),
        ("emr-serverless:ListApplications", "emr-serverless",
         lambda c, s: c.list_applications(maxResults=1)),
        ("s3:ListAllMyBuckets", "s3", lambda c, s: c.list_buckets()),
        ("glacier:ListVaults", "glacier", lambda c, s: c.list_vaults(accountId="-", limit="1")),
        ("backup:ListBackupVaults", "backup", lambda c, s: c.list_backup_vaults(MaxResults=1)),
    ]


def _aws_optional_checks():
    """The measurement ladder (README: 'Optional - the measurement ladder')."""
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=1)
    probe_type = "AWS::EC2::Instance"
    return [
        # Cost Explorer bills $0.01 per request; this is one request.
        ("ce:GetCostAndUsage", "ce", lambda c, s: c.get_cost_and_usage(
            TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
            Granularity="DAILY", Metrics=["UsageQuantity"])),
        ("config:DescribeConfigurationRecorders", "config",
         lambda c, s: c.describe_configuration_recorders()),
        ("config:DescribeConfigurationRecorderStatus", "config",
         lambda c, s: c.describe_configuration_recorder_status()),
        ("config:SelectResourceConfig", "config", lambda c, s: c.select_resource_config(
            Expression=f"SELECT resourceId WHERE resourceType = '{probe_type}'", Limit=1)),
        ("config:ListDiscoveredResources", "config", lambda c, s: c.list_discovered_resources(
            resourceType=probe_type, limit=1)),
        ("config:GetResourceConfigHistory", "config", lambda c, s: c.get_resource_config_history(
            resourceType=probe_type, resourceId="i-00000000000000000", limit=1)),
    ]


def _aws_region_for(session, service, preferred):
    """The preferred region if the service has an endpoint there, else another that does."""
    if service in ("s3", "ce"):
        return "us-east-1"  # global endpoints; the count script uses these too
    available = set(session.get_available_regions(service)) or _AWS_REGION_FALLBACK.get(service, set())
    if not available or preferred in available:
        return preferred
    for region in ("us-east-1", "us-west-2", "eu-west-1"):
        if region in available:
            return region
    return sorted(available)[0]


def _aws_classify(exc):
    """(status, detail) for an exception raised by a check call."""
    from botocore.exceptions import BotoCoreError, ClientError

    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        code, msg = err.get("Code") or "Unknown", err.get("Message", "")
        if code == "AccessDeniedException" and "existing Timestream" in msg:
            # Timestream for LiveAnalytics is closed to new customers. The count script treats
            # this exact refusal as "no Timestream here" and counts zero, so it is not a gap.
            return PASS, "account not onboarded to Timestream LiveAnalytics; counted as 0"
        if code in _AWS_DENIED or "AccessDenied" in code or "Unauthorized" in code:
            return FAIL, f"{code}: {msg}"
        if code in _AWS_BAD_CREDS:
            return FAIL, f"credentials rejected ({code}): {msg}"
        if code in ("OptInRequired", "SubscriptionRequiredException"):
            return WARN, f"{code}: service not enabled for this account/region: {msg}"
        if "Validation" in code or "InvalidParameter" in code:
            # Some services validate input before authorizing, so this proves nothing.
            return WARN, f"inconclusive, the service rejected the probe's input ({code}): {msg}"
        # Any other answer means the request was authorized and then failed on its input,
        # typically a not-found for the placeholder resource.
        return PASS, f"authorized (service answered {code} for a placeholder resource)"
    if isinstance(exc, BotoCoreError):
        return WARN, f"could not reach the endpoint: {exc}"
    return WARN, f"{type(exc).__name__}: {exc}"


def _aws_run_checks(report, session, region, checks, required):
    from botocore.config import Config

    config = Config(connect_timeout=5, read_timeout=15, retries={"max_attempts": 1})
    state, clients = {}, {}
    for permission, service, call in checks:
        target_region = _aws_region_for(session, service, region)
        key = (service, target_region)
        try:
            if key not in clients:
                clients[key] = session.client(service, region_name=target_region, config=config)
            call(clients[key], state)
            status, detail = PASS, ""
        except Exception as e:  # noqa: BLE001 - every failure is classified and reported
            status, detail = _aws_classify(e)
        if target_region != region and status != PASS:
            detail = f"[{target_region}] {detail}"
        report.add(status, permission, detail, required=required)


def check_aws(args, report):
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError, ProfileNotFound

    region = args.region

    def identity(session):
        return session.client("sts", region_name=region).get_caller_identity()

    def scan_one(label, session):
        report.section(f"AWS account {label}: counting permissions (checked in {region})")
        _aws_run_checks(report, session, region, _aws_checks(), required=True)
        if not args.skip_optional:
            report.section(f"AWS account {label}: measurement ladder (optional)")
            _aws_run_checks(report, session, region, _aws_optional_checks(), required=False)

    if args.scan_profiles:
        for profile in args.scan_profiles:
            report.section(f"AWS profile {profile}: credentials")
            try:
                session = boto3.Session(profile_name=profile)
                who = identity(session)
            except (ProfileNotFound, ClientError, BotoCoreError) as e:
                report.add(FAIL, "sts:GetCallerIdentity", f"profile {profile}: {e}")
                continue
            report.add(PASS, "sts:GetCallerIdentity", f"{who['Arn']}")
            scan_one(f"{who['Account']} (profile {profile})", session)
        return

    report.section("AWS base session: credentials")
    try:
        base = boto3.Session(profile_name=args.profile)
        who = identity(base)
    except (ProfileNotFound, ClientError, BotoCoreError) as e:
        report.add(FAIL, "sts:GetCallerIdentity", str(e))
        if "sso" in str(e).lower() or "token" in str(e).lower():
            print("  hint: for an SSO profile run 'aws sso login --profile <name>' first")
        return
    report.add(PASS, "sts:GetCallerIdentity", who["Arn"])
    caller_account = who["Account"]

    if args.all_accounts:
        try:
            org = base.client("organizations")
            accounts = [a["Id"] for page in org.get_paginator("list_accounts").paginate()
                        for a in page["Accounts"] if a.get("Status") == "ACTIVE"]
            report.add(PASS, "organizations:ListAccounts", f"{len(accounts)} active account(s)")
        except (ClientError, BotoCoreError) as e:
            report.add(FAIL, "organizations:ListAccounts", f"{_aws_classify(e)[1]}")
            return
    elif args.account_id:
        accounts = list(args.account_id)
    else:
        scan_one(caller_account, base)
        return

    accounts = [a for a in accounts if a not in set(args.exclude_account)]
    for account_id in accounts:
        if account_id == caller_account:
            # The count script scans its own account with the base credentials, not a role.
            scan_one(f"{account_id} (base session)", base)
            continue
        report.section(f"AWS account {account_id}: role assumption")
        role_arn = f"arn:aws:iam::{account_id}:role/{args.role_name}"
        try:
            creds = base.client("sts").assume_role(
                RoleArn=role_arn, RoleSessionName="forticnapp-permission-check")["Credentials"]
        except (ClientError, BotoCoreError) as e:
            report.add(FAIL, "sts:AssumeRole", f"{role_arn}: {_aws_classify(e)[1]}")
            continue
        report.add(PASS, "sts:AssumeRole", role_arn)
        session = boto3.Session(aws_access_key_id=creds["AccessKeyId"],
                                aws_secret_access_key=creds["SecretAccessKey"],
                                aws_session_token=creds["SessionToken"])
        scan_one(account_id, session)


# --------------------------------------------------------------------------------------------
# Azure
# --------------------------------------------------------------------------------------------

ARM = "https://management.azure.com"
# GA API versions of the calls below.
AUTH_PERMISSIONS_API = "2022-04-01"
SUBSCRIPTIONS_API = "2022-12-01"


def _azure_required_actions():
    """The ARM read actions behind every resource type count_azure_resources.py counts.

    Derived from that script's own category table, so a type added there is checked here
    without a change to this file. Reader grants all of them through */read.
    """
    from count_azure_resources import CATEGORIES

    actions = {"Microsoft.ResourceGraph/resources/read", "Microsoft.Resources/subscriptions/read",
               # Parents of the two ARM-listed types: their IDs come from Resource Graph first.
               "Microsoft.Storage/storageAccounts/read",
               "Microsoft.MachineLearningServices/workspaces/read"}
    for cat in CATEGORIES:
        for rtype in cat["resource_types"]:
            if " " in rtype:  # a pseudo-type such as "... (stopped)", not an ARM type
                continue
            actions.add(f"{rtype}/read")
    return sorted(actions, key=str.lower)


def _azure_matches(pattern, action):
    import fnmatch
    return fnmatch.fnmatchcase(action.lower(), pattern.lower())


def _azure_allowed(permissions, action):
    """Whether any permission block grants `action` without also excluding it."""
    for block in permissions:
        if (any(_azure_matches(p, action) for p in block.get("actions", []))
                and not any(_azure_matches(p, action) for p in block.get("notActions", []))):
            return True
    return False


def _azure_principal(token):
    """A readable name for the signed-in principal, from the access token's claims."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return "unknown principal"
    name = claims.get("upn") or claims.get("unique_name") or claims.get("email")
    if name:
        return f"user {name}"
    return f"application {claims.get('appid') or claims.get('azp')} (object {claims.get('oid')})"


def check_azure(args, report):
    from azure.identity import DefaultAzureCredential
    from azure.mgmt.resourcegraph import ResourceGraphClient
    from count_azure_resources import _run_arg_query

    report.section("Azure: credentials")
    try:
        credential = DefaultAzureCredential()
        token = credential.get_token(f"{ARM}/.default").token
    except Exception as e:  # noqa: BLE001
        report.add(FAIL, "sign-in (DefaultAzureCredential)",
                   f"{type(e).__name__}: {str(e).splitlines()[0]}")
        print("  hint: run 'az login', or set AZURE_CLIENT_ID/AZURE_TENANT_ID/AZURE_CLIENT_SECRET")
        return
    report.add(PASS, "sign-in (DefaultAzureCredential)", _azure_principal(token))

    import requests
    http = requests.Session()
    http.headers["Authorization"] = f"Bearer {token}"
    rg_client = ResourceGraphClient(credential)

    def arm_get(path, api_version):
        resp = http.get(f"{ARM}{path}", params={"api-version": api_version}, timeout=30)
        return resp.status_code, (resp.json() if resp.content else {})

    def arm_error(body):
        err = body.get("error", {}) if isinstance(body, dict) else {}
        return f"{err.get('code', '')}: {err.get('message', '')}".strip(": ")

    # Resolve the subscriptions the same way count_azure_resources.py does.
    report.section("Azure: scope")
    if args.subscription:
        subs = [s.lower() for s in args.subscription]
    elif args.all_subscriptions:
        status, body = arm_get("/subscriptions", SUBSCRIPTIONS_API)
        if status != 200:
            report.add(FAIL, "Microsoft.Resources/subscriptions/read (tenant)", arm_error(body))
            return
        subs = [s["subscriptionId"].lower() for s in body.get("value", [])
                if str(s.get("state", "")).lower() == "enabled"]
        report.add(PASS, "Microsoft.Resources/subscriptions/read (tenant)",
                   f"{len(subs)} enabled subscription(s) visible")
    elif args.management_group:
        query = ("ResourceContainers | where type =~ 'microsoft.resources/subscriptions'"
                 " | where tostring(properties.state) =~ 'Enabled' | project subscriptionId")
        try:
            rows = _run_arg_query(rg_client, query, management_groups=[args.management_group])
        except Exception as e:  # noqa: BLE001
            report.add(FAIL, f"Microsoft.ResourceGraph/resources/read (management group "
                             f"{args.management_group})", str(e).splitlines()[0])
            return
        subs = [str(r["subscriptionId"]).lower() for r in rows if r.get("subscriptionId")]
        report.add(PASS if subs else FAIL,
                   f"Microsoft.ResourceGraph/resources/read (management group {args.management_group})",
                   f"{len(subs)} enabled subscription(s) under it" if subs else
                   "no subscriptions visible: Reader is not assigned at this management group")
    else:
        sub = os.environ.get("AZURE_SUBSCRIPTION_ID")
        if not sub:
            report.add(FAIL, "scope", "no subscription selected: set AZURE_SUBSCRIPTION_ID, or "
                                      "pass --subscription, --all-subscriptions or --management-group")
            return
        subs = [sub.lower()]
    excluded = {s.lower() for s in args.exclude_subscription}
    subs = [s for s in subs if s not in excluded]
    if not subs:
        report.add(FAIL, "scope", "no subscriptions left to check")
        return
    if len(subs) > args.max_subscriptions:
        print(f"  checking the first {args.max_subscriptions} of {len(subs)} subscriptions "
              f"(raise --max-subscriptions to check more)")
        subs = subs[:args.max_subscriptions]

    required = _azure_required_actions()
    for sid in subs:
        report.section(f"Azure subscription {sid}")

        # 1. Effective permissions, as ARM evaluates them for this caller at subscription scope.
        status, body = arm_get(f"/subscriptions/{sid}/providers/Microsoft.Authorization/permissions",
                               AUTH_PERMISSIONS_API)
        if status != 200:
            report.add(FAIL, f"Reader + Resource Graph Reader on subscription {sid}",
                       f"HTTP {status} {arm_error(body)}")
            continue
        perms = body.get("value", [])
        missing = [a for a in required if not _azure_allowed(perms, a)]
        if missing:
            for action in missing:
                report.add(FAIL, action, "not granted at subscription scope")
        else:
            report.add(PASS, "Reader (*/read) at subscription scope",
                       f"all {len(required)} read actions the count script needs are granted")

        # 2. Resource Graph returns this subscription. It silently drops unreadable ones,
        #    which is the failure the count script's own probe guards against.
        probe = ("ResourceContainers | where type =~ 'microsoft.resources/subscriptions'"
                 " | project subscriptionId")
        try:
            rows = _run_arg_query(rg_client, probe, subscriptions=[sid])
            seen = any(str(r.get("subscriptionId", "")).lower() == sid for r in rows)
            report.add(PASS if seen else FAIL, "Resource Graph query (Resource Graph Reader)",
                       "" if seen else "query ran but returned nothing for this subscription")
        except Exception as e:  # noqa: BLE001
            report.add(FAIL, "Resource Graph query (Resource Graph Reader)", str(e).splitlines()[0])

        # 3. The two counts that go to ARM directly, tried against a real resource if any exists.
        for label, rtype, suffix, api in (
            ("Microsoft.Storage/storageAccounts/blobServices/containers/read",
             "microsoft.storage/storageaccounts", "/blobServices/default/containers", "2023-05-01"),
            ("Microsoft.MachineLearningServices/workspaces/computes/read",
             "microsoft.machinelearningservices/workspaces", "/computes", "2024-10-01"),
        ):
            try:
                rows = _run_arg_query(rg_client, f"Resources | where type =~ '{rtype}' "
                                                 f"| project id | limit 1", subscriptions=[sid])
            except Exception:  # noqa: BLE001 - already reported by the probe above
                rows = []
            if not rows:
                report.add(SKIP, f"{label} (live call)", f"no {rtype.split('/')[-1]} in this subscription")
                continue
            status, body = arm_get(f"{rows[0]['id']}{suffix}", api)
            report.add(PASS if status == 200 else FAIL, f"{label} (live call)",
                       "" if status == 200 else f"HTTP {status} {arm_error(body)}")

        # 4. The change feed behind the 14-day average. Same roles; can only fail on the platform.
        try:
            _run_arg_query(rg_client, "resourcechanges | limit 1", subscriptions=[sid])
            report.add(PASS, "Resource Graph resourcechanges (history)", required=False)
        except Exception as e:  # noqa: BLE001
            report.add(FAIL, "Resource Graph resourcechanges (history)",
                       f"{str(e).splitlines()[0]}; counts fall back to point-in-time", required=False)


# --------------------------------------------------------------------------------------------
# GCP
# --------------------------------------------------------------------------------------------

def _gcp_classify(exc, consumer):
    """A specific explanation for a Cloud Asset Inventory refusal."""
    msg = str(exc)
    reason = getattr(exc, "reason", None) or ""
    if reason == "SERVICE_DISABLED" or "has not been used in project" in msg or "is disabled" in msg:
        return (f"Cloud Asset API is not enabled on the consumer project {consumer}: run "
                f"'gcloud services enable cloudasset.googleapis.com --project {consumer}'")
    if reason == "USER_PROJECT_DENIED" or "serviceusage.services.use" in msg:
        return (f"caller lacks roles/serviceusage.serviceUsageConsumer on the quota project "
                f"{consumer}")
    if "quota project" in msg.lower():
        return ("no quota project set: run 'gcloud auth application-default set-quota-project "
                "<project>'")
    if "cloudasset.assets" in msg or type(exc).__name__ == "PermissionDenied":
        return f"roles/cloudasset.viewer is missing at this scope ({msg.splitlines()[0]})"
    return f"{type(exc).__name__}: {msg.splitlines()[0]}"


def check_gcp(args, report):
    import google.auth
    from google.auth.transport.requests import Request
    from google.cloud import asset_v1
    from google.cloud.asset_v1 import ContentType
    from count_gcp_resources import CATEGORIES, PROJECT_ASSET_TYPE, resolve_project_id

    report.section("GCP: credentials")
    try:
        credentials, adc_project = google.auth.default()
        credentials.refresh(Request())
    except Exception as e:  # noqa: BLE001
        report.add(FAIL, "Application Default Credentials", f"{type(e).__name__}: {e}")
        print("  hint: run 'gcloud auth application-default login' or set "
              "GOOGLE_APPLICATION_CREDENTIALS")
        return
    sa_email = getattr(credentials, "service_account_email", None)
    quota_project = getattr(credentials, "quota_project_id", None)
    who = f"service account {sa_email}" if sa_email else f"{type(credentials).__name__} (user)"
    report.add(PASS, "Application Default Credentials", who)
    consumer = quota_project or getattr(credentials, "project_id", None) or adc_project or "unknown"
    if not sa_email and not quota_project:
        report.add(WARN, "ADC quota project",
                   "not set; calls may be refused. Run 'gcloud auth application-default "
                   "set-quota-project <project>'")
    else:
        report.add(PASS, "ADC quota project / consumer project", consumer)

    if args.scope:
        parents = list(dict.fromkeys(args.scope))
    else:
        project_id = resolve_project_id()
        if not project_id:
            report.add(FAIL, "scope", "could not resolve a project: set GOOGLE_CLOUD_PROJECT or "
                                      "pass --scope projects/PROJECT_ID")
            return
        parents = [f"projects/{project_id}"]

    asset_types = sorted({at for cat in CATEGORIES for at in cat["asset_types"]} | {PROJECT_ASSET_TYPE})
    client = asset_v1.AssetServiceClient()
    history_time = datetime.now(timezone.utc) - timedelta(days=30)

    for parent in parents:
        report.section(f"GCP scope {parent}")
        # One call naming every counted asset type proves the role, the API, the quota project
        # and that every type is accepted, at the cost of a single page of one asset.
        request = asset_v1.ListAssetsRequest(parent=parent, asset_types=asset_types,
                                             content_type=ContentType.RESOURCE, page_size=1)
        try:
            next(iter(client.list_assets(request)), None)
            report.add(PASS, "cloudasset.assets.listResource (roles/cloudasset.viewer)",
                       f"{len(asset_types)} asset types accepted")
        except Exception as e:  # noqa: BLE001
            report.add(FAIL, "cloudasset.assets.listResource (roles/cloudasset.viewer)",
                       _gcp_classify(e, consumer))
            continue

        request = asset_v1.ListAssetsRequest(parent=parent,
                                             asset_types=["compute.googleapis.com/Instance"],
                                             content_type=ContentType.RESOURCE,
                                             read_time=history_time, page_size=1)
        try:
            next(iter(client.list_assets(request)), None)
            report.add(PASS, "Cloud Asset history (read_time 30 days ago)", required=False)
        except Exception as e:  # noqa: BLE001
            report.add(FAIL, "Cloud Asset history (read_time 30 days ago)",
                       f"{_gcp_classify(e, consumer)}; counts fall back to point-in-time",
                       required=False)


# --------------------------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Check that the current credentials have every permission the FortiCNAPP "
                    "count scripts need. Pass the same scope flags you will pass to the count script.")
    sub = parser.add_subparsers(dest="cloud", required=True)

    aws = sub.add_parser("aws", help="check permissions for count_aws_resources.py")
    aws.add_argument("--profile", help="AWS CLI profile for the base session")
    group = aws.add_mutually_exclusive_group()
    group.add_argument("--scan-profiles", nargs="+", help="check each named profile independently")
    group.add_argument("--account-id", nargs="+", help="check these accounts via --role-name")
    group.add_argument("--all-accounts", action="store_true",
                       help="check every active account in the Organization via --role-name")
    aws.add_argument("--exclude-account", nargs="+", default=[], metavar="ID")
    aws.add_argument("--role-name", default="OrganizationAccountAccessRole")
    aws.add_argument("--region", default="us-east-1",
                     help="region to run the regional checks in (default: us-east-1). IAM is "
                          "global, but an SCP that denies regions is not; check those separately.")
    aws.add_argument("--skip-optional", action="store_true",
                     help="skip the measurement-ladder checks (Cost Explorer, AWS Config)")

    az = sub.add_parser("azure", help="check permissions for count_azure_resources.py")
    scope = az.add_mutually_exclusive_group()
    scope.add_argument("--all-subscriptions", action="store_true")
    scope.add_argument("--management-group", metavar="MG_ID")
    scope.add_argument("--subscription", nargs="+", metavar="ID")
    az.add_argument("--exclude-subscription", nargs="+", default=[], metavar="ID")
    az.add_argument("--max-subscriptions", type=int, default=50,
                    help="check at most this many subscriptions (default: 50)")

    gcp = sub.add_parser("gcp", help="check permissions for count_gcp_resources.py")
    gcp.add_argument("--scope", nargs="+", metavar="SCOPE",
                     help="projects/ID, folders/ID or organizations/ID (default: active project)")

    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    report = Report()
    print(f"FortiCNAPP permission check ({args.cloud})")
    {"aws": check_aws, "azure": check_azure, "gcp": check_gcp}[args.cloud](args, report)
    sys.exit(report.summarize())


if __name__ == "__main__":
    main()
