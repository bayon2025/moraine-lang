# 第一次写 Moraine

如果你熟悉 JavaScript，不用先学 Rust。先把 Moraine 想成：把输入、长度、整数宽度和读写规则说清楚，编译成机器码，在没有浏览器甚至没有宿主标准库的地方，也能复用同一段计算。

## 一个你可能会用到的例子：读游戏存档

这个演示包约定：第 1 字节是存档版本（1），第 2 字节是物品数量，后面每个字节是一个物品数值。`[1, 3, 5, 6, 7]` 表示 3 件物品，总值 18。如果包说有 9 件但实际只有 1 件，要拒绝，不该读到缓冲区外。

下面是实际文件 `examples/save-packet.mor` 中的解析函数：

```text
struct Summary { valid: bool, items: u32, total: u32 }

fn summarize(bytes: [u8]) -> Summary {
    if len(bytes) < 2u32 { return Summary(false, 0u32, 0u32); }
    if bytes[0u32] != 1u8 { return Summary(false, 0u32, 0u32); }
    let count: u32 = widen_u32(bytes[1u32]);
    if count != len(bytes) - 2u32 { return Summary(false, 0u32, 0u32); }
    return Summary(true, count, sum(slice(bytes, 2u32, count)));
}
```

- `u8` 是一个无符号字节（0–255），`u32` 是 32 位无符号整数。`2u32` 的后缀告诉编译器它是 32 位；不会像 JS 的 Number 自动处理。用 `widen_u32` 显式扩宽，避免把总值塞回一字节。
- `let` 表示不能重新赋值，累加器需要 `var`。`[u8; 5]` 意味着恰好 5 字节；`[u8]` 只是带长度的只读视图。`slice(bytes, 2u32, count)` 从偏移 2 取 `count` 字节，不复制。越界会停止程序，所以解析器先判断格式。
- `Summary` 类似形状固定的对象。它只用来返回解析结论，不等于存档文件本身的字节布局。

### 跑给自己看

```sh
# Run from your extracted SDK or source root.
out="$(mktemp -d)"
python3 moraine.py obj examples/save-packet.mor -o "$out/packet.o"
clang examples/save-packet-host.c "$out/packet.o" -o "$out/packet"
"$out/packet"
```

输出：`items=3 total=18 malformed=rejected`。C 文件只是打印演示结果；解析和求和在 Moraine 里。

试着把 `[1u8, 3u8, 5u8, 6u8, 7u8]` 改为 `[1u8, 3u8, 2u8, 4u8, 8u8]`，重编后总值会是 14（演示 C 壳还会因固定的自测预期而返回 1）。把内部数组声明长度 5 改为 4，运行 `python3 moraine.py check examples/save-packet.mor`，直接看到类型错误，不用等运行才发现。

### 同一段解析器，不依赖操作系统

```sh
python3 moraine.py obj examples/save-packet.mor --target aarch64-unknown-none-elf -o "$out/packet-arm.o"
file "$out/packet-arm.o"
nm -u "$out/packet-arm.o"
```

输出是 ARM64 ELF 可重定位目标文件；`nm -u` 没有未定义符号。它能作为编译产物接到嵌入式工具链，但还不能独立启动：没有板卡入口、链接布局或运行镜像。

## 现在适合做什么

- **已跑通**：文件工具（原生执行并读取文件）、调用 C 库及供 C 调用、二进制包解析/校验。
- **可继续尝试**：游戏存档格式、传感器帧、小型资源头解析。这些适合固定宽度、少分配的逻辑。
- **还不是替代品**：不拿它替换整个 React 前端、Unity 或成熟的 Rust/C 工具链。没有完整标准库、所有权系统、线程、包管理和裸机启动；这版先把最小的、安全边界明确的计算跑通。


## 再往前一步：C、Python 调同一个音频计算模块（0.3）

想象你在做录音时间线的波形：先由宿主拿到一小块 PCM16 数据，再交给 Moraine 算峰值。Python 只是构造样本和读取结果；求最大值的循环在编译后的同一个原生库中，C 也能使用。它不负责录制音频。

