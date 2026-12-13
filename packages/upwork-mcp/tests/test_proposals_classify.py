"""§6.4 tests: Bonsai classification of client messages + degradation."""

from upwork_mcp.tools.proposals import (
    UNCLASSIFIED,
    _validate_classification,
    classify_client_messages,
)


class FakeClient:
    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = 0

    def chat_json(self, prompt, system=None, temperature=0.1, max_tokens=None):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.result


MSGS = ["call next week?", "we chose another freelancer", "confirm availability"]


def test_valid_classification_passthrough():
    client = FakeClient(result={"items": [
        {"category": "question", "reply_needed": True},
        {"category": "rejection", "reply_needed": False},
        {"category": "question", "reply_needed": True},
    ]})
    out = classify_client_messages(MSGS, client=client)
    assert [i["category"] for i in out] == ["question", "rejection", "question"]
    assert [i["reply_needed"] for i in out] == [True, False, True]
    assert client.calls == 1


def test_invalid_category_degrades_per_item():
    client = FakeClient(result={"items": [
        {"category": "INTERVIEW!", "reply_needed": True},  # junk category
        {"category": "rejection", "reply_needed": "yes"},  # non-bool reply
        {"category": "other", "reply_needed": False},
    ]})
    out = classify_client_messages(MSGS, client=client)
    assert out[0]["category"] == UNCLASSIFIED
    assert out[1]["reply_needed"] is True
    assert out[2] == {"category": "other", "reply_needed": False}


def test_missing_items_degrades_all():
    out = classify_client_messages(MSGS, client=FakeClient(result={"foo": 1}))
    assert all(i["category"] == UNCLASSIFIED for i in out)
    assert len(out) == 3


def test_short_model_output_padded():
    client = FakeClient(result={"items": [{"category": "question", "reply_needed": True}]})
    out = classify_client_messages(MSGS, client=client)
    assert len(out) == 3
    assert out[0]["category"] == "question"
    assert out[1]["category"] == UNCLASSIFIED
    assert out[2]["category"] == UNCLASSIFIED


def test_extra_model_items_trimmed():
    client = FakeClient(result={"items": [
        {"category": "question", "reply_needed": True},
        {"category": "other", "reply_needed": False},
        {"category": "other", "reply_needed": False},
    ]})
    out = classify_client_messages(MSGS, client=client)
    assert len(out) == 3


def test_lmstudio_unavailable_degrades():
    out = classify_client_messages(MSGS, client=FakeClient(exc=OSError("connection refused")))
    assert all(i["category"] == UNCLASSIFIED for i in out)
    assert all(i["reply_needed"] is True for i in out)


def test_empty_messages_no_call():
    client = FakeClient(result={"items": []})
    assert classify_client_messages([], client=client) == []
    assert client.calls == 0


def test_validate_non_dict_raw():
    assert all(i["category"] == UNCLASSIFIED for i in _validate_classification(None, MSGS))