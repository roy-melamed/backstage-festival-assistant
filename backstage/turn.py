"""Deterministic identity, exact evidence expansion and grounded decisions."""
import re
from datetime import date, timedelta, timezone
from zoneinfo import ZoneInfo

from .corpus import bag_claims, clock, entry_policy_supported, instant, normalize, walk_evidence_supported
from .providers import INTENTS, SLOT_TYPES


def named_spans(text, names):
    spans = []
    for identity, label in names.items():
        for match in re.finditer(r"(?<!\w)" + re.escape(normalize(label)) + r"(?!\w)", text):
            spans.append((match.start(), match.end(), identity))
    selected: list[tuple[int, int, str]] = []
    for start, end, identity in sorted(spans, key=lambda span: (span[0], -span[1])):
        if not selected or selected[-1][1] <= start:
            selected.append((start, end, identity))
    return selected


def matches(text, names):
    return list(dict.fromkeys(identity for _, _, identity in named_spans(text, names)))


CLOSING_MUSIC = (r"(?:encores?|finales?|(?:final|last|closing) (?:song|number|track|tune|bar|note|chord)s?|"
                 r"(?:end|finish|close) of (?:the |their )?(?:set|show|performance))")
ATTENDANCE = r"(?:catch(?:ing)?|caught|watch(?:ing|ed)?|see(?:ing)?|seen|hear(?:ing)?|heard|stay(?:ing)? for|listen(?:ing)? to)"
SET_END_CLAUSE = (r"(?:after|once|when|if|as soon as|(?:stay(?:ing)?|wait(?:ing)?) (?:there )?until"
                  r"|wait(?:ing)? for)")
GATE_GOAL = re.compile(
    r"\b(?:gates?|doors?|admission|(?:last )?entry|cutoff|cut off) (?:at|for|of|to) (?:the )?$"
)
MOVEMENT_GOAL = re.compile(
    r"\b(?:get|make it|arrive|reach) (?:there |inside |in )?"
    r"(?:past|through|before) (?:the )?(?:(?:last )?(?:entry|gates?|doors?|cutoff|cut off)"
    r"|(?:they )?(?:close|shut|stop (?:admitting|letting (?:people|us|me) in)))"
    r"(?: (?:close|closes|shut|shuts|in time|on time))* (?:at|for|of|to) (?:the )?$"
)


def directed_endpoints(text, names, *, acts=(), departing=False):
    roles: dict[str, set[str]] = {"origin": set(), "destination": set()}
    previous_end = 0
    spans = named_spans(text, names)
    for index, (start, end, identity) in enumerate(spans):
        prefix = text[previous_end:start]
        next_start = spans[index + 1][0] if index + 1 < len(spans) else len(text)
        suffix = text[end:next_start]
        if re.search(r"\bor (?:the )?$|\bor (?:still )?(?:watch|catch|make|walk|head|go|leave)\b", prefix):
            return []
        if ORIGIN.search(prefix) or (departing and re.search(
            r"\b(?:i am|i m|we are|we re) (?:currently |now )?at (?:the )?$", prefix
        )):
            roles["origin"].add(identity)
        attendance = bool(re.search(rf"\b{ATTENDANCE} (?:the )?$", prefix))
        temporal_prefix = bool(re.search(
            rf"\b{SET_END_CLAUSE} (?:(?:i |we )?{ATTENDANCE} )?(?:the )?$", prefix
        ))
        closing_object = identity in acts and bool(re.match(
            rf" (?:s |playing (?:its |their |the )?|play (?:its |their |the )?)?{CLOSING_MUSIC}\b", suffix
        ))
        closing_subject = identity in acts and (
            re.search(rf"\b(?:{ATTENDANCE}|{SET_END_CLAUSE}) (?:the )?{CLOSING_MUSIC} (?:of|by|from) $", prefix)
            or (re.match(
                rf" (?:s (?:set|show|performance|slot|{CLOSING_MUSIC}) )?"
                r"(?:ends?|finish(?:es)?|wraps? up|is (?:over|done)|comes to an end"
                r"|has (?:ended|finished)|to (?:end|finish))\b", text[end:]
            ) and (not prefix or attendance or re.search(
                rf"\b{SET_END_CLAUSE} (?:(?:the )?(?:set|show|performance|slot|{CLOSING_MUSIC}) "
                r"(?:by|from|of) )?$", prefix
            )))
        )
        sequence = re.search(
            r"\b(?:then|(?:and|but) (?:still|make|reach|get|go|head|walk)|(?:can|could|will|would) (?:i|we))\b",
            suffix,
        )
        closing_departure = closing_object and (temporal_prefix or (attendance and sequence))
        if closing_subject or closing_departure:
            roles["origin"].add(identity)
        if (not (closing_departure and attendance) and DESTINATION.search(prefix)) or GATE_GOAL.search(prefix) or (
            MOVEMENT_GOAL.search(prefix)
        ) or (departing and re.fullmatch(r"(?: at (?:exactly )?[0-9 ]+(?:[ap] m|[ap]m)?)? for (?:the )?", prefix)):
            roles["destination"].add(identity)
        previous_end = end
    origin, destination = roles["origin"], roles["destination"]
    if len(origin) == len(destination) == 1 and not origin & destination:
        return [next(iter(origin)), next(iter(destination))]
    return []



WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
ORIGIN = re.compile(
    r"\b(?:from|leave|leaving|depart(?:ing)?(?: from)?|set(?:ting)? off from|out of"
    r"|(?:start(?:ing)?|begin(?:ning)?)(?: (?:my|our|the) (?:walk|journey))? (?:at|from)"
    r"|(?:stay|staying) (?:to|until) (?:the )?end of)"
    r"(?: (?:just outside|right outside|inside|the grounds of|the gates of))* (?:the )?$"
)
DESTINATION = re.compile(
    r"\b(?:to|into|inside|enter(?:ing)?|reach|catch|make(?: it (?:over )?to)?|in time for|arrive at|get in (?:at|for)|last entry (?:at|for)"
    r"|(?:get (?:in|inside)|be (?:let in|admitted)|arrive) (?:(?:over|back|there) )?at"
    r"|(?:get into|enter) (?:the )?(?:venue|stage|hall) at"
    r"|(?:let|admit) (?:me|us) (?:in (?:(?:over|back) )?at|into|to)|admission (?:at|to)|doors? (?:at|of))"
    r"(?: (?:straight|directly|on time))* (?:the )?$"
)
DEPARTURE = re.compile(
    r"\b(?:leav(?:e|ing)|depart(?:ing|ure)?|head(?:ing)? (?:out|from|over)"
    r"|set(?:ting)? off|(?:start(?:ing)?|begin(?:ning)?)(?: (?:my|our|the) (?:walk|journey))? (?:from|at)"
    r"|(?:walk(?:ing)?|go(?:ing)?|com(?:e|ing)) (?:out of|from))\b"
)
ENTRY = re.compile(
    r"\b(?:enter|entry|admission|admitted|arriv(?:e|al|ing)|cut ?off|get in(?:to)?"
    r"|let (?:me|us|people|visitors) (?:in|inside|through)|let (?:in|inside)|stop admitting"
    r"|wave (?:me|us|people) through|get through (?:the )?(?:door|doors|gate|gates)"
    r"|make it inside|latest (?:i|we) can show up|(?:show(?:ing)?|turn(?:ing)?|roll(?:ing)?) up|doors? (?:clos(?:e|es|ing)|shut)"
    r"|doors?(?: .{0,48})? (?:be|still) open|last chance to get in|too late)\b"
)
VOLUME = re.compile(r"(?<![\w.,+~−-])([0-9]{1,5}(?:\.[0-9]{1,3})?)\s*-?\s*(?:lit(?:re|er)s?|l)\b", re.I)
VOLUME_UNIT = re.compile(r"\blit(?:re|er)s?\b|(?:\d|\b)l\b", re.I)
CAPACITY_SUBJECT = r"(?:it|mine|this one|that one|my one|(?:my|the) (?:back ?pack|rucksack|daypack|knapsack|pack|bag))"
CAPACITY_BAG = r"(?:back ?packs?|rucksacks?|daypacks?|knapsacks?|packs?|bags?|handbags?|purses?|totes?|ones?)"
CAPACITY_ALLOWED = r"(?:allowed|ok|okay|acceptable|fine|permitted)"
CAPACITY_RELATION = (
    r"(?:is|s|holds?|fits?|takes?|has(?: a capacity of)?|carries|comes in at"
    r"|(?:is|s) (?:rated|listed)(?: for| as| at)?)"
)
BACKPACKS = {"backpack", "backpacks", "back pack", "back packs", "rucksack", "rucksacks",
             "pack", "packs", "daypack", "daypacks", "knapsack", "knapsacks"}
HOUR_WORDS = "twelve one two three four five six seven eight nine ten eleven".split()
MINUTE_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                "fifteen sixteen seventeen eighteen nineteen twenty").split()
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
SPOKEN_CLOCK = re.compile(
    r"\b(" + "|".join(HOUR_WORDS) + r") ((?:oh|o)[ -](?:"
    + "|".join(HOUR_WORDS[1:10]) + r")|(?:"
    + "|".join(MINUTE_WORDS[10:20]) + r")|(?:" + "|".join(TENS)
    + r")(?:[ -](?:" + "|".join(HOUR_WORDS[1:10]) + r"))?)"
    r"(?:\s*([ap]\.?m\.?|in the (?:morning|afternoon|evening)|at night|tonight))?\b", re.I,
)
CLOCK = re.compile(
    r"(?<![\w:])(?P<hour>\d{1,2})(?:(?P<separator>[:.])(?P<minute>\d{2}))?"
    r"\s*(?P<period>[ap]\.?m\.?|in the (?:morning|afternoon|evening)|at night|tonight)?(?![\w:])",
    re.I,
)


def requested_day(message, text, snapshot, context):
    anchor = date.fromisoformat(snapshot["day"])
    hints = set()
    for match in re.finditer(r"\b\d{4}-\d{2}-\d{2}\b", message):
        hints.add(date.fromisoformat(match[0]))
    for match in re.finditer(r"\b(today|tomorrow|yesterday)\b", text):
        hints.add(anchor + timedelta(days={"today": 0, "tomorrow": 1, "yesterday": -1}[match[0]]))
    for match in re.finditer(r"\b(?:(next|last|this) )?(" + "|".join(WEEKDAYS) + r")s?\b", text):
        offset = (WEEKDAYS.index(match[2]) - anchor.weekday()) % 7
        if match[1] == "last":
            offset -= 7
        elif match[1] == "next" and offset == 0:
            offset = 7
        hints.add(anchor + timedelta(days=offset))
    if len(hints) > 1:
        raise ValueError("Conflicting dates")
    return next(iter(hints)).isoformat() if hints else context.get("day", snapshot["day"])


