"""Public download contract and safe single-dataset packaging (stdlib only)."""

import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_distribution as distribution

DATA = Path(__file__).resolve().parents[1] / 'static/v1/datasets'


class FloodDownloads(unittest.TestCase):
    def test_csv_preserves_observations_and_chronology(self):
        data = json.loads((DATA / 'flood-myths.json').read_text())
        with (DATA / 'flood-myths.csv').open() as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames[:13], [
                'id', 'tradition', 'source_text', 'approx_date', 'survivor',
                'flood_decreed_by', 'warned_by', 'cause', 'vessel',
                'birds_released', 'landing_place', 'aftermath', 'woh_library'])
            accounts = {r['id']: r for r in reader}
        with (DATA / 'flood-myths-observations.csv').open() as f:
            observations = {(r['row_id'], r['field']): r for r in csv.DictReader(f)}
        self.assertEqual(len(observations), 88)
        with (DATA / 'flood-myths-chronology.csv').open() as f:
            dates = {(r['row_id'], r['date_kind']): r for r in csv.DictReader(f)}
        self.assertEqual(len(dates), 44)
        for row in data['rows']:
            self.assertTrue(row['edition_source_ids'])
            self.assertLessEqual(set(row['edition_source_ids']), {s['id'] for s in data['sources']})
            self.assertEqual(json.loads(accounts[row['id']]['chronology']), row['chronology'])
            for field, cell in row['observations'].items():
                obs = observations[row['id'], field]
                self.assertEqual(obs['value'], cell['value'] or '')
                self.assertEqual(obs['state'], cell['state'])
                self.assertEqual(obs['note'], cell['note'])
                self.assertEqual(accounts[row['id']][field + '_state'], cell['state'])
                self.assertTrue(accounts[row['id']][field])
                for ref in cell['references']:
                    self.assertIn(ref['locator'], obs['references'])
                    self.assertIn(ref['locator'], accounts[row['id']][field + '_references'])
            for kind, entry in row['chronology'].items():
                self.assertEqual(dates[row['id'], kind]['value'], entry['value'] or '')
                self.assertEqual(dates[row['id'], kind]['status'], entry['status'])

    def test_uncertainty_is_not_serialized_as_absence(self):
        data = json.loads((DATA / 'flood-myths.json').read_text())
        rows = {r['id']: r for r in data['rows']}
        self.assertIsNone(rows['babylonian-atrahasis']['observations']['birds_released']['value'])
        self.assertEqual(rows['babylonian-atrahasis']['birds_released_state'], 'text_damaged')
        self.assertEqual(rows['islamic-nuh']['birds_released_state'], 'not_stated')
        self.assertEqual(rows['norse-bergelmir']['vessel_state'], 'uncertain')
        self.assertEqual(rows['sumerian-ziusudra']['warned_by_state'], 'uncertain')

    def test_single_package_preserves_other_prepared_datasets(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for platform in ('huggingface', 'kaggle'):
                other = dest / platform / 'another-dataset'
                other.mkdir(parents=True)
                (other / 'prepared.txt').write_text('keep this prepared package')
                stale = dest / platform / 'flood-myths'
                stale.mkdir()
                (stale / 'stale.txt').write_text('obsolete generated file')
            with patch.object(distribution, 'ROOT', dest), patch.object(distribution, 'DIST', dest), patch('sys.argv', [
                'build_distribution.py', '--only', 'flood-myths', '--kaggle-user', 'example'
            ]), patch('builtins.print'):
                distribution.main()
            for platform in ('huggingface', 'kaggle'):
                self.assertTrue((dest / platform / 'another-dataset/prepared.txt').exists())
                self.assertFalse((dest / platform / 'flood-myths/stale.txt').exists())
                for name in ('flood-myths.csv', 'flood-myths.json',
                             'flood-myths-observations.csv', 'flood-myths-chronology.csv'):
                    self.assertEqual((dest / platform / 'flood-myths' / name).read_bytes(),
                                     (DATA / name).read_bytes())
            card = (dest / 'huggingface/flood-myths/README.md').read_text()
            self.assertIn('**Version:** 1.2', card)
            self.assertIn('config_name: observations', card)
            self.assertIn('config_name: chronology', card)
            meta = json.loads((dest / 'kaggle/flood-myths/dataset-metadata.json').read_text())
            self.assertEqual(len(meta['resources']), 4)
            self.assertIn('Version: 1.2', meta['description'])


if __name__ == '__main__':
    unittest.main()
