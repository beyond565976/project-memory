"""Shared turn identity normalization for cross-agent local features."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any


def conversation_id(payload: dict[str, Any]) -> str | None:
    for field in ("session_id", "conversationId", "sessionId", "thread_id", "threadId"):
        value = payload.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
    return None


def native_turn_id(payload: dict[str, Any]) -> str | None:
    value = payload.get("turn_id", payload.get("turnId"))
    if isinstance(value, (str, int)) and str(value):
        return str(value)
    return None


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class TurnIdentity:
    platform: str
    conversation_id: str
    source_turn_key: str
    assistant_final_hash: str
    turn_id: str | None = None

    def candidate_source(self) -> dict[str, str]:
        source = {
            "platform": self.platform,
            "conversationId": self.conversation_id,
            "sourceTurnKey": self.source_turn_key,
            "assistantFinalHash": self.assistant_final_hash,
        }
        if self.turn_id is not None:
            source["turnId"] = self.turn_id
        return source


def build_turn_identity(
    platform: str | None,
    payload: dict[str, Any],
    assistant_final: str,
) -> TurnIdentity | None:
    """Prefer native turn IDs, falling back to the session and final text hash."""
    if not isinstance(platform, str) or not platform:
        return None
    sid = conversation_id(payload)
    if sid is None or not isinstance(assistant_final, str) or not assistant_final:
        return None

    turn = native_turn_id(payload)
    final_hash = text_hash(assistant_final)
    if turn is not None:
        material = f"{platform}\0{sid}\0turn\0{turn}"
    else:
        material = f"{platform}\0{sid}\0final\0{final_hash}"
    source_turn_key = "st-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
    return TurnIdentity(
        platform=platform,
        conversation_id=sid,
        turn_id=turn,
        source_turn_key=source_turn_key,
        assistant_final_hash=final_hash,
    )