这是 `examples/pcm-peak.mor` 中真正导出的接口：

```text
export fn moraine_pcm_peak(samples: ptr, count: u32) -> i32 {
    if count == 0u32 { return 0; }
    if count > 65536u32 { return -1; }
    unsafe {
        if samples == null_ptr() { return -1; }
        if !ptr_aligned_i16(samples) { return -1; }
        return peak(unsafe_view_i16(samples, count));
    }
}
```

`unsafe` 的意思不是“忽略错误”，而是“这部分保证来自调用方”。Moraine 确实验证了空指针、对齐和长度上限，内部切片也有越界检查；但如果调用者把 1 个样本谎报成 100 个，机器无法仅凭一个地址知道它实际拥有多大空间。按 [README](README.md) 一次生成动态库，再分别运行 C 和 Python，都会得到 `peak=2400 edge=32768 empty=0 invalid=-1`。

前端的 JavaScript 依然适合画界面；原生模块适合宿主侧这种有明确字节宽度和边界的计算。浏览器不能直接加载这个 macOS 库，不用为了这个例子改你的前端或现有项目。


## 再往前一步：把工程拆成文件，提前返回也关闭文件（0.4）

想像一个文件评分工具：入口负责读文件，另一个文件负责给读到的字节打分。真正的代码来自 `examples/resource-report/main.mor`：

```text
export fn moraine_report(mode: i32) -> i32 {
    unsafe {
        let file: ptr = fixture_open(mode);
        if file == null_ptr() { return -1; }
        defer fixture_close(file);
        if mode == 1 { return -2; }
        return scoring.reading_score(fixture_read(file));
    }
}
```

- 文件打不开时还没登记，无须关闭。打开后，普通返回、读不到数据或提前返回，都会执行那一行已登记的关闭。它会记住**当时**的句柄，而不是块结束时某个变量的新值。
- `scoring` 来自 `import scoring "score.mor";`。入口只能访问另一文件的 `pub fn reading_score`，不能调用评分内部的私有辅助函数。
- 按 [README 的 v0.4 命令](README.md) 运行，验证外壳会实际创建和关闭临时文件，并报告 `opens=3 closes=3 reads=2 duplicate=0`。这里的“恰好一次”是演示覆盖过的所有成功打开路径，不表示语言会自动拒绝人为写两次关闭。


## v0.5：动态分配，不再靠记住“别碰那个旧指针”

你在开发游戏时可能要先分配一块按输入大小变化的资源暂存区。Moraine 的受限拥有型缓冲区让“谁负责释放”写在代码上，不需要先懂 Rust。下面摘自实际演示：

```text
using bytes = alloc_u8(count);
if !buffer_ok(bytes) { return -1; }
if early != 0 { return -2; }
bytes[0u32] = bytes[0u32] + 7u8;
using result = move bytes;
let value: u8 = result[0u32];
free result;
```

把底层存储想成一个只允许持有一把钥匙的储物柜。移动只是交钥匙，不复制里面的字节；提前释放之后再拿这把钥匙，编译器报错。第二行检查申请是否成功；第三行提前返回时即使没写 `free`，离开块也会自动释放。

按 [README](README.md) 运行，得到 `write_move=7 early=-2 zero=-1 too_large=-1`。试着在移动后加 `let x: u8 = bytes[0u32];`，再运行 `python3 moraine.py check examples/owned-buffer.mor`，能看到旧名字已失效。所有权仍不能交给另一个函数，不能把字节地址拿到别处。0.6 可以显式把柜子临时借给同步函数，下一节演示。


## v0.6：临时借给函数，数据还在原处

如果一个音频或游戏数据包需要当场调整，不必复制出另一个大数组，也不必把关闭责任交给处理函数。真实的 `examples/borrow-packet/packets.mor`：

```text
pub fn process(packet: borrow mut [u8]) -> outcome {
    if len(packet) != 3u32 { return err(2); }
    if packet[0u32] != 2u8 { return err(2); }
    bump(borrow mut packet);
    return ok(checksum(borrow packet, borrow packet));
}
```

