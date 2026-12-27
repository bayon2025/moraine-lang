"""Real integer-domain generic vector factories/views and width-parametric native storage."""
import json,os,pathlib,random,re,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIX=ROOT/'examples/generic-vector'
class GenericVectorTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def pack(self,source,name):
        a=self.root/(name+'.morpkg');self.cmd(CLI,'package','pack','--project',source,'-o',a);return a
    def test_native_generic_all_integer_widths(self):
        lib=self.root/'data.mor';shutil.copyfile(FIX/'provider/data.mor',lib)
        rng=random.Random(184);lines=['import data "data.mor";','export fn main()->i32{']
        for sign in ('i','u'):
            for width in (8,16,32,64):
                ty=sign+str(width);lo=-(1<<(width-1)) if sign=='i' else 0;hi=(1<<(width-(sign=='i')))-1
                samples=[lo,hi]+[rng.randint(lo,hi) for _ in range(24)]
                lit=lambda v:str(v)+ty
                lines += ['if true{',f'using r=data.make::<{ty}>({lit(lo)},{lit(hi)});','match move r{ok(v){']
                for value in samples[2:]:lines.append(f'if !vec_push(v,{lit(value)}){{return 1;}}')
                lines.append(f'if data.maximum::<{ty}>(borrow v,{lit(lo)})!={lit(hi)}{{return 2;}}')
                lines.append(f'data.replace_first::<{ty}>(borrow mut v,{lit(hi)});')
                samples[0]=hi
                for i,value in enumerate(samples):lines.append(f'if v[{i}u32]!={lit(value)}{{return 3;}}')
                for value in reversed(samples):lines.append(f'match vec_take(v){{ok(n){{if n!={lit(value)}{{return 4;}}}}err(e){{return 5;}}}}')
                maxcap=1048576//(width//8)
                lines += [f'if vec_reserve(v,{maxcap+1}u32){{return 6;}}',f'if !vec_reserve(v,{maxcap}u32){{return 7;}}',f'if vec_capacity(v)!={maxcap}u32{{return 8;}}','if len(v)!=0u32{return 9;}','match vec_take(v){ok(n){return 10;}err(e){if e!=1u8{return 11;}}}','}err(e){return 12;}}','}']
        # Legacy spelling interoperates with the generic constructor via canonical owner type.
        lines += ['using old:vec<u8> = vec::<u8>();if !vec_push(old,255u8){return 13;}match vec_pop(old){ok(n){if n!=255{return 14;}}err(e){return 15;}}return 0;}']
        f=self.root/'all.mor';f.write_text('\n'.join(lines));binary=self.root/'run'
        self.cmd(CLI,'build',f,'-o',binary);self.cmd(binary)
    def test_real_package_and_chinese(self):
        archive=self.pack(FIX/'provider','provider')
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'d576b23b9829f7cff6829c733440501ff9f97a7e0a8aee2421a11055e8ed8f5c')
        fn=next(x for x in report['interface']['functions'] if x['name']=='make')
        self.assertEqual([x['domain'] for x in fn['generic_domains']],['integer'])
        self.assertEqual({i['return'] for i in fn['instances']},{'outcome<vec_'+t+',u8>' for t in ('i8','i16','i32','i64','u8','u16','u32','u64')})
        old=self.pack(ROOT/'examples/borrow-record/provider','old')
        self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],'987b60437439336686c3ce84fdf50af9cc345788ac98232a1687bcb80d04645a')
        for name in ('app','zh-app'):
            app=self.root/name;shutil.copytree(FIX/name,app)
            zh=app/'main.zh'
            if zh.exists():(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
            self.cmd(CLI,'project','lock','--project',app)
            expect=b'1\n' if zh.exists() else b'18446744073709551615\n'
            self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expect)
            if zh.exists():
                self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expect)
                lock=(app/'moraine.lock').read_bytes()
                zh.write_text(zh.read_text().replace('make::<无符号长整数>(1u64','make::<长整数>(1u64'))
                err=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh,code=1).stderr.decode()
                self.assertIn('main.zh:',err);self.assertIn('expected i64',err);self.assertEqual((app/'moraine.lock').read_bytes(),lock)
            else:
                self.assertIn(b'1/1',self.cmd(CLI,'project','test','--project',app,'--locked').stdout)
                cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('heap');(app/'moraine.json').write_text(json.dumps(cfg))
                self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
                self.cmd(CLI,'project','check','--project',app,code=1)
    def test_type_alias_and_negative(self):
        shutil.copyfile(FIX/'provider/data.mor',self.root/'data.mor');f=self.root/'bad.mor'
        pre='import data "data.mor"; fn edit(a:borrow mut [i16],b:borrow [i16])->unit{} '
        for body,msg in [
            ('using v=vec::<f64>();','fixed-width integer'),
            ('using v=vec::<bool>();','fixed-width integer'),
            ('using v:vec<i16> = vec::<u16>();','expected vec_i16'),
            ('using v=vec::<i16>();if vec_push(v,1u16){}','expected i16'),
            ('using v=vec::<i16>();let n:u16=data.maximum::<u16>(borrow v,1u16);','borrow element type'),
            ('using v=vec::<i16>();edit(borrow mut v,borrow v);','conflicting borrow'),
            ('using v=vec::<i16>();using w=move v;let n:u32=len(v);','was moved'),
            ('using r:outcome<vec<i16>,u8> = data.make::<u16>(1u16,2u16);','expected outcome'),
            ('using v=vec::<i16>();let r:outcome<u16,u8> = vec_take(v);','expected outcome'),
            ('using v=vec::<i16>();let n:u32=data.maximum::<f32>(borrow v,1.0f32);','generic domain mismatch')]:
            f.write_text(pre+'export fn main()->i32{'+body+'return 0;}')
            self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        for text in ('fn f<T:float>(x:T)->outcome<vec<T>,u8>{return err::<vec<T>,u8>(1u8);}',
                     'fn f<T:number>(x:borrow [T],seed:T)->T{return seed;}',
                     'fn f<T:integer>(x:T)->outcome<vec<T>,u8>{using v=vec::<T>();if vec_push(v,true){}return ok::<vec<T>,u8>(move v);}'):
            f.write_text(text);self.cmd(CLI,'check',f,code=1)
        f.write_text('owned struct A{samples:vec<i64>} fn consume(a:A)->unit{} fn f()->unit{using v=vec::<i64>();using a=A(move v);consume(move a);}')
        self.cmd(CLI,'check',f)
        f.write_text('fn vec(x:i32)->i32{return x;} fn f()->i32{using v=vec::<i64>();return vec(7);}')
        self.cmd(CLI,'check',f)
    def test_native_runtime_failure_capacity_and_exact_release(self):
        f=self.root/'native.mor';f.write_text('''fn make<T:integer>(x:T)->outcome<vec<T>,u8>{
 using v=vec::<T>();var i:u32=0u32;while i<8u32{if !vec_push(v,x){return err::<vec<T>,u8>(1u8);}i=i+1u32;}
 if !vec_push(v,x){if len(v)!=8u32{return err::<vec<T>,u8>(9u8);}if v[0u32]!=x{return err::<vec<T>,u8>(9u8);}return err::<vec<T>,u8>(2u8);}
 return ok::<vec<T>,u8>(move v);
}
export fn scenario(mode:i32)->i32{
 if mode==1{using r=make::<i64>(-9223372036854775808i64);match move r{ok(v){if len(v)==9u32{return 0;}return 9;}err(e){if e==1u8{return 1;}if e==2u8{return 2;}return 9;}}}
 using r=make::<u16>(65535u16);match move r{ok(v){if len(v)==9u32{return 0;}return 9;}err(e){if e==1u8{return 1;}if e==2u8{return 2;}return 9;}}
}
''')
        ir=self.cmd(CLI,'ir',f).stdout.decode().replace('@free(','@fixture_free(')
        self.assertIn('moraine_vec_push_t(ptr',ir)
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtime=self.root/'runtime.o';self.cmd('cc','-Drealloc=fixture_realloc','-c',ROOT/'stdlib/vector.c','-o',runtime)
        c=self.root/'harness.c';c.write_text("""#include <stdint.h>
#include <stdlib.h>
#include <string.h>
static void*live;static int calls,fail,allocs,drops,bad;
void*fixture_realloc(void*p,size_t n){if(p!=live){bad=1;return NULL;}if(++calls==fail)return NULL;void*q=realloc(p,n);if(q){if(!p)allocs++;live=q;}return q;}
void fixture_free(void*p){if(p!=live||!p){bad=1;return;}free(p);live=NULL;drops++;}
int scenario(int);
static int check(int mode,int f){calls=allocs=drops=bad=0;fail=f;
 int r=scenario(mode);return r!=f||bad||live||allocs!=drops||calls!=(f?f:2);}
struct v{unsigned char*data;uint32_t len,cap;};
int moraine_vec_reserve_t(struct v*,uint32_t,uint32_t);
int moraine_vec_push_t(struct v*,const void*,uint32_t);
int moraine_vec_pop_t(struct v*,void*,uint32_t);
int main(void){
 for(int m=0;m<2;m++)for(int f=0;f<=2;f++)if(check(m,f))return 1;
 for(uint32_t w=1;w<=8;w*=2){
   struct v v={0};calls=0;fail=0;unsigned char value[8]={1,2,3,4,5,6,7,8},out[8]={0};
   for(int i=0;i<8;i++)if(!moraine_vec_push_t(&v,value,w))return 2;
   void*old=v.data;fail=2;
   if(moraine_vec_push_t(&v,value,w)||v.data!=old||v.len!=8||v.cap!=8)return 3;
   if(moraine_vec_reserve_t(&v,UINT32_MAX,w)||moraine_vec_reserve_t(&v,1,3))return 4;
   for(int i=0;i<8;i++)if(!moraine_vec_pop_t(&v,out,w)||memcmp(value,out,w))return 5;
   if(moraine_vec_pop_t(&v,out,w))return 6;
   fixture_free(v.data);if(bad||live)return 7;
 }
 return 0;}
""")
        binary=self.root/'run';self.cmd('cc',c,obj,runtime,'-o',binary);self.cmd(binary)
    def test_lsp_fmt_generic(self):
        shutil.copyfile(FIX/'provider/data.mor',self.root/'data.mor');f=self.root/'main.mor'
        source='''import data "data.mor";
fn run()->outcome<u32,u8>{
 using r:vec<i64> = try data.make::<i64>(1i64,2i64);
 let n:i64=try vec_take(r);
 using other=vec::<u16>();
 return ok::<u32,u8>(len(r));
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(before,f.read_bytes());self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        for text,part in [('make::<i64>','make::<'),('vec::<u16>','vec::<')]:
            result=c.ask('completion',f,p(source,text,len(part)))['result'];self.assertEqual({x['label'] for x in result},{'i8','i16','i32','i64','u8','u16','u32','u64'}|({'string_utf8'} if text.startswith('vec') else set()))
        h=c.ask('hover',f,p(source,'vec_take(r)',2))['result'];self.assertIn('typed outcome',json.dumps(h))
        d=c.ask('definition',f,p(source,'data.make',len('data.ma')))['result'];self.assertIn('data.mor',json.dumps(d))
        c.change(f,2,{'text':source.replace('vec<i64>','vec<u64>')});self.assertTrue(any('expected vec_u64' in x['message'] for x in c.diag(f,2)))
