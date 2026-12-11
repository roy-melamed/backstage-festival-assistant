"""Deterministic identity, exact evidence expansion and grounded decisions."""
import re
from datetime import date, timedelta, timezone
from zoneinfo import ZoneInfo

from .corpus import bag_claims, clock, entry_policy_supported, instant, normalize, walk_evidence_supported


def matches(text, names):
    spans = []
    for identity, label in names.items():
        for match in re.finditer(r"(?<!\w)" + re.escape(normalize(label)) + r"(?!\w)", text):
            spans.append((match.start(), match.end(), identity))
    selected: list[tuple[int, int, str]] = []
    for start, end, identity in sorted(spans, key=lambda span: (span[0], -span[1])):
        if not selected or selected[-1][1] <= start:
            selected.append((start, end, identity))
    return list(dict.fromkeys(identity for _, _, identity in selected))


def resolve(message, snapshot, context):
    text = normalize(message)
    requested_days = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", message)
    parsed_day = date.fromisoformat(snapshot["day"])
    if requested_days:
        try:
            parsed_day = date.fromisoformat(requested_days[0])
        except ValueError:
            return {"error": "Which festival date do you mean?"}
    elif "tomorrow" in text.split():
        parsed_day += timedelta(days=1)
    elif "yesterday" in text.split():
        parsed_day -= timedelta(days=1)
    elif "today" not in text.split() and context.get("day"):
        parsed_day = date.fromisoformat(context["day"])
    day = parsed_day.isoformat()
    carried = context if context.get("day") == day else {}
    acts = matches(text, snapshot["acts"])
    venues = matches(text, snapshot["venues"])
    times = re.findall(r"(?<!\d)(?:[01]\d|2[0-3]):[0-5]\d(?!\d)", message)
    volume = re.search(r"(?<![\d.-])(\d{1,5}(?:\.\d{1,3})?)\s*[- ]?\s*(?:lit(?:re|er)s?|l)\b",
                       message.casefold())
    bag = re.search(r"\b(back\s?packs?|rucksacks?|bags?|a[34])\b", text)
    if bag:
        kind = "bags"
    elif len(acts) >= 2 and re.search(r"\b(stay|make|reach|get|walk|catch|transfer|end)\b", text):
        kind = "transfer"
    elif len(venues) == 2 and re.search(r"\b(walk|walking|transfer)\b", text):
        kind = "walk"
    elif re.search(r"\b(enter|entry|admission|arrive|cutoff|get in)\b", text):
        kind = "entry"
    elif acts or re.search(r"\b(playing|play|set|starts?|ends?|schedule|moved|on stage)\b", text):
        kind = "set"
    else:
        kind = None

    candidates = []
    if not acts and not venues and kind != "walk":
        aliases = snapshot["aliases"]
        candidates = [identity for alias, ids in aliases.items()
                      if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text)
                      for identity in ids]
        if not candidates:
            tokens = set(text.split()) - {"when", "does", "what", "playing", "the", "is", "play",
                                          "at", "on", "today", "tomorrow", "yesterday"}
            candidates = [identity for identity, name in snapshot["acts"].items()
                          if normalize(name).split()[0] in tokens]
    if not acts and carried.get("pending"):
        option_ids = [act for act in carried["pending"] if act in snapshot["acts"]]
        options = {"first": 0, "1": 0, "second": 1, "2": 1}
        position = options.get(text)
        if position is not None and position < len(option_ids):
            acts, candidates = [option_ids[position]], []
        elif len(text.split()) == 1:
            selections = [act for act in option_ids if text in normalize(snapshot["acts"][act]).split()]
            if len(selections) == 1:
                acts, candidates = selections, []
    if kind is None and carried.get("pending_detail") == "backpack_volume" and volume:
        kind = "bags"
    pending_size = carried.get("pending_detail") == "hand_carried_size"
    size_reply = None
    if pending_size and kind is None and not (acts or venues or candidates):
        if text in {"yes", "yes it is", "yes it fits"}:
            size_reply = "within"
        elif text in {"no", "no it isn t", "no it does not", "no it doesn t"}:
            size_reply = "ineligible"
        elif text in {"maybe", "not sure", "i m not sure", "i don t know", "unsure"}:
            size_reply = "unclear"
        if size_reply is not None:
            kind = "bags"
    if kind in {"entry", "bags"} and not acts and not venues and not candidates:
        if carried.get("act"):
            acts = [carried["act"]]
        elif carried.get("venue"):
            venues = [carried["venue"]]
    if carried.get("pending") and kind is None and acts:
        kind = "set"
    return {"day": day, "kind": kind, "acts": acts, "venues": venues,
            "candidates": list(dict.fromkeys(candidates)), "times": times,
            "volume": float(volume[1]) if volume else None,
            "bag": bag[0] if bag else "", "message": message, "carried": carried,
            "size_reply": size_reply}


