"""Round-trips the study-data packs the tablet also reads.

Run from the repo root with ``python tools/check_study_packs.py``.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cnl_desktop import paths, posters, study_packs  # noqa: E402

DOC = "Cardiology/09_Cardiomyopathy.docx"
KEY = "abc123def"
SCOPE = "flashcards-h1-0-overview"

failures: list[str] = []


def check(label: str, got, want) -> None:
    if got == want:
        print(f"  ok    {label}")
    else:
        failures.append(label)
        print(f"  FAIL  {label}\n          got  {got!r}\n          want {want!r}")


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="cortex-packs-"))
    try:
        paths.ensure_data_tree(root)
        study = paths.study_dir(root)

        print("\nflashcards pack")
        payload = {
            "kind": "flashcards",
            "documentKey": KEY,
            "scope": {"scopeKey": "h1-0-overview", "scopeLabel": "Overview"},
            "data": {
                "cards": [
                    {
                        "id": "card-1",
                        "front": "Q",
                        "back": "A",
                        "review": {
                            "state": "learning",
                            "due": 200,
                            "intervalDays": 2,
                            "ease": 2.4,
                            "reps": 3,
                            "lapses": 1,
                            "lastReviewed": 100,
                        },
                    }
                ]
            },
        }
        posters.write_poster(study, DOC, KEY, SCOPE, payload)
        decks = study_packs.read_flash_decks(study)
        check("a saved deck lands in flashcards.json", len(decks), 1)
        check("the deck key matches the phone library", decks[0]["key"], f"{KEY}::h1-0-overview")
        check(
            "the deck pack is stored in data/flashcards",
            (paths.flashcards_dir(root) / "flashcards.json").is_file(),
            True,
        )
        check("the legacy study-data pack is not created", (study / "flashcards.json").exists(), False)

        note_file = posters.poster_path(study, DOC, KEY, SCOPE)
        check("the per-note deck is stored in data/flashcards", paths.flashcards_dir(root) in note_file.parents, True)
        note_data = json.loads(note_file.read_text(encoding="utf-8"))["data"]
        check("per-note deck content omits review state", "review" not in note_data["cards"][0], True)
        saved_deck = json.loads(
            (paths.flashcards_dir(root) / "flashcards.json").read_text(encoding="utf-8")
        )["decks"][0]
        check(
            "deck content pack omits review state",
            "review" not in saved_deck["data"]["cards"][0],
            True,
        )
        progress_path = paths.performance_dir(root) / study_packs.FLASH_PROGRESS_FILE
        progress = json.loads(progress_path.read_text(encoding="utf-8"))["decks"]
        check("scheduler progress is stored under performance", KEY + "::h1-0-overview" in progress, True)
        check("scheduler progress is keyed by card id", progress[KEY + "::h1-0-overview"]["card-1"]["reps"], 3)
        reopened = posters.read_poster(study, DOC, KEY, SCOPE)
        check("review state is restored when opening the deck", reopened["data"]["cards"][0]["review"]["reps"], 3)
        report = posters.scan_performance(
            study,
            [
                {
                    "path": DOC,
                    "fileName": "09_Cardiomyopathy.docx",
                    "displayName": "Cardiomyopathy",
                    "subject": "Cardiology",
                }
            ],
        )
        check("performance scan reads separate flashcard progress", report["flashcards"]["reps"], 3)
        note_file.unlink()
        got = posters.read_poster(study, DOC, KEY, SCOPE)
        check("a missing per-note file is filled from the pack", got["data"]["cards"][0]["front"], "Q")
        check("the per-note file is written back", note_file.is_file(), True)

        posters.delete_poster(study, paths.trash_dir(root), DOC, KEY, SCOPE)
        check("deleting the deck drops it from the pack", study_packs.read_flash_decks(study), [])
        progress = json.loads(progress_path.read_text(encoding="utf-8"))["decks"]
        check("deleting a deck drops its review progress", KEY + "::h1-0-overview" not in progress, True)

        print("\nperformance pack")
        posters.record_quiz_result(
            study, DOC, KEY, {"score": 8, "total": 10, "scopeLabel": "Overview"}
        )
        quiz_result = posters.poster_path(study, DOC, KEY, posters.QUIZ_SCOPE)
        check("per-note quiz results are stored in data/quiz", paths.quizzes_dir(root) in quiz_result.parents, True)
        check("the quiz-results record was saved", quiz_result.is_file(), True)
        check(
            "quiz performance is stored in data/performance",
            (paths.performance_dir(root) / "performance.json").is_file(),
            True,
        )
        check("the legacy study-data performance pack is not created", (study / "performance.json").exists(), False)
        check("performance is not stored in the quiz folder", (paths.quizzes_dir(root) / "performance.json").exists(), False)
        runs = study_packs.read_runs(study)
        check("a quiz result lands in performance.json", len(runs), 1)
        check("the score is the one that was recorded", runs[0]["correct"], 8)

        report = posters.scan_performance(
            study,
            [
                {
                    "path": DOC,
                    "fileName": "09_Cardiomyopathy.docx",
                    "displayName": "Cardiomyopathy",
                    "subject": "Cardiology",
                }
            ],
        )
        check("the performance scan counts the attempt", report["quiz"]["attempts"], 1)

        study_packs.append_run(study, 1_700_000_000_000, 3, 5, "Tablet heading")
        report = posters.scan_performance(
            study,
            [
                {
                    "path": DOC,
                    "fileName": "09_Cardiomyopathy.docx",
                    "displayName": "Cardiomyopathy",
                    "subject": "Cardiology",
                }
            ],
        )
        check("a tablet-only run is merged into the report", report["quiz"]["attempts"], 2)

        (study / "performance.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "runs": [{"ranAt": 1234, "correct": 1, "total": 2, "label": "Legacy"}],
                }
            ),
            encoding="utf-8",
        )
        check(
            "a legacy study-data performance pack remains readable",
            any(run["label"] == "Legacy" for run in study_packs.read_runs(study)),
            True,
        )

        print("\nactivity pack")
        activity = {
            "kind": "heading-activity-log",
            "documentKey": KEY,
            "headings": {
                "h1-0-overview": {
                    "readHistory": [{"day": posters._local_day_key(), "at": "now"}],
                    "reviewHistory": {"poster": [], "quiz": [], "flashcards": []},
                }
            },
        }
        posters.write_poster(study, DOC, KEY, posters.ACTIVITY_SCOPE, activity)
        logs = study_packs.read_activity_logs(study)
        check("an activity log lands in activity-log.json", len(logs), 1)
        packed = json.loads((study / "activity-log.json").read_text(encoding="utf-8"))
        check("the pack still has the phone's payload field", "payload" in packed, True)

        print("\nindividual saved quiz files")
        study_packs.upsert_saved_quiz(
            study,
            {
                "folder": "Cardiology",
                "document": "Cardiomyopathy",
                "headingIndex": 0,
                "headingText": "Overview",
                "questions": [{"question": "Why?", "options": ["A", "B"], "correctIndex": 0}],
            },
        )
        found = study_packs.find_saved_quiz(
            study, "Cardiology", "09_Cardiomyopathy.docx", "Overview"
        )
        check("a numbered file name still finds the quiz", found is not None, True)
        check("the questions survive the round trip", found["questions"][0]["question"], "Why?")
        quiz_files = list((paths.quizzes_dir(root) / "saved").glob("*.json"))
        check(
            "each saved quiz is stored as its own file under data/quiz",
            len(quiz_files),
            1,
        )
        check(
            "saved quiz files are separate from quiz-result records",
            quiz_files[0].parent.name,
            "saved",
        )
        check(
            "the ready-made quiz pack is not written",
            (paths.quizzes_dir(root) / "quizzes.json").exists(),
            False,
        )
        check(
            "the legacy study-data quiz pack is not created",
            (study / "quizzes.json").exists(),
            False,
        )

        second_quiz = study_packs.upsert_saved_quiz(
            study,
            {
                "folder": "Cardiology",
                "document": "Cardiomyopathy",
                "headingIndex": 1,
                "headingText": "Causes",
                "questions": [{"question": "Cause?", "options": ["A"], "correctIndex": 0}],
            },
        )
        check("a second heading has a separate quiz file", len(list(quiz_files[0].parent.glob("*.json"))), 2)
        check(
            "reading the API export combines individual quizzes",
            len(study_packs.read_quizzes(study)),
            2,
        )

        legacy_quiz = {
            "folder": "Neurology",
            "document": "Old note",
            "headingText": "Old heading",
            "questions": [{"question": "Legacy?", "options": ["A"], "correctIndex": 0}],
        }
        legacy_pack = study / "quizzes.json"
        legacy_pack.write_text(
            json.dumps({"version": 1, "quizzes": [legacy_quiz]}), encoding="utf-8"
        )
        migrated = study_packs.migrate_saved_quizzes(study)
        check("legacy saved quiz migrates to an individual file", migrated, 3)
        check("legacy aggregate is removed after migration", legacy_pack.exists(), False)
        check(
            "legacy quiz remains readable after migration",
            study_packs.find_saved_quiz(study, "Neurology", "Old note", "Old heading") is not None,
            True,
        )

        legacy_deck = {
            "key": "legacy::h1-0-old",
            "data": {"cards": [{"front": "Old?", "back": "Deck"}]},
            "scope": {"scopeKey": "h1-0-old"},
            "storageScope": "flashcards-h1-0-old",
            "documentKey": "legacy",
        }
        (study / "flashcards.json").write_text(
            json.dumps({"version": 1, "decks": [legacy_deck]}), encoding="utf-8"
        )
        check(
            "a legacy study-data flashcard pack remains readable",
            "legacy::h1-0-old" in {deck["key"] for deck in study_packs.read_flash_decks(study)},
            True,
        )
        legacy_note = "Cardiology/Old.docx"
        legacy_scope = "flashcards-h1-0-old"
        legacy_record = posters._legacy_poster_path(study, legacy_note, "old-key", legacy_scope)
        legacy_record.parent.mkdir(parents=True, exist_ok=True)
        legacy_record.write_text(
            json.dumps(
                {
                    "kind": "flashcards",
                    "documentKey": "old-key",
                    "scope": {"scopeKey": "h1-0-old"},
                    "data": {"cards": [{"front": "Old note?", "back": "Legacy"}]},
                }
            ),
            encoding="utf-8",
        )
        check(
            "a legacy per-note deck remains readable",
            posters.read_poster(study, legacy_note, "old-key", legacy_scope)["data"]["cards"][0]["front"],
            "Old note?",
        )
        print("\nmerging without clobbering")
        study_packs.upsert_flash_deck(
            study,
            "Nephrology/AKI.docx",
            "otherkey",
            "flashcards-h1-1-aki",
            {
                "kind": "flashcards",
                "data": {"cards": [{"front": "AKI?", "back": "Injury"}]},
                "scope": {"scopeKey": "h1-1-aki", "scopeLabel": "AKI"},
            },
        )
        posters.write_poster(study, DOC, KEY, SCOPE, payload)
        keys = {d["key"] for d in study_packs.read_flash_decks(study)}
        check(
            "a second deck does not replace the first",
            keys,
            {f"{KEY}::h1-0-overview", "otherkey::h1-1-aki", "legacy::h1-0-old"},
        )
    finally:
        import shutil

        shutil.rmtree(root, ignore_errors=True)

    print()
    if failures:
        print(f"{len(failures)} check(s) failed")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
