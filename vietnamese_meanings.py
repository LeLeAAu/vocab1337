"""Normalize Vietnamese flashcard answers while preserving their accents."""

import re
import unicodedata
from dataclasses import dataclass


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


def _split_meanings(text: str) -> list[str]:
    """Split on commas at the top level, keeping parenthetical glosses intact."""
    parts = []
    start = depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        elif char in ",，" and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    parts.append(text[start:].strip())
    return parts


def _variants(text: str) -> list[str]:
    unqualified = re.sub(r"\([^()]*\)", "", text)
    return [part.strip() for part in re.split(r"[;/|\n]", unqualified) if normalize_meaning(part)]


@dataclass
class MeaningGroup:
    label: str
    answers: set[str]


def meaning_groups(vocab: dict) -> list[MeaningGroup]:
    short = str(vocab.get("definition_vi_simple") or "").strip()
    groups = {}
    for entry in _split_meanings(short):
        variants = _variants(entry)
        if variants:
            head = normalize_meaning(variants[0])
            group = groups.setdefault(head, MeaningGroup(variants[0], set()))
            group.answers.update(normalize_meaning(variant) for variant in [entry, *variants])
    aliases = meaning_aliases(vocab.get("definition_vi_aliases"))
    for alias in aliases:
        label, arrow, answer = alias.partition(" → ")
        if arrow and (group := groups.get(normalize_meaning(label))):
            group.answers.add(normalize_meaning(answer))
    if len(groups) > 1:
        return list(groups.values())

    # Legacy single-box cards also accept the full explanation and unscoped aliases.
    detail = str(vocab.get("definition_vi") or "").strip()
    extras = [short, detail, *(alias for alias in aliases if " → " not in alias)]
    if not short:
        extras.extend(_variants(detail))
    answers = {normalize_meaning(text) for text in extras} - {""}
    if groups:
        group = next(iter(groups.values()))
        group.answers.update(answers)
        return [group]
    return [MeaningGroup("", answers)] if answers else []


def match_meaning_groups(answers: list[str], groups: list[MeaningGroup]) -> dict[int, int]:
    """Match each distinct answer to at most one meaning, regardless of entry order."""
    matches = {}

    def assign(answer_index, visited):
        for group_index, group in enumerate(groups):
            if group_index in visited or answers[answer_index] not in group.answers:
                continue
            visited.add(group_index)
            previous = matches.get(group_index)
            if previous is None or assign(previous, visited):
                matches[group_index] = answer_index
                return True
        return False

    seen = set()
    for index, answer in enumerate(answers):
        if answer and answer not in seen:
            assign(index, set())
            seen.add(answer)
    return matches
