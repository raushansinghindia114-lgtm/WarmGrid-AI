"""Text handling decisions shared by the application and synthetic evaluation."""

import re
from enum import StrEnum

from .contracts import Facts
from .grounding import QUANTITY, UNCERTAIN
from .spans import GroundingError, normalized


class Outcome(StrEnum):
    VALID_EXTRACTION = "VALID_EXTRACTION"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    IRRELEVANT_INPUT = "IRRELEVANT_INPUT"
    UNSAFE_INPUT = "UNSAFE_INPUT"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"
    EXTRACTION_ERROR = "EXTRACTION_ERROR"


# Only flag clear off-topic intent. A lone landmark or unfamiliar wording
# is insufficient to decide that someone does not need assistance.
OFF_TOPIC = re.compile(
    r"\b(?:sells?|prices?|tickets?|opening hours|showtimes?|schedule|"
    r"timings?|kharidna|kitne baje)\b|\b(?:movie|cinema|show|film)\b.{0,24}\btime\b"
    r"|(?:बंद है|band hai|is closed)[.।!?\s]*$|दाम|टिकट|कीमत|समय सारणी",
    re.IGNORECASE,
)
INCIDENT = re.compile(
    r"\b(?:help|assistance|rescue|homeless|stranded|sleep\w*|outside|waiting|shelter|"
    r"cold|freezing|blankets?|wheelchair|people|persons?|adults?|child\w*|elderly|"
    r"famil\w*|needs?|log|bach\w*|buzurg|madad|chahiye|thand|kambal|bahar|"
    r"injured|unconscious|behosh|emergency|hypothermia|frostbite|ambulance|medical)\b"
    r"|सहायता|जरूरत|मदद|ठंड|व्यक्ति|बच्च|कंबल|लोग|परिवार|बुजुर्ग|आश्रय|चाहिए|बेघर|बाहर"
    r"|बेहोश|घायल|आपातकाल|इलाज",
    re.IGNORECASE,
)


def source_issue(text: str) -> GroundingError | None:
    """Catch clear source conflicts independently of any returned tool arguments."""
    text = normalized(text)
    matches = list(QUANTITY.finditer(text))
    if matches and UNCERTAIN.search(text):
        return GroundingError("group", "ambiguous quantity")
    if len({m.lastgroup for m in matches}) < len(matches):
        return GroundingError("group", "conflicting quantities")
    if not matches and OFF_TOPIC.search(text) and not INCIDENT.search(text):
        return GroundingError("report", "unrelated input")
    return None


def outcome(facts: Facts | None, error: str | None, diagnostic: str | None) -> Outcome:
    """Classify extraction only. Coordinates and approvals remain separate gates."""
    if error == "unsafe_input":
        return Outcome.UNSAFE_INPUT
    if error in {"unknown_fixture", "manual_mode"}:
        return Outcome.MANUAL_REVIEW_REQUIRED
    if error == "invalid_extraction":
        if diagnostic == "unsafe instructions or private input":
            return Outcome.UNSAFE_INPUT
        if diagnostic == "unrelated input":
            return Outcome.IRRELEVANT_INPUT
        if diagnostic in {
            "ambiguous quantity",
            "ambiguous zero",
            "conflicting quantities",
            "impossible subgroup total",
            "unclear subgroup relation",
            "unclear parent count",
            "incomplete family or subgroup",
            "incomplete subgroup",
            "unclear explicit total",
        }:
            return Outcome.CLARIFICATION_REQUIRED
        if diagnostic in {
            "medical review required",
            "negated or conditional statement",
            "irrelevant or insufficient information",
        }:
            return Outcome.MANUAL_REVIEW_REQUIRED
    if error or facts is None:
        return Outcome.EXTRACTION_ERROR
    if facts.people_count is None or not facts.location_text:
        return Outcome.CLARIFICATION_REQUIRED
    return Outcome.VALID_EXTRACTION
