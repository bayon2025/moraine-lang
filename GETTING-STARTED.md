# Moraine 0.100.0 开发者预览：在另一台电脑开始开发

这是可从受信 GitHub 源码安装使用的开发者预览，不是 1.0 稳定版、已签名的公网安装器或公共扩展商店。源码仓库现已公开（Apache-2.0）；通过 HTTPS 匿名克隆无需 GitHub 登录或 AI Token。

## 1. 安装（macOS / Linux）

先准备 Git、Python 3.11 或 3.12、可用的本机 Clang/LLVM 和 C 工具链。Mac 需要 Xcode Command Line Tools；桌面开发另需 **经典 SDL2**（不是 SDL3 兼容别名）、系统 zlib，聊天还需 libcurl 和 OpenSSL 3；SQLite 需要系统 SQLite ≥3.31。Linux 字体绘制另需 Pango/Cairo/Fontconfig 和系统中英文字体；MySQL 仅在安装现有 Oracle MySQL 8.x 客户端开发库和服务时能运行实际本机试验。缺项由 `doctor` 报告，不自动安装工具链。普通终端程序不需要这些桌面、数据库或 QEMU 可选依赖。

```sh
mkdir -p "$HOME/dev"
git clone https://github.com/bayon2025/moraine-lang.git "$HOME/dev/moraine-0.100.0"
cd "$HOME/dev/moraine-0.100.0"
# 若已另行收到验收通过的 commit SHA，请先核对并 git checkout --detach 该 SHA。
git rev-parse HEAD
./moraine --version
./moraine doctor
SDK="$(pwd -P)"
python3 "$SDK/tools/sdk_smoke.py"
```

公共 HTTPS 克隆已用无凭据的独立 HOME 实测通过。除非准备提交贡献，不需要配置 SSH 或 GitHub 凭据。不要把 Token 写进命令、仓库或项目。安装到新目录，不覆盖旧 SDK，不必改全局 PATH；编辑器可选择这份 SDK。新建项目要放 SDK 之外：

```sh
mkdir -p "$HOME/dev/projects"
cd "$HOME/dev/projects"
"$SDK/moraine" project init --template starter --project hello
"$SDK/moraine" project lock --project hello
"$SDK/moraine" project run --locked --project hello
"$SDK/moraine" quickstart list
```

## 2. 中文接口开发（可持续运行的本机 SQLite CRUD）

```sh
"$SDK/moraine" quickstart create zh-crud-dev "$HOME/dev/projects/records"
cd "$HOME/dev/projects/records"
"$SDK/moraine" project build --locked
./.moraine/zhcruddev
```

终端出现 `port=8765` 即可在另一个终端调用（若端口占用，修改 main.zh 的端口，然后重新 lower/lock/build；不要停止其它服务）。数据写入该项目目录自己的 `items.db`，只放合成数据。显式开发模式在空闲时保持监听，最多处理 100000 次连接，可 Ctrl+C 停止；单次接收和响应仍有明确的短 deadline。普通短样例原有 20 秒/64 请求上限不变。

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

## 3. 桌面软件与本机 MySQL

```sh
"$SDK/moraine" quickstart create desktop "$HOME/dev/projects/canvas"
cd "$HOME/dev/projects/canvas"
"$SDK/moraine" project build --locked
SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software ./.moraine/morcanvas hidden
./.moraine/morcanvas show    # 主动打开窗口
```

这是实际 SDL2 原生画布、点击/键盘、绘制、RGBA/PNG 和系统字体能力的入门，不是全功能 GUI 设计器。中文 `zh-desktop` 同样可用。选择 `chat / zh-chat` 生成独立依赖锁和可编译的原生聊天项目，按 [配置化桌面说明](examples/configured-desktop/README.md) 启动本机合成 TLS fixture 并传三条明确文件路径；真实百炼和公网模型还未开放。选择 `mysql / zh-mysql` 生成可锁定本机 MySQL 样例，按 [独立 MySQL fixture](examples/mysql-records/README.md) 测试真实 MySQL 8.x Unix socket，非远程集群或生产数据库。

## 4. 扩展安装与自己的项目

扩展并非编译器新语法：这是普通可审计 `.morpkg` 源码包。在任意独立项目目录显式声明依赖，安装、导入和重锁。SDK 中已提供 `records@1.0.0`、`recordcrud@1.2.0`、`mysqlrecords@1.0.0`、`desktopcanvas@1.0.0`、`modelclient@1.2.0`、`modelsettings@1.0.0`、`petdemo@1.3.1`，不是公共网络仓库的独立发行。

```sh
# 导出普通扩展和全部传递依赖（目标必须是新目录）
"$SDK/moraine" quickstart export recordcrud "$HOME/dev/records-packages"
# 拿到 .morpkg 后检查版号、内容和校验摘要
"$SDK/moraine" package verify "$HOME/dev/records-packages/recordcrud.morpkg"
```

在自己的 `moraine.json` 声明 `"dependencies": {"records":{"path":"vendor/recordcrud","version":"1.2.0"}}`，并独立审核和声明所需能力（本例 heap、net.loopback、db.local、stdout、stderr；若读取 argv 再加 args）。然后：

