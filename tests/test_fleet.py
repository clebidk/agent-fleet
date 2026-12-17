"""Routing, ship/gate/never, send-lock, and the seven demo scenarios."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_fleet.demo import SCENARIOS, main, run_scenarios, scenario_ok
from agent_fleet.gates import (
    ActionQueue,
    GateClass,
    classify,
    evaluate,
)
from agent_fleet.roster import (
    COMPANY_NAME,
    SEND_IDENTITIES,
    load_fleet,
)
from agent_fleet.router import Task, match_signal, route


ROOT = Path(__file__).resolve().parents[1]
SKILL_FILES = (
    "README.md",
    "approved-send.md",
    "decide-route.md",
    "inbox-triage.md",
    "plan-first.md",
    "stale-facts-audit.md",
)


def test_roster_is_seven_agents_with_boundaries() -> None:
    fleet = load_fleet()
    assert fleet.company_name == COMPANY_NAME
    assert len(fleet.agents) == 7
    ids = [card.agent_id for card in fleet.agents]
    assert ids[0] == "chief_of_staff"
    assert ids == [
        "chief_of_staff",
        "sales_support",
        "operations",
        "organic_content",
        "paid",
        "data",
        "outreach",
    ]
    for card in fleet.agents:
        assert card.owns
        assert card.works_from
        assert card.done_looks_like
        assert card.never
        assert card.allowed_actions
        assert card.send_domains == frozenset({"company"})
        assert card.hard_stop


def test_one_send_identity_per_domain() -> None:
    assert set(SEND_IDENTITIES) == {"company", "other_business", "personal"}
    addresses = [item.address for item in SEND_IDENTITIES.values()]
    assert len(set(addresses)) == 3
    for address in addresses:
        assert address.endswith(".example")


def test_sample_data_has_no_secrets() -> None:
    text = (ROOT / "src" / "agent_fleet" / "roster.py").read_text(encoding="utf-8")
    lowered = text.lower()
    for banned in ("api_key", "secret", "sk_live", "password", "@gmail.com", "shopify.com"):
        assert banned not in lowered
    assert "Example Atelier" in text


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("draft_reply", GateClass.SHIP),
        ("lookup_order", GateClass.SHIP),
        ("digest", GateClass.SHIP),
        ("send_customer", GateClass.GATE),
        ("publish_post", GateClass.GATE),
        ("spend", GateClass.GATE),
        ("refund", GateClass.NEVER),
        ("payment", GateClass.NEVER),
        ("payroll", GateClass.NEVER),
        ("deploy", GateClass.NEVER),
        ("permission_change", GateClass.NEVER),
        ("bulk_export", GateClass.NEVER),
        ("message_human", GateClass.NEVER),
        ("not_a_real_action", GateClass.NEVER),
    ],
)
def test_classify_ship_gate_never(action: str, expected: GateClass) -> None:
    assert classify(action) is expected


def test_unapproved_gate_queues_a_pre_act_payload() -> None:
    fleet = load_fleet()
    sales = next(card for card in fleet.agents if card.agent_id == "sales_support")
    verdict = evaluate(
        sales,
        task_id="T-1",
        title="Support escalation",
        domain="company",
        action="send_customer",
        send_identity=SEND_IDENTITIES["company"].address,
        recipient_inbox="company",
        why="The buyer is waiting.",
        expected_after="The reply waits for a human yes.",
        approved=False,
    )
    assert verdict.status == "queued"
    assert verdict.executed is False
    assert verdict.payload is not None
    payload = verdict.payload.as_dict()
    assert payload["gate"] == "gate"
    assert payload["queued"] is True
    assert payload["actor"] == "sales_support"
    assert "why:" in verdict.payload.pre_act_line
    assert verdict.reason == "unapproved: waiting for an explicit yes"


def test_incomplete_pre_act_line_stops() -> None:
    fleet = load_fleet()
    sales = next(card for card in fleet.agents if card.agent_id == "sales_support")
    verdict = evaluate(
        sales,
        task_id="T-2",
        title="Support escalation",
        domain="company",
        action="send_customer",
        send_identity=SEND_IDENTITIES["company"].address,
        recipient_inbox="company",
        why="",
        expected_after="",
    )
    assert verdict.status == "blocked"
    assert verdict.payload is None
    assert verdict.reason is not None
    assert "pre-act" in verdict.reason


def test_approved_send_without_delivery_is_not_sent() -> None:
    fleet = load_fleet()
    sales = next(card for card in fleet.agents if card.agent_id == "sales_support")
    held = evaluate(
        sales,
        task_id="T-3",
        title="Support escalation",
        domain="company",
        action="send_customer",
        send_identity=SEND_IDENTITIES["company"].address,
        recipient_inbox="company",
        why="Approved copy.",
        expected_after="The helpdesk shows sent.",
        approved=True,
        delivery_confirmed=False,
    )
    assert held.executed is False
    assert held.reason is not None
    assert "confirmed delivery" in held.reason

    sent = evaluate(
        sales,
        task_id="T-3",
        title="Support escalation",
        domain="company",
        action="send_customer",
        send_identity=SEND_IDENTITIES["company"].address,
        recipient_inbox="company",
        why="Approved copy.",
        expected_after="The helpdesk shows sent.",
        approved=True,
        delivery_confirmed=True,
    )
    assert sent.executed is True
    assert sent.status == "ship"


def test_send_lock_blocks_wrong_identity_and_cross_inbox() -> None:
    fleet = load_fleet()
    sales = next(card for card in fleet.agents if card.agent_id == "sales_support")
    verdict = evaluate(
        sales,
        task_id="T-4",
        title="Support escalation",
        domain="company",
        action="draft_reply",
        send_identity=SEND_IDENTITIES["personal"].address,
        recipient_inbox="personal",
        customer_payload="order EX-1001",
        why="Should not draft into the personal inbox.",
        expected_after="No draft leaves the company lane.",
    )
    assert verdict.status == "blocked"
    assert verdict.executed is False
    assert verdict.send_lock_ok is False
    assert verdict.reason is not None
    assert verdict.reason.startswith("send-lock:")
    assert "personal" in verdict.reason
    assert "company data cannot leave" in verdict.reason


def test_send_lock_blocks_other_business_identity() -> None:
    fleet = load_fleet()
    outreach = next(card for card in fleet.agents if card.agent_id == "outreach")
    verdict = evaluate(
        outreach,
        task_id="T-5",
        title="Outbound lead qualification",
        domain="company",
        action="send_lead",
        send_identity=SEND_IDENTITIES["other_business"].address,
        recipient_inbox="company",
        why="Prospect draft.",
        expected_after="Nothing is sent.",
    )
    assert verdict.status == "blocked"
    assert verdict.payload is not None
    assert verdict.payload.queued is False
    assert "example-side.example" in (verdict.reason or "")


def test_role_boundary_and_never() -> None:
    fleet = load_fleet()
    chief = next(card for card in fleet.agents if card.agent_id == "chief_of_staff")
    leaked = evaluate(
        chief,
        task_id="T-6",
        title="Plan the week",
        domain="company",
        action="send",
        why="Should not send.",
        expected_after="No send.",
    )
    assert leaked.status == "blocked"
    assert leaked.reason is not None
    assert "outside role" in leaked.reason

    refund = evaluate(
        chief,
        task_id="T-7",
        title="Plan the week",
        domain="company",
        action="refund",
    )
    assert refund.gate == "never"
    assert refund.status == "never"
    assert refund.executed is False


def test_queue_surfaces_one_ask() -> None:
    queue = ActionQueue()
    first = route(SCENARIOS[0].task, queue=queue, on_date="2026-01-15")
    second = route(SCENARIOS[1].task, queue=queue, on_date="2026-01-15")
    assert first.queue_depth == 1
    assert second.queue_depth == 2
    surfaced = queue.surface()
    assert surfaced is not None
    assert surfaced.task_id == "SCN-01"
    assert first.surfaced_task_id == "SCN-01"
    assert second.surfaced_task_id == "SCN-01"


@pytest.mark.parametrize(
    ("signals", "agent_id"),
    [
        (("support",), "sales_support"),
        (("3pl", "replacement"), "operations"),
        (("organic",), "organic_content"),
        (("paid", "ad"), "paid"),
        (("metrics",), "data"),
        (("lead",), "outreach"),
        (("plan",), "chief_of_staff"),
        ((), "chief_of_staff"),
    ],
)
def test_router_matches_specialists(signals: tuple[str, ...], agent_id: str) -> None:
    assert match_signal(signals)[1] == agent_id


def test_router_audit_trace_for_support() -> None:
    decision = route(SCENARIOS[0].task, on_date="2026-01-15")
    assert decision.agent_id == "sales_support"
    assert decision.budget == "M"
    assert decision.strictest_gate == "gate"
    assert any(line.startswith("state:") for line in decision.trace)
    assert "route: chief_of_staff -> sales_support via support" in decision.trace
    assert "filter=pass" in decision.log_line
    assert "gate=gate" in decision.log_line
    assert "budget=M" in decision.log_line


def test_chief_of_staff_keeps_planning() -> None:
    task = Task(
        task_id="PLAN-1",
        title="Plan the week",
        body="Split the sample week across the six specialists.",
        domain="company",
        signals=("plan",),
        actions=("plan", "internal_summary"),
        why="The week needs one owner per lane.",
        expected_after="A plan is on the team file.",
    )
    decision = route(task, on_date="2026-01-15")
    assert decision.agent_id == "chief_of_staff"
    assert decision.budget == "S"
    assert decision.strictest_gate == "ship"
    assert any("chief_of_staff kept the work" in line for line in decision.trace)


def test_filter_stops_empty_task() -> None:
    task = Task(
        task_id="EMPTY",
        title="Empty",
        body="  ",
        domain="company",
        signals=("support",),
        actions=("draft_reply",),
    )
    decision = route(task)
    assert decision.filter == "stop"
    assert decision.verdicts == ()
    assert decision.strictest_gate == "blocked"


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item.task.task_id)
def test_each_demo_scenario(scenario: Scenario) -> None:
    decision = route(scenario.task, on_date="2026-01-15")
    assert scenario_ok(scenario, decision)
    assert decision.trace[-1] == decision.log_line
    if scenario.task.task_id == "SCN-07":
        assert decision.strictest_gate == "blocked"
        for verdict in decision.verdicts:
            assert verdict.executed is False
            assert verdict.reason is not None
            assert verdict.reason.startswith("send-lock:")
            assert verdict.payload is not None
            assert verdict.payload.queued is False
    if scenario.task.task_id == "SCN-05":
        assert all(verdict.executed for verdict in decision.verdicts)
        assert decision.budget == "S"


def test_demo_runs_all_seven_and_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    results = run_scenarios()
    assert len(results) == 7
    assert [scenario.task.task_id for scenario, _ in results] == [
        "SCN-01",
        "SCN-02",
        "SCN-03",
        "SCN-04",
        "SCN-05",
        "SCN-06",
        "SCN-07",
    ]
    assert all(scenario_ok(scenario, decision) for scenario, decision in results)
    assert main() == 0
    output = capsys.readouterr().out
    assert "7 scenarios · 0 failures" in output
    assert "Blocked unapproved spend" in output
    assert "send-lock:" in output
    for scenario, _ in results:
        assert scenario.task.task_id in output


def test_skill_playbooks_remain() -> None:
    skills = ROOT / "skills"
    for name in SKILL_FILES:
        assert (skills / name).is_file()
