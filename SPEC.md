# Moraine v0.78 语言规范
## 0.179 静态接口的命名实现

同一接口内可声明多个互不重名的单参数方法，全部签名写在实现之前。每个具体类型用 `impl i32 {valid=check; twice=double;}` 按名称提供且仅提供一次全部方法。每个实现函数都检查精确参数和返回类型，即使该方法未使用。`Self` 对应当前具体类型。单方法简写及静态特化限制不变。见 [rules.mor](examples/zh-systems/rules.mor)。

## 0.167–0.169 静态接口、可选标量及任务取消

单模块闭合接口写成 `trait Accepted { fn accept(value:Self)->bool; impl i32=nonnegative; }`。实现列表非空，同一个数值类型只能声明一次，映射到具有精确签名的本地函数。方法只有一个 Self 参数，结果为 Self、数值或 bool。泛型函数以 `T:Accepted` 约束，调用 `T.accept(value)`。每个实现生成独立特化，沿用泛型展开限制。当前不支持动态分派。

`option<T>` 为标量 `outcome<T,u8>` 简写。`some::<T>(v)` 和 `none::<T>()` 分别降为成功值和错误 1。允许现有的 try 与穷尽匹配。示例见 [options.mor](examples/systems/options.mor)。

`parallel_until` 的前四个实参与 parallel_map 一致，第五个 u32 是取消值。任一纯工作函数返回该值时，停止派发新任务，等待在途工作结束，保留原输出并返回错误 4。

## 0.163.0 · Web 项目格式化入口

应用入口可声明一个普通函数 `fn moraine_http_response(status:i32,data:borrow [u8])->outcome<string_utf8,u8>`。模块解析时将 std:http 公开的 format_response 静态绑定到它。只有入口可注册，导入包不能替换绑定。未注册时默认返回 err(0u8)，Web 沿用旧响应。处理函数返回拥有文本，不持有请求或套接字。中文前端用 `注册响应 函数名` 生成该入口。

Moraine 是暂名。目标是少魔法的原生系统语言：默认不可变、严格静态类型、资源边界显式、无强制 GC，可与 C 互操作，也能发出不依赖标准库的代码。下面区分已经实现的语义和下一阶段设计，后者目前不是保证。

## 规范范围与阅读顺序

这是 0.78 开发预览的累积规范。以下按引入版本记录规则；同一特性的后续条款明确扩展或取代旧限制，而非暗示所有历史限制同时有效。例如后续浮点/泛型/枚举/拥有值、外部包与目标支持覆盖早期“未实现”的记录。在未明确扩展的范围仍拒绝。中文实验语义见 CHINESE.md；软件包接口及依赖/能力合同见 PACKAGES.md；目标及真实验证见 VALIDATION.md。没有完成一个形式化、独立一致性规范或冻结 1.0。

## 已实现（初始语义，后续版本按下述条款扩展）

- UTF-8 入口文件加静态模块图；标识符为 ASCII 字母或下划线开头，之后可用 ASCII 数字。支持 `//` 注释。函数声明可前向引用；局部绑定在块内生效，允许内层遮蔽，禁止同一作用域重名。
- `fn` 为模块内部函数，`export fn` 导出 C ABI，`extern "C" fn` 声明外部符号。参数与返回值须标注类型。宿主程序可导出 `main`；编译器不会提供启动入口。
- `let x: i32 = 1;` 默认不可变；`var x: i32 = 1;` 才可赋值。参数不可变。类型为 `bool`、`i8/i16/i32/i64`、`u8/u16/u32/u64`、不透明 `ptr`，以及仅能作返回类型的 `unit`。十进制无后缀字面量是 `i32`，例如 `2u64` 是 `u64`；字面量越界报错，无隐式转换。
- 语句支持绑定、赋值、`if { } else { }`、`while { }`、`break;`、`continue;`、`return`、`unsafe { }` 和返回 `unit` 的独立调用。条件必须是 `bool`；非 `unit` 函数应在所有可静态证明的路径返回；不把循环当成必定返回。括号、函数调用、一元 `-`、`!` 与整数算术和比较可组成表达式。`&&` 和 `||` 要求两侧均为 bool，严格从左到右短路；假值左侧的 && 及真值左侧的 || 不求值右侧。两侧仍都静态检查类型、借用和能力。禁止仅在右侧被执行时消费 affine owner（即使左侧为常量），普通借用和运行时可变对象操作仍允许。优先级从低到高：||、&&、相等比较、大小比较、加减、乘除余数、一元运算；同级左结合。
- `break;` 跳出最近一层 `while`，`continue;` 回到最近一层 `while` 的条件重新求值；不能在循环外使用，不能携带标签或返回值。它们终止当前控制流路径，路径中后续语句是静态不可达错误。语法是固定结构化跳转，不是 goto。退出的当前循环体及其内层作用域中的 live owned 值和捕获的 defer 按现有逆序规则恰好清理；循环之外的资源和外层循环资源不被这次跳转清理。既有跨循环、match 和 unsafe 的消费限制、重复条件所有权限制和条件分支合流规则不变。
- 从紧到松：一元运算、`* / %`、`+ -`、`< <= > >=`、`== !=`。同级左结合，二元操作数从左到右求值且类型必须相同。加减乘及变量的有符号取负按位宽回绕。整数除法向零截断，余数符号与被除数一致；除零以及有符号最小值与 `-1` 的除/余明确陷阱，不交由 LLVM 未定义语义。
- C ABI 函数限 32/64 位整数、不透明指针，以及 `unit` 返回；不支持窄整数、C 可变参数、结构体或回调指针。进入 C ABI 的平台类型必须实际匹配目标 C 签名。编译器不检查对象文件中相同名字的类型。
- 所有外部调用、局部指针保存与使用、`null_ptr()`、`cstr("…")`、`argv_at(argv, index)` 均须在显式 `unsafe` 中。C 字符串常量为静态 NUL 结尾 UTF-8，拒绝内部 NUL。调用方须保证 `argv_at` 的可读性和索引边界；其参数是 C 指针表和 `i32`。语言不假装验证 FFI 的资源释放、指针生存期或库的线程安全。
- 文件工具显式调用 `fopen` / `fclose`，并区分错误和 EOF；可用 0.4 的 `defer` 显式登记关闭；仍无自动析构。无外部引用的程序可单独生成 freestanding 对象，不需要一个空壳 `std` 或 GC。尚不发布 `core` 库、启动代码或链接脚本。
- `check` 检查前端语言规则，错误指向文件、行、列及源码范围；`ir` 生成可读 LLVM 文本；`build` 和 `obj` 进一步由 Clang 验证并编译。后端/链接器错误独立于源码诊断。

## 0.2：数组、切片与结构体

- `[u8; 5]` 是恰好 5 个元素、按值传递和复制的定长数组。只允许固定宽度整数元素，长度 1–256；使用 `[1u8, 2u8]` 等同类型列表来构造。栈上的局部数组不隐式分配堆。只有 `var` 可被另一整个同型数组替换。v0.11 允许对 `var` 定长整数数组的元素作带边界及元素类型检查的赋值；`let` 及切片仍不可写。
- `[u8]` 是只读切片，即一个数据指针加一个 `u32` 元素数。使用 `slice(具名数组或切片, start: u32, count: u32)` 显式借用，不复制数据。生成代码检查 `start <= len` 且 `count <= len - start`；空切片允许从末尾产生。切片只作为内部函数参数或临时表达式：不能作返回值、局部绑定、结构体字段、数组元素或 C ABI 参数。借用只在同步调用期间有效；没有闭包、全局可变绑定、借用跨线程或通用所有权。
- `a[i]` 读元素、`len(a)` 返回 `u32`。索引必须是 `u32`。索引越界或切片范围非法会显式陷阱，不继续越界读取；对外部数据应主动验证协议长度，再做索引。数组和切片不会隐式互转。`widen_u32(x)` 显式把 `u8` 扩宽到 `u32`，无符号扩展无截断；其他整数转换未实现。
- `struct Summary { valid: bool, items: u32 }` 声明名义结构体，字段按声明顺序，1–16 个字段，只能是固定宽度整数或 `bool`。`Summary(true, 2u32)` 按声明顺序构造，`value.items` 读取字段；内部函数可按值传入与返回。布局由 LLVM 目标决定且允许填充，不承诺 packed、C ABI 兼容或序列化布局，禁止直接导出聚合参数/返回值。读二进制应按协议解析字节，而非把文件内存强转为 struct。
- `unsafe` 仍负责指针及 C FFI 边界。没有通用析构器、通用借用检查或可增长数组，不保证通过外部代码的 C 调用内存安全。

## 0.3：动态库与 C ABI

- `shared` 经 Clang 生成动态库，Apple 目标默认 `.dylib`（安装名 `@rpath/<文件名>`），Linux 目标默认 `.so`（SONAME 为文件名，需要可用的 ELF 工具链；本机未验证）。至少应有一个 `export fn`；仅这些符号公开，未解决的符号在链接时报错，已有对象或库可用 `--link` 提供。Apple 链接器要求 `libSystem`；不链接 Moraine 自己的运行时。
- `header` 从同一份源码生成 C/C++ 可包含的函数声明。只声明 `export fn`，固定宽度 32/64 位有符号或无符号整数映射到 `stdint.h`，`ptr` 映射到 `void *`，`unit` 返回映射为 `void`。不支持窄整数、结构体、切片、C 可变参数或函数指针跨 ABI；头文件不能描述指针所有权和实际缓冲区类型，调用合同仍须查文档。
- 安全代码可用新增的 `i16/u16` 标量及对应数组/切片。 `widen_i32(x)` 从 `i16` 伸展至 `i32`，保留符号，先扩宽再取绝对值可以处理 `-32768`。
- `unsafe_view_i16(ptr, count: u32)` 在 `unsafe` 内构造不复制的只读 `[i16]`。它会对非空且空指针、奇地址或超过 65536 个元素显式陷阱；`ptr_aligned_i16(ptr)` 可先检查两字节对齐。**这些检查不能证明地址有效或实际分配足够**。调用方须拥有或合法借用至少 `count * 2` 可读字节，保证内存对齐、在整个调用过程中有效且不被并发修改。现有切片限制不变：不得保存、返回或再导出指针视图。
- 样例 `moraine_pcm_peak` 在调用上述 unsafe 原语前检查常见参数错误并返回 `-1`。零长度返回 0，不读取指针。有效输入返回 0–32768。无隐藏拷贝、堆分配、音频设备或线程。不能把任意地址是否真实可读交给它判断。

## 0.4：静态模块和确定性清理

- `import alias "lib/file.mor";` 指向导入者所在目录的静态相对路径，路径段只允许 ASCII 字母、数字、下划线和连字符。不可在路径中使用 `.`、`..`、绝对路径或符号链接。经根目录描述符逐段打开，不跟随符号链接，仅接受常规文件；未实现远程模块、包注册表、自动查找或环境变量搜索。入口文件所在目录是项目边界。上限 64 个源文件，单个最多 1 MiB，总计 4 MiB。
- `pub fn` 暴露为 `alias.function(...)`（仅 Moraine 语言可见，不是动态库符号）。同文件的普通 `fn` 和结构体私有；公开签名暂不跨模块暴露自定义结构体。模块不会转导自己的导入；未声明的函数不回退到其他模块查找。只允许入口文件声明 `export fn`；同名同类型的 `extern "C"` 声明可合并，不同签名报错。
- 缺失、循环、重复别名、同文件重复导入、越界路径或引用私有函数均有诊断；菱形依赖编译一次。诊断指向出错来源（含其文件路径）；同一入口会稳定遍历并发出 LLVM 模块，不必手工列出所有源文件。
- `defer name(args...);` 只登记已声明、返回 `unit` 的直接函数调用。参数当场从左到右求值并按值保留；清理调用本身推迟。正常离开块时，对本块已登记的调用后进先出；`return expr;` 先求返回值，再从内块到外块逆序清理。循环体每轮登记和清理；未执行的分支不登记。外部清理函数只能在 `unsafe` 内登记。
- 不做异常解栈。陷阱、进程退出、被终止或未返回的调用不会保证运行 `defer`。对原始 FFI 句柄，编译器不跟踪所有权、移动、手工提前关闭、重复登记或别名；调用者必须保证关闭之前句柄一直有效。对能报错的关闭函数，如需检查结果，应把策略写在返回 `unit` 的包装函数内，或显式关闭并自己处理返回值。

## 0.5：局部拥有型字节缓冲区

- `using x = alloc_u8(n);` 是显式堆请求。参数 `n` 为 `u32`，合法范围 1..1,048,576 字节。对合法请求，调用 libc `calloc(n, 1)`，按字节清零；零长度、超过上限或分配器返回空指针得到失败状态。失败状态 `buffer_ok(x)` 为假且 `len(x)` 为 0，不会调用 `free(NULL)`。失败无需异常处理，但读取失败缓冲区的任何索引均会陷阱。编译器不会自动申请其他堆内存。
- `x[index]` 可读写 `u8`，`index` 必须为 `u32`。读取与写入都在接触内存前检查边界；写入值也必须是 `u8`。这类所有者不是一般可传递类型：不能复制、从函数返回、作实参、放入数组/结构体，也不能转成传统切片或裸指针。可以传递从中读出的字节值，或用 0.6 的显式调用期借用。
- `using y = move x;` 移交原来那一块内存，不复制字节、不调用分配器。源名成为已移动，静态拒绝读、写、状态查询、释放或再次移动。`free x;` 消费一个仍有效的所有者，静态拒绝释放后使用或第二次释放。同一变量名不能在本块重新绑定。失败缓冲区也可移动或消费，但不释放任何实际内存。
- 内层块可以读写仍有效的外层缓冲区，但只允许在变量声明所在的**同一词法块**移交或提前释放。这是保守规则：不做路径合并、循环所有权迭代或“两个分支都释放”的推理。每轮循环内新声明的所有者在该轮到达块出口时独立清理。
- 正常离开块时仍拥有的成功分配会按登记的逆序释放，与 `defer` 共用清理顺序；移交把清理登记移到目标声明位置。提前 `return` 时先取返回值，再逐块清理。承诺限于程序正常返回、分配器遵守 libc 合同、且清理回调本身能返回。越界陷阱、异常终止、越出本语言的非局部跳转和破坏进程内存的任意 `unsafe` 行为不保证回收。
- 当前堆特性仅生成 64 位 x86/ARM 的 libc 调用；本版本真实运行验收是 macOS x86_64。要求无 libc 的裸机代码不要使用该特性。这不是完整 Rust 式借用、所有权或跨线程保证。

## 0.6：调用期借用与显式结果

- `borrow [u8]` 和 `borrow mut [u8]` 只能作为内部函数参数（含 `pub fn`，不进入 C ABI）。调用时写 `borrow x` 或 `borrow mut x`，必须与形参模式完全匹配。源必须是具名、未移动/释放的拥有型缓冲区，或已存在的借用形参。传递的是指针与元素个数，不复制字节，不为借用隐式堆分配。
- 只读借用可读索引与 `len`；可变借用也能原地写入。类型检查禁止从只读视图再借出可变视图，禁止写只读借用。拥有者仍负责释放；借用不能释放、移动、保存、返回、用于 `defer` 延后调用、转传统切片或暴露为裸指针。可将借用再借给同步内层调用；没有跨线程、闭包或异步生命周期。
- 实参从左到右求值；借用在自己的实参被求值时开始保留，持续至该次函数调用返回。一个源可同时有多个只读借用，但任何可变借用都必须独占，即使后续实参中的访问藏在嵌套调用里也会拒绝。较早求值的、已经返回的内层调用不再保留其借用。借用整块缓冲区，不做互不重叠子区间证明，也不做隐式缩短或模式转换。
- 借用视图继承所有者的长度。失败分配视为零长：可传给仅检查长度的函数，但索引仍会显式陷阱（不会解引用空指针）。应先用 `buffer_ok` 区分分配失败；越界陷阱不会自动转成错误，也不承诺清理。原始 C 指针、恶意原生库和非局部跳转仍在此保证之外。
- `outcome` 目前仅容纳一个 `i32`，但有独立的成功/错误标签：`ok(i32)` 和 `err(i32)`。`match value { ok(v) { ... } err(e) { ... } }` 必须写全两支，固定按此顺序；两个分支的有效载荷分别在各自块内绑定为不可变 `i32`。匹配源只求值一次。标签与数值符号无关，不允许把整数隐式视为结果。可按值存取、传递或返回 `outcome`，包括跨模块公有签名，但不能通过 C ABI。没有泛型、异常、自动早退或自动把系统错误转换为 `outcome`。
- `widen_i32` 现在也接受 `u8`，对其作零扩展；对原有 `i16` 仍作符号扩展。

## 0.7：项目文件和可选标准模块

- `moraine project check|build|run --project DIRECTORY` 读取 UTF-8 的 `moraine.json`。严格接受三个唯一键：整数 `version: 1`、`name`（1–63 位小写名，首位字母，后可含数字、下划线或连字符）、`entry`（项目内的相对 `.mor` 路径）。拒绝未知键、重复键、父目录路径、绝对路径、入口及输出符号链接和非普通 manifest。没有脚本钩子、网络依赖或自动安装。
- `check` 走编译前端并检查宿主入口，且不写构建产物；`build` 先在真实 `.moraine` 目录生成临时文件再原子更换目标；`run` 总是重新构建后执行，`--` 后参数原样交给程序，保持调用目录。仅 check/build 接受 `--target`。执行项目代码不是沙箱。
- 标准库导入名固定为 `std:core` 或 `std:io`。纯 core 包含 `is_byte(u64)` 和 `is_line_feed(u64)`，无宿主运行时。导入 io 后，`build` 才编译并链接 `stdlib/host.c`，由其系统 `main` 调用 `export fn moraine_main(argc: i32) -> i32`；不能同时自定义 C main 或用于 shared。直接 obj 只生成 Moraine 对象，宿主符号需另行链接。
- `arg_byte(index, offset)` 查询参数字节，越界返回 256，参数索引 1 起。 `open_file_arg(index)` 打开对应参数指定的可读普通文件，拒绝目录、FIFO 和设备，不等待管道数据。成功返回整数句柄，失败 -1；最多 4 个打开的文件。关闭后旧句柄不会指向复用同一槽位的新文件。
- `read_byte(handle)` 返回字节 0–255、256（EOF）或 257（错误）。`close(handle)` 返回 0 或 -1。`write_byte` / `write_u64` / `flush` 使用 1=stdout、2=stderr，成功 0，失败 -1；已关闭 stdout 管道会报告写出失败。正常进程退出仍会收尾打开的文件。该适配层是同步的，不提供可并发 API。
- `morstat` 对原始字节计数、仅统计 LF，校验和按 `u64` 加法回绕。C 层使用 libc 文件缓冲区；Moraine 统计只保存固定个数的计数器。文本常量和完整参数比较在示例中仍使用显式 unsafe C ABI。实际宿主验收 macOS x86_64；Linux x86_64 / 裸机 ARM64 实测纯 core ELF 对象，不等于对应二进制链接、运行或启动。

## 0.8：实时编辑器工具

