from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .state_schema import DIALOGUE_SLOT_NAMES, DialogueState, TurnRecord


TOOL_RESULT_STATUSES = {"SUCCESS", "SIMULATED", "FAILED", "PENDING_APPROVAL"}
SLOT_ALIASES = {"yard": "apiary_id"}


class DialogueSessionManager:
    """Manage persistent conversational state for Group 58."""

    def __init__(self, state_path: str | Path | None = None) -> None:
        project_root = Path(__file__).resolve().parents[2]
        configured_state_path = os.getenv("STATE_JSON_PATH")
        self.state_path = Path(
            state_path
            or configured_state_path
            or project_root / "data" / "state.json"
        )
        self.state_path.parent.mkdir(parents=True, exist_ok=True)

    def _load_store(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {"sessions": {}}
        try:
            with self.state_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (json.JSONDecodeError, OSError) as exc:
            raise RuntimeError(
                f"Unable to read dialogue state from {self.state_path}"
            ) from exc
        if not isinstance(data, dict):
            raise RuntimeError(
                f"Expected the JSON state store to contain an object: {self.state_path}"
            )
        if "sessions" not in data:
            data["sessions"] = {}
        if not isinstance(data["sessions"], dict):
            raise RuntimeError("The 'sessions' section of state.json must be a JSON object.")
        return data

    def _save_store(self, store: dict[str, Any]) -> None:
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.state_path.parent,
                prefix=f".{self.state_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as file:
                temp_name = file.name
                json.dump(store, file, indent=2, ensure_ascii=False)
                file.write("\n")
                file.flush()

            Path(temp_name).replace(self.state_path)
        except OSError as exc:
            raise RuntimeError(
                f"Unable to write dialogue state to {self.state_path}"
            ) from exc
        finally:
            if temp_name:
                try:
                    Path(temp_name).unlink(missing_ok=True)
                except OSError:
                    pass

    def get_or_create_session(self, session_id: str) -> DialogueState:
        self._validate_session_id(session_id)
        store = self._load_store()
        raw_session = store["sessions"].get(session_id)
        if raw_session is None:
            session = DialogueState(session_id=session_id)
            store["sessions"][session_id] = session.to_dict()
            self._save_store(store)
            return session
        try:
            return DialogueState.model_validate(raw_session)
        except ValueError as exc:
            raise RuntimeError(
                f"Session '{session_id}' in state.json does not match the dialogue state schema."
            ) from exc

    def save_session(self, session: DialogueState) -> DialogueState:
        self._validate_session_id(session.session_id)
        store = self._load_store()
        store["sessions"][session.session_id] = session.to_dict()
        self._save_store(store)
        return session

    def record_turn(
        self,
        session_id: str,
        role: str,
        text: str,
        *,
        intent: str | None = None,
        slots: dict[str, Any] | None = None,
    ) -> DialogueState:
        session = self.get_or_create_session(session_id)
        incoming_slots = self._normalise_slots(slots or {})
        self._handle_context_switch(session, incoming_slots)

        new_hive_id = incoming_slots.get("hive_id")
        new_apiary_id = incoming_slots.get("apiary_id")
        if (
            (new_hive_id is not None and new_hive_id != session.active_hive_id)
            or (new_apiary_id is not None and new_apiary_id != session.active_apiary_id)
        ):
            self.switch_context(
                session_id,
                hive_id=new_hive_id,
                apiary_id=new_apiary_id,
            )
            session = self.get_or_create_session(session_id)

        if intent is not None:
            session.current_intent = intent
        session.turn_history.append(
            TurnRecord(role=role, text=text, intent=intent, slots=incoming_slots)
        )
        self._recalculate_active_context(session)
        return self.save_session(session)

    def update_slots(
        self,
        session_id: str,
        slots: dict[str, Any],
        *,
        intent: str | None = None,
        required_slots: list[str] | None = None,
    ) -> DialogueState:
        session = self.get_or_create_session(session_id)
        incoming_slots = self._normalise_slots(slots)
        self._handle_context_switch(session, incoming_slots)
        if intent is not None:
            session.current_intent = intent
        self._merge_slots(session, incoming_slots)
        if required_slots is not None:
            normalized_required = self._normalise_required_slots(required_slots)
            session.missing_slots = [
                slot
                for slot in normalized_required
                if slot not in session.filled_slots
                or session.filled_slots[slot] in (None, "")
            ]
        self._recalculate_active_context(session)
        return self.save_session(session)

    def switch_context(
        self,
        session_id: str,
        *,
        hive_id: str | None = None,
        apiary_id: str | None = None,
    ) -> DialogueState:
        if hive_id is None and apiary_id is None:
            raise ValueError("At least one of hive_id or apiary_id must be provided.")
        session = self.get_or_create_session(session_id)
        hive_changed = hive_id is not None and hive_id != session.active_hive_id
        apiary_changed = apiary_id is not None and apiary_id != session.active_apiary_id
        if not (hive_changed or apiary_changed):
            return session
        session.filled_slots.clear()
        session.missing_slots.clear()
        session.awaiting_clarification = False
        session.current_intent = None
        session.last_tool_execution = {}
        session.active_hive_id = hive_id
        session.active_apiary_id = apiary_id
        if hive_id is not None:
            session.filled_slots["hive_id"] = hive_id
        if apiary_id is not None:
            session.filled_slots["apiary_id"] = apiary_id
        return self.save_session(session)

    def update_required_slots(
        self, session_id: str, required_slots: list[str]
    ) -> DialogueState:
        session = self.get_or_create_session(session_id)
        normalized_required = self._normalise_required_slots(required_slots)
        session.missing_slots = [
            slot
            for slot in normalized_required
            if slot not in session.filled_slots
            or session.filled_slots[slot] in (None, "")
        ]
        session.awaiting_clarification = bool(session.missing_slots)
        return self.save_session(session)

    def set_clarification_state(
        self,
        session_id: str,
        awaiting: bool,
        *,
        missing_slots: list[str] | None = None,
    ) -> DialogueState:
        session = self.get_or_create_session(session_id)
        session.awaiting_clarification = awaiting
        if missing_slots is not None:
            session.missing_slots = self._normalise_required_slots(missing_slots)
        return self.save_session(session)

    def request_hive_clarification(
        self,
        session_id: str,
        candidate_hive_ids: list[str] | None = None,
    ) -> tuple[DialogueState, str]:
        session = self.get_or_create_session(session_id)
        session.awaiting_clarification = True
        session.missing_slots = ["hive_id"]
        if candidate_hive_ids:
            question = f"Which hive do you mean: {', '.join(candidate_hive_ids)}?"
        else:
            question = "Which hive do you mean? Please provide the hive ID."
        session.turn_history.append(
            TurnRecord(role="assistant", text=question, intent="clarification", slots={})
        )
        self.save_session(session)
        return session, question

    def clear_tool_execution(self, session_id: str) -> DialogueState:
        session = self.get_or_create_session(session_id)
        session.last_tool_execution = {}
        return self.save_session(session)

    def set_last_tool_execution(
        self, session_id: str, tool_result: dict[str, Any]
    ) -> DialogueState:
        if not isinstance(tool_result, dict):
            raise TypeError("tool_result must be a dictionary.")
        status = tool_result.get("status")
        if status not in TOOL_RESULT_STATUSES:
            raise ValueError(
                "tool_result.status must be one of: "
                + ", ".join(sorted(TOOL_RESULT_STATUSES))
            )
        session = self.get_or_create_session(session_id)
        session.last_tool_execution = dict(tool_result)
        return self.save_session(session)

    def _handle_context_switch(
        self, session: DialogueState, incoming_slots: dict[str, Any]
    ) -> None:
        new_hive_id = incoming_slots.get("hive_id")
        new_apiary_id = incoming_slots.get("apiary_id")
        hive_changed = (
            new_hive_id is not None
            and session.active_hive_id is not None
            and new_hive_id != session.active_hive_id
        )
        apiary_changed = (
            new_apiary_id is not None
            and session.active_apiary_id is not None
            and new_apiary_id != session.active_apiary_id
        )
        if not (hive_changed or apiary_changed):
            return
        session.filled_slots.clear()
        session.missing_slots.clear()
        session.awaiting_clarification = False
        session.current_intent = None
        session.last_tool_execution = {}
        session.active_hive_id = None
        session.active_apiary_id = None

    def _merge_slots(self, session: DialogueState, incoming_slots: dict[str, Any]) -> None:
        for slot_name, value in incoming_slots.items():
            # Preserve valid falsy values such as False and 0.
            if value is None or value == "":
                continue
            session.filled_slots[slot_name] = value
            if slot_name in session.missing_slots:
                session.missing_slots.remove(slot_name)
        if not session.missing_slots:
            session.awaiting_clarification = False

    def _recalculate_active_context(self, session: DialogueState) -> None:
        session.active_hive_id = session.filled_slots.get("hive_id")
        session.active_apiary_id = session.filled_slots.get("apiary_id")

    @staticmethod
    def _normalise_slots(slots: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(slots, dict):
            raise TypeError("slots must be a dictionary.")
        normalized: dict[str, Any] = {}
        for key, value in slots.items():
            canonical = SLOT_ALIASES.get(key, key)
            if canonical not in DIALOGUE_SLOT_NAMES:
                continue
            if canonical == "apiary_id" and key == "yard" and "apiary_id" in normalized:
                if value != normalized[canonical]:
                    raise ValueError("Conflicting values supplied for yard and apiary_id.")
                continue
            normalized[canonical] = value
        return normalized

    @classmethod
    def _normalise_required_slots(cls, required_slots: list[str]) -> list[str]:
        if not isinstance(required_slots, list):
            raise TypeError("required_slots must be a list.")
        normalized = [SLOT_ALIASES.get(slot, slot) for slot in required_slots]
        unknown = sorted(set(normalized) - set(DIALOGUE_SLOT_NAMES))
        if unknown:
            raise ValueError(f"Unknown dialogue slots: {', '.join(unknown)}")
        return list(dict.fromkeys(normalized))

    @staticmethod
    def _validate_session_id(session_id: str) -> None:
        if not isinstance(session_id, str):
            raise TypeError("session_id must be a string.")
        if not session_id.strip():
            raise ValueError("session_id must be a non-empty string.")
