# 中文系统编程

在源码仓库根目录使用本地 SDK。每次在全新临时目录生成锁定工程，保留生成的 main.mor 供检查。

0.186–0.195 的通道、跨包和工程工具示例可用 `./moraine skill read zh-systems --start 136` 查看。

0.181–0.185 的泛型、流水线、延后清理和编辑器例子可用 `./moraine skill read zh-systems --start 97` 查看。

```sh
prepare_zh() {
    app=$(mktemp -d)/demo
    ./moraine project init --name demo --project "$app" &&
    cp "examples/zh-systems/$1.zh" "$app/main.zh" &&
    printf '{"version":1,"name":"demo","entry":"main.mor","capabilities":%s}\n' "$2" > "$app/moraine.json" &&
    ./moraine zh lower --project "$app" "$app/main.zh" > "$app/main.mor" &&
    ./moraine project lock --project "$app"
}
```

## 0.175.0 目录操作与子进程

```sh
prepare_zh files '["args","fs.directory","file.read","file.write"]'
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
echo hello > "$work/src"
./moraine zh run --project "$app" --locked "$app/main.zh" --directory --file-write --arg "$work" --arg src --arg tmp --arg dst --arg out
cat "$work/dst"

prepare_zh process '["args","env.read","process.spawn"]'
./moraine zh run --project "$app" --locked "$app/main.zh" --env-read --spawn --arg PATH --arg /bin/echo --arg ABC
```

传给文件操作的整数是参数下标，从 1 开始。复制、移动与建目录各自提交，失败不会撤销前面的操作。请用自己控制的目录和单层文件名。复制上限 1 MiB，不覆盖目标。目录读取和私有配置读取分别授权。

第二个示例检查 PATH 非空，再验证子进程输出以 A 开头，成功退出码为 0。环境读取可接触敏感值，启动程序可执行任意本机代码。只对可信工程和参数开启，运行时限不提供安全隔离。执行并捕获接收绝对程序路径的参数下标和毫秒时限，后续参数原样传递。更多边界见[原生接口](../systems/README.md)。

## 0.176.0 查询可能没有结果

`./moraine zh run examples/zh-systems/options.zh` 可直接运行。函数返回 `可选<无符号整数>` 时，可写 `返回 有值(0u32)` 和 `返回 无值()`。其他表达式使用 `有值<无符号整数>(0u32)` 或 `无值<无符号整数>()`。可选值仅支持标量，底层复用字节错误结果，匹配使用成功和失败两个分支。无值对应 1u8，尝试会把它传给调用者。

## 0.177.0 并行映射

```sh
prepare_zh tasks '["heap","task.parallel"]'
./moraine zh run --project "$app" --locked "$app/main.zh"
```

`并行映射(平方, 借用 原始, 借用 可变 目标, 4u32)` 对两个等长的无符号整数向量操作。输入和输出必须不同，工作函数是无副作用的单参数无符号整数函数。最多 8 个线程、4096 个元素。用 `并行直到` 多传一个保留的输出值即可请求取消。示例在结果等于 25 时取消，核对错误 4 和原末值，再完成全部 128 项。取消会等待已经开始的任务结束。

## 0.178.0 本机通信与桌面按钮组

```sh
prepare_zh network '["stdout","stderr","net.loopback"]'
./moraine zh run --project "$app" --locked "$app/main.zh" --serve
```

先输出 UDP 端口，收到一包后原样发回，再输出 TCP 端口，完成 WebSocket 升级并回送一条二进制消息。每次等待 5 秒。仅用于本机非浏览器客户端，路径为 /，不接收 Origin，客户端帧必须掩码且支持分片，上限 1200 字节。下面的测试会启动服务并实际发包。

```sh
PYTHONPATH=tests python3 -B -m unittest test_zh_systems.Systems.test_network
prepare_zh buttons '["heap","ui.desktop"]'
./moraine zh run --project "$app" --locked "$app/main.zh" --desktop
```

桌面示例需要 SDL2。它在隐藏窗口中检查按钮命中和选中色，再关闭窗口。可用 `./moraine zh 词典 std:desktop` 查看接口。

## 0.179.0 原生语言的多方法接口

