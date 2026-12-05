"""Regression checks that do not need a microphone, downloaded model or API key."""
import asyncio
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import flet as ft
from components.quiz_renderer import build_quiz_view
from components.flashcard import build_flashcard_view, show_pronunciation_modal
from components.theme import TEXT_GRAY
from flashcard_reviews import record_practice, load_lesson_reviews

import audio_processor as audio
import database
import ingestion
import main
from lesson_pipeline import _fill, _normalize_flashcard, _normalize_question
from vietnamese_meanings import match_meaning_groups, meaning_groups


class LessonImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        db_patch = patch.object(database, "DB_PATH", Path(self.temp.name) / "test.db")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        database.init_db()

    def test_bracketed_words_keep_the_commas_in_their_meanings(self):
        words = ingestion.parse_vocab_input("run, jump\r\n[Pure]\r\nTrong sạch, Tinh khiết\r\n[Light]\r\nNhẹ, Ánh sáng")
        self.assertEqual(words, [
            {"word": "run"}, {"word": "jump"},
            {"word": "Pure", "definition_vi_simple": "Trong sạch, Tinh khiết"},
            {"word": "Light", "definition_vi_simple": "Nhẹ, Ánh sáng"},
        ])
        result = ingestion.load_lesson_from_dict({"title": "Test", "vocab": words})
        self.assertTrue(result["success"], result)
        vocab = database.export_lesson_to_dict(result["lesson_id"])["vocab"][2]
        self.assertEqual(vocab["definition_vi_simple"], "Trong sạch, Tinh khiết")

    def test_ai_keeps_supplied_meanings_and_repairs_a_generated_array(self):
        ai = {"flashcard": {"definition_vi_simple": ["Trong sạch", "Tinh khiết"]}}
        self.assertEqual(_normalize_flashcard({"word": "pure"}, ai)["definition_vi_simple"], "Trong sạch, Tinh khiết")
        supplied = {"word": "pure", "definition_vi_simple": "Tinh khiết, Trong sạch / Liêm khiết"}
        self.assertEqual(_normalize_flashcard(supplied, ai)["definition_vi_simple"], supplied["definition_vi_simple"])

    def test_scoped_alternative_survives_storage_and_matches_only_its_group(self):
        vid = database.upsert_vocab({"word": "pure", "definition_vi_simple": "Trong sạch, Tinh khiết"})
        main.save_flashcard_meaning(database.get_vocab_by_id(vid), "thuần khiết", "Tinh khiết")
        groups = meaning_groups(database.get_vocab_by_id(vid))
        self.assertEqual(match_meaning_groups(["thuần khiết", "trong sạch"], groups), {0: 1, 1: 0})
        self.assertEqual(len(match_meaning_groups(["thuần khiết", "tinh khiết"], groups)), 1)

    def test_invalid_json_structures_do_not_write_or_raise(self):
        for payload in (
            {"title": "Test", "vocab": None},
            {"title": "Test", "vocab": "hello"},
            {"title": "Test", "vocab": [None]},
            {"title": "Test", "vocab": ["hello"]},
            {"title": "Test", "vocab": [{"word": 123}]},
            {"title": "Test", "vocab": [{"word": "  "}]},
            {"title": 123, "vocab": []},
            {"title": "  ", "vocab": []},
            {"title": "Test", "questions": {}},
            {"title": "Test", "questions": [None]},
            {"title": "Test", "flashcards": "invalid"},
        ):
            with self.subTest(payload=payload):
                result = ingestion.load_lesson_from_dict(payload)
                self.assertFalse(result["success"])
                self.assertTrue(result["errors"])
        self.assertEqual(database.get_total_lesson_count(), 0)
        self.assertEqual(database.get_total_vocab_count(), 0)

    def test_duplicate_words_only_appear_once_in_lesson(self):
        result = ingestion.load_lesson_from_dict({
            "title": "Test", "vocab": [{"word": "Hello"}, {"word": "hello"}],
        })
        self.assertTrue(result["success"], result)
        self.assertEqual(len(json.loads(database.get_lesson_by_id(result["lesson_id"])["vocab_ids"])), 1)
        self.assertEqual(database.get_total_vocab_count(), 1)

    def test_edit_removes_only_detached_vocab_and_its_lesson_progress(self):
        standalone = database.upsert_vocab({"word": "standalone"})
        first = ingestion.load_lesson_from_dict({"title": "First", "vocab": [
            {"word": "shared"}, {"word": "only here"},
        ]})["lesson_id"]
        second = ingestion.load_lesson_from_dict({"title": "Second", "vocab": [{"word": "shared"}]})["lesson_id"]
        shared, single = json.loads(database.get_lesson_by_id(first)["vocab_ids"])
        record_practice(first, shared, "first-practice", "RECALL", "recognition")
        record_practice(second, shared, "second-practice", "EASY", "recognition")

        database.update_lesson(first, "First", "", [])

        self.assertEqual(load_lesson_reviews(first), {})
        self.assertEqual(load_lesson_reviews(second)[shared].seen, 1)
        self.assertIsNone(database.get_vocab_by_id(single))
        self.assertIsNotNone(database.get_vocab_by_id(standalone))
        database.update_lesson(first, "First", "", [str(shared), shared])
        self.assertEqual(json.loads(database.get_lesson_by_id(first)["vocab_ids"]), [shared])
        self.assertEqual(load_lesson_reviews(first)[shared].seen, 0)

    def test_edit_with_unknown_vocab_rolls_back_the_entire_change(self):
        lesson = ingestion.load_lesson_from_dict({"title": "Original", "vocab": [{"word": "rain"}]})["lesson_id"]
        before = database.get_lesson_by_id(lesson)
        with self.assertRaises(sqlite3.IntegrityError):
            database.update_lesson(lesson, "Invalid", "Updated story", "[999]")
        self.assertEqual(database.get_lesson_by_id(lesson), before)
        self.assertEqual(len(load_lesson_reviews(lesson)), 1)

    def test_vocabulary_list_opens_for_entries_without_optional_fields(self):
        ingestion.load_lesson_from_dict({"title": "New", "vocab": [{"word": "rain"}]})
        page = Mock()
        main.show_vocab_list_dialog(page)
        dialog = page.show_dialog.call_args.args[0]
        self.assertIsInstance(dialog, ft.AlertDialog)

    def test_sample_import_export(self):
        sample = Path(__file__).resolve().parents[1] / "lessons/example_lesson.json"
        result = ingestion.load_lesson_from_json(sample)
        self.assertTrue(result["success"], result)
        exported = database.export_lesson_to_dict(result["lesson_id"])
        self.assertEqual(exported["title"], "The Last Forest")
        self.assertEqual(len(exported["vocab"]), 3)

    def test_vietnamese_definitions_survive_generation_and_import(self):
        card = _normalize_flashcard({"word": "pump"}, {"flashcard": {
            "definition_vi_simple": "máy bơm",
            "definition_vi": "Thiết bị dùng để di chuyển chất lỏng.",
            "definition_vi_aliases": ["bơm chất lỏng", " Bơm chất lỏng! "],
        }})
        result = ingestion.load_lesson_from_dict({"title": "Test", "vocab": [card]})
        self.assertTrue(result["success"], result)

        update = ingestion.load_lesson_from_dict({"title": "Update", "vocab": [{
            "word": "pump", "definition_vi_simple": "bơm",
        }]})
        self.assertTrue(update["success"], update)
        exported = database.export_lesson_to_dict(result["lesson_id"])["vocab"][0]
        self.assertEqual(exported["definition_vi_simple"], "bơm")
        self.assertEqual(exported["definition_vi"], "Thiết bị dùng để di chuyển chất lỏng.")
        self.assertEqual(exported["definition_vi_aliases"], ["bơm chất lỏng"])

    def test_migrates_existing_words_and_persists_learner_aliases_on_reimport(self):
        with closing(database.get_connection()) as conn, conn:
            conn.execute("ALTER TABLE Vocab DROP COLUMN definition_vi_aliases")
            vid = conn.execute("INSERT INTO Vocab (word, definition_vi_simple) VALUES (?, ?)",
                               ("binge-watch", "xem liền nhiều tập phim")).lastrowid
        database.init_db()
        database.add_vocab_meaning_alias(vid, "cày phim")
        database.add_vocab_meaning_alias(vid, "Cày phim!")
        lesson = ingestion.load_lesson_from_dict({"title": "Test", "vocab": [{
            "word": "binge-watch", "definition_vi_aliases": ["xem phim liền tù tì"],
        }]})
        self.assertTrue(lesson["success"], lesson)
        exported = database.export_lesson_to_dict(lesson["lesson_id"])
        self.assertEqual(exported["vocab"][0]["definition_vi_aliases"], ["cày phim", "xem phim liền tù tì"])
        self.assertEqual(exported["vocab"][0]["definition_vi_simple"], "xem liền nhiều tập phim")

    def test_random_meaning_practice_samples_only_words_with_vietnamese_meanings(self):
        database.upsert_vocab({"word": "blank", "definition_vi_simple": "   "})
        database.upsert_vocab({"word": "pump", "definition_vi_simple": "máy bơm"})
        database.upsert_vocab({"word": "sky", "definition_vi": "bầu trời"})
        self.assertEqual(database.get_total_vocab_count(require_vietnamese=True), 2)
        self.assertEqual({word["word"] for word in database.get_random_vocab(3, require_vietnamese=True)}, {"pump", "sky"})


