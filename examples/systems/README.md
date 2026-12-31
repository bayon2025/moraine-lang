# Moraine 通用编程示例

在仓库根目录运行。示例使用独立的临时目录，正式 SDK 和本地开发版请用 `moraine --version` 区分。

## 目录内复制、移动与建目录

0.164.0 在已有的 `std:fs` 遍历接口上新增三个操作。参数为目录句柄和命令行文件名下标。仅允许单层名称。复制普通文件最多 1 MiB，沿用原子发布机制。移动使用同目录排他重命名，不覆盖目标。目录应由调用者控制，不支持不可信并发改名。每步独立提交，后续失败不会撤销已完成的步骤。工程声明 args、fs.directory、file.read、file.write。

```sh
work=$(mktemp -d)
./moraine build examples/systems/files.mor -o "$work/files"
echo hello > "$work/src"
"$work/files" "$work" src tmp dst output
cat "$work/dst"
```
