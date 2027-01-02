# Moraine 标准库与应用生态（0.44 预览）

## 0.164–0.174 通用编程开发版

[系统编程手册](examples/systems/README.md)附可运行命令和错误边界。文件和网络句柄沿用既有生命周期。

| 接口 | 使用范围 |
|---|---|
| std:fs.mkdir_arg、copy_arg、move_arg | 目录内单层名称，目标必须不存在 |
| std:cli.env_byte、capture、output_byte | 环境查询及同步子进程管道，分别需要 env.read 和 process.spawn |
| map_next、map_key、set_insert | u32 键值映射上的迭代与集合插入 |
| std:net.udp_bind、udp_receive、udp_peer、udp_send | IPv4 回环、单包 1200 字节上限 |
| std:ws.upgrade、std:net.ws_receive、ws_send | 本机工具握手及二进制消息，支持分片，最多 1200 字节 |
| std:net.receive_record、send_record | 两字节大端长度，最多 1200 字节 |
| std:net.ws_message、ws_write、ws_close、packet_size | UTF-8 文本、二进制消息、关闭握手和当前数据长度 |
| std:fs.send_file、receive_file | 本机目录参数指定的普通文件，最大 1 MiB，接收不覆盖已有目标 |
| std:cli.port_arg | 从命令行读取 1～65535 的十进制端口，非法返回 -1 |
| std:desktop.button_bar、bar_hit、bar_click | SDL2 主线程的等宽按钮组 |

## 0.163.0 · HTTP JSON 状态与项目响应处理

`http.respond_json_status` 先验证长度和 JSON，再写固定状态行和响应头。可用 200、201、400、401、403、404、409、413、415、417、422、429、500、503。401 保留 WWW-Authenticate，429 和 503 保留 Retry-After。返回 0 表示成功，-2 表示发送前拒绝，-1 表示传输失败且可能已发送部分内容。405 由 Web 的 reject_method 写 Allow 后完成正文。Web 0.14.0 的 json_response 发送原始 JSON，respond 经项目处理函数包装。

分层原则：

| 层 | 职责 |
|---|---|
| 语言/编译器 | 固定标量、分支、类型、所有权与借用、能力审计、LLVM IR 和受控 ABI |
| 纯计算标准库 | std:core、stats、text、utf8、json：无宿主 I/O，使用明确的借用、长度和返回类型 |
| Hosted 基础接口 | std:io、fs、net：已存在的有限 OS ABI；文件/目录、IPv4 loopback |
| Hosted 应用接口 | std:cli、http：纯 Moraine 调用已有接口；不为每个业务 API 增加 builtin 或 C 包装 |
| 独立应用包 | 业务 schema、策略、复用算法；通过 .morpkg、显式共享缓存与锁分发；不会隐式授予能力 |

## 原生示例：morreport

在 SDK 根目录运行：

```sh
SDK="$(pwd)"
work="$(mktemp -d)"
cp -R "$SDK/examples/morreport" "$work/demo"
cd "$work/demo"
"$SDK/moraine" package pack --project report -o report.morpkg
"$SDK/moraine" package cache-add --cache cache report.morpkg
"$SDK/moraine" package resolve --project app --cache cache
"$SDK/moraine" project lock --project app
"$SDK/moraine" project test --locked --project app
printf '{"count":42,"enabled":true}\n' > "$work/config.json"
"$SDK/moraine" project run --locked --project app -- --label '中文😀' "$work/config.json"
"$SDK/moraine" project run --locked --project app -- --quiet "$work/config.json"
```

输出分别是 `label=中文😀 total=42`、`42`。count 必须为 0..1000000000 的 i32 整数，enabled 必须为布尔；false 输出 0。拒绝重复的选中键、缺失/错型、超限、非法 JSON；其他字段允许。report.total 是可在其他程序中独立调用的纯借用 API，返回 typed outcome；不读文件或输出，不要求 FFI。

### CLI 合约

`morreport [--label TEXT|--quiet] [--] CONFIG`：最多63实参、单文件位置（选项可在路径前后），--help 单独使用。--label 和 --quiet 互斥且不可重复；值用独立 token、不接受以 '-' 起始或空标签，拒绝未知/重复/缺失参数。-- 后所有 token 均为位置，恰好一个文件；可访问以 '-' 开始的文件名。标签最多4096字节，严格 UTF-8，保留组合字符及 emoji；拒绝 C0/C1 控制字符及 Unicode 行/段分隔符，不是不受信文字的通用显示安全机制。不支持 =、短选项组合、自动 schema、Unicode normalization 或 grapheme 计数。

配置最多65536字节（恰好上限可读）；读取后显式关闭；不隐式写入或联网。退出：0 成功，2 参数/标签错误，3 打开/读/关闭失败，4 JSON 语法错误，5 输入过大，6 内存/输出错误，7 schema或数值上限错误。stdout 数据，stderr 参数提示。根声明 args/file.read/heap/stdout/stderr；现有 io 流审计保守列两种输出。std:cli 分类/值索引/label 校验和 std:io.read_all 可在其他工具复用。

