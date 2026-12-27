# Moraine：能调度、分页并运行用户态程序的小内核

`kernel-x86` 是 i386、Multiboot v1 内核，和 0.10 的无 libc Linux 用户态程序不是同一个目标。不依赖 libc、宿主操作系统、GC、堆、网络或磁盘。这里的目标是验证一个很小的内核控制面，不是完整操作系统。

## 在 Linux 上构建

需要 GNU as/ld 和已配置的 LLVM 后端；脚本验证和模拟命令使用真实 QEMU x86 系统模拟器。若是用户态解包的 QEMU，只有在需要时传现成固件目录 `--firmware-dir DIR`。

```sh
# Run from your extracted SDK or source root.
out="$(mktemp -d)"
./moraine bare build kernel-x86 examples/kernel-console/main.mor -o "$out/kernel.elf"
./moraine bare check kernel-x86 "$out/kernel.elf"

# 无图形、无磁盘、无网卡；自动测试两条真正的串口会话
./moraine bare console "$out/kernel.elf" --test
./moraine bare console "$out/kernel.elf" --test --panic

# 人工输入命令，最后输入 exit；同样不打开图形窗口
./moraine bare console "$out/kernel.elf"
```

命令 | 会发生什么
--- | ---
`mem` | 打印实际链接地址的 RX、RW、栈和 IDT 范围；不是物理 RAM 探测。
`ticks` | 查看真实 IRQ0 次数。空闲时内核 `hlt`，时钟中断会唤醒，不需要命令驱动。
`trap` | 执行真实 `INT3`，处理 #BP（向量 3），再由 `iret` 返回，串口打印 `TRAP returned`。
`panic` | 执行真实非法指令 `UD2`，处理 #UD（向量 6），打印后停止，**不会**重试指令或恢复。只在隔离的 QEMU 实例中触发。
`help`、`exit` | 命令列表；测试退出端口正常退出。没有安装该测试设备的机器只会停机。

命令缓冲是 Moraine 的 16 元素栈上定长数组，索引写前检查，过长的整行拒绝处理。输入只识别这些 ASCII 命令，不是可执行外部程序的 shell。工具会丢弃不可识别的控制字节，不会在宿主执行输入。

## 谁做什么

- 链接器把镜像放在 `0x00100000` 附近，分离 RX/RW 段、16 KiB 零填充栈、2048 字节 IDT 与一个对齐的 32 位 tick 计数。这里的 RX/RW 是 ELF 布局，**没有分页，未运行时强制隔离**。
- 短汇编入口安装自己的平坦 GDT 和 256 项 IDT，初始化双 8259 PIC（重映射，屏蔽除 IRQ0 的其余 IRQ），把 8254 PIT 通道 0 设成约 100 Hz。IRQ0 保存所用寄存器、累加计数、发送 EOI，再 `iret`。32 位计数会回绕。其他异常走不返回的兜底处理，不假装可以恢复。
- UART 轮询和端口 I/O、`hlt`、异常入口和中断返回由汇编执行。命令比较、输入边界、文字/数字输出、地址呈现及异常报告由 Moraine 执行。
- 这一早期版本不含文件系统、键盘驱动或 SMP。仅验证 QEMU 兼容 PC 契约；不声明在真实硬件、UEFI 或 ARM 上启动。

## 实际验收（Debian x86_64 / QEMU system i386 10.0.13）

SeaBIOS + TCG、无窗口、无网卡、无磁盘。从串口真的发送命令：

```text
MORAINE KERNEL READY
MEM rx=1048576:1050904 rw=1052672:1071120 stack=1054736:1071120 idt=1052672:1054720
ERR line-too-long
ERR unknown-command
TICKS 48
TICKS 79
TRAP vector=3
TRAP returned
TICKS 90
BYE
```

