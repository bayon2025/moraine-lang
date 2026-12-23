# 可选 IDE 接入约定（0.24 预览）

现在只提供接口和可执行验证，不安装任何编辑器扩展，也不修改已有 IDE。适配器应保存用户明确选择的 **SDK 绝对目录**，调用目录下的 `moraine`，不要用工作区或随便找到的同名程序覆盖。首次接入显示 `moraine --version` 和 `moraine doctor --json` 的结果；不要用医生检查替代实际构建。

## 语言服务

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
| 编译 | `project build --locked --project PROJECT` |
| 运行 / 测试 | `project run --locked --project PROJECT` 或 `project test --locked --project PROJECT` |
| 只检查格式 | `fmt --check FILE`，退出 1 表示需格式化或输入无效，阅读 stderr 区分。 |
| 修改格式 | `fmt FILE`，须用户要求；编辑器应处理未保存缓冲，不要和外部写盘竞态。 |
| 创建项目 / 刷新锁 | `project init --template starter --project PROJECT` / `project lock --project PROJECT`，都写文件，作为显式动作。 |

不要在打开项目时自动运行程序、执行测试、更新锁、下载工具或安装插件。LSP 只做源码分析，不代替用户授予的运行权限。构建错误应保留工具原始文件路径和行列；预览版 CLI 的人类可读文案并非固定机器协议，只有文档化 JSON 报告和 JSON-RPC 才适合自动解析。
