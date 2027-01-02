"""Native and Chinese language integration, using the actual compiler."""
import unittest
import test_zh_stdlib as std

EX = std.ROOT / 'examples/zh-systems'
CLI = std.CLI


class Stage(unittest.TestCase):
    setUp = std.ChineseStdlibTests.setUp
    cmd = std.ChineseStdlibTests.cmd
    project = std.ChineseStdlibTests.project

    def test_vector(self):
        path = EX/'vector.zh'
        self.cmd(CLI,'zh','run',path)
        bad = self.root/'bad.zh'
        for invalid in ['借用 数据','借用 可变 数据']:
            code = path.read_text().replace('借用 可变 数据',invalid)
            if invalid.endswith('可变 数据'):
                code = code.replace('读取::<长整数>', '读取::<整数>')
            bad.write_text(code)
            self.cmd(CLI,'zh','check',bad,code=1)

    def test_import(self):
        lib = self.root/'policy.mor'
        main = self.root/'consumer.mor'
        source = (EX/lib.name).read_text()
        lib.write_text(source)
        main.write_text((EX/main.name).read_text())
        self.cmd(CLI,'fmt',main)
        self.cmd(CLI,'fmt','--check',main)
        binary = self.root/'consumer'
        self.cmd(CLI,'build',main,'-o',binary)
        self.cmd(binary)
        for old,new,why in [('pub trait','trait',b'private or missing'),
                            ('pub fn signed_valid','fn signed_valid',b'public implementation'),
                            ('signed_twice(x:i32)','signed_twice(x:u32)',b'signature mismatch')]:
            lib.write_text(source.replace(old,new))
            self.assertIn(why,self.cmd(CLI,'check',main,code=1).stderr)
        lib.write_text('import consumer "consumer.mor";\n'+source)
        self.assertIn(b'import cycle',self.cmd(CLI,'check',main,code=1).stderr)

    def test_pipe(self):
        code = (EX/'pipe.zh').read_text()
        for name,capacity,expected in [('single',1,0),('wrap',13,0),('invalid',0,3)]:
            app,path = self.project(name,code.replace('目标, 1u32)',f'目标, {capacity}u32)'),['heap','task.parallel'])
            self.cmd(CLI,'zh','run','--project',app,'--locked',path,code=expected)

    def test_defer(self):
        code = (EX/'defer.zh').read_text()
        app,path = self.project('cleanup',code,['args','fs.directory','file.write'])
        (self.root/'first').write_text('hello')
        self.cmd(CLI,'run','--project',app,'--directory','--file-write','--',self.root,'first','second','last')
        self.assertEqual((self.root/'last').read_text(),'hello')
        self.assertFalse((self.root/'second').exists())
        path.write_text(code.replace('延后 释放目录(目录)','延后 主()'))
        self.assertIn('无返回',self.cmd(CLI,'zh','lower','--project',app,path,code=1).stderr.decode())
        path = self.root/'borrow.zh'
        path.write_text("""函数 清理(内容: 借用 文本) 返回 无返回
    返回
函数 主() 返回 整数
    设 内容: 文本 = 文本()
    延后 清理(借用 内容)
    返回 0
""")
        self.assertIn(b'borrow',self.cmd(CLI,'zh','check',path,code=1).stderr)
        path.write_text(path.read_text().replace('延后','调用'))
        self.cmd(CLI,'zh','run',path)

    def test_editor(self):
        from moraine_lsp import Server,position
        server = Server(None)
        server.initialize({'rootUri':self.root.as_uri()})
        path = self.root/'main.zh'
        server.uris[path] = path.as_uri()
        def query(method,source,needle):
            server.documents[path] = {'text':source,'version':1}
            offset = source.index(needle)+len(needle)
            return server.language('textDocument/'+method,{
                'textDocument':{'uri':path.as_uri()},'position':position(source,offset)})
        code = (EX/'rules.zh').read_text()
        self.assertEqual({x['label'] for x in query('completion',code,'若 元素.')},{'合法','翻倍'})
        self.assertEqual(query('definition',code,'若 元素.合')['range']['start']['line'],1)
        self.assertIn('布尔',query('hover',code,'若 元素.合')['contents']['value'])
        self.assertIn('数值规则',query('signatureHelp',code,'处理::<整数>(')['signatures'][0]['label'])
        vec = (EX/'vector.zh').read_text()
        self.assertEqual(query('signatureHelp',vec,'序列.交换::<长整数>(借用 可变 数据, ')['activeParameter'],1)
        pipe = (EX/'pipe.zh').read_text()
        self.assertIn('并行流水线',[x['label'] for x in query('completion',pipe,'匹配 并行流')])
        self.assertEqual(query('signatureHelp',pipe,'并行流水线(加一, ')['activeParameter'],1)

    def test_channel(self):
        src = EX/'channel.zh'
        self.assertIn(b'task.parallel',self.cmd(CLI,'zh','run',src,code=1).stderr)
        app,path = self.project('channel',src.read_text(),['task.parallel'])
        self.cmd(CLI,'run','--project',app)

    def test_async(self):
        code = (EX/'async.zh').read_text()
        app,path = self.project('jobs',code,['task.parallel'])
        self.cmd(CLI,'run','--project',app)
        binary = self.root/'jobs-bin'
        self.cmd(CLI,'build',app/'main.mor','-o',binary)
        for _ in range(30):
            self.cmd(binary)
        path.write_text(code.replace('    返回 数 * 数','    设 句柄: 无符号整数 = 创建通道(1u32)\n    返回 数 * 数'))
        self.assertIn(b'pure',self.cmd(CLI,'zh','diagnose','--project',app,'--locked',path,code=1).stderr)

    def test_priority(self):
        self.assertEqual(self.cmd(CLI,'zh','run',EX/'priority.zh').stdout,b'-2\n8\n30\n')
        src = self.root/'priority.mor'
        body = ['export fn main()->i32 {']
        for sign in 'iu':
            for bits in (8,16,32,64):
                ty = sign+str(bits)
                low = -(1<<(bits-1)) if sign=='i' else 0
                high = (1<<(bits-(sign=='i')))-1
                q = 'queue_'+ty
                body.append(f'using {q}=vec::<{ty}>();')
                values = [high,1,low,0,low,3,4,2,high]
                for v in values:
                    body.append(f'if !heap_push({q},{v}{ty}) {{return 1;}}')
                for v in sorted(values):
                    body.append(f'match heap_take({q}) {{ok(n) {{if n!={v}{ty} {{return 2;}}}} err(e) {{return 3;}}}}')
                body.append(f'match heap_take({q}) {{ok(n) {{return 4;}} err(e) {{}}}}')
        src.write_text('\n'.join(body+['return 0;}']))
        self.cmd(CLI,'build',src,'-o',self.root/'priority')
        self.cmd(self.root/'priority')

    def rules_archive(self,source,version):
        import json
        root = self.root/('rules-'+version)
        root.mkdir()
        config = {'version':1,'name':'rules','package_version':version,'entry':'main.mor','capabilities':[]}
        (root/'moraine.json').write_text(json.dumps(config))
        (root/'main.mor').write_bytes(source)
        archive = self.root/(version+'.morpkg')
        self.cmd(CLI,'package','pack','--project',root,'-o',archive)
        return archive

    def test_trait_package(self):
        import json
        for native in (False,True):
            src = (EX/'consumer.zh').read_text()
            if native:
                body = (EX/'policy.mor').read_bytes()
                src = src.replace('数值规则','Rule').replace('合法','valid').replace('翻倍','twice')
            else:
                body = self.cmd(CLI,'zh','transpile',EX/'provider.zh').stdout
            version = '1.0.'+str(int(native))
            archive = self.rules_archive(body,version)
            app = self.root/('app'+str(int(native)))
            app.mkdir()
            cfg = {'version':1,'name':'demo','entry':'main.mor','capabilities':[],
                   'dependencies':{'rules':{'path':'vendor/rules','version':version}}}
            (app/'moraine.json').write_text(json.dumps(cfg))
            path = app/'main.zh'
            path.write_text(src)
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,path).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','rules',archive)
            self.cmd(CLI,'project','lock','--project',app)
            self.cmd(CLI,'run','--project',app)
            path.write_text(src.replace('规则.', '未导入.'))
            self.cmd(CLI,'zh','lower','--project',app,path,code=1)

    def test_interface_traits(self):
        import json
        def interface(path):
            return json.loads(self.cmd(CLI,'package','interface',path).stdout)['interface']
        code = (EX/'policy.mor').read_text()+'\npub fn other(x:i32)->bool {return x>0;}\n'
        old = self.rules_archive(code.encode(),'1.0.0')
        self.assertEqual(interface(old)['traits']['Rule']['methods']['twice'],'Self')
        for i,(updated,section,kind) in enumerate([
            (code.replace('pub trait','trait'),'breaking','removed-trait'),
            (code.replace('fn twice(x:Self)->Self;','').replace('twice=signed_twice;','').replace(
                'twice=unsigned_twice;',''),'breaking','removed-trait-method'),
            (code.replace('impl i32 {valid=signed_valid; twice=signed_twice;}',''),'breaking','removed-trait-type'),
            (code.replace('valid=signed_valid;', 'valid=other;'),'review','changed-trait-binding')
        ],1):
            new = self.rules_archive(updated.encode(),f'1.0.{i}')
            report = json.loads(self.cmd(CLI,'package','compare',old,new,code=3 if section=='breaking' else 0).stdout)
            self.assertIn(kind,{change['kind'] for change in report[section]})
        exported = self.rules_archive((code+'pub fn twice_rule<T:Rule>(x:T)->T {return T.twice(x);}\n').encode(),'1.1.0')
        func = next(f for f in interface(exported)['functions'] if f['name']=='twice_rule')
        self.assertEqual(func['generic_domains'],[{'domain':'closed-numeric','types':['i32','u32']}])

    def test_async_limits(self):
        # Hold workers at a gate so the ninth submit and premature drop are deterministic.
        src = self.root/'limits.c'
        src.write_text('''#include "task.c"
#include <assert.h>
static pthread_mutex_t gate=PTHREAD_MUTEX_INITIALIZER;
static uint32_t delayed(uint32_t v) {
    pthread_mutex_lock(&gate);
    pthread_mutex_unlock(&gate);
    return v;
}
int main(void) {
    uint32_t ch=moraine_task_channel_open(9),value=0,mask=0;
    assert(ch);
    assert(moraine_task_channel_wait(ch,&value)==2);
    pthread_mutex_lock(&gate);
    for(uint32_t i=0;i<8;i++)assert(!moraine_task_submit(delayed,i,ch));
    assert(moraine_task_submit(delayed,8,ch)==4);
    assert(moraine_task_channel_drop(ch)==4);
    assert(!moraine_task_channel_close(ch));
    assert(moraine_task_channel_receive(ch,&value)==2);
    assert(moraine_task_submit(delayed,8,ch)==3);
    pthread_mutex_unlock(&gate);
    for(int i=0;i<8;i++) {
        assert(!moraine_task_channel_wait(ch,&value));
        assert(value<8);
        mask|=1u<<value;
    }
    assert(mask==255);
    assert(moraine_task_channel_wait(ch,&value)==3);
    assert(!moraine_task_channel_drop(ch));
    assert(!moraine_task_channel_open(0));
    assert(!moraine_task_channel_open(4097));
    uint32_t ids[32];
    for(int i=0;i<32;i++)assert((ids[i]=moraine_task_channel_open(4096))!=0);
    assert(!moraine_task_channel_open(1));
    for(int i=0;i<32;i++)assert(!moraine_task_channel_drop(ids[i]));
    return 0;
}
''')
        self.cmd('cc','-std=c11','-pthread','-I',std.ROOT/'stdlib',src,'-o',self.root/'limits')
        self.cmd(self.root/'limits')

    def test_single_cancel(self):
        app,_ = self.project('single',(EX/'single-cancel.zh').read_text(),['task.parallel'])
        self.cmd(CLI,'run','--project',app)
        bad = self.root/'bad.mor'
        for expr in ['task_cancel(1)', 'task_cancel()', 'task_start(1u32,2u32,3u32)',
                     'task_start(work,1,2u32)']:
            bad.write_text('fn work(x:u32)->u32{return x;} export fn main()->i32{let y:i32='+expr+';return 0;}')
            self.cmd(CLI,'check',bad,code=1)

    def test_ticket_permissions(self):
        import json
        app = self.root/'tasks'
        self.cmd(CLI,'project','init','--name','tasks','--project',app)
        (app/'moraine.json').write_text(json.dumps(dict(version=1,name='tasks',entry='main.mor',capabilities=[])))
        src=app/'main.mor'
        start='match task_start(work,1u32,1u32){ok(id){return 0;}err(e){return 1;}}'
        for body in [start,start.replace('task_start','task_schedule'),'return task_cancel(1u32);']:
            src.write_text('fn work(x:u32)->u32{return x;} export fn main()->i32{'+body+'}')
            self.assertIn(b'missing capabilities: task.parallel',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
            report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
            self.assertEqual(report['missing'],['task.parallel'])
        src.write_text('fn work(x:u32)->u32{let r:i32=task_cancel(x);return x;} export fn main()->i32{'+start+'}')
        self.assertIn(b'parallel worker',self.cmd(CLI,'check',src,code=1).stderr)

    def test_schedule(self):
        app,_=self.project('schedule',(EX/'schedule.zh').read_text(),['task.parallel'])
        self.cmd(CLI,'run','--project',app)

    def test_schedule_limits(self):
        src=self.root/'schedule.c'
        src.write_text("""#include "task.c"
#include <assert.h>
static pthread_mutex_t gate=PTHREAD_MUTEX_INITIALIZER;
static uint32_t held(uint32_t n) {
    pthread_mutex_lock(&gate);
    pthread_mutex_unlock(&gate);
    return n;
}
static uint32_t identity(uint32_t n) {return n;}
int main(void) {
    uint32_t busy=moraine_task_channel_open(8),q=moraine_task_channel_open(65);
    uint32_t other=moraine_task_channel_open(1),ids[64],ticket,v;
    pthread_mutex_lock(&gate);
    for(unsigned i=0;i<8;i++)assert(!moraine_task_submit(held,i,busy));
    assert(moraine_task_start(identity,0,q,&ticket)==4);
    for(unsigned i=0;i<64;i++)assert(!moraine_task_schedule(identity,i,q,&ids[i]));
    assert(moraine_task_schedule(identity,64,q,&ticket)==4 && !ticket);
    assert(moraine_task_channel_drop(q)==4);
    assert(!moraine_task_task_cancel(ids[17]));
    assert(moraine_task_task_cancel(ids[17])==1);
    assert(!moraine_task_schedule(identity,100,other,&ticket));
    assert(moraine_task_schedule(identity,101,other,&ticket)==2);
    assert(!moraine_task_channel_cancel(other));
    assert(moraine_task_channel_wait(other,&v)==6);
    assert(!moraine_task_channel_drop(other));
    assert(!moraine_task_schedule(identity,64,q,&ticket));
    assert(!moraine_task_channel_close(q));
    assert(moraine_task_schedule(identity,65,q,&ticket)==3);
    pthread_mutex_unlock(&gate);
    uint32_t seen[65]={0};
    for(unsigned i=0;i<64;i++){
        assert(!moraine_task_channel_wait(q,&v));
        assert(v<65 && v!=17 && !seen[v]++);
    }
    assert(moraine_task_channel_wait(q,&v)==3);
    for(unsigned i=0;i<8;i++)assert(!moraine_task_channel_wait(busy,&v));
    assert(!moraine_task_channel_drop(q) && !moraine_task_channel_drop(busy));
    return 0;
}
""")
        binary=self.root/'schedule'
        self.cmd('cc','-std=c11','-pthread','-Wall','-Wextra','-Werror','-I',std.ROOT/'stdlib',src,'-o',binary)
        self.cmd(binary)

    def test_ticket_lifetime(self):
        src = self.root/'ticket.c'
        src.write_text("""#include "task.c"
#include <assert.h>
static pthread_mutex_t gate=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed=PTHREAD_COND_INITIALIZER;
static int ready,go;
static uint32_t worker(uint32_t v) {
    pthread_mutex_lock(&gate);
    ready++;
    pthread_cond_broadcast(&changed);
    while(!go)pthread_cond_wait(&changed,&gate);
    pthread_mutex_unlock(&gate);
    assert(moraine_task_task_cancelled()==(v==1));
    return v;
}
int main(void) {
    uint32_t q=moraine_task_channel_open(2),a,b,c,value;
    assert(!moraine_task_start(worker,1,q,&a));
    assert(!moraine_task_start(worker,2,q,&b));
    assert(a && b && a!=b && a!=q && b!=q);
    pthread_mutex_lock(&gate);
    while(ready<2)pthread_cond_wait(&changed,&gate);
    assert(moraine_task_task_cancel(0)==1 && moraine_task_task_cancel(q)==1);
    assert(!moraine_task_task_cancel(a) && !moraine_task_task_cancel(a));
    assert(moraine_task_start(worker,3,q,&c)==2 && !c);
    assert(moraine_task_channel_drop(q)==4);
    go=1;
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&gate);
    assert(!moraine_task_channel_wait(q,&value) && value==2);
    assert(moraine_task_channel_wait(q,&value)==2);
    assert(moraine_task_task_cancel(b)==1);
    for(unsigned i=0;i<128;i++){
        assert(!moraine_task_start(worker,3,q,&c) && c>b);
        assert(moraine_task_task_cancel(a)==1);
        assert(!moraine_task_channel_wait(q,&value) && value==3);
        b=c;
    }
    assert(!moraine_task_channel_drop(q));
    return 0;
}
""")
        binary = self.root/'ticket'
        self.cmd('cc','-std=c11','-pthread','-Wall','-Wextra','-Werror','-I',std.ROOT/'stdlib',src,'-o',binary)
        self.cmd(binary)

    def test_cancel(self):
        app,path = self.project('cancel',(EX/'cancel.zh').read_text(),['task.parallel'])
        self.cmd(CLI,'run','--project',app)

    def test_queue(self):
        src = EX/'queue.zh'
        self.assertEqual(self.cmd(CLI,'zh','run',src).stdout,b'-2\n8\n30\n')
        bad = self.root/'queue.mor'
        for op in ('q[0u32]=1;', 'let x:i32=q[0u32];', 'if vec_push(q,3) {return 1;}',
                   'using q2=move q; if vec_push(q2,1) {return 1;}',
                   'let x:i32=f(borrow mut q);'):
            bad.write_text('fn f(x:borrow mut[i32])->i32{return 1;} export fn main()->i32 {using q=priority::<i32>();'+op+'return 0;}')
            self.cmd(CLI,'check',bad,code=1)

    def test_box(self):
        source = EX/'box.zh'
        self.cmd(CLI,'zh','run',source)
        bad = self.root/'moved.zh'
        for code in [source.read_text().replace('读取盒(接手)','读取盒(原件)'),
                     source.read_text().replace('接手: 独占盒<长整数>','接手: 独占盒<整数>'),
                     source.read_text().replace('取出盒(接手)','取末元素(接手)')]:
            bad.write_text(code)
            self.cmd(CLI,'zh','check',bad,code=1)

    def test_try_owners(self):
        src=(EX/'try-owner.zh').read_text()
        path=self.root/'unwrap.zh'
        bind='设 队列 = 尝试 准备队列(允许)'
        named='设 待取: 结果<优先队列<整数>, 字节> = 准备队列(允许)\n    设 队列: 优先队列<整数> = 尝试 移动 待取'
        for variant in (src,src.replace(bind,named),src.replace(bind,named.replace("队列: 优先队列<整数>","队列")),
                        src.replace('优先队列','独占盒').replace('优先入队','写入盒').replace('取最小','取出盒')):
            path.write_text(variant)
            self.assertEqual(self.cmd(CLI,'zh','run',path).stdout,b'-2\n')
        for bad in (src.replace(bind,named+'\n    匹配 移动 待取\n        成功 另一个\n            返回 取最小(另一个)\n        失败 原因\n            返回 失败(原因)'),
                    src.replace('设 队列 =','设 队列: 独占盒<整数> ='),
                    src.replace('设 队列 =','设 队列: 优先队列<长整数> ='),
                    src.replace('结果<整数, 字节>','结果<整数, 整数>'),
                    src.replace('取最小','取末元素')):
            path.write_text(bad)
            self.cmd(CLI,'zh','check',path,code=1)

    def test_try_generic_container(self):
        prefix=(EX/'generic-owner.zh').read_text().split('函数 主()')[0]
        source=prefix+"""函数 最小(甲: 整数, 乙: 整数) 返回 结果<整数, 字节>
    设 队列: 优先队列<整数> = 尝试 排队::<整数>(甲, 乙)
    返回 取最小(队列)

函数 主() 返回 整数
    匹配 最小(4, -3)
        成功 结果值
            输出 结果值
            返回 0
        失败 错误
            返回 1
"""
        path=self.root/'combined.zh'
        path.write_text(source)
        self.assertEqual(self.cmd(CLI,'zh','run',path).stdout,b'-3\n')

        for expr in ("尝试 排队::<整数>(甲, 乙)", "尝试 移动 原件"):
            init="设 原件 = 排队::<整数>(甲, 乙)\n    " if "移动" in expr else ""
            variant=source.replace("设 队列: 优先队列<整数> = 尝试 排队::<整数>(甲, 乙)",init+"设 队列 = "+expr)
            path.write_text(variant)
            self.assertEqual(self.cmd(CLI,'zh','run',path).stdout,b'-3\n')
            path.write_text(variant.replace("排队::<整数>", "排队::<长整数>"))
            self.cmd(CLI,'zh','check',path,code=1)

    def test_generic_owners(self):
        self.cmd(CLI,'zh','run',EX/'generic-owner.zh')
        lib=self.root/'factory.mor'
        app=self.root/'main.mor'
        source=[]
        cases=['import f "factory.mor";','export fn main()->i32 {']
        for kind,put,take in [('box','box_set','box_take'),('priority','heap_push','heap_take')]:
            source.append(f"""pub fn make_{kind}<T:integer>(x:T)->outcome<{kind}<T>,u8>{{
    using v={kind}::<T>();
    if !{put}(v,x){{return err::<{kind}<T>,u8>(1u8);}}
    return ok::<{kind}<T>,u8>(move v);
}}""")
            for width in (8,16,32,64):
                for sign in 'iu':
                    ty=sign+str(width)
                    val=('-7' if sign=='i' else str(2**width-1))+ty
                    r=kind+'_'+ty+'_result'
                    cases.append(f"""using {r}=f.make_{kind}::<{ty}>({val});
match move {r}{{
    ok(v){{match {take}(v){{ok(n){{if n!={val}{{return 1;}}}}err(e){{return 2;}}}}}}
    err(e){{return 3;}}
}}""")
        lib.write_text('\n'.join(source))
        app.write_text('\n'.join(cases+['return 0;}']))
        self.cmd(CLI,'fmt',lib)
        self.cmd(CLI,'fmt','--check',lib)
        self.cmd(CLI,'build',app,'-o',self.root/'generic')
        self.cmd(self.root/'generic')
        for bad in [source[0].replace('integer','number'),source[1].replace('integer','float'),
                    source[0].replace('box::<T>','priority::<T>'),source[0].replace('move v','v')]:
            broken=source.copy()
            broken[int('make_priority' in bad)]=bad
            lib.write_text('\n'.join(broken))
            self.cmd(CLI,'check',app,code=1)

    def test_container_transfer(self):
        source = EX/'transfer.zh'
        self.assertEqual(self.cmd(CLI,'zh','run',source).stdout,b'-2\n')
        bad = self.root/'transfer.zh'
        for before,after in [
            ('成功(移动 容器)','成功(容器)'),
            ('匹配 转交(移动 原件)','设 已转: 结果<独占盒<长整数>, 字节> = 转交(移动 原件)\n    匹配 转交(移动 原件)'),
            ('结果<独占盒<长整数>', '结果<独占盒<整数>'),
            ('结果<优先队列<整数>', '结果<独占盒<整数>'),
            ('取出盒(接手)', '取最小(接手)'),
            ('取最小(待办)', '取末元素(待办)'),
            ('优先队列<整数>', '优先队列<布尔>'),
        ]:
            with self.subTest(after=after):
                bad.write_text(source.read_text().replace(before,after,1))
                self.cmd(CLI,'zh','check',bad,code=1)

    def test_container_widths(self):
        factories,checks = [],[]
        for prefix,put,take in [('box','box_set','box_take'),('priority','heap_push','heap_take')]:
            for sign in 'iu':
                for width in (8,16,32,64):
                    ty = sign+str(width)
                    kind = prefix+'_'+ty
                    val = (str(2**width-1) if sign=='u' else '-7')+ty
                    factories.append(f"""fn make_{kind}()->outcome<{kind},u8>{{
    using b={prefix}::<{ty}>();
    if !{put}(b,{val}){{return err::<{kind},u8>(1u8);}}
    return ok::<{kind},u8>(move b);
}}""")
                    checks.append(f"""using r_{kind}=make_{kind}();
match move r_{kind}{{
    ok(v){{match {take}(v){{ok(n){{if n!={val}{{return 1;}}}}err(e){{return 2;}}}}}}
    err(e){{return 3;}}
}}""")
        app = self.root/'width.mor'
        app.write_text('\n'.join(factories+['export fn main()->i32 {']+checks+['return 0;}']))
        binary = self.root/'width'
        self.cmd(CLI,'build',app,'-o',binary)
        self.cmd(binary)

    def test_container_module(self):
        lib = self.root/'producer.mor'
        lib.write_text("""pub fn make(fail:bool)->outcome<box_u64,u8>{
    using b=box::<u64>();
    if !box_set(b,18446744073709551615u64){return err::<box_u64,u8>(1u8);}
    if fail{return err::<box_u64,u8>(2u8);}
    return ok::<box_u64,u8>(move b);
}""")
        app = self.root/'main.mor'
        app.write_text("""import producer "producer.mor";
export fn main()->i32 {
    using a=producer.make(true);
    match move a{ok(v){return 1;}err(e){if e!=2u8{return 2;}}}
    using b=producer.make(false);
    match move b{
        ok(v){match box_take(v){
            ok(n){if n!=18446744073709551615u64{return 3;}return 0;}
            err(e){return 4;}
        }}
        err(e){return 5;}
    }
}""")
        binary = self.root/'transfer'
        self.cmd(CLI,'build',app,'-o',binary)
        self.cmd(binary)
        for op in ('vec_take(v)','heap_take(v)','v[0u32]'):
            app_bad = self.root/'bad.mor'
            app_bad.write_text(app.read_text().replace('box_take(v)',op))
            self.cmd(CLI,'check',app_bad,code=1)

    def test_alias_rename(self):
        import json
        from moraine_lsp import Server,position,RpcError,offset
        archive=self.rules_archive((EX/'policy.mor').read_bytes(),'1.0.0')
        for zh in (False,True):
            app=self.root/('zh' if zh else 'native')
            app.mkdir()
            cfg={'version':1,'name':'demo','entry':'main.mor','capabilities':[],
                 'dependencies':{'rules':{'path':'vendor/rules','version':'1.0.0'}}}
            (app/'moraine.json').write_text(json.dumps(cfg))
            path=app/('main.zh' if zh else 'main.mor')
            if zh:
                src=(EX/'consumer.zh').read_text().replace('数值规则','Rule').replace('合法','valid').replace('翻倍','twice')
                old,new='规则','策略'
            else:
                src=(EX/'consumer.mor').read_text().replace('policy.mor','pkg:rules')+'// policy.Rule\n'
                old,new='policy','limits'
            path.write_text(src)
            if zh:(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,path).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','rules',archive)
            self.cmd(CLI,'project','lock','--project',app)
            server=Server(None)
            server.initialize({'rootUri':app.as_uri()})
            server.documents[path]={'text':src,'version':7}
            server.uris[path]=path.as_uri()
            params={'textDocument':{'uri':path.as_uri()},'position':position(src,src.index(old+'.Rule')+1)}
            self.assertEqual(server.refactor('textDocument/prepareRename',params)['placeholder'],old)
            self.assertEqual(len(server.refactor('textDocument/references',params)),2)
            with self.assertRaises(RpcError):
                server.refactor('textDocument/rename',dict(params,newName='主' if zh else 'main'))
            change=server.refactor('textDocument/rename',dict(params,newName=new))['documentChanges']
            self.assertEqual(len(change),1)
            self.assertEqual(change[0]['textDocument'],dict(uri=path.as_uri(),version=7))
            updated=src
            for edit in reversed(change[0]['edits']):
                a,b=(offset(src,edit['range'][v]) for v in ('start','end'))
                updated=updated[:a]+edit['newText']+updated[b:]
            self.assertEqual(updated,src.replace(old,new,2))
            self.assertEqual(path.read_text(),src)
            target=app/'vendor/rules/main.mor'
            target.write_text(target.read_text()+'\n')
            self.assertIsNone(server.refactor('textDocument/prepareRename',params))

    def test_navigation(self):
        import json
        from moraine_lsp import Server,position
        archive = self.rules_archive(self.cmd(CLI,'zh','transpile',EX/'provider.zh').stdout,'1.0.0')
        app = self.root/'editor'
        app.mkdir()
        cfg = {'version':1,'name':'demo','entry':'main.mor','capabilities':[],
               'dependencies':{'rules':{'path':'vendor/rules','version':'1.0.0'}}}
        (app/'moraine.json').write_text(json.dumps(cfg))
        src = (EX/'consumer.zh').read_text()
        path = app/'main.zh'
        path.write_text(src)
        (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,path).stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','rules',archive)
        self.cmd(CLI,'project','lock','--project',app)
        server = Server(None)
        server.initialize({'rootUri':app.as_uri()})
        server.documents[path] = {'text':src,'version':1}
        server.uris[path] = path.as_uri()
        def query(method,needle):
            return server.language('textDocument/'+method,{'textDocument':{'uri':path.as_uri()},
                'position':position(src,src.index(needle)+len(needle))})
        target = app/'vendor/rules/main.mor'
        self.assertEqual([x['label'] for x in query('completion','元素: 规则.')],['数值规则'])
        self.assertEqual({x['label'] for x in query('completion','若 元素.')},{'翻倍','合法'})
        self.assertEqual(query('definition','若 元素.合')['uri'],target.as_uri())
        self.assertIn('bool',query('hover','若 元素.合')['contents']['value'])
        self.assertIn('合法',query('signatureHelp','若 元素.合法(')['signatures'][0]['label'])
        target.write_text(target.read_text()+'\n')
        self.assertFalse(query('completion','若 元素.'))
        self.assertIsNone(query('definition','若 元素.合'))

    def test_audit(self):
        import json
        app,path = self.project('audit',(EX/'async.zh').read_text(),['task.parallel'])
        run = [CLI,'project','audit','--project',app]
        before = {p:p.read_bytes() for p in app.rglob('*') if p.is_file()}
        self.cmd(*run,code=2)
        result = json.loads(self.cmd(*run,'--locked').stdout)
        self.assertEqual(result['frontend'],'zh')
        self.assertEqual(result['capabilities']['required'],['task.parallel'])
        self.assertEqual(len(result['graph_sha256']),64)
        self.assertFalse((app/'.moraine').exists())
        self.assertEqual(before,{p:p.read_bytes() for p in app.rglob('*') if p.is_file()})
        path.write_text(path.read_text().replace('25u32','99u32'))
        self.assertIn(b'prepare',self.cmd(*run,'--locked',code=1).stderr)
        path.unlink()
        self.assertEqual(json.loads(self.cmd(*run,'--locked').stdout)['frontend'],'native')
        (app/'main.mor').write_text('invalid')
        self.cmd(*run,'--locked',code=1)

    def test_readonly_containers(self):
        self.cmd(CLI,'zh','run',EX/'borrow-owner.zh')
        lib=self.root/'read.mor'
        lib.write_text("""pub fn first(q:borrow priority<i32>)->outcome<i32,u8>{return heap_peek(q);}
pub fn size(a:borrow priority<i32>,b:borrow priority<i32>)->u32{return len(a)+len(b);}""")
        path=self.root/'main.mor'
        path.write_text("""import read "read.mor";
export fn main()->i32 {
    using q=priority::<i32>();
    match read.first(borrow q){ok(x){return 1;}err(e){}}
    if !heap_push(q,-3){return 2;}
    if read.size(borrow q,borrow q)!=2u32{return 3;}
    match read.first(borrow q){ok(x){if x!=-3{return 4;}}err(e){return 5;}}
    match heap_take(q){ok(x){if x!=-3{return 6;}}err(e){return 7;}}
    return 0;
}""")
        self.cmd(CLI,'fmt',lib)
        self.cmd(CLI,'build',path,'-o',self.root/'read-test')
        self.cmd(self.root/'read-test')
        for op in ('using c=move q;', 'free q;', 'let x:bool=heap_push(q,4);',
                   'let x:outcome<i32,u8>=heap_take(q);','let x:outcome<i32,u8>=box_get(q);'):
            path.write_text('fn bad(q:borrow priority<i32>)->u32{'+op+'return len(q);} export fn main()->i32{return 0;}')
            self.cmd(CLI,'check',path,code=1)

    def test_mutable_containers(self):
        self.cmd(CLI,'zh','run',EX/'borrow-owner.zh')
        path=self.root/'main.mor'
        source="""fn add(q:borrow mut priority<i32>)->bool{return heap_push(q,4);}
fn both(a:borrow mut priority<i32>,b:borrow priority<i32>)->bool{
    return add(borrow mut a) && len(b)==0u32;
}
export fn main()->i32{
    using x=priority::<i32>();
    using y=priority::<i32>();
    if !both(borrow mut x,borrow y){return 1;}
    if len(x)!=1u32{return 2;}
    return 0;
}"""
        path.write_text(source)
        self.cmd(CLI,'build',path,'-o',self.root/'write-test')
        self.cmd(self.root/'write-test')
        for bad in (source.replace('borrow y','borrow x'),
                    source.replace('borrow mut x','borrow x'),
                    source.replace('borrow mut a','borrow mut b'),
                    source.replace('return add','free a;return add'),
                    source.replace('return add','using z=move a;return add'),
                    source.replace('using y=priority','using y=box'),
                    source.replace('using y=priority::<i32>', 'using y=priority::<u32>')):
            path.write_text(bad)
            self.cmd(CLI,'check',path,code=1)

    def test_append_all(self):
        path=EX/'batch.zh'
        self.assertEqual(self.cmd(CLI,'zh','run',path).stdout,'张三\n李四\n'.encode())
        bad=self.root/'bad.zh'
        for arg in ('名单','未知'):
            bad.write_text(path.read_text().replace('追加全部(来源)','追加全部('+arg+')'))
            self.cmd(CLI,'zh','check',bad,code=1)

    def test_sets(self):
        path=self.root/'sets.zh'
        source=(EX/'batch.zh').read_text().replace('集合<文本>', '集合<无符号整数>').replace('"试用"','4294967295u32').replace('字典<文本,','字典<无符号整数,').replace('("张三", 42u32)','(0u32, 1u32)\n    积分.写入(0u32, 42u32)').replace('读取("张三")','读取(0u32)').replace('    返回 0','    积分.清空()\n    若 积分.包含键(0u32) 或 标签.数量() != 0\n        返回 5\n    返回 0')
        path.write_text(source)
        self.cmd(CLI,'zh','run',path)
        for bad in (source.replace('42u32','42i64',1),source.replace('集合<无符号整数>','集合<整数>')):
            path.write_text(bad)
            self.cmd(CLI,'zh','check',path,code=1)

    def test_transform(self):
        source=(EX/'transform.zh').read_text()
        path=self.root/'transform.zh'
        for src,expected in [(source,b'-2\n6\n6\n'),(source.replace('!= 0','== 99'),b''),
                             (source.replace('    数列.排序()',''),b'6\n-2\n6\n')]:
            path.write_text(src)
            self.assertEqual(self.cmd(CLI,'zh','run',path).stdout,expected)
        for src in (source.replace('过滤(保留)','过滤(加倍)'),source.replace('映射(加倍)','映射(保留)'),
                    source.replace('输出 值','数列.排序()')):
            path.write_text(src)
            self.cmd(CLI,'zh','check',path,code=1)

    def test_fair_schedule(self):
        src=self.root/'fair.c'
        src.write_text("""#include "task.c"
#include <assert.h>
int main(void) {
    unsigned slots[]={31,31,31,1,1,5};
    unsigned order[]={3,5,0,4,1,2};
    pthread_mutex_lock(&channel_lock);
    for(unsigned i=0;i<6;i++) {
        waiting[i].destination=&channels[slots[i]];
        waiting[i].input=i;
    }
    waiting_count=6;
    for(unsigned i=0;i<6;i++) {
        unsigned j=select_waiting();
        assert(waiting[j].input==order[i]);
        remove_waiting(j);
    }
    pthread_mutex_unlock(&channel_lock);
    return 0;
}""")
        binary=self.root/'fair'
        self.cmd('cc','-std=c11','-pthread','-Wall','-Wextra','-Werror','-I',std.ROOT/'stdlib',src,'-o',binary)
        self.cmd(binary)

    def test_container_pipeline(self):
        self.cmd(CLI,'zh','run',EX/'pipeline.zh')