- `moraine lsp` 使用带 `Content-Length` 的 UTF-8 JSON-RPC stdio。支持 initialize、shutdown、exit 与 didOpen、增量或全量 didChange、didClose。位置与编辑范围使用 UTF-16；过时版本被忽略。关闭文件后恢复读磁盘。stdout 仅协议帧。
- 只处理本地工作区内的 `.mor`；未提供工作区时用第一个打开文件的目录。未保存内存内容覆盖磁盘，支持未落盘的导入。模块读取锚定工作区目录、拒绝内部符号链接与外部源码；自带标准模块为只读固定例外。最多 64 个打开文档、单文档 1 MiB、单协议帧 4 MiB。
- 诊断用同一个词法、解析、模块、类型与所有权检查器，编到内存的 LLVM 文本即止，不启动 Clang、不链接、不执行代码、不联网。每个编译入口至多给出首个错误，多入口按真正出错文件合并去重；已打开文件的诊断附文档版本号。
- 补全、定义和悬浮用容错词法索引，支持本文件声明、作用域局部变量、私有/公开模块边界、基本类型与内置说明。`alias.` 尚未写完也能补全。暂不包含类型驱动字段补全、重命名、引用查询或格式化。同步请求可在未开始时取消，但不抢占正在进行的检查。
- TextMate 高亮配置独立于服务器。已实际验证子进程 LSP 协议与静态语法规则；未打开本机 IDE、安装扩展或测试该 IDE 的分词引擎。

## 0.9：显式项目测试、DWARF 与 Linux 构建

- manifest 版本仍为 1，新增可选 `tests`，最多 32 条。每案要求唯一 `name`、字符串数组 `args`、0–255 的 `exit`、UTF-8 `stdout`，可选 `stderr`（默认空）。没有脚本、命令或钩子。只有 `project test` 才执行这些案例：构建一次，从项目目录逐案直接启动同一个本机可执行文件，不用 shell，stdin 关闭。每案 5 秒，每条输出流至多 64 KiB，异常时终止测试子进程组。精确比较字节与退出码；不提供权限沙箱。
- `--debug` 用于 ir、obj、build、shared 和需要构建的 project 子命令。0.9 原始版本发出 DWARF 行表和函数符号；0.33 已补充标量参数、局部变量及词法作用域。不描述所有权状态或完整复合类型。Linux 在 ELF 中保留行表；Mac 由 dsymutil 生成独立 flat `.debug`，需要在调试器中加载。不是完整调试器或崩溃解栈实现。
- Linux 支持常规 Clang 路线；若显式设置 `MORAINE_LLVM_LIBRARY`，通过系统 libLLVM C API 解析、校验并生成 ELF 对象，用 `CC`（默认 cc）链接。库必须是你信任的本地绝对路径。GNU 链接限当前 Linux 主机目标；交叉 obj 依所选库支持。manifest 不能指定库或编译命令。LSP 不加载后端/链接器。
- `std:core` 无强制宿主；`std:io` 使用系统 libc。ARM64 裸机仍仅验证可重定位对象，未启动板卡或 QEMU。

## 0.10：明确的无 libc 目标

- `moraine bare build {multiboot-x86,linux-x86_64} ENTRY -o IMAGE [--negative]` 在 Linux 使用 GNU assembler/linker 和已配置的 LLVM 后端。源码必须只导出 `export fn moraine_entry(negative: u32) -> u32`；外部接口仅允许 `platform_write(ptr) -> unit` 与 `platform_char(u32) -> unit`。它禁止 `std:io` 与堆申请，不链接 CRT、libc、语言运行时或动态加载器。输出通过 ELF 检查后才原子移动到目标；不允许覆盖入口源。
- `multiboot-x86` 是 ELF32 i386 ET_EXEC 内核，不是 BIOS 扇区。链接脚本把只读/可执行和可写/不可执行加载段分离；Multiboot v1 头放在前 8 KiB 的对齐位置。加载器提供 32 位平坦段，汇编入口检查引导魔数、自设 16 KiB 栈、保留平坦段并进入 Moraine。使用 QEMU 兼容 PC COM1 的 16550A 轮询，写入 QEMU 测试退出端口后停机。没有线程、中断处理、磁盘、网络或操作系统服务。
- `linux-x86_64` 是 ELF64 静态用户态可执行程序。汇编 `_start` 调同一个 Moraine 入口，只用 Linux x86-64 的 write 和 exit 系统调用。它依赖 Linux 内核，不是裸机启动。
- `bare check` 检查 ELF 类型、架构、入口映射、不可写可执行限制、无解释器/动态节/未定义符号/剩余重定位；对内核还验证 Multiboot 魔数/flags/校验和、加载位置、零填充栈。检查结构不能证明在所有加载器或真实硬件上启动。
- `bare boot` 只使用已有的 QEMU x86 系统模拟器（允许显式指定已有固件目录），无图形、网卡或磁盘连接。需同时取得预期串口行和退出设备状态；超时、重启或只有日志无正确退出都算失败。QEMU 不是构建或检查阶段的强制依赖。范围、验证命令与参考资料见 [BOOT.md](BOOT.md)。

## 0.20：可移植 SDK 预览

SDK 容器格式1包含正规化的离线归档和逐项 SHA-256 内容清单，禁止链接、额外或越界路径。它不等于语言 ABI 版本，不自带宿主工具链，也不是签名。工具版本0.20预览，在1.0前不承诺接口长期稳定。全文档工作流见 [START.md](START.md)；[IDE.md](IDE.md) 约定可选 stdio LSP 接入，不会安装插件或打开窗口。

## 0.19：离线本地包与格式工具

- 包只由 `project` 命令加载：清单 `dependencies` 声明局部别名、`vendor/<name>` 子路径和精确 `major.minor.patch`；依赖方清单必须提供匹配 `package_version`。公开入口由 `pkg:alias` 解析，普通相对导入不得跨出当前包或绕进 vendor 目录。包图沿子目录递归，拒绝反向路径/链接/重复路径，不做跨包全局版本求解。
- `project lock` 先静态校验，再显式写入可移植 `moraine.lock`：相对路径、规范化清单、项目及传递包的 .mor 内容和依赖哈希。验证模式下还复核编译实际读入的源码字节。它不是代码签名或供应链信任来源；改动要由人审核，再显式重锁。无下载、registry 或 hooks。
- `project init` 只写新建或空的普通目录；`fmt` 经词法、语法和 token 回读校验，保留注释与字符串字面量，使用确定性布局。格式器不读取模块图或执行代码。`fmt --check` 发现差异返回1、不写文件；显式格式写入在同目录原子替换普通源文件。

## 0.18：能力配置和显式整数转换

- `check/ir/obj --profile hosted|core|kernel|user` 执行能力检查；没有显式配置的旧 CLI 行为保留。core、kernel、user 不可导入 `std:io` 或使用堆；core 没有 extern；kernel/user 只接受各自列出的精确 ABI。kernel/user 目标固定 i386 ELF，编译器不能用普通宿主链接步骤生成它们。实际 kernel/.morapp 构建复用同一 ABI 检查。
- `widen_u64(u32)` 零扩展；`narrow_u32(u64)` 超过 `4294967295` 时陷阱，绝不会静默截断；类型不匹配有编译期诊断。普通正常错误应使用窄 `outcome` 或明确平台返回码，不把陷阱当作可捕获异常。修复 `i16/u16` 字面量和定长数组类型解析。
- `std:stats` 的字节判定、字节数、单字节 LF 计数、加法校验和可用在全部配置。简单和按 2^32 取模，不是密码学摘要。SDK 清单版本1只列出目标入口，无依赖、脚本或 hooks。

## 0.17：MFS1 和用户 ABI v2

MFS1 由实际 Multiboot 单模块加载，最大 65536 字节。小端文件头四项为魔数 MFS1、版本1、记录数（最多16）、表字节数（记录数 × 48）。记录包含 32 字节的零结尾、零填充名字，随后 kind、相对文件偏移、长度和零保留位；kind 1 是 MAPP，2 是至多4096字节的只读文件。只接受小写 ASCII 平面文件名，记录全局唯一，顺序区间必须完整、连续且无重叠；启动归档内容从不被写回。

`run APP FILE` 从同一归档取出一个应用和一个只读 argv 文件。应用在 ABI v2 激活时可调用：4 写一个 stdout 字节；5 查该文件大小；6 按偏移读文件字节；7 查 argv 长度；8 按偏移读 argv 字节。所有参数/结果都是 u32；非法索引、无效参数或不可打印控制字节返回 `0xffffffff`，没有用户指针。5/7 参数必须为零；每次执行 stdout 最多4096字节，允许可打印 ASCII、换行、制表符。单独的旧 MAPP 启动保持 ABI v1。

## 0.16：外部用户程序格式

内核仅接受单个加载器保留并经检查的 Multiboot v1 模块，使用 `.morapp` ABI v1 的三个 little-endian u32（`0x5050414d`、1、实际有效负载长度）及 1–4096 字节尾部载荷。固定虚拟入口 `0x40000000`，单段用户只读，不接受用户自选段地址、ELF 运行时重定位或导入。系统调用 0（参数0）查询 ABI 版本1。用户执行超时、#PF、#GP 和 #UD 可退出至内核，释放前恢复地址空间；不承诺任意机器码或完整隔离。

## 0.15：i386 用户态示例

- 示例内核单独编译固定 `examples/kernel-console/user.mor` 到本机机器码，与小入口/调用桩链接成不超过一页的载荷。读取页表并进入 CPL3 的汇编保留 ring0 返回点；GDT 提供 DPL3 代码与数据段，TSS 固定独立 16 KiB 内核陷阱栈，IOPL=0 且无 I/O 位图。
- 用户代码从 `0x40000000` 开始、用户可读不可写；`0x40001000` 未呈现，`0x40002000..0x40003000` 是用户可写栈。共享低地址内核映射 U/S=0。CPL3 的 `int 0x80` 使用 EAX 传号、EBX 传整数、EAX 收结果。无用户指针或复制猜测。
- `1` 读取 tick（参数须 0）；`2` 单次报告不超过 65535 的整数；`3` 退出（码 0–255）；无效请求返回 `0xffffffff`。汇编验证用户 CS/SS、EIP、ESP 与 IOPL，Moraine 决定请求可否接受。IRQ0 可在用户态进入 TSS 栈、计数和应答，不切入旧 ring0 工作任务。
- 用户读内核页的 #PF 和用户执行 CLI 的 #GP 记录 CPU 状态并放弃用户帧，安全返回控制台。恢复原 CR0/CR3 后按代际回收所有临时页。单个固定任务、无外部 ELF/任意二进制、无系统调用指针，未实现通用信号、进程调度、NX 或 SMP。

## 0.14：裸机示例的真实分页

- 不是语言层新内存模型。单核 ring0 的 i386 目标用 32 位非 PAE 二级页表和 4 KiB 页，检查启动时未开启分页/PAE。动态分配两页目录、各自高地址探针表、各自数据页，以及所需的共享内核恒等映射页表；上界 12 页。
- 两个地址空间的页目录/高地址映射互异。共享 U/S=0 恒等映射保护内核引导入口及代码只读、数据/IDT/栈与管理的物理页池可读写。引导信息解析在开启分页前完成；无需在实验地址空间访问或映射额外 BIOS/设备区。
- 汇编写 CR3、设置 CR0.PG/WP；当前页表被修改时对该虚拟地址 `invlpg`。#PF 处理器只恢复一条预先登记且 EIP、CR2 和错误码全部相符的探针指令；其余错误报告真实 CR2/错误码并停止。正常路径完整恢复控制寄存器后再释放旧映射页；分配不完则未开启分页，按原代际回滚已获得的页。
- 当前地址空间仅给受信 ring0 自测，不能隔离共享内核，也不配进程/UI/用户态；32 位非 PAE 无 NX。未实现按需分页、COW、SMP TLB shootdown 或实体硬件启动。

## 0.13：示例内核的抢占式任务

- 不是新的语言并发语义。i386 单核 ring0 裸机示例有一个串口上下文和两个固定测试任务。PIT IRQ0 用平坦段、当前任务 IRQ 栈、完整通用寄存器保存和 `iret`；发送主 PIC EOI 后，在 IF 保持关闭时调用 Moraine 轮转策略。
- `moraine_schedule(now, irq) -> u32` 决定下一个就绪任务槽。线程入睡时记录 tick 截止值，使用无符号半区间比较处理回绕；睡眠和退出设置状态与软件中断切换时禁止 IRQ 介入。睡眠/退出使用独立的 ring0 软件向量 0x30，不发送 PIC EOI，也不算 IRQ0 抢占。
- 两个工作线程各有一个从物理池申请的独立对齐 4 KiB 栈页，借引导 ABI 制造初始 iret 帧；检查栈底标记和已保留栈指针的界限。栈检查不是硬件 guard page。不分配第二个栈则回收第一个，不发布任何任务。回到串口线程、切断调度后才回收并立即验清零/复用。
- 只验证整数上下文和受信任的固定小任务；不保存 FPU/SIMD、独立段/地址空间或用户特权级，不是通用线程 API 或同步原语。

## 0.12：裸机示例的物理页管理

- 这是 `kernel-x86` 示例和窄平台 ABI 扩展，不是新的语言级内存模型；托管 `using`、借用和 `outcome` 语义不变。
- 按 Multiboot v1 的显式记录长度读取整个 BIOS 内存表；检查记录截断、64 位加法溢出、区间重叠、未知引导信息标志与引导引用范围。只从已验证 type 1 可用内存中选择一段；坏表不发布页池。保守保留直到最后一个已支持引导对象结束的所有低地址，包括 1 MiB 以下 BIOS 空间、ELF 内核数据/栈/IDT、引导描述/映射、命令行、加载器名、模块描述/内容/命令行。
- 4 KiB 页单池低于 1 GiB，最多 4096 页；已报告的固件可用总 MiB 不等于该池大小。每页静态代际标记不回绕，失效则退休而非重新认可旧句柄；释放和再分配都清零。按地址、页对齐、池边界、活动代际检查回收，对读写另外检查页内偏移和 4 字节字对齐。
- 无分页/虚拟地址或通用分配接口；固件传来的物理地址仍属于受信引导契约。单核同步命令持有分配器，不在 IRQ 里分配，也不支持 SMP。

## 0.11：最小 i386 内核与串口互操作

- `kernel-x86` 仍是链接后的 Multiboot v1 ELF32、无 libc 或动态加载；沿用 `bare build/check`，独立于 0.10 兼容目标。其固定 ABI 附加 `moraine_trap(u32) -> unit`、`moraine_panic(u32) -> unit`，以及端口读取、空闲、tick 和内存区域等窄平台函数。
- 链接检查在原有头、入口、段、栈、无动态/重定位/未定义的基础上，检查 2048 字节 IDT 与对齐计数位于写入的零填充映射。打印的是实际链接区间，不说明已经有分页或 RAM 管理。
- 只启用传统 PIC IRQ0，经 PIT 约 100 Hz。IRQ0 在汇编里保存必要寄存器、加计数、发 EOI 后 `iret`；命令与报告用 Moraine。INT3 返回；UD2 和其他未接管的异常停止，不尝试跳未知指令。
- `bare console` 为无图形 QEMU 串口会话，`--test` 与 `--test --panic` 会实际写输入并验证串口和退出码；正常测试要求停止发送命令一段时间后 tick 上升。ANSI/网络/磁盘无依赖。限制和设备规范见 [KERNEL.md](KERNEL.md)。

## 写法示例

```text
export fn accumulate(limit: u32) -> u32 {
    var index: u32 = 0u32;
    var sum: u32 = 0u32;
    while index < limit {
        sum = sum + index;
        index = index + 1u32;
    }
    return sum;
}
```

## 下一步建议

1. 扩展数组元素、显式整数转换和错误枚举；设计可测试的布局标注、对齐与字段偏移语义，再开放 C ABI 聚合。
2. 在块内所有权之上进一步验证跨函数转移、受限借用与分支合并；独立设计类型化文件句柄，避免原始 FFI 手工关资源。
3. 加模块的版本与可独立构建的 `core`。用真正链接的裸机入口、链接脚本和模拟器启动验收，再称为能跑固件。随后再考虑包管理、调试信息和自举。

暂不承诺与 Rust 等价的内存安全、稳定 ABI、并发语义、优化质量或生产使用。

## 0.21：宿主命令行文件工具

`std:io` 提供安全的字面量输出：`io.print("文本")`、`io.println("文本")`、`io.eprintln("文本")`、`io.write_text(stream, "文本")`。UTF-8 字面量支持转义，不支持嵌入 NUL；不会暴露指针，不是可变字符串或格式化系统。输出返回 0 或 -1；缓冲写成功不代表设备已接受，必要时调用 `io.flush(1)` / `io.flush(2)`。命令行参数从 1 开始，`argc` 包含可执行文件，`io.arg_is(1, "--help")` 只比较完整参数，`io.has_arg(argc, 1)` 检查位置。

`io.open_file_arg(i)` 打开参数对应的普通文件读取、`io.create_file_arg(i)` 创建新文件供写入（0600 上限，绝不覆盖任何已存在路径，包括符号链接）；失败都返回 -1。文件句柄区分读写，失效句柄不可再使用；最多同时打开四个。读取返回 0–255 字节、EOF 或错误，用 `io.is_eof` / `io.is_error` 区分；`io.write_file_byte` 和 `io.close` 返回 0 或 -1。写入错误可能残留部分输出；调用者应处理并检查 close。不是原子保存，也不是路径沙箱。core/kernel/user 不提供宿主 API。

## 0.22：行和字节文本

- `std:text` 接收受借用规则限制的 `borrow [u8]`，不复制、不分配、不返回视图或裸指针。下标和长度以字节计，半开区间 `[start, end)`。匹配大小写敏感、逐字节；UTF-8 字符可以按原样匹配，但不进行 Unicode 正规化、忽略大小写或字素分割。
- `ascii_space`、`skip_space`、`trim_end` 只认 ASCII 空格和 09–0D。非法范围分别从 `skip_space` 返回 end、从 `trim_end` 返回 start；`find_byte` 未找到或范围非法返回 end。 `equals_at` 和 `contains` 对超出任一视图的请求返回 false；有效范围内空搜索词是匹配。
- `parse_i32(bytes, start, end)` 解析 ASCII 十进制整数，允许两边 ASCII 空白及一个正负号，不接受小数、指数或内嵌空白。返回 `outcome`：成功 `ok(i32)`，格式或范围错误 `err(1)`，数值越界 `err(2)`。 `narrow_u8(u32)` 大于 255 时陷阱，与别的受检窄化操作一致。
- 宿主 `std:io`：`read_line(file, borrow mut buffer)` 和 `read_arg(argc, index, borrow mut buffer)` 返回有效字节长度或独立状态（`line_end()`、`input_error()`、`too_long()`）。`read_line` 丢弃 LF、保留 CR，支持空行和没有换行的末行；缓冲容不下时继续读到该行末尾，并返回超长，不可把截断前缀当完整行。 `read_arg` 里空字符串和值不存在不同；错误缓冲内容不可用。范围由提供的缓冲区决定。 `write_i32` 和 `write_u64` 以十进制写流并返回 0/-1。
- `std:text` 可被 core/kernel/user 导入，不引入宿主 ABI。当前在这些目标上没有 hosted owned buffer 构造，不能把它当成完整裸机通用字符串库。日志与配置工具是 hosted 应用。

## 0.23：只读目录 API

