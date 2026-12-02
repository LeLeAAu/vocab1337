"""Keyboard shortcuts shared by learning screens and settings."""
import inspect
import re


HOTKEY_LABELS = {
    "flip": "Lật flashcard",
    "submit": "Nộp câu trả lời",
    "next": "Thẻ hoặc câu hỏi tiếp theo",
    "focus_answer": "Đưa con trỏ vào ô trả lời",
    "record": "Bắt đầu ghi âm",
    "play": "Nghe phát âm",
    "show_answer": "Xem đáp án flashcard",
    "FORGOT": "Đánh giá Quên hẳn",
    "VAGUE": "Đánh giá Mơ hồ",
    "RECALL": "Đánh giá Nhớ được",
    "EASY": "Đánh giá Quá dễ",
    "save_lesson": "Lưu chỉnh sửa bài học",
}

DEFAULT_HOTKEYS = {
    "flip": ("Space",), "submit": ("Enter",), "next": ("Enter",),
    "focus_answer": ("Numpad 5",), "record": ("Numpad 5",),
    "play": ("Numpad 6",), "show_answer": ("Numpad 0",),
    "FORGOT": ("1", "Numpad 1"), "VAGUE": ("2", "Numpad 2"),
    "RECALL": ("3", "Numpad 3"), "EASY": ("4", "Numpad 4"),
    "save_lesson": ("Ctrl+S",),
}
RATINGS = ("FORGOT", "VAGUE", "RECALL", "EASY")
_SHARED_CONTEXTS = ({"submit", "next"}, {"focus_answer", "record"})
_MODIFIERS = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "meta": "Meta"}
_NAMED_KEYS = {name.lower(): name for name in (
    "Space", "Enter", "Escape", "Tab", "Backspace", "Delete", "Insert", "Home", "End",
    "Page Up", "Page Down", "Arrow Left", "Arrow Right", "Arrow Up", "Arrow Down", "Plus", "Comma",
)}


def _key_label(value):
    key = " ".join(value.split()).lower()
    if key in ("", "spacebar"):
        return "Space"
    if key in ("return", "numpadenter", "numpad enter"):
        return "Enter"
    if key in ("+", ","):
        return "Plus" if key == "+" else "Comma"
    if key == "esc":
        return "Escape"
    # Flet labels the center numpad key as Clear when Num Lock is off.
    if key == "clear":
        return "Numpad 5"
    if key in _NAMED_KEYS:
        return _NAMED_KEYS[key]
    if match := re.fullmatch(r"numpad\s*([0-9])", key):
        return f"Numpad {match[1]}"
    if len(key) == 1 or re.fullmatch(r"f(?:[1-9]|1[0-9]|2[0-4])", key):
        return key.upper()
    raise ValueError(f"Không nhận ra phím {value!r}.")


def _parse_binding(value):
    *prefixes, key = (part.strip() for part in value.split("+"))
    modifiers = {part.lower() for part in prefixes}
    if not key or not modifiers <= _MODIFIERS.keys() or len(modifiers) != len(prefixes):
        raise ValueError(f"Tổ hợp phím {value!r} không hợp lệ.")
    return "+".join([label for name, label in _MODIFIERS.items() if name in modifiers] + [_key_label(key)])


def parse_hotkeys(values):
    """Parse the settings fields, rejecting ambiguous bindings in the same context."""
    result = {}
    owners = {}
    for action, label in HOTKEY_LABELS.items():
        raw = values.get(action, ", ".join(DEFAULT_HOTKEYS[action]))
        bindings = tuple(dict.fromkeys(_parse_binding(part) for part in raw.split(",") if part.strip()))
        for binding in bindings:
            for owner in owners.get(binding, []):
                if "save_lesson" not in (owner, action) and {owner, action} not in _SHARED_CONTEXTS:
                    raise ValueError(f"{binding} đang dùng cho cả «{HOTKEY_LABELS[owner]}» và «{label}».")
            owners.setdefault(binding, []).append(action)
        result[action] = bindings
    return result


def load_hotkeys(settings):
    saved = settings.get("hotkeys")
    if isinstance(saved, dict):
        try:
            return parse_hotkeys({action: ", ".join(keys) for action, keys in saved.items()
                                  if isinstance(keys, list)})
        except (TypeError, ValueError):
            pass
    return DEFAULT_HOTKEYS.copy()


def event_binding(event):
    try:
        key = _key_label(event.key)
    except ValueError:
        return None
    modifiers = [label for name, label in _MODIFIERS.items() if getattr(event, name, False)]
    return "+".join(modifiers + [key])


def hotkey_hint(bindings, action):
    return " / ".join(bindings.get(action, ()))


async def dispatch_hotkey(event, bindings, actions, *, typing=False):
    binding = event_binding(event)
    if not binding:
        return
    if typing and (len(binding) == 1 or binding in ("Space", "Comma", "Plus") or binding.startswith("Numpad ")):
        return
    for action, callback in actions.items():
        if callback and binding in bindings.get(action, ()):
            result = callback()
            if inspect.isawaitable(result):
                await result
            return
