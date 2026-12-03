import asyncio
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch

import flet as ft
from fsrs import Card, Rating, Scheduler

import database
import flashcard_reviews as reviews
import ingestion
import main
from components.flashcard import adaptive_flashcard_mode
from components.theme import lesson_mastery_color
from test_runtime_improvements import button, walk


class LessonReviewTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(database, "DB_PATH", Path(folder) / "test.db"))
        self.enterContext(patch.object(main, "SETTINGS_FILE", Path(folder) / "settings.json"))
        database.init_db()
        lesson = ingestion.load_lesson_from_dict({
            "title": "Words",
            "vocab": [{"word": word, "definition_vi_simple": "từ"} for word in ("alpha", "beta", "gamma")],
        })
        self.assertTrue(lesson["success"], lesson)
        self.lesson_id = lesson["lesson_id"]
        self.ids = json.loads(database.get_lesson_by_id(self.lesson_id)["vocab_ids"])
        self.now = datetime(2026, 12, 2, 9, tzinfo=timezone.utc)

    def choose(self, mode, now=None):
        reviews.prepare_lesson_reviews(self.lesson_id, self.ids, mode, now or self.now)

    def rate(self, index, attempt, rating="RECALL", mode="quick", now=None):
        return reviews.record_review(self.lesson_id, self.ids[index], attempt, rating, "meaning_text",
                                     mode, gap=2, now=now or self.now)

    def progress(self, index=0, now=None):
        return reviews.load_lesson_reviews(self.lesson_id, now or self.now)[self.ids[index]]

    def fsrs_card(self, index=0):
        row = next(row for row in database.get_progress_by_lesson(self.lesson_id) if row["vocab_id"] == self.ids[index])
        return Card.from_json(row["fsrs_card"])

    def test_quick_points_require_other_cards_or_elapsed_time(self):
        self.choose("quick")
        self.assertEqual(self.rate(0, "first", "EASY").score, 1)
        self.assertIsNone(self.rate(0, "repeat"))
        self.rate(1, "second", "VAGUE")
        self.assertIsNone(self.rate(0, "too-soon"))
        self.rate(2, "third")
        self.assertEqual(self.rate(0, "after-gap", "FORGOT").score, 0)
        self.assertEqual(self.rate(0, "after-time", now=self.now + reviews.QUICK_REVIEW_WAIT).score, 1)
        self.assertEqual(self.progress().seen, 3)

    def test_review_attempt_is_idempotent_even_across_workers(self):
        self.choose("quick")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.rate(0, "same"), range(2)))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertIsNone(self.rate(0, "same", now=self.now + timedelta(minutes=6)))
        self.assertEqual(self.progress().score, 1)
        self.assertEqual(self.progress().seen, 1)

    def test_legacy_score_seeds_confirmation_and_survives_mode_switches(self):
        with closing(database.get_connection()) as conn, conn:
            conn.execute("UPDATE Progress SET score = 6, status = 'mastered' WHERE vocab_id = ?", (self.ids[0],))
        self.choose("fsrs")
        card = self.fsrs_card()
        self.assertEqual(card.stability, 14)
        self.assertEqual(card.due, self.now)
        self.assertIsNone(card.last_review)
        self.assertTrue(self.progress().needs_confirmation)
        self.assertEqual(self.progress().seen, 1)  # Legacy aggregate display only.
        self.choose("quick", self.now + timedelta(days=1))
        self.assertEqual(self.progress().score, 6)
        self.choose("fsrs", self.now + timedelta(days=2))
        self.assertEqual(self.fsrs_card(), card)
        with closing(database.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM FlashcardReviews").fetchone()[0], 0)

    def test_fsrs_replays_real_quick_reviews_and_applies_later_ones_once(self):
        self.choose("quick")
        self.rate(0, "early")
        later = self.now + timedelta(days=2)
        self.rate(0, "later", "VAGUE", now=later)
        self.choose("fsrs", later)
        scheduler = Scheduler(enable_fuzzing=False)
        expected = Card(card_id=self.ids[0], due=self.now)
        expected, _ = scheduler.review_card(expected, Rating.Good, self.now)
        expected, _ = scheduler.review_card(expected, Rating.Hard, later)
        self.assertEqual(self.fsrs_card(), expected)
        tomorrow = later + timedelta(days=1)
        self.choose("quick", tomorrow)
        self.rate(0, "again", "FORGOT", now=tomorrow)
        expected, _ = scheduler.review_card(expected, Rating.Again, tomorrow)
        self.choose("fsrs", tomorrow)
        self.assertEqual(self.fsrs_card(), expected)
        self.assertEqual(self.progress().seen, 3)

    def test_fsrs_uses_due_times_and_seeds_quick_only_once(self):
        self.choose("fsrs")
        first = self.rate(0, "fsrs-easy", "EASY", "fsrs")
        self.assertGreater(first.due, self.now)
        self.assertIsNone(self.rate(0, "not-due", "EASY", "fsrs"))
        self.choose("quick")
        translated = self.progress().score
        self.assertEqual(translated, 2)
        self.choose("fsrs", first.due)
        self.assertIsNotNone(self.rate(0, "fsrs-again", "FORGOT", "fsrs", first.due))
        self.choose("quick", first.due)
        self.assertEqual(self.progress().score, translated)

    def test_adaptive_flashcards_use_score_and_handle_missing_meanings(self):
        vocab = {"word": "pump", "definition_vi": "máy bơm"}
        self.assertEqual([adaptive_flashcard_mode(score, vocab) for score in range(7)],
                         ["review", "review", "meaning_text", "spelling", "spelling", "meaning_audio", "meaning_audio"])
        self.assertEqual(adaptive_flashcard_mode(2, {"word": "unknown"}), "review")
        self.assertEqual(adaptive_flashcard_mode(6, {"word": "unknown"}), "spelling")

    def test_practice_counts_once_and_preserves_quick_and_fsrs_state(self):
        self.choose("quick")
        self.rate(0, "quick-first")
        self.choose("fsrs")
        before = database.get_progress_by_lesson(self.lesson_id)
        self.assertTrue(reviews.record_practice(self.lesson_id, self.ids[0], "practice", "FORGOT", "recognition"))
        self.assertFalse(reviews.record_practice(self.lesson_id, self.ids[0], "practice", "RECALL", "recognition"))
        self.assertEqual(database.get_progress_by_lesson(self.lesson_id), before)
        self.assertEqual(self.progress().seen, 2)

    def test_first_practice_does_not_initialize_or_replay_into_fsrs(self):
        self.assertTrue(reviews.record_practice(self.lesson_id, self.ids[0], "practice", "EASY", "recognition"))
        self.assertIsNone(self.progress().due)
        self.choose("fsrs")
        self.assertEqual(self.progress().seen, 1)
        self.assertIsNone(self.fsrs_card().last_review)
        self.assertIsNone(self.fsrs_card().stability)
        self.assertEqual(self.progress().due, self.now)

    def test_completed_quick_lesson_can_start_an_unscored_round(self):
        with closing(database.get_connection()) as conn, conn:
            conn.execute("UPDATE Progress SET score = 6, status = 'mastered' WHERE lesson_id = ?", (self.lesson_id,))
        page = Mock(data={"audio_player": Mock()})
        with patch.object(ft.Control, "update"):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
            button(session, "LUYỆN KHÔNG TÍNH ĐIỂM").on_click(None)
            self.assertTrue(any(isinstance(c, ft.Text) and c.value == "Đã luyện 0/3 từ" for c in walk(session)))
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Numpad 0")))
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
        self.assertEqual(self.progress().score, 6)
        self.assertEqual(self.progress().seen, 2)  # One old aggregate lượt plus this practice.
        self.assertEqual(session.controls[1].value, 1 / 3)

    def test_fsrs_progress_uses_score_and_drops_the_waiting_refresh(self):
        main.save_settings({"flashcard_review_mode": "fsrs"})
        self.choose("fsrs")
        self.rate(0, "forgot", "FORGOT", "fsrs")
        self.rate(1, "second", "EASY", "fsrs")
        self.rate(2, "third", "EASY", "fsrs")
        page = Mock(data={"audio_player": Mock()})
        with patch.object(main, "review_time", return_value=self.now):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
        self.assertEqual(session.controls[1].value, 2 / 9)
        self.assertTrue(any(isinstance(c, ft.Text) and "Thành thạo 0/3 từ" in (c.value or "") for c in walk(session)))
        self.assertTrue(any(isinstance(c, ft.Text) and c.value == "Chờ lượt ôn tiếp theo" for c in walk(session)))
        self.assertTrue(any(isinstance(c, ft.Text) and c.value == "LUYỆN KHÔNG TÍNH ĐIỂM" for c in walk(session)))
        self.assertFalse(any(isinstance(c, ft.Text) and c.value == "ÔN CÁC THẺ ĐÃ BỎ QUA" for c in walk(session)))

    def test_multiple_spaced_recalls_turn_lesson_green_and_overdue_mastery_decays(self):
        main.save_settings({"flashcard_review_mode": "fsrs"})
        self.choose("fsrs")
        for days in range(3):
            rated_at = self.now + timedelta(days=days)
            for index in range(3):
                self.rate(index, f"easy-{days}-{index}", "EASY", now=rated_at)
        self.assertEqual(self.progress(now=rated_at).mastery_score, 6)
        self.assertTrue(self.progress(now=rated_at).completed("fsrs"))
        self.assertEqual(reviews.get_fsrs_vocab_stats(rated_at), {vid: (6, True) for vid in self.ids})
        self.assertEqual(database.get_mastered_count(), 0)
        page = Mock(data={"audio_player": Mock()})
        with patch.object(main, "review_time", return_value=rated_at):
            lessons = main.build_lessons_screen(page, Mock(), Mock())
        self.assertTrue(any(isinstance(c, ft.Container) and c.bgcolor == lesson_mastery_color(1)
                            for c in walk(lessons)))
        later = rated_at + timedelta(days=365)
        before = self.progress(now=later)
        self.assertLess(before.mastery_score, 6)
        self.assertFalse(before.completed("fsrs"))
        self.assertEqual(reviews.get_fsrs_vocab_stats(later)[self.ids[0]], (before.mastery_score, False))
        self.rate(0, "lapse", "FORGOT", "fsrs", later)
        self.assertLess(self.progress(now=later).mastery_score, before.mastery_score)

    def test_spaced_score_weights_mơ_hồ_nhớ_được_and_quá_dễ(self):
        self.choose("fsrs")
        self.rate(0, "hard", "VAGUE")
        self.assertEqual(self.progress().mastery_score, 0.5)
        shortly = self.now + timedelta(minutes=10)
        self.rate(0, "quick-good", "RECALL", now=shortly)
        self.assertAlmostEqual(self.progress(now=shortly).mastery_score, 0.5 + 1.5 * 10 / 1440)
        next_day = shortly + timedelta(days=1)
        self.rate(0, "easy", "EASY", now=next_day)
        self.assertAlmostEqual(self.progress(now=next_day).mastery_score, 2.5 + 1.5 * 10 / 1440)

    def test_skip_records_once_without_affecting_score_due_or_seen(self):
        self.choose("fsrs")
        self.rate(0, "fsrs-easy", "EASY", "fsrs")
        before = self.progress()
        for _ in range(2):
            reviews.record_skip(self.lesson_id, self.ids[0], "omit", "recognition")
        self.assertEqual(self.progress(), before)
        with closing(database.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM FlashcardReviews WHERE mode = 'skip'").fetchone()[0], 1)

    def test_old_session_cannot_recreate_progress_for_a_removed_word(self):
        other = ingestion.load_lesson_from_dict({
            "title": "Other lesson", "vocab": [{"word": "alpha"}],
        })["lesson_id"]
        self.choose("fsrs")
        database.update_lesson(self.lesson_id, "Words", "", self.ids[1:])
        self.choose("fsrs")
        self.assertFalse(reviews.record_practice(self.lesson_id, self.ids[0], "old-practice", "RECALL", "recognition"))
        reviews.record_skip(self.lesson_id, self.ids[0], "old-skip", "recognition")
        self.assertIsNone(self.rate(0, "old-review", "EASY", "fsrs"))
        self.assertNotIn(self.ids[0], reviews.load_lesson_reviews(self.lesson_id))
        self.assertIn(self.ids[0], reviews.load_lesson_reviews(other))

    def test_rating_at_the_boundary_uses_the_documented_conversion_table(self):
        for score, stability in enumerate(reviews.STABILITY_THRESHOLDS, 1):
            self.assertEqual(reviews.score_from_stability(stability), score)
            self.assertEqual(reviews.score_from_stability(stability - 0.001), score - 1)

    def test_enter_can_reopen_skipped_cards_without_awarding_points(self):
        page = Mock(data={"audio_player": Mock()})
        with patch.object(ft.Control, "update"):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
            for _ in self.ids:
                asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Space")))
                asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            button(session, "ÔN CÁC THẺ ĐÃ BỎ QUA").on_click(None)
            self.assertTrue(any(isinstance(c, ft.Text) and c.value == "alpha" for c in walk(session)))
        self.assertEqual(self.progress().score, 0)
        self.assertEqual(self.progress().seen, 0)

    def test_setting_applies_to_all_lessons_and_keeps_existing_review_states(self):
        second = ingestion.load_lesson_from_dict({"title": "Second", "vocab": [{"word": "alpha"}]})["lesson_id"]
        with closing(database.get_connection()) as conn, conn:
            # Simulate the per-lesson preference field left by an older app version.
            conn.execute("ALTER TABLE Lessons ADD COLUMN review_mode TEXT DEFAULT 'quick'")
            conn.execute("UPDATE Lessons SET review_mode = 'fsrs' WHERE id = ?", (second,))
        self.choose("quick")
        self.rate(0, "quick-first")
        page = Mock(data={"audio_player": Mock()})

        def selector():
            return next(c for c in walk(main.build_settings_screen(page)) if isinstance(c, ft.RadioGroup))

        radio = selector()
        self.assertEqual(radio.value, "quick")
        radio.value = "fsrs"
        radio.on_change(SimpleNamespace(control=radio))
        self.assertEqual(selector().value, "fsrs")
        lesson_screen = main.build_lessons_screen(page, Mock(), Mock())
        self.assertEqual(sum(isinstance(c, ft.Text) and (c.value or "").startswith("Nhớ lâu · FSRS")
                             for c in walk(lesson_screen)), 2)
        for lesson_id in (self.lesson_id, second):
            session = main.build_flashcard_session(page, lesson_id, Mock(), shuffle=False)
            self.assertTrue(any(isinstance(c, ft.Text) and (c.value or "").startswith("Nhớ lâu · FSRS")
                                for c in walk(session)))
        scheduled = self.fsrs_card()
        radio = selector()
        radio.value = "quick"
        radio.on_change(SimpleNamespace(control=radio))
        self.assertEqual(selector().value, "quick")
        self.assertEqual(self.progress().score, 1)
        self.assertEqual(self.fsrs_card(), scheduled)

    def test_meaning_answer_waits_for_self_rating(self):
        page = Mock(data={"audio_player": Mock()})
        with closing(database.get_connection()) as conn, conn:
            conn.execute("UPDATE Progress SET score = 2 WHERE vocab_id = ?", (self.ids[0],))
        before = self.progress()
        with patch.object(ft.Control, "update"):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
            card_container = session.controls[2].content.controls[0]
            answer = next(control for control in card_container.content.controls if isinstance(control, ft.TextField))
            answer.value = "sai"
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            self.assertEqual(self.progress(), before)
            answer.value = "từ"
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            self.assertEqual(self.progress(), before)
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Numpad 3")))
        self.assertEqual(self.progress().score, 3)
        self.assertEqual(self.progress().seen, 1)
        with closing(database.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("SELECT rating FROM FlashcardReviews").fetchone()[0], "RECALL")

    def test_listening_accepts_and_remembers_a_learner_confirmed_translation(self):
        page = Mock(data={"audio_player": Mock()})
        vid = self.ids[0]
        database.update_vocab(vid, {"word": "binge-watch", "definition_vi_simple": "xem liền nhiều tập phim"})
        with closing(database.get_connection()) as conn, conn:
            conn.execute("UPDATE Progress SET score = 5 WHERE vocab_id = ?", (vid,))
        with patch.object(ft.Control, "update"), patch.object(
            ft.Control, "page", new_callable=PropertyMock, return_value=page,
        ):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
            card = session.controls[2].content
            answer = next(control for control in card.controls[0].content.controls if isinstance(control, ft.TextField))
            answer.value = "binge watch"
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            self.assertEqual(self.progress().score, 5)
            self.assertTrue(any("đúng từ tiếng Anh" in (control.value or "")
                                for control in walk(card) if isinstance(control, ft.Text)))
            compare = button(card.controls[0].content, "ĐỐI CHIẾU CÁCH DỊCH")
            self.assertFalse(compare.visible)

            answer.value = "cày phim"
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            self.assertEqual(self.progress().score, 5)
            self.assertTrue(compare.visible)
            compare.on_click(None)
            dialog = page.show_dialog.call_args.args[0]
            self.assertIn("xem liền nhiều tập phim", [control.value for control in walk(dialog.content)
                                                        if isinstance(control, ft.Text)])
            dialog.actions[-1].on_click(None)
            dialog.actions[-1].on_click(None)
            self.assertEqual(self.progress().score, 5)
            button(card.controls[2], "NHỚ ĐƯỢC").on_click(None)
        self.assertEqual(database.get_vocab_by_id(vid)["definition_vi_aliases"], "cày phim")
        self.assertEqual(self.progress().score, 6)
        self.assertEqual(self.progress().seen, 1)

    def test_spelling_shows_all_choices_and_records_only_the_selected_rating(self):
        page = Mock(data={"audio_player": Mock()})
        with closing(database.get_connection()) as conn, conn:
            conn.execute("UPDATE Progress SET score = 4 WHERE vocab_id = ?", (self.ids[0],))
        before = self.progress()
        with patch.object(ft.Control, "update"):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
            card = session.controls[2].content
            answer = next(control for control in card.controls[0].content.controls if isinstance(control, ft.TextField))
            answer.value = "alpha"
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            actions = card.controls[2]
            self.assertTrue(actions.visible)
            self.assertEqual(
                [control.content.controls[-1].value for control in actions.content.controls if control.visible],
                ["QUÊN HẲN", "MƠ HỒ", "NHỚ ĐƯỢC", "QUÁ DỄ", "BỎ QUA"],
            )
            self.assertEqual(self.progress(), before)
            button(actions, "MƠ HỒ").on_click(None)
            button(actions, "QUÁ DỄ").on_click(None)
        self.assertEqual(self.progress().score, 4)
        with closing(database.get_connection()) as conn, conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT rating, exercise FROM FlashcardReviews")],
                             [("VAGUE", "spelling")])

    def test_fsrs_spelling_allows_skip_after_revealing_a_wrong_answer(self):
        main.save_settings({"flashcard_review_mode": "fsrs"})
        self.choose("fsrs")
        before = self.progress()
        page = Mock(data={"audio_player": Mock()})
        with patch.object(ft.Control, "update"), patch.object(main, "adaptive_flashcard_mode", return_value="spelling"):
            session = main.build_flashcard_session(page, self.lesson_id, Mock(), shuffle=False)
            card = session.controls[2].content
            answer = next(control for control in card.controls[0].content.controls if isinstance(control, ft.TextField))
            answer.value = "wrong"
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Enter")))
            self.assertEqual(self.progress(), before)
            asyncio.run(page.on_keyboard_event(SimpleNamespace(key="Numpad 0")))
            self.assertTrue(card.controls[2].visible)
            button(card.controls[2], "BỎ QUA").on_click(None)
        self.assertEqual(self.progress(), before)
        with closing(database.get_connection()) as conn, conn:
            self.assertEqual([tuple(row) for row in conn.execute("SELECT rating, mode FROM FlashcardReviews")],
                             [("SKIP", "skip")])

    def test_deleting_lesson_cascades_to_review_history(self):
        self.choose("quick")
        self.rate(0, "first")
        database.delete_lesson(self.lesson_id)
        with closing(database.get_connection()) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM FlashcardReviews").fetchone()[0], 0)
