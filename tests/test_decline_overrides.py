"""tests/test_decline_overrides.py — hand-adjudicated decline labels (DR #2): every entry has a reason, and they load."""
import json

from scripts import run_ragas_eval as rre


def test_every_override_is_a_bool_with_a_reason():
    doc = json.loads(rre.DECLINE_OVERRIDES.read_text())
    assert "--redo cannot undo" in doc["_rule"]
    for label, entries in doc["overrides"].items():
        for gid, v in entries.items():
            assert isinstance(v["declined"], bool) and len(v["reason"]) > 20, (label, gid)


def test_overrides_load_per_run(tmp_path, monkeypatch):
    f = tmp_path / "o.json"
    f.write_text(json.dumps({"overrides": {"r1": {"g006": {"declined": False, "reason": "partial answer, not a decline"}}}}))
    monkeypatch.setattr(rre, "DECLINE_OVERRIDES", f)
    assert rre._overrides_for("r1") == {"g006": False} and rre._overrides_for("other") == {}
    monkeypatch.setattr(rre, "DECLINE_OVERRIDES", tmp_path / "missing.json")
    assert rre._overrides_for("r1") == {}
