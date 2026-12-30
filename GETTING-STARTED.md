# Moraine 快速入门

**中文团队工作台** · [网络安装](https://bayon2025.github.io/moraine-lang/)后运行 `moraine doctor --web` 和 `moraine web office-demo`。使用 Oracle MySQL 8 与 Nginx，体验多团队权限、审计、文件传输、账号令牌轮换和原生 API 导出。详见[在线手册第 10 章](https://bayon2025.github.io/moraine-lang/web.html#ch10)。

**第一次开发后端？** 直接阅读[从零开发后端 API](BACKEND-TUTORIAL.md)：安装、中文接口、MySQL 模型、登录、分页、事务和本机 HTTPS。

本指南介绍 Moraine 0.163.0 开发者预览的安装、项目初始化、接口开发、编辑器接入和软件包管理。Moraine 以 Apache-2.0 许可证公开源代码；支持匿名 HTTPS 克隆，无需 GitHub 凭据或 AI Token。当前版本不保证 1.0 兼容性，建议[从网络安装 SDK 和签名扩展](INSTALL.md#网络安装)。参见[完整使用手册](USER-MANUAL.md)。

## 1. 环境要求与安装（macOS / Linux）

以下从源码开发的方式需要 Git、Python 3.11 或 3.12、可用的本机 Clang/LLVM 和 C 工具链。Mac 需要 Xcode Command Line Tools；桌面开发另需 **经典 SDL2**（不是 SDL3 兼容别名）、系统 zlib，聊天还需 libcurl 和 OpenSSL 3；SQLite 需要系统 SQLite ≥3.31。Linux 字体绘制另需 Pango/Cairo/Fontconfig 和系统中英文字体；MySQL 仅在安装现有 Oracle MySQL 8.x 客户端开发库和服务时能运行实际本机试验。缺项由 `doctor` 报告，不自动安装工具链。普通终端程序不需要这些桌面、数据库或 QEMU 可选依赖。

```sh
mkdir -p "$HOME/dev"
git clone https://github.com/bayon2025/moraine-lang.git "$HOME/dev/moraine-0.163.0"
cd "$HOME/dev/moraine-0.163.0"
# 如需固定 SDK 版本，可检出已验证的版本标签或提交 SHA。
git rev-parse HEAD
./moraine --version
./moraine doctor
SDK="$(pwd -P)"
python3 "$SDK/tools/sdk_smoke.py"
```

匿名 HTTPS 克隆与干净环境的 SDK 自检已通过验收。访问公开源码无需配置 SSH 或 GitHub 凭据。SDK 可直接从独立目录运行，无需修改全局 PATH。应用项目应与 SDK 源码目录分离。

```sh
mkdir -p "$HOME/dev/projects"
cd "$HOME/dev/projects"
"$SDK/moraine" project init --template starter --project hello
"$SDK/moraine" project lock --project hello
"$SDK/moraine" project run --locked --project hello
"$SDK/moraine" quickstart list
```

## 2. 本机 SQLite CRUD 开发

```sh
"$SDK/moraine" quickstart create zh-crud-dev "$HOME/dev/projects/records"
cd "$HOME/dev/projects/records"
"$SDK/moraine" project build --locked
./.moraine/zhcruddev
```

终端出现 `port=8765` 即可在另一终端发送请求（若端口占用，创建模板时使用 `--port` 指定其他端口，或编辑 `main.zh` 后执行 prepare/build）。数据写入该项目目录自己的 `items.db`，只放合成数据。显式开发模式在空闲时保持监听，最多处理 100000 次连接，可 Ctrl+C 停止；单次接收和响应仍有明确的短 deadline。普通短样例原有 20 秒/64 请求上限不变。

```sh
base=http://127.0.0.1:8765
curl --noproxy '*' "$base/health"
curl --noproxy '*' -H 'Content-Type: application/json' --data-binary '{"id":7,"value":21,"label":"你好"}' "$base/records/create"
curl --noproxy '*' "$base/record?id=7"
curl --noproxy '*' -H 'Content-Type: application/json' --data-binary '{"id":7,"value":22,"label":"已更新"}' "$base/records/update"
curl --noproxy '*' "$base/records"
curl --noproxy '*' -H 'Content-Type: application/json' --data-binary '{"id":7}' "$base/records/delete"
```

本节为兼容旧入口的真实 GET、JSON POST、参数校验、Unicode、事务、分页、201/400/403/404/409/503 状态；常规 REST 接口见本指南末尾。本机单连接串行开发服务没有公网上线、登录鉴权或高并发生产保证。服务严格拒绝任何 Origin 和非本机 Host；不要在浏览器直接跨域访问或关闭安全检查。

`main.zh` 中的普通语言调用：

```text
导入 记录 "pkg:records"

函数 主() 返回 整数
    设 允许修改: 布尔 = 真
    输出 "本机记录管理开发服务"
    返回 记录.serve_dev(8765, 100000, 允许修改)
```

编辑中文代码后：

```sh
"$SDK/moraine" zh prepare --project "$PWD" --locked main.zh
"$SDK/moraine" project build --locked
./.moraine/zhcruddev
```

短程序可直接使用 `zh run`，长期运行的网络/桌面程序用上述编译后的 native 二进制（预览 runner 有五秒限制）。其它样例 `api / zh-api` 提供无存储 JSON echo + summary；`crud / zh-crud` 提供短运行 SQLite。详情 [record-crud](examples/record-crud/README.md)。

## 3. 桌面应用与本机数据库

```sh
"$SDK/moraine" quickstart create desktop "$HOME/dev/projects/canvas"
cd "$HOME/dev/projects/canvas"
"$SDK/moraine" project build --locked
SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software ./.moraine/morcanvas hidden
./.moraine/morcanvas show    # 主动打开窗口
```

该示例演示 SDL2 原生画布、鼠标与键盘事件、RGBA/PNG 绘制及系统字体渲染；不属于完整 GUI 框架。中文 `zh-desktop` 同样可用。选择 `chat / zh-chat` 生成独立依赖锁和可编译的原生聊天项目，按 [配置化桌面说明](examples/configured-desktop/README.md) 启动本机合成 TLS fixture 并传三条明确文件路径；暂不支持公网模型服务。选择 `mysql / zh-mysql` 生成可锁定本机 MySQL 样例，按 [独立 MySQL fixture](examples/mysql-records/README.md) 测试真实 MySQL 8.x Unix socket，非远程集群或生产数据库。

## 4. 软件包管理

扩展并非编译器新语法：这是普通可审计 `.morpkg` 源码包。在任意独立项目目录显式声明依赖，安装、导入和重锁。SDK 中已提供 `records@1.0.0`、`recordcrud@1.2.0`、`mysqlrecords@1.0.0`、`desktopcanvas@1.0.0`、`modelclient@1.2.0`、`modelsettings@1.0.0`、`petdemo@1.3.1`，不是公共网络仓库的独立发行。

```sh
# 导出普通扩展和全部传递依赖（目标必须是新目录）
"$SDK/moraine" quickstart export recordcrud "$HOME/dev/records-packages"
# 拿到 .morpkg 后检查版号、内容和校验摘要
"$SDK/moraine" package verify "$HOME/dev/records-packages/recordcrud.morpkg"
```

在应用项目的 `moraine.json` 中声明 `"dependencies": {"records":{"path":"vendor/recordcrud","version":"1.2.0"}}`，并独立审核和声明所需能力（本例 heap、net.loopback、db.local、stdout、stderr；若读取 argv 再加 args）。然后：

```sh
"$SDK/moraine" package install --project "$PWD" --alias records "$HOME/dev/records-packages/recordcrud.morpkg"
"$SDK/moraine" project lock
"$SDK/moraine" project check --locked
```

源码 `import records "pkg:records";` 或 `导入 记录 "pkg:records"`，使用包公开函数。需要聊天完整依赖树时，`export petdemo` 会得到三个精确固定的归档，安装时把完整依赖集合一同传给 `package install`。可验证、缓存、比较接口及固定版本；无自动脚本执行。已有签名 registry 客户端，但公共索引和 IDE 插件市场还未部署。参见 [包规范](PACKAGES.md)、[标准库](STANDARD-LIBRARY.md)、[中文语法](CHINESE.md)、[IDE](IDE.md)。

## 5. SDK 更新与版本固定

升级 SDK 时，建议将受信版本检出至独立目录，验证版本与 SDK 自检，再切换项目工具链。涉及依赖或源码变更时，重新审核并更新项目锁。不同版本的 SDK 可并存。Git 提交 SHA 与归档 SHA 提供完整性校验，不等同于发行者签名或生产认证。


## 6. REST API 开发

直接用中文 REST 模板，无需手工改源码、lower 或重锁：

```sh
"$SDK/moraine" quickstart create zh-rest-dev "$HOME/dev/projects/rest-api"
cd "$HOME/dev/projects/rest-api"
"$SDK/moraine" project build --locked
./.moraine/zhrestdev
```

如果端口 8765 已被占用，创建时指定 `--port 8766`（或 `--port 0` 由系统选择空闲端口），以启动时输出的端口为准。也可在原生 CRUD 启动参数使用 `rest-dev-write`。本地接口示例（使用合成数据）：

```sh
curl --noproxy '*' -H 'Content-Type: application/json' -d '{"id":7,"value":1,"label":"初始"}' http://127.0.0.1:8765/records
curl --noproxy '*' http://127.0.0.1:8765/records/7
curl --noproxy '*' -X PUT -H 'Content-Type: application/json' -d '{"value":2,"label":"更新"}' http://127.0.0.1:8765/records/7
curl --noproxy '*' -X DELETE http://127.0.0.1:8765/records/7
```

一般 REST 协议层支持 PATCH；该业务样例明确不做部分更新。中文 `且` / `或`（或 `&&` / `||`）与英文操作符一致，短路求值，`且` 优先于 `或`。条件右支不允许造成不一致的所有权状态。以上仍是回环开发接口，并非可直接部署的公网后端；具体限制见 [标准库](STANDARD-LIBRARY.md)。


## 7. Vue 3 前后端联调

可选的 [Vue 3 记录管理示例](examples/vue-records/README.md) 使用标准
Vite + Vue 单文件组件（独立 npm 锁文件），通过已受限的同源开发桥接
中文 Moraine REST 服务。打开精确的 http://127.0.0.1:5173。
示例说明同时包含真实传输检查与可选 Chromium 界面回归。前端、后端
独立运行，不将 Vue 依赖塞入编译器或标准库，也不是生产网络框架。

中文循环示例：在 `当` 内使用单独一行 `继续` 或 `跳出`，与英文 `continue;` / `break;` 完全等价，退出当前词法作用域时正常清理资源。详见 [中文语法](CHINESE.md)。

需要搜索、分页等多参数查询时，可在应用服务中显式使用 `http.request_rest_query`、`rest_query_value` 和 `rest_query_number`；旧 CRUD 示例不自动改变查询协议。参见 [有界查询接口](STANDARD-LIBRARY.md)。

长整型数据库 ID 和时间戳可使用 `std:json.integer_i64/integer_u64`、对应 `std:jsonwrite`，SQLite `bind_i64/read_i64`，MySQL 本机连接 `bind_i64/bind_u64/read_i64/read_u64`。浏览器需精确读取大整数时应约定字符串 ID，参见 [精确64位接口](STANDARD-LIBRARY.md)。

## 8. 编辑器与语言服务

在支持 stdio LSP 的编辑器中，语言 ID `moraine-zh`、后缀 `.zh`，设置 SDK 绝对路径下的 `moraine`，参数 `lsp`。中文类型/语法错误在未保存的缓冲区中直接标红；已锁定工程的包与能力同样检查，不写源码或锁、不启动程序。中文补全/跳转/格式化仍未支持，见 [编辑器接入](editors/README.md)。

可选 VS Code 兼容扩展以本地 VSIX 方式安装。已有 VSIX 时，可在扩展面板直接选择“从 VSIX 安装”；从源码构建需要 Node.js 22+，详见 [编辑器安装说明](editors/README.md)。打开单个可信本地工程，再从命令面板选择 SDK 并启动语言服务。无需 Marketplace 账号或 AI 密钥。

## 9. 中文软件包开发

`模块` + `公开 函数` 可以把可复用业务逻辑编写成独立普通软件包，编译成审核过的 `.mor`、lock/pack/verify 后由另一工程按版本安装并 `导入`。实际中文作者和独立应用的完整教程见 [模块与扩展](examples/zh-module-library/README.md)。当前中文模块可导入获准的纯标准库，但不能导入其他普通包、使用宿主输出或运行参数。

## 10. 标准库直接开发

中文前端支持直接导入获准的标准库、独占借用整数向量和固定字节串切片，无须编写额外包装包。参见 [实际 HTTP/SQLite/字节编码教程](examples/zh-direct-stdlib/README.md)。

编辑已锁定的中文应用不再需要手工 lower、写文件和 lock。请显式执行：

~~~sh
"$SDK/moraine" quickstart create zh-direct-sqlite "$HOME/dev/projects/direct-db"
cd "$HOME/dev/projects/direct-db"
# 编辑 main.zh，随后：
"$SDK/moraine" zh prepare --project . --locked main.zh
"$SDK/moraine" project build --locked
./.moraine/directdb
~~~

另提供 `zh-direct-codec` 与 `zh-direct-http`（单连接本机 HTTP）模板。prepare 只在原工程锁有效、能力不变和源码检查通过时更新同名 .mor 与锁；它不会运行代码、构建二进制或安装依赖。修改 manifest/依赖后仍须显式审阅并普通 project lock。失败不会写入未通过验收的代码；如系统断电中断两个文件的替换，锁定检查会拒绝错配，请审阅源码并重新显式锁定。

JSON 读取与序列化可在普通中文函数和普通包中完成。运行 `"$SDK/moraine" zh run "$SDK/examples/zh-direct-stdlib/json.zh"` 查看中文字段、显式失败处理和原生序列化结果。