## 成熟化路线

下一步实际 loopback HTTP 服务与独立 C ABI 库，完善可重用路由、JSON/错误与应用测试接口；然后跨平台 OS 能力、标准库稳定性、文档、完整运行时/调试测试、可信包来源/签名/Registry。仍缺成熟 TLS、数据库、通用网络/并发、通用泛型与序列化、GUI、强稳定 ABI、生产安全审计。现有能力不是 OS 沙箱；暂不建设 AI 插件或远程服务。

## 0.45 实际本机 API 服务

```sh
SDK="$(pwd)"
work="$(mktemp -d)"
cp -R "$SDK/examples/morapi" "$work/demo"
cd "$work/demo"
"$SDK/moraine" package pack --project square -o square.morpkg
"$SDK/moraine" package cache-add --cache cache square.morpkg
"$SDK/moraine" package resolve --project app --cache cache
"$SDK/moraine" project lock --project app
"$SDK/moraine" project test --locked --project app
"$SDK/moraine" project run --locked --project app -- 0 3
```

port=实际端口。另一个终端只访问 127.0.0.1:端口，用浏览器/curl：

- GET /health → 200 `{"ok":1}`
- GET /api/square?n=42 → 200 `{"result":1764}`
- GET /api/square?n=65536 → 400
- 未知路由 → 404。GET 不接受任何请求体 framing；非 GET 无体请求 → 405。
- 每服务进程最多1..64个连接（默认1），等待连接15秒、读请求2秒同一deadline、写1秒；处理数达到后退出、关闭监听。连接错误不自动重试。顺序服务，不宣称并行 HTTP 框架。附带业务包 square.checked 只做安全 u32 数值运算，应用由根配置授予 args,heap,net.loopback,stdout,stderr；不授予 file.read/write、ffi 或任意网络。HTTP 标准库不为应用新增 compiler builtin。支持范围与限制见 SPEC。实际开发用安全受控 loopback；不监听外部、不做TLS/代理/POST。

## 0.46：给 C/C++ 工程使用 Moraine 静态库

```sh
SDK="$(pwd)"
work="$(mktemp -d)"
cp -R "$SDK/examples/morcalc" "$work/demo"
cd "$work/demo"
"$SDK/moraine" package pack --project math -o math.morpkg
"$SDK/moraine" package cache-add --cache cache math.morpkg
"$SDK/moraine" package resolve --project library --cache cache
"$SDK/moraine" project lock --project library
library=$("$SDK/moraine" project build --library --locked --project library)
bundle=$(dirname "$library")
cc -std=c11 -I "$bundle" consumer.c "$library" -o "$work/consumer"
"$work/consumer"
```

实际输出：
```text
square(42)=1764
square(65535)=4294836225
square(65536)=-1
```

也可 `moraine project init --template c-library --project NEW_DIR`（新/空目录）得到简单 native exporter。独立运行者只需同目标的 .a、头文件、原生 C 编译器用于链接，之后运行普通机器码可执行文件不需要 Moraine/Python SDK。母包依赖在编译前显式缓存解析并锁定。纯数值库无隐式 IO/heap/host runtime 或外部依赖；C ABI 参数/结果限四种宽整数及 void 结果，prefix 导出、版本 metadata，错误码由业务约定（square 越界返回 -1），非 panic 捕获。静态产物不可跨体系结构使用，ABI 预览非1.0；现有 raw shared 命令另行保留，未把它包装为此次库分发。后续可信来源/registry 与稳定 ABI/平台验证。

## 0.51：时间、路径和文本

- std:time（hosted）：unix_ms / monotonic_ms 返回 outcome<u64,u8>；真实 POSIX clock_gettime。毫秒精度，Unix UTC 纪元（负纪元拒绝），单调时间只有同一时钟的时间差才有意义，不是日历时间；读取失败 err(1)，elapsed_ms 反序 err(2)。须显式 clock.read；不改时钟、不网络、不提供时区/日期格式或休眠 API。旧未声明 capability 项目继续兼容，严格项目不能自动获取新权限。
- std:path（纯 core）：valid 严格 UTF-8、非空、拒绝 NUL；basename_start/end 返回字节偏移，dirname_end 返回前缀长度（无父目录为0），非法输入返回 4294967295。斜杠分隔、尾部斜杠折叠，根路径保留 /，不进行文件访问、绝对路径右项拒绝。join 将结果写入独立可变缓冲，成功返回长度，err(1) 无效路径、err(2) 容量不足，失败不改变输出。保留 . 和 ..，不消除内部重复斜杠，不声称防符号链接、路径穿越或沙箱；不是 Windows 路径或完整 POSIX basename/dirname 工具的逐项兼容。
- std:text（纯 core）：新增 starts_with、ends_with、find，精确字节比较；find 空模式返回 start，未找到或非法范围返回 end，配合既有 find_byte、skip_space、trim_end 实现有界切分与清理。不会自动按标量或字素拆分、Unicode normalization 或大小写折叠；UTF-8 标量操作仍用 std:utf8。
- morinspect 原生例程只处理命令行中的路径文字，不打开文件。通过 std:cli.read_label 限制非空、4096字节、严格UTF8及 C0/C1/行分隔符；可加 --time 真实输出词法处理耗时（短操作可能为0）。退出2 参数用法、3 参数非法/过长、4 路径非法、5 分配失败、6 输出错误、7 时钟错误。

