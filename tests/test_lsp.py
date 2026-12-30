import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CLI=[sys.executable, str(ROOT/'moraine.py'), 'lsp']

def p(text,needle,shift=0):
    index=text.index(needle)+shift
    line=text.count('\n',0,index)
    before=text[text.rfind('\n',0,index)+1:index]
    return {'line':line,'character':len(before.encode('utf-16-le'))//2}

class Client:
    def __init__(self,root):
        self.marker=root/'clang-was-executed'
        clang=root/'clang'
        clang.write_text('#!/bin/sh\n: > "$MORAINE_TEST_MARKER"\nexit 3\n')
        clang.chmod(0o700)
        self.proc=subprocess.Popen(CLI,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            env={**os.environ,'PATH':str(root),'MORAINE_TEST_MARKER':str(self.marker),'PYTHONDONTWRITEBYTECODE':'1'},cwd=root)
        self.events=queue.Queue();self.ident=0;self.history=[]
        self.thread=threading.Thread(target=self.read,daemon=True);self.thread.start()

    def read(self):
        try:
            out=self.proc.stdout
            while True:
                props={}
                while True:
                    line=out.readline()
                    if not line:return
                    if line==b'\r\n':break
                    key,value=line.split(b':',1);props[key.lower()]=value.strip()
                self.events.put(json.loads(out.read(int(props[b'content-length']))))
        except Exception as err:self.events.put(err)

    def raw(self,data):
        self.proc.stdin.write(f'Content-Length: {len(data)}\r\nContent-Type: application/vscode-jsonrpc; charset=utf-8\r\n\r\n'.encode()+data)
        self.proc.stdin.flush()

    def send(self,method,params=None,ident=None):
        msg={'jsonrpc':'2.0','method':method}
        if params is not None:msg['params']=params
        if ident is not None:msg['id']=ident
        self.raw(json.dumps(msg,ensure_ascii=False).encode())

    def wait(self,condition):
        while True:
            try:message=self.events.get(timeout=5)
            except queue.Empty:
                raise AssertionError('timed out waiting for LSP message') from None
            if isinstance(message,Exception):raise message
            self.history.append(message)
            if condition(message):return message

    def request(self,method,params=None):
        self.ident+=1
        ident=self.ident
        self.send(method,params,ident)
        return self.wait(lambda m:m.get('id')==ident)

    def init(self,root):
        return self.request('initialize',{'rootUri':root.as_uri(),'capabilities':{}})['result']

    def open(self,path,text,version=1):
        self.send('textDocument/didOpen',{'textDocument':{'uri':path.as_uri(),'version':version,'languageId':'moraine-zh' if path.suffix=='.zh' else 'moraine','text':text}})

    def change(self,path,version,*changes):
        self.send('textDocument/didChange',{'textDocument':{'uri':path.as_uri(),'version':version},'contentChanges':list(changes)})

    def diag(self,path,version=None):
        return self.wait(lambda m:m.get('method')=='textDocument/publishDiagnostics'
            and m['params']['uri']==path.as_uri() and m['params'].get('version')==version)['params']['diagnostics']

    def ask(self,kind,path,where):
        return self.request('textDocument/'+kind,{'textDocument':{'uri':path.as_uri()},'position':where})

    def stop(self):
        if self.proc.poll() is None:
            self.request('shutdown')
            self.send('exit')
        result=self.proc.wait(timeout=5)
        self.thread.join(1)
        stderr=self.proc.stderr.read()
        for f in (self.proc.stdin,self.proc.stdout,self.proc.stderr):f.close()
        return result,stderr

class LanguageServerTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=Path(td.name).resolve()
        self.client=Client(self.root)
        def clean():
            if self.client.proc.poll() is None:self.client.proc.kill()
            self.client.proc.wait(timeout=5)
            self.client.thread.join(1)
            for f in (self.client.proc.stdin,self.client.proc.stdout,self.client.proc.stderr):
                if not f.closed:f.close()
        self.addCleanup(clean)

    def test_document_formatting_uses_only_open_buffer(self):
        c=self.client
        self.assertTrue(c.init(self.root)['capabilities']['documentFormattingProvider'])
        path=self.root/'草稿.zh'
        path.write_text('旧内容')
        def edits():
            return c.request('textDocument/formatting',{'textDocument':{'uri':path.as_uri()},
                'options':{'tabSize':2,'insertSpaces':False}})
        self.assertEqual(edits()['result'],[])
        source='函数 主( ) 返回 整数\n    返回 0#😀'
        c.open(path,source);c.diag(path,1)
        change,=edits()['result']
        self.assertEqual(change['range']['end'],{'line':1,'character':11})
        self.assertEqual(change['newText'],'函数 主() 返回 整数\n    返回 0  #😀\n')
        c.change(path,2,{'text':change['newText']});c.diag(path,2)
        self.assertEqual(edits()['result'],[])
        c.change(path,3,{'text':'返回 ('});c.diag(path,3)
        self.assertEqual(edits()['error']['code'],-32803)
        self.assertEqual(path.read_text(),'旧内容')
        path=self.root/'native.mor'
        c.open(path,'fn main()->i32{return 0;}');c.diag(path,1)
        self.assertIn('    return 0;',edits()['result'][0]['newText'])
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_rename_and_references(self):
        c=self.client;c.init(self.root)
        path=self.root/'引用.zh'
        text=('函数 加一(数字: 整数) 返回 整数\n    返回 数字 + 1\n'
              '函数 主() 返回 整数\n    设 数字 = 3\n    输出 "数字😀" # 数字\n'
              '    若 真\n        设 数字 = 2\n        输出 数字\n    返回 加一(数字)\n')
        c.open(path,text);self.assertEqual(c.diag(path,1),[])
        where=p(text,'加一(数字)',4)
        args={'textDocument':{'uri':path.as_uri()},'position':where,'context':{'includeDeclaration':False}}
        self.assertEqual(c.ask('prepareRename',path,where)['result']['placeholder'],'数字')
        self.assertEqual(len(c.request('textDocument/references',args)['result']),1)
        for needle,lines in [('加一(',[0,8]),('数字:',[0,1]),('数字 = 2',[6,7]),('数字 = 3',[3,8])]:
            hits=c.ask('references',path,p(text,needle))['result']
            self.assertEqual([r['range']['start']['line'] for r in hits],lines)
        for bad in ['返回','3a','加一','x.y','']:
            self.assertIn('error',c.request('textDocument/rename',dict(args,newName=bad)))
        edit,=c.request('textDocument/rename',dict(args,newName='总数'))['result']['documentChanges']
        self.assertEqual(edit['textDocument']['version'],1)
        self.assertEqual([e['range']['start']['line'] for e in edit['edits']],[3,8])
        self.assertFalse(path.exists())
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_worker_completion(self):
        c=self.client;c.init(self.root)
        path=self.root/'服务.zh'
        text='导入 网络 "std:net"\n函数 主() 返回 整数\n    返回 网络.分派\n'
        c.open(path,text);c.diag(path,1)
        items=c.ask('completion',path,p(text,'网络.分派',5))['result']
        self.assertEqual({i['detail'] for i in items if i['label']=='分派请求'},{'std:net.worker_dispatch'})
        self.assertEqual(c.stop(),(0,b''))

    def test_frontend_member_completion(self):
        c=self.client;c.init(self.root)
        path=self.root/'查询.zh'
        text='导入 库 "std:mysql"\n函数 主() 返回 整数\n    返回 库.绑定\n    # 库.关闭\n'
        c.open(path,text);c.diag(path,1)
        items=c.ask('completion',path,p(text,'库.绑定',4))['result']
        self.assertEqual({i['detail'] for i in items if i['label']=='绑定文本'},{'std:mysql.bind_text'})
        self.assertTrue(all(i['label'].startswith('绑定') for i in items))
        self.assertEqual(c.ask('completion',path,p(text,'# 库.',4))['result'],[])
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_draft_symbols(self):
        c=self.client;c.init(self.root)
        path=self.root/'补全😀.zh'
        text="""结构 账户
    姓名: 文本
    函数 显示() 返回 整数
        输出 自己.姓名
        返回 0
函数 以前() 返回 整数
    设 用户秘密 = 0
    返回 用户秘密
函数 显示用户(用户编号: 整数) 返回 整数
    常量 用户类型 = 1
    若 真
        设 用户临时 = 1
        输出 用户临时
    设 当前 = 账户("甲")
    输出 当前.姓名
    输出 用户编号
    设 用户后置 = 0
    输出 "😀用户"
    # 输出 用户
    返回 计算金额(用户编号)
函数 计算金额(数量: 整数) 返回 整数
    返回 数量
"""
        c.open(path,text);c.diag(path,1)
        def at(needle,shift=None):
            return {item['label']:item for item in c.ask('completion',path,
                p(text,needle,len(needle) if shift is None else shift))['result']}
        self.assertEqual(set(at("输出 用户编号",5)),{"用户编号","用户类型"})
        self.assertIn("用户临时",at("输出 用户临时",5))
        self.assertEqual(set(at("当前.")),{"姓名","显示"})
        self.assertEqual(at("自己.姓")["姓名"]["kind"],5)
        self.assertEqual(at('输出 "😀用户'),{})
        self.assertEqual(at("# 输出 用户"),{})
        method=at("返回 计算")["计算金额"]
        self.assertIn("数量: 整数",method["detail"])
        self.assertEqual(method["textEdit"],{"range":{"start":p(text,"计算金额"),"end":p(text,"计算金额",4)},"newText":"计算金额"})
        self.assertFalse(path.exists())
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_shop_completions(self):
        c=self.client;c.init(self.root)
        path=self.root/'商城.zh'
        text=(ROOT/'examples/web/shop/main.zh').read_text()
        c.open(path,text);c.diag(path,1)
        def labels(needle):
            return {item["label"] for item in c.ask('completion',path,p(text,needle,len(needle)))['result']}
        self.assertEqual(labels("设 总数 = 用户资料."),{"查询","创建","更新","删除","分页查询"})
        self.assertEqual(labels("设 总数 = 用户."),{"姓名","编号","关联查询"})
        self.assertEqual(labels("用户.关联查询(订单资料).排序("),{"编号","用户编号","标题","金额"})
        self.assertEqual(labels("用户.关联查询(订单资料).排序(编号, "),{"升序","降序"})
        self.assertEqual(labels("商品资料.查询().条件("),{"编号","库存","名称"})
        self.assertEqual(labels("用户资料.查询().条件(编号 "),{"==","<","<=",">",">="})
        self.assertEqual(labels(".条件组()\n            ."),{"条件"})
        steps=labels(".分页(页码, 条数)\n        .")
        self.assertTrue({"获取","获取全部"}<=steps)
        self.assertFalse(steps & {"分页","偏移","限制","计数","求和","排序"})
        text+="\n函数 草稿(连接: 整数) 返回 整数\n    设 错误 = ?\n    设 草稿数据 = 商品资料.查询().求和(\n"
        c.change(path,2,{"text":text});c.diag(path,2)
        self.assertEqual(labels("草稿数据 = 商品资料.查询().求和("),{"库存","编号"})
        self.assertFalse(path.exists())
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_navigation_and_signature(self):
        c=self.client
        self.assertIn("，",c.init(self.root)["capabilities"]["signatureHelpProvider"]["triggerCharacters"])
        path=self.root/"草稿😀.zh"
        text="""结构 资料
    姓名: 文本
    函数 年龄() 返回 整数
        返回 18
函数 入口(编号: 整数) 返回 整数
    设 客户 = 资料("甲")
    若 真
        设 编号 = 3
        输出 编号
    输出 客户.姓名
    输出 客户.年龄()
    输出 "编号"
    # 输出 编号
    返回 合计(合计(1, 2)，编号)
函数 合计(数量: 整数, 单价: 整数) 返回 整数
    返回 数量 * 单价
"""
        c.open(path,text);c.diag(path,1)
        def ask(kind,needle,shift):
            return c.ask(kind,path,p(text,needle,shift))["result"]
        def definition(needle,shift,decl,col,size):
            self.assertEqual(ask("definition",needle,shift),{"uri":path.as_uri(),
                "range":{"start":p(text,decl,col),"end":p(text,decl,col+size)}})
        definition("输出 编号",4,"设 编号",2,2)
        definition("，编号",2,"入口(编号",3,2)
        definition("客户.姓名",4,"姓名: 文本",0,2)
        definition("客户.年龄",4,"函数 年龄",3,2)
        definition("返回 合计",4,"函数 合计",3,2)
        self.assertIn("资料.姓名: 文本",ask("hover","客户.姓名",4)["contents"]["value"])
        self.assertEqual(ask("hover","，编号",2)["contents"]["value"],"编号: 整数")
        self.assertIsNone(ask("hover",'输出 "编号"',5))
        self.assertIsNone(ask("definition","# 输出 编号",6))
        sig=ask("signatureHelp","，编号",1)
        self.assertEqual(sig["activeParameter"],1)
        self.assertEqual(sig["signatures"][0]["parameters"],[{"label":"数量: 整数"},{"label":"单价: 整数"}])
        self.assertIsNone(ask("signatureHelp","输出 客户",2))
        text=(ROOT/"examples/web/shop/main.zh").read_text()
        c.change(path,2,{"text":text});c.diag(path,2)
        definition("用户资料.查询()\n        .排序(编号",len("用户资料.查询()\n        .排序(编"),"编号: 整数 映射",0,2)
        sig=ask("signatureHelp","查询订单整页(用户号, ",len("查询订单整页(用户号, "))
        self.assertEqual(sig["signatures"][0]["parameters"][1]["label"],"页码: 整数")
        sig=ask("signatureHelp",".分页(页码, ",len(".分页(页码, "))
        self.assertEqual(sig["signatures"][0]["label"],"分页(页码, 条数)")
        self.assertFalse(path.exists())
        self.assertFalse(c.marker.exists())
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_quickfix(self):
        c=self.client
        self.assertIn('quickfix',c.init(self.root)['capabilities']['codeActionProvider']['codeActionKinds'])
        path=self.root/'修正😀.zh'
        text='函数 主() 返回 整数\n    设 用户姓名 = 42\n    输出 用户姓明\n    返回 0\n'
        c.open(path,text)
        d=c.diag(path,1)[0]
        self.assertEqual(d['code'],'E1002')
        self.assertEqual(d['range'],{'start':p(text,'用户姓明'),'end':p(text,'用户姓明',4)})
        d['data']={'replacement':'忽略客户端伪造值'}
        def fixes(where,only='quickfix'):
            return c.request('textDocument/codeAction',{'textDocument':{'uri':path.as_uri()},
                'range':where,'context':{'diagnostics':[d],'only':[only]}})['result']
        self.assertEqual(fixes(d['range'],'refactor'),[])
        self.assertEqual(fixes({'start':p(text,'主'),'end':p(text,'主')}),[])
        action,=fixes(d['range'])
        edit,=action['edit']['documentChanges']
        self.assertEqual(edit['textDocument'],{'uri':path.as_uri(),'version':1})
        change,=edit['edits']
        self.assertEqual(change,{'range':d['range'],'newText':'用户姓名'})
        c.change(path,2,{'range':change['range'],'text':change['newText']})
        self.assertEqual(c.diag(path,2),[])
        self.assertEqual(fixes(d['range']),[])
        self.assertFalse(path.exists())
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_live_diagnostics_unicode_recovery_and_no_execution(self):
        c=self.client;c.init(self.root)
        path=self.root/'未保存😀.zh'
        valid='函数 主() 返回 整数\n    输出 "你好😀"\n    设 数量: 整数 = 1\n    返回 数量\n'
        c.open(path,valid);self.assertEqual(c.diag(path,1),[])
        invalid=valid.replace('= 1','= 真')
        c.change(path,2,{'text':invalid})
        diagnostics=c.diag(path,2);self.assertEqual(len(diagnostics),1)
        self.assertEqual(diagnostics[0]['source'],'moraine-zh')
        self.assertIn('expected i32, found bool',diagnostics[0]['message'])
        self.assertEqual(diagnostics[0]['range'],{'start':p(invalid,'真'),'end':p(invalid,'真',1)})
        # Incremental UTF-16 edit after a non-BMP character; source range must
        # include the extra surrogate unit, not a generated ASCII column.
        broken=valid.replace('"你好😀"','"你好😀" 1')
        where=p(invalid,'"你好😀"',len('"你好😀"'))
        c.change(path,3,{'range':{'start':where,'end':where},'text':' 1'})
        d=c.diag(path,3)[0]
        self.assertIn('语句末尾',d['message'])
        self.assertEqual(d['range'],{'start':p(broken,' 1',1),'end':p(broken,' 1',2)})
        c.change(path,4,{'text':valid});self.assertEqual(c.diag(path,4),[])
        self.assertEqual(c.ask('completion',path,p(valid,'返回 数量'))['result'],[])
        self.assertIsNone(c.ask('hover',path,p(valid,'返回 数量'))['result'])
        c.change(path,5,{'text':'#'+'x'*65536});self.assertIn('64 KiB',c.diag(path,5)[0]['message'])
        c.change(path,6,{'text':valid});self.assertEqual(c.diag(path,6),[])
        c.send('textDocument/didClose',{'textDocument':{'uri':path.as_uri()}})
        self.assertEqual(c.diag(path),[])
        self.assertFalse(path.exists());self.assertFalse(c.marker.exists())
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_locked_package_draft_and_tamper_no_writes(self):
        import hashlib
        c=self.client;c.init(self.root)
        project=self.root/'应用'
        subprocess.run([sys.executable,str(ROOT/'moraine.py'),'quickstart','create','zh-rest-dev',str(project)],
                       cwd=self.root,check=True,capture_output=True,timeout=30)
        path=project/'main.zh';valid=path.read_text();lock=project/'moraine.lock'
        def snapshot():
            return {str(p.relative_to(project)):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in project.rglob('*') if p.is_file()}
        before=snapshot()
        c.open(path,valid);self.assertEqual(c.diag(path,1),[])
        where=p(valid,'记录.serve_rest_dev',3)
        def exports():
            return [v['label'] for v in c.ask('completion',path,where)['result']]
        self.assertIn('serve_rest_dev',exports())
        pkg_member=p(valid,'serve_rest_dev',4)
        references=c.ask('references',path,pkg_member)['result']
        self.assertEqual([r['uri'] for r in references],[(project/'vendor/recordcrud/api.mor').as_uri(),path.as_uri()])
        self.assertIsNone(c.ask('prepareRename',path,pkg_member)['result'])
        self.assertNotIn('earlier',exports())
        member=p(valid,'serve_rest_dev',3)
        self.assertIn('pub fn serve_rest_dev',c.ask('hover',path,member)['result']['contents']['value'])
        self.assertEqual(c.ask('definition',path,member)['result']['uri'],(project/'vendor/recordcrud/api.mor').as_uri())
        self.assertEqual(c.ask('signatureHelp',path,p(valid,'100000'))['result']['activeParameter'],1)
        invalid=valid.replace('8765,','真,')
        c.change(path,2,{'text':invalid})
        d=c.diag(path,2)[0];self.assertIn('expected i32, found bool',d['message'])
        self.assertEqual(d['range'],{'start':p(invalid,'真,',0),'end':p(invalid,'真,',1)})
        c.change(path,3,{'text':valid});self.assertEqual(c.diag(path,3),[])
        self.assertEqual(snapshot(),before);self.assertFalse((project/'.moraine').exists())
        mod=project/'vendor/recordcrud/api.mor';data=mod.read_bytes()
        c.open(mod,data.decode());c.diag(mod,1)
        declaration=p(data.decode(),'fn serve_rest_dev(',4)
        self.assertEqual(c.ask('references',mod,declaration)['result'],references)
        c.send('textDocument/didClose',{'textDocument':{'uri':mod.as_uri()}})
        mod.write_bytes(data+b'\n// tamper\n')
        c.change(path,4,{'text':valid});self.assertIn('checksum mismatch',c.diag(path,4)[0]['message'])
        self.assertEqual(exports(),[])
        self.assertIsNone(c.ask('definition',path,member)['result'])
        mod.write_bytes(data)
        c.change(path,5,{'text':valid});self.assertEqual(c.diag(path,5),[])
        lockdata=lock.read_bytes();lock.unlink()
        c.change(path,6,{'text':valid});self.assertIn('missing or invalid moraine.lock',c.diag(path,6)[0]['message'])
        self.assertEqual(exports(),[])
        self.assertFalse(lock.exists());lock.write_bytes(lockdata)
        c.change(path,7,{'text':valid});self.assertEqual(c.diag(path,7),[])
        self.assertEqual(snapshot(),before);self.assertFalse(c.marker.exists())
        # Symlink and out-of-workspace URI are refused before Chinese checking.
        link=self.root/'link.zh';link.symlink_to(path)
        for forbidden in (link,self.root.parent/'outside.zh'):
            reply=c.request('textDocument/didOpen',{'textDocument':{'uri':forbidden.as_uri(),
                'version':1,'languageId':'moraine-zh','text':valid}})
            self.assertEqual(reply['error']['code'],-32602)
        self.assertEqual(c.stop(),(0,b''))

    def test_chinese_module_diagnostics_in_ordinary_package_author_workspace(self):
        c=self.client;c.init(self.root)
        (self.root/'moraine.json').write_text('{"version":1,"name":"pricing","entry":"lib.mor","package_version":"0.1.0","capabilities":[]}')
        path=self.root/'lib.zh';valid='模块\n公开 函数 合计(值: 整数) 返回 整数\n    设 结果值: 整数 = 值\n    返回 结果值\n'
        c.open(path,valid);self.assertEqual(c.diag(path,1),[])
        bad=valid.replace('= 值','= 真');c.change(path,2,{'text':bad});d=c.diag(path,2)[0]
        self.assertIn('expected i32, found bool',d['message']);self.assertEqual(d['range'],{'start':p(bad,'真'),'end':p(bad,'真',1)})
        c.change(path,3,{'text':valid});self.assertEqual(c.diag(path,3),[])
        self.assertFalse(path.exists());self.assertFalse((self.root/'lib.mor').exists());self.assertFalse((self.root/'moraine.lock').exists());self.assertFalse(c.marker.exists());self.assertEqual(c.stop(),(0,b''))

    def test_chinese_draft_cannot_expand_capabilities(self):
        c=self.client;c.init(self.root)
        project=self.root/'restricted';project.mkdir()
        (project/'moraine.json').write_text(json.dumps({'version':1,'entry':'main.mor','name':'restricted',
            'capabilities':[],'dependencies':{'records':{'path':'vendor/records','version':'1.0.0'}}}))
        valid='函数 主() 返回 整数\n    返回 0\n'
        path=project/'main.zh';path.write_text(valid)
        def cli(*args):
            return subprocess.run([sys.executable,str(ROOT/'moraine.py'),*map(str,args)],cwd=project,
                                  check=True,capture_output=True,timeout=30).stdout
        archives=self.root/'archives';cli('quickstart','export','records',archives)
        cli('package','install','--project',project,'--alias','records',archives/'records.morpkg')
        (project/'main.mor').write_bytes(cli('zh','lower','--project',project,path))
        cli('project','lock','--project',project)
        lock=project/'moraine.lock';before=lock.read_bytes()
        c.open(path,valid);self.assertEqual(c.diag(path,1),[])
        c.change(path,2,{'text':valid.replace('返回 0','输出 1\n    返回 0')})
        d=c.diag(path,2)[0];self.assertIn('需要额外能力',d['message']);self.assertIn('stdout',d['message'])
        c.change(path,3,{'text':valid});self.assertEqual(c.diag(path,3),[])
        self.assertEqual(lock.read_bytes(),before);self.assertEqual(path.read_text(),valid)
        self.assertFalse(c.marker.exists());self.assertEqual(c.stop(),(0,b''))

    def test_two_generic_parameters_and_domain_diagnostic(self):
        c=self.client;c.init(self.root)
        path=self.root/'main.mor'; module=self.root/'math.mor'
        module.write_text('pub fn relay<Value: float, Code: integer>(x:Value,e:Code)->outcome<Value,Code> { return ok::<Value,Code>(x); }')
        source='import math "math.mor"; export fn main()->i32 {match math.relay::<f32,u8>(1.0f32,1u8) {ok(n) {return to_i32(n);} err(e) {return 1;}}}'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        first=c.ask('completion',path,p(source,'<f32,u8>',1))['result']
        self.assertEqual([item['label'] for item in first],['f32','f64'])
        second=c.ask('completion',path,p(source,'<f32,u8>',5))['result']
        self.assertIn('u8',[item['label'] for item in second]);self.assertNotIn('f32',[item['label'] for item in second])
        hover=c.ask('hover',path,p(source,'relay',2))['result']
        self.assertIn('Value: float, Code: integer',hover['contents']['value'])
        definition=c.ask('definition',path,p(source,'relay',2))['result']
        self.assertEqual(definition['uri'],module.as_uri())
        c.change(path,2,{'text':source.replace('relay::<f32,u8>','relay::<u32,u8>')})
        self.assertTrue(any('argument 1: u32 is not in float' in d['message'] for d in c.diag(path,2)))
        self.assertFalse(c.marker.exists())

    def test_numeric_domain_and_value_record_lsp(self):
        c=self.client;c.init(self.root)
        path=self.root/'main.mor'
        text='fn add<T: float>(a:T,b:T)->T {return a+b;} struct Inner {x:f64} struct Report {inner:Inner, value:outcome<f64,u8>} export fn main()->i32 {let report:Report=Report(Inner(1.0),ok::<f64,u8>(2.0)); let n:f64=add::<f64>(report.inner.x,1.0); return to_i32(n);}'
        c.open(path,text);self.assertEqual(c.diag(path,1),[])
        suggest=c.ask('completion',path,p(text,'float',1))['result']
        self.assertIn('float',[item['label'] for item in suggest])
        hover=c.ask('hover',path,p(text,'add::<f64>',1))['result']
        self.assertIn('T: float',hover['contents']['value'])
        fields=c.ask('completion',path,p(text,'report.inner',len('report.')))['result']
        self.assertIn('inner',[item['label'] for item in fields])
        self.assertIn('value',[item['label'] for item in fields])
        field=c.ask('hover',path,p(text,'report.inner',len('report.i')))['result']
        self.assertIn('value field inner: Inner',field['contents']['value'])
        changed=text.replace('add::<f64>(report.inner.x,1.0)','add::<f32>(report.inner.x,1.0f32)')
        c.change(path,2,{'text':changed})
        self.assertTrue(any('expected f32, found f64' in d['message'] for d in c.diag(path,2)))
        self.assertFalse(c.marker.exists())

    def test_float_completion_hover_and_diagnostic(self):
        c=self.client;c.init(self.root)
        path=self.root/'floating.mor'
        source='fn speed(x:f64)->f64 { return x*1.25; } export fn main()->i32 { let n:f64=speed(2.0); return to_i32(n); }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        completion=c.ask('completion',path,p(source,'to_i32',2))['result']
        self.assertIn('to_f32',[item['label'] for item in completion])
        hover=c.ask('hover',path,p(source,'to_i32',2))['result']
        self.assertIn('Checked float to i32',hover['contents']['value'])
        c.change(path,2,{'text':source.replace('speed(2.0)','speed(2.0f32)')})
        self.assertTrue(any('expected f64, found f32' in d['message'] for d in c.diag(path,2)))
        self.assertFalse(c.marker.exists())

    def test_sha256_stdlib_symbols_and_type_diagnostic(self):
        c=self.client;c.init(self.root)
        path=self.root/'digest.mor'
        source='import h "std:hash";\nexport fn main()->i32 { using state=alloc_u8(h.sha256_state_size()); match h.sha256_init(borrow mut state) { ok(n) { return 0; } err(e) { return 1; } } }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        completions=c.ask('completion',path,p(source,'sha256_init',3))['result']
        self.assertIn('sha256_finish',[entry['label'] for entry in completions])
        hover=c.ask('hover',path,p(source,'sha256_init',3))['result']
        self.assertIn('state:borrow mut [u8]',hover['contents']['value'])
        definition=c.ask('definition',path,p(source,'sha256_init',3))['result']
        self.assertTrue(definition['uri'].endswith('/stdlib/hash.mor'))
        broken=source.replace('borrow mut state','borrow state')
        c.change(path,2,{'text':broken})
        diag=c.diag(path,2)
        self.assertTrue(any('mode must match' in d['message'] for d in diag),diag)
        self.assertFalse(c.marker.exists())

    def test_hosted_literal_helpers_complete_and_hover(self):
        c=self.client;c.init(self.root)
        path=self.root/'main.mor'
        source='import host "std:io";\nexport fn moraine_main(argc: i32) -> i32 { return host.println("好"); }'
        c.open(path,source)
        self.assertEqual(c.diag(path,1),[])
        completions=c.ask('completion',path,p(source,'println',2))['result']
        self.assertIn('println',[entry['label'] for entry in completions])
        hover=c.ask('hover',path,p(source,'println',2))['result']
        self.assertIn('println(literal)',hover['contents']['value'])
        self.assertFalse(c.marker.exists())

    def test_hosted_net_literal_completion_and_hover(self):
        c=self.client;c.init(self.root)
        path=self.root/'net-demo.mor'
        source='import socket "std:net";\nexport fn moraine_main(argc: i32) -> i32 { return socket.write_text(1, "OK", 0u64); }'
        c.open(path,source)
        self.assertEqual(c.diag(path,1),[])
        completions=c.ask('completion',path,p(source,'write_text',4))['result']
        self.assertIn('write_text',[entry['label'] for entry in completions])
        hover=c.ask('hover',path,p(source,'write_text',4))['result']
        self.assertIn('deadline: u64',hover['contents']['value'])
        self.assertFalse(c.marker.exists())

    def test_generic_module_lsp(self):
        c=self.client;c.init(self.root)
        main=self.root/'main.mor'; lib=self.root/'math.mor'
        lib.write_text('pub fn twice<T>(value:T)->T { return value+value; }')
        source='import math "math.mor";\nexport fn main()->i32 { return math.twice::<i32>(1); }'
        c.open(main,source)
        self.assertEqual(c.diag(main,1),[])
        self.assertIn('twice',[x['label'] for x in c.ask('completion',main,p(source,'twice',2))['result']])
        self.assertIn('twice<T>',c.ask('hover',main,p(source,'twice',2))['result']['contents']['value'])
        self.assertEqual(c.ask('definition',main,p(source,'twice',2))['result']['uri'],lib.as_uri())
        c.change(main,2,{'text':source.replace('::<i32>','::<u32>')})
        self.assertIn('expected u32',c.diag(main,2)[0]['message'])

    def test_typed_vector_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'vector.mor'
        source='export fn main()->i32 { using v=vec_i32(); let added:bool=vec_push(v,42); return 0; }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        self.assertIn('vec_i32',[x['label'] for x in c.ask('completion',path,p(source,'vec_i32',4))['result']])
        self.assertIn('signed i32',c.ask('hover',path,p(source,'vec_i32',2))['result']['contents']['value'])
        c.change(path,2,{'text':source.replace('42','42u32')})
        self.assertIn('expected i32',c.diag(path,2)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_owned_utf8_string_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'string.mor'
        source='export fn main()->i32 { using s=string_utf8(); let added:bool=str_append(s,"中😀"); return 0; }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        self.assertIn('string_utf8',[x['label'] for x in c.ask('completion',path,p(source,'string_utf8',4))['result']])
        self.assertIn('UTF-8',c.ask('hover',path,p(source,'str_append',3))['result']['contents']['value'])
        c.change(path,2,{'text':source.replace('return 0;','s[0u32]=1u8; return 0;')})
        self.assertIn('cannot be modified by byte indexing',c.diag(path,2)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_owned_map_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'map.mor'
        source='export fn main()->i32 { using m=map_u32_u32(); let added:bool=map_put(m,1u32,0u32); return 0; }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        self.assertIn('map_u32_u32',[x['label'] for x in c.ask('completion',path,p(source,'map_u32_u32',4))['result']])
        self.assertIn('Insert or replace',c.ask('hover',path,p(source,'map_put',3))['result']['contents']['value'])
        c.change(path,2,{'text':source.replace('map_put(m,1u32','map_put(m,1')})
        self.assertIn('expected u32',c.diag(path,2)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_text_map_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'tags.mor'
        source='export fn main()->i32 { using tags=map_utf8_u32(); let added:bool=map_put(tags,"中😀",0u32); return 0; }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        self.assertIn('map_utf8_u32',[x['label'] for x in c.ask('completion',path,p(source,'map_utf8_u32',4))['result']])
        self.assertIn('keys are copied',c.ask('hover',path,p(source,'map_utf8_u32',3))['result']['contents']['value'])
        c.change(path,2,{'text':source.replace('0u32','0')})
        self.assertIn('expected u32',c.diag(path,2)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_enum_cross_module_completion_hover_definition(self):
        c=self.client;c.init(self.root);main=self.root/'main.mor';lib=self.root/'machine.mor'
        library='pub enum State { Idle, Ready } enum Private { Hidden }'
        lib.write_text(library)
        source='import machine "machine.mor";\nexport fn main()->i32 { let s:machine.State=machine.State::Idle; match s { machine.State::Idle { return 0; } machine.State::Ready { return 1; } } }'
        c.open(main,source);self.assertEqual(c.diag(main,1),[])
        self.assertIn('State',[i['label'] for i in c.ask('completion',main,p(source,'State',2))['result']])
        self.assertNotIn('Private',[i['label'] for i in c.ask('completion',main,p(source,'State'))['result']])
        variant=p(source,'Idle',2)
        self.assertIn('Idle',[i['label'] for i in c.ask('completion',main,variant)['result']])
        self.assertIn('enum State::Idle',c.ask('hover',main,variant)['result']['contents']['value'])
        found=c.ask('definition',main,variant)['result'];self.assertEqual(found['uri'],lib.as_uri());self.assertEqual(found['range']['start'],p(library,'Idle'))
        found=c.ask('definition',main,p(source,'State',2))['result'];self.assertEqual(found['range']['start'],p(library,'State'))
        broken=source.replace('machine.State::Ready { return 1; }','')
        c.change(main,2,{'text':broken});self.assertIn('non-exhaustive enum match',c.diag(main,2)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_scalar_enum_payload_lsp_binding(self):
        c=self.client;c.init(self.root);main=self.root/'main.mor';lib=self.root/'command.mor'
        library='pub enum Command { Add(i32), Reset, Enable(bool) }';lib.write_text(library)
        source='import cmd "command.mor";\nexport fn main()->i32 { let command:cmd.Command=cmd.Command::Add(7); match command { cmd.Command::Add(amount) { return amount; } cmd.Command::Reset { return 0; } cmd.Command::Enable(flag) { if flag {return 1;} return 2; } } }'
        c.open(main,source);self.assertEqual(c.diag(main,1),[])
        variants=c.ask('completion',main,p(source,'Add(7)'))['result'];self.assertEqual({x['label'] for x in variants},{'Add','Enable','Reset'})
        self.assertIn('Command::Add(i32)',c.ask('hover',main,p(source,'Add(7)',1))['result']['contents']['value'])
        found=c.ask('definition',main,p(source,'Add(7)',1))['result'];self.assertEqual(found['uri'],lib.as_uri());self.assertEqual(found['range']['start'],p(library,'Add'))
        binder=p(source,'return amount',9);found=c.ask('definition',main,binder)['result'];self.assertEqual(found['range']['start'],p(source,'amount)'))
        self.assertIn('enum payload',c.ask('hover',main,binder)['result']['contents']['value'])
        c.change(main,2,{'text':source.replace('Add(7)','Add(7u32)')});self.assertIn('expected i32',c.diag(main,2)[0]['message'])
        c.change(main,3,{'text':source.replace('Add(amount)','Add')});self.assertIn('requires one payload binding',c.diag(main,3)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_owned_record_field_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'record.mor'
        source='owned struct Pair { input:alloc_u8, output:vec_u8 }\nexport fn main()->i32 { using a=alloc_u8(2u32); using b=vec_u8(); using pair=Pair(move a,move b); using moved=move pair; let n:u32=len(moved.input); return 0; }'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        where=p(source,'moved.input',len('moved.'))
        self.assertEqual({item['label'] for item in c.ask('completion',path,where)['result']},{'input','output'})
        point=p(source,'moved.input',len('moved.in'))
        self.assertIn('owned field input: alloc_u8',c.ask('hover',path,point)['result']['contents']['value'])
        self.assertEqual(c.ask('definition',path,point)['result']['range']['start'],p(source,'input:'))
        c.change(path,2,{'text':source.replace('len(moved.input)','len(pair.input)')})
        self.assertIn('was moved',c.diag(path,2)[0]['message'])
        self.assertFalse(c.marker.exists())

    def test_transferred_record_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'main.mor';lib=self.root/'resource.mor'
        library='pub owned struct Pair { input:alloc_u8, output:vec_u8 }\npub fn make()->Pair {using a=alloc_u8(2u32);using b=vec_u8();using pair=Pair(move a,move b);return move pair;}\npub fn transfer(pair:Pair)->Pair {return move pair;}'
        lib.write_text(library)
        source='import res "resource.mor";\nexport fn main()->i32 { using first=res.make();using moved=res.transfer(move first);let n:u32=len(moved.input);return 0;}'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        where=p(source,'moved.input',len('moved.'))
        self.assertEqual({x['label'] for x in c.ask('completion',path,where)['result']},{'input','output'})
        point=p(source,'moved.input',len('moved.in'))
        self.assertIn('owned field input: alloc_u8',c.ask('hover',path,point)['result']['contents']['value'])
        found=c.ask('definition',path,point)['result'];self.assertEqual(found['uri'],lib.as_uri());self.assertEqual(found['range']['start'],p(library,'input:'))
        c.change(path,2,{'text':source.replace('len(moved.input)','len(first.input)')})
        self.assertIn('was moved',c.diag(path,2)[0]['message'])

    def test_offline_package_lsp(self):
        import shutil
        c=self.client;demo=self.root/'archive-demo'
        shutil.copytree(ROOT/'examples/package-archive-demo',demo)
        app=demo/'app';offset=self.root/'offset.morpkg';math=self.root/'math.morpkg'
        def command(*args):
            result=subprocess.run([sys.executable,str(ROOT/'moraine.py'),*map(str,args)],capture_output=True,timeout=5)
            self.assertEqual(result.returncode,0,result.stderr)
        command('package','pack','--project',demo/'offset','-o',offset)
        command('package','install','--project',demo/'math','--alias','offset',offset)
        command('package','pack','--project',demo/'math','-o',math)
        command('package','install','--project',app,'--alias','math',math,offset)
        c.init(app);path=app/'main.mor';source=path.read_text()
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        point=p(source,'math.answer',len('math.ans'))
        completion=c.ask('completion',path,p(source,'math.answer',len('math.')))['result']
        self.assertIn('answer',{x['label'] for x in completion})
        self.assertIn('pub fn answer',c.ask('hover',path,point)['result']['contents']['value'])
        definition=c.ask('definition',path,point)['result']
        self.assertEqual(definition['uri'],(app/'vendor/math/math.mor').as_uri())
        c.change(path,2,{'text':source.replace('answer(40)','answer(true)')})
        self.assertIn('expected i32',c.diag(path,2)[0]['message'])

    def test_cached_range_lsp(self):
        import shutil
        c=self.client;demo=self.root/'range-demo'
        shutil.copytree(ROOT/'examples/package-resolver-demo',demo)
        app=demo/'app';one=self.root/'number1.morpkg';two=self.root/'number2.morpkg';cache=self.root/'cache'
        def command(*args):
            result=subprocess.run([sys.executable,str(ROOT/'moraine.py'),*map(str,args)],capture_output=True,timeout=8)
            self.assertEqual(result.returncode,0,result.stderr)
        command('package','pack','--project',demo/'number-1','-o',one)
        command('package','pack','--project',demo/'number-2','-o',two)
        command('package','cache-add','--cache',cache,one,two)
        command('package','resolve','--project',app,'--cache',cache)
        c.init(app);path=app/'main.mor';source=path.read_text()
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        point=p(source,'number.value',len('number.val'))
        self.assertIn('value',{x['label'] for x in c.ask('completion',path,p(source,'number.value',len('number.')))['result']})
        self.assertIn('pub fn value',c.ask('hover',path,point)['result']['contents']['value'])
        self.assertEqual(c.ask('definition',path,point)['result']['uri'],(app/'vendor/number/number.mor').as_uri())
        c.change(path,2,{'text':source.replace('number.value()','number.value(true)')})
        self.assertIn('expected 0 arguments',c.diag(path,2)[0]['message'])

    def test_std_cli_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'cli.mor'
        source='import cli "std:cli"; export fn moraine_main(argc:i32)->i32{return cli.classify(argc,1);}'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        labels={x['label'] for x in c.ask('completion',path,p(source,'cli.classify',len('cli.')))['result']}
        self.assertTrue({'classify','value_index','read_label'}<=labels)
        self.assertIn('pub fn classify',c.ask('hover',path,p(source,'cli.classify',len('cli.clas')))['result']['contents']['value'])
        c.change(path,2,{'text':source.replace('argc,1','argc,true')})
        self.assertIn('expected i32',c.diag(path,2)[0]['message'])

    def test_std_http_api_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'http-api.mor'
        source='import http "std:http"; export fn moraine_main(argc:i32)->i32 {using b=alloc_u8(64u32);let n:u32=http.received_size(borrow b);return 0;}'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        labels={x['label'] for x in c.ask('completion',path,p(source,'http.received_size',len('http.')))['result']}
        self.assertTrue({'received_size','route_is','query_u32','respond_u32'}<=labels)
        self.assertIn('pub fn received_size',c.ask('hover',path,p(source,'http.received_size',len('http.receiv')))['result']['contents']['value'])
        c.change(path,2,{'text':source.replace('borrow b','true')})
        self.assertIn('explicit borrow',c.diag(path,2)[0]['message'])

    def test_cabi_scalar_export_lsp(self):
        c=self.client;c.init(self.root);path=self.root/'lib.mor'
        source='export fn morcalc_square(n:u32)->i64 {return 42i64;} fn call()->i64{return morcalc_square(1u32);}'
        c.open(path,source);self.assertEqual(c.diag(path,1),[])
        point=p(source,'morcalc_square(1u32)',len('morcalc_sq'))
        self.assertIn('morcalc_square',c.ask('hover',path,point)['result']['contents']['value'])
        self.assertEqual(c.ask('definition',path,point)['result']['range']['start'],p(source,'morcalc_square(n'))
        c.change(path,2,{'text':source.replace('morcalc_square(1u32)','morcalc_square(true)')})
        self.assertIn('expected u32',c.diag(path,2)[0]['message'])

    def test_protocol_and_position_encoding(self):
        c=self.client;caps=c.init(self.root)
        self.assertEqual(caps['capabilities']['positionEncoding'],'utf-16')
        self.assertEqual(caps['capabilities']['textDocumentSync']['change'],2)
        c.raw(b'{')
        err=c.wait(lambda m:m.get('error',{}).get('code')==-32700)
        self.assertEqual(err['id'],None)
        self.assertEqual(c.request('mor/nonexistent')['error']['code'],-32601)
        c.send('$/cancelRequest',{'id':c.ident+1})
        self.assertEqual(c.request('textDocument/hover',{})['error']['code'],-32800)
        self.assertEqual(c.stop(),(0,b''))
        self.assertFalse(c.marker.exists())

    def test_overlays_diagnostics_definition_completion_and_hover(self):
        c=self.client;c.init(self.root)
        main=self.root/'main.mor';lib=self.root/'math.mor'
        lib.write_text('pub fn score(x: i32) -> i32 { return false; }')
        base='import math "math.mor";\nfn f() -> i32 { unsafe { let s: ptr=cstr("中😀"); } return math.score(2); }\n'
        c.open(main,base)
        on_disk=c.diag(lib)
        self.assertIn('expected i32, found bool',on_disk[0]['message'])
        correct='pub fn score(x: i32) -> i32 { return x; }\npub fn overlay_only() -> i32 { return 9; }\nfn secret() -> i32 { return 7; }'
        c.open(lib,correct,7)
        self.assertEqual(c.diag(lib,7),[])
        goto=c.ask('definition',main,p(base,'score',2))['result']
        self.assertEqual(goto,{'uri':lib.as_uri(),'range':{'start':{'line':0,'character':7},'end':{'line':0,'character':12}}})
        hover=c.ask('hover',main,p(base,'score',1))['result']
        self.assertEqual(hover['range']['start'],p(base,'score'))
        self.assertIn('pub fn score(x: i32)',hover['contents']['value'])
        broken=base.replace('score(2)','')
        c.change(main,2,{'range':{'start':p(base,'score'),'end':p(base,'score',8)},'text':''})
        failure=c.diag(main,2)
        self.assertIn('expected an identifier',failure[0]['message'])
        labels=[i['label'] for i in c.ask('completion',main,p(broken,'math.;',5))['result']]
        self.assertEqual(labels,['overlay_only','score'])
        c.change(main,1,{'text':'not valid'})
        labels=[i['label'] for i in c.ask('completion',main,p(broken,'math.;',5))['result']]
        self.assertEqual(labels,['overlay_only','score'])
        c.send('textDocument/didClose',{'textDocument':{'uri':lib.as_uri()}})
        self.assertEqual(c.diag(lib),[])
        c.change(main,3,{'text':base})
        self.assertIn('expected i32',c.diag(lib)[0]['message'])
        self.assertEqual(c.stop(),(0,b''))
        self.assertFalse(c.marker.exists())

    def test_virtual_import_ownership_accuracy_and_local_scope(self):
        c=self.client;c.init(self.root)
        main=self.root/'main.mor';virtual=self.root/'new.mor'
        c.open(virtual,'pub fn ping() -> i32 { return 1; }',10)
        c.diag(virtual,10)
        text='import m "new.mor";\nfn f() -> i32 { unsafe { let s: ptr=cstr("😀中"); } using b=alloc_u8(1u32); free b; return widen_i32(b[0u32]); }'
        c.open(main,text,4)
        d=c.diag(main,4)
        self.assertIn('owned buffer was freed',d[0]['message'])
        self.assertEqual(d[0]['range']['start'],p(text,'b[0'))
        good=text.split('\n')[0]+'\nfn f() -> i32 { let local_visible: i32=1; if true { let local_hidden:i32=2; } return m.ping(); }'
        c.change(main,5,{'text':good})
        self.assertEqual(c.diag(main,5),[])
        self.assertEqual(c.ask('definition',main,p(good,'ping',1))['result']['uri'],virtual.as_uri())
        partial=good.replace('m.ping()','local_')
        c.change(main,6,{'text':partial})
        c.diag(main,6)
        labels=[i['label'] for i in c.ask('completion',main,p(partial,'local_;',6))['result']]
        self.assertEqual(labels,['local_visible'])
        c.send('textDocument/didClose',{'textDocument':{'uri':main.as_uri()}})
        self.assertEqual(c.diag(main),[])
        self.assertEqual(c.stop(),(0,b''))

    def test_symlinks_and_workspace_boundary(self):
        c=self.client
        root=self.root/'workspace';root.mkdir()
        outside=self.root/'outside.mor'
        outside.write_text('pub fn forbidden() -> bool { return 7; }')
        alias=root/'escape.mor';alias.symlink_to(outside)
        c.init(root)
        main=root/'main.mor';text='import e "escape.mor";\nfn f() -> i32 { return e.forbidden(); }'
        c.open(main,text)
        self.assertIn('symbolic link',c.diag(main,1)[0]['message'].replace('symlink','symbolic link'))
        self.assertIsNone(c.ask('definition',main,p(text,'forbidden',1))['result'])
        self.assertEqual(c.ask('completion',outside,{'line':0,'character':0})['error']['code'],-32602)
        self.assertEqual(c.stop(),(0,b''))
        self.assertFalse(c.marker.exists())

    def test_builtin_module_definition_and_workspace_alias(self):
        c=self.client
        real=self.root/'real';real.mkdir()
        alias=self.root/'alias';alias.symlink_to(real,target_is_directory=True)
        c.init(alias)
        doc=alias/'main.mor';text='import core "std:core";\nfn f() -> bool { return core.is_byte(7u64); }'
        c.open(doc,text,3)
        self.assertEqual(c.diag(doc,3),[])
        target=c.ask('definition',doc,p(text,'is_byte',1))['result']
        self.assertEqual(target['uri'],(ROOT/'stdlib/core.mor').as_uri())
        c.send('textDocument/didClose', {'textDocument':{'uri':doc.as_uri()}})
        self.assertEqual(c.diag(doc),[])
        self.assertEqual(c.stop(),(0,b''))

    def test_editor_grammar_and_config(self):
        path=ROOT/'editors/vscode'
        pkg=json.loads((path/'package.json').read_text())
        self.assertEqual(pkg['contributes']['languages'][0]['extensions'],['.mor'])
        self.assertEqual(pkg['main'],'./extension.js')
        from moraine_version import VERSION
        self.assertEqual(pkg['version'],VERSION)
        self.assertEqual(pkg['dependencies']['vscode-languageclient'],'9.0.1')
        self.assertEqual(pkg['devDependencies']['@vscode/vsce'],'4.1.1')
        self.assertEqual(pkg['overrides']['@vscode/vsce']['minimatch'],'11.0.28')
        self.assertEqual(pkg['contributes']['configuration']['properties']['moraine.sdkPath']['scope'],'machine')
        self.assertEqual(pkg['capabilities']['untrustedWorkspaces']['supported'],'limited')
        self.assertEqual(pkg['capabilities']['virtualWorkspaces']['supported'],False)
        self.assertTrue(all(x.startswith('onCommand:') for x in pkg['activationEvents']))
        lock=json.loads((path/'package-lock.json').read_text())
        self.assertEqual(lock['packages']['node_modules/vscode-languageclient']['version'],'9.0.1')
        self.assertTrue(all(p.get('resolved','').startswith('https://registry.npmjs.org/')
            and 'integrity' in p for name,p in lock['packages'].items() if name))
        cfg=json.loads((path/'language-configuration.json').read_text())
        self.assertEqual(cfg['comments']['lineComment'],'//')
        zh_rules=[re.compile(r['match']) for r in json.loads((path/'syntaxes/moraine-zh.tmLanguage.json').read_text())['patterns'] if r.get('name')=='keyword.control.moraine.zh' and 'match' in r]
        for keyword in ('模块','公开'):
            self.assertTrue(any(r.search(keyword) for r in zh_rules),keyword)
            self.assertFalse(any(r.search(keyword+'化') for r in zh_rules),keyword)
        grammar=json.loads((path/'syntaxes/moraine.tmLanguage.json').read_text())
        rules=[re.compile(rule['match']) for rule in grammar['patterns'] if 'match' in rule]
        for example in ('// comment','fn score','borrow','u32','4u32','=>'):
            self.assertTrue(any(r.search(example) for r in rules),example)

if __name__=='__main__':unittest.main()