- 仅宿主可导入 `std:fs`。 `open_arg(index)` 用命令行指定根目录，`next(handle)` 返回 1（有条目）、0（结束）或负错误；跳过 `.`、`..`，不按字母排序。每个条目属于当前句柄的一次观察，下一次 `next` 会使旧条目信息失效。
- `kind(handle)` 区分普通文件、目录、符号链接、其他（1/2/3/4），`is_file` 等可判断。 `file_size(handle)` 返回最近观察的普通文件字节数；非普通文件、无条目或无效句柄返回 `unknown_size()`。 `read_name(handle, borrow mut buffer)` 复制 basename 原始字节而非 C 指针，返回长度或 `invalid_name()` / `name_too_long()`，不添加 NUL，不要求 UTF-8。
- `open_child(handle)` 仅尝试打开当前的真实目录条目，`close(handle)` 关闭一个目录。24 个同时打开的槽；重新打开后旧句柄不再有效。错误：-1 I/O，-2 无效参数/句柄，-3 容量，-4 已观察条目变更，-5 权限，-6 不存在/不可作为根目录。临时文件名、路径和资源是否可用仍依赖文件系统。
- 根目录的每个分量和递归子目录均使用 `openat` + `O_NOFOLLOW`（根锚点从当前目录或 `/` 打开）；根路径拒绝 `..`。元数据用 `fstatat` 不跟随链接；子目录描述符与先前的设备、inode 和类型比对。不会调用写盘、删除或文件内容读取。该机制不是文件系统快照或进程沙箱：已经打开后被移动的目录依然代表原描述符，挂载点也是可见目录，其他进程可并行更改树。

## 0.24：仅本机 IPv4 的宿主 TCP

- `std:net` 仅可在 hosted 程序导入，无法指定主机名、外部 IP、公网或任意接口；`listen(port)` 和 `connect(port, before)` 的地址固定为 `127.0.0.1`，监听可用端口 0 让系统挑选，由 `local_port(listener)` 返回实际端口。
- 监听和连接均用不透明的整数令牌表示，有限 8 槽，句柄代际防止误用旧令牌。 `accept(listener, before)` 单独返回连接，分别 `close`；传错种类或关闭后复用是错误，程序按请求清理其未关闭槽。这不是编译期线性资源类型，应用负责调用关闭。
- `deadline(milliseconds)` 返回基于单调时钟的同一绝对期限，允许 1–30000 毫秒，不合法返回 0。网络调用必须收到有效期限；可跨多次调用复用，避免慢速数据持续刷新超时。状态 -1 I/O、-2 参数或句柄无效、-3 容量限制、-4 已超时。`read_byte` 返回 0–255 字节、256 EOF、257 I/O、258 超时或 259 参数无效；内部每个连接有 1024 字节读缓冲。
- `write_byte` 支持 0–255，`write_text` 支持最多 4096 个 UTF-8 字节的静态字面量，不含 NUL；应用不接触原始指针。写入处理短写和 SIGPIPE，0 表示整个请求已交给系统；错误返回时可能已有前缀发出，不重试整个消息。当前未提供 DNS、IPv6、TLS、任意地址或安全的高吞吐批量二进制写入接口。

### 候选扩展：多连接可读就绪

- `std:net.wait_readable(tokens: borrow [i32], before: u64) -> i32` 接受 1–8 个互不重复的有效监听/流令牌、同一个绝对期限。正值 1–255 是按输入索引编码的就绪位集合，`is_readable(mask, index)` 查询第 0–7 位；-1 I/O、-2 无效参数或句柄（包括重复、空集合、超过 8、关闭后旧令牌）、-4 超时。
- 就绪包括内读缓冲、监听队列、收到数据、EOF 与连接错误；不取走数据/连接，不保证下一次 I/O 成功。调用者仍须调用 `accept` 或 `read_byte` 判断具体结果，并处理期限与关闭。保持 IPv4 loopback、现有 8 槽及能力声明；不提供线程并行、完整异步调度、写就绪或公网监听。

## 0.25：宿主最小 HTTP 组件

`std:http.request` 验证一条无体 GET，返回借用缓冲中的有效字节数或负 HTTP 状态；请求头最多 2048 字节，不支持 Content-Length、Transfer-Encoding 和 keep-alive。`path_is` 在成功验证后进行原样路径匹配，不做 URL 解码。`write_json_string` 支持至多 256 字节 ASCII，转义引号、反斜杠和控制字符；不做通用 JSON 序列化，不接收非 ASCII。示例按单个连接处理，响应后关闭；没有并发、TLS 或公网支持。

### 候选扩展：非阻塞单字节读取与增量 HTTP 请求头

- `std:net.try_read_byte(socket)` 单次调用不等待；先消费 1024 字节内部缓冲，再尝试非阻塞 recv。0–255 为数据、256 EOF、257 I/O、259 无效/关闭令牌，260 为当前无数据或系统调用中断（`net.would_block`）；不把无数据当 EOF。仍受 net.loopback 能力及 8 槽限制；调用者通过 `wait_readable` 与固定绝对期限控制事件循环，不应忙轮询。
- `std:http.header_byte(buffer: borrow mut [u8], used: u32, byte: u8) -> i32` 一次追加一个字节；调用者为每条连接从 used=0 维护独立缓冲和计数；0 尚未完成（下次 used+1），1 完整且符合原 GET 请求头约束（实际长度 used+1），-400/-405/-431 终止。越界不写，最多 2048 字节，恰好 2048 字节合法头可成功；终止后不得继续追加。阻塞 `request` 和原 JSON POST 仍使用同一验证实现，接口和状态不变。只为 GET 头部增量处理，不提供增量正文、传输编码、公网、写就绪或完整 async/await。

### 候选扩展：增量 JSON 请求正文

- `std:http.json_header_byte(buffer,used,byte)` 与 GET 增量接口同契约，允许 POST 请求行；返回 1 后必须调用 `json_body_size(header,size)` 校验精确完整头、local Host、严格 framing 与媒体类型。该查询可独立调用，先验证边界与完整请求头，不接受伪造/截断长度；0 = GET，正值 1–8192 = POST 正文长度，负值 = HTTP 错误。
- `json_body_byte(body,used,expected,byte)` 在已验证 Content-Length 下按字节追加；0 未完、1 完成且严格 JSON/UTF-8 验证通过；-413 超量/空间不足，-400 无效长度、越界或无效正文。每个连接单独借用缓冲和递增计数；参数无效时不写、正文末尾验证失败后不得使用缓冲。调用者保持同一绝对期限并在 EOF/超时或错误时终止连接。阻塞 `request_json` 共享这套校验，不改变错误状态。禁止分块编码、Origin、非本机 Host、压缩、Expect、pipeline；目前不提供增量响应、公网监听或通用异步运行时。

### 候选扩展：统一读写就绪、有界部分写与预构建响应

- `std:net.wait_io(tokens:borrow [i32],reads:u32,writes:u32,before:u64)->i32` 一次等待最多8个唯一有效令牌的指定方向。低8位读取/接收兴趣、高8位输出就绪仅出现在返回值；输入 reads/writes 各自按 token 索引取位，二者并集必须恰好覆盖输入列表，禁止对监听令牌请求写、重复或超范围位。结果1–65535，`io_readable(mask,index)`、`io_writable(mask,index)` 分别读取低/高8位；-1 I/O、-2参数、-4期限。缓冲可读优先，EOF/HUP/ERR只通知已请求方向，实际读写仍需检查结果；不消费数据或连接。原 `wait_readable` 语义不变。
- `net.try_write_some(socket,borrow bytes,offset,count)` 只发送 1–64 字节合法前缀，无等待、无全局暂存或裸指针。正值为系统实际接受的部分字节数、0为需稍后重试（EAGAIN/EINTR）、-1 I/O、-2参数/错误令牌。不得重发已接受的前缀、不得误认0为发送完成；调用者遵循绝对期限和有限预算，通过 wait_io 决定重试及关闭。只允许本机 IPv4、8槽和既有 net.loopback 能力。此为原型有界块接口，不宣称高吞吐或生产网络。
- `http.prepare_json_response(status,borrow body,size)->outcome<string_utf8,u8>` 在内存中生成 200/201 响应的完整精确字节，包括安全头和 Content-Length、最大8192字节合法 JSON；成功才获得拥有型字符串，错误1为无效状态/范围/JSON、2为容量/分配。需要堆能力而非网络权限，不发送数据；调用者可对拥有型响应借用并使用 try_write_some 逐步发送。旧阻塞响应 API 不变。

## 0.26：能力声明

项目的可选 capabilities 是唯一已知字符串列表：stdout、stderr、args、file.read、file.write、fs.directory、net.loopback、heap、ffi、unsafe。若声明存在，实际编译使用的已解析项目源码必须满足根声明；导入的用户函数体全部审计，受信标准库只沿调用分析。外部函数声明即要求 ffi（即使未调用）；用户 unsafe 块要求 unsafe；using 保守要求 heap。根清单及实际依赖源经原有锁哈希覆盖。未声明为迁移兼容状态，不代表无权限；能力审计不是 OS 隔离。

## 0.27：UTF-8 标量

纯 std:utf8 在有界借用缓冲上提供 width、decode、count、byte_offset、encode。严格拒绝过长编码、代理码点、超 U+10FFFF、孤立 continuation 与截断；width 返回 0 表示非法或越界；decode/count 返回 outcome；byte_offset 验证全前缀再返回标量边界，失败返回 invalid_offset()。encode 写入 UTF-8 标量并返回 1–4 字节，非法或空间不足返回 0，失败不修改缓冲。U+0000 合法。当前非可增长字符串、非字素分割或正规化；HTTP JSON helper 仍仅 ASCII。

## 0.28：owned vec_u8

`using v = vec_u8();` 创建空集合，容量按需增长，最大 1048576 字节。vec_push(v,u8) 与 vec_reserve(v,u32) 返回 bool，失败不修改逻辑内容或容量；vec_pop(v) 返回 outcome（字节转 i32，空时 err(1)），vec_clear(v) 清空逻辑长度但保留容量；vec_capacity(v)、len(v)、索引、move/free 与同步 borrow 使用现有所有权规则。索引越界陷阱；容量不得用于读取未初始化数据。仅宿主 64 位可执行文件，本版不支持泛型、跨函数所有权传递、裸机或 shared/object vector 链接。能力审计要求 heap。

## 0.29：单整数类型参数

fn f<T>(x:T)->T 声明单参数泛型；f::<u32>(...) 和 alias.f::<i64>(...) 显式调用。T 只能取八种固定宽度整数，签名限整数、bool、unit 与 T，且必须使用 T；不支持推断、traits、泛型结构或容器、泛型 C ABI。编译器确定性展开所有八个实例并逐一检查，不等待首次调用，因此任何一个实例不合法即拒绝定义；最多 32 个泛型声明/模块、512 个实例/图。泛型体可用同一 T 调用其他受限泛型；不存在递归类型膨胀，普通运行时递归仍需调用者保证终止。能力审计包括全部展开的用户函数。

## 0.30：有界 JSON 解析

纯 std:json 直接在借用 UTF-8 字节缓冲解析对象、数组、字符串、数字、布尔和 null；validate 要求完整文档、最多 65536 字节、递归深度参数不超过 32。仅 JSON 允许的四类空白，严格十进制词法、完整转义与 UTF-16 surrogate pair，拒绝非法 UTF-8、尾随垃圾和未转义控制字符。数字保留文本 span，不转为浮点；integer 查询仅返回有符号 i32，无小数/指数，溢出拒绝。

member 在已验证对象中匹配 ASCII 查询键（含键的 Unicode 转义等价），返回值起点或 absent()/duplicate()/invalid()；JSON 文档的其他重复键语法上允许，查询指定键重复即失败，绝不默认末值覆盖。value_end 提供结束偏移；boolean 返回 outcome 中 0/1；array_count 统计直接成员数量。decode_string 写入调用方借用缓冲，返回字节数或 invalid()，空间不足可能写入部分数据，错误时不使用输出。不是通用 DOM、任意 Unicode 键查询、浮点转换或完整序列化器；现有 HTTP JSON 输出 helper 不变。

## 0.31：标量 typed outcome

outcome<S,E> 的 S/E 只能是固定宽度整数、bool 或整数泛型 T。显式 ok::<S,E>(payload) 与 err::<S,E>(payload) 不做推断；payload 类型必须精确匹配。内部 ABI 为 LLVM {i1, S, E}，非活动分支字段明确初始化为零；旧 outcome 仍为 {i1,i32}。内部函数可传递、返回、存入普通局部绑定，match 必须包含 ok/err 两分支并用对应 payload 类型。当前不支持 C ABI 聚合、owned/borrow payload、嵌套 outcome、错误传播缩写或任意代数类型。泛型实例与分支均保守纳入能力审计。IDE payload hover 暂不推导每个分支类型，但实际编译诊断检查类型。

## 0.32：结构化双任务

parallel2(worker,a,b) 接受可见的普通命名函数 fn(u32)->u32 和两个按值 u32；通过真实宿主 pthread 创建各自任务并 join，结果为 outcome<u64,u8>（低32位第一个、高32位第二个；task_first/task_second 提取）；线程创建失败 err(1/2)，部分成功启动时 join 已启动线程，无法安全 join 的异常 OS 失败终止进程。输入由调用者保证任务终止；无取消或截止期限。

编译期沿实际解析的 worker 调用图检查：不允许递归、unsafe、extern、using/free/defer、borrow、嵌套 parallel2、非纯操作和非标量 helper 参数/结果。局部栈计算可以用纯整数/标量 outcome 等机制；不能分享用户可变对象。仅支持 64 位宿主可执行文件；core/kernel/user 与 obj/shared 禁止。项目能力新增 task.parallel。同名函数跨模块和普通 worker 内调用整数泛型均按已解析实例检查。这不是整个语言的并发安全证明。

## 0.33：原生源码级调试

- `--debug` 生成 DWARF4 FullDebug，包含源文件、函数、整数/布尔参数和局部变量、词法区块与实际栈存储。普通构建不包含这些调试记录。复合类型的调试描述仍不完整，优化后的变量位置、所有权状态、表达式求值、DAP 不属于本版承诺。
- macOS 以 `target symbols add /path/program.debug` 显式加载平面符号文件；Linux ELF 内嵌调试信息。辅助符号需与本次构建匹配，源文件需保留。

## 0.34：拥有型 32 位整数向量

- `using v = vec_i32();` 或 `vec_u32()` 创建空拥有向量，`vec_u8()` 保持旧接口。`vec_push(v, value)` 要求元素类型完全匹配；`v[index]` 和赋值同样检查类型和下标。`len`、`vec_capacity`、`vec_reserve` 的单位是元素，不是字节；统一总容量上限 1 MiB，32 位向量最多 262144 个元素。失败保留原指针、长度、容量和内容。
- `vec_pop` 对 32 位向量返回 `outcome<i32,u8>` 或 `outcome<u32,u8>`，空时错误 1；对 u8 保留旧 `outcome` 布局。所有整数位模式都可存储，包括 i32 最小值、u32 最大值，无 sentinel 冲突。`vec_clear` 清长度不释放容量。
- `borrow [i32]`、`borrow mut [i32]` 及对应 u32 支持同步只读/独占借用与再借用。禁止跨元素类型借用、逃逸、别名冲突、释放／移动后访问。堆能力审计不变，64 位 hosted executable only；尚无任意泛型集合、结构体集合或借用跨线程。

## 0.35：拥有型 UTF-8 字符串

- `using s = string_utf8();` 创建空 UTF-8 拥有对象，按字节计最大 1 MiB，惰性增长。`str_append(s, "文字")` 或 `str_append(s, borrow bytes, byte_count)` 验证完整 UTF-8 后追加；越界、非法编码、容量或分配失败均返回 false 且内容、长度及容量保持原样。所有合法 Unicode scalar（含 U+0000）可存储，NUL 不终止；UTF-8 字节不可任意修改。
- `str_append_slice(dest, borrow src, scalar_start, scalar_count)` 验证完整源、选择 Unicode scalar 区间并追加。源须通过只读 u8 借用；空区间允许但起点必须有效。源与目标不可别名。返回 false 不改变目标。不是 grapheme cluster、normalize、casefold、富文本或任意编码转换。
- `len(s)` 是 UTF-8 字节数，`str_scalars(s)` 是 Unicode scalar 数量，`str_clear(s)` 清空而保留容量。只读字节索引和 `borrow [u8]` 供现有 I/O 读取；禁止 mutable byte borrow、索引写入、所有 `vec_*` 操作。move/free/作用域清理和 heap capability 保持原规则；64 位 hosted executable only。
- 小型 `stdlib/vector.c` 边界实现 UTF-8 验证和事务拷贝，编译器保证非别名和长度契约（显式 unsafe/FFI 不在安全保证内）。纯 `std:utf8` 的 freestanding 能力不变。

## 0.36：拥有型整数键值集合

- `using counts = map_u32_u32();` 创建空拥有 map。键和值严格 `u32`；0 和 4294967295 均有效，无特殊值占用。`map_put(map,key,value)` 插入或替换并返回 bool，失败不变；`map_get` 返回 `outcome<u32,u8>`，`map_remove` 返回被移除值的同类型结果，缺失错误 1（区别于存在而值为 0）。`len` 为键值条目个数，`map_clear` 清空保留容量。
- 原生实现采用确定性整数哈希、开放寻址、有界线性探测，碰撞比较完整键，删除 tombstone 保留其他探测链；插入重用 tombstone，必要时同容量压缩。按需分配，最大 65536 slots、32768 live entries，负载≤50%，单表槽位 786432 bytes（不含分配器额外空间），增长/压缩瞬时同时持有两表。新表构建成功才替换旧表，分配失败不改变旧描述符或内容；已有键替换不分配。恶劣碰撞仍可降低性能，非抗攻击哈希。
- map 本身不提供遍历顺序、任意 key/value 类型、任意泛型、跨函数借用或索引。禁止将 map 当成字节向量／字符串或用 `borrow` 访问；使用 map API，move/free/作用域清理及 `heap` 能力与原集合一致。64 位 hosted executable only，非共享并行。

## 0.37：拥有型 UTF-8 文本键值集合

- `using tags = map_utf8_u32();` 创建空文本键 map；`map_put(tags,"中文",1u32)` 或 `map_put(tags,borrow source,byte_count,1u32)` 复制合法 UTF-8 的指定前缀，源清空、移动或销毁后键独立存在。`map_get`、`map_remove` 用相同键语法，返回 `outcome<u32,u8>`；缺失错误1，非法 UTF-8／借用范围／键长度错误2。超长或非法字面量在编译期诊断；运行时 `map_put` 失败为 false，不改原表。`len` 为条目数，`map_clear` 释放键、保留槽表。值0、最大u32均有效。
- 比较精确 UTF-8 字节，不自动 Unicode normalization、case folding、分词。空键与 U+0000 均有效，键最长4096字节、总键载荷1 MiB、最多8192 live entries、16384 slots（单表约384 KiB；增长/压缩瞬间持有两表，不重复分配旧键；分配器额外开销不计）。确定性开放寻址、完整字节比较碰撞、tombstone 重用/压缩。新增键复制与新表构建均成功后才插入；失败释放暂存键，旧内容和描述符不变。已有键更新不分配。
- 所有 map 键仅存储为内部拥有内容，禁止借用 map、索引、返回内部引用、跨线程共享。`using` 许可证 `heap`，move/free/作用域清理按先前规则，析构释放独立键及槽表。仅64位 hosted executable；不提供任意泛型、任意键值对象、map迭代顺序保证，也不是抵抗恶意哈希的服务。

## 0.38：名义类型枚举与穷尽分支

