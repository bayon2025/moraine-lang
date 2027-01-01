# 可选 IDE 接入约定（0.202.0 开发者预览）

## 0.199.0 锁定包的导入别名

语言服务器支持在原生入口请求 references、prepareRename 和 rename，中文入口也覆盖函数签名中的特征约束。改名返回带文档版本的单文件 WorkspaceEdit。原生入口若有对应中文源码，请编辑中文文件。无法确认绑定或验证依赖时不提供改名。

下列旧版本号标出能力首次引入的历史版本；当前 SDK 为 0.202.0。

0.108.0 起，中文插件支持同文件函数和作用域内变量的前缀补全、结构成员、ORM 模型和查询链补全。输入点号或执行“触发建议”查看候选。补全按原文的 UTF-16 范围替换标识符，保留光标附近的其他代码。[用商城模板体验](CHINESE.md)


从 0.103.0 开始，中文插件对可映射的未定义变量和函数报告 E1002、E1003。遇到唯一的近似名称时，语言服务器通过 `textDocument/codeAction` 提供带文档版本的单处快速修复。启动语言服务后可在错误处按 `⌘.` 或 `Ctrl+.` 查看建议。[示例与匹配规则](CHINESE.md)


SDK 默认不安装任何编辑器扩展，也不修改已有 IDE。0.99.7 另提供可选的本地 VSIX 源码、锁定客户端和手动安装方法。适配器应保存用户明确选择的 **SDK 绝对目录**，调用目录下的 `moraine`，不要用工作区或随便找到的同名程序覆盖。首次接入显示 `moraine --version` 和 `moraine doctor --json` 的结果；不要用医生检查替代实际构建。

## 语言服务

0.99.6 起同一个 `moraine lsp` 接受 `.zh` / `moraine-zh`：未保存缓冲采用现有中文映射和编译器，只读诊断，锁定项目检查现有归档和能力，不写项目。UTF-16、版本化消息及关闭清理同 `.mor`。中文插件按显式导入的模块提供词典成员补全，例如输入 数据库.绑定 可筛选 MySQL 绑定函数。0.109.0 起支持同文件中文定义跳转、悬停和函数参数提示。

- 启动 `moraine lsp`，工作目录为编辑器批准的工程目录。输入和输出是 stdio JSON-RPC：`Content-Length: <UTF-8 字节数>\r\n\r\n` 后跟 JSON，stdout 只用于协议。编辑器的构建日志不能混进这一流。
- 先发 `initialize`（本机 `file:` URI 作为 `rootUri` 或 `workspaceFolders`），读取 `serverInfo` 和能力，再发 `initialized`。位置编码为 UTF-16；使用版本化的 didOpen/didChange/didClose、publishDiagnostics。已有 completion、definition、hover，以服务端实际通告为准。
- 正常退出先发送 `shutdown` 等回复，再发 `exit`；挂起可超时终止并按用户动作重启。没有远程 LSP endpoint。
- 直接运行 `python3 "$SDK/tools/sdk_smoke.py"` 会启动实际 LSP、协商版本和 UTF-16、打开 Unicode 测试文档、等待类型诊断、再正常关闭；这不是某个 IDE 扩展已经安装的证明。
- SDK 有 TextMate grammar 文件，可用作适配参考；包工作区编辑器诊断仍有限，命令行 `project check --locked` 才是本地包和锁的权威检查。

## 用户触发的工作区任务

对已信任、明确选择的工程，用参数数组启动命令（不要拼 shell 字符串）：

| 操作 | 参数（除 SDK 可执行文件） |
|---|---|
| 静态检查 | `project check --locked --project PROJECT` |
| 中文调试构建 | `project build --locked --debug-frontend zh --project PROJECT`，写入中文入口的 DWARF 行号和标量变量名。 |
| 中文引用与改名 | `textDocument/references`、`prepareRename`、`rename`。仅对受支持的文档内符号返回版本化编辑。包公开函数支持跨文件导航及引用，不可改名。 |
| 调试构建（不启动） | `project build --debug --locked --project PROJECT` |
| 编译 | `project build --locked --project PROJECT` |
| 运行 / 测试 | `project run --locked --project PROJECT` 或 `project test --locked --project PROJECT` |
| 格式化文档 | 0.110.0 起支持 `textDocument/formatting`，仅读取已打开的 .zh 和 .mor 缓冲区，返回 UTF-16 范围的编辑，格式一致时返回空列表。 |
| 只检查格式 | `fmt --check FILE`，退出 1 表示需格式化或输入无效，阅读 stderr 区分。 |
| 修改格式 | `fmt FILE`，须用户要求；编辑器应处理未保存缓冲，不要和外部写盘竞态。 |
| 创建项目 / 刷新锁 | `project init --template starter --project PROJECT` / `project lock --project PROJECT`，都写文件，作为显式动作。 |

