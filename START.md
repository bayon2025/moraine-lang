# Moraine 0.21 SDK 预览：离线起步

这是可解包使用的 SDK：包含编译器 Python 源、CLI、标准库、LSP、语法和示例。它不自带 Python、LLVM、Clang、GNU 工具或 QEMU，不会自动联网、装包或改系统设置。建议把 SDK 文件夹和自己的工程放在不同目录。

## 校验下载并解包

1. 在可信私有交付中保存 SDK 压缩包，并用 `shasum -a 256 文件名`（Mac）或 `sha256sum 文件名`（Linux）对照随交付公布的整包 SHA-256。不要用包里自带的清单代替可信的外部摘要。
2. 如果你已有可信的同版 Moraine，可在解包前额外执行 `moraine release verify 文件名`。它不解包，会拒绝损坏、额外或不安全的成员，并验证每个文件的 SHA-256。校验一致不代表数字签名或发布者身份证明，本预览未签名。
3. 仅解包通过校验的文件，使用新建的私有空目录。将下例 `ARCHIVE` 换成已保存的绝对路径：

```sh
ARCHIVE=/absolute/path/moraine-0.21-sdk.tar.gz
install_dir="$(mktemp -d)"
tar -xzf "$ARCHIVE" -C "$install_dir"
cd "$install_dir/moraine-0.21"
SDK="$(pwd -P)"
"$SDK/moraine" --version
"$SDK/moraine" doctor
```

项目不必位于 SDK 文件夹里，也不必把 SDK 加进全局 PATH。移除时先停止该 SDK 的 LSP 进程，再删除这一份解包目录；不要删除另外存放的工程或项目锁文件。

## 从空目录做一个工程

```sh
work="$(mktemp -d)"
cd "$work"
work="$(pwd -P)"
"$SDK/moraine" project init --template starter --project "$work/hello"
"$SDK/moraine" fmt --check "$work/hello/main.mor"
"$SDK/moraine" project lock --project "$work/hello"
"$SDK/moraine" project check --locked --project "$work/hello"
"$SDK/moraine" project build --locked --project "$work/hello"
"$SDK/moraine" project run --locked --project "$work/hello"
"$SDK/moraine" project test --locked --project "$work/hello"
python3 "$SDK/tools/sdk_smoke.py"
```

程序打印 `Moraine SDK ready`。测试验证这个 stdout 和退出码。格式化器默认拒绝符号链接（包括路径中间的目录链接）；上面用 `pwd -P` 取实体路径，兼容 Mac 的 `/tmp` 链接。修改代码会让锁过期；审核改动后再显式执行 `project lock`。

## 依赖与兼容性

| 用途 | 宿主要求与本轮边界 |
|---|---|
| check、fmt、lock、LSP、release verify | Python 3.9+ 语法和标准库；0.21 本机验证见交付记录；0.20 曾在 Mac Python 3.11 与 Linux 3.12 上验收。 |
| Mac 本机程序 | 可用的 Clang、系统链接环境；调试符号另需 dsymutil。 |
| Linux 本机程序 | Clang 工具链，或显式设置 `MORAINE_LLVM_LIBRARY` 使用本机 libLLVM 加兼容 C 编译器（例如 `CC=cc`）。 |
| i386 内核和 .morapp | GNU as/ld/objcopy 和 LLVM；0.20 曾验证 Linux x86_64 工具路径。 |
| QEMU 运行 | 另需 QEMU system x86 和适配固件；SDK 不附带模拟器/固件。 |
| IDE 接入 | 可选，使用 stdio LSP 和显式 CLI 操作。[接入约定](IDE.md)，无扩展安装。 |

SDK 容器格式为 1，语言/工具版本为 0.21 预览，与容器格式不是同一概念。1.0 之前，语法、包清单、锁格式、调试接口、ABI 等仍可能改变；固定整份工具版本，升级后重跑验证。SDK 不承诺跨架构实机启动、完整进程隔离或生产级可用性。

## 做个实际能用的工具：复制文件，不覆盖

复制本 SDK 的 `examples/morcopy` 到你自己的目录，再在代码工坊作为工程打开。项目入口是 `main.mor`，SDK 指向本版目录。终端用法：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project test --locked
printf '测试\n' > input.txt
"$SDK/moraine" project run --locked -- input.txt output.txt
cmp input.txt output.txt
```

它支持空文件、中文文件名和含 NUL 的二进制文件。目标必须是新文件；重复运行会退出 4，不覆盖旧内容。输入不存在退出 3，参数不够退出 2，读写失败退出 5（可能留下部分目标）。使用 `--help` 查看用法。参见 [0.21 规范](SPEC.md#021宿主命令行文件工具)。