```sh
work=$(mktemp -d)
./moraine build examples/zh-systems/rules.mor -o "$work/rules"
"$work/rules"
```

`Rule` 同时声明合法性判断和翻倍操作。`impl i32 {valid=signed_valid; twice=signed_twice;}` 为两个方法指定本地函数。绑定顺序不限，缺失、重复、未知方法或签名错误均会被拒绝。单方法接口仍可使用原来的简写。示例对有符号负数保留原值，对无符号正数执行翻倍。

## 0.180.0 用中文定义并调用特征

```sh
./moraine zh run examples/zh-systems/rules.zh
./moraine zh transpile examples/zh-systems/rules.zh
```

[中文示例](rules.zh) 和[原生示例](rules.mor) 执行相同判断。`特征` 顶格放在函数之前，每个方法隐含一个自身参数，返回类型可为自身、数值或布尔。先写方法，再为每种具体数值类型逐个绑定函数。

```text
特征 数值规则
    方法 合法 返回 布尔
    方法 翻倍 返回 自身
    实现 整数 合法 = 非负, 翻倍 = 整数翻倍
    实现 无符号整数 翻倍 = 无符号翻倍, 合法 = 正数

函数 处理<元素: 数值规则>(数: 元素) 返回 元素
    若 元素.合法(数)
        返回 元素.翻倍(数)
    返回 数
```

调用时明确类型，如 `处理::<整数>(-3)`。中文预览限本地普通函数、单个类型参数和静态分派。每个实现都参与编译检查。Web 路由继续使用“接口”。

## 0.181.0 泛型向量

运行 `./moraine zh run examples/zh-systems/vector.zh`。导入 `序列 "std:vector"`，用 `序列.读取::<长整数>(借用 数据, 0u32)` 安全读值。读取和查找返回可选值，查找取首个下标。交换检查两个下标再写入，失败返回假。反转原地修改并返回长度。两种写操作均需可变借用。支持八种固定宽度整数。

## 0.182.0 跨模块特征

[policy.mor](policy.mor) 用 `pub trait Rule` 公开特征和全部实现函数。[consumer.mor](consumer.mor) 先导入 policy，再用 `T:policy.Rule` 约束本地泛型函数。运行 `./moraine build examples/zh-systems/consumer.mor -o "$work/consumer" && "$work/consumer"`，其中 work 为临时目录。原生源码模块静态绑定，不支持在消费端追加实现。

## 0.183.0 有界线程流水线

```sh
prepare_zh pipe '["heap","task.parallel"]'
./moraine run --project "$app"
```

[pipe.zh](pipe.zh) 用 `并行流水线(加一, 翻倍, 借用 原始, 借用 可变 目标, 1u32)` 把两个纯函数串起来。生产线程和调用线程通过容量为 1 的先进先出队列传值，队列满或空时等待，完成后按输入顺序一起写回。容量 1 到 4096，最多 4096 项。长度错误为 1，容量错误为 2，线程资源错误为 3。

## 0.184.0 中文延后清理

```sh
prepare_zh defer '["args","fs.directory","file.write"]'
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
echo hello > "$work/first"
./moraine run --project "$app" --directory --file-write -- "$work" first second last
cat "$work/last"
```

[defer.zh](defer.zh) 先登记关闭目录，再登记两次改名。提前返回时逆序执行，先将 first 改为 second，再改为 last，最后关闭。示例为验证顺序而故意忽略清理状态，实际业务中需要报告错误的操作请直接检查返回值。`延后` 仅适合无需返回结果的清理，无法保证进程被强制终止时执行。

## 0.185.0 中文编辑器提示

使用本仓库版本的 Moraine 语言服务器打开 [rules.zh](rules.zh)。在泛型函数内输入 `元素.`，可补全合法和翻倍。悬停查看参数和返回类型，用 F12 跳到当前文件的特征方法声明。输入 `处理::<整数>(` 查看受约束的函数签名。在 [vector.zh](vector.zh) 的交换调用和 [pipe.zh](pipe.zh) 的流水线调用中移动光标，查看当前参数提示。

## 0.186.0 独立消息通道

