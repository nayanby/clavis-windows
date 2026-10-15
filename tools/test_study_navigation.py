"""Regression checks for the bundled bank and preservation of user study data.

Run: python tools/test_study_navigation.py
"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from cnl_desktop import study_packs


class StudyNavigationTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'build')
        self.root = Path(self.directory.name) / 'study-data'
        self.root.mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def test_bank_and_custom_quiz_survive_migration(self):
        rows = study_packs.read_quizzes(self.root)
        questions = [q for row in rows for q in row['questions']]
        self.assertEqual(len(questions), 213)
        self.assertEqual(len({q['sourceId'] for q in questions}), 213)
        gradable=[q for q in questions if not q.get('answerReviewRequired') and q['correctIndex']>=0]
        self.assertEqual(len(gradable), 211)
        for q in gradable:
            self.assertLess(q['correctIndex'], len(q['options']))
        self.assertTrue(all(q.get('answerText') for q in questions if q not in gradable))
        custom = {'folder': 'Test', 'document': 'Test', 'headingText': 'Custom',
                  'questions': [{'question': 'Test', 'options': ['A', 'B'], 'correctIndex': 0}]}
        study_packs.upsert_saved_quiz(self.root, custom)
        study_packs.migrate_saved_quizzes(self.root)
        self.assertEqual(len(study_packs.read_quizzes(self.root)), len(rows) + 1)
        self.assertIsNotNone(study_packs.find_saved_quiz(self.root, 'Test', 'Test', 'Custom'))

    def test_review_preserves_other_decks(self):
        decks = [{'key': name, 'folderName': name, 'documentName': name,
                  'data': {'cards': [{'id': name, 'front': name, 'back': name,
                                     'review': {'state': 'new', 'due': 0, 'reps': 0}}]}}
                 for name in ('one', 'two')]
        study_packs.merge_flash_decks(self.root, decks)
        decks[0]['data']['cards'][0]['review'] = {'state': 'review', 'due': 2000000000000,
                                               'reps': 1, 'lastReviewed': 1800000000000}
        study_packs.merge_flash_decks(self.root, decks[:1])
        saved = {row['key']: row for row in study_packs.read_flash_decks(self.root)}
        self.assertEqual(set(saved), {'one', 'two'})
        self.assertEqual(saved['one']['data']['cards'][0]['review']['reps'], 1)
        self.assertEqual(saved['two']['data']['cards'][0]['review']['reps'], 0)

    def test_quiz_attempts_append(self):
        study_packs.append_run(self.root, 123456, 4, 5, 'INI-SS Neurology')
        study_packs.append_run(self.root, 123457, 3, 5, 'Other quiz')
        self.assertEqual(len(study_packs.read_runs(self.root)), 2)


if __name__ == '__main__':
    (Path(__file__).resolve().parents[1] / 'build').mkdir(exist_ok=True)
    unittest.main()
