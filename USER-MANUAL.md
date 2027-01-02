# Moraine 开发者使用手册

## 0.225.0 · 中文项目调用 C 静态库

[计量示例](examples/cabi/main.zh) 调用 [C 函数](examples/cabi/measure.c) 验证 4 × 1.25 的结果为 5.0。生成的源码包只包含包装函数和声明。静态库另行存放，构建时显式传入清单摘要。普通 `zh run` 不加载原生库。

在 macOS 或 Linux 的仓库或源码 SDK 根目录运行以下命令。需要本机 C 编译器、ar、Clang 和 Python 3。请只使用自己编译或独立验证过的库。原生代码能访问当前进程的资源，声明与真实 C 函数不匹配可能导致崩溃。打包只记录人工提供的声明与本机目标，无法从二进制反推出实际参数类型。

```sh
(
set -eu
work=$(mktemp -d "$HOME/moraine-cabi.XXXXXXXX")
cc -c examples/cabi/measure.c -o "$work/measure.o"
ar rcs "$work/measure.a" "$work/measure.o"
pin=$(./moraine cabi pack --name measure --version 1.0.0 --archive "$work/measure.a" --declarations examples/cabi/measure.mor -o "$work/bundle")
./moraine cabi verify "$work/bundle" --sha256 "$pin"
./moraine cabi bind "$work/bundle" --sha256 "$pin" -o "$work/wrapper"
./moraine package pack --project "$work/wrapper" -o "$work/measure.morpkg"
app="$work/client"
./moraine project init --project "$app"
printf '%s\n' '{"version":1,"name":"client","entry":"main.mor","capabilities":["ffi","unsafe"],"dependencies":{"measure":{"path":"vendor/measure","version":"1.0.0"}}}' > "$app/moraine.json"
./moraine package install --project "$app" --alias measure "$work/measure.morpkg"
cp examples/cabi/main.zh "$app/main.zh"
./moraine zh lower --project "$app" "$app/main.zh" > "$app/main.mor"
./moraine project lock --project "$app"
./moraine zh check --project "$app" --locked "$app/main.zh"
./moraine project build --project "$app" --locked --c-bundle "$work/bundle" --abi-sha256 "$pin"
"$app/.moraine/client"
echo "C 调用验证成功。示例目录 $work"
)
```

使用已有第三方库时，先核对头文件与 [声明文件](examples/cabi/measure.mor)，固定受信的 `abi.json` 摘要。上面在本机自行编译，直接使用打包输出的摘要。部署时不要从待验证的库包重新计算信任值。一次构建只接入一个标量静态库，函数名使用包名前缀。暂不支持可变参数、结构体传值、指针参数和动态加载。更改中文源码后重新执行 lower、检查生成的 main.mor 并重新锁定，再构建。

## 0.224.0 · 锁定项目链接静态库

`project build --locked --c-bundle 目录 --abi-sha256 摘要` 要求显式声明 `ffi` 和 `unsafe`，逐项匹配项目及依赖里的外部声明，链接校验后的静态库副本。仅限本机可执行文件。摘要独立于 `moraine.lock`，应由构建配置另行固定。见 `examples/cabi/main.mor`。

## 0.223.0 · 打包第三方静态库

`cabi pack --archive measure.a --declarations examples/cabi/measure.mor --name measure --version 1.0.0 -o bundle` 生成头文件、静态库与清单并打印清单摘要。声明须由开发者对照 C 头文件审核，函数名使用包名前缀。只接受普通静态归档，使用本机目标。见 `examples/cabi/measure.c`。

## 0.222.0 · 核验 C ABI 库包

`./moraine cabi verify 目录` 检查目标平台、标量签名、文件清单和内容摘要，输出 `abi_sha256`。用 `--sha256` 对照独立留存的清单摘要。校验不会加载库，也不能证明库的来源或真实机器码签名。

## 0.221.0 · 浮点标量跨 C ABI

在受支持的 64 位目标上，`extern "C" fn factor(x:f32)->f64;` 对应 C 的 `double factor(float)`。调用仍需 `unsafe`。导出、头文件和标量库支持 f32 与 f64。内核及用户态受限配置仍禁止浮点。

## 0.220.0 · 本机文件传输

[发送端](examples/zh-systems/send.zh) 和 [接收端](examples/zh-systems/receive.zh) 只使用 IPv4 回环 TCP。示例仅适用于可信本机测试，接收第一个连接，未提供身份认证、加密或摘要校验。结束字节表示发送端读完且文件元数据复查通过。发送成功不代表对端已经落盘，需要检查接收端退出码和文件内容。

在仓库根目录的 Bash 或 Zsh 中运行以下命令。示例创建独立临时目录和两个锁定工程，不读取已有业务文件。

```sh
work=$(cd "$(mktemp -d "$HOME/moraine-transfer.XXXXXXXX")" && pwd -P)
prepare_transfer() {
    app="$work/$1"
    ./moraine project init --name "$1" --project "$app" &&
    cp "examples/zh-systems/$1.zh" "$app/main.zh" &&
    printf '{"version":1,"name":"%s","entry":"main.mor","capabilities":%s}\n' "$1" "$2" > "$app/moraine.json" &&
    ./moraine zh lower --project "$app" "$app/main.zh" > "$app/main.mor" &&
    ./moraine project lock --project "$app"
}
prepare_transfer receive '["args","fs.directory","file.write","stdout","stderr","net.loopback"]' &&
prepare_transfer send '["args","fs.directory","file.read","net.loopback"]' &&
printf '中文文件传输\n' > "$work/input.txt"
```

在同一终端启动接收端，等待输出端口后立即发送。接收端有 20 秒总限期，发送端有 5 秒网络限期。文件名来自各自本地参数，只允许单级名称。目标已存在时拒绝覆盖。