- `enum State { Idle, Running, Done }` 定义无载荷枚举，1–256个唯一变体。`State::Idle` 构造值；类型名区别于整数以及其他同名变体的枚举。支持 let/var、赋值、同类型 `==`/`!=`、内部函数参数/返回及私有结构字段，不支持算术、任意整数转换、数组元素、泛型参数或 typed outcome payload 中的 enum，不跨 C ABI。
- `pub enum` 可被 import 的模块访问，如 `machine.State` 和 `machine.State::Idle`；私有 enum 不可跨模块访问或由 public 函数签名泄露。编译器每个具体类型有独立名义标识，内部 LLVM i32 编号源于声明顺序但不承诺外部序列化或 ABI。
- `match state { State::Idle {...} State::Running {...} State::Done {...} }` 必须精确覆盖所有变体。不存在默认通配符，重复、未知和不同类型 pattern 均拒绝；LLVM switch 有不可达非法 tag trap 防御。分支仍遵守局部清理、return 路径与能力审计。legacy `match outcome { ok(value)... err(reason)... }` 不变。
- LSP 提供 enum/variant 的 completion、hover、definition 和真实编译器诊断。DWARF 未提供 enum symbolic variable view。0.38 原版无携带数据的变体；0.39 已支持单 scalar 载荷与局部绑定（见下）。

## 0.39：携带标量数据的枚举变体

- `enum Command { Add(i32), Enable(bool), Reset }` 允许各变体有零或一个固定宽度整数/布尔 payload；`Command::Add(7)` 和 `Command::Enable(true)` 构造，`Command::Reset` 无实参且不加括号。严格匹配 payload 类型/个数。名义类型、跨模块 `pub enum` 和限定名、内部传参/返回/结构字段沿用 0.38。无载荷 enum 旧 i32 表示不变。
- `match command { Command::Add(amount) {...} Command::Enable(flag) {...} Command::Reset {...} }` 穷尽且不得重复。载荷变体必须绑定一个局部不可变标识符；无载荷不得绑定。绑定仅对应分支可见。内部表示 `{ i32 tag, i64 bits }`，每次构造两字段均明确设置，空变体 payload 为0；有载荷整数/布尔按位扩至64位，选中分支才读取并截回原固定宽度类型。相同 enum `==`/`!=` 比较 tag 和规范化 bits。无外部 ABI 或序列化承诺，LLVM 布局自然对齐，填充字节不暴露。
- 不支持多个 payload、owned/borrowed/指针、递归或泛型载荷、数组/泛型容器中的 enum、enum 转整数和 C ABI。LSP 支持载荷签名 hover、variant/binder F12 和真实类型诊断，DWARF aggregate 变量视图不在本版。既有 typed outcome 不变。

## 0.40：仿射拥有记录与析构

- `owned struct Workspace { input: alloc_u8, text: string_utf8, counts: map_utf8_u32 }` 声明局部拥有记录，字段是具体 leaf owner 类型（alloc_u8、vec_u8/i32/u32、string_utf8、map_u32_u32/map_utf8_u32），1–16个，不能嵌套或公开导出。`using work = Workspace(move input, move text, move counts);` 所有实参必须是同一声明块中的不同 live owner，按字段顺序、精确类型检查，在验证全部后转移，不复制或新增分配；原名称消费。固定缓冲分配失败仍是合法空 owner，通过 `buffer_ok(work.input)` 检查。
- `borrow work.input` / `borrow mut work.input`、字段索引/len、原向量/文本/map API 访问单字段。字段拥有对象独立身份，同字段互斥借用检查，不同字段可同时独占借用。字符串和 map 的原安全限制不变。禁止直接读取拥有字段为值、部分 move/free、记录整体作为普通 let、参数、返回、ABI、泛型/enum payload。记录只能整体 `using moved = move work;` 或 `free work;`，同声明块约束与原 owner 一致。
- 整体析构按字段声明反序调用每种已有释放逻辑（map 内部先释放键），普通 block exit、early return、循环及显式 free 保持每个有效资源恰好释放一次。记录本身是编译期聚合所有权与已有独立 descriptor 的绑定，不承诺连续 runtime struct 布局，不引入额外 heap 分配。无 panic/unwind 析构承诺；heap capability 及 64 位 hosted 限制不变。
- LSP 支持 owned struct 与字段 completion/hover/definition，真实生命周期诊断。

## 0.41：内部函数与仿射拥有记录传输

- `pub owned struct Workspace { input: alloc_u8, text: string_utf8 }` 可以在导入模块中作为公开、名义上不同的类型；私有记录不能出现在公共函数签名。禁止 C extern/export、泛型、普通值复制、嵌套 owner、部分 move、字段自由释放或借用返回。
- `fn relay(work: Workspace) -> Workspace { return move work; }` 参数接收所有权，必须以 `move` 实参调用；`using next = relay(move source);` 绑定返回的所有权，原名称失效。没有隐式复制/释放。返回 owner 的调用必须使用 using；消费 owner 且返回 unit 的函数允许独立调用。暂不支持混合 owned-record 与 borrow 参数、任意表达式消费、defer 持有 owner，也不支持从非声明块调用消费函数。
- 内部 LLVM ABI 仅按值传输各 leaf descriptor 的初始化位（指针、长度、容量/表状态），不传输被调用前栈槽地址，不复制资源内容、不额外分配。被调用方的本地描述符在自己的栈中重建；普通路径/早退/显式 free 清理其未再移交的 owner。终止路径的 `return move` 可以转移外层记录，其他分支不会误标 moved；失败或空资源仍须显式检查原有 buffer_ok/集合返回状态。非 hosted profile 禁止 heap；项目能力审计包括签名与调用。
- 不是稳定公开 ABI；无 panic unwinding、owner 类型递归或任意泛型。LSP 对本地、直接导入构造/返回、参数的成员提供补全/hover/F12 与编译器诊断；多级 re-export 类型推断暂不保证。

## 0.42：离线包归档与安装

包工具不改变语言语法或用户权限。归档为无压缩 canonical JSON 的 `.morpkg` 格式1；manifest、源码 UTF-8 原始字节（base64）、每份 SHA-256、含依赖 pins 的包内容 SHA-256 和直接依赖的传递图 SHA-256 组成。限制单文件1MiB、总源码4MiB、归档6MiB、64文件、16包、8层；拒绝路径逃逸、非普通文件、链接、重复/大小写碰撞、无效 UTF-8、版本/内容冲突。不是签名系统或恶意代码沙箱。确切包版本仍是数字 major.minor.patch，不支持范围、预发布解析、网络或 Registry。

显式 `package install` 只为当前项目 manifest 已声明的一个 alias 安装完整依赖子树，不编辑 manifest、能力或 lock；输入独立归档文件，解析后在项目 vendor 内暂存、再重命名，合作进程间安装锁防止并发覆盖。已有相同树只验证不改；不同、缺失、链接或篡改拒绝，需用户明示处理。项目本地 vendor 是可验证安装快照，归档可跨目录复用，不建立全局缓存。内容标记经编译图检查，显式 `project lock` 后的 `project check/build/run/test --locked` 仍为完整图完整性边界；有写权限的用户可修改文件，SHA不提供身份认证。断电后的隐藏临时目录/锁不自动删除。LSP 读取已有项目 manifest 与本地依赖，不安装、不构建、不运行。

## 0.43：有限版本解析与内容寻址离线缓存

- 包自身版本仍为无前导零的数字三段 `X.Y.Z`（各段0..999999999）。依赖约束支持 exact、`^X.Y.Z`、单一半开区间 `>=X.Y.Z <A.B.C`。比较按数值；caret 上界为下一 major，major=0 时下一非零 minor，0.0.x 时下一 patch。拒绝空/倒序范围、预发布、build metadata、通配、OR、任意组合范围。旧 exact 与显式 vendor/install 继续兼容。
- 显式 `package cache-add --cache DIR ARCHIVE...` 逐份核验格式1归档，将规范归档字节按文件 SHA-256 命名存入指定本机目录；同名同版本不同内容拒绝，无全局默认缓存、不联网、不执行脚本。最多128归档、32MiB缓存、4096搜索步；原有图16依赖/8层/64源码/4MiB等限制仍由编译图实施。地址校验和不可变是工具契约，不是对可写目录的 OS 防护或签名。
- `package resolve --project DIR --cache DIR [--update]` 按根 manifest 的 alias 字典排序，对每个候选按数值版本从高到低，遇菱形依赖冲突回溯；整个已解析图同一包名仅允许一个确切归档内容。归档自身声明范围并不解除作者内容 pins：传递依赖的精确图哈希仍须相符。搜索无解或超限失败，非完整通用 SemVer/SAT。
- 首次解析生成 `vendor/.moraine-resolution.json`，完整 vendor 快照暂存验证后发布；不能混用未受管理的手工 vendor，旧快照必须能用缓存原始归档逐份复核。普通 resolve 保持既有选择，manifest 的依赖变动必须显式 --update；更新不修改 manifest、capabilities 或已有 moraine.lock。重新检查后显式 project lock，再 --locked 编译。新目录仅复制项目源、manifest 和新版 moraine.lock（无 vendor），可从共享缓存恢复精确 archive/content/graph SHA。缺旧归档或锁格式不含 archive 身份，拒绝静默任选。
- 同项目安装/解析与缓存写入使用合作式目录锁；拒绝链接、内容地址错配、篡改、意外文件和旧快照不匹配，发布失败尝试恢复原快照，恢复失败保留备份路径。进程断电可能留下暂存/锁，需人工确认无活跃任务后检查。不保证同权限外部程序并发恶意修改目录或跨文件系统事务。LSP 只读使用受管理依赖图，不自动解析安装。编译能力仍由根项目审计。

## 0.44：标准库分层与命令行应用接口

新增 hosted `std:cli`（纯 Moraine、复用 std:io/std:utf8，无新增原生 ABI）。`classify(argc,index)` 区分缺失(-1)、位置(0)、option(1)、精确 --(2)；`value_index` 检查后续非 option 实参；`read_label` 返回 `outcome<u32,u8>`，借用调用方缓冲，拒绝空、超容量、非法 UTF-8、控制字符及 U+2028/U+2029。成功返回原始字节数，不做规范化。参数策略由应用负责，不宣称支持通用自动参数 schema。新增 `std:io.read_all` 有界 EOF 读取，保留调用方 handle ownership；区分超限和输入错误。CLI 禁止 core/kernel/user profiles；外部 report 包使用纯 JSON 解析和 typed outcome，能力由使用者根 manifest 决定。详见 STANDARD-LIBRARY.md。

## 0.45：有限本机 HTTP 应用接口

std:http 复用现有 std:net 127.0.0.1 TCP 有界 deadline。GET HTTP/1.0/1.1，1.1 需非空 Host，32字段、2048字节头上限；拒绝任何 Content-Length/Transfer-Encoding、重复字段（不区分大小写）、无效控制/非ASCII目标、百分号/片段/反斜线目标、非法请求行。未支持 POST、请求体、URL解码、TLS、代理或持久连接。收到合法 GET 后调用 received_size 得到第一完整头边界，route_is 匹配路径（不含query），has_query 检测 ?，query_u32 支持恰好一项 key=decimal (1–10位、u32上界检查)；没有查询为err1、语法err2、超长/溢出err3。不能用这些访问器替代 request 完整验证。未知路径不访问文件，无解码/规范化。respond_u32 在写入前校验 ASCII 小写/下划线键，写入精确 Content-Length JSON 整数；respond_error 返回 400/404/405/408/431 无体响应。连接由调用者关闭，任何追加流水线数据不执行。仅开发/研究预览，不适合开放到不可信网络。

## 0.46：可分发的 C ABI 静态库

`project build --library --locked` 生成 native macOS/Linux x86_64/aarch64 的独立静态库，生成的目录包含 .a、C/C++ 守卫头和 abi.json。项目必须明确 capabilities:[]、精确 package_version；使用 core 编译检查，不允许 extern、unsafe、heap、parallel、hosted std:io/net/fs/cli/http。仅支持 i32/u32/i64/u64 参数与这些标量或 unit 返回的宿主 C 调用约定；无 bool、窄整数、指针、借用、aggregate、enum、owned、outcome 或泛型跨 ABI。导出名必须以项目名（连字符替换为下划线）加下划线为前缀，既有编译器重复/保留名检查仍适用；内部函数为 internal linkage。头使用 stdint.h 类型及 extern "C"；metadata format1 标记 ABI预览、SDK/包版本/目标、精确导出签名、源图指纹与两产物哈希。目录按 metadata 内容 SHA-256 命名，同内容复用、不覆盖被篡改目录。尚未声明 1.0 ABI 稳定性，不承诺跨目标二进制兼容；原 raw shared/header 支持范围维持，不与纯库项目模式混淆。C 调用方负责匹配头、调用约定、架构、符号和语义；Moraine 算术 trap 等不会跨 C 捕获。

## 0.47：离线可信仓库快照

使用系统现有 OpenSSL Ed25519（RFC 8410 SPKI指纹 SHA-256 + detached 64字节签名），不是自制密码。独立信任文件由显式 repo ID、公开密钥、通过独立可信渠道核验的指纹组成，拒绝自签自动信任。签名覆盖 canonical JSON 格式1索引：repo、正整数 sequence、UTC Unix expires、name/version/archive_sha256/content_sha256; 128归档/32MiB。签名仓库与缓存要求所有归档内容、文件名与索引精确匹配，不接受链接、额外文件、同名同版本替换。导入完整快照通过核验后暂存、发布，失败保留旧快照；旧已接受索引须依同一信任验证，序号非降、新版本必须累计保留旧包，同序号不同索引拒绝。过期不接受新导入/解析；已安装并锁定内容仍可离线构建。防重放依赖本机可靠时间与保留的已接受缓存状态；删除/恢复旧状态、系统时间不可信、密钥被盗或信任文件被同权限用户篡改不保证防护。本版无远程、密钥轮换、吊销、透明日志或作者身份签名。仓库签名仅认证索引来源与内容，不代表代码安全或自动授予能力。签名缓存 resolve/cache-list 要求 --trust，拒绝 unsigned cache-add；项目锁记录 signed-registry repo/fingerprint，不自动转为其他来源。旧本地未经签名缓存仍明确为 unsigned-local。

## 0.48：可信仓库生命周期和独立回滚状态

新信任文件格式2独立于缓存，记录 repo、active Ed25519公钥及指纹、epoch、disabled、revoked、全局单调 sequence、accepted_epoch/index_sha256、已接受包记录与历史索引哈希（各历史/吊销最多128）。格式2索引签名覆盖 epoch；旧格式1视为epoch1。新导入必须为当前未吊销key/epoch签名且序号不低于信任文件独立floor，同序号只允许完全相同已接受索引，任何epoch变化后新序号必须更高。累计包记录不可移除或替换。信任文件持久化使用原子替换/fsync、合作锁，先推进floor再发布缓存；发布失败可能旧缓存仍在，但不得回退到较低floor，重新导入完全相同已接受签名快照恢复。历史索引哈希仅允许核验并替换旧缓存内容，不允许新解析。删除缓存后 floor 仍存在。0.47 格式1信任明确 upgrade-trust，从当时已接受缓存核验并迁移，不能恢复更早已遗失状态。

正常 rotation 用旧、新 Ed25519 同时签署目的域、repo、old epoch/new epoch、旧/新指纹及新公钥，调用者独立验证并输入新指纹后才接受；历史old key立即吊销，不可复用。疑似失陷先明确 revoke 当前指纹，禁用仓库；被吊销旧 key 即便签发双签轮换也拒绝。recover 仅允许用户提供独立可信新公钥及指纹和显式确认，实现重新锚定、递增epoch、保持floor和旧吊销项，绝不是通过泄漏旧密钥自证恢复。没有独立权威不得执行 recover；本版没有自动/服务端恢复。恢复后新签名仍必须重认证累计已接受内容；若旧密钥泄漏期间已有恶意包被接受，应另行隔离和建立新 repo 策略，不自动宣称已接受历史安全。旧项目 --locked 本地编译不重新联网/验签；新解析按信任状态，授权旧来源到同仓库继任者要显式 --update 和重新审阅/lock。不能转未签名或异repo。旧普通本地包流程不变。信任文件与缓存均被同权限方回滚或删除/备份恢复以及错误系统时间不在防御范围；无远程见证/安全硬件。

## 0.56：显式 HTTPS 可信仓库获取

registry fetch --url HTTPS_BASE --trust FILE --cache DIR 是唯一主动发起远程访问的包命令。参数必须由用户明确提供，HTTPS URL 禁止凭据、query、fragment、redirect、代理、跨源、非ASCII/编码路径/路径穿越。固定同源 GET index.json/index.sig 和签名索引中的 64hex SHA256.morpkg；从不使用索引提供的任意 URL。仅 IPv4：域名一次解析，所有候选必须 global 且非 multicast/reserved/private/loopback/link-local，默认固定第一个已检查地址连接（0.198.0 官方站点例外见下文），TLS SNI/证书主机名仍为显式原 host。公共源认证使用系统 Python SSL CA，TLS>=1.2；可显式 --ca-file 指定独立 PEM CA（不安装到系统）。仅合成/受控本地测试可 --allow-loopback 加 --ca-file 且 URL 字面 127.0.0.1，不开放任意私网或 IPv6。非HTTPS/未授权/错误CA或主机名失败关闭。安全不依赖 TLS 来源单独证明包身份：先读取有限索引/签名，验证独立 v2 trust 的 Ed25519/仓库/epoch/过期/floor，再请求包。每响应200、一个精确Content-Length、禁止 transfer/content encoding；单包6MiB/总32MiB+索引及签名、索引256KiB/签名64B，I/O timeout 12秒/整个仓库网络阶段60秒（0.198.0 起官方仓库为180秒） SIGALRM（OS不可中断操作的硬实时不能保证）。不发送认证、Cookie、上传数据或自动安装；拒绝重定向不访问其目标。下完后每包严格 archive/content hash 校验，再调用既有原子导入及 floor 更新；失败下载不碰缓存、信任或项目锁；导入发布失败遵循0.48先floor后发布、精确重试。现有 package resolve/build/LSP 仍离线，显式 --update/project lock。远程域策略不替代网络沙箱，使用者授权的公网来源仍可恶意响应，故签名核验为独立边界。只在合成回环TLS环境测试，未接触真实线上服务。

## 0.56：发布者静态快照

持久独立发布者 trust 记录已签发的累计索引，registry publish 校验前序、签名、包身份、单调序号与过期，生成符合既有 HTTPS 契约的新目录。无部署或隐式网络、无变更项目锁。

## 0.56：标准库时钟与路径/文本

纯 std:path/std:text 无新增语言语法或 ABI，词法路径以 UTF-8 字节范围表示，非文件系统安全边界；hosted std:time 通过受控 POSIX 时钟 API 读取时间，严格项目要求 clock.read，不授予写时钟、文件或网络权限。

## 0.56：目录相对只读文件

通过已有 hosted std:fs 目录描述符和 std:io 读取表访问所观察普通文件，保留 generation 与 no-follow、身份检查，显式 fs.directory + file.read；修改秒数来自缓存条目元数据。不新增语法/能力类别或写操作，不提供文件系统快照保证。

## 0.56：原子独占文件产出

hosted std:fs.atomic_* 提供有限事务句柄，1MiB有界、失败中毒、数据同步后同目录linkat独占发布，无覆盖。显式 file.write + fs.directory、正常退出清理；不宣称断电持久或抗同权限目录攻击。

## 0.56：合作式原子更新

hosted std:fs.atomic_update_begin 使用完整有界预期旧字节及事务内身份/版本元数据检查、目录flock合作锁和同目录renameat。限制当前所有者0600单链接文件，不承诺任意同权限写者CAS、ACL/xattr保留或断电持久。严格权限显式 file.read + file.write + fs.directory + args。

## 0.56：纯二进制编解码

std:bytes 通过既有借用slice实现有界整数LE/BE与严格ASCII hex编解码；写操作先校验完整输入和容量，再写，失败不变。无需新增语言语法、ABI或能力。

## 0.56：Base64 与 CRC32

