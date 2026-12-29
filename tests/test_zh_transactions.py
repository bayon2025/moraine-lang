"""Real MySQL transaction shorthand with explicit result/cleanup semantics."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_mysql import fixture
from moraine_web import ROOT

SOURCE = '''导入 数据库 "std:mysql"
导入 模型 "pkg:orm"

结构 用户资料 映射 模型.User
    编号: 整数 映射 "id"
    姓名: 文本 映射 "name"

函数 写入(连接: 整数, 编号: 整数, 姓名: 借用 文本) 返回 结果<文本, 字节>
    若 模型.创建用户(连接, 编号, 姓名) != 1
        返回 失败(8u8)
    设 用户 = 用户资料.查询(编号)
    设 正文 = JSON.序列化(用户)
    返回 成功(移动 正文)

函数 写错(连接: 整数, 编号: 整数, 姓名: 借用 文本) 返回 结果<整数, 字节>
    若 模型.创建用户(连接, 编号, 姓名) != 1
        返回 失败(8u8)
    设 用户 = 用户资料.查询(9999)
    返回 成功(用户.编号)

函数 内层(连接: 整数, 编号: 整数, 姓名: 借用 文本) 返回 结果<整数, 字节>
    若 模型.创建用户(连接, 编号, 姓名) != 1
        返回 失败(8u8)
    返回 成功(编号)

函数 外层(连接: 整数, 姓名: 借用 文本) 返回 结果<整数, 字节>
    若 模型.创建用户(连接, 3, 姓名) != 1
        返回 失败(8u8)
    设 值 = 尝试 事务(连接, 内层(4, 姓名))
    返回 成功(值)

函数 主动失败(连接: 整数, 姓名: 借用 文本) 返回 结果<整数, 整数>
    若 模型.创建用户(连接, 5, 姓名) != 1
        返回 失败(-9)
    返回 失败(-78)

# Deliberately break the lifecycle to exercise cleanup-error paths.
函数 已回滚(连接: 整数, 模式: 整数) 返回 结果<整数, 字节>
    若 数据库.回滚(连接) != 0
        返回 失败(9u8)
    若 模式 == 1
        返回 成功(7)
    返回 失败(8u8)

函数 主() 返回 整数
    设 路径: 文本 = ""
    设 参数: 结果<无符号整数, 字节> = 追加参数文本(1, 路径)
    匹配 参数
        成功 长度
            若 长度 == 0u32
                返回 1
        失败 原因
            返回 1
    设 用户: 文本 = "moraine_fixture"
    设 密码: 文本 = "fixture-pass-92"
    设 姓名: 文本 = "小林😀"
    常量 连接 = 数据库.打开(路径, 用户, 密码, 用户)
    若 连接 <= 0
        返回 2
    设 结果值 = 事务(连接, 写入(1, 姓名))
    匹配 移动 结果值
        成功 内容
            输出 内容
        失败 原因
            返回 3
    设 中途 = 事务(连接, 写错(2, 姓名))
    匹配 中途
        成功 值
            返回 4
        失败 原因
            若 原因 != 2u8
                返回 5
    设 嵌套 = 事务(连接, 外层(姓名))
    匹配 嵌套
        成功 值
            返回 6
        失败 原因
            若 原因 != 250u8
                返回 7
    设 拒绝 = 事务(连接, 主动失败(姓名))
    匹配 拒绝
        成功 值
            返回 8
        失败 原因
            若 原因 != -78
                返回 9
    设 提交异常 = 事务(连接, 已回滚(1))
    匹配 提交异常
        成功 值
            返回 10
        失败 原因
            若 原因 != 253u8
                返回 11
    设 回滚异常 = 事务(连接, 已回滚(0))
    匹配 回滚异常
        成功 值
            返回 12
        失败 原因
            若 原因 != 252u8
                返回 13
    设 后续 = 事务(连接, 写入(6, 姓名))
    匹配 移动 后续
        成功 内容
            输出 内容
        失败 原因
            返回 14
    常量 坏连接 = -1
    设 开始异常 = 事务(坏连接, 内层(7, 姓名))
    匹配 开始异常
        成功 值
            返回 15
        失败 原因
            若 原因 != 250u8
                返回 16
    # A rejected inner begin must not roll back or commit a pre-existing transaction.
    若 数据库.开始事务(连接) != 0
        返回 17
    若 模型.创建用户(连接, 7, 姓名) != 1
        返回 18
    设 拒绝嵌套 = 事务(连接, 内层(8, 姓名))
    匹配 拒绝嵌套
        成功 值
            返回 19
        失败 原因
            若 原因 != 250u8
                返回 20
    若 数据库.提交(连接) != 0
        返回 21
    若 数据库.关闭(连接) != 0
        返回 22
    返回 0
'''

class TransactionTests(unittest.TestCase):
    def cli(self,*args,expected=0):
        got=subprocess.run([ROOT/"moraine",*args],capture_output=True,text=True,timeout=60)
        self.assertEqual(got.returncode,expected,got.stderr)
        self.assertNotIn("Traceback",got.stderr)
        return got.stdout

    def setup_app(self,tmp):
        app=Path(tmp).resolve()/"shop"
        self.cli("new",app,"--template","zh-shop")
        path=app/"main.zh"
        path.write_text(SOURCE)
        self.cli("zh","prepare","--locked","--project",app,path)
        return app,path

    def test_transaction_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            app,path=self.setup_app(tmp)
            baseline=(app/"main.mor").read_bytes()
            variants=[
                ("事务(连接, 写入(1, 姓名))","事务(未知, 写入(1, 姓名))"),
                ("事务(连接, 写入(1, 姓名))","事务(连接, 写入(连接, 1, 姓名))"),
                ("事务(连接, 写入(1, 姓名))","事务(连接, 不存在(1, 姓名))"),
                ("事务(连接, 写入(1, 姓名))","事务(连接, 主())"),
                ("事务(连接, 写入(1, 姓名))","事务(连接, 写入(1))"),
                ("设 结果值 = 事务","常量 结果值 = 事务"),
            ]
            for old,new in variants:
                self.assertIn(old,SOURCE)
                path.write_text(SOURCE.replace(old,new,1))
                stderr=subprocess.run([ROOT/"moraine","zh","prepare","--locked","--project",app,path],
                    capture_output=True,text=True,timeout=60)
                self.assertNotEqual(stderr.returncode,0,(old,new))
                self.assertIn("main.zh:",stderr.stderr)
                self.assertNotIn("Traceback",stderr.stderr)
                self.assertEqual((app/"main.mor").read_bytes(),baseline)

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8.x required")
    def test_real_mysql_transaction(self):
        with tempfile.TemporaryDirectory() as tmp,fixture.running() as db:
            app,path=self.setup_app(tmp)
            db.query("USE moraine_fixture;"+(app/"schema.sql").read_text())
            self.cli("project","build","--locked","--project",app)
            got=subprocess.run([app/".moraine/shop",db.sock],capture_output=True,text=True,timeout=20)
            self.assertEqual(got.returncode,0,got.stderr)
            self.assertEqual([json.loads(row) for row in got.stdout.splitlines()],
                             [dict(id=1,name="小林😀"),dict(id=6,name="小林😀")])
            self.assertEqual(db.query("SELECT id FROM moraine_fixture.users ORDER BY id"),b"1\n6\n7\n")
