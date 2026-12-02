"""Shared review history and the per-lesson flashcard scheduling policies."""
from bisect import bisect_right
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fsrs import Card, Rating, Scheduler, State

from database import get_connection


REVIEW_MODES = {"quick": "Học nhanh · Điểm 0–6", "fsrs": "Nhớ lâu · FSRS"}
QUICK_REVIEW_WAIT = timedelta(minutes=5)
QUICK_REVIEW_GAP = 5
STABILITY_THRESHOLDS = (0.5, 1, 2, 4, 7, 14)
_RATINGS = {"FORGOT": Rating.Again, "VAGUE": Rating.Hard, "RECALL": Rating.Good, "EASY": Rating.Easy}
_QUICK_POINTS = {"FORGOT": -1, "VAGUE": 0, "RECALL": 1, "EASY": 1}
_SCHEDULER = Scheduler(desired_retention=0.9, enable_fuzzing=False)


@dataclass(frozen=True)
class ReviewProgress:
    score: float = 0
    seen: int = 0
    due: datetime | None = None
    last_quick_id: int = 0
    last_quick_at: datetime | None = None
    needs_confirmation: bool = False
    stability: float | None = None
    fsrs_review_state: bool = False

    def completed(self, mode, now):
        if mode == "fsrs":
            return bool(self.fsrs_review_state and self.due and self.due > now)
        return self.score >= 6

    def challenge_score(self, mode):
        return score_from_stability(self.stability) if mode == "fsrs" else self.score


def review_time(value=None):
    if not value:
        return datetime.now(timezone.utc)
    instant = datetime.fromisoformat(value) if isinstance(value, str) else value
    return instant.replace(tzinfo=timezone.utc) if instant.tzinfo is None else instant.astimezone(timezone.utc)


def quick_review_gap(card_count):
    return min(QUICK_REVIEW_GAP, max(1, card_count - 1))


def quick_review_ready(last_at, other_cards, gap, now):
    return last_at is None or other_cards >= gap or now >= last_at + QUICK_REVIEW_WAIT


def quick_score(score, rating):
    return min(6, max(0, round(score + _QUICK_POINTS[rating], 2)))


def score_from_stability(stability):
    return bisect_right(STABILITY_THRESHOLDS, stability or 0)


def _fsrs_review(card, rating, now):
    # An old aggregate score without a review date is only a provisional estimate.
    if card.last_review is None and card.stability is not None:
        card = Card(card_id=card.card_id, due=card.due)
    return _SCHEDULER.review_card(card, _RATINGS[rating], review_datetime=now)[0]


def _has_quick_progress(row):
    return row["quick_initialized"] or row["last_reviewed"] or row["score"] or row["status"] not in (None, "unseen")


def _initial_fsrs_card(row, history, now):
    card = Card(card_id=row["vocab_id"], due=now)
    if history:
        for event in history:
            card = _fsrs_review(card, event["rating"], review_time(event["reviewed_at"]))
    elif score := min(6, max(0, int(row["score"] or 0))):
        card.stability = STABILITY_THRESHOLDS[score - 1]
        card.difficulty = 5.0
        card.state, card.step = State.Review, None
        if row["last_reviewed"]:
            try:
                last_review = review_time(row["last_reviewed"])
            except ValueError:
                pass
            else:
                if last_review <= now:
                    card.last_review = last_review
    return card


def _update_quick(conn, progress_id, score):
    status = "mastered" if score >= 6 else "learning"
    conn.execute("""
        UPDATE Progress SET score = ?, base_score = ?, status = ?, quick_initialized = 1 WHERE id = ?
    """, (score, score, status, progress_id))


def prepare_lesson_reviews(lesson_id, vocab_ids, mode, now=None):
    """Initialize the selected mode once for each card in the session."""
    if mode not in REVIEW_MODES:
        raise ValueError(f"Chế độ ôn không hợp lệ: {mode}")
    now = review_time(now)
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.executemany("INSERT OR IGNORE INTO Progress (lesson_id, vocab_id) VALUES (?, ?)",
                         ((lesson_id, vid) for vid in vocab_ids))
        rows = conn.execute("SELECT * FROM Progress WHERE lesson_id = ?", (lesson_id,)).fetchall()
        selected = set(vocab_ids)
        rows = [row for row in rows if row["vocab_id"] in selected]
        if mode == "quick":
            for row in rows:
                if row["fsrs_card"] and not _has_quick_progress(row):
                    card = Card.from_json(row["fsrs_card"])
                    if card.last_review is not None:
                        _update_quick(conn, row["id"], score_from_stability(card.stability))
        else:
            missing = {row["vocab_id"]: row for row in rows if row["fsrs_card"] is None}
            if not missing:
                return
            history = {}
            for event in conn.execute("""
                SELECT vocab_id, reviewed_at, rating FROM FlashcardReviews
                WHERE lesson_id = ? AND mode IN ('quick', 'fsrs') ORDER BY reviewed_at, id
            """, (lesson_id,)):
                if event["vocab_id"] in missing:
                    history.setdefault(event["vocab_id"], []).append(event)
            for vid, row in missing.items():
                card = _initial_fsrs_card(row, history.get(vid), now)
                conn.execute("UPDATE Progress SET fsrs_card = ? WHERE id = ?", (card.to_json(), row["id"]))


