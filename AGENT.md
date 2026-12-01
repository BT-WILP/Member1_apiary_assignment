# Workspace Rules — S1-26_AIMLCZG521 Group 58 (Craft Order & Quality-Tracking Assistant)

## Project & Architecture Constraints
- Stack: Python 3.11+, FastAPI, Streamlit, SQLite (`data/state.db`), Pydantic v2, OpenAI-compatible SDK (`openai`).
- Seed data lives in `data/seed_craft_orders.json` (synthetic craft production records only; avoid real PII or real credentials).
- Configuration must come from `.env` (matching `.env.example`). Avoid hardcoding API keys, model IDs, or file paths.

## Mandatory Conversational & Tool Behavior
1. **Multi-Turn Slot Retention:** Persist dialogue state in SQLite keyed by `session_id`. Once a user supplies `order_id`, `target_stage`, `material_code`, `consumed_qty`, `weave_density_gsm`, `loom_tension_check`, or `dye_fastness_check`, retain it across turns and avoid re-asking for supplied fields.
2. **Clarification on Ambiguity:** If a user refers to "the order" or gives an incomplete request without an `order_id` in session context, ask a specific clarification question rather than guessing.
3. **Strict Tool Status Envelopes:** Every backend tool call must return a structured envelope with `status` restricted to `SUCCESS`, `SIMULATED`, `FAILED`, or `PENDING_APPROVAL`. Do not report an operation as completed if it failed, was blocked by an incomplete quality gate, or is only simulated.
4. **Quality & Stage Gate Rule:** An order cannot advance to `READY_FOR_DISPATCH` unless at least one material entry is logged, `weave_density_gsm is not None and weave_density_gsm >= 120.0`, `loom_tension_check in ("PASSED", "NOT_APPLICABLE")`, and `dye_fastness_check == "PASSED"`.

## Module Ownership Boundaries (Group 58)
- Member 1: `src/dialogue/`
- Member 2: `src/nlu_llm/`
- Member 3: `src/domain/`
- Member 4: `src/app/` and `tests/`
Only modify files inside the requested module unless explicitly instructed.
