# 普通源码包接口/兼容性验证

三个独立纯/最小 hosted 软件包版本与一个 native consumer，不依赖用户数据、模型、GUI或网络。用户从SDK根运行：

    SDK="$(pwd -P)"
    work="$(mktemp -d)"
    for pair in baseline:old compatible:new breaking:bad; do
        dir="${pair%:*}"
        name="${pair#*:}"
        "$SDK/moraine" package pack --project "$SDK/examples/package-interface/$dir" -o "$work/$name.morpkg"
    done
    "$SDK/moraine" package interface "$work/old.morpkg"
    "$SDK/moraine" package compare "$work/old.morpkg" "$work/new.morpkg"
    "$SDK/moraine" package compare "$work/old.morpkg" "$work/bad.morpkg"

前两个命令输出信息/compatible-additions（退出0）。第三个输出 breaking（退出3，不是工具故障）：旧签名改变、整数泛型实例删除、枚举新增变体使原穷尽匹配不再完整、实际及声明权限扩大。所有这些来自真实编译器和归档，不是手造API表。实现/声明顺序/参数名称变化不改变接口指纹；该示例的兼容版本还会新增函数并扩泛型域，所以其接口摘要变化。

实际运行旧 consumer（复制到新目录，保持SDK源不动）：

    cp -R "$SDK/examples/package-interface/consumer" "$work/old-consumer"
    "$SDK/moraine" package install --project "$work/old-consumer" --alias measure "$work/old.morpkg"
    "$SDK/moraine" project lock --project "$work/old-consumer"
    "$SDK/moraine" project run --project "$work/old-consumer" --locked

输出 bytes=3; accepted=42。兼容升级另复制一个全新 consumer，将其 manifest 的 measure 依赖精确版本改成 1.1.0 后显式 install 新归档、project lock、run --locked；相同 consumer 源得到相同结果。旧工程及锁未修改。2.0.0 原源码实际编译拒绝；依赖声明的权限也不能替根项目授权。

如有传递依赖，重复提供 --dependency / --old-dependency / --new-dependency 对应确切依赖归档，按既有内容 pin 检查。命令只比较普通源码接口；不执行源、不链接、不安装、无网络，不能保证实际行为、二进制ABI或可信发布签名。