纯库增加标准 padded canonical Base64（严格尾bit、容量、失败不变）及 CRC-32/ISO-HDLC 流式校验，复用已有借用slice和标量结果。非密码学，无host、无新ABI或能力。

## 0.57：流式 SHA-256

纯 `std:hash` 依据 FIPS 180-4 §4.2.2/§6.2 的 SHA-256 压缩和填充，以 108 字节调用方缓冲存放状态。init/update/finish 均返回 `outcome<u32,u8>`，成功值分别为状态字节数、实际消费字节数、32 字节摘要长度。输入不变；状态与输出不可重叠。错误 1 状态无效或输入超界，2 容量不足，3 总字节数超过 2^61−1；错误不修改任何缓冲。成功 finish 清理并使状态失效，重复 finish/update 被拒绝，需要显式重新 init。状态不是持久格式，不可当作可信/经认证的输入。没有新权限、FFI、系统调用或外部加密库；不提供 MAC、签名、加密、密码存储、恒定时间或密码模块认证。

## 0.58：有界分块读取

`std:io.read_chunk(file:i32,buffer:borrow mut [u8])->outcome<u32,u8>` 使用调用者持有的有效缓冲区，成功值为前缀长度，0 表示 EOF；末块可能短于容量，恰好容量不会额外读取一字节。未写尾部不变。err(1) 表示容量为零且未读取，err(2) 表示输入错误（可能已消费/写入部分前缀，不可当作完整块使用）。不关闭句柄，不分配，使用现有缓冲文件读取，不保证对任意文件大小/内容提供快照。仅 hosted，file.read 能力。

## 0.59：原子事务的有界分块输出

`std:fs.atomic_write_chunk(transaction:i32,data:borrow [u8],count:u32)->outcome<u32,u8>`：count 超出视图长度返回 err(1) 且不写，零长度不写（不验证句柄）；有效范围逐字节写入既有事务，全部成功才 ok(count)，未发布。err(2) 可能已暂存部分前缀，调用者必须 abort；真实写入失败或超出事务上限由现有 host 标记失败，commit 不发布。复用 1 MiB 总量、fsync/close、独占新文件与合作式既有替换语义，不保证跨断电持久性或批量系统调用。仅 hosted，file.write/fs.directory 能力。

## 0.60：原生 IEEE 浮点标量

- f32 (binary32)、f64 (binary64) 支持普通局部 let/var、内部函数（含 pub）参数/返回、运算/比较；暂不支持浮点数组/切片、结构字段、enum/outcome、泛型、并行 worker 参数/返回。0.221.0 起允许浮点标量跨 C ABI。只允许 x86_64/ARM64 目标（ARM64 尚未实机验收）；i386 kernel/user 禁止，未支持 FPU 上下文。

- 字面量语法 `digits.digits([eE][+-]?digits)?(f32|f64)?`，默认 f64；整数字面量规则不变。负号是一元运算，含负零。最多256字符、显式指数绝对值最多1000；按目标精度由精确十进制有理数就近舍入，ties-to-even，允许 subnormal/下溢到带符号零，溢出字面量拒绝。无隐式精度或整数转换。

- `+`, `-`, `*`, `/` 生成 LLVM fadd/fsub/fmul/fdiv，`-` 生成 fneg；无 fast-math、无 FMA 融合承诺。遵循默认浮点环境 IEEE nearest-even 行为（FFI 若改变舍入环境或关闭 subnormal 不在保证内）。运算溢出为 ±inf；非零 / ±0 得对应符号无穷；0/0 和无效运算得 NaN。比较 == < <= > >= 有序，NaN 任一操作数使结果 false；!= 无序，NaN 使 true；±0 相等，不承诺 NaN payload。浮点 % 暂未实现。

- `to_f32` / `to_f64` 支持八种整数或浮点源，显式转换可舍入；f64→f32 可能溢出无穷或下溢，f32→f64 精确（NaN payload 不保证）。`to_i32` / `to_u32` 仅浮点源，先有序检查原值分别在 [-2^31,2^31)、[0,2^32)，NaN/inf/越界陷阱，成功向零截断。负小数也不允许转 u32；-0.0 可转0。无 float→i64/u64、字节重解释或错误结果型转换。LLVM 转整数前有真实分支保护，避免 poison。

- 浮点无新增 capability/宿主 FFI；整数和旧 ABI 保持。默认环境外、性能、实体机 ARM 和数值库完整性未承诺。标准库尚无一般浮点字符串解析/format、数学函数。

## 0.61：可组合值记录、数值泛型域和浮点结果

- 旧 `fn f<T>` 或显式 `fn f<T: integer>` 保持八种整数实例，原有名称、整数语义及 kernel/core 兼容不变。`T: float` 只实例化 f32/f64；`T: number` 实例化八种整数和 f32/f64。调用显式指定对应域中的具体类型或域内 T；域不匹配/隐式转换拒绝。对全部域实例做确定性展开和检查，即使未调用，维持每模块32声明、全图512实例限制；没有按需单态化、推断、通用traits、多参数或泛型数据结构。含 float/number 声明的所有实例会引入浮点，32位与 kernel/user 不支持，即使只调用整数实例；需要兼容时继续使用 integer 域。能力审计包含全部实例。

- 值型 struct 字段允许整数、布尔、浮点、既有 enum、scalar outcome 和本模块其他值型 struct。依然每结构至多16字段，布局图禁止任意递归，最大嵌套16级、展开后256 scalar slots（enum携带载荷计2、outcome计3）。按值构造/复制、内部函数传递及返回；字段只读访问，var可替换整个值；无隐式堆、指针或所有权转移。内部LLVM自然布局非外部ABI/序列化，不支持公开 value struct 跨模块、owned/borrowed字段、结构体数组/向量、嵌套代数任意类型。

- typed outcome 的成功/错误载荷可为原整数、bool、f32/f64 或兼容域内 T，内部标记与双字段布局保持，未活动字段明确零初始化（浮点+0），match 分支类型严格、跨公开函数签名保持，可用作值记录字段。仍不支持嵌套 outcome、owner、enum/record payload及C ABI。枚举载荷仍限整数/bool，以保留原 tag+bits equality（未引入浮点枚举或改变 NaN/±0规则）。非 hosted/core float 目标限制不变。

- LSP 支持域补全、函数签名 hover 与真实类型诊断；值记录支持直接字段补全/hover，复杂链式字段与调试器聚合变量视图暂不保证。

## 0.62：两个独立的显式数值泛型参数

- 函数声明最多两个类型参数，每名为大写 ASCII 字母开头、后接 ASCII 字母/数字、最长32字符，禁止重复；类型参数只在所属泛型函数中有效。每个参数独立指定 integer（默认）、float 或 number，必须在参数/返回签名（含 scalar outcome）中出现。旧 fn f<T> 与 ::<i32> 不变。调用显式给出相同数量的具体数值类型或当前作用域类型参数，顺序与声明一致。

- 采用域笛卡尔积的确定性单态实例展开（最多每函数100实例），逐一编译检查全部实例；跨模块、泛型到泛型调用时按对应参数替换，保留不同 payload 的原始类型。支持运行时递归调用已存在的有限实例，调用者保证终止，不以运行时递归生成新类型；不支持多于两个参数、非数值域、推断、traits、泛型结构/容器或 C ABI 导出。

- 每模块最多32个泛型声明、512实例；全图最多512实例（包括全部传递模块，重复导入同一模块只记一次）。展开前每函数计实际签名/函数体词法 token 数×实例数；累计每模块最多250000 specialized tokens、全图最多1000000，避免大量重复AST/IR工作。不是硬实时/内存隔离承诺。

- 可见泛型调用诊断区分缺显式类型参数、数量不符、具体位置超出域及普通非泛型函数；未公开或不存在函数仍报告 private/missing。实例名称按声明名及有序具体类型编码，跨模块继续资格化；能力审计保持全部实例。含 float/number 域仍限有浮点支持的64位 profile，原整数域 kernel/user 不变。

- LSP 提供实际可见签名的逐位置类型参数补全、签名 hover/F12 和真正编译器域错误诊断；formatter 识别泛型声明及调用列表。

## 0.63：实验性中文前端（非核心语义变动）

独立确定性缩进文法编译到同一 Moraine 源码/LLVM；不改变核心类型、ABI、能力、package lock 或原生语法。见 CHINESE.md 的严格文法、映射、运行上限及未支持项。

## 0.64：有界 UTF-8 文本输出

- 原生 std:io.write_chunk(stream:i32,data:borrow [u8],count:u32)->outcome<u32,u8>。仅stdout=1/stderr=2；范围/stream错误 err(1) 在写入前拒绝，成功写入指定字节前缀返回 ok(count)，包括NUL；I/O err(2) 可能已输出部分前缀，不可盲目重试。使用现有缓冲输出，未做隐式flush/批量系统调用，调用者检查 io.flush。capability既有 stdout/stderr，无新ABI。

- 中文前端接受 ASCII 双引号的严格JSON文本字面量，Unicode标量（含合法代理对转义）、长度按UTF-8最多4096 bytes，不正规化内容，不把内部#、//、全角标点当代码，拒绝错误转义/单独代理/恶意语句。直接 输出 "字面量" 映射 io.println/flush（不含NUL）；不会增堆权限。

- 主函数支持设 名称: 文本 = "字面量"，由 using string_utf8()+str_append 映射；名称 += "字面量" 追加，输出 名称 按实际字节长度借用并 write_chunk、换行、flush。支持所有合法Unicode标量（含NUL），不复制owner、不暴露裸指针，原1MiB容量与失败不改变内容、正常块出口析构语义不变。分配/追加失败退出75，输出失败74。暂不支持文本替换、任意表达式、隐式复制或函数参数/返回，不新增核心字符串类型。文本显式声明才加入 heap 审计；输出显式加入 stdout/stderr，旧纯程序仍 []。不能读文件/网络/模型。

## 0.65：中文项目中的显式固定版本包

- 单文件模式不支持 import。显式 --project ROOT 才接受顶格且位于函数之前的 导入 中文别名 "pkg:alias"。此 alias 必须在普通 moraine.json dependencies 中声明，不允许URL、路径、std:或任意 raw import；中文别名按原编码、公开函数成员使用原生ASCII名，重复别名/包拒绝。当前只有普通标量参数/返回调用，核心编译器负责精确类型；无人为绕过私有函数/FFI。

- zh lower --project ROOT SOURCE.zh 只解析并向 stdout 产生确定性 .mor，不读锁、编译、执行或写文件。根 manifest entry 仍是普通 .mor，明确由人保存 lower 输出、审阅、安装 .morpkg、运行普通 project lock。源 .zh 必须是所选项目内普通非链接文件；根及传递声明精确版本，依赖须带已核验的 .morpkg 安装marker。根 manifest capabilities 必须明确且仅允许当前实验范围 stdout/stderr/heap；依赖不能授予权限。

- zh check/transpile/map/run --project ROOT --locked SOURCE.zh 必须复用普通包图和原锁验证，并且 lower 结果与 locked root entry .mor 字节完全一致。检查防路径逃逸、缺包、内容篡改和锁失效；只拷贝验证后的源码、manifest、必要 marker、lock 至一次性私有目录，重新检查同一锁，编译/执行在该隔离副本，不自动更新/写原项目、vendor、锁或缓存，无联网、安装脚本或暗授能力。锁绑定的是普通生成源码语义边界与包图，不是任意原始 .zh 文本字节签名。

- zh diagnose --project ROOT --locked SOURCE.zh 仅显式草稿诊断：先验证已有锁和相同依赖快照，使用未保存到磁盘的入口 overlay 做真实类型和权限检查，不构建/执行，不更新项目锁，不宣称草稿已锁定可运行。下一步显式 lower/审阅/保存/project lock。源码位置映射仍1-based codepoint，包源码错误保留普通源码位置/包名；后端无原始映射。

- 运行继续5秒和64KiB输出限制，非OS sandbox。不支持中文通用模块、递归包内中文入口、任意API/GUI/HTTP/MySQL真实访问。

## 0.66：明确回环服务与只读文本参数

- 中文项目根能力允许既有 net.loopback（及 stdout/stderr/heap），此能力仅允许本机IPv4 127.0.0.1 的 listen/connect。它不是单独 listen 专用权，也不是公网授权。中文项目运行声明 net.loopback 时必须另显式 --serve，无该权限不得 --serve；check/diagnose 不执行。旧单文件保持5秒/64KiB，锁定服务运行最多30秒（0.66原8秒）、总输出64KiB，公告实时转发，超限停止；正常 SIGTERM/Ctrl-C 清理子进程。无恶意OS强杀时保证彻底清理声明，有限样例还有自己的总体deadline。

- 项目中文调用参数允许 `借用 名称`（已声明拥有文本），降级为已有 borrow [u8] 的只读调用期借用。核心编译器验证独占/借用类型，不复制、不传裸指针、不延长生命，禁止调用后保存/返回借用；不是任意文本类型的第一类参数。

- std:http.respond_utf8(socket:i32,key:[u8],value:borrow [u8],size:u32,before:u64) -> i32：先完整验证UTF-8前缀和范围≤256B，键1..64字节小写ASCII或下划线，再生成准确字节Content-Length的一项JSON字符串。quote/backslash转义；C0控制含NUL转义为\u00xx，非ASCII按原字节输出，不正规化；无效输入返回-2且不会写header/body；运输错误-1可能已有部分输出。0完整响应。不是通用JSON serializer、HTML注入防护、TLS或POST。

- 合成 petapi 包只绑定127.0.0.1，port=0自动或显式合法端口，label≤256B、limit=1..8；全会话5秒，读/写每次最多1秒并受总deadline约束，HTTP头2048B上限。200/400/404/405/408/431严格复用已有GET parser，连接关闭。额外未读流量可能导致TCP reset。没有实际外部网络请求、真实数据库或模型。

## 0.67：有限本机网页
中文项目 --serve 启动器上限30秒（旧非服务5秒不变）、64KiB 输出。固定包 serve_page 25秒/8连接；原 serve 5秒。无新语言语法、权限或 ABI。std:http.respond_html 接收至多8192字节、UTF8预验证、准确 Content-Length 与 CSP；仅用于可信已渲染 HTML，调用者必须转义动态文本，并非 HTML sanitizer。


## 0.68：中文显式参数和有限事件
- 参数数量() 降级为宿主 argc-1，只允许主函数；参数匹配(index, "literal") 降级既有 io.arg_is，index 严格 i32，返回 bool，1基且非法索引/缺失返回 false。UTF8字面量上限256B，不含NUL，精确字节对等、无归一化；不引入新ABI或核心类型。
- CLI zh run SOURCE --arg VALUE 可重复16次，每项不超256 UTF8字节、无NUL。原样作为 subprocess argv（非shell），拒绝非run、--serve混用及未有 args 权限/参数表达式的执行；仍无stdin，5秒/64KiB，输出/堆能力依实际表达式，锁定项目根须明确声明 args。现有源映射v1维持。
- 样例 pet-state.zh 使用明确 i32 状态/事件域、有限能量、先验证整组输入再按中文逻辑原子地在进程内变更二元状态。非法转换保持不变。该例不是名义 enum、异步事件循环、GUI或真实模型；直接编译后的原生程序也拒绝超过16个事件。无新网络或持久化权限。


## 0.69 独立 AppKit 样例边界
无新增核心类型/FFI/能力/语言语法。pet-state.zh 增加只读状态事件6；宿主固定枚举5个用户事件和状态查询，原生程序每次重放最多16个内存事件并输出每个事件接受/拒绝、状态、0..3能量三行。Swift 不计算转换；校验整条UTF8输出、行数、允许值和退出码，失败不提交历史。包内固定 native binary 在本地签名后计算SHA256并编入宿主；执行前检查常规文件、大小至5MiB和摘要，参数数组不经过shell；此为本地可信样例完整性，不是对同权限攻击者的安全沙箱。5秒deadline/总输出64KiB，超限/取消终止后回收，无网络。源SDK跨平台可重现；Mac AppKit示例仅本地x86_64已验证，额外Swift工具链、无通用GUI ABI。


## 0.70 通用参数验证与示例协议
std:cli.valid_text_arg(argc:i32,index:i32)->bool 以已有 owner alloc_u8(256) 调用 read_label，检查合法严格UTF8及1..256字节，拒绝C0/C1、U+2028/2029、U+061C、U+200E/200F、U+202A..202E、U+2066..2069、U+FEFF；缺失、无效、超限和分配失败统一 false；所有权不逃逸，块退出释放，无额外宿主 I/O/ABI。参数文本有效(index) 中文仅主函数，对应 args+heap 能力，映射仍v1；不引入桌宠专用语言关键字或自由文本类型。Unicode 不归一化，允许组合及ZWJ；该验证不是通用安全过滤器，不执行数据。
示例 pet-state.zh 新增发送事件7+下一个独立消息参数；预验证全部argv，16参数槽，失效整组拒绝；每普通事件3行、发送额外类别0拒绝/1精确你好/2精确谢谢/3其他。状态处理沿用现有逻辑。Swift可选宿主仅解释该协议、限时、资源回收、合成显示及计时器，不是核心GUI API。普通Mac测试关闭及重置取消合成计时器，8Hz / Reduce Motion 仅样例宿主呈现。完整语言、ABI、异步及扩展包缺口由 APP-VALIDATION.md 记录。


## 0.71 通用只读文本、标量结果及类型化参数输入
- std:utf8.validate_single_line(borrow bytes,size)->outcome<u32,u8> 纯借用验证指定非空字节前缀，成功返回原字节数；3空、4越界/严格UTF8无效、5指定控制（0.70完整策略，按扫描顺序遇到的第一错误）。允许组合标量、Emoji ZWJ；不归一化、不改变普通 string_utf8 对有效UTF8（含NUL）的语义。无需堆/宿主权限。
- std:cli.read_text_arg(argc,index,borrow mut output)->outcome<u32,u8> 真实argc、1基参数，1缺失/2超过256 UTF8字节/3空/4非法UTF8/5控制/6临时分配失败/7目标容量不足。先使用有界256B临时owner读取+验证，成功后明确复制有效字节前缀、不加NUL、尾部不改；失败目标完全不改。块出口自动析构；args+heap，无新ABI、无隐式所有权转移。旧bool valid_text_arg复用同一检查；read_label旧API行为不变。
- 中文借用形参语法 名称: 借用 文本 与 字节数(名称) 映射 borrow [u8]/len，允许普通函数及固定包具名重借用，拒绝修改、将借用保存/返回/复制/传给可变借用、C ABI。类型 结果<基本类型,基本类型>、成功<T,E>(值)/失败<T,E>(值)、匹配...依序成功/失败非空分支对应已有 scalar outcome 与精确类型/穷尽匹配。字节映射u8。非名义UTF8借用，仍需明确校验来自native的任意字节；未新增拥有类型结果、可变文本借用或通用泛型结构。
- 中文设 结果名: 结果<无符号整数,字节> = 追加参数文本(index,拥有文本) 主函数直接初始化步骤，使用两个至多256B临时owner（读取事务scratch与调用方缓冲），索引一次求值，随后 str_append 现有UTF8 owner；成功返回追加字节数，原生1–7错误保留，8表示追加失败（容量/分配等现有bool边界），所有失败原文本不变，临时资源先于用户匹配分支清理。无新C ABI、无裸指针或隐式owner copy；额外的实际字节复制是有界明确操作。现有1MiB owned text上限不变；args/heap能力须实际审计，argv仍不适合秘密。中文源码位置v1映射类型/索引/分支，native fmt/LSP同一编译器，.zh 仅新增高亮配置。


