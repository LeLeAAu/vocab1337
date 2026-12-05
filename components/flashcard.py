"""
components/flashcard.py — Vocab1337
Thẻ Flashcard học từ vựng Neubrutalism tương thích Flet 0.85.
Hỗ trợ hiển thị đầy đủ các trường ranh giới ngữ nghĩa (Semantic Boundaries):
  - Nuance (Sắc thái EN/VI)
  - Contrast (Tương phản từ đồng nghĩa EN/VI)
  - Usage Distinction (Giới hạn ngữ cảnh và trường hợp không nên dùng EN/VI)
  - Definition (Simple & Minimal EN + VI)
  - Narrative Example (Ví dụ neo vào cốt truyện EN/VI)
  - Tone & British IPA

Hỗ trợ ôn từ theo điểm SRS và luyện nhập nghĩa tiếng Việt khi nhìn hoặc nghe từ.
"""

import flet as ft
from .theme import (TEXT_DARK, TEXT_GRAY, TEXT_WHITE, BG_WHITE, CLR_GREEN, CLR_RED,
                    CLR_BLUE, CLR_YELLOW, SHADOW_SM, SHADOW_MD, SHADOW_LG,
                    mk_border, pad, nb_card, close_dialog, nb_button as themed_button)
from logger import get_logger
from hotkeys import DEFAULT_HOTKEYS, RATINGS, dispatch_hotkey, hotkey_hint
from vietnamese_meanings import match_meaning_groups, meaning_aliases, meaning_groups, normalize_meaning

logger = get_logger("flashcard")


nb_button = themed_button
FLASHCARD_MODES = {
    "review": "Ôn từ và lật thẻ",
    "meaning_text": "Nhìn từ → nhập nghĩa",
    "spelling": "Nghe từ → nhập từ tiếng Anh",
    "meaning_audio": "Nghe từ → nhập nghĩa",
}


def adaptive_flashcard_mode(score, vocab):
    has_meaning = bool(meaning_groups(vocab))
    if score >= 5 and has_meaning:
        return "meaning_audio"
    if score >= 3:
        return "spelling"
    if score >= 2 and has_meaning:
        return "meaning_text"
    return "review"


