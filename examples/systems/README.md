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

## 环境变量、子进程和输出管道

0.165.0 运行 `./moraine build examples/systems/process.mor -o "$work/proc"`，然后 `FLAG=yes "$work/proc" FLAG /bin/echo 你好`。std:cli.env_byte 读取参数指定的环境变量，256 表示结尾，257 表示缺失。capture 从指定参数开始执行绝对路径及其参数，不解释 shell，不传环境变量，丢弃标准错误，关闭子进程输入。output_byte 读取最近一次捕获的标准输出。限单线程 CLI、64 KiB、1 至 60000 毫秒。返回退出码，执行失败 127，超时 -2，超量 -3，仅回收直接子进程。需要 args、env.read、process.spawn，子进程可使用当前用户权限，勿执行不可信参数。

## 整数集合和映射游标

0.166.0 示例 `./moraine build examples/systems/collections.mor -o "$work/keys" && "$work/keys"`。在 map_u32_u32 上用 set_insert 去重，不覆盖已有值。map_next 从 0 开始，返回 0 时结束，map_key 复制当前键到结果值。顺序未定义，修改映射后必须重新遍历。示例先收集到 vec_u32，随后可以独立修改列表。文本映射暂不支持此游标。

## 泛型的静态接口约束

0.167.0 示例 `./moraine build examples/systems/traits.mor -o "$work/traits" && "$work/traits"`。trait 在使用前声明，包含一个接受 Self 的方法及完整数值类型实现列表，返回数值、bool 或 Self。实现必须是同模块签名匹配的函数。编译器逐一特化并把 T.accept 降为直接调用。尚无动态分派、关联类型或跨包追加实现。

## 可选标量与错误传播

0.168.0 示例 `./moraine build examples/systems/options.mor -o "$work/options" && "$work/options"`。option<T> 是 outcome<T,u8> 的简写，共用 ok、err 匹配分支。some::<u32>(0u32) 表示存在且值为零，none::<u32>() 使用错误码 1。try 可将缺失传播给错误类型相同的结果函数。该简写没有独立类型身份，其他错误码仍可传入。

## 有界线程任务与协作取消

0.169.0 运行 `./moraine build examples/systems/tasks.mor -o "$work/tasks" && "$work/tasks"`。parallel_until 比 parallel_map 多一个 u32 取消标记。最多八个线程通过内部任务队列领取最多 4096 个输入。纯函数返回该标记时停止分发，等待在途任务结束，返回错误 4 并保留原输出。适合可保留一个结果值的批处理。没有跨调用的收发端或强制中断。

## 本机 UDP 与 TCP 上的 WebSocket 二进制帧

0.170.0 示例见 network.mor。运行 `PYTHONPATH=tests python3 -m unittest test_systems.Systems.test_network` 自动连接临时端口。std:net 使用 udp_bind 和 local_port，udp_receive 接收最多 1200 字节，udp_peer 返回源端口。packet_byte 读取，packet_reset 和 packet_push 重建载荷，udp_send 发送。ws_receive 仅解析带掩码的最终二进制短帧，ws_send 发送至多 125 字节的服务端帧。解析失败应关闭连接。示例直测帧层，不含 HTTP Upgrade、控制帧、分片或公网监听。

## Python、C 与 Node.js 调用动态库

0.171.0 将纯标量 C ABI 工程打包为本机动态库，随附头文件及 abi.json 摘要，沿用静态库的包名前缀、空能力和整数签名检查。支持 macOS 与 Linux，后者待平台复验。native.c 同时提供普通 C 调用和 Node-API 加载示例，完整链接命令见 test_systems.py 的 test_ffi。

```sh
./moraine project init --template c-library --project "$work/demo"
./moraine project lock --project "$work/demo"
lib=$(./moraine project build --project "$work/demo" --shared --locked)
python3 examples/systems/native.py "$lib"
```

## SDL2 按钮组和事件布局

0.172.0 需要本机 SDL2。运行 `./moraine build examples/systems/buttons.mor -o "$work/buttons" && "$work/buttons" show`。点击下方三个按钮切换上方进度，关闭窗口退出。button_bar 平分可用宽度，bar_hit 返回从 0 开始的索引，间隙和无效区域返回 -1。收到事件 5 时调用 bar_click 读取鼠标左键释放位置。不传 show 时只验证隐藏窗口像素与点击边界。

## 四目标原生对象包

0.173.0 使用支持跨目标的 Clang，运行 `./moraine sdk matrix examples/systems/targets.json -o "$work/objects"`。生成 Intel Mac 和 Apple Silicon 的 Mach-O、Linux x86_64 的 ELF、Windows x64 的 COFF。输出目录必须不存在。查看 targets.json 获取目标三元组、文件名和 SHA-256。仅接受不依赖宿主运行库的 core 入口，链接完整应用仍需要对应系统的工具链。交叉编译通过不代表在目标机器上运行过。