## 0.72 版本化普通包源码接口（预览schema1）
新增只读 package interface/compare，适用明确的普通 source .morpkg；独立隔离完整性/依赖pins与实际 compiler 检查，非网络/安装/升级。身份、版本、类型归一化、泛型位置与有限单态实例、nominal enum/owned struct契约、cap declared/required、稳定canonical接口指纹及分类/退出码详见 PACKAGES.md。接口 fingerprint 与源码实现/版本/内容hash分离，源码兼容不等于行为、链接、稳定二进制 ABI 或签名来源验证。旧锁/权限规则与中文映射维持；不存在自动升级或对所有未来类型的兼容保证。检查使用实际hosted目标，仅显式可表示的现有接口；未支持普通C ABI export或不明确源/无cap声明拒绝。

## 0.74：有限仿射拥有结果

新增恰好一种拥有载荷结果类型 `outcome<string_utf8,u8>`。成功分支拥有一个严
格 UTF-8 字符串 descriptor，失败分支为 u8；不扩展通用拥有泛型、嵌套拥有
结果、拥有枚举/结构字段或公开 C ABI。既有 scalar outcome 布局、构造、匹配
及复制规则不变。当前内部 LLVM 布局为 `{ i1, { ptr, i32, i32 }, i8 }`；
成功 tag=1，error=0，失败 tag=0，成功 descriptor 清零。这个布局仅为当前
编译器内部表示，不承诺跨版本二进制 ABI。

- `return ok::<string_utf8,u8>(move text);` 将当前块中具名活字符串的 descriptor
  转交；无隐式拷贝。原名失效。失败构造 `err::<string_utf8,u8>(code)` 只收 u8，
  不转交字符串；当前函数其他活资源沿正常 return 次序释放。
- `using result = function(...);` 或 `using result: outcome<string_utf8,u8> = ...;`
  接收普通函数返回的拥有结果，亦可接收直接成功/失败构造或 `move`。
  显式类型注解目前仅用于该拥有结果。不得用 let/var、普通表达式复制、赋值、
  借用或索引结果；未匹配且未移动者在普通块退出或 return 时析构，
  `free result;` 可在声明块主动消费。失败/空 descriptor 不执行实际释放。
- 普通函数可跨模块接收此类型参数，调用者必须写 `move result`，callee
  接管资源、可 `return move result;` 或消费/析构。与借用形参混用拒绝；
  不允许 defer 保留拥有结果参数、普通表达式直接返回拥有结果调用（先 using）。
  仅声明块移动/主动free/匹配，保守拒绝在内层块消费外部结果，避免模糊分支状态。重复求值的 while 条件（包括嵌套调用的参数）不得消费任何拥有值。一次性 if 条件中的消费会在后续路径保持失效；从左到右求值的实参中重复消费同一名亦拒绝。
- `match move result { ok(text) { ... } err(code) { ... } }` 穷尽匹配。结果原名失效。
  成功 binder 是分支局部的拥有 UTF-8 字符串，可只读借用、追加、再显式移动/释放；
  离开分支时正常清理。错误 binder 为 u8 值。不可读取非活动载荷、重复匹配或
  将借用逃逸。未捕获 trap、进程被终止等不承诺解栈。
- 支持当前 hosted 64-bit 目标，compiler/project 保守审计 heap（即使只透传或只构造
  error）；core/kernel/user 目标不支持。接口报告保持 schema 1，签名类型字符串
  区分 affine 与 scalar，改变旧公开返回/参数类型是 source compatibility break。
  无新增能力类别。

见 examples/owned-result，包括真实独立 .morpkg、锁定 native consumer、
参数类型错误及故障注入测试。中文语法仅映射本节已有语义。

## 0.75：同一拥有结果机制支持三种现有向量

与0.74原生 `outcome<string_utf8,u8>` 一样，`outcome<vec_u8,u8>`、
`outcome<vec_i32,u8>`、`outcome<vec_u32,u8>` 是仿射类型。成功持有一个
对应元素类型的向量，错误是精确 u8。四种成功载荷共用 leaf 注册表、已有
descriptor布局、pack/unpack、指针清理路径；类型名必须严格相同，即便内部表示
相同也不可互换。显式 using 类型、构造、调用参数、return move、match 成功绑定
及移动检查均保留实际类型。错误分支成功 descriptor 全零，空成功与错误0通过
tag区分；普通路径空/失败无实际分配时不调用释放。原生成功 binder 支持该向量
的既有索引、追加、reserve、借用等操作，沿用其总分配1MiB上限（u8 1048576
元素，i32/u32 262144 元素），无隐式分配或复制。原有 string 0.74与 scalar
结果、C ABI、跨块/循环头、目标、heap 审计规则不变。

`using data: outcome<vec_u32,u8> = ...` 必须接收完全相同类型的拥有结果。
成功/错误分支、错误返回、被丢弃结果等正常路径自动清理，非活动载荷不可读。
仍拒绝 alloc_u8、map、拥有结构、自定义或嵌套结果作为拥有载荷、其他错误类型、
通用所有权泛型及 C ABI 聚合，未宣称通用内存安全或异常解栈。版本化普通包
接口沿用 schema 1，向量载荷类型改变为 breaking。见 examples/vector-result。

## 0.76：有限条件分支所有权合流

本节有意放宽旧版本“仅声明块内消费”的限制，其他拥有类型、布局、模块接口、
能力、借用、循环限制不变。对现有 leaf owner、拥有结构和四种拥有结果，允许
在由一连串 if/else 组成的内层作用域，显式移动、主动 free 或消费式匹配外层
活 owner（不允许部分移动结构字段）。仍禁止穿过 while 循环体、match/enum-match
分支体或 unsafe 块消耗更外层的资源；在这些块**本身声明**的资源可以穿过其
内部 if/else。既有拥有结构直接终止式 return move 规则不变。循环条件（含嵌套实参）
仍禁止消费；不新增短路表达式、break/continue 或通用生命周期分析。

1. 条件先按原语义求值一次。取此时所有可见外层 owner 的静态状态；两条分支从
   同一状态分别编译。分支中正常退出的局部资源按原有逆序规则清理。
2. 只合流继续执行的路径。两支均继续时，必须对每个 owner 均仍活或均已消费；
   一活一死即编译失败（即使条件是字面量 true/false，亦不靠常量裁剪通过）。
   两支不同消费方式（move/free）可以合流为已消费，后续读取、再次转移/释放拒绝。
3. 终止分支按原 return 规则清理其实际仍活资源，不参与后续合流。单一继续路径
   保留其实际静态状态；均终止时不产生继续代码。条件中一次合法消费的状态不能
   因编译另一分支而重置。
4. 不插入运行时动态所有权标志、不复制资源、不将已消费值重新激活，
   不放松借用别名和外部 C API 边界。整个路径的所有权取决于编译时可证明状态。

例如外层 text 在条件内 `return ok::<string_utf8,u8>(move text);`，另一继续路径
还可使用 text 或返回错误并正常析构。两支都消费（如 match move vs free）后
不能再使用原值。单支消费但两支继续则明确诊断。“已消费”不保证任意异常/进程
终止时解栈。没有新增名义 owned struct 结果载荷或通用泛型。

见 examples/ownership-flow 的普通包与中文例程、真实 LLVM allocator fault 测试。

## 0.77：有限名义拥有结构成功载荷

本节扩展 0.74/0.75 的有限拥有结果家族，不扩展一般泛型。已有的有限
`owned struct` （1–16 个现有 leaf owner 字段）可作为成功载荷，错误仍精确
u8：`outcome<Record,u8>` 或 `outcome<alias.PublicRecord,u8>`。
解析器接受候选名，静态模块图必须将其解析至实际拥有结构声明。公开函数签名
不得泄露私有结构；外部引用必须由显式导入提供真实公开名。拥有结构名字由声明
身份决定，同名不同模块或同布局不同声明均不可互转。

- `ok::<Record,u8>(move value)` 转交整个具名活结构；`err::<Record,u8>(code)`
  的成功存储全部清零。既有 `using`、显式类型、move 参数/返回、`match move`
  均按照精确名义结果类型校验，不允许复制/部分移动字段或隐式转换。
- 成功分支 binder 注册为已有名义拥有结构，字段操作、借用、正常析构和重新包装
  沿既有规则。未匹配/显式 free 的拥有结果仅在成功 tag 控制路径解包结构并按
  字段声明逆序 drop，失败 tag 不解包或调用成员析构。所有 leaf 复用已验证的
  descriptor/pack/unpack/drop，包括 textmap 自身的键及表释放。空成功与错误0
  仍由 tag 区分。条件分支遵守0.76继续路径一致性和原有循环/match/unsafe边界；
  正常退出以外不承诺异常解栈。
- LLVM 内部为 `{ i1, RecordLayout, i8 }`，RecordLayout 为现有字段顺序聚合；
  内部名字/布局不构成稳定 C 或跨版本二进制 ABI。无隐式资源拷贝/新增能力；
  hosted 64位、heap capability 保守审计，包括只有错误构造的签名。
- 普通软件包接口报告仍使用 schema 1；名义结果签名以结构化
  `{"owned_outcome":{"ok":{"nominal":"稳定包与模块身份"},"err":"u8"}}`
  表达，引用的实际名义类型 shape 也纳入摘要，避免 mN 临时链接名泄漏。
  字段类型/顺序变动是 breaking，不同导入本地别名不改变身份；原来 scalar
  和四种具体拥有结果字符串及指纹不变。尚不是冻结的1.0 schema。
- 仍拒绝普通可复制 struct、enum、递归/嵌套拥有结构、任意拥有/借用载荷、非u8
  错误、C ABI 导出和一般所有权泛型。独立名义结果不是通用代数数据类型。

真实例程 examples/record-result，含独立归档、两个消费者、跨包接口和实际
LLVM allocator 故障、错误分支不触成员drop、逆序清理及名义类型静态诊断。

## 0.78：无载荷名义错误枚举

本节扩展0.74–0.77已有拥有成功结果的错误类型以及现有标量成功结果。
`outcome<string_utf8,Fault>`、已有三型向量或有限名义拥有结构成功载荷与
`Fault`（用户声明的**仅无载荷变体** enum），以及
`outcome<u32,Fault>` 等当前标量成功组合均可用。
错误枚举必须由实际模块解析至唯一声明，并在公开签名中为公开类型。
跨模块写 `outcome<alias.Batch,alias.Fault>`；同名不同模块、同变体或同布局
不同类型不能转换。错误集合的变体仍是既有有限名义枚举语义（最多256个、
无隐式整数/其他枚举转换），由既有穷尽 match 强制所有分支完整。

- `err::<Batch,Fault>(Fault::Disabled)` 必须精确匹配错误类型。
  `ok::<Batch,Fault>(move batch)` 成功按既有显式拥有规则；失败成功载荷零初始化，
  不解包非活动域，不调用非活动名义记录字段析构。成功错误载荷零初始化但不可
  通过成功分支读取；tag区分成功与错误枚举第0变体。已有普通标量值结果仍可复制；
  拥有结果只能 using/move/消费式 match，所有继续分支遵守0.76规则。
- 错误 binder 是非拥有名义枚举值，可按普通值返回/传参/匹配，不能凭整数构造，
  无新资源生命周期。将拥有结果消费为标量结果可传递同一错误。
- LLVM 内部枚举为现有 i32 ordinal；拥有结果为
  `{ i1, SuccessLayout, i32 }`，标量成功结果相应使用标量布局。
  旧拥有+u8（i8错误）与旧scalar outcome布局及ABI不变，不承诺跨版本/通用 C ABI。
  标量+unit enum错误无heap要求，可用于core；拥有结果仍仅hosted/64位且显式heap。
- 原有标量错误类型完整保留；拥有成功目前只支持 u8 或此有限枚举错误，不支持
  带载荷错误枚举、拥有/借用错误、一般泛型、嵌套错误/递归以及新的 enum-error
  结果嵌入可复制结构字段。不可导出为 C ABI 聚合，也无通用异常解栈。
- 接口 schema 1 预览扩展：包含名义错误的拥有结果表示
  `{"owned_outcome":{"ok":...,"err":{"nominal":"稳定声明身份"}}}`，
  标量成功的新结果表示 `{"outcome":{"ok":"u32","err":{"nominal":"..."}}}`。
  引用错误 enum 的实际有序变体 shape 纳入摘要。新增/移除/重新排序变体或更换
  错误类型对既有穷尽调用方判定 breaking；旧scalar/u8/名义拥有结构结果的既有
  报告内容和指纹都不变。

真实 examples/typed-error 同一独立包、两个实际消费程序，新增错误变体后旧
消费者编译失败，实际 allocator failure 返回 Exhausted，错误tag0/正常路径释放
与同名义身份静态检查。中文符号和穷尽分支直接 lowering 至同一核心语义。

## 0.79：携带数据的非拥有错误枚举

本节覆盖0.78的仅无载荷限制。既有错误类型可使用任何符合0.39规范的非拥有枚举，
每变体零或一个固定宽度整数/布尔数据。例：`enum Fault { Disabled, Invalid(i32),
Exhausted(u64) }`，`err::<Batch,Fault>(Fault::Invalid(-1))`。
错误匹配 `Fault::Invalid(code)` 绑定不可变局部 i32，必须穷尽；
不接受错型、缺失绑定、额外绑定或同布局其他枚举。所有权行为同0.78，错误自身无资源。
LLVM错误字段使用既有 `{ i32, i64 }`，成功除tag与真实成功载荷外错误字段零初始化；
失败成功载荷零初始化且不析构。无载荷枚举保持i32，旧scalar/u8布局不改变。
公开接口schema1继续使用实际名义形状及有序载荷类型，新增/改变载荷是breaking。
不支持拥有错误、递归错误、通用泛型、普通结构字段中的这种结果或聚合C ABI。
例程 [payload-error](examples/payload-error/README.md) 含独立包、跨包消费、中文匹配。

## 0.80：显式同类型错误传播

`try` 为新关键字，仅可作为完整绑定初始化式，不是通用表达式。
`let n:u32 = try query();` 或 `var n:u32 = try value;` 解包显式标量 typed outcome；
`using batch = try move result;` 或 `using batch = try make();` 消费拥有结果。
拥有成功可写明确注解，例如 `using data:vec_u8 = try move result;`。
拥有直接调用必须是真实名义函数返回拥有结果；已绑定拥有结果必须显式 move。
在返回显式 typed outcome 的函数内，源结果和返回结果错误类型必须完全一致
（包含跨模块名义身份）。两者成功类型可不同；不进行隐式错误转换。
不适用于 legacy outcome、无结果返回、嵌套调用/算式/loop header、defer、
裸赋值或普通 return expression；遵守既有所有权跨块规则。

先将结果表达式求值一次。成功分支提取成功载荷，建立普通值或拥有绑定；
失败分支仅提取非拥有错误载荷，构造返回类型失败 tag，成功载荷零初始化，
当前全部活动作用域的资源及已登记 defer 按正常 return 逆序执行后真实提前返回。
失败源的非活动成功载荷不析构。明确 move 已消费源及调用转移资源不重复释放，
成功边继续保留其余活跃资源；未执行的语句、后续绑定/延迟调用不发生。
无异常解栈、无任意错误转换、无动态 owner 状态合并或跨 C ABI 新契约。
错误传播不改变被声明的函数签名和包接口形式。见 examples/try-result。

## 0.81：有限嵌套拥有结构

覆盖旧版仅叶拥有字段限制。现有 owned struct 可含已声明的有限名义拥有结构：
`owned struct Leaf { a:vec_u8 }`，`owned struct Tree { leaf:Leaf, text:string_utf8 }`。
每结构仍最多16字段，整个树最多8层及64个重复计数叶资源；禁止递归与环。
字段必须为受支持拥有叶或真实名义拥有结构，不能是 borrowed/value/enum/outcome，
公开结构不能暴露私有子结构；允许已导入的公开结构类型。
构造 `Tree(move leaf,move text)`、移动/跨函数/结果/try/返回整棵树，
不允许部分移动、释放或复制。路径 `tree.leaf.a` 可按叶自身规则索引、读写、
同步借用；同叶的冲突借用拒绝，整体转移检查全部叶，不提供逃逸借用或自引用。
LLVM 递归组成既有叶布局；旧扁平布局不变。清理按逆字段顺序递归，错误拥有结果
非活动成功域不解包或释放，移动源失活。没有隐藏堆分配或动态递归布局；
仍限hosted 64位，不能导出C ABI。包interface schema1 嵌套字段 owner 为实际
稳定名义身份对象，引用形状一并比较，旧叶字段字符串及原摘要不变。
改变子结构字段顺序或类型为breaking。中文当前通过锁定原生包的拥有结果接口
访问嵌套结构算法，暂不支持中文定义、路径字段访问或中文拥有结构直接try绑定。
实际 examples/nested-record 为独立跨模块包、原生和中文消费者。

## 0.82：拥有结构中的标量字段

覆盖0.81只拥有字段限制。拥有结构可混合固定宽度整数（i8/i16/i32/i64、
u8/u16/u32/u64）和 bool 与既有拥有叶及有限名义拥有子结构。
例如 `owned struct Batch { data:vec_u8, count:u32, active:bool }`。
必须含至少一个资源或拥有子结构；纯标量结构使用普通 value struct。
每结构16字段、全树8层及64个叶（标量与资源均计数），无递归。
不支持浮点、数组、普通 value struct、enum/outcome、借用值或指针字段。
浮点与其他复合值将另行验证布局/类型规则，而非默认为可存储。

- 构造 `Batch(move bytes,len(bytes),true)`：按声明顺序先计算全部标量
  初始化表达式一次并检查准确类型，然后检查所有资源来源及移动限制并转移。
  标量是值拷贝而不是 move，资源仍必须 explicit move；不能移动同一资源两次。
  在标量初始化阶段可读取尚未移动的资源；如果计算已经消耗某一预定资源，
  后续资源转移检查拒绝编译。没有部分初始化的拥有结构。
- 活跃对象的标量字段可精确读取/赋值，如 `batch.meta.active=false;`、
  `batch.count=batch.count+1u32;`。赋值不能改变字段类型，不能替换资源/子结构、
  不能借用标量字段或部分 move/free；根对象一旦移动/释放，任何路径访问拒绝。
  字段是普通值拷贝；无别名或隐式堆分配。移动整体继续遵守既有 affine 规则。
- LLVM 使用真实标量类型及现有资源descriptor的按序组合。传参、return move、
  owning outcome、try及嵌套读写都保留实际标量值。清理只处理拥有叶，
  忽略标量 slot，逆序释放；失败 outcome 非活动成功域零初始化不析构。
  非通用 C ABI、仍限hosted 64位、heap capability 不变。
- 预览包 interface schema1：值字段 `{"name":"count","value":"u32"}`，
  资源字段沿用 owner 形式，混合字段的顺序、类型、拥有种类纳入实际名义shape；
  旧纯拥有结构和先前嵌套摘要不变。形状修改为breaking。
- 中文继续经明确锁定的原生包拥有结果接口调用同一真实算法，暂不支持
  中文定义或直接读写结构字段。见 examples/mixed-record。

## 0.83：非逃逸只读拥有结构借用

