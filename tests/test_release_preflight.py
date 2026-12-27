import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import release_preflight as preflight

class PreflightTests(unittest.TestCase):
    def test_eligible_is_not_tracked_and_ignored_fixture_fails(self):
        with tempfile.TemporaryDirectory() as work:
            root=pathlib.Path(work).resolve()
            def git(*args):
                return subprocess.run(['git','-C',str(root),*args],capture_output=True,check=True)
            git('init','-q')
            for name in preflight.release.REQUIRED|preflight.REPO_ONLY:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
            (root/'.gitignore').write_text('*.log\n')
            fixture='examples/mordirstat/fixtures/skip.log'
            required,absent,invalid=preflight.inspect(root,False)
            self.assertIn(fixture,absent)
            self.assertEqual(invalid,[])
            (root/'.gitignore').write_text('*.log\n!'+fixture+'\n')
            self.assertEqual(preflight.inspect(root,False)[1:],([],[]))
            self.assertEqual(set(preflight.inspect(root,True)[1]),required)
            git('add','--',*sorted(required))
            self.assertEqual(preflight.inspect(root,True)[1:],([],[]))
            extra=root/'unexpected.txt';extra.write_text('synthetic private extra')
            git('add','--','unexpected.txt')
            self.assertEqual(preflight.main(['--tracked','--root',str(root)]),1)
            git('rm','--cached','-f','--','unexpected.txt')
            self.assertEqual(preflight.main(['--tracked','--root',str(root)]),0)
            (root/'README.md').unlink()
            self.assertIn('README.md',preflight.inspect(root,True)[2])
