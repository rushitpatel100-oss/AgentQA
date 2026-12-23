"""Standalone tests for the Phase 11 evidence comparison."""
import unittest, shutil, tempfile
from investigate import *

class Checks(unittest.TestCase):
    def test_recovery_requires_passing_evidence(self):
        self.assertEqual(classify(True,False,False),'VERIFIED RECOVERY')
        self.assertEqual(classify(False,False,False),'INCONCLUSIVE')
        self.assertEqual(classify(True,True,True),'INCONCLUSIVE')
    def test_changed_signature(self):
        self.assertEqual(classify(False,True,False),'CHANGED FAILURE')
    def test_reproduction(self):
        self.assertEqual(classify(False,True,True),'REPRODUCED')
    def test_same_run_refused(self):
        with self.assertRaisesRegex(ValueError,'distinct'):compare(BASE,BASE)
    def test_broken_seal(self):
        d=read_policy()['known_debt'][0]
        with tempfile.TemporaryDirectory() as tmp:
            rel=Path('resilience/resilient')/d['item']
            shutil.copytree(BASE/rel,Path(tmp)/rel)
            path=Path(tmp)/rel/'evidence.json'
            data=read(path)
            data['payload']['agent_result']['status']='COMMITTED'
            write_json(path,data)
            with self.assertRaises(ValueError):measure(Path(tmp),d)
    def test_wrong_mutation(self):
        d=read_policy()['known_debt'][-1]
        with tempfile.TemporaryDirectory() as tmp:
            rel=Path('agent_mutation/source')
            shutil.copytree(BASE/rel,Path(tmp)/rel)
            path=Path(tmp)/rel/(d['item']+'.json')
            data=read(path)
            data['current_detection']='KILLED'
            write_json(path,data)
            with self.assertRaises(ValueError):measure(Path(tmp),d)
    def test_baseline(self):
        for d in read_policy()['known_debt']:
            group,passed,sig,_,files=measure(BASE,d)
            self.assertEqual(sig,d['signature'])
            self.assertFalse(passed)
            self.assertIn(group,GROUPS)
            self.assertTrue(all((BASE/p).is_file() for p in files))
if __name__=='__main__':unittest.main()
