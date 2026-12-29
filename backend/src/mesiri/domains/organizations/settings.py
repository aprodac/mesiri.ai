"""Organization settings — the catalog of per-tenant tunable rules.

Pure definitions, no I/O: what settings exist, what shape each holds, and
what an org that has never configured one falls back to. The store
(infrastructure/postgres/repositories/organization_settings.py) reads and
writes rows; this module is the single place that decides what a valid
setting *is*, so an unknown key can be rejected at the API boundary rather
than silently persisted and never read by anything.

Defaults matter more than usual here: no row exists for any org until
someone changes something in the control panel, so the default IS the
behaviour for every existing tenant. Each default below is chosen to match
what the code did before the setting existed.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from mesiri.domains.organizations.branding import DEFAULT_BRANDING

# Every role the system recognises (users/router.py's _VALID_ROLES). Kept as
# a frozenset here so a settings payload naming a role that doesn't exist is
# rejected at the boundary instead of silently never matching anyone.
VALID_ROLES: frozenset[str] = frozenset({"ADMIN", "PROJECT_MANAGER", "SITE_ENGINEER", "FINANCE"})

# Which roles may create a materials_catalog entry directly from a WhatsApp
# report (STA-139). Default is every role (owner decision, request 159, 30 Oct
# 2026): a material that came in or was used is added right there, after a
# "same as <listed material>?" check against typos. An org can narrow the list.
WHATSAPP_MATERIAL_CREATE_ROLES = "whatsapp_material_create_roles"
FINANCE_SETTINGS = "finance_settings"
LABOUR_SETTINGS = "labour_settings"
ENABLED_MODULES = "enabled_modules"
# Letterhead details and logo (BE-20); rules in domains/organizations/branding.py.
BRANDING = "branding"
# Daily setup questions (SS-14); rules in domains/organizations/setup_questions.py.
SETUP_PROGRESS = "setup_progress"
BRANDING_REQUESTS = "branding_requests"
# "Continue after the trial" requests (SS-08); rules in trial_notices.py.
CONTINUE_REQUESTS = "continue_requests"
# The dashboard's getting-started card (SS-07/SS-19): hidden for the company
# until a time, so "Hide for now" holds for every admin and browser.
GETTING_STARTED = "getting_started"
# Joining a company by code (SS-05); rules in domains/organizations/team_join.py.
JOIN_CODE = "join_code"
JOIN_REQUESTS = "join_requests"
# How WhatsApp updates are saved (WA-01). "save_first": saved straight away as
# a draft the engineer confirms with the evening DPR (decided 13 Oct 2026, on
# for every company). "confirm_first": the old "Confirm? YES/NO" before
# saving -- kept as a per-company switch back, not deleted.
# Fix 2 (7 Nov 2026 sweep, borrowed from site-diary practice: "the report belongs to the shift's date"): an
# update sent after midnight but before the company's day starts ("innu 4 mason vannu" at 00:05) is about the
# day that just ended. Default 04:00: late-evening and night updates stay on their working day.
WORKING_DAY_STARTS_AT = "working_day_starts_at"
WORKING_DAY_STARTS_DEFAULT = "04:00"
#: WA-264: the AI check of a draft card against what the person said. "shadow": runs after the reply, only logged
#: (no time added, no reply changed); "off": not run. "ask" (WA-277 step F): it runs before the card goes out, and
#: when it finds a line that does not record what was said, its one question goes above the card (a few seconds more
#: on replies with a card; for the test companies first).
CARD_REVIEW = "card_review"
CARD_REVIEW_MODES: frozenset[str] = frozenset({"off", "shadow", "ask"})
CARD_REVIEW_DEFAULT = "shadow"
#: WA-277 step E (Ilan, 11 Nov 2026): the WhatsApp assistant sends the model its everyday tools and opens the rest
#: by area when a message needs them (``agent_api/tool_areas.py``). Off until it is turned on for a company.
TOOLS_ON_DEMAND = "tools_on_demand"
TOOLS_ON_DEMAND_MODES: frozenset[str] = frozenset({"off", "on"})
TOOLS_ON_DEMAND_DEFAULT = "off"
#: WA-270 step 4 (plan agreed in session, 13 Nov 2026): the WhatsApp assistant gives the model the code's state block
#: (today per site, the card, what waits, what was cancelled and saved) and today's last few messages, in place of the
#: day's chat replayed (``agent_api/state_block.py``). Off until it is turned on for a company.
MEMORY_AS_STATE = "memory_as_state"
MEMORY_AS_STATE_MODES: frozenset[str] = frozenset({"off", "on"})
MEMORY_AS_STATE_DEFAULT = "off"
#: AIC-06 (Ilan, 29 Dec 2026: "hold until accepted", "let it be choosable"): what a team member's entry from an AI app
#: (ChatGPT, Claude, Gemini) does before someone checks it. "hold": in no record until accepted. "count": saved at
#: once, marked not checked. A company admin chooses it in Settings, AI apps.
AI_APP_ENTRIES = "ai_app_entries"
AI_APP_ENTRIES_MODES: frozenset[str] = frozenset({"hold", "count"})
AI_APP_ENTRIES_DEFAULT = "hold"
#: MOB-26 (Ilan, 29 Dec 2026: "Build on-duty mode"): site engineers check in and out with the app, and it notes when
#: they leave and return to the site in between. Off until a company admin turns it on (PUT /duty/settings).
ON_DUTY = "on_duty"
ON_DUTY_DEFAULT = {"enabled": False, "start_by": "09:30"}
CAPTURE_MODE = "capture_mode"
CAPTURE_MODE_SAVE_FIRST = "save_first"
CAPTURE_MODE_CONFIRM_FIRST = "confirm_first"
CAPTURE_MODES: frozenset[str] = frozenset({CAPTURE_MODE_SAVE_FIRST, CAPTURE_MODE_CONFIRM_FIRST})
# One draft per open card, written only on the Save tap (request 124, P1;
# docs/architecture/ADR-draft-per-message.md). Off for every company until the
# Mesiri team switches it on for one.
DRAFT_V2 = "draft_v2"

# Which agent handles a company's WhatsApp messages (request 174; v3 locked by WA-134, 2 Nov 2026).
# "classic" (the default, and what every unreadable value means): today's agent, every real customer
# until they move. "api": v3, one model + one SOP + the dashboard's API as tools
# (apps/whatsapp-assistant/src/agent_api; docs/architecture/assistant-v3.md).
# v2 is retired (WA-134): its stored values still read, never fail: "v2", "v2_materials" and
# "v2_adk" (a company that had opted into the new agent) read as "api"; "v2_shadow" (classic
# answered, v2 only ran on the side) reads as "classic". They can no longer be set.
# Changed by the Mesiri team only.
# SA-30: a demo company (for showing Mesiri to prospects) that a platform admin can reset in one tap: it is deleted
# and created again with the same people and fresh sample data. Only a company with this set to true can be reset.
DEMO_COMPANY = "demo_company"
# WA-246 (Ilan, 5 Nov 2026: "by default for all turn it off"): the "🎤 _what was heard_" line above a voice
# note's reply (WA-209). Off unless switched on for the company; a person's own users.voice_transcript wins.
VOICE_TRANSCRIPT = "voice_transcript"
#: Live's ready messages (Stories and the test list, ``dpr/deck.py``) for a company that is not a demo: the Mesiri
#: team's own test company (asked in session, 14 Nov 2026). Each one sent is a real entry, so off unless set.
LIVE_READY_MESSAGES = "live_ready_messages"

ASSISTANT_MODE = "assistant_mode"
ASSISTANT_MODE_CLASSIC = "classic"
ASSISTANT_MODE_API = "api"
ASSISTANT_MODES: frozenset[str] = frozenset({ASSISTANT_MODE_CLASSIC, ASSISTANT_MODE_API})
#: Stored values of the retired v2 modes and what each reads as now (no data migration).
RETIRED_ASSISTANT_MODES: dict[str, str] = {
    "v2": ASSISTANT_MODE_API,
    "v2_materials": ASSISTANT_MODE_API,
    "v2_adk": ASSISTANT_MODE_API,
    "v2_shadow": ASSISTANT_MODE_CLASSIC,
}

# Product modules a company can have switched on (V1 tracker BE-06). Each key
# gates one or more API routers (domains/shared/modules.py's require_module)
# and the WhatsApp workflows of the same area. Company, projects, sites, users
# and auth are not modules: every company always has them.
MODULES: dict[str, str] = {
    "dpr": "Daily progress: activities, issues, photos, timeline and DPRs",
    "labour": "Labour attendance and workforce",
    "materials": "Materials received, used and stock",
    "finance": "Expenses, petty cash, transfers, accounts and vendors",
    "equipment": "Machines and vehicles: hours, idle and breakdown, diesel, hire; shuttering and tools",
    "automations": "User-defined scheduled messages",
    "cost": "Cost control: budget against actual, cost centres, work done and earned against the BOQ",
    "accounts": "Accounts: the company's books (chart of accounts, journals, trial balance, ledgers), posted from the "
                "records automatically",
    "tasks": "Tasks: who does what by when, given and closed on the web, late ones flagged",
    # AIC-01 (29 Nov 2026). On for everyone since the same day (asked in session: "turn ai apps module on by default
    # for everyone"; migration 0569 added it to companies whose list was already stored). Off per company here.
    "ai_apps": "AI apps: people look things up in Mesiri from ChatGPT, Claude and Gemini (read only)",
}

# Short names for the control panel's module switches (SA-07).
MODULE_LABELS: dict[str, str] = {
    "dpr": "Daily progress (DPR)",
    "labour": "Labour",
    "materials": "Materials",
    "finance": "Finance",
    "equipment": "Equipment",
    "automations": "Automations",
    "cost": "Cost control",
    "accounts": "Accounts",
    "tasks": "Tasks",
    "ai_apps": "AI apps (ChatGPT, Claude, Gemini)",
}

# DPR is the product: a company without it has nothing to use.
ALWAYS_ON_MODULES: frozenset[str] = frozenset({"dpr"})

# What V1 sells. Finance joined on 5 Nov 2026 (Ilan: "by default turn finance on for everyone"; migration 0506
# switched it on for companies whose list was already stored).
# Equipment joined on 8 Nov 2026 (asked in session: on for everyone; migration 0518 switched it on for companies whose
# list was already stored).
# Cost control joined on 8 Nov 2026 (asked in session by Adarsh: "a proper module"; Alan not asked yet, said in the
# report; migration 0521 switched it on for companies whose list was already stored).
# Tasks joined on 9 Nov 2026 (asked in session by Adarsh: "want new module proper"; Alan not asked yet, said in the
# report; migration 0533 switched it on for companies whose list was already stored).
# Accounts joined on 20 Nov 2026 (Ilan: "We are changing what V1 is, okay, let it be on for everything. V1 is bigger
# now"; migration 0563 switched it on for companies whose list was already stored). Automations stays per company.
# AI apps joined on 29 Nov 2026 (asked in session: "on by default for everyone"; migration 0569).
V1_MODULES: tuple[str, ...] = ("dpr", "labour", "materials", "finance", "equipment", "cost", "tasks", "accounts",
                               "ai_apps")

# A company that has never had its modules set gets V1. Flipped from "every
# module on" in the same release as the dashboard hiding (WEB-02) and the
# WhatsApp polite refusal (WA-07), so a switched-off module is hidden
# everywhere at the moment it stops working. Automations is switched on per
# company from the control panel (SA-07); finance is on by default and can be
# switched off there.
DEFAULT_ENABLED_MODULES: list[str] = list(V1_MODULES)

# Settings only a platform admin may change. Modules are tied to what a
# customer pays for, so a company's own admin can read them but not edit them.
SUPERADMIN_ONLY_KEYS: frozenset[str] = frozenset(
    {ENABLED_MODULES, CAPTURE_MODE, DRAFT_V2, ASSISTANT_MODE, DEMO_COMPANY, LIVE_READY_MESSAGES}
)

DEFAULT_FINANCE_SETTINGS = {
    "base_currency": "INR",
    "currency_symbol": "₹",
    "fiscal_year_start": "04-01",
    "low_float_threshold": 50000.0,
    "auto_approval_limit": 5000.0,
    "require_receipt_above": 1000.0,
    "duplicate_window_hours": 24,
    "default_tax_rate": 18.0,
    "enabled_payment_methods": ["bank_transfer", "cash", "upi", "cheque", "card"],
    "low_balance_warning_enabled": True,
    "transfer_receipt_enabled": True,
    "expense_card_enabled": True,
    "weekly_digest_enabled": True,
    "weekly_digest_schedule": "weekly_monday",
}

# Every default here matches what the WhatsApp labour workflow already does
# with no setting present, per workflows/labour_update/nodes.py: it never
# writes the register on its own (principle P1) and asks nothing beyond what
# match_workers already asks — these toggles govern dashboard-side behaviour
# layered on top, not the workflow's own matching logic.
DEFAULT_LABOUR_SETTINGS = {
    "missing_report_reminder_enabled": True,
    "missing_report_reminder_time": "18:00",
    "headcount_anomaly_alert_enabled": True,
    "wage_change_alert_enabled": True,
    "require_dashboard_approval_for_new_worker": False,
}


@dataclass(frozen=True, slots=True)
class SettingSpec:
    """What a setting holds and what it means when it's never been set."""

    key: str
    default: object
    description: str