不要在打开项目时自动运行程序、执行测试、更新锁、下载工具或安装插件。LSP 只做源码分析，不代替用户授予的运行权限。构建错误应保留工具原始文件路径和行列；预览版 CLI 的人类可读文案并非固定机器协议，只有文档化 JSON 报告和 JSON-RPC 才适合自动解析。

0.57 调试产物仍以构建命令 stdout 的绝对路径为准；macOS 还有同路径追加 `.debug` 的符号文件，Linux 无需 sidecar。支持 LLDB 原生断点、标量变量和调用栈的调试信息，不提供 DAP 适配器。不要自动启动调试器或修改系统权限。

## 离线包管理器（0.57）

`package verify ARCHIVE`、`package list --project DIR`、`package tree --project DIR` 输出可解析 JSON；`package install --project DIR --alias NAME ARCHIVE [ARCHIVE...]` 是明确修改项目 vendor 的操作，须由用户主动选择归档及执行，不自动改 manifest、lock 或 capabilities。执行成功不代表包已编译，继续使用原 project lock/check/test；已有内容不匹配则反馈错误而非自动删除。LSP 对已有安装的 pkg:alias 使用同一受限解析器；未安装/篡改给诊断，不自动安装。

## 共享离线缓存与解析器（0.57）

`package cache-list --cache DIR` 输出 `{version,archives:[{name,version,archive_sha256,content_sha256}]}`；`package cache-add --cache DIR ARCHIVE...` 修改指定缓存，`package resolve --project DIR --cache DIR [--update]` 修改受管理 vendor，输出 `{version,status,packages:[{path,name,version,sha256,archive_sha256,content_sha256}]}`。两种写操作必须是用户主动操作，不自动运行 --update 或授予能力，不自动重写 moraine.lock。普通 resolve 仅恢复/验证，仍可能需要显式用户选定缓存；只读 package list/tree 仍可继续使用。LSP 解析已经安装的受管理包，不访问缓存或下载。明确区分旧锁、缺包、冲突、损坏/未受管理、未配置缓存等错误。

## 0.57 C ABI 构建
`project init --template c-library` 和 `project build --library --locked`；stdout 最后一行是绝对 .a 文件路径，旁边 .h 和 abi.json。是库不是可执行程序，IDE 不应自动运行/链接/调用调试器；可展示产物和 ABI JSON，用户明确启动 C consumer 编译。仍使用现有 LSP、capability report 和项目锁，不增加权限。模板可与普通 source library 分别显示。

## 0.57 仓库信任与缓存
registry fingerprint/trust/sign/verify/import 均输出 JSON；trust 必须用户明确提供 repo ID、可信公钥和独立核验的完整指纹，不能从仓库文件自动授信。签名缓存 package cache-list/resolve 需要 --trust FILE；source.kind 为 signed-registry 并包含 repo/fingerprint，旧缓存 source.kind=unsigned-local；项目锁包记录保留签名来源。UI不能自动导入、更新、覆盖信任或读取/上传私钥；签名是发布者独立操作。新装失败、过期、回滚、错钥、内容替换应保留错误信息，不自动退回 unsigned；既有 --locked 编译与LSP不联网。

## 0.57 信任生命周期
registry upgrade-trust/rotation-sign/rotate/revoke/recover 涉及显式信任状态更新或发布者签名。不应由IDE自动执行，不读取/保存/发送私钥，必须明确独立指纹及用户确认；疑似泄漏先 revoke，独立恢复必须 --confirm-recovery。若 floor 与 cache 不一致，提示重导入相同签名快照而非删除信任状态；只读展示签名验证结果、当前 repo/epoch/sequence/来源，旧 --locked 编译可继续。

## 0.57 HTTPS 获取
registry fetch --url HTTPS_BASE --trust FILE --cache DIR [--ca-file PEM] [--allow-loopback] 是显式网络获取命令，不能由自动 LSP/resolve/build 或背景检查隐式触发。UI应显示选定URL/独立信任/目标缓存，请用户明确发起；不自动设置CA、信任、代理、凭证或接受重定向；结果 JSON transport=https/source/repo/sequence/status/packages。成功仅导入缓存，不自动安装/更新依赖/修改项目锁。如果未授权来源或证书/签名/回滚错误，保留失败信息，不自动降级。

