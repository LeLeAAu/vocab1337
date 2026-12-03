"""Normalize Vietnamese flashcard answers while preserving their accents."""

import re
import unicodedata


def normalize_meaning(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold()
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def meaning_aliases(*values) -> list[str]:
    """Accept arrays from AI/JSON and newline-separated text from SQLite or the editor."""
    unique = {}
    for value in values:
        entries = value.splitlines() if isinstance(value, str) else value
        if not isinstance(entries, (list, tuple)):
            continue
        for entry in entries:
            if isinstance(entry, str):
                text = " ".join(entry.split())
                if key := normalize_meaning(text):
                    unique.setdefault(key, text)
    return list(unique.values())


def accepted_meanings(vocab: dict) -> set[str]:
    short = str(vocab.get("definition_vi_simple") or "").strip()
    detail = str(vocab.get("definition_vi") or "").strip()
    # Legacy short definitions may list translations or include a parenthetical gloss.
    unqualified = re.sub(r"\([^()]*\)", "", short)
    variants = re.split(r"[;,/|\n]", unqualified)
    if not short:
        variants = re.split(r"[;/|\n]", detail)
    return {normalize_meaning(text) for text in (
        short, detail, *variants, *meaning_aliases(vocab.get("definition_vi_aliases")),
    )} - {""}
