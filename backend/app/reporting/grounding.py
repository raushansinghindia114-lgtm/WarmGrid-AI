"""Derive reviewable facts from exact source spans, never from generated labels."""

import re
from itertools import pairwise

from .contracts import Extraction, Facts
from .spans import GroundingError, Spans, normalized, quote

NUMBERS = {
    word: n
    for n, words in enumerate(
        (
            "one ek एक",
            "two do दो",
            "three teen तीन",
            "four char chaar चार",
            "five paanch panch पांच पाँच",
            "six chhe छह छः",
            "seven saat सात",
            "eight aath आठ",
            "nine nau नौ",
            "ten das दस",
            "eleven gyarah ग्यारह",
            "twelve barah बारह",
            "thirteen तेरह",
            "fourteen चौदह",
            "fifteen पंद्रह",
            "sixteen सोलह",
            "seventeen सत्रह",
            "eighteen अठारह",
            "nineteen उन्नीस",
            "twenty bees बीस",
        ),
        1,
    )
    for word in words.split()
}
GROUPS = {
    "children_count": r"children|child|kids?|bach(?:ch)?[ae]|bachchon|बच्चे|बच्चों|बच्चा|बच्चियां|बच्ची",
    "adults_count": r"adults?|वयस्क",
    "elderly_count": r"elderly|seniors?|buzurg|bujurg|बुजुर्ग|बुज़ुर्ग",
    "people_count": r"people|persons?|individuals?|log|logon|लोगों|लोग|व्यक्ति",
}
NUMBER = r"(?:\d+|" + "|".join(NUMBERS) + ")"
QUANTITY = re.compile(
    rf"(?<!\w)({NUMBER}|an?)\s+(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in GROUPS.items())
    + r")(?!\w)",
    re.IGNORECASE,
)
UNCERTAIN = re.compile(
    rf"\b(?:about|approximately|around|at least|at most|roughly|maybe|more than|nearly|over|under)\s+{NUMBER}"
    rf"|(?:लगभग|करीब|lagbhag)\s+{NUMBER}"
    rf"|(?<!\w){NUMBER}\s*(?:[-–/+.,]|\bor\b|\bto\b|या|से|ya)\s*{NUMBER}\s"
    rf"|(?<!\w){NUMBER}[- ]{NUMBER}\s|(?<!\w)[-+]\d+"
    rf"|(?<!\w){NUMBER} (?:plus|and|aur|और) {NUMBER} "
    rf"|\b(?:actually|instead|correction|rather)\b|(?:\bor\b|या|\bya\b)\s+{NUMBER}\s"
    rf"|\b(?:more|others)\b|(?:\d+\s*(?:से अधिक|से कम))",
    re.IGNORECASE,
)
NEGATED = re.compile(
    r"\b(?:not|never|neither|no longer|don't|doesn't|don’t|doesn’t|isn't|aren't|if|whether|might|may)\b"
    r"|\b(?:no|without)\s+(?!blankets?\b|warm clothing\b|shelter\b)"
    r"|\bno (?:blankets?|warm clothing|shelter) (?:are |is )?(?:required|needed|requested)"
    r"|\b(?:needs?|requires?|requests?) no\b"
    r"|(?:nahi|nahin|नहीं)\s*(?:chahiye|hai kya|चाहिए|आवश्यक)"
    r"|(?:zaroorat|zarurat|जरूरत|ज़रूरत|चाहिए|chahiye)\s+(?:nahi|nahin|नहीं)"
    r"|(?:bachche|log|people|adults?|children|buzurg|बच्चे|वयस्क|लोग|बुजुर्ग)\s+(?:nahi|nahin|नहीं)"
    r"|(?:shelter|access|blankets?|wheelchair)\s+(?:is |are )?(?:unnecessary|unwanted|not needed)"
    r"|(?:ठंड में|खुले में|thand mein)\s+(?:नहीं|nahi)",
    re.IGNORECASE,
)


