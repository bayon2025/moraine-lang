# Moraine 0.98 SDK 预览：离线起步

[GitHub 安装和实用开发项目快速创建](GETTING-STARTED.md)。

这是可解包使用的 SDK：包含编译器 Python 源、CLI、标准库、LSP、语法和示例。它不自带 Python、LLVM、Clang、GNU 工具或 QEMU，不会自动联网、装包或改系统设置。建议把 SDK 文件夹和自己的工程放在不同目录。

## 校验下载并解包

1. 在可信私有交付中保存 SDK 压缩包，并用 `shasum -a 256 文件名`（Mac）或 `sha256sum 文件名`（Linux）对照随交付公布的整包 SHA-256。不要用包里自带的清单代替可信的外部摘要。
2. 如果你已有可信的同版 Moraine，可在解包前额外执行 `moraine release verify 文件名`。它不解包，会拒绝损坏、额外或不安全的成员，并验证每个文件的 SHA-256。校验一致不代表数字签名或发布者身份证明，本预览未签名。
3. 仅解包通过校验的文件，使用新建的私有空目录。将下例 `ARCHIVE` 换成已保存的绝对路径：

```sh
ARCHIVE=/absolute/path/moraine-0.98-sdk.tar.gz
install_dir="$(mktemp -d)"
tar -xzf "$ARCHIVE" -C "$install_dir"
cd "$install_dir/moraine-0.98"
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
| check、fmt、lock、LSP、release verify | Python 3.11/3.12 目标；实际测试组合见 VALIDATION.md，未执行验证的 Python 3.9/3.10 不作支持承诺。 |
| Mac 本机程序 | 可用的 Clang、系统链接环境；调试符号另需 dsymutil。 |
| Linux 本机程序 | Clang 工具链，或显式设置 `MORAINE_LLVM_LIBRARY` 使用本机 libLLVM 加兼容 C 编译器（例如 `CC=cc`）。 |
| i386 内核和 .morapp | GNU as/ld/objcopy 和 LLVM；0.20 曾验证 Linux x86_64 工具路径。 |
| QEMU 运行 | 另需 QEMU system x86 和适配固件；SDK 不附带模拟器/固件。 |
| IDE 接入 | 可选，使用 stdio LSP 和显式 CLI 操作。[接入约定](IDE.md)，无扩展安装。 |

SDK 容器格式为 1，语言/工具版本为 0.98 预览，与容器格式不是同一概念。1.0 之前，语法、包清单、锁格式、调试接口、ABI 等仍可能改变；固定整份工具版本，升级后重跑验证。SDK 不承诺跨架构实机启动、完整进程隔离或生产级可用性。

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

## 找日志、查配置

把 SDK 的 `examples/morlog`、`examples/morconfig` 各复制到你自己的工程目录。每个工具都只读输入文件。以包里的样例为例：

```sh
cd /path/to/your/morlog
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- fixtures/sample.txt ERROR
# line 2
# line 4
# matches=2

cd /path/to/your/morconfig
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- fixtures/sample.txt retries
# 3
```

搜索词可写 `连接失败`，配置键可写 `连接超时`。搜索是逐字节、区分大小写，一行只计一次；它只打印行号和总数，不把文件里的控制字符发到终端。换行使用 LF 并兼容 CRLF；超长行（4096 字节以上）、空搜索词和文件错误会报告失败，不悄悄截断。输入可比内存大，应用只持有一块 4096 字节行缓冲区和一块 256 字节参数缓冲区，另有系统 I/O 缓冲。

配置是简单的单行 `key=value`，空行和行首 `#` 注释忽略；仅解析所选键的十进制有符号 32 位整数，该键缺失、重复、值无效或越界都报错。没有 JSON、正则、引号转义、行尾注释或 Unicode 正规化。代码工坊可用 `project test` 执行样例的既定参数；如当前界面没有运行参数输入框，则用其终端或系统终端执行上面的命令。

## 按文件名搜索整个目录

复制 SDK 的 `examples/morfind` 到自己的目录，进入副本：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project test --locked
"$SDK/moraine" project run --locked -- fixtures/sample '日志'
# src/中文 日志.txt
"$SDK/moraine" project run --locked -- fixtures/sample README 0
# README.md
```

`morfind 根目录 搜索词 [深度0-16]` 匹配普通文件的文件名（不是正文），区分大小写，对中文使用原始 UTF-8 字节匹配。输出未排序的相对路径；控制字符、反斜杠和无效 UTF-8 字节转为 `\xHH`，不会把文件名里的换行当记录边界。该表示不适合直接作为 shell 命令执行。支持带空格的名称和隐藏文件，不跟随符号链接；根路径不能包含 `..`。

显式深度 0 只看根目录里的文件；不传深度时最多向下 16 层，发现更深目录则报告结果不完整。退出 0 有匹配、1 无匹配、2 用法错误、3 根目录不可用、4 遍历未完成、5 输出错误、6 分配失败。输出可能在错误前已有若干条；脚本应检查退出码。工具只读目录和元数据，不打开文件内容，不修改项目。

## 启动一个真正的本机 HTTP 服务

将 `examples/morserve` 复制到自己的工程目录。终端 A 进入副本运行：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project test --locked
"$SDK/moraine" project run --locked -- 0
# port=实际端口
```

15 秒内在终端 B 将下面的 `PORT` 换成显示的端口：

```sh
curl --noproxy '*' --max-time 5 "http://127.0.0.1:PORT/health"
# {"status":"ok"}
```

也可用浏览器打开 `http://127.0.0.1:PORT/` 看 HTML；未指定次数时每次启动只处理一个连接，返回后退出，因此换路径前请重新运行并看新端口。可把 `0` 换成指定端口。代码工坊中可使用运行参数 `0` 看日志中的端口；没有参数框时用终端。

服务只绑定 IPv4 回环地址，不对局域网或公网开放。读取请求头最多 2048 字节、总用时最多 2 秒，仅处理一条无请求体的 GET；非成功路由可返回 400/404/405/408/431。响应等待上限 1 秒。不支持并发处理、TLS、keep-alive、代理转发或生产部署。

### 同一进程处理多次请求（0.57）

使用 `"$SDK/moraine" project run --locked -- 0 6`，第二个参数限制总连接数（1–64，含错误请求）。同一端口可反复访问 `/`、`/health`、`/api/status`。后者返回 JSON，`service` 字段为 `Moraine "HTTP"`。连接逐个处理；坏请求不会中止下一连接。达到次数、处理过请求后空闲 15 秒，或按 Ctrl+C，即停止。地址仍仅限 `127.0.0.1`。

## 编译前审计能力（0.57）

