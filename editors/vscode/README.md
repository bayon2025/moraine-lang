# Moraine Language / 中文编程

Local preview extension for the open-source Moraine SDK; supports `.mor` and `.zh` highlighting, bracket and comment editing. The extension starts **no SDK automatically**. Connect explicitly from a single, trusted local macOS/Linux project folder:

1. Command Palette → **Moraine: Select Local SDK / 选择本地 SDK**, choose the root of a trusted SDK (0.99.6 or newer).
2. **Moraine: Start Language Server / 启动语言服务**.
3. Open `.mor` or `.zh`. Native `.mor` supports source diagnostics, completion, hover and definition for the supported subset; `.zh` supports live syntax and type diagnostics including locked package checks, plus Chinese member completion for standard modules with a frontend dictionary, with navigation, hover and formatting on SDK 0.163.0. Use F12 for locked package exports, Shift+F12 for references and F2 for Chinese local renames. Debugging needs an external debugger and a build with `moraine project build --locked --debug-frontend zh`. Edits stay in memory until you save. No build, run, package install, network request or lock update is triggered.
4. **Moraine: Stop Language Server / 停止语言服务** disconnects. A change of workspace folders also disconnects. No automatic crash restart.

The SDK path is a user/machine setting; workspace settings cannot choose an executable. Untrusted, remote, virtual and multi-root workspaces cannot launch the SDK. This is a developer preview, not an official Marketplace listing. The extension does not install Python, Clang or the SDK. [Repository](https://github.com/bayon2025/moraine-lang) and [getting started](https://github.com/bayon2025/moraine-lang/blob/main/GETTING-STARTED.md).

0.99.8 highlights module declarations and public functions; Chinese module author drafts use the same diagnostics.

0.99.9 highlights explicit mutable borrow, fixed byte string and slice expressions.
