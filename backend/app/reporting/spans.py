"""Exact multilingual quotation matching with reversible source offsets."""

import re
import unicodedata as ud

from pydantic import field_validator

from ..models import Model
from .contracts import Language, Text


class Spans(Model):
    language: Language
    landmark: Text | None = None
    group: Text | None = None
    needs: Text | None = None

    @field_validator("landmark", "group", "needs", mode="before")
    @classmethod
    def empty_is_unknown(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class GroundingError(ValueError):
    """Only static field names and reason codes may cross the logging boundary."""

    def __init__(self, field: str, reason: str):
        self.field = field
        self.reason = reason
        super().__init__(reason)


def normalized(text: str) -> str:
    return " ".join(ud.normalize("NFC", text).split())


def word_char(char: str) -> bool:
    return char.isalnum() or char == "_" or ud.category(char).startswith("M")


def quote(text: str, candidate: str, *, ignore_case: bool = False) -> str | None:
    """Return the original substring. Never match part of a token or drop punctuation."""
    target = normalized(candidate)
    if not target:
        return None
    chars = []
    offsets = {}
    # Keep each base and its marks together, including Devanagari vowel signs.
    i = 0
    while i < len(text):
        offsets[len(chars)] = i
        start = i
        i += 1
        if text[start].isspace():
            while i < len(text) and text[i].isspace():
                i += 1
            chars.append(" ")
        else:
            while i < len(text) and ud.category(text[i]).startswith("M"):
                i += 1
            chars.extend(ud.normalize("NFC", text[start:i]))
    offsets[len(chars)] = len(text)
    source = "".join(chars)
    flags = re.ASCII | re.IGNORECASE if ignore_case else 0
    for match in re.finditer(re.escape(target), source, flags):
        a, b = match.span()
        if a not in offsets or b not in offsets:
            continue
        if a and word_char(target[0]) and word_char(source[a - 1]):
            continue
        if b < len(source) and word_char(target[-1]) and word_char(source[b]):
            continue
        return text[offsets[a] : offsets[b]]
    return None