两次读 tick 之间，宿主特意不发串口输入；48→79 是实测的 IRQ0 增量，不是每次运行的固定值。正常串口测试返回 QEMU 状态 33；独立 `panic` 会话真的进入 #UD，打印 `PANIC vector=6` 后状态 37，没有继续运行。另用合成故障镜像更换 READY 标记，测试命令按 1 秒超时退出 1，并确认没有遗留 QEMU 进程。

ELF32 入口 `0x100010`，Multiboot 头在偏移 4096；两段分别 RX/RW，栈 16384 字节，IDT 2048 字节。IRQ0 计数器地址 `0x101800`；无动态段、外部未定义符号或重定位。实际反汇编确认 `lgdt`、`lidt`、`iret`、`int3`、`ud2`。Debian 完整回归 44/44（含 0.10 的开机和无 libc 路径）。没有在 Mac 安装或启动 QEMU；云端从签名已验证的 Debian 包恢复必需模拟器和固件到隔离 scratch，未动系统包数据库或发布工具。

<a id="physical-pages"></a>

## 0.12 物理页管理

```sh
out="$(mktemp -d)"
./moraine bare build kernel-x86 examples/kernel-console/main.mor -o "$out/kernel.elf"
./moraine bare check kernel-x86 "$out/kernel.elf"
./moraine bare console "$out/kernel.elf" --test --ram-mib 8
./moraine bare console "$out/kernel.elf" --test --ram-mib 32
```

在终端交互时去掉 `--test`；需要指定现有 QEMU 固件目录时用 `--firmware-dir`。测试从实际串口发命令，不会打开窗口、连接网络或添加磁盘。

| 命令 | 校验 |
|---|---|
| `pages` | 物理基址、连续页数、固件记录数、全表 type 1 字节总量向下折算的 MiB。坏表或无可管理页显示 `PAGES unavailable`。 |
| `pagecheck` | 两个地址不同的页，写回不同模式，全页检查清零，释放并复用，拒绝旧代际、双重释放、未对齐及内核/池外地址，拒绝越过页末读写。 |
| `exhaust` | 分配到池容量，额外申请失败，回收后可以再次申请。 |

入口保留验证过 Multiboot 魔数后拿到的 EBX 指针。Moraine 检查含 64 位首地址和长度的变长记录；表最多 64 KiB、最多 256 条，模块最多 64 项，字符串地址受限且至多读取 4096 字节寻找 NUL。任何冲突的固件区域、越界、损坏或不认识的可选引导结构都会拒绝整张表，而非退回到“猜一段内存”。从每段 type 1 RAM 排除引导对象最高地址以下的区域，只选最大的连续对齐区并限制为最多 4096 页。1 GiB 以上只计入可用总量，不参与分配；不回收较低地址间隙。

