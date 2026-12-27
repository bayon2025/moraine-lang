# Moraine 0.10：不链接 libc 的两条路径

示例入口在 `examples/freestanding-boot/main.mor`。它用 Moraine 切片在 4 个字节上求和并打印实际结果（30）。`--negative` 只改启动代码传给入口的标记，Moraine 期望 31，所以实际仍打印 30 且明确失败。计算不是写死的结果字符串。

## Linux 构建和真实执行

需要 GNU as/ld 及 Clang，或已存在的可信 libLLVM。下面的环境变量例子是 Debian 路径；有 Clang 时可不设：

```sh
# Run from your extracted SDK or source root.
export MORAINE_LLVM_LIBRARY=/lib/x86_64-linux-gnu/libLLVM.so.19.1
out="$(mktemp -d)"
src=examples/freestanding-boot/main.mor
./moraine bare build linux-x86_64 "$src" -o "$out/no-libc"
./moraine bare build linux-x86_64 "$src" --negative -o "$out/no-libc-negative"
./moraine bare check linux-x86_64 "$out/no-libc"
"$out/no-libc"                             # PASS sum=30，进程退出 0
"$out/no-libc-negative"; echo "$?"          # FAIL sum=30，进程退出 1
readelf -lh "$out/no-libc"
nm -u "$out/no-libc"
```

这是没有 libc 或动态加载器的真实 Linux 进程；它仍依赖 Linux 的系统调用，不等于裸机。

## 32 位 x86 Multiboot 内核

```sh
./moraine bare build multiboot-x86 "$src" -o "$out/kernel.elf"
./moraine bare build multiboot-x86 "$src" --negative -o "$out/kernel-negative.elf"
./moraine bare check multiboot-x86 "$out/kernel.elf"
readelf -lhr "$out/kernel.elf"
nm -u "$out/kernel.elf"
```

这两份是需要 Multiboot v1 加载器的 ELF32，不是软盘镜像、BIOS 扇区或通用 UEFI 程序。入口保存正确的调用栈约定并不提供操作系统服务。检查器校验可执行入口、只读/可写映射、Multiboot 校验和、16 KiB 栈、无动态解释器/未解决符号/剩余重定位。

已有 QEMU x86 系统模拟器时：

```sh
./moraine bare boot "$out/kernel.elf"
./moraine bare boot "$out/kernel-negative.elf" --negative
```

命令会真启动 x86 PC 模拟器，禁用图形、显示器监控、磁盘与网卡，捕获串口并设置超时。正常案例要求 `MORAINE PASS sum=30` 与测试设备退出码 33；负向案例要求 `MORAINE FAIL sum=30` 与退出码 35。判断通过时，Moraine 的包装命令本身退出 0。用户态 QEMU 部署若需显式固件路径，可传 `--firmware-dir <已有目录>`。只有出现预期串口**且**测试设备退出，才算实际开机通过。

## 本轮实际验收

| 目标 | 正向 | 刻意错误 |
| --- | --- | --- |
| Debian x86_64 静态 Linux ELF，直接系统调用 | `MORAINE PASS sum=30`，程序退出 0 | `MORAINE FAIL sum=30`，程序退出 1 |
| Debian 云端 QEMU system i386 10.0.13，TCG + SeaBIOS，无图形、网卡或磁盘 | 真正启动内核，串口 `MORAINE PASS sum=30`，QEMU 测试设备退出 33 | 单独构建的负向内核真启动，串口 `MORAINE FAIL sum=30`，QEMU 测试设备退出 35 |

链接用 Linux 本机 LLVM 19 C API + GNU as/ld 2.44。Multiboot ELF32 的入口 `0x100010`，头文件偏移 4096，分离 RX/RW 加载段、16 KiB 零填充栈；Linux ELF64 入口 `0x401000`，无动态加载器。两种目标均无未定义符号或剩余重定位。

QEMU 及必要库/固件按用户授权，仅从通过签名校验的 Debian 官方软件包解包到了云机的隔离临时目录，没有全局安装、变更系统包数据库或在 Mac 安装任何工具。Mac 可运行源码/目标结构检查；Linux ELF 不是可直接在 macOS 执行的程序。未验证实体机器、ARM 开机、UEFI 或磁盘启动。

## 规范依据

- [GNU Multiboot 规范（GNU 文档镜像）](https://gnu.cs.utah.edu/Manuals/grub-0.92/html_mono/multiboot.html)：头的位置/对齐/魔数，加载器交给内核的 32 位机器状态与自定义栈。
- [QEMU x86 Multiboot 加载代码](https://raw.githubusercontent.com/qemu/qemu/master/hw/i386/multiboot.c)、[ISA 串口映射](https://raw.githubusercontent.com/qemu/qemu/master/hw/char/serial-isa.c) 与 [debug-exit 设备](https://raw.githubusercontent.com/qemu/qemu/master/hw/misc/debugexit.c)：ELF 载入、COM1 地址和测试退出码编码。
- [TI 16550C 数据手册](https://www.ti.com/lit/ds/symlink/tl16c550c.pdf)：UART 线路状态位及分频设置。
- [Linux x86-64 系统调用表](https://raw.githubusercontent.com/torvalds/linux/master/arch/x86/entry/syscalls/syscall_64.tbl)：`write` 和 `exit` 的调用号。
