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