```sh
prepare_zh channel '["task.parallel"]'
./moraine run --project "$app"
```

[channel.zh](channel.zh) 演示创建、发送、接收、关闭与释放。每个进程至多 32 个通道，容量 1 到 4096 个无符号整数。创建失败返回 0。发送和接收均不等待，1 表示无效句柄，2 表示队满或暂时为空，3 表示已关闭。关闭后仍可取完所有消息，释放会丢弃未读消息，旧句柄不会重用。

## 0.187.0 异步任务

```sh
prepare_zh async '["task.parallel"]'
./moraine run --project "$app"
```

[async.zh](async.zh) 把两个平方计算交给工作线程，主线程关掉发送端再等待结果。提交时为结果预留一个位置，返回 0 表示已接收，2 表示队满，3 表示已关闭，4 表示工作线程资源不足。结果按完成顺序入队。等待消息只在已有未完成任务时等待。未完成时释放返回 4，应取完结果后再释放。进程退出前需主动等待，不支持超时或强制取消。

## 0.188.0 整数最小优先队列

运行 `./moraine zh run examples/zh-systems/priority.zh`，依次输出 -2、8、30。用空整数向量作存储，只通过优先入队与取最小改变内容。允许重复值，取空队列返回错误 1。普通追加、下标写入、反转等操作会破坏堆序。

## 0.189.0 中文模块导出特征

[provider.zh](provider.zh) 导出数值规则和实现函数。[consumer.zh](consumer.zh) 用 `元素: 规则.数值规则` 约束本地函数。以下命令在仓库根目录执行，全部使用临时目录和本地包。

```sh
work=$(mktemp -d)
mkdir "$work/provider" "$work/app"
echo '{"version":1,"name":"rules","package_version":"1.0.0","entry":"main.mor","capabilities":[]}' > "$work/provider/moraine.json"
./moraine zh transpile examples/zh-systems/provider.zh > "$work/provider/main.mor"
./moraine package pack --project "$work/provider" -o "$work/rules.morpkg"
echo '{"version":1,"name":"demo","entry":"main.mor","capabilities":[],"dependencies":{"rules":{"path":"vendor/rules","version":"1.0.0"}}}' > "$work/app/moraine.json"
cp examples/zh-systems/consumer.zh "$work/app/main.zh"
./moraine zh lower --project "$work/app" "$work/app/main.zh" > "$work/app/main.mor"
./moraine package install --project "$work/app" --alias rules "$work/rules.morpkg"
./moraine project lock --project "$work/app"
./moraine run --project "$work/app"
```

## 0.190.0 包接口与变更检查

接着 0.189 的步骤运行。下面在临时包里把原有公开特征改为模块私有，保留实现函数，演示消费者会遇到的破坏性变更。

```sh
./moraine package interface "$work/rules.morpkg"
sed 's/^公开 特征/特征/' examples/zh-systems/provider.zh > "$work/private.zh"
./moraine zh transpile "$work/private.zh" > "$work/provider/main.mor"
echo '{"version":1,"name":"rules","package_version":"1.0.1","entry":"main.mor","capabilities":[]}' > "$work/provider/moraine.json"
./moraine package pack --project "$work/provider" -o "$work/new.morpkg"
./moraine package compare "$work/rules.morpkg" "$work/new.morpkg"
```

最后一条命令应报告 removed-trait 并以 3 退出。接口使用编译后的名称。检查通过也需要重新运行消费方测试。

## 0.191.0 限时等待与协作取消

```sh
prepare_zh cancel '["task.parallel"]'
./moraine run --project "$app"
```

[cancel.zh](cancel.zh) 中的 10 毫秒只限制本次等待。超时错误 5 不会停止计算。取消任务会关闭整个通道，保留已入队结果，丢弃尚未提交的结果。工作函数应定期检查任务已取消() 并自行退出。等待消息返回错误 6 表示任务均已退出且队列已空，此时可以释放通道。未检查取消的工作函数仍可能持续运行。

## 0.192.0 独立优先队列

运行 `./moraine zh run examples/zh-systems/queue.zh`。新代码可以用 `设 队列: 优先队列<整数> = 优先队列<整数>()`，只允许优先入队、取最小与元素数。旧向量接口继续兼容。

