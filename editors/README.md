# 在编辑器里写 Moraine

0.130.0 预览版支持锁定包的公开函数补全、F12 跳转和 Shift+F12 反查中文入口。可用 F2 重命名中文局部变量、参数、导入别名和文件内函数。断点需配合外部调试器使用。[查看示例和限制](../CHINESE.md)

0.110.0 起，启动语言服务后可以在 `.zh` 和 `.mor` 文件中执行“格式化文档”。编辑器把修改应用到当前缓冲区，可以撤销。中文沿用四空格缩进，忽略编辑器的制表符偏好。可按语言自行开启 `editor.formatOnSave`。

0.109.0 起，中文草稿支持 F12 跳转到同文件声明、悬停查看类型或函数签名，以及左括号和逗号触发的参数提示。支持部分 ORM 查询字段和方法提示。详见[中文前端说明](../CHINESE.md)。


0.108.0 起，中文插件支持同文件函数和作用域内变量的前缀补全、结构成员、ORM 模型和查询链补全。输入点号或执行“触发建议”查看候选。补全按原文的 UTF-16 范围替换标识符，保留光标附近的其他代码。[用商城模板体验](../CHINESE.md)


从 0.103.0 开始，中文插件对可映射的未定义变量和函数报告 E1002、E1003。遇到唯一的近似名称时，语言服务器通过 `textDocument/codeAction` 提供带文档版本的单处快速修复。启动语言服务后可在错误处按 `⌘.` 或 `Ctrl+.` 查看建议。[示例与匹配规则](../CHINESE.md)


打开 `examples/editor-demo/main.mor`：
- 在 `score.score_byte` 上跳转，会到 `score.mor` 的公开函数。
- 输入 `score.`，补全只列出公开的 `score_byte`，不会露出私有的 `increment`。
- 取消注释 `let invalid: u8 = data[0u32];`，诊断会在 `data` 上显示 `owned buffer was freed`。
- 改动其中一个导入文件，即使还没保存，诊断也会更新。服务器不执行工程。

可运行 `./moraine project run --project examples/editor-demo` 检查示例，退出码 0 表示正常。

## 连接支持 stdio LSP 的客户端

语言 ID `moraine` / `moraine-zh`，后缀 `.mor` / `.zh`。命令 `<SDK 绝对路径>/moraine`，参数 `lsp`，传输为 stdio，位置编码 UTF-16。把带 `moraine.json` 的目录设为工作区。手动运行服务器会等协议消息，不会打印操作提示。

Neovim 0.10+ 参考配置（已通过独立 stdio 客户端验证服务端协议，尚未进行 Neovim 集成验收）：

```lua
vim.filetype.add({ extension = { mor = "moraine", zh = "moraine-zh" } })
vim.api.nvim_create_autocmd("FileType", {
  pattern = { "moraine", "moraine-zh" },
  callback = function(ev)
    local file = vim.api.nvim_buf_get_name(ev.buf)
    local root = vim.fs.root(ev.buf, { "moraine.json", ".git" }) or vim.fs.dirname(file)
    vim.lsp.start({
      name = "moraine",
      cmd = { "/path/to/moraine-sdk/moraine", "lsp" },
      root_dir = root,
    }, { bufnr = ev.buf })
  end,
})
```

## VS Code 本地语言扩展（0.99.7+）

源码包含 TextMate 高亮、注释、括号与正式 stdio LSP 客户端。可安装本地 VSIX，无需 GitHub 登录、Marketplace 账号、系统权限或 AI Token。本地 VSIX 安装需要 SDK 和兼容编辑器；从源码构建还需要 Node.js 22+、npm。目标编辑器为 VS Code 1.82+。在源码 SDK 目录执行：

```sh
SDK="$(pwd -P)"
cd "$SDK/editors/vscode"
npm ci --ignore-scripts
npm test
npm run package:local -- --out /tmp/moraine-language-0.130.0.vsix
```

在 VS Code 扩展面板右上角选择“从 VSIX 安装”（Install from VSIX），选中上面文件。或使用已安装的 `code --install-extension /tmp/moraine-language-0.130.0.vsix`。安装是使用者明确触发的本机操作，不修改系统或已有其他扩展。其他兼容编辑器如支持同一扩展宿主接口，可选择安装 VSIX；尚未对其逐一验证。

在编辑器打开**一个可信本地工程目录**，命令面板依次选择 `Moraine: Select Local SDK / 选择本地 SDK`（选择 SDK 根目录）、`Moraine: Start Language Server / 启动语言服务`。打开 `.mor` / `.zh` 即可接收支持范围内的诊断。`Moraine: Stop Language Server / 停止语言服务` 断开。被拒绝的/未信任工作区仍可被动高亮；不自动启动、下载、编译、更新锁、执行项目或联网。SDK 路径只读取用户机器级设置，工程配置不能覆盖；远程/多根工作区暂不支持。

源码开发窗口可使用 `code --extensionDevelopmentPath="$SDK/editors/vscode"`（先执行锁定 npm 安装），同样要求用户主动启动语言服务。源码仓库不提交 VSIX、npm 依赖、二进制或签名，未发布 Marketplace。

补全/定义范围是当前文件声明、词法变量和导入模块的公开函数。当前不支持对包的公开接口进行跨项目重命名。每个编译入口只报首个错；多个入口按文件合并。服务器同步处理请求，可取消尚未执行的请求，不抢占正在进行的检查。

0.71: optional .zh TextMate grammar/language configuration now covers the actual borrow/result/append syntax. At 0.71 Chinese used only zh check/diagnose/map. No extension is installed by the SDK.

0.99.6: `.zh` 同一个 stdio LSP 支持未保存源码的语法、类型和锁定依赖/能力诊断，定位回原中文 UTF-16 范围，关闭文档清除诊断。项目须在编辑器工作区之内；单文件无 manifest 时用独立中文模式。不会运行程序、安装包、读私有配置或重写 `.mor`/锁。VS Code 0.99.7+ 本地扩展同样不自动启动 LSP，须从命令面板显式选择并启动本地 SDK。

0.99.8：增加 `模块` / `公开` 高亮，中文模块作者缓冲也实时诊断；普通包的最终锁定与权限仍由 project check 负责。

0.99.9：增加 可变 / 字节串 / 切片 高亮，标准库的类型、能力及锁定检查继续由原生编译器诊断。

0.100.0：增加 追加文本 语法高亮。实际 VS Code 语言服务与 TRAE VSIX 安装验收范围详见验证记录。