```sh
./moraine zh run --locked --serve --directory --file-write --project "$work/receive" --arg="$work" --arg=copy.txt "$work/receive/main.zh" > "$work/port" &
receiver=$!
while [ ! -s "$work/port" ] && kill -0 "$receiver" 2>/dev/null; do sleep 0.1; done
./moraine zh run --locked --serve --directory --project "$work/send" --arg="$work" --arg=input.txt --arg="$(cat "$work/port")" "$work/send/main.zh" &&
wait "$receiver" && cmp "$work/input.txt" "$work/copy.txt" && echo '传输完成，内容一致'
```

若要验证 TCP 连续记录、WebSocket 文本分片、控制帧和关闭握手，可在源码仓库运行以下集成测试。WebSocket 握手仅接受本机工具客户端，路径为 /，不接收 Origin 请求头。

```sh
PYTHONPATH=tests python3 -B -m unittest test_zh_systems.Systems.test_records test_zh_systems.Systems.test_session test_zh_systems.Systems.test_close_session
```

## 0.219.0 · 限长文件接收与原子提交

`文件.接收文件(连接, 目录, 文件名参数序号, 限期)` 使用本机参数确定新文件名，不覆盖已有目标。协议为四字节大端长度、最多 1 MiB 原始数据和结束字节 1。返回 0 表示成功，1 表示已提交但临时清理失败，负数表示失败。服务模式传参数需同时授权目录访问。见 `receive.zh`。

## 0.218.0 · WebSocket 双向关闭

`网络.关闭会话(连接, 1000, 限期)` 发出关闭帧，随后接收对端关闭，返回 -5 时释放 TCP 句柄。对端先关闭则自动应答。关闭后消息接口禁止继续写入。示例 `session.zh` 回送三条消息后主动关闭，整个会话共用 5 秒限期。

## 0.217.0 · WebSocket 文本与二进制消息

`网络.接收消息(连接, 限期)` 返回 1 表示 UTF-8 文本，2 表示二进制，负数表示关闭或错误。用 `网络.数据长度(连接)` 取长度，`网络.发送消息(连接, 种类, 限期)` 发送当前缓冲。每条最多 1200 字节、64 帧（含控制帧）。见 `examples/zh-systems/session.zh`。

## 0.216.0 · TCP 长度前缀记录

`网络.接收记录(连接, 限期)` 读取两字节大端长度和 0～1200 字节载荷，返回长度。`网络.发送记录(连接, 限期)` 发送当前数据缓冲，成功返回 0。失败后关闭连接。见 `examples/zh-systems/records.zh`。

## 0.215.0 · 交互灯光面板

[灯光面板源码](examples/zh-systems/controls.zh) 在一个 SDL2 窗口中组合复选框、滑块和亮度预览。只绘制示例窗口，不调整系统亮度。单击左下角方框开关灯光，拖动右侧滑块调节亮度。Tab 切换焦点，方框聚焦时按空格切换，滑块聚焦时按左右键调整。失焦取消拖动，Esc 或关闭按钮退出。

使用源码 SDK 和已安装的 SDL2。macOS 构建还需要 pkg-config 和 SDL2 开发文件，Linux 需要 libSDL2-2.0.so.0。Windows 宿主和免依赖桌面打包尚未验证。在源码仓库根目录运行以下命令。

```sh
app=$(mktemp -d)/demo
./moraine project init --name demo --project "$app" &&
cp examples/zh-systems/controls.zh "$app/main.zh" &&
printf '%s\n' '{"version":1,"name":"demo","entry":"main.mor","capabilities":["heap","ui.desktop"]}' > "$app/moraine.json" &&
./moraine zh lower --project "$app" "$app/main.zh" > "$app/main.mor" &&
./moraine project lock --project "$app" &&
./moraine zh run --locked --desktop --desktop-seconds 60 --project "$app" "$app/main.zh"
```

示例连续空闲约 15 秒后自行退出。中文前端默认运行上限为 5 秒。显式传入 `--desktop-seconds` 可指定 1～300 秒，仅适用于已锁定且声明桌面权限的 `zh run --desktop`。达到运行上限会终止进程。控件采用即时绘制，调用方保存选中、焦点和拖动状态，每帧清屏后重新绘制。

## 0.214.0 · 滑块与位置换算

`桌面.滑块(窗口, 左, 上, 宽, 数值, 聚焦, 底色, 强调色)` 高 24 像素，宽至少 32，数值为 0～100。`滑块值(左, 宽, 横坐标)` 把两端外的位置限制在端点。重绘前清除旧画面。见 `examples/zh-systems/controls.zh`。

## 0.213.0 · 复选框与键盘焦点

`桌面.复选框(窗口, 左, 上, 边长, 选中, 聚焦, 底色, 强调色)` 接受 12～256 像素的边长。`命中复选框` 不包含右、下边界。`切换焦点(当前, 数量, 反向)` 支持 1～256 项，序号从零起。见 `examples/zh-systems/controls.zh`。

## 0.212.0 · 独立控件事件循环

`桌面.控件事件(窗口, 毫秒)` 兼容 `等待事件` 的 0～6，并增加 7 窗内移动、8 失焦、9 请求重绘。移动时 `桌面.鼠标键(窗口)` 为 1 表示左键按住。失焦时应取消拖动。每次等待 0～250 毫秒。见 `buttons.zh`。

## 0.211.0 · 窗口布局与边框

`桌面.窗口宽度(窗口)`、`桌面.窗口高度(窗口)` 返回画布尺寸，失效句柄返回 -1。`桌面.边框(窗口, 左, 上, 宽, 高, 颜色)` 在指定范围内绘制一像素边框，最小 2×2，越界拒绝绘制。见 `examples/zh-systems/buttons.zh`。

## 0.210.0 · 万项数据处理验收

运行 `./moraine zh run examples/zh-systems/pipeline.zh`。示例构造从 10000 到 0 的倒序列表，过滤零、升序排列，逐项核对并通过可变借用写入优先队列。最后只读检查最小值和总数。成功退出码为 0，无需数据库或代码工坊。

## 0.209.0 · 跨通道轮转调度

工作槽位空出时，从上次领取的通道之后循环查找有等待任务的通道。每个通道内按入队顺序领取，完成顺序由运行时间决定。等待超时不取消任务。双通道示例见 `examples/zh-systems/schedule.zh`。

