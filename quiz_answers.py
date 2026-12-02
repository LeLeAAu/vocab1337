"""Resolve choice answers from generated and imported quizzes."""

import re


def get_choice_answer(question: dict, *, multiple: bool = False):
    keys = ("correct_indices", "correct_answers", "answers") if multiple else ("correct_index", "correct_answer", "answer")
    return next((question[key] for key in (*keys, "correct") if question.get(key) is not None), None)


def choice_index(value, options: list[str]) -> int | None:
    """Accept zero-based indices, letter labels, and the text of an option."""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if isinstance(value, int):
        idx = value
    elif isinstance(value, str):
        answer = value.strip().casefold()
        if len(answer) == 1 and answer in "abcdef":
            idx = ord(answer) - ord("a")
        elif answer.isdecimal() and int(answer) < len(options):
            idx = int(answer)
        else:
            for i, option in enumerate(options):
                labels = [option.strip().casefold()]
                if match := re.match(r"^[a-f]:\s*(.+)$", labels[0]):
                    labels.append(match[1])
                if answer in labels:
                    return i
            label = re.match(r"^(?:(?:option|choice)\s+([a-f])\b|\(([a-f])\))", answer)
            if label:
                idx = ord(label[1] or label[2]) - ord("a")
            elif answer.isdecimal() and int(answer) == len(options) and len(options) > 1:
                idx = len(options) - 1
            else:
                return None
    else:
        return None
    return idx if 0 <= idx < len(options) else None


def choice_indices(value, options: list[str]) -> set[int]:
    if isinstance(value, str):
        if (index := choice_index(value, options)) is not None:
            return {index}
        value = re.split("[,;]", value)
    if not isinstance(value, (list, tuple, set)):
        value = [value]
    return {index for item in value if (index := choice_index(item, options)) is not None}