分配和释放的实际页内存各清零一次，16 KiB 静态元数据放在内核保留的可写零填充区。活跃页用地址和代际配对，释放时使旧句柄失效，即使下一次返回同一物理地址也不能复用旧句柄。达到代际极限则退休该页。串口演示不是通用交互分配 API；不会接收任意物理地址去写。未实现分页、用户隔离或 SMP；固件指针由受信加载器提供，有数值/区间检查但不是 RAM 探测器，不验证实体机。对照 [GNU Multiboot v1 官方规范](https://www.gnu.org/software/grub/manual/multiboot/multiboot.html#Boot-information-format) 和 [QEMU v10.0.13 Multiboot 加载器实现](https://github.com/qemu/qemu/blob/v10.0.13/hw/i386/multiboot.c)。

在真实 QEMU i386/SeaBIOS 串口，8、16、32、64 MiB 四档分别分到 **1747、3795、4096、4096 页**。32 MiB 默认运行显示可用总量 31 MiB（向下取整），池上限则是 16 MiB。注入确实被 QEMU 加载的合成启动模块后，池首地址从 1101824 移到 1105920（让出一整页），两页写回、耗尽和再次复用检查仍通过。原 `ticks`、可恢复 INT3 以及 UD2 的 panic 路径都继续实测。

<a id="preemptive-scheduler"></a>

## 0.13 内核任务调度

继续使用文首的 `bare build kernel-x86` / `bare console ... --test`。交互时去掉 `--test`，输入：

| 命令 | 真正执行 |
|---|---|
| `schedule` | 控制台线程申请两块 4 KiB 栈页。两个 ring0 任务先忙等（没有主动 yield），用 IRQ0 抢占交替执行，再分别睡眠和退出。控制台检查上下文、收回栈并重新申请验证整页清零。 |
| `schedfail` | 用同一分配器把可用额度限制为一个真实页；第一个栈分配成功、第二个失败，回滚第一个页，确认能重新申请且读到零。 |
| `pagecheck` / `ticks` / `trap` | 调度结束后可继续运行；空闲期间 IRQ0 仍推进，INT3 正常返回。 |

### 现场怎么切换

IRQ0 入口保存全部通用寄存器，把当前 ESP 写入三个预留槽之一。只在实际硬件 IRQ0 路径确认 PIC；关中断段内的 Moraine 代码按当前 tick 唤醒到期任务，并从下一槽起选首个 READY。汇编换到所选栈，恢复寄存器和硬件压入的 EIP、CS、EFLAGS。任务主动睡眠或退出时走 `int 0x30`，不会增加硬件抢占计数。串口始终是可运行的兜底任务；不让睡眠或退出的任务误回到运行态。

每个工作线程先检查它的物理页句柄再初始化栈。已保存的 ESP 必须落在对应页范围内并留出检查余量，页底标记用于检测破坏；这不是分页保护，不能保证任意栈溢出被捕获。只有回到串口线程并停止派发，才释放工作线程的栈。串口命令是同步、有时间上限的演示：它在两个任务结束后打印结果，而非通用后台任务管理器。

### 实测抢占，而不是轮流演示

真实 QEMU 32 MiB 一次日志如下，tick 和地址以实测为准：

```text
SCHED unavailable rollback=1
TASK 1 stack=1105920 begin=98 busy-end=110 slept=5 preemptions=4 registers=1
TASK 2 stack=1110016 begin=99 busy-end=112 slept=5 preemptions=5 registers=1
SCHED PASS overlap=1 wake=1 reaped=2
```

两个忙等区间交叠、寄存器和栈标记通过，随后再次运行使用相同的干净栈页。8 MiB 配置同样通过。目标只支持单核、固定整数任务和共享平坦地址空间；无 FPU/SIMD 上下文保存、用户态、分页、SMP 或实体机验证。Intel 手册卷 3 的中断门/IRET 与 QEMU 10.0.13 的 [8254 PIT](https://github.com/qemu/qemu/blob/v10.0.13/hw/timer/i8254.c)、[8259 PIC](https://github.com/qemu/qemu/blob/v10.0.13/hw/intc/i8259.c) 实现是本例依据。

<a id="hardware-paging"></a>

## 0.14 硬件页表和地址空间

继续使用文首的 `bare build kernel-x86` / `bare console ... --test`。交互测试可去掉 `--test` 后输入 `paging` 和 `pgfail`，或用独立会话验证不可恢复异常：

```sh
./moraine bare console "$out/kernel.elf" --test --ram-mib 8
./moraine bare console "$out/kernel.elf" --test --ram-mib 32
./moraine bare console "$out/kernel.elf" --test --page-panic
```

- **`paging`**：用不同 CR3 访问同一个虚拟地址 `0x40000000`；两个地址空间读回 `0x11111111` 与 `0x22222222`。保留 CR3 不动，改写当前 PTE 后用 `invlpg`，同一地址读到另一块物理页，再恢复原映射。打开 CR0.PG/WP 时跑原来的 IRQ0 调度，然后恢复启动的 CR0/CR3、收回本次申请的全部页表/数据页。
- **`pgfail`**：把本次真实分配限制为四页，使页表准备在中途失败。尚未开启分页，也不更换当前 CR3；收回四页后，完整池仍能耗尽和复用。
- **`pgpanic`**：在独立会话触发未注册探针的真实读取 #PF。内核报告 CR2 与处理器错误码并停止；原 `panic` 仍为独立的 UD2 异常。

### 真实保护的边界

Moraine 负责页表项权限、代际分配回滚，以及切换/恢复的验证。汇编仅做控制寄存器、TLB、实际读写和 #PF 现场恢复。页表项默认未呈现；把链接后的内核入口/代码映成只读共享 supervisor，内核数据、IDT、栈和物理页池映成可写 supervisor；不把整台机器 RAM 或 MMIO 一律映射。引导信息在打开分页前就已经解析。地址空间共享这些受信内核映射，只有高地址探针的物理页互异。

写呈现只读页，CPU 在 CR2 给出目标地址，错误码为 3（保护冲突、写入、supervisor）；读未呈现页得到 0（未呈现、读取、supervisor）。只有 EIP、CR2、错误码都与预定探针吻合时，异常处理器才恢复；否则进入 panic。这里仍是 ring0，不声明可隔离不可信进程，未执行 CPL3。32 位非 PAE 模式没有 NX；未实现需求分页、写时复制、多核 TLB 同步或实体机测试。细节参考 [Intel SDM 卷 3：Paging、Interrupt and Exception Handling](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html)。

<a id="user-mode"></a>

## 0.15 用户态和系统调用边界

用文首同样的 `bare build kernel-x86` 生成 ELF。用 `bare console "$out/kernel.elf" --test --ram-mib 8` 或 `--ram-mib 32` 验证，或不加 `--test` 在串口输入：

| 命令 | 用真实 CPU 验证 |
|---|---|
| `user` | 通过 IRET 进入 CPL3，固定 Moraine 应用调用内核 tick、报告标记 1337，未知调用被拒绝，退出码 42。IRQ0 在 ring3 运行期间经过 TSS 栈进入内核并应答。 |
| `userpf` | CPL3 尝试读取 present 的 supervisor 内核地址 `0x00100000`，CPU 触发 #PF，CR2 是该地址，错误码 5（present/user/read）。 |
| `usergp` | CPL3 尝试 CLI 关闭中断，IOPL=0 时 CPU 触发 #GP，错误码 0；保存的 EIP 在实际用户执行页。 |
| `userfail` | 用四页临时配额使准备阶段分配失败，已分配的所有页回滚；没有进入用户态。 |

### 谁负责什么

Moraine 编译器生成 `user.mor` 的程序机器码，也生成内核 syscall 策略、页表和资源回收。汇编只承担真正 IRET、GDT/TSS、受限的系统调用门和 CPU 陷阱处理、极小的用户调用桩和两条故意触发异常的指令。与内核数据/代码分开链接的固定用户载荷最多一页，复制到该用户地址空间的只读代码页；另有一页可写用户栈，间隔页未映射。内核页 supervisor-only。

`int 0x80` 只接受两个寄存器中的编号与整数，不接收用户地址。门验证硬件帧的 CS、SS、EIP、ESP 和 IOPL；正常调用 IRET 返回用户继续执行，退出或预期用户 #PF/#GP 会放弃该帧、返回原控制台。回到 ring0 并恢复原 CR0/CR3 后才清除页。独立 TSS 陷阱栈不会借用可写的用户栈作为内核栈。

单核、单个编译时固定演示任务；没有任意二进制装载、通用用户进程调度、信号或文件网络系统调用。32 位非 PAE 没有 NX，因而不承诺数据页不可执行。仅预期的用户 #PF/#GP 有演示任务级退出处理，不保证其他任意异常都能从用户态恢复；不是完整进程隔离、可信计算边界审计或物理机验证。参考 [Intel SDM 卷 3：Protection、Task Management、Interrupt and Exception Handling](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html) 和 [GNU Multiboot v1 规范](https://www.gnu.org/software/grub/manual/multiboot/multiboot.html)。

## 依据

- [Intel IA-32 SDM](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html)：平坦段、32 位 IDT interrupt gate、`INT3`、`UD2`、`iret`。
- [GNU Multiboot 1 文档](https://gnu.cs.utah.edu/Manuals/grub-0.92/html_mono/multiboot.html)：加载后的 32 位机器状态。
- [QEMU 8259 PIC 源码](https://github.com/qemu/qemu/blob/master/hw/intc/i8259.c)、[8254 PIT 源码](https://github.com/qemu/qemu/blob/master/hw/timer/i8254.c) 与 [ISA UART](https://github.com/qemu/qemu/blob/master/hw/char/serial-isa.c)：目标模拟机的设备实现。

<a id="external-app"></a>

## 0.16 外部应用和 ABI v1

内核 ELF 不嵌入用户程序。应用由独立 `bare app-build` 目标编译；QEMU 将单个应用文件作为真实 Multiboot v1 模块交给内核，串口 `user` 加载运行。缺文件、坏魔数、未知版本、截断或大小不匹配一律先拒绝，不分配用户页。

`.morapp` ABI v1 是三个 little-endian u32（魔数 `0x5050414d`、版本 `1`、载荷长度），紧跟 1–4096 字节单段载荷，文件长度必须相等。入口固定在载荷偏移零、虚拟地址 `0x40000000`；它不能声明任意目标、重叠段或内核地址。载荷复制到用户只读页，用户栈保持原来的可写页与未映射间隔。如果真实 IRQ0 达到 100 次仍没有退出，会收回当前任务。它不是硬实时定时器，不保证拦截所有异常。

调用仍为 `int 0x80`（EAX 编号和返回，EBX 单个 u32 参数）。编号 0（参数 0）返回 ABI 版本 1；1 是 tick，2 是一次短整数报告，3 是退出码，未定义或非法参数返回 `0xffffffff`。没有用户指针、复制用户字符串、动态链接、文件系统或网络。

```sh
out="$(mktemp -d)"
./moraine bare build kernel-x86 examples/kernel-console/main.mor -o "$out/kernel.elf"
./moraine bare app-build examples/user-apps/hello.mor -o "$out/hello.morapp"
./moraine bare app-check "$out/hello.morapp"
./moraine bare console "$out/kernel.elf" --app "$out/hello.morapp" --ram-mib 8
# 在串口输入 user，最后输入 exit。
```

<a id="boot-filesystem"></a>

## 0.17 只读启动文件和串口命令

```sh
out="$(mktemp -d)"
./moraine bare build kernel-x86 examples/kernel-console/main.mor -o "$out/kernel.elf"
./moraine bare app-build examples/user-apps/cat.mor -o "$out/cat.morapp"
./moraine bare app-build examples/user-apps/count.mor -o "$out/count.morapp"
./moraine bare archive-pack -o "$out/demo.mfs" --app cat="$out/cat.morapp" --app count="$out/count.morapp" --file sample.txt=examples/boot-files/sample.txt
./moraine bare archive-check "$out/demo.mfs"
./moraine bare console "$out/kernel.elf" --archive "$out/demo.mfs" --ram-mib 8
```

在同一串口依次输入 `run cat sample.txt`、`run count sample.txt`、`exit`。cat 输出归档内容，count 通过读取真实文件字节报告数量。文件名也是 argv 中唯一的一个参数；不提供通用目录、引号、重定向或多参数 shell。未知命令、找不到文件或坏归档会被拒绝，不开始用户执行。

内核在页表切换前把选中文件复制到至多4096字节的 supervisor 缓冲；只有读取，经实际 CPL3 门进入的 syscall 仅接受整数索引，先检查范围。未提供用户内存指针或 copyin/out。归档不可写、无磁盘/网络，固定单核演示，不是通用 POSIX 文件系统或生产沙箱。