## 0.193.0 局部独占盒

运行 `./moraine zh run examples/zh-systems/box.zh`。独占盒初始为空，首次写入分配存储，写入失败返回假。读取保留原值，取出后变空，空盒返回错误 1。移动会把资源转交给新变量，原变量失效。仅支持具体整数类型和单一所有者。跨函数转交见 0.196.0 示例。

## 0.194.0 跨包特征导航

按 0.189 的步骤安装并锁定 rules 包。把临时目录下的 app 作为工作区，打开 [consumer.zh](consumer.zh) 对应的 main.zh。在约束中输入 `规则.` 补全公开特征，在泛型函数内输入 `元素.` 补全特征方法。F12 跳到已验证安装包的 main.mor 声明。若包源码已被改动或者存在不一致的未保存草稿，则不返回导航结果。

## 0.195.0 工程只读检查

```sh
prepare_zh cancel '["task.parallel"]'
./moraine project audit --project "$app" --locked
```

成功时输出 JSON，包括入口、前端、宿主目标、锁定依赖图摘要、依赖清单、测试用例数量、声明与实际使用的能力。中文入口重新生成的内容必须与锁定原生入口一致。命令执行编译检查，不生成可执行文件、不运行项目或测试、不更新锁。没有显式权限声明的原生工程会显示 strict 为 false。摘要仅指锁定原生图，不能替代发行签名。

## 0.196.0 转交独占盒和优先队列

运行 `./moraine zh run examples/zh-systems/transfer.zh`，输出 `-2`。在[示例](transfer.zh)中，创建盒返回拥有结果，转交函数接收整个结果并再次移动，匹配成功后才能取出值。优先队列返回后仍保留堆序。尝试把 `取最小(待办)` 改为 `取末元素(待办)`，编译器会拒绝这次普通向量操作。

## 0.197.0 单任务取消

先执行本页开头的 `prepare_zh` 函数定义，再运行以下命令。

```sh
prepare_zh single-cancel '["task.parallel"]'
./moraine run --project "$app"
```

[示例](single-cancel.zh)启动一个轮询取消状态的长任务，同时提交平方计算。它检查信箱只收到 49，排空后还能发送消息，成功时静默退出。实际业务中请把取消检查放在分批处理数据的循环里，避免空转。

## 0.199.0 跨包引用改名

用上面的 0.189 示例准备锁定工程。在编辑器中打开工程的 main.zh，将 [consumer.zh](consumer.zh) 中的导入别名“规则”改为“策略”。预览应只修改导入声明与特征约束，“pkg:rules”和“数值规则”保持不变。

## 0.200.0 有界任务调度

先执行本页开头的 prepare_zh 函数定义，再运行以下命令。

```sh
prepare_zh schedule '["task.parallel"]'
./moraine project audit --project "$app" --locked
./moraine run --project "$app"
```

[调度示例](schedule.zh)提交 32 次平方计算，读取所有消息并检查总和为 10416，成功时静默退出。将信箱容量从 32 改为 8 后重新生成并锁定项目，第九次提交会失败，因为示例先提交全部任务，再取消息。

## 0.201.0 泛型容器

运行 `./moraine zh run examples/zh-systems/generic-owner.zh`。[示例](generic-owner.zh)使用整数类型约束，检查长整数装盒后保留 -9，无符号整数优先队列先取出 2。成功时静默退出。

## 0.202.0 容器错误传播

运行 `./moraine zh run examples/zh-systems/try-owner.zh`。[示例](try-owner.zh)先检查准备队列失败时收到原错误码 7，再检查正常分支，输出 -2。

## 0.203.0 · 泛型调用的结果推导

本地泛型函数保留显式类型实参，接收变量可省略类型。例如 `设 待取 = 排队::<整数>(甲, 乙)`，随后 `设 队列 = 尝试 移动 待取`。也可合写为 `设 队列 = 尝试 排队::<整数>(甲, 乙)`。移动后不能再次使用原结果。运行 `./moraine zh run examples/zh-systems/generic-owner.zh`。

## 0.204.0 · 容器只读借用