## 0.52：目录相对的只读文件处理

std:fs.open_file(dir) 打开 next(dir) 最近观察到的普通文件，返回已有 std:io 只读句柄（负值为失败），使用 io.read_byte/read_all 等并由 io.close 关闭。目录句柄和文件句柄是独立表中的整数，不能混用；文件句柄独立于目录生命周期。新 API 使用已打开目录描述符、openat、O_NOFOLLOW、O_NONBLOCK、fstatat/fstat 普通文件及设备/inode 检查，拒绝链接和已发现的替换；仅4个并存文件句柄，有 generation 检查。没有完整安全路径沙箱或并发文件系统快照保证：内容可原地修改，inode 可能被复用，敌对文件系统在 open 前后的瞬间变化并非完全可阻止；不适用于不受信任目录的强隔离。根目录路径依旧拒绝 .. 和分量符号链接；不创建、删除、覆盖任何文件。权限复用 fs.directory + file.read，调用者传参还可能需要 args。已声明严格清单的项目不会自动获授 file.read。

modified_seconds(dir) 返回最近观察条目的 Unix 修改时间秒（fstatat 不跟随链接，非实时刷新），无条目、负时间或非法句柄返回 unknown_size()。不需要 clock.read，不表示系统当前时间。旧的 file_size 和 kind 保持。目录顺序由 OS 决定，不承诺排序；名字以原始字节输出到 caller buffer，非 UTF8 名称可出现，UTF8 验证由调用方选择。

mordirstat ROOT SUFFIX 原生例程只检查一个目录的直接普通文件，按精确 UTF8 后缀匹配（大小写敏感、不规范化；非UTF8名字也能按原始字节匹配），跳过目录/链接/其他类型。汇总文件数、实际读到的字节数、LF字节数（不是逻辑行数；二进制亦可）。4096条目、每个匹配文件1 MiB、总8 MiB、后缀256字节；预算/输入超限不会伪报成功。检测读取长度与观察大小不符并失败，但同大小原地修改不一定检测。退出2参数错误，3访问或内容变化/IO失败，4预算超限，5输出失败，6分配失败。结果只写stdout，不显示不可信文件名。

## 0.53：原子独占文件产出

std:fs.atomic_begin(dir,argv_index) 创建独立 staging transaction（最多4个），目标必须是非空单个 POSIX basename，拒绝 .、..、斜杠和保留 .moraine-stage- 前缀。低层 basename 按 OS 原始字节（不自动规范化），示例额外验证 UTF-8。目标已存在（包括普通文件、硬链接、目录、符号链接、FIFO）必拒绝。使用已打开目录描述符及同目录0700私有暂存子目录；暂存普通文件最终权限0600。atomic_write(tx,byte) 最多1 MiB，非法字节、超限、写失败使事务不可提交；atomic_abort(tx) 关闭并移除暂存；atomic_commit(tx) 同步数据、复核暂存身份、关闭并用 linkat 原子独占发布。0成功，1已发布但清理异常（不可误判未发布）；负数未发布。所有 commit/abort 消费句柄，generation 拒绝旧句柄，普通进程退出清理未提交事务。事务自身保有目录描述符副本，目录可先关闭。只在支持同目录硬链接的文件系统可用；不能覆盖或更新现有文件，不支持递归删除。需要 fs.directory + file.write（begin 使用 args）；无新增能力枚举、不自动授予。

原子表示最终名称在完整暂存数据之后一次性出现，并发创建仅一方成功；不是断电持久性保证（目录不做 fsync），不防同权限恶意进程、外部删除/移动或异常断电；异常终止可能留下 .moraine-stage-* 私有暂存目录，应人工核对清理，绝不自动扫描或递归删。已有文件始终不由此 API 替换。对并发攻击者可写目录不是安全沙箱。更新现有文件需要后续单独冲突/授权设计。

morproduce ROOT NAME TEXT 从参数验证UTF-8并执行原子独占产出，精确写入字节（无附加换行），支持空文本。用户显式选择目录与新文件名；不存在时完成后 stdout published。exit 2参数非法，3目录错误，4无法开始（如目标已存在），5提交前失败，6分配失败，7已发布但清理异常。不读取既有文件内容、不网络。

## 0.54：显式合作式文件更新

