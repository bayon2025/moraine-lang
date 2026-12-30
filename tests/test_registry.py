"""Real Ed25519 repository trust, anti-rollback, native locked consumer."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

@unittest.skipUnless(shutil.which('openssl'),'OpenSSL unavailable')
class RegistryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name).resolve()
        self.demo=self.root/'demo';shutil.copytree(ROOT/'examples/package-resolver-demo',self.demo)
        self.app=self.demo/'app';self.cache=self.root/'cache';self.trust=self.root/'trust.json'
        self.key=self.root/'test-private.pem';self.pub=self.root/'test-public.pem'
        self.cmd('openssl','genpkey','-algorithm','Ed25519','-out',self.key)
        os.chmod(self.key,0o600)
        self.cmd('openssl','pkey','-in',self.key,'-pubout','-out',self.pub)
        self.fp=json.loads(self.cmd(CLI,'registry','fingerprint','--public-key',self.pub))['fingerprint']
        self.cmd(CLI,'registry','trust','--repo','demo','--public-key',self.pub,'--fingerprint',self.fp,'--trust',self.trust)
        self.one=self.root/'one.morpkg';self.two=self.root/'two.morpkg'
        self.cmd(CLI,'package','pack','--project',self.demo/'number-1','-o',self.one)
        self.cmd(CLI,'package','pack','--project',self.demo/'number-2','-o',self.two)
        self.expiry=int(time.time())+3600
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,(args,r.stderr));self.assertNotIn(b'Traceback',r.stderr)
        return r.stdout if code==0 else r.stderr
    def sign(self,name,seq,*archives,repo='demo',expiry=None,key=None,code=0,epoch=1):
        path=self.root/name
        self.cmd(CLI,'registry','sign','--repo',repo,'--sequence',seq,'--epoch',epoch,'--expires',expiry if expiry is not None else self.expiry,
                 '--private-key',key or self.key,'--output',path,*archives,code=code)
        return path
    def import_(self,repo,code=0,trust=None):
        return self.cmd(CLI,'registry','import','--trust',trust or self.trust,'--repository',repo,'--cache',self.cache,code=code)
    def resolve(self,app=None,update=False,code=0,cache=None,trust=True):
        return self.cmd(CLI,'package','resolve','--project',app or self.app,'--cache',cache or self.cache,
                  *(['--trust',self.trust] if trust else []),*(['--update'] if update else []),code=code)
    def run_app(self):
        return self.cmd(CLI,'project','run','--locked','--project',self.app)
    def test_community_review(self):
        report=json.loads(self.cmd(CLI,"registry","review",self.two,"--previous",self.one))
        self.assertEqual(report["version"],"1.1.0")
        self.assertEqual(len(report["archive_sha256"]),64)
        self.assertTrue(report["files"])
        self.assertIn("number.mor",report["file_changes"]["modified"])
        self.assertEqual(report["pin_changes"],dict(added=[],removed=[],modified=[]))
        self.cmd(CLI,"registry","review",self.two,"--previous",self.one,"--deny-new-capabilities")
        self.cmd(CLI,"quickstart","export","web",self.root/"web")
        self.assertIn(b"net.loopback",self.cmd(CLI,"registry","review",self.root/"web/web.morpkg",
                                               "--deny-new-capabilities",code=1))
        self.cmd(CLI,"registry","review",self.one,"--previous",self.two,code=1)

    def test_withdraw(self):
        first=self.sign("first",1,self.one,self.two)
        self.import_(first)
        out=self.root/"withdrawn"
        self.cmd(CLI,"registry","publish","--repo","demo","--sequence",2,"--expires",self.expiry,
                 "--trust",self.trust,"--private-key",self.key,"--previous",first,
                 "--withdraw","number@1.1.0","--output",out)
        self.import_(out)
        rows=self.cmd(CLI,"search","number","--cache",self.cache,"--trust",self.trust)
        self.assertIn(b"number@1.0.0",rows)
        self.assertNotIn(b"number@1.1.0",rows)
        self.import_(self.sign("undo",3,self.one,self.two),code=1)

    def test_signed_search(self):
        self.import_(self.sign("release",1,self.one,self.two))
        cmd=[CLI,"search","number","--cache",self.cache]
        self.cmd(*cmd,code=1)
        result=json.loads(self.cmd(*cmd,"--trust",self.trust,"--json"))
        self.assertEqual([r["version"] for r in result],["1.1.0","1.0.0"])
        self.assertEqual(result[0]["source"],"signed")
        (self.cache/"index.sig").write_bytes(b"invalid")
        self.cmd(*cmd,"--trust",self.trust,code=1)

    def test_real_signed_native_and_locked_provenance(self):
        r1=self.sign('r1',1,self.one);r2=self.sign('r2',2,self.one,self.two)
        self.import_(r1);self.assertIn(b'unchanged',self.import_(r1));self.resolve()
        self.cmd(CLI,'project','lock','--project',self.app);old=(self.app/'moraine.lock').read_bytes()
        self.assertEqual(self.run_app(),b'value=42\n')
        self.assertIn(b'explicit --trust',self.resolve(code=1,trust=False))
        self.assertIn(b'signed cache',self.cmd(CLI,'package','cache-add','--cache',self.cache,self.two,code=1))
        self.import_(r2);self.resolve();self.assertEqual(self.run_app(),b'value=42\n')
        clone=self.root/'clone';shutil.copytree(ROOT/'examples/package-resolver-demo/app',clone);(clone/'moraine.lock').write_bytes(old)
        self.resolve(clone);self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',clone),b'value=42\n')
        self.resolve(update=True);self.cmd(CLI,'project','lock','--project',self.app);self.assertEqual(self.run_app(),b'value=43\n')
        self.assertEqual(json.loads((self.app/'moraine.lock').read_bytes())['packages'][1]['source'],
                         {'kind':'signed-registry','repo':'demo','fingerprint':self.fp})
        unsigned=self.root/'unsigned';self.cmd(CLI,'package','cache-add','--cache',unsigned,self.one,self.two)
        self.assertIn(b'trust mismatch',self.resolve(update=True,cache=unsigned,trust=False,code=1))
        shutil.rmtree(self.app/'vendor')
        self.assertIn(b'trust mismatch',self.resolve(update=True,cache=unsigned,trust=False,code=1))
        self.resolve();self.assertEqual(self.run_app(),b'value=43\n')
        self.assertIn(b'rollback',self.import_(r1,code=1))
        self.assertEqual(self.run_app(),b'value=43\n')
        manifest=self.app/'moraine.json';raw=manifest.read_bytes();config=json.loads(raw);config['capabilities']=[]
        manifest.write_text(json.dumps(config))
        self.assertIn('stdout',json.loads(self.cmd(CLI,'project','capabilities','--project',self.app))['missing'])
        self.cmd(CLI,'project','check','--project',self.app,code=1);manifest.write_bytes(raw)
    def test_bad_key_signature_tamper_expiry_and_rollback(self):
        r1=self.sign('r1',1,self.one);r2=self.sign('r2',2,self.one,self.two)
        self.import_(r1);before=(self.cache/'index.json').read_bytes()
        other=self.root/'other.pem';other_pub=self.root/'other-pub.pem'
        self.cmd('openssl','genpkey','-algorithm','Ed25519','-out',other);os.chmod(other,0o600)
        self.cmd('openssl','pkey','-in',other,'-pubout','-out',other_pub)
        self.assertIn(b'fingerprint',self.cmd(CLI,'registry','trust','--repo','demo','--public-key',other_pub,
                     '--fingerprint',self.fp,'--trust',self.root/'badtrust.json',code=1))
        wrong=self.sign('wrong',2,self.one,self.two,key=other)
        self.assertIn(b'OpenSSL',self.import_(wrong,code=1))
        cross=self.sign('cross',2,self.one,self.two,repo='other');self.assertIn(b'repository ID',self.import_(cross,code=1))
        expired=self.sign('expired',2,self.one,self.two,expiry=int(time.time())-1)
        self.assertIn(b'expired',self.import_(expired,code=1))
        changed=self.sign('changed',1,self.one,self.two);self.assertIn(b'same sequence',self.import_(changed,code=1))
        unsigned=self.root/'tampered';shutil.copytree(r2,unsigned)
        p=unsigned/'index.json';v=json.loads(p.read_bytes());v['sequence']=3;p.write_text(json.dumps(v,sort_keys=True,separators=(',',':'))+'\n')
        self.assertIn(b'OpenSSL',self.import_(unsigned,code=1))
        self.assertEqual((self.cache/'index.json').read_bytes(),before)
        # Valid signed index with a replaced payload must still fail before changing cache.
        p.write_bytes((r2/'index.json').read_bytes())
        first=next(unsigned.glob('*.morpkg'));first.write_bytes(first.read_bytes()+b' ')
        self.import_(unsigned,code=1);self.assertEqual((self.cache/'index.json').read_bytes(),before)
        # A higher signed sequence cannot remove old packages.
        removal=self.sign('removal',3,self.two);self.assertIn(b'removes or replaces',self.import_(removal,code=1))
        self.import_(r2)
        # Re-signed older index remains rejected after new version.
        self.assertIn(b'rollback',self.import_(r1,code=1))
        victim=next(self.cache.glob('*.morpkg'));raw=victim.read_bytes();victim.unlink();victim.symlink_to(self.one)
        self.cmd(CLI,'package','cache-list','--cache',self.cache,'--trust',self.trust,code=1)
        victim.unlink();victim.write_bytes(raw)
        self.resolve()
    def test_same_version_substitution_and_atomic_failure(self):
        r1=self.sign('r1',1,self.one);self.import_(r1)
        source=self.demo/'number-1'/'number.mor';source.write_text('pub fn value()->i32{return 99;}')
        altered=self.root/'altered.morpkg';self.cmd(CLI,'package','pack','--project',self.demo/'number-1','-o',altered)
        self.sign('duplicate',2,self.one,altered,code=1)
        replacement=self.sign('replacement',2,altered,self.two)
        self.assertIn(b'removes or replaces',self.import_(replacement,code=1))
        r2=self.sign('r2',2,self.one,self.two)
        import sys
        sys.path.insert(0,str(ROOT))
        from unittest.mock import patch
        from moraine_registry import import_snapshot
        before=(self.cache/'index.json').read_bytes();rename=os.rename
        def fail_publish(src,dst,*args,**kwargs):
            if pathlib.Path(src).name=='snapshot' and pathlib.Path(dst)==self.cache:raise OSError('injected publication failure')
            return rename(src,dst,*args,**kwargs)
        with patch('moraine_registry.os.rename',side_effect=fail_publish):
            with self.assertRaisesRegex(OSError,'injected'):import_snapshot(r2,self.cache,self.trust)
        self.assertEqual((self.cache/'index.json').read_bytes(),before)
        # Floor persisted before publication; stale restored cache fails closed, retry exact accepted snapshot.
        self.assertIn(b'rollback',self.resolve(code=1))
        self.import_(r2);self.resolve();self.cmd(CLI,'project','lock','--project',self.app);self.assertEqual(self.run_app(),b'value=43\n')

    def new_key(self,name):
        key=self.root/(name+'.pem');pub=self.root/(name+'-public.pem')
        self.cmd('openssl','genpkey','-algorithm','Ed25519','-out',key);os.chmod(key,0o600)
        self.cmd('openssl','pkey','-in',key,'-pubout','-out',pub)
        fp=json.loads(self.cmd(CLI,'registry','fingerprint','--public-key',pub))['fingerprint']
        return key,pub,fp

    def test_independent_floor_normal_rotation_and_compromised_recovery(self):
        r1=self.sign('r1',1,self.one);r2=self.sign('r2',2,self.one,self.two)
        self.import_(r1);self.resolve();self.cmd(CLI,'project','lock','--project',self.app)
        self.import_(r2)
        shutil.rmtree(self.cache)
        self.assertIn(b'rollback',self.import_(r1,code=1));self.import_(r2)
        key2,pub2,fp2=self.new_key('rotation2')
        cert=self.root/'rotation'
        self.cmd(CLI,'registry','rotation-sign','--repo','demo','--epoch','1','--old-private-key',self.key,
                 '--new-private-key',key2,'--output',cert)
        self.cmd(CLI,'registry','rotate','--trust',self.trust,'--certificate',cert,'--fingerprint',self.fp,code=1)
        sig=cert/'new.sig';raw=sig.read_bytes();sig.write_bytes(bytes([raw[0]^1])+raw[1:])
        self.cmd(CLI,'registry','rotate','--trust',self.trust,'--certificate',cert,'--fingerprint',fp2,code=1);sig.write_bytes(raw)
        self.cmd(CLI,'registry','rotate','--trust',self.trust,'--certificate',cert,'--fingerprint',fp2)
        self.assertEqual(self.run_app(),b'value=42\n') # installed/locked build independent of trust service
        self.resolve(code=1)
        self.import_(self.sign('revoked-old',3,self.one,self.two,epoch=2),code=1)
        self.import_(self.sign('epoch-regress',3,self.one,self.two,key=key2,epoch=1),code=1)
        self.import_(self.sign('same-seq',2,self.one,self.two,key=key2,epoch=2),code=1)
        r3=self.sign('r3',3,self.one,self.two,key=key2,epoch=2);self.import_(r3)
        self.resolve(code=1);self.resolve(update=True);self.cmd(CLI,'project','lock','--project',self.app)
        self.assertEqual(self.run_app(),b'value=43\n')
        self.cmd(CLI,'registry','rotate','--trust',self.trust,'--certificate',cert,'--fingerprint',fp2,code=1)
        self.cmd(CLI,'registry','revoke','--trust',self.trust,'--fingerprint',fp2)
        key3,pub3,fp3=self.new_key('recovery3')
        compromised=self.root/'compromised'
        self.cmd(CLI,'registry','rotation-sign','--repo','demo','--epoch','2','--old-private-key',key2,
                 '--new-private-key',key3,'--output',compromised)
        self.cmd(CLI,'registry','rotate','--trust',self.trust,'--certificate',compromised,'--fingerprint',fp3,code=1)
        self.cmd(CLI,'registry','recover','--trust',self.trust,'--public-key',pub3,'--fingerprint',fp3,code=1)
        self.cmd(CLI,'registry','recover','--trust',self.trust,'--public-key',pub3,'--fingerprint',fp3,'--confirm-recovery')
        self.import_(self.sign('old-compromised',4,self.one,self.two,key=key2,epoch=3),code=1)
        r4=self.sign('r4',4,self.one,self.two,key=key3,epoch=3);self.import_(r4)
        self.resolve(update=True);self.cmd(CLI,'project','lock','--project',self.app)
        self.assertEqual(self.run_app(),b'value=43\n')
        state=json.loads(self.trust.read_bytes());self.assertEqual((state['epoch'],state['sequence']),(3,4))
        self.assertEqual(set(state['revoked']),{self.fp,fp2})
        shutil.rmtree(self.cache);self.import_(r3,code=1);self.import_(r4)

    def test_legacy_upgrade_and_state_write_failure(self):
        r1=self.sign('r1',1,self.one);r2=self.sign('r2',2,self.one,self.two)
        # Simulate the exact v0.47 trust/index formats using a real signature.
        initial=json.loads(self.trust.read_bytes())
        legacy={k:initial[k] for k in ('format','repo','fingerprint','public_key')};legacy['format']=1
        self.trust.write_text(json.dumps(legacy,sort_keys=True,separators=(',',':'))+'\n')
        index=json.loads((r2/'index.json').read_bytes());index['format']=1;index.pop('epoch')
        (r2/'index.json').write_text(json.dumps(index,sort_keys=True,separators=(',',':'))+'\n')
        self.cmd('openssl','pkeyutl','-sign','-rawin','-inkey',self.key,'-in',r2/'index.json','-out',r2/'index.sig')
        self.assertIn(b'upgrade-trust',self.import_(r1,code=1))
        shutil.copytree(r2,self.cache)
        self.cmd(CLI,'registry','upgrade-trust','--trust',self.trust,'--cache',self.cache)
        state=json.loads(self.trust.read_bytes());self.assertEqual((state['format'],state['sequence']),(2,2))
        shutil.rmtree(self.cache);self.assertIn(b'rollback',self.import_(r1,code=1));self.import_(r2)
        r3=self.sign('r3',3,self.one,self.two)
        import sys
        sys.path.insert(0,str(ROOT))
        from unittest.mock import patch
        from moraine_registry import import_snapshot
        old_state=self.trust.read_bytes();old_index=(self.cache/'index.json').read_bytes()
        with patch('moraine_registry.os.replace',side_effect=OSError('injected state failure')):
            with self.assertRaisesRegex(OSError,'injected'):import_snapshot(r3,self.cache,self.trust)
        self.assertEqual(self.trust.read_bytes(),old_state);self.assertEqual((self.cache/'index.json').read_bytes(),old_index)
        self.import_(r3);self.assertEqual(json.loads(self.trust.read_bytes())['sequence'],3)