def show_pronunciation_modal(page: ft.Page, word: str, ipa: str = "", on_speak: callable = None, hotkeys=None):
    """Hiện dialog Neubrutalism cho phép người học phát âm từ qua Micro và nhận đánh giá từ AI Whisper."""
    if not page:
        return
    import threading
    from audio_processor import verify_voice_pronunciation
    hotkeys = DEFAULT_HOTKEYS if hotkeys is None else hotkeys
    previous_keyboard = page.on_keyboard_event

    status_icon = ft.Text("🎙", size=26)
    status_text = ft.Text("Bấm 'Bắt đầu nói' và phát âm rõ từ vựng trong 3.5 giây.", size=13, color=TEXT_GRAY)

    result_card = ft.Container(visible=False)

    btn_record = nb_button("🎙 Bắt đầu nói (3.5s)", bgcolor=TEXT_DARK, color=TEXT_WHITE)
    btn_close = nb_button("Đóng", bgcolor=BG_WHITE, color=TEXT_DARK)

    is_busy = False

    def close_dlg(e=None):
        restore_keyboard()
        close_dialog(dlg)

    btn_close.on_click = close_dlg

    def on_record_click(e):
        nonlocal is_busy
        if is_busy:
            return
        is_busy = True
        btn_record.disabled = True
        btn_record.bgcolor = "#9ca3af"
        btn_record.content.controls[-1].value = "ĐANG THU ÂM (3.5S)..."
        status_icon.value = "🔴"
        status_text.value = "Đang ghi âm... hãy phát âm to và rõ ràng"
        status_text.color = "#dc2626"
        result_card.visible = False
        dlg.update()

        def worker():
            nonlocal is_busy
            try:
                res = verify_voice_pronunciation(word, duration=3.5, threshold=2)
                if res.get("error"):
                    status_icon.value = "!"
                    status_text.value = res["feedback"]
                    status_text.color = "#92400e"
                    return
                passed = res.get("passed", False)
                transcribed = res.get("transcribed_text", "")
                dist = res.get("distance", 0)
                feedback = res.get("feedback", "")

                status_icon.value = "✓" if passed else "✗"
                status_text.value = "Phân tích xong!"
                status_text.color = "#166534" if passed else "#991b1b"

                result_card.content = ft.Container(
                    content=ft.Column([
                        ft.Text("✓ PHÁT ÂM CHUẨN!" if passed else "✗ CHƯA CHÍNH XÁC", size=14, weight=ft.FontWeight.W_900, color="#166534" if passed else "#991b1b"),
                        ft.Text(f"AI nhận diện: \"{transcribed or '(im lặng)'}\"", size=13, weight=ft.FontWeight.W_700, color=TEXT_DARK),
                        ft.Text(feedback, size=12, color=TEXT_GRAY, italic=True),
                    ], spacing=4),
                    bgcolor=CLR_GREEN if passed else CLR_RED,
                    border=mk_border(2, "#166534" if passed else "#991b1b"),
                    padding=12,
                )
                result_card.visible = True
            except Exception as err:
                logger.error("Lỗi khi kiểm tra phát âm Flashcard: %s", err, exc_info=True)
                status_icon.value = "⚠"
                status_text.value = f"Lỗi: {err}"
                status_text.color = "#991b1b"
            finally:
                is_busy = False
                btn_record.disabled = False
                btn_record.bgcolor = TEXT_DARK
                btn_record.content.controls[-1].value = "🎙 NÓI LẠI (3.5S)"
                try:
                    dlg.update()
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    btn_record.on_click = on_record_click

    async def modal_keyboard(event):
        if dlg.open:
            await dispatch_hotkey(event, hotkeys, {"record": lambda: on_record_click(event),
                                                   "play": (lambda: on_speak(word)) if on_speak else None})

    def restore_keyboard(e=None):
        if page.on_keyboard_event is modal_keyboard:
            page.on_keyboard_event = previous_keyboard

    dlg = ft.AlertDialog(
        modal=True,
        on_dismiss=restore_keyboard,
        title=ft.Row([
            ft.Row([
                ft.Text("🎙", size=20),
                ft.Text("LUYỆN PHÁT ÂM (AI WHISPER)", size=16, weight=ft.FontWeight.W_900, color=TEXT_DARK),
            ], spacing=6),
            ft.IconButton(ft.Icons.CLOSE, on_click=close_dlg, icon_color=TEXT_DARK),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        content=ft.Column([
            ft.Container(
                content=ft.Row([
                    ft.Text(word.upper(), size=26, weight=ft.FontWeight.W_900, color=TEXT_DARK),
                    ft.Text(f"/{ipa.strip().strip('/')}/", size=15, weight=ft.FontWeight.W_600, color="#4f46e5") if ipa else ft.Container(),
                    ft.IconButton(
                        ft.Icons.VOLUME_UP_ROUNDED,
                        tooltip="Nghe phát âm chuẩn UK",
                        icon_color="#4338ca",
                        icon_size=20,
                        on_click=lambda e: on_speak(word) if on_speak else None,
                    ) if on_speak else ft.Container(),
                ], alignment=ft.MainAxisAlignment.CENTER, spacing=8),
                padding=pad(v=10),
            ),
            ft.Container(
                content=ft.Row([status_icon, status_text], alignment=ft.MainAxisAlignment.CENTER, spacing=10),
                padding=pad(v=8),
            ),
            result_card,
            ft.Container(height=16),
            ft.Row([btn_close, ft.Container(width=8), btn_record], alignment=ft.MainAxisAlignment.END),
        ], spacing=0, tight=True, width=440),
    )
    page.on_keyboard_event = modal_keyboard
    page.show_dialog(dlg)


def build_flashcard_view(
    vocab: dict,
    score: float | int = 0,
    seen: int = 0,
    on_rate: callable = None,  # callback(rating: str) -> rating in ['FORGOT', 'VAGUE', 'RECALL', 'EASY']
    on_speak: callable = None, # callback(text: str) -> phát âm từ vựng
    auto_speak_threshold: int = 3,  # score < threshold thì tự động đọc khi hiện thẻ và khi lật lần đầu
    on_next: callable = None,  # callback() -> chuyển thẻ tiếp theo
    flip_ref: dict = None,     # dict mutable để expose flip_action ra ngoài: flip_ref["flip"] = flip_action
    study_mode: str = "review",
    hotkeys: dict = None,
    on_save_meaning: callable = None,
    progress_label: str | None = None,
    next_label: str = "Bỏ qua",
) -> ft.Control:
    """
    Tạo Control hiển thị thẻ Flashcard Neubrutalism hoàn chỉnh với đầy đủ các tầng ngữ nghĩa.

    Hành vi phát âm tự động:
      - Khi score < auto_speak_threshold: tự đọc từ ngay khi thẻ hiển thị (mặt trước).
      - Khi lật thẻ: tự đọc từ **lần đầu tiên** lật trong mỗi thẻ (reset khi chuyển thẻ).
        Lật qua lật lại sau đó không tự đọc — phải bấm nút 🔊.

    Chế độ nhập nghĩa dùng nghĩa tiếng Việt đã lưu để đối chiếu câu trả lời.
    """
    word = str(vocab.get("word") or "N/A")
    pos = str(vocab.get("pos") or "noun")
    ipa = str(vocab.get("ipa_uk") or vocab.get("ipa") or "")
    short_en_definitions = {
        str(vocab.get(field) or "").strip()
        for field in ("definition_minimal_en", "definition_short_en")
    }
    def_en_detail = str(vocab.get("definition_simple_en") or "").strip()
    if not def_en_detail or def_en_detail in short_en_definitions:
        def_en_detail = str(vocab.get("definition_full_en") or "").strip()
    def_vi_detail = str(vocab.get("definition_vi") or "").strip()
    def_vi_short = (str(vocab.get("definition_vi_simple") or "").strip() or def_vi_detail
                    or next(iter(meaning_aliases(vocab.get("definition_vi_aliases"))), ""))
    hotkeys = DEFAULT_HOTKEYS if hotkeys is None else hotkeys
    practice_meaning = study_mode in ("meaning_text", "meaning_audio")
    typing_card = practice_meaning or study_mode == "spelling" or score >= 3
    groups = meaning_groups(vocab) if practice_meaning else []
    multiple_meanings = len(groups) > 1
    front_height = None if multiple_meanings else 450
    english_answer = normalize_meaning(word)
    ex_en = str(vocab.get("example_en") or "")
    ex_vi = str(vocab.get("example_vi") or "")
    contrast = str(vocab.get("contrast") or "")
    contrast_vi = str(vocab.get("contrast_vi") or "")
    nuance = str(vocab.get("nuance_en") or "")
    nuance_vi = str(vocab.get("nuance_vi") or "")
    usage = str(vocab.get("usage_distinction") or vocab.get("usage_note") or "")
    usage_vi = str(vocab.get("usage_distinction_vi") or "")
    tone = str(vocab.get("tone_en") or vocab.get("tone") or "Academic")
    score_str = f"{score:g}" if isinstance(score, (int, float)) else str(score)
    progress_label = progress_label or f"Điểm {score_str}/6 · Đã ôn {seen} lượt"

    state = {
        "flipped": False,
        # True sau khi đã tự động đọc lần đầu khi lật thẻ này; reset về False khi chuyển thẻ mới
        "flip_auto_spoken": False,
        "input_focused": False,
        "answer_input": None,
        "answer_result": "",
        "comparison_open": False,
    }

    # on_speak đặt yêu cầu phát ngay và xử lý tải âm thanh trong nền.
    def _speak(text: str):
        if on_speak and text:
            on_speak(text)

    def open_pronunciation(e):
        show_pronunciation_modal(card_container.page, word, ipa, on_speak, hotkeys)

    card_container = ft.Container(
        bgcolor=BG_WHITE,
        border=mk_border(3, TEXT_DARK),
        shadow=SHADOW_MD,
        padding=24,
        height=front_height,
    )

    action_bar = ft.Container(visible=False)

    # ── MẶT TRƯỚC: SƠ CẤP (score < 3) ─────────────────────────────────────────
    def make_front_beginner():
        return ft.Column(
            [
                ft.Container(expand=True),
                ft.Row([
                    ft.Text(word, size=40, weight=ft.FontWeight.W_900, color=TEXT_DARK),
                    ft.Text(f"({pos})", size=16, weight=ft.FontWeight.W_600, color=TEXT_GRAY) if pos else ft.Container()
                ], alignment=ft.MainAxisAlignment.CENTER, wrap=True),
                ft.Container(height=8),
                ft.Row([
                    ft.Container(
                        content=ft.Text("🇬🇧 UK", size=10, weight=ft.FontWeight.W_800, color="#4338ca"),
                        bgcolor="#e0e7ff",
                        border=mk_border(1, "#c7d2fe"),
                        padding=pad(h=6, v=2),
                        border_radius=3,
                    ),
                    ft.Text(f"/{ipa.strip().strip('/')}/", size=16, weight=ft.FontWeight.W_600, color="#4f46e5"),
                    ft.IconButton(
                        ft.Icons.VOLUME_UP_ROUNDED,
                        tooltip="Phát âm chuẩn Anh - Anh (UK)",
                        on_click=lambda e: _speak(word),
                        icon_color="#4338ca",
                        icon_size=22,
                    ) if on_speak else ft.Container(),
                    ft.IconButton(
                        ft.Icons.MIC_ROUNDED,
                        tooltip="Luyện phát âm qua Micro (AI Whisper)",
                        on_click=open_pronunciation,
                        icon_color="#059669",
                        icon_size=22,
                    ),
                ], alignment=ft.MainAxisAlignment.CENTER, spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER) if ipa else (
                    ft.Row([
                        ft.IconButton(
                            ft.Icons.VOLUME_UP_ROUNDED,
                            tooltip="Phát âm chuẩn Anh - Anh (UK)",
                            on_click=lambda e: _speak(word),
                            icon_color="#4338ca",
                            icon_size=22,
                        ) if on_speak else ft.Container(),
                        ft.IconButton(
                            ft.Icons.MIC_ROUNDED,
                            tooltip="Luyện phát âm qua Micro (AI Whisper)",
                            on_click=open_pronunciation,
                            icon_color="#059669",
                            icon_size=22,
                        ),
                    ], alignment=ft.MainAxisAlignment.CENTER, spacing=6)
                ),
                ft.Container(expand=True),
                ft.Row([
                    ft.Text("⚡ CHẠM VÀO THẺ ĐỂ LẬT NGHĨA CHI TIẾT", size=11, weight=ft.FontWeight.W_800, color=TEXT_GRAY)
                ], alignment=ft.MainAxisAlignment.CENTER),
                ft.Row([
                    ft.Text(progress_label, size=10, weight=ft.FontWeight.W_700, color=TEXT_GRAY)
                ], alignment=ft.MainAxisAlignment.START)
            ],
            spacing=0,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
        )

    # ── MẶT TRƯỚC: NHẬP TỪ HOẶC NHẬP NGHĨA ──────────────────────────────────
    def make_front_active():
        label = "Nghĩa tiếng Việt" if practice_meaning else "Từ tiếng Anh"
        inputs = [ft.TextField(
            label=f"Nghĩa {index}" if multiple_meanings else label,
            border_color=TEXT_DARK,
            border_width=3,
            border_radius=0,
            width=220 if multiple_meanings else 320,
            text_align=ft.TextAlign.CENTER,
            text_style=ft.TextStyle(size=20, weight=ft.FontWeight.W_900, color=TEXT_DARK),
            hint_style=ft.TextStyle(size=16, color="#9ca3af"),
        ) for index in range(1, max(len(groups), 1) + 1)]
        input_field = inputs[0]
        state["answer_input"] = input_field

        async def focus_answer():
            await next((field for field in inputs if not (field.value or "").strip()), input_field).focus()

        def mark_focus(field, focused):
            if state["answer_input"] is input_field:
                if focused:
                    state["input_focused"] = field
                elif state["input_focused"] is field:
                    state["input_focused"] = False

        for field in inputs:
            field.on_focus = lambda e, target=field: mark_focus(target, True)
            field.on_blur = lambda e, target=field: mark_focus(target, False)
        state["focus_answer"] = focus_answer
        feedback_txt = ft.Text("", color="#991b1b", weight=ft.FontWeight.W_800, size=13,
                               text_align=ft.TextAlign.CENTER)

        def accept_answer(message):
            state["answer_result"] = message
            flip_action()

        def reveal_answer(e=None):
            if not state["flipped"] and not state["comparison_open"] and state["answer_input"] is input_field:
                state["answer_result"] = ""
                flip_action()

        reveal_btn = nb_button(
            "Xem đáp án",
            icon="👁",
            bgcolor="#fef2f2",
            color="#991b1b",
            on_click=reveal_answer
        )

        def submitted_values():
            return [(field.value or "").strip() for field in inputs]

        def comparison_candidate(values, normalized):
            if not groups or (multiple_meanings and (not all(normalized) or len(set(normalized)) != len(normalized))):
                return ""
            known = {answer for group in groups for answer in group.answers}
            return next((value for value, answer in zip(values, normalized)
                         if answer and answer != english_answer and answer not in known), "")

        def compare_meaning(e):
            if state["flipped"] or state["comparison_open"] or state["answer_input"] is not input_field:
                return
            values = submitted_values()
            normalized = [normalize_meaning(value) for value in values]
            matches = match_meaning_groups(normalized, groups)
            remaining = [index for index in range(len(groups)) if index not in matches]
            answer = comparison_candidate(values, normalized)
            if not answer or not remaining:
                return
            page = card_container.page
            error = ft.Text("", color="#991b1b")
            choices = ft.RadioGroup(value=str(remaining[0]), content=ft.Column([
                ft.Radio(value=str(index), label=groups[index].label) for index in remaining
            ], tight=True)) if multiple_meanings else None

            def dismiss(e=None):
                state["comparison_open"] = False

            def cancel_comparison(e):
                dismiss()
                close_dialog(dialog)

            def save_meaning(e):
                if not state["comparison_open"] or state["answer_input"] is not input_field:
                    return
                try:
                    group = groups[int(choices.value)] if choices else groups[0]
                    if multiple_meanings:
                        on_save_meaning(answer, group.label)
                    else:
                        on_save_meaning(answer)
                except Exception:
                    logger.exception("Không thể lưu cách dịch của %s.", word)
                    error.value = "Chưa lưu được cách dịch. Hãy thử lại."
                    error.update()
                    return
                group.answers.add(normalize_meaning(answer))
                dismiss()
                close_dialog(dialog)
                on_submit(saved=True)

            reference = [def_vi_short]
            if def_vi_detail and def_vi_detail != def_vi_short:
                reference.append(def_vi_detail)
            dialog = ft.AlertDialog(
                title=ft.Text(f"Đối chiếu cách dịch · {word}"),
                content=ft.Column([
                    ft.Text("Bạn nhập", weight=ft.FontWeight.W_700),
                    ft.Text(answer),
                    ft.Text("Nghĩa đã lưu", weight=ft.FontWeight.W_700),
                    *([choices] if choices else [ft.Text(text) for text in reference if text]),
                    ft.Text("Nếu hai cách dịch tương đương, hãy lưu để chấp nhận ở lần ôn sau."),
                    error,
                ], tight=True, width=400),
                actions=[
                    ft.TextButton("Thử lại", on_click=cancel_comparison),
                    ft.TextButton("Chấp nhận và lưu", on_click=save_meaning),
                ],
                modal=True, scrollable=True, on_dismiss=dismiss,
            )
            state["comparison_open"] = True
            page.show_dialog(dialog)

        compare_btn = nb_button("Đối chiếu cách dịch", on_click=compare_meaning, bgcolor=CLR_YELLOW)
        compare_btn.visible = False

        def on_submit(e=None, *, saved=False):
            if state["flipped"] or state["comparison_open"] or state["answer_input"] is not input_field:
                return
            values = submitted_values()
            value = values[0]
            compare_btn.visible = False
            if practice_meaning:
                normalized = [normalize_meaning(value) for value in values]
                matches = match_meaning_groups(normalized, groups)
                correct = bool(groups) and len(matches) == len(groups)
            else:
                correct = " ".join(value.casefold().split()) == " ".join(word.casefold().split())
            if correct:
                accept_answer("✓ Đã lưu cách dịch này." if saved else "✓ Chính xác!")
                return
            if not any(values):
                feedback_txt.value = "Hãy nhập câu trả lời."
            elif practice_meaning:
                matched_fields = set(matches.values())
                for index, field in enumerate(inputs):
                    field.bgcolor = CLR_GREEN if index in matched_fields else CLR_YELLOW
                if multiple_meanings and not all(normalized):
                    feedback_txt.value = f"Hãy điền đủ {len(groups)} nghĩa."
                elif multiple_meanings and len(set(normalized)) != len(normalized):
                    feedback_txt.value = "Hãy nhập một nghĩa khác nhau ở mỗi ô."
                elif english_answer in normalized and any(
                    answer == english_answer and index not in matched_fields for index, answer in enumerate(normalized)
                ):
                    feedback_txt.value = "Bạn đã gõ đúng từ tiếng Anh. Hãy nhập nghĩa tiếng Việt của từ này."
                else:
                    compare_btn.visible = bool(on_save_meaning and comparison_candidate(values, normalized))
                    if multiple_meanings:
                        feedback_txt.value = f"Đã khớp {len(matches)}/{len(groups)} nghĩa. Hãy kiểm tra các ô còn lại."
                    else:
                        feedback_txt.value = "Chưa có cách dịch này trong đáp án đã lưu. Bạn có thể thử lại."
            else:
                input_field.bgcolor = CLR_RED
                feedback_txt.value = "Từ tiếng Anh chưa khớp. Bạn có thể thử lại hoặc xem đáp án."
            try:
                for field in inputs:
                    field.update()
                feedback_txt.update()
                if practice_meaning:
                    compare_btn.update()
            except RuntimeError:
                pass

        if flip_ref is None and "Enter" in hotkeys.get("submit", ()):
            for field in inputs:
                field.on_submit = on_submit
        state["submit_answer"] = on_submit
        state["reveal_answer"] = reveal_answer

        if practice_meaning:
            title = "Nghe từ rồi nhập nghĩa tiếng Việt" if study_mode == "meaning_audio" else "Nhập nghĩa tiếng Việt"
            prompt = [ft.Text(title, size=17, weight=ft.FontWeight.W_800, color=TEXT_DARK)]
            if study_mode == "meaning_text":
                prompt.append(ft.Text(word, size=40, weight=ft.FontWeight.W_900, color=TEXT_DARK))
            prompt.append(nb_button("Nghe phát âm", on_click=lambda e: _speak(word)))
            if multiple_meanings:
                prompt.append(ft.Text(f"Nhập {len(groups)} nghĩa, mỗi ô một nghĩa. Thứ tự tùy bạn.", size=13, color=TEXT_GRAY))
        else:
            prompt = [ft.Row([
                nb_button("Nghe phát âm (UK)", icon="🔊", on_click=lambda e: _speak(word), width=180),
                nb_button("Luyện nói (AI)", icon="🎙", on_click=open_pronunciation, width=180),
            ], alignment=ft.MainAxisAlignment.CENTER, wrap=True)]
            if def_vi_short:
                prompt.append(ft.Text(f"Gợi ý: {def_vi_short}", size=14, color=TEXT_GRAY,
                                      italic=True, text_align=ft.TextAlign.CENTER))

        return ft.Column(
            [
                *([] if multiple_meanings else [ft.Container(expand=True)]),
                *prompt,
                ft.Row(inputs, alignment=ft.MainAxisAlignment.CENTER, wrap=True) if multiple_meanings else input_field,
                feedback_txt,
                ft.Row([
                    nb_button("Nộp bài", on_click=on_submit, bgcolor=TEXT_DARK, color=TEXT_WHITE),
                    *([compare_btn] if practice_meaning else []), reveal_btn,
                ], alignment=ft.MainAxisAlignment.CENTER, wrap=True),
                *([] if multiple_meanings else [ft.Container(expand=True)]),
                ft.Row([
                    ft.Text(progress_label, size=10, weight=ft.FontWeight.W_700, color=TEXT_GRAY)
                ], alignment=ft.MainAxisAlignment.START)
            ],
            spacing=10,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
        )

    # ── MẶT SAU: CHI TIẾT ĐẦY ĐỦ RANH GIỚI NGỮ NGHĨA ─────────────────────────
    def make_back():
        # Toggle reveal VN dịch nghĩa của ví dụ
        reveal_vn_btn = ft.Container(
            content=ft.Row([
                ft.Text("👁  DỊCH VÍ DỤ", size=10, weight=ft.FontWeight.W_800, color=TEXT_GRAY)
            ], alignment=ft.MainAxisAlignment.CENTER),
            bgcolor=BG_WHITE,
            border=mk_border(1, TEXT_DARK),
            padding=pad(h=8, v=4),
            on_click=lambda e: toggle_reveal_vn(),
            width=120,
            ink=True
        )
        vn_trans_col = ft.Column([
            ft.Text(f"↳ {ex_vi}", size=13, color="#166534", italic=True, weight=ft.FontWeight.W_600),
        ], visible=False)

        def toggle_reveal_vn():
            vn_trans_col.visible = not vn_trans_col.visible
            reveal_vn_btn.content.controls[0].value = "👁  ẨN DỊCH" if vn_trans_col.visible else "👁  DỊCH VÍ DỤ"
            try:
                reveal_vn_btn.update()
                vn_trans_col.update()
            except Exception:
                pass

        # Semantic Boundary Box (Nuance, Contrast, Usage Distinction)
        semantic_details = []

        if nuance or nuance_vi:
            semantic_details.append(
                ft.Container(
                    content=ft.Column([
                        ft.Text("🎨 SẮC THÁI & HÀM Ý (NUANCE):", size=11, weight=ft.FontWeight.W_800, color="#1e1b4b"),
                        ft.Text(nuance, size=12, color=TEXT_DARK, weight=ft.FontWeight.W_500) if nuance else ft.Container(),
                        ft.Text(f"↳ {nuance_vi}", size=12, color="#4338ca", italic=True) if nuance_vi else ft.Container(),
                    ], spacing=3),
                    bgcolor="#e0e7ff",
                    border=mk_border(1, "#6366f1"),
                    padding=10,
                )
            )

        if contrast or contrast_vi:
            semantic_details.append(
                ft.Container(
                    content=ft.Column([
                        ft.Text("⚖️ PHÂN BIỆT RANH GIỚI TỪ ĐỒNG NGHĨA (CONTRAST):", size=11, weight=ft.FontWeight.W_800, color="#701a75"),
                        ft.Text(contrast, size=12, color=TEXT_DARK, weight=ft.FontWeight.W_500) if contrast else ft.Container(),
                        ft.Text(f"↳ {contrast_vi}", size=12, color="#86198f", italic=True) if contrast_vi else ft.Container(),
                    ], spacing=3),
                    bgcolor="#fae8ff",
                    border=mk_border(1, "#d946ef"),
                    padding=10,
                )
            )

        if usage or usage_vi:
            semantic_details.append(
                ft.Container(
                    content=ft.Column([
                        ft.Text("🚫 GIỚI HẠN & TRƯỜNG HỢP KHÔNG NÊN DÙNG (USAGE DISTINCTION):", size=11, weight=ft.FontWeight.W_800, color="#78350f"),
                        ft.Text(usage, size=12, color=TEXT_DARK, weight=ft.FontWeight.W_500) if usage else ft.Container(),
                        ft.Text(f"↳ {usage_vi}", size=12, color="#92400e", italic=True) if usage_vi else ft.Container(),
                    ], spacing=3),
                    bgcolor="#fef3c7",
                    border=mk_border(1, "#f59e0b"),
                    padding=10,
                )
            )

        read_more_box = ft.Container(
            content=ft.Column(semantic_details, spacing=8),
            visible=False,
            padding=pad(top=8),
        )

        read_more_btn = ft.Container(
            content=ft.Row([
                ft.Text("📖  CHI TIẾT RANH GIỚI NGỮ NGHĨA (ĐỌC THÊM) ➔", size=12, weight=ft.FontWeight.W_800, color="#3730a3")
            ]),
            on_click=lambda e: toggle_read_more(),
            ink=True
        )

        def toggle_read_more():
            read_more_box.visible = not read_more_box.visible
            read_more_btn.content.controls[0].value = "📖  ẨN CHI TIẾT ⮎" if read_more_box.visible else "📖  CHI TIẾT RANH GIỚI NGỮ NGHĨA (ĐỌC THÊM) ➔"
            try:
                read_more_btn.update()
                read_more_box.update()
            except Exception:
                pass

        meanings = []
        if def_vi_short:
            meanings.append(ft.Container(
                content=ft.Text(f"Nghĩa VN: {def_vi_short}", size=13, weight=ft.FontWeight.W_800, color="#14532d"),
                bgcolor=CLR_GREEN,
                border=mk_border(1, TEXT_DARK),
                padding=pad(h=12, v=6),
                shadow=SHADOW_SM,
            ))
        if def_vi_detail and def_vi_detail != def_vi_short:
            meanings.append(ft.Text(def_vi_detail, size=13, color=TEXT_GRAY, italic=True))
        displayed = {normalize_meaning(def_vi_short), normalize_meaning(def_vi_detail)}
        aliases = [alias for alias in meaning_aliases(vocab.get("definition_vi_aliases"))
                   if normalize_meaning(alias) not in displayed]
        if aliases:
            meanings.append(ft.Text(f"Cách dịch khác · {' / '.join(aliases)}", size=13, color=TEXT_GRAY))
        if def_en_detail and def_en_detail not in short_en_definitions:
            meanings.append(ft.Text(def_en_detail, size=13, color=TEXT_GRAY, italic=True))

        # Tone badge
        tone_badge = ft.Container(
            content=ft.Text((tone or "").upper(), size=9, weight=ft.FontWeight.W_800, color=TEXT_WHITE),
            bgcolor="#312e81",
            padding=pad(h=8, v=4),
            border=mk_border(1, TEXT_DARK),
        ) if tone else ft.Container()

        clean_ipa = f"/{ipa.strip().strip('/')}/".strip() if ipa and ipa.strip().strip('/') else ""

        return ft.Column(
            [
                # Word Header Row
                ft.Row([
                    ft.Text((word or "").upper(), size=28, weight=ft.FontWeight.W_900, color=TEXT_DARK),
                    ft.Text(f"({pos})", size=14, weight=ft.FontWeight.W_700, color=TEXT_GRAY, italic=True) if pos else ft.Container(),
                    ft.Container(
                        content=ft.Row([
                            ft.Container(
                                content=ft.Text("🇬🇧 UK", size=10, weight=ft.FontWeight.W_800, color="#4338ca"),
                                bgcolor="#e0e7ff",
                                border=mk_border(1, "#c7d2fe"),
                                padding=pad(h=5, v=2),
                                border_radius=3,
                            ),
                            ft.Text(clean_ipa, size=14, color="#4338ca", weight=ft.FontWeight.W_700) if clean_ipa else ft.Container(),
                            ft.IconButton(
                                ft.Icons.VOLUME_UP_ROUNDED,
                                tooltip="Phát âm chuẩn Anh - Anh (UK)",
                                on_click=lambda e: _speak(word),
                                icon_color="#4338ca",
                                icon_size=22
                            ),
                            ft.IconButton(
                                ft.Icons.MIC_ROUNDED,
                                tooltip="Luyện phát âm qua Micro (AI Whisper)",
                                on_click=open_pronunciation,
                                icon_color="#059669",
                                icon_size=22
                            ),
                        ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)
                    ) if on_speak or clean_ipa else ft.Container(),
                    ft.Container(expand=True),
                    tone_badge,
                ], alignment=ft.MainAxisAlignment.START, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Container(height=8),

                ft.Text(state["answer_result"], size=12, color="#166534", weight=ft.FontWeight.W_700,
                        visible=bool(state["answer_result"])),
                ft.Column(meanings, spacing=8),
                ft.Container(height=16),

                # Narrative Story Example
                ft.Container(
                    content=ft.Column([
                        ft.Text("❝ VÍ DỤ TRONG THẾ GIỚI CÂU CHUYỆN", size=10, weight=ft.FontWeight.W_800, color=TEXT_GRAY),
                        ft.Text(f'"{ex_en}"', size=14, italic=True, weight=ft.FontWeight.W_500, color=TEXT_DARK),
                        ft.Row([reveal_vn_btn, vn_trans_col], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ], spacing=8),
                    border=ft.Border(left=ft.BorderSide(4, TEXT_DARK)),
                    padding=pad(left=14, v=4),
                ),
                ft.Container(height=16),

                # Semantic Boundary Expansion
                read_more_btn if semantic_details else ft.Container(),
                read_more_box,
                ft.Container(height=16),

                # Stats bar
                ft.Row([
                    ft.Text(progress_label, size=10, weight=ft.FontWeight.W_800, color=TEXT_GRAY)
                ], alignment=ft.MainAxisAlignment.START)
            ],
            spacing=0,
        )

    # ── LOGIC TIẾP THEO & ĐÁNH GIÁ ──────────────────────────────────────────
    def handle_next():
        if on_next:
            on_next()

    def rate(rating):
        if state["flipped"] and on_rate:
            on_rate(rating)

    # ── LOGIC LẬT THẺ ────────────────────────────────────────────────────────
    def flip_action():
        state["flipped"] = not state["flipped"]
        state["input_focused"] = False
        card_container.height = None if state["flipped"] else front_height
        if state["flipped"]:
            card_container.content = make_back()
            action_bar.visible = True
            # Tự đọc lần đầu khi lật sang mặt sau (bất kể score)
            if not state["flip_auto_spoken"]:
                state["flip_auto_spoken"] = True
                _speak(word)
        else:
            card_container.content = make_front_active() if typing_card else make_front_beginner()
            action_bar.visible = False
        update_kbd_hint()
        try:
            card_container.update()
            action_bar.update()
        except Exception:
            pass

    # Expose flip_action ra ngoài qua flip_ref (dùng cho keyboard handler ở main.py)
    if flip_ref is not None:
        flip_ref["flip"] = flip_action
        flip_ref["is_flipped"] = lambda: state["flipped"]
        flip_ref["can_flip_space"] = lambda: (not typing_card or state["flipped"])
        flip_ref["on_next"] = handle_next

    def on_card_click(e):
        if typing_card and not state["flipped"]:
            return
        flip_action()

    card_container.on_click = on_card_click
    card_container.content = make_front_active() if typing_card else make_front_beginner()

    def compact_button(label, on_click, bgcolor=BG_WHITE):
        button = nb_button(label, on_click=on_click, bgcolor=bgcolor, text_size=12)
        button.content.tight = True
        button.height = 50
        button.padding = pad(h=14, v=9)
        return button

    rating_buttons = [
        compact_button("Quên hẳn", lambda e: rate("FORGOT"), CLR_RED),
        compact_button("Mơ hồ", lambda e: rate("VAGUE"), CLR_YELLOW),
        compact_button("Nhớ được", lambda e: rate("RECALL"), CLR_BLUE),
        compact_button("Quá dễ", lambda e: rate("EASY"), CLR_GREEN),
    ]
    next_btn = compact_button(next_label, lambda e: handle_next())
    next_btn.visible = on_next is not None
    action_bar.content = ft.Row(
        [*(rating_buttons if on_rate else []), next_btn],
        spacing=8,
        alignment=ft.MainAxisAlignment.CENTER,
        scroll=ft.ScrollMode.AUTO,
    )

    kbd_hint = ft.Text(size=11, color=TEXT_GRAY, text_align=ft.TextAlign.CENTER)

    async def on_keyboard(event):
        if state["comparison_open"]:
            return
        actions = {"play": lambda: _speak(word)}
        if state["flipped"]:
            actions.update(flip=flip_action, next=handle_next)
            if on_rate:
                actions.update({rating: lambda r=rating: rate(r) for rating in RATINGS})
        elif typing_card:
            actions.update(focus_answer=state["focus_answer"], submit=state["submit_answer"],
                           show_answer=state["reveal_answer"])
        else:
            actions["flip"] = flip_action
        await dispatch_hotkey(event, hotkeys, actions, typing=state["input_focused"] and not state["flipped"])

    if flip_ref is not None:
        flip_ref["on_key"] = on_keyboard

    def update_kbd_hint():
        if state["flipped"]:
            hints = {"flip": "lật lại", "next": next_label.lower()}
        elif typing_card:
            hints = {"focus_answer": "nhập đáp án", "submit": "nộp bài", "show_answer": "xem đáp án"}
        else:
            hints = {"flip": "lật thẻ"}
        hints["play"] = "nghe phát âm"
        kbd_hint.value = "  ·  ".join(f"{keys} {label}" for action, label in hints.items()
                                     if (keys := hotkey_hint(hotkeys, action)))
        kbd_hint.visible = bool(kbd_hint.value)
        try:
            if kbd_hint.page:
                kbd_hint.update()
        except Exception:
            pass

    update_kbd_hint()

    if study_mode in ("meaning_audio", "spelling") or (study_mode == "review" and score < auto_speak_threshold):
        _speak(word)

    return ft.Column(
        [card_container, ft.Container(height=16), action_bar, ft.Container(height=8), kbd_hint],
        spacing=0,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )
