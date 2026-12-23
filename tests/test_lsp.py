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
        self.send('textDocument/didOpen',{'textDocument':{'uri':path.as_uri(),'version':version,'languageId':'moraine','text':text}})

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
        cfg=json.loads((path/'language-configuration.json').read_text())
        self.assertEqual(cfg['comments']['lineComment'],'//')
        grammar=json.loads((path/'syntaxes/moraine.tmLanguage.json').read_text())
        rules=[re.compile(rule['match']) for rule in grammar['patterns'] if 'match' in rule]
        for example in ('// comment','fn score','borrow','u32','4u32','=>'):
            self.assertTrue(any(r.search(example) for r in rules),example)

if __name__=='__main__':unittest.main()
