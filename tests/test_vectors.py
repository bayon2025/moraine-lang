import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class VectorTests(unittest.TestCase):
    def command(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(p.returncode,code,p.stderr.decode(errors="replace"))
        return p.stdout

    def test_dynamic_reference_and_move(self):
        rng=random.Random(28)
        model=[]
        lines=['export fn main() -> i32 { using v = vec_u8(); if len(v) != 0u32 { return 1; }']
        for _ in range(260):
            if model and rng.randrange(4)==0:
                item=model.pop()
                lines.append(f'match vec_pop(v) {{ ok(value) {{ if value != {item} {{ return 2; }} }} err(reason) {{ return 3; }} }}')
            else:
                item=rng.randrange(256);model.append(item)
                lines.append(f'if !vec_push(v, {item}u8) {{ return 4; }}')
            lines.append(f'if len(v) != {len(model)}u32 {{ return 5; }}')
        lines.append('if vec_reserve(v, 1048577u32) { return 6; } using w = move v;')
        for i,item in enumerate(model):
            lines.append(f'if w[{i}u32] != {item}u8 {{ return 7; }}')
        lines.append('vec_clear(w); if len(w) != 0u32 { return 8; } match vec_pop(w) { ok(value) { return 9; } err(reason) { return 0; } } }')
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/"check.mor";f.write_text("\n".join(lines))
            self.command(CLI,"build",f,"-o",p/"run");self.command(p/"run")

    def test_bounds_alias_move_and_unsupported_profile(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/"check.mor"
            cases=[
                'using v = vec_u8(); using moved = move v; let n: u32 = len(v);',
                'using v = vec_u8(); free v; let n: bool = vec_push(v, 1u8);',
                'using v = alloc_u8(3u32); let n: bool = vec_push(v, 1u8);',
            ]
            for body in cases:
                f.write_text('export fn main() -> i32 { '+body+' return 0; }')
                self.command(CLI,"check",f,code=1)
            f.write_text('fn f(b: borrow [u8], ok: bool) -> i32 { return 0; } export fn main() -> i32 { using v = vec_u8(); return f(borrow v, vec_push(v, 1u8)); }')
            self.command(CLI,"check",f,code=1)
            f.write_text('export fn main() -> i32 { using v = vec_u8(); if !vec_push(v, 1u8) { return 1; } let x: u8 = v[1u32]; return 0; }')
            self.command(CLI,"check",f,"--profile","core",code=1)
            self.command(CLI,"build",f,"-o",p/"run")
            import resource
            def limits():resource.setrlimit(resource.RLIMIT_CORE,(0,0))
            self.assertLess(subprocess.run([p/"run"],preexec_fn=limits,timeout=3).returncode,0)

    def test_allocation_failure_preserves_descriptor(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td); source=p/"probe.c"
            source.write_text('''#include <stdint.h>
#include <stdlib.h>
struct v { unsigned char *data; uint32_t len, cap; };
int fail;
void *fixture_realloc(void *p, size_t n) { return fail ? NULL : realloc(p,n); }
int moraine_vec_push(struct v *, uint32_t);
int moraine_vec_reserve(struct v *, uint32_t);
int main(void) {
 struct v v = {0};
 for (int i=0;i<8;i++) if (!moraine_vec_push(&v,i)) return 1;
 unsigned char *old=v.data; fail=1;
 if (moraine_vec_push(&v,9) || moraine_vec_reserve(&v,100)) return 2;
 if (v.data!=old || v.len!=8 || v.cap!=8) return 3;
 for(int i=0;i<8;i++) if(v.data[i]!=i) return 4;
 free(v.data);return 0;
}
''')
            self.command("cc","-Drealloc=fixture_realloc","-c",ROOT/"stdlib/vector.c","-o",p/"runtime.o")
            self.command("cc",source,p/"runtime.o","-o",p/"fixture")
            self.command(p/"fixture")

    def test_native_project_and_capability(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td); project=p/"demo";shutil.copytree(ROOT/"examples/morvec",project)
            self.command(CLI,"project","lock","--project",project)
            self.assertIn(b"1/1",self.command(CLI,"project","test","--locked","--project",project))
            self.assertIn(b'"heap"',self.command(CLI,"project","capabilities","--project",project))

    def test_i32_u32_native_reference_and_borrow(self):
        rng=random.Random(34)
        for typ,lo,hi in [('i32',-2147483648,2147483647),('u32',0,4294967295)]:
            suffix='' if typ=='i32' else 'u32'
            def lit(n):return str(n)+suffix
            model=[]
            lines=[f'fn set_first(data: borrow mut [{typ}], value: {typ}) -> unit {{ data[0u32] = value; }}',
                   f'fn first(data: borrow [{typ}]) -> {typ} {{ return data[0u32]; }}',
                   f'export fn main() -> i32 {{ using v = vec_{typ}();']
            for i in range(160):
                if model and rng.randrange(4)==0:
                    item=model.pop();lines.append(f'match vec_pop(v) {{ ok(value) {{ if value != {lit(item)} {{ return 2; }} }} err(reason) {{ return 3; }} }}')
                else:
                    item=lo if i==0 else (hi if i==1 else rng.randint(lo,hi));model.append(item)
                    lines.append(f'if !vec_push(v, {lit(item)}) {{ return 4; }}')
                lines.append(f'if len(v) != {len(model)}u32 {{ return 5; }}')
            lines.append('if vec_reserve(v, 262145u32) { return 6; } if vec_reserve(v, 4294967295u32) { return 6; } using w = move v;')
            model[0]=hi
            lines.append(f'set_first(borrow mut w, {lit(hi)}); if first(borrow w) != {lit(hi)} {{ return 7; }}')
            for i,item in enumerate(model):lines.append(f'if w[{i}u32] != {lit(item)} {{ return 8; }}')
            lines.append('if !vec_reserve(w, 262144u32) { return 9; } if vec_capacity(w) != 262144u32 { return 10; } vec_clear(w); match vec_pop(w) { ok(value) { return 11; } err(reason) { if reason != 1u8 { return 12; } } } return 0; }')
            with tempfile.TemporaryDirectory() as td:
                p=pathlib.Path(td);f=p/'check.mor';f.write_text('\n'.join(lines))
                self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')

    def test_typed_vector_rejects_mismatches_and_stale_access(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            prefix='fn b(x: borrow [u8])->unit {} fn s(x: borrow [i32])->unit {} fn m(x: borrow mut [i32], y: borrow [i32])->unit {} '
            for body in ['using v=vec_i32(); let ok: bool=vec_push(v,1u32);',
                         'using v=vec_u32(); v[0u32]=1;',
                         'using v=vec_i32(); b(borrow v);',
                         'using v=vec_u32(); s(borrow v);',
                         'using v=vec_i32(); m(borrow mut v,borrow v);',
                         'using v=vec_i32(); using w=move v; let x:i32=v[0u32];',
                         'using v=vec_u32(); free v; let x:u32=len(v);']:
                f.write_text(prefix+'export fn main()->i32 {'+body+' return 0; }');self.command(CLI,'check',f,code=1)
            f.write_text('export fn main()->i32 { using v=vec_i32(); if !vec_push(v,1) { return 1; } return v[1u32]; }')
            self.command(CLI,'check',f,'--profile','core',code=1)
            self.command(CLI,'build',f,'-o',p/'run')
            import resource
            def limits():resource.setrlimit(resource.RLIMIT_CORE,(0,0))
            self.assertLess(subprocess.run([p/'run'],preexec_fn=limits,timeout=3).returncode,0)

    def test_typed_allocation_failure_preserves_descriptor(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);source=p/'probe.c'
            source.write_text("""#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct v { unsigned char *data; uint32_t len, cap; };
static int fail;
void *fixture_realloc(void *p, size_t n) { return fail ? NULL : realloc(p,n); }
int moraine_vec32_push(struct v *, uint32_t);
int moraine_vec32_reserve(struct v *, uint32_t);
int moraine_vec32_pop(struct v *, uint32_t *);
int main(void) {
 struct v v = {0};
 for (uint32_t i=0;i<8;i++) if (!moraine_vec32_push(&v,UINT32_MAX-i)) return 1;
 unsigned char *old=v.data; fail=1;
 if (moraine_vec32_push(&v,9) || moraine_vec32_reserve(&v,100) || moraine_vec32_reserve(&v,UINT32_MAX)) return 2;
 if (v.data!=old || v.len!=8 || v.cap!=8) return 3;
 uint32_t got=0;
 for(int i=7;i>=0;i--) if(!moraine_vec32_pop(&v,&got) || got!=UINT32_MAX-(uint32_t)i) return 4;
 if(moraine_vec32_pop(&v,&got) || got!=UINT32_MAX) return 5;
 free(v.data);return 0;
}
""")
            self.command('cc','-Drealloc=fixture_realloc','-c',ROOT/'stdlib/vector.c','-o',p/'runtime.o')
            self.command('cc',source,p/'runtime.o','-o',p/'fixture');self.command(p/'fixture')

    def test_typed_sort_project_against_reference(self):
        with tempfile.TemporaryDirectory() as td:
            project=pathlib.Path(td)/'sort';shutil.copytree(ROOT/'examples/morsort',project)
            self.command(CLI,'project','lock','--project',project)
            self.assertIn(b'3/3',self.command(CLI,'project','test','--locked','--project',project))
            binary=project/'.moraine/morsort'
            rng=random.Random(341);vals=[rng.randint(-2147483648,2147483647) for _ in range(1000)]
            output=self.command(binary,*vals)
            self.assertEqual(list(map(int,output.splitlines())),sorted(vals))
            self.assertIn(b'"heap"',self.command(CLI,'project','capabilities','--project',project))