`bump` 一次独占，把两字节从 10、20 改成 11、21；返回后，`checksum` 可以同时读取同一个包两次。调用方接回同一个缓冲区，它看到的也是 11、21。把同一个缓冲区同时借成一个可写和一个只读，或者把只读检查藏到尚未返回的可写实参后，编译器会拒绝。

若包太短或报错的长度和实际不符，返回 `err(2)`；若缓冲区申请失败，入口返回 `err(1)`；成功返回 `ok(32)`。用 `match` 明确处理两种结果，不需要猜正数或负数的意义。只有调试用的 C 外壳把错误码转成负值。按 [README](README.md) 运行就能看到这四条路径，不需要了解 Rust。


## v0.7：用已经写好的原生命令统计文件

```sh
# Run from your extracted SDK or source root.
sample="$(mktemp)"
printf 'A\nB\n' > "$sample"
./moraine project run --project examples/morstat -- "$sample"
```

输出 `bytes=4 newlines=2 sum64=151`：ASCII A 和 B 的值为 65、66，两次 LF 各为 10。它读的是原始字节，所以二进制存档、图片、带空格或中文文件名也能处理；它不会改写文件，字节和不是密码学哈希。

`project check` 检查；`project build` 留下原生程序；`project run` 编译后执行。参数写在 `--` 后。编译阶段没有网络依赖或脚本，运行时还是要信任你正在运行的程序。编译出来的 `morstat` 不依赖 Python。

统计循环位于 `examples/morstat/main.mor`。它每次读一个字节并更新三个计数。 `std:core` 做纯字节判断；选择 `std:io` 才启用宿主读取、参数和输出。没有操作系统的代码可以使用前者，不用背上宿主 I/O。更多复现和退出码见 [README](README.md)。


## v0.8：边写边查编译错误

打开 `examples/editor-demo/main.mor`，试试跳到 `score.score_byte` 的定义。写到不完整的 `score.` 会候选公开方法，不会显示私有的 `increment`。取消注释 `let invalid: u8 = data[0u32];`，编辑器会标出「缓冲区已释放」，无需先运行。

中文和 emoji 也能正确计位置，编辑器里未保存的导入同样参与检查。LSP 接入、高亮与验证范围见[编辑器指南](editors/README.md)。


## v0.9：不用手敲三次命令来回归

`./moraine project test --project examples/morstat` 一次检查普通文件、空文件和打不开的文件。你只写参数、预期退出码和输出；把预期字节数故意改错，就会看到哪个用例失败。

`./moraine project build --debug --project examples/morstat` 则生成单独的调试构建。DWARF 是一张「机器指令 ↔ 源码位置」地图，Mac 的 LLDB 加载旁边 `.debug` 后能给 `main.mor:14` 找到指令地址；Linux 可用 `readelf` 查行表。暂不能在调试器里查看 Moraine 局部变量。

Linux 构建需要当地工具链，不用把 Mac 程序搬过去。已有系统 libLLVM 和 GCC 时也可以本机构建。已在 Debian 上真实跑过原生工具和 C/Python 共用的 ELF 动态库；具体命令见 [双平台验证](VALIDATION.md)。


## v0.10：让 Moraine 代码不靠 libc 跑起来

同一个四字节求和函数能连接两层「很薄的入口」。第一种由 Linux 启动，并直接用系统调用写终端；第二种由 Multiboot 加载器启动，在还没有操作系统时给虚拟串口写字。你写的数值计算一样，变的是初始化和输出方式。

打开 `examples/freestanding-boot/checksum.mor` 看循环。它只对有长度的片段求和，不需要堆内存。再到 [构建和验收](BOOT.md) 看如何区分 Linux 进程运行与虚拟机真的启动、怎样跑故意失败的测试。云机上两种程序都实际输出了 30；真正 QEMU 开机的正、负例取得了不同的串口标记和退出状态。


## v0.11：让小内核回应你输入的命令