```sh
"$SDK/moraine" package install --project "$PWD" --alias records "$HOME/dev/records-packages/recordcrud.morpkg"
"$SDK/moraine" project lock
"$SDK/moraine" project check --locked
```

源码 `import records "pkg:records";` 或 `导入 记录 "pkg:records"`，使用包公开函数。需要聊天完整依赖树时，`export petdemo` 会得到三个精确固定的归档，安装时把完整依赖集合一同传给 `package install`。可验证、缓存、比较接口及固定版本；无自动脚本执行。已有签名 registry 客户端，但公共索引和 IDE 插件市场还未部署。参见 [包规范](PACKAGES.md)、[标准库](STANDARD-LIBRARY.md)、[中文语法](CHINESE.md)、[IDE](IDE.md)。

## 5. 安全更新

取得下一版受信 commit 后克隆到新目录，验证版本和 SDK smoke，再明确切换项目工具链、检查包版本/源码变更并重新锁定。旧 SDK 仍可独立使用。Git SHA 和归档 SHA 是完整性证据，不是发行者签名或公共生产认证。


### 常规 REST 接口（0.99.5+）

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


### Vue3 前后端联调

可选的 [Vue3 记录管理示例](examples/vue-records/README.md) 使用标准
Vite + Vue 单文件组件（独立 npm 锁文件），通过已受限的同源开发桥接
中文 Moraine REST 服务。打开精确的 http://127.0.0.1:5173。
示例说明同时包含真实传输检查与可选 Chromium 界面回归。前端、后端
独立运行，不将 Vue 依赖塞入编译器或标准库，也不是生产网络框架。

中文循环示例：在 `当` 内使用单独一行 `继续` 或 `跳出`，与英文 `continue;` / `break;` 完全等价，退出当前词法作用域时正常清理资源。详见 [中文语法](CHINESE.md)。

需要中文搜索与分页等多个查询参数时，在自己的服务中显式使用 `http.request_rest_query`、`rest_query_value` 和 `rest_query_number`；旧 CRUD 示例不自动改变查询协议。参见 [有界查询接口](STANDARD-LIBRARY.md)。

长整型数据库 ID 和时间戳可使用 `std:json.integer_i64/integer_u64`、对应 `std:jsonwrite`，SQLite `bind_i64/read_i64`，MySQL 本机连接 `bind_i64/bind_u64/read_i64/read_u64`。浏览器需精确读取大整数时应约定字符串 ID，参见 [精确64位接口](STANDARD-LIBRARY.md)。

### 编辑器中文实时诊断

在支持 stdio LSP 的编辑器中，语言 ID `moraine-zh`、后缀 `.zh`，设置 SDK 绝对路径下的 `moraine`，参数 `lsp`。中文类型/语法错误在未保存的缓冲区中直接标红；已锁定工程的包与能力同样检查，不写源码或锁、不启动程序。中文补全/跳转/格式化仍未支持，见 [编辑器接入](editors/README.md)。

可选 VS Code 兼容扩展：按 [编辑器安装说明](editors/README.md) 生成并安装本地 VSIX（已安装 Node.js 22+）；打开单个可信本地工程，再从命令面板选择 SDK、启动语言服务。无需 GitHub 账号或 AI 密钥。

### 自己编写中文扩展

`模块` + `公开 函数` 可以把可复用业务逻辑编写成独立普通软件包，编译成审核过的 `.mor`、lock/pack/verify 后由另一工程按版本安装并 `导入`。实际中文作者和独立应用的完整教程见 [模块与扩展](examples/zh-module-library/README.md)。当前模块不接受自己的其他包导入或宿主输出/运行参数。

## 直接编写接口和本机数据库

0.99.9 支持中文直接导入获准标准库、独占借用整数向量和固定字节串切片，无需额外包装包。参见 [实际 HTTP/SQLite/字节编码教程](examples/zh-direct-stdlib/README.md)。

编辑已锁定的中文应用不再需要手工 lower、写文件和 lock。请显式执行：

~~~sh
"$SDK/moraine" quickstart create zh-direct-sqlite "$HOME/dev/projects/direct-db"
cd "$HOME/dev/projects/direct-db"
# 编辑 main.zh，随后：
"$SDK/moraine" zh prepare --project . --locked main.zh
"$SDK/moraine" project build --locked
./.moraine/directdb
~~~

还有 zh-direct-codec 与 zh-direct-http（一次性本机接口）。prepare 只在原工程锁有效、能力不变和源码检查通过时更新同名 .mor 与锁；它不会运行代码、构建二进制或安装依赖。修改 manifest/依赖后仍须显式审阅并普通 project lock。失败不会写入未通过验收的代码；如系统断电中断两个文件的替换，锁定检查会拒绝错配，请审阅源码并重新显式锁定。

真正的业务 JSON 读写也可在普通中文函数和普通包中完成，运行 `"$SDK/moraine" zh run "$SDK/examples/zh-direct-stdlib/json.zh"` 查看中文字段、显式失败处理和原生序列化结果。
