# 安装与官方扩展规划（0.100.0）

[GitHub source installation, extension export and project quickstart / GitHub 安装与实用开发](GETTING-STARTED.md)

## 目前真实可用：离线 SDK
Moraine SDK 是源码工具链预览，Apache-2.0 项目，现已公开 GitHub 源码并验证匿名 HTTPS 克隆；尚无签名网络一键安装服务或官方 IDE 商店扩展；可选本地 VSIX 源码包已提供（需按 [编辑器接入](editors/README.md) 打包安装）。SDK 不包含 Python、LLVM/Clang、C工具链。预览支持目标为 Python 3.11/3.12（实际组合见 VALIDATION.md，3.9/3.10 未执行验证）；macOS Intel 实测用 Python 3.11 与 Xcode Command Line Tools 提供的 clang；Linux x86_64 使用现有 Clang，或已配置的 LLVM 库和 C 编译器（已有可信 LLVM dynamic library 的 Linux 用户需明确设置 MORAINE_LLVM_LIBRARY 为该库的绝对路径，例如已验证云环境 /lib/x86_64-linux-gnu/libLLVM.so.19.1；各机器路径不同，不自动安装或猜测。doctor 可能显示 present_unverified，此时参考真实本地 starter 能否编译运行；并不代表已验证或自动安装）。Apple Silicon 有历史 CI 验收；当前提交以 GitHub Actions 为准，Windows 未验证。QEMU 只为内核例程，普通 CLI 不需要；OpenSSL仅可信registry操作需要。
1. 获取已受信来源提供的指定版本归档和独立核验的外部 SHA-256；本预览归档不是数字签名。对照外部 SHA 后，已有可信SDK可用 release verify 验证归档成员/安全路径/每项内容，不等同发布者验证。不要从未知来源执行SDK。
2. 把已核验归档解包到新空目录（不覆盖旧SDK、不修改全局环境）。例如：

    ARCHIVE=/absolute/path/moraine-0.100.0-sdk.tar.gz
    shasum -a 256 "$ARCHIVE"  # Linux 可用 sha256sum
    install_dir="$(mktemp -d)"
    tar -xzf "$ARCHIVE" -C "$install_dir"
    SDK="$install_dir/moraine-0.100.0"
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

输出两行 你好，世界！ / Moraine，欢迎你 😀。中文与原生共享编译器，完全离线，不配置模型/Token。中文项目可通过 `moraine quickstart create zh-*` 初始化普通锁包项目；.zh LSP 可实时报告未保存草稿的错误（不含中文补全、跳转和格式化）。
5. 业务库：明确在 moraine.json 声明依赖，使用既有本地 .morpkg、签名仓库缓存、resolve、project lock、--locked；不要把第三方源码直接写入SDK。签名 registry 认证包来源/版本和内容，**不能**用来冒称SDK发布归档已有签名。使用者仍须独立审批 capability，安装不执行脚本。

## 计划：官方IDE扩展与安全一键安装
打开项目后检测实际系统/SDK版本和工具链，未安装时明示缺项，再由用户确认选版本、目录以及离线导入或联网下载。未来需要独立签名 release index（版本、目标平台、大小、SHA-256、序号/期限、发布者信任锚和轮换撤销），先验签和校验内容、隔离解包/自检、原子切换已批准版本，失败保留之前SDK。不得绕过系统安装审批、隐式下载或启用AI。IDE中英文项目模板可选，项目锁显式固定SDK/依赖及能力；第三方包按已有签名 registry 规则管理。**这条网络一键安装链尚未公开部署，SDK本身不安装第三方工具。** 源码公开不等于签名二进制发布，不提供未验证发布链接。

0.65 中文项目可调用项目 manifest 显式声明的精确版本 .morpkg 依赖，通过既有普通锁审计；操作见 START.md。编辑后的草稿先 diagnose，不自动生成/保存/锁定；正式 run 需要和已锁 .mor 相同。