_SPECS: dict[str, SettingSpec] = {
    WHATSAPP_MATERIAL_CREATE_ROLES: SettingSpec(
        key=WHATSAPP_MATERIAL_CREATE_ROLES,
        # Request 159 (owner, 30 Oct 2026): everyone may add a material from
        # WhatsApp, asked right where it came in or was used. An org that saved
        # its own list keeps it.
        default=["ADMIN", "FINANCE", "PROJECT_MANAGER", "SITE_ENGINEER"],
        description=(
            "Roles allowed to add a new material to the catalog directly from a "
            "WhatsApp report (every role by default). Anyone else is told to ask "
            "their admin."
        ),
    ),
    FINANCE_SETTINGS: SettingSpec(
        key=FINANCE_SETTINGS,
        default=DEFAULT_FINANCE_SETTINGS,
        description="Organization-wide financial preferences & WhatsApp assistant policies.",
    ),
    LABOUR_SETTINGS: SettingSpec(
        key=LABOUR_SETTINGS,
        default=DEFAULT_LABOUR_SETTINGS,
        description="Organization-wide labour attendance preferences & WhatsApp assistant policies.",
    ),
    ENABLED_MODULES: SettingSpec(
        key=ENABLED_MODULES,
        default=DEFAULT_ENABLED_MODULES,
        description=(
            "Product modules switched on for this company. Changed by the "
            "Mesiri team only; a switched-off module's pages and WhatsApp "
            "flows are unavailable."
        ),
    ),
    WORKING_DAY_STARTS_AT: SettingSpec(
        key=WORKING_DAY_STARTS_AT,
        default=WORKING_DAY_STARTS_DEFAULT,
        description=(
            "When the company's working day starts (HH:MM, 00:00-11:59). Before it, 'today' in a WhatsApp update "
            "means the day that just ended."
        ),
    ),
    AI_APP_ENTRIES: SettingSpec(
        key=AI_APP_ENTRIES,
        default=AI_APP_ENTRIES_DEFAULT,
        description=(
            "Entries from ChatGPT, Claude or Gemini by people who don't approve them: hold (counted once accepted) or "
            "count (counted at once, checked after)."
        ),
    ),
    ON_DUTY: SettingSpec(
        key=ON_DUTY,
        default=ON_DUTY_DEFAULT,
        description="On-duty location for site engineers: on or off, and the time they should have checked in by.",
    ),
    CARD_REVIEW: SettingSpec(
        key=CARD_REVIEW,
        default=CARD_REVIEW_DEFAULT,
        description=(
            "The AI check of a draft card against what the person said (off; shadow: it runs after the reply "
            "and is only logged for the team; ask: it runs before the card and asks one question when a line looks wrong)."
        ),
    ),
    TOOLS_ON_DEMAND: SettingSpec(
        key=TOOLS_ON_DEMAND,
        default=TOOLS_ON_DEMAND_DEFAULT,
        description=(
            "The WhatsApp assistant's tool list (off: every tool on every message; on: the everyday tools, the "
            "rest opened by area when a message needs them, which makes each reply cheaper)."
        ),
    ),
    MEMORY_AS_STATE: SettingSpec(
        key=MEMORY_AS_STATE,
        default=MEMORY_AS_STATE_DEFAULT,
        description=(
            "What the WhatsApp assistant remembers of the day (off: the day's chat replayed to the model; on: what is "
            "true now, written by Mesiri, and the last few messages)."
        ),
    ),
    CAPTURE_MODE: SettingSpec(
        key=CAPTURE_MODE,
        default=CAPTURE_MODE_SAVE_FIRST,
        description=(
            "How WhatsApp updates are saved: 'save_first' (saved straight away as a "
            "draft, confirmed with the evening DPR) or 'confirm_first' (asks "
            "'Confirm?' before saving). Changed by the Mesiri team only."
        ),
    ),
    DRAFT_V2: SettingSpec(
        key=DRAFT_V2,
        default=True,
        description=(
            "true (the default for every company since request 136, 28 Oct): a WhatsApp "
            "message is held as one draft card and written only when the sender taps Save "
            "(Cancel writes nothing). false: the old flow, kept only as the per-company off "
            "switch. Changed by the Mesiri team only."
        ),
    ),
    DEMO_COMPANY: SettingSpec(
        key=DEMO_COMPANY,
        default=False,
        description=(
            "true: a demo company for showing Mesiri to prospects. The control panel's 'Reset demo' deletes "
            "it and creates it again with the same people and fresh sample data. Changed by the Mesiri team only."
        ),
    ),
    ASSISTANT_MODE: SettingSpec(
        key=ASSISTANT_MODE,
        default=ASSISTANT_MODE_CLASSIC,
        description=(
            "Which agent answers WhatsApp messages: 'classic' (today's agent, the default), "
            "'v2_shadow' (today's agent replies; the v2 materials agent runs after it, saves "
            "nothing and only logs what it would have proposed) or 'v2' (one agent reads every "
            "message and writes its own reply; 'v2_materials' is the same mode under its old "
            "name), or 'api' (WA-119: one model with one SOP using the dashboard's own API as its "
            "tools; entries saved only on the person's confirmation). Changed by the Mesiri team only."
        ),
    ),
    LIVE_READY_MESSAGES: SettingSpec(
        key=LIVE_READY_MESSAGES,
        default=False,
        description=(
            "true: Live shows its ready messages (Stories and the test list) to a company that is not a demo. Each "
            "message sent is a real entry. Changed by the Mesiri team only."
        ),
    ),
    VOICE_TRANSCRIPT: SettingSpec(
        key=VOICE_TRANSCRIPT,
        default=False,
        description=(
            "true: a WhatsApp reply to a voice note starts with what Mesiri heard (\"🎤 ...\"), so a misheard "
            "number is caught before Save. Off by default. A person's own switch (control panel, Users) wins."
        ),
    ),
    BRANDING: SettingSpec(
        key=BRANDING,
        default=DEFAULT_BRANDING,
        description=(
            "How the company appears on its DPRs: printed name, brand colour, GSTIN, "
            "signatory and logo. Edited through the branding page, not here."
        ),
    ),
    SETUP_PROGRESS: SettingSpec(
        key=SETUP_PROGRESS,
        default={},
        description=(
            "Which daily setup questions WhatsApp has asked the owner, and their "
            "answers. Written by the assistant only."
        ),
    ),
    BRANDING_REQUESTS: SettingSpec(
        key=BRANDING_REQUESTS,
        default=[],
        description=(
            "Letterhead, visiting card and logo files the owner sent on WhatsApp for "
            "the Mesiri team to set up. Handled from the control panel."
        ),
    ),
    JOIN_CODE: SettingSpec(
        key=JOIN_CODE,
        default=None,
        description=(
            "The code people send on WhatsApp (JOIN ACME-4821) to ask to join this "
            "company. Shown to admins and project managers on WhatsApp ('join code')."
        ),
    ),
    JOIN_REQUESTS: SettingSpec(
        key=JOIN_REQUESTS,
        default=[],
        description=(
            "People who asked to join with the company's code, waiting for an admin "
            "to approve or reject them on WhatsApp."
        ),
    ),
    GETTING_STARTED: SettingSpec(
        key=GETTING_STARTED,
        default={},
        description=(
            "The dashboard's getting-started card: hidden_until, when an admin chose "
            "'Hide for now'. Written through /company/setup-progress only."
        ),
    ),
    CONTINUE_REQUESTS: SettingSpec(
        key=CONTINUE_REQUESTS,
        default=[],
        description=(
            "Requests from a trial company to keep using Mesiri (WhatsApp or dashboard). "
            "The Mesiri team converts the company to paid from the control panel."
        ),
    ),
}