def group_counts(text: str, group: str, put) -> dict:
    matches = list(QUANTITY.finditer(text))
    counts = {}
    if UNCERTAIN.search(text):
        raise GroundingError("group", "ambiguous quantity")
    if matches and not group:
        raise GroundingError("group", "missing evidence")
    if matches and not QUANTITY.search(group):
        raise GroundingError("group", "missing quantity")
    if re.search(
        r"\b(?:and|with|plus|aur) (?:some )?(?:children|adults?|elderly|kids|bachche)\b"
        r"|और (?:कुछ )?(?:बच्चे|वयस्क|बुजुर्ग)",
        text,
        re.IGNORECASE,
    ):
        raise GroundingError("group", "incomplete subgroup")
    for m in matches:
        key = m.lastgroup
        if key in counts:
            raise GroundingError("group", "conflicting quantities")
        word = m[1].lower()
        count = int(word) if word.isdecimal() else (1 if word in {"a", "an"} else NUMBERS[word])
        if count == 0:
            raise GroundingError("group", "ambiguous zero")
        counts[key] = count
        put(key, count, m[0])

    sizes = list(re.finditer(rf"\b(?:family|group) of ({NUMBER})(?!\w)", text, re.IGNORECASE))
    if sizes:
        size = sizes[0]
        if len(sizes) != 1 or not group or size[0] not in group or counts:
            raise GroundingError("group", "unclear explicit total")
        word = size[1].lower()
        counts["people_count"] = int(word) if word.isdecimal() else NUMBERS[word]
        put("people_count", counts["people_count"], size[0])
    parents = re.search(r"\b(?:aur unke|and their) parents\b", text, re.IGNORECASE)
    if parents:
        if "children_count" not in counts or "adults_count" in counts:
            raise GroundingError("group", "unclear parent count")
        counts["adults_count"] = 2
        put("adults_count", 2, parents[0], True)
    if "people_count" in counts:
        total = counts["people_count"]
        if sum(n for k, n in counts.items() if k != "people_count") > total:
            raise GroundingError("group", "impossible subgroup total")
        if len(counts) > 1 and not re.search(
            r"\b(?:including|includes?|of whom|among them|total|jisme|jinme|jinmein|mein se)\b"
            r"|जिनमें|जिनमे|जिसमें|कुल|में से",
            text,
            re.IGNORECASE,
        ):
            raise GroundingError("group", "unclear subgroup relation")
    elif matches:
        if not parents and re.search(
            r"\b(?:family|parents?|including|among|jisme|jinme|of whom)\b|परिवार|जिनमें|जिसमें",
            text,
            re.IGNORECASE,
        ):
            raise GroundingError("group", "incomplete family or subgroup")
        for first, second in pairwise(matches):
            if not re.fullmatch(
                r"[\s,]*(?:and|aur|और|&)?[\s,]*", text[first.end() : second.start()], re.IGNORECASE
            ):
                raise GroundingError("group", "unclear subgroup relation")
        end = max(matches[-1].end(), parents.end() if parents else 0)
        put("people_count", sum(counts.values()), text[matches[0].start() : end], len(counts) > 1)
    return counts


