# Moraine

**0.225.0 中文项目接入 C 静态库**。[示例](examples/cabi/main.zh) · [手册第 21 章](https://bayon2025.github.io/moraine-lang/web.html#ch21)

**0.220.0 本机 TCP、WebSocket 与文件传输**。[发送端](examples/zh-systems/send.zh) · [接收端](examples/zh-systems/receive.zh) · [手册第 20 章](https://bayon2025.github.io/moraine-lang/web.html#ch20)

**0.215.0 桌面控件与交互事件**。[灯光面板](examples/zh-systems/controls.zh) · [手册第 19 章](https://bayon2025.github.io/moraine-lang/web.html#ch19)

**0.210.0 容器借用、集合处理和跨通道调度**。[万项排序和入队示例](examples/zh-systems/pipeline.zh) · [手册第 18 章](https://bayon2025.github.io/moraine-lang/web.html#ch18)

**0.202.0 泛型容器与错误传播**。独占盒和优先队列支持整数泛型，调用方可以用 `尝试` 接收成功值。[泛型示例](examples/zh-systems/generic-owner.zh) · [错误处理示例](examples/zh-systems/try-owner.zh) · [手册第 18 章](https://bayon2025.github.io/moraine-lang/web.html#ch18)

**0.200.0 有界任务调度**。用 `调度任务` 提交超过 8 个异步计算任务，也可以在编辑器中重命名锁定包的导入别名。[中文示例](examples/zh-systems/schedule.zh) · [手册第 17 章](https://bayon2025.github.io/moraine-lang/web.html#ch17)

**0.198.0 网络安装改进**。SDK 和扩展下载可复用 HTTPS 连接，握手或读取超时后自动重试一次。[升级与恢复](https://bayon2025.github.io/moraine-lang/web.html#ch16)

**0.197.0 单任务取消**。同一个信箱里有多个任务时，可以只取消其中一个。[中文示例](examples/zh-systems/single-cancel.zh) · [在线手册](https://bayon2025.github.io/moraine-lang/web.html#ch15)

**自 0.196.0 起** 支持通过结果移交独占盒和优先队列。在仓库根目录运行 `./moraine zh run examples/zh-systems/transfer.zh`，预期输出 `-2`。见[中文示例](examples/zh-systems/transfer.zh)。

**开发者预览版 0.225.0** 提供[异步取消、独占容器、跨包导航和工程检查](examples/zh-systems/README.md)、[通用编程示例和同机基准](examples/systems/README.md)。

**0.163.0 开发者预览** 支持独立 CLI 创建带公共中文响应函数的项目，附带与 SDK 同版本的专家技能。参见[Web 手册第 13 章](BACKEND-TUTORIAL.md#13-用中文函数定义自己的-json-响应01630)。

**[0.162.0 独立 MySQL 部署](https://bayon2025.github.io/moraine-lang/web.html#ch12)** 支持中文后台在本机 Socket 和线上 MySQL TCP/TLS 之间切换，提供部署前配置检查和数据库就绪探测。

0.225.0 提供签名源码 SDK 和 Web 0.14.0。由 0.220.0 或更早版本升级，请重新运行[网络安装命令](INSTALL.md#网络安装)。[在线手册第 11 章](https://bayon2025.github.io/moraine-lang/web.html#ch11)介绍升级、回退和新功能。

开发者预览版 0.225.0 支持中文团队工作台、多团队授权、账号令牌轮换、16 MiB 文件传输和原生 API 导出。在线安装后运行 `moraine doctor --web` 检查工具，准备 Oracle MySQL 8 和 Nginx 后运行 `moraine web office-demo`。详见 [Web 手册第 10 章](BACKEND-TUTORIAL.md)。[在线阅读](https://bayon2025.github.io/moraine-lang/web.html#ch10)

**0.161.0 新功能**：成员调动、移除归还名额、成员操作审计、小附件目录。安装后运行 `moraine web office-demo`，按[后端手册第 10 章](BACKEND-TUTORIAL.md#10-中文团队工作台01590)体验。Intel Mac（macOS 13+）现可[独立安装](https://bayon2025.github.io/moraine-lang/portable.html)，无需自行安装 Python、Clang 或 OpenSSL；新版独立安装入口自动配置 zsh 的稳定命令路径，代码工坊与系统终端共用一次安装。Apple Silicon 与 Linux x86_64 的独立包尚待实机验证。源码 SDK 三平台入口仍保留。

**[网络安装 / Install](https://bayon2025.github.io/moraine-lang/)** · [带摘要校验的安装命令](INSTALL.md#网络安装) · [签名扩展仓库](REGISTRY.md)

**[Web 开发手册](BACKEND-TUTORIAL.md)** · 从第一个中文 JSON 接口到 MySQL、权限、事务和 HTTPS。

在线安装会下载中文前端和签名包缓存，装好后运行以下命令。

~~~sh
moraine new hello --zh
cd hello
moraine run
moraine search
moraine add web
moraine add orm
~~~

**第一次开发后端？** 直接阅读[从零开发后端 API](BACKEND-TUTORIAL.md)：安装、中文接口、MySQL 模型、登录、分页、事务和本机 HTTPS。

Moraine is an experimental, statically typed systems programming language. Its Python compiler emits LLVM IR for native programs and a small i386 kernel/user-space demo. Version **0.225.0** is a developer SDK preview, not a stable language release or a production operating system.

Moraine 是一款实验性的静态类型系统语言。编译器以 Python 实现，直接生成 LLVM IR；可以写原生命令行工具、处理二进制文件，或在 QEMU 里研究一个小内核。**0.225.0 是开发者 SDK 预览版**，不是稳定的语言规格，也不是生产级操作系统。

使用 `moraine web admin-demo` 运行本机 MySQL 团队管理 API，或用 `moraine new admin --template zh-admin` 创建项目。[登录、权限和事务示例](examples/web/README.md#中文团队管理后台)

用 `moraine new api --template zh-web --port 8765` 创建中文 API，再运行 `moraine dev --project api --serve`。保存源码并编译成功后自动重启。[开发模式与商城参数](examples/web/README.md)

试用中文包开发时，可以用 `moraine search` 查找包，用 `moraine publish --cache ../cache` 在本地共享库。参见[发布与升级示例](PACKAGES.md)。


两个可独立新建的真实中文后端实验： [工单状态流转与项目预算记账](examples/backend-labs/README.md)。支持原子状态比较更新、组合筛选、关系、分页、事务回滚及可选有界工作并发，并提供回环性能测量入口。

## Start here / 从这里开始

已有可信安装包时可直接[离线安装](INSTALL.md)，无需 Git。安装后用 `moraine new hello --zh` 创建中文工程，
进入目录运行 `moraine run`。原生工程省略 `--zh`。在项目里运行 `moraine add pricing` 即可试用[中文定价包和离线依赖管理](PACKAGES.md)。使用 `moraine orm demo` 体验[中文商城、MySQL 模型包和迁移](examples/orm/README.md)。运行 `moraine web demo` 可通过真实 HTTP 请求试用[中文 Web 服务与 MySQL 商城](examples/web/README.md)。纯 HTTP 项目可用 `moraine new hello --template zh-web --port 8765`。以下是源码开发方式。

**使用手册 / User guide:** [Moraine 开发者使用手册](USER-MANUAL.md)（安装、中文插件、Web/MySQL/ORM、扩展与签名发行流程）。网络安装使用签名索引和独立扩展仓库。

The source repository is public under Apache-2.0. Anonymous HTTPS clone and clean SDK smoke have been verified. / 源码已按 Apache-2.0 公开，匿名 HTTPS 克隆及干净 SDK 自检已经验证。

```sh
git clone https://github.com/bayon2025/moraine-lang.git
cd moraine-lang
./moraine doctor
./moraine quickstart list
./moraine frontend list
./moraine zh 词典 std:mysql
```

- [安装与快速入门](GETTING-STARTED.md)。
- [Offline setup (English)](INSTALL.en.md) · [中文安装与第一个程序](INSTALL.md) · [语言规范](SPEC.md) · [验证与平台支持](VALIDATION.md)。
- [原生 CLI 文件工具](examples/morstat) · [本机HTTP + SQLite CRUD](examples/record-crud/README.md) · [本机MySQL](examples/mysql-records/README.md) · [中文/英文桌面与合成模型](examples/configured-desktop/README.md)。这些示例可独立编译并显式锁定依赖，不代表生产级框架或公网模型接入能力。
- [IDE/LSP 与本地语法配置](IDE.md) · [中文确定性语法](CHINESE.md) · [包生态与信任](PACKAGES.md)。不依赖 AI Token 才能写中文程序。
- [公开预览和1.0余项](APP-VALIDATION.md) · [贡献](CONTRIBUTING.md) · [安全报告限制](SECURITY.md) · [许可和依赖出处](THIRD_PARTY_NOTICES.md)。最新提交的 CI 状态应查看仓库 Actions。


## Release policy / 发布定位

Moraine 0.x 以公开源代码和开发者预览形式分发，不保证 1.0 稳定兼容性或生产认证。发布验收涵盖版本化语言规范、中文语义映射、模块与 ABI、能力控制、依赖锁定与信任模型、可复现测试、许可及来源审核、干净安装与平台矩阵。领域能力通过可选软件包提供，而非编译器内置业务逻辑。具体范围与演进计划参见 [ROADMAP.md](ROADMAP.md)、[APP-VALIDATION.md](APP-VALIDATION.md) 和 [VALIDATION.md](VALIDATION.md)。每个提交的本地验证与远端 CI 独立记录；历史结果不自动适用于后续版本。

In 0.21: hosted programs can print text, compare CLI arguments, and safely create a new output file without hand-written C declarations. See [morcopy](examples/morcopy/main.mor) and the [Chinese quick start](START.md).

0.21 增加了不用写 C 或 `unsafe` 的打印与参数判断，并可创建新文件而不覆盖旧文件。先跑 [文件复制示例](examples/morcopy/main.mor)，用法见[中文入门指南](START.md)。

In 0.22: bounded line and byte processing, a native [log search](examples/morlog), and an [integer config reader](examples/morconfig). 0.22 增加日志搜索和整数配置读取：[中文教程](START.md#找日志查配置)。

0.23 adds descriptor-relative directory traversal and [morfind](examples/morfind/main.mor), a read-only file search tool. 0.23 新增目录遍历和文件搜索：[中文入门](START.md)。

The SDK includes reusable HTTP parsing and a bounded multi-request local [HTTP demo](examples/morserve/main.mor). 本 SDK 可以在本机跑 TCP 和可处理多个连接的 HTTP 小服务，见 [中文入门](START.md)。

0.57 adds pure streaming SHA-256 and a native bounded read-only [morhash](examples/morhash) file digest tool. SHA-256 is not authentication. 0.57 增加纯标准库流式 SHA-256 文件摘要，不代表身份认证。

## Start here / 从这里开始

已有可信安装包时可直接[离线安装](INSTALL.md)，无需 Git。安装后用 `moraine new hello --zh` 创建中文工程，
进入目录运行 `moraine run`。原生工程省略 `--zh`。在项目里运行 `moraine add pricing` 即可试用[中文定价包和离线依赖管理](PACKAGES.md)。使用 `moraine orm demo` 体验[中文商城、MySQL 模型包和迁移](examples/orm/README.md)。以下是源码开发方式。

Try a native terminal app first. No Rust, Node.js or QEMU is needed for this part. / 建议先做一个终端小程序，这一步不需要 Rust、Node.js 或 QEMU。

From the source or unpacked SDK directory, with Python 3.11 or 3.12 and a usable native toolchain (see the exact tested matrix in [VALIDATION.md](VALIDATION.md)). [English installation](INSTALL.en.md) / [中文安装](INSTALL.md):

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
- **Offline projects:** [Local packages](PACKAGES.md), explicit dependency locks, and a syntax-aware formatter. Explicit signed-registry HTTPS fetch is available; no implicit network fetch or installation hooks.
- **Editor:** [Stdio LSP and optional integration](IDE.md). Editor assets are included; no IDE extension is installed or published by the SDK.
- **Systems experiments:** The [kernel guide](KERNEL.md) covers QEMU boot, scheduling, page tables and a restricted user-app ABI. This is not general ELF loading, a production sandbox, or a claim of physical hardware support.

原生构建已实测 **Intel Mac（x86_64）** 和 **Linux x86_64**。内核/用户应用示例需要 Linux 的 GNU 工具和 LLVM；运行它们还需要 QEMU system x86。Apple Silicon 已有历史 GitHub CI 验证；当前提交以最新 CI 为准。Windows 和实体机启动未验证。1.0 前，语言、包和 ABI 接口仍可能变化。

## Tests and distribution / 测试与打包

```sh
python3 -m unittest discover -s tests -v
out="$(mktemp -d)"
./moraine release build -o "$out/moraine-0.225.0-sdk.tar.gz"
./moraine release verify "$out/moraine-0.225.0-sdk.tar.gz"
```

The offline SDK has a strict file list and an internal SHA-256 manifest. It does not bundle Python, LLVM, GNU tools or QEMU. See [third-party tooling](THIRD_PARTY_NOTICES.md). Verification checks integrity against the manifest, not who published the archive. Use a trusted source for the archive's outer checksum.

[Language specification / 语言规范](SPEC.md) · [Developer guide / 贡献指南](CONTRIBUTING.md) · [Security / 安全政策](SECURITY.md) · [License / 许可证](LICENSE)

0.58 adds bounded chunk reads and [morrecords](examples/morrecords), a native raw LF record summary with constant buffer space.

0.59 adds atomic bounded chunk output and [morstreamcopy](examples/morstreamcopy), a native byte-exact exclusive file copy.

0.60 adds compiler-native scalar IEEE binary32 and binary64 floating point, with exact decimal literals, checked conversions and [morfloat](examples/morfloat). See [1.0 readiness](ROADMAP.md).

0.61 adds explicit numeric generic domains, bounded nested value records and scalar float outcomes. See [morcompose](examples/morcompose).

0.62 adds two independent explicit numeric type parameters with bounded deterministic specialization and domain-aware diagnostics. See [mormulti](examples/mormulti).

0.63 introduces an **experimental offline Chinese syntax**. Run the same native compiler via `moraine zh run examples/chinese/sum.zh` (55). It is not arbitrary natural language, a GUI framework, an AI service or a new runtime. [中文编程实验规范](CHINESE.md).

0.64 adds UTF-8 literal and explicitly owned text output in the Chinese frontend and native std:io.write_chunk. Try [hello.zh](examples/chinese/hello.zh). See [offline installation and future IDE integration](INSTALL.md).

0.65 adds explicit pinned ordinary package imports from the experimental Chinese frontend. See [zh-package-demo](examples/zh-package-demo) and CHINESE.md for auditable lower/lock/run and read-only draft diagnostics.

0.66 adds an explicitly authorized, finite loopback HTTP/JSON service driven by Chinese source, using a locked local package and safe readonly text borrowing. See [zh-http-demo](examples/zh-http-demo). Never binds externally or calls a model/database.

0.67 adds a bounded server-rendered HTML status page at GET / in the pinned Chinese demo (petapi 1.1.0). The same Chinese score and label drive the existing JSON routes; no JavaScript or external resources.

0.68 supports explicit bounded UTF-8 argv in ordinary Chinese programs, with a native Chinese event/state machine example (examples/chinese/pet-state.zh). No model, network, persistence or GUI.

0.69 includes a local Mac AppKit desktop example ([pet-window](examples/pet-window)), driven by the actual compiled Chinese state machine. Swift handles UI/IPC only; no model/network/persistence.

0.70 adds general bounded UTF-8 argument validation and uses the existing AppKit example to test native data/event separation, host lifecycle and simple offline replies. Desktop pet is an application validation fixture, not the language product. See APP-VALIDATION.md.

0.71 adds transactional typed bounded text argument input, read-only Chinese function borrows and scalar typed outcomes/exhaustive matching, with two independent pure locked packages. See examples/zh-text-input and SPEC.md; no new owner ABI, GUI or model API.

0.72 exposes checked deterministic ordinary package source interfaces and read-only compatibility comparison from exact verified archives (moraine package interface / package compare). It distinguishes source additions, breaking signatures/nominal changes, and capability expansion; not stable binary ABI or behavior compatibility. See PACKAGES.md and examples/package-interface.

0.74 adds an affine owned UTF-8 success / u8 error result for ordinary
functions and packages, with explicit moves, exhaustive matching and normal
scope cleanup. It is intentionally not a general owned generic type.
See [the native and Chinese example](examples/owned-result/README.md).

0.75 extends the shared affine result mechanism to byte, signed and unsigned
32-bit vectors. Type identity, explicit moves and the existing bounded
allocation contract hold across ordinary packages. See [vector result demo](examples/vector-result/README.md).

0.76 adds conservative structured if/else ownership joins and allows explicit
moves through nested conditional scopes. All continuing paths must agree;
loops, match branches and unsafe blocks remain barriers for outer values.
See [ownership flow](examples/ownership-flow/README.md).

0.77 adds finite nominal owned record success results with u8 errors, preserving
qualified source identity, existing member cleanup order and explicit moves.
See the [native and locked Chinese package consumers](examples/record-result/README.md).

0.78 adds non-owning named enum errors to scalar and existing affine results,
with precise cross-package identity and exhaustive matching. See the
[typed-error example](examples/typed-error/README.md).

0.79 extends the same nominal result contract to integer/bool error data; see [payload-error](examples/payload-error/README.md).

0.80 adds explicit same-error typed propagation with deterministic early-return resource cleanup; see [try-result](examples/try-result/README.md).

0.81 adds bounded acyclic nested owned records and leaf borrows with whole-tree affine moves; see [nested-record](examples/nested-record/README.md).

0.82 supports fixed-width integer and bool fields alongside affine resources, including nested scalar assignment, whole-tree moves and precise cleanup; see [mixed-record](examples/mixed-record/README.md).

0.83 provides synchronous non-escaping shared owned-record views with per-leaf loan checking, no heap data copy, and unchanged ownership; see [borrow-record](examples/borrow-record/README.md).

0.84 adds actual integer-domain vector factories and borrowed generic views across all eight fixed-width integer types, with a shared width-parametric runtime; see [generic-vector](examples/generic-vector/README.md).

0.85 implements a bounded owning UTF-8 text vector with explicit allocation transfers, transactional failure, and recursive resource destruction; see [text-vector](examples/text-vector/README.md).

0.86 adds bounded synchronous parallel_map task groups with native pthreads, deterministic output and transactional spawn failure; see [task-group](examples/task-group/README.md).

0.87 adds a bounded loopback HTTP JSON POST API (pure Moraine stdlib on the existing transport) and a real locked native/Chinese [record service](examples/json-service/README.md), not a production web server.

0.88 links the existing system SQLite engine only for hosted programs importing std:sqlite, with explicit db.local capability for projects, typed parameter and bounded handle APIs, transactions and real locked native/Chinese [local record examples](examples/sqlite-records/README.md). Not a remote database driver or production sandbox.

0.89 combines the actual local HTTP JSON and SQLite APIs in a reusable independent [record CRUD package](examples/record-crud/README.md): persistent native process restart, explicit mutation policy, bounded pagination and deterministic Chinese caller, no AI or production services.

0.90 adds a bounded loopback-only HTTP(S) JSON client using installed system libcurl with real TLS certificate/hostname verification and explicit net.loopback.client, plus a [locked native/Chinese local echo client](examples/http-client/README.md). No remote services, credentials or AI.

0.91 validates a real local TLS [synthetic chat-completions client package](examples/model-client/README.md), including typed errors, bounded Bearer and actual JSON array/usage/schema processing; no real model, credential or external service.

0.92 adds optional installed Oracle MySQL 8.x local Unix socket [prepared CRUD package](examples/mysql-records/README.md) with explicit db.mysql.local. No default server discovery, installation or credentials. The current SDK also supports explicit identity-verified TCP/TLS and bounded synchronous connection pools. Real integration requires existing client headers/library and an isolated server; unsupported platforms fail explicitly.

0.93 adds optional hosted SDL2 [native desktop canvas](examples/desktop-canvas/README.md) with real software drawing/readback, bounded own-window events and explicit `ui.desktop` capability. Native/Chinese locked packages share one compiler; no model or business-specific syntax. Linux dummy rendering is not visible desktop validation.

0.94 adds the reusable explicit private-file capability and [configured native role/TLS integration](examples/configured-desktop/README.md). Ordinary packages, exact public config, separate caller-selected private credential file and real loopback TLS; SDL2 events and native role/status canvas, with terminal-only reply text. Synthetic protocol server only, no real AI/provider; synchronous network still blocks the preview, not production-ready.

0.95 adds optional [native system-font desktop text](examples/desktop-canvas/README.md) and the actual [Chinese role text UI](examples/configured-desktop/README.md): typed input, status and validated local synthetic model replies are shaped, wrapped and drawn into the application's own SDL canvas. CoreText on Mac, Pango/Cairo and installed system fonts on Linux. No bundled fonts or user-image assets; native color glyphs where available and backend-specific fallback/metrics; no full text editor, actual provider or async network.

0.96 adds bounded main-thread cooperative asynchronous local HTTP/TLS via libcurl multi, two generation-checked task slots, explicit poll/take/cancel/close, and a monotonic three-second request deadline. The same ordinary Chinese/English desktop application can cancel with Escape, resend, handle close while a synthetic reply is pending, and repeat submissions. Old sync API and audit permissions remain. No real provider, external network, general-purpose async syntax or worker-shared state.

0.97 adds generic bounded RGBA8 compositing and a strict subset PNG decoder using existing system zlib and SDL (no image-library installation/bundled binary), plus a runnable Chinese/English ordinary package application with actual clickable controls and one explicit previous successful context turn. The synthetic TLS server verifies the prior user/assistant/new user data and reset behavior. This is a developer preview app acceptance project, not a complete desktop pet, live model provider or production GUI framework.

0.98 adds a verified explicit SDK extension catalog and locked starter creation for native/Chinese development, opt-in persistent local SQLite CRUD development mode, nonblocking bounded TCP read/write readiness and incremental JSON HTTP parsing, and request-state-driven desktop cancellation regression. See [developer quickstart](GETTING-STARTED.md). No public registry or production deployment is claimed.


0.99 introduces native and Chinese short-circuit boolean logic, opt-in bounded local REST method/route parsing and a locked SQLite CRUD package (recordcrud 1.2.0) demonstrating conventional GET/POST/PUT/DELETE routes. The existing GET/POST API and older demo entry points remain unchanged. See [REST quickstart](GETTING-STARTED.md).

Optional [Vue 3 + Moraine REST development example](examples/vue-records/README.md): independent frontend, guarded local bridge and actual SQLite backend. Node is not a core SDK requirement.

0.99.2 adds structured nearest-loop break/continue, including Chinese 跳出/继续, with lexical owner and defer cleanup on every exit path. The existing loop ownership boundaries remain conservative.

0.99.3 adds an explicit opt-in bounded multi-field UTF-8 REST query API, including Unicode search and numeric pagination while preserving strict legacy routing and local-only transport policy.

0.99.4 adds exact full-range i64/u64 text and JSON codecs, signed SQLite 64-bit bindings, and signed/unsigned local MySQL 64-bit parameter and result handling without floating-point rounding or sentinel ambiguity.

0.99.5 exposes `moraine quickstart list/create/export` directly and creates ready-to-build Chinese REST projects with optional explicit local ports; the older Python quickstart command remains compatible.

0.99.6 adds read-only live `.zh` diagnostics on the same stdio language server, using the Chinese source map, exact locked packages and actual compiler checks for unsaved drafts. Chinese completion and same-document navigation are available. Since 0.110.0, use `moraine fmt main.zh` or Format Document in VS Code with the language server running.

0.99.7 provides an optional installable local VS Code-compatible language extension with both `.mor` and `.zh` grammars and explicit, trusted local SDK connection. See [editor extension](editors/README.md); no Marketplace publication or automatic SDK install.

0.99.8 introduces standalone Chinese-authored modules and explicit public functions; ordinary versioned packages can now be authored and consumed using Chinese names without new runtime package semantics. See [Chinese library case](examples/zh-module-library/README.md).

0.99.9 adds direct, allowlisted Chinese standard library imports, explicit mutable integer-vector borrows and bounded byte-string slices. The ordinary compiler and capability audit remain authoritative. See the [real local HTTP/SQLite and codec examples](examples/zh-direct-stdlib/README.md).

0.100.0 adds explicit locked Chinese entry preparation (no implicit build or execution) and three independent direct-stdlib quickstarts. See [Getting started](GETTING-STARTED.md). This is still a developer preview, not 1.0.

The same preview adds an opt-in exact Unicode JSON member lookup and explicit owned UTF-8 text construction in Chinese helper functions and packages. No new FFI/network authority or legacy ASCII API change.
