"""Regression checks for answer persistence and experiment provenance."""
import json
import tempfile
import unittest
from pathlib import Path

from annotation_app.data import empty_response, import_response
from annotation_app.export import json_export
from annotation_app.store import ConflictError, ReviewStore


class AnnotationPersistenceTests(unittest.TestCase):
    def test_conflicting_edits_preserve_latest_answer_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReviewStore(Path(tmp) / 'reviews.sqlite3')
            answer = empty_response()
            revision = store.save('dataset', 1, answer, 0)
            answer['note'] = 'first revision'
            store.save('dataset', 1, answer, revision)
            answer['note'] = 'stale edit'
            with self.assertRaises(ConflictError):
                store.save('dataset', 1, answer, revision)
            self.assertEqual(store.get('dataset', 1)['response']['note'], 'first revision')
            self.assertEqual([r['revision'] for r in store.history('dataset', 1)], [2, 1])

    def test_reimport_cannot_overwrite_an_expert_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReviewStore(Path(tmp) / 'reviews.sqlite3')
            answer = empty_response()
            store.import_once('dataset', 1, answer)
            answer['note'] = 'edited'
            store.save('dataset', 1, answer, 1)
            store.import_once('dataset', 1, empty_response())
            self.assertEqual(store.get('dataset', 1)['response']['note'], 'edited')
            self.assertEqual(store.get('dataset', 1)['revision'], 2)
            self.assertIsNone(store.get('other-dataset', 1))

    def test_none_with_category_reference_stays_a_proposal(self):
        card = {'card': 1, 'choices': {'A': {'group_id': 'G0001'}}}
        earlier = {'raw': '1NA+->', 'none_acceptable': True, 'chosen_ids': [],
                   'reference_ids': ['G0001'], 'recommendation': 'Proposed broader category'}
        answer = import_response(card, earlier)
        self.assertEqual(answer['outcome'], 'none')
        self.assertEqual(answer['categories'], {})
        self.assertEqual(answer['recommendations'][0]['targets'], ['G0001'])
        self.assertEqual(answer['legacy'], earlier)
        self.assertTrue(answer['completed'])

    def test_export_preserves_dataset_and_original_import(self):
        card = dict(card=1, key='test:1', lemma='term', gloss='definition', pos='NOUN')
        answer = empty_response()
        answer['legacy'] = {'raw': '1N', 'recommendation': 'Review the hierarchy'}
        data = json.loads(json_export('frozen-sha', [card], {}, {
            1: dict(response=answer, revision=2, updated_at='2026-12-01')}))
        self.assertEqual(data['dataset_sha256'], 'frozen-sha')
        self.assertEqual(data['answers'][0]['record']['response']['legacy'], answer['legacy'])


if __name__ == '__main__':
    unittest.main()