新增 std:fs.atomic_update_begin(dir,target_argv_index,expected_old_argv_index)，其余 atomic_write/commit/abort 复用。调用者明确提供完整旧字节作版本预期，不能自动读取并无条件覆盖；仅接受已有当前euid所有、0600、单硬链接普通文件，拒绝不存在、符号链接、目录、FIFO、其他权限/所有者/硬链接。旧字节最多1MiB，来自argv，不能包含NUL（实际argv大小还受操作系统限制）；新内容依旧1MiB有界。低层可接受原始POSIX字节，morupdate 示例严格验证 UTF-8 的文件名、预期与新内容。要求 fs.directory、args、file.read、file.write；旧项目不自动授权。

通过独立打开的目录描述符持有 flock(LOCK_EX|LOCK_NB)，支持合作式单目录一个更新事务，忙时拒绝；正常关闭或进程退出释放内核锁，没有遗留锁文件。不依赖任意网络FS锁语义；仅在所验证的本机文件系统合同内。begin精确比较旧内容、设备/inode、长度、mode/uid/gid/link count、纳秒mtime/ctime；commit同步新数据后重新比较所有上述版本字段及完整旧字节，匹配才同目录renameat。新的普通文件0600且group与旧一致，否则拒绝。不能保证保留ACL/xattrs、旧inode或原始时间戳，是替换而非原地编辑；仅适用于调用者明确管理、允许此元数据变化的文件。读取者已有的旧fd继续看到旧inode，新打开者看到完整新内容。检测到失败不替换目标；原子重命名后清理异常返回1（已提交）。普通commit失败清理自己的stage；异常终止可能留下私有stage，需人工核对，不自动清理未知目录。

合作式锁并不是系统级 CAS：不遵循 flock 的任意写者仍可能在最终比较与 rename 间改变路径/内容，恶意同权限进程、网络FS、断电、文件系统损坏不在保证范围。精确旧内容是调用者提供的预期值，不能证明在调用前没有经历变更再恢复；事务内另外检查文件版本元数据。只用于自己授权且所有更新者使用此API的目录。fsync数据不等于目录fsync或掉电持久。v0.53独占新建仍保持不覆盖语义。

## 0.55：纯二进制编解码基础

std:bytes 不引入host、FFI、分配或新能力。read_le/read_be(bytes, at, width) 返回 outcome<u64,u8>；宽度只能是1/2/4/8字节，按显式小端/大端读无符号整数，err(1)为无效宽度/越界。write_le/write_be(bytes,at,width,value) 返回写入字节数，err(1)为无效范围，err(2)为数值无法容纳；先检查完整范围和数值再写，失败不修改任何目标字节。源范围以实际传入slice长度为准，逻辑有效前缀由调用者负责切片或检查；无隐式字节序、无符号扩展、无浮点或对齐要求。全部针对字节，不是Unicode字符。

hex_decode(input,size,output) 检查输入范围、偶数长度、容量以及所有ASCII十六进制字符；接受0-9/A-F/a-f，不接受空白、前缀0x或Unicode全角，输出原始字节。hex_encode 生成小写ASCII，size是字节数，输出需2*size容量；采用除法界限避免乘法溢出。返回实际输出长度，err(1)范围/语法、err(2)容量；失败不改目标；空输入成功返回0。输入与可变输出必须满足语言已有借用隔离，普通用户没有指针或unsafe。无Base64、压缩/加密/完整传输协议，本库不提供安全认证/校验和。

morpacket HEX 是独立原生演示，格式固定8字节头：version=1、flags=0..3、4字节LE无符号序号、2字节BE payload长度，随后精确payload（0..4096字节，可任意二进制）。不接受多余或截断数据/非法头；输出序号、flags、实际payload字节数和canonical小写hex。退出2参数或总量、3hex格式、4记录格式、5分配失败、6输出失败。不读取文件/网络，不对真实协议提供认证。

## 0.56：Base64 与 CRC32

std:bytes.base64_encode(input,size,output) / base64_decode 使用标准 RFC 4648 字母表 A-Z/a-z/0-9/+/，必要的 = padding，严格 canonical；无空白、无URL-safe、不接受未补齐、额外/前置中间padding、非零未使用尾bit（如 Zh== 与 Zm9= 均拒绝）。空输入成功返回0。输入为任意原始字节，编码输出ASCII；解码输出原始字节。先检查范围、容量和完整语法，再写目标；err(1)输入格式/范围错误，err(2)容量不足（容量可先于完整语法检查），任何失败目标不改。编码所需容量为4*ceil(size/3)，检查以除法避免溢出。无需堆分配、host、FFI或新能力；已有borrow规则要求输入和可变输出隔离。