def extract(payload: dict, text: str, *, warnings: list[str] | None = None) -> Extraction:
    spans = Spans.model_validate(payload)
    source = text
    text = normalized(source)
    if NEGATED.search(text):
        raise GroundingError("report", "negated or conditional statement")
    if re.search(r"\b(?:diagnos\w*|hypothermia|unconscious|frostbite)\b|बेहोश", text, re.IGNORECASE):
        raise GroundingError("report", "medical review required")

    def verified(key):
        candidate = getattr(spans, key)
        if not candidate:
            return ""
        raw = quote(source, candidate, ignore_case=key != "landmark")
        if raw is None:
            if candidate.lower() in {"none", "unknown", "null", "n/a"}:
                return ""
            if key == "needs":
                if warnings is not None:
                    warnings.append("unsupported evidence discarded")
                return ""
            raise GroundingError(key, "unsupported evidence")
        return normalized(raw)

    landmark = verified("landmark")
    group = verified("group")
    needs = verified("needs")
    if not (group or needs or landmark):
        raise GroundingError("report", "missing evidence")
    language = spans.language
    if re.search("[ऀ-ॿ]", text):
        language = "Hindi"
    elif re.search(
        r"\b(hain|bach(?:ch)?[ae]|nahi|chahiye|ke paas|buzurg|mein|aur|rehne|jisme)\b",
        text,
        re.IGNORECASE,
    ):
        language = "Hinglish"
    facts = {"original_language": language}
    evidence = {}
    inferred = []

    def put(key, value, passage, derived=False):
        raw = quote(source, passage)
        if raw is None:
            raise GroundingError(key, "unsupported evidence")
        facts[key] = value
        evidence[key] = raw
        if derived:
            inferred.append(key)

    if landmark:
        if re.fullmatch(r"(?:the )?(?:cold|open|outdoors|thand|ठंड|खुले)", landmark, re.IGNORECASE):
            raise GroundingError("landmark", "exposure is not a location")
        if not (
            re.search(
                r"\b(?:near|at|outside|by|beside|in) (?:the )?" + re.escape(landmark),
                text,
                re.IGNORECASE,
            )
            or re.search(
                re.escape(landmark) + r" (?:ke paas|ke bahar|par|mein|के पास|के बाहर|पर|में)",
                text,
                re.IGNORECASE,
            )
            or text.startswith(landmark + ",")
        ):
            raise GroundingError("landmark", "unclear location context")
        if QUANTITY.search(landmark):
            raise GroundingError("landmark", "contains group data")
        put("location_text", quote(source, landmark), landmark)
    elif (
        (
            (
                m := re.match(
                    r"([^,.!?।]{1,80}?) (?:par|पर|ke bahar|के बाहर) "
                    r"(?=(?:log|लोग|people|adults?|children|bachche|बच्चे)(?!\w)|"
                    + QUANTITY.pattern
                    + r")",
                    text,
                    re.IGNORECASE,
                )
            )
            or (m := re.match(r"([^,.!?।]{1,80}?) (?:ke paas|के पास) ", text, re.IGNORECASE))
            or (
                m := re.search(
                    r"\bnear (?:the )?([^,.!?]{1,80}?) (?=(?:needs?|requires?|asks? for) )",
                    text,
                    re.IGNORECASE,
                )
            )
        )
        and not QUANTITY.search(m[1])
        and not re.search(
            r"\b(?:family|group|we|they|are|hain|hai|par|at|in)\b|परिवार| हैं", m[1], re.IGNORECASE
        )
        and not re.search(r"\b(?:or|near|and|not|who|is|are)\b| पर ", m[1], re.IGNORECASE)
    ):
        put("location_text", quote(source, m[1]), m[1])

    counts = group_counts(text, group, put)

    factors = []
    quotes = []
    facilities = []

    def factor(key, passage):
        factors.append(key)
        quotes.append(passage)

    for key in ("children", "elderly"):
        if counts.get(key + "_count"):
            factor(key, normalized(evidence[key + "_count"]))

    # Match explicit statements in the source, not isolated or reworded model fragments.
    if m := re.search(
        r"\b(?:no|without|lack|lacks) blankets?\b|blankets? (?:nahi|nahin)|कंबल नहीं",
        text,
        re.IGNORECASE,
    ):
        factor("no_blankets", m[0])
        facilities.append(m[0])
    elif m := re.search(
        r"\b(?:needs?|requests?|requires?) (?:a )?blankets?\b|blankets? chahiye|कंबल चाहिए",
        text,
        re.IGNORECASE,
    ):
        facilities.append(m[0])
    if facilities:
        put("required_facilities", ["blankets"], facilities[0])
    if m := re.search(r"\b(?:lacks?|without|no) warm clothing\b", text, re.IGNORECASE):
        factor("no_warm_clothing", m[0])
        facilities.append(m[0])
        put(
            "required_facilities",
            [*facts.get("required_facilities", []), "warm clothing"],
            covering(text, facilities),
        )
    if m := re.search(
        r"\bno shelter\b|rehne ki jagah (?:bhi )?nahi|रहने की जगह नहीं", text, re.IGNORECASE
    ):
        factor("no_shelter", m[0])
        put("shelter_required", True, m[0])
    elif m := re.search(
        r"\b(?:needs?|requires?|asks? for|seeks?) (?:temporary )?shelter\b"
        r"|\bshelter chahiye\b|(?:रहने की जगह|आश्रय) चाहिए",
        text,
        re.IGNORECASE,
    ):
        put("shelter_required", True, m[0])
    if m := re.search(
        r"\b(?:needs?|requires?|requests?) (?:a )?(?:step-free|wheelchair) access\b"
        r"|\b(?:step-free|wheelchair) access chahiye\b|व्हीलचेयर (?:की सुविधा )?चाहिए",
        text,
        re.IGNORECASE,
    ):
        factor("accessibility", m[0])
        put(
            "accessibility_requirements",
            ["step-free" if "step-free" in m[0].lower() else "wheelchair access"],
            m[0],
        )
    if m := re.search(r"\bin the cold\b|\bthand mein\b|ठंड में", text, re.IGNORECASE):
        put("reported_exposure", "cold", m[0])
        factor("cold", m[0])
    elif m := re.search(r"खुले में|के बाहर|\bke bahar\b|\boutdoors\b", text, re.IGNORECASE):
        put("reported_exposure", "outdoors", m[0])
    if (m := re.search(r"(?<!\w)(\d+) (?:minutes?|मिनट)", text, re.IGNORECASE)) and re.search(
        r"\b(?:wait|waiting|waited|intezar|intazaar)\b|इंतज़ार|इंतजार", text, re.IGNORECASE
    ):
        put("waiting_minutes", int(m[1]), m[0])
    if factors:
        put("vulnerability_factors", factors, covering(text, quotes))
    if not counts and not (
        facts.keys()
        & {
            "shelter_required",
            "required_facilities",
            "accessibility_requirements",
            "reported_exposure",
        }
    ):
        raise GroundingError("report", "irrelevant or insufficient information")
    return Extraction(**facts, evidence=evidence, inferred_fields=inferred)


def covering(text, passages):
    return text[
        min(text.index(q) for q in passages) : max(text.index(q) + len(q) for q in passages)
    ]


def verify_legacy(result: Extraction, text: str) -> None:
    """A text-mode JSON claim must also be independently supported by the report."""
    payload = {
        "language": result.original_language or "English",
        "landmark": result.location_text,
        "group": result.evidence.get("people_count")
        or next((result.evidence[k] for k in GROUPS if k in result.evidence), None),
        "needs": next(iter(result.evidence.values()), None),
    }
    grounded = extract(payload, text)
    for key in Facts.model_fields:
        value = getattr(result, key)
        target = getattr(grounded, key)
        if isinstance(value, list):
            supported = set(value) <= set(target or [])
        else:
            supported = value == target
        if value is not None and not supported:
            raise GroundingError(key, "unsupported claim")
        if (
            value is not None
            and key in grounded.inferred_fields
            and key not in result.inferred_fields
        ):
            raise GroundingError(key, "missing inference marker")
