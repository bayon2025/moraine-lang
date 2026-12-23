# Moraine 0.19：从新项目到离线锁定

## 创建工程

```sh
work="$(mktemp -d)"
./moraine project init --project "$work/my-app"
./moraine project run --project "$work/my-app"
./moraine project init --project "$work/my-lib" --template library
```

app 模板可直接运行，library 模板提供 `pub fn` 入口供其他项目导入。init 只接受新的或空的普通目录；即使再运行一遍也不会覆盖已有文件。

## 使用一个本地包

```sh
cp -R examples/package-demo "$work/demo"
./moraine project lock --project "$work/demo"
./moraine project run --locked --project "$work/demo"
```

示例的根清单声明 `"math":{"path":"vendor/math","version":"1.0.0"}`。根源码写 `import math "pkg:math";`，可使用 math 清单入口的公开函数；math 再声明 `vendor/offset` 的2.0.0版。包的位置只来自清单，不接受 URL、~、父目录、绝对路径或链接；每一级只给自己声明的依赖起别名。普通相对导入不能跨包或跳过声明，`pkg:math` 只引用包入口，不开放任意内部文件路径。

锁以相对路径、规范化清单、源码内容和传递依赖生成 SHA-256 内容指纹。复制整个工程到另一目录，重算锁应逐字相同。普通 check/build/run 不改锁；加 `--locked` 时，缺锁、版本不匹配或源码改动就拒绝。修改包后先审查差异，再显式 `project lock`。SHA-256 内容对应关系不是软件签名或安全审计。只支持已放好的包，不联网下载、不执行安装脚本。框架限制最多16个依赖、8层、64份源码以及4 MiB源代码。

## 格式化

```sh
./moraine fmt --check "$work/demo/main.mor"   # 有差异返回1，不写
./moraine fmt "$work/demo/main.mor"           # 显式改文件
./moraine fmt --check "$work/demo/main.mor"
```

格式器以固定四空格布局，保持注释和字符串字面量文本，检查 token 回读及语法，不要求包导入已经解决。语法错误整个输入批次不写；格式完成后再次运行应无差异。它不是类型检查；继续用 `project check` 验证语义。格式改变源码字节，因此旧内容锁失效，重锁前应检查 diff。

## 用户态目标（Linux）

把示例另复制到干净目录，在该副本的 `moraine.json` 把 `entry` 改成 `user.mor`，保留同一个 math 和 offset：

```sh
./moraine project lock --project "$work/user-demo"
./moraine project build --profile user --locked --project "$work/user-demo"
# 使用已构建的 kernel.elf，并传入实际应用：
./moraine bare console kernel.elf --app "$work/user-demo/.moraine/package-demo.morapp" --ram-mib 8
# 串口输入 user，最后输入 exit。
```

`user` 目标产出离线链接的 MAPP，仍受独立用户 ABI 限制。包解析只在编译阶段发生，QEMU 不读取宿主的 vendor 目录。没有 registry、远程包、版本范围、任意外部路径和自动依赖安装；此版也没有把本地包工作区集成进编辑器或 SDK 清单。
