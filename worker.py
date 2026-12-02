#!/usr/bin/env python3
"""Tekron remote worker.

Runs on a free GitHub Actions runner. It reads safe tasks from queue/tasks.json,
performs deterministic public-source research and draft production, and writes
results back to this repository. It never publishes, pays, submits grants, or
changes accounts.

The local Tekron agent imports results from the public results/index.json file.
No inbound connection to the local machine and no repository secrets are needed.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
QUEUE = ROOT / "queue" / "tasks.json"
RESULTS = ROOT / "results"
REPORTS = ROOT / "reports"
RUN_URL = os.getenv("TEKRON_RUN_URL", "")
UA = "TekronRemoteWorker/1.0 (+https://github.com/bcsa1966/tekron-remote-worker)"
NOW = datetime.now(timezone.utc).replace(microsecond=0)
STAMP = NOW.isoformat().replace("+00:00", "Z")
DAY = NOW.date().isoformat()


def fetch_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 30) -> Any:
    headers = {"User-Agent": UA, "Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def http_status(url: str, timeout: int = 12) -> int | str:
    for method in ("HEAD", "GET"):
        try:
            request = urllib.request.Request(
                url, method=method, headers={"User-Agent": UA, "Range": "bytes=0-0"}
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return int(response.status)
        except urllib.error.HTTPError as exc:
            return int(exc.code)
        except Exception as exc:  # noqa: BLE001 - status is diagnostic only
            last = f"{type(exc).__name__}: {exc}"
    return last


def grant_research(task: dict[str, Any]) -> dict[str, Any]:
    payload = task.get("payload") or {}
    keyword = str(payload.get("keyword") or "robotics")
    data = fetch_json(
        "https://api.grants.gov/v1/api/search2",
        {
            "keyword": keyword,
            "oppStatuses": "forecasted|posted",
            "rows": int(payload.get("rows") or 8),
            "startRecordNum": 0,
            "sortBy": "openDate|desc",
            "fundingCategories": "",
            "eligibilities": "",
            "agencies": "",
        },
    )
    block = data.get("data") or {}
    opportunities = []
    for hit in (block.get("oppHits") or [])[:8]:
        opportunities.append(
            {
                "number": hit.get("number"),
                "title": hit.get("title"),
                "agency": hit.get("agency"),
                "status": hit.get("oppStatus"),
                "open_date": hit.get("openDate"),
                "close_date": hit.get("closeDate"),
                "url": f"https://www.grants.gov/search-results-detail/{hit.get('id')}",
            }
        )
    return {
        "status": "done",
        "output": {
            "keyword": keyword,
            "hit_count": block.get("hitCount"),
            "opportunities": opportunities,
            "note": "Public Grants.gov search result. Verify eligibility and deadlines on the official notice before applying.",
        },
        "sources": ["https://api.grants.gov/v1/api/search2", "https://www.grants.gov"],
        "approval_required": False,
    }


FREE_RESOURCES = [
    {
        "name": "Grants.gov",
        "url": "https://www.grants.gov",
        "category": "grant discovery",
        "cost": "free",
        "use": "Search federal funding opportunities by keyword and status.",
    },
    {
        "name": "SBIR.gov",
        "url": "https://www.sbir.gov",
        "category": "grant discovery",
        "cost": "free",
        "use": "Find SBIR/STTR topics and agency solicitation links.",
    },
    {
        "name": "Payhip",
        "url": "https://payhip.com",
        "category": "digital product storefront",
        "cost": "free plan; per-sale fee",
        "use": "List and deliver digital downloads without a monthly fee.",
    },
    {
        "name": "Gumroad",
        "url": "https://gumroad.com",
        "category": "digital product storefront",
        "cost": "free to start; per-sale fee",
        "use": "Alternative storefront for digital products and license keys.",
    },
    {
        "name": "Indiegogo",
        "url": "https://www.indiegogo.com",
        "category": "crowdfunding",
        "cost": "free to launch; platform fee applies",
        "use": "Prepare a campaign draft; publishing requires human approval.",
    },
    {
        "name": "Upwork",
        "url": "https://www.upwork.com",
        "category": "freelance demand",
        "cost": "free profile; fees on earnings",
        "use": "Validate demand for automation, research, and spreadsheet services.",
    },
    {
        "name": "Fiverr",
        "url": "https://www.fiverr.com",
        "category": "freelance demand",
        "cost": "free profile; fees on earnings",
        "use": "Package small, fixed-scope digital services.",
    },
    {
        "name": "GitHub Actions",
        "url": "https://github.com/features/actions",
        "category": "compute",
        "cost": "free for public repositories",
        "use": "Run this remote worker on a schedule at zero cost.",
    },
    {
        "name": "Cloudflare Workers",
        "url": "https://workers.cloudflare.com",
        "category": "compute",
        "cost": "free tier",
        "use": "Optional low-latency scheduled endpoint when an account is available.",
    },
    {
        "name": "Google Gemini API",
        "url": "https://ai.google.dev",
        "category": "model access",
        "cost": "free tier with limits",
        "use": "Optional drafting and summarization inside free quotas.",
    },
    {
        "name": "Groq",
        "url": "https://groq.com",
        "category": "model access",
        "cost": "free tier with limits",
        "use": "Optional fallback model access inside free quotas.",
    },
]


def resource_discovery(task: dict[str, Any]) -> dict[str, Any]:
    payload = task.get("payload") or {}
    subject = str(payload.get("subject") or "free revenue resources")
    resources = []
    for item in FREE_RESOURCES:
        row = dict(item)
        row["http_status"] = http_status(item["url"])
        resources.append(row)
    return {
        "status": "done",
        "output": {
            "subject": subject,
            "resources": resources,
            "count": len(resources),
            "note": "Free-tier terms can change. Verify current pricing before relying on a platform.",
        },
        "sources": [item["url"] for item in FREE_RESOURCES],
        "approval_required": False,
    }


CONTENT_VARIANTS = [
    {
        "channel": "product page",
        "headline": "Know your quarterly tax set-aside before the deadline",
        "body": (
            "The Freelancer Tax Estimator turns your quarterly income and deductible "
            "expenses into a clear set-aside target. Use it to plan cash flow, not as "
            "tax advice. Every calculation is transparent and runs in your browser."
        ),
    },
    {
        "channel": "email",
        "subject": "A calmer way to plan quarterly taxes",
        "body": (
            "Quarterly taxes are easier when the number is visible early. The estimator "
            "shows a suggested set-aside from the figures you enter, so you can adjust "
            "before the payment date instead of after it."
        ),
    },
    {
        "channel": "social",
        "body": (
            "Freelance income is irregular. Your tax plan should not be. The Freelancer "
            "Tax Estimator gives you a transparent quarterly set-aside estimate in minutes. "
            "No income guarantees; results depend on your inputs."
        ),
    },
]


def content_production(task: dict[str, Any]) -> dict[str, Any]:
    payload = task.get("payload") or {}
    product = str(payload.get("product") or "freelancer-tax-estimator")
    return {
        "status": "done",
        "output": {
            "product": product,
            "variants": CONTENT_VARIANTS,
            "compliance": [
                "No income or savings guarantees.",
                "Not tax, legal, or financial advice.",
                "External publishing requires human approval.",
            ],
            "publish": False,
        },
        "sources": [],
        "approval_required": True,
    }


def payhip_ops(task: dict[str, Any]) -> dict[str, Any]:
    payload = task.get("payload") or {}
    product = str(payload.get("product") or "freelancer-tax-estimator")
    listing = {
        "platform": "payhip",
        "product": product,
        "title": "Freelancer Tax Estimator - Quarterly Set-Aside Planner",
        "description": (
            "A transparent quarterly tax set-aside estimator for freelancers. Enter "
            "income and deductible expenses, review the calculation, and plan your "
            "quarterly payment. This is an educational planning tool, not tax advice."
        ),
        "price_usd": 9.0,
        "currency": "USD",
        "tags": ["freelance", "taxes", "spreadsheet", "quarterly", "finance"],
        "deliverable": "freelancer-tax-estimator.zip",
        "status": "draft",
        "publish": False,
        "approval_required": True,
        "checklist": [
            "Upload the product ZIP and confirm the download works.",
            "Verify the price and refund policy in the Payhip dashboard.",
            "Confirm the disclaimer is visible on the listing.",
            "Obtain human approval before clicking publish.",
        ],
    }
    return {
        "status": "done",
        "output": listing,
        "sources": ["https://payhip.com"],
        "approval_required": True,
    }


def indiegogo_prep(task: dict[str, Any]) -> dict[str, Any]:
    payload = task.get("payload") or {}
    campaign = str(payload.get("campaign") or "Tekron Robotics")
    plan = {
        "platform": "indiegogo",
        "campaign": campaign,
        "title": "Tekron Robotics - Practical Automation for Small Teams",
        "tagline": "Affordable automation tools that help small teams do more with less.",
        "story_sections": [
            {
                "heading": "The problem",
                "body": (
                    "Small teams spend hours on repetitive research, reporting, and "
                    "product operations. Enterprise automation is priced and scoped for "
                    "large organizations."
                ),
            },
            {
                "heading": "The approach",
                "body": (
                    "Tekron builds focused, low-cost automation: research assistants, "
                    "digital product workflows, and practical reporting tools. The goal is "
                    "useful software that can be evaluated quickly."
                ),
            },
            {
                "heading": "What backers receive",
                "body": (
                    "Backer rewards are digital: early access, setup guides, and bundled "
                    "product licenses. No physical shipping is promised in this draft."
                ),
            },
            {
                "heading": "Use of funds",
                "body": (
                    "Draft allocation: product development, testing, documentation, and "
                    "platform fees. Final amounts require human review before launch."
                ),
            },
        ],
        "rewards": [
            {"name": "Supporter", "price_usd": 10, "items": ["Launch updates", "Digital thank-you"]},
            {"name": "Early Access", "price_usd": 29, "items": ["Early product access", "Setup guide"]},
            {"name": "Team Bundle", "price_usd": 99, "items": ["Three product licenses", "Priority questions"]},
        ],
        "budget_draft_usd": {
            "product_development": 2500,
            "testing_and_qa": 800,
            "documentation": 500,
            "platform_and_payment_fees": 700,
            "contingency": 500,
        },
        "timeline": [
            "Campaign draft and reward review",
            "Human approval and account verification",
            "Campaign launch",
            "Backer updates and delivery",
        ],
        "risks": [
            "Campaign dates and reward costs are draft estimates.",
            "No funds are collected until a human launches the campaign.",
            "Delivery dates depend on final product readiness.",
        ],
        "status": "draft",
        "publish": False,
        "approval_required": True,
    }
    return {
        "status": "done",
        "output": plan,
        "sources": ["https://www.indiegogo.com"],
        "approval_required": True,
    }


EXECUTORS = {
    "grant_research": grant_research,
    "resource_discovery": resource_discovery,
    "content_production": content_production,
    "payhip_ops": payhip_ops,
    "indiegogo_prep": indiegogo_prep,
}


def load_tasks() -> list[dict[str, Any]]:
    if not QUEUE.exists():
        return []
    data = json.loads(QUEUE.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        tasks = data.get("tasks") or []
    else:
        tasks = data
    return [task for task in tasks if isinstance(task, dict) and task.get("id")]


def ensure_daily_task(tasks: list[dict[str, Any]]) -> None:
    task_id = f"discovery-{DAY}"
    if any(task.get("id") == task_id for task in tasks):
        return
    tasks.append(
        {
            "id": task_id,
            "kind": "resource_discovery",
            "title": f"Daily free-resource discovery {DAY}",
            "payload": {
                "subject": "free grants, marketplaces and freelance demand for Tekron Robotics and freelancer digital tools"
            },
        }
    )


def write_report(results: list[dict[str, Any]]) -> None:
    lines = [
        f"# Tekron Remote Run - {STAMP}",
        "",
        f"Runner: GitHub Actions  ",
        f"Run: {RUN_URL or 'manual'}",
        "",
        "| Task | Kind | Status | Approval |",
        "|---|---|---|---|",
    ]
    for result in results:
        lines.append(
            f"| {result.get('task_id')} | {result.get('kind')} | "
            f"{result.get('status')} | {result.get('approval_required')} |"
        )
    lines += [
        "",
        "No publishing, spending, account changes, or grant submissions were performed.",
        "",
    ]
    (REPORTS / "REMOTE_RUN.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    tasks = load_tasks()
    ensure_daily_task(tasks)

    finished = {
        path.stem
        for path in RESULTS.glob("*.json")
        if path.name not in {"index.json", "latest.json"}
    }
    new_results: list[dict[str, Any]] = []
    for task in tasks:
        task_id = str(task["id"])
        if task_id in finished:
            continue
        kind = str(task.get("kind") or "")
        executor = EXECUTORS.get(kind)
        if executor is None:
            outcome = {
                "status": "error",
                "output": {},
                "sources": [],
                "approval_required": False,
                "error": f"unknown task kind: {kind}",
            }
        else:
            try:
                outcome = executor(task)
            except Exception as exc:  # noqa: BLE001 - record and continue
                outcome = {
                    "status": "error",
                    "output": {},
                    "sources": [],
                    "approval_required": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
        result = {
            "task_id": task_id,
            "kind": kind,
            "title": task.get("title"),
            "executed_at": STAMP,
            "runner": "github-actions",
            "run_url": RUN_URL,
            **outcome,
        }
        (RESULTS / f"{task_id}.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        new_results.append(result)
        print(f"{task_id}: {result['status']} ({kind})")

    all_results = []
    for path in sorted(RESULTS.glob("*.json")):
        if path.name in {"index.json", "latest.json"}:
            continue
        try:
            all_results.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001 - skip unreadable result
            continue
    index = {
        "generated_at": STAMP,
        "run_url": RUN_URL,
        "count": len(all_results),
        "results": all_results,
    }
    (RESULTS / "index.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    latest = {"generated_at": STAMP, "run_url": RUN_URL, "new_results": new_results}
    (RESULTS / "latest.json").write_text(
        json.dumps(latest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_report(all_results)
    print(f"remote worker finished: {len(new_results)} new, {len(all_results)} total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
