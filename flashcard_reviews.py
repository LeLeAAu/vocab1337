"""Shared review history and the per-lesson flashcard scheduling policies."""
from bisect import bisect_right
from contextlib import closing
from copy import copy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import groupby

from fsrs import Card, Rating, Scheduler, State

from database import get_connection, parse_vocab_ids


REVIEW_MODES = {"quick": "Học nhanh · Điểm 0–6", "fsrs": "Nhớ lâu · FSRS"}
QUICK_REVIEW_WAIT = timedelta(minutes=5)
QUICK_REVIEW_GAP = 5
STABILITY_THRESHOLDS = (0.5, 1, 2, 4, 7, 14)
_RATINGS = {"FORGOT": Rating.Again, "VAGUE": Rating.Hard, "RECALL": Rating.Good, "EASY": Rating.Easy}
_QUICK_POINTS = {"FORGOT": -1, "VAGUE": 0, "RECALL": 1, "EASY": 1}
_MASTERY_POINTS = {"FORGOT": -2, "VAGUE": 0.5, "RECALL": 1.5, "EASY": 2}
_MASTERY_SPACING = timedelta(days=1)
_TARGET_RETENTION = 0.9
_SCHEDULER = Scheduler(desired_retention=_TARGET_RETENTION, enable_fuzzing=False)


@dataclass(frozen=True)
class ReviewProgress:
    score: float = 0
    seen: int = 0
    due: datetime | None = None
    last_quick_id: int = 0
    last_quick_at: datetime | None = None
    needs_confirmation: bool = False
    mastery_score: float = 0
    fsrs_review_state: bool = False

    def completed(self, mode):
        if mode == "fsrs":
            return self.fsrs_review_state and self.mastery_score >= 6
        return self.score >= 6

    def challenge_score(self, mode):
        return self.mastery_score if mode == "fsrs" else self.score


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


def fsrs_mastery_score(card, history, now):
    """Score demonstrated recall on a 0–6 scale using spacing and FSRS retrievability."""
    points = 0.0
    previous = last_recall = None
    for event in history:
        rated_at = review_time(event["reviewed_at"])
        change = _MASTERY_POINTS[event["rating"]]
        if change > 0:
            spacing = min(1, max(0, (rated_at - previous) / _MASTERY_SPACING)) if previous else 1
            change *= spacing
            last_recall = rated_at
        points = min(6, max(0, points + change))
        previous = rated_at
    if not points or last_recall is None:
        return 0.0
    # A lapse does not establish a new successful recall for the forgetting curve.
    recall_card = copy(card)
    recall_card.last_review = last_recall
    retention = _SCHEDULER.get_card_retrievability(recall_card, current_datetime=now)
    return points * min(1, retention / _TARGET_RETENTION)


def _graded_history(conn, lesson_id):
    history = {}
    for event in conn.execute("""
        SELECT vocab_id, reviewed_at, rating FROM FlashcardReviews
        WHERE lesson_id = ? AND mode IN ('quick', 'fsrs') ORDER BY reviewed_at, id
    """, (lesson_id,)):
        history.setdefault(event["vocab_id"], []).append(event)
    return history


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


def _lesson_members(conn, lesson_id):
    row = conn.execute("SELECT vocab_ids FROM Lessons WHERE id = ?", (lesson_id,)).fetchone()
    try:
        return set(parse_vocab_ids(row["vocab_ids"])) if row else set()
    except ValueError:
        return set()


def prepare_lesson_reviews(lesson_id, vocab_ids, mode, now=None):
    """Initialize the selected mode once for each card in the session."""
    if mode not in REVIEW_MODES:
        raise ValueError(f"Chế độ ôn không hợp lệ: {mode}")
    now = review_time(now)
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        selected = _lesson_members(conn, lesson_id).intersection(vocab_ids)
        conn.executemany("INSERT OR IGNORE INTO Progress (lesson_id, vocab_id) VALUES (?, ?)",
                         ((lesson_id, vid) for vid in selected))
        rows = conn.execute("SELECT * FROM Progress WHERE lesson_id = ?", (lesson_id,)).fetchall()
        rows = [row for row in rows if row["vocab_id"] in selected]
        if mode == "quick":
            missing = [row for row in rows if row["fsrs_card"] and not _has_quick_progress(row)]
            history = _graded_history(conn, lesson_id) if missing else {}
            for row in missing:
                card = Card.from_json(row["fsrs_card"])
                if card.last_review is not None:
                    mastery = fsrs_mastery_score(card, history.get(row["vocab_id"], ()), now)
                    _update_quick(conn, row["id"], min(int(mastery), score_from_stability(card.stability)))
        else:
            missing = {row["vocab_id"]: row for row in rows if row["fsrs_card"] is None}
            if not missing:
                return
            history = _graded_history(conn, lesson_id)
            for vid, row in missing.items():
                card = _initial_fsrs_card(row, history.get(vid), now)
                conn.execute("UPDATE Progress SET fsrs_card = ? WHERE id = ?", (card.to_json(), row["id"]))