`函数 读值(盒子: 借用 独占盒<整数>) 返回 结果<整数, 字节>` 用 `读取盒(盒子)` 读值。`查看最小(队列)` 不出队，空队列返回失败。调用时写 `读值(借用 容器)`。运行 `./moraine zh run examples/zh-systems/borrow-owner.zh`。

## 0.205.0 · 容器可变借用

形参 `队列: 借用 可变 优先队列<整数>` 可修改队列，调用时传 `借用 可变 待办`。独占盒同理。一次调用中，同一容器只能有一个可变借用且不能同时只读借用。运行 `./moraine zh run examples/zh-systems/borrow-owner.zh`。

## 0.206.0 · 同类型列表批量追加

`名单.追加全部(来源)` 按顺序复制整数、文本或结构体列表。清空来源不会影响名单。禁止追加自身和修改正在遍历的目标。运行 `./moraine zh run examples/zh-systems/batch.zh`。

## 0.207.0 · 文本与整数集合、数值字典

主函数可使用 `集合<文本>()`、`集合<无符号整数>()`，支持添加、删除、包含、数量与清空。`字典<文本, 无符号整数>()` 也可使用无符号整数键，写入同键会覆盖，读取返回结果。见 `examples/zh-systems/batch.zh`。

## 0.208.0 · 整数列表过滤、映射和排序

`数列.过滤(保留)` 保序筛选，`数列.映射(加倍)` 调用同类型本地函数，`数列.排序()` 使用最小堆升序排列。三者都修改原列表，遍历期间禁止调用。见 `examples/zh-systems/transform.zh`。

## 0.209.0 · 跨通道轮转调度

工作槽位空出时，从上次领取的通道之后循环查找有等待任务的通道。每个通道内按入队顺序领取，完成顺序由运行时间决定。等待超时不取消任务。双通道示例见 `examples/zh-systems/schedule.zh`。

## 0.210.0 · 万项数据处理验收

运行 `./moraine zh run examples/zh-systems/pipeline.zh`。示例构造从 10000 到 0 的倒序列表，过滤零、升序排列，逐项核对并通过可变借用写入优先队列。最后只读检查最小值和总数。成功退出码为 0，无需数据库或代码工坊。

## 0.211.0 · 窗口布局与边框

`桌面.窗口宽度(窗口)`、`桌面.窗口高度(窗口)` 返回画布尺寸，失效句柄返回 -1。`桌面.边框(窗口, 左, 上, 宽, 高, 颜色)` 在指定范围内绘制一像素边框，最小 2×2，越界拒绝绘制。见 `examples/zh-systems/buttons.zh`。

## 0.212.0 · 独立控件事件循环

`桌面.控件事件(窗口, 毫秒)` 兼容 `等待事件` 的 0～6，并增加 7 窗内移动、8 失焦、9 请求重绘。移动时 `桌面.鼠标键(窗口)` 为 1 表示左键按住。失焦时应取消拖动。每次等待 0～250 毫秒。见 `buttons.zh`。

## 0.213.0 · 复选框与键盘焦点

`桌面.复选框(窗口, 左, 上, 边长, 选中, 聚焦, 底色, 强调色)` 接受 12～256 像素的边长。`命中复选框` 不包含右、下边界。`切换焦点(当前, 数量, 反向)` 支持 1～256 项，序号从零起。见 `examples/zh-systems/controls.zh`。

## 0.214.0 · 滑块与位置换算

`桌面.滑块(窗口, 左, 上, 宽, 数值, 聚焦, 底色, 强调色)` 高 24 像素，宽至少 32，数值为 0～100。`滑块值(左, 宽, 横坐标)` 把两端外的位置限制在端点。重绘前清除旧画面。见 `examples/zh-systems/controls.zh`。

## 0.215.0 · 交互灯光面板

[灯光面板源码](controls.zh) 在一个 SDL2 窗口中组合复选框、滑块和亮度预览。只绘制示例窗口，不调整系统亮度。单击左下角方框开关灯光，拖动右侧滑块调节亮度。Tab 切换焦点，方框聚焦时按空格切换，滑块聚焦时按左右键调整。失焦取消拖动，Esc 或关闭按钮退出。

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

