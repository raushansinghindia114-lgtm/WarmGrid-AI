"""Sanitized record_facts responses from the synthetic Nova validation session."""

from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from backend.app.config import Settings
from backend.app.reporting import bedrock
from scripts.evaluate_ai import dataset, evaluate

CASES = [
    (
        1,
        {
            "language": "English",
            "group": "family",
            "landmark": "bus station",
            "needs": "A family near the bus station needs shelter.",
        },
    ),
    (
        11,
        {
            "language": "Hindi",
            "group": "दो बुजुर्ग व्यक्ति",
            "landmark": "कश्मीरी गेट",
            "needs": "उन्हें रहने की जगह चाहिए।",
        },
    ),
    (
        21,
        {
            "language": "Hindi",
            "group": "2 bachche aur unke parents",
            "needs": "Unke paas blankets nahi hain aur rehne ki jagah bhi nahi hai.",
        },
    ),
    (
        21,
        {
            "language": "Hindi",
            "group": "Delhi railway station ke paas 2 bachche aur unke parents hain",
            "needs": "Unke paas blankets nahi hain aur rehne ki jagah bhi nahi hai.",
        },
    ),
]


def response(block, stop="tool_use"):
    return {
        "output": {"message": {"content": [block]}},
        "stopReason": stop,
        "usage": {"inputTokens": 8, "outputTokens": 3},
    }


@pytest.mark.parametrize("index,payload", CASES)
def test_captured_spans(monkeypatch, index, payload):
    client = Mock()
    monkeypatch.setattr(bedrock, "runtime", lambda _: client)
    client.converse.return_value = response({"toolUse": {"name": "record_facts", "input": payload}})
    row = next(r for r in dataset() if r["id"] == index)
    call = bedrock.invoke(row["text"], Settings(_env_file=None))
    assert call.error is None
    report = evaluate([row], [call])["reports"][0]
    assert report["valid"] and report["fields_correct"] == 12 and report["missing_correct"]
    result = bedrock.validate_output(call.content, row["text"])
    if index == 21:
        assert set(result.inferred_fields) == {"adults_count", "people_count"}
        assert result.reported_exposure is None


def test_fences_and_strict_validation():
    valid = '{"people_count":2,"evidence":{"people_count":"2 people"}}'
    assert bedrock.validate_output("```json\n" + valid + "\n```", "2 people").people_count == 2
    for bad in [
        '{"people_count":2,"inferred_fields":["2 adults and 4 people"]}',
        '{"children_count":2,"evidence":{}}',
        '{"original_language":"Roman Hindi"}',
        '{"people_count":1,"people_count":2,"evidence":{"people_count":"2 people"}}',
        '{"people_count":4,"evidence":{"people_count":"4"}}',
        valid + " trailing",
    ]:
        with pytest.raises(ValueError):
            bedrock.validate_output(bad, "2 people")


def test_retry_bound_and_redaction(monkeypatch):
    client = Mock()
    monkeypatch.setattr(bedrock, "runtime", lambda _: client)
    client.converse.return_value = response({"text": '{"private":"private"}'}, "end_turn")
    call = bedrock.invoke("private", Settings(_env_file=None), retry=True)
    assert call.attempts == client.converse.call_count == 2
    assert call.error == "invalid_extraction" and call.diagnostic == "extra_forbidden"
    assert call.input_tokens == 16 and call.output_tokens == 6
    assert "private" not in str(call)
    client.converse.return_value = response({"text": "{"}, "max_tokens")
    assert bedrock.invoke("test", Settings(_env_file=None)).error == "truncated_output"


def test_throttle_backoff(monkeypatch):
    client = Mock()
    delay = Mock()
    monkeypatch.setattr(bedrock, "runtime", lambda _: client)
    monkeypatch.setattr(bedrock, "sleep", delay)
    client.converse.side_effect = ClientError(
        {"Error": {"Code": "ThrottlingException"}}, "Converse"
    )
    call = bedrock.invoke("test", Settings(_env_file=None), retry=True)
    delay.assert_called_once_with(2)
    assert call.error == "throttled" and client.converse.call_count == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"language": "English", "group": "five children"},
        {"language": "English", "group": "2 children", "dispatch": True},
        {"language": "English"},
    ],
)
def test_untrusted_tool_output(monkeypatch, payload):
    client = Mock()
    monkeypatch.setattr(bedrock, "runtime", lambda _: client)
    client.converse.return_value = response({"toolUse": {"name": "record_facts", "input": payload}})
    call = bedrock.invoke("2 children", Settings(_env_file=None))
    assert call.content is None and call.error == "invalid_extraction"


@pytest.mark.parametrize("place", ["bus station", "Central Library"])
def test_sparse_needs_recover_only_source_evidence(place):
    text = f"A family near the {place} needs shelter."
    result = bedrock.extract({"language": "English", "group": "family", "needs": "shelter"}, text)
    assert result.people_count is None and result.shelter_required is True
    assert result.location_text == place and result.evidence["shelter_required"] == "needs shelter"
    assert bedrock.validate_output(result.model_dump_json(), text) == result
    with pytest.raises(ValueError):
        bedrock.extract({"language": "English", "landmark": "invented"}, text)
    with pytest.raises(ValueError):
        bedrock.extract({"language": "English"}, "A family does not need shelter.")


def test_unseen_landmark_and_request():
    text = "A group near the Clock Tower asks for temporary shelter."
    result = bedrock.extract({"language": "English", "group": "group"}, text)
    assert result.people_count is None
    assert result.evidence == {
        "location_text": "Clock Tower",
        "shelter_required": "asks for temporary shelter",
    }
