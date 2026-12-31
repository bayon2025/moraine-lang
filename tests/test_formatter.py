"""Production lexer round-trip, CLI safety, and native behavior proofs."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from moraine_fmt import format_source, lexemes


class FormatterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name).resolve()

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, str(ROOT / "moraine.py"), *map(str,args)],
                                cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def source(self, text, name="program.mor"):
        p = self.work / name
        p.write_text(text)
        return p

    def test_zh_cli_preserves_literals_blocks_and_spelling(self):
        original = ('函数  主（ ） 返回 整数  \r\n'
                    '    # 保留  注释\r\n'
                    '    输出  "😀  # // ，\\u0031"//  内容\r\n'
                    '    设 数量：整数＝- 1+2*3\r\n'
                    '    若 数量<10 且 数量>0\r\n'
                    '        返回  数量- 5\r\n    返回 0')
        path = self.work / "示例.zh"
        path.write_bytes(original.encode())
        self.cli("fmt", "--check", path, code=1)
        self.assertEqual(path.read_bytes(), original.encode())
        self.cli("fmt", path)
        self.assertEqual(path.read_bytes(), (
            '函数 主（） 返回 整数\r\n'
            '    # 保留  注释\r\n'
            '    输出 "😀  # // ，\\u0031"  //  内容\r\n'
            '    设 数量： 整数 ＝ -1 + 2 * 3\r\n'
            '    若 数量 < 10 且 数量 > 0\r\n'
            '        返回 数量 - 5\r\n    返回 0\r\n').encode())
        self.cli("fmt", "--check", path)

    def test_zh_invalid_mixed_batch(self):
        native = self.source("fn f()->unit{}")
        for invalid in ['  输出 1', '输出 "abc', '返回 (1]', '设 a = 列表<整数()']:
            path = self.source(invalid, "错误.zh")
            self.assertIn("1:", self.cli("fmt", native, path, code=1).stderr)
            self.assertEqual(path.read_text(), invalid)
            self.assertEqual(native.read_text(), "fn f()->unit{}")

    def test_zh_examples_and_generics(self):
        from moraine_frontends import load
        fmt = load("zh").format_source
        self.assertEqual(fmt("设 项=数据 . make : : < 结果 < 整数,字节 > > (1,2)"),
                         "设 项 = 数据.make::<结果<整数, 字节>>(1, 2)\n")
        multiline = '返回 JSON.构建({\n    "括号": "}",\n    "列表": [1, 2]\n})\n'
        self.assertEqual(fmt(multiline),multiline)
        with self.assertRaises(ValueError):
            fmt(multiline.replace('})', '])'))
        self.assertEqual(fmt("函数 处理 < 元素: 规则 > (数: 元素) 返回 可选 < 元素 >"),
                         "函数 处理<元素: 规则>(数: 元素) 返回 可选<元素>\n")
        for path in (ROOT / "examples").rglob("*.zh"):
            with self.subTest(path=path):
                formatted = fmt(path.read_text())
                self.assertEqual(fmt(formatted), formatted)

    def test_known_syntax_and_comment_literal_roundtrip(self):
        original = '''// license:  keep exact spaces
import stats  "std:stats";  // trailing import
struct Pair{ x:u32, y:i16,}
fn f(a:i32, b:borrow mut [u8])->outcome {
let p:Pair=Pair(2u32,-3i16);var arr:[u8;2]=[1u8,2u8,]; // array
arr[1u32]=arr[0u32]+1u8;
if ! (a<3){return ok(-a);}else{unsafe {let s:ptr=cstr("quoted \\" brace { //");}}
match err(a){ok(v){return ok(v);}err(e){return err(e);}}
}
'''
        actual = format_source(original)
        self.assertEqual(format_source(actual), actual)
        self.assertEqual([x for x,_ in lexemes(original)], [x for x,_ in lexemes(actual)])
        self.assertIn('struct Pair {\n    x: u32,\n    y: i16,\n}', actual)
        self.assertIn('var arr: [u8; 2] = [1u8, 2u8,]; // array', actual)
        self.assertIn('} else {', actual)
        self.assertIn('return ok(-a);', actual)
        self.assertIn('// license:  keep exact spaces', actual)

    def test_all_checked_in_sources_are_idempotent(self):
        files = sorted((ROOT/"examples").rglob("*.mor")) + sorted((ROOT/"stdlib").glob("*.mor"))
        self.assertGreaterEqual(len(files), 30)
        for path in files:
            with self.subTest(path=path.relative_to(ROOT)):
                source = path.read_text()
                formatted = format_source(source)
                self.assertEqual(format_source(formatted), formatted)
                self.assertEqual([t for t,_ in lexemes(source)],[t for t,_ in lexemes(formatted)])

    def test_cli_check_atomic_format_and_native_semantics(self):
        src = self.source('export fn main()->i32 {let x:i16=-32768i16; var i:i32=0;while i<4{i=i+1;} // exact\nreturn i+widen_i32(x+32767i16);}')
        original=src.read_bytes()
        os.chmod(src, 0o640)
        inode=src.stat().st_ino
        before=self.work/"before"
        after=self.work/"after"
        self.cli("build",src,"-o",before)
        check=self.cli("fmt","--check",src,code=1)
        self.assertIn("formatting required",check.stderr)
        self.assertEqual(src.read_bytes(),original)
        self.assertEqual(src.stat().st_ino,inode)
        self.cli("fmt",src)
        self.assertNotEqual(src.stat().st_ino,inode)
        self.assertEqual(stat.S_IMODE(src.stat().st_mode),0o640)
        formatted=src.read_bytes()
        self.assertEqual(formatted.decode(),format_source(original.decode()))
        self.cli("fmt","--check",src)
        stable=src.stat()
        self.cli("fmt",src)
        self.assertEqual(src.stat().st_ino,stable.st_ino)
        self.assertEqual(src.stat().st_mtime_ns,stable.st_mtime_ns)
        self.cli("build",src,"-o",after)
        results=[subprocess.run([path],timeout=5,capture_output=True) for path in (before,after)]
        self.assertEqual([(r.returncode,r.stdout) for r in results],[(3,b""),(3,b"")])
        self.assertFalse(list(self.work.glob(".moraine-fmt-*")))

    def test_invalid_batch_and_symlinks_never_modify(self):
        good=self.source("fn f()->unit{}", "good.mor")
        bad=self.source("fn f( {", "bad.mor")
        initial=(good.read_bytes(),bad.read_bytes())
        failure=self.cli("fmt",good,bad,code=1)
        self.assertIn("error:",failure.stderr)
        self.assertIn("^",failure.stderr)
        self.assertEqual((good.read_bytes(),bad.read_bytes()),initial)
        self.cli("fmt","--check",bad,code=1)
        self.assertEqual(bad.read_bytes(),initial[1])
        symlink=self.work/"link.mor"
        symlink.symlink_to(good)
        self.cli("fmt",symlink,code=1)
        real=self.work/"parent"
        real.mkdir()
        nested=real/"source.mor"
        nested.write_bytes(initial[0])
        alias=self.work/"alias"
        alias.symlink_to(real,target_is_directory=True)
        self.cli("fmt",alias/"source.mor",code=1)
        self.assertEqual(nested.read_bytes(),initial[0])
        self.assertEqual(good.read_bytes(),initial[0])
        hard=self.work/"hard.mor"
        hard.hardlink_to(good)
        self.cli("fmt",hard,code=1)
        self.assertEqual(good.read_bytes(),initial[0])
        if hasattr(os,"mkfifo"):
            pipe=self.work/"pipe.mor"
            os.mkfifo(pipe)
            self.cli("fmt",pipe,code=1)

    def test_comment_only_empty_and_crlf_preserve_lexemes(self):
        for source in ("", " \n\t", "// exact  \n", "fn f()->unit{ // a\r\n// b\r\n}\r\n",
                       "fn f(a:i32)->i32{ return a /* invalid */;}"):
            if "invalid" in source:
                with self.assertRaises(Exception):
                    format_source(source)
                continue
            formatted=format_source(source)
            self.assertEqual(format_source(formatted),formatted)
            self.assertEqual([t for t,_ in lexemes(source)],[t for t,_ in lexemes(formatted)])


if __name__=="__main__":
    unittest.main()
