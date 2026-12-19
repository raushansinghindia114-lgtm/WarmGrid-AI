"""Map verified Nova source spans to conservative, reviewable facts."""

import re

from ..models import Model
from .contracts import Extraction, Language, Text


class Spans(Model):
    language: Language
    landmark: Text | None = None
    group: Text | None = None
    needs: Text | None = None


NUMBERS = {
    word: n
    for n, words in enumerate(
        ("one ek एक", "two do दो", "three teen तीन", "four char चार", "five paanch पांच"), 1
    )
    for word in words.split()
}
GROUPS = {
    "children_count": r"children|child|bachche|बच्चे|बच्चों|बच्चा",
    "adults_count": r"adults?|वयस्क",
    "elderly_count": r"elderly|buzurg|बुजुर्ग",
    "people_count": r"people|persons?|log|लोगों|लोग|व्यक्ति",
}
QUANTITY = re.compile(
    r"(?<!\w)(\d+|"
    + "|".join(NUMBERS)
    + r")\s+(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in GROUPS.items())
    + r")(?!\w)",
    re.IGNORECASE,
)


def extract(payload: dict, text: str) -> Extraction:
    spans = Spans.model_validate(payload)
    if any(q and q not in text for q in (spans.landmark, spans.group, spans.needs)):
        raise ValueError("unsupported evidence")
    language = spans.language
    if re.search("[ऀ-ॿ]", text):
        language = "Hindi"
    elif re.search(
        r"\b(hain|bachche|nahi|chahiye|ke paas|buzurg|mein|aur|rehne)\b", text, re.IGNORECASE
    ):
        language = "Hinglish"
    facts = {"original_language": language}
    evidence = {}
    inferred = []

    def put(key, value, quote, derived=False):
        facts[key] = value
        evidence[key] = quote
        if derived:
            inferred.append(key)

    if spans.landmark:
        put("location_text", spans.landmark, spans.landmark)
    elif (
        (m := re.match(r"([^,.!?।]{1,80}?)\s+(?:ke paas|के पास)\s", text, re.IGNORECASE))
        or (
            m := re.search(
                r"\bnear\s+(?:the\s+)?([^,.!?]{1,80}?)\s+(?=(?:needs?|requires?|asks? for)\s+)",
                text,
                re.IGNORECASE,
            )
        )
        and not re.search(r"\b(?:or|near|and|not|who|is|are)\b", m[1], re.IGNORECASE)
    ):
        put("location_text", m[1], m[1])

    group = spans.group or ""
    if re.search(
        r"\b(?:not|without|no)\s+(?:\w+\s+)?(?:children|parents|adults|people|elderly|outdoors|cold|step-free)\b|\b(?:does not|do not|don’t|don\x27t) need",
        text,
        re.IGNORECASE,
    ):
        raise ValueError("ambiguous group")
    counts = list(QUANTITY.finditer(group))
    if len(counts) != len(list(QUANTITY.finditer(text))) or len(
        {m.lastgroup for m in counts}
    ) != len(counts):
        raise ValueError("ambiguous group")
    for m in counts:
        word = m[1].lower()
        put(m.lastgroup, int(word) if word.isdecimal() else NUMBERS[word], m[0])
    if (
        "children_count" in facts
        and "adults_count" not in facts
        and (m := re.search(r"\b(?:aur unke|and their)\s+parents\b", group, re.IGNORECASE))
    ):
        put("adults_count", 2, m[0], True)
    if counts and "people_count" not in facts:
        if re.search(r"\b(?:more|others|total|or|या)\b", text, re.IGNORECASE) or (
            not inferred and re.search(r"family|परिवार|parents", text, re.IGNORECASE)
        ):
            raise ValueError("ambiguous group")
        put(
            "people_count",
            sum(facts.get(k, 0) for k in GROUPS),
            group,
            len(counts) > 1 or bool(inferred),
        )

    factors = []
    quotes = []

    def factor(key, quote):
        factors.append(key)
        quotes.append(quote)

    for key in ("children", "elderly"):
        if facts.get(key + "_count"):
            factor(key, evidence[key + "_count"])
    needs = spans.needs or ""
    if m := re.search(r"no blankets|blankets nahi|कंबल नहीं|without blankets", needs, re.IGNORECASE):
        factor("no_blankets", m[0])
        put("required_facilities", ["blankets"], m[0])
    if re.search(
        r"\b(?:neither|never|no longer|if|whether|might|may|not)\b.{0,60}\bshelter\b",
        text,
        re.IGNORECASE,
    ):
        raise ValueError("ambiguous shelter request")
    if m := re.search(
        r"no shelter|rehne ki jagah bhi nahi|rehne ki jagah nahi|रहने की जगह नहीं",
        needs,
        re.IGNORECASE,
    ):
        factor("no_shelter", m[0])
        put("shelter_required", True, m[0])
    elif m := re.search(
        r"\b(?:needs?|requires?|asks? for) (?:temporary )?shelter\b|\bshelter chahiye\b|(?:रहने की जगह|आश्रय) चाहिए",
        text,
        re.IGNORECASE,
    ):
        put("shelter_required", True, m[0])
    if m := re.search(
        r"lacks warm clothing|without warm clothing|no warm clothing", needs, re.IGNORECASE
    ):
        factor("no_warm_clothing", m[0])
        facilities = facts.get("required_facilities", [])
        put("required_facilities", [*facilities, "warm clothing"], needs)
    if m := re.search(r"step-free|wheelchair|व्हीलचेयर", needs, re.IGNORECASE):
        factor("accessibility", m[0])
        put(
            "accessibility_requirements",
            ["step-free" if m[0].lower() == "step-free" else "wheelchair access"],
            m[0],
        )
    if m := re.search(r"in the cold|thand mein|ठंड में", text, re.IGNORECASE):
        put("reported_exposure", "cold", m[0])
        factor("cold", m[0])
    elif m := re.search(r"खुले में|ke bahar|outdoors", text, re.IGNORECASE):
        put("reported_exposure", "outdoors", m[0])
    if m := re.search(r"(\d+) minutes", needs, re.IGNORECASE):
        put("waiting_minutes", int(m[1]), m[0])
    if factors:
        put(
            "vulnerability_factors",
            factors,
            text[min(text.index(q) for q in quotes) : max(text.index(q) + len(q) for q in quotes)],
        )
    if len(facts) == 1:
        raise ValueError("unrecognized facts")
    return Extraction(**facts, evidence=evidence, inferred_fields=inferred)