def load_lesson_reviews(lesson_id, now=None):
    """Read progress and the most recent Học nhanh event for each card."""
    now = review_time(now)
    with closing(get_connection()) as conn:
        conn.execute("BEGIN")
        rows = conn.execute("""
            SELECT p.*, stats.seen, stats.graded_count, stats.last_quick_id, latest.reviewed_at AS last_quick_at
            FROM Progress p
            LEFT JOIN (
                SELECT vocab_id, COUNT(CASE WHEN mode != 'skip' THEN 1 END) AS seen,
                       COUNT(CASE WHEN mode IN ('quick', 'fsrs') THEN 1 END) AS graded_count,
                       MAX(CASE WHEN mode = 'quick' THEN id END) AS last_quick_id
                FROM FlashcardReviews WHERE lesson_id = ? GROUP BY vocab_id
            ) stats ON stats.vocab_id = p.vocab_id
            LEFT JOIN FlashcardReviews latest ON latest.id = stats.last_quick_id
            WHERE p.lesson_id = ?
        """, (lesson_id, lesson_id)).fetchall()
        history = _graded_history(conn, lesson_id) if any(row["fsrs_card"] for row in rows) else {}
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
            mastery_score=fsrs_mastery_score(card, history.get(row["vocab_id"], ()), now) if card else 0,
            fsrs_review_state=bool(card and not legacy and card.state == State.Review),
        )
    return progress


def get_fsrs_vocab_stats(now=None):
    """Find the best mastery score and completion status across active lessons."""
    now = review_time(now)
    stats = {}
    with closing(get_connection()) as conn:
        conn.execute("BEGIN")
        memberships = {}
        for row in conn.execute("SELECT id, vocab_ids FROM Lessons"):
            try:
                memberships[row["id"]] = set(parse_vocab_ids(row["vocab_ids"]))
            except ValueError:
                continue
        events = conn.execute("""
            SELECT p.lesson_id, p.vocab_id, p.fsrs_card, r.rating, r.reviewed_at
            FROM Progress p JOIN FlashcardReviews r
              ON r.lesson_id = p.lesson_id AND r.vocab_id = p.vocab_id
            WHERE p.fsrs_card IS NOT NULL AND r.mode IN ('quick', 'fsrs')
            ORDER BY p.lesson_id, p.vocab_id, r.reviewed_at, r.id
        """)
        for (lesson_id, vid, card_json), history in groupby(
            events, key=lambda row: (row["lesson_id"], row["vocab_id"], row["fsrs_card"])
        ):
            if vid not in memberships.get(lesson_id, ()):
                continue
            card = Card.from_json(card_json)
            score = fsrs_mastery_score(card, history, now)
            best, completed = stats.get(vid, (0, False))
            progress = ReviewProgress(mastery_score=score, fsrs_review_state=card.state == State.Review)
            stats[vid] = (max(best, score), completed or progress.completed("fsrs"))
    return stats


def _insert_review(conn, lesson_id, vocab_id, attempt_id, rating, exercise, mode, now):
    return conn.execute("""
        INSERT INTO FlashcardReviews (attempt_id, lesson_id, vocab_id, reviewed_at, rating, exercise, mode)
        SELECT ?, lesson_id, vocab_id, ?, ?, ?, ? FROM Progress
        WHERE lesson_id = ? AND vocab_id = ? ON CONFLICT(attempt_id) DO NOTHING
    """, (attempt_id, now.isoformat(), rating, exercise, mode, lesson_id, vocab_id)).rowcount


def record_practice(lesson_id, vocab_id, attempt_id, rating, exercise):
    """Count an unscored attempt without updating either review policy."""
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if vocab_id not in _lesson_members(conn, lesson_id):
            return False
        conn.execute("INSERT OR IGNORE INTO Progress (lesson_id, vocab_id) VALUES (?, ?)", (lesson_id, vocab_id))
        return bool(_insert_review(conn, lesson_id, vocab_id, attempt_id, rating, exercise, "practice", review_time()))


def record_skip(lesson_id, vocab_id, attempt_id, exercise):
    """Record Bỏ qua without moving the due date, learning count, or grade."""
    with closing(get_connection()) as conn, conn:
        _insert_review(conn, lesson_id, vocab_id, attempt_id, "SKIP", exercise, "skip", review_time())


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