## 0.57 本地发布者

registry publish --repo ID --sequence N --expires UTC_SECONDS --private-key FILE --trust PUBLISHER_STATE [--previous SNAPSHOT] --output NEW_DIR ARCHIVES...，JSON 输出 repo,epoch,sequence,expires,fingerprint,index_sha256,packages,status。仅经用户明确指定路径和确认执行；不得读取私钥、自动部署或将消费者 trust 用作发布者状态。

## 0.57 标准库

能力报告 JSON schema 1 不变，新增明确的 clock.read；只对实际标准库时钟读取分类，不能隐式授权。std:path/std:text 纯逻辑；std:time 仅 hosted。morinspect 示例默认输出可预测，加 --time 输出真实耗时。

## 0.57 文件处理

能力报告 schema/name 集合不变，std:fs.open_file 要求 fs.directory 与 file.read，不得自动授权。modified_seconds 只是目录条目元数据，不需要 clock.read。mordirstat 独立原生样例。

## 0.57 原子文件产出

能力报告schema与枚举不变；std:fs.atomic_* 要求 fs.directory 与 file.write，begin还要求args。不能自动授予。morproduce只允许新目标，不能把退出7误解为没有发布（已经发布但暂存清理异常）。

## 0.57 合作式更新

能力schema/枚举不变；atomic_update_begin 要求args、fs.directory、file.read、file.write，不能自动授予。morupdate ROOT NAME EXPECTED NEW，只有用户确认完整旧值与目标时才更新；退出7表示已发布但清理异常，不得因非零自动重试覆盖。

## 0.57 二进制编解码

std:bytes 新纯模块，能力报告schema及枚举不变，无host/FFI或分配。morpacket HEX 原生样例；LSP沿用模块public函数机制。

## 0.57 编解码与校验

std:bytes.base64_encode/decode 与 std:checksum.crc32/init/update/finish 为纯模块函数；能力schema/枚举不变。morcodec支持 encode HEX、decode BASE64、crc32 HEX。禁止将CRC或Base64标示为加密/认证。

## 0.57 SHA-256

`std:hash` 暴露 sha256_state_size/init/update/finish；按普通标准库符号完成、悬停、定义跳转和类型诊断，不增加 LSP 协议字段。morhash 是原生只读CLI，用任务参数传入合成或经用户选择的文件路径；严格能力 args,file.read,heap,stdout,stderr，缺 file.read 时锁/构建拒绝。

## 0.58 分块读取

`std:io.read_chunk(file, borrow mut buffer)` 返回 `outcome<u32,u8>`；项目能力集合与 JSON schema 未变。原生样例 examples/morrecords。

## 0.59 独占分块输出

`std:fs.atomic_write_chunk(tx,borrow bytes,count)` 返回 `outcome<u32,u8>`；能力列表及 JSON schema 不变。原生样例 examples/morstreamcopy；需真实目标不存在，IDE sandbox 测试使用临时目录。

## 0.60 浮点标量

语法高亮新增 f32/f64 与十进制小数/科学计数后缀；原 LSP 提供类型/转换补全、hover、真实编译器诊断。DWARF 标量浮点编码，未宣称 DAP。capability JSON schema/list 不变。样例 examples/morfloat。

## 0.61 类型组合

泛型显式域 integer/float/number，默认仍 integer；LSP 提供域补全、泛型签名及直接 value record 字段补全/hover。深链字段暂未保证。capabilities schema/list 不变。实例 examples/morcompose。

## 0.62 双参数泛型

LSP 支持已知可见函数签名的逐参数域补全，math.relay::<f32, …> 第二位仅整数、域诊断指名位置。签名 hover/F12、formatter 及现有能力 JSON schema/list 保持。样例 examples/mormulti。

## 0.63 中文实验前端

新增 CLI zh check/transpile/map/run SOURCE.zh。map JSON schema1 为1-based Unicode code point 起止列（终点不包含），IDE 可转换成 UTF16；错误优先映射回中文 token。当前 .mor 的 LSP 及能力 schema 不变，当时尚无 .zh LSP/VS Code 插件，UI 未来独立集成，不自动调用AI。

## 0.64 中文文本