class FlashcardDefinitionTests(unittest.TestCase):
    def visible_text(self, control):
        if not control.visible:
            return
        if isinstance(control, ft.Text):
            yield control
        content = getattr(control, "content", None)
        if isinstance(content, ft.Control):
            yield from self.visible_text(content)
        for child in getattr(control, "controls", []):
            yield from self.visible_text(child)

    def test_english_definitions_are_hidden_before_flip(self):
        vocab = {
            "word": "pump", "definition_vi_simple": "máy bơm",
            "definition_minimal_en": "A mechanical device moving fluids.",
            "definition_simple_en": "A device that moves fluids by applying pressure.",
        }
        for score in (0, 2.9, 3, 5):
            with self.subTest(score=score):
                view = build_flashcard_view(vocab, score=score, auto_speak_threshold=0)
                texts = [text.value for text in self.visible_text(view)]
                self.assertNotIn(vocab["definition_minimal_en"], "\n".join(texts))
                self.assertNotIn(vocab["definition_simple_en"], "\n".join(texts))
                self.assertEqual("Gợi ý: máy bơm" in texts, score >= 3)

    def test_back_shows_short_vietnamese_meaning_above_details(self):
        vocab = {
            "word": "pump", "definition_vi_simple": "máy bơm",
            "definition_vi": "Thiết bị dùng để di chuyển chất lỏng.",
            "definition_minimal_en": "A mechanical device moving fluids.",
            "definition_simple_en": "A device that moves fluids by applying pressure.",
        }
        flip = {}
        view = build_flashcard_view(vocab, score=3, flip_ref=flip)
        answer = next(control for control in view.controls[0].content.controls if isinstance(control, ft.TextField))
        answer.value = "pump"
        asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
        self.assertTrue(flip["is_flipped"]())
        texts = {text.value: text for text in self.visible_text(view)}
        self.assertNotIn(vocab["definition_minimal_en"], "\n".join(texts))
        order = list(texts)
        self.assertLess(order.index("Nghĩa VN: máy bơm"), order.index(vocab["definition_vi"]))
        self.assertLess(order.index(vocab["definition_vi"]), order.index(vocab["definition_simple_en"]))
        for detail in (vocab["definition_vi"], vocab["definition_simple_en"]):
            self.assertTrue(texts[detail].italic)
            self.assertEqual(texts[detail].color, TEXT_GRAY)

    def test_legacy_card_shows_one_vietnamese_meaning_and_omits_duplicated_english_summary(self):
        vocab = {
            "word": "pump", "definition_vi": "máy bơm",
            "definition_short_en": "A mechanical device moving fluids.",
            "definition_simple_en": "A mechanical device moving fluids.",
        }
        flip = {}
        view = build_flashcard_view(vocab, score=3, flip_ref=flip)
        self.assertIn("Gợi ý: máy bơm", [text.value for text in self.visible_text(view)])
        flip["flip"]()
        texts = [text.value for text in self.visible_text(view)]
        self.assertEqual([text for text in texts if "máy bơm" in text], ["Nghĩa VN: máy bơm"])
        self.assertNotIn(vocab["definition_short_en"], "\n".join(texts))

    def test_meaning_card_accepts_stored_variant_and_preserves_vietnamese_accents(self):
        vocab = {"word": "pump", "definition_vi_simple": "máy bơm / bơm",
                 "definition_vi": "Thiết bị đưa chất lỏng đi."}
        flip = {}
        view = build_flashcard_view(vocab, study_mode="meaning_text", flip_ref=flip)
        texts = [text.value for text in self.visible_text(view)]
        self.assertIn("pump", texts)
        self.assertNotIn(vocab["definition_vi_simple"], texts)
        answer = next(c for c in view.controls[0].content.controls if isinstance(c, ft.TextField))
        answer.value = "may bom"
        asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
        self.assertFalse(flip["is_flipped"]())
        answer.value = " MA\u0301Y   BƠM! "
        asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
        self.assertTrue(flip["is_flipped"]())
        self.assertIn("✓ Chính xác!", [text.value for text in self.visible_text(view)])

    def test_listening_card_hides_word_and_numpad_five_focuses_answer(self):
        flip, speak = {}, Mock()
        view = build_flashcard_view({"word": "pump", "definition_vi_simple": "máy bơm"},
                                    score=4, study_mode="meaning_audio", on_speak=speak, flip_ref=flip)
        speak.assert_called_once_with("pump")
        self.assertNotIn("pump", [text.value for text in self.visible_text(view)])
        with patch.object(ft.TextField, "focus", new_callable=AsyncMock) as focus:
            asyncio.run(flip["on_key"](SimpleNamespace(key="Numpad 5")))
        focus.assert_awaited_once()

    def test_both_meaning_modes_accept_an_alternative_translation(self):
        vocab = {
            "word": "binge-watch",
            "definition_vi_simple": "xem liền nhiều tập phim",
            "definition_vi_aliases": "xem phim liền tù tì\ncày phim",
        }
        for mode in ("meaning_text", "meaning_audio"):
            with self.subTest(mode=mode):
                flip = {}
                scored = Mock()
                view = build_flashcard_view(vocab, study_mode=mode, flip_ref=flip, on_rate=scored)
                self.assertNotIn("cày phim", "\n".join(t.value or "" for t in self.visible_text(view)))
                answer = next(c for c in view.controls[0].content.controls if isinstance(c, ft.TextField))
                answer.value = "Cày phim!"
                asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
                self.assertTrue(flip["is_flipped"]())
                scored.assert_not_called()
                asyncio.run(flip["on_key"](SimpleNamespace(key="Numpad 3")))
                scored.assert_called_once_with("RECALL")

    def test_multiple_meanings_have_distinct_boxes_and_accept_reverse_order(self):
        vocab = {
            "word": "pure",
            "definition_vi_simple": "Trong sạch / Liêm khiết (phẩm chất, đạo đức), Tinh khiết",
        }
        for mode in ("meaning_text", "meaning_audio"):
            with self.subTest(mode=mode):
                flip = {}
                view = build_flashcard_view(vocab, study_mode=mode, flip_ref=flip)
                row = next(c for c in view.controls[0].content.controls if isinstance(c, ft.Row)
                           and c.controls and all(isinstance(child, ft.TextField) for child in c.controls))
                first, second = row.controls
                self.assertEqual([first.label, second.label], ["Nghĩa 1", "Nghĩa 2"])
                self.assertNotIn("Tinh khiết", "\n".join(t.value or "" for t in self.visible_text(view)))
                first.value = "Tinh khiết"
                asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
                self.assertFalse(flip["is_flipped"]())
                first.value = second.value = "Tinh khiết"
                asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
                self.assertFalse(flip["is_flipped"]())
                second.value = "liêm khiết"
                asyncio.run(flip["on_key"](SimpleNamespace(key="Enter")))
                self.assertTrue(flip["is_flipped"]())

    def test_overlapping_alternatives_still_require_one_answer_per_sense(self):
        groups = meaning_groups({"definition_vi_simple": "A / C, B / C"})
        self.assertEqual(match_meaning_groups(["c", "a"], groups), {0: 1, 1: 0})
        self.assertEqual(len(match_meaning_groups(["c", "c"], groups)), 1)


class PronunciationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.wav = Path(self.temp.name) / "recording.wav"
        self.wav.touch()

    def assertUnavailable(self, result):
        self.assertFalse(result["passed"])
        self.assertTrue(result["error"])
        self.assertEqual(result["transcribed_text"], "")
        self.assertIsNone(result["distance"])

    def test_missing_dependencies_never_pass(self):
        with patch.object(audio, "AI_AVAILABLE", False):
            self.assertUnavailable(audio.check_pronunciation(str(self.wav), "hello"))

    def test_missing_model_never_passes(self):
        with patch.object(audio, "AI_AVAILABLE", True), patch.object(audio, "get_whisper_model", return_value=(None, "")):
            self.assertUnavailable(audio.check_pronunciation(str(self.wav), "hello"))

    def test_recognizer_failure_never_passes(self):
        model = Mock()
        model.transcribe.side_effect = RuntimeError("decoder failed")
        with patch.object(audio, "AI_AVAILABLE", True), patch.object(audio, "get_whisper_model", return_value=(model, "")):
            self.assertUnavailable(audio.check_pronunciation(str(self.wav), "hello"))

    def test_silence_does_not_pass_short_words(self):
        model = Mock()
        model.transcribe.return_value = ([], None)
        with patch.object(audio, "AI_AVAILABLE", True), patch.object(audio, "get_whisper_model", return_value=(model, "")):
            self.assertFalse(audio.check_pronunciation(str(self.wav), "a")["passed"])

    def test_matching_speech_still_passes(self):
        model = Mock()
        model.transcribe.return_value = ([SimpleNamespace(text="Hello!")], None)
        with patch.object(audio, "AI_AVAILABLE", True), patch.object(audio, "get_whisper_model", return_value=(model, "")):
            result = audio.check_pronunciation(str(self.wav), "hello")
        self.assertTrue(result["passed"])
        self.assertEqual(result["distance"], 0)

    @unittest.skipUnless(audio.AI_AVAILABLE, "Requires Levenshtein")
    def test_short_words_require_an_exact_match_and_long_words_allow_minor_errors(self):
        model = Mock()
        with patch.object(audio, "get_whisper_model", return_value=(model, "")):
            for expected, heard, passed in (
                ("go", "no", False), ("go", "Go!", True), ("equilibrium", "equillibrium", True),
            ):
                with self.subTest(expected=expected, heard=heard):
                    model.transcribe.return_value = ([SimpleNamespace(text=heard)], None)
                    self.assertEqual(audio.check_pronunciation(str(self.wav), expected)["passed"], passed)

    def test_recording_failure_skips_recognition(self):
        with patch.object(audio, "record_audio", side_effect=RuntimeError("No mic")), patch.object(audio, "check_pronunciation") as recognize:
            self.assertUnavailable(audio.verify_voice_pronunciation("hello"))
            recognize.assert_not_called()

    def test_temporary_recordings_are_unique_and_removed(self):
        paths = []
        def record(path, **kwargs):
            paths.append(path)
            self.assertTrue(Path(path).exists())
        with patch.object(audio, "record_audio", side_effect=record), patch.object(audio, "check_pronunciation", return_value={"passed": True}):
            audio.verify_voice_pronunciation("hello")
            audio.verify_voice_pronunciation("world")
        self.assertNotEqual(*paths)
        self.assertTrue(all(not Path(path).exists() for path in paths))

    def test_no_microphone_does_not_generate_fake_audio(self):
        with patch.object(audio, "SD_AVAILABLE", False):
            with self.assertRaises(RuntimeError):
                audio.record_audio(str(self.wav))