def clock_mentions(message):
    times = []
    invalid = False
    relative_times = list(re.finditer(
        r"\b(quarter to|quarter past|half past) "
        r"(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|1[0-2]|[1-9])"
        r"(?:\s*([ap]\.?m\.?|in the (?:morning|afternoon|evening)|at night|tonight))?\b",
        message, re.I,
    ))
    for match in CLOCK.finditer(message):
        if any(relative.start() <= match.start() < relative.end() for relative in relative_times):
            continue
        hour = int(match["hour"])
        minute = int(match["minute"] or 0)
        period = re.sub(r"[. ]", "", (match["period"] or "").lower())
        if not period and match["separator"] != ":":
            continue
        if minute > 59 or hour > (12 if period else 23) or (period and hour == 0):
            invalid = True
            continue
        if period:
            hour = hour % 12 + 12 * (period not in {"am", "inthemorning"})
        times.append((match.start(), match.end(), f"{hour:02}:{minute:02}"))
    for match in relative_times:
        if not match[3]:
            invalid = True
            continue
        words = "twelve one two three four five six seven eight nine ten eleven".split()
        hour = (int(match[2]) % 12) if match[2].isdigit() else words.index(match[2].lower())
        period = re.sub(r"[. ]", "", match[3].lower())
        hour += 12 if period not in {"am", "inthemorning"} else 0
        delta = {"quarter to": -15, "quarter past": 15, "half past": 30}[match[1].lower()]
        hour, minute = divmod((hour * 60 + delta) % 1440, 60)
        times.append((match.start(), match.end(), f"{hour:02}:{minute:02}"))
    for match in SPOKEN_CLOCK.finditer(message):
        if not match[3]:
            if re.search(r"\b(?:at|by|after|before|around|exactly)$", normalize(message[:match.start()])):
                invalid = True
            continue
        hour = HOUR_WORDS.index(match[1].lower())
        period = re.sub(r"[. ]", "", match[3].lower())
        hour += 12 if period not in {"am", "inthemorning"} else 0
        words = normalize(match[2]).split()
        if words[0] in {"oh", "o"}:
            minute = HOUR_WORDS.index(words[1])
        elif words[0] in TENS:
            minute = TENS[words[0]] + (HOUR_WORDS.index(words[1]) if len(words) == 2 else 0)
        else:
            minute = MINUTE_WORDS.index(words[0])
        times.append((match.start(), match.end(), f"{hour:02}:{minute:02}"))
    for match in re.finditer(r"\b(noon|midnight)\b", message, re.I):
        times.append((match.start(), match.end(), "12:00" if match[0].lower() == "noon" else "00:00"))
    return sorted((start, start + len(message[start:end].rstrip()), value)
                  for start, end, value in times), invalid


def time_relation(message, start, end):
    prefix = normalize(message[:start])
    suffix = normalize(message[end:])
    modifiers = (
        ("at_or_after", r"at or after|no earlier than|not earlier than|not before|at least|from"),
        ("after", r"not by"),
        ("by", r"at or before|no later than|not later than|not after|by"),
        ("after", r"after|later than|past"),
        ("before", r"before|earlier than"),
        ("uncertain", r"around|about|roughly|approximately|near|close to|circa|between|until"
                      r"|following|shortly|above|below|beyond|under|over|not at|instead of|other than|not"),
    )
    if re.search(r"\b(?:around|about|roughly|approximately|circa) (?:at|after|before|by)$", prefix):
        return "uncertain"
    default = "exact" if not prefix or re.search(
        r"\b(?:at|exactly|precisely|show up|turn up|roll up|arrive|get there)$", prefix
    ) else "uncertain"
    relation = next((kind for kind, pattern in modifiers if re.search(rf"\b(?:{pattern})$", prefix)), default)
    if re.match(r"(?:or later|onwards?|and after)\b", suffix):
        return "at_or_after" if relation in {"exact", "at_or_after"} else "uncertain"
    if re.match(r"(?:or earlier|at the latest|and before)\b", suffix):
        return "by" if relation in {"exact", "by"} else "uncertain"
    if re.match(r"(?:ish|give or take|approximately|or|to|plus|minus)\b", suffix):
        return "uncertain"
    return relation


def capacity_venue_scope(prefix: str, venue_names: dict[str, str]) -> tuple[str | None, str]:
    """Parse a leading location or change-of-plan clause independently of bag syntax."""
    spans = named_spans(prefix, venue_names)
    for start, end, destination in spans:
        lead = re.sub(r"^(?:and|but|so) ", "", prefix[:start])
        tail = prefix[end:]
        change_of_plan = r"(?:change of plans?|new plan|actually|instead|for a change|on second thought|i ve changed my mind)"
        condition = r"(?:if|what if|suppose|assuming|say)"
        subject = r"(?:i|we)(?: (?:am|are|m|re|ll|will|would|were|decide to|plan to))?"
        movement = (r"(?:go(?:ing)?|head(?:ing|ed)?|switch(?:ing)?|mov(?:e|ing)|"
                    r"end(?:ing)? up|wind(?:ing)? up|stop(?:ping)? by)")
        location = (
            rf"(?:(?:{change_of_plan}) )?(?:(?:{condition}) )?"
            rf"(?:(?:{subject}) )?(?:(?:{movement})(?: (?:over|back|straight))? )?(?:at|in|into|inside|to|for) "
        )
        alternatives = "|".join(
            re.escape(normalize(name)) for identity, name in venue_names.items() if identity != destination
        )
        replace_old = rf"(?:instead of (?:the )?(?:{alternatives}) )?" if alternatives else ""
        destination_clause = rf"(?:{condition} )?(?:it(?: is| s| will be)|(?:the|our) destination is) "
        if not re.fullmatch(
            rf"{replace_old}(?:{location}|{destination_clause}|{change_of_plan} |{condition} )(?:the )?", lead
        ):
            continue
        if alternatives:
            tail = re.sub(rf"^ instead of (?:the )?(?:{alternatives})(?= |$)", "", tail)
        if re.match(r" (?:or|and|rather than)\b", tail):
            continue
        tail = re.sub(r"^ (?:instead|this time|after all|now)\b", "", tail)
        return destination, tail.strip()
    return None, prefix


def exact_capacity(message: str, venue_names: dict[str, str]) -> tuple[float | None, str | None]:
    """Accept a single quantity only in a supported capacity statement or question."""
    amounts = list(VOLUME.finditer(message))
    if len(amounts) != 1:
        return None, None
    amount = amounts[0]
    raw_before, raw_after = message[:amount.start()].rstrip(), message[amount.end():].strip()
    if (raw_before.endswith(("-", "−", "/", ".")) or re.search(r"[0-9],$", raw_before)
            or re.match(r"[-−/]", raw_after) or re.search(r"[+±~≈≠≤≥<>=]", raw_before + raw_after)):
        return None, None
    raw_after = re.sub(r"\b(?:on\s+)?[0-9]{4}-[0-9]{2}-[0-9]{2}[.!?]*$", "", raw_after, flags=re.I)
    before, after = normalize(raw_before), normalize(raw_after)
    after = re.sub(r"\b(?:on )?(?:today|tomorrow|yesterday|" + "|".join(WEEKDAYS) + r")$", "", after).strip()
    destination, before = capacity_venue_scope(before, venue_names)
    for identity, label in venue_names.items():
        venue = re.escape(normalize(label))
        suffix = re.search(rf"(?:^| )(?:at|in|inside|into|to) (?:the )?{venue}$", after)
        if suffix:
            if destination is not None and identity != destination:
                return None, None
            after = after[:suffix.start()].strip()
    before = re.sub(r"^(?:here|there)(?: |$)", "", before)
    after = re.sub(r"(?:^| )(?:here|there)$", "", after).strip()
    if re.fullmatch(
        rf"(?:{CAPACITY_SUBJECT} (?:(?:actually|only) )?{CAPACITY_RELATION}(?: a)?"
        r"|(?:the |its )?capacity(?: is)?|mine|my one|this one|that one)", before
    ):
        allowed = after in {"", "of capacity", "when full"}
    elif re.fullmatch(r"(?:would|is|does)", before):
        allowed = bool(re.fullmatch(rf"(?:be )?(?:fit|work|count|{CAPACITY_ALLOWED})", after))
    elif re.fullmatch(
        r"(?:(?:can|could|may|should) (?:i|we) (?:bring|take|carry|use|have)"
        r"|is it (?:ok|okay|allowed|permitted|fine) to (?:bring|take|carry)"
        r"|(?:will|would|do) they (?:allow|accept|permit|let (?:me|us) (?:bring|take|carry))"
        r"|(?:what|how) about|is|are|would|i (?:have(?: got)?|ve got|own|am bringing))?(?: ?(?:my|our|the|a|an))?"
        r"(?: ?(?:small|large|compact|regular|standard))?", before
    ) and re.match(rf"{CAPACITY_BAG}\b", after):
        allowed = bool(re.fullmatch(
            rf"{CAPACITY_BAG}(?: (?:is |are |be )?(?:{CAPACITY_ALLOWED}|fit|work))?", after
        ))
    else:
        allowed = before in {"", "what about", "how about", "just", "exactly"} and (
            not after or bool(re.fullmatch(
                rf"(?:for {CAPACITY_SUBJECT}|mine|{CAPACITY_SUBJECT} {CAPACITY_RELATION}"
                rf"|is (?:its|the) capacity|is what {CAPACITY_SUBJECT} holds)", after
            ))
        )
    value = float(amount[1])
    return (value if allowed and value > 0 else None), destination


def performer_arrival(text, names):
    """Recognize a named performer as the subject of an arrival expression."""
    if re.search(
        r"\b(?:(?:can|could|may|will|would|do) (?:i|we) (?:still )?"
        r"(?:enter|get in(?:to)?|show up|arrive|turn up|roll up|make it inside)"
        r"|(?:let|admit|wave) (?:me|us))\b", text,
    ):
        return None
    for _, end, _ in named_spans(text, names):
        suffix = text[end:]
        if re.match(
            r" (?:(?:will|would|can|might|is|be|normally|usually|actually|scheduled to|due to|expected to) )*"
            r"(?:arriv(?:e|es|ing)|(?:show(?:s|ing)?|turn(?:s|ing)?|roll(?:s|ing)?) up)\b", suffix
        ):
            return ("set" if re.match(
                r" (?:(?:will|would|can|might|is|be|normally|usually|actually|scheduled to|due to|expected to) )*"
                r"(?:arriv(?:e|es|ing)|(?:show(?:s|ing)?|turn(?:s|ing)?|roll(?:s|ing)?) up)"
                r"(?: (?:directly|live))? (?:on|onto|to) (?:the )?stage\b", suffix
            ) else "clarify")
    return None


def resolve(message, snapshot, context, *, advisory_kind=None):
    text = normalize(message)
    try:
        day = requested_day(message, text, snapshot, context)
    except (ValueError, OverflowError):
        return {"error": "Which festival date do you mean?"}
    carried = context if context.get("day") == day else {}
    acts = matches(text, snapshot["acts"])
    venues = matches(text, snapshot["venues"])
    mentions, invalid_time = clock_mentions(message)
    times = [value for _, _, value in mentions]
    relations = [time_relation(message, start, end) for start, end, _ in mentions]
    departure = DEPARTURE.search(text)
    departure_times = []
    for (position, _, value), relation in zip(mentions, relations):
        before = normalize(message[:position])
        after = normalize(message[position:])
        movements = list(DEPARTURE.finditer(before))
        if movements:
            between = before[movements[-1].end():]
            if ENTRY.search(between) or re.search(r"\b(?:reach|starts?)\b", between):
                continue
        elif before not in {"", "at", "if at"} or not DEPARTURE.search(after):
            continue
        if relation != "exact":
            invalid_time = True
        departure_times.append(value)
    volumes = list(VOLUME.finditer(message))
    capacity_mentioned = bool(volumes or VOLUME_UNIT.search(message))
    venue_names = {venue: snapshot["venues"][venue] for venue in venues}
    volume, capacity_venue = exact_capacity(message, venue_names) if capacity_mentioned else (None, None)
    bag = re.search(r"\b(back\s?packs?|rucksacks?|daypacks?|knapsacks?|bags?|handbags?|purses?|totes?|a[34])\b", text)
    if not bag and re.search(
        r"\b(?:my|our|a|the|carry|bring|take|(?:litre|liter)s?|l) (?:small |large |day )?packs?\b"
        r"|\bpacks? (?:allowed|permitted|policy|rules?|size|limit)\b", text,
    ):
        bag = re.search(r"\bpacks?\b", text)
    bag_policy = re.search(r"\b(?:what (?:can i|i can|may i) (?:bring|carry|take)"
                           r"|what (?:items|belongings) (?:are allowed|can i bring)"
                           r"|(?:bring|carry|take) (?:my |our )?(?:stuff|belongings|personal items)"
                           r"|hand luggage|baggage|personal items|carry in(?:to)?|bring belongings)\b", text)
    explicit_bag_rule = bool(bag and not capacity_mentioned and (
        re.search(r"\b(?:limit|limits|rules?|policy|restrictions?)\b", text)
        or re.search(r"^are (?:[a-z]+ )*?(?:packs|backpacks|daypacks|rucksacks|knapsacks) "
                     r"(?:allowed|permitted)\b", text)
    ))
    names = {**{act: snapshot["acts"][act] for act in acts},
             **{venue: snapshot["venues"][venue] for venue in venues}}
    direction = directed_endpoints(text, names, acts=acts, departing=bool(departure)) if len(names) == 2 else []
    if set(acts) & set(venues):
        direction = []
    if bag or bag_policy:
        kind = "bags"
    elif len(acts) + len(venues) >= 2 and acts and venues and (
        direction or departure or re.search(r"\b(?:walk|walking|transfer|head|reach|make it|get to)\b", text)
    ):
        kind = "transfer"
    elif len(acts) >= 2 and (direction or departure or ENTRY.search(text) or re.search(
            r"\b(?:stay|wait|make|reach|get|walk|catch|transfer|end|ends|finishes)\b", text)):
        kind = "transfer"
    elif len(venues) == 2 and not ENTRY.search(text) and re.search(
            r"\b(?:how long|walking time|walk time|duration)\b", text):
        kind = "walk"
    elif len(venues) == 2 and (departure or ENTRY.search(text) or re.search(r"\b(?:make|reach|get to)\b", text)):
        kind = "transfer"
    elif len(venues) == 2 and re.search(r"\b(walk|walking|transfer)\b", text):
        kind = "walk"
    elif ENTRY.search(text):
        performer = performer_arrival(text, {act: snapshot["acts"][act] for act in acts})
        if performer == "clarify":
            return {"error": "Are you asking when the act performs, or checking visitor entry?"}
        kind = performer or "entry"
    elif acts or re.search(r"\b(playing|play|set(?! aside\b)|starts?|ends?|schedule|moved|on stage)\b", text):
        kind = "set"
    else:
        kind = advisory_kind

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
    if capacity_venue and (kind == "bags" or kind is None):
        venues = [capacity_venue]
    bag_name = bag[0] if bag else ""
    bag_topic = carried.get("bag_topic")
    if kind is None and capacity_mentioned:
        target_context = venues or acts or carried.get("venue") or carried.get("act")
        before = normalize(message[:volumes[0].start()]) if volumes else text
        after = normalize(message[volumes[-1].end():]) if volumes else ""
        venue_suffix = (
            len(venues) == 1 and after in {
                f"at {normalize(snapshot['venues'][venues[0]])}",
                f"at the {normalize(snapshot['venues'][venues[0]])}",
            }
        )
        bare_capacity = before in {"", "what about", "how about", "just", "about"} and (not after or venue_suffix)
        referential_capacity = re.search(
            r"\b(?:it|mine|this one|that one|my one)\b.*"
            r"\b(?:is|s|holds?|fits?|takes?|has|carries|capacity|rated|listed|comes in at)\b", text
        ) or re.search(r"\b(?:would|is|does)\b.*\b(?:fit|work|count|ok|okay|allowed|acceptable|fine)\b", text) or (
            bool(re.fullmatch(rf"(?:for {CAPACITY_SUBJECT}|is (?:its|the) capacity)", after))
        )
        stated_capacity = before in {"capacity", "capacity is", "the capacity is", "its capacity is"}
        if target_context and (bare_capacity or bag_topic or carried.get("pending_detail") == "backpack_volume"):
            kind = "bags"
            if (bare_capacity or referential_capacity or stated_capacity or volume is not None
                    or re.match(rf"{CAPACITY_SUBJECT}\b", text)):
                bag_name = bag_topic or "backpack"
    if kind is None and bag_topic and re.fullmatch(
        rf"(?:is|are|would) (?:a |the )?(?:small |large |compact |regular |standard )?"
        rf"ones? (?:be )?{CAPACITY_ALLOWED}(?: here| there)?", text
    ):
        kind, bag_name = "bags", bag_topic
    if (kind is None and len(venues) == 1 and bag_topic
            and re.search(r"^(?:(?:and|what about|how about|at|instead) )", text)):
        kind, bag_name = "bags", bag_topic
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
    if kind == "transfer" and direction and not departure_times and len(mentions) == 1:
        position, _, value = mentions[0]
        prefix = normalize(message[:position])
        origin_spans = named_spans(prefix, {direction[0]: names[direction[0]]})
        if (relations[0] == "exact" and origin_spans
                and prefix[origin_spans[-1][1]:].strip() in {"at", "at exactly"}
                and ORIGIN.search(prefix[:origin_spans[-1][0]])):
            departure_times.append(value)
    return {"day": day, "kind": kind, "acts": acts, "venues": venues, "direction": direction,
            "time_relations": relations,
            "candidates": list(dict.fromkeys(candidates)), "times": times,
            "volume": volume,
            "bag": bag_name, "capacity_reply": capacity_mentioned and not bag,
            "message": message, "carried": carried,
            "size_reply": size_reply, "bag_policy": explicit_bag_rule or bool((bag_policy or advisory_kind == "bags") and not bag
                                                    and not capacity_mentioned),
            "departure_times": departure_times, "invalid_time": invalid_time}


