# Moraine SDK 0.18：小型可移植字节统计器

`examples/sdk.json` 是四种目标的实例。清单只有 `version: 1` 和已声明的 `targets`；入口必须是相对清单位置的普通 `.mor` 路径。不支持依赖下载、构建脚本或钩子。

| 配置 | 能力 | SDK 产物 |
|---|---|---|
| `hosted` | 本机程序、可选 `std:io` 和 C FFI | macOS / Linux 可执行文件 |
| `core` | 无外部函数、无堆、无宿主 I/O | 本机目标文件，可被另一个程序链接 |
| `kernel` | 固定 i386，精确的内核平台 ABI；无宿主运行时 | Multiboot 内核 ELF（Linux GNU 工具） |
| `user` | 固定 i386，用户态 syscall 桩；无宿主运行时或堆 | 独立 `.morapp`（Linux GNU 工具） |

容量、调用能力使用编译期检查，并不承诺操作系统级任意代码沙箱。旧项目的无 profile 命令仍保留。kernel/user 的真实构建还检查入口 ABI；`sdk check` 的职责是静态源与能力检查，不链接、不运行。

## 在 Mac 或 Linux 运行

```sh
# Run from your extracted SDK or source root.
out="$(mktemp -d)"
./moraine sdk check examples/sdk.json
./moraine sdk build examples/sdk.json --profile hosted -o "$out/stat"
"$out/stat" examples/boot-files/sample.txt
"$out/stat" examples/boot-files/empty.bin
"$out/stat" examples/boot-files/binary.bin
./moraine sdk build examples/sdk.json --profile core -o "$out/core.o"
```

输出分别是：

```text
bytes=46 newlines=2 sum32=4196
bytes=0 newlines=0 sum32=0
bytes=8 newlines=2 sum32=481
```

空文件和任意二进制字节是合法输入，文本编码与这里的统计无关。没有指定或指定多个路径时返回 2，打开失败返回 3，读/关闭或计数越界返回 4，输出失败返回 5。这里的行数是 LF 次数，不是人眼看到的段落数；sum32 只是可重复的非密码学累加和。

## 运行在 QEMU

在已经配置 GNU as/ld/objcopy、LLVM 与 QEMU 的 Linux 上，同一个 `out` 路径中：

```sh
./moraine sdk build examples/sdk.json --profile kernel -o "$out/kernel.elf"
./moraine sdk build examples/sdk.json --profile user -o "$out/stat.morapp"
./moraine bare archive-pack -o "$out/stat.mfs" --app stat="$out/stat.morapp" \
  --file sample.txt=examples/boot-files/sample.txt \
  --file empty.bin=examples/boot-files/empty.bin --file binary.bin=examples/boot-files/binary.bin
./moraine bare console "$out/kernel.elf" --archive "$out/stat.mfs" --ram-mib 8
```

串口输入 `run stat sample.txt`、`run stat empty.bin`、`run stat binary.bin` 及 `exit`。应用打印相同的统计行；`USER …` 是内核自己的退出日志，不是应用正文。

两个适配器共同调用真实的 `stdlib/stats.mor`，例如：

```moraine
pub fn count_lf(count: u32, value: u32) -> u32 {
    if value == 10u32 { return count + 1u32; }
    return count;
}
```

宿主拿到的是 `u64`；只有检查值是字节以后才调用 `narrow_u32`，避免静默截断。受控语法与语义压力集通过固定种子重复生成；它不是覆盖率证明，也不是任意输入的编译器正确性保证。