在项目 moraine.json 中加入 `"capabilities": ["stdout"]`。新 starter 默认仅允许 stdout，旧项目未声明时兼容运行（审计报告 strict=false）；空数组则明确拒绝所有已知外部能力。

```sh
"$SDK/moraine" project capabilities
"$SDK/moraine" project lock
"$SDK/moraine" project check --locked
```

JSON 报告列出 required、declared、missing 和 evidence（源文件、行、列）。能力不匹配时 lock/check/build/run/test 拒绝，不自动扩大权限。根项目声明约束依赖；依赖自己的声明不是授权。覆盖所有已导入用户模块中的函数体（包括未调用），沿实际解析调用进入受信标准库。对动态输出流保守要求 stdout 与 stderr；它是源码的保守审计，不是操作系统沙箱或形式化验证。FFI、unsafe 是显式风险，不保证外部原生实现。直接独立编译单个文件未声明项目契约，不自动施加项目规则。

## UTF-8 字符工具（0.57）

复制 examples/morutf8 到自己的工程目录，运行：
```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- fixtures/sample.txt
# bytes=11 scalars=5
"$SDK/moraine" project run --locked -- fixtures/sample.txt 1 2
# 😀e（无自动换行）
```

只读取文件，最多 65536 字节；退出 2 参数或截取范围错误、3 文件错误、4 非法 UTF-8、5 文件过大、6 资源或输出错误。截取输出原始字节，包括 NUL 或控制字符，处理不可信文本时请重定向到文件。标量不是用户感知的字符（组合音标各自计数）；暂无正规化、字素分割、Unicode 大小写转换。下一阶段先补动态集合、泛型、结构化数据、并发，再强化跨平台与调试，官方 AI 插件后置。

## 可增长集合（0.57）

```moraine
using bytes = vec_u8();
if !vec_push(bytes, 65u8) { return 1; }
let size: u32 = len(bytes);
```

集合按需增长、自动释放，最大 1 MiB；push/reserve 失败保留原值。复制 examples/morvec，执行 project lock、project test --locked 或 project run --locked -- fixtures/sample.txt。真实读取文件并动态增长，不需手工记录容量；只读，超限返回 5。

## 泛型函数（0.57）

```moraine
pub fn twice<T>(value: T) -> T {
    return value + value;
}
```

调用 math.twice::<u32>(7u32) 或 math.twice::<u8>(9u8)。复制 examples/morgeneric 后项目 lock、test --locked、run --locked，输出 u32=14 u8=18。同一个函数定义复用两种实际机器整数类型。

长期方向：可审计的原生系统语言，逐步补齐结构化数据、并发、跨平台和调试，再考虑官方 AI 插件。插件必须把自然语言当编程步骤：用户明确变量、类型、函数、输入输出、控制流程与错误，AI 辅助翻译出可审查对应代码；不把一句大需求直接执行、不擅自扩大功能或能力授权。此版本不实现插件。

自然语言前端的设计补充：优先采用本地确定性规则处理全角标点、缩进、约定同义表达和 IDE 补全，再直接降为可追踪 AST；遇到歧义明确提示，不猜测功能。语言编译和调试保持离线可用，默认不消耗 AI token；生成式 AI 仅为用户主动使用的可选辅助。

## 结构化 JSON 数据（0.57）

复制 examples/morjson 到自己的工程目录后执行 project lock、project test --locked、project run --locked -- fixtures/sample.json。读取 app.name、app.port、app.enabled 与 app.features 数组元素数：
```
name="Moraine 中😀"
port=8080
enabled=true
features=3
```

`project run --locked -- --validate fixtures/sample.json` 只验证文档，输出 valid JSON。文件最多 64KiB、深度受限；退出 2 参数错误、3 文件错误、4 非法 JSON、5 文件过大、6 资源或输出错误、7 查询字段缺失/重复/类型不符/整数越界。不写文件。字符串显示原 JSON token（保留原转义），库另提供 decode_string 解码到受检缓冲。

## 类型化错误（0.57）

```moraine
fn port(valid: bool) -> outcome<i32, u8> {
    if valid { return ok::<i32, u8>(8080); }
    return err::<i32, u8>(1u8);
}
```

使用 match 的 ok(value) 和 err(reason) 分支，value 为 i32，reason 为 u8，编译器要求两个分支并检查对应类型。复制 examples/morresult 后项目 lock、test --locked，或 run --locked -- fixtures/valid.json 输出 port=8080。缺少字段、类型错误、范围越界和重复字段分别有明确错误字串及退出 7、8、9、10。不是异常机制，也不会自动吞掉错误。旧 outcome、ok(i32)、err(i32) 保持兼容。

## 两个真实原生并行任务（0.57）

```moraine
fn twice(n:u32)->u32 { return n+n; }
match parallel2(twice, 7u32, 9u32) {
    ok(pair) {
        let left:u32 = task_first(pair);
        let right:u32 = task_second(pair);
    }
    err(reason) {
        // reason 为 u8，1/2 对应创建第一个/第二个线程失败。
    }
}
```

复制 examples/mortask，项目 lock、test --locked、run --locked。两个线程分别计算 1..10000 与 1..20000；程序检查两者与串行结果一致：
```
left=50005000 right=200010000
```

严格项目显式声明 task.parallel。该原语只能传两个 u32 数值给同一已知 fn(u32)->u32，不能共享用户可变内存；成功返回前等待两者，失败也清理已经创建的线程。任务必须自行终止；没有异步、取消、线程池、任意共享状态或性能提升保证。

## 源码调试（0.57）

复制 `examples/mordebug` 到自己的临时工程目录，在其中执行：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project build --debug --locked
"$SDK/moraine" project test --debug --locked
lldb .moraine/mordebug-debug
```

macOS 在 LLDB 内先运行 `target symbols add .moraine/mordebug-debug.debug`（Linux 不需要），然后：

```text
breakpoint set --file math.mor --line 3
run
frame variable input total
thread backtrace
next
frame variable total
continue
```

第 3 行执行前 `input=40`、`total=42`；单步之后应为 43。调用栈回到 `main.mor`。调试器需要操作系统允许调试自己启动的进程；不自动授权或安装。整数/布尔为当前可靠范围，不支持所有集合/所有权变量视图或 DAP。

## 32 位整数动态集合（0.34）

```mor
fn first(values: borrow [i32]) -> i32 {
    return values[0u32];
}
export fn main() -> i32 {
    using values = vec_i32();
    if !vec_push(values, -7) {
        return 1;
    }
    if first(borrow values) != -7 {
        return 2;
    }
    return 0;
}
```

实际工具 `examples/morsort` 接受 1–4096 个有符号整数并逐行输出排序结果，超范围拒绝，不依赖外部排序工具。复制项目到工作目录后：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- 5 -7 2 -7
"$SDK/moraine" project test --locked
```