def display(value, day):
    suffix = "" if value.date().isoformat() == day else " (" + value.strftime("%d %b") + ")"
    return value.strftime("%H:%M") + suffix


def a4_size(message):
    text = normalize(message)
    if re.search(r"\b(?:a[3-5]\b.*\bor|or\b.*\ba[3-5]|between\b.*\ba[3-5])\b"
                 r"|\ba[3-5](?: (?:size|sized|bags?))* (?:to )?a[3-5]\b"
                 r"|\bfrom a[3-5]\b", text):
        return None
    if re.search(r"\b(?:not|unsure|uncertain|maybe|might|possibly|approximately|about|around|roughly) (?:an? )?a4\b"
                 r"|\b(?:unsure|uncertain|maybe|might|possibly|not sure|don t know)\b.*\ba4\b", text):
        return None
    if re.search(r"\btoo (?:wide|long|tall|large|big|deep|thick)\b"
                 r"|\b(?:does not|doesn t|will not|won t) fit\b", text):
        return None
    comparison = re.search(r"\b((?:no |not )?)(larger|bigger|wider|taller|longer|smaller) than a4\b", text)
    if comparison:
        if comparison[2] == "smaller":
            return None if comparison[1] else "within"
        return "within" if comparison[1] else "oversized"
    if re.search(r"\b(?:over|exceeds?|above|beyond) a4\b|\ba3(?: sized)?\b", text):
        return "oversized"
    if re.search(r"\b(?:up to|at most|within) a4\b|\ba4(?: (?:size|sized))? (?:hand carried )?bags?\b"
                 r"|\bbags? (?:is |that is |the size of )?a4(?: size| sized)?\b|^a4(?: size| sized)?$", text):
        return "within"
    return None


def evidence(row):
    return {"id": row["id"], "extract": row["text"][:360]}


def transfer_times(end, cutoff, minutes):
    walk = timedelta(minutes=minutes)
    arrival = end.astimezone(timezone.utc) + walk
    deadline = cutoff.astimezone(timezone.utc)
    late = max(0, int((arrival - deadline).total_seconds() / 60))
    return arrival.astimezone(end.tzinfo), (deadline - walk).astimezone(cutoff.tzinfo), late


class Terminal(Exception):
    def __init__(self, result):
        self.result = result


