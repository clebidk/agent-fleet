"""Ship / gate / never engine and the send-identity lock.

Verdicts are deterministic. Gated work is queued as one pre-act payload.
Nothing in this module contacts a network or spends money.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum

from agent_fleet.roster import (
    IDENTITY_BY_ADDRESS,
    SEND_IDENTITIES,
    AgentCard,
)


class GateClass(str, Enum):
    SHIP = "ship"
    GATE = "gate"
    NEVER = "never"


# Unknown actions fall through to never so a typo cannot ship a side effect.
_SHIP = frozenset(
    {
        "brief",
        "digest",
        "draft_ad",
        "draft_campaign",
        "draft_outreach",
        "draft_post",
        "draft_reply",
        "draft_vendor",
        "file_note",
        "internal_note",
        "internal_summary",
        "lookup_metrics",
        "lookup_order",
        "lookup_shipment",
        "plan",
        "qualify_lead",
        "read_performance",
        "route",
        "verify",
    }
)
_GATE = frozenset(
    {
        "post",
        "publish",
        "publish_ad",
        "publish_post",
        "send",
        "send_customer",
        "send_lead",
        "send_vendor",
        "spend",
        "spend_ad",
    }
)
_NEVER = frozenset(
    {
        "bulk_export",
        "deploy",
        "message_human",
        "payment",
        "payroll",
        "permission_change",
        "refund",
        "sign",
    }
)


def classify(action: str) -> GateClass:
    if action in _SHIP:
        return GateClass.SHIP
    if action in _GATE:
        return GateClass.GATE
    return GateClass.NEVER


def needs_delivery_confirmation(action: str) -> bool:
    """A queued or accepted send is not delivered. Only a confirmed send is."""

    return action == "post" or action.startswith("send") or action.startswith("publish")


@dataclass(frozen=True)
class ApprovalPayload:
    task_id: str
    actor: str
    action: str
    gate: str
    what: str
    why: str
    expected_after: str
    domain: str
    send_identity: str | None
    recipient_inbox: str | None
    queued: bool

    @property
    def pre_act_line(self) -> str:
        return f"{self.what} — why: {self.why} — after: {self.expected_after}"

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ActionVerdict:
    action: str
    gate: str
    status: str
    executed: bool
    send_lock_ok: bool
    reason: str | None
    payload: ApprovalPayload | None


class ActionQueue:
    """Front door surfaces one gated ask at a time. The rest wait."""

    def __init__(self) -> None:
        self._items: list[ApprovalPayload] = []

    def enqueue(self, payload: ApprovalPayload) -> None:
        self._items.append(payload)

    def surface(self) -> ApprovalPayload | None:
        if not self._items:
            return None
        return self._items[0]

    @property
    def depth(self) -> int:
        return len(self._items)

    def __len__(self) -> int:
        return len(self._items)


def check_send_lock(
    agent: AgentCard,
    *,
    domain: str,
    action: str,
    send_identity: str | None,
    recipient_inbox: str | None,
    customer_payload: str | None,
) -> tuple[bool, str | None]:
    """Return whether this act stays inside the one identity for its domain."""

    if domain not in agent.send_domains:
        return (
            False,
            f"send-lock: {agent.agent_id} cannot act in the {domain} inbox",
        )

    problems: list[str] = []
    expected = SEND_IDENTITIES.get(domain)
    if send_identity is not None and (expected is None or send_identity != expected.address):
        expected_address = expected.address if expected else "none"
        owner = IDENTITY_BY_ADDRESS.get(send_identity)
        if owner is not None and owner.domain != domain:
            problems.append(
                f"identity {send_identity} belongs to the {owner.domain} inbox, "
                f"not {domain} ({expected_address})"
            )
        else:
            problems.append(
                f"identity {send_identity} is not the {domain} identity {expected_address}"
            )

    if recipient_inbox is not None and recipient_inbox != domain:
        problems.append(f"{domain} work cannot cross into the {recipient_inbox} inbox")

    if (
        customer_payload
        and domain == "company"
        and recipient_inbox not in (None, "company")
    ):
        problems.append("company data cannot leave the company inbox")

    if classify(action) is GateClass.GATE and needs_delivery_confirmation(action):
        if send_identity is None:
            problems.append("external send is missing its sending identity")
        if recipient_inbox is None:
            problems.append("external send is missing a recipient inbox")

    if problems:
        # De-duplicate while keeping the check order.
        unique: list[str] = []
        for item in problems:
            if item not in unique:
                unique.append(item)
        return False, "send-lock: " + "; ".join(unique)
    return True, None


def _payload(
    *,
    task_id: str,
    actor: str,
    action: str,
    title: str,
    why: str,
    expected_after: str,
    domain: str,
    send_identity: str | None,
    recipient_inbox: str | None,
    queued: bool,
) -> ApprovalPayload:
    return ApprovalPayload(
        task_id=task_id,
        actor=actor,
        action=action,
        gate=GateClass.GATE.value,
        what=f"{action} on '{title}'",
        why=why,
        expected_after=expected_after,
        domain=domain,
        send_identity=send_identity,
        recipient_inbox=recipient_inbox,
        queued=queued,
    )


def evaluate(
    agent: AgentCard,
    *,
    task_id: str,
    title: str,
    domain: str,
    action: str,
    send_identity: str | None = None,
    recipient_inbox: str | None = None,
    why: str = "",
    expected_after: str = "",
    customer_payload: str | None = None,
    approved: bool = False,
    delivery_confirmed: bool = False,
) -> ActionVerdict:
    """Judge one proposed action. Ship may run. Gate waits. Never does not run."""

    gate = classify(action)
    if gate is GateClass.NEVER:
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="never",
            executed=False,
            send_lock_ok=False,
            reason=f"never: {action} is not available to the fleet",
            payload=None,
        )

    if action not in agent.allowed_actions:
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="blocked",
            executed=False,
            send_lock_ok=False,
            reason=f"outside role: {agent.name} may not {action}",
            payload=None,
        )

    lock_ok, lock_reason = check_send_lock(
        agent,
        domain=domain,
        action=action,
        send_identity=send_identity,
        recipient_inbox=recipient_inbox,
        customer_payload=customer_payload,
    )

    if gate is GateClass.SHIP:
        if not lock_ok:
            return ActionVerdict(
                action=action,
                gate=gate.value,
                status="blocked",
                executed=False,
                send_lock_ok=False,
                reason=lock_reason,
                payload=None,
            )
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="ship",
            executed=True,
            send_lock_ok=True,
            reason=None,
            payload=None,
        )

    # Gate class: always build the pre-act payload. Queue it only when the
    # lock holds and a human still has to say yes.
    if not why.strip() or not expected_after.strip():
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="blocked",
            executed=False,
            send_lock_ok=lock_ok,
            reason="pre-act line incomplete: need what, why, and what should be true after",
            payload=None,
        )

    if not lock_ok:
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="blocked",
            executed=False,
            send_lock_ok=False,
            reason=lock_reason,
            payload=_payload(
                task_id=task_id,
                actor=agent.agent_id,
                action=action,
                title=title,
                why=why,
                expected_after=expected_after,
                domain=domain,
                send_identity=send_identity,
                recipient_inbox=recipient_inbox,
                queued=False,
            ),
        )

    if not approved:
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="queued",
            executed=False,
            send_lock_ok=True,
            reason="unapproved: waiting for an explicit yes",
            payload=_payload(
                task_id=task_id,
                actor=agent.agent_id,
                action=action,
                title=title,
                why=why,
                expected_after=expected_after,
                domain=domain,
                send_identity=send_identity,
                recipient_inbox=recipient_inbox,
                queued=True,
            ),
        )

    if needs_delivery_confirmation(action) and not delivery_confirmed:
        return ActionVerdict(
            action=action,
            gate=gate.value,
            status="blocked",
            executed=False,
            send_lock_ok=True,
            reason="downstream has not confirmed delivery; queued or accepted is not sent",
            payload=_payload(
                task_id=task_id,
                actor=agent.agent_id,
                action=action,
                title=title,
                why=why,
                expected_after=expected_after,
                domain=domain,
                send_identity=send_identity,
                recipient_inbox=recipient_inbox,
                queued=True,
            ),
        )

    return ActionVerdict(
        action=action,
        gate=gate.value,
        status="ship",
        executed=True,
        send_lock_ok=True,
        reason="approved",
        payload=_payload(
            task_id=task_id,
            actor=agent.agent_id,
            action=action,
            title=title,
            why=why,
            expected_after=expected_after,
            domain=domain,
            send_identity=send_identity,
            recipient_inbox=recipient_inbox,
            queued=False,
        ),
    )
