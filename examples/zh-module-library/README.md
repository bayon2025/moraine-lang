# 用中文编写独立普通软件包 / Chinese-authored library

这不是 IDE 插件，也不需要额外编译器。`模块` 声明独立纯逻辑库，不包含 `主`；`公开 函数` 导出确定性中文名称，普通 `函数` 保持私有。包经过普通 `.morpkg` 审计、版本和锁管理，跨工程可以正常导入。当前模块仅独立逻辑，可使用允许的纯标准库（0.99.9），不能导入其他普通包、宿主输出或参数；原有中文应用仍使用显式 `主` 与固定依赖。

在 SDK 根目录执行（目标均是新目录）：

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" project init --template library --name pricing --project "$work/pricing"
cp "$SDK/examples/zh-module-library/lib.zh" "$work/pricing/lib.zh"
"$SDK/moraine" zh check "$work/pricing/lib.zh"
"$SDK/moraine" zh transpile "$work/pricing/lib.zh" > "$work/pricing/lib.mor.new"
# 审阅生成的普通模块，再明确替换初始化的示例 lib.mor。
mv "$work/pricing/lib.mor.new" "$work/pricing/lib.mor"
"$SDK/moraine" project lock --project "$work/pricing"
"$SDK/moraine" package pack --project "$work/pricing" -o "$work/pricing.morpkg"
"$SDK/moraine" package verify "$work/pricing.morpkg"
```

创建另一个独立应用工程并声明精确版本（两个工程之间无需共享源文件）：

```sh
"$SDK/moraine" project init --template app --name client --project "$work/client"
cp "$SDK/examples/zh-module-library/main.zh" "$work/client/main.zh"
cat > "$work/client/moraine.json" <<'JSON'
{"version":1,"name":"client","entry":"main.mor","capabilities":["stdout","stderr"],"dependencies":{"pricing":{"path":"vendor/pricing","version":"0.1.0"}}}
JSON
"$SDK/moraine" package install --project "$work/client" --alias pricing "$work/pricing.morpkg"
"$SDK/moraine" zh lower --project "$work/client" "$work/client/main.zh" > "$work/client/main.mor.new"
mv "$work/client/main.mor.new" "$work/client/main.mor"
"$SDK/moraine" project lock --project "$work/client"
"$SDK/moraine" zh run --project "$work/client" --locked "$work/client/main.zh"
```

实际输出 `42`。`定价.小计(...)` 会被编译器拒绝：私有的实现不作为包 API。现有原生 ASCII 公开函数调用不改变。新中文公开函数名至少含一个汉字，包中的原生符号是 `zh_` + 中文标识符 UTF-8 十六进制，例如 `合计` 对应 `zh_e59088e8aea1`；不要求调用方记住编码，不是 C ABI。模块的 `.zh` 源由作者维护，普通包携带审核后的 `.mor` 及 manifest。IDE 在模块作者工程内提供未保存单文件诊断，不生成源码、不触碰锁；普通 lock/check 仍对最终包能力与源码负责。
