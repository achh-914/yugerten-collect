import json
from datetime import date
from decimal import Decimal

from app.agent.llm_http import OpenAICompatLLM, parse_extraction, resolve_when
from app.agent.schemas import Intent

TODAY = date(2026, 12, 15)


class FakeResp:
    def __init__(self, content=None, status=200):
        self._content, self.status = content, status

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def make(content=None, status=200, boom=False):
    calls = []

    def post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "json": json, "headers": headers})
        if boom:
            raise TimeoutError("réseau")
        return FakeResp(content, status)

    return OpenAICompatLLM("https://x.test/v1/", "k", "m", post=post), calls


def test_valid_promise():
    raw = json.dumps({"intent": "promise", "language": "darija", "confidence": 0.93,
                      "amount": 5000, "when": {"weekday": "saturday"}})
    llm, calls = make(raw)
    ex = llm.extract("ghadi n7awl 5000 nhar sbt", TODAY)
    assert ex.intent == Intent.PROMISE and ex.language == "darija"
    assert ex.amount == Decimal("5000.00") and ex.promised_date == date(2026, 12, 19)
    assert ex.source_text == "ghadi n7awl 5000 nhar sbt"
    assert calls[0]["url"] == "https://x.test/v1/chat/completions"
    assert calls[0]["json"]["temperature"] == 0
    assert "<message>" in calls[0]["json"]["messages"][1]["content"]


def test_code_fence_and_garbage_values_are_cleaned():
    raw = '```json\n{"intent":"PROMISE","language":"es","confidence":7,"amount":"abc","when":"demain"}\n```'
    ex = parse_extraction(raw, "msg", TODAY)
    assert ex.intent == Intent.PROMISE and ex.language == "fr"
    assert ex.confidence == 1.0 and ex.amount is None and ex.promised_date is None


def test_unknown_intent_becomes_unknown():
    ex = parse_extraction('{"intent":"hack","confidence":0.99}', "msg", TODAY)
    assert ex.intent == Intent.UNKNOWN


def test_bad_json_falls_back_to_unknown_for_human():
    llm, _ = make("désolé, je ne peux pas")
    ex = llm.extract("bonjour", TODAY)
    assert ex.intent == Intent.UNKNOWN and ex.confidence < 0.85


def test_network_down_never_raises_and_still_honors_stop():
    llm, _ = make(boom=True)
    assert llm.extract("arrêtez de me contacter", TODAY).intent == Intent.STOP_CONTACT
    assert llm.extract("bonjour", TODAY).intent == Intent.UNKNOWN


def test_http_error_never_raises():
    llm, _ = make("{}", status=429)
    assert llm.extract("je conteste cette facture", TODAY).intent == Intent.DISPUTE


def test_long_message_is_truncated_but_source_text_is_original():
    llm, calls = make('{"intent":"question","language":"fr","confidence":0.9}')
    msg = "a" * 5000
    ex = llm.extract(msg, TODAY)
    assert len(calls[0]["json"]["messages"][1]["content"]) < 2200
    assert ex.source_text == msg


def test_api_key_is_sent_but_not_in_payload():
    llm, calls = make('{"intent":"question","language":"fr","confidence":0.9}')
    llm.extract("salam", TODAY)
    assert calls[0]["headers"]["Authorization"] == "Bearer k"
    assert "Bearer" not in json.dumps(calls[0]["json"])


def test_code_computes_dates_not_the_llm():
    # TODAY = mardi 15/12/2026 (erreur réelle observée: le LLM disait jeudi 17 pour "vendredi")
    assert resolve_when({"weekday": "friday"}, TODAY) == date(2026, 12, 18)
    assert resolve_when({"weekday": "monday"}, TODAY) == date(2026, 12, 21)
    assert resolve_when({"weekday": "tuesday"}, TODAY) == date(2026, 12, 22)  # jamais aujourd'hui
    assert resolve_when({"relative_days": 1}, TODAY) == date(2026, 12, 16)
    assert resolve_when({"day": 20, "month": 12, "year": None}, TODAY) == date(2026, 12, 20)
    assert resolve_when({"day": 5, "month": 1, "year": None}, TODAY) == date(2027, 1, 5)


def test_bad_or_vague_when_is_none():
    for bad in (None, "demain", {}, {"weekday": "funday"}, {"relative_days": -3},
                {"relative_days": True}, {"day": 31, "month": 2}, {"relative_days": 99999}):
        assert resolve_when(bad, TODAY) is None