ADVISORY_CUES = {
    "entry": re.compile(r"\b(?:door situation|door policy|gate situation|gate policy|last chance|access window)\b"),
    "bags": re.compile(r"\b(?:carry in rules|personal effects|carry ons?|what i m carrying)\b"),
    "set": re.compile(r"\b(?:stage slot|run of show|running order|appearance time)\b"),
    "walk": re.compile(r"\b(?:on foot|foot route|footpath|hop on foot)\b"),
    "transfer": re.compile(r"\b(?:doable|feasible|can i make both|enough time|connection)\b"),
}


ADVISORY_CLAUSE_BOUNDARY = re.compile(
    r"[!?;\n]+|(?:[.,]|\b(?:but|however|instead)\b)\s*"
    r"(?=(?:what|when|where|why|how|is|are|can|could|would|will|do|does)\b)", re.I,
)


def dismissed_cue(message, start, end):
    prefix = normalize(ADVISORY_CLAUSE_BOUNDARY.split(message[:start])[-1])
    suffix = normalize(ADVISORY_CLAUSE_BOUNDARY.split(message[end:])[0])
    return bool(
        re.search(r"\b(?:ignore|forget|skip|disregard|drop|set aside|leave aside|never mind)\b"
                  r"|\b(?:not|no longer) (?:asking|interested|concerned)\b", prefix)
        or re.search(r"\bnot (?:about )?(?:the )?$", prefix + " ")
        or re.search(r"\b(?:is (?:irrelevant|beside the point|not relevant|not what i m asking about)|doesn t matter)\b", suffix)
    )


