# 通用文本处理：两个普通包与中文调用

此例没有领域界面或外部服务。textcheck、textmeasure 是各自独立的纯包，按精确版本安装、锁定；中文程序追加真实参数到拥有文本，处理类型化错误，向普通函数和两个包重借用，并返回 Unicode scalar 个数（非 grapheme）。用户输入最多256 UTF-8字节，拒绝空/非法/控制字符，原始字节不归一化。没有文件、网络、模型权限；argv 在同用户进程中短暂可见，勿传秘密。

从 SDK 根，在临时新工程中执行：

    SDK="$(pwd -P)"
    work="$(mktemp -d)"
    work="$(cd "$work" && pwd -P)"
    cp -R "$SDK/examples/zh-text-input/." "$work"
    "$SDK/moraine" zh lower --project "$work/app" "$work/app/main.zh" > "$work/app/main.mor"
    for name in textcheck textmeasure; do
        "$SDK/moraine" package pack --project "$work/$name" -o "$work/$name.morpkg"
        "$SDK/moraine" package install --project "$work/app" --alias "$name" "$work/$name.morpkg"
    done
    "$SDK/moraine" project lock --project "$work/app"
    "$SDK/moraine" zh run --project "$work/app" --locked "$work/app/main.zh" --arg '你好😀é👩‍💻'

输出两行，第一行原文，第二行 8。省略输入返回2、空字符串返回4、包含换行等控制字符返回6。所有输入失败都不修改旧文本（示例初始为空），错误由实际类型化分支处理；保留旧锁及源码。CLI本身限制超过256字节，不进入程序；直接原生 read_text_arg 对超长返回类型化2。

这不是拥有型 Result 或通用字符串FFI：成功与失败均为标量payload，borrow 文本降级为只读 borrow [u8]，native包对任意字节仍需验证。包内不依赖用户项目、外网或第三方资源。