std:checksum 实现 CRC-32/ISO-HDLC：反射多项式 0xEDB88320、初始与最终异或全1、标准123456789向量cbf43926、空输入0。crc32(bytes,size) 返回 outcome<u32,u8>；越界err(1)，成功为无符号32位校验值；可用 crc32_init / crc32_update / crc32_finish 跨多个slice流式更新（update返回新状态，finish只在最终调用）。纯Moraine算术模拟位异或，无新增语言位运算或native ABI；不以吞吐量优化为目标。CRC32仅检测偶然损坏，可能被有意构造碰撞，绝不能用于验证身份/密码/签名/加密。Base64亦只是表示形式，不保密。仓库Ed25519独立信任机制不变；应用侧 SHA-256 见下节。

morcodec encode HEX / decode BASE64 / crc32 HEX，严格ASCII hex输入、canonical Base64、真实CRC32八位小写hex；最多4096原始字节，空输入有效。退出2参数/输入长度、3格式或容量、5分配、6输出失败。仅args/heap/stdout/stderr，无文件或网络。

### 流式 SHA-256（0.57）

`std:hash.sha256_state_size()` 返回 108；`sha256_init(state: borrow mut [u8])` 初始化；`sha256_update(state, input: borrow [u8], size:u32)` 消费明确长度的字节（允许 size=0）；`sha256_finish(state, output: borrow mut [u8])` 写标准 32 字节大端摘要并清理状态。成功返回 108/size/32；err(1) 无效状态/范围、err(2) 容量不足、err(3) 超过 SHA-256 64 位 bit 长度上限。预检失败不改状态、输入、输出；成功只修改规定前缀，finish 之后不能再 update/finish。状态格式私有，不从外部导入，不保证编译器级安全擦除。无额外权限、无系统依赖；使用调用方缓冲时按已有 heap 规则声明，读文件按真实 file.read 声明。

算法按 FIPS 180-4 SHA-256 标准实现，采用 Moraine 32 位回绕字运算与纯算术位逻辑；不假定 CPU 字节序。不以高吞吐量或恒定时间优化为目标；摘要只能比对内容，要证明来源须独立可信签名或 MAC。禁止把摘要宣传为身份认证、加密或密码存储。示例 morhash 以 4 KiB 缓冲读取指定的普通文件，输出 64 个小写十六进制字符加换行，每次最多 16 MiB；用法错误退出2，无法读文件退出3，超过16 MiB退出4，内部缓冲错误退出5，输出错误退出6。

### 有界记录处理（0.58）

std:io.read_chunk 复用现有读取 ABI 与 file.read 审计，返回类型化长度或错误；内存与块容量成正比；不新增 C 包装或权限。morrecords 展示跨块 LF 记录，最长记录无需整行分配。

### 独占分块输出（0.59）

std:fs.atomic_write_chunk 与 v0.58 read_chunk 组成边界明确的文件处理：写入只暂存，成功 publish 仍须 commit，失败 abort；没有新 host ABI 或隐式权限。`morstreamcopy` 展示 4 KiB缓冲、1 MiB上限、字节精确且不覆盖目标。

### 浮点标量基础（0.60）

f32/f64 是编译器内建类型，非标准库插件；尚无完整 std:math 及浮点文本解析／格式化。

### 值组合与数值域（0.61）

编译器内建 typed outcome 浮点载荷、嵌套值型 struct 和显式 generic domain，不是额外标准库包。

### 双数值泛型参数（0.62）

真实编译器类型参数及实例化，非 std 包扩展；仍不是通用容器。

### 中文实验前端（0.63）

不增加宿主库权限。显式输出仅映射到已有 std:io 输出，生成程序未经授权不能访问文件/网络/模型。

### 文本输出（0.64）

std:io.write_chunk 使用已有 stdout/stderr 权限、按只读借用字节范围输出；出错可有部分写入，flush显式。中文语法复用现有 owned UTF-8 string_utf8 与此输出，不增加核心所有权类型。

### UTF-8 JSON 单属性响应（0.66）

std:http.respond_utf8 在发送前检查键/UTF-8/字节长度（256B），计算实际JSON Content-Length并转义控制字符，使用已有loopback TCP权限和deadline。不是完整JSON序列化/HTML/TLS。

### 有界 HTML 响应（0.67）
std:http.respond_html(socket, borrow body, size, before) 对 UTF8 前缀及 8192B 上限先验检查，准确 Content-Length，禁止脚本、资源、表单、frame；0 完成、-2 输入无效且未发送、-1 I/O 失败可能部分发送。仅可信渲染模板，不是 sanitizer；用户动态数据须文本转义。


### 参数文本验证（0.70）
std:cli.valid_text_arg(argc:i32,index:i32)->bool 复用 read_label 与严格UTF8解码，内部分配256B借用缓冲并确定性析构；合法非空单行、无指定控制规范返回真，其余（含分配失败）假。args+heap，无 I/O/新权限。需要取得原始文本时仍用 read_label 调用方拥有缓冲，类型化拥有文本返回是后续核心设计，见 APP-VALIDATION.md。