class QuizAnswerTests(unittest.TestCase):
    @staticmethod
    def find_button(view, label):
        def children(control):
            yield control
            if isinstance(getattr(control, "content", None), ft.Control):
                yield from children(control.content)
            for child in getattr(control, "controls", []):
                yield from children(child)

        return next(control for control in children(view) if (
            isinstance(control, ft.Container)
            and control.on_click
            and any(isinstance(child, ft.Text) and child.value == label for child in children(control))
        ))

    def test_unscramble_can_choose_tokens_after_using_the_last_list_entry(self):
        scored = Mock()
        view = build_quiz_view({
            "type": "unscramble", "fragments": ["learn", "today", "I"],
            "correct_order": ["malformed", 0, 1], "correct_sentence": "I learn today",
        }, on_answer=scored)
        with patch.object(ft.Control, "update"):
            for word in ("I", "learn", "today"):
                self.find_button(view, word).on_click(None)
            self.find_button(view, "NỘP BÀI").on_click(None)
        scored.assert_called_once_with(True, "")

    def test_generated_and_imported_choice_answers_can_use_option_text(self):
        question = {"options": ["The sun", "Room 101"], "correct": "Room 101"}
        normalized = _normalize_question(question)
        self.assertEqual(normalized["correct"], 1)
        multiple = _normalize_question({
            "type": "multiple", "options": ["The sun", "Yes, today", "Room 101"],
            "correct_answers": ["Yes, today", "Room 101"],
        })
        self.assertEqual(multiple["correct"], [1, 2])
        for data in (question, normalized):
            with self.subTest(data=data), patch.object(ft.Control, "update"):
                scored = Mock()
                view = build_quiz_view(data, on_answer=scored)
                self.find_button(view, "Room 101").on_click(None)
                self.find_button(view, "NỘP BÀI").on_click(None)
                self.assertTrue(scored.call_args.args[0])

    def test_generated_non_choice_answers_are_preserved(self):
        self.assertEqual(_normalize_question({"type": "typing_exact", "correct": "pump"})["correct"], "pump")
        self.assertEqual(_normalize_question({"type": "true_false", "correct": "true"})["correct"], "true")

    def test_prompt_expands_only_placeholders_from_the_template(self):
        self.assertEqual(
            _fill("{story} | {notes} | {unknown}", story="Story about {notes}", notes="A note"),
            "Story about {notes} | A note | {unknown}",
        )

    def test_shuffle_keeps_all_master_challenges_at_the_end(self):
        questions = [{"q": "Master one", "is_master": True}, {"q": "Regular"},
                     {"q": "Master two", "instruction": "Final Evaluation"}]
        lesson = {"title": "Reading", "story_context": "", "questions_json": json.dumps(questions)}
        with patch.object(main, "get_lesson_by_id", return_value=lesson), patch.object(
            main, "build_reading_view", return_value=ft.Text()
        ) as reading:
            main.build_reading_session(Mock(), 1, Mock(), shuffle=True)
        self.assertEqual(reading.call_args.args[0]["questions"], [questions[1], questions[0], questions[2]])


