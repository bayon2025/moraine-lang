"""Verified archive source contracts, actual native consumers and permission boundaries."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/"moraine"

class InterfaceTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.fixture=ROOT/"examples/package-interface"
    def cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],cwd=self.root,capture_output=True,timeout=40)
        self.assertEqual(p.returncode,code,p.stderr);self.assertNotIn(b"Traceback",p.stderr);return p.stdout,p.stderr
    def pack(self,path,label):
        archive=self.root/(label+".morpkg");self.cmd(CLI,"package","pack","--project",path,"-o",archive);return archive
    def source(self,label,version,text,caps=(),name="measurelib",deps=None):
        root=self.root/label;root.mkdir()
        cfg={"version":1,"name":name,"package_version":version,"entry":"main.mor"}
        if caps is not None:cfg["capabilities"]=list(caps)
        if deps is not None:cfg["dependencies"]=deps
        (root/"moraine.json").write_text(json.dumps(cfg));(root/"main.mor").write_text(text);return root
    def interface(self,archive,*deps,code=0):
        out,err=self.cmd(CLI,"package","interface",archive,*[x for dep in deps for x in ("--dependency",dep)],code=code)
        return json.loads(out) if code==0 else err
    def compare(self,old,new,*opts,code=0):
        return json.loads(self.cmd(CLI,"package","compare",old,new,*opts,code=code)[0])
    def snapshot(self,root):
        return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}

    def test_real_interface_upgrade_and_consumer(self):
        old=self.pack(self.fixture/"baseline","old");new=self.pack(self.fixture/"compatible","compatible");bad=self.pack(self.fixture/"breaking","breaking")
        before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (old,new,bad)}
        a=self.interface(old);b=self.interface(new);c=self.interface(bad)
        self.assertEqual(a,self.interface(old))
        self.assertEqual(a["format"],1);self.assertEqual(a["kind"],"moraine-source-interface-preview")
        self.assertEqual(a["interface"]["capabilities"],{"declared":[],"required":[]})
        funcs={f["name"]:f for f in a["interface"]["functions"]}
        self.assertEqual(funcs["measure"]["instances"],[{"parameters":["borrow[u8]"],"return":"outcome<u32,u8>","type_args":[]}])
        self.assertEqual(funcs["identity"]["generic_domains"][0]["domain"],"integer")
        self.assertEqual(len(funcs["identity"]["instances"]),8)
        self.assertEqual(b["interface"]["functions"][2]["name"],"identity")
        self.assertNotIn("m1.",json.dumps(a["interface"]))
        result=self.compare(old,new)
        self.assertEqual(result["classification"],"compatible-additions")
        self.assertEqual(len([x for x in result["additions"] if x["kind"]=="added-specialization"]),2)
        self.assertIn("added-function",{x["kind"] for x in result["additions"]})
        broken=self.compare(old,bad,code=3)
        self.assertEqual(broken["classification"],"breaking")
        self.assertTrue({"changed-signature","removed-specialization","changed-nominal-type","capability-broadened"}<={x["kind"] for x in broken["breaking"]})
        self.assertEqual(c["interface"]["capabilities"]["required"],["stdout"])
        # Independent old and upgraded consumers use exactly the same source.
        consumers=[]
        for label,version,archive in (("consumer-old","1.0.0",old),("consumer-new","1.1.0",new)):
            root=self.root/label;shutil.copytree(self.fixture/"consumer",root)
            cfg=json.loads((root/"moraine.json").read_text());cfg["dependencies"]["measure"]["version"]=version
            (root/"moraine.json").write_text(json.dumps(cfg))
            self.cmd(CLI,"package","install","--project",root,"--alias","measure",archive)
            self.cmd(CLI,"project","lock","--project",root)
            self.assertEqual(self.cmd(CLI,"project","run","--locked","--project",root)[0],b"bytes=3; accepted=42\n")
            consumers.append(root)
        self.assertEqual((consumers[0]/"main.mor").read_bytes(),(consumers[1]/"main.mor").read_bytes())
        snap=self.snapshot(consumers[0])
        self.compare(old,new)
        self.assertEqual(snap,self.snapshot(consumers[0]))
        self.assertEqual(before,{p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (old,new,bad)})
        # No silent lock change/overwrite on an incompatible explicit version edit.
        cfg=json.loads((consumers[0]/"moraine.json").read_text());cfg["dependencies"]["measure"]["version"]="1.1.0"
        (consumers[0]/"moraine.json").write_text(json.dumps(cfg))
        self.cmd(CLI,"project","check","--locked","--project",consumers[0],code=1)
        self.assertEqual(hashlib.sha256((consumers[0]/"moraine.lock").read_bytes()).hexdigest(),snap["moraine.lock"])
        # The changed signature is a real consumer compile break, not just a report.
        root=self.root/"consumer-breaking";shutil.copytree(self.fixture/"consumer",root)
        cfg=json.loads((root/"moraine.json").read_text());cfg["dependencies"]["measure"]["version"]="2.0.0"
        (root/"moraine.json").write_text(json.dumps(cfg))
        self.cmd(CLI,"package","install","--project",root,"--alias","measure",bad)
        self.assertIn(b"generic domain mismatch",self.cmd(CLI,"project","lock","--project",root,code=1)[1])
        self.assertFalse((root/"moraine.lock").exists())
        # Exhaustive old enum pattern also fails independently of changed function types.
        (root/"main.mor").write_text('import lib "pkg:measure"; export fn moraine_main(argc:i32)->i32 {match lib.decision(true){lib.Decision::Accept{return 0;}lib.Decision::Reject{return 1;}}}')
        self.assertIn(b"exhaustive",self.cmd(CLI,"project","lock","--project",root,code=1)[1])
        # A dependency's declared permission cannot grant permission to its consumer.
        cfg["capabilities"]=[]
        (root/"moraine.json").write_text(json.dumps(cfg))
        (root/"main.mor").write_text('import lib "pkg:measure"; export fn moraine_main(argc:i32)->i32 {return lib.log();}')
        self.assertIn(b"missing capabilities: stdout",self.cmd(CLI,"project","lock","--project",root,code=1)[1])
        self.assertFalse((root/"moraine.lock").exists())
        # The unchanged ordinary native LSP understands the actual locked package signature.
        from test_lsp import Client,p
        app=consumers[1];source=(app/"main.mor").read_text();path=app/"main.mor"
        client=Client(app);self.addCleanup(client.stop);client.init(app);client.open(path,source)
        self.assertEqual(client.diag(path,1),[])
        hover=client.ask("hover",path,p(source,"measure(borrow",2))["result"]
        self.assertIn("outcome<u32,u8>",str(hover))


    def test_fingerprint_ignores_names_order_body_and_locations(self):
        a=self.pack(self.fixture/"baseline","base")
        text='''// private implementation and declaration ordering changed
fn size(input:borrow [u8])->u32 {return len(input);}
pub fn decision(input:bool)->Decision {if input {return Decision::Accept;}return Decision::Reject;}
pub enum Decision { Accept, Reject }
pub fn identity<Value>(x:Value)->Value {return x;}
pub fn measure(x:borrow [u8])->outcome<u32,u8> {return ok::<u32,u8>(size(borrow x));}
'''
        b=self.pack(self.source("body","1.0.1",text),"body")
        self.assertNotEqual(self.interface(a)["graph_sha256"],self.interface(b)["graph_sha256"])
        self.assertEqual(self.interface(a)["interface_sha256"],self.interface(b)["interface_sha256"])
        self.assertEqual(self.compare(a,b)["classification"],"interface-unchanged")
        same=self.pack(self.source("same","1.0.0",text),"same")
        self.assertIn(b"same exact package version",self.cmd(CLI,"package","compare",a,same,code=1)[1])
        self.assertIn(b"older",self.cmd(CLI,"package","compare",b,a,code=1)[1])

    def test_nominal_owner_fields_and_multi_generic(self):
        base='''pub owned struct Data { bytes:alloc_u8, values:vec_u32 }
pub fn get(data:Data)->Data {return move data;}
pub fn pair<A:float,B:integer>(x:A,y:B)->outcome<A,B> {return ok::<A,B>(x);}
pub fn bytes(a:[u8;4])->u8 {return a[0u32];}
'''
        a=self.pack(self.source("owned","1.0.0",base,["heap"]),"ownold")
        b=self.pack(self.source("owned-new","2.0.0",base.replace("bytes:alloc_u8, values:vec_u32","values:vec_u32, bytes:alloc_u8"),["heap"]),"ownnew")
        api=self.interface(a)["interface"];f={x["name"]:x for x in api["functions"]}
        self.assertEqual([d["domain"] for d in f["pair"]["generic_domains"]],["float","integer"])
        self.assertEqual(len(f["pair"]["instances"]),16)
        self.assertEqual(f["bytes"]["instances"][0]["parameters"],["u8[4]"])
        self.assertEqual(api["types"][0]["kind"],"owned-struct")
        self.assertEqual([r["name"] for r in api["types"][0]["fields"]],["bytes","values"])
        self.assertIn("changed-nominal-type",{x["kind"] for x in self.compare(a,b,code=3)["breaking"]})

    def test_dependency_nominal_shape_and_exact_content_pins(self):
        dep1=self.pack(self.source("dep1","1.0.0","pub enum Marker{A,B}",name="markers"),"dep1")
        dep2=self.pack(self.source("dep2","2.0.0","pub enum Marker{A,B,C}",name="markers"),"dep2")
        roots=[]
        for label,version,depver,dep in (("p1","1.0.0","1.0.0",dep1),("p2","2.0.0","2.0.0",dep2)):
            root=self.source(label,version,'import mark "pkg:marks"; pub fn get()->mark.Marker{return mark.Marker::A;}',deps={"marks":{"path":"vendor/markers","version":depver}})
            self.cmd(CLI,"package","install","--project",root,"--alias","marks",dep)
            roots.append(self.pack(root,label))
        self.assertIn(b"missing dependency",self.interface(roots[0],code=1))
        self.assertIn(b"version conflict",self.interface(roots[0],dep2,code=1))
        # Same exact version, different content: pins, not a matching version string, are authoritative.
        fake=self.pack(self.source("fake","1.0.0","pub enum Marker{B,A}",name="markers"),"fake")
        self.assertIn(b"content pin mismatch",self.interface(roots[0],fake,code=1))
        api=self.interface(roots[0],dep1)["interface"]
        self.assertFalse(api["types"][0]["entry_public"])
        self.assertEqual(api["types"][0]["name"],"Marker")
        result=self.compare(*roots,"--old-dependency",dep1,"--new-dependency",dep2,code=3)
        self.assertIn("changed-nominal-type",{x["kind"] for x in result["breaking"]})
        self.assertIn("dependency-changed",{x["kind"] for x in result["review"]})

    def test_invalid_archive_compiler_capability_and_export_refusal(self):
        cases=[
            ("invalid","pub fn f()->i32{return true;}",[],b"expected i32"),
            ("underdeclared",'import io "std:io"; pub fn f()->i32{return io.println("x");}',[],b"missing capabilities"),
            ("legacy","pub fn f()->i32{return 1;}",None,b"explicit root capabilities"),
            ("ffi-export","export fn f()->i32{return 1;}",[],b"only the entry file can export"),
        ]
        for label,text,caps,want in cases:
            a=self.pack(self.source(label,"1.0.0",text,caps),label)
            self.assertIn(want,self.interface(a,code=1))
        good=self.pack(self.fixture/"baseline","good")
        value=json.loads(good.read_text());value["format"]=7
        corrupt=self.root/"corrupt.morpkg";corrupt.write_text(json.dumps(value))
        self.assertIn(b"invalid package archive format",self.interface(corrupt,code=1))
        value=json.loads(good.read_text());value["files"][0]["data"]="AAAA"
        corrupt.write_text(json.dumps(value))
        self.assertIn(b"checksum mismatch",self.interface(corrupt,code=1))
        other=self.pack(self.source("other","1.0.0","pub fn f()->i32{return 1;}",name="other"),"other")
        self.assertIn(b"different package names",self.cmd(CLI,"package","compare",good,other,code=1)[1])
        report=self.root/"report.json";report.write_text(json.dumps(self.interface(good)))
        self.assertIn(b"requires .morpkg",self.cmd(CLI,"package","interface",report,code=1)[1])
        flags=[x for _ in range(16) for x in ("--dependency",good)]
        self.assertIn(b"archive count exceeds",self.cmd(CLI,"package","interface",good,*flags,code=1)[1])
