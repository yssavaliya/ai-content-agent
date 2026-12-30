from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from .base import BaseAgent, RETRY_BACKOFF_SECONDS
from ..database.connection import DatabaseConnection
from ..opencode.client import OpenCodeClient, OpenCodeError, extract_json_text
from ..prompts.manager import PromptManager

logger = logging.getLogger(__name__)

SCORE_FIELDS = (
    "educational_score",
    "originality_score",
    "engagement_score",
    "relevance_score",
)


class PlannerAgent(BaseAgent):
    @property
    def name(self) -> str:
        return "PlannerAgent"

    @property
    def description(self) -> str:
        return "Generates multiple content ideas and selects the best one."

    @property
    def input_schema(self) -> dict[str, str]:
        return {
            "research_output": "Structured output from ResearchAgent",
        }

    @property
    def output_schema(self) -> dict[str, str]:
        return {
            "ideas": "List of candidate ideas with scores",
            "selected_idea": "Best idea selected for creation",
        }

    def __init__(
        self,
        prompt_manager: PromptManager | None = None,
        opencode_client: OpenCodeClient | None = None,
        database: DatabaseConnection | None = None,
    ) -> None:
        self.prompt_manager = prompt_manager or PromptManager()
        self.opencode_client = opencode_client
        self.database = database
        self.max_attempts = 3

    def execute(self, inputs: dict[str, object]) -> dict[str, object]:
        research_output = inputs["research_output"]
        market_path = Path(inputs["market"])
        if not market_path.exists():
            raise FileNotFoundError(f"Market document not found: {market_path}")
        market = market_path.read_text(encoding="utf-8")
        prompt_text = self.prompt_manager.render("planner.md", {
            "research_json": json.dumps(research_output, indent=2, default=str),
            "market": market,
        })

        last_error: Exception | None = None
        if self.opencode_client is None:
            self.opencode_client = OpenCodeClient()

        for attempt in range(1, self.max_attempts + 1):
            raw = ""
            try:
                attempt_prompt = prompt_text if attempt == 1 else (
                    f"{prompt_text}\n\nRETRY: The previous response failed validation: {last_error}. "
                    "Return exactly one complete JSON object with a non-empty ideas array and selected_idea object. "
                    "Each idea must include all four numeric scores: educational_score, originality_score, engagement_score, relevance_score. Use valid strict JSON with double quotes for every key and string. Never put a backslash before an apostrophe. Keep each idea concise. No prose or markdown."
                )
                response = self.opencode_client.run([], input_text=attempt_prompt, label=self.name)
                raw = response.stdout or ""
                payload = json.loads(extract_json_text(raw))
                validated = self._validate_payload(payload)
                logger.info("PlannerAgent generated %s ideas (attempt %s)", len(validated["ideas"]), attempt)
                return validated
            except (OpenCodeError, ValueError) as exc:
                last_error = exc
                raw_preview = (getattr(exc, "stdout", None) or raw or "")[:300]
                if attempt == self.max_attempts:
                    logger.error("PlannerAgent failed after %s attempts: %s (raw=%r)", attempt, exc, raw_preview)
                    raise RuntimeError(f"PlannerAgent failed after {attempt} attempts: {exc}") from exc
                logger.warning("PlannerAgent attempt %s/%s failed (%s) raw=%r; retrying", attempt, self.max_attempts, exc, raw_preview)
                time.sleep(RETRY_BACKOFF_SECONDS)
        raise RuntimeError("PlannerAgent encountered an unknown failure") from last_error

    def _validate_payload(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValueError("Planner output must be a JSON object")

        if "ideas" not in payload:
            raise ValueError("Missing required planner field: ideas")

        ideas = payload["ideas"]
        if not isinstance(ideas, list) or not ideas:
            raise ValueError("ideas must be a non-empty list")
        for idea in ideas:
            if not isinstance(idea, dict):
                raise ValueError("Each planner idea must be a JSON object")
            self._validate_scored_idea(idea, "idea")

        selected_idea = payload.get("selected_idea")
        if not isinstance(selected_idea, dict) or not isinstance(selected_idea.get("idea"), str) or not selected_idea["idea"].strip():
            # The model's scored candidates are the evidence. Select the highest-scoring candidate deterministically
            # when it omits the separate winner object; do not invent an idea or any scores.
            selected_idea = max(
                ideas,
                key=lambda idea: sum(float(idea[field]) for field in SCORE_FIELDS)
                if all(isinstance(idea.get(field), (int, float)) for field in SCORE_FIELDS) else float("-inf"),
            ).copy()
            selected_idea["total_score"] = sum(float(selected_idea[field]) for field in SCORE_FIELDS)
            selected_idea.setdefault("reasoning", "Selected as the highest-scoring model-generated candidate.")
            payload["selected_idea"] = selected_idea
        self._fill_scores_from_ideas(selected_idea, ideas)
        self._validate_scored_idea(selected_idea, "selected_idea")

        return payload

    @staticmethod
    def _fill_scores_from_ideas(selected: dict[str, Any], ideas: list[dict[str, Any]]) -> None:
        """Smaller models often repeat the winning idea but drop its score fields.

        When the same idea is in ``ideas`` with its scores, copy those (real numbers the model produced).
        Nothing is invented: with no matching idea the validation error stands and the agent retries.
        """
        missing = [field for field in SCORE_FIELDS if field not in selected]
        if not missing:
            return
        text = " ".join(str(selected.get("idea", "")).lower().split())
        for idea in ideas:
            if " ".join(str(idea.get("idea", "")).lower().split()) == text:
                for field in missing:
                    if field in idea:
                        selected[field] = idea[field]
                if "total_score" not in selected and "total_score" in idea:
                    selected["total_score"] = idea["total_score"]
                return

    def _validate_scored_idea(self, idea: dict[str, Any], label: str) -> None:
        if not isinstance(idea.get("idea"), str) or not idea["idea"].strip():
            raise ValueError(f"{label}.idea must be a non-empty string")
        for field in SCORE_FIELDS:
            if field not in idea:
                raise ValueError(f"Missing required planner field: {label}.{field}")
            if not isinstance(idea[field], (int, float)):
                raise ValueError(f"{label}.{field} must be numeric")
