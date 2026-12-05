from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# These are the conversational slots defined by Group 58 requirements.
DIALOGUE_SLOT_NAMES = (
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
)


class TurnRecord(BaseModel):
    """A single conversational turn retained for session history."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant", "system", "tool"]
    text: str
    intent: str | None = None
    slots: dict[str, Any] = Field(default_factory=dict)


class DialogueState(BaseModel):
    """
    Persistent state for one conversational session.

    The state contains both:
    - active context (current hive/apiary and intent), and
    - accumulated conversational slots/history.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str

    # Current conversational context.
    active_hive_id: str | None = None
    active_apiary_id: str | None = None
    current_intent: str | None = None

    # Information collected across turns.
    filled_slots: dict[str, Any] = Field(default_factory=dict)
    missing_slots: list[str] = Field(default_factory=list)

    # True when the system is waiting for the user to answer a
    # clarification question before continuing.
    awaiting_clarification: bool = False

    # Result of the most recent backend/domain operation.
    # Kept generic here because Member 3 owns the domain ToolResult model.
    last_tool_execution: dict[str, Any] = Field(default_factory=dict)

    # Full conversational history for this session.
    turn_history: list[TurnRecord] = Field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of the state."""
        return self.model_dump(mode="json")
