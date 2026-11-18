import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('admission', Path(__file__).with_name('admit_discrete_browser.py'))
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

class AdmissionTests(unittest.TestCase):
    def fixture(self, base):
        pool = base/'pool';pool.mkdir()
        source = base/'input';source.write_text('pinned')
        request = {'pins':{str(source):a.digest(source)}, 'authoritative_pool':str(pool),
                   'resource_guards':{'minimum_available_ram_bytes':1,'minimum_free_disk_bytes':1},
                   'runner':'not-launched.js','root':str(base),'expected_occurrences':1,'expected_captures':1}
        (base/'browser-request.json').write_text(json.dumps(request))
        return pool,source

    def test_wrong_pool_is_rejected_with_terminal_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);pool,_=self.fixture(base)
            with patch.object(a.subprocess,'run') as child:
                self.assertEqual(a.run(base,base,lambda *args: self.fail('must not acquire')),1)
                child.assert_not_called()
            result=json.loads((base/'admission-terminal.json').read_text())
            self.assertEqual(result['status'],'FAIL');self.assertIn('after_run',result['checks'])

    def test_change_while_queued_is_rejected_before_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);pool,source=self.fixture(base);handles=[]
            def acquire(*args):
                source.write_text('changed');handles.append((pool/'fake').open('w'));return handles
            with patch.object(a.subprocess,'run') as child:
                self.assertEqual(a.run(base,pool,acquire),1);child.assert_not_called()
            self.assertTrue(handles[0].closed)
            result=json.loads((base/'admission-terminal.json').read_text())
            self.assertEqual(result['status'],'FAIL');self.assertEqual(len(result['errors']),2)

    def test_failed_runner_has_exit_code_and_released_locks(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);pool,_=self.fixture(base);handles=[(pool/'fake').open('w')]
            with patch.object(a.subprocess,'run',return_value=SimpleNamespace(returncode=7)):
                self.assertEqual(a.run(base,pool,lambda *args:handles),1)
            result=json.loads((base/'admission-terminal.json').read_text())
            self.assertEqual(result['child_exit_code'],7);self.assertIsNone(result['browser_started'])
            self.assertTrue(handles[0].closed);self.assertIn('after_run',result['checks'])

    def test_post_run_mutation_cannot_be_reported_as_success(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);pool,source=self.fixture(base)
            def child(*args,**kwargs):
                captures=base/'captures';captures.mkdir();image=captures/'x.png';image.write_bytes(b'png')
                (captures/'process-final.json').write_text(json.dumps({'browserClosed':True,'serverClosed':True}))
                (captures/'runtime.json').write_text(json.dumps({'status':'PASS_ACTUAL_PRODUCTION_DISCRETE_LIFECYCLE_PENDING_VISUAL_REVIEW','results':[{}],'images':{str(image):a.digest(image)}}))
                source.write_text('changed');return SimpleNamespace(returncode=0)
            with patch.object(a.subprocess,'run',side_effect=child):
                self.assertEqual(a.run(base,pool,lambda *args:[]),1)
            result=json.loads((base/'admission-terminal.json').read_text())
            self.assertEqual(result['status'],'FAIL');self.assertTrue(result['errors'][0].startswith('Post-run:'))

if __name__=='__main__':unittest.main()
