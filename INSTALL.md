# 安装与官方扩展规划（0.129.0）

**第一次开发后端？** 直接阅读[从零开发后端 API](BACKEND-TUTORIAL.md)：安装、中文接口、MySQL 模型、登录、分页、事务和本机 HTTPS。

[GitHub source installation, extension export and project quickstart / GitHub 安装与实用开发](GETTING-STARTED.md) · [完整使用手册](USER-MANUAL.md)

正常开发和 IDE 接入请使用 SDK 中的 `moraine` 启动器；0.126.0 起官方入口与 SDK 自己的 Python 子进程不读取或写入 SDK 字节码缓存，不加载外部 Python 环境路径。[启动器及完整性范围](USER-MANUAL.md#1-安装工具链)。

## 多版本安装与切换

从 0.114.0 升到 0.129.0 时，新增后台模板与 HTTPS 部署文件；从 0.121.0 升级也新增 HTTPS 部署文件，从 0.122.0 升级新增 Linux 严格验收入口，这些旧版管理器的文件清单不包含新路径。0.124.0 升到 0.125.0 新增后端教程和验收入口；0.125.0 升到 0.126.0 未增加清单路径；0.126.0 升到 0.127.0 新增两个后端实验及验收路径；0.128.0 新增持续负载实验工具（0.129.0 未增加清单路径），旧管理器需新版安装器。若旧版管理器无法核验，请用核验过的新版安装器执行 `python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.129.0-install.pyz --managed`，指定原受管理目录。回退后需要重新选择新版时，用该目录下 `versions/0.129.0/moraine use 0.129.0`。


SDK 0.107.0 起，macOS 和 Linux 可使用受管理目录。需要 Python 3.11/3.12 和可用的原生编译工具链。请先对照独立可信渠道核验安装包的 SHA-256。安装器不会编辑 shell 配置。

~~~sh
python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.129.0-install.pyz --managed
export PATH="$HOME/.local/share/moraine/offline/current:$PATH"
moraine versions
moraine --version
~~~

可用 `--managed /绝对路径/管理目录` 选择目录，使用安装器打印的 PATH。始终让 PATH 指向 current。升级可再次运行已核验的新版安装器，或使用本地 SDK 源码归档。以下命令中的 ARCHIVE 和 SHA256 分别是可信归档路径和独立核验的 64 位十六进制摘要。

~~~sh
moraine upgrade --archive "$ARCHIVE" --sha256 "$SHA256"
moraine versions
moraine use 0.129.0
~~~

0.120.0 起，使用当前版本的管理器执行以下命令可预览升级、检查清单或回退。

~~~sh
moraine versions --verify --json
moraine upgrade --dry-run --archive "$ARCHIVE" --sha256 "$SHA256"
~~~

预览会读取并验证归档，不安装、不切换、不运行新版本的自检。签名源同样支持 `--dry-run`，仍需下载并验证指定版本。输出中的 install 表示首次安装，upgrade 表示安装更新，select 表示切到已安装的目标版本，keep 表示当前版本已经一致。确认后去掉 `--dry-run` 执行。旧版管理器可先用新版离线安装器更新。

运行 `moraine rollback` 切换到已安装且低于当前版本的最高版本。它按版本号选择，未记录上一次使用顺序。也可通过 `moraine use 版本号` 明确指定。没有更低版本时保持当前选择。`versions --verify` 依据本地安装收据校验各版本文件，不替代安装前的可信来源核验。

升级前会检查归档与摘要并编译运行中文示例。升级不接受降级。已安装的旧版本可以用 `use` 切回，切换前会检查安装清单并重新自检。切换影响随后启动的命令，已启动的开发服务和编辑器语言服务需重启。

切换到其他版本后可预览、移除指定的旧版本。

~~~sh
moraine uninstall 0.129.0 --dry-run
moraine uninstall 0.129.0
~~~

卸载拒绝当前版本、未登记的目录、内容被修改或夹带其他文件的版本。请将项目放在 SDK 外。移除后保留版本摘要记录，同版本只能重装相同归档。每个管理目录最多记录 32 个已观察版本。安装器或工具链的文件清单变化时，需使用兼容的管理器。

以上命令可以加 `--root DIR` 指定受管理目录。从受管理版本运行时自动识别所在目录。源码或独立安装的命令默认查找签名安装目录 `~/.local/share/moraine/sdk`，如需管理离线版本请显式指定 `--root "$HOME/.local/share/moraine/offline"`。旧版 SDK 缺少管理命令时，可以用已核验的新版 `python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-bootstrap.pyz use 0.129.0 --root DIR` 切回。独立安装和 `--prefix` 不会被自动接管。

签名安装与离线安装使用不同的管理目录。签名升级需要明确指定 `--url`、`--version`、`--public-key`、`--fingerprint`，详见[使用手册](USER-MANUAL.md)。当前没有默认的公共更新服务器。

## 单文件离线安装（macOS / Linux 预览）

拿到可信来源的 `moraine-0.129.0-install.pyz` 后，先用独立获得的 SHA-256 核对文件。
安装器包含源码 SDK、标准库和中文插件。需要 Python 3.11/3.12 和可用的 Clang 或已配置的 LLVM 工具链。
在安装包所在目录执行，项目请建在 SDK 目录外。

~~~sh
python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.129.0-install.pyz
export PATH="$HOME/.local/share/moraine/0.129.0:$PATH"
moraine new 你好 --zh
cd 你好
moraine run
~~~

修改 main.zh 后用 `moraine run --prepare` 检查并更新派生的 main.mor 与锁，再执行。
普通 `run` 不改锁。它按清单入口查找同名中文源文件，存在时调用插件的隔离运行器，
否则按原生项目运行。原生项目改源码后使用 `moraine project lock` 更新锁。
在另一个空目录可用 `moraine new demo` 创建原生项目，或用
`moraine new api --template zh-direct-http` 后执行 `moraine run --project api --serve`，
按打印端口向本机 /health 发一次 GET。中文运行器的工作目录是临时目录，持久数据服务请先 project build --locked 再运行生成的程序。
目录名不能直接作为 ASCII 包名时，两个入门模板使用 app 作为内部名称。

安装器先验证内置归档，再在临时目录实际编译运行中文求和程序，成功后才发布到新目录。
可传 `--prefix /绝对路径/新目录`。已有目录不会被替换。打印的 export 仅在当前终端执行后生效，
安装器不会编辑 shell 配置。版本可装在不同目录，以 PATH 选择。离线安装器没有联网更新。独立签名在线 bootstrap 已有本地可验证候选，正式服务尚未部署。
维护者可在仓库运行 `./moraine release installer -o moraine-0.129.0-install.pyz` 生成安装包与摘要。

## 离线 SDK 归档
Moraine SDK 是源码工具链预览，Apache-2.0 项目，现已公开 GitHub 源码并验证匿名 HTTPS 克隆；尚无签名网络一键安装服务或官方 IDE 商店扩展；可选本地 VSIX 源码包已提供（需按 [编辑器接入](editors/README.md) 打包安装）。SDK 不包含 Python、LLVM/Clang、C工具链。预览支持目标为 Python 3.11/3.12（实际组合见 VALIDATION.md，3.9/3.10 未执行验证）；macOS Intel 实测用 Python 3.11 与 Xcode Command Line Tools 提供的 clang；Linux x86_64 使用现有 Clang，或已配置的 LLVM 库和 C 编译器（已有可信 LLVM dynamic library 的 Linux 用户需明确设置 MORAINE_LLVM_LIBRARY 为该库的绝对路径，例如已验证云环境 /lib/x86_64-linux-gnu/libLLVM.so.19.1；各机器路径不同，不自动安装或猜测。doctor 可能显示 present_unverified，此时参考真实本地 starter 能否编译运行；并不代表已验证或自动安装）。Apple Silicon 有历史 CI 验收；当前提交以 GitHub Actions 为准，Windows 未验证。QEMU 只为内核例程，普通 CLI 不需要；OpenSSL仅可信registry操作需要。
1. 获取已受信来源提供的指定版本归档和独立核验的外部 SHA-256；本预览归档不是数字签名。对照外部 SHA 后，已有可信SDK可用 release verify 验证归档成员/安全路径/每项内容，不等同发布者验证。不要从未知来源执行SDK。
2. 把已核验归档解包到新空目录（不覆盖旧SDK、不修改全局环境）。例如：

    ARCHIVE=/absolute/path/moraine-0.129.0-sdk.tar.gz
    shasum -a 256 "$ARCHIVE"  # Linux 可用 sha256sum
    install_dir="$(mktemp -d)"
    tar -xzf "$ARCHIVE" -C "$install_dir"
    SDK="$install_dir/moraine-0.129.0"
    "$SDK/moraine" --version
    "$SDK/moraine" doctor

macOS 若缺 Python/clang，请先在官方渠道自行准备并授权安装；doctor 只诊断，不自动下载。可用 stage 路径直接执行，无需全局安装。
3. 新建原生项目（独立新目录）：

    work="$(mktemp -d)"
    "$SDK/moraine" project init --template starter --project "$work/hello"
    cd "$work/hello"
    "$SDK/moraine" project lock
    "$SDK/moraine" project run --locked
    "$SDK/moraine" project test --locked

程序参数中的相对文件路径以运行命令所在目录为准；`--project` 只指定构建工程，不会切换程序工作目录。先进入工程目录，或传绝对输入路径。

4. 可选中文模式（复制真实模板到新的目录，不修改SDK）：

    cp "$SDK/examples/chinese/hello.zh" "$work/hello.zh"
    "$SDK/moraine" zh check "$work/hello.zh"
    "$SDK/moraine" zh transpile "$work/hello.zh"
    "$SDK/moraine" zh run "$work/hello.zh"

输出两行 你好，世界！ / Moraine，欢迎你 😀。中文与原生共享编译器，完全离线，不配置模型/Token。中文项目可通过 `moraine quickstart create zh-*` 初始化普通锁包项目；.zh LSP 可实时报告未保存草稿的错误（支持部分标准库中文成员补全，暂无中文跳转和格式化）。
5. 业务库：明确在 moraine.json 声明依赖，使用既有本地 .morpkg、签名仓库缓存、resolve、project lock、--locked；不要把第三方源码直接写入SDK。签名 registry 认证包来源/版本和内容，**不能**用来冒称SDK发布归档已有签名。使用者仍须独立审批 capability，安装不执行脚本。

## 官方 IDE 接入与在线安装候选
打开项目后检测实际系统/SDK版本和工具链，未安装时明示缺项，再由用户确认选版本、目录以及离线导入或联网下载。当前源码已有独立签名 SDK release index（版本、目标平台、大小、SHA-256、序号/期限、固定发布者信任锚），先验签和校验内容、隔离解包/自检、原子切换已批准版本，保留之前 SDK 以供显式回滚。正式签名分发、密钥轮换/撤销及 IDE 一键接入仍待部署。候选实际命令见 [使用手册](USER-MANUAL.md#12-rustgo-式在线安装候选)。不得绕过系统安装审批、隐式下载或启用AI。IDE中英文项目模板可选，项目锁显式固定SDK/依赖及能力；第三方包按已有签名 registry 规则管理。**这条网络一键安装链尚未公开部署，SDK本身不安装第三方工具。** 源码公开不等于签名二进制发布，不提供未验证发布链接。

0.65 中文项目可调用项目 manifest 显式声明的精确版本 .morpkg 依赖，通过既有普通锁审计；操作见 START.md。编辑后的草稿先 diagnose，不自动生成/保存/锁定；正式 run 需要和已锁 .mor 相同。
