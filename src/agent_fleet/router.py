"""Cheap route decision: filter, specialist, budget, then a gate verdict.

The chief of staff is the router. Specialists receive work; they do not
open a second conversation with the human.
"""

from __future__ import annotations

from dataclasses import dataclass

from agent_fleet.gates import ActionQueue, ActionVerdict, GateClass, classify, evaluate
from agent_fleet.roster import AgentCard, get_agent, load_fleet


# First matching signal on the task wins. Keep this table explicit.
SIGNAL_TO_AGENT: tuple[tuple[str, str], ...] = (
    ("support", "sales_support"),
    ("ticket", "sales_support"),
    ("escalation", "sales_support"),
    ("quote", "sales_support"),
    ("order", "sales_support"),
    ("3pl", "operations"),
    ("warehouse", "operations"),
    ("vendor", "operations"),
    ("shipment", "operations"),
    ("replacement", "operations"),
    ("organic", "organic_content"),
    ("aeo", "organic_content"),
    ("social", "organic_content"),
    ("paid", "paid"),
    ("ad", "paid"),
    ("campaign", "paid"),
    ("metrics", "data"),
    ("scoreboard", "data"),
    ("digest", "data"),
    ("lead", "outreach"),
    ("prospect", "outreach"),
    ("outbound", "outreach"),
    ("plan", "chief_of_staff"),
    ("morning_brief", "chief_of_staff"),
)

_SIGNAL_MAP = dict(SIGNAL_TO_AGENT)


@dataclass(frozen=True)
class Task:
    task_id: str
    title: str
    body: str
    domain: str
    signals: tuple[str, ...]
    actions: tuple[str, ...]
    send_identity: str | None = None
    recipient_inbox: str | None = None
    why: str = ""
    expected_after: str = ""
    customer_payload: str | None = None


@dataclass(frozen=True)
class RouteDecision:
    task_id: str
    title: str
    filter: str
    agent_id: str
    budget: str
    why: str
    trace: tuple[str, ...]
    verdicts: tuple[ActionVerdict, ...]
    strictest_gate: str
    log_line: str
    queue_depth: int
    surfaced_task_id: str | None


def match_signal(signals: tuple[str, ...]) -> tuple[str, str]:
    """Return (signal, agent_id). Unmatched work stays with the chief of staff."""

    for signal in signals:
        agent_id = _SIGNAL_MAP.get(signal)
        if agent_id is not None:
            return signal, agent_id
    return "unmatched", "chief_of_staff"


def choose_budget(agent_id: str, actions: tuple[str, ...]) -> tuple[str, str]:
    external = [name for name in actions if classify(name) is not GateClass.SHIP]
    if agent_id == "data" and not external:
        return "S", "inline scoreboard read"
    if agent_id == "chief_of_staff" and not external and len(actions) <= 2:
        return "S", "routing decision only"
    return "M", "one specialist worker"


def strictest_gate(verdicts: tuple[ActionVerdict, ...]) -> str:
    statuses = {item.status for item in verdicts}
    if "never" in statuses:
        return "never"
    if "blocked" in statuses:
        return "blocked"
    if "queued" in statuses:
        return "gate"
    return "ship"


def route(
    task: Task,
    *,
    queue: ActionQueue | None = None,
    on_date: str = "2026-01-15",
    approved: bool = False,
    delivery_confirmed: bool = False,
) -> RouteDecision:
    """Filter, route, and judge. Gated payloads enter ``queue`` when it is passed."""

    fleet = load_fleet()
    known_domains = set(fleet.identities)
    if not task.body.strip():
        filter_name, filter_why = "stop", "empty task"
    elif task.domain not in known_domains:
        filter_name, filter_why = "stop", "unknown domain"
    else:
        filter_name, filter_why = "pass", "in-scope DTC work"

    signal, agent_id = match_signal(task.signals)
    agent: AgentCard = get_agent(agent_id)
    budget, budget_why = choose_budget(agent_id, task.actions)
    irreversible = any(classify(name) is not GateClass.SHIP for name in task.actions)

    verdicts: list[ActionVerdict] = []
    if filter_name == "pass":
        for action in task.actions:
            verdict = evaluate(
                agent,
                task_id=task.task_id,
                title=task.title,
                domain=task.domain,
                action=action,
                send_identity=task.send_identity,
                recipient_inbox=task.recipient_inbox,
                why=task.why,
                expected_after=task.expected_after,
                customer_payload=task.customer_payload,
                approved=approved,
                delivery_confirmed=delivery_confirmed,
            )
            verdicts.append(verdict)
            if queue is not None and verdict.payload is not None and verdict.payload.queued:
                queue.enqueue(verdict.payload)

    verdict_tuple = tuple(verdicts)
    gate_name = "blocked" if filter_name == "stop" else strictest_gate(verdict_tuple)
    if signal == "unmatched":
        route_why = "no specialist signal; chief of staff holds the work"
        route_line = "route: chief_of_staff kept unmatched work"
    elif agent_id == "chief_of_staff":
        route_why = f"signal {signal} stays with the chief of staff"
        route_line = f"route: chief_of_staff kept the work ({signal})"
    else:
        route_why = f"signal {signal} belongs to {agent.name}"
        route_line = f"route: chief_of_staff -> {agent_id} via {signal}"

    log_line = (
        f"{on_date} | {task.title} | filter={filter_name} | route={agent_id} "
        f"| gate={gate_name} | budget={budget} | why={route_why}"
    )
    trace = [
        (
            f"state: {task.title} | domain={task.domain} | "
            f"irreversible={str(irreversible).lower()} | on_disk=team-file"
        ),
        f"filter: {filter_name} | {filter_why}",
        f"team-file: {fleet.company_name} | knowledge={fleet.knowledge_base}",
        route_line,
        f"budget: {budget} | {budget_why}",
    ]
    for verdict in verdict_tuple:
        detail = verdict.reason or "ok"
        trace.append(f"verdict: {verdict.action} | {verdict.gate} | {verdict.status} | {detail}")
    trace.append(log_line)

    depth = 0 if queue is None else queue.depth
    surfaced_payload = None if queue is None else queue.surface()
    surfaced = None if surfaced_payload is None else surfaced_payload.task_id

    return RouteDecision(
        task_id=task.task_id,
        title=task.title,
        filter=filter_name,
        agent_id=agent_id,
        budget=budget,
        why=route_why,
        trace=tuple(trace),
        verdicts=verdict_tuple,
        strictest_gate=gate_name,
        log_line=log_line,
        queue_depth=depth,
        surfaced_task_id=surfaced,
    )
