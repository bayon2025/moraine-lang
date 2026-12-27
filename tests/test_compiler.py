import os
import shutil
import resource
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / 'moraine.py')]
CC = os.environ.get('CC','clang' if sys.platform=='darwin' else 'cc')

class SystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def cli(self, *args, success=True):
        r = subprocess.run([*CLI, *map(str,args)], capture_output=True, text=True)
        if success: self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def source(self, text):
        p=self.dir/'program.mor'; p.write_text(text); return p

    def run_native(self, *args):
        # Never write crash core files during trap tests.
        def no_core(): resource.setrlimit(resource.RLIMIT_CORE, (0,0))
        return subprocess.run(args, cwd=self.dir, capture_output=True, preexec_fn=no_core)

    def case(self, text, expected):
        p=self.source(text)
        result=self.cli('check',p,success=False)
        self.assertEqual(result.returncode,1,result.stderr)
        self.assertIn(expected,result.stderr)
        self.assertRegex(result.stderr,r':\d+:\d+: error:')
        self.assertIn('^',result.stderr)

    def test_native_counts(self):
        binary=self.dir/'count'
        self.cli('build',ROOT/'examples/count-newlines.mor','-o',binary)
        p=self.dir/'空 格.txt'
        for data,expected in [(b'', b'0\n'),(b'a\0\nb\na',b'2\n'),(b'x\n'*157,b'157\n')]:
            p.write_bytes(data)
            proc=self.run_native(binary,p)
            self.assertEqual((proc.returncode,proc.stdout),(0,expected))
        self.assertEqual(self.run_native(binary,self.dir/'absent').returncode,2)
        self.assertEqual(self.run_native(binary).returncode,2)
        self.assertEqual(self.run_native(binary,self.dir).returncode,3)

    def test_c_link_both_directions(self):
        obj=self.dir/'callback.o'; bin=self.dir/'host'
        self.cli('obj',ROOT/'examples/callback.mor','-o',obj)
        subprocess.run([CC,str(ROOT/'examples/host.c'),obj,'-o',bin],check=True)
        proc=self.run_native(bin)
        self.assertEqual((proc.returncode,proc.stdout),(0,b'22\n'))

    def test_link_argument_and_signed(self):
        c=self.dir/'c.c'; c.write_text('int twice(int i){return i*2;}')
        obj=self.dir/'c.o'; subprocess.run([CC,'-c',c,'-o',obj],check=True)
        p=self.source('extern "C" fn twice(v:i32) -> i32; export fn main() -> i32 { if -4 < -2 { unsafe { return twice(3); } } else { return 0; } }')
        binary=self.dir/'test'
        self.cli('build',p,'--link',obj,'-o',binary)
        self.assertEqual(self.run_native(binary).returncode,6)

    def test_freestanding(self):
        fixture=ROOT/'examples/freestanding.mor'
        for target,machine in [('x86_64-unknown-none-elf',62),('aarch64-unknown-none-elf',183)]:
            with self.subTest(target=target):
                obj=self.dir/'kernel.o'; self.cli('obj',fixture,'--target',target,'-o',obj)
                data=obj.read_bytes()
                self.assertEqual(data[:6],b'\x7fELF\x02\x01')
                self.assertEqual(int.from_bytes(data[16:18],'little'),1)
                self.assertEqual(int.from_bytes(data[18:20],'little'),machine)
                self.assertFalse(subprocess.check_output(['nm','-u',obj],text=True).strip())
                self.assertIn('T kernel_probe',subprocess.check_output(['nm','-g',obj],text=True))
        # Run the same version as a hosted native object to verify its function.
        obj=self.dir/'hostprobe.o'; self.cli('obj',fixture,'-o',obj)
        c=self.dir/'probe.c'; c.write_text('extern unsigned kernel_probe(unsigned); int main(){return kernel_probe(2)==180?0:1;}')
        b=self.dir/'probe'; subprocess.run([CC,c,obj,'-o',b],check=True)
        self.assertEqual(self.run_native(b).returncode,0)

    def test_unsafe_ffi(self):
        self.case('extern "C" fn f() -> i32; fn g() -> i32 { return f(); }','requires an explicit unsafe block')
        self.case('fn f() -> unit { let p:ptr = cstr("x"); }','requires an explicit unsafe block')
        self.case('fn f() -> unit { unsafe { let p:ptr = cstr("a\\u0000"); } }','embedded NUL')
        self.case('fn f(p:ptr) -> unit {}','ptr may only occur')
        self.case('export fn f(p:ptr) -> bool { return true; }','C ABI currently supports')

    def test_immutability_and_types(self):
        self.case('fn f() -> unit { let x:i32 = 1; x = 2; }','immutable')
        self.case('fn f() -> i32 { return 2u32; }','expected i32, found u32')
        self.case('fn f() -> i8 { return 128i8; }','outside i8 range')
        self.case('fn f() -> i32 { if 2 { return 3; } return 4; }','expected bool')
        self.case('fn f() -> i32 { if true { return 3; } }','not all paths')
        self.case('fn f() -> unit { return; return; }','unreachable')
        self.case('fn f() -> unit { let x:i32 = 1; let x:i32 = 2; }','duplicate binding')
        self.case('fn f() -> unit { if true { let inner:i32 = 1; } let x:i32 = inner; }','unknown binding')
        self.case('fn f() -> i32 { return missing(); }','unknown function')
        self.case('fn f() -> i32 { return 3 }','expected')
        self.case('fn f() -> i32 { return 3 $; }','unexpected character')

    def test_wrapping_and_traps(self):
        binary=self.dir/'native'
        for expr,rc in [('2147483647 + 1 == -2147483648',0),('7 / 2 == 3',0),('-7 % 2 == -1',0),('8u32 / 4u32 == 2u32',0),('1 / 0 == 0',-4),('-2147483648 / -1 == 0',-4)]:
            p=self.source('export fn main() -> i32 { if '+expr+' { return 0; } return 1; }')
            self.cli('build',p,'-o',binary)
            run=self.run_native(binary)
            if rc<0: self.assertLess(run.returncode,0)
            else: self.assertEqual(run.returncode,rc,expr)

    def test_game_packet_host_and_freestanding(self):
        p=ROOT/'examples/save-packet.mor'
        ir=self.cli('ir',p).stdout
        self.assertIn('%struct.Summary = type { i1, i32, i32 }',ir)
        self.assertIn('getelementptr i8',ir)
        self.assertIn('call void @llvm.trap()',ir)
        self.assertIn('[5 x i8]',ir)
        obj=self.dir/'host.o'; b=self.dir/'host'
        self.cli('obj',p,'-o',obj)
        subprocess.run([CC,ROOT/'examples/save-packet-host.c',obj,'-o',b],check=True)
        run=self.run_native(b)
        self.assertEqual((run.returncode,run.stdout),(0,b'items=3 total=18 malformed=rejected\n'))
        for target,machine in [('x86_64-unknown-none-elf',62),('aarch64-unknown-none-elf',183)]:
            obj=self.dir/'target.o'; self.cli('obj',p,'--target',target,'-o',obj)
            self.assertEqual(int.from_bytes(obj.read_bytes()[18:20],'little'),machine)
            self.assertFalse(subprocess.check_output(['nm','-u',obj],text=True).strip())
            self.assertIn('T packet_demo',subprocess.check_output(['nm','-g',obj],text=True))

    def test_aggregate_positive(self):
        p=self.source("""
        struct Pair { a: i32, b: u32 }
        fn empty(x: [u32]) -> u32 { return len(x); }
        fn copy(a: [u32; 2]) -> [u32; 2] { return a; }
        export fn main() -> i32 {
          let a: [u32; 2] = copy([1u32, 2u32]);
          let p: Pair = Pair(3, empty(slice(a, 2u32, 0u32)));
          if p.b == 0u32 { return p.a; }
          return 1;
        }
        """)
        b=self.dir/'native'; self.cli('build',p,'-o',b)
        self.assertEqual(self.run_native(b).returncode,3)

    def test_aggregate_type_and_escape_checks(self):
        for text,msg in [
            ('fn f() -> [u8] { let a: [u8; 1]=[1u8]; return slice(a,0u32,1u32); }','slices cannot be returned'),
            ('fn f(a: [u8]) -> unit { let stored: [u8]=a; }','slices cannot be stored'),
            ('struct Bad { escape: [u8] }','struct fields'),
            ('export fn bad(a: [u8]) -> i32 { return 0; }','C ABI boundary'),
            ('fn f() -> unit { let a: [u8; 2]=[1u8]; }','expected u8[2], found u8[1]'),
            ('fn f() -> unit { let a: [u8; 2]=[1u8,2i8]; }','expected u8, found i8'),
            ('fn f() -> u8 { let a: [u8; 1]=[1u8]; return a[0]; }','expected u32'),
            ('fn f() -> u8 { let a: [u8; 1]=[1u8]; a[0u32] = 8u8; return a[0u32]; }','expected'),
            ('struct Pair { a: i32 } fn f() -> i32 { return Pair(1).b; }','unknown field'),
            ('fn f() -> i32 { return len(slice([1u8],0u32,1u32)); }','named binding'),
        ]:
            with self.subTest(text=text): self.case(text,msg)

    def test_aggregate_dynamic_bounds(self):
        for expr in ['widen_u32(a[1u32])','widen_u32(a[4294967295u32])','len(slice(a, 1u32, 1u32))','len(slice(a, 4294967295u32, 2u32))','len(slice(a, 0u32, 4294967295u32))','widen_u32(slice(a, 0u32, 0u32)[0u32])']:
            with self.subTest(expr=expr):
                p=self.source('export fn main() -> i32 { let a: [u8; 1] = [8u8]; if '+expr+' == 0u32 { return 0; } return 1; }')
                b=self.dir/'native'; self.cli('build',p,'-o',b)
                self.assertLess(self.run_native(b).returncode,0)

    @unittest.skipUnless(sys.platform=='darwin' or sys.platform.startswith('linux'),'native ABI acceptance requires macOS or Linux')
    def test_shared_library_c_python_and_exports(self):
        source=ROOT/'examples/pcm-peak.mor'
        mac=sys.platform=='darwin'
        lib=self.dir/('libmoraine_pcm.dylib' if mac else 'libmoraine_pcm.so')
        self.cli('shared',source,'-o',lib)
        self.cli('header',source,'-o',self.dir/'pcm-peak.h')
        text=(self.dir/'pcm-peak.h').read_text()
        self.assertIn('int32_t moraine_pcm_peak(void *, uint32_t);',text)
        self.assertNotIn('int32_t peak(',text)
        description=subprocess.check_output(['file',lib],text=True)
        if mac:
            self.assertIn('dynamically linked shared library',description)
            self.assertIn('@rpath/libmoraine_pcm.dylib',subprocess.check_output(['otool','-D',lib],text=True))
        else:
            self.assertIn('ELF 64-bit',description)
            self.assertIn('shared object',description)
            self.assertIn('libmoraine_pcm.so',subprocess.check_output(['readelf','-d',lib],text=True))
        symbols=subprocess.check_output(['nm',*(['-gU'] if mac else ['-D','--defined-only']),lib],text=True)
        self.assertEqual([ln.split()[-1] for ln in symbols.splitlines() if ln.strip()],['_moraine_pcm_peak' if mac else 'moraine_pcm_peak'])
        b=self.dir/'pcm'
        subprocess.run([CC,'-Wall','-Wextra','-Werror','-I',self.dir,ROOT/'examples/pcm-peak-host.c',lib,('-Wl,-rpath,@loader_path' if mac else '-Wl,-rpath,$ORIGIN'),'-o',b],check=True)
        for proc in (self.run_native(b),self.run_native(sys.executable,ROOT/'examples/pcm-peak.py',lib)):
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual(proc.stdout,b'peak=2400 edge=32768 empty=0 invalid=-1\n')
        import ctypes as ct
        peak=ct.CDLL(str(lib)).moraine_pcm_peak
        peak.argtypes=[ct.c_void_p,ct.c_uint32]; peak.restype=ct.c_int32
        xs=(ct.c_int16*65536)(); xs[-1]=-32768
        self.assertEqual(peak(xs,len(xs)),32768)
        self.assertEqual(peak(xs,len(xs)+1),-1)
        self.assertEqual(peak(xs,4294967295),-1)
        self.assertEqual(peak(xs,0),0)
        self.assertEqual(peak(None,1),-1)
        self.assertEqual(peak(ct.addressof(xs)+1,1),-1)
        self.assertEqual(xs[-1],-32768)
        ir=self.cli('ir',source).stdout
        self.assertIn('sext i16',ir); self.assertIn('getelementptr i16',ir)
        self.assertNotIn('declare ptr @malloc',ir)

    def test_header_and_unsafe_pointer_boundaries(self):
        self.case('export fn f(p: ptr) -> u32 { return len(unsafe_view_i16(p, 1u32)); }','requires an explicit unsafe block')
        self.case('export fn f(p: ptr) -> unit { unsafe { let x:[i16] = unsafe_view_i16(p, 1u32); } }','slices cannot be stored')
        self.case('export fn bad(x: i16) -> i32 { return 7; }','narrow integers')
        p=self.source('export fn int() -> i32 { return 1; }')
        self.assertIn('not safe for a generated C/C++ header',self.cli('header',p,success=False).stderr)
        p=self.source('fn private_only() -> i32 { return 1; }')
        self.assertNotEqual(self.cli('shared',p,success=False).returncode,0)

    def link_instrumented(self,c,ir,b):
        library=os.environ.get('MORAINE_LLVM_LIBRARY')
        if library:
            from moraine import host_triple
            from moraine_llvm import emit_object
            obj=ir.with_suffix('.o');emit_object(library,ir,obj,host_triple(),pic=True)
            subprocess.run([CC,'-Wall','-Wextra','-Werror',c,obj,'-o',b],check=True)
        else:
            subprocess.run(['clang','-Wall','-Wextra','-Werror','-Wno-override-module',c,ir,'-o',b],check=True)

    def toolchain(self, folder, source, c, name='app'):
        obj=self.dir/(name+'.o');binary=self.dir/name
        self.cli('obj',source,'-o',obj)
        subprocess.run([CC,'-Wall','-Wextra','-Werror','-I',folder,c,obj,'-o',binary],check=True)
        return binary

    def test_resource_report_real_file(self):
        sample=ROOT/'examples/resource-report'
        self.cli('header',sample/'main.mor','-o',self.dir/'report.h')
        app=self.toolchain(self.dir,sample/'main.mor',sample/'host.c')
        run=self.run_native(app)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertEqual(run.stdout,b'normal=42 early=-2 open_failed=-1 empty=-3 opens=3 closes=3 reads=2 duplicate=0\n')

    def test_defer_capture_order_and_loop(self):
        p=self.source("""
        extern "C" fn track(n: i32) -> unit;
        extern "C" fn read_trace() -> i32;
        fn early() -> i32 {
            unsafe {
                defer track(1);
                var value: i32 = 2;
                defer track(value);
                value = 9;
                if true {
                    defer track(3);
                    return read_trace();
                }
            }
            return -1;
        }
        export fn test() -> i32 {
            let captured: i32 = early();
            if captured != 0 { return -1; }
            unsafe {
                var i: i32 = 4;
                while i < 6 {
                    defer track(i);
                    i = i + 1;
                }
            }
            return 1;
        }
        """)
        c=self.dir/'track.c';c.write_text("""
        static int trace;
        void track(int n){trace=trace*10+n;}
        int read_trace(void){return trace;}
        extern int test(void);
        int main(void){int result=test(); return result!=1 || trace!=32145;}
        """)
        b=self.toolchain(self.dir,p,c)
        self.assertEqual(self.run_native(b).returncode,0)

    def test_defer_diagnostics(self):
        self.case('fn f() -> unit { defer 22; }','defer requires a named function call')
        self.case('fn g() -> i32 { return 1; } fn f() -> unit { defer g(); }','cleanup must return unit')
        self.case('extern "C" fn close() -> unit; fn f() -> unit { defer close(); }','requires an explicit unsafe block')
        self.case('fn g(n:i32) -> unit {} fn f() -> unit { defer g(2u32); }','expected i32, found u32')

    def test_module_diamond_and_namespace(self):
        (self.dir/'common.mor').write_text('pub fn value() -> i32 { return 7; }')
        for name in ('a','b'):
            (self.dir/(name+'.mor')).write_text('import c "common.mor"; fn private_value() -> i32 { return c.value(); } pub fn value() -> i32 {return private_value();}')
        p=self.source('import a "a.mor"; import b "b.mor"; export fn main() -> i32 { return a.value()+b.value(); }')
        ir=self.cli('ir',p).stdout
        self.assertEqual(ir.count('define internal i32 @m1.value()'),1)
        b=self.dir/'diamond';self.cli('build',p,'-o',b)
        self.assertEqual(self.run_native(b).returncode,14)

    def test_module_errors_and_source_attribution(self):
        q=self.dir/'bad.mor';q.write_text('fn secret() -> i32 {return 3;}')
        self.case('import a "bad.mor"; fn f() -> i32 {return a.secret();}','private or missing')
        self.case('import a "bad.mor"; import a "bad.mor";','duplicate module alias')
        self.case('import a "bad.mor"; import b "bad.mor";','already imported')
        self.case('import x "../a.mor";','not traverse')
        self.case('import x "missing.mor";','module file not found')
        self.case('fn f() -> i32 {return x.other();}','unknown module alias')
        symlink=self.dir/'alias.mor';symlink.symlink_to(q)
        self.case('import a "alias.mor";','cannot contain a symlink')
        q.write_text('import root "program.mor";')
        self.case('import a "bad.mor";','import cycle')
        q.write_text('export fn native() -> i32 {return 1;}')
        self.case('import a "bad.mor";','only the entry file')
        q.write_text('pub fn broken() -> i32 { return false; }')
        p=self.source('import a "bad.mor";')
        r=self.cli('check',p,success=False)
        self.assertIn('bad.mor:1:',r.stderr)
        self.assertIn('expected i32, found bool',r.stderr)
        q.write_text('pub fn broken() -> i32 { return root_private(); }')
        self.case('import a "bad.mor"; fn root_private() -> i32 {return 7;}','unknown function root_private')

    def test_owned_native_fixture_and_allocation_bounds(self):
        p=ROOT/'examples/owned-buffer.mor'
        self.cli('header',p,'-o',self.dir/'owned-buffer.h')
        b=self.toolchain(self.dir,p,ROOT/'examples/owned-buffer-host.c')
        proc=self.run_native(b)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(proc.stdout,b'write_move=7 early=-2 zero=-1 too_large=-1\n')
        for index in ['1u32','4294967295u32']:
            for stmt in ['return widen_u32(b[INDEX]) == 0u32;', 'b[INDEX] = 42u8; return false;']:
                with self.subTest(index=index,stmt=stmt):
                    p=self.source('fn probe() -> bool { using b=alloc_u8(1u32); '+stmt.replace('INDEX',index)+' } export fn main() -> i32 { if probe() { return 1; } return 0; }')
                    b=self.dir/'out-of-bounds';self.cli('build',p,'-o',b)
                    self.assertLess(self.run_native(b).returncode,0)

    def test_owned_instrumented_cleanup_and_oom(self):
        source=(ROOT/'examples/owned-buffer.mor').read_text()+"""
        export fn moraine_loop() -> u32 {
            var i: u32 = 0u32;
            using outer = alloc_u8(1u32);
            if !buffer_ok(outer) { return 99u32; }
            while i < 3u32 {
                using inner = alloc_u8(1u32);
                if !buffer_ok(inner) { return 98u32; }
                inner[0u32] = 1u8;
                outer[0u32] = outer[0u32] + inner[0u32];
                i = i + 1u32;
            }
            return widen_u32(outer[0u32]);
        }
        """
        generated=self.cli('ir',self.source(source)).stdout
        self.assertIn('declare ptr @calloc(i64, i64)',generated)
        self.assertIn('declare void @free(ptr)',generated)
        # Redirect only allocator symbol references; the LLVM ownership code is unchanged.
        ir=self.dir/'instrumented.ll'
        ir.write_text(generated.replace('@calloc(', '@checked_calloc(').replace('@free(', '@checked_free('))
        c=self.dir/'allocator.c';c.write_text(r"""
        #include <stddef.h>
        #include <stdint.h>
        #include <stdlib.h>
        #include <stdio.h>
        static unsigned attempts, allocs, frees, live, peak, wrong;
        static void *active[8];
        void *checked_calloc(size_t n, size_t width) {
            ++attempts;
            if (n==13) return NULL;
            void *p=calloc(n,width);
            if (!p) abort();
            for (size_t i=0;i<8;++i) if (!active[i]) {
                active[i]=p; ++allocs; ++live; if(live>peak) peak=live; return p;
            }
            abort();
        }
        void checked_free(void *p) {
            for(size_t i=0;i<8;++i) if (p && active[i]==p) {
                active[i]=NULL; ++frees; --live; free(p); return;
            }
            ++wrong;
        }
        extern int32_t moraine_buffer_demo(uint32_t,int32_t);
        extern uint32_t moraine_loop(void);
        int main(void) {
            if(moraine_buffer_demo(4,0)!=7 || live) return 1;
            if(moraine_buffer_demo(4,1)!=-2 || live) return 2;
            if(moraine_buffer_demo(13,0)!=-1 || live) return 3;
            if(moraine_buffer_demo(0,0)!=-1 || moraine_buffer_demo(1048577,0)!=-1) return 4;
            if(moraine_buffer_demo(1048576,0)!=7 || live) return 5;
            if(moraine_loop()!=3 || live) return 6;
            printf("attempts=%u allocs=%u frees=%u live=%u peak=%u bad_free=%u\n",
                   attempts,allocs,frees,live,peak,wrong);
            return attempts!=8 || allocs!=7 || frees!=7 || live || peak!=2 || wrong;
        }
        """)
        b=self.dir/'instrumented'
        self.link_instrumented(c,ir,b)
        proc=self.run_native(b)
        self.assertEqual(proc.returncode,0,(proc.stdout,proc.stderr))
        self.assertEqual(proc.stdout,b'attempts=8 allocs=7 frees=7 live=0 peak=2 bad_free=0\n')

    def test_owned_static_errors(self):
        for body,msg in [
            ('using a=alloc_u8(1u32); free a; free a;','owned buffer was freed'),
            ('using a=alloc_u8(1u32); free a; a[0u32]=2u8;','owned buffer was freed'),
            ('using a=alloc_u8(1u32); free a; let x:u8=a[0u32];','owned buffer was freed'),
            ('using a=alloc_u8(1u32); using b=move a; let x:u8=a[0u32];','owned buffer was moved'),
            ('using a=alloc_u8(1u32); using b=move a; free a;','owned buffer was moved'),
            ('using a=alloc_u8(1u32); using b=move a; using c=move a;','owned buffer was moved'),
            ('using a=alloc_u8(1u32); let x:u32=a;','cannot be copied, passed or returned'),
            ('using a=alloc_u8(1u32); return a;','cannot be copied, passed or returned'),
            ('using a=alloc_u8(1u32); if true { free a; }','inconsistent ownership'),
            ('using a=alloc_u8(1u32); while true { using b=move a; }','same-scope'),
            ('using a=alloc_u8(1u32); let x:u32=len(slice(a,0u32,1u32));','cannot be borrowed'),
            ('using a=alloc_u8(1);','expected u32, found i32'),
            ('using a=alloc_u8(1u32); a[0u32]=3;','expected u8, found i32'),
            ('using a=alloc_u8(1u32); {','expected an expression'),
        ]:
            with self.subTest(body=body):
                self.case('fn main() -> unit { '+body+' }', 'block that declared this owner' if msg=='same-scope' else msg)

    def test_explicit_unsafe_allocator_abi_remains_available(self):
        p=self.source("""
        extern "C" fn calloc(n: u64, size: u64) -> ptr;
        extern "C" fn free(p: ptr) -> unit;
        export fn main() -> i32 {
            unsafe {
                let raw: ptr = calloc(1u64, 1u64);
                if raw == null_ptr() { return 1; }
                free(raw);
            }
            using owned = alloc_u8(1u32);
            if !buffer_ok(owned) { return 2; }
            return 0;
        }
        """)
        binary=self.dir/'own-and-raw'
        self.cli('build',p,'-o',binary)
        self.assertEqual(self.run_native(binary).returncode,0)
        self.case('extern "C" fn calloc(n:u32,k:u32) -> ptr; fn f() -> unit { using a=alloc_u8(1u32); }','standard C signature')

    def test_borrow_packet_native_and_no_copy(self):
        folder=ROOT/'examples/borrow-packet';p=folder/'main.mor'
        self.cli('header',p,'-o',self.dir/'borrow-packet.h')
        binary=self.toolchain(self.dir,p,folder/'host.c')
        run=self.run_native(binary)
        self.assertEqual((run.returncode,run.stdout),(0,b'checksum=32 truncated=-2 malformed=-2 invalid_alloc=-1\n'))
        generated=self.cli('ir',p).stdout
        self.assertEqual(generated.count('call ptr @calloc('),1)
        self.assertNotIn('memcpy',generated)
        self.assertNotIn('memmove',generated)
        self.assertIn('call { i1, i32 } @m1.process({ ptr, i32 }',generated)
        ir=self.dir/'instrumented.ll'
        ir.write_text(generated.replace('@calloc(', '@counted_alloc(').replace('@free(', '@counted_free('))
        c=self.dir/'observe.c';c.write_text(r"""
        #include <stddef.h>
        #include <stdio.h>
        #include <stdlib.h>
        static unsigned attempts, opens, closes, bad_free;
        static void *active;
        void *counted_alloc(size_t n,size_t w) {
            ++attempts;
            if(n==13) return NULL;
            if(active) abort();
            active=calloc(n,w);
            if(active) ++opens;
            return active;
        }
        void counted_free(void *p) {
            if(!active || p!=active) { ++bad_free; return; }
            ++closes;active=NULL;free(p);
        }
        extern int moraine_packet_demo(unsigned,int);
        int main(void) {
            if(moraine_packet_demo(3,0)!=32 || active) return 1;
            if(moraine_packet_demo(1,0)!=-2 || active) return 2;
            if(moraine_packet_demo(3,1)!=-2 || active) return 3;
            if(moraine_packet_demo(0,0)!=-1 || active) return 4;
            if(moraine_packet_demo(13,0)!=-1 || active) return 5;
            printf("attempts=%u opens=%u closes=%u live=%u bad=%u\n",attempts,opens,closes,active!=NULL,bad_free);
            return attempts!=4 || opens!=3 || closes!=3 || bad_free;
        }
        """)
        b=self.dir/'packet-observed'
        self.link_instrumented(c,ir,b)
        observed=self.run_native(b)
        self.assertEqual((observed.returncode,observed.stdout),(0,b'attempts=4 opens=3 closes=3 live=0 bad=0\n'))

    def test_borrow_static_aliasing_and_lifetime(self):
        defs="""
        fn read(x: borrow [u8]) -> u8 { return x[0u32]; }
        fn write(x: borrow mut [u8]) -> u8 { x[0u32]=1u8; return 2u8; }
        fn mixed(a: borrow [u8], b: borrow mut [u8]) -> unit {}
        fn exclusive(a: borrow mut [u8], b: borrow mut [u8]) -> unit {}
        fn mut_arg(a: borrow mut [u8], b: u8) -> unit {}
        fn read_arg(a: borrow [u8], b: u8) -> unit {}
        fn cleanup(a: borrow [u8]) -> unit {}
        """
        for snippet,msg in [
            ('mixed(borrow data, borrow mut data);','conflicting borrow'),
            ('exclusive(borrow mut data, borrow mut data);','conflicting borrow'),
            ('read_arg(borrow data, write(borrow mut data));','conflicting borrow'),
            ('mut_arg(borrow mut data, read(borrow data));','conflicting borrow'),
            ('mut_arg(borrow mut data, data[0u32]);','conflicting borrow'),
            ('mut_arg(borrow mut data, widen_u32(data[0u32]));','conflicting borrow'),
            ('let a:u8=read(data);','explicit borrow argument'),
            ('let a:u8=read(borrow mut data);','mode must match'),
            ('defer cleanup(borrow data);','defer cannot retain'),
            ('free data;let a:u8=read(borrow data);','owned buffer was freed'),
            ('using moved=move data;let a:u8=read(borrow data);','owned buffer was moved'),
            ('let a:borrow [u8]=borrow data;','borrowed views cannot be stored'),
            ('let a:[u8; 1]=[1u8];let v:u8=read(borrow a);','requires an owned buffer'),
        ]:
            with self.subTest(snippet=snippet):
                self.case(defs+'fn entry() -> unit { using data=alloc_u8(2u32); '+snippet+' }',msg)
        for source,msg in [
            ('fn f(x:borrow [u8]) -> unit { x[0u32]=7u8; }','read-only borrow'),
            ('fn f(x:borrow [u8]) -> unit { let v:u8=write(borrow mut x); }','cannot mutably reborrow'),
            ('fn f(x:borrow mut [u8]) -> unit { exclusive(borrow mut x,borrow mut x); }','conflicting borrow'),
            ('fn f(x:borrow mut [u8]) -> unit { using y=move x; }','expected an owned buffer'),
            ('fn f(x:borrow mut [u8]) -> unit { free x; }','expected an owned buffer'),
            ('fn f(x:borrow [u8]) -> borrow [u8] { return borrow x; }','cannot be returned'),
            ('fn f(x:borrow [u8]) -> unit { let v:u32=len(slice(x,0u32,1u32)); }','cannot escape'),
            ('export fn f(x:borrow [u8]) -> i32 { return 2; }','C ABI boundary'),
            ('export fn f() -> outcome { return err(1); }','C ABI boundary'),
            ('fn f() -> i32 { match ok(1) { ok(n) { return n; } } }',"expected 'err'"),
            ('fn f() -> outcome { return ok(false); }','expected i32, found bool'),
            ('fn f() -> i32 { match 1 { ok(n) { return n; } err(e) { return e; } } }','expected outcome'),
        ]:
            with self.subTest(source=source): self.case(defs+source,msg)

    def test_borrow_order_branches_and_bounds(self):
        defs="""
        fn update(b: borrow mut [u8]) -> u8 { b[0u32] = b[0u32]+1u8; return b[0u32]; }
        fn second(v:u8,b:borrow mut [u8]) -> u8 {
            if v==1u8 { return update(borrow mut b); }
            return 0u8;
        }
        fn read(b:borrow [u8],i:u32) -> u8 { return b[i]; }
        fn bad_write(b:borrow mut [u8],i:u32) -> unit { b[i]=3u8; }
        fn length(b:borrow [u8]) -> u32 { return len(b); }
        """
        source=defs+"""export fn main() -> i32 {
          using empty=alloc_u8(0u32);
          if length(borrow empty)!=0u32 { return 9; }
          using data=alloc_u8(1u32);
          let v:u8=second(update(borrow mut data),borrow mut data);
          if v==2u8 { return widen_i32(read(borrow data,0u32)); } return 1;
        }"""
        b=self.dir/'sequential';self.cli('build',self.source(source),'-o',b)
        self.assertEqual(self.run_native(b).returncode,2)
        for tail in ['return widen_i32(read(borrow data,1u32));','bad_write(borrow mut data,4294967295u32); return 0;']:
            with self.subTest(tail=tail):
                source=defs+'export fn main() -> i32 { using data=alloc_u8(1u32); '+tail+' }'
                self.cli('build',self.source(source),'-o',b)
                self.assertLess(self.run_native(b).returncode,0)

    def project(self,*args,**kw):
        return subprocess.run([*CLI,'project',*map(str,args)],cwd=self.dir,capture_output=True,timeout=20,**kw)

    def setup_morstat(self):
        example=self.dir/'sample project'
        shutil.copytree(ROOT/'examples/morstat',example,ignore=shutil.ignore_patterns('.moraine'))
        return example

    def test_morstat_project_and_real_cli_from_another_directory(self):
        example=self.setup_morstat()
        for action in ('check','build'):
            run=self.project(action,'--project',example)
            self.assertEqual(run.returncode,0,run.stderr)
        binary=example/'.moraine'/'morstat'
        sample=self.dir/'有 空格.bin'
        sample.write_bytes(b'A\0\n\xff')
        run=self.project('run','--project',example,'--',sample.name)
        self.assertEqual((run.returncode,run.stdout),(0,b'bytes=4 newlines=1 sum64=330\n'))
        empty=self.dir/'empty'
        empty.write_bytes(b'')
        run=self.run_native(binary,empty.name)
        self.assertEqual((run.returncode,run.stdout),(0,b'bytes=0 newlines=0 sum64=0\n'))
        dashed=self.dir/'-logs'
        dashed.write_bytes(b'x\r\n\nx')
        run=self.run_native(binary,'--',dashed.name)
        self.assertEqual((run.returncode,run.stdout),(0,b'bytes=5 newlines=2 sum64=273\n'))
        self.assertIn(b'Usage:',self.run_native(binary,'--help').stdout)
        self.assertEqual(self.run_native(binary).returncode,2)
        self.assertEqual(self.run_native(binary,'--unknown').returncode,2)
        self.assertEqual(self.run_native(binary,'missing').returncode,3)
        self.assertEqual(self.run_native(binary,'.').returncode,3)
        fifo=self.dir/'fifo';os.mkfifo(fifo)
        self.assertEqual(subprocess.run([binary,fifo],timeout=3,capture_output=True).returncode,3)
        fd_r,fd_w=os.pipe()
        os.close(fd_r)
        try:
            broken=subprocess.run([binary,sample],cwd=self.dir,stdout=fd_w,stderr=subprocess.PIPE,timeout=3)
            self.assertEqual(broken.returncode,5)
        finally:os.close(fd_w)

    def test_project_manifest_path_safety(self):
        example=self.setup_morstat()
        manifest=example/'moraine.json'
        valid=manifest.read_text()
        for content,msg in [
            ('{"version":1,"name":"x","entry":"../outside.mor"}',b'relative'),
            ('{"version":1,"name":"../x","entry":"main.mor"}',b'invalid manifest name'),
            ('{"version":1,"name":"x","entry":"/etc/a.mor"}',b'relative'),
            ('{"version":1,"name":"x","entry":"main.mor","scripts":{}}',b'no dependencies or scripts'),
            ('{"version":1,"name":"x","name":"y","entry":"main.mor"}',b'duplicate manifest key'),
        ]:
            with self.subTest(content=content):
                manifest.write_text(content)
                run=self.project('check','--project',example)
                self.assertNotEqual(run.returncode,0)
                self.assertIn(msg,run.stderr)
        manifest.write_text(valid)
        entry=example/'main.mor'; moved=self.dir/'outside.mor';entry.rename(moved);entry.symlink_to(moved)
        self.assertIn(b'may not contain a symbolic link',self.project('check','--project',example).stderr)
        entry.unlink();moved.rename(entry)
        build=example/'.moraine';build.symlink_to(self.dir,target_is_directory=True)
        self.assertIn(b'must be a real directory',self.project('build','--project',example).stderr)
        build.unlink();build.mkdir()
        target=self.dir/'untouched';target.write_text('untouched')
        output=build/'morstat';output.symlink_to(target)
        self.assertIn(b'non-symlink',self.project('build','--project',example).stderr)
        self.assertEqual(target.read_text(),'untouched')
        manifest.unlink();manifest.symlink_to(target)
        self.assertNotEqual(self.project('check','--project',example).returncode,0)
        self.assertEqual(target.read_text(),'untouched')

    def test_std_core_is_independent_and_optional(self):
        p=self.source('import core "std:core"; export fn check(data:u64) -> u32 { if core.is_byte(data) {return 1u32;}return 0u32; }')
        for triple,machine in [('x86_64-unknown-linux-gnu',62),('aarch64-unknown-none-elf',183)]:
            obj=self.dir/'portable.o';self.cli('obj',p,'--target',triple,'-o',obj)
            self.assertEqual(int.from_bytes(obj.read_bytes()[18:20],'little'),machine)
            self.assertFalse(subprocess.check_output(['nm','-u',obj],text=True).strip())
        p=self.source('import io "std:io"; fn f() -> i32 {return io.close(2);}')
        failure=self.cli('check',p,success=False)
        self.assertNotEqual(failure.returncode,0)
        self.assertIn('requires export fn moraine_main',failure.stderr)
        failure=self.cli('shared',p,success=False)
        self.assertIn('not shared libraries',failure.stderr)
        self.case('import x "std:unknown";','module path must be relative')

    def test_project_expected_results_and_no_script_hook(self):
        import json
        example=self.setup_morstat()
        actual=self.project('test','--project',example)
        self.assertEqual(actual.returncode,0,actual.stderr)
        self.assertIn(b'3/3 project tests passed',actual.stdout)
        manifest=example/'moraine.json'
        config=json.loads(manifest.read_text())
        config['tests'][0]['stdout']='wrong'
        manifest.write_text(json.dumps(config))
        wrong=self.project('test','--project',example)
        self.assertEqual(wrong.returncode,1)
        self.assertIn(b'FAIL two lines: stdout:',wrong.stdout)
        self.assertIn(b'2/3 project tests passed',wrong.stdout)
        config['tests'][0]['command']='touch evil-marker'
        manifest.write_text(json.dumps(config))
        denied=self.project('test','--project',example)
        self.assertEqual(denied.returncode,1)
        self.assertIn(b'no commands or hooks',denied.stderr)
        self.assertFalse((example/'evil-marker').exists())

    def test_debug_build_produces_real_line_tables(self):
        example=self.setup_morstat()
        ir=self.cli('ir','--debug',example/'main.mor').stdout
        self.assertIn('!DILocation(line:',ir)
        self.assertIn('!DIFile(filename: "main.mor"',ir)
        self.assertIn('!DIFile(filename: "io.mor"',ir)
        actual=self.project('build','--debug','--project',example)
        self.assertEqual(actual.returncode,0,actual.stderr)
        binary=example/'.moraine'/'morstat-debug'
        run=self.run_native(binary,example/'fixtures/letters.txt')
        self.assertEqual((run.returncode,run.stdout),(0,b'bytes=4 newlines=2 sum64=151\n'))
        if sys.platform=='darwin':
            symbols=Path(str(binary)+'.debug')
            self.assertTrue(symbols.is_file())
            decoded=subprocess.check_output(['dwarfdump','--debug-line',symbols],text=True)
        else:
            decoded=subprocess.check_output(['readelf','--debug-dump=decodedline',binary],text=True)
        self.assertIn('main.mor',decoded)
        self.assertIn('io.mor',decoded)

    def test_debug_scalar_bindings_and_cross_file_breakpoint(self):
        helper=self.dir/'math.mor'
        helper.write_text('pub fn calculate(input: i32) -> i32 {\n    var total: i32 = input + 2;\n    if total > 0 {\n        let total: u32 = 9u32;\n        let active: bool = true;\n        if active {\n            let value: u32 = total + 1u32;\n        }\n    }\n    total = total + 1;\n    return total;\n}\n')
        main=self.source('import math "math.mor";\nexport fn main() -> i32 {\n    return math.calculate(40);\n}\n')
        ir=self.cli('ir','--debug',main).stdout
        self.assertIn('emissionKind: FullDebug',ir)
        self.assertIn('DILocalVariable(name: "input", arg: 1',ir)
        self.assertEqual(ir.count('DILocalVariable(name: "total"'),2)
        self.assertIn('DILexicalBlock',ir)
        self.assertNotIn('DILocalVariable',self.cli('ir',main).stdout)
        binary=self.dir/'test-debug'
        self.cli('build','--debug',main,'-o',binary)
        self.assertEqual(self.run_native(binary).returncode,43)
        symbols=Path(str(binary)+'.debug') if sys.platform=='darwin' else binary
        command=['dwarfdump','--debug-info',symbols] if sys.platform=='darwin' else ['readelf','--debug-dump=info',symbols]
        decoded=subprocess.check_output(command,text=True)
        if sys.platform!='darwin':
            decoded+=subprocess.check_output(['readelf','--debug-dump=decodedline',binary],text=True)
        for word in ('DW_TAG_formal_parameter','DW_TAG_variable','DW_TAG_lexical_block','input','total','active','math.mor'):
            self.assertIn(word,decoded)

    def test_source_never_overwritten(self):
        p=self.source('fn f() -> unit {}')
        r=self.cli('ir',p,'-o',p,success=False)
        self.assertNotEqual(r.returncode,0)
        self.assertEqual(p.read_text(),'fn f() -> unit {}')

if __name__ == '__main__':
    unittest.main()