### 类型化文本参数（0.71）
纯 std:utf8.validate_single_line(borrow bytes,size)->outcome<u32,u8>：明确单行展示策略，不等于所有UTF8；ok有效字节数，3空，4非法UTF8/越界，5禁止控制，按扫描顺序。std:cli.read_text_arg(argc,index,borrow mut output)->outcome<u32,u8>：有界256B scratch先验证再提交，1缺失/2超限/3空/4无效/5控制/6分配/7容量；成功写入原样字节，无NUL，尾部不改；失败整个output不改。无额外FFI/API权限，args+heap。普通native调用方可在成功后显式 str_append(owner,borrow output,n)，不暴露可变string bytes；中文追加参数文本提供相同的受限typed步骤并区分8追加失败。外部包采用普通pub借用签名和scalar outcome，精确锁定，不声称稳定1.0外部ABI。

0.87 std:http.request_json 与 respond_json 是由纯Moraine协议层复用现有 std:net 和 std:json 实现的有界本机GET/POST接口；已有GET-only API不变。独立 records 应用包是示例，不是标准库内置业务。缺失HTTPS应用客户端、通用数据库参数化接口和框架；见 [记录API](examples/json-service/README.md)。

0.88 std:sqlite 是可选宿主SQLite窄ABI桥和普通Moraine安全包装；项目显式db.local，基础核心类型/借用与栈资源不变。真实recorddb应用作为外部包，而非内核业务特例；未来MySQL/其他驱动及连接池/迁移属于独立包/宿主接口，尚未实现。

0.89 新 std:jsonwrite 为有界UTF8拥有字符串序列化，与不分配的std:json分层；std:http新增可选201响应及403/409错误。recordcrud普通包组合协议和数据层，不把应用逻辑放进语言核心。

0.90 std:httpclient 可选 hosted 系统libcurl窄桥，真实本机受限HTTP(S) JSON客户端；net.loopback.client显式根能力，不与net.loopback服务器混用。模型协议属于普通独立包，未来需要明确凭据安全/授权、真实受控服务端点及响应流式API，不塞编译器。

0.91 std:json新增纯array_at真实元素偏移，std:httpclient新增有界HTTPS POST Bearer显式借用接口；业务modelclient独立软件包。安全凭据来源、外部端点授权、SSE/模型适配仍待验证，不能自动联网或泄露。

当前 std:mysql 支持最多 8 个独立连接、同步池、显式 TCP/TLS（CA 与主机身份校验）以及多条件过滤和偏移分页。见[中文接口与参数约定](examples/mysql-records/README.md)。

0.92 std:mysql是可选宿主Oracle8客户端窄桥，正常使用普通Moraine包/borrow/typed outcomes，db.mysql.local单独权限，与SQLite db.local和HTTP能力隔离。真实MySQL适配只有现有依赖与安全隔离server验收的平台，不是任意远程数据库或生产ORM。

0.93 std:desktop 是窄SDL2原生宿主桥，普通Moraine模块提供有界窗口生命周期、软件矩形绘制、自己画布像素及队列输入事件。应用逻辑在独立desktopcanvas包，非语言业务关键字；根权限ui.desktop单独明确。未引入GUI布局/桌宠/模型产品。

0.94 std:io增加通用显式私有文件打开与单独根file.private.read，仍需file.read/args，普通IO旧接口不变；std:desktop纯Moraine bounded mask绘制，不增加C ABI。真实modelsettings/petdemo独立普通包组合已有modelclient及SDL，公开config和私有凭据分离，本机合成TLS和终端回复，不是语言内核AI/宠物特例。

0.95 std:desktoptext 是可选宿主原生文本布局/度量及SDL自有RGBA canvas窄桥；Mac CoreText、Linux Pango/Cairo/Fontconfig，普通Moraine borrowed UTF8/metrics，ui.desktop权限独立不增加file/network权限。不提供任意字体文件路径，系统字体缺失/排版差异和裁切诚实报告。应用petdemo1.1.0独立包使用真实中文输入/回复UI，非语言新业务能力。

0.96 std:httpclient 在既有 capability 上新增有限主线程协作式 transport task，start 复制有界输入、poll 驱动 libcurl multi、take/cancel/close generation-checked 生命周期，最多2槽，3秒期限。普通包 modelclient/petdemo 分层复用；不是语言通用异步语义或跨线程借用，无真 provider。

0.97 SDL自有画布新增有界RGBA8、严格PNG子集（系统zlib，非全PNG），明确UI权限、借用字节、不隐式文件权限；普通模型和角色包提供一轮显式上下文和实际事件UI，并非核心语言语法。

### 候选：有界 TCP 多连接就绪

`net.wait_readable(borrow tokens, before)` 同时观察最多 8 个本机监听/流令牌，`net.is_readable(mask, index)` 区分输入列表中的就绪项；负值沿用 net 错误状态。不会读取、接收或关闭连接。适合作为单线程事件循环的基础，而不是并发 HTTP 框架。详见 SPEC 的多连接可读就绪契约。

