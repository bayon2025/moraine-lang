# Moraine 包管理

## 社区包投稿与审核（0.159.0）

1. 作者执行 `moraine package pack --project ./my-lib -o candidate.morpkg`，再执行 `moraine registry review candidate.morpkg`，把源代码、测试、许可证、包文件和报告一起交给维护者。
2. 更新已有版本时，维护者执行 `moraine registry review candidate.morpkg --previous prior.morpkg`，检查包名、递增版本、文件列表、依赖锁、能力变更和摘要。静态检查不会执行代码，也无法替代人工审核和隔离测试。
3. 审核通过的包在[站点发布](REGISTRY.md)时加入 `--package candidate.morpkg`，由维护者签名。已发布版本禁止替换。个人仓库可以独立使用 registry publish。官方站点未开放匿名上传。
4. 使用方在空工程运行 `moraine registry sync`、`moraine search`，按名称和版本执行 `moraine add web@0.12.0`。先用 `moraine update web --dry-run` 检查变动。移除前清理对该包的引用，再执行 `moraine remove web`。

## 签名依赖编辑

已通过网络安装的项目可用 `moraine update web --online --dry-run` 先刷新签名缓存并预览，确认后运行 `moraine update web`。指定精确版本可用 `moraine update web@0.12.0`。使用别名时按别名操作。移除前先删除代码中的导入并准备项目，再运行 `moraine remove web --dry-run` 和 `moraine remove web`。显式指定仓库时同时传递 `--cache DIR --trust FILE`。编辑拒绝降级、来源切换、无关依赖变化和会使项目检查失败的改动。