## 0.216.0 · TCP 长度前缀记录

`网络.接收记录(连接, 限期)` 读取两字节大端长度和 0～1200 字节载荷，返回长度。`网络.发送记录(连接, 限期)` 发送当前数据缓冲，成功返回 0。失败后关闭连接。见 `examples/zh-systems/records.zh`。

## 0.217.0 · WebSocket 文本与二进制消息

`网络.接收消息(连接, 限期)` 返回 1 表示 UTF-8 文本，2 表示二进制，负数表示关闭或错误。用 `网络.数据长度(连接)` 取长度，`网络.发送消息(连接, 种类, 限期)` 发送当前缓冲。每条最多 1200 字节、64 帧（含控制帧）。见 `examples/zh-systems/session.zh`。

## 0.218.0 · WebSocket 双向关闭

`网络.关闭会话(连接, 1000, 限期)` 发出关闭帧，随后接收对端关闭，返回 -5 时释放 TCP 句柄。对端先关闭则自动应答。关闭后消息接口禁止继续写入。示例 `session.zh` 回送三条消息后主动关闭，整个会话共用 5 秒限期。

## 0.219.0 · 限长文件接收与原子提交

`文件.接收文件(连接, 目录, 文件名参数序号, 限期)` 使用本机参数确定新文件名，不覆盖已有目标。协议为四字节大端长度、最多 1 MiB 原始数据和结束字节 1。返回 0 表示成功，1 表示已提交但临时清理失败，负数表示失败。服务模式传参数需同时授权目录访问。见 `receive.zh`。

## 0.220.0 · 本机文件传输

[发送端](send.zh) 和 [接收端](receive.zh) 只使用 IPv4 回环 TCP。示例仅适用于可信本机测试，接收第一个连接，未提供身份认证、加密或摘要校验。结束字节表示发送端读完且文件元数据复查通过。发送成功不代表对端已经落盘，需要检查接收端退出码和文件内容。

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

## 0.221.0 · 浮点标量跨 C ABI

在受支持的 64 位目标上，`extern "C" fn factor(x:f32)->f64;` 对应 C 的 `double factor(float)`。调用仍需 `unsafe`。导出、头文件和标量库支持 f32 与 f64。内核及用户态受限配置仍禁止浮点。

## 0.222.0 · 核验 C ABI 库包

`./moraine cabi verify 目录` 检查目标平台、标量签名、文件清单和内容摘要，输出 `abi_sha256`。用 `--sha256` 对照独立留存的清单摘要。校验不会加载库，也不能证明库的来源或真实机器码签名。

## 0.223.0 · 打包第三方静态库

`cabi pack --archive measure.a --declarations examples/cabi/measure.mor --name measure --version 1.0.0 -o bundle` 生成头文件、静态库与清单并打印清单摘要。声明须由开发者对照 C 头文件审核，函数名使用包名前缀。只接受普通静态归档，使用本机目标。见 `examples/cabi/measure.c`。

## 0.224.0 · 锁定项目链接静态库

`project build --locked --c-bundle 目录 --abi-sha256 摘要` 要求显式声明 `ffi` 和 `unsafe`，逐项匹配项目及依赖里的外部声明，链接校验后的静态库副本。仅限本机可执行文件。摘要独立于 `moraine.lock`，应由构建配置另行固定。见 `examples/cabi/main.mor`。

## 0.225.0 · 中文项目调用 C 静态库

[计量示例](../cabi/main.zh) 调用 [C 函数](../cabi/measure.c) 验证 4 × 1.25 的结果为 5.0。生成的源码包只包含包装函数和声明。静态库另行存放，构建时显式传入清单摘要。普通 `zh run` 不加载原生库。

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

使用已有第三方库时，先核对头文件与 [声明文件](../cabi/measure.mor)，固定受信的 `abi.json` 摘要。上面在本机自行编译，直接使用打包输出的摘要。部署时不要从待验证的库包重新计算信任值。一次构建只接入一个标量静态库，函数名使用包名前缀。暂不支持可变参数、结构体传值、指针参数和动态加载。更改中文源码后重新执行 lower、检查生成的 main.mor 并重新锁定，再构建。
