"""Public download contract for the Divine-Council Index 1.2 (stdlib only)."""

import csv
import json
from pathlib import Path
import unittest

DATA = Path(__file__).resolve().parents[1] / 'static/v1/datasets'
FIELDS = ['reference', 'council_term', 'presiding_figure', 'members', 'function']


class DivineCouncilDownloads(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((DATA / 'divine-council-index.json').read_text())

    def test_csv_matches_json(self):
        with (DATA / 'divine-council-index.csv').open() as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames[:9], [
                'id', 'tradition', 'source_text', 'reference', 'council_term',
                'presiding_figure', 'members', 'function', 'woh_library'])
            rows = {r['id']: r for r in reader}
        self.assertEqual(len(rows), self.data['count'])
        for row in self.data['rows']:
            for field in FIELDS:
                self.assertEqual(rows[row['id']][field], row[field])
                self.assertEqual(rows[row['id']][field + '_state'], row['observations'][field]['state'])

    def test_observations_and_vocabularies(self):
        with (DATA / 'divine-council-index-observations.csv').open() as f:
            obs = {(r['row_id'], r['field']): r for r in csv.DictReader(f)}
        self.assertEqual(len(obs), self.data['count'] * len(FIELDS))
        source_ids = {s['key'] for s in self.data['sources']}
        for row in self.data['rows']:
            self.assertIn(row['scene_type'], self.data['scene_types'])
            self.assertIn(row['deliberation'], self.data['deliberation_states'])
            self.assertTrue(row['deliberation_locator'])
            for field, cell in row['observations'].items():
                self.assertIn(cell['state'], self.data['state_definitions'])
                self.assertLessEqual(set(cell['source_ids']), source_ids)
                self.assertEqual(obs[row['id'], field]['value'], cell['value'])

    def test_withdrawn_rows_absent(self):
        ids = {r['id'] for r in self.data['rows']}
        for w in self.data['withdrawn']:
            self.assertNotIn(w['row_id'], ids)
        myth = json.loads((DATA / 'myth-index.json').read_text())
        council = [r for r in myth['rows'] if r['motif_family'] == 'divine-council']
        self.assertEqual({r['id'][len('divine-council-'):] for r in council}, ids)


if __name__ == '__main__':
    unittest.main()