[网络安装](INSTALL.md#网络安装)后，`moraine search` 和 `moraine add` 默认读取签名缓存。用 `moraine registry sync` 显式刷新，`--bundled` 可选择内置示例。源码和离线版保留原有默认行为。

0.125.0 起对签名缓存支持 `moraine add 名称@版本 --cache DIR --trust TRUST [--dry-run]`（先 `registry fetch`），保留仓库身份与精确锁；不自动更改旧依赖或授予能力。已有普通本地 vendor 不能自动转成签名快照。见[后端教程](BACKEND-TUTORIAL.md#8-从可信-https-扩展仓库安装不使用-sdk-内置归档)。

[完整开发者使用手册](USER-MANUAL.md#5-使用和发布扩展) · [独立签名仓库](REGISTRY.md)。SDK 签名索引与第三方包签名索引是不同信任域。

在已安装 SDK 的路径之外创建项目。已有项目须声明 capabilities 并通过原有锁校验。
下例中的 pricing 是一个用中文编写的普通包，源码见 [lib.zh](examples/zh-module-library/lib.zh)。

~~~sh
moraine new 商城 --zh
cd 商城
moraine add pricing --dry-run
moraine add pricing
moraine list
~~~

将 main.zh 改为

~~~text
导入 定价 "pkg:pricing"

函数 主() 返回 整数
    输出 定价.合计(6, 7)
    返回 0
~~~

运行 `moraine run --prepare` 输出 42，之后可直接 `moraine run`。
移除时先删掉导入和使用代码，运行 `moraine run --prepare` 同步生成入口，再执行
`moraine remove pricing`。原生项目编辑 .mor 后用 `moraine project lock` 同步。

| 命令 | 作用 |
|---|---|
| `moraine quickstart list` | 查看 SDK 随附的包和模板 |
| `moraine add mysqlrecords --dry-run` | 检查版本、间接依赖及项目缺少的声明权限，不发布改动 |
| `moraine add ./math.morpkg --dependency ./offset.morpkg --alias calc` | 安装显式归档及完整依赖，以 pkg:calc 导入 |
| `moraine add number@1.0.0 --cache ../cache` | 从显式本地普通缓存安装指定版本，省略版本时选最高版本，依赖不全则失败 |
| `moraine list` | 校验锁后显示直接依赖及间接依赖摘要 |
| `moraine remove calc --dry-run` | 验证删除是否会破坏编译或中文草稿 |
| `moraine remove calc` | 按别名移除包和它的私有依赖子树 |

这些命令支持 `--project DIR`。add 按精确版本写入清单，不升级同名依赖，不修改权限。
权限提示仅依据声明，用 `moraine project capabilities --locked` 查看实际导入后的编译审计。
安装不执行包代码。缓存中的归档按内容验证，不代表签名；签名仓库继续使用
`package resolve --trust`。快捷编辑仅支持新项目和归档安装的项目，不改写 resolve 管理的快照或手工路径包。

编辑先在临时副本内检查再替换依赖、清单和锁，普通写入失败会尝试回滚。
请勿同时编辑同一项目。中途强制退出可能留下 .moraine-resolve-lock 和 .moraine-backup-*，
先检查恢复文件和锁状态，不要直接覆盖。


## 第三十六批 · 搜索、发布和升级

`moraine search` 列出 SDK 随附的包，`moraine search mysql` 按包名模糊查找，忽略大小写。加 `--cache DIR` 后只查指定缓存，按包名分组、版本从高到低显示。`--json` 返回含 name、version 和 source 的数组。SDK 中的 orm 是通用模型示例，商城模板另有按商城模型生成的专用 orm。

### 用两个工程试用中文库

在空目录创建 `author/moraine.json` 和 `author/lib.zh`，把以下内容分别写入两个文件。

~~~json
{"version":1,"name":"pricing","package_version":"0.1.0","entry":"lib.mor","capabilities":[]}
~~~

~~~text
模块
公开 函数 合计(数量: 整数, 单价: 整数) 返回 整数
    返回 数量 * 单价
~~~

~~~sh
moraine publish --project author --cache ./cache --dry-run
moraine publish --project author --cache ./cache
moraine search pricing --cache ./cache
moraine new client --zh
moraine add pricing --alias calc --project client --cache ./cache
~~~

把 `client/main.zh` 改为以下代码。

~~~text
导入 定价 "pkg:calc"
函数 主() 返回 整数
    输出 定价.合计(6, 7)
    返回 0
~~~

运行 `moraine run --project client --prepare` 输出 42。在作者工程把版本改成 0.2.0、返回表达式改成 `数量 * 单价 + 1`，然后运行以下命令，最后一条会输出 43。

~~~sh
moraine publish --project author --cache ./cache
moraine update calc --project client --cache ./cache --dry-run
moraine update calc@0.2.0 --project client --cache ./cache
moraine list --project client
moraine run --project client
~~~

### 版本和信任范围

- `publish --cache DIR` 只写本地普通缓存，不上传、不签名。缓存目录放在作者工程之外。命令在临时目录检查待发布的归档和精确依赖，间接依赖需要先发布。同名同版本的内容不可替换。
- 包清单需要精确的 package_version。中文插件在临时目录把同名的独立模块 .zh 转成 .mor，无需手动生成入口。若已有 .mor，内容必须与本次生成结果一致。中文模块暂不导入其他普通包。原生包可携带锁定到内容摘要的依赖。
- `update 别名` 默认从 SDK 选择版本，`--cache DIR` 改用指定缓存。省略版本时选择最高版本，包括跨主版本。指定版本时必须精确匹配。不降级，不接受同版本不同内容，不修改项目权限。建议先用 `--dry-run` 查看版本变化。升级会检查锁、原生工程与磁盘上的中文草稿，并保留原导入别名。仅支持普通归档安装的直接依赖。
- 已导入的签名缓存可用 `moraine search --cache ./signed-cache --trust ./trust.json` 验签查询。签名快照仍用 `registry publish` 生成，签名依赖仍用 `package resolve --trust` 管理，详见[签名仓库](REGISTRY.md)。本地普通缓存不提供发布者身份保证。

## 创建工程

```sh
work="$(mktemp -d)"
./moraine project init --project "$work/my-app"
./moraine project run --project "$work/my-app"
./moraine project init --project "$work/my-lib" --template library
```

app 模板可直接运行，library 模板提供 `pub fn` 入口供其他项目导入。init 只接受新的或空的普通目录；即使再运行一遍也不会覆盖已有文件。

## 使用一个本地包

```sh
cp -R examples/package-demo "$work/demo"
./moraine project lock --project "$work/demo"
./moraine project run --locked --project "$work/demo"
```

示例的根清单声明 `"math":{"path":"vendor/math","version":"1.0.0"}`。根源码写 `import math "pkg:math";`，可使用 math 清单入口的公开函数；math 再声明 `vendor/offset` 的2.0.0版。包的位置只来自清单，不接受 URL、~、父目录、绝对路径或链接；每一级只给自己声明的依赖起别名。普通相对导入不能跨包或跳过声明，`pkg:math` 只引用包入口，不开放任意内部文件路径。

锁以相对路径、规范化清单、源码内容和传递依赖生成 SHA-256 内容指纹。复制整个工程到另一目录，重算锁应逐字相同。普通 check/build/run 不改锁；加 `--locked` 时，缺锁、版本不匹配或源码改动就拒绝。修改包后先审查差异，再显式 `project lock`。SHA-256 内容对应关系不是软件签名或安全审计。只支持已放好的包，不联网下载、不执行安装脚本。框架限制最多16个依赖、8层、64份源码以及4 MiB源代码。

## 格式化

```sh
./moraine fmt --check "$work/demo/main.mor"   # 有差异返回1，不写
./moraine fmt "$work/demo/main.mor"           # 显式改文件
./moraine fmt --check "$work/demo/main.mor"
```

格式器以固定四空格布局，保持注释和字符串字面量文本，检查 token 回读及语法，不要求包导入已经解决。语法错误整个输入批次不写；格式完成后再次运行应无差异。它不是类型检查；继续用 `project check` 验证语义。格式改变源码字节，因此旧内容锁失效，重锁前应检查 diff。

## 用户态目标（Linux）

把示例另复制到干净目录，在该副本的 `moraine.json` 把 `entry` 改成 `user.mor`，保留同一个 math 和 offset：

```sh
./moraine project lock --project "$work/user-demo"
./moraine project build --profile user --locked --project "$work/user-demo"
# 使用已构建的 kernel.elf，并传入实际应用：
./moraine bare console kernel.elf --app "$work/user-demo/.moraine/package-demo.morapp" --ram-mib 8
# 串口输入 user，最后输入 exit。
```

`user` 目标产出离线链接的 MAPP，仍受独立用户 ABI 限制。包解析只在编译阶段发生，QEMU 不读取宿主的 vendor 目录。没有 registry、远程包、版本范围、任意外部路径和自动依赖安装；0.19 当时未把本地包工作区集成进编辑器或 SDK 清单；0.42 已支持 LSP 的本地包解析。

## 0.42：独立归档、安装与验证

以前可以直接放置 vendor 源码。现在也可以把自己开发的包独立打包，再从归档安装给另一个工程，不需要复制作者工程。完整例子（新临时目录）：

```sh
SDK="$(pwd)"  # 在 SDK 根目录运行
work="$(mktemp -d)"
cp -R "$SDK/examples/package-archive-demo" "$work/demo"
cd "$work/demo"
"$SDK/moraine" package pack --project offset -o offset.morpkg
"$SDK/moraine" package verify offset.morpkg
"$SDK/moraine" package install --project math --alias offset offset.morpkg
"$SDK/moraine" package pack --project math -o math.morpkg
"$SDK/moraine" package install --project app --alias math math.morpkg offset.morpkg
"$SDK/moraine" package tree --project app
"$SDK/moraine" package list --project app
"$SDK/moraine" project lock --project app
"$SDK/moraine" project test --locked --project app
"$SDK/moraine" project run --locked --project app
```

实际原生输出 `answer=42`。app 使用 `math@1.0.0`，math 使用 `offset@2.0.0`；两份归档相互独立。安装前需在目标 manifest 声明 alias、`vendor/<包名>` 与精确版本；不自动改 manifest，不覆盖已有安装，也不替用户更新 lock 或能力。先审阅代码与内容指纹，再显式 lock。重复安装相同内容仅验证；内容已变化则拒绝。math 归档记录作者打包时的 offset 传递图 SHA-256，同版本不同内容也拒绝。可把两份 `.morpkg` 留作离线包缓存，安装到不同项目；不需要服务器或共享全局缓存。

- `package verify` 输出 JSON：归档格式、名、版本、文件数、包内容 SHA-256（包括 pins）、归档文件 SHA-256、依赖内容 pins；独立 verify 不宣称已验证未提供的依赖归档。
- `package list` 展平图（格式1，项目和包路径、名、版本、图 SHA256）；`package tree` 为按 alias 嵌套的 JSON 图。
- 不压缩、不执行安装脚本、不接受链接/路径逃逸/数据文件。仅源码和 manifest，作者先安装好自身依赖才能 pack。包格式有严格大小与深度限制，未支持平台二进制及数据资产。不是签名和来源信任；不执行代码之前仍需读源码、核验独立可信哈希/签名（签名机制后续设计）。
- 包写入当前工程 vendor 临时目录，校验通过后独立 alias 子树原子发布；普通失败不会覆盖已有内容。进程崩溃可能留下隐藏暂存/锁；确认无安装进程后人工检查，不自动删除。只保证合作工具间串行，不是对具有同一目录写入权限的恶意程序防护。
- 普通项目能力审计以根 manifest 为准，依赖自己的 capabilities 不授予主程序权限。包安装后普通编译检查内容标记，`--locked` 固定项目完整图；锁与标记都不是签名。

下一阶段路线：版本范围与冲突解析、可审计的共享缓存/离线索引，再逐步加入显式 Git 获取、来源签名/可信 Registry、稳定的发布/兼容政策、分层标准库与跨平台验证。目前无远程下载、自动更新、全局缓存或脚本。


## 0.43：共享本地缓存、范围和显式更新

真实示例：两份独立 `number` 源码包（1.0.0/1.1.0），两个不同 app 共用同一个缓存，不依赖作者目录。请在 SDK 根目录运行：

```sh
SDK="$(pwd)"
work="$(mktemp -d)"
cp -R "$SDK/examples/package-resolver-demo" "$work/demo"
cd "$work/demo"
"$SDK/moraine" package pack --project number-1 -o number-1.morpkg
"$SDK/moraine" package pack --project number-2 -o number-2.morpkg
"$SDK/moraine" package cache-add --cache cache number-1.morpkg
"$SDK/moraine" package resolve --project app --cache cache
"$SDK/moraine" project lock --project app
"$SDK/moraine" project run --locked --project app  # value=42

"$SDK/moraine" package cache-add --cache cache number-2.morpkg
"$SDK/moraine" package cache-list --cache cache
"$SDK/moraine" package resolve --project app --cache cache  # locked, 保持1.0.0
"$SDK/moraine" project run --locked --project app  # value=42

cp -R "$SDK/examples/package-resolver-demo/app" "$work/app2"
"$SDK/moraine" package resolve --project "$work/app2" --cache cache
"$SDK/moraine" project lock --project "$work/app2"
"$SDK/moraine" project run --locked --project "$work/app2"  # value=43

"$SDK/moraine" package resolve --project app --cache cache --update
# 旧 moraine.lock 保持不变，--locked 此时拒绝旧锁；看过 diff 后主动重新锁定。
"$SDK/moraine" package tree --project app
"$SDK/moraine" project lock --project app
"$SDK/moraine" project run --locked --project app  # value=43
```

| 约束 | 含义 |
|---|---|
| `1.2.3` | 仅 1.2.3 |
| `^1.2.3` | >=1.2.3，<2.0.0 |
| `^0.2.3` | >=0.2.3，<0.3.0 |
| `^0.0.3` | >=0.0.3，<0.0.4 |
| `>=1.2.0 <1.5.0` | 左闭右开 |
| `~`、`*`、`||`、预发布和 build metadata | 尚不支持 |

缓存为明确选定的目录，命名为归档 SHA-256 的文件，每次读取复核文件与归档，拒绝同名同版本的不同内容；无需额外软件或服务，不会自动获取远程依赖。只对新项目或已受管理的 vendor 快照使用 resolve；不会覆盖手工 vendor 或损坏/修改过的受管理快照。更新时旧归档仍须在缓存内以核验旧内容。已有 exact/path/显式归档 install 工程可以继续照原流程；不自动迁移。

根依赖按 alias 排序、候选版本数值降序并有界回溯，整棵图同一个包名只能使用一个精确内容；作者打包时的传递内容 pin 保持不可替换。菱形依赖冲突明确拒绝或回溯，不会悄悄并存两版。新版项目锁包含每个包的实际版本、相对路径、archive/content/graph SHA-256；与同一缓存一起可在无 vendor 的新目录重建旧选择。源改动、能力声明或依赖选择变化后仍须显式重锁，包自身权限不能替根项目授予。JSON 输出适合 IDE 读取。没有远程 Registry、预发布、自动下载、脚本、签名或完整 SAT 求解，故仍非成熟包生态。

后续阶段：分层标准库和跨平台/API稳定策略；受控 Git 获取、来源签名/可信 Registry；再开放包发布、依赖生态及生产兼容测试。先把本地缓存、锁与依赖冲突可靠地打牢。

## 中文前端固定依赖预览（0.65）

复用普通包归档、包源哈希、精确版本和普通锁。示例 examples/zh-package-demo，完整指令见 START.md。中文别名只导入 manifest 定义的 pkg:alias，公开函数使用原生 ASCII 名；根权限只许当前实验的 stdout/stderr/heap，不新增网络等权限。


## 已检查的普通源码接口与版本比较（0.72 预览）
- moraine package interface ROOT.morpkg [--dependency DEP.morpkg ...] 只取用户明确提供的canonical归档，实际验 archive content/递归依赖pins/graph limits，隔离临时树校验，按普通被导入包入口走真实编译器/hosted profile和根cap审计。无代码执行、链接、安装、网络、项目锁写入。根必须有明确capabilities与精确版本；普通源码包不能从入口导出 C ABI。所有加载模块真实类型检查，未导入的备用源按内容校验但不宣称编译。缺归档、版本/pin不合、未知格式、无效源、缺权限或无法表示的接口均报错，不给兼容结论。此处仅验证完整性，签名仓库/来源信任仍是独立显式流程。
- 输出规范化 JSON format=1, kind=moraine-source-interface-preview。元数据包含 SDK 版本、实际 checked target、package/version、archive_sha256、递归 graph_sha256、dependencies（安装槽、包名、精确版本、实际graph摘要）；interface 包含按名称排序的 pub 函数、泛型位置域与每一个有限具体类型参数实例、按原顺序的参数类型/返回、公开名义类型及签名实际引用的外部名义类型（稳定身份为包安装槽|包名|entry或source:相对模块|符号名）、enum顺序及其标量载荷、owned struct字段顺序/所有者种类、根declared/actual required capabilities。参数名/源码位置/实现/临时mN编号不是签名。公开结构类型只是现有 pub enum/owned struct；私人类型或未来未知类型拒绝/不比较。非泛型实例 type_args=[]；泛型定义支持现有1/2参数有限域，规范化成完整笛卡尔积实例，不是任意泛型型变。
- interface_sha256 = SHA256(canonical JSON {format,kind,package,interface}); 不含 version、graph/archive 内容摘要、SDK版本或目标路径，内容/版本变化但签名与权限不变时接口摘要相同。actual declared/required 权限属于合同，扩大则摘要变化。依赖pin变化单列复核，不直接计作签名变化；引用的外部名义类型形状变化仍是破坏变更。
- moraine package compare OLD.morpkg NEW.morpkg [--old-dependency ...] [--new-dependency ...] 对双方重新执行相同检查，仅接受归档，不接收可被伪造的接口JSON。要求相同包名，新版本不得早于旧；同精确版本不同内容拒绝。输出 classification（interface-unchanged、compatible-additions、compatible-with-review、breaking）及 breaking/additions/review；新增函数/类型或扩域且旧实例不变视为源码接口新增；删除/签名类型与借用模式变更、枚举变体增删/重排（旧穷尽匹配）、owned struct字段/顺序变化、declared/required权限扩大一律 breaking；权限缩小、依赖内容变化、泛型域变化作为独立review证据。旧实例不变的扩域仍可兼容。接口未变也可能有依赖review。Exit0非breaking，3 breaking，1校验或编译错误；命令不自动确定SemVer bump、升级、重新锁定或授权。仅证明当前支持的源码调用合同，不证明行为、链接、稳定C ABI、平台全覆盖或可信发布。最大16归档/已有64文件4MiB源码与512泛型实例限制，以及2048公开函数实例/256公开类型/2MiB报告限制；超限失败关闭。

0.74 普通接口签名识别有限 affine `outcome<string_utf8,u8>`；报告 schema 1
不变。拥有结果是新类型，不是旧 scalar outcome 的可兼容替换。声明及实际
heap 能力会审计；源级比较不保证运行行为或内部 ABI。真实独立包与消费者见
examples/owned-result。

0.75 接口报告将三个具体向量拥有结果的完整类型名包含在普通签名中；即使
descriptor布局相同，改变返回/参数载荷元素类型也判定 breaking，根heap审计
不由包授权替代。旧0.72 scalar与0.74字符串接口摘要保持不变。

0.77 名义拥有结构成功的结果类型采用结构化 type contract：
`{"owned_outcome":{"ok":{"nominal":"slot|package|module|Type"},"err":"u8"}}`。
引用实际公开拥有结构并记录其有序字段 shape；相同布局、不同名义身份不兼容，
改字段元素类型或顺序亦是 breaking。通过限定别名导入的外部名义类型保留其
真实所属包与模块身份，改本地别名不改变摘要。旧标量/具体owner结果的签名
仍为原有字符串且摘要不变。schema 1 预览扩展，不暗示固定二进制 ABI。

0.78 支持公开无载荷错误枚举。接口中的 `owned_outcome.err` 或新结构化
`outcome.err` 指向真正名义身份及有序枚举 shape，改变错误集合（含新增变体）
判定 breaking：原穷尽调用方必须更新。旧报告的标量和u8结果表示/摘要保持不变；
改导入别名而不改实际声明不改变接口摘要。新增 schema 1 预览表示并非 ABI 冻结。

## 0.190.0 公开特征兼容性

接口清单的 traits 记录入口公开特征、各方法的结果类型和每种数值类型绑定的公开函数。方法的唯一参数固定为 Self。删除特征、方法、已有实现类型或改变返回类型属于破坏性变更。更换实现绑定以及增加实现类型列入 review，后者会扩展下游泛型函数需要检查的类型范围。新增特征、方法列为新增项。受限数值特化集合以 closed-numeric 及具体类型记录。不含公开特征的原有常规包保留原指纹结构。详见[示例](examples/zh-systems/README.md)。

## 0.195.0 工程检查报告

`moraine project audit --project . --locked` 校验本机锁定工程，成功时以 JSON 输出 graph_sha256、dependencies、capabilities、test_cases 等字段。依赖中的 archive_verified 指已安装归档的内容摘要校验，不证明发布者身份。源码、生成入口、锁定依赖或权限校验失败时以非零状态退出。报告不执行测试或检查数据库可用性。
