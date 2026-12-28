"""Opt-in exact Unicode JSON key lookup against Python reference data."""
import json
import pathlib
import random
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'


class JsonUtf8MemberTests(unittest.TestCase):
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_scalar_exact_escaped_duplicates_and_bounds(self):
        values=[]
        rng=random.Random(291)
        keys=['中文','😀','e\u0301','é','a\0b','\\','\n','"','/', '𐐷','a','', 'Ａ','A']
        for i,key in enumerate(keys):
            for escaped in (False,True):
                others=[k for k in keys if k!=key]
                chosen=rng.sample(others,3)
                obj={k:-7 for k in chosen};obj[key]=i+100
                values.append((json.dumps(obj,ensure_ascii=escaped).encode(),key.encode(),i+100))
        values.extend([
            ('{"中文":1,"\\u4e2d\\u6587":2}'.encode(),'中文'.encode(),'duplicate'),
            ('{"😀":1,"\\ud83d\\ude00":2}'.encode(),'😀'.encode(),'duplicate'),
            ('{"e\\u0301":1,"é":2}'.encode(),'e\u0301'.encode(),1),
            ('{"e\\u0301":1,"é":2}'.encode(),'é'.encode(),2),
            ('{"e\\u0301":1}'.encode(),'é'.encode(),'absent'),
            ('{"Ａ":2}'.encode(),b'A','absent'),
            (b'{"\\u0000":1,"\\u0000":2}',b'\x00','duplicate'),
            (b'{"x":3,"x":4}',b'x','duplicate'),
            (b'{"x":3,"y":4}',b'z','absent'),
            (b'{"x":1,}',b'x','invalid'),
            (b'{"\\ud83d":1}',b'x','invalid'),
            (b'{"\xff":1}',b'x','invalid'),
            (b'{"x":1}',b'\xc0\xaf','invalid'),
            (b'{}',b'\xed\xa0\x80','invalid'),
            (b'{"x":1}',b'\xf4\x90\x80\x80','invalid'),
            (b'[]',b'x','invalid'),
            (b'{',b'x','invalid'),
        ])
        lines=['import j "std:json";']
        def allocate(name,data):
            if not data:return f'using {name}=string_utf8();'
            parts=[f'using {name}=alloc_u8({len(data)}u32); if !buffer_ok({name}) {{return false;}}']
            parts.extend(f'{name}[{i}u32]={byte}u8;' for i,byte in enumerate(data))
            return '\n'.join(parts)
        for i,(raw,key,expected) in enumerate(values):
            lines.append(f'fn t{i}()->bool {{')
            lines.append(allocate('input',raw));lines.append(allocate('key',key))
            lines.append(f'let at:u32=j.member_utf8(borrow input,0u32,{len(raw)}u32,borrow key);')
            if isinstance(expected,str):lines.append(f'return at==j.{expected}();')
            else:
                lines.append(f'match j.integer_i64(borrow input,at,{len(raw)}u32) {{ok(n){{return n=={expected}i64;}} err(e){{return false;}}}}')
            lines.append('}')
        # Native by-value ASCII API remains exactly compatible, including rejection
        # of an otherwise valid non-ASCII requested key.
        raw='{"中文":1,"a":2,"\\u0061":3}'.encode()
        lines.extend(['fn legacy()->bool {',allocate('input',raw),
            'let k:[u8;1]=[97u8];let han:[u8;6]=[228u8,184u8,173u8,230u8,150u8,135u8];',
            f'return j.member(borrow input,0u32,{len(raw)}u32,slice(k,0u32,1u32))==j.duplicate() && j.member(borrow input,0u32,{len(raw)}u32,slice(han,0u32,6u32))==j.absent();','}'])
        lines.extend(['fn limits()->bool { using input=alloc_u8(2u32);using huge=alloc_u8(65537u32);using key=string_utf8(); if !buffer_ok(input) || !buffer_ok(huge) {return false;} input[0u32]=123u8;input[1u32]=125u8;',
                      'return j.member_utf8(borrow input,0u32,2u32,borrow huge)==j.invalid() && j.member_utf8(borrow input,0u32,3u32,borrow key)==j.invalid(); }',
                      'export fn main()->i32 {'])
        lines.extend(f'if !t{i}() {{return {i+1};}}' for i in range(len(values)))
        lines.extend(['if !legacy() {return 99;} if !limits() {return 100;} return 0;}'])
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td);source=path/'check.mor';source.write_text('\n'.join(lines))
            exe=path/'probe';self.cmd(CLI,'build',source,'-o',exe);self.cmd(exe)
            # All imported JSON functions must remain usable in a no-FPU profile.
            source.write_text('import j "std:json"; export fn main()->i32 { return 0; }')
            ir=self.cmd(CLI,'ir',source,'--profile','kernel')
            for token in (b'@calloc',b'@moraine_os_',b' sitofp ',b' uitofp ',b' fptoui ',b' fptosi '):
                self.assertNotIn(token,ir)

    def test_chinese_literal_and_escaped_lookup(self):
        with tempfile.TemporaryDirectory() as td:
            source=pathlib.Path(td)/'中文.zh'
            source.write_text(r'''导入 JSON "std:json"
函数 主() 返回 整数
    设 对象: 文本 = "{\"\\u4e2d\\u6587\\ud83d\\ude00\":42}"
    设 键: 文本 = "中文😀"
    常量 偏移: 无符号整数 = JSON.member_utf8(借用 对象, 0u32, 字节数(对象), 借用 键)
    匹配 JSON.integer_i64(借用 对象, 偏移, 字节数(对象))
        成功 数字
            若 数字 == 42i64
                返回 0
            返回 1
        失败 错误
            返回 2
''')
            self.cmd(CLI,'zh','run',source)