## 0.208.0 · 整数列表过滤、映射和排序

`数列.过滤(保留)` 保序筛选，`数列.映射(加倍)` 调用同类型本地函数，`数列.排序()` 使用最小堆升序排列。三者都修改原列表，遍历期间禁止调用。见 `examples/zh-systems/transform.zh`。

## 0.207.0 · 文本与整数集合、数值字典

主函数可使用 `集合<文本>()`、`集合<无符号整数>()`，支持添加、删除、包含、数量与清空。`字典<文本, 无符号整数>()` 也可使用无符号整数键，写入同键会覆盖，读取返回结果。见 `examples/zh-systems/batch.zh`。

## 0.206.0 · 同类型列表批量追加

`名单.追加全部(来源)` 按顺序复制整数、文本或结构体列表。清空来源不会影响名单。禁止追加自身和修改正在遍历的目标。运行 `./moraine zh run examples/zh-systems/batch.zh`。

## 0.205.0 · 容器可变借用

形参 `队列: 借用 可变 优先队列<整数>` 可修改队列，调用时传 `借用 可变 待办`。独占盒同理。一次调用中，同一容器只能有一个可变借用且不能同时只读借用。运行 `./moraine zh run examples/zh-systems/borrow-owner.zh`。

## 0.204.0 · 容器只读借用

`函数 读值(盒子: 借用 独占盒<整数>) 返回 结果<整数, 字节>` 用 `读取盒(盒子)` 读值。`查看最小(队列)` 不出队，空队列返回失败。调用时写 `读值(借用 容器)`。运行 `./moraine zh run examples/zh-systems/borrow-owner.zh`。

## 0.203.0 · 泛型调用的结果推导

本地泛型函数保留显式类型实参，接收变量可省略类型。例如 `设 待取 = 排队::<整数>(甲, 乙)`，随后 `设 队列 = 尝试 移动 待取`。也可合写为 `设 队列 = 尝试 排队::<整数>(甲, 乙)`。移动后不能再次使用原结果。运行 `./moraine zh run examples/zh-systems/generic-owner.zh`。

## 0.202.0 · 接收容器并传播错误

```text
函数 读取首项(允许: 布尔) 返回 结果<整数, 字节>
    设 队列 = 尝试 准备队列(允许)
    返回 取最小(队列)
```

普通本地函数的返回类型明确时，可像上面这样省略队列类型。显式泛型调用请写出容器类型，如 `设 队列: 优先队列<整数> = 尝试 排队::<整数>(甲, 乙)`。若已有具名结果，使用 `设 队列: 优先队列<整数> = 尝试 移动 待取`，之后不能再使用待取。失败时当前函数提前返回原错误，要求错误类型相同。参见[完整示例](examples/zh-systems/try-owner.zh)。

## 0.201.0 · 整数泛型容器

用 `函数 装盒<元素: 整数类型>(值: 元素) 返回 结果<独占盒<元素>, 字节>` 定义工厂。函数体用 `独占盒<元素>()` 或 `优先队列<元素>()` 创建容器，成功时用移动交出所有权。调用时显式指定整数类型，如 `装盒::<长整数>(-9i64)`。见[完整示例](examples/zh-systems/generic-owner.zh)。

## 0.200.0 · 批量提交异步计算

[示例](examples/zh-systems/schedule.zh)调度 0 到 31 的平方计算，关闭信箱后继续取结果，检查总和为 10416。项目需声明 `task.parallel`。每个任务从受理时起就占一个信箱位置，直到消息被读取或任务取消完成。

| 操作 | 8 个执行槽位全忙时 | 取消方式 |
| --- | --- | --- |
| 提交任务 | 返回状态 4 | 整箱取消 |
| 启动任务 | 返回错误 4 | 按任务号或整箱取消 |
| 调度任务 | 最多再排队 64 项，满后返回错误 4 | 按任务号或整箱取消 |

表中假定信箱仍开放且有剩余容量。错误 2 表示目标信箱容量已满，应先取消息。多个信箱共享执行槽位和等待队列。若所有工作函数长时间不返回，后续任务会一直等待。

## 0.199.0 · 重命名锁定包的导入别名

在已锁定工程的入口文件中，将光标放在导入别名上，按 F2。将 `导入 规则 "pkg:rules"` 中的 `规则` 改为 `策略`，对应的特征约束会改为 `策略.数值规则`。原生入口支持同样的操作，例如把 `import policy "pkg:rules";` 中的 `policy` 和对应的 `policy.Rule` 一起改名。

先检查编辑器预览，再保存并按原流程重新生成中文入口、更新工程锁。操作只涉及当前可编辑入口，不改依赖包的公开接口或安装目录。若改名不可用，请先检查包锁、命名冲突和入口诊断。

## 0.198.0 · 网络安装与超时