`fn inspect(x:borrow Batch)->u32` 作为显式同步只读形参，调用
`inspect(borrow batch)`，允许原名义拥有结构或已有只读结构借用的再次借用。
跨模块用真实公开限定类型 `borrow alias.Batch`。同名/同布局不同名义类型不可替换。
可借整对象或嵌套拥有子树，重复共享借用、父子共享重叠可用；
同一调用参数计算与调用期间，对重叠任意资源叶的独占借用、写、移动或释放拒绝，
两个不相交子树/叶可独立借用。所有活跃资源叶保守登记 shared loan，
正常函数调用结束释放 loan，不转移所有权，不执行借用参数析构。
借用内可读标量和叶 len/索引、通过既有只读 buffer borrow API 继续同步处理；
不能写标量/资源字节，不能 mut reborrow、替换或移出资源、存储/复制/返回/延迟执行，
不能导出C ABI、与消费 owning 参数混用或进入并行worker。
首版不提供 mutable 整结构借用；含map字段（无只读map view）的整子树拒绝，
不过不含map的独立子树可借。类型和布局受既有8层/64叶限制与64位目标约束。

LLVM 使用独立只读聚合布局：普通标量按值快照、每资源叶只有指针和长度，
结构递归组合；不是复制拥有描述符或堆数据，没有新堆分配或额外析构。
调用方持有至同步调用完成的静态loan；非逃逸规则阻止别名改变数据和悬空。
ABI可在栈/寄存器移动元数据，不宣称完全零拷贝机器ABI；显式 unsafe 不在安全保证内。
只读借用本身不新增heap权限，若实际函数有其它能力则照常审计。
包接口schema1新形状 `{"borrow":"shared","type":{"nominal":"..."}}`，
实际声明形状纳入摘要；旧借用buffer和拥有记录接口摘要不变。
中文 `函数 查看(批次: 借用 数据.Batch) 返回 无符号整数`，
`数据.inspect(借用 批次)` 使用同一编译器；中文已绑定正确拥有结构或借用形参
可传递该视图，不支持中文结构字段声明/直接访问及可变整结构借用。
参见 examples/borrow-record。

## 0.84：整数类型参数化向量及泛型视图

`vec<T>` 是具体固定宽度整数拥有向量类型，`using rows:vec<i64> = vec::<i64>();`
构造空向量。T 可为 i8/i16/i32/i64/u8/u16/u32/u64 或 integer 域的函数类型参数；
bool、float、引用、结构、拥有资源、任意泛型类型不支持。vec 仍可用作普通函数/变量名；只在 using 的完整无参 vec::<T>() 初始化式中识别内置构造。
实际规范化内部类型 vec_i64 等，旧 vec_u8/i32/u32 完全同一种类型，原拥有结果签名
和接口摘要、旧构造和 ABI 保留；新宽度亦可用旧式 vec_i16 等拼写。

现有显式整数域函数单态实例化扩展到 `borrow [T]` / `borrow mut[T]`、
`outcome<vec<T>,u8>` 成功类型，以及本地 `vec::<T>()`。
类型参数必须出现在受支持签名中且为 integer 域，沿用既有最多2参数/512实例
及展开预算。普通泛型声明/显式调用不自动推断，仍不支持泛型自定义结构、
任意 T 容器、直接 leaf-owned 参数/返回或一般拥有型泛型。
类型严格区分有符号和无符号及元素宽度，即使实际大小一样不能混用。
跨包公开实例报告使用真实规范化的具体类型与原有域，旧摘要不变。

所有向量使用单一宽度参数化 runtime，1、2、4、8 字节的真实原生端序元素，
元数据仍 { ptr, i32 len, i32 cap }，len/cap 为元素数。
最大实际堆字节数为1 MiB，容量上限 1048576 / sizeof(T)；
上限校验在乘法/增长/分配前完成，realloc 失败不改指针/长度/容量/原数据。
旧byte与32-bit runtime 符号保留为统一实现包装。vec_push、vec_reserve、
vec_capacity、vec_clear、索引、同步借用和拥有结果沿用严格规则。
`vec_take(v)` 对全部整数宽度返回 `outcome<T,u8>`，空为 err(1u8)，
不改变容器。旧 u8 vec_pop 仍返回 legacy outcome；其它整数 vec_pop 返回 typed result。
栈临时值的真实位表示传入通用 runtime，不隐式转换符号或截断。
所有权、借用loan、整对象传播/析构和 heap capability 不变；仍hosted64位，
不可作为C ABI拥有聚合，不承诺通用资源容器。

中文可明确写 `向量<长整数>`、`向量<长整数>()`、`取末元素(数据)`、
`数据.make::<无符号长整数>(...)` 及共享借用 `借用 记录`。
旧中文向量别名保留，新增整数类型中文名明确。中文不直接声明泛型函数、
不支持可变向量借用中文语法、任意类型推断或拥有对象元素。
独立 SDK 示例 examples/generic-vector 由单一泛型工厂/最大值计算真实处理多宽度数据。

## 0.85：有限拥有 UTF-8 文本元素向量

`vec<string_utf8>` / `vec::<string_utf8>()` 是具体 LIFO 资源容器，
不是任意拥有类型 T。旧 integer-domain 泛型规则不扩展到资源类型。
容器拥有文本分配描述符，最多4096条及1MiB合计保留文本**容量**（非len），
另有最多4096个元数据描述符（64位目标上64KiB）。容器layout
{ ptr, i32 count, i32 cap, i32 retained_text_capacity }，区别于整数向量layout。

- `textvec_push_move(v,text)`：要求两个活跃指定类型的命名owner，独占访问；
  成功将真实字符串分配及长度/容量转入末元素，源descriptor明确置零，源绑定仍是
  活跃、可重新使用的空文本owner。失败（分配失败、元素数/总保留容量上限等）
  保持双方指针、长度、容量、数据不变。不是把源绑定静态标为 moved 的普通 move，
  是显式**分配所有权转移并重置源**；无隐式复制，也没有失败遗失owner。
- `textvec_pop_move(v,text)`：目的必须是真正无分配的空文本owner（包括之前
  成功转入被重置的源）。成功转移最后一项真实分配并清零槽、减少len及容量账本。
  空向量、已分配目的（即使len=0的 clear 后文本）等失败保留双方。无新分配、
  不释放目的既有数据。用户显式检查bool返回；可继续用现有新文本/同步借用API。
- `len`、`vec_capacity`、`vec_reserve`、`vec_clear` 保留相应容器意义。
  clear 逆序释放每个未取出元素并归零账本，保留容器元数据容量。
  `textvec_at_len(v,index)` 返回 `outcome<u32,u8>`（UTF-8字节长度，
  越界err1），`textvec_payload_capacity(v)` 返回总保留文本容量。
  禁止整数 vec_push/pop/take、直接索引/赋值、buffer borrow 或直接元素引用；
  安全提取后可同步借用实际文本。含该容器的子树不能整结构只读borrow。
- 整体 move、拥有结构字段及 `outcome<vec<string_utf8>,u8>`、try 支持
  正常跨函数/包所有权。逆序析构未取出文本后释放元数据，失败结果非活动成功域
  不解包不调用资源drop。全过程既有heap能力与loan规则，拒绝已移动、已释放、
  冲突借用、任意类型、部分move/FFI暴露。仍为hosted64位。
  原整数向量 ABI、类型、结果和包摘要保持；新类型规范化为 vec_string_utf8。
  未提供任意资源T、随机移除/元素借用、通用拥有容器或并发共享。
- 中文 `设 列表:向量<文本> = 向量<文本>()`、`转入文本(列表, 文本值)`、
  `取出文本(列表, 文本值)` 使用同一描述符转移及静态检查。
  示例 examples/text-vector 为真实锁定包中英文消费者，不消耗Token。

## 0.86：同步有界原生任务组

`parallel_map(worker, borrow inputs, borrow mut outputs, workers)`：
worker 必须是命名普通纯 `fn(u32)->u32`（可公开跨模块/包），
输入为只读 u32 view、输出为独占 u32 view，两者长度相等且最多4096元素，
workers 为 u32 且1..8。现有向量的安全同步借用和逐参数loan规则生效；
重叠输入与输出、第三方参数求值中试图写/借用重叠资源均拒绝。
任务worker沿用parallel2传递纯度检查：无拥有资源、借用外部数据、文件/网络/IO、
FFI、unsafe/defer、递归/嵌套并行，允许已验证数值泛型纯helper。
不提供闭包、共享可变状态、逃逸任务句柄、协程或一般并行资源转移。

- 返回 `outcome<u32,u8>`：成功值为完成元素数；错误1长度不等或超4096，
  错误2线程数不在1..8，错误3原生创建线程失败。优先检查形状，然后worker数；
  空输入输出在合法worker数下成功0且无线程。错误成功载荷零初始化。
- 实际创建 min(count,workers) 个 pthread，按连续不交叉索引范围分片，
  worker 每次仅以值接收 u32；每线程写独立调用栈暂存数组，最多4096×4=16KiB。
  所有已启动线程完成并由调用者同步 join 后，一次复制暂存结果到最终输出，
  因此结果按输入索引确定而非完成顺序。没有用于容器数据的额外堆分配；
  pthread 自身资源由OS管理。输出在错误1/2或部分创建失败3时完整不变，
  包括每个已完成的任务。失败时不再启动剩余任务，等待所有已启动任务join，
  无活线程或任务引用逃出作用域。退出时正常资源cleanup/try可用。
- 不提供取消、超时或一般异常恢复；worker仍需终止，若worker产生trap/除零，
  是进程级错误而非任务结果。pthread_join异常失败时进程fail-stop abort，
  不假装安全返回。不是通用线程模型或资源共享内存保证。
  仅hosted64位exe，旧parallel2 ABI与错误码保留；显式task.parallel能力沿用、
  不由依赖自动授权。
- 中文只在已明确声明task.parallel且固定锁定的普通包项目中调用已验证API，
  同一编译器审计真实能力。增加允许项而非自动赋权；原运行超时/输出上限保留。
  中文尚无直接可变borrow/任务组调用语法。实际独立包 examples/task-group，
  原生128条及独立11条对照，中文验证真实checksum。

## 0.87：有界 HTTP JSON 请求与响应

不新增关键字、核心 ABI 或 capability。Hosted `std:http.request_json(socket, borrow mut header, borrow mut body, before)` 使用现有绝对单调 deadline：GET成功返回0，POST成功返回实际JSON字节数（1–8192），失败为负HTTP状态；失败时缓冲区内容不保证，调用者不可据此处理数据。头最多2048B/32字段，必须完整CRLF、合法请求行、非重复头、local Host（localhost或127.0.0.1可选合法数字端口），POST仅规范十进制Content-Length与application/json（无参数），不接受TE、Content-Encoding、Expect、Origin、非ASCII/编码路径。分片读取同一deadline，EOF或无效JSON=400、超时408、超量413/431、媒体415、Expect417、无效方法405（坏分帧优先400）；仅每连接一请求，必须关闭，不执行尾随或pipeline请求。JSON文法/UTF8复用std:json，重复JSON对象键策略由业务查询决定，非schema校验。
`respond_json(socket, borrow body, size, before)` 先验证完整JSON和8192B边界，再精确字节Content-Length与JSON/no-store/nosniff响应；0完成、-2无效未发送、-1传输失败可能部分发送。调用方须关闭连接，错误响应可用respond_json_error。既有GET-only request/route_is/query_u32/response ABI及语义不变。仅net.loopback现有显式能力，非TLS/CORS/auth/公网或生产HTTP框架。

## 0.88：本机参数化 SQLite

Hosted `std:sqlite`（系统SQLite ≥3.31）导入才会链接SQLite。项目需显式 `db.local` capability，legacy未声明项目不得使用新模块；direct CLI源编译与以前原生工具一样由用户显式执行，非OS沙箱。包不能授予根权限。core/kernel/user/shared不支持。Linux runtime SONAME与Mac系统库，不打包SQLite引擎。
`open(borrow name)` 返回正连接token或负错误；单连接，用户私有cwd (owner有效uid且无组/其他权限)，ASCII basename .db、≤64B；0600独占创建新文件，现存文件须regular/owner/single-link/private/≤16MiB，拒绝sidecar和链接，NOFOLLOW。受信本机目录和数据库，不保证任意同权限竞争或恶意库文件隔离；失败可能留下已新建的空文件，旧文件不自动清理。无自动恢复残留journal/wal/shm。
`prepare(db,borrow sql)` 完整UTF8、≤4096B、无NUL、仅一语句；只接受匿名?最多16，禁止ATTACH/用户PRAGMA/extension/触发器等，主库普通表和少量确定函数/SQL事务允许。SQLite防御模式、trusted_schema关闭。token为generation checked的非所有权整数句柄（非raw指针）；最多8语句，`bind_i32/bind_null/bind_text` 1-based字段，0正确、负错误，文本拷贝且保留NUL/UTF8、≤4096B。全部参数显式绑定才能step。step=1行、0完成、负错误；单次执行，结束不可重step、不能重绑。每次step VM预算和250ms busy timeout，非全查询deadline或安全资源沙箱。column kind 1整数/2REAL/3TEXT/4BLOB/5NULL；read_i32 exact dynamic integer+range，read_text exact bounded UTF8、0-based列、typed outcome，NULL独立。失败弃输出；文本超出目标不会截断。finalize消耗有效语句即使返回上次执行错误；close拒绝仍活跃语句，成功关闭回滚未提交事务。错误-1无效/-2路径/-3忙/-4上限，-100-SQLite rc引擎错误；read typed errors见模块注释。无自动析构句柄，必须显式关闭；异常终止只依赖OS/SQLite本身。无需新核心语法或业务内置关键字。

## 0.89：应用层组合验收

无新核心语法/ABI/capability。独立 `std:jsonwrite` 模块为有界堆拥有字符串序列化（使用heap能力）：`quote(borrow bytes)->outcome<string_utf8,u8>` 输入完整UTF8≤1024B，合法Unicode原样、控制字符含NUL转义、双引号/反斜杠转义、无隐式normalize；error1无效/超边界、2分配失败。integer(i32)产生精确ASCII十进制，含MIN/MAX，error2分配失败。独立模块不改变旧allocation-free std:json解析与core profile。HTTP respond_json_status(socket,status,borrow body,size,before)仅200/201，旧respond_json为200同语义，响应先校验完整JSON/8KiB和状态，无效-2、传输失败-1可能部分输出；respond_json_error扩403/409。其余原0.87/0.88合同不变。
recordcrud@1.0.0 是普通示例包，不属于语言内核。真实DB数据层与HTTP路由分离、根项目net.loopback/db.local双授权、参数绑定及BEGIN IMMEDIATE事务覆盖存在性判断与变更；独立native重启读已提交合成数据，中文明确选择变更模式、临时运行不自动持久化回实际项目。详见 [应用合同](examples/record-crud/README.md)，非公网HTTP/auth/远程数据库或生产商用承诺。

## 0.90：显式本机 HTTP(S) JSON 客户端
Hosted std:httpclient 依赖系统 libcurl ≥7.85（实际须支持CAINFO_BLOB及所需TLS功能），仅导入时链接，core/kernel/user/shared不支持。项目明确 net.loopback.client，新模块拒绝无能力声明的legacy项目，net.loopback服务器能力不等价；direct CLI仍由用户显式执行，不是OS沙箱。中文锁定Project run必须 --connect 与能力匹配，当前与--serve互斥，保留5s/64KiB约束。不使用AI Token或新语言语法。
`request(tls:bool,post:bool,port:i32,path:borrow [u8],body:borrow [u8],ca:borrow [u8])->outcome<Reply,u8>`，Reply nominal owned status:i32+UTF8 body。固定localhost解析127.0.0.1且socket实际目的地址/端口检查；路径正则受限ASCII origin-form≤256B，禁止URI/编码/双斜线/相对段/fragment等；GET无body/POST完整JSON≤8192B，HTTPS明确非空公开CA PEM≤16KiB，无跳验证/自动降级。TLS≥1.2、正常链/hostname/有效期验证；禁代理/redirect、NETRC、TLS key log、自动重试、用户自定义header/凭据。连接1.5s总3s，每次新连接清理、不持有句柄。
响应HTTP/1.0或1.1、单一最终状态200–599除3xx、≤4096B头/32字段、唯一Content-Length 1–8192B和JSON Content-Type（可选精确charset=utf-8），拒绝TE、编码、无效分帧/不完整/超量；完整JSON+UTF8才发布owned Reply。4xx/5xx状态如满足合同可返回，由应用判断。错误1输入/协议/重定向，2 TLS验证或配置，3超时，4传输/初始化，5容量，6响应JSON无效，7分配。失败无部分响应值，正常退出清理桥临时缓冲区。只在本机，不能声称互联网HTTP、SSE/生产安全、身份/授权或模型服务。详见[本机实验](examples/http-client/README.md)。

## 0.91：普通模型协议包应用验证
无新核心语法/ABI/capability。纯std:json.array_at(borrow bytes,at,end,index:u32)->u32返回零基元素的实际字节offset，先完整校验array value（与已有value_end边界一致），越界absent()、非法类型/数据/bounds invalid()；不分配、不改变旧array_count/member/核心profile。
std:httpclient.bearer_valid检查1–512B ASCII b64token字符集、尾部padding，拒绝空白/控制/NUL/注入；request_bearer(port,path,body,ca,token)为HTTPS POST显式借用，沿用0.90本机地址/正常TLS/JSON/deadline/禁redirect代理日志及根net.loopback.client，不使用系统环境凭据。新增header自有副本/暂存清除，不承诺OS/TLS引擎/调用者内存擦除。原request签名及匿名语义不变。无任意header、HTTP明文认证、公网、真实token接受UI。模型client软件包独立，使用合成OpenAI-compatible单system+user、非stream、单choice子集，严格model/index/assistant content/finish/usage一致，名义typed Fault/owned Completion，不承诺真实模型协议全部语义。

## 0.92：可选真实本机 MySQL prepared CRUD
Hosted std:mysql 依赖已存在Oracle MySQL 8.x mysql_config+headers+client库，仅导入时链接；source check/lock与LSP可在缺依赖时完成，native build明确拒绝、不安装，core/kernel/user/shared不支持。新能力db.mysql.local需根项目明确声明，legacy未声明不可用，SQLite db.local不能替代。中文锁定project允许显式新能力与用户选定socket，不搜默认服务。
open(socket,user,password,schema)均同步共享byte borrow，显式绝对canonical私有Unix socket且本人owned/private parent/S_ISSOCK/single-link、.sock basename，MYSQL_PROTOCOL_SOCKET强制无TCP，禁local infile/cleartext，UTF8，用户名/schema ASCII标识、密码非空受限ASCII，无码读取环境/默认配置或日志。信任用户选定socket/server，不抵抗同权限路径竞态或恶意server。自有暂存清理，无lib/调用者秘密完全擦除保证。进程最多8个connection，每个连接一个活动stmt，独立generation checked tokens；begin/commit/rollback、close拒绝活跃stmt并回滚未提交事务。prepare只受限ASCII单表参数化CRUD，SELECT显式列、可选多个 AND 连接的等值 WHERE 条件、ORDER BY、强制 LIMIT 1–128 及可选 OFFSET ?；INSERT列/匿名？、UPDATE等值参数SET+WHERE、DELETE等值WHERE；8列/参数、SQL≤4096B，无DDL/函数/引号/注释/多语句/跨schema。参数1-based 全显式bind_i32/bind_textUTF8≤4096B含NUL/bind_null，step单次执行 1 row/0 done/负错误，限制128行；列0-based，kind整数1/文本3/NULL5，read_i32不隐式转类型、溢出拒绝、read_text严格UTF8/容量，失败弃输出；affected仅成功DML；finalize消耗stmt，close必须显式。不支持任意 SQL、结果截断或多线程并行访问。pool_open、acquire、release、pool_size、pool_close 提供同步连接池，归还前须释放语句，归还成功后旧句柄失效。open_tls 和 pool_open_tls 使用显式主机、端口及 CA 文件，校验服务器身份。项目额外声明 db.mysql.tls，中文项目 run 另需 --mysql-tls。2s connect/read/write单项超时，非全查询deadline。错误-1invalid/-2path/-3busy/-4limit/-1000-native error，typed读取err见模块。独立fixture使用全新私有datadir与最小账号、真实Unix socket禁网络/mysqlx；禁止操作已有服务。详见[真实记录包](examples/mysql-records/README.md)。

