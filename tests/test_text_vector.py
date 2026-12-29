"""Resource-vector transfer, bounded capacity, exact native destruction and stable interfaces."""
import json,os,pathlib,re,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIX=ROOT/'examples/text-vector'
class TextVectorTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def pack(self,source,name):
        a=self.root/(name+'.morpkg');self.cmd(CLI,'package','pack','--project',source,'-o',a);return a
    def test_cross_package_and_chinese(self):
        archive=self.pack(FIX/'provider','text')
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'b570ecb1d395273395adc39aa6402cd20c6434292bd41d39ebf59ebb33ff341f')
        self.assertEqual(next(x for x in report['interface']['functions'] if x['name']=='cache')['instances'][0]['return'],'outcome<vec_string_utf8,u8>')
        old=self.pack(ROOT/'examples/generic-vector/provider','old')
        self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],'d576b23b9829f7cff6829c733440501ff9f97a7e0a8aee2421a11055e8ed8f5c')
        for name in ('app','zh-app'):
            app=self.root/name;shutil.copytree(FIX/name,app)
            zh=app/'main.zh'
            if zh.exists():(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
            self.cmd(CLI,'project','lock','--project',app)
            expected='第二条😀\n1\n'.encode() if zh.exists() else '第二条😀\n13\n'.encode()
            self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expected)
            if zh.exists():
                self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expected)
                lock=(app/'moraine.lock').read_bytes()
                zh.write_text(zh.read_text().replace('取出文本(列表, 文本值)','追加元素(列表, 1u8)'))
                err=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh,code=1).stderr.decode()
                self.assertIn('main.zh:',err);self.assertIn('textvec_push_move',err)
                self.assertEqual((app/'moraine.lock').read_bytes(),lock)
            else:
                self.assertIn(b'1/1',self.cmd(CLI,'project','test','--project',app,'--locked').stdout)
                cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('heap');(app/'moraine.json').write_text(json.dumps(cfg))
                self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
                self.cmd(CLI,'project','check','--project',app,code=1)
        direct=self.root/'direct.zh';direct.write_text('''函数 主() 返回 整数
    设 列表: 向量<文本> = 向量<文本>()
    设 文本值: 文本 = "中文"
    常量 已转入: 布尔 = 转入文本(列表, 文本值)
    若 已转入
        常量 已取出: 布尔 = 取出文本(列表, 文本值)
        若 已取出
            输出 文本值
            返回 0
    返回 1
''')
        self.assertEqual(self.cmd(CLI,'zh','run',direct).stdout,'中文\n'.encode())
    def test_type_and_borrow_failures(self):
        f=self.root/'bad.mor'
        pre='fn read(a:borrow [u8],b:bool)->unit{} fn view(a:borrow [u8])->unit{} '
        init='using q=vec::<string_utf8>();using t=string_utf8();'
        for body,msg in [
            (init+'if vec_push(q,1u8){}','textvec_push_move'),
            (init+'let r:outcome<u8,u8> = vec_take(q);','textvec_push_move'),
            (init+'let n:u32=q[0u32];','cannot be indexed'),
            (init+'q[0u32]=1u8;','cannot be indexed'),
            (init+'view(borrow q);','resource vectors cannot be borrowed'),
            (init+'read(borrow t,textvec_push_move(q,t));','conflicting borrow'),
            (init+'read(borrow t,textvec_copy_at(q,0u32,t));','conflicting borrow'),
            (init+'read(borrow t,textvec_replace_move(q,0u32,t));','conflicting borrow'),
            (init+'read(borrow t,textvec_pop_move(q,t));','conflicting borrow'),
            (init+'using w=move q; if textvec_push_move(q,t){}','was moved'),
            (init+'free t; if textvec_push_move(q,t){}','was freed'),
            (init+'if textvec_push_move(q,move t){}','live named text owner'),
            (init+'if textvec_push_move(q,q){}','requires string_utf8'),
            ('using q=vec::<u8>();using t=string_utf8();if textvec_push_move(q,t){}','expected vec<string_utf8>'),
            ('using q:vec<u8> = vec::<string_utf8>();','expected vec_u8')]:
            f.write_text(pre+'export fn main()->i32{'+body+'return 0;}')
            self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        for source,msg in [('owned struct Cache{items:vec<string_utf8>} fn f(c:borrow Cache)->unit{}','owning text vector fields'),
                           ('fn f<T:integer>(x:T)->outcome<vec<T>,u8>{using v=vec::<T>();using t=string_utf8();if textvec_push_move(v,t){}return ok::<vec<T>,u8>(move v);}','expected vec<string_utf8>')]:
            f.write_text(source);self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
    def test_real_native_ownership_faults(self):
        f=self.root/'native.mor';f.write_text("""fn build(mode:i32)->outcome<vec<string_utf8>,u8>{
 using q=vec::<string_utf8>();using t=string_utf8();
 if !str_append(t,"a"){return err::<vec<string_utf8>,u8>(1u8);}
 if !textvec_push_move(q,t){if len(t)!=1u32{return err::<vec<string_utf8>,u8>(9u8);}return err::<vec<string_utf8>,u8>(2u8);}
 if len(t)!=0u32{return err::<vec<string_utf8>,u8>(9u8);}
 if !str_append(t,"b"){return err::<vec<string_utf8>,u8>(3u8);}
 if !textvec_push_move(q,t){return err::<vec<string_utf8>,u8>(9u8);}
 if mode==4{return err::<vec<string_utf8>,u8>(4u8);}
 return ok::<vec<string_utf8>,u8>(move q);
}
export fn scenario(mode:i32)->i32{
 using r=build(mode);
 if mode==2{free r;return 0;}
 if mode==3{return 0;}
 match move r{ok(q){
   using text=string_utf8();
   if !textvec_pop_move(q,text){return 9;}
   if text[0u32]!=98u8{return 9;}
   if textvec_pop_move(q,text){return 9;}
   if len(q)!=1u32{return 9;}
   if textvec_payload_capacity(q)!=8u32{return 9;}
   if mode==1{if !textvec_push_move(q,text){return 9;}vec_clear(q);}
   return 0;
 }err(e){if e==1u8{return 1;}if e==2u8{return 2;}if e==3u8{return 3;}if e==4u8{return 4;}return 9;}}
}
""")
        ir=self.cmd(CLI,'ir',f).stdout.decode().replace('@free(','@fixture_free(')
        self.assertIn('moraine_textvec_drop',ir)
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtime=self.root/'runtime.o';self.cmd('cc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib/vector.c','-o',runtime)
        c=self.root/'harness.c';c.write_text("""#include <stdlib.h>
static void*live[8];static int calls,n,drops,order[8],fail,bad;
void*fixture_realloc(void*p,size_t s){int id=0;if(p){for(id=1;id<=n;id++)if(live[id]==p)break;if(id>n){bad=1;return NULL;}}
 if(++calls==fail)return NULL;void*q=realloc(p,s);if(q){if(!p)id=++n;live[id]=q;}return q;}
void fixture_free(void*p){if(!p)return;int i;for(i=1;i<=n;i++)if(live[i]==p)break;if(i>n){bad=1;return;}
 live[i]=NULL;order[drops++]=i;free(p);}
int scenario(int);
static int check(int mode,int f,int expected,int allocated,const int*seq){
 calls=n=drops=bad=0;fail=f;
 if(scenario(mode)!=expected||bad||n!=allocated||drops!=n||calls!=(f?f:3))return 1;
 for(int i=0;i<n;i++)if(order[i]!=seq[i])return 1;return 0;
}
int main(void){
 for(int mode=0;mode<=4;mode++)if(check(mode,0,mode==4?4:0,3,(int[]){3,1,2}))return 1+mode;
 if(check(0,1,1,0,(int[]){0}))return 10;
 if(check(0,2,2,1,(int[]){1}))return 11;
 if(check(0,3,3,2,(int[]){1,2}))return 12;
 return 0;}
""")
        binary=self.root/'run';self.cmd('cc',c,obj,runtime,'-o',binary);self.cmd(binary)
    def test_runtime_pointer_identity_and_bounds(self):
        c=self.root/'runtime.c';c.write_text("""#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct text{unsigned char*data;uint32_t len,cap;};
struct v{struct text*data;uint32_t len,cap,bytes;};
static int fail,calls,freed,allocs,bad;
void*fixture_realloc(void*p,size_t n){calls++;if(fail)return NULL;void*q=realloc(p,n);if(q&&!p)allocs++;return q;}
void fixture_free(void*p){if(p){freed++;free(p);}}
int moraine_str_append(struct text*,const unsigned char*,uint32_t);
int moraine_textvec_reserve(struct v*,uint32_t);
int moraine_textvec_push_move(struct v*,struct text*);
int moraine_textvec_pop_move(struct v*,struct text*);
int moraine_textvec_at_len(const struct v*,uint32_t,uint32_t*);
int moraine_textvec_clear(struct v*);
int moraine_textvec_drop(struct v*);
int main(void){
 struct v q={0};struct text t={0},out={0};const unsigned char value[]={0,0xf0,0x9f,0x98,0x80};
 if(!moraine_str_append(&t,value,sizeof value))return 1;
 void*original=t.data;fail=1;
 if(moraine_textvec_push_move(&q,&t)||t.data!=original||t.len!=sizeof value||q.data||q.len||q.cap||q.bytes)return 2;
 fail=0;if(!moraine_textvec_push_move(&q,&t)||t.data||t.len||t.cap||q.data[0].data!=original)return 3;
 uint32_t n=99;if(!moraine_textvec_at_len(&q,0,&n)||n!=sizeof value||moraine_textvec_at_len(&q,1,&n)||n!=sizeof value)return 4;
 if(!moraine_textvec_pop_move(&q,&out)||out.data!=original||memcmp(out.data,value,sizeof value)||q.len||q.bytes)return 5;
 if(moraine_textvec_pop_move(&q,&out)||out.data!=original)return 6;
 if(!moraine_textvec_push_move(&q,&out)||out.data)return 7;
 for(int i=1;i<8;i++)if(!moraine_textvec_push_move(&q,&t))return 8;
 if(!moraine_str_append(&t,value,sizeof value))return 9;
 original=t.data;void*old=q.data;fail=1;
 if(moraine_textvec_push_move(&q,&t)||t.data!=original||q.data!=old||q.len!=8||q.cap!=8)return 10;
 fail=0;if(!moraine_textvec_push_move(&q,&t))return 11;
 if(!moraine_textvec_clear(&q)||q.len||q.bytes||q.cap<9)return 12;
 for(int i=0;i<4096;i++)if(!moraine_textvec_push_move(&q,&t))return 13;
 if(moraine_textvec_push_move(&q,&t)||moraine_textvec_reserve(&q,UINT32_MAX)||q.len!=4096||q.cap!=4096)return 14;
 if(!moraine_textvec_clear(&q))return 15;
 static unsigned char large[1048576];memset(large,'x',sizeof large);
 if(!moraine_str_append(&t,large,sizeof large)||!moraine_textvec_push_move(&q,&t)||q.bytes!=1048576)return 16;
 if(!moraine_str_append(&t,value,sizeof value))return 17;
 original=t.data;if(moraine_textvec_push_move(&q,&t)||t.data!=original||q.bytes!=1048576||q.len!=1)return 18;
 if(!moraine_textvec_pop_move(&q,&out)||q.bytes||out.len!=1048576)return 19;
 if(!moraine_textvec_drop(&q)||q.data||q.len||q.cap||q.bytes)return 20;
 fixture_free(out.data);fixture_free(t.data);
 return allocs==freed?0:21;
}
""")
        runtime=self.root/'runtime.o';self.cmd('cc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib/vector.c','-o',runtime)
        binary=self.root/'run';self.cmd('cc',c,runtime,'-o',binary);self.cmd(binary)
    def test_lsp_fmt(self):
        f=self.root/'main.mor';source='''export fn main()->i32{
 using q:vec<string_utf8> = vec::<string_utf8>();
 using text=string_utf8();
 if !textvec_push_move(q,text){return 1;}
 if !textvec_pop_move(q,text){return 2;}
 return 0;
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(before,f.read_bytes());self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        result=c.ask('completion',f,p(source,'vec::<string_utf8>',len('vec::<')))['result'];self.assertIn('string_utf8',{i['label'] for i in result})
        h=c.ask('hover',f,p(source,'textvec_push_move',5))['result'];self.assertIn('Failure preserves both',json.dumps(h))
        c.change(f,2,{'text':source.replace('textvec_pop_move(q,text)','vec_push(q,1u8)')})
        self.assertTrue(any('textvec_push_move' in d['message'] for d in c.diag(f,2)))