请从[安装页](https://bayon2025.github.io/moraine-lang/)重新运行安装命令。旧版管理器执行在线升级时仍使用原下载策略。新版在同源下载时复用连接，遇到网络超时会丢弃未完成的文件，从头重试该文件一次。若仍失败，先用 `moraine versions --verify` 检查已安装版本。详见[安装说明](INSTALL.md)。

## 0.197.0 · 只取消一个任务

[完整示例](examples/zh-systems/single-cancel.zh)把长任务和平方计算放进同一信箱。取消长任务后，平方计算仍返回 49。项目需要声明 `task.parallel`。

```text
匹配 启动任务(长任务, 99u32, 信箱)
    成功 任务号
        若 取消单个任务(任务号) != 0
            返回 1
    失败 错误
        返回 2
```

长任务应在循环中检查 `任务已取消()` 并及时返回。取消成功不会立即释放容量。继续读取其他消息，直到开放信箱返回错误 2，说明当前既无消息也无待完成任务。已关闭的信箱排空后返回 3，整箱取消后排空返回 6。若工作函数不响应取消，可用 `限时等待` 控制等待时间，超时只表示尚未就绪。

## 0.196.0 · 让函数返回独占盒和优先队列

在 0.196.0 源码仓库运行 `./moraine zh run examples/zh-systems/transfer.zh`，预期输出 `-2`。[示例](examples/zh-systems/transfer.zh)先把长整数装进盒子，经过另一个函数转交后再取出。随后创建队列，先放入 8，再放入 -2，调用方取到最小值。

```text
函数 创建盒(值: 长整数) 返回 结果<独占盒<长整数>, 字节>
    设 容器: 独占盒<长整数> = 独占盒<长整数>()
    若 !写入盒(容器, 值)
        返回 失败(1u8)
    返回 成功(移动 容器)
```

移动后请使用接收方的变量。若要继续操作原容器，请先完成操作再移动。

## 0.191–0.195 任务生命周期与工程检查

从仓库根目录运行 `./moraine zh run examples/zh-systems/box.zh` 即可试用独占盒。通道和离线包示例需要先[准备锁定工程](examples/zh-systems/README.md)。

| 版本 | 用法 | 示例 |
| --- | --- | --- |
| 0.191 | `限时等待(信箱, 10u32)` 超时返回错误 5，任务仍在执行。如果决定停止，取消整个通道并等待错误 6 后再释放。 | [协作取消](examples/zh-systems/cancel.zh) |
| 0.192 | 用 `优先队列<整数>` 保持堆序。编译器会拒绝普通追加、下标访问和缓冲区借用。 | [独立队列](examples/zh-systems/queue.zh) |
| 0.193 | 独占盒持有一个可选整数。读取保留原值，取出后为空，移动后旧变量失效。 | [所有权转移](examples/zh-systems/box.zh) |
| 0.194 | 在泛型约束处补全公开特征，在函数体内按 F12 跳到安装包的原生方法声明。 | [消费方](examples/zh-systems/consumer.zh) |
| 0.195 | 在工程目录运行 `moraine project audit --locked`，读取依赖图摘要、实际能力和测试用例数量。命令不启动程序，也不执行测试。 | [工程检查](PACKAGES.md) |

## 0.186–0.190 通道、任务与跨包特征

先运行 `./moraine zh run examples/zh-systems/priority.zh`。更多命令见[运行步骤](examples/zh-systems/README.md)。通道和异步任务需在 64 位宿主的锁定项目中声明 `task.parallel`。

| 版本 | 用法 | 示例 |
| --- | --- | --- |
| 0.186 | 创建容量 1 到 4096 的整数消息通道。关闭后可读完队列，释放会丢弃剩余数据。 | [消息通道](examples/zh-systems/channel.zh) |
| 0.187 | 提交纯函数后可继续做其他工作。每个任务预留一个消息位置，按完成顺序读取结果。 | [异步平方和](examples/zh-systems/async.zh) |
| 0.188 | 在空整数向量上使用优先入队和取最小，不要混用普通追加、反转或下标写入。 | [优先队列](examples/zh-systems/priority.zh) |
| 0.189 | 中文模块公开特征和实现函数，调用方通过固定版本的软件包约束泛型。 | [提供方](examples/zh-systems/provider.zh) · [调用方](examples/zh-systems/consumer.zh) |
| 0.190 | 升级前运行 `moraine package compare 旧包.morpkg 新包.morpkg`。退出码 3 表示有破坏性变更，另请检查 review 列表。 | [包管理手册](PACKAGES.md) |

## 0.181–0.185 泛型、线程与清理

先试 `./moraine zh run examples/zh-systems/vector.zh`。更多项目命令见[运行步骤](examples/zh-systems/README.md)。

| 版本 | 可以怎样用 | 示例 |
| --- | --- | --- |
| 0.181 | 导入 `std:vector`，用 `读取` 区分越界与零值，用可变借用交换或反转整数向量。 | [泛型向量](examples/zh-systems/vector.zh) |
| 0.182 | 原生模块用 `pub trait` 公开特征和实现函数，在另一个模块用 `T:policy.Rule` 约束泛型。 | [定义](examples/zh-systems/policy.mor) · [调用](examples/zh-systems/consumer.mor) |
| 0.183 | 项目声明 `heap` 和 `task.parallel`，用 `并行流水线` 连接两个纯函数。容量为 1 到 4096，结果保留输入顺序。 | [流水线](examples/zh-systems/pipe.zh) |
| 0.184 | 打开资源并确认成功后写 `延后 释放目录(目录)`。参数立即取值，退出当前代码块时逆序清理。 | [目录清理](examples/zh-systems/defer.zh) |
| 0.185 | 在泛型函数内输入 `元素.` 查看方法，按 F12 跳到同文件声明。 | [中文特征](examples/zh-systems/rules.zh) |

## 0.175–0.180 中文系统编程与泛型特征

在源码仓库运行 `./moraine skill read zh-systems` 查看[运行步骤](examples/zh-systems/README.md)。直接试用 `./moraine zh run examples/zh-systems/rules.zh`，无需工坊。

- 0.175.0 · 目录复制、移动、新建、环境读取和子进程捕获。运行时分别确认 --directory、--file-write、--env-read、--spawn，缺少确认会拒绝执行。 [files.zh](examples/zh-systems/files.zh)、[process.zh](examples/zh-systems/process.zh)
- 0.176.0 · 可选标量的有值、无值和尝试传播，区分零值与缺失。 [options.zh](examples/zh-systems/options.zh)
- 0.177.0 · 并行映射和并行直到，支持取消后保留输出，拒绝同一向量同时充当输入和输出。 [tasks.zh](examples/zh-systems/tasks.zh)
- 0.178.0 · 本机 UDP 和 WebSocket 二进制回送、SDL2 隐藏窗口按钮命中及选中色读回。 [network.zh](examples/zh-systems/network.zh)、[buttons.zh](examples/zh-systems/buttons.zh)
- 0.179.0 · 原生多方法接口的静态分派和逐项签名校验，支持 Self 返回类型。 [rules.mor](examples/zh-systems/rules.mor)
- 0.180.0 · 中文特征、单参数泛型约束与显式类型调用，校验绑定完整性和类型。 [rules.zh](examples/zh-systems/rules.zh)

## 0.174.0 通用编程开发版

[分版教程与可运行示例](examples/systems/README.md)。下列能力仅在对应版本及后续开发版中可用。在源码仓库运行 `./moraine skill read systems` 即可离线阅读。
- 0.174.0 · 同机 Rust、Go 与 Moraine 验收
- 0.173.0 · 四目标原生对象包
- 0.172.0 · SDL2 按钮组和事件布局
- 0.171.0 · Python、C 与 Node.js 调用动态库
- 0.170.0 · 本机 UDP 与 TCP 上的 WebSocket 二进制帧
- 0.169.0 · 有界线程任务与协作取消
- 0.168.0 · 可选标量与错误传播
- 0.167.0 · 泛型的静态接口约束
- 0.166.0 · 整数集合和映射游标
- 0.165.0 · 环境变量、子进程和输出管道

- 0.164.0 · 目录内复制、移动与建目录

## 0.163.0 · 公共响应与内置技能

用 `moraine new reply-api --template zh-web --responses` 生成独立项目，在 `公共/响应.zh` 定义统一返回结构。也可使用 zh-admin 或 zh-shop。用 `moraine skill read response-example` 查看实际示例，`moraine skill show --json` 提供内置技能、资料索引与工具参数。具体操作见 [Web 手册第 13 章](BACKEND-TUTORIAL.md#13-用中文函数定义自己的-json-响应01630)。

网络安装提供 0.225.0 源码 SDK，需 Python、Clang、OpenSSL 和 curl。[升级与回退](BACKEND-TUTORIAL.md#11-升级与回退)。Intel Mac 独立工具链预览已公开：[从零安装](https://bayon2025.github.io/moraine-lang/portable.html)；其他平台尚待验证。Intel Mac 新版安装入口自动配置 zsh PATH，工坊与系统终端共用 SDK。重开终端运行 `moraine --version`；SDK 内部在线升级及回退不需要修改 PATH。旧安装可重复执行新版入口修复命令路径。

**中文团队工作台** · [网络安装](https://bayon2025.github.io/moraine-lang/)后运行 `moraine doctor --web` 和 `moraine web office-demo`。使用 Oracle MySQL 8 与 Nginx，体验多团队权限、审计、文件传输、账号令牌轮换和原生 API 导出。详见[在线手册第 10 章](https://bayon2025.github.io/moraine-lang/web.html#ch10)。

**第一次开发后端？** 直接阅读[从零开发后端 API](BACKEND-TUTORIAL.md)：安装、中文接口、MySQL 模型、登录、分页、事务和本机 HTTPS。

Moraine 是 Apache-2.0 开源、静态类型的系统编程语言及源码 SDK，当前公网版本为 0.225.0 开发者预览。英文核心、中文源码前端、标准库和第三方扩展是不同层次；中文前端没有 AI 模型、Token 或在线依赖。[在线安装](INSTALL.md#网络安装)可获取签名 SDK、中文扩展和包仓库。预览版接口可能变化。

使用 `moraine web admin-demo` 运行本机 MySQL 团队管理 API，或用 `moraine new admin --template zh-admin` 创建项目。[多账号、多设备、角色权限和有界并行业务示例](examples/web/README.md#中文团队管理后台)

使用 `moraine web account-token --id 1 --role admin` 可显式签发随机登录令牌及配置摘要，推荐不在服务配置保存原始长期登录令牌。[凭据说明与迁移](examples/web/README.md#生成摘要型登录凭据)。

使用 `moraine web serve` 可启动独立的本机 HTTPS 代理和后台服务，带真实数据库 readiness、证书链与主机名校验及启停回收。[HTTPS 部署手册](examples/web/README.md#https-本机安全部署)；不是公网生产部署。可选 [Web 阶段诊断](examples/web/README.md#可选阶段诊断) 帮助辨别 429、收包/worker 容量与数据库耗时。Linux 验收使用 `python3 tools/linux_validate.py`，[完整与分范围验收说明](examples/web/README.md#linux-部署验收)。

用 `moraine new api --template zh-web --port 8765` 创建中文 API，再运行 `moraine dev --project api --serve`。保存源码并编译成功后自动重启。[开发模式与商城参数](examples/web/README.md)

VS Code 启动语言服务后，在商城模板中输入 `设 数据 = 用户资料.` 可以查看查询、创建、更新等候选。输入 `.排序(` 后通过“触发建议”查看当前模型字段。[中文补全示例](CHINESE.md)

使用 [中文开发指南](CHINESE.md) 练习格式化、跳转到包源码、查找引用、重命名和 LLDB 断点调试。升级前可用 `moraine upgrade --dry-run` 加完整的归档或签名源选项预览。使用 `moraine versions --verify` 校验本地已安装版本。

## 1. 安装工具链

需要多版本管理时，请先核验离线安装包，再使用 `python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.225.0-install.pyz --managed` 并执行打印的 PATH 设置。通过 `moraine versions` 查看，`moraine use 版本号` 切换。[升级、卸载及目录说明](INSTALL.md#多版本安装与切换)

0.126.0 起，正常使用受信 SDK 目录中的 `moraine` 启动器（也供 IDE/LSP 使用），它和 SDK 自己启动的 Python 子进程忽略 Python 专用环境变量、禁用 site 初始加载及 bytecode 缓存读写。支持 Unix macOS/Linux，使用不可作为目录访问的 /dev/null 路径作为 pycache prefix；不静默删除旧版安装缓存文件。 `moraine versions --verify` 验证已安装收据中的 SDK 清单文件与内容，不声称校验旧缓存内容；旧版缓存仅按文件形状允许兼容，0.126 启动路径不读取这些缓存。直接运行 `python3 moraine.py` 是源码开发者的解释器入口，并不自动获得官方启动器的保障。Python/操作系统/工具链必须受信；同一用户权限的进程仍能修改文件，不是权限沙箱或每次执行都重验签。用户程序和外部工具的正常环境不由此改写。

### 1.1 可执行的离线安装

准备 Python 3.11/3.12 与本机 Clang/LLVM、C 工具链；macOS 若缺编译器，先由使用者从官方途径准备 Xcode Command Line Tools。Linux 可设置受信 LLVM 动态库 `MORAINE_LLVM_LIBRARY` 的绝对路径。当前测试矩阵及可选依赖见 [安装说明](INSTALL.md) 与 [验证记录](VALIDATION.md)。Windows 尚未验收。

取得可信发布者提供的同版本 `moraine-0.225.0-install.pyz` 后，先核对独立可信渠道给出的 SHA-256，然后执行：

~~~sh
shasum -a 256 moraine-0.225.0-install.pyz
python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.225.0-install.pyz
export PATH="$HOME/.local/share/moraine/0.225.0:$PATH"
moraine --version
moraine doctor
~~~

Linux 可用 `sha256sum`。安装器内含已校验的 SDK 源码归档与中文插件，实际编译执行求和样例后才安装至新目录；不会覆盖旧版本或修改 shell 配置。亦可传 `--prefix /绝对路径/新目录` 并使用输出的 PATH。没有可信安装器时，可匿名 HTTPS 克隆公开仓库，检出可信提交 SHA，执行 [GitHub 源码入门](GETTING-STARTED.md)。不要用来自未知站点的程序验证自身。

开发者候选可在独立临时目录构建并自检离线安装器（维护者流程，不是已发布产物）：

~~~sh
work="$(mktemp -d)"
moraine release installer -o "$work/moraine-preview-install.pyz"
python3 -E -s -S -B -X pycache_prefix=/dev/null "$work/moraine-preview-install.pyz" --prefix "$work/installed"
"$work/installed/moraine" --version
~~~

### 1.2 签名网络安装

首次安装请用[网络安装命令](INSTALL.md#网络安装)。下文介绍自建站点和手动指定来源的做法。

初次安装仍须独立验证可信 bootstrap 与签名公钥指纹，而不是直接执行未知网络脚本。版本化 bootstrap 支持：

- 固定选择 SDK 版本；HTTPS 拉取签名索引和该版本归档；
- 验证独立 Ed25519 签名、公钥指纹、索引期限及单调序号，核对归档长度、SHA-256 与内部清单；
- 在独立临时目录真实编译运行中文样例，成功后才原子切换 `current`；保留已有版本；
- 显式选择已接受且保留的本地版本进行回滚，不降低签名索引防回滚状态。不会自动安装系统依赖或改 PATH。

以下是候选的使用命令形式，变量需指向实际审核过的发布者资料。静态文件来源应直接返回 HTTPS 200、精确 Content-Length，不使用跳转。GitHub Releases 下载链接若发生 CDN 重定向，当前候选不会跟随；可另行配置经审核的静态 HTTPS 来源（例如实际部署后的项目静态站点）。示例中的变量必须替换为实际来源。

~~~sh
# BOOTSTRAP：独立验证过 SHA-256 的本地 bootstrap.pyz
# SDK_URL：实际获授权的 HTTPS SDK 索引目录
# PUBLIC_KEY：独立渠道核对的 Ed25519 PEM 公钥
# FINGERPRINT：公钥 SPKI DER 的 SHA-256（64 位小写十六进制）
python3 -E -s -S -B -X pycache_prefix=/dev/null "$BOOTSTRAP" install --url "$SDK_URL" --version "$VERSION" \
  --public-key "$PUBLIC_KEY" --fingerprint "$FINGERPRINT"
export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
moraine --version
python3 -E -s -S -B -X pycache_prefix=/dev/null "$BOOTSTRAP" status
python3 -E -s -S -B -X pycache_prefix=/dev/null "$BOOTSTRAP" rollback --version "$PREVIOUS_VERSION"
~~~

在线候选需本机 OpenSSL Ed25519 支持，Python 和原生编译器仍由使用者准备。网络访问显式触发；不使用代理、不接受重定向，仅 HTTPS 固定来源文件，默认拒绝回环/私网，IPv6 未支持。同一安装根固定公钥，当前 SDK bootstrap 不提供自动密钥轮换。已接受索引及版本历史保存在用户目录（最多 32 个已观察版本），普通回滚不会降低序号。首次访问未过期旧签名、系统时钟或本机状态被同权限程序篡改并非可保证防御；没有透明日志或自动安全更新。签名确认来源与字节一致性；自检是隔离工作目录，不是 OS 权限沙箱，只有可信发布者的 SDK 才应被执行。严格源码归档清单若随新 SDK 变化，需更新并独立核验 bootstrap。

### 1.3 发布者如何准备

审核源码、分配新的 SDK 版本号（同一版本不得对应两份不同内容，当前未正式发行能力不可覆盖历史 0.100.0 归档），完整运行各平台 CI，再生成确定性源码归档和 bootstrap：

~~~sh
out="$(mktemp -d)"
moraine release build -o "$out/moraine-source.tar.gz"
moraine release verify "$out/moraine-source.tar.gz"
moraine release bootstrap -o "$out/moraine-bootstrap.pyz"
moraine release installer -o "$out/moraine-install.pyz"
shasum -a 256 "$out/moraine-bootstrap.pyz" "$out/moraine-install.pyz"
~~~

发布者在独立受保护环境签发 SDK 索引，私钥不得进入仓库、SDK 或用户设备。下例要求事先取得正式私钥；仅列实际验证通过的平台。

~~~sh
# EXPIRES：UTC Unix 秒，未来且至多 90 天。
# SEQUENCE：发行者严格单调递增的索引序号。
moraine release sign-sdk --sequence "$SEQUENCE" --expires "$EXPIRES" \
  --platform darwin-x86_64 --private-key "$SDK_SIGNING_KEY" \
  --output "$out/signed-sdk" "$out/moraine-source.tar.gz"
~~~

可重复指定 `--platform`，多个不同版本归档可作为位置参数。输出本地 `sdk-index.json`、`sdk-index.sig`、按 SHA-256 命名的归档；单独分发 bootstrap、公钥及独立渠道核对的指纹和摘要。真正上线仍需审核发行版本、正式密钥治理、可信分发来源及平台验证；此命令不上传、不创建 Tag、不发布 GitHub Release。

## 2. 创建第一个项目

项目应与 SDK 保持独立，进入希望存放项目的目录：

~~~sh
moraine new hello
cd hello
moraine run
# 修改 main.mor 后
moraine project check
moraine project lock
moraine project run --locked
moraine project test --locked
~~~

中文版本：

~~~sh
cd ..
moraine new cn-hello --zh
cd cn-hello
moraine run
~~~

把 `main.zh` 修改为：

~~~text
函数 主() 返回 整数
    输出 "你好，Moraine！"
    返回 0
~~~

~~~sh
moraine run --prepare
moraine run
~~~

中文前端确定性生成普通 Moraine，`--prepare` 检查后更新派生入口与锁；普通 run 不擅自改锁。单文件可执行 `moraine zh check example.zh`、`moraine zh run example.zh`。详细语法见 [中文编程](CHINESE.md) 与 [核心语言规范](SPEC.md)。

## 3. 编辑器与中文插件

中文前端作为 SDK 的独立扩展随 SDK 安装，不需额外登录或模型，也不需要写入核心编译器。编辑器插件与中文前端不是同一个包。

VS Code 1.82+ 可安装现有本地 VSIX。自行打包时从可信 SDK 副本的 `editors/vscode` 目录使用 Node 22+、npm：

~~~sh
npm ci --ignore-scripts
npm test
npm run package:local -- --out /tmp/moraine-language.vsix
~~~

执行 Install from VSIX，在可信项目选择 `Moraine: Select Local SDK`、`Moraine: Start Language Server`。语言服务 `moraine lsp`（stdio）不自动执行项目、编辑锁或下载包。Marketplace 尚未正式发布；其他编辑器的 VSIX 兼容性以实际支持为准。详见 [编辑器接入](editors/README.md)。

## 4. Web、MySQL、ORM 与实际业务

### 4.1 本机普通 Web

~~~sh
moraine quickstart list
moraine new api --template zh-web
cd api
moraine project build --locked
./.moraine/server
~~~

终端输出实际监听端口。另一终端访问 `curl --noproxy '*' http://127.0.0.1:端口/health`，Ctrl+C 停止。独立 Vue 3 示例见 [前后端联调](examples/vue-records/README.md)，Node 不是核心依赖。

### 4.2 商城后端 MySQL 示例

0.225.0 商城模板使用 **Web 0.14.0、ORM 0.13.0**。真实验证需已安装的 Oracle MySQL 8.x 客户端开发库与本地服务。自测优先使用 SDK 内置隔离 fixture：

~~~sh
moraine web demo
# 或生成自己的独立商城工程
moraine new shop --template zh-shop
cd shop
moraine project build --locked
~~~

`web demo` 使用独立临时 Unix socket、合成账号和数据库，不连接现有业务库。真正运行自己的工程，先在获授权数据库审阅并执行生成的 `schema.sql`，授予必要最小权限，按 [商城使用说明](examples/web/README.md) 提供权限 0600 的独立配置，再运行 `./.moraine/shop /绝对路径/config.json`。配置或凭据不得提交 Git。

商城覆盖用户、商品、订单 CRUD，采购创建/详情/列表/统计，通过事务保持库存与采购记录一致。中文 ORM 当前写法：

~~~text
函数 用户订单(连接: 整数, 编号: 整数) 返回 结果<文本, 字节>
    设 用户 = 用户资料.查询(编号)
    设 订单列表 = 用户.关联查询(订单资料).排序(编号, 降序).限制(10).获取全部()
    设 正文 = JSON.序列化(订单列表)
    返回 成功(移动 正文)

接口 获取 "/users/page" 用户分页
    返回 统一分页 用户资料
~~~

模型及关系来自 schema 清单而非核心内置类型；父子需启用 objects，子模型显式 references/relations。支持 `.包含(订单资料, "orders")` 嵌套列表、一对多关系、条件分组 OR/AND、聚合统计、计数、排序、分页及中文 `事务(连接, 保存采购(...))` 自动提交/错误回滚。统一分页输出 `{total,page,limit,offset,items}`，默认 page=1、limit=20，每个父记录最多 127 子项，超限失败。详见 [ORM 模型清单](examples/orm/README.md) 与 [中文语法](CHINESE.md)。

商城支持管理员令牌和可选的只读令牌，详见[权限配置与访问范围](examples/web/README.md)。以下常见业务 API 使用管理员令牌。

- `GET /users/page`、`GET /products/page`：统一分页；
- `GET /orders/page?user_id=1`、`GET /users/with-orders/page`：关联及包含；
- `GET /purchases/page?user_id=1`、`GET /purchases/search/page?user_id=1&product_id=1`：过滤后分页；
- `GET /products/available/page?name=茶杯&min=0&max=20`：筛选后的总数与分页。

旧数组 API 保留。公网 TLS、每用户鉴权、审计、生产高并发与运维不在已验收范围；这是经过真实 DB/HTTP 验证的本地开发模板。

### 4.3 桌面及其他目标

另有 `desktop`/`zh-desktop` 原生 SDL2 画布、配置化聊天样例、SQLite CRUD、HTTP/TCP 和 QEMU 小内核演示。使用 `moraine quickstart list` 选择模板。桌面/模型、数据库和内核各有独立依赖，不包含生产级 GUI 框架或任意 AI 服务开箱能力；详见 [快速入门](GETTING-STARTED.md)。

## 5. 使用和发布扩展

生态包是普通源码模块。程序依赖由 `moraine.json` 声明精确版本，内容锁记录版本、相对路径与依赖指纹；运行、检查、LSP 不自动下载。

~~~sh
moraine quickstart list
moraine add pricing --dry-run
moraine add pricing
moraine list
~~~

用 `moraine search` 查找内置包。独立中文库可执行 `moraine publish --cache ../cache` 发布到本地缓存，消费项目用 `moraine update 别名 --cache ../cache --dry-run` 预览升级。参见[两个工程的完整操作](PACKAGES.md#第三十六批--搜索发布和升级)。

这是 SDK 随附的离线样例，并非远程包市场。用 `导入 定价 "pkg:pricing"` 或 `import pricing "pkg:pricing";`，按公开接口开发。SDK 扩展可导出独立归档：

~~~sh
moraine quickstart export pricing ./export-pricing
moraine package verify ./export-pricing/pricing.morpkg
moraine package interface ./export-pricing/pricing.morpkg
~~~

自己的库请新建 library 项目，填写 package_version、显式声明 capabilities 与依赖，公开 `pub fn` 或中文 `模块`/`公开 函数`，检查与打包：

~~~sh
moraine project init --template library --project my-library
# 完成源码、清单及公开接口后
moraine project lock --project my-library
moraine project check --locked --project my-library
moraine package pack --project my-library -o ./my-library.morpkg
moraine package verify ./my-library.morpkg
moraine package interface ./my-library.morpkg
~~~

依赖归档及接口对比见 [包接口检查和包规范](PACKAGES.md)。包内容 SHA-256 不等于作者签名或代码安全；消费者显式审核 capability，安装不执行脚本，不会授予权限。

共享包正式发行需独立 Ed25519 签名仓库。已有 `registry trust`（独立公钥指纹）、`registry publish`（本地签名累积快照）、`registry fetch`（显式 HTTPS 获取）、`package resolve --trust`、`project lock` 的流程。密钥轮换、吊销及回滚状态见 [可信包仓库](REGISTRY.md)。SDK 与包仓库索引是不同签名域；不要将 SDK 签名自动当作任意第三方包的信任，亦不要将包签名当作 SDK 发布者认证。以下发行命令仅使用经独立确认的发布者信任和真实密钥，输出本地签名快照：

~~~sh
moraine registry trust --repo my-repo --public-key "$PACKAGE_PUBLIC_KEY" \
  --fingerprint "$PACKAGE_FINGERPRINT" --trust publisher.json
moraine registry publish --repo my-repo --sequence 1 --expires "$PACKAGE_EXPIRES" \
  --private-key "$PACKAGE_PRIVATE_KEY" --trust publisher.json \
  --output snapshot1 ./my-library.morpkg
# 经授权部署到静态 HTTPS 之后，消费者建立自己的独立 trust 文件，再显式获取。
moraine registry trust --repo my-repo --public-key "$PACKAGE_PUBLIC_KEY" \
  --fingerprint "$PACKAGE_FINGERPRINT" --trust consumer.json
moraine registry fetch --url "$PACKAGE_REPO_URL" --trust consumer.json --cache ./package-cache
moraine package resolve --project ./app --cache ./package-cache --trust consumer.json
moraine project lock --project ./app
~~~

后续签名快照使用高于已接受状态的 sequence 及 `--previous snapshot1`，新包使用新版本。消费者升级需要明确 `--update` 后重锁。签名包由维护者审核分发，尚无自助上传或 IDE 市场。发布者应先维护许可证、版本兼容说明、完整依赖和真实测试，再由获授权的静态 HTTPS 源分发签名快照。

## 6. 预览版验收标准

- 核心语言、中文前端、标准库与应用扩展分别演进；业务 ORM/Web 不硬编码入核心。
- 使用者可重复初始化、安装普通扩展、锁定依赖、运行样例，错误明确。
- 发布前审核版本与来源、各平台 CI、原生测试、业务样板、权限边界及文档。预览不承诺 1.0 兼容或生产安全。

## 0.153.0 · 支持三平台工具链引导与签名安装

见 INSTALL.md 独立引导环境。使用顶层 bin 入口管理签名版本。

## 0.154.0 · 限制队列等待并增加长压测尾延迟预算

开启 MORAINE_WORKER_QUEUE=1 后可设 MORAINE_QUEUE_MS 为 1 至 100，默认 100。sustained.py 支持 --duration 3600 --rate 4 --rows 3000 --max-p99-ms 500。

## 0.155.0 · 支持替换空闲 MySQL 池并淘汰事务失败连接

std:mysql.pool_replace(pool,socket,user,password,schema,count) 先新建后关闭旧池，需要足够空槽。返回正数后改用新池。提交结果不明时先对账，禁止自动重放。

## 0.156.0 · 支持外键投影和多个 OR 条件组

命名查询可加 `project`如 {"project":{"title":"user_id.name"},"groups":[["user_id",["id",">"]]]}。同类型列替换输出，不改表。组内 OR、组间 AND，至多七个条件。

## 0.157.0 · Web 过载重试提示与 UTC 日期换算

Web 0.14.0 的 503 提示等待一秒。非幂等写入需先核对结果。std:time 新增 utc_day、utc_weekday（周一为 1）和 utc_ms_of_day，输入 Unix 毫秒。

## 0.158.0 · 社区发布者可签名撤回版本并保留审计记录

自建仓库使用 registry publish --withdraw 包名@版本，详见 REGISTRY.md。

## 0.159.0 · 三语言 HTTP 对照与安装回归

运行 `python3 -B examples/backend-labs/http_compare.py`。详见实验手册的本机 HTTP 对照。

## 0.160.0 · 中文团队工作台

源码版运行 `./moraine web office-demo`。管理员可以在成员行改名，按只读账号查看授权变更。接口、翻页和原项目升级见[后端手册第 10 章](BACKEND-TUTORIAL.md#10-中文团队工作台01590)。

## 0.161.0 · 成员生命周期与附件目录

安装后运行 `moraine web office-demo`（源码目录可运行 `./moraine web office-demo`）。命名管理员可调动和移除成员、查看成员操作审计；成员和名额变更与日志同事务提交。小附件按授权团队分页列出，点击下载。旧项目的增量 DDL 和步骤见[后端手册第 10 章](BACKEND-TUTORIAL.md#10-中文团队工作台01590)。