class Decision:
    def __init__(self, db, snapshot, request, deadline, rank):
        self.db, self.snapshot, self.request, self.deadline = db, snapshot, request, deadline
        self.rank = {key: index for index, key in enumerate(rank)}
        self.day = request["day"]
        self.zone = ZoneInfo(snapshot["timezone"])
        self.rows = {}

    @staticmethod
    def result(state, message, rows=(), context=None, timeline=(), history=()):
        return {"state": state, "message": message, "_sources": list(rows),
                "_history": list(history), "timeline": list(timeline), "_context": context}

    def stop(self, state, message, rows=(), context=None):
        raise Terminal(self.result(state, message, rows, context))

    async def exact(self, kind, **keys):
        rows = await self.db.exact(self.snapshot, self.day, kind, self.deadline, **keys)
        if len(rows) > 20:
            if kind == "set":
                self.stop("clarify", "Which set time or venue do you mean?")
            self.stop("unavailable", "There are too many current records to verify that detail.")
        for row in rows:
            if (row["kind"] != kind or row["day"] != self.day
                    or instant(row["published_at"]) > instant(self.snapshot["as_of"])
                    or (keys.get("acts") and row.get("act_id") not in keys["acts"])
                    or (keys.get("venue") and row["venue_id"] != keys["venue"])
                    or (keys.get("origin") and row.get("origin_id") != keys["origin"])):
                self.stop("unavailable", "I couldn’t verify the supporting records.")
            if kind == "bags":
                try:
                    claims = bag_claims(row)
                except ValueError:
                    self.stop("unavailable", "I couldn’t verify the supporting bag policy.")
                if (row["venue"] != self.snapshot["venues"].get(row["venue_id"])
                        or claims[0] is not row["backpacks"]
                        or claims[1] != row.get("max_backpack_litres")
                        or claims[2] is not row["hand_carried_a4"]):
                    self.stop("unavailable", "I couldn’t verify the supporting bag policy.")
            if kind == "entry" and (row["venue"] != self.snapshot["venues"].get(row["venue_id"])
                                    or row.get("inclusive") is not True or not entry_policy_supported(row)):
                self.stop("unavailable", "I couldn’t verify the supporting entry policy.")
            if kind == "walk":
                venues = self.snapshot["venues"]
                if (row["origin"] != venues.get(row["origin_id"])
                        or row["venue"] != venues.get(row["venue_id"])
                        or not walk_evidence_supported(row)):
                    self.stop("unavailable", "I couldn’t verify the supporting walking route.")
            self.rows[row["id"]] = row
        return sorted(rows, key=lambda row: (self.rank.get(row["id"], 999), row["id"]))

    def one(self, rows, fields, label, *, carried_occurrence=None, select=False):
        if not rows:
            self.stop("unknown", f"The current records don’t establish {label}.")
        sets = "occurrence_id" in rows[0]
        groups: dict[str | None, list[dict]] = {}
        for row in rows:
            groups.setdefault(row.get("occurrence_id"), []).append(row)
        for group in groups.values():
            if len({tuple(row.get(field) for field in fields) for row in group}) > 1:
                self.stop("conflict", f"Current records disagree about {label}.", group)
        if sets and carried_occurrence is not None and carried_occurrence in groups:
            return groups[carried_occurrence][0]
        if sets and len(groups) > 1:
            if select:
                times, venues = self.request["times"], self.request["venues"]
                matching = [group[0] for group in groups.values()
                            if (not times or group[0]["start"] in times)
                            and (not venues or group[0]["venue_id"] in venues)]
                if len(matching) == 1:
                    return matching[0]
            choices = ", ".join(f'{group[0]["start"]} at {group[0]["venue"]}' for group in groups.values())
            self.stop("clarify", f"Which set do you mean? The current slots are {choices}.", rows)
        return rows[0]

    async def set_for(self, act, *, carried_occurrence=None, select=False):
        label = self.snapshot["acts"][act]
        return self.one(await self.exact("set", acts=[act]), ("venue_id", "start_at", "end_at"),
                        f"a set for {label} on {self.day}", carried_occurrence=carried_occurrence,
                        select=select)

    async def decide(self):
        req = self.request
        kind, acts, venues = req["kind"], req["acts"], req["venues"]
        if req["candidates"]:
            options = await self.exact("set", acts=req["candidates"])
            active = list(dict.fromkeys(row["act_id"] for row in options))
            if len(active) > 1:
                names = " or ".join(self.snapshot["acts"][act] for act in active)
                self.stop("clarify", f"Do you mean {names}?", options,
                          {"day": self.day, "pending": active})
            if not active:
                self.stop("unknown", f"The current records don’t establish a matching set on {self.day}.")
            acts = active
        if kind == "transfer":
            if len(acts) != 2:
                self.stop("clarify", "Which two sets are you trying to get between?")
            return await self.transfer(acts)
        if kind == "set":
            if len(acts) != 1:
                self.stop("clarify", "Which act’s schedule would you like to check?")
            row = await self.set_for(acts[0], select=True)
            start = self.display(instant(row["start_at"]))
            end = self.display(instant(row["end_at"]))
            history = await self.db.history(self.snapshot, row, self.deadline)
            revision = " The current update replaces the earlier listing." if history else ""
            confirmation = re.match(r"\s*(?:is|does)\b", req["message"], re.I)
            checks = bool(req["times"] or venues)
            matches_claim = ((not req["times"] or row["start"] in req["times"])
                             and (not venues or row["venue_id"] in venues))
            prefix = ("Yes. " if matches_claim else "No. ") if confirmation and checks else ""
            return self.result("answer", f'{prefix}{row["artist"]} plays at {row["venue"]} '
                               f'from {start} to {end}.{revision}',
                               [row], self.destination(row), history=history)
        if kind == "walk":
            if len(venues) != 2:
                self.stop("clarify", "Which venue are you leaving, and where are you going?")
            row = await self.route(*venues)
            return self.result("answer", f'The listed walk from {row["origin"]} to {row["venue"]} '
                               f'takes {row["minutes"]} minutes. Allow extra time for crowds.', [row])
        if kind not in {"entry", "bags"}:
            self.stop("clarify", "Which act, walk, or venue rule would you like to check?")
        if len(venues) > 1 or (not venues and len(acts) > 1):
            self.stop("clarify", "Which venue do you mean?")
        provenance = []
        if venues:
            venue = venues[0]
            context = {"day": self.day, "venue": venue}
        elif acts:
            carried = req["carried"]
            row = await self.set_for(acts[0], carried_occurrence=(
                carried.get("occurrence") if carried.get("act") == acts[0] else None))
            venue = row["venue_id"]
            context = self.destination(row)
            provenance = [row]
        else:
            self.stop("clarify", "Which venue do you mean?")
        label = self.snapshot["venues"][venue]
        if kind == "bags":
            rule = self.one(await self.exact("bags", venue=venue),
                            ("backpacks", "max_backpack_litres", "hand_carried_a4"), f"bag rules at {label}")
            return self.bags(rule, provenance, context)
        gate = await self.gate(venue)
        cutoff = gate["last_entry"]
        times = req["times"]
        if len(times) > 1:
            self.stop("clarify", "What time do you expect to arrive?")
        if not times:
            return self.result("answer", f"Last entry at {label} is {cutoff}, inclusive.",
                               [*provenance, gate], context)
        arrival = clock(self.day, times[0], self.snapshot["timezone"])
        deadline = clock(self.day, cutoff, self.snapshot["timezone"])
        late = int((arrival.astimezone(timezone.utc) - deadline.astimezone(timezone.utc)).total_seconds() / 60)
        unit = "minute" if late == 1 else "minutes"
        message = (f"No. {times[0]} is {late} {unit} after last entry at {cutoff}."
                   if late > 0 else f"Yes. {label} admits arrivals through {cutoff}, inclusive.")
        return self.result("calculate", message, [*provenance, gate], context)

    def destination(self, row):
        return {"day": self.day, "act": row["act_id"], "occurrence": row["occurrence_id"]}

    def display(self, value):
        return display(value.astimezone(self.zone), self.day)

    async def route(self, origin, venue):
        return self.one(await self.exact("walk", venue=venue, origin=origin),
                        ("minutes",), f'a walk from {self.snapshot["venues"][origin]} '
                        f'to {self.snapshot["venues"][venue]}')

    async def gate(self, venue):
        return self.one(await self.exact("entry", venue=venue), ("last_entry", "inclusive"),
                        f'last entry at {self.snapshot["venues"][venue]}')

    async def transfer(self, acts):
        first = await self.set_for(acts[0])
        second = await self.set_for(acts[1])
        route = await self.route(first["venue_id"], second["venue_id"])
        gate = await self.gate(second["venue_id"])
        end = instant(first["end_at"])
        cutoff = clock(self.day, gate["last_entry"], self.snapshot["timezone"])
        arrival, latest, late = transfer_times(end, cutoff, route["minutes"])
        end_str, arrival_str, cutoff_str, latest_str = map(self.display, (end, arrival, cutoff, latest))
        start_at = instant(second["start_at"])
        start = self.display(start_at)
        verdict = (f"No. You’d be {late} minute{'s' if late != 1 else ''} late."
                   if late else "Yes, using the listed walk time.")
        message = (
            f'{verdict} {first["artist"]} ends at {first["venue"]} at {end_str}. '
            f'{second["artist"]} now starts at {second["venue"]} at {start}. '
            f'The {route["minutes"]}-minute walk gets you there at {arrival_str}. '
            f'Last entry is {cutoff_str}, inclusive. Leave by {latest_str} using the listed '
            'walk time and allow extra time for crowds.'
        )
        timeline = sorted([
            (latest, "Latest departure", [route, gate]),
            (end, "First set ends", [first]),
            (cutoff, "Last entry", [gate]),
            (arrival, "Arrival after the walk", [first, route]),
            (start_at, "Next set starts", [second]),
        ], key=lambda event: event[0].timestamp())
        history = await self.db.history(self.snapshot, second, self.deadline)
        return self.result("calculate", message, [first, second, route, gate], self.destination(second),
                           [{"time": self.display(at), "label": label,
                             "sources": [row["id"] for row in rows]} for at, label, rows in timeline],
                           history)

    def bags(self, row, provenance, context):
        label = row["venue"]
        sources = [*provenance, row]
        allowance = " Small hand-carried bags up to A4 size are permitted." if row["hand_carried_a4"] else ""
        bag = self.request["bag"]
        size_reply = self.request["size_reply"]
        if size_reply is not None or bag in {"bag", "bags", "a4", "a3"}:
            if not allowance:
                self.stop("unknown", f"The current records don’t establish a hand-carried bag allowance at {label}.")
            size = size_reply or a4_size(self.request["message"])
            if size in {None, "unclear"}:
                self.stop("clarify", "Is it a hand-carried bag no larger than A4?",
                          sources, {**context, "pending_detail": "hand_carried_size"})
            if size in {"oversized", "ineligible"}:
                return self.result("answer", f"No. {label} only permits hand-carried bags up to A4 size.",
                                   sources, context)
            return self.result("answer", f"Yes, if it’s hand-carried. {label} allows bags up to A4 size.",
                               sources, context)
        if not row["backpacks"]:
            message = f"Backpacks are prohibited at {label}." + allowance
        else:
            limit = row["max_backpack_litres"]
            volume = self.request["volume"]
            if volume is None:
                self.stop("clarify", f"{label} allows backpacks up to {limit} litres. How many litres is yours?",
                          sources, {**context, "pending_detail": "backpack_volume"})
            verdict = "Yes" if volume <= limit else "No"
            message = f"{verdict}. {label} allows backpacks up to {limit} litres."
        return self.result("answer", message, sources, context)

    def valid_timeline(self, timeline, sources):
        if not timeline:
            return True
        if [row["kind"] for row in sources] != ["set", "set", "walk", "entry"]:
            return False
        first, second, walk, gate = sources
        if (walk["origin_id"] != first["venue_id"] or walk["venue_id"] != second["venue_id"]
                or gate["venue_id"] != second["venue_id"]):
            return False
        end = instant(first["end_at"])
        cutoff = clock(self.day, gate["last_entry"], self.snapshot["timezone"])
        arrival, latest, _ = transfer_times(end, cutoff, walk["minutes"])
        expected = {
            "Latest departure": (self.display(latest), [walk["id"], gate["id"]]),
            "First set ends": (self.display(end), [first["id"]]),
            "Last entry": (self.display(cutoff), [gate["id"]]),
            "Arrival after the walk": (self.display(arrival), [first["id"], walk["id"]]),
            "Next set starts": (self.display(instant(second["start_at"])), [second["id"]]),
        }
        return len(timeline) == len(expected) and {
            event["label"]: (event["time"], event["sources"]) for event in timeline
        } == expected

    def validate(self, result):
        sources = result.pop("_sources")
        history = result.pop("_history")
        context = result.pop("_context")
        if any(self.rows.get(row["id"]) != row for row in sources):
            return self.result("unavailable", "I couldn’t verify the supporting records.")
        allowed_history = {row["supersedes"] for row in sources if row.get("supersedes")}
        for row in history:
            if (row["id"] not in allowed_history or row["id"] in self.rows or row["day"] != self.day
                    or instant(row["published_at"]) > instant(self.snapshot["as_of"])):
                return self.result("unavailable", "I couldn’t verify the supporting records.")
            if row.get("supersedes"):
                allowed_history.add(row["supersedes"])
        if not self.valid_timeline(result["timeline"], sources):
            return self.result("unavailable", "I couldn’t verify the supporting records.")
        return {**result, "sources": [evidence(row) for row in sources],
                "history": [evidence(row) for row in history], "_context": context}


async def calculate(decision):
    try:
        result = await decision.decide()
    except Terminal as terminal:
        result = terminal.result
    if (result["_context"] is None
            and decision.request["carried"].get("pending_detail") == "hand_carried_size"
            and decision.request["size_reply"] is None):
        result["_context"] = {}
    return result


def validate(decision, result):
    validated = decision.validate(result)
    if "_sources" in validated:
        return {"state": "unavailable", "message": validated["message"],
                "sources": [], "history": [], "timeline": [], "_context": None}
    return validated


async def decide(db, snapshot, request, deadline, rank):
    decision = Decision(db, snapshot, request, deadline, rank)
    return validate(decision, await calculate(decision))
