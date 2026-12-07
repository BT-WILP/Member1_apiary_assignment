from __future__ import annotations

import json

import pytest

from src.dialogue.session_manager import DialogueSessionManager
from src.dialogue.state_schema import DialogueState


def test_create_reload_and_preserve_sibling_state(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(
        json.dumps({"hives": {"H1": {}}, "apiaries": {"A1": {}}, "sessions": {}}),
        encoding="utf-8",
    )

    manager = DialogueSessionManager(state_path=path)
    created = manager.update_slots("s1", {"hive_id": "H1", "apiary_id": "A1"})
    reloaded = DialogueSessionManager(state_path=path).get_or_create_session("s1")

    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert reloaded.filled_slots["hive_id"] == "H1"
    assert created.active_apiary_id == "A1"
    assert "hives" in persisted and "apiaries" in persisted


def test_multi_turn_retention_preserves_false_and_zero(tmp_path):
    manager = DialogueSessionManager(state_path=tmp_path / "state.json")
    manager.update_slots("s1", {"hive_id": "H1", "varroa_mite_count": 0})
    session = manager.update_slots("s1", {"honey_supers_on": False, "queen_status": "SIGHTED"})

    assert session.filled_slots["varroa_mite_count"] == 0
    assert session.filled_slots["honey_supers_on"] is False
    assert session.filled_slots["queen_status"] == "SIGHTED"


def test_yard_alias_maps_to_apiary_and_is_exposed_to_m2(tmp_path):
    manager = DialogueSessionManager(state_path=tmp_path / "state.json")
    session = manager.update_slots("s1", {"hive_id": "H1", "yard": "Y1"})

    assert session.active_apiary_id == "Y1"
    assert session.filled_slots["apiary_id"] == "Y1"
    assert session.to_dict()["active_yard"] == "Y1"


def test_context_switch_clears_stale_slots_but_preserves_history(tmp_path):
    manager = DialogueSessionManager(state_path=tmp_path / "state.json")
    manager.record_turn(
        "s1",
        "user",
        "Inspect H1",
        intent="LOG_INSPECTION",
        slots={"hive_id": "H1", "brood_pattern": "SOLID"},
    )
    first = manager.record_turn("s1", "user", "Now H2", slots={"hive_id": "H2"})

    assert first.active_hive_id == "H2"
    assert "brood_pattern" not in first.filled_slots
    assert len(first.turn_history) == 2


def test_clarification_resolves_on_follow_up_hive(tmp_path):
    manager = DialogueSessionManager(state_path=tmp_path / "state.json")
    session, question = manager.request_hive_clarification("s1", ["H1", "H2"])
    assert session.awaiting_clarification is True
    assert session.missing_slots == ["hive_id"]
    assert question.startswith("Which hive")

    resolved = manager.update_slots("s1", {"hive_id": "H2"})
    assert resolved.active_hive_id == "H2"
    assert resolved.awaiting_clarification is False
    assert resolved.missing_slots == []


def test_corrupt_json_raises_runtime_error(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(RuntimeError):
        DialogueSessionManager(state_path=path).get_or_create_session("s1")


def test_invalid_persisted_session_raises_runtime_error(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(
        json.dumps({"sessions": {"s1": {"session_id": "s1", "filled_slots": {"yard": "Y1"}}}}),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError):
        DialogueSessionManager(state_path=path).get_or_create_session("s1")


def test_assignment_validation_blocks_unknown_missing_slot():
    state = DialogueState(session_id="s1")
    with pytest.raises(ValueError):
        state.missing_slots = ["yard"]
