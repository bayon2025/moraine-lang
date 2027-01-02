# Validation ledger / 验证记录

## 0.225.0 · 中文项目调用 C 静态库

Intel Mac 实测 C 与 Moraine 浮点调用、静态库包装和中文项目链接。核心回归 25 项和发行检查 8 项通过。隔离用户目录从本地签名站点安装 0.220.0、升级到 0.225.0，按手册运行中文示例成功，回退并重新选择新版后两个版本均通过校验。

## 0.224.0 · 锁定项目链接静态库

Intel Mac 实测通过，第三方静态库编译、错误摘要、参数符号冲突、缺少权限及失败时保留旧产物。

## 0.223.0 · 打包第三方静态库

Intel Mac 实测通过，独立 C 消费程序、浮点桥接、库包校验 3 项，覆盖错误声明与禁止覆盖。

## 0.222.0 · 核验 C ABI 库包

Intel Mac 实测通过，静态库与动态库、固定摘要、篡改拒绝。

## 0.221.0 · 浮点标量跨 C ABI

Intel Mac 实测通过，浮点与 C ABI 共 7 项，含混合精度双向调用及 i386 拒绝。

## 0.220.0 · 本机文件传输

Intel Mac 两个锁定中文项目使用回环 TCP，空文件与 1 MiB 二进制传输逐字节一致。网络、文件及权限 27 项和发行、原生 WebSocket 9 项测试通过，编辑器 3 项、发行签名 5 份校验通过。隔离目录从本地签名站点升级 0.215.0、复跑手册第 20 章、回退并重新启用。其他平台以 CI 为准。

## 0.219.0 · 限长文件接收与原子提交

Intel Mac 实测通过，接收与目录测试，含超限、截断、错误标记、未授权写入和同名保护。

## 0.218.0 · WebSocket 双向关闭

Intel Mac 实测通过，三项会话测试，含双向关闭、非法状态码、无效原因、原生分片与握手限制。

## 0.217.0 · WebSocket 文本与二进制消息

Intel Mac 实测通过，中文跨帧、Ping、空消息、二进制和非法 UTF-8，原有二进制接口复测。

## 0.216.0 · TCP 长度前缀记录

Intel Mac 实测通过，records 与 network，覆盖连续记录、空载荷、截断和超限。

## 0.215.0 · 交互灯光面板

Intel Mac 使用 SDL2 dummy 软件画布验证灯光面板、事件回放与运行时限检查。未进行可见窗口人工操作。桌面与发行回归 23 项、编辑器 3 项、5 份签名核验通过。隔离目录使用本地传输读取签名文件，验证 0.210.0 升级、运行面板、回退和重新启用。

## 0.214.0 · 滑块与位置换算

Intel Mac 实测通过，复选框与滑块 2 项，覆盖端点、中点、非法尺寸、越界数值与轨道像素。

## 0.213.0 · 复选框与键盘焦点

Intel Mac 实测通过，2 项隐藏窗口测试，覆盖选中、清除、焦点环绕和命中边界。

## 0.212.0 · 独立控件事件循环

Intel Mac 实测通过，SDL2 真实事件队列注入、窗口布局和中英文锁定工程 3 项。

## 0.211.0 · 窗口布局与边框

Intel Mac 实测通过，SDL2 dummy 软件画布布局、越界、事件与资源释放 2 项。

## 0.210.0 · 万项数据处理验收

运行 `./moraine zh run examples/zh-systems/pipeline.zh`。示例构造从 10000 到 0 的倒序列表，过滤零、升序排列，逐项核对并通过可变借用写入优先队列。最后只读检查最小值和总数。成功退出码为 0，无需数据库或代码工坊。

Intel Mac 预编译后预热一次，20 次独立进程运行中位数 6.55 ms，包含进程启动。修复中文借用诊断兼容性后，15 项回归通过。编辑器 3 项测试与 5 份发行签名核验通过。隔离目录以本地传输读取签名站点，实测从 0.202.0 升级、回退并重新启用。其他平台以 CI 为准。

## 0.209.0 · 跨通道轮转调度

Intel Mac 实测通过，6 项调度、容量、取消及任务号测试，双通道示例另行复测。

## 0.208.0 · 整数列表过滤、映射和排序

Intel Mac 实测通过，3 项集成测试覆盖空结果、负数、重复值、顺序和错误回调。

## 0.207.0 · 文本与整数集合、数值字典

Intel Mac 实测通过，13 项集合及原生映射测试，含重复添加、最大无符号键和错误值类型。

## 0.206.0 · 同类型列表批量追加

Intel Mac 实测通过，覆盖结构体文本复制、自追加拒绝、跨函数列表与删除，共 4 项。

## 0.205.0 · 容器可变借用

Intel Mac 通过 mutable_containers、readonly_containers、container_module、container_widths、try_generic_container，含二次借用、互斥、禁止释放和移动。

## 0.204.0 · 容器只读借用

Intel Mac 实测 readonly_containers、queue、box、vector 通过。覆盖跨模块、多重只读借用、空队列和非法写入、移动、释放。

## 0.203.0 · 泛型调用的结果推导

Intel Mac 实测 11 项通过，覆盖显式特化结果、移动推导、类型冲突、重复移动、错误传播和所有权控制流。

## 0.202.0 · 中文容器错误传播

Intel macOS 本机通过以下 12 项测试，包含推断与显式标注、移动具名结果、错误码 7 传播、类型冲突拒绝和泛型调用组合。编辑器 3 项测试通过。跨平台结果见本次提交的 CI。

```sh
PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_try_owners test_try_result test_ownership_flow test_language_stage.Stage.test_generic_owners test_language_stage.Stage.test_container_transfer test_language_stage.Stage.test_try_generic_container
```

## 0.201.0 · 整数泛型容器

Intel macOS 本地运行 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_generic_owners test_generic_vector test_vector_outcomes`，10 项通过。覆盖跨模块两类容器的 16 个整数实例、格式化、浮点约束拒绝、类型混用及缺少移动。

## 0.200.0 · 有界任务调度

Intel macOS 本机验证 8 个执行槽位与 64 个等待位置、满载拒绝、按任务号移除排队项、取消其他信箱、关闭后排空、权限检查和 32 项中文计算示例。另将 test_schedule_limits 中的 C 测试连续运行 500 轮，通过 AddressSanitizer 和 UndefinedBehaviorSanitizer 检查。未测多租户公平性或长期生产负载。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_language_stage test_parallel test_capabilities test_lsp
python3 -B -m unittest test_online_site test_release test_skill test_sdk_online.HistoricalSDKTests
(cd editors/vscode && npm test)
```

[中文运行步骤](examples/zh-systems/README.md)包含工程锁、权限检查和调度示例。远端平台验证以本次提交的 CI 为准。

## 0.199.0 · 调用方导入别名重构

Intel macOS 本地运行 `PYTHONPATH=tests python3 -B -m unittest test_lsp test_language_stage.Stage.test_alias_rename test_language_stage.Stage.test_navigation`，40 项通过。覆盖中英文入口、特征约束、版本化编辑、命名冲突和依赖变更。通过语言服务器接口验证，未手工操作图形编辑器。

## 0.198.0 · 网络安装与重试

Intel macOS 本地测试覆盖真实回环 TLS 连接复用、读取超时丢弃部分响应、单次重试、阶段超时、固定地址切换、证书与签名拒绝、缓存和信任记录保护。新版下载器在隔离目录从官方站点安装并核验 0.197.0，用时约 32 秒，仅为一次实测。此前测试遇到握手、读取与阶段超时。网络条件仍会影响完成时间。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_registry_fetch test_online_site test_release test_skill test_sdk_online.HistoricalSDKTests test_sdk_online.SignedSDKTests.test_install_update_rollback_and_same_sequence test_sdk_online.SignedSDKTests.test_denials_before_archive_and_native_selftest
(cd editors/vscode && npm test)
```

[上版发行 CI](https://github.com/bayon2025/moraine-lang/actions/runs/53077881143) 通过 macOS 15 和 Ubuntu 24.04 的 Python 3.11、3.12 矩阵及 Windows x64 核心 ABI。专用 portable 与 strict-linux-deploy 未运行。

## 0.197.0 · 单任务协作取消

Intel macOS 本地分组通过 44 项 Python 测试和 3 项编辑器测试。两个任务共用信箱，只取消一个，另一个正常完成。验证运行中重复请求、取消后暂占容量、禁止提前释放、拒绝过期编号、128 次槽位复用、缺失权限和纯工作函数限制。C11 严格警告检查通过。远端平台结果以该提交的 GitHub Actions 为准。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_language_stage test_parallel
python3 -B -m unittest test_online_site test_release test_skill test_sdk_online.HistoricalSDKTests test_capabilities
cc -std=c11 -Wall -Wextra -Werror -pthread -fsyntax-only stdlib/task.c
(cd editors/vscode && npm test)
```

[运行示例](examples/zh-systems/README.md)需要声明 `task.parallel`。0.196.0 的容器改动随本次发行一起提供。

## 0.196.0 · 跨函数容器

Intel macOS 本地分组通过 61 项 Python 测试（含单独运行的整数宽度测试）和 3 项编辑器测试。另用离线安装器在临时管理目录安装 SDK，从仓库外运行随包的 [transfer.zh](examples/zh-systems/transfer.zh)，输出 `-2`。未进行本版远端 CI、公开签名或发布。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_language_stage test_vector_outcomes test_ownership_flow test_try_result test_generic_vector test_vectors test_text_vector
python3 -B -m unittest test_skill test_release test_sdk_online.HistoricalSDKTests
(cd editors/vscode && npm test)
```

覆盖两类容器各八种整数、中文结果参数转交、跨模块成功与失败路径、移动后再用、窄化和容器种类混用。裸容器参数、共享引用及跨平台运行不在本次验证范围。

## 0.195.0 · 锁定工程只读检查

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_audit`。核对中文生成入口、依赖、权限与测试用例数量，不运行程序。 [示例与说明](examples/zh-systems/README.md)

本阶段 Intel macOS 源码版分组通过 107 项测试。另用离线安装的 rules 包实测 audit，核对依赖记录和未创建构建目录。C 运行库通过 C11 严格警告检查。跨包导航通过语言服务器测试，未在图形编辑器中手动操作。

