"""Team file for a fictional DTC brand.

Every name, mailbox, order, and figure in this module is generic sample data.
There are no real companies, customers, private URLs, or credentials.
"""

from __future__ import annotations

from dataclasses import dataclass


COMPANY_NAME = "Example Atelier"

# One sending identity per domain. Company work cannot borrow another inbox.
DOMAIN_COMPANY = "company"
DOMAIN_OTHER = "other_business"
DOMAIN_PERSONAL = "personal"


@dataclass(frozen=True)
class SendIdentity:
    domain: str
    address: str
    display_name: str


@dataclass(frozen=True)
class AgentCard:
    """Four-line hire card plus the actions and inboxes the role may touch."""

    agent_id: str
    name: str
    owns: str
    works_from: tuple[str, ...]
    done_looks_like: str
    never: str
    allowed_actions: frozenset[str]
    send_domains: frozenset[str]
    hard_stop: str


@dataclass(frozen=True)
class FleetConfig:
    company_name: str
    agents: tuple[AgentCard, ...]
    identities: dict[str, SendIdentity]
    knowledge_base: str
    gate_names: tuple[str, ...]


SEND_IDENTITIES: dict[str, SendIdentity] = {
    DOMAIN_COMPANY: SendIdentity(
        DOMAIN_COMPANY,
        "care@example-atelier.example",
        "Example Atelier Care",
    ),
    DOMAIN_OTHER: SendIdentity(
        DOMAIN_OTHER,
        "studio@example-side.example",
        "Example Side Studio",
    ),
    DOMAIN_PERSONAL: SendIdentity(
        DOMAIN_PERSONAL,
        "owner@personal.example",
        "Owner",
    ),
}

IDENTITY_BY_ADDRESS: dict[str, SendIdentity] = {
    item.address: item for item in SEND_IDENTITIES.values()
}


def _card(
    agent_id: str,
    name: str,
    owns: str,
    works_from: tuple[str, ...],
    done_looks_like: str,
    never: str,
    allowed_actions: set[str],
    hard_stop: str,
) -> AgentCard:
    return AgentCard(
        agent_id=agent_id,
        name=name,
        owns=owns,
        works_from=works_from,
        done_looks_like=done_looks_like,
        never=never,
        allowed_actions=frozenset(allowed_actions),
        send_domains=frozenset({DOMAIN_COMPANY}),
        hard_stop=hard_stop,
    )


# Chief of staff plus six specialists. The human still has one front door
# above this roster; specialists do not open a second line to the operator.
AGENTS: tuple[AgentCard, ...] = (
    _card(
        "chief_of_staff",
        "Chief of staff",
        "All company work: plan, split, verify, and the morning brief.",
        ("team file", "shared knowledge base", "action queue"),
        "One owner per piece, a gate verdict, and a one-line audit.",
        "Message the human directly, or send, spend, sign, or publish.",
        {"plan", "route", "verify", "internal_summary", "digest"},
        "Talking to the human directly; any send, spend, or publish.",
    ),
    _card(
        "sales_support",
        "Sales and support",
        "Support-ticket and quote drafts, plus order lookups.",
        ("helpdesk", "store admin", "company drafts"),
        "A draft reply in the company drafts folder, with the order facts checked.",
        "Sending to a customer, refunding, or exporting customer lists.",
        {"draft_reply", "lookup_order", "internal_note", "send_customer"},
        "Sending to a customer.",
    ),
    _card(
        "operations",
        "Operations",
        "Shipping, warehouse, and vendor issues.",
        ("store admin", "vendor desk", "company drafts"),
        "A vendor draft that names the shipment and the part.",
        "Sending to a vendor, or paying an invoice.",
        {"draft_vendor", "lookup_shipment", "internal_note", "send_vendor"},
        "Sending to a vendor.",
    ),
    _card(
        "organic_content",
        "Organic content",
        "Social posts and answer-engine briefs.",
        ("content desk", "shared knowledge base", "company drafts"),
        "A brief and a post draft waiting on publish approval.",
        "Publishing.",
        {"draft_post", "brief", "internal_note", "publish_post"},
        "Publishing.",
    ),
    _card(
        "paid",
        "Paid",
        "Ad and email/SMS campaign drafts, and performance reads.",
        ("ads desk", "campaign desk", "company drafts"),
        "A campaign draft with spend and publish still queued.",
        "Spending or publishing without an explicit yes.",
        {
            "draft_ad",
            "draft_campaign",
            "read_performance",
            "internal_note",
            "spend",
            "publish_ad",
            "send",
        },
        "Spending or publishing.",
    ),
    _card(
        "data",
        "Data",
        "The one trusted company scoreboard.",
        ("metrics cache", "shared knowledge base"),
        "An internal digest of sample scoreboard figures. Nothing is sent.",
        "Spending, or treating an unverified figure as current.",
        {"lookup_metrics", "digest", "internal_summary", "spend"},
        "Spending.",
    ),
    _card(
        "outreach",
        "Outreach",
        "Lead lists and prospecting drafts.",
        ("crm", "company drafts"),
        "A qualified lead note and a draft that has not been sent.",
        "Sending to a prospect.",
        {"draft_outreach", "qualify_lead", "internal_note", "send_lead"},
        "Sending.",
    ),
)

AGENTS_BY_ID: dict[str, AgentCard] = {card.agent_id: card for card in AGENTS}

FLEET = FleetConfig(
    company_name=COMPANY_NAME,
    agents=AGENTS,
    identities=SEND_IDENTITIES,
    knowledge_base="company-only product, policy, and verified-claim notes",
    gate_names=("send", "spend", "publish"),
)


def load_fleet() -> FleetConfig:
    """Reload the team file. Every agent reads this before it acts."""

    return FLEET


def get_agent(agent_id: str) -> AgentCard:
    try:
        return AGENTS_BY_ID[agent_id]
    except KeyError as exc:
        known = ", ".join(AGENTS_BY_ID)
        raise KeyError(f"unknown agent {agent_id!r}; known: {known}") from exc