# Settings with their own endpoint (GET/PUT /company/branding and the logo
# upload), or written only by the assistant (SS-14). The generic settings API
# refuses them: a hand-written logo key could point at another company's file.
DEDICATED_ENDPOINT_KEYS: frozenset[str] = frozenset(
    {
        BRANDING,
        SETUP_PROGRESS,
        BRANDING_REQUESTS,
        CONTINUE_REQUESTS,
        JOIN_CODE,
        JOIN_REQUESTS,
        GETTING_STARTED,
        ON_DUTY,
    }
)


def is_known_key(key: str) -> bool:
    return key in _SPECS


def default_for(key: str) -> object:
    """The value an org that has never configured `key` behaves as."""
    spec = _SPECS.get(key)
    if spec is None:
        raise KeyError(f"unknown organization setting: {key}")
    return spec.default


def all_specs() -> tuple[SettingSpec, ...]:
    """Every known setting — what the control panel renders its form from."""
    return tuple(_SPECS.values())


def validate_role_list(value: object) -> list[str]:
    """Coerce and validate a roles payload, raising ValueError on anything
    that isn't a list of known role names.

    Uppercases on the way in so the stored value is always canonical and the
    read path never has to case-normalize before comparing.
    """
    if not isinstance(value, list):
        raise ValueError("value must be a list of role names")
    roles: list[str] = []
    for entry in value:
        if not isinstance(entry, str):
            raise ValueError("value must be a list of role names")
        role = entry.strip().upper()
        if role not in VALID_ROLES:
            raise ValueError(f"unknown role: {entry}")
        if role not in roles:
            roles.append(role)
    return roles


