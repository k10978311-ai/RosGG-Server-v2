"""Session values handed to the existing battle engine. This module does not start a second engine."""

from __future__ import annotations

import os

from gameplay.maps import resolve_playable_map
from gameplay.rulesets import RESULT_TEAM_SIZE_BYTE


def apply_ticket(session, ticket: dict | None) -> int:
    """Copy a start ticket onto ``session``. Returns the battle map id to load.

    Missing ticket: map 700, solo team size, ranked record allowed. That is the
    public Solo path.
    """
    ticket = ticket or {}
    map_id = resolve_playable_map(ticket.get("map_id"))
    session.map_id = map_id
    session.team_size = int(ticket.get("team_size") or 1)
    session.result_team_size_byte = RESULT_TEAM_SIZE_BYTE
    session.grant_ranked = bool(ticket.get("grant_ranked", True))
    session.custom_room = ticket.get("queue") in ("custom", "custom_room")
    session.team_key = ticket.get("team_key")
    session.fill_human_team = bool(ticket.get("fill_human_team"))
    session.human_team_count = int(ticket.get("human_count") or 1)
    session.human_team_id = int(ticket.get("human_team_id") or ticket.get("team_id") or 1)
    session.queue = ticket.get("queue") or "public"
    session.training = session.queue == "training"
    if session.training:
        _apply_training(session)
    return map_id


TRAINING_BOTS = int(os.environ.get("TRAINING_BOTS", "5"))
TRAINING_WARMUP = float(os.environ.get("TRAINING_WARMUP_SECONDS", "10"))


def _apply_training(session) -> None:
    """ROStopia practice: a few target bots, a short wait, no storm, no victory, no ranked record.

    Runs before the world is sent, so the fill, slots and warmup are read from the changed values."""
    session.grant_ranked = False
    fill = getattr(session, "solo_fill", None)
    if fill is not None:
        fill.bot_count = TRAINING_BOTS
        fill.warmup_seconds = TRAINING_WARMUP
    flow = getattr(session, "flow", None)
    if flow is not None and fill is not None:
        flow.set_slots(humans=fill.human_count, bots=fill.bot_count)
    timeline = getattr(session, "timeline", None)
    if timeline is not None and hasattr(timeline, "durations"):
        timeline.durations["warmup"] = TRAINING_WARMUP