`net.try_read_byte(socket)` 无等待读取，`net.would_block(value)` 区分暂无数据；配合 `http.header_byte(borrow mut buffer, used, byte)` 可以按有限工作预算在独立连接之间轮转，不会因一个未收完的请求头阻塞其它已就绪的连接。GET 头部仍限制 2048 字节，阻塞 GET/JSON POST 保持兼容。需自行管理每连接缓冲、期限、关闭及响应写入；不是生产级 Web 框架。

`http.json_header_byte`、`http.json_body_size`、`http.json_body_byte` 提供有界增量 JSON GET/POST 解析；保持原先 local Host/Content-Length/媒体类型/UTF-8 安全策略。配合非阻塞单字节读取可在未接收完请求正文时处理其它就绪连接。调用者管理每连接期限、计数和缓冲；正文完全验证后才可分派。最大 8192 字节，不支持外网或分块、并不等于生产级 HTTP 服务。

`net.wait_io` 在一次等待中查询监听/流的读写方向，`io_readable/io_writable` 解析结果；`try_write_some` 有界非阻塞发送1–64字节，按实际接受数量推进偏移，遇0稍后再试。`http.prepare_json_response` 预先验证并生成拥有型完整响应，配合部分写避免阻塞其它连接；旧的阻塞响应保持兼容。单线程协作式、限制8槽和本机IPv4，不等于通用异步运行时或公网框架。

### 显式启用本机 REST 路由（0.99 preview）

`http.request_rest(socket, header, body, before)` 复用有界 JSON 验证与回环 TCP 权限；不影响原 GET-only / GET-POST 接口。GET 不带 Content-Length，POST/PUT/PATCH 要求严格 JSON 类型及 1–8192 字节正文，DELETE 无正文（允许缺省或规范 Content-Length: 0）。返回 0 表示无正文，正值是验证后的准确长度，负值为 HTTP 错误码。完成成功后 `http.rest_method(header,size)` 返回 GET=1、POST=2、PUT=3、PATCH=4、DELETE=5；无效头返回负错误码。size 用 `received_size` 获取。`rest_route_is`、`rest_has_query`、`rest_query_u32` 支持上述五种方法；`rest_path_u32(header,size,prefix)` 接受以 / 开头和结尾的精确前缀及单个十进制 u32 路径段，不接受查询、额外段或编码。增量形式为 `rest_header_byte` → `rest_body_size` → `json_body_byte`（有正文时），完整验证后再分派。禁止 Origin、非本机 Host、重复头、TE、编码及 Expect；每连接仅一个请求，仍不是外网 HTTP 框架。

普通包 recordcrud 1.2.0 提供 GET/POST/PUT/DELETE 的 SQLite 真实开发实例；PATCH 的业务语义留给应用定义，示例明确返回 405，绝不将部分更新伪装成完整更新。

### 本机 REST 多参数 Unicode 查询（0.99.3 preview）

显式选择 `http.request_rest_query(socket, header, body, before)`，或增量
`rest_query_header_byte → rest_query_body_size → json_body_byte`。旧
`request_rest` / `request_json` / `request` 保持原合同：仍拒绝
百分号编码目标，不自动允许新行为。新的模式仅在第一个
问号后的 query 接受 URL 表单编码；路径仍不解码、不接受隐含
替代路径。query 至多16个 `key=value` 字段，键1–64字节 ASCII
字母/数字/下划线/连字符、区分大小写、不允许转义或全局重复；
值允许为空，百分号必须两位十六进制，`+` 是空格，百分号
只解码一次，值至多256个已解码 UTF-8 字节。无效 UTF-8、控制/Bidi
等单行策略禁止字符直接拒绝；任何字段非法（包括未被访问字段）均
拒绝，不读取或改写已有业务存储。原 Host/Origin、正文大小、JSON
验证、deadline 和连接关闭策略均保留；新模式额外显式要求 heap
（用于有界临时查询缓冲）。过量为413，非法为400，内存失败为503。

- `http.rest_query_method(header,size)` 与 `rest_method` 相同方法编号，
  但验证新模式。只检查完整头及查询，调用者必须等待正文完全验证才分派。
- `http.rest_query_value(header,size,key,out)` 返回 `outcome<u32,u8>`；
  成功是实际 UTF-8 字节数（可为0），输出不自动 NUL 终止；错误1缺键，
  2非法/重复，3超限/输出容量不足，4分配失败。失败不修改调用者输出。
- `http.rest_query_number(header,size,key)` 同样查找一项，解析已解码
  的1–10个无符号十进制数字并检验 u32 溢出（不接受正负号）。
  旧 `rest_query_u32` 依然是严格单参数接口。
- 使用现有 `rest_route_is`、`rest_has_query` 做精确路径分派；
  不把解码后的查询文本拼入路径、SQL 或其他命令，数据库仍用参数绑定。