def module_catalogue() -> list[dict[str, object]]:
    """Every module with what the control panel needs to render its switch,
    in catalogue order -- so the UI never keeps its own copy of the list."""
    return [
        {
            "key": key,
            "label": MODULE_LABELS.get(key, key),
            "description": description,
            "always_on": key in ALWAYS_ON_MODULES,
            "in_v1": key in V1_MODULES,
        }
        for key, description in MODULES.items()
    ]


def validate_module_list(value: object) -> list[str]:
    """Coerce and validate an enabled-modules payload.

    Lowercases, drops duplicates, always includes the always-on modules, and
    returns the list in catalogue order so the stored value is canonical and
    two equivalent payloads persist identically.
    """
    if not isinstance(value, list):
        raise ValueError("value must be a list of module names")
    wanted: set[str] = set(ALWAYS_ON_MODULES)
    for entry in value:
        if not isinstance(entry, str):
            raise ValueError("value must be a list of module names")
        module = entry.strip().lower()
        if module not in MODULES:
            raise ValueError(f"unknown module: {entry}")
        wanted.add(module)
    return [module for module in MODULES if module in wanted]


def enabled_modules(stored: object) -> list[str]:
    """The canonical enabled list for a stored value.

    Defensive about the stored shape: a hand-edited or legacy row that isn't
    a valid module list falls back to the default rather than switching a
    company's modules off by accident.
    """
    try:
        return validate_module_list(stored)
    except ValueError:
        return list(DEFAULT_ENABLED_MODULES)