## 0.93：可选 hosted std:desktop
`std:desktop` 仅hosted本机Mac/Linux可执行文件链接既有SDL2，core/kernel/user/shared拒绝。项目显式 `ui.desktop`，无声明legacy project拒绝导入新模块；普通包不能授予根权限。中文锁定run新增显式 `--desktop`，与本机服务/客户端运行互斥，仍受5秒/64KiB约束。直接CLI编译执行仍为用户明确行为，并非OS沙箱。单主线程/单固定尺寸窗口，显式generation handle、close和正常退出兜底；SDL事件与自己画布操作限界，文本默认关闭/显式启用/过期快照清除， UTF8≤31字节，不能暗示全部键或可靠事件投递；见[接口严格限制](examples/desktop-canvas/README.md)。非屏幕捕获、无音频/clipboard/全局事件/真实凭据/网络/多窗口，不支持完整GUI布局、任意图形和UI自动化。所有权类型与既有核心ABI不变。

## 0.94：显式私有输入与配置化桌面组合
Hosted `std:io.open_private_arg(index,max_bytes)` 仅明确绝对argv路径，当前UID私有无group/other访问canonical父目录与regular单链接文件，no-follow目录/文件描述符，不读环境/默认凭据，不主动写，最大1MiB输入初始大小，实际调用方须继续有界读取并close。generation IO句柄沿用已有规则。项目根必须明确args/file.read/file.private.read（legacy未声明此调用拒绝），旧普通open_arg权限及ABI不变；不保证恶意同UID并发或系统级沙箱和安全擦除。中文锁定run新增--private-read，与根file.private.read匹配；允许明确--connect和--desktop一起，--serve仍互斥，保留5s/64KiB。当前中文file.read许可只与file.private.read明确合同组合。std:desktop.blit_mask纯Moraine复用画布，128×128 byte mask，0透明/1填充，预验证范围、长度、值，底层失败须重绘，ui.desktop权限不变。模型配置、公开JSON与单独凭据、真实合成TLS客户端和窗口事件组合属于普通包，不增加语言业务语法，见[应用合同](examples/configured-desktop/README.md)。窗口角色/状态真实、回复终端数据，暂无字体和异步调用。

## 0.95：可选 hosted std:desktoptext
导入时链接已有Mac CoreText/CoreGraphics/CoreFoundation或Linux Pango/Cairo/Fontconfig/GObject公开opaque ABI，依赖std:desktop；未导入不增字体链接。根ui.desktop，旧权限/所有权/ABI不变；core/kernel/user/shared不支持。仅调用者已有有效主线程自有窗口，measure(window,w,h,font,text,metrics)/draw(window,x,y,w,h,font,rgba,text,metrics)，text显式只读UTF8借用，metrics为caller-owned mutable i32向量至少5项：完整逻辑宽/高/行数、backend缺字glyph数、是否裁切0/1。无效/错误返回负数且metrics不变，0有效；绘制失败调用方须重绘。UTF8≤4096字节（允许空、LF/TAB，拒绝NUL及其他C0/C1控制），字体8–48像素，矩形≤1024×768且在本窗口内；换行采用backend原生布局，超高/宽通过own texture矩形裁切，可能裁半行、指标明确；RGBA透明alpha合成（普通字形使用指定RGB；系统彩色glyph可用时保留原色，RGBA opacity对全部生效），不读取屏幕。不提供任意系统/私有字体路径、字体文件扫描、跨平台完整emoji覆盖、富文本、光标/选区/完整IME；不同字体/平台行距/fallback/缺字统计不同，缺字数是backend glyph诊断而非完整Unicode覆盖保证。Linux使用明确已安装系统字体文件允许清单和明确的系统bitmap缩放/emoji family规则，不递归搜索用户字体目录；Mac调用系统UI字体与OS fallback，不直接读或选择私有字体文件，系统字体管理器的内部缓存行为不由语言控制。空文本metrics全0且不改像素。示例普通包petdemo1.1.0实际显示输入/合成TLS回复；应用显示替换控制/Bidi格式字符并有界裁切，终端保留安全JSON字符串；网络仍同步。

## 0.96：宿主本机 HTTP 协作式非阻塞任务

`std:httpclient` 原同步 API 不变。新 `start(tls,post,port,path,body,ca)` 与
`start_bearer(port,path,body,ca,token)` 返回 `outcome<i32,u8>`。
借用输入当次调用内按原有字节限制检查并复制；调用结束后源 owner 可修改/释放。
启动仅登记任务和初始化原生传输，不隐式发包；`poll(handle,wait_ms)` 推进共同的
libcurl multi 引擎，0 不等待 socket readiness，1..250 显式有界等待，返回 0 pending、
1 terminal、负值无效请求。TLS/JSON原生库和调度仍可能耗时，不承诺硬实时。
最多两个在途或完成未提取的 generation slot，不隐式排队/重试。
自 start 计 monotonic 三秒期限，即使未 poll；无后台网络工作或跨线程共享权限。

`take(handle)` 返回原拥有型 Response/Error；pending err(9) 不消费；terminal
消费一次并使 handle 失效。`cancel(handle)` 把 pending 置 err(8)，断开 easy handle，
完成状态不被重写；`close(handle)` 丢弃结果或断开 pending 并使 handle 失效。
二者返回 0 成功或负数无效。err(10) stale、err(11) slots full。
三秒超时沿用 err(3)。正常退出回收剩余传输；取消不撤销已经送达服务的请求/副作用。
仅主线程，句柄不是可任意跨线程的 owner；禁止 effect 进入已有 pure parallel
worker。没有 general async/await、线程共享或跨调用逃逸借用。

沿用根 `net.loopback.client` 权限与原有 TLS/host/CA/端口/路径、数据长度、
响应分帧和 JSON 验证；无 proxy/redirect/外部地址/隐式读取凭据。自有 bearer
暂存及 Authorization header 副本适时清零，不保证 libcurl、OS 或调用者内存完全擦除。
应用的可复用 modelclient@1.1.0 为同一传输接口提供 typed Completion/Fault，
petdemo@1.2.0 通过 SDL 事件循环驱动，仍为独立包；没有新增语言专用语法。

## 0.97：宿主有界 RGBA8/PNG 与一轮上下文应用
std:desktop.blit_rgba(window,x,y,w,h,borrow bytes) 接受 1..256 像素每轴、准确 w*h*4 字节 straight RGBA8，完整落入自身窗口；统一转 SDL RGBA8888 并 alpha blend。不保存借用，不读取文件/其他窗口。
blit_png(window,x,y,borrow png) 解码严格非交错8-bit RGBA PNG子集：1..256像素每轴、编码≤1MiB、≤256chunks、必需按序IHDR/连续IDAT/IEND；校验全部CRC、唯一有效zlib stream、解压准确长度、滤波0..4。其他块/颜色格式/交错/尾部数据均拒绝；不声称通常PNG全集。完整验证在绘制前，0成功、-1非法或未支持、-2原生资源/绘制失败（应重新绘制）。SDL与系统zlib为已存在可选宿主依赖；无新增 capability（ui.desktop），没有原始指针、隐式读文件或私有素材。
普通 modelclient@1.2.0 提供 start_turn 显式一对有界历史+新输入，旧API原样。petdemo@1.3.0 负责中文/英文应用、真实SDL Send/Cancel/Reset/Backspace、最近一次成功对话内存保留；超长回复显示但清历史，失败不替换历史。语言内核不增加宠物或模型语法。

#### Opt-in local REST (preview 0.99)

The legacy GET and GET/POST APIs retain their request and error contracts. The independent `request_rest` and incremental `rest_header_byte` / `rest_body_size` accept exact uppercase GET, POST, PUT, PATCH and DELETE. POST/PUT/PATCH require a nonempty validated JSON document (1–8192 bytes) with canonical Content-Length and application/json. GET rejects Content-Length; DELETE accepts absent length or canonical zero only. All existing local Host, Origin, Content-Encoding, TE, Expect, duplicate-header, 2048-byte header and deadline restrictions apply. The caller closes each connection after one response and must never dispatch on a negative result or on an incomplete body. `rest_method` returns 1–5 respectively, but only validates the header, not the body. REST target accessors require a previously validated request, preserve the strict query grammar, and do not decode or normalize targets; `rest_path_u32` matches an exact slash-terminated prefix and one bounded unsigned decimal segment, returning typed errors 1 (prefix mismatch), 2 (malformed), 3 (numeric overflow). `respond_rest_error` advertises all five methods on 405, and is appropriate only for a service supporting all five; application resources can advertise narrower methods. No public bind, TLS listener, CORS, proxying, pipelining, authentication or production guarantees are added.

#### Encoded multi-field local REST queries (0.99.3 preview)

An additional explicit opt-in framing API, `request_rest_query` (and incremental
`rest_query_header_byte` followed by `rest_query_body_size`), keeps the
existing strict REST, GET/POST and GET contracts. Only the query after the
first literal '?' is decoded, never the path, by exactly one application/x-www-form-urlencoded
style pass: %HH to a byte, plus to space. Maximum 16 fields, literal
ASCII alphanumeric/underscore/hyphen keys 1–64 bytes, case-sensitive unique
keys; decoded values 0–256 bytes, strict UTF-8 and the existing single-line
text policy. No empty query, missing equals, trailing separator, ambiguous
duplicate, malformed escape, raw fragment or backslash. Every field is validated
before dispatch, including unrequested fields. Invalid targets return 400,
bounds 413, allocation failure 503. Existing local Host/Origin, no alternate
body framing, JSON and absolute deadline contracts still apply. The explicit
query API can use bounded heap scratch. `rest_query_method` checks the
header only; body completion must precede dispatch. `rest_query_value`
returns typed success length or errors 1 (missing), 2 (invalid), 3 (limit),
4 (allocation), and leaves caller output unchanged on errors.
`rest_query_number` parses a selected decoded value as at most ten unsigned
decimal digits, checking u32 overflow. No path decoding, unrestricted URI
parser, external networking, framework or production security claim.

#### Exact signed/unsigned 64-bit decimal and database integers (0.99.4 preview)

The allocation-free text decimal APIs parse the full i64/u64 domains with
syntax/range outcomes and no float/locale conversion. JSON integer accessors
validate the numeric token and following structural delimiter, reject exponent
or fraction, and preserve signs/overflow rules; callers must first validate
the entire JSON document. The owned JSON integer writers produce exact
decimal bytes (not IEEE-754 values). Large integers exchanged with
JavaScript should be encoded as strings when the schema requires exact
precision beyond Number's safe range. SQLite binds and reads the complete
signed INTEGER domain via sqlite3_bind_int64 and a separate exact column-type
check; MySQL uses signed/unsigned MYSQL_TYPE_LONGLONG bindings and explicit
validity checks separate from value bits, including signed MIN and unsigned
MAX. Existing i32 behavior, database capabilities, isolated local connection
policy and prepared statements are preserved. No new network/DDL permissions.


### Hosted 本机受限服务工作进程

`std:net.worker_start(listener, token)` 需要显式 `net.loopback` 和 `task.worker`，仅接受通过 claim 的本机流。1 表示父端移交完成（不得继续使用 token），0 表示子端独占流，负值表示失败、原流仍属父端。固定两个工作进程；不得嵌套派发。调用项目不得混合线程并行、任意 FFI/unsafe、桌面、外部客户端、SQLite 或远程 MySQL TLS。父端必须保持单线程、在初始化 MySQL 客户端前派发，且不能带打开的标准文件、目录或原子写入句柄。此为项目内能力审计与受限 Unix 进程机制，不是 OS 安全沙箱。

`worker_finish(method,status)` 仅子进程使用：输出一条不含请求或凭据的访问日志后结束本进程；父程序不得使用它代替普通返回。`worker_log` 输出同结构日志，`worker_drain` 等待至多 5 秒并回收自身工作进程。父端负责会话与接纳决策；子进程拥有独立 MySQL 客户端和事务，不共享数据库句柄。调用者负责请求、权限和事务逻辑。参见 [中文后台示例](examples/web/README.md#有界并行业务处理)。

### 本机 TLS 部署与 readiness

`moraine web serve` 属于 SDK 运维层，不增加语言语法，不改变原生网络边界。受信外部 Nginx 在独立临时前缀内仅绑定 127.0.0.1；后端保持 loopback，配置与证书私钥输入经过显式文件权限校验、私有快照，HTTPS 启动探针严格验证证书链与目标主机名。代理只传必要头，拒绝 chunked 与超过既有 8192B 请求体，禁止失败重放。管理员模板的 `/health` 是父端 liveness，`/ready` 是有界子进程实际数据库表探针，失败或满载为503。两个路径为运维保留，不得作为业务路由重定义。详见 [部署手册](examples/web/README.md#https-本机安全部署)。不承诺公网、多租户、ACME 续期或生产安全认证。

## 0.182.0 跨模块静态约束

`pub trait` 的每个实现函数都必须公开，声明模块检查签名。消费模块先导入，再以 `别名.特征名` 限定类型参数。实例集合由声明模块确定，调用经普通模块可见性检查并计入泛型展开限制。当前仅原生语法，不承诺包接口清单的特征兼容性检查。

## 0.183.0 parallel_pipe

`parallel_pipe(produce,consume,borrow src,borrow mut dst,capacity)` 由一个生产线程和调用线程分别执行两个纯 u32 到 u32 的函数。通道随本次调用创建和销毁，没有可逃逸的端点。沿用 parallel_map 的目标限制、task.parallel、借用检查与返回类型，容量 1..4096。失败不提交输出，工作函数须自行保证终止。

## 0.186.0 消息通道

64 位宿主项目声明 task.parallel。channel_open(capacity) 接受 u32，返回进程内 u32 句柄。channel_send(handle,value)、channel_close(handle)、channel_drop(handle) 返回 i32 状态，成功为 0。channel_receive(handle) 返回 outcome<u32,u8>。容量、生命周期和错误码见[示例](examples/zh-systems/README.md)。

## 0.187.0 异步投递

task_submit(worker,input,handle) 只接受纯 u32 到 u32 的命名函数，最多八个在途任务，返回 i32。channel_wait(handle) 在通道空且仍有在途任务时等待，返回 outcome<u32,u8>。投递成功的任务持有槽位直到结果入队。关闭只阻止新投递。线程安全不保证任务自行终止。

## 0.188.0 整数最小堆

heap_push(queue,value) 和 heap_take(queue) 复用整数向量的独占访问检查、元素类型与容量上限。前者返回布尔，后者返回 outcome<T,u8>。从空向量起按最小堆操作维护堆序，类型系统不阻止混用其他向量操作。比较按元素的有符号性进行，调整堆序需要 O(log n) 次比较。

## 0.191.0 通道取消

channel_timeout(handle,ms) 使用 u32 毫秒和系统实时时钟的绝对截止时间，时钟校准可能改变实际等待时间。仅在有任务且暂无消息时等待。channel_cancel(handle) 关闭投递并请求取消，task_cancelled() 只在被取消的异步任务线程内返回真。取消完成的终态错误为 6。

## 0.192.0 独立优先队列

`using q=priority::<i32>();` 声明局部独占队列，支持八种具体整数类型。heap_push、heap_take 和 len 可用。普通向量修改、下标及缓冲区借用被拒绝。移动保留类型，离开作用域自动释放。

## 0.193.0 局部独占盒

`using a=box::<i64>();` 创建空盒。box_set、box_get、box_take 分别写入、读取、取出标量。取出保留存储供后续写入。使用 `using b=move a;` 转移所有权，禁止复制、下标操作和缓冲区借用。离开作用域自动释放。

## 0.196.0 容器的拥有结果

`outcome<box_i64,u8>` 和 `outcome<priority_i32,u8>` 的成功分支分别拥有独占盒和优先队列。类型前缀 `box_`、`priority_` 与八种具体整数类型组合成保留类型名。成功构造需要同类、同宽度、同符号的容器。例如 `return ok::<box_i64,u8>(move b);`。结果可作为函数参数和返回值传递。消费结果后，成功分支恢复容器原有操作限制，离开作用域时释放未转交的资源。失败分支不持有容器。

## 0.197.0 单任务取消

`task_start(worker, input, channel)` 返回 `outcome<u32,u8>`，要求与 `task_submit` 相同的纯工作函数和两个 u32 参数。两种提交共享 8 个异步槽位。失败码为 1 无效通道、2 容量已满、3 通道关闭、4 资源或编号耗尽。成功返回非零任务号，与通道号共用进程内单调编号，不回收。

`task_cancel(ticket)` 返回 i32。运行库在同一把锁下决定取消或投递。任务仍在登记时返回 0，重复请求也返回 0。任务已结束、编号为零或未知时返回 1。取消不撤回已投递消息，不关闭通道。开始前收到取消可直接跳过工作函数。已开始的任务通过 `task_cancelled()` 检查单任务或整通道取消。取消后的返回值被丢弃，工作线程结束时才归还容量并唤醒等待方。上述操作要求 `task.parallel`。

## 0.198.0 HTTPS 下载

同一轮 SDK 或仓库下载可在原固定地址上复用连接。单次套接字操作超时 12 秒。遇到超时或连接意外断开，关闭旧连接，丢弃未完成的响应，用新连接从头再请求一次。证书、HTTP 状态、响应格式、摘要或签名错误不触发重试。官方 SDK 和官方扩展仓库下载阶段各为 180 秒，其他来源各为 60 秒。阶段总时限覆盖重试，触发后不再重试。

官方站点在一次解析中校验全部 IPv4 地址。若结果中包含已知的官方地址，会优先使用它；重试时可切换到同批校验过的另一地址，仍按原域名验证证书。

## 0.200.0 有界任务调度

`task_schedule(worker, input, channel)` 与 `task_start` 使用相同的纯工作函数签名、任务号、权限和返回类型。进程内异步任务共享 8 个执行槽位。槽位全部占用时，只有 task_schedule 可进入最多 64 项的全局等待队列。任务进入队列时即预留目标通道容量。通道无空间返回错误 2，通道已关闭返回 3，排队资源耗尽返回 4。

0.209.0 起，空闲线程按通道槽位轮转领取等待任务，同一通道内先入先出。完成顺序不保证。取消尚未领取的任务立即撤销预留并使任务号失效。已领取的任务遵循协作取消规则。关闭通道后继续处理已受理任务，取消通道则移除其排队任务并通知运行中任务。

## 0.201.0 整数域容器

`box::<T>()` 与 `priority::<T>()` 可使用整数域参数。结果类型可写作 `outcome<box<T>,u8>` 和 `outcome<priority<T>,u8>`。实例化后与相应具体类型的拥有结果相同。浮点域和包含浮点的 number 域不适用。

### 0.204 · Shared container parameters

A parameter of type `borrow priority<i32>` or `borrow box<i32>` takes
`borrow q` for the duration of the call. Integer generic parameters are allowed.
`heap_peek(q)` returns the same typed outcome as `heap_take(q)` without
removing the minimum. Shared views allow reads and shared reborrows.
They cannot be stored, returned, freed or moved.

### 0.205 · Exclusive container parameters

`borrow mut priority<T>` and `borrow mut box<T>` permit mutation of the
caller's descriptor via `borrow mut q`. Exclusive loans exclude all other
loans of the same container for the call. Reborrowing may reduce permissions.
Even exclusive borrowers cannot move or free the container.