class ClipboardTests(unittest.IsolatedAsyncioTestCase):
    async def test_copies_unicode_and_reports_actual_result(self):
        page = Mock(data={"clipboard": Mock(set=AsyncMock(side_effect=[None, RuntimeError("denied")]))})
        text = "Nghĩa tiếng Việt"
        await main.copy_to_clipboard(page, text, "Đã sao chép")
        page.data["clipboard"].set.assert_awaited_once_with(text)
        self.assertEqual(page.show_dialog.call_args.args[0].content.value, "Đã sao chép")

        await main.copy_to_clipboard(page, text, "Đã sao chép")
        self.assertEqual(page.show_dialog.call_args.args[0].content.value, "Không thể sao chép vào bộ nhớ tạm.")


class SpeechQuizTests(unittest.TestCase):
    def test_flashcard_record_button_handles_unavailable_microphone(self):
        page = Mock()
        with patch.object(audio, "verify_voice_pronunciation", return_value=audio._unavailable("No mic")):
            show_pronunciation_modal(page, "hello")
        dialog = page.show_dialog.call_args.args[0]
        record = dialog.content.controls[-1].controls[-1]
        with patch.object(ft.Control, "update"), patch("threading.Thread") as thread:
            record.on_click(None)
            with patch.object(audio, "verify_voice_pronunciation", return_value=audio._unavailable("No mic")):
                thread.call_args.kwargs["target"]()
        self.assertFalse(record.disabled)
        self.assertEqual(dialog.content.controls[1].content.controls[1].value, "No mic")

    def test_recording_and_failed_retry_cannot_submit_old_success(self):
        answer = Mock()
        root = build_quiz_view({"type": "speech_verification", "target_text": "hello"}, on_answer=answer)

        def descendants(control):
            yield control
            content = getattr(control, "content", None)
            if isinstance(content, ft.Control):
                yield from descendants(content)
            for child in getattr(control, "controls", []):
                yield from descendants(child)

        buttons = [c for c in descendants(root) if isinstance(c, ft.Container) and c.on_click]
        def button_with(text):
            return next(c for c in buttons if any(
                isinstance(t, ft.Text) and text in (t.value or "") for t in descendants(c)
            ))
        record = button_with("BẮT ĐẦU NÓI")
        submit = button_with("NỘP BÀI")
        with patch.object(ft.Control, "update"), patch.object(ft.Control, "page", new_callable=PropertyMock, return_value=Mock()), patch("threading.Thread") as thread:
            record.on_click(None)
            submit.on_click(None)
            answer.assert_not_called()
            with patch.object(audio, "verify_voice_pronunciation", return_value={"passed": True, "transcribed_text": "hello"}):
                thread.call_args.kwargs["target"]()
            # A new recording invalidates the previous successful result immediately.
            record.on_click(None)
            submit.on_click(None)
            answer.assert_not_called()
            with patch.object(audio, "verify_voice_pronunciation", return_value=audio._unavailable("No mic")):
                thread.call_args.kwargs["target"]()
            submit.on_click(None)
            answer.assert_not_called()
            # The learner can retry and submit a real result afterwards.
            record.on_click(None)
            with patch.object(audio, "verify_voice_pronunciation", return_value={"passed": True, "transcribed_text": "hello"}):
                thread.call_args.kwargs["target"]()
            submit.on_click(None)
            self.assertTrue(answer.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
