"""The gameplay reference migration rewrites only legacy masked rows, sealed and reversibly."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from asset_index import encoded, validate_asset_index, write_asset_index

SCRIPT = Path(__file__).with_name('publish_gameplay_refs.py')


class PublishGameplayRefsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = self.root / 'library'
        self.assets = self.library / '3d-assets'
        self.pool = self.root / 'pool'
        self.pool.mkdir()
        self.gameplay = {'version': 1, 'masks': [{'id': 'cover', 'node': 'n',
                                                  'triangles': [[[0, 0, 0], [1, 0, 0], [0, 1, 0]]]}]}
        for name, gameplay in [('masked', self.gameplay), ('plain', {'version': 1})]:
            folder = self.assets / name
            folder.mkdir(parents=True)
            (folder / 'model.glb').write_bytes(b'model')
            (folder / 'asset.json').write_text(json.dumps({
                'id': name, 'name': name, 'source_map': 'Test', 'model': 'model.glb', 'gameplay': gameplay}))
        index = write_asset_index(self.assets)
        for entry in index['assets']:
            if entry['id'] == 'masked':  # the row as published before gameplay references existed
                entry['editor']['gameplay'] = self.gameplay
                del entry['gameplay_ref']
        validate_asset_index(self.assets, index)
        self.legacy = encoded(index)
        (self.assets / 'index.json').write_bytes(self.legacy)
        self.publication = self.root / 'publication'

    def run_script(self, *flags):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.publication), '--library', str(self.library),
                               '--lock-pool', str(self.pool), *flags], capture_output=True, text=True)

    def test_seal_apply_and_rollback(self):
        report = self.run_script()
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(json.loads(report.stdout)['rows'], 1)
        self.assertEqual((self.assets / 'index.json').read_bytes(), self.legacy)
        self.assertEqual(self.run_script('--seal').returncode, 0)
        self.assertEqual((self.assets / 'index.json').read_bytes(), self.legacy)
        result = self.run_script('--apply')
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = json.loads((self.assets / 'index.json').read_bytes())
        rows = {entry['id']: entry for entry in installed['assets']}
        self.assertNotIn('gameplay', rows['masked']['editor'])
        self.assertEqual(rows['masked']['gameplay_ref']['path'], 'masked/asset.json')
        self.assertEqual(rows['plain']['editor']['gameplay'], {'version': 1})
        self.assertEqual(rows['plain'], json.loads(self.legacy)['assets'][1])
        self.assertEqual(self.run_script('--rollback').returncode, 0)
        self.assertEqual((self.assets / 'index.json').read_bytes(), self.legacy)

    def test_apply_refuses_a_catalog_changed_after_sealing(self):
        self.assertEqual(self.run_script('--seal').returncode, 0)
        changed = self.legacy.replace(b'"Test"', b'"Test" ', 1)
        (self.assets / 'index.json').write_bytes(changed)
        result = self.run_script('--apply')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('changed since sealing', result.stderr)
        self.assertEqual((self.assets / 'index.json').read_bytes(), changed)
        self.assertFalse((self.publication / 'transaction').exists())


if __name__ == '__main__':
    unittest.main()
