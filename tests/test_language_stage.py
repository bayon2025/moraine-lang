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
