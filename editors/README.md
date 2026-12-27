# 在编辑器里写 Moraine

打开 `examples/editor-demo/main.mor`：
- 在 `score.score_byte` 上跳转，会到 `score.mor` 的公开函数。
- 输入 `score.`，补全只列出公开的 `score_byte`，不会露出私有的 `increment`。
- 取消注释 `let invalid: u8 = data[0u32];`，诊断会在 `data` 上显示 `owned buffer was freed`。
- 改动其中一个导入文件，即使还没保存，诊断也会更新。服务器不执行工程。

可运行 `./moraine project run --project examples/editor-demo` 检查示例，退出码 0 表示正常。

## 连接支持 stdio LSP 的客户端

语言 ID `moraine`，后缀 `.mor`。命令 `<SDK 绝对路径>/moraine`，参数 `lsp`，传输为 stdio，位置编码 UTF-16。把带 `moraine.json` 的目录设为工作区。手动运行服务器会等协议消息，不会打印操作提示。

Neovim 0.10+ 的参考配置（本机没有打开 Neovim 或其它 IDE 验证；实际服务器已用真 stdio 客户端跑过）：

```lua
vim.filetype.add({ extension = { mor = "moraine" } })
vim.api.nvim_create_autocmd("FileType", {
  pattern = "moraine",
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

## VS Code 高亮

`editors/vscode/` 是无需依赖的 TextMate 语言包，包含高亮、注释、括号和自动闭合。已启用 VS Code 的 `code` 命令时，可自行通过 `--extensionDevelopmentPath=$SDK/editors/vscode` 在开发窗口加载。静态语言包**只负责高亮，不会连接 LSP**；语义能力需由支持 stdio 的客户端启动前面的命令。本次没有安装扩展、弹出 GUI 或运行 VS Code 的分词引擎。

补全/定义范围是当前文件声明、词法变量和导入模块的公开函数。未实现结构体类型驱动的字段补全、重命名、引用查询、格式化。每个编译入口只报首个错；多个入口按文件合并。服务器同步处理请求，可取消尚未执行的请求，不抢占正在进行的检查。

0.71: optional .zh TextMate grammar/language configuration now covers the actual borrow/result/append syntax. Native .mor LSP and formatter remain the actual supported protocol; Chinese uses zh check/diagnose/map. No extension is installed by the SDK.