例如 `/search?term=%E4%B8%AD%E6%96%87&page=2`：查询 term 得到
中文，page 得到2。测试实际编译服务、阻塞和增量 HTTP 请求、Unicode、
转义、重复/超限/非法字节、旧接口拒绝编码，以及独立访问器失败不写入。

### 精确 64 位整数与数据库字段（0.99.4 preview）

`std:text.parse_i64(bytes,start,end)` 和 `parse_u64` 返回类型化
`outcome<i64,u8>` / `outcome<u64,u8>`。按原 text 十进制处理
ASCII 前后空白、可选正号（有符号可负号），逐位检查上下界；非法
范围/语法=1，超范围=2。不经浮点或 C locale，覆盖 -9223372036854775808、
9223372036854775807、18446744073709551615。

`std:json.integer_i64(b,at,end)` / `integer_u64` 针对已验证
JSON 文档中的整数值偏移，额外拒绝非法数字前缀及分隔符，不接受
小数、指数、字符串、正号；无符号不接受负号（含 -0）。对应
`std:jsonwrite.integer_i64` / `integer_u64` 返回拥有 UTF-8
十进制 JSON 整数文本（分配失败=2），完整位数、没有浮点舍入。
原 i32 方法保持原合同。JavaScript Number 无法精确表达超过
2^53-1 的每个整数；如果把大型 ID 交给 Vue/浏览器，建议明确约定
字符串型 ID，而非直接使用 JSON Number（可用 quote 序列化十进制文本）。

`std:sqlite.bind_i64(stmt,index,value)` / `read_i64(stmt,index)`
扩展到真实 SQLite INTEGER 的有符号 64 位域，保持参数绑定、列类型、
句柄代际和回环/私有工作目录合同；MIN 不是错误标记。SQLite INTEGER
本身不提供无符号 64 位域，不能冒称支持 BIGINT UNSIGNED。

`std:mysql.bind_i64`、`bind_u64`、`read_i64`、`read_u64`
在已有可选 Oracle 8.x 本机 Unix socket 连接上通过参数绑定真实处理
BIGINT/UNSIGNED，检查 NULL、列种类、范围和句柄；MAX/MIN
不是错误哨兵。不隐式转换负数为无符号或超限无符号为有符号，返回
typed error 1。UPDATE 的 affected 现按匹配行数返回（CLIENT_FOUND_ROWS），相同值重写也计数。
原 i32 及仅本机的凭据、连接、权限、语法、事务策略
不变；不连接任何用户生产数据库。MySQL native 测试需要已安装的
Oracle 8.x 客户端和隔离服务端，其他环境如实跳过。

### Unicode JSON 成员（0.100.0）
std:json.member_utf8(borrow input, at, end, borrow key) 是显式的UTF-8成员查找，接受具名只读字节借用，最大65536字节，先校验完整对象和查找键；支持原始字符和JSON转义（包括surrogate pair），按Unicode scalar精确比较。与 member 相同区分 invalid、absent、duplicate（所查字段重复）；不做归一化/大小写规则，不改旧ASCII API，不分配、不使用浮点或宿主ABI。中文可用 owned 文本+借用，配合 decode_string、追加文本显式转换有效UTF-8字节前缀。


`std:http.bearer_value(header,size,borrow mut output)` 在已通过 REST 解析的请求头中提取唯一、长度 32–128 字节的 Bearer 值；重复 Authorization、语法不符、容量不足返回错误且不写入输出。现有 bearer_matches/bearer_range 共用相同的解析边界。该函数不自行认证、不解码或记录凭据；登录和会话摘要的验证属于独立 Web 扩展。


0.127.0 的 `std:net.worker_start_bounded(listener,token,limit)` 为已授权、已接纳本机请求选择 1..8 个总在途工作进程上限；旧 `worker_start` 沿用 2。始终统计并回收全部活跃子进程，降低上限仅阻止新增工作、不强制杀掉已接纳业务。父进程单线程且不可预先初始化 MySQL、不得保留其它文件/目录/原子写句柄，子进程不得再派生；能力仍为 `task.worker`。满载返回负值 NET_LIMIT，应用映射503。无无限等待；停止时 drain 全部已跟踪子进程，不能推断已提交 SQL 回滚。

## HTTP 状态与路径（0.149）

`std:http.status_class(code)` 返回 HTTP 状态类别 1 到 5，超出 100–599 返回 0。`is_success(code)` 仅对 200–299 返回真。中文前端可写 `协议.状态类别(503)` 和 `协议.响应成功(201)`。

`rest_query_path_u32` 用于经过 request_rest_query 校验的请求，读取查询串之前的单段数字编号。Web 0.11 的 GET 路由使用该接口。原有 `rest_path_u32` 保留严格语义，拒绝带查询串的路径。

## 0.181.0 std:vector

整数借用视图提供 get、find、swap、reverse。前两者返回可选元素与可选 u32 下标，后两者使用独占借用。示例见 [中文向量](examples/zh-systems/vector.zh)。
