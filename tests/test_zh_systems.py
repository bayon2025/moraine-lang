"""End-to-end Chinese system programming examples."""
import unittest
import test_zh_stdlib as std

EX = std.ROOT / 'examples/zh-systems'
CLI = std.CLI


class Systems(unittest.TestCase):
    setUp = std.ChineseStdlibTests.setUp
    project = std.ChineseStdlibTests.project
    cmd = std.ChineseStdlibTests.cmd

    def locked(self, name, caps):
        app, path = self.project(name, (EX / (name+'.zh')).read_text(), caps)
        return [CLI, 'zh', 'run', '--project', app, '--locked', path]

    def test_files(self):
        run = self.locked('files', ['args','file.read','fs.directory','file.write'])
        (self.root/'src').write_text('中文')
        args = ['--arg='+str(a) for a in (self.root,'src','tmp','dst','out')]
        self.assertIn(b'--directory', self.cmd(*run,*args,code=1).stderr)
        run.append('--directory')
        self.assertIn(b'--file-write', self.cmd(*run,*args,code=1).stderr)
        self.assertFalse((self.root/'tmp').exists())
        run.append('--file-write')
        self.cmd(*run,*args)
        self.assertEqual((self.root/'dst').read_text(),'中文')
        self.assertTrue((self.root/'out').is_dir())
        self.cmd(*run,*args,code=3)

    def test_process(self):
        run = self.locked('process', ['args','env.read','process.spawn'])
        run.extend(['--arg=PATH','--arg=/bin/echo','--arg=ABC'])
        self.assertIn(b'--env-read', self.cmd(*run,code=1).stderr)
        self.assertIn(b'--spawn', self.cmd(*run,'--env-read',code=1).stderr)
        self.cmd(*run,'--env-read','--spawn')
        self.cmd(*run[:-1],'--arg=BAD','--env-read','--spawn',code=3)

    def test_options(self):
        self.cmd(CLI,'zh','run',EX/'options.zh')
        src = self.root/'check.zh'
        code = (EX/'options.zh').read_text()
        src.write_text(code.replace('有值(', '有值<无符号整数>(').replace('无值()', '无值<无符号整数>()'))
        self.cmd(CLI,'zh','check',src)
        src.write_text(code.replace('无值()', '无值(0u32)'))
        self.assertIn('无值不能携带参数', self.cmd(CLI,'zh','check',src,code=1).stderr.decode())
        src.write_text(code.replace('可选<无符号整数>', '可选<文本>'))
        self.cmd(CLI,'zh','check',src,code=1)

    def test_tasks(self):
        self.assertIn(b'task.parallel', self.cmd(CLI,'zh','check',EX/'tasks.zh',code=1).stderr)
        run = self.locked('tasks', ['heap','task.parallel'])
        self.cmd(*run)
        src = run[-1]
        src.write_text(src.read_text().replace('借用 可变 目标','借用 可变 原始'))
        error = self.cmd(CLI,'zh','lower','--project',src.parent,src,code=1)
        self.assertIn('不能使用同一向量',error.stderr.decode())
