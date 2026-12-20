"""Prompts, mode constants, and Live Scenario hazard detection helpers."""

from __future__ import annotations

import re
from typing import Iterable, Tuple

MODES: Tuple[str, ...] = (
    "Scene Describer",
    "Object Detector",
    "Text Reader",
    "Live Scenario Teller",
    "Visual Questions",
)

CORE_OFFLINE_MODES = frozenset({"Scene Describer", "Object Detector", "Text Reader"})


def get_online_prompt(mode: str) -> str:
    """Return the tuned online prompt for each SmartCap operating mode."""
    if mode == "Scene Describer":
        return (
            "Describe this scene clearly in under 35 words. "
            "Mention important objects, colors, and spatial layout."
        )

    if mode == "Object Detector":
        return (
            "Identify the main objects. Say each object's color if clear and position. "
            "Keep it under 25 words."
        )

    if mode == "Text Reader":
        return "Read only the clear English text visible in this image."

    if mode == "Live Scenario Teller":
        return (
            "You are assisting a blind person. Describe the surroundings in 2 short sentences "
            "(under 30 words total). Mention obstacles, nearby objects, vehicles or roads if visible, "
            "and general layout. Be clear and practical."
        )

    return "Describe the image briefly."


def get_offline_prompt(mode: str) -> str:
    """Return concise prompts tailored for the local SmolVLM-256M model."""
    if mode == "Scene Describer":
        return (
            "For a blind user, give ONE short sentence, maximum 15 words. "
            "Mention only clearly visible objects and rough layout. No intro. Do not guess."
        )

    if mode == "Object Detector":
        return (
            "Return only main visible objects with rough position left, center, or right. "
            "Maximum 12 words. No intro. Do not guess."
        )

    if mode == "Live Scenario Teller":
        return (
            "For a blind user walking, give ONE short sentence, maximum 18 words. "
            "Mention obstacles, people, roads, cars, bikes, or doorways ahead. No intro."
        )

    return get_online_prompt(mode)


def build_short_vision_prompt(question: str) -> str:
    """Return a concise prompt for Visual Questions."""
    return (
        "You are an assistive vision system for a blind person.\n"
        "Answer using only the image. Maximum 12 words. No extra explanation.\n"
        "If unsure, say that it is unclear.\n\n"
        f"Question: {question}"
    )


def detect_hazard_keywords(text: str, keywords: Iterable[str]) -> bool:
    """Return True if any safety hazard keyword appears as a whole word (or simple plural)."""
    lowered = (text or "").lower()
    if not lowered:
        return False

    cleaned = [re.escape(k.strip().lower()) for k in keywords if k and k.strip()]
    if not cleaned:
        return False

    pattern = r"\b(?:" + "|".join(cleaned) + r")s?\b"
    return re.search(pattern, lowered) is not None


def format_live_scenario_speech(response_text: str, hazard_keywords: Iterable[str]) -> Tuple[bool, str]:
    """Add hazard warning framing when Live Scenario Teller detects road/vehicle words."""
    clean_text = (response_text or "").strip()
    if not clean_text:
        return False, ""

    if detect_hazard_keywords(clean_text, hazard_keywords):
        return True, f"Warning. {clean_text} Be careful."
    return False, clean_text