[发行提交 bb78bd9 的 GitHub CI](https://github.com/bayon2025/moraine-lang/actions/runs/53070528829) 通过 Ubuntu 24.04 x86_64、macOS 15 Apple Silicon 的 Python 3.11 和 3.12 矩阵，以及 Windows x64 核心 ABI。专用 runner 的 portable 与 strict-linux-deploy 未运行。

Intel Mac 使用官网签名安装器从 0.163.0 升至 0.195.0，回退后用新版管理器切回并核验两个版本。网络测试遇到 TLS 握手和读取超时，重试成功。另在解包的 Intel 工具链中放入这套双版本目录，实测便携页恢复命令。旧管理器直接切回会报清单错误，详见[安装说明](INSTALL.md#多版本安装与切换)。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_language_stage test_project_init
python3 -B -m unittest test_parallel test_task_group test_generic_vector test_vectors test_vector_outcomes test_ownership_flow
python3 -B -m unittest test_release test_skill test_sdk_online.HistoricalSDKTests test_lsp test_formatter
cc -std=c11 -Wall -Wextra -Werror -fsyntax-only stdlib/task.c stdlib/vector.c
```

## 0.194.0 · 锁定包的特征导航

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_navigation`。语言服务器支持补全、悬停、参数提示和定义跳转，拒绝读取被改动的依赖。 [示例与说明](examples/zh-systems/README.md)

## 0.193.0 · 局部独占盒与所有权转移

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_box`。验证覆盖写入、取空、移动后拒绝访问和类型检查。 [示例与说明](examples/zh-systems/README.md)

## 0.192.0 · 独立整数优先队列

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_queue`。编译器阻止普通向量写入、下标和可变借用破坏堆序。 [示例与说明](examples/zh-systems/README.md)

## 0.191.0 · 异步限时等待与协作取消

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_cancel`。区分超时、取消完成和普通关闭。 [示例与说明](examples/zh-systems/README.md)

## 0.190.0 · 包接口的特征兼容检查

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_interface_traits`。升级前检查移除的方法、支持类型与实现绑定变更。 [示例与说明](examples/zh-systems/README.md)

本阶段 Intel macOS 源码版分组通过 110 项测试。用互斥锁阻塞八个工作线程，验证第九次提交和过早释放失败，解除阻塞后逐项收回。按示例打包后移除公开特征，比较报告 removed-trait 并以 3 退出。未运行远端 CI 或其他平台安装验收。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_language_stage test_package_interface
python3 -B -m unittest test_parallel test_task_group test_generic_vector test_vectors test_vector_outcomes
python3 -B -m unittest test_release test_skill test_sdk_online.HistoricalSDKTests test_lsp test_formatter
python3 -B -m unittest test_zh_systems test_sdk_responses.SDKResponses.test_custom_json_and_hooks
```

## 0.189.0 · 中文项目跨包特征约束

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_trait_package`。使用锁定的离线包，分别验证中文和原生提供方。 [示例与说明](examples/zh-systems/README.md)

## 0.188.0 · 泛型最小优先队列

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_priority`。按元素类型排序，覆盖八种整数的极值、重复值和空队列。 [示例与说明](examples/zh-systems/README.md)

## 0.187.0 · 异步任务与结果等待

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_async`。验证预留容量、关闭后投递、纯函数限制和连续运行。 [示例与说明](examples/zh-systems/README.md)

## 0.186.0 · 独立有界消息通道

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_channel`。关闭后可取完剩余消息，释放后旧句柄失效。 [示例与说明](examples/zh-systems/README.md)

## 0.185.0 · 中文泛型与系统接口编辑器提示

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_editor`。中文泛型与系统接口编辑器提示。验证方法补全、悬停、定义跳转和调用参数提示。 [示例与说明](examples/zh-systems/README.md)

本阶段在 Intel macOS 分组通过 90 项测试。格式化器已修复跨行 JSON 括号匹配，另验证公共响应的 HTTP 输出。编辑器测试直接调用语言服务器。其他平台独立包和远端 CI 未验收。

```sh
export PYTHONPATH=tests
python3 -B -m unittest test_task_group test_generic_vector test_generics test_multi_generic
python3 -B -m unittest test_language_stage test_zh_systems
python3 -B -m unittest test_lsp test_formatter
python3 -B -m unittest test_release test_skill test_sdk_online.HistoricalSDKTests test_sdk_responses.SDKResponses.test_custom_json_and_hooks
```

## 0.184.0 · 中文延后释放资源

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_defer`。中文延后释放资源。验证提前返回、参数快照、逆序清理和禁止延后借用。 [示例与说明](examples/zh-systems/README.md)

## 0.183.0 · 有界线程流水线

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_pipe`。有界线程流水线。容量 1 和 13 均验证 512 项输出顺序，拒绝零容量。 [示例与说明](examples/zh-systems/README.md)

## 0.182.0 · 跨模块公开特征

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_import`。跨模块公开特征。检查实现签名、可见性、循环导入及格式化。 [示例与说明](examples/zh-systems/README.md)

## 0.181.0 · 泛型向量的安全读取、查找、交换与反转

Intel macOS 源码版通过 `PYTHONPATH=tests python3 -B -m unittest test_language_stage.Stage.test_vector`。泛型向量的安全读取、查找、交换与反转。支持八种整数宽度和符号组合。 [示例与说明](examples/zh-systems/README.md)

## 0.175–0.180 中文系统编程与泛型特征

Intel macOS 源码版。用 `PYTHONPATH=tests python3 -B -m unittest test_zh_systems` 复测。网络使用本机回环，桌面使用 SDL2 虚拟显示。未验收其他平台独立安装包。

- 0.175.0 · 目录复制、移动、新建、环境读取和子进程捕获。运行时分别确认 --directory、--file-write、--env-read、--spawn，缺少确认会拒绝执行。 [files.zh](examples/zh-systems/files.zh)、[process.zh](examples/zh-systems/process.zh)
- 0.176.0 · 可选标量的有值、无值和尝试传播，区分零值与缺失。 [options.zh](examples/zh-systems/options.zh)
- 0.177.0 · 并行映射和并行直到，支持取消后保留输出，拒绝同一向量同时充当输入和输出。 [tasks.zh](examples/zh-systems/tasks.zh)
- 0.178.0 · 本机 UDP 和 WebSocket 二进制回送、SDL2 隐藏窗口按钮命中及选中色读回。 [network.zh](examples/zh-systems/network.zh)、[buttons.zh](examples/zh-systems/buttons.zh)
- 0.179.0 · 原生多方法接口的静态分派和逐项签名校验，支持 Self 返回类型。 [rules.mor](examples/zh-systems/rules.mor)
- 0.180.0 · 中文特征、单参数泛型约束与显式类型调用，校验绑定完整性和类型。 [rules.zh](examples/zh-systems/rules.zh)

0.180.0 集成复测通过 27 项。仓库根目录运行以下命令。另用全新目录逐行验证文件、进程示例与 `moraine run` 的授权转发。macOS 临时目录可能经过符号链接，文件示例使用 `pwd -P` 获取真实路径。

```sh
PYTHONPATH=tests python3 -B -m unittest test_zh_systems test_zh_package.ChinesePackageTests.test_capability_and_import_boundary test_sdk_responses.SDKResponses.test_custom_json_and_hooks test_sdk_responses.SDKResponses.test_includes_and_lock test_zh_stdlib test_release test_skill test_sdk_online.HistoricalSDKTests
```

## 0.163.0 开发者预览 · 公共响应及官方技能

Intel macOS 源码版及隔离 SDK 安装。运行 `PYTHONPATH=tests python3 -B -m unittest test_sdk_responses test_skill`。真实 HTTP 覆盖自定义字段、转义、嵌套数据、无效原值、401 和 405 响应头、项目公共文件锁定及拒绝越界。隔离 Oracle MySQL 实测登录、身份、校验、创建及分页。离线安装校验技能清单与文件摘要，工坊专家在隔离 SDK 上检查引入的公共源码及未引入草稿。原有 Web、中文、快速创建、旧响应扩展、发行及在线安装相关回归通过。

在 Intel Mac 上复用已安装独立包的 Python 和编译工具链副本，装入本地 0.163.0 归档。空 PATH 下运行 tools/portable_macos.py 的 check，核对内置技能版本、公共源码清单、真实 401 及中文 JSON 往返。另用临时工坊后端副本指向本地候选，跳过网络安装步骤，新建 zh-web，修改 code 为 biz 后重新编译，健康探测通过，/denied 返回 HTTP 401 和 biz 10001。隔离 portable 安装目录中工坊专家两组测试并行运行，4 项通过。SDK 只读校验允许共享锁，写操作仍独占。

上述本地安装验证使用本地归档或测试签名，不能代替正式签名、远端 CI、Apple Silicon 和 Linux 平台验收。

## 0.162.0 开发者预览：独立 MySQL 和部署

Intel macOS、隔离 Oracle MySQL 8.0.41。在同一中文后台工程中验证 Unix socket 与显式 TCP/TLS，真实写入、角色隔离、并发读、数据库停止后 /ready 返回 503、重启后数据和连接恢复。错误 CA、错误主机名、混合配置被拒绝；初始化过 MySQL 客户端的父进程不会再启动数据库工作进程。移除临时源码工程并清空 PATH 后，导出的原生二进制仍能使用 TLS MySQL（工作进程复用开启）。生成的 Nginx 模板在隔离回环端口使用测试证书经过真实 HTTPS 和业务请求验收。

本轮 test_deploy、test_admin、test_mysql、test_quickstart、test_release、test_online_site、test_release_preflight 共 49 项通过（490.624 秒）。未验收真实云数据库、Linux systemd 实机或公开生产环境；不是全编译器套件或公开签名发行验收。本地测试阶段使用 0.161.0 线上基线。发行前另行复测账号配置、MySQL TLS 和安装流程。测试使用独立临时数据库和目录。

## 0.152.0 Intel Mac 本地工具链

在 macOS 13 x86_64 使用 CPython 3.12.13、Zig 0.13.0 和 OpenSSL 3.6.1。运行 [打包脚本](INSTALL.md#独立工具链试用)后，验收在临时 HOME、空 PATH 和带空格的路径下从归档启动。中文 sum.zh 输出 55，zh-web 锁定构建后 GET /health 与 POST /users/preview 均为 200，中文用户字段往返一致。另用本机沙箱限制读取开发工具和 Homebrew 目录复测。该实验不覆盖全新操作系统、在线升级或其他架构。

## 0.151.0 开发者预览

[多团队与账号验收](#多团队和账号管理) · [Web 工作台、压测与跨语言对照](#web-工作台性能验收) · [在线手册](https://bayon2025.github.io/moraine-lang/web.html)

## 0.139.0 Web 开发者预览

Intel macOS，Oracle MySQL 8，复用和排队同时打开。每组 60 秒，3,000 行，4 工作进程，8 个请求一批，每秒 48 次。两组运行时间部分重叠，每组仅测一次。建连事件包含就绪探针，管道指标为尽力记录。停止后未检测到残留连接或进程。

| 场景 | 成功 | 写入对账 | 建连事件 | P95 / P99 |
|---|---:|---:|---:|---:|
| 工单 HTTP | 2880/2880 | 576 | 15 | 15.868 / 18.933 ms |
| 预算 HTTPS | 2880/2880 | 576 | 15 | 24.126 / 43.773 ms |

另用隔离实例检查同一 MySQL 连接编号复用、断连后拒绝写入、新请求替换连接、注销失效、数据库重启与恢复，导出团队和成员两张表并在另一测试库恢复、核对团队记录。未模拟提交瞬间断电。

## Local 0.131.0 development checks

Intel macOS with isolated Oracle MySQL. Two early HTTP burst runs ended with a transport error. After giving existing streams a bounded readiness turn when the receive limit is reached, the original strict benchmark passed in both labs. Each ran 60 seconds with 3,000 rows, 4 workers, bursts of 8 at 48 attempts/s, 80% reads and 20% writes, queue enabled. No retries, no remaining database sessions or child processes. These single runs do not establish long-term reliability.

| Lab | Successful / attempted | Confirmed writes | Queued / returned to parser | Success p95 / p99 |
|---|---:|---:|---:|---:|
| HTTP tickets | 2880 / 2880 | 576 | 1440 / 1440 | 49.446 / 91.136 ms |
| HTTPS budget | 2880 / 2880 | 576 | 1445 / 1445 | 56.106 / 95.750 ms |

The earlier 0.129.0 tickets run measured 1,440 successes and 1,440 immediate 503s. The new success percentiles include queued requests. Database opens still account for about 71% of summed worker time. This implementation changes admission, with no persistent worker pool yet.

## Developer preview 0.130.1 — GitHub Pages connectivity

The original Pages installer was reachable by curl, but synthetic DNS on the release host returned a benchmarking-range address. For this exact official channel only, 0.130.1 uses a known public Pages address when all answers are synthetic. It retains the original HTTPS hostname, TLS verification, signature and digest checks. Other origins, mixed results and private destinations retain the strict policy.

## Developer preview 0.130.0 — network distribution

Intel macOS, Python 3.11, Clang and OpenSSL 3. The local release, inventory, HTTPS registry and managed SDK modules ran 23 tests. The new online site and dependency modules ran 7 more. All passed without skips. The editor policy suite passed all 3 tests and a matching VSIX was built. These are targeted checks. The full 0.129.0 results below belong to the previous commit.

The new end-to-end test uses a fresh HOME with no SDK, an HTTPS static site, temporary signing keys and a separate test CA. It checks the bootstrap digest, detached Chinese frontend, all ten packages, rejected modified downloads, sync and upgrade preview. After shutdown and deletion of the installer it imports signed packages into a Chinese project, checks provenance and runs it to print 42. A loopback test is distinct from live Pages deployment. See GitHub Actions for per-commit Linux and Apple Silicon status.

## Developer preview 0.129.0

This batch adds opt-in phase diagnostics to existing hosted service workers, not queueing or acceleration. No change to the existing worker count, admission/rate policy, authentication/session state, native SQL semantics or connection isolation. The default access log remains unchanged. When explicitly requested with `MORAINE_WORKER_METRICS=1` and a pipe output, runtime diagnostics are bounded atomic best-effort nonblocking writes; do not use as a complete audit trail. The TLS supervisor admits only fixed names and three bounded integer fields; no routes, SQL, credentials, native error text, or business records. See [Web deployment](examples/web/README.md#可选阶段诊断).

### Measured attribution

A freshly installed 0.129.0 SDK ran the tickets lab on actual Intel macOS with an isolated Oracle MySQL 8.0.41 fixture, the same 3,000 rows, deterministic 80% read/20% write mix, four worker cap, and eight simultaneous short-connection arrivals per group, 48 arrivals/s for 60 seconds. **2,880 attempts: 1,440 HTTP 200 and 1,440 HTTP 503; 0 HTTP 429.** Observed rejection events were exactly 1,435 `worker_capacity` and 5 `pending_capacity`. That matches the client 503 count in this run; it is not a guarantee that every later event is captured. Actual elapsed 59.859s, 24.06 confirmed successes/s, client successful p50/p95/p99 **20.640/24.307/25.977 ms**, 282 confirmed writes matched DB data. No replay, zero retained connections and processes after shutdown; port closed; 56 approximate resource samples.

Including two readiness probes, 1,442 completed workers reported 14.519064s summed worker time, 1,442 database opens totaling 10.614464s (~73% of **summed worker time**, not CPU, client latency or a percentile); prepare 0.356869s, execute/fetch step 0.595436s, explicit commit 0.022530s, acquire 0.026947s, release 0.160209s; no reported DB phase errors. This measured sample supports prioritizing persistent child-owned connections and bounded admission to address actual connection overhead and worker saturation, without claiming that these changes are implemented. The 64/s admission ceiling remains; there is no production throughput claim.

Separate real installed candidate acceptance (prior to the version metadata bump, same stage implementation) passed both new labs in 84.560s:
- Four concurrent SQL readers deliberately blocked on a private table lock; /health and /auth/me remained responsive, two extra business/readiness requests 503 matched exactly two worker-capacity events. A separate 70-health request window returned six 429, matched six rate events; six incomplete socket requests caused one more health 503, matched one pending-capacity event. Database and connection recovery passed.
- Real verified HTTPS budget service cap2, a controlled 40-request c4 business GET burst produced eight correct responses and 32 503, matched exactly 32 worker-capacity events. The actual transaction lab reported three successful explicit commit and four rollback calls; cap4 burst yielded 40 successes. Stopping Oracle MySQL yielded two 503 (readiness and business), matched two failed database-open calls, then readiness recovered.
- Native legacy access log exact JSON passed; opt-in pipe saturation test deliberately withheld consumption of 100,000 access and 100,000 rejected-validation metric writes; process still exited within five seconds and every captured line was a complete allowed JSON record (some dropped as specified). TLS fixed-schema tests rejected unknown names, extra fields, booleans, negative/overflow values and errors exceeding counts.

Final 0.129.0 focused compatibility suite: **37/37 PASS (108.602s)**, no skips, covering native network/worker lifecycle, MySQL native and verified TLS, release verification/installation, default Web rate/partial-request behavior, TLS proxy/real Oracle admin deployment and lab contracts. This is not a new whole-SDK platform matrix run.

### Independent full-source acceptance (2026-12-29)

An independent verification of the **exact clean runtime commit `4091b76e447bd90e3ecad9125dc4768b2d2b1707`** ran all 106 `tests/test_*.py` modules once, from two independent Git archives and distinct fresh private HOME directories on Intel macOS. The module sets were checked against the logs (53 + 53; no omission, duplicate or unexpected module). Both shards exited zero: **538 total, 530 passed, 8 platform skips, zero failures and zero errors**. Shard A ran 263 (259 passed, 4 skipped) in 1012.784s; B ran 275 (271 passed, 4 skipped) in 1087.302s; parallel test wall time about 18 minutes 7 seconds. Real Oracle MySQL, HTTP/HTTPS, signed SDK and extension installation, independent first-backend tutorial, Chinese frontend, package/ORM/Web and LSP tests passed without platform skips. Source inventory: 637 tracked inputs. All temporary snapshots, HOME directories and test logs were removed after verification.

The eight skipped tests were platform-prerequisite gates, not hosted-backend failures:

- `test_bare_app.BareAppTests.test_build_two_independent_apps` and `test_bare_archive.ArchiveTests.test_compile_independent_cat_count_and_pack`: GNU Linux tools required.
- `test_kernel.KernelTests.test_kernel_layout_and_exception_instructions`, `test_bare.BareTests.test_linked_multiboot_image_structure_and_corruption`, `test_bare.BareTests.test_linux_no_libc_exec_positive_and_negative`: GNU Linux assembler/linker required.
- `test_kernel.KernelTests.test_kernel_qemu_irq_serial_trap_and_panic`, `test_kernel.KernelTests.test_kernel_qemu_page_capacity_depends_on_ram`, `test_bare.BareTests.test_qemu_machine_boot_positive_and_negative`: Linux GNU tools and QEMU system x86 required.

An additional exact-source cross-build on Intel macOS emitted `examples/core-target.mor` as an ELF64 AArch64 Linux relocatable object and `examples/morserve/main.mor` as a Mach-O ARM64 native hosted executable (EXECUTE/NOUNDEFS), including `_moraine_host_db_metric_start`, `_moraine_net_worker_start_bounded` and `_moraine_net_worker_drain`. These are compilation/link results, not real ARM runtime or Linux production deployment certification. The fresh installed SDK starter, native build/run/test, lock/formatter and stdio LSP smoke also passed on Intel macOS. Public release, production signing keys, public SDK/registry hosting and remote platform CI remain pending. The recorded full test run corresponds to the exact runtime commit above; this later ledger-only update does not change executable code.

The next queue design is intentionally not implemented: the parent already parses and consumes the request, tracks session revocation and owns the claimed stream. A correct bounded queue must preserve the complete authenticated request and exclusive stream ownership, reserve separate receive capacity for health/auth, recheck authorization and expiration before dispatch, expire and close tasks without replaying writes, reject under saturation/deadline with explicit metrics, and handle graceful/forced shutdown. It must prove real queue success improvement with p95/p99 latency bound and no access/transaction isolation regression; do not substitute a sleep in the parent, expand the rate limit, or infer completion from a response count.

## Historical developer preview (0.128.0, 2026-12-29)

This batch adds the reproducible [disposable sustained workload](examples/backend-labs/README.md#持续读写混合基准01280) to the authenticated SDK inventory, not a claim of a new database engine or persistent-worker architecture. The copied 0.127.0 source baseline matched every tracked file of formal commit `baa6ea3`; the underlying compiler, HTTP/ORM and worker runtime behavior is unchanged. A newly installed 0.128.0 preview on actual Intel macOS executed four independent private Oracle MySQL 8.0.41 schemas with 3,000 initial ticket/expense rows each, dedicated DML-only users, 80% deterministic read mixture (detail, page, relation, filter/aggregate), 20% distinct atomic ticket transitions or budget transaction writes. One application at a time, 8 client threads, one new TCP/TLS connection per request, smooth planned 48 arrivals/s, 60 seconds per phase, lower scheduling priority nice +5, no retry. Budget ran via real isolated Nginx 1.19.8 and certificate-verified HTTPS (functional local test, not a recommended production proxy). Tests did not use pre-existing databases, actual user credentials or public listeners.

| Actual smooth mixed load | Workers | Attempts / successes | 429 / 503 | Actual successes/s | All p50 / p95 / p99 ms | Read p99 / write p99 ms |
|---|---:|---:|---:|---:|---:|---:|
| Tickets, HTTP | 4 | 2880 / 2880 | 0 / 0 | 48.00 | 16.102 / 21.042 / 35.295 | 22.549 / 78.457 |
| Tickets, HTTP | 8 | 2880 / 2880 | 0 / 0 | 48.00 | 16.317 / 21.181 / 32.604 | 22.602 / 83.149 |
| Budget, HTTPS | 4 | 2880 / 2880 | 0 / 0 | 48.00 | 18.009 / 23.362 / 52.871 | 24.763 / 121.723 |
| Budget, HTTPS | 8 | 2880 / 2880 | 0 / 0 | 48.00 | 17.817 / 22.914 / 24.640 | 24.708 / 23.031 |

No transport errors. Every phase actually lasted 60.000–60.003 seconds and confirmed 2,304 reads / 576 writes; verified actual terminal ticket state counts, budget expense rows and sum of committed amounts, and conservation of budget balance plus all expenses. All four phases ended with zero application DB connections, readiness recovering, clean service termination and loopback port closure. Totals: 11,520 real requests / 11,520 successes; 2,304 confirmed writes. Successful latency includes scheduling/client wait. This is a one-minute measured 48/s workload below the existing per-listener 64/s admission bound, not an extrapolation from a burst or proof of long-term production capacity.

Approximate resource samples (56 samples per phase, about 1Hz): below is before / peak **during** load / after workload, while the service remains up; RSS is KiB, summed service tree includes shared pages (Python supervisor and Nginx for HTTPS), not PSS; CPU is sampled ps process-tree percent, may miss short-lived workers. MySQL runs in an isolated fixture with 32MiB buffer pool; four phases use distinct schemas in the same fixture, so cache warming and host scheduling prevent treating differences as controlled CPU/memory comparisons of the worker limit.

| Phase | Service tree RSS KiB | Service CPU % | Private MySQL RSS KiB | MySQL CPU % | App DB connections |
|---|---:|---:|---:|---:|---:|
| Tickets 4 | 1876 / 7804 / 2208 | 0 / 3.4 / 2.5 | 192388 / 194772 / 194772 | 0.1 / 4.9 / 4.3 | 0 / 1 / 0 |
| Tickets 8 | 1940 / 6976 / 2268 | 0 / 4.0 / 2.4 | 195112 / 196188 / 196188 | 0.1 / 5.0 / 3.9 | 0 / 1 / 0 |
| Budget 4 | 69176 / 73784 / 71084 | 0 / 12.4 / 9.9 | 197360 / 198384 / 198384 | 0.1 / 5.2 / 4.1 | 0 / 2 / 0 |
| Budget 8 | 64384 / 68880 / 66072 | 0 / 11.7 / 10.5 | 199104 / 199680 / 199692 | 0 / 5.3 / 4.3 | 0 / 1 / 0 |

### Same average rate, microbursts of eight simultaneous arrivals

An independent second install of the benchmark with enhanced process identity verification ran tickets again on two newly seeded 3,000-row schemas, same 20% planned writes, 60-second phase and 48/s planned average, but eight arrivals simultaneously every 1/6 second. These are deliberately bursty arrivals (actual elapsed 59.862s per phase because the last group arrives before the end of the nominal window), not equivalent to the smooth test above.

| Workers | Attempts / successes | 429 / 503 | Actual successes/s | All p50 / p95 / p99 ms | Confirmed writes |
|---|---:|---:|---:|---:|---:|
| 4 | 2880 / 1440 | 0 / 1440 | 24.06 | 19.889 / 24.501 / 26.815 | 299 / 576 planned |
| 8 | 2880 / 2877 | 0 / 3 | 48.06 | 23.276 / 28.189 / 29.931 | 576 / 576 planned |

| Workers | Service tree RSS before / peak / after (KiB) | Service CPU % before / peak / after | MySQL RSS before / peak / after (KiB) | MySQL CPU seconds delta | Connections before / peak / after |
|---|---:|---:|---:|---:|---:|
| 4 | 1860 / 12480 / 2228 | 0 / 4.2 / 2.1 | 191168 / 194864 / 194864 | 2.03 | 0 / 2 / 0 |
| 8 | 1928 / 21220 / 2248 | 0 / 3.6 / 2.7 | 194964 / 198716 / 198732 | 3.51 | 0 / 3 / 0 |

The 8-slot setting provides measured admission improvement for this burst shape, with greater observed peak aggregate RSS and database work (more requests actually processed). The three 503 responses at 8 slots are measured failures, not counted as success; their specific origin was not established (admission vs another transient service error). No claim of perfect burst handling or production capacity. All confirmed writes exactly matched actual DB rows, each service regained readiness and zero connections, sampled identities at stop were checked by PID and start time and no survivors remained (one owned identity present at stop in each run); loopback ports closed. Cumulative CPU delta is the private MySQL process's ps CPU time from before to after, including monitor SQL. These snapshots do not capture every short-lived worker and are not a whole-system CPU cost per request.

Final tool checks: deterministic workload and CPU-format contract plus release suite **9/9 passed (12.703s)**. Actual managed 0.127.0 installer -> 0.128.0 installer -> verify both version receipts -> rollback -> reselect succeeded despite the new allowlisted tool path. Short final-tool installed HTTPS smoke (internal three-second validation, not capacity evidence): 24/24 successful real requests, five confirmed writes, resource sampler captured two snapshots, four exact owned shutdown process identities were checked with zero survivors, connection count zero, port closed. The four long smooth phases and two long microburst phases above are the measured load evidence; this final short run is only for installation/recycling confirmation.

In smooth load the observed DB concurrency never approached 4, so the 8-worker cap did not improve actual success rate. Do not attribute the variable write p99 to a worker count change; each admitted request still forks and opens a fresh database connection, and transaction durability, disk/host scheduling and SQL all contribute. Instrument phase-specific timings before assigning causality. The near-term production design should benchmark a supervised bounded process pool with child-owned persistent connections (not share parent MySQL handles), transaction cleanup and FD handoff, queue deadline/backpressure, bounded cancellation and explicit connection/worker/session lifetimes. This is a substantial change, not implemented merely to improve numbers. Further data sizes, longer workloads, multiple application clients, modern equal MySQL Go/Rust comparisons, actual ARM/Linux complete deployment, public distribution and production resilience remain unverified.

## Previous developer preview (0.127.0, 2026-12-29)

Two distinct [backend business labs](examples/backend-labs/README.md) were created from an independent installed SDK: a Chinese ticket/queue state machine and an integer-cent project budget/expense ledger. They use separate actual Oracle MySQL 8 schemas and DML-only users, independent generated ORM packages, the existing Web/session extension, explicit routes and locked native builds. The new optional ORM compare_set property emits a single prepared CAS update (same assigned/condition column, id guard, non-reference i32). The existing ordinary UPDATE grammar, SQL field whitelist, default worker limit of two and other model output bytes are preserved for models without the opt-in. An eight-slot native PID table tracks all children; explicit 1–8 admission cap counts all live workers, disallows nesting/unclaimed streams and preserves parent single-threaded/no-DB checks, per-child FD isolation and bounded drain.

Real business acceptance: same prior ticket state submitted simultaneously => one 200, one 409; invalid state transition, duplicate ticket, foreign key, reader write and malformed inputs rejected. Page, combination filter and relationship are verified against actual DB rows. In the budget ledger two simultaneous expenses exceeding the remaining budget => one 201, one 409; duplicate expense rolls back debit, wrong account cannot modify, exact integer amounts, SQL COUNT/SUM and related entries verified. Four database operations blocked simultaneously on a real private table metadata lock in four independent sessions; parent health/identity remained 200, additional business and readiness rejected 503 promptly (combined check under one second), release yielded four 200, connections returned to zero and readiness recovered. Actual CA-verified TLS and DB outage/recovery passed. Native socket harness proved invalid limits, child refusal, claimed FD isolation, default/explicit overflow, release and re-admission. First integrated installed labs + SQL grammar + old deployment cases passed 6/6 (105.287s); after configurable admission, final integrated lab + schema/SQL + native worker checks passed **5/5 (64.569s)**.

### Local short-connection measurements

Actual Intel macOS, Apple Clang 14.0.3, Oracle MySQL 8.0.41 (Homebrew), Nginx 1.19.8 (only local functional measurement; not a recommended production version). One process/app at a time; same 40 GETs, one new connection per request, same client script, 1.1s between bursts (64/s service admission), synthetic rows. Status 503 is an overload response, not a success. Successful requests per wall second and p50/p95 only measure successes; very few successes or short bursts are not steady-state capacity. The service still enforces at most 64 admitted requests per second per listener (including health/auth); the reported successful/wall-second burst ratios above that cap are not sustainable request rates.

| App, route, worker cap | Client concurrency | HTTP 200 / 503 | Success/s | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| tickets HTTP /health, 2 | 1 | 40 / 0 | 2867.51 | 0.254 | 0.492 |
| tickets HTTP /health, 2 | 4 | 40 / 0 | 4117.58 | 0.790 | 1.482 |
| tickets HTTP /health, 4 | 1 | 40 / 0 | 3275.67 | 0.261 | 0.350 |
| tickets HTTP /health, 4 | 4 | 40 / 0 | 4386.61 | 0.777 | 1.131 |
| tickets HTTP MySQL page, 2 | 1 | 40 / 0 | 104.16 | 9.413 | 10.777 |
| tickets HTTP MySQL page, 2 | 4 | 3 / 37 | 150.47 | 10.147 | 10.367 |
| tickets HTTP MySQL page, 4 | 1 | 40 / 0 | 89.99 | 10.159 | 17.317 |
| tickets HTTP MySQL page, 4 | 4 | 40 / 0 | 363.90 | 10.787 | 11.825 |
| budget HTTPS /health, 2 | 1 | 40 / 0 | 479.63 | 1.993 | 2.330 |
| budget HTTPS /health, 2 | 4 | 40 / 0 | 945.54 | 4.093 | 4.601 |
| budget HTTPS /health, 4 | 1 | 40 / 0 | 496.19 | 1.951 | 2.134 |
| budget HTTPS /health, 4 | 4 | 40 / 0 | 933.58 | 4.179 | 4.782 |
| budget HTTPS MySQL SUM, 2 | 1 | 40 / 0 | 89.49 | 11.109 | 11.632 |
| budget HTTPS MySQL SUM, 2 | 4 | 10 / 30 | 159.26 | 13.178 | 14.406 |
| budget HTTPS MySQL SUM, 4 | 1 | 40 / 0 | 74.11 | 11.331 | 20.883 |
| budget HTTPS MySQL SUM, 4 | 4 | 40 / 0 | 287.60 | 13.909 | 14.343 |

A second installed-SDK run repeated the worker=2→4 client-concurrency-four burst with 3/40→40/40 successful ticket requests and 8/40→40/40 successful budget requests, with no other failures at capacity 4. For a less misleading sustained-rate sample, the same client was paced at a planned 40 attempts/s for 240 new-connection requests (~6 seconds), with at most four client threads; latency includes time from scheduled arrival through response, including any client executor wait. No application retry was performed:

| Actual MySQL route, explicit 4 workers | 200 / 429 / 503 | Elapsed (s) | Actual attempts/s | Actual success/s | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| tickets HTTP /tickets?page=1&limit=10 | 240 / 0 / 0 | 5.9938 | 40.04 | 40.04 | 17.514 | 20.056 | 21.298 |
| budget HTTPS /budgets/stats/1 | 240 / 0 / 0 | 5.9909 | 40.06 | 40.06 | 17.785 | 21.647 | 22.366 |

Both labs' complete second test run passed **2/2 (88.334s)** including the paced samples; no transport/JSON errors. This is an actual six-second paced demonstration below the fixed 64/s admission gate, not a long-running load/availability test. Additional related existing network, MySQL, admin, deployment, ORM, capabilities, release, and Chinese stdlib regression passed **56/56 (298.537s)**. Independent actual managed 0.126.0 -> new 0.127.0 installer -> verification of both version receipts -> rollback -> reselect passed; the installed SDK explicit --workers 4 lab build succeeded and invalid 9 refused without creating a target.

An available **Go 1.16.4 darwin/amd64** plain net/http health endpoint returned the same JSON payload, using the same local client and connection pattern in a separate small run: c1 40/40, 1828.72 success/s, p50 0.374ms, p95 0.543ms; c4 40/40, 4438.97 success/s, p50 0.794ms, p95 1.163ms. It had no application rate limiter, auth, DB or HTTPS; this is only an illustrative transport-level microbenchmark, not a modern Go/Rust comparison or a claim of outperforming them. No equivalent Go database application was measured. Modern Go/Rust, long-duration sustained load, realistic large data, concurrent 8-worker business load, connection reuse, memory/CPU under sustained production load and multi-host deployment remain unverified. Each business request still forks and opens its own DB connection; a persistent bounded worker/connection model and better overload behavior are important future work.

Linux full validation, actual ARM64 run and public signed SDK/registry deployment remain pending; no production signing, publish, or user business database was involved. Previous 0.126.0 exact clean commit c960e17 validation below is historical, not a 0.127.0 full-suite result.

## Previous developer preview (0.126.0, 2026-12-29)

The installed Unix `moraine` launcher and all SDK-owned Python subprocesses explicitly ignore Python interpreter environment options, skip site initialization, disable bytecode writes, and use the non-directory /dev/null cache prefix so the normal entry point does not consume SDK bytecode caches. This is defensive normal execution, not a system sandbox or a claim that same-user processes cannot change program files. `versions --verify` checks installed receipt inventory/digests; cache-shaped files left by older installations are accepted for compatibility, not authenticated. Direct developer invocation with a raw Python interpreter is distinct from the protected official launcher; verified installer/bootstrap instructions include explicit interpreter flags.

Actual Intel macOS with Python 3.11.9: fresh signed HTTPS install into a clean HOME, ordinary empty Python library and cache configuration paths, PATH launch, package add, Chinese prepare/build/run, LSP initialize/shutdown, doctor, repeated process launch and all-version receipt verification passed with no bytecode/cache entries generated in the SDK or configured Python cache directory (**1/1, 17.653s**). Signed installation/update/rollback, managed offline installer, complete first-backend network/Oracle MySQL/Nginx TLS verification, doctor and SDK smoke passed **7/7 (129.349s)**. Actual local Python 3.12.13 selected via isolated PATH passed normal no-cache runtime, signed install/upgrade/rollback and doctor (**3/3, 72.249s**). An additional isolated actual 0.125.0 installer -> 0.126.0 managed installer -> both receipt verification -> rollback -> reselect passed. No modified bytecode or import hooks were constructed or executed. Release archive/installer integrity, development restart, quickstart native Web/desktop/CRUD and dependency lifecycle regression additionally passed **21/21 (202.460s)**.

The strict Linux gate now includes the normal installed-runtime test in CORE and complete first-backend acceptance in the database/deployment scope; missing dependencies or any skipped selected test remain failures. CI release commands use the official launcher and verified bootstrap flags; workflow syntax checked but no remote CI run or additional Linux/ARM64 execution is claimed. There is no new SDK inventory path, no public SDK/registry endpoint, no published release and no production deployment. Historical Linux/ARM cross-build evidence follows.

Additional historical 0.126.0 evidence, exact clean commit `c960e17`: full 105 modules / 532 selected tests run from clean git archive and two fresh HOME shards (307 and 225 cases, 1269.932s and 1084.402s respectively); **524 passed, 8 platform-specific GNU Linux assembler/QEMU kernel skips, 0 failures, 0 errors**. Tracked inventory 627, clean; stale read-only implicit-borrow test was corrected to prove equivalent lowering, actual native output and retained negative safety checks. No full 0.127.0 result is inferred from this run.

## Previous developer preview (0.125.0, 2026-12-29)

The first-use [backend tutorial](BACKEND-TUTORIAL.md) is source-controlled and included in the SDK release inventory. The strict first-backend acceptance creates a fresh consumer HOME, starts isolated verified HTTPS servers with independent synthetic SDK and package signing keys, downloads the SDK signed index and archive with the standalone bootstrap, selects the installed version on PATH, verifies the bundled Chinese frontend, fetches actual signed Web 0.10.0 and ORM 0.14.0 archives, and installs both with signed `add`. Dry-run, wrong trust, unsigned use refusal, prior pin retention, provenance and dependency locks are checked; existing local packages and other trust domains are not silently migrated.

From the newly installed SDK, the integration checks the tutorial's source snippets: a custom Chinese /hello endpoint, a separately downloaded ORM/Web admin application, a new locally generated Task model with input bounds, /tasks read/write and unified pagination, admin vs reader permissions, actual Oracle MySQL rows, existing transactional membership rollback, verified localhost HTTPS and session logout. The full test deliberately fails without the real Oracle MySQL and Nginx prerequisites; no database or TLS substitute is used. It does not touch any pre-existing database, public service, real credentials or production signing keys.

On Intel macOS the first-backend acceptance plus ordinary package lifecycle suite passed **7/7 (86.242s)**. After hardening staged vendor reconstruction to use verified package bytes, the full first-backend acceptance and release archive/installer suite passed **8/8 (55.246s)**. The exact documented `course-db.sh` snippet was additionally executed on actual Oracle MySQL 8: canonical 0700 private socket, isolated initialization, generated application password, real admin /ready, login and team write/read, graceful stop and complete temporary directory cleanup passed. CI dependency provisioning is configured for disposable Ubuntu 24.04 and macOS 15 runners; those amended CI jobs have not run. Linux full deployment, ARM64 execution, live public installation URL, public registry and production deployment remain unverified. No public release or service was created. See historical platform evidence below.

## Previous developer preview (0.124.0, 2026-12-29)

Web 0.10.0 adds explicit generated 256-bit account login tokens with SHA-256 verifiers and stores digests rather than raw tokens in the current admin session table. The shared bounded REST bearer parser rejects duplicate headers and malformed values; partial output is not written on error. The named account migration accepts existing plaintext credentials, normalizes their verifier for duplicate checks, rejects verifier-as-another-account aliases and mixed/ambiguous formats. Static-auth consumers refuse named/digest configuration. This is **not password storage** or a production identity/abuse-control platform: human passwords and low-entropy tokens require a separate password KDF, and public identity threat protection remains outside the preview.

On actual Intel macOS, the targeted admin/HTTPS/HTTP query/package suite passed 19/19, the existing Web/HTTP query suite including new native extraction contract passed 22/22, and the final static-auth and named migration checks passed 3/3. Real Oracle MySQL + HTTP and Nginx TLS exercised original token vs verifier, session verifier replay rejection, reader write denial, independent accounts, legacy compatibility, expiry, logout and restart, DB readiness/outage and worker lifecycle. The SDK release suite and local signed installation/upgrade/rollback tests passed 8/8; the installed account-token command is additionally exercised in the signed SDK installation test. Test-created secrets were never printed in application logs or stored in project files.

Linux 0.123.0 core/TLS proxy/Oracle client ABI and macOS ARM64/Linux AArch64 cross-build evidence are historical below. The Linux full MySQL deployment gate remains blocked in the available isolated environment by its AF_UNIX policy. No new ARM64 execution, Windows validation, public service deployment or publication is claimed for 0.124.0.

## Previous developer preview (0.123.0, 2026-12-29)

The Linux validation target was an actual isolated **Debian 13.7 x86_64** environment, Python 3.12.16, GCC 14.2.0, explicitly configured LLVM 19.1 shared library and OpenSSL 3.5.10. The tracked 0.122.0 baseline was transferred by matching SHA-256, not emulated; the core SDK, install, compiler, language server and native loopback worker passed 79/79 tests without skips both before and on exact 0.123.0 (142.076s final). The 0.123.0 candidate fixes distribution Nginx's compiled absolute FastCGI/UWSGI/SCGI temporary paths by explicitly keeping all five HTTP temp categories in the private service prefix.

| Acceptance scope | Actual result |
|---|---|
| Locked native admin / Oracle MySQL client ABI | Built, linked and loaded with official Debian 13 Oracle MySQL 8.4.13.1 packages (server binary and mysql_config 8.4.13) |
| Native Web + Nginx TLS proxy | Actual Nginx 1.26.3, certified Debian package; CA-verified TLS handshake, Unicode JSON request, rejected wrong CA/hostname/Host, oversized input and shutdown/port cleanup passed (6.132s final); same test passed from independently installed 0.123.0 SDK (6.287s) |
| Full Oracle MySQL administration + TLS deployment | **Not passed on this Linux environment**: verified Oracle mysqld initialized InnoDB, then private Unix socket creation was denied by the host (EPERM). The independent AF_UNIX probe failed identically. Strict deployment gate exits nonzero; no MariaDB substitution, no policy bypass, no database read/write test claim. |

The previous 0.122.0 macOS Intel validation exercised actual Oracle MySQL, sessions, concurrent SQL, readiness, HTTPS and abnormal process cleanup. That evidence does not certify the Linux full deployment gate. Linux ARM64, Apple Silicon for this exact version, Windows, public deployment and enterprise production readiness remain unverified. No dependency package is included in the SDK; no public service or release was published. See [Linux acceptance commands](examples/web/README.md#linux-部署验收).

Independent 0.123.0 cross-build evidence on Intel macOS: Linux AArch64 core object was ELF64 ARM aarch64 relocatable; macOS arm64 hosted executable was Mach-O ARM64 EXECUTE NOUNDEFS, linking _moraine_main and native worker start/drain. Both available Mac hosts are Intel; no ARM64 execution or full SDK support is claimed.

## Historical developer preview (0.100.0, 2026-12-28)

| Exact candidate target | Actual result, 437 tests in 95 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 429 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 431 passed, 6 platform skips |

All 24 changed source and guide files match SHA-256 across independent candidates. The focused 17 tests pass on macOS (33.056 s) and Linux (74.016 s). Explicit locked Chinese prepare checks a private project snapshot and then refreshes the same-named entry and lock only; real archived-package edits retain exact dependency contents, and stale or tampered locks, insufficient capabilities, invalid source and concurrent prepare are refused. Injected failure of the second file replacement restores the original entry; a hard interruption between separately atomic replacements is detected by locked checks, not a two-file atomic transaction. Three direct no-package templates create locked source-only projects and actually run edited SQLite data and HTTP routes. The opt-in Unicode JSON accessor matches raw and escaped scalar keys, detects selected duplicates and rejects malformed UTF-8; previous ASCII API and no-FPU kernel profile remain unchanged. Ordinary Chinese helper functions can build owned text, propagate typed outcomes, use checked byte prefixes and return owned text through independent ordinary packages. Real JSON parse/serialize output contains Chinese keys, and invalid or >1 MiB append preserves text. Exact 0.99.8 and 0.99.9 sources passed all four hosted [CI #19](https://github.com/bayon2025/moraine-lang/actions/runs/52144481685) and [CI #20](https://github.com/bayon2025/moraine-lang/actions/runs/52147720864) matrix jobs; source tags v0.99.8 and v0.99.9 are public. 0.100.0 remote CI is separate. No production guarantees, expanded network authority or signed installer.

The 0.100.0 optional local VSIX has also been built with pinned dependencies: all three Node policy tests passed; npm audit reported zero known vulnerabilities in the installed tree. The package contains 326 archive members, 488581 bytes, SHA-256 f32a486cb40c51813b3c7457b48331d64c2a32e1f78a04df074257726a19ca55. Actual isolated VS Code 1.129.1 extension-host verification passed passive activation, Chinese diagnostics, unsaved recovery, native definition, rejected workspace-supplied SDK, no build, clean stop and exit 0. Actual TRAE 1.107.1 installation/listing passed; TRAE language service integration remains unverified. The local extension is not a Marketplace publication.

## Previous verified developer preview (0.99.9, 2026-12-28)

| Exact candidate target | Actual result, 425 tests in 92 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 417 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 419 passed, 6 platform skips |

All 21 changed source and guide files have equal SHA-256 digests across hosts. The 45-test targeted suite passes on Linux (75.410 s); the four new direct-library tests pass on macOS (9.819 s). Direct Chinese pure and explicitly locked hosted standard-library imports retain ordinary capability checking; no dependency package is needed for these examples. The real native loopback interface handles five tested requests including the explicit bounded Chinese service, Unicode JSON value, missing route, method rejection with Allow: GET, duplicate query rejection; no service starts without --serve through the Chinese runner. Real SQLite writes an exact maximum i64 and Chinese title in a private 700 directory / 600 database, independently verified with Python sqlite3 on both systems, and includes a direct mutable integer-vector read buffer. The exact codec and SQLite tutorial commands run on Linux; the equivalent native and locked operations pass on macOS. Existing compiler rejects overlapping mutable borrows and rejects mutable borrowed text. Static byte strings lower to bounded exact UTF-8 arrays and native slices; legacy JSON key lookup remains ASCII, values UTF-8. No external network, remote database or capability policy expansion beyond the existing clock.read capability. Exact 0.99.7 source 1feb555821503fbd4de67e79efcbee104d69415c passed all four [CI #18](https://github.com/bayon2025/moraine-lang/actions/runs/52142356272) jobs, attempt 2; v0.99.7 source tag is public.

## Previous verified developer preview (0.99.8, 2026-12-28)

| Exact candidate target | Actual result, 421 tests in 91 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 413 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 415 passed, 6 platform skips |

All 19 changed source and guide files match SHA-256 across independently tested candidates. Both hosts pass 41 targeted tests (42.388 s macOS, 59.884 s Linux) and both execute the exact published Chinese-module package tutorial, producing the identical pricing@0.1.0 archive SHA-256 f76452422fae967518190d85eb95ec63c9c5c6de799b6e47591a776561fdefd9 and output 42 from the independent locked consuming application. The ordinary compiler rejects private/missing exports and type errors; Chinese module diagnostics accept unsaved independent author drafts without modifying the manifest, lock, or generated source. No module main, other package imports, hosted output, arguments or direct module execution is added. This preview's IDE grammar is versioned; remote CI is separate. Exact 0.99.5 source commit ef5c3be1f2303e631781c30322ee9cd1fa5641ab passed all four [CI #16](https://github.com/bayon2025/moraine-lang/actions/runs/52137518910) matrix combinations and source tag v0.99.5 is published.

## Previous verified developer preview (0.99.7, 2026-12-28)

| Exact candidate target | Actual result, 418 tests in 91 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 410 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 412 passed, 6 platform skips |

All 21 changed files have matching SHA-256 across independent candidates. This is a source-only preview with an optional, genuine local VS Code extension. Both hosts install the pinned dependencies without lifecycle scripts, pass the three Node policy tests and report zero npm audit findings at test time (runtime and development); the scoped VSCE minimatch override addresses the packaging-only advisory discovered during review. Both final VSIX builds have 326 identical archive member names and SHA-256 values, including license files, and exclude dev tooling, private data and test files. An isolated actual Visual Studio Code 1.129.1 x64 extension host successfully installs the package, stays passive at activation, reports live Chinese syntax/type ranges and unsaved error recovery, resolves a native definition, ignores a workspace-supplied executable, never builds the fixture and stops cleanly with exit 0. An isolated TRAE 1.107.1 installation/list check succeeds; TRAE LSP operation has not been tested. No Marketplace publication, global installation, automatic executable download, project execution or expanded network access is included. Remote CI is separate from these results.

## Previous verified developer preview (0.99.6, 2026-12-28)

| Exact candidate target | Actual result, 418 tests in 91 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 410 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 412 passed, 6 platform skips |

All 13 modified files match SHA-256 across candidates. The targeted 35 tests pass independently on Linux (27.760 s) and macOS (20.599 s). The real stdio server accepts Chinese unsaved drafts, maps compiler and syntax errors to original UTF-16 coordinates (including emoji and incremental edits), clears diagnostics on recovery/close, verifies exact locked package sources and capability declarations, rejects tampering, missing locks and invalid paths, and never executes the fake compiler marker or changes a project file. The SDK smoke also performs a real Chinese diagnostic/recovery round trip. Native semantic support remains unchanged; Chinese completion, hover, definition, formatter and automatic IDE extension installation are not provided. The 0.99.3 source commit 073a018ff4da763eb26b5271081cb78686b5ab31 passed all four [remote CI jobs](https://github.com/bayon2025/moraine-lang/actions/runs/52131524178) on attempt 2 and is available through source tag v0.99.3. Current remote CI results are separate.

## Previous verified developer preview (0.99.5, 2026-12-28)

| Exact candidate target | Actual result, 415 tests in 91 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 407 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 409 passed, 6 platform skips |

All 13 modified files match SHA-256 across independent candidates. The new public quickstart CLI test passed independently (Linux 6.499 s, macOS 3.597 s) and in both full runs. All twelve starter templates now lock and check, with equivalent legacy Python CLI behavior. The native Chinese REST project is ready to build without source modification, validates the optional port before writing, refuses existing destinations, exports and verifies an ordinary extension, and supports an actual ephemeral-port GET/POST/PUT/DELETE sequence and independent SQLite persisted-value check in a Unicode directory with spaces. Both platforms compile the pinned Vue3 frontend and pass 10 real guarded transport assertions; macOS Playwright/Chrome passes actual browser create/read/update/reload/delete against the new template and verifies native SQLite. No global installation, production service, network package registry, or new language semantics are claimed. Remote CI results are separate.

## Previous verified developer preview (0.99.4, 2026-12-28)

| Exact candidate target | Actual result, 414 tests in 91 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 406 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 408 passed, 6 platform skips |

All 20 changed implementation/guide/test files match their SHA-256 digests across candidates. Targeted macOS JSON, SQLite and native Oracle MySQL 8 fixture tests pass 14/14 (20.160 s); Linux passes 11 with three Oracle fixture skips. Exact signed/unsigned 64-bit decimal and JSON handling covers 121 seeded and boundary values, malformed and out-of-range inputs, typed errors, and native SQLite INTEGER and MySQL BIGINT/BIGINT UNSIGNED round trips. Independent Python SQLite and MySQL SQL fixture queries verify persisted boundaries. Existing i32 APIs and local-only database capabilities remain unchanged; no external service or browser Number precision guarantee is claimed. Remote CI is separate from these local results.

## Previous verified developer preview (0.99.3, 2026-12-27)

| Exact candidate target | Actual result, 409 tests in 90 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 401 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / QEMU 10.0.13 + SeaBIOS | 404 passed, 5 platform skips |

All 11 changed files have matching SHA-256 across candidates. The 18-test targeted HTTP/SQLite and query suite passes independently on Linux (31.684 s); three added tests use real native loopback TCP with blocking and incremental valid requests, Chinese UTF-8, single decoding of percent escapes, multiple keys, boundaries, malformed/duplicate fields, and directly invoked accessors leaving outputs unchanged on failure. Legacy request methods retain their original encoded-target rejection; local Host/Origin and JSON framing remains strict. The updated Linux QEMU 10.0.13 actual boot smoke passed using extracted, signature-verified Debian snapshot packages, followed by the full regression. The opt-in query API does not decode paths, expose networking externally, change existing CRUD routes, or provide production authentication. Exact 0.99.1 source commit ce127c2e5fc9c6b0cab82f8b856f029ff7b34292 passed all four [CI #12](https://github.com/bayon2025/moraine-lang/actions/runs/52122847884) matrix combinations on the second attempt after a hosted macOS capacity failure; source tag v0.99.1 is available.

## Previous verified developer preview (0.99.2, 2026-12-27)

| Exact candidate target | Actual result, 406 tests in 89 modules |
|---|---|
| Intel macOS x86_64 / Python 3.11 / Clang | 398 passed, 8 platform skips |
| Linux x86_64 / Python 3.12 / LLVM 19.1 / i386 QEMU | 401 passed, 5 platform skips |

All 15 modified files have matching SHA-256 across candidates. Four new tests cover structured nearest-loop break/continue, nested and terminal branches, match/unsafe and reachability, Chinese lowering and diagnostics, formatter and LSP recovery; an instrumented native C allocator checks six allocations, exact frees, no double-free, all six allocation-failure injection positions, and the exact LIFO deferred-callback trace when exiting inner scopes. No existing ownership barrier was relaxed; no range-for or labelled jumps. The Vue example and ordinary packages from 0.99.1 remain unchanged apart from source guide version references. Remote CI is separate from local verification. Exact 0.99 source commit cef48c899a77b76292674fcb58509108758f18b9 passed [CI #11](https://github.com/bayon2025/moraine-lang/actions/runs/52121561553) across four Apple Silicon / Ubuntu Python 3.11 / 3.12 combinations and is available through source tag v0.99.

## Previous verified developer preview (0.99.1, 2026-12-27)

This patch adds an independent, optional Vue 3/Vite development example and updates SDK version/source inventory only; the 0.99 compiler, runtime, standard library and existing package code are unchanged. With the exact 18 changed files matching across candidates, pinned npm dependencies install and the Vue production-component compilation succeeds on Linux Node 24 and Intel macOS Node 22 (only the development server mounts the proxy). Both hosts pass the real local transport/security suite (10 assertions) on the actual Vite server and a fresh, locked, native Chinese Moraine SQLite backend. On macOS, Playwright 1.66.1 with installed Chrome successfully exercises real UI creation, reads, edits, refresh/reload and deletion; backend JSON is independently checked throughout, and test processes/database are removed afterward. The same Linux browser test is not claimed: Chromium executable was unavailable and the Playwright CDN download was denied. Both hosts pass all eight release/preflight/SDK smoke unit tests for the updated source inventory. The underlying 0.99 dual-platform full 402-test result is recorded below; it is not a new 0.99.1 full run. No public listener or authentication is added; only exact local origin can mutate, no remote data or credentials are forwarded, and no Node package or generated assets are bundled.

## Previous verified developer preview (0.99, 2026-12-27)

| Exact candidate target | Actual result, 402 tests in 88 modules | Verified scope |
|---|---|---|
| Intel macOS x86_64, Python 3.11.9 / Apple Clang | 394 passed, 8 platform skips | Native compiler, SDL2/real TLS, installed Oracle MySQL fixture, locked quickstarts, real local CRUD |
| Linux x86_64, Python 3.12 / LLVM 19.1 / i386 QEMU | 397 passed, 5 platform skips | Native compiler, booted QEMU, local HTTP/SQLite, SDL2/real TLS, locked quickstarts; Oracle MySQL ABI and macOS-only checks skipped |

All 25 changed source/guide/test files match their SHA-256 digests across the two independent candidates. The 25 targeted checks on Linux all passed (98.024 seconds). Added 5 tests for native/Chinese short-circuit semantics, observable side-effect order, ownership/capability checking, and editor behavior; 2 tests exercise real loopback TCP for all five REST methods with blocking and incremental framing, path/query bounds and rejection of malformed requests; 1 test runs actual SQLite CRUD with GET/POST/PUT/DELETE, failed partial update, read-only rejection and restart/persistence independently checked via SQLite. The ordinary recordcrud package is now 1.2.0; legacy endpoints and quickstarts remain valid. PATCH protocol parsing is available; the CRUD example explicitly rejects unsupported partial updates. The source revision's GitHub Actions results must be verified separately. No public network service, production guarantees, signed binaries, or complete desktop framework is claimed.

## Previous verified developer preview (0.98, 2026-12-27)

| Target | Actual result, 394 tests | Verified scope |
|---|---|---|
| Intel macOS x86_64 (Python 3.11 native toolchain) | 386 passed, 8 platform skips | Native compiler, packages, SQLite and installed Oracle MySQL fixture, SDL2/real TLS, complete quickstart |
| Linux x86_64 (Python 3.12, LLVM 19.1, QEMU i386 10.0.13) | 389 passed, 5 platform skips | Extracted source SDK, native compiler, QEMU, SDL2/real TLS, quickstart; 2 Oracle MySQL and 3 macOS-only checks skipped |

The five new quickstart checks pass independently and in the whole suite on both platforms: all eleven starter templates lock and check, ordinary extension export is byte-reproducible with exact transitive dependency pins and refuses an existing destination, a fresh Chinese JSON API responds to actual requests, a native hidden SDL canvas runs, and the newly created Chinese SQLite development service survives 31 seconds of inactivity and serves 67 real requests including create/read. Both SDK smoke runs pass with isolated HOME, native edit/diagnostic/recovery, UTF-8 and stdio LSP. The old cancel/resend regression was reproduced with a 4.19-second failure: a fixed-time test click could cancel before the first TLS request arrived when font initialization was cold. The revised real SDL interaction is synchronized with receipt and acknowledgement, retains the 2.7s end-to-end deadline and checks the cancel acknowledgement under 0.75s. Both native full runs pass it. The desktop package version is 1.3.1; recordcrud is 1.1.0.

The source SDK was strictly verified with 541 allowlisted files before this results-only ledger was updated. Exact 0.98 implementation commit `64fb64f3ac34cdeecada4799aab5af39097c5c7c` [CI #9](https://github.com/bayon2025/moraine-lang/actions/runs/52113715647) passed all four Apple Silicon / Ubuntu, Python 3.11 / 3.12 combinations. The repository is now public; anonymous HTTPS clone using a clean HOME and no credential helper successfully passed the tracked preflight and SDK smoke. Later revisions require their own CI checks. No signed public release, production service, remote MySQL, real remote model, Windows, complete GUI framework or IDE marketplace is claimed.

## Historical preview validation scope (0.97)

| Target | Last verified combination | Actual scope |
|---|---|---|
| Intel macOS x86_64 | Python 3.11.9, Apple Clang 14.0.3 | 376 passed + 8 platform skips (384); Mach-O, hosted tools, LSP, hidden Cocoa canvas/real local TLS, installed Oracle MySQL 8.0.41 on isolated Unix socket |
| Linux x86_64 (Debian cloud) | Python 3.12.16, LLVM C API 19.1, GCC 14.2, GNU binutils; QEMU i386 10.0.13 | 379 passed + 5 platform skips (384); native ELF, hosted tools/LSP, real i386 kernel/user QEMU, SDL dummy actual pixels/events; Oracle native unavailable |

The 0.97 original preview SDK was rebuilt byte-identically on both hosts, and fresh extracted SDK/isolated HOME verified starter, CLI, Chinese, LSP and actual application cases (17 checks: 15 pass, 2 missing Oracle ABI skips). This source commit also contains narrow developer-onboarding and release-candidate checks. The published repository CI has not yet run on that commit; historical Linux CI failed at 0.24, exact failure steps unavailable. Local validation is not a remote CI badge or public beta declaration.

Python 3.11/3.12 are preview targets, not every host combination. Python 3.9/3.10, newer untested versions, Apple Silicon, Windows, non-x86 hardware, physical kernel boot, pristine operating-system installation, and production external model/database traffic remain unverified. Source archive hashes are integrity checks, not signed distribution.

Reproduce from trusted source:

```sh
# source Git checkout only
python3 tools/release_preflight.py --tracked
# SDK or source
python3 moraine.py doctor
python3 tools/sdk_smoke.py
python3 -m unittest discover -s tests -v
work="$(mktemp -d)"
python3 moraine.py release build -o "$work/first.tar.gz"
python3 moraine.py release build -o "$work/second.tar.gz"
cmp "$work/first.tar.gz" "$work/second.tar.gz"
python3 moraine.py release verify "$work/first.tar.gz"
```

`--eligible` is the developer check (includes ordinary untracked paths). A
simulated clean source snapshot from eligible working files is not a clean
checkout of the existing remote revision. Existing remote CI at v0.24 is
not green on Linux. The latest source has not been pushed or tested by GitHub
Actions. Before public distribution: review source rights/third-party notice
obligations, confirm private security reporting, run actual clean remote CI,
validate trusted signed distribution/updates and the competitive core
language/package contracts in ROADMAP.md. No public release date promised.

## Historical results (0.9 onwards; do not infer current limitations or versions)

# Moraine 0.9 双平台验收

| 平台 | 工具链 | 实际验证 |
| --- | --- | --- |
| macOS x86_64 | Apple Clang 14.0.3、Python 3.11.9、LLDB 1403.0.17.67 | Mach-O morstat 和动态库实际执行；项目测试 3/3；DWARF sidecar 用 LLDB 定到 `main.mor:14:5`（函数 `collect`）的地址。 |
| Debian 13.7 x86_64 | 系统 libLLVM 19.1、GCC 14.2.0、binutils 2.44、glibc 2.41、Python 3.12.16，无 Clang CLI | Linux 本机 LLVM C API 生成 ELF 对象，GCC 本机链接；真实 ELF64 PIE morstat、项目测试 3/3、真实 ELF 共享库由 C 与 Python 分别成功调用。内嵌 DWARF 行表包含 `main.mor` 与标准库。 |

两端统计同样的 4 字节样本：`bytes=4 newlines=2 sum64=151`。PCM 峰值示例的 C 与 Python 实际输出：`peak=2400 edge=32768 empty=0 invalid=-1`；Linux 的 `nm -D --defined-only` 只看到 `moraine_pcm_peak`。两端完整回归均为 37/37，含之前 35 组。

最终 `moraine.py` 的 SHA-256 在两端相同：`3a3680d5398821135665e3412d178658aaab7fdd31fcf7959763b79070d0a96a`。Linux 端只使用隔离的源文件副本，无用户配置或项目数据。

## 在已装 libLLVM 19 和 GCC 的 Linux 上复现

```sh
# 在源码根目录内；先确认该绝对路径是你机器上可信的系统 libLLVM。
export MORAINE_LLVM_LIBRARY=/lib/x86_64-linux-gnu/libLLVM.so.19.1
export CC=cc
./moraine project check --project examples/morstat
./moraine project test --project examples/morstat
./moraine project run --project examples/morstat -- examples/morstat/fixtures/letters.txt
./moraine project build --debug --project examples/morstat
readelf --debug-dump=decodedline examples/morstat/.moraine/morstat-debug

out="$(mktemp -d)"
./moraine shared examples/pcm-peak.mor -o "$out/libmoraine_pcm.so"
./moraine header examples/pcm-peak.mor -o "$out/pcm-peak.h"
cc -Wall -Wextra -Werror -I"$out" examples/pcm-peak-host.c "$out/libmoraine_pcm.so" '-Wl,-rpath,$ORIGIN' -o "$out/pcm"
"$out/pcm"
python3 examples/pcm-peak.py "$out/libmoraine_pcm.so"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

## 边界

Mac 的开发者调试模式未开启，只运行 LLDB 的静态加载和地址解析，未启动调试进程或命中断点；Linux 没有 gdb/lldb，用 readelf 验证源码行地址。调试器暂不能显示 Moraine 局部变量。ARM64 裸机只有可重定位 ELF 对象，没有运行/启动证据。没有安装、下载编译器或改变系统配置。


## v0.10 补充

Linux 的无 libc 静态 ELF 分别实跑出 `MORAINE PASS sum=30`（0）与 `MORAINE FAIL sum=30`（1）；这不是裸机。另用真正 QEMU system i386 + SeaBIOS 加载了静态 ELF32 Multiboot 内核，真实串口取得同样的两种标记，测试设备退出 33 和 35；详见 [BOOT.md](BOOT.md)。


## v0.11 真实 QEMU 串口和 IRQ

复用云端 QEMU system i386 10.0.13 + SeaBIOS，运行 `kernel-x86`。串口 `mem` 报告 16 KiB 栈、2048 字节 IDT；宿主空闲期间 `ticks` 从 48 到 79；`trap` 确认向量 3 并正常返回，`panic` 在独立测试中确认向量 6 后停止。正常/panic退出分别为 33/37；故意不产生 READY 的测试镜像按 1 秒超时退出 1，未留下模拟器。Linux 原生回归 44/44；复现见 [KERNEL.md](KERNEL.md)。

## v0.12 真实 QEMU 物理页

- Mac：40 通过，6 个 Linux GNU / QEMU 专属测试跳过（46 个测试）。Apple Clang 单独生成原内核 Moraine 和启动汇编的 i386 ELF32 对象；未安装或启动本机 QEMU。
- Linux x86_64 + 系统 libLLVM19 / GNU ld + QEMU system i386 10.0.13 / SeaBIOS，TCG、无窗口、网卡和磁盘；8、16、32、64 MiB 都从实际固件表得出不同的结果（管理页数分别 1747、3795、4096、4096）。每档检查实际物理读写、清零、代际失效、用尽后恢复。
- 32 MiB 加载真实合成 Multiboot 模块，页池基址由 1101824 提高到 1105920，仍可分/清/回收。单独注入截断的映射长度后，生产解析器不会释放任何页，三条页命令返回 unavailable 并可正常退出。
- 原时钟 IRQ0、INT3 返回和 UD2 panic 路径继续运行。ELF 不带 libc、动态依赖、未定义符号、重定位；仍无分页、SMP、实体机启动及对任意不可信固件指针提供安全保证。
- Linux 全量 46/46 通过（含 5 个 kernel/内存表相关测试）；核心源码哈希与 Mac 一致。复现：`python3 -m unittest discover -s tests -v`；若运行环境使用隔离的 QEMU/固件，将其加入 PATH 并设置 `MORAINE_QEMU_FIRMWARE`。

## v0.13 真实 QEMU 定时器抢占

- 单核 i386 / QEMU 10.0.13 / SeaBIOS，TCG、无图形、网络或磁盘。8、32 MiB 均能在两个真实 ring0 框架中忙等，保存各自寄存器/栈，PIT IRQ0 抢占且时间重叠，分别睡 5 tick、退出并重复使用两个已经清零的 4 KiB 页。
- 32 MiB 初次实际记录：不同栈地址 1105920/1110016，忙等 98–110/99–112 tick，IRQ0 抢占 4/5 次，`registers=1`，`SCHED PASS overlap=1 wake=1 reaped=2`。随后再次运行，并继续验证页池、空闲 IRQ0、INT3 和正常退出（33）。
- 单页配额实测第二个栈申请失败，首个成功的栈被退回并验证可用；UD2 独立会话退出 37；合成 WAIT 镜像经过真 QEMU 后使 1 秒主机验证器超时，退出 1，无遗留模拟器。
- 完整 ELF32 反汇编确认 pusha/popa、iret、软件向量 0x30，当前产物只有整数指令/控制与 I/O，无 FPU、SIMD 动作，也无动态、未定义符号、重定位。Mac 40 通过、6 项 GNU/Linux 或 QEMU 测试跳过，原调度主体与启动汇编已分别交叉编成 ELF32 对象。没有实体机、分页、SMP 或 FPU/SIMD 状态切换验证。
- Linux 全量 46/46 通过（37.386 秒）。另外在 8 MiB 启动后真实从串口连续跑 5 轮栈失败回滚和正常调度，然后仍可以用尽同一个 1746 页的物理池，确认没有泄漏任务栈。核心源码和回归文件与 Mac 的 SHA-256 一致。

## v0.14 真实 i386 MMU、保护与回收

- Linux QEMU 10.0.13/SeaBIOS，单核 TCG、无图形/网卡/磁盘。8、32 MiB 都使用真实 CPU CR3/PG/WP、同一虚拟地址 `0x40000000` 的两份页目录和独立物理页，分别取回 `0x11111111`、`0x22222222`。保持某个 CR3 时，修改活跃 PTE 并用 `invlpg` 后能读到新映射，再恢复原始数据。
- 三个受控 #PF：写只读别名 CR2=`0x40001000`，error=3；读另一地址空间中未呈现的同一地址 error=0；写只读内核映射 CR2=`0x00100000`，error=3。独立会话用同一个产物读取 `0x40002000`，未预期 #PF 打印 error=0 并停止（状态 37），此前的 UD2 panic 仍正常。
- 开启分页期间原 PIT 调度器完成实际抢占、睡眠、退出和回收，之后恢复 CR0/CR3 再释放页表。内存不足用四个已分配页走回滚；多轮后 8 MiB 能用完 1745 页（每轮回收 8 页），32 MiB 能用完 4096 页（每轮回收 11 页），说明未泄漏页表或数据页。
- Mac 40 通过、6 项 GNU/Linux/QEMU 跳过；主体 IR 与启动汇编都交叉编为 ELF32/i386 对象。Linux 正向 ELF32 无动态依赖、未定义符号或重定位。无 CPL3、NX（非 PAE）、实体机或多核验证。
- 另做单独对照产物，只将 `invlpg` 替换为 `nop`：QEMU 仍启动，A/B、#PF 和调度正常，但活跃映射检查真实打印 `PAGING FAIL`。此对照镜像不交付，正常源未改。
- Linux 完整回归 46/46 通过（41.567 秒、无跳过）。Linux 与 Mac 的五个编译/内核核心源和一份内核回归测试文件 SHA-256 相同。

## v0.15 真实 CPL3 / syscall / fault 边界

- Linux QEMU 10.0.13/SeaBIOS，单核 TCG、无 GUI/网卡/磁盘。正向内核为 ELF32，固定的独立用户载荷 233 字节，TSS 104 B、独立 ring0 陷阱栈 16384 B，无动态依赖、未定义符号或重定位。Mac 已分别构建内核主体、启动汇编和用户程序的 i386 ELF32 对象。
- 32 MiB 真实串口：用户 CS 来自 CPL3；Moraine 用户程序执行 `int 0x80`，得到合法返回后报告 1337、退出 42，未知请求被拒绝 1 次，4 次 IRQ0 确实从 CPL3 进入内核。实读 supervisor 页 `0x00100000` 得 #PF error 5；执行 CLI 得 #GP error 0，EIP `0x40000028`。故障均只退出当前演示任务，同一内核随后继续接收命令并再次执行用户程序。
- 8 MiB 独立同一会话重复三轮：四页部分准备失败后全部回滚；每轮正常、#PF、#GP 三条 CPL3 路径均恢复 CR0/CR3 且回收 8 页，之后完整耗尽同一物理池的 1740 页，并验证清零和复用。32 MiB 每次回收 11 页，仍能用完 4096 页。原分页、IRQ0、INT3、以及独立的内核 #PF/UD2 panic 回归通过。
- Mac 40 通过、6 GNU/Linux/QEMU 专属检查跳过。只验证固定用户代码及无指针 syscall，不支持任意外部用户程序、进程调度、NX、多核或实体机。
- Linux 全量 46/46 通过（41.569 秒，无跳过）。八个内核/编译与回归源文件 SHA-256 和 Mac 完全一致。实际 ELF 的用户段共六条相对 CALL 全部落在段内；唯一绝对数据访问是故意读取内核地址的测试负例。反汇编确认 LTR、IRET、INT 0x80 和用户 CLI。

## v0.16 外部应用

- 本机 Mac 42 通过、7 项 GNU/Linux/QEMU 跳过（49 项）。新增封装校验、单一 QEMU 模块参数及独立链接测试。内核代码交叉编译为 ELF32 对象。
- 每个启动只接受一个经 Multiboot 交付的模块；换应用须用同一个内核重新启动，不是内核里的磁盘安装器。应用页固定虚拟入口，用户栈保持独立未映射间隔。仅针对内置 ABI 与受控生成应用，未做任意不可信程序隔离审计，没有签名、通用 ELF 加载、文件/网络或实体硬件验证。
- 同一内核 ELF SHA-256 `454fa45f8897c3de890798c45dfad0b24f5763e918ba8a919fbeeb854879a063` 在 8 MiB QEMU 启动两次：外部 probe 经系统调用报告 1337、退出 42，独立 hello 导入 ABI 模块报告 2026、退出 7。内核无用户载荷符号；两次都回收所有 1739 个页。32 MiB 外部 probe 路径还通过原分页、抢占、#PF/#GP、低配额回滚和全部 4096 页恢复。
- 实际空模块、错误魔数、未知版本、伪造长度的 QEMU 启动均由 guest 拒绝，并可继续使用串口和页分配器；无 syscall 的独立死循环应用由实际 IRQ0 watchdog 终止，恢复 CR0/CR3 后回收 8 页，余下控制台响应正常。
- Linux 原仓匹配的回归 49/49（33.366 秒），十三个实现/测试文件 SHA-256 与 Mac 一致。额外物理截掉 probe 文件最后一个字节，同一实际内核报告 `USER no valid app` 并继续耗尽全部 1739 页。反汇编/符号检查确认内核没有 `.user_image` 或用户入口、用户函数符号。

## v0.17 只读启动归档、参数和标准输出

- Linux QEMU 10.0.13/SeaBIOS，单核 TCG、无 GUI/网卡/磁盘。实际 MFS1 归档含分别编译的 cat、count、deny 和 46 字节合成样本；8/32 MiB 启动后在同一 guest 内各执行 cat/count 两轮，cat 输出完全匹配真实样本两行，count 无正文输出，两者报告46、退出0，用户态退出后每次回收8/11页。
- 独立 deny 应用实测6次拒绝：文件/argv 越界及 0xffffffff，stdout 非法控制字符及超大值。合法读取随后仍正确，说明没有错误写出或越界结果。无用户指针 ABI，参数和文件都由内核控制。
- 未知命令、缺文件、无归档和实际坏魔数/截断模块都被拒绝，串口仍响应。正常归档回收后物理池全容量1737/4096页可耗尽；旧测试另验证 应用清理、IRQ 和分页路径。Mac 自动回归 47 通过、8个 Linux 平台项跳过。
- Linux 原仓源匹配的回归 55/55 通过（35.843 秒、无跳过）。实际把归档中的样本换成不同的 39 字节，只重新打包归档、不更换内核或 cat/count 二进制；cat 输出新文本，count 报告39。另独立死循环应用由真实用户 IRQ watchdog 结束并回收8页；同一 guest 下一条 cat 正常，全部1737页可再申请。

## v0.18 SDK、同源统计和编译器压力回归

- `sdk check examples/sdk.json` 检查四个目标配置。Mac 和 Linux 实际原生统计程序运行；QEMU 8/32 MiB 中分别执行用户程序两轮。共用 `stdlib/stats.mor`；文本、空文件、二进制输出分别为 bytes/LF/sum32：46/2/4196、0/0/0、8/2/481，与 Python 独立参考相同。原生打开不存在的文件退出3，guest 在启动应用前报告文件不存在。guest 任务退出后全部1737/4096页仍可回收，旧 IRQ0 正常；Linux core 对象无未定义符号。
- 四组固定种子测试：2548 个 32/64 位参考差分结果、1140 个 8/16 位结果、64 个所有权/移动/借用/结果分支用例、30 个坏源码诊断用例、12 个进程级预期陷阱。子进程有时间限制，不产生 core dump。由此发现并修复 i16/u16 在词法、字面量和数组类型三处缺失。新增 `widen_u64` 和检查式 `narrow_u32` 的 native 边界测试。
- Mac 55 通过、8 个 Linux/GNU/QEMU 专属项跳过（63项），原生对象和三种实际输入都验证。无包安装、真实用户文件或实体机测试。固定种子是一套可重复的覆盖样本，不是所有输入、所有整数宽度或所有硬件的正确性证明。
- 边界控制：只把输入换成 4096 字节（全部256个字节值各重复16次），保持原生工具、内核和用户 MAPP 不变。真实 Linux 原生及 QEMU 均得 bytes=4096/newlines=16/sum32=522240。v0.18 的实际内核 ELF SHA 与0.17相同，核心/编译器改动未改变内核结果。
- Linux 63/63（50.603 秒、无跳过）。十一份编译器、SDK、测试及编辑器语法文件 SHA-256 与 Mac 一致。

## v0.19 本地包重现、锁定及格式化

- `package-demo → math@1.0.0 → offset@2.0.0` 已从 Mac 和 Linux 上各两个独立临时根实际编译运行（退出0）；每个平台同目标的两份可执行文件逐字相同，四份锁文件也逐字相同，锁 SHA-256 为 `555641a69d6fd521db1648397ee88adbb824dca4d95782233c02d24014ffe445`。不同操作系统的 Mach-O / ELF 不要求二进制相同。
- 在另一份副本中，用户态入口使用同一 vendor 包；真实 QEMU 8/32 MiB 各连续三次从独立 MAPP 在 CPL3 报告42、退出0，页池仍可耗尽1737/4096页。构建无联网下载，guest 不访问宿主 vendor。
- 真改传递依赖后，`--locked` 拒绝、锁保持原样，无锁 check 不写文件；显式重锁后才接受。验证重复 JSON、版本不符、越界路径、链接绕过及源码读入阶段内容变更。新建/空目录模板和非空目录拒绝均实测。
- 五个格式器测试通过：33 份既有代码幂等，保留精确注释和字符串 token；原生行为改前改后相同；`--check` 不写，语法错误批次不写，链接或 FIFO 拒绝。格式器不检查依赖或符号，非多文件事务保存。
- 最终安全加固后，Linux 75/75 通过（61.915秒），Mac 67 通过、8 个平台项跳过；Linux 重建的锁、原生 ELF、MAPP、内核与加固前已实测的产物逐字一致。在 Mac 把已验证的 vendor 中间目录替换为外部目录符号链接，后续源码读取实测拒绝。

## 0.141.0 本地 Web 验证

- Chrome 无头模式运行 office-demo，管理员上传 1 MiB 二进制文件，下载后逐字节比对一致，再删除。
- [工单严格压测](examples/backend-labs/README.md)使用本机 HTTP、MySQL、3000 行初始数据、4 个工作进程、队列与复用开启，每批 8 次，目标每秒 48 次，持续 60 秒。2880 次全部成功，576 次写入对账，停机残留为 0。总体 P50、P95、P99 分别为 11.087、20.444、55.938 毫秒，写入 P99 为 123.578 毫秒。单次锁定编译 1995.78 毫秒。
- 以上是固定到达率的本机样本，未测饱和吞吐量或跨语言排名。

## Web 工作台性能验收

环境为 macOS x86_64、Oracle MySQL 8.0.41。使用临时数据库和本机回环服务。本节记录发布前的本机测试。

- 中文工作台使用一个管理员和两个只读账号。实测管理员创建团队、添加成员、撤销旧授权、分配新团队、上传文件。Chrome 无头测试核对授权账号下载的 1 MiB 文件逐字节一致，另一团队无法下载。
- HTTPS 测试覆盖重复加入时的席位回滚、16 MiB 完整性、成员分页、只读限制、小附件和大文件隔离、注销以及同编号重建团队时旧文件不可读。临时改名审计表后，分配和撤权均返回 503，原权限保持不变。
- 导出后删除临时源码工程、清空 PATH，直接运行 api 二进制，通过就绪探针、登录和建团队。宿主仍有 MySQL 动态库。未在全新系统上验证动态库迁移。
- 本地回环 HTTPS 测试验证签名 SDK 安装、扩展同步和离线工程。没有发布到 GitHub Pages。

### 固定到达率压测

每秒计划 48 次，每批 8 个请求，队列和连接复用均开启。严格模式核对全部请求、写入、采样到的业务连接峰值、服务进程 RSS 预算和停机残留。两次均无残留。复现命令与口径见[实验手册](examples/backend-labs/README.md)。

| 场景 | 时长 | 工作进程 | 成功 / 总数 | 写入对账 | 总体 P95 | 写入 P99 | 连接峰值 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 工单 HTTP，优化前 | 200 秒 | 8 | 9600 / 9600 | 1920 | 17.154 ms | 102.677 ms | 8 |
| 预算 HTTPS，优化后 | 60 秒 | 4 | 2880 / 2880 | 576 | 24.184 ms | 161.551 ms | 4 |

两次业务、协议与并发配置不同，不能用来衡量驱动优化幅度。没有测峰值容量或小时级稳定性。

### 单连接 MySQL 对照

同一订单表、查询和结果校验。每进程串行 5000 次查询，预热后取三次进程总耗时的中位数。Moraine 的变化是将驱动内逐字节清零改为调用 libc 批量清零，保留完整缓冲区的清理范围。

| 客户端 | 第一轮中位数 | 第二轮中位数 |
|---|---:|---:|
| Moraine 0.148 → 0.149 | 1405.84 ms | 403.89 ms |
| Go 1.16.4，go-sql-driver/mysql 1.6.0 | 453.81 ms | 452.97 ms |
| Node.js 22.23.2，mysql2 3.27.0 | 870.34 ms | 845.16 ms |

此实验使用本机已有的较旧 Go 工具链，包含启动成本和驱动差异。结论仅适用于这一项串行查询，不代表语言整体速度或 Web 框架性能。

## 多团队和账号管理

- 临时 MySQL 和 HTTPS 工作台验证同一账号同时访问两个团队、重复授权拒绝、单项撤销、全部撤销和审计记录。核对撤销一项后另一项仍可访问，原会话再下载已撤权团队的文件返回 403。
- Chrome 两个独立页面分别登录管理员与只读账号，实测授权、刷新、切换到研发组、撤销后返回产品组、全部撤销后清空界面。演示库初始化明确使用 utf8mb4，补充中文名称字节校验。
- 临时账号配置验证新文件权限、拒绝覆盖、保留最后一个管理员、拒绝重复及退役编号。启动实际原生服务，轮换后旧令牌被拒绝、新令牌登录成功，移除账号并重启后旧令牌和会话均被拒绝。
- 本轮使用 macOS 本机服务和临时数据库。未执行真实线上账号迁移。

## 0.153.0 · 支持三平台工具链引导与签名安装

Intel Mac 用 0.152 工具链经回环 HTTPS 安装 0.153，test_online_site 通过。未验证新机、Linux、ARM 和远端 CI。

## 0.154.0 · 限制队列等待并增加长压测尾延迟预算

本机通过四项负载合同、队列超时、拒绝与恢复测试。工单 HTTP 180 秒、每秒 48 次、每批 8 次、4 worker、队列和复用开启。8640 次全部成功，1728 次写入对账一致，总体 P99 38.988 ms，写入 P99 128.961 ms，采样峰值 4 连接与 16396 KiB 服务 RSS，停机进程残留 0。小时级尚未验收。

## 0.155.0 · 支持替换空闲 MySQL 池并淘汰事务失败连接

Intel Mac 真实 MySQL 池租约、隔离、替换与断线恢复两项通过。未模拟提交瞬间断电。

## 0.156.0 · 支持外键投影和多个 OR 条件组

本机 SQL 语法检查和 ORM 共 6 项通过，包括真实 MySQL 关联投影。仅单层外键。

## 0.157.0 · Web 过载重试提示与 UTC 日期换算

本机通过时钟边界、503 响应头、限流恢复三项测试。

## 0.158.0 · 社区发布者可签名撤回版本并保留审计记录

Intel Mac 临时密钥撤回、禁止恢复和 HTTPS 仓库回归共 10 项通过。未部署公共托管服务。

## 0.159.0 · 三语言 HTTP 对照与安装回归

Intel Mac，4 并发，三轮各 48 次 GET /health。Moraine、Go、Node.js 各轮吞吐中位数分别为 4853.86、4940.18、3698.47 请求/秒，结束 RSS 中位数 876、5160、38064 KiB。构建使用现有缓存，短测无法推断峰值或语言排名。签名升级回退、源码安装、Web 包、独立引导 HTTPS 与历史收据共 6 项通过。未跑全量套件。

## 0.160.0 中文团队工作台

Intel Mac、临时 MySQL、Nginx HTTPS 联测通过。覆盖管理员查询、只读拒绝、授权记录倒序、账号过滤、21 条跨页和大整数流水号、审计表不可用时返回 503、成员改名保留名额和禁止跨团队修改。Chrome 无头模式运行 office-demo，验证改名、分配和单项撤销、筛选与显示全部、退出清空记录、只读账号可见新姓名且没有管理入口。本次未运行远端 CI 或全量测试。

## 0.161.0 · 中文后台成员生命周期和附件目录

- Intel Mac，Oracle MySQL 8 与 Nginx HTTPS：成员添加、改名、跨团队调动、移除、归还名额、权限与请求校验通过；两个实际并发请求争抢一个剩余名额只提交一个；缺失审计表时添加、改名、调动和移除全部回滚，原成员及名额无变化。成员审计倒序、筛选、21 条跨页、超过 JavaScript 安全整数范围的流水号、UTC 微秒时间戳通过；小附件列表仅返回编号与名称，按团队限制，删除后目录更新。
- 真正的 Chrome 无头浏览器使用隔离临时配置，在真实 office-demo 完成添加、改名、无效调动校验、跨组、移除、双方名额刷新、审计筛选、实际选文件上传、附件目录和两个只读账号隔离，退出清空页面记录。未调用真实数据库。二进制存储仍按编号访问，暂无目录。
- 实际 0.160 历史源码生成的旧工程用新版控制台正常读取；新增路由入口正确隐藏。按本手册增量 DDL 在旧库副本创建 member_audit，原记录和名额不变；新模板接入该库后，原有成员真实调动及审计均通过。未修改用户现有数据库。
- test_deploy、test_admin、test_quickstart 共 29 项全通过；最终成员专项额外复跑通过，SDK smoke 1 项通过，发行归档完整验证 641 个文件。未执行全量套件或远端 CI，未发布本批。
- 公网 0.159.0 独立安装复核（2026-12-30，Intel Mac，Python 3.11.9 / Apple Clang 14 / OpenSSL 3.6.1）：从 GitHub Pages 下载并核验固定摘要 dbe1885525c9578e82bc94dfa90204b2258e7d01314057cc410f906023be620c 的引导器，空 HOME 下运行官方引导、签名 SDK 与扩展安装、`versions --verify`、新中文工程输出、Web 0.12.0/ORM 0.1.0 签名依赖安装与锁定、独立原生后端 GET /health 和 POST /users/preview 中文 JSON 均通过。无 Git clone、无登录、无本地 SDK 复用；不代表其他架构安装测试已完成。

## 0.161.0 · Intel Mac 公网独立工具链开发者预览

2026-12-30，Intel Mac x86_64，macOS 13。独立包使用已核对官方归档 SHA-256 的 Python 3.12.16 (Astral 20261215)、Zig 0.13.0 和 OpenSSL 3.5.10 LTS。Python 自带 OpenSSL 3.5.10，CLI 从上游同版源码静态构建；不使用旧 0.152 归档中已过支持期的 OpenSSL 3.6.1。保留 Python 上游许可证和 PYTHON.json、Zig 官方 bootstrap 许可证与源码出处（LLVM/Clang/LLD 18.1.7、zlib、zstd）、APSL 2.0（Darwin 头保持原样）、OpenSSL 许可证。原版 Zig 重签会让原生编译崩溃，恢复上游精确字节；其余 Python/OpenSSL 原生二进制 ad-hoc 验签通过，归档发行者 Ed25519 验签通过，不声称 Apple Developer ID 公证。58 个 Python 扩展的实际动态链接依赖及三项工具均只链接 macOS 系统库。

公网 Pages 80494639e04e1df6c744f052355b06442606eebd 实际下载脚本、73,637,275 字节工具链归档、签名及 SDK 引导器。归档 SHA-256 为 4a24f6966f98f86bda7d67f92fc32b33be97b8d7622ed9a84c8d97b2ac08b061，脚本 SHA-256 为 ac2d73fdf617f135791a3fca130af7a9d1ec512681a44127d5f0187d8f3ab501。空 HOME 验证 2,900 文件、归档签名及 SDK/扩展签名，实际安装选择 0.161.0。之后 PATH 仅含独立安装器自身 bin，创建中文项目并运行、添加签名 Web 0.12.0 与 ORM 0.1.0、锁定检查、从模板生成中文 Web 服务器且 GET /health 和 POST /users/preview 真实返回 200，在线升级 dry-run 与版本完整性检查通过。不需要事先安装系统 Python、Clang、OpenSSL 或 Git。系统 MySQL/Nginx 等可选业务运行依赖仍需另备。签名源码 SDK 仍对应 778b2ba，独立工具链为附加发行资产。Apple Silicon、Linux 独立安装及 Apple Developer ID 公证未做验证。

## 通用编程批次（Intel macOS 本地开发版）

示例和边界见 [通用编程手册](examples/systems/README.md)，测试从项目根目录执行。

- 0.164.0 · 文件复制、排他移动和建目录。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_files test_atomic_files`。
- 0.165.0 · 环境变量、子进程与有界输出管道。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_process`。
- 0.166.0 · 整数集合与映射迭代。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_collections`。
- 0.167.0 · 数值泛型静态接口和签名检查。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_traits test_multi_generic`。
- 0.168.0 · 可选标量与结果传播。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_options test_typed_outcome`。
- 0.169.0 · 有界任务通道与协作取消。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_tasks`。
- 0.170.0 · 回环 UDP 和 WebSocket 二进制短帧。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_network`。
- 0.171.0 · 带 ABI 清单的动态库及三语言调用。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_ffi test_cabi_library`。
- 0.172.0 · 桌面按钮组、事件和自动布局。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_buttons test_desktop.DesktopNative.test_real_sdl_event_queue_pixels_and_lifetime`。
- 0.173.0 · 四平台 core 对象包与架构核验。通过 `PYTHONPATH=tests python3 -B -m unittest test_systems.Systems.test_matrix test_sdk_profiles`。
- 0.174.0 · 三语言基准、系统示例和 WebSocket 本机工具握手。通过 `PYTHONPATH=tests python3 -B -m unittest -v test_systems`。测试依赖 Rust、Go、SDL2、Clang、Node.js 及 Node-API 头文件。

### 0.174.0 同机基准及跨目标链接

Intel Mac，macOS 13.7.2，Apple Clang 14.0.3，Rust 1.85.1，Go 1.16.4。三个程序每次执行 800 万次模递推，结果均为 42038。九轮毫秒数包含进程启动和输出。[运行说明](examples/systems/README.md)列出编译优化选项。

| 程序 | 中位数 ms | 原始样本 ms |
|---|---:|---|
| Moraine | 37.95 | 35.773, 37.95, 36.826, 39.839, 36.192, 38.851, 36.035, 38.575, 38.691 |
| Rust | 37.232 | 37.766, 36.407, 36.492, 35.888, 37.655, 37.275, 37.654, 37.232, 37.054 |
| Go | 32.785 | 32.952, 32.785, 33.224, 31.244, 30.719, 31.263, 33.006, 33.61, 31.506 |

该结果只适用于本机这一段整数运算。四目标对象包中，Intel Mac 链接运行 C 调用方，Linux x86_64 与 Windows x64 另用 LLD 交叉链接为 ELF 共享库和 PE DLL。Apple Silicon 仅核对对象格式。Windows 原生 CI 已配置，尚未运行。

本批次四组定向回归按测试名称去重后共 95 项通过，包括系统示例、原有文件工具、并发、网络、Web 公共响应、MySQL、语言能力、SDK 归档和历史收据。分组执行，未跑全仓测试。额外使用 Node.js 22.23.2 WebSocket 客户端向本机服务发送 00 03 FF，收到相同字节。二进制握手参考 [RFC 6455 第 4 节](https://www.rfc-editor.org/rfc/rfc6455.html#section-4)。不是浏览器兼容性认证。
