"""Validate the shared anniversary roster; never infer join dates from activity."""
from __future__ import annotations

import copy
import datetime as dt
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo


def foestats_membership_date(value: str | None) -> str | None:
    """Read Foestats join/leave calendar dates without shifting their timezone.

    The API encodes membership dates as midnight UTC, rather than an event
    instant. Snapshot/capture timestamps still require timezone conversion.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T.+", value
    ):
        raise ValueError("Expected a Foestats membership timestamp.")
    timestamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.tzinfo is None or timestamp.utcoffset() != dt.timedelta(0):
        raise ValueError("Foestats membership timestamps must use UTC.")
    if timestamp.time() != dt.time():
        raise ValueError("Expected a midnight UTC membership date.")
    return timestamp.date().isoformat()


def validate_roster(payload: object, today: dt.date | None = None) -> dict:
    if not isinstance(payload, dict) or type(payload.get("schemaVersion")) is not int or payload.get("schemaVersion") != 1:
        raise ValueError("Expected a version 1 member roster.")
    if payload.get("guildName") != "Guardians of Elysium" or payload.get("timeZone") != "America/New_York":
        raise ValueError("The roster must belong to Guardians of Elysium and use America/New_York.")
    members = payload.get("members")
    if not isinstance(members, list) or len(members) > 1000:
        raise ValueError("The roster must contain a members list with at most 1,000 entries.")
    today = today or dt.datetime.now(ZoneInfo(payload["timeZone"])).date()
    ids: set[str] = set()
    player_ids: set[str] = set()
    clean = []
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("Each member must be an object.")
        identity, name = member.get("id"), member.get("name")
        if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identity) or identity in ids:
            raise ValueError("Each member needs a unique ID (letters, digits, underscores or hyphens).")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise ValueError("Each member needs a name of 1–100 characters.")
        tagline = member.get("tagline", "")
        if not isinstance(tagline, str) or len(tagline.strip()) > 200:
            raise ValueError("Guild taglines must be text of at most 200 characters.")
        player_id = member.get("playerId", "")
        if not isinstance(player_id, str) or (player_id and (not re.fullmatch(r"[1-9][0-9]{0,19}", player_id) or player_id in player_ids)):
            raise ValueError("Player IDs must be unique positive integers, stored as text.")
        joined = member.get("joinedOn")
        joined_may_be_earlier = member.get("joinedOnMayBeEarlier", False)
        if type(joined_may_be_earlier) is not bool:
            raise ValueError("The earlier join-date flag must be true or false.")
        if joined is not None:
            if not isinstance(joined, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", joined):
                raise ValueError("Join dates must use YYYY-MM-DD, or null when unknown.")
            date = dt.date.fromisoformat(joined)
            if date < dt.date(2012, 1, 1) or date > today:
                raise ValueError("Join dates must be from 2012 onward and cannot be in the future.")
        status = member.get("status")
        if status not in ("current", "former"):
            raise ValueError("Member status must be current or former.")
        seat_reserved = member.get("seatReserved", False)
        status_note = member.get("statusNote", "")
        if type(seat_reserved) is not bool or (seat_reserved and status != "current"):
            raise ValueError("A reserved seat must belong to a current roster member.")
        if not isinstance(status_note, str) or len(status_note.strip()) > 300:
            raise ValueError("Membership status notes must be text of at most 300 characters.")
        departed = member.get("departedOn")
        if departed is not None:
            if not isinstance(departed, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", departed):
                raise ValueError("Departure dates must use YYYY-MM-DD, or null when unknown.")
            departure_date = dt.date.fromisoformat(departed)
            if departure_date < dt.date(2012, 1, 1) or departure_date > today:
                raise ValueError("Departure dates must be from 2012 onward and cannot be in the future.")
            if status != "former" or (joined is not None and departed < joined):
                raise ValueError("Only former members can have a departure date, on or after their join date.")
        ids.add(identity)
        if player_id:
            player_ids.add(player_id)
        entry = {"id": identity, "name": name.strip(), "playerId": player_id, "joinedOn": joined, "status": status}
        if seat_reserved:
            entry["seatReserved"] = True
        if status_note.strip():
            entry["statusNote"] = status_note.strip()
        if joined_may_be_earlier:
            entry["joinedOnMayBeEarlier"] = True
        if status == "former":
            entry["departedOn"] = departed
        if tagline.strip():
            entry["tagline"] = tagline.strip()
        clean.append(entry)
    return {"schemaVersion": 1, "guildName": payload["guildName"], "timeZone": payload["timeZone"], "members": clean}


def read_roster(path: Path) -> dict:
    return validate_roster(json.loads(path.read_text(encoding="utf-8")))


def preserve_reserved_entries(candidate: dict, existing: dict, overrides=()) -> dict:
    """Keep complete reserved records unless leadership explicitly overrides them."""
    protected = {
        member["playerId"]: member
        for member in existing["members"]
        if member.get("seatReserved") and member["playerId"] not in overrides
    }
    result = copy.deepcopy(candidate)
    seen = set()
    for index, member in enumerate(result["members"]):
        identity = member["playerId"]
        if identity in protected:
            result["members"][index] = copy.deepcopy(protected[identity])
            seen.add(identity)
    result["members"].extend(copy.deepcopy(member) for identity, member in protected.items() if identity not in seen)
    return validate_roster(result)