同一 zh check/transpile/map/run CLI、map v1，支持 hello.zh 的UTF8字面量、显式 owned 文本绑定及输出；现有原生 LSP 新增 std:io.write_chunk 可见函数。能力枚举/schema 不变；未来官方扩展/信任安装流程见 INSTALL.md，尚无自动网络安装。

## 0.65 中文固定依赖

新CLI zh lower --project ROOT SOURCE.zh（仅stdout、需人工保存）及 zh diagnose/check/transpile/map/run --project ROOT --locked SOURCE.zh。diagnose 是已锁依赖上的入口草稿检查，不执行；正式run拒绝生成字节和locked entry不同。未来IDE应展示生成diff、显式确认保存/lock，不暗更新/授权。pin/lock/capability及map schema不变。

## 0.66 有限回环服务

锁定中文项目声明 net.loopback 时，CLI run 额外要求 --serve（必须用户明确启动，不自动推断）。stdout端口实时公告，外部运行上限30s（0.66原8s）、64KiB；停止应正常SIGTERM，勿依靠强杀。map及capability schema/list仍不变。示例 examples/zh-http-demo；不启动公开网络。

## 0.67 本机网页
--serve 的运行器30秒上限；示例25秒且最多8连接，stdout port=PORT 后手动打开 http://127.0.0.1:PORT。IDE 可以在显式运行后呈现本机预览，不能自行启动、扩大权限或开放外网；旧 serve 仍5秒。


## 0.68 明确参数
单文件或固定锁中文项目非服务运行允许重复 --arg VALUE，最多16个 / 每个256 UTF8字节（空参数也原样传入；前导 - 使用单参数 --arg=VALUE）。IDE 使用参数数组，不能拼 shell 或静默获取外部输入；对既有普通 run 参数与 --serve 保持独立，不自动扩权。参数数量() 和 参数匹配(...) 关键字高亮可增量支持；实际诊断/源码位置沿用现有 zh check/diagnose/map。CLI 样例 examples/chinese/pet-state.zh，不是窗口。


## 0.69 Mac AppKit 独立示例
本版本原 CLI/schema/中文映射不变。examples/pet-window/build.py 是显式本地构建步骤，输出新 .app 不覆盖，不属于自动LSP/诊断、无需也不得让工坊自动启动窗口。Mac用户主动开启；Linux保留CLI。Moraine逻辑为 pet-state.zh。当前没有通用 GUI 工程模型。


## 0.70 通用中文参数验证
参数文本有效(index) 作为普通通用中文表达式，高亮、真实zh check/diagnose/map仍可复用；现有 --arg 16×256B，锁定工程根需 args+heap，不自动授予。Mac AppKit 样例仅验收，无需IDE引入专用界面或自动启动；普通项目包、语言规范和能力审计优先。


## 0.71 通用 text borrow / typed outcome
原生 LSP 对 std:cli.read_text_arg、std:utf8.validate_single_line 使用现有实际签名、模块补全及诊断；fmt处理 transpile 后的 .mor。中文借用 文本形参、字节数、结果<...>、成功/失败构造与匹配及追加参数文本是新增受控语法，现有 zh check/diagnose/map v1，不构成新LSP协议。SDK提供可选 .zh TextMate source.moraine.zh + language配置，不装任何插件，当时不宣称中文LSP/formatter。


## 0.72 包接口报告
package interface ARCHIVE [--dependency ARCHIVE ...] 以及 package compare OLD NEW [--old-dependency ...] [--new-dependency ...] 输出 schema1 JSON，比较退出0非破坏/3发现破坏/1校验或编译错误；建议IDE可选只读显示 interface_sha256、泛型实例/类型/API、权限差异/依赖review，不自动更新包或能力，不把报告视为安全/行为保证。原生LSP仍走实际锁定包签名，中文前端无新增业务语法。本SDK仍未分发官方IDE插件。

0.77 LSP 原生明确类型 `using r: outcome<包.Record,u8>` 及同型实参声明可为
`match move r` 成功绑定提供实际记录的字段补全、hover/F12；这是基于已声明
类型及导入的编辑辅助，编译器才是所有权/可见性诊断依据。不声称全量推断
或中文 LSP（中文仍通过 lower/diagnose/map）。

0.78 原生 LSP 明确结果类型可显示其错误 binder 的实际限定枚举类型，
公开限定变体补全和匹配遗漏诊断；中文 `情形` 高亮、lower/diagnose/map，
不冒称完整中文LSP。

0.79 非拥有错误枚举允许单整数/布尔变体载荷，原生 LSP 使用同一编译器诊断；中文仍使用源码映射诊断。

