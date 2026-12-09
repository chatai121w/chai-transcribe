# -*- coding: utf-8 -*-
"""בדיקות למאגר מפתחות גוגל: הוספה בלי דריסה, ומעבר אוטומטי כשהמכסה נגמרת. על קבצים זמניים, בלי פנייה לגוגל."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gemini_keys as g  # noqa: E402


def _setup(tmp_path, monkeypatch, lines):
    kf = tmp_path / "keys.local"
    kf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setattr(g, "KEY_FILE", str(kf))
    monkeypatch.setattr(g, "EXHAUSTED_FILE", str(tmp_path / "ex.json"))
    return kf


def test_old_and_new_lines_read_in_order(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["GEMINI_FREE_API_KEY=A" * 1 + "x" * 30, "GEMINI_FREE_API_KEY_2=B" + "y" * 30])
    assert [k[0] for k in g.keys()] == ["A", "B"]


def test_failover_to_next_key(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["GEMINI_FREE_API_KEY_1=K1" + "a" * 30, "GEMINI_FREE_API_KEY_2=K2" + "b" * 30])
    used, switched = [], []

    def fn(key):
        used.append(key[:2])
        if key.startswith("K1"):
            raise g.QuotaHit("נגמר")
        return "תשובה"
    assert g.call(fn, on_switch=switched.append) == "תשובה"
    assert used == ["K1", "K2"] and len(switched) == 1
    # בפעם הבאה מתחילים ישר מהמפתח השני — הראשון מסומן "נגמר"
    used.clear()
    g.call(fn)
    assert used == ["K2"]


def test_all_exhausted_raises(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, ["GEMINI_FREE_API_KEY_1=K1" + "a" * 30])

    def fn(key):
        raise g.QuotaHit("נגמר")
    try:
        g.call(fn)
        assert False, "היה צריך להיעצר"
    except g.AllKeysExhausted:
        pass


def test_add_key_appends_without_overwrite(tmp_path, monkeypatch):
    kf = _setup(tmp_path, monkeypatch, ["GEMINI_FREE_API_KEY=OLD" + "o" * 30])

    class R:
        status_code = 200

        def json(self):
            return {"models": []}
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: R())
    r = g.add_key({"key": "NEW" + "n" * 30})
    assert r["added"] and [k[:3] for k in g.keys()] == ["OLD", "NEW"]
    r2 = g.add_key({"key": "NEW" + "n" * 30})
    assert not r2["added"] and len(g.keys()) == 2
    assert "OLD" in kf.read_text(encoding="utf-8")


def test_a_per_minute_limit_is_not_the_end_of_the_day():
    # 09.12.2026: שני המפתחות סומנו "נגמר להיום" אחרי 7 ו-5 בקשות, כשגוגל רק ביקשה להאט
    minute = '{"error":{"code":429,"status":"RESOURCE_EXHAUSTED","details":[{"violations":[{"quotaId":"GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},{"retryDelay": "17s"}]}}'
    day = '{"error":{"code":429,"status":"RESOURCE_EXHAUSTED","details":[{"violations":[{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},{"retryDelay": "17s"}]}}'
    assert g.rate_limit_wait(429, minute) == 19.0 and not g.is_quota_error(429, minute)
    assert g.rate_limit_wait(429, day) is None and g.is_quota_error(429, day)
    assert g.is_quota_error(429, "") and g.rate_limit_wait(429, "") is None     # לא ברור — כמו קודם
    assert not g.is_quota_error(200, "ok") and g.rate_limit_wait(200, "ok") is None
