"""Validate the controlled fixture before it can become an active snapshot."""
import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def normalize(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def slug(value):
    return normalize(value).replace(" ", "-")


def instant(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Publication and snapshot instants require offsets")
    return result


def clock(day, value, zone):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("Expected HH:MM")
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(value), ZoneInfo(zone))


def bag_claims(row):
    """Parse the controlled policy sentences from the extract visitors receive."""
    text = normalize(row["text"][:360].split("<", 1)[0])
    allowance = "small hand carried bags up to a4 size are permitted"
    venue = normalize(row["venue"])
    if text == f"no backpacks inside {venue}":
        return False, None, False
    if text == f"no backpacks inside {venue} {allowance}":
        return False, None, True
    match = re.fullmatch(rf"{re.escape(venue)} allows small backpacks up to ([0-9]+) litres", text)
    if match and int(match[1]) > 0:
        return True, int(match[1]), False
    raise ValueError("Unverified bag policy extract")


def entry_policy_supported(row):
    """Check the venue and inclusive cutoff in the exact displayed extract."""
    cutoff = row["last_entry"]
    if not isinstance(cutoff, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cutoff):
        return False
    sentence = f'{row["venue"]} admits arrivals through {cutoff} inclusive'
    extract = row["text"][:360]
    return (re.search(rf"(?<!\d){re.escape(cutoff)}(?!\d)", extract) is not None
            and normalize(extract) in {normalize(sentence), normalize(sentence + ". No admission after that time.")})


def walk_evidence_supported(row):
    """Validate the directed route and duration in the displayed extract."""
    minutes = row["minutes"]
    if type(minutes) is not int or not 0 < minutes <= 180:
        return False
    unit = "minute" if minutes == 1 else "minutes"
    route = f'The walk from {row["origin"]} to {row["venue"]} takes {minutes} {unit}'
    return re.fullmatch(re.escape(route) + r"(?:\. Allow extra time for crowds)?\.?",
                        row["text"][:360].strip(), flags=re.IGNORECASE) is not None


def prepare(raw):
    data = json.loads(raw)
    zone = data["timezone"]
    snapshot = instant(data["as_of"])
    if snapshot.astimezone(ZoneInfo(zone)).date().isoformat() != data["day"]:
        raise ValueError("Snapshot day mismatch")
    rows = {}
    acts: dict[str, str] = {}
    venues: dict[str, str] = {}
    for source in data["records"]:
        row = dict(source)
        key = row["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) or key in rows:
            raise ValueError("Invalid or duplicate document ID")
        row["day"] = date.fromisoformat(row.get("day", data["day"])).isoformat()
        instant(row["published_at"])
        venue = row["venue_id"] = slug(row["venue"])
        if not venue or (venue in venues and venues[venue] != row["venue"]):
            raise ValueError("Invalid venue identity")
        venues[venue] = row["venue"]
        kind, source_text = row["kind"], row["text"]
        if not isinstance(source_text, str) or not 0 < len(source_text) <= 4000:
            raise ValueError("Invalid evidence text")
        if kind == "set":
            act = row["act_id"]
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", act) or not normalize(row["artist"]):
                raise ValueError("Invalid act identity")
            if act in acts and acts[act] != row["artist"]:
                raise ValueError("Inconsistent act identity")
            acts[act] = row["artist"]
            start, end = (clock(row["day"], row[field], zone) for field in ("start", "end"))
            if (row["start"] not in source_text or row["end"] not in source_text
                    or normalize(row["venue"]) not in normalize(source_text)):
                raise ValueError("Unverified set time or venue")
            row["start_at"] = start.isoformat()
            row["end_at"] = (end + timedelta(days=end < start)).isoformat()
        elif kind == "entry":
            clock(row["day"], row["last_entry"], zone)
            if row.get("inclusive", True) is not True or not entry_policy_supported(row):
                raise ValueError("Unverified entry venue or inclusive cutoff")
            row["inclusive"] = True
        elif kind == "walk":
            row["origin_id"] = slug(row["origin"])
            if not walk_evidence_supported(row):
                raise ValueError("Unverified walking route or duration")
        elif kind == "bags":
            backpacks, limit, a4 = bag_claims(row)
            if (row["backpacks"] is not backpacks or row.get("max_backpack_litres") != limit
                    or row.get("hand_carried_a4", a4) is not a4):
                raise ValueError("Bag policy facts contradict the extract")
            row["hand_carried_a4"] = a4
        else:
            raise ValueError("Unknown record kind")
        rows[key] = row
    if not rows:
        raise ValueError("Empty snapshot")
    for row in sorted(rows.values(), key=lambda item: instant(item["published_at"])):
        target = row.get("supersedes")
        previous = rows.get(target)
        if target is not None:
            fields = ("kind", "day", "act_id") if row["kind"] == "set" else (
                "kind", "day", "origin_id", "venue_id")
            if (previous is None or any(row.get(field) != previous.get(field) for field in fields)
                    or instant(previous["published_at"]) >= instant(row["published_at"])):
                raise ValueError("Invalid replacement")
        if row["kind"] == "set":
            occurrence = previous["occurrence_id"] if previous else row.get("occurrence_id", row["id"])
            if (not isinstance(occurrence, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", occurrence)
                    or (previous and row.get("occurrence_id", occurrence) != occurrence)):
                raise ValueError("Invalid occurrence ID")
            row["occurrence_id"] = occurrence
        if row["kind"] == "walk" and row["origin_id"] not in venues:
            raise ValueError("Unknown route origin")
    aliases = data.get("aliases", {})
    if any(not normalize(alias) or not isinstance(ids, list) or not ids
           or any(act not in acts for act in ids) for alias, ids in aliases.items()):
        raise ValueError("Invalid aliases")
    return {
        "digest": hashlib.sha256(raw).hexdigest(), "festival": data["festival"],
        "day": data["day"], "timezone": zone, "as_of": data["as_of"],
        "acts": acts, "venues": venues,
        "aliases": {normalize(alias): ids for alias, ids in aliases.items()},
    }, list(rows.values())
