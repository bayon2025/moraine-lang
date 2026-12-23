# Moraine

Moraine is an experimental, statically typed systems programming language. Its Python compiler emits LLVM IR for native programs and a small i386 kernel/user-space demo. Version **0.24** is a developer SDK preview, not a stable language release or a production operating system.

Moraine 是一款实验性的静态类型系统语言。编译器以 Python 实现，直接生成 LLVM IR；可以写原生命令行工具、处理二进制文件，或在 QEMU 里研究一个小内核。**0.24 是开发者 SDK 预览版**，不是稳定的语言规格，也不是生产级操作系统。

In 0.21: hosted programs can print text, compare CLI arguments, and safely create a new output file without hand-written C declarations. See [morcopy](examples/morcopy/main.mor) and the [Chinese quick start](START.md).

0.21 增加了不用写 C 或 `unsafe` 的打印与参数判断，并可创建新文件而不覆盖旧文件。先跑 [文件复制示例](examples/morcopy/main.mor)，用法见[中文入门指南](START.md)。

In 0.22: bounded line and byte processing, a native [log search](examples/morlog), and an [integer config reader](examples/morconfig). 0.22 增加日志搜索和整数配置读取：[中文教程](START.md#找日志查配置)。

0.23 adds descriptor-relative directory traversal and [morfind](examples/morfind/main.mor), a read-only file search tool. 0.23 新增目录遍历和文件搜索：[中文入门](START.md)。

0.24 adds localhost-only TCP and a one-shot native [HTTP demo](examples/morserve/main.mor). 0.24 可以在本机跑 TCP 和一次连接后退出的 HTTP 小服务，见 [中文入门](START.md)。

## Start here / 从这里开始

Try a native terminal app first. No Rust, Node.js or QEMU is needed for this part. / 建议先做一个终端小程序，这一步不需要 Rust、Node.js 或 QEMU。

From the source or unpacked SDK directory, with Python 3.9+ and a usable native toolchain:

```sh
SDK="$(pwd -P)"
"$SDK/moraine" doctor
work="$(mktemp -d)"
cd "$work"
work="$(pwd -P)"
"$SDK/moraine" project init --template starter --project "$work/hello"
"$SDK/moraine" project lock --project "$work/hello"
"$SDK/moraine" project run --locked --project "$work/hello"
"$SDK/moraine" project test --locked --project "$work/hello"
```

Expected output includes `Moraine SDK ready` and `PASS starter-output`. The SDK does not download or bundle the host toolchain. Read [中文入门及依赖](START.md) for unpacking and prerequisites.

## What works / 当前能力

- **Native tools:** Local file I/O, fixed-width integers, checked conversions, and testable command-line programs. The [SDK example](SDK.md) shares the same byte-counting code between native programs and the QEMU demo.
- **Offline projects:** [Local packages](PACKAGES.md), explicit dependency locks, and a syntax-aware formatter. No registry, network fetch, or installation hooks.
- **Editor:** [Stdio LSP and optional integration](IDE.md). Editor assets are included; no IDE extension is installed or published by the SDK.
- **Systems experiments:** The [kernel guide](KERNEL.md) covers QEMU boot, scheduling, page tables and a restricted user-app ABI. This is not general ELF loading, a production sandbox, or a claim of physical hardware support.

原生构建已实测 **Intel Mac（x86_64）** 和 **Linux x86_64**。内核/用户应用示例需要 Linux 的 GNU 工具和 LLVM；运行它们还需要 QEMU system x86。Apple Silicon、Windows 和实体机启动不在本轮声明的验证范围。1.0 前，语言、包和 ABI 接口仍可能变化。

## Tests and distribution / 测试与打包

```sh
python3 -m unittest discover -s tests -v
out="$(mktemp -d)"
./moraine release build -o "$out/moraine-0.24-sdk.tar.gz"
./moraine release verify "$out/moraine-0.24-sdk.tar.gz"
```

The offline SDK has a strict file list and an internal SHA-256 manifest. It does not bundle Python, LLVM, GNU tools or QEMU. See [third-party tooling](THIRD_PARTY_NOTICES.md). Verification checks integrity against the manifest, not who published the archive. Use a trusted source for the archive's outer checksum.

[Language specification / 语言规范](SPEC.md) · [Developer guide / 贡献指南](CONTRIBUTING.md) · [Security / 安全政策](SECURITY.md) · [License / 许可证](LICENSE)