0.80 原生 LSP 识别 try 说明及同一编译器诊断，中文尝试的诊断由源码映射提供；fmt 可复现。

0.81 原生 LSP 支持明确 owned-record 类型的多段路径字段补全、hover、跨模块定义和真实诊断；推断仍有限。

0.82 多段混合字段路径保留原生补全/hover/F12；实际标量赋值由同一编译器诊断。

0.83 原生 LSP 命名共享借用形参支持嵌套字段补全/hover/F12及真实只读/逃逸诊断；中文独立 lowering source map 保持。

0.84 原生 LSP 可补全整数域的 vec 和公开泛型调用参数，真实诊断、hover/F12及嵌套类型formatter；中文零Token lowering仍用源映射。

0.85 LSP vec::<...> 补全新增string_utf8，资源转移操作有真实hover与编译器诊断；不是通用任意T。中文转移语句保持source map。

0.86 LSP parallel_map 有实际help与loan诊断，保留parallel2，原生格式化与锁定包；中文经已授权固定包调用。

0.87 无新增语言语法、权限枚举或LSP协议。std:http request_json/response 新API由原有 module signature/LSP completion/hover 与 borrowed alias检查暴露；实际本机服务需要显式执行/关闭，不自动启动。

0.88 capability report schema仍为1，增加db.local（不能自动grant），std:sqlite模块LSP与普通包使用旧语义，编译链接依赖已存在系统SQLite；运行需显式私有cwd；不新增自动连接或数据库UI/生产凭据。

0.89 无新增语法、能力枚举或LSP schema；std:jsonwrite API有普通模块签名、hover及借用诊断。真实本机CRUD需要用户显式选择写/查询模式、双能力以及私有cwd，不自动启动网络或数据库。

0.90 capability schema仍1，新增net.loopback.client，不能自动grant或替代服务器权限。中文锁定run新增--connect显式运行，与--serve互斥；std:httpclient正常模块签名/hover及借用诊断。IDE不能隐式联网、填写密钥或安装CA，后续安全授权集成另行验证。

0.91 无新增核心语法、capability enum或LSP schema；普通modelclient包及std:json.array_at/httpclient.request_bearer正常接口。IDE不得隐式接入真实模型/凭据、联网/安装、扩大项目权限，后续需明确授权及秘密输入设计。

0.92 capability report schema仍1、增加db.mysql.local；std:mysql正常模块签名、fmt/LSP/borrow诊断；仅安装已有Oracle8开发ABI则native build，缺依赖明确诊断。IDE不得自动发现数据库/获取真实密码/启动或连接服务；实际运行需独立明确授权。

0.93 capability report schema仍1新增ui.desktop，普通 std:desktop 模块支持原有LSP/fmt/权限诊断，中文锁定run新增--desktop；IDE不得自动授权或弹出可见窗口/启动进程。现有SDL2依赖缺失时native构建明确失败，不自动安装。此版未实现真实用户桌面产品或模型配置。

0.94 capability schema仍1新增file.private.read；std:io.open_private_arg有类型/LSP/根权限，不能自动扫描/读取配置或密钥。中文run明确--private-read，允许同时--desktop --connect，但不--serve；IDE不得自动授予、传凭据值、自动出网或显示用户前台。0.94本机真实合成应用的图形文本和异步运行尚未完成。

0.95 std:desktoptext复用ui.desktop，capability schema/中文执行许可不变；真实字体backend依赖可选，模块签名/LSP/fmt支持旧借用和类型规则。普通包版本petdemo升1.1.0，新锁显式安装；旧SDK和旧锁不静默变更。当前中文窗口文字真实，仍非异步或生产级UI。

0.96 新 std:httpclient 与 modelclient API 为普通模块签名；无新 capability schema 或中文 flag。普通包版本 modelclient 1.1.0、petdemo 1.2.0；生成锁需显式安装，旧锁不改。无通用 async 关键字。

0.97 blit_rgba/blit_png 是 std:desktop 普通函数，capability schema不变，当前SDL可选host增加既有zlib依赖，无自动安装。modelclient 1.2.0/petdemo 1.3.0 必须显式重锁，不改变旧SDK。中文入口与普通包同编译器；无新语法/IDE权限。

0.100.0：用户显式 CLI 操作 zh prepare --project ROOT --locked SOURCE.zh 可验证并更新原锁定入口与锁；IDE/LSP 仍保持只读，不在保存或诊断时偷偷执行 prepare。
