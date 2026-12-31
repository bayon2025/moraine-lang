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
