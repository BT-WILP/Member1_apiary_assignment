from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# Canonical dialogue-memory slots. `yard` is an M2 input alias for
# `apiary_id`, not a separately persisted slot.
DIALOGUE_SLOT_NAMES: tuple[str, ...] = (
    "hive_id",
    "apiary_id",
    "inspection_date",
    "brood_pattern",
    "queen_status",
    "varroa_mite_count",
    "honey_supers_on",
    "intervention_type",
    "treatment_agent",
    "treatment_date",
    "brood_frames",
    "disease_signs",
    "affected_frames",
    "maintenance_action",
    "scheduled_date",
    "apiary_lead_approved",
    "notes",
    "date",
)


class TurnRecord(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    role: Literal["user", "assistant", "system", "tool"]
    text: str
    intent: str | None = None
    slots: dict[str, Any] = Field(default_factory=dict)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Turn text must be a non-empty string.")
        return value

    @field_validator("slots")
    @classmethod
    def validate_slots(cls, value: dict[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(value) - set(DIALOGUE_SLOT_NAMES))
        if unknown:
            raise ValueError(f"Unknown dialogue slots: {', '.join(unknown)}")
        return value


class DialogueState(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    session_id: str
    active_hive_id: str | None = None
    active_apiary_id: str | None = None
    current_intent: str | None = None
    filled_slots: dict[str, Any] = Field(default_factory=dict)
    missing_slots: list[str] = Field(default_factory=list)
    awaiting_clarification: bool = False
    last_tool_execution: dict[str, Any] = Field(default_factory=dict)
    turn_history: list[TurnRecord] = Field(default_factory=list)

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("session_id must be a non-empty string.")
        return value.strip()

    @field_validator("filled_slots")
    @classmethod
    def validate_filled_slots(cls, value: dict[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(value) - set(DIALOGUE_SLOT_NAMES))
        if unknown:
            raise ValueError(f"Unknown dialogue slots: {', '.join(unknown)}")
        return value

    @field_validator("missing_slots")
    @classmethod
    def validate_missing_slots(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(DIALOGUE_SLOT_NAMES))
        if unknown:
            raise ValueError(f"Unknown dialogue slots: {', '.join(unknown)}")
        return list(dict.fromkeys(value))

    def to_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        # M2's extractor consumes active_yard; M1's canonical field remains
        # active_apiary_id. The alias is an interface convenience, not state.
        data["active_yard"] = self.active_apiary_id
        return data
