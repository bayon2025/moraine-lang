# 安装与官方扩展（0.225.0）

**第一次开发后端？** 直接阅读[从零开发后端 API](BACKEND-TUTORIAL.md)：安装、中文接口、MySQL 模型、登录、分页、事务和本机 HTTPS。

[GitHub source installation, extension export and project quickstart / GitHub 安装与实用开发](GETTING-STARTED.md) · [完整使用手册](USER-MANUAL.md)

正常开发和 IDE 接入请使用 SDK 中的 `moraine` 启动器；0.126.0 起官方入口与 SDK 自己的 Python 子进程不读取或写入 SDK 字节码缓存，不加载外部 Python 环境路径。[启动器及完整性范围](USER-MANUAL.md#1-安装工具链)。

## Intel Mac 独立安装（推荐，macOS 13+）

签名开发者预览：Intel Mac x86_64，无需自行安装 Python、Clang、OpenSSL，也无需 Git Clone 或登录。使用系统终端、curl、tar 与 SHA-256。独立工具链约 74 MB，包含 Python 3.12.16、Zig 0.13.0、OpenSSL 3.5.10 LTS，Apple Silicon 与 Linux 独立包尚未发布。当前 CLI 包有发行者签名，未做 Apple Developer ID 公证；使用终端安装，不关闭系统安全机制。

~~~sh
(set -o pipefail && curl -qfsS https://bayon2025.github.io/moraine-lang/install-intel.sh | sh) && export PATH="$HOME/.local/share/moraine/portable/current/bin:$PATH"
~~~

按[从零开发指南](https://bayon2025.github.io/moraine-lang/portable.html)依次进行中文项目、签名扩展和实际 Web API。需要手动核验时，下载脚本并比对可信渠道的 SHA-256：

- 原签名独立安装脚本（不配置 PATH）：`ac2d73fdf617f135791a3fca130af7a9d1ec512681a44127d5f0187d8f3ab501`
- 便携归档：`4a24f6966f98f86bda7d67f92fc32b33be97b8d7622ed9a84c8d97b2ac08b061`
- [依赖来源和许可](https://bayon2025.github.io/moraine-lang/portable-intel-provenance.json)

安装到用户独立目录，不改变系统工具。上述新版安装入口仅追加带标记的 zsh PATH 配置（~/.zprofile 和 ~/.zshrc），已有 SDK 直接校验并复用；新终端可直接运行 `moraine --version`。Bash 本次终端已设置 PATH，如需永久设置可自行把 `export PATH="$HOME/.local/share/moraine/portable/current/bin:$PATH"` 加入 Bash 启动文件。旧版签名安装器（install-portable-intel.sh）仍保留且不编辑 shell 配置。新入口 SHA-256：`0e1d43b42dffa19fa7ded310199bd6e903212bc0538eadf35f2da9072a012541`。终端固定指向 portable/current/bin，SDK 更新在其 managed/current 内完成，不必改 PATH；工坊仍验证自身兼容版本，若升级到未适配版本须同步升级工坊。工具链上面的 SDK 可通过 `moraine upgrade --online` 更新，已安装旧版时可回退。MySQL、Nginx 是后台示例的额外服务依赖，不属于语言核心工具链。

新版入口使用独立的 0.225.0 目录，保留原有 0.161.0、0.162.0、0.163.0、0.195.0、0.197.0、0.198.0、0.200.0、0.202.0、0.210.0、0.215.0 和 0.220.0 目录和旧版 install.pyz。新版底层脚本 `install-portable-0.225.0.sh` 复用已签名的 0.161.0 工具链归档，另行验签安装新版 SDK。

## 网络安装

0.225.0 的安装器在同源下载时复用 HTTPS 连接。单次套接字操作超过 12 秒会换新连接重试该文件一次。官方 SDK 与官方扩展仓库的下载阶段各最多 180 秒，其他来源各最多 60 秒。阶段超时后停止。官方站点在一次解析中校验全部 IPv4 地址。若结果中包含已知的官方地址，会优先使用它；重试时可切换到同批校验过的另一地址，仍按原域名验证证书。外层 curl 下载脚本和便携工具链归档仍按各自的时限执行。证书、签名或摘要错误请先核对下载来源，不要跳过校验。

在 Bash 或 Zsh 中运行以下一行。它会执行官方 HTTPS 站点脚本，校验安装器、SDK 和扩展，并设置当前终端的 PATH。从 0.220.0 或更早的网络版升级时也请重新运行这一行。新版清单增加了泛型容器和错误传播示例，请使用新版安装器核验。安装后运行 `moraine versions --verify`，确认当前版本为 0.225.0。

~~~sh
(set -o pipefail && curl -qfsS https://bayon2025.github.io/moraine-lang/install.sh | sh) && export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
~~~

打开 [Web 手册](https://bayon2025.github.io/moraine-lang/web.html) 创建第一个接口。需要独立检查安装器来源时，使用下方固定摘要的 0.225.0 命令。

[GitHub Pages 安装页](https://bayon2025.github.io/moraine-lang/) · [签名站点文件](https://github.com/bayon2025/moraine-lang/tree/gh-pages)

目标平台为 Intel Mac、Apple Silicon 和 Linux x86_64。请先确认 `python3` 为 3.11 或 3.12，且 PATH 中有 Clang、curl、支持 Ed25519 的 OpenSSL 3。安装前核对本版本可信来源中的安装器摘要。若站点尚未启用、校验失败或索引已过期，请停止并检查最新发行说明。

~~~sh
(
  d=$(mktemp -d) || exit 1
  trap 'rm -rf "$d"' EXIT
  cd "$d" || exit 1
  curl -q -fsS --proto '=https' --max-time 90 https://bayon2025.github.io/moraine-lang/install-0.225.0.pyz -o install.pyz &&
  python3 -I -S -c 'import hashlib,sys; sys.exit(hashlib.sha256(open("install.pyz","rb").read()).hexdigest() != "0e37ec0583300faf2e57dba862ef56b2a6de81db7d5b70ec283ae03b5e55f7e9")' &&
  python3 -E -s -S -B -X pycache_prefix=/dev/null install.pyz
) && export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
~~~

使用合成 DNS 的网络中，若官方站点的所有 IPv4 解析结果都属于 `198.18.0.0/15`，安装器会连接预设的 GitHub Pages 公网地址 `185.199.108.153`，仍按原域名验证 TLS，继续核对两套签名。手动指定来源和其他站点没有此行为。

**本节是源码 SDK 渠道**：需要系统已有的 Python、Clang 和 OpenSSL。上一节 Intel Mac 独立工具链不要求用户自行安装三项；其他平台独立发行仍待核验。

安装器只含引导程序、已固定的公钥与来源。SDK 核心和中文前端分别下载，签名 SDK 索引与完整文件清单同时约束前端。随后验证扩展仓库，实际编译和运行中文样例，通过后切换 `current`。命令只为本次终端设置 PATH，新终端可再运行下列第一行。

~~~sh
export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
moraine versions --verify
moraine frontend list
moraine new hello --zh
cd hello
moraine run
moraine search
moraine add web
moraine add orm
moraine list
~~~

首次安装同步完整的签名包快照。以后用 `moraine registry sync` 刷新，或用 `moraine search --online`、`moraine add web --online` 在本次操作前刷新。默认使用上次验证的有效缓存，网络或校验失败不会静默切换来源。已锁定项目可离线运行。需要更新 SDK 时先执行 `moraine upgrade --online --dry-run`，确认后执行 `moraine upgrade --online`。新版若改变 SDK 清单或安装协议，请用新版经核验的安装器。

`orm` 是由示例模型生成的包，实际业务用 `moraine orm generate` 生成自己的模型。MySQL 驱动是 `std:mysql`，`mysqlrecords` 是业务示例包。中文前端与 SDK 配套升级，普通包不能安装可执行前端。内置模板可能已经带本地依赖，不会自动迁移为签名仓库来源。显式选择内置示例可用 `--bundled`，不要在同一项目中混用来源。

可选的 [VS Code 扩展](https://bayon2025.github.io/moraine-lang/moraine-language-0.225.0.vsix) 由 SDK 密钥另行签名，使用同目录的 `.sig` 和已独立核对的 `sdk.pem` 验证后手动安装。详见[编辑器说明](editors/README.md)。

~~~sh
openssl pkeyutl -verify -pubin -inkey sdk.pem -rawin -in moraine-language-0.225.0.vsix -sigfile moraine-language-0.225.0.vsix.sig
~~~

SDK 与扩展仓库的 Ed25519 公钥指纹取 SPKI DER 的 SHA-256。请通过独立可信渠道核对。

- SDK `6bc91c2a0a6e3f4fad95b88240bb59997509e26e2b07f4315b21cea31cd83de5`
- 扩展仓库 `38c55cc82560d1f7a1c6612b98ddcc821c0cda6d88ba959da77e63190d9e0100`

## 多版本安装与切换

**网络安装回退后如何切回新版**。从 0.225.0 回退到 0.195.0 后，旧管理器无法识别新版清单，直接执行 `moraine use 0.225.0` 会报 `invalid installed manifest`。若新版仍在默认签名安装目录中，请用新版管理器切换并复核。

~~~sh
"$HOME/.local/share/moraine/sdk/versions/0.225.0/moraine" use 0.225.0
moraine versions --verify
~~~

自定义目录请将上面的 `$HOME/.local/share/moraine/sdk` 换成原管理目录。离线受管理安装默认使用 `$HOME/.local/share/moraine/offline`。Intel Mac 独立工具链请参阅[便携版说明](https://bayon2025.github.io/moraine-lang/portable.html)。

从 0.114.0 升到 0.225.0 时，新增后台模板与 HTTPS 部署文件；从 0.121.0 升级也新增 HTTPS 部署文件，从 0.122.0 升级新增 Linux 严格验收入口，这些旧版管理器的文件清单不包含新路径。0.124.0 升到 0.125.0 新增后端教程和验收入口；0.125.0 升到 0.126.0 未增加清单路径；0.126.0 升到 0.127.0 新增两个后端实验及验收路径；0.128.0 新增持续负载实验工具（0.130.0 增加网络安装、验收及站点模板），旧管理器需新版安装器。若旧版管理器无法核验，请用核验过的新版安装器执行 `python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.225.0-install.pyz --managed`，指定原受管理目录。回退后需要重新选择新版时，用该目录下 `versions/0.225.0/moraine use 0.225.0`。


SDK 0.107.0 起，macOS 和 Linux 可使用受管理目录。需要 Python 3.11/3.12 和可用的原生编译工具链。请先对照独立可信渠道核验安装包的 SHA-256。安装器不会编辑 shell 配置。

~~~sh
python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.225.0-install.pyz --managed
export PATH="$HOME/.local/share/moraine/offline/current:$PATH"
moraine versions
moraine --version
~~~

可用 `--managed /绝对路径/管理目录` 选择目录，使用安装器打印的 PATH。始终让 PATH 指向 current。升级可再次运行已核验的新版安装器，或使用本地 SDK 源码归档。以下命令中的 ARCHIVE 和 SHA256 分别是可信归档路径和独立核验的 64 位十六进制摘要。

~~~sh
moraine upgrade --archive "$ARCHIVE" --sha256 "$SHA256"
moraine versions
moraine use 0.225.0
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
moraine uninstall 0.225.0 --dry-run
moraine uninstall 0.225.0
~~~

卸载拒绝当前版本、未登记的目录、内容被修改或夹带其他文件的版本。请将项目放在 SDK 外。移除后保留版本摘要记录，同版本只能重装相同归档。每个管理目录最多记录 32 个已观察版本。安装器或工具链的文件清单变化时，需使用兼容的管理器。

以上命令可以加 `--root DIR` 指定受管理目录。从受管理版本运行时自动识别所在目录。源码或独立安装的命令默认查找签名安装目录 `~/.local/share/moraine/sdk`，如需管理离线版本请显式指定 `--root "$HOME/.local/share/moraine/offline"`。旧版 SDK 缺少管理命令时，可以用已核验的新版 `python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-bootstrap.pyz use 0.225.0 --root DIR` 切回。独立安装和 `--prefix` 不会被自动接管。

签名安装与离线安装使用不同的管理目录。未配置站点时，手动签名升级需要明确指定 `--url`、`--version`、`--public-key`、`--fingerprint`，详见[使用手册](USER-MANUAL.md)。源码版与离线安装不自动绑定网络渠道。

## 单文件离线安装（macOS / Linux 预览）

拿到可信来源的 `moraine-0.225.0-install.pyz` 后，先用独立获得的 SHA-256 核对文件。
安装器包含源码 SDK、标准库和中文插件。需要 Python 3.11/3.12 和可用的 Clang 或已配置的 LLVM 工具链。
在安装包所在目录执行，项目请建在 SDK 目录外。

~~~sh
python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.225.0-install.pyz
export PATH="$HOME/.local/share/moraine/0.225.0:$PATH"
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
安装器不会编辑 shell 配置。版本可装在不同目录，以 PATH 选择。离线安装器没有联网更新。网络安装见上文。
维护者可在仓库运行 `./moraine release installer -o moraine-0.225.0-install.pyz` 生成安装包与摘要。

## 离线 SDK 归档
Moraine SDK 是源码工具链预览，Apache-2.0 项目，现已公开 GitHub 源码并验证匿名 HTTPS 克隆；网络安装见上文，尚未发布到 IDE 商店；可选本地 VSIX 源码包已提供（需按 [编辑器接入](editors/README.md) 打包安装）。SDK 不包含 Python、LLVM/Clang、C工具链。预览支持目标为 Python 3.11/3.12（实际组合见 VALIDATION.md，3.9/3.10 未执行验证）；macOS Intel 实测用 Python 3.11 与 Xcode Command Line Tools 提供的 clang；Linux x86_64 使用现有 Clang，或已配置的 LLVM 库和 C 编译器（已有可信 LLVM dynamic library 的 Linux 用户需明确设置 MORAINE_LLVM_LIBRARY 为该库的绝对路径，例如已验证云环境 /lib/x86_64-linux-gnu/libLLVM.so.19.1；各机器路径不同，不自动安装或猜测。doctor 可能显示 present_unverified，此时参考真实本地 starter 能否编译运行；并不代表已验证或自动安装）。Apple Silicon 有历史 CI 验收；当前提交以 GitHub Actions 为准，Windows 未验证。QEMU 只为内核例程，普通 CLI 不需要；OpenSSL仅可信registry操作需要。
1. 获取已受信来源提供的指定版本归档和独立核验的外部 SHA-256；本预览归档不是数字签名。对照外部 SHA 后，已有可信SDK可用 release verify 验证归档成员/安全路径/每项内容，不等同发布者验证。不要从未知来源执行SDK。
2. 把已核验归档解包到新空目录（不覆盖旧SDK、不修改全局环境）。例如：

    ARCHIVE=/absolute/path/moraine-0.225.0-sdk.tar.gz
    shasum -a 256 "$ARCHIVE"  # Linux 可用 sha256sum
    install_dir="$(mktemp -d)"
    tar -xzf "$ARCHIVE" -C "$install_dir"
    SDK="$install_dir/moraine-0.225.0"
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
打开项目后检测实际系统/SDK版本和工具链，未安装时明示缺项，再由用户确认选版本、目录以及离线导入或联网下载。当前源码已有独立签名 SDK release index（版本、目标平台、大小、SHA-256、序号/期限、固定发布者信任锚），先验签和校验内容、隔离解包/自检、原子切换已批准版本，保留之前 SDK 以供显式回滚。签名分发已上线；密钥轮换/撤销及 IDE 一键接入仍需完善。候选实际命令见 [使用手册](USER-MANUAL.md#12-rustgo-式在线安装候选)。不得绕过系统安装审批、隐式下载或启用AI。IDE中英文项目模板可选，项目锁显式固定SDK/依赖及能力；第三方包按已有签名 registry 规则管理。**现有网络安装已公开；源码 SDK 不安装外部工具，Intel Mac 独立工具链为另一条渠道。** 源码公开不等于签名二进制发布，不提供未验证发布链接。

0.65 中文项目可调用项目 manifest 显式声明的精确版本 .morpkg 依赖，通过既有普通锁审计；操作见 START.md。编辑后的草稿先 diagnose，不自动生成/保存/锁定；正式 run 需要和已锁 .mor 相同。

## 独立工具链试用

0.225.0 Intel Mac 公开便携预览已发布，请优先使用本文首节；以下 0.152.0 为历史本地验证，未公开分发。

0.152.0 仅供本机测试，适用于 Intel Mac，目标为 macOS 13。以下命令在保存本地归档与校验文件的目录运行。使用新目录解压，避免覆盖已有文件。

```sh
archive=moraine-0.152.0-darwin-x86_64-portable.tar.gz
shasum -a 256 -c "$archive.sha256" && mkdir preview && tar -xzf "$archive" -C preview
export PATH="$PWD/preview/moraine-0.152.0/bin:$PATH"
moraine --version
moraine new api --template zh-web --port 18758
moraine project build --project api --locked
./api/.moraine/server
```

在另一终端执行 `curl http://127.0.0.1:18758/health`。用 Ctrl+C 停止服务。关闭原终端即可恢复原 PATH。保留整个解压目录，使用顶层 bin/moraine。内部 sdk/moraine 是源码入口。此包不接入在线升级，系统工具诊断可能不认可包内工具，请以实际编译为准。MySQL 和 Nginx 仍需另备。

维护者可在源码仓库执行下列命令。输入目录需来自可信、干净的独立 CPython 3.12、ziglang 0.13.0 和 OpenSSL 3 安装。打包机需 Apple 开发工具。脚本会先解压验收，输出目录不可有同名包。

```sh
python3.12 -B tools/portable_macos.py --python-root "$PYTHON_ROOT" --zig-root "$ZIG_ROOT" --openssl-root "$OPENSSL_ROOT" -o dist/moraine-0.152.0-darwin-x86_64-portable.tar.gz
```

包内包含 Python、Zig 和 OpenSSL 许可文本。摘要用于检查文件一致性。尚待第三方依赖许可核对、发行签名及公证，请勿再分发。

## 独立引导环境（本地候选）

在可信分发端将对应平台归档与签名站点的 install.pyz 并列放置。单独取得受信脚本和两个 SHA-256，再执行。需要 sh、curl、tar 和 sha256sum 或 shasum。每个工具链版本首次安装一次。

~~~sh
sh tools/portable.sh "$SITE" "$TOOL_VERSION" "$TOOL_SHA256" "$INSTALLER_SHA256"
export PATH="$HOME/.local/share/moraine/portable/$TOOL_VERSION/sdk/bin:$PATH"
moraine versions --verify
moraine upgrade --online
moraine rollback
~~~

工具链由外部固定摘要认证，SDK 与扩展另验签。回退要求同一环境已有旧版。三个原生构建目标沿用上方工具，Linux 需静态 OpenSSL、独立 Python 和 readelf。手动 CI 的 portable 选项需要预置三套工具目录的专用 runner。Intel Mac 0.225.0 公开独立预览见本文首节；其他平台尚未公开独立包。