def apply_intent_proposal(proposal, message, snapshot, context, request):
    """Check the proposal before rerouting through the same deterministic resolver."""
    if proposal is None:
        return request, "missing"
    if not isinstance(proposal, dict) or set(proposal) != {"kind", "spans"}:
        return request, "invalid"
    kind, spans = proposal["kind"], proposal["spans"]
    if kind not in INTENTS or not isinstance(spans, list) or len(spans) > 7:
        return request, "invalid"
    if kind == "abstain":
        return request, "abstained" if not spans else "invalid"
    slots: dict[str, list[tuple[int, int, str]]] = {}
    positions: set[int] = set()
    for span in spans:
        if not isinstance(span, dict) or set(span) != {"slot", "start", "end", "text"}:
            return request, "invalid"
        slot, start, end, value = (span[key] for key in ("slot", "start", "end", "text"))
        if (slot not in SLOT_TYPES or type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(message) or end - start > 128
                or not isinstance(value, str) or value != message[start:end]
                or not normalize(value) or positions.intersection(range(start, end))
                or (start and message[start - 1].isalnum() and value[0].isalnum())
                or (end < len(message) and message[end].isalnum() and value[-1].isalnum())):
            return request, "invalid"
        positions.update(range(start, end))
        slots.setdefault(slot, []).append((start, end, value))
    if (len(slots.get("cue", [])) != 1
            or any(len(values) > (2 if slot in {"venue", "act"} else 1) for slot, values in slots.items())):
        return request, "invalid"
    text = normalize(message)
    compatible = {label for label, pattern in ADVISORY_CUES.items() if pattern.search(text)}
    cue = slots["cue"][0][2]
    if (compatible != {kind} or not ADVISORY_CUES[kind].fullmatch(normalize(cue))
            or any(dismissed_cue(message, start, end) for values in slots.values() for start, end, _ in values)):
        return request, "incompatible"
    proposed = resolve(message, snapshot, context, advisory_kind=kind)
    if request.get("kind") is not None or proposed.get("kind") != kind or proposed["day"] != request["day"]:
        return request, "incompatible"
    acts, venues = proposed["acts"], proposed["venues"]
    if ((kind in {"entry", "bags"} and (len(acts) + len(venues) != 1 or proposed["candidates"]))
            or (kind == "set" and len(acts) + len(proposed["candidates"]) != 1)
            or (kind in {"walk", "transfer"} and len(proposed["direction"]) != 2)
            or (kind == "walk" and (acts or len(venues) != 2))):
        return request, "incompatible"
    for slot, identities, labels in (("act", acts, snapshot["acts"]), ("venue", venues, snapshot["venues"])):
        for _, _, value in slots.get(slot, []):
            if normalize(value) not in {normalize(labels[identity]) for identity in identities if identity in labels}:
                return request, "incompatible"
    if "time" in slots:
        start, end, _ = slots["time"][0]
        mentions, invalid = clock_mentions(message)
        if invalid or not any((left, right) == (start, end) for left, right, _ in mentions):
            return request, "incompatible"
    if "day" in slots:
        day_text = slots["day"][0][2]
        if not re.fullmatch(
            r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|today|tomorrow|yesterday|(?:(?:next|last|this) )?(?:"
            + "|".join(WEEKDAYS) + r"))", day_text, re.I,
        ):
            return request, "incompatible"
        try:
            if requested_day(day_text, normalize(day_text), snapshot, {}) != request["day"]:
                return request, "incompatible"
        except (ValueError, OverflowError):
            return request, "incompatible"
    if "capacity" in slots:
        amount = VOLUME.fullmatch(slots["capacity"][0][2])
        if kind != "bags" or not amount or float(amount[1]) != proposed["volume"]:
            return request, "incompatible"
    return proposed, "accepted"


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
            if len(acts) + len(venues) != 2:
                self.stop("clarify", "Which two sets or venues are you trying to get between?")
            direction = req["direction"]
            if not direction:
                self.stop("clarify", "Where are you leaving from, and where are you going?")
            return await self.transfer(direction)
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
            if len(venues) != 2 or not req["direction"]:
                self.stop("clarify", "Which venue are you leaving, and where are you going?")
            row = await self.route(*req["direction"])
            return self.result("answer", f'The listed walk from {row["origin"]} to {row["venue"]} '
                               f'takes {row["minutes"]} minutes. Allow extra time for crowds.', [row])
        if kind not in {"entry", "bags"}:
            if len(venues) == 1:
                label = self.snapshot["venues"][venues[0]]
                self.stop("clarify", f"What would you like to check at {label}? I can help with last entry or bag rules.")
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
            if req["bag"] in BACKPACKS:
                context["bag_topic"] = "backpack"
            elif req["bag"]:
                context["bag_topic"] = req["bag"]
            rules = await self.exact("bags", venue=venue)
            if not rules:
                self.stop("unknown", f"The current records don’t establish bag rules at {label}.", provenance, context)
            rule = self.one(rules, ("backpacks", "max_backpack_litres", "hand_carried_a4"), f"bag rules at {label}")
            if req["bag_policy"]:
                if not rule["backpacks"]:
                    summary = f"Backpacks are prohibited at {label}."
                    if rule["hand_carried_a4"]:
                        summary += " Small hand-carried bags up to A4 size are permitted."
                else:
                    summary = f'{label} allows backpacks up to {rule["max_backpack_litres"]} litres.'
                return self.result("answer", summary, [*provenance, rule], context)
            return self.bags(rule, provenance, context)
        gate = await self.gate(venue, context=context, provenance=provenance)
        cutoff = gate["last_entry"]
        times = req["times"]
        ambiguous_clock = re.search(
            r"\b(?:at|by|after|before|around|past|to) (?:[0-9]{1,2}|one|two|three|four|five|six"
            r"|seven|eight|nine|ten|eleven|twelve)\b", normalize(req["message"]))
        if req["invalid_time"] or len(times) > 1 or (not times and ambiguous_clock):
            self.stop("clarify", "What time do you expect to arrive? Include AM or PM if needed.")
        if not times:
            return self.result("answer", f"Last entry at {label} is {cutoff}, inclusive.",
                               [*provenance, gate], context)
        arrival = clock(self.day, times[0], self.snapshot["timezone"])
        deadline = clock(self.day, cutoff, self.snapshot["timezone"])
        late = int((arrival.astimezone(timezone.utc) - deadline.astimezone(timezone.utc)).total_seconds() / 60)
        relation = req["time_relations"][0]
        if relation != "exact":
            sources = [*provenance, gate]
            if (relation == "after" and late >= 0) or (relation == "at_or_after" and late > 0):
                return self.result("calculate", f"No. Last entry at {label} is {cutoff}, inclusive.",
                                   sources, context)
            if relation in {"before", "by"} and late <= 0:
                return self.result("calculate", f"Yes. Last entry at {label} is {cutoff}, inclusive.",
                                   sources, context)
            self.stop("clarify", f"Last entry at {label} is {cutoff}, inclusive. What time will you arrive?",
                      sources, context)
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

    async def gate(self, venue, *, context=None, provenance=()):
        records = await self.exact("entry", venue=venue)
        label = self.snapshot["venues"][venue]
        if not records:
            self.stop("unknown", f"The current records don’t establish last entry at {label}.", provenance, context)
        return self.one(records, ("last_entry", "inclusive"), f"last entry at {label}")

    async def transfer(self, direction):
        req = self.request
        explicit = req["departure_times"]
        origin_name, destination_name = direction
        first = await self.set_for(origin_name) if origin_name in req["acts"] else None
        second = await self.set_for(destination_name) if destination_name in req["acts"] else None
        origin = first["venue_id"] if first else origin_name
        venue = second["venue_id"] if second else destination_name
        sets = (first, second)
        context = self.destination(second) if second else {"day": self.day, "venue": venue}

        routes = await self.exact("walk", venue=venue, origin=origin)
        if not routes:
            start_name, end_name = (self.snapshot["venues"][key] for key in (origin, venue))
            self.stop("unknown", f"I can’t determine whether you’ll make last entry. The current records "
                      f"don’t establish the walking time from {start_name} to {end_name}.",
                      [row for row in sets if row], context)
        route = self.one(routes, ("minutes",), "the walking time for that direction")
        gate = await self.gate(venue, context=context, provenance=[second] if second else ())
        if req["invalid_time"] or len(req["times"]) > 1 or (req["times"] and not explicit):
            self.stop("clarify", "What time would you leave? Include AM or PM if needed.")
        if not explicit and (first is None or DEPARTURE.search(req["message"].lower())):
            self.stop("clarify", "What time would you leave? Include AM or PM if needed.")
        departure = self.transfer_departure(sets)
        cutoff = clock(self.day, gate["last_entry"], self.snapshot["timezone"])
        arrival, latest, late = transfer_times(departure, cutoff, route["minutes"])
        verdict = (f"No. You’d be {late} minute{'s' if late != 1 else ''} late."
                   if late else "Yes, using the listed walk time.")
        sets_message = ""
        history = []
        if first:
            end = self.display(instant(first["end_at"]))
            sets_message += f'{first["artist"]} ends at {first["venue"]} at {end}. '
        if second:
            start = self.display(instant(second["start_at"]))
            sets_message += f'{second["artist"]} now starts at {second["venue"]} at {start}. '
            history = await self.db.history(self.snapshot, second, self.deadline)
        stated = f"If you leave at {self.display(departure)}, the" if explicit else "The"
        message = (
            f'{verdict} {sets_message}{stated} {route["minutes"]}-minute walk gets you '
            f'to {gate["venue"]} at {self.display(arrival)}. Last entry is {self.display(cutoff)}, inclusive. '
            f'Leave by {self.display(latest)} using the listed walk time and allow extra time for crowds.'
        )
        timeline = self.transfer_timeline(sets, route, gate, departure, cutoff, arrival, latest)
        return self.result("calculate", message, [*(row for row in sets if row), route, gate],
                           context, timeline, history)

    def transfer_departure(self, sets):
        explicit = self.request["departure_times"]
        if explicit:
            return clock(self.day, explicit[0], self.snapshot["timezone"])
        return instant(sets[0]["end_at"])

    def transfer_timeline(self, sets, route, gate, departure, cutoff, arrival, latest):
        explicit = bool(self.request["departure_times"])
        events = [
            (latest, "Latest departure", [route["id"], gate["id"]]),
            (cutoff, "Last entry", [gate["id"]]),
            (arrival, "Arrival after the walk", [route["id"]] if explicit else [sets[0]["id"], route["id"]]),
        ]
        if explicit:
            events.append((departure, "Your departure", []))
        first, second = sets
        if first:
            events.append((instant(first["end_at"]), "First set ends", [first["id"]]))
        if second:
            events.append((instant(second["start_at"]), "Next set starts", [second["id"]]))
        events.sort(key=lambda event: event[0].timestamp())
        return [{"time": self.display(at), "label": label, "sources": ids} for at, label, ids in events]

    def bags(self, row, provenance, context):
        label = row["venue"]
        sources = [*provenance, row]
        allowance = " Small hand-carried bags up to A4 size are permitted." if row["hand_carried_a4"] else ""
        bag = self.request["bag"]
        size_reply = self.request["size_reply"]
        if self.request["capacity_reply"] and not bag:
            self.stop("clarify", "Which bag are you asking about, and what is its capacity?", sources, context)
        if size_reply is not None or bag in {
            "bag", "bags", "handbag", "handbags", "purse", "purses", "tote", "totes", "a4", "a3",
        }:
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
        if not bag:
            self.stop("clarify", "Which type of bag do you mean?", sources, context)
        if not row["backpacks"]:
            message = f"Backpacks are prohibited at {label}." + allowance
        else:
            limit = row["max_backpack_litres"]
            volume = self.request["volume"]
            if volume is None:
                self.stop("clarify", f"{label} allows backpacks up to {limit} litres. What is your backpack’s exact capacity in litres?",
                          sources, {**context, "pending_detail": "backpack_volume"})
            verdict = "Yes" if volume <= limit else "No"
            message = f"{verdict}. {label} allows backpacks up to {limit} litres."
        return self.result("answer", message, sources, context)

    def valid_timeline(self, timeline, sources):
        if not timeline:
            return True
        if len(sources) < 2 or len(sources) > 4 or len(self.request["direction"]) != 2:
            return False
        *set_rows, walk, gate = sources
        if walk["kind"] != "walk" or gate["kind"] != "entry" or gate["venue_id"] != walk["venue_id"]:
            return False
        if any(row["kind"] != "set" for row in set_rows):
            return False
        set_by_act = {row["act_id"]: row for row in set_rows}
        origin, destination = self.request["direction"]
        expected_acts = {endpoint for endpoint in (origin, destination) if endpoint in self.request["acts"]}
        if set(set_by_act) != expected_acts or len(set_by_act) != len(set_rows):
            return False
        first, second = sets = (set_by_act.get(origin), set_by_act.get(destination))
        if (walk["origin_id"] != (first["venue_id"] if first else origin)
                or walk["venue_id"] != (second["venue_id"] if second else destination)
                or (not first and not self.request["departure_times"])):
            return False
        cutoff = clock(self.day, gate["last_entry"], self.snapshot["timezone"])
        departure = self.transfer_departure(sets)
        arrival, latest, _ = transfer_times(departure, cutoff, walk["minutes"])
        return timeline == self.transfer_timeline(sets, walk, gate, departure, cutoff, arrival, latest)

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
    carried = decision.request["carried"]
    if result["_context"] is None and (
        (carried.get("pending_detail") == "hand_carried_size" and decision.request["size_reply"] is None)
        or (carried.get("bag_topic") and decision.request["kind"] != "bags")
    ):
        result["_context"] = {"day": decision.day}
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