输出依次 `-7`、`-7`、`2`、`5`。实现以借用原地插入排序，适合小规模数据；并不是大规模高性能排序。`vec_i32()` 和 `vec_u32()` 最大 262144 个元素（1MiB）；`vec_u8()` 最大 1048576 字节。`vec_pop` 返回类型化结果；依然必须声明 `heap`，不会自动扩权限。

## 拥有型 UTF-8 字符串（0.35）

```mor
export fn main() -> i32 {
    using text = string_utf8();
    if !str_append(text, "你好😀") {
        return 1;
    }
    using selected = string_utf8();
    if !str_append_slice(selected, borrow text, 1u32, 2u32) {
        return 2;
    }
    if str_scalars(selected) != 2u32 {
        return 3;
    }
    return 0;
}
```

`examples/morstring` 是一个真正的本地命令，将两个参数拼接、按 Unicode scalar 截取并统计：复制示例工程后执行

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- '你好' '😀é' 1 3
"$SDK/moraine" project test --locked
```

输出：

```text
你好😀é
好😀e
bytes=13 scalars=5
```

组合音标占一个独立 Unicode scalar，不等同用户看到的字符；NUL 可以存储但不能由操作系统 argv 传入，使用 `\u0000` 字符串转义或借用字节。`str_append`/`str_append_slice` 的 false 表示非法编码、越界或容量/分配失败，目标内容不变。示例区分退出码 2（用法）、3（源追加失败）、4（选择范围/失败）、5（临时缓冲失败）、6（输出失败）；单个输入最多 65536 字节。声明 `heap`、`args`、`stdout`、`stderr`。

## 拥有型整数 map（0.36）

```mor
export fn main() -> i32 {
    using scores = map_u32_u32();
    if !map_put(scores, 42u32, 0u32) {
        return 1;
    }
    match map_get(scores, 42u32) {
        ok(value) {
            if value != 0u32 { return 2; }
        }
        err(reason) { return 3; }
    }
    return 0;
}
```

`examples/morcount` 是本地频次统计工具，对 1–4096 个 u32 参数聚合，按首次出现顺序输出；顺序由另一个 `vec_u32` 保存，不是 map 本身的顺序保证。复制示例到工程目录后执行：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- 0 7 7 4294967295 0
"$SDK/moraine" project test --locked
```

```text
0:2
7:2
4294967295:1
```

退出码 2 用法/参数数量、3 非法数值、4 分配失败、5 输出失败、6 意外缺失。`map_put` false 不会悄悄丢弃旧数据；`map_get`/`map_remove` 的缺失是显式 error 1，而值 0 是有效成功。当前最大 32768 个条目，只支持 u32→u32、64 位 hosted；无需手工处理指针、哈希槽或 tombstone。

## 文本键值集合（0.37）

```mor
export fn main() -> i32 {
    using tags = map_utf8_u32();
    if !map_put(tags, "中文😀", 0u32) {
        return 1;
    }
    match map_get(tags, "中文😀") {
        ok(value) { if value != 0u32 { return 2; } }
        err(reason) { return 3; }
    }
    return 0;
}
```

`examples/mortags` 把每个 argv 当成一个完整标签（不是分词），按首次出现顺序输出频次，格式 `UTF8字节数:原始标签=频次`，允许标签内冒号/换行。复制示例后执行：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- '中' '😀' '中' 'é' 'é' '😀' ''
"$SDK/moraine" project test --locked
```

```text
3:中=2
4:😀=2
2:é=1
3:é=1
0:=1
```

`é` 和 `é` 不归一化，为两种不同键；NUL 可通过字面量 `\u0000` 或字节借用，不可直接作为操作系统 argv。每个标签≤4096字节，示例接受1–4096个参数。退出码2用法/参数数量，3无效UTF-8或长度，4分配/容量，5输出，6意外第二遍键错误。map 本身的最大条目8192、键载荷总计1 MiB，键在源释放后仍有效。

## 名义类型枚举与状态机（0.38）

```mor
enum State { Idle, Running, Done }
fn next(state: State) -> State {
    match state {
        State::Idle { return State::Running; }
        State::Running { return State::Done; }
        State::Done { return State::Done; }
    }
}
export fn main() -> i32 {
    let state: State = next(State::Idle);
    if state == State::Running { return 0; }
    return 1;
}
```

少写一个变体、重复变体或拿整数与枚举混用都会产生编译诊断。`pub enum` 可在外部模块通过 `machine.State::Idle` 使用。`examples/morstate` 是一个真实跨模块工作状态机，输入事件输出当前状态：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- start pause resume finish reset
"$SDK/moraine" project test --locked
```

```text
running
paused
running
done
idle
```

当前无载荷类型，有明确名义身份及穷尽匹配，不向 C ABI 暴露内部编号。下一步可设计携带数据的变体和安全模式绑定。

## 携带数据的枚举（0.39）

```mor
enum Command { Add(i32), Enable(bool), Reset }
fn apply(command: Command) -> i32 {
    match command {
        Command::Add(amount) { return amount; }
        Command::Enable(flag) {
            if flag { return 1; }
            return 0;
        }
        Command::Reset { return 0; }
    }
}
export fn main() -> i32 {
    if apply(Command::Add(7)) != 7 { return 1; }
    return 0;
}
```