在 [内核指南](KERNEL.md) 的 QEMU 串口里先输 `mem`，会看到程序实际在哪里放代码、栈和异常表。输 `ticks`，停一下再输一次，数字会上升：这是硬件时钟中断更新的，不是你每输一次就自行加一。输 `trap`，会看到一次实际的断点异常，随后仍可输入；测试用的 `panic` 则引发非法指令并停止，只在隔离模拟机执行。

可以暂时把它想成「在没有操作系统时能说话的最小程序」。串口底层和进出中断不得不写少量汇编，但解析关键字、防止超长输入和打印结果都是 Moraine。


## v0.12：分配一页真实内存

物理页可理解为 RAM 上一块固定大小的位置，这个小内核用 4 KiB，为每块记下它目前是否被占用。跟网页里的数组不同，没有操作系统替它决定哪里能写，所以它先审查引导器的内存表，从普通 RAM 中让出内核和引导器已经占用的地址。

用 [内核指南](KERNEL.md#physical-pages) 启动 QEMU 后：

- `pages`：区分模拟机拥有的可用 RAM 和这个示例负责管理的一段。
- `pagecheck`：两页分别写不同的数字并读回，释放一页、复用同一地址，检查旧号码不能再读写，新得的页全是零。
- `exhaust`：把池借光，额外申请必须失败；释放全部后还能继续申请。

这个小内核还没有虚拟内存或进程。它验证的是分配、读写及回收这一层。


## v0.13：两个任务不主动让步，也能交替运行

串口输入 `schedule`。A 在自己的栈上保存局部值并一直计算，B 也一样；时钟中断来了，CPU 暂停当前任务，调度器选谁先跑，再恢复它的现场。比较日志的 `begin` 和 `busy-end`：两段时间有重叠，但这里只有一颗模拟 CPU，不是两件事物理上同时执行。每个任务随后睡约五个 tick，唤醒后退出；再跑一次能用同样的页而不会读到旧数据。

再输入 `schedfail` 看只有一个栈页时的回收路径。没有桌面、进程或用户态；这次新增的是内核内部真正的抢占和等待机制。[运行步骤](KERNEL.md#preemptive-scheduler)。


## v0.14：同一个门牌，可以到不同房间

串口输入 `paging`。虚拟地址像门牌号，页表告诉 CPU 这个门牌指向哪块物理 RAM。A 和 B 都读门牌 `0x40000000`，但 A 读到 `0x11111111`、B 读到 `0x22222222`。如果尝试写只读门牌，CPU 不是返回一个普通的失败值，而是暂停该指令，进入内核的 #PF（缺页异常）处理程序。自测可以让预先安排的探针安全返回；未安排的异常会停止。见 [内核指南](KERNEL.md#hardware-paging)。


## v0.15：用户程序不能自己当内核

`user` 进入真正的用户态。示例程序先请求一个不存在的服务确认会被拒绝，再向内核问时间、报告 `1337`，最后带退出码 `42` 返回。输入 `userpf` 让同一个程序尝试读内核内存，输入 `usergp` 尝试关闭 CPU 中断，两次都是 CPU 阻止，而不是 Moraine 伪造一个错误。你仍然能回到串口继续输入命令。见 [内核指南](KERNEL.md#user-mode)。

## v0.17 从文件读取，而不是把数据编进程序

同一个启动归档里，一份文本可同时让 `cat` 显示内容、让 `count` 计算字节数；两个程序分别编译，都没有把文本编进自身。试试把文件名打错，内核会拒绝启动；再输入正确名字就能继续，不需要重新开机。[复现步骤](KERNEL.md#boot-filesystem)。

## v0.18 同一个统计模块，用两种运行方式

原生工具和 QEMU 应用都写 `import stats "std:stats";`，差别只在怎样拿到一个字节、怎样打印结果。换文件不改源码。超范围数字转换明确失败，`i16/u16` 现在也能用自己的后缀写常量。见 [小项目教程](SDK.md)。

## v0.19 把公共函数变成本地包

示例工程用 `import math "pkg:math";` 取得本地包的入口；math 自己再引用 offset。两份包都已经放在工程目录，不用网络。显式锁住内容后，把整个目录拷走也能验证；改了其中一行就会拒绝旧锁。参见 [工程指南](PACKAGES.md)。