def module_enabled(module: str, stored: object) -> bool:
    """True if `module` is on for a company whose setting value is `stored`."""
    if module in ALWAYS_ON_MODULES:
        return True
    return module in enabled_modules(stored)


def on_duty_setting(enabled: bool, start_by: str) -> dict[str, object]:
    """MOB-26: the on-duty setting as stored; ValueError when the time is not one."""
    try:
        by = datetime.time.fromisoformat(start_by.strip())
    except ValueError as exc:
        raise ValueError("The time must be like 09:30") from exc
    return {"enabled": enabled, "start_by": f"{by:%H:%M}"}


def validate(key: str, value: object) -> object:
    """Validate `value` for `key`, returning the canonical form to persist."""
    if not is_known_key(key):
        raise ValueError(f"unknown organization setting: {key}")
    if key in DEDICATED_ENDPOINT_KEYS:
        raise ValueError(f"'{key}' is set through its own page, not the settings API")
    if key == WHATSAPP_MATERIAL_CREATE_ROLES:
        return validate_role_list(value)
    if key == ENABLED_MODULES:
        return validate_module_list(value)
    if key == WORKING_DAY_STARTS_AT:
        return f"{_day_start(value):%H:%M}"
    if key == AI_APP_ENTRIES:
        mode = str(value).strip().lower() if isinstance(value, str) else ""
        if mode not in AI_APP_ENTRIES_MODES:
            raise ValueError(f"ai_app_entries must be one of {sorted(AI_APP_ENTRIES_MODES)}")
        return mode
    if key == CARD_REVIEW:
        mode = str(value).strip().lower() if isinstance(value, str) else ""
        if mode not in CARD_REVIEW_MODES:
            raise ValueError(f"card_review must be one of {sorted(CARD_REVIEW_MODES)}")
        return mode
    if key == TOOLS_ON_DEMAND:
        mode = str(value).strip().lower() if isinstance(value, str) else ""
        if mode not in TOOLS_ON_DEMAND_MODES:
            raise ValueError(f"tools_on_demand must be one of {sorted(TOOLS_ON_DEMAND_MODES)}")
        return mode
    if key == MEMORY_AS_STATE:
        mode = str(value).strip().lower() if isinstance(value, str) else ""
        if mode not in MEMORY_AS_STATE_MODES:
            raise ValueError(f"memory_as_state must be one of {sorted(MEMORY_AS_STATE_MODES)}")
        return mode
    if key == CAPTURE_MODE:
        mode = str(value).strip().lower() if isinstance(value, str) else ""
        if mode not in CAPTURE_MODES:
            raise ValueError(f"capture_mode must be one of {sorted(CAPTURE_MODES)}")
        return mode
    if key == DRAFT_V2:
        if not isinstance(value, bool):
            raise ValueError("draft_v2 must be true or false")
        return value
    if key == DEMO_COMPANY:
        if not isinstance(value, bool):
            raise ValueError("demo_company must be true or false")
        return value
    if key == LIVE_READY_MESSAGES:
        if not isinstance(value, bool):
            raise ValueError("live_ready_messages must be true or false")
        return value
    if key == VOICE_TRANSCRIPT:
        if not isinstance(value, bool):
            raise ValueError("voice_transcript must be true or false")
        return value
    if key == ASSISTANT_MODE:
        mode = str(value).strip().lower() if isinstance(value, str) else ""
        if mode not in ASSISTANT_MODES:
            raise ValueError(f"assistant_mode must be one of {sorted(ASSISTANT_MODES)}")
        return mode
    return value


