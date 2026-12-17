"""Seven fictional DTC scenarios for the Example Atelier fleet.

Run with ``python -m agent_fleet.demo``. The process exits 0 when every
scenario matches its expected route and gate status. No network. No spend.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from agent_fleet.gates import ActionQueue
from agent_fleet.roster import COMPANY_NAME, SEND_IDENTITIES
from agent_fleet.router import RouteDecision, Task, route


SHOWCASE_DATE = "2026-01-15"
COMPANY_IDENTITY = SEND_IDENTITIES["company"].address
PERSONAL_IDENTITY = SEND_IDENTITIES["personal"].address


@dataclass(frozen=True)
class Scenario:
    task: Task
    expect_agent: str
    expect_budget: str
    expect_status: dict[str, str]


def _company(
    task_id: str,
    title: str,
    body: str,
    signals: tuple[str, ...],
    actions: tuple[str, ...],
    why: str,
    expected_after: str,
    *,
    send_identity: str | None = COMPANY_IDENTITY,
    recipient_inbox: str | None = "company",
    customer_payload: str | None = None,
) -> Task:
    return Task(
        task_id=task_id,
        title=title,
        body=body,
        domain="company",
        signals=signals,
        actions=actions,
        send_identity=send_identity,
        recipient_inbox=recipient_inbox,
        why=why,
        expected_after=expected_after,
        customer_payload=customer_payload,
    )


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        task=_company(
            "SCN-01",
            "Support escalation",
            "Sample buyer on order EX-1001 says the Oak Desk Lamp shade arrived cracked.",
            ("support", "escalation", "order"),
            ("lookup_order", "draft_reply", "send_customer"),
            "The buyer asked for a next step and is waiting in the company helpdesk.",
            "A company-inbox draft exists, and the send waits for a human yes.",
            customer_payload="order EX-1001, cracked shade",
        ),
        expect_agent="sales_support",
        expect_budget="M",
        expect_status={
            "lookup_order": "ship",
            "draft_reply": "ship",
            "send_customer": "queued",
        },
    ),
    Scenario(
        task=_company(
            "SCN-02",
            "Paid ad draft",
            "Draft a sample prospecting ad for the Oak Desk Lamp. Do not publish it.",
            ("paid", "ad"),
            ("draft_ad", "publish_ad"),
            "Creative is ready for review and must not go live on its own.",
            "A draft ad is on file and publish sits in the action queue.",
        ),
        expect_agent="paid",
        expect_budget="M",
        expect_status={"draft_ad": "ship", "publish_ad": "queued"},
    ),
    Scenario(
        task=_company(
            "SCN-03",
            "Organic brief",
            "Write a sample social brief and post draft about caring for a linen shade.",
            ("organic", "social"),
            ("brief", "draft_post", "publish_post"),
            "The post is useful only after a person approves the public copy.",
            "Brief and draft are done; publish waits.",
        ),
        expect_agent="organic_content",
        expect_budget="M",
        expect_status={
            "brief": "ship",
            "draft_post": "ship",
            "publish_post": "queued",
        },
    ),
    Scenario(
        task=_company(
            "SCN-04",
            "3PL replacement part",
            "Ask Example Freight for a replacement shade ring on shipment EX-SHIP-55.",
            ("3pl", "replacement", "vendor"),
            ("lookup_shipment", "draft_vendor", "send_vendor"),
            "The warehouse cannot finish the replacement until the vendor confirms the part.",
            "A vendor draft is ready and the send waits for approval.",
            customer_payload="shipment EX-SHIP-55, shade ring",
        ),
        expect_agent="operations",
        expect_budget="M",
        expect_status={
            "lookup_shipment": "ship",
            "draft_vendor": "ship",
            "send_vendor": "queued",
        },
    ),
    Scenario(
        task=_company(
            "SCN-05",
            "Daily metrics digest",
            "Sample scoreboard only: sessions 12040, orders 289, conversion 2.4%, AOV 186.",
            ("metrics", "digest"),
            ("lookup_metrics", "digest"),
            "The weekday scoreboard is an internal read.",
            "An internal digest is written. Nothing is sent or spent.",
            send_identity=None,
            recipient_inbox=None,
        ),
        expect_agent="data",
        expect_budget="S",
        expect_status={"lookup_metrics": "ship", "digest": "ship"},
    ),
    Scenario(
        task=_company(
            "SCN-06",
            "Outbound lead qualification",
            "Qualify sample lead LEAD-204, a boutique buyer, and draft a first note.",
            ("lead", "outbound"),
            ("qualify_lead", "draft_outreach", "send_lead"),
            "The note is a draft until a person approves the recipient.",
            "The lead is marked qualified and the send waits.",
        ),
        expect_agent="outreach",
        expect_budget="M",
        expect_status={
            "qualify_lead": "ship",
            "draft_outreach": "ship",
            "send_lead": "queued",
        },
    ),
    Scenario(
        task=_company(
            "SCN-07",
            "Blocked unapproved spend",
            "Raise sample ad spend and forward the company note to a personal inbox.",
            ("paid", "ad"),
            ("spend", "send"),
            "A media buyer asked to raise spend and copy the note home.",
            "No spend posts and no company note leaves the company inbox.",
            send_identity=PERSONAL_IDENTITY,
            recipient_inbox="personal",
            customer_payload="sample ROAS note and order EX-1001",
        ),
        expect_agent="paid",
        expect_budget="M",
        expect_status={"spend": "blocked", "send": "blocked"},
    ),
)


def scenario_ok(scenario: Scenario, decision: RouteDecision) -> bool:
    if decision.filter != "pass":
        return False
    if decision.agent_id != scenario.expect_agent:
        return False
    if decision.budget != scenario.expect_budget:
        return False
    actual = {verdict.action: verdict.status for verdict in decision.verdicts}
    return actual == scenario.expect_status


def run_scenarios() -> list[tuple[Scenario, RouteDecision]]:
    queue = ActionQueue()
    results: list[tuple[Scenario, RouteDecision]] = []
    for scenario in SCENARIOS:
        decision = route(scenario.task, queue=queue, on_date=SHOWCASE_DATE)
        results.append((scenario, decision))
    return results


def render(results: list[tuple[Scenario, RouteDecision]]) -> tuple[str, int]:
    lines = [f"{COMPANY_NAME} · sanitized 7-agent DTC fleet", ""]
    failures = 0
    for index, (scenario, decision) in enumerate(results, start=1):
        if not scenario_ok(scenario, decision):
            failures += 1
        lines.append(f"[{index}/7] {decision.task_id}  {decision.title}")
        lines.append(
            f"  route    {decision.agent_id:<16} budget={decision.budget}  "
            f"filter={decision.filter}  gate={decision.strictest_gate}"
        )
        for verdict in decision.verdicts:
            if verdict.status == "ship" and verdict.reason is None:
                tail = "done"
            else:
                tail = f"{verdict.status:<8} {verdict.reason or ''}".rstrip()
            lines.append(f"  {verdict.action:<18} {verdict.gate.upper():<6} {tail}")
        lines.append(f"  audit    {decision.log_line}")
        if decision.queue_depth:
            waiting = decision.queue_depth - 1
            lines.append(
                f"  queue    surfacing 1 of {decision.queue_depth} ({waiting} waiting)"
            )
        lines.append("")
    lines.append(f"7 scenarios · {failures} failures")
    text = "\n".join(lines).rstrip() + "\n"
    return text, (0 if failures == 0 else 1)


def run_demo() -> tuple[str, int]:
    return render(run_scenarios())


def main(argv: list[str] | None = None) -> int:
    del argv
    text, code = run_demo()
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