def load_lesson_reviews(lesson_id):
    """Read progress and the most recent Học nhanh event for each card."""
    with closing(get_connection()) as conn:
        rows = conn.execute("""
            SELECT p.*, stats.seen, stats.graded_count, stats.last_quick_id, latest.reviewed_at AS last_quick_at
            FROM Progress p
            LEFT JOIN (
                SELECT vocab_id, COUNT(*) AS seen,
                       COUNT(CASE WHEN mode IN ('quick', 'fsrs') THEN 1 END) AS graded_count,
                       MAX(CASE WHEN mode = 'quick' THEN id END) AS last_quick_id
                FROM FlashcardReviews WHERE lesson_id = ? GROUP BY vocab_id
            ) stats ON stats.vocab_id = p.vocab_id
            LEFT JOIN FlashcardReviews latest ON latest.id = stats.last_quick_id
            WHERE p.lesson_id = ?
        """, (lesson_id, lesson_id)).fetchall()
    progress = {}
    for row in rows:
        card = Card.from_json(row["fsrs_card"]) if row["fsrs_card"] else None
        legacy = not row["graded_count"] and _has_quick_progress(row)
        progress[row["vocab_id"]] = ReviewProgress(
            score=row["score"] or 0, seen=(row["seen"] or 0) + int(bool(legacy)),
            due=card.due if card else None,
            last_quick_id=row["last_quick_id"] or 0,
            last_quick_at=review_time(row["last_quick_at"]) if row["last_quick_at"] else None,
            needs_confirmation=bool(card and legacy),
            stability=card.stability if card and not legacy else None,
            fsrs_review_state=bool(card and not legacy and card.state == State.Review),
        )
    return progress


def _insert_review(conn, lesson_id, vocab_id, attempt_id, rating, exercise, mode, now):
    return conn.execute("""
        INSERT INTO FlashcardReviews (attempt_id, lesson_id, vocab_id, reviewed_at, rating, exercise, mode)
        VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(attempt_id) DO NOTHING
    """, (attempt_id, lesson_id, vocab_id, now.isoformat(), rating, exercise, mode)).rowcount


def record_practice(lesson_id, vocab_id, attempt_id, rating, exercise):
    """Count an unscored attempt without updating either review policy."""
    with closing(get_connection()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO Progress (lesson_id, vocab_id) VALUES (?, ?)", (lesson_id, vocab_id))
        return bool(_insert_review(conn, lesson_id, vocab_id, attempt_id, rating, exercise, "practice", review_time()))


def record_review(lesson_id, vocab_id, attempt_id, rating, exercise, mode, *, gap, now=None):
    """Record an eligible attempt once, updating both applicable states atomically."""
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        now = review_time(now)
        row = conn.execute("SELECT * FROM Progress WHERE lesson_id = ? AND vocab_id = ?",
                           (lesson_id, vocab_id)).fetchone()
        if row is None:
            return None
        card = Card.from_json(row["fsrs_card"]) if row["fsrs_card"] else None
        if mode == "quick":
            latest = conn.execute("""
                SELECT id, reviewed_at FROM FlashcardReviews
                WHERE lesson_id = ? AND vocab_id = ? AND mode = 'quick' ORDER BY id DESC LIMIT 1
            """, (lesson_id, vocab_id)).fetchone()
            if latest and now < review_time(latest["reviewed_at"]) + QUICK_REVIEW_WAIT:
                other_cards = conn.execute("""
                    SELECT COUNT(DISTINCT vocab_id) FROM FlashcardReviews
                    WHERE lesson_id = ? AND vocab_id != ? AND mode = 'quick' AND id > ?
                """, (lesson_id, vocab_id, latest["id"])).fetchone()[0]
                if other_cards < gap:
                    return None
        elif mode != "fsrs" or card is None or card.due > now:
            return None
        if not _insert_review(conn, lesson_id, vocab_id, attempt_id, rating, exercise, mode, now):
            return None
        score = row["score"] or 0
        if mode == "quick":
            score = quick_score(score, rating)
            _update_quick(conn, row["id"], score)
            conn.execute("UPDATE Progress SET last_reviewed = ? WHERE id = ?", (now.isoformat(), row["id"]))
        if card is not None:
            card = _fsrs_review(card, rating, max(card.last_review or now, now))
            conn.execute("UPDATE Progress SET fsrs_card = ? WHERE id = ?", (card.to_json(), row["id"]))
        return ReviewProgress(score=score, due=card.due if card else None)