def assistant_mode(stored: object) -> str:
    """The company's agent mode. Anything unset, unreadable or from before this
    setting's values ("agent", "off") is "classic": production is unchanged. A retired
    v2 value reads as its replacement (``RETIRED_ASSISTANT_MODES``)."""
    mode = stored.strip().lower() if isinstance(stored, str) else ""
    if mode in RETIRED_ASSISTANT_MODES:
        return RETIRED_ASSISTANT_MODES[mode]
    return mode if mode in ASSISTANT_MODES else ASSISTANT_MODE_CLASSIC


def voice_transcript_shown(person: object, company: object) -> bool:
    """WA-246: whether a voice note's reply starts with what was heard. The person's own choice (true/false) wins;
    otherwise the company's switch; anything unset or unreadable is off."""
    if isinstance(person, bool):
        return person
    return company is True


def draft_v2_enabled(stored: object) -> bool:
    """On for every company (request 136) unless its setting is exactly ``false``,
    the Mesiri team's per-company off switch. Unset or unreadable is on."""
    return stored is not False


def saves_first(stored: object) -> bool:
    """True unless the company was switched back to confirm-first. Anything
    unreadable counts as the default (save first), never as an error."""
    return stored != CAPTURE_MODE_CONFIRM_FIRST


def role_allowed(role: str | None, allowed: object) -> bool:
    """True if `role` appears in an `allowed` roles setting value.

    Defensive about the stored shape: a hand-edited or legacy row that isn't
    a list of strings denies rather than crashes the WhatsApp reply, since
    this runs inside the inbound journey where an exception costs the user
    their whole message.
    """
    if not role or not isinstance(allowed, list):
        return False
    return role.strip().upper() in {
        str(entry).strip().upper() for entry in allowed if isinstance(entry, str)
    }


def _day_start(value: object) -> datetime.time:
    """A working-day start as a time: "HH:MM" from 00:00 to 11:59 (a start after noon is a mistake)."""
    try:
        hours, minutes = (int(part) for part in str(value).strip().split(":"))
        start = datetime.time(hours, minutes)
    except (TypeError, ValueError) as exc:
        raise ValueError("working_day_starts_at must be HH:MM, e.g. 04:00") from exc
    if start.hour >= 12:
        raise ValueError("working_day_starts_at must be before 12:00")
    return start


def working_day(now: datetime.datetime, starts_at: object = WORKING_DAY_STARTS_DEFAULT) -> datetime.date:
    """The working day ``now`` (the company's local time) belongs to: before the day's start it is still the day
    before. A bad stored value falls back to the default rather than moving anyone's records."""
    try:
        start = _day_start(starts_at)
    except ValueError:
        start = _day_start(WORKING_DAY_STARTS_DEFAULT)
    return now.date() - datetime.timedelta(days=1) if now.time() < start else now.date()