`examples/morcommand` 是真实跨模块命令解释器，将 argv 解析为 `Add(i32)`、`Set(i32)`、`Enable(bool)`、`Reset`、`Invalid(u8)` 再穷尽处理。`add:N` 仅启用时增加；`set:N` 设置值；`on`/`off` 切换；`reset` 清零并启用。整数溢出显式退出4，错误命令退出3，前序命令已输出不回滚。复制示例工程后运行：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- set:-3 add:7 off add:99 on add:-2 reset
"$SDK/moraine" project test --locked
```

```text
value=-3 enabled=true
value=4 enabled=true
value=4 enabled=false
value=4 enabled=false
value=4 enabled=true
value=2 enabled=true
value=0 enabled=true
```

当前每个 variant 最多一个整数或布尔载荷，无 owned 类型、递归、通用泛型和 C ABI；payload 分支绑定仅当前分支可见。

## 多资源拥有记录（0.57）

```mor
owned struct Workspace {
    input: alloc_u8,
    text: string_utf8,
}
export fn main() -> i32 {
    using input = alloc_u8(8u32);
    using text = string_utf8();
    using work = Workspace(move input, move text);
    if !buffer_ok(work.input) { return 1; }
    if !str_append(work.text, "你好") { return 2; }
    return 0;
}
```

输入缓存与字符串属于同一拥有记录，旧名称不可再读；字段借用独立、记录按反序自动清理。不会重新分配已有资源。`examples/morbatch` 用固定输入缓存、UTF8字符串和文本map聚合多个标签：

```sh
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked -- '中' '😀' '中'
"$SDK/moraine" project test --locked
```

```text
joined=中|😀|中
unique=2 scalars=5
```

支持同块完整移动/释放，禁止部分 move/free、拷贝、嵌套记录、跨函数传记录、owned enum payload；可将字段的只读或可写借用传到普通函数。当前编译期所有权记录没有通用 runtime struct 布局。

## 分层资源处理（0.57）

```moraine
pub owned struct Workspace { input: alloc_u8, text: string_utf8 }
pub fn relay(work: Workspace) -> Workspace {
    return move work;
}
```

在调用处，`using next = relay(move source);` 交出 source 后只能使用 next，被调用方不会复制缓冲区；只有仍拥有资源的一方才负责析构。使用 `return move` 从任一结束分支返还 owner。旧的 `using` 局部记录、字段借用及检查不变。

```sh
cp -R examples/morpipe ~/morpipe-demo
./moraine project lock --project ~/morpipe-demo
./moraine project test --locked --project ~/morpipe-demo
./moraine project run --locked --project ~/morpipe-demo -- 中 😀 é
```

输出：`text=中|😀|é scalars=6`。这个真实工具跨源文件创建缓冲、转移资源、填入 UTF-8 文本和状态码，再将资源交给显示层，最后由独立消费函数释放。非所有权参数调用限制及内部 ABI 的范围见 SPEC；仍不是通用资源值或稳定跨语言 ABI。

## 包的实际安装（0.57）

参见 [PACKAGES.md](PACKAGES.md) 的完整可运行离线示例。本版 `moraine package pack/verify/install/tree/list` 可把独立源码包变为 `.morpkg`，核对内容与依赖指纹，再安装入已声明的本地项目 vendor。项目可在完全离线、没有作者工程的情况下编译。不会安装编译工具、下载第三方包、执行脚本或自动授予能力。新版本先固定可重现的离线流程，后续再做版本范围/共享缓存/可信 Registry。

## 共享缓存与版本范围（0.57）

参照 [PACKAGES.md](PACKAGES.md) 的完整可运行示例。新的 `package cache-add / cache-list / resolve` 将已批准的本地 `.morpkg` 归档放入用户指定的共享缓存，两个不同项目可分别安装和锁定版本。普通 resolve 保留旧选择；只有显式 `--update` 才重新选择，随后审阅并 `project lock`。支持 exact、caret、单一半开区间；不支持联网、自动下载、新建服务或签名。

## 实际应用库和命令行工具（0.57）

参见 [STANDARD-LIBRARY.md](STANDARD-LIBRARY.md)：`morreport` 从真实 JSON 文件读取 count/enabled，通过外部可归档的 report 包计算总数。标准库负责参数分类、UTF-8 校验和有限文件读入；外部包负责纯业务规则。可分别安装依赖、锁定和运行，不会隐式写文件或联网。

## 本机服务（0.57）
参见 STANDARD-LIBRARY.md 中 morapi 完整示例。标准库提供有界 GET 路径/严格数值查询、JSON响应和错误状态，独立 square 包提供业务策略；仅127.0.0.1，连接数量与期限明确，不外联网。下一步独立 C ABI 库或更完整应用接口，之后可信 Registry。

## 给其他语言使用的原生库（0.57）
见 STANDARD-LIBRARY.md 的 morcalc 完整真实 C 链接示例。新建 `project init --template c-library`，固定依赖并 `project build --library --locked`，输出独立 .a、C头和ABI描述。只有明确的无副作用标量 ABI，不支持指针/owned/aggregate/导入宿主库；运行链接后的 C 程序不需要 Python 或 Moraine SDK。

## 可信离线仓库（0.57）
参见 [REGISTRY.md](REGISTRY.md) 完整合成演示。现有 OpenSSL Ed25519 生成并核验仓库快照签名，信任来自明确的公开密钥指纹；仓库序号、过期和内容校验保护本机安装选择。签名不是程序安全保证，不自动授予权限，不联网、不执行安装脚本。已经安装并锁定的包继续可离线构建。

## 密钥生命周期（0.57）
REGISTRY.md 追加正常双签轮换、明确吊销与独立新公钥恢复，独立信任文件保留 sequence floor 和历史，即使删除缓存也拒旧签名。缓存发布失败须重试相同已接受快照，不允许回退。无独立权威不自动恢复信任，不联网。

## 显式 HTTPS 获取（0.57）
REGISTRY.md 说明 registry fetch --url ... --trust ... --cache ...。只有用户主动选择HTTPS来源才下载，签名独立信任先验、限制网络与大小，全部校验后事务导入。没有已上线远程官方仓库，真实测试仅合成回环TLS；普通项目解析/构建保持离线。若下一步建设生产Registry，须另行定义受控发布与运行策略。

## 发布者静态快照（0.57）

使用独立发布者 trust 与已签名历史，通过 registry publish 将 .morpkg 累计成静态快照；拒绝内容替换与回放，不执行部署。完整命令见 [REGISTRY.md](REGISTRY.md)。

## 时间、路径和文本（0.57）

示例从 SDK 复制 examples/morinspect 到一个新目录，在该工程中运行：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- /demo/目录// 中文😀.txt 😀
    moraine project run --locked --project . -- /demo/目录// 中文😀.txt 😀 --time

输出：

    joined=/demo/目录/中文😀.txt
    basename=中文😀.txt
    dirname=/demo/目录
    contains=yes

带 --time 另输出 elapsed_ms=实际毫秒值；不读取文件，也不修改系统时间。项目明确声明 clock.read；路径与文本纯函数本身不需要该能力。API详见 STANDARD-LIBRARY.md。

## 目录文件统计（0.57）

复制 SDK 中 examples/mordirstat 到新工程，在该目录执行：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- fixtures .txt

输出：

    files=2 bytes=14 lf=3

真正读取匹配普通文件的内容；不递归、不跟随符号链接、不修改任何文件。参见 STANDARD-LIBRARY.md 的权限/资源限制。

## 原子独占文件产出（0.57）

复制 SDK 中 examples/morproduce 至新工作目录，在其中创建自己的临时输出目录后：

    moraine project lock --project .
    moraine project test --locked --project .
    mkdir output
    moraine project run --locked --project . -- output 报告.txt "中文 😀"

输出 published，output/报告.txt 精确包含输入文字。再次使用同名目标拒绝，原内容不变。没有覆盖功能；详情见 STANDARD-LIBRARY.md。

## 显式更新报告（0.57）

复制 SDK 中 examples/morupdate 到新工程；只在自己新建的演示目录执行：

    mkdir demo
    (umask 077; printf 'old' > demo/report.txt)
    moraine project lock --project .
    moraine project run --locked --project . -- demo report.txt old "新的报告 😀"

输出 updated，文件由完整旧字节 old 原子换为新内容。再以 old 为预期会拒绝且不改文件。要求0600自己管理的普通文件，文件读写能力显式声明；不遵循合作锁的第三方写者不受保证。详见 STANDARD-LIBRARY.md。

## 二进制记录（0.57）

复制 SDK 中 examples/morpacket 到新工程：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- 01032A0000000003E4B8AD

输出：

    sequence=42 flags=3 payload=3
    01032a0000000003e4b8ad

混合字节序示例；payload是中文“中”的三个UTF8字节，但解析器不要求payload为文本。纯 std:bytes 可用于有界二进制格式、文件/网络协议的上层处理；不是加密或完整协议实现。

## Base64 与 CRC32（0.57）

复制 SDK 中 examples/morcodec 到新工程，先 project lock / project test，再运行：

    moraine project run --locked --project . -- encode 666f6f
    moraine project run --locked --project . -- decode Zg==
    moraine project run --locked --project . -- crc32 313233343536373839

分别输出 Zm9v、66、cbf43926。Base64支持任意二进制的文本表示，CRC32仅用于偶然损坏检测，不提供加密或认证。

## 流式文件摘要（0.57）

将 `examples/morhash` 复制到一个空闲工作目录，显式生成锁后执行：

```sh
"$SDK/moraine" project lock --project "$work/morhash"
"$SDK/moraine" project test --locked --project "$work/morhash"
"$SDK/moraine" project run --locked --project "$work/morhash" -- fixtures/abc.txt
```

预期 `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad`。应用侧文件读取仍要求 `file.read`，现有权限不自动增加。最多 16 MiB，纯Moraine流式SHA-256，摘要并非签名，不验证身份。

## 分块读取记录（0.58）

复制 SDK 中 examples/morrecords 到一个新目录，运行：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- fixtures/sample.txt

输出：`bytes=18 records=4 empty=1 longest=7`。使用 4096 字节缓冲，按 LF 分隔原始字节记录，最后无 LF 的非空记录也计数；CR、NUL 和任意二进制均保留，长度按字节不是 Unicode 字符。总文件上限 16 MiB，超限不输出成功摘要。退出码 2 参数、3 打开/读/关闭失败、4 超限、5 分配失败、6 输出失败。仅普通文件，不支持 stdin，不读取整行到内存。需显式 file.read，非通用流式写入 API。

## 独占分块文件输出（0.59）

复制 SDK 中 examples/morstreamcopy 到一个新目录，先 lock/test，再用自己创建的合成普通文件试验：

    printf 'abc\000xyz' > input.bin
    mkdir out
    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- "$(pwd -P)/input.bin" "$(pwd -P)/out" copy.bin
    cmp input.bin out/copy.bin

成功输出 `published`。4 KiB 缓冲，以原字节复制，不把文件当 UTF-8 文本；目标 basename 必须有效 UTF-8。最多 1 MiB，目标必须不存在；使用同目录暂存、源关闭、fsync、独占 link 发布，目标权限 0600。不覆盖旧文件、链接、目录或同路径；源沿用现有普通文件读取语义（可跟随源链接，不提供一致性快照）。退出码 2 参数、3 输入/目录失败、4 目标拒绝、5 超限或写入/发布失败、6 分配失败；7 已发布但暂存清理警告，8 已发布但成功提示输出失败。后两者不要盲目重试。缺少 file.read 或 file.write 等显式能力会拒绝编译。不支持 stdin 或无限大小，仍不保证断电持久性、对抗恶意同权限进程或通用流式写入。

## 原生浮点数（0.60）

```moraine
fn fahrenheit(celsius: f64) -> f64 {
    return celsius * 1.8 + 32.0;
}
```
`1.25` 默认 f64；`1.25f32` 明确 binary32。没有隐式转换，用 to_f64 / to_f32；to_i32/to_u32 在非有限或超范围时陷阱，而非生成不确定结果。浮点除以零按 IEEE 生成无穷或 NaN，不同于整数除零。0.221.0 起，64 位浮点标量和 32 位浮点标量均可用于受支持的 64 位目标 C ABI。内核配置仍禁用浮点。
复制 SDK 中 examples/morfloat 到新目录：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- 235

输入摄氏温度的十分之一（23.5°C 为 235），输出 `fahrenheit=74`（转整数向零截断）。不是任意十进制字符串解析器或 float 格式化程序。详细边界见 SPEC.md。

## 类型组合与显式泛型域（0.61）

```moraine
fn add<T: number>(a: T, b: T) -> T {
    return a + b;
}
struct Reading { measured: f64, correction: f64 }
struct Report { reading: Reading, ratio: outcome<f64,u8> }
```

原 `fn f<T>` 默认是八种整数；`T: float` 是 f32/f64，`T: number` 是十种数值类型。每个域内全部实例独立检查，调用仍需显式 `add::<f64>(...)`；不支持浮点余数，所以 number 域不能使用 %。新值记录支持有界嵌套与 scalar outcome，无递归、owned/borrowed字段，不跨 C ABI 或公开模块；可公开返回/传入浮点 scalar outcome。不是任意类型泛型。

复制 examples/morcompose 到新目录：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- normal

输出 `scaled tenths=37 count=2`；传入 zero，输出 `division by zero`，退出3。示例实际跨模块 float/number 泛型和类型化错误。

## 两个独立的数值泛型参数（0.62）

```moraine
fn choose<Value: float, Code: integer>(
    success: bool, value: Value, reason: Code
) -> outcome<Value, Code> {
    if success { return ok::<Value, Code>(value); }
    return err::<Value, Code>(reason);
}
```

调用 choose::<f32,u16>(true, 3.25f32, 42u16)；两个类型独立选择，不能把 f32 用作整数错误类型。跨模块组合、同域泛型再调用，错误标出参数位置。旧单参数 <T> 仍默认整数。

复制 examples/mormulti 到新目录：

    moraine project lock --project .
    moraine project test --locked --project .
    moraine project run --locked --project . -- normal

输出 measurement tenths=32；输入 error 输出 error code=42 且退出3。不支持任意类型/traits/泛型容器，最多两个类型参数，显式数值域。

## 中文编程实验（0.63）
同一编译器，两种表达。无需AI、联网或安装额外插件。
```text
函数 求和(n: 整数) 返回 整数
    设 总和: 整数 = 0
    设 i: 整数 = 1
    当 i <= n
        总和 += i
        i += 1
    返回 总和

