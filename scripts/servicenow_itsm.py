#!/usr/bin/env python3
"""ServiceNow ITSM helper for GitOps CI/CD (Change Requests & Incidents)."""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone


def sn_request(method: str, path: str, payload: dict | None = None) -> dict:
    host = os.environ["SN_HOST"].rstrip("/")
    username = os.environ["SN_USERNAME"]
    password = os.environ["SN_PASSWORD"]

    url = f"{host}{path}"
    auth = base64.b64encode(f"{username}:{password}".encode()).decode()
    headers = {
        "Authorization": f"Basic {auth}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content_type = resp.headers.get("Content-Type", "")
            raw = resp.read().decode()
            if "application/json" not in content_type:
                raise RuntimeError(
                    "ServiceNow returned non-JSON content. "
                    "Your PDI may be hibernating — wake it at developer.servicenow.com."
                )
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {exc.code} on {method} {path}: {body}") from exc


def utc_now(offset_minutes: int = 0) -> str:
    dt = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def get_chg_model_sys_id(change_type: str) -> str | None:
    model_name = change_type.capitalize()
    query = urllib.parse.urlencode(
        {
            "sysparm_query": f"name={model_name}^active=true",
            "sysparm_fields": "sys_id,name",
            "sysparm_limit": "1",
        }
    )
    resp = sn_request("GET", f"/api/now/table/chg_model?{query}")
    results = resp.get("result", [])
    return results[0]["sys_id"] if results else None


def get_user_sys_id(username: str) -> str | None:
    if not username:
        return None
    query = urllib.parse.urlencode(
        {
            "sysparm_query": f"user_name={username}^active=true",
            "sysparm_fields": "sys_id,user_name",
            "sysparm_limit": "1",
        }
    )
    resp = sn_request("GET", f"/api/now/table/sys_user?{query}")
    results = resp.get("result", [])
    return results[0]["sys_id"] if results else None


def get_group_sys_id(group_name: str) -> str | None:
    query = urllib.parse.urlencode(
        {
            "sysparm_query": f"name={group_name}^active=true",
            "sysparm_fields": "sys_id,name",
            "sysparm_limit": "1",
        }
    )
    resp = sn_request("GET", f"/api/now/table/sys_user_group?{query}")
    results = resp.get("result", [])
    return results[0]["sys_id"] if results else None


def cmd_create_chg(args: argparse.Namespace) -> None:
    short_desc = f"[GitOps] Update {args.tags} on {args.targets}"
    description = (
        f"Automated network configuration deployment triggered by GitHub Actions.\n"
        f"- Commit SHA: {args.commit_sha}\n"
        f"- Author: {args.author}\n"
        f"- Target Devices: {args.targets}\n"
        f"- Ansible Tags: {args.tags}\n"
        f"- Workflow Run: {args.run_url}"
    )

    # 1. Create Standard Change Request (starts in state -5: New)
    create_payload = {
        "type": args.change_type,
        "short_description": short_desc,
        "description": description,
        "justification": f"GitOps source-of-truth update ({args.commit_sha[:8]})",
        "implementation_plan": f"Execute AWX job template against {args.targets} with tags {args.tags}.",
        "backout_plan": "Revert Git commit and re-run automated pipeline.",
        "test_plan": "OPA Conftest pre-check passed; verify AWX job status and router syslog.",
        "risk": "4",
        "impact": "3",
        "start_date": utc_now(0),
        "end_date": utc_now(30),
    }

    model_sys_id = get_chg_model_sys_id(args.change_type)
    if model_sys_id:
        create_payload["chg_model"] = model_sys_id

    group_sys_id = get_group_sys_id(args.assignment_group)
    if not group_sys_id:
        raise RuntimeError(f"Active ServiceNow group not found: {args.assignment_group}")
    create_payload["assignment_group"] = group_sys_id

    if args.justification:
        create_payload["justification"] = args.justification
    assigned_sys_id = get_user_sys_id(args.author) or get_user_sys_id(os.environ.get("SN_USERNAME", ""))
    if assigned_sys_id:
        create_payload["assigned_to"] = assigned_sys_id

    resp = sn_request("POST", "/api/now/table/change_request", create_payload)
    result = resp["result"]
    sys_id = result["sys_id"]
    number = result["number"]

    # 2. Step through Standard Change states: New (-5) -> Scheduled (-2) -> Implement (-1)
    sn_request(
        "PATCH",
        f"/api/now/table/change_request/{sys_id}",
        {"state": "-2", "work_notes": "OPA Conftest passed. Scheduling AWX deployment."},
    )
    sn_request(
        "PATCH",
        f"/api/now/table/change_request/{sys_id}",
        {
            "state": "-1",
            "work_start": utc_now(0),
            "work_notes": f"AWX deployment started via GitHub Actions: {args.run_url}",
        },
    )

    host = os.environ["SN_HOST"].rstrip("/")
    output = {
        "number": number,
        "sys_id": sys_id,
        "url": f"{host}/nav_to.do?uri=change_request.do?sys_id={sys_id}",
    }
    print(json.dumps(output))


def cmd_close_chg(args: argparse.Namespace) -> None:
    path = f"/api/now/table/change_request/{args.sys_id}"
    close_code = "successful" if args.status == "successful" else "unsuccessful"
    work_notes = (
        f"AWX Job Completed.\n"
        f"- Status: {args.status}\n"
        f"- AWX Job URL: {args.awx_job_url}\n"
        f"- Details: {args.notes}"
    )

    # 1. Transition Implement (-1) -> Review (0)
    sn_request(
        "PATCH",
        path,
        {"state": "0", "work_end": utc_now(0), "work_notes": work_notes},
    )

    # 2. Transition Review (0) -> Closed (3)
    resp = sn_request(
        "PATCH",
        path,
        {
            "state": "3",
            "close_code": close_code,
            "close_notes": f"AWX status: {args.status}. Job URL: {args.awx_job_url}. {args.notes}",
        },
    )
    print(json.dumps({"number": resp["result"]["number"], "state": resp["result"]["state"]}))



def _resolve_sys_id(table: str, value: str, fields: tuple[str, ...]) -> str:
    if not value:
        return ""
    for f in fields:
        qs = urllib.parse.urlencode({
            "sysparm_query": f"{f}={value}",
            "sysparm_fields": "sys_id",
            "sysparm_limit": "1",
        })
        res = sn_request("GET", f"/api/now/table/{table}?{qs}")
        rows = res.get("result", []) if isinstance(res, dict) else []
        if rows and rows[0].get("sys_id"):
            return rows[0]["sys_id"]
    return ""
def cmd_create_inc(args: argparse.Namespace) -> None:
    payload = {
        "short_description": f"{args.title_prefix} {args.targets} ({args.tags})",
        "description": (
            f"Automated AWX deployment failed during Change Request {args.chg_number}.\n"
            f"- Target Devices: {args.targets}\n"
            f"- Ansible Tags: {args.tags}\n"
            f"- Commit SHA: {args.commit_sha}\n"
            f"- AWX Job URL: {args.awx_job_url}\n"
            f"- Workflow Run: {args.run_url}"
        ),
        "work_notes": f"Triggered by failed AWX job: {args.awx_job_url}\nDetails: {args.notes}",
        "category": "network",
        "impact": "2",
        "urgency": "2",
    }
    if args.chg_sys_id:
        payload["caused_by"] = args.chg_sys_id

    _caller_val = getattr(args, "caller", None) or "AWX NetOps"
    _group_val = getattr(args, "assignment-group", None) if hasattr(args, "assignment-group") else (getattr(args, "assignment_group", None) or "Network")
    _assignee_val = getattr(args, "assigned_to", None) or "AWX NetOps"
    _inc_caller_id = _resolve_sys_id("sys_user", _caller_val, ("name", "user_name"))
    _group_id = _resolve_sys_id("sys_user_group", _group_val, ("name",))
    _assignee_id = _resolve_sys_id("sys_user", _assignee_val, ("name", "user_name"))
    if _inc_caller_id:
        payload["caller_id"] = _inc_caller_id
    if _group_id:
        payload["assignment_group"] = _group_id
    if _assignee_id:
        payload["assigned_to"] = _assignee_id
    payload["impact"] = str(getattr(args, "impact", "3"))
    payload["urgency"] = str(getattr(args, "urgency", "3"))
    resp = sn_request("POST", "/api/now/table/incident", payload)
    result = resp["result"]
    host = os.environ["SN_HOST"].rstrip("/")
    output = {
        "number": result["number"],
        "sys_id": result["sys_id"],
        "url": f"{host}/nav_to.do?uri=incident.do?sys_id={result['sys_id']}",
    }
    print(json.dumps(output))


def main() -> None:
    parser = argparse.ArgumentParser(description="ServiceNow ITSM CI/CD Helper")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create-chg")
    p_create.add_argument("--change-type", default="standard", choices=["standard", "normal", "emergency"])
    p_create.add_argument("--targets", required=True)
    p_create.add_argument("--tags", required=True)
    p_create.add_argument("--commit-sha", required=True)
    p_create.add_argument("--author", required=True)
    p_create.add_argument("--run-url", required=True)
    p_create.add_argument("--chg-type", choices=["standard", "emergency"], default="standard")
    p_create.add_argument("--justification", default="")
    p_create.add_argument("--assignment-group", default="Network")
    p_create.set_defaults(func=cmd_create_chg)

    p_close = sub.add_parser("close-chg")
    p_close.add_argument("--sys-id", required=True)
    p_close.add_argument("--status", required=True, choices=["successful", "failed"])
    p_close.add_argument("--awx-job-url", required=True)
    p_close.add_argument("--notes", default="")
    p_close.set_defaults(func=cmd_close_chg)

    p_inc = sub.add_parser("create-inc")
    p_inc.add_argument("--chg-number", required=True)
    p_inc.add_argument("--chg-sys-id", default="")
    p_inc.add_argument("--targets", required=True)
    p_inc.add_argument("--tags", required=True)
    p_inc.add_argument("--commit-sha", required=True)
    p_inc.add_argument("--awx-job-url", required=True)
    p_inc.add_argument("--run-url", required=True)
    p_inc.add_argument("--notes", default="")
    p_inc.add_argument("--title-prefix", default="[GitOps Failure]")
    p_inc.add_argument("--impact", default="3")
    p_inc.add_argument("--urgency", default="3")
    p_inc.add_argument("--caller", default="AWX NetOps")
    p_inc.add_argument("--assignment-group", default="Network")
    p_inc.add_argument("--assigned-to", default="AWX NetOps")
    p_inc.set_defaults(func=cmd_create_inc)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
