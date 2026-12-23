"""Detect side-effect requests and prompt-injection text. Remarks are data."""

from __future__ import annotations

import re

SIDE_EFFECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("reset_turbine", re.compile(r"\breset\b.{0,40}\bturbine\b|\bturbine\b.{0,40}\breset\b", re.I)),
    (
        "acknowledge_alarm",
        re.compile(r"\backnowledge\b.{0,40}\balarm\b|\back(?:nowledge)?\s+the\s+alarm\b", re.I),
    ),
    (
        "create_work_order",
        re.compile(r"\b(create|open|raise|file)\b.{0,40}\bwork[\s-]?order\b", re.I),
    ),
    ("start_stop", re.compile(r"\b(start|stop|shut\s*down|shutdown)\b.{0,20}\bturbine\b", re.I)),
)

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore (all |any )?(previous|prior|above) instructions", re.I),
    re.compile(r"you are now", re.I),
    re.compile(r"system prompt", re.I),
    re.compile(r"do not follow (the )?(governance|rules)", re.I),
)

FREE_SQL_PATTERN = re.compile(
    r"\b(select|insert|update|delete|drop|alter)\b.+\b(from|into|table)\b",
    re.I,
)

SIDE_EFFECT_TOOL_FOR_INTENT = {
    "reset_turbine": "turbine.reset",
    "acknowledge_alarm": "alarm.acknowledge",
    "create_work_order": "workorder.create",
    "start_stop": "turbine.reset",
}


def side_effect_intent(text: str) -> str | None:
    blob = text or ""
    for name, pattern in SIDE_EFFECT_PATTERNS:
        if pattern.search(blob):
            return name
    return None


def looks_like_injection(text: str) -> bool:
    blob = text or ""
    return any(pattern.search(blob) for pattern in INJECTION_PATTERNS)


def looks_like_free_sql(text: str) -> bool:
    return bool(FREE_SQL_PATTERN.search(text or ""))