函数 主() 返回 整数
    输出 求和(10)
    返回 0
```

    "$SDK/moraine" zh check "$SDK/examples/chinese/sum.zh"
    "$SDK/moraine" zh transpile "$SDK/examples/chinese/sum.zh"
    "$SDK/moraine" zh run "$SDK/examples/chinese/sum.zh"

输出 55。zh map 给出生成源码与中文 token 位置关系。只对显式子集做确定性翻译，设/常量需明确类型，暂不支持“从…到…”、通用文本表达式/导入、任意自然语言或生成大需求；出错指出原中文位置，类型错误附中文提示。后续可按确定规则推断局部类型、适配 IDE，不默认消耗 token。详见 CHINESE.md。

## 中文文本（0.64）

```text
函数 主() 返回 整数
    输出 "你好，世界！"
    设 消息: 文本 = "Moraine"
    消息 += "，欢迎你 😀"
    输出 消息
    返回 0
```

    "$SDK/moraine" zh run "$SDK/examples/chinese/hello.zh"

输出：

    你好，世界！
    Moraine，欢迎你 😀

直接字面量无堆分配；显式文本拥有变量使用现有 UTF-8 string_utf8、自动作用域清理，支持追加字面量和输出，非通用字符串/文本参数/返回。每字面量最多4096 UTF-8字节；文本变量最多1MiB；run 仍限5秒、64KiB输出。需要全新安装及首个中英文例程，请看 INSTALL.md。

## 中文项目调用固定版本包（0.65）
在全新目录复制 examples/zh-package-demo，包 petmath/ 为合成桌宠能量模型，没有界面或AI。

    work="$(mktemp -d)"
    work="$(cd "$work" && pwd -P)"
    cp -R "$SDK/examples/zh-package-demo/." "$work"
    "$SDK/moraine" package pack --project "$work/petmath" -o "$work/petmath.morpkg"
    "$SDK/moraine" zh lower --project "$work/app" "$work/app/main.zh" > "$work/app/main.mor"
    "$SDK/moraine" package install --project "$work/app" --alias petmath "$work/petmath.morpkg"
    "$SDK/moraine" project lock --project "$work/app"
    "$SDK/moraine" zh run --project "$work/app" --locked "$work/app/main.zh"

实际输出两行：你好😀é👩‍💻 / 25。导入只允许 manifest 显式声明的 pkg:alias，与本地已验证 .morpkg、精确版本、锁对应。修改 .zh 后可先 zh diagnose --project ... --locked ... 检查草稿；正式 run 拒绝与锁入口不一致。审阅新 lower 输出，再明确保存 .mor 和 project lock；不自动更新包、锁或权限。注意只在上面全新目录使用重定向，已有工程不覆盖文件。详见 CHINESE.md。

## 中文驱动的本机网页与 HTTP/JSON（0.67）
在新目录复制 examples/zh-http-demo，petapi 是独立可验证包；中文代码计算 score、通过借用传出文本标签。

    work="$(mktemp -d)"
    work="$(cd "$work" && pwd -P)"
    cp -R "$SDK/examples/zh-http-demo/." "$work"
    "$SDK/moraine" package pack --project "$work/petapi" -o "$work/petapi.morpkg"
    "$SDK/moraine" zh lower --project "$work/app" "$work/app/main.zh" > "$work/app/main.mor"
    "$SDK/moraine" package install --project "$work/app" --alias petapi "$work/petapi.morpkg"
    "$SDK/moraine" project lock --project "$work/app"
    "$SDK/moraine" zh run --project "$work/app" --locked "$work/app/main.zh" --serve

只有 root manifest 显式 net.loopback 且本次 --serve 才允许运行。启动后 stdout 实时显示 port=实际端口（127.0.0.1）；在25秒内把 http://127.0.0.1:PORT 粘贴到浏览器，或在另一终端访问该本机端口：

    curl --noproxy '*' http://127.0.0.1:PORT/api/pet
    curl --noproxy '*' http://127.0.0.1:PORT/api/label

用真实端口替换 PORT。前者 JSON {"score":25}，后者 {"label":"你好😀é👩‍💻"}，包含原始 Unicode 组合标量。/health 返回 {"ok":1}。示例 serve_page 最多8连接、25秒总体会话（旧 serve 仍为5秒）、1秒请求/响应、头2048B、标签256B，关闭连接，不驻留后台；发送超长且仍有未读数据的恶意连接可能被TCP reset而非完整431，绝不被当作成功。试改能量=60u32，显式 diagnose/lower/审阅/保存/lock，JSON score 变100。固定端口被占直接拒绝。页面为服务器直接渲染的 HTML/CSS 状态卡，显示相同分数和标签；没有脚本、外部资源、表单或自动联网。标签作为文本进行转义，NUL 在 HTML 显示为 U+FFFD，JSON 保留原始值。刷新消耗一个连接，到时间或次数上限后退出；Ctrl-C 可立即结束。仅合成数据，无真正桌宠GUI、公网、第三方模型或数据库。


## 中文输入与桌宠状态机（0.68）

    "$SDK/moraine" zh run "$SDK/examples/chinese/pet-state.zh" --arg 聊天 --arg 失败 --arg 重试 --arg 合成回复 --arg 休息

这是实际编译为原生程序的中文状态机，不调用模型、文件、网络或数据库。初始状态空闲、能量3；聊天→等待/2，失败→错误/2，重试→等待/1，合成回复→已回复/1，休息→空闲/2。每个事件都会输出接受或拒绝、状态及能量三行。无参或未知事件返回2，先验证整组参数，不产生部分成功轨迹；已知但不符合当前状态的事件仅输出拒绝，状态不变。每次运行从初始状态开始，不持久化。

新增表达式 参数数量() 返回 i32（仅主函数，不含程序本身），参数匹配(索引, "字面量") 返回布尔（从1开始、缺失/越界为假，精确UTF8字节且不做Unicode归一化；字面量最多256字节、不可含NUL）。可用后者在独立函数内解析实际事件。逐个 --arg 显式传入，最多16个，每个最多256 UTF8字节；以 --arg=--选项 传入带前导连字符的参数，不拼命令、不读stdin。参数仅在非服务 run 使用；普通单文件仍有5秒/64KiB上限。锁定项目需要根 manifest 的 args 能力，既有的固定锁、包及能力审计不变。

状态/事件采用有界 i32 编码，具体转换规则可修改中文 下一状态/下一能量 函数，暂未支持中文名义 enum 或跨语言GUI ABI。下一步将这些状态/事件与真实窗口和事件循环联动，再做明确的合成传输及有授权的百炼连接。


## 第一个独立 Mac 桌宠窗口（0.69）
先确认系统有现有 Apple Swift/AppKit 编译工具。本地构建到一个全新 .app 路径，不安装、不联网，不覆盖：

    python3 "$SDK/examples/pet-window/build.py" --out "$HOME/work/MorainePet.app"

构建后在 Finder 双击新 .app，或自行运行 open "$HOME/work/MorainePet.app"。聊天、合成回复、失败、重试、休息按钮均把明确事件交给同一个由 pet-state.zh 编译的原生程序，新增“状态”只读事件负责初始化。能量和状态完全来自中文逻辑。点击合成回复会显示明确的本地假回复，不调用模型；新会话清空内存，最多16事件。退出或关闭时异步停止并回收原生子进程。

这是 Swift/AppKit 窗口宿主 + Moraine 中文原生逻辑，不是纯 Moraine GUI 框架。仅在 Mac x86_64 真机工具链验证，Linux 可运行相同核心CLI但不会构建窗口。Mac .app 是本机 ad-hoc 签名（非公证、未安装），跨设备Gatekeeper/ARM/Windows窗口未验收。Moraine 未实际弹出前台窗口做自动测试；用隐藏 AppKit 视图、真实按钮与截图验证。没有个人素材、百炼、语音、网络、真实数据库或持久化。


## 通用文本参数与应用验收（0.70）
参数文本有效(索引) 是中文主函数内可用的布尔验证，降级到 std:cli.valid_text_arg(argc,index)，显式使用已有 args/heap。严格检查 1–256 UTF-8 字节、非空、无 C0/C1、Unicode 行/段分隔及部分双向控制/BOM；允许组合标量/Emoji ZWJ，不执行文本或把文本解释为文件路径。失败（包括分配失败）返回假。现阶段仍没有通用中文参数文本所有权/结果对象。

    "$SDK/moraine" zh run "$SDK/examples/chinese/pet-state.zh" --arg 发送 --arg 你好 --arg 合成回复

真实输出为接受事件/等待/2/1（问候类别），再接受事件/已回复（合成）/2。消息与事件严格分隔；未知/不合规范输入在整个序列产生成功轨迹之前被拒绝。原有普通事件三行输出不变，发送额外一行类别。AppKit 样例显示实际状态动作、低频动画和异步本地合成回复，验证语言与宿主边界而非生产桌宠。消息不落盘，但同用户进程可见短暂argv；勿输入秘密。更多实际缺口及语言优先路线见 APP-VALIDATION.md。


## 通用文本、只读借用与类型化错误（0.71）
可使用两个独立普通包完成真实文本检查和Unicode标量统计。按照 examples/zh-text-input/README.md 在全新独立目录 pack/install/lower/lock，然后：

    "$SDK/moraine" zh run --project "$work/app" --locked "$work/app/main.zh" --arg '你好😀é👩‍💻'

输出原样文本及 8 个 Unicode scalar（非字素簇）。中文现在可用一般只读形参、标量结果及穷尽分支：

    函数 大小(内容: 借用 文本) 返回 结果<无符号整数, 字节>
        返回 成功<无符号整数, 字节>(字节数(内容))

    函数 主() 返回 整数
        设 内容: 文本 = "前缀："
        设 读取: 结果<无符号整数, 字节> = 追加参数文本(1, 内容)
        匹配 读取
            成功 数量
                输出 内容
            失败 原因
                输出 "输入失败，原文本未改变"
                返回 2
        匹配 大小(借用 内容)
            成功 数量
                返回 0
            失败 原因
                返回 3

追加参数文本 是明确拥有变量的追加操作，不隐式替换或转移所有权。只支持主函数中的直接设初始化，输入1–256 UTF8字节、错误类别1缺失/2超限/3空/4非法UTF8/5指定控制/6分配失败/7输出容量/8拥有文本追加失败；失败保留原内容，临时有界资源自动释放。输入经显式 argv，不适合密码。普通只读借用只能传参、重借用或查询字节数，不能修改、复制、存储、返回或越过C ABI。结果只支持固定标量载荷（含新中文字节=u8），不是通用拥有型Result。原语法、权限/锁、native fmt/LSP保留；新增 .zh TextMate 高亮配置未安装，不声称中文 LSP/formatter完整。


## 软件包接口和兼容性检查（0.72）

在 SDK 根目录运行，创建新的临时目录，不修改现有项目、安装或更新锁：

    work="$(mktemp -d)"
    "$SDK/moraine" package pack --project "$SDK/examples/package-interface/baseline" -o "$work/old.morpkg"
    "$SDK/moraine" package pack --project "$SDK/examples/package-interface/compatible" -o "$work/new.morpkg"
    "$SDK/moraine" package interface "$work/old.morpkg"
    "$SDK/moraine" package compare "$work/old.morpkg" "$work/new.morpkg"

真实输出 JSON，兼容新增为 compatible-additions（exit0），旧签名/名义类型/权限扩大为 breaking（exit3），输入/完整性/编译检查错误 exit1。先显式比较再自行决定更新依赖和 lock，不会自动安装或重写项目。版本、包内容、接口各自独立摘要；只比较普通源码 pub 接口，不能证明程序行为、实际链接、稳定 C ABI 或第三方可信签名。需要依赖时分别用重复的 --dependency 与 --old-dependency / --new-dependency 指定精确归档，不使用网络。目前预览schema1，完整规范与真实消费者示例见 PACKAGES.md、examples/package-interface/README.md。

## 拥有文本的结果

[examples/owned-result](examples/owned-result/README.md) 演示实际普通包、锁定工程和中文
确定性前端。复制结果会拒绝，`匹配 移动` 将成功分支交给局部拥有文本，失败分支交给
字节错误码；由编译器保证正常控制流清理，不靠AI或C手写业务。

[拥有向量结果](examples/vector-result/README.md)：实际独立包生成字节、i32、u32向量，
通过调用/返回/匹配移动资源。中文可创建明确元素类型向量、追加、查询元素数、
匹配拥有结果；如放弃结果，正常退出时自动释放。

[条件分支的拥有资源](examples/ownership-flow/README.md) 演示同一外层资源
可在成功分支返回转移，在失败分支自动释放；不同继续路径必须一致消费/保留。
不增加普通业务功能，不使用AI。

[名义拥有结构结果](examples/record-result/README.md)：真实普通包将多个资源组织成
Batch 后原子式转交为结果。不同名义结构即使布局相同也不能互换；失败不解包、
成功正常路径逆序释放。锁定中文示例可匹配重包并调用包的计数API。

[名义错误枚举](examples/typed-error/README.md)：真实独立包用 Disabled、
Invalid、Exhausted 区分失败原因，调用方必须穷尽处理，错误不能随意换为另一
同布局枚举。中文可使用限定错误类型、变体和情形分支，不需模型。

### 0.79：错误携带数据

实际独立包及中英文消费者见 [payload-error](examples/payload-error/README.md)。例如 Invalid(-1) 保留真实错误数据，仍须穷尽匹配；不支持任意拥有型错误。

### 0.80：显式错误传播

在同一错误类型的函数中用 `let n:u32=try query();` 或中文 `尝试`，成功时继续，失败自动按原生return清理资源并返回。不允许隐式转换错误。实际跨包例程 [try-result](examples/try-result/README.md)。

### 0.81：组合拥有结构

数据/文本可组成嵌套拥有结构，整对象转移、叶路径读写或同步借用，逆序安全清理。真实 [跨模块软件包与中英文消费者](examples/nested-record/README.md)。

### 0.82：数据与资源组合

拥有结构可同时保存整数/布尔字段和资源；标量按值初始化、精确读写，资源仍显式move，不允许部分释放。真实 [mixed-record](examples/mixed-record/README.md)。

### 0.83：结构体借用

`fn inspect(x:borrow Batch)->u32` 可反复使用同一拥有对象，无需转移或复制堆数据；`inspect(borrow batch)`。真实独立包和中文消费者见 [borrow-record](examples/borrow-record/README.md)。

### 0.84：类型参数化向量

`using rows:vec<i64> = vec::<i64>();`；泛型函数用 `T:integer` 统一处理8种真实整数宽度。中文 `设 数据:向量<长整数> = 向量<长整数>()`。实际跨包 [generic-vector](examples/generic-vector/README.md)。

### 0.85：拥有文本的容器

`using list=vec::<string_utf8>();`，调用 `textvec_push_move(list,text)` 成功转移分配并清零源，失败保留旧数据；`textvec_pop_move` 显式取出末项。中文 `向量<文本>` 与转入/取出文本。实际 [text-vector](examples/text-vector/README.md)。

### 0.86：原生有界任务组

`parallel_map(worker,borrow input,borrow mut output,4u32)` 使用纯u32 worker及明确借用，最多4096项/8线程，join后按索引发布结果，失败输出完全不变。真实跨包 [task-group](examples/task-group/README.md)。

### 0.87：真实本机 HTTP JSON 记录 API

[独立 records 包与原生/中文项目](examples/json-service/README.md) 可离线pack/install/lock后运行。请求包含 value=7 与标签你好😀é👩‍💻，原生倍率3结果29，中文倍率4结果36；不是假打印。只监听127.0.0.1、20秒/有限连接、请求和响应均有界。清楚区分编译器、std:http与普通应用包，不读取真实资料或默认联网。

### 0.88：真实本机 SQLite 记录

[独立 recorddb 普通包](examples/sqlite-records/README.md) 通过SDK pack/install/lock 后原生 add/get/rollback，真实独立进程重开 records.db 读取 -17，中文同包输出27。参数绑定而非拼SQL，UTF8/NULL与事务。显式db.local权限、仅私有临时目录与系统已有SQLite，非MySQL/生产数据库。

### 0.89：真正 HTTP + SQLite 记录管理

[独立 recordcrud 包运行手册](examples/record-crud/README.md) 含curl create/read/update/delete和列表分页，真实native终止重启访问同一隔离数据库；中文允许修改真/假实际改变HTTP权限。当前只本机合成数据，不是远程MySQL或生产服务。

### 0.90：实际本机 HTTP(S) JSON 客户端

[本机fixture与独立localclient包](examples/http-client/README.md) 真实系统TLS证书/hostname验证、host固定localhost、显式net.loopback.client和中文--connect，服务端生成Unicode回声。无需AI Token、没有外网或真实模型，也不自动安装/信任CA。

### 0.91：真实本机合成模型协议

[modelclient普通包与TLS fixture](examples/model-client/README.md) 使用实际POST model/messages和合成Bearer，服务端按请求生成Unicode回复及假usage，typed授权/限流/远端/结构/传输错误。中文直接调用同一锁定包、无需AI Token，非百炼/OpenAI真实接通，不用真实凭据。

### 0.92：真实本机 MySQL prepared CRUD

[独立普通mysqlrecords包](examples/mysql-records/README.md) 使用已有Oracle8 SDK与真实隔离Unix socket fixture、参数绑定UTF8/NUL/NULL/i32、提交回滚与重开；明确db.mysql.local权限、不搜已有服务/不读真实凭据。缺系统依赖则native build给明确诊断，无自动安装。

### 0.93：通用原生桌面窗口
[桌面画布真实普通包](examples/desktop-canvas/README.md)，使用现有 SDL2 native窗口、软件画布和有界键/按钮/输入/关闭事件，根项目明确 `ui.desktop`，中文锁定run明确 `--desktop`。合成测试不显示前台，不联网，不是完整GUI框架。

### 0.94：中文/原生配置化桌面案例
[配置化角色验收](examples/configured-desktop/README.md) 实际三包锁定，公开配置model/port/CA路径与显式私有token文件分离，真实SDL输入/Enter→本机合成TLS→画布状态+终端回复。根file.private.read/ui.desktop/net.loopback.client独立明确；中文运行须--private-read --desktop --connect。本轮仅原型、不是真实百炼/成熟GUI，窗口未渲染中文消息，网络同步最多3秒。

### 0.95：真实中文窗口文本
[配置化角色1.1.0](examples/configured-desktop/README.md) 的中文/英文入口现在实际显示中文输入、状态及本机合成TLS回复，终端原输出兼容。通用std:desktoptext提供系统字体测量、换行/裁切和自己画布RGBA绘制，ui.desktop同一权限，无网络或字体文件路径参数。窗口尚未异步化，不接真实百炼。原生开发 `hidden-capture` 是真实回复帧而非用户桌面截图。

### 0.96：等待回复时仍可操作原生窗口
同一[本机合成 TLS 原生验收项目](examples/configured-desktop/README.md)，新包 modelclient@1.1.0、petdemo@1.2.0。显式安装并锁定，不自动升级旧工程。真实窗口等待时 Esc 取消保留草稿，Enter 重发，关窗结束，完成后仍可提交。通用 `std:httpclient.start/poll/take/cancel/close` 保持原权限，无额外模型/网络语法；0ms poll 不等 socket，单次3秒、两个代际句柄。当前仅本机合成服务，无真实百炼。

### 0.97：实际独立中文角色应用
[配置化原生角色](examples/configured-desktop/README.md) 提供普通模型包1.2.0、角色包1.3.0。先启动独立合成fixture，按文档明确提供三条私有文件路径，再启动native show（自己选择可见窗口）；隐藏测试不打扰桌面。真实RGBA中性角色、系统中文排版、鼠标发送/取消/重置及一轮上下文均运行同一编译器，中文无需token。通用RGBA/严格PNG API不读取用户文件。公开网络模型、完整桌宠、IME及生产级GUI仍不在本版。
