# 中文后端业务实验：工单流转与项目预算

## 有界队列和连接复用（0.151.0）

重新生成工单、预算或 zh-admin 服务后，可在启动进程时设置 `MORAINE_WORKER_QUEUE=1`。默认仍在工作进程满载时立即拒绝。以下命令从源码根目录运行。

~~~sh
MORAINE_WORKER_REUSE=1 MORAINE_WORKER_QUEUE=1 python3 examples/backend-labs/sustained.py --lab both --workers 4 --duration 60 --rate 48 --rows 3000 --batch 8
~~~

`网络.分派请求` 在创建工作进程前最多保留四条已解析的完整请求。队列独占连接，使用独立于收包槽的空间。每条最多等待 100 毫秒，出队时按当前会话重新解析与授权，原请求只计一次限流。此时间不包含数据库执行和响应传输。满队或到期返回 503，停机时关闭未分派的连接。开启指标后可查看 queue_enter、queue_ready、queue_timeout、queue_full 和 queue_shutdown。queue_ready 表示交回解析器，业务成功需核对响应及数据库。

两套独立练习项目使用中文路由、已锁定 Web 扩展、各自生成的 ORM 扩展、独立模型和原生 MySQL。共享的 service.zh 只负责认证、服务生命周期、数据库就绪与工作进程边界；tickets.zh 和 budget.zh 是不同业务代码。生成器不访问网络或数据库，不覆盖已有目录。

## 新建项目

已核验并安装 Moraine 0.151.0（安装及可信源见[后端入门](../../BACKEND-TUTORIAL.md)）。准备 Python 3.11/3.12、原生编译工具链、Oracle MySQL 8.x 开发库和服务端、OpenSSL；HTTPS 另需受维护的 Nginx。无需 clone SDK 或编辑 SDK 文件。

在独立工作目录中执行，确保 PATH 上 `moraine` 是刚核验的安装版本：

```sh
moraine --version
moraine doctor
SDK="$(dirname "$(command -v moraine)")"
mkdir -p "$HOME/moraine-work"
cd "$HOME/moraine-work"
python3 -E -s -S -B -X pycache_prefix=/dev/null "$SDK/examples/backend-labs/create.py" tickets ./tickets
python3 -E -s -S -B -X pycache_prefix=/dev/null "$SDK/examples/backend-labs/create.py" budget ./budget --workers 4
cd tickets
moraine list
moraine web routes --list
moraine project build --locked
```

生成器通过真实 CLI 导出当前 SDK 的 Web 包（0.151 附带 Web 0.11.0）、生成项目自己的 ORM（tickets 0.20.0 / budget 0.21.0），验包安装、依赖锁、中文路由和源码检查。两份项目各有 main.zh、models.json、schema.sql、routes.json、moraine.json 和 moraine.lock；SDK 不会被修改。ORM 版本号是本项目的数据模型包版本，不是公共包市场的发行号，两个不同内容不要合用一个包名+精确版本的公共归档。

在每个项目目录按[私有练习 MySQL 与配置](../../BACKEND-TUTORIAL.md#5-专用数据库与私有配置)启动**各自独立**的练习数据库并导入自己的 schema.sql。使用不同私有 socket、账号/密码与私有配置文件。不要将两个实验接到业务数据库。用 `moraine web account-token` 分别创建 admin/reader 的高熵登录凭据，配置仅保存 account 摘要，登录凭据不入 Git。运行示例：

```sh
./.moraine/tickets "$HOME/.config/moraine-tickets/admin.json"
# budget 项目用 ./.moraine/budget 和该项目自己的配置
```

首行是本机监听端口。另一终端设 `base=http://127.0.0.1:实际端口`，按[登录验收方法](../../BACKEND-TUTORIAL.md#6-运行登录与验收)取得会话 SESSION，所有业务请求使用会话而非原始登录令牌。以下示例发出的均是合成数据；不要在共享系统暴露真实凭据。

## 工单队列与状态流转

| 方法与路径 | 作用 |
|---|---|
| POST /queues | 管理员创建队列，id、name |
| POST /tickets | 管理员创建工单，id、queue_id、title、status=1、priority 1..5 |
| GET /tickets?page=1&limit=10 | 统一分页 |
| GET /tickets/:id | 详情 |
| PUT /tickets/:id | 管理员流转，from、to，必须 1→2 或 2→3 |
| GET /tickets/open?queue_id=1&min_priority=2&limit=10&offset=0 | 同队列、状态1或2、优先级下限，优先级降序后id稳定排序 |
| GET /queues/tickets/:id | 关联工单（有界分页，offset） |

```sh
curl --noproxy '*' -H "Authorization: Bearer $SESSION" -H 'Content-Type: application/json' -d '{"id":1,"name":"开发支持"}' "$base/queues"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" -H 'Content-Type: application/json' -d '{"id":1,"queue_id":1,"title":"登录问题","status":1,"priority":5}' "$base/tickets"
curl --noproxy '*' -X PUT -H "Authorization: Bearer $SESSION" -H 'Content-Type: application/json' -d '{"from":1,"to":2}' "$base/tickets/1"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" "$base/tickets/open?queue_id=1&min_priority=2&limit=10&offset=0"
```

状态 1 待处理、2 处理中、3 已完成。重复或陈旧旧状态提交 409，非法跳转 400；当前实现将未匹配记录和陈旧状态都作为 409，由客户端随后读取详情区分。只有管理员可修改，reader 403；非法外键/重复主键 409，校验失败 400。

模型显式 opt-in `"compare_set":"status"`（非外键 i32 字段），生成 ORM 公开函数 `模型.比较更新工单状态(连接, 编号, 旧状态, 新状态)`。单条 prepared SQL 形态为 `UPDATE support_tickets SET status=? WHERE id=? AND status=?`；值全部绑定，SQL 守卫只允许这个同列条件形态，不放宽任意 WHERE、OR、表达式或多列条件更新。1 表示确实修改，0 表示没有匹配旧状态。业务允许的流转仍由应用判断；普通更新接口未暴露给用户。并发相同旧状态最多一条成功。现不支持 LIKE、全文检索或按工单所有人行级授权；组合筛选不是模糊搜索。

## 预算与支出记账

金额一律为整数分，初始预算 0..100000000 分，单笔支出 1..100000000 分，不使用二进制浮点来表示人民币。没有涉及真实支付；这是合成内部账目练习。

| 方法与路径 | 作用 |
|---|---|
| POST /budgets | 管理员创建预算，id、name、balance |
| GET /budgets/:id | 预算详情（剩余余额） |
| GET /budgets?page=1&limit=10 | 统一分页 |
| POST /expenses | 管理员记支出，id、budget_id、title、amount |
| GET /expenses?page=1&limit=10 | 统一分页 |
| GET /expenses/:id | 支出详情 |
| GET /budgets/stats/:id | 实际 SQL COUNT/SUM 聚合 |
| GET /budgets/expenses/:id | 关联支出列表（offset） |

```sh
curl --noproxy '*' -H "Authorization: Bearer $SESSION" -H 'Content-Type: application/json' -d '{"id":1,"name":"研发预算","balance":1000}' "$base/budgets"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" -H 'Content-Type: application/json' -d '{"id":1,"budget_id":1,"title":"测试设备","amount":300}' "$base/expenses"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" "$base/budgets/1"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" "$base/budgets/stats/1"
```

剩余余额 700、聚合 count=1,sum=300。重发 id=1（即使改变金额）返回409并回滚该次扣减；余额不足返回409；两个并发支出不能超扣。这里提供数据库原子性与冲突检查，不承诺自动 HTTP 幂等重放、审计、财务合规或可直接实际记账。

## 运行和修改

应用源 `main.zh` 可直接修改，新增路由：

```sh
moraine web routes --write
moraine zh prepare --project . --locked main.zh
moraine project build --locked
```

生成时 `--workers` 可选 1..8，默认 2。它只决定编译生成的 `网络.worker_start_bounded(服务, 客户, n)` 中的 n；修改源码后重新 prepare/build/restart 即生效。不要将它当无限线程池或自动扩容。在已验证单线程父进程模型中每个业务请求独立工作子进程、连接到自己的 MySQL 连接、拥有自己的事务。父进程不连接数据库、不保留子 socket。工作槽已满立即返回 503；健康和认证不会被慢 SQL 阻塞，/ready 需业务工作槽，满载快速 503。旧 `worker_start` 仍限 2。全局认证前请求限速与会话边界不变。需要按数据库最大连接数和内存选择有界配额；当前没有请求排队、跨进程持久连接池、异步 I/O 数据库驱动或 TLS 负载平衡。

服务仍可通过 `moraine web serve` 本机 HTTPS 反向代理运行，参见[HTTPS 章节](../../BACKEND-TUTORIAL.md#7-本机-https-和故障诊断)。用真实证书链、CA 和独立配置，禁止跳过证书验证；仅测试回环，无公网承诺。修改 worker 数也必须重新编译和重启服务。

## 性能测量方式

同一脚本、每次新 HTTP 连接、固定 40 次 GET，分别并发 1 与 4；使用真实 lab 数据及合法会话。请求前允许现有 64/s 全局限速窗口清空。每次失败状态（含503）单独计数，不计作成功吞吐。p50/p95/p99 只基于200且可解析 JSON 的响应；成功样本很少时百分位没有代表性。命令：

```sh
# 无数据库工作槽：纯 health
python3 -E -s -S -B -X pycache_prefix=/dev/null "$SDK/examples/backend-labs/measure.py" "$base" /health --count 40 --concurrency 1
# 真实分页：设置仅本次进程临时环境变量，避免在命令行写原始令牌
MOR_BENCH_TOKEN="$SESSION" python3 -E -s -S -B -X pycache_prefix=/dev/null "$SDK/examples/backend-labs/measure.py" "$base" '/tickets?page=1&limit=10' --token-env MOR_BENCH_TOKEN --count 40 --concurrency 4
```

使用预算 HTTPS 地址时改路径为 /budgets/stats/1，另加 `--ca "$CA"`，不得忽略 CA。

可用固定速率进行更具解释性的短持续负载：`--count 240 --concurrency 4 --rate 40`，计划每25ms发出一个请求，总约6秒。结果报告计划速率、实际尝试/成功速率、全部状态及成功 p50/p95/p99；从计划到完成计延迟（含客户端排队），不隐藏排队等待。若服务已到达容量或速率上限，429/503 单独统计，不自动重试。此入口限制最多512请求、1..16 客户线程和1..64/s定速，仅适用于本机授权测试。测量只允许回环地址，固定 GET，避免写入或真实服务压力。测试记录见 [VALIDATION](../../VALIDATION.md)。这些短连数据用于定位瓶颈：每批40次可能短于一秒，短时成功数除以耗时可高于64/s，但监听器仍执行全局64/s入场限制（含健康/鉴权），绝不能把短时比率称为持续吞吐。也不等于长期高负荷、外部网络、集群或生产容量认证。

独立验收命令（需要真实 Oracle MySQL 8/Nginx，隔离测试机）：

```sh
PYTHONPATH=tests python3 -B -m unittest -v test_backend_labs
```

缺少实际依赖会显示跳过，严格 Linux full gate 则明确失败，不能把跳过算成完整验证。测试从独立安装器安装新SDK，生成两个不同工程、两个数据库及各自权限，完成真实性能、状态流转和回滚验证并清理。


### Optional Go health baseline (transport only)

If an already installed Go toolchain is available, save this tiny loopback server as main.go in a fresh temporary directory, then build with the locally installed standard library (no dependency downloads). It intentionally has no auth, SQL, worker cap or TLS:

```go
package main
import ("fmt"; "net"; "net/http")
func main() {
  l, err := net.Listen("tcp", "127.0.0.1:0")
  if err != nil { panic(err) }
  fmt.Println(l.Addr().(*net.TCPAddr).Port)
  mux := http.NewServeMux()
  mux.HandleFunc("/health", func(w http.ResponseWriter,r *http.Request) {
    if r.Method != "GET" { w.WriteHeader(405); return }
    w.Header().Set("Content-Type","application/json")
    w.Header().Set("Connection","close")
    w.Write([]byte("{\"ok\":true}"))
  })
  if err = http.Serve(l,mux); err != nil { panic(err) }
}
```

```sh
mkdir -p cache
GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GO111MODULE=off GOCACHE="$PWD/cache" go build -o go-health main.go
./go-health
```

Use printed port and the same measure.py /health commands. Stop Ctrl+C, remove only the temporary directory created for this comparison. The historical sample used the already installed Go 1.16.4. It cannot substitute for matching MySQL workload or modern Go/Rust production benchmarking.

## 持续读写混合基准（0.128.0）

`sustained.py` 是专门的验收工具，而不是对已有服务发送写请求的通用压测器。它不接收数据库连接参数，不探测既有数据库，不使用已有业务记录。普通用户运行时，工具自己启动无 TCP 的私有 Oracle MySQL 8 fixture、生成临时项目、独立数据库和随机账号，使用刚核验过的 SDK 编译并启动真实回环服务，以及临时 CA 的已验证 HTTPS。每个阶段用自己的数据库和初始数据，结束关闭自己创建的服务、数据库和临时目录。

```sh
SDK="$(dirname "$(command -v moraine)")"
# 两项目分别对比 4/8 workers，共4阶段各60秒；默认48次/s计划到达、20%写。
nice -n 5 python3 -E -s -S -B -X pycache_prefix=/dev/null \
  "$SDK/examples/backend-labs/sustained.py" \
  --lab both --workers both --duration 60 --rate 48 --rows 3000 --batch 1
```

需要真实 Oracle MySQL 8 服务端和开发库、可用 Nginx TLS、OpenSSL 与 SDK 原生编译工具链。每次完整实验约4分钟再加安装/生成/编译准备，不启动系统默认 Nginx 或 MySQL，无公网、不使用生产证书。可以仅指定 `--lab tickets` 或 `--lab budget`、`--workers 4` 或 `--workers 8`；单阶段 60–600 秒、1–48次/s、2000–5000条初始记录、最多8客户端线程。可选 `--batch 8` 每组8个同时按同平均速率到达（microburst）；默认 `--batch 1` 是平滑定速。两种不能混为相同负载形态。服务原有 64/s 限速不变。

实际工作负载是确定性的：80% 读（详情、分页、组合筛选/聚合和关联），20% 写（工单真实原子状态流转，或预算真实事务支出）。工单每个写操作使用不同的已存在开放工单；预算初期的账目与预算余额一致，每笔新支出不同ID。所有响应状态都记录，429/503 不重试、不计入成功率，异常状态则标记验收失败。结束时实际查询数据库确认状态流转数或支出行数、金额总和与成功响应完全对账，并确认预算余额+全部支出守恒。

逐阶段 JSON 报告：

- 真实请求数、成功/429/503、实测耗时、计划与实际成功速率；所有成功、读、写分别报告 p50/p95/p99（从计划到应答，含客户端等待）。
- 每秒采样本次服务进程树（TLS 含本次代理）的合计 RSS（KiB）和 ps CPU百分比；同时采样本次私有 MySQL RSS/CPU，以及本应用账号的真实连接数。前、后、中位和峰值均保留。RSS 合计可能重复计算共享页；1Hz 采样不能捕获所有短命 fork worker 或瞬时CPU；CPU百分比是采样快照而非精确累计CPU时数。另外报告私有MySQL进程在本阶段的累计CPU时间差（含监控查询）。
- 负载后应用连接归零、/ready 恢复，关闭服务核对当时仍在本次进程树中的PID与启动时间身份均已退出，确认回环端口不再监听，随后清理私有 DB。异常中止不会自动重放可能已提交的写入。

这不是高可用、生产容量认证或长时间稳定性保证。数据与结论见 [验证记录](../../VALIDATION.md)；低优先级同机实验避免过度占用日常开发机器。

### 历史路线（0.128.0）

平滑负载和分组突发应分别观察；加大工作数并不会让低于现有容量的平滑负载更快。当前每个业务请求都会 fork 并建立独立 MySQL 连接；读取与写入的长尾差异只能先量化，不能不经分阶段剖析便归因。保持当前会话父进程、权限快照与事务安全不变，下一阶段可以按独立验收推进：

1. 添加不含请求正文/令牌的分阶段耗时和有限工作槽、连接和拒绝计数，区分等待、fork、连接、SQL及提交。
2. 设计受监督的固定子进程池，每个子进程独占持久连接，连接归还前验证事务/会话状态。父进程始终不初始化 MySQL；已认证请求的受限结构与独占流必须安全交接，而不是共享父进程现有 DB 句柄。
3. 有界待处理队列和明确 deadline，过载仍快速且可观察地拒绝，不自动重放可能已提交的写。测试异常子进程、断开、队列到期、会话注销、停机与回收。
4. 使用相同数据和读写比例，做更大的长时间负载、真实CPU累计和RSS/PSS/连接数测量，再与采用明确相同连接/耐久/权限策略的 Go/Rust 服务公平比较。

复用模式下，每个工作进程拥有一个单连接池。运行上述压测时同时设置 MORAINE_WORKER_QUEUE=1 和 MORAINE_WORKER_REUSE=1。


### 0.129.0 阶段诊断

持续负载工具自动在隔离的服务管道启用 `MORAINE_WORKER_METRICS=1`。输出 `observed_stage_metrics` 汇总固定指标每阶段的观察事件、调用次数、失败次数、耗时总和（微秒）；含启动/就绪/负载/结束阶段，非单纯压测窗口。可区分 worker 容量、收包容量、全局限流及数据库阶段失败；数据库打开含连接参数/端点校验及池创建，step 含执行及逐行读取，不等同 SQL 条数。提交/回滚指显式事务结束调用，未知提交状态仍不可自动重试。子进程总时长从 fork 子分支启动至调用 finish，不包括父侧收包和派发，也不等同客户端延迟。

详细字段、默认兼容及非阻塞最佳努力语义见 [Web 部署阶段诊断](../web/README.md#可选阶段诊断)。丢失事件不可补造，不把观察数量当完整审计记录。诊断不增加吞吐或排队；0.128 的微突发结论仍保留，本地新版本的排队结果见页首。


同样的实际新装 0.129.0 工单微突发（4 worker、每批8、48次/秒、60秒、3,000初始行）中，2,880请求收到1,440成功/1,440个503；观察到1,435个worker容量拒绝和5个收包容量拒绝，恰好匹配本次503，282次写入实库核对。含两次就绪探针，1,442个已完成worker累计14.519秒，其中DB打开累计10.614秒（约73%，不是客户端延迟或CPU占比）。0.129未改变任何调度策略；[精确验证口径](../../VALIDATION.md#measured-attribution)。

## 本地性能回归检查（0.141.0 起）

```sh
MORAINE_WORKER_QUEUE=1 MORAINE_WORKER_REUSE=1 python3 examples/backend-labs/sustained.py --lab tickets --workers 4 --batch 8 --strict --max-p95-ms 100
```

每轮先输出 JSON。开启 `--strict` 后，请求未全部成功或停机后还有残留进程时返回非零退出码。`--max-p95-ms` 单独约束成功请求的 P95，缺少样本也会失败。100 毫秒是示例预算。报告中的 build_ms 只统计本轮新项目的锁定编译时间，不含项目生成、数据库初始化和压测。比较不同配置时应保持机器、数据量、传输协议和负载一致。

## 连接复用和内存预算（0.144 起）

```sh
MORAINE_WORKER_QUEUE=1 MORAINE_WORKER_REUSE=1 python3 examples/backend-labs/sustained.py --lab tickets --workers 8 --duration 200 --batch 8 --strict --max-rss-mib 128 --max-p95-ms 150
```

--strict 检查采样到的业务连接数是否超过工作进程上限，开启复用时还需观察到复用事件。RSS 统计整个服务进程树，每秒采样，可能重复计入共享页或漏掉短峰。单轮 60 至 3600 秒，工单初始行数须覆盖全部计划写入。600 秒可用 --rate 40 --rows 5000。

## 三语言订单查询对照（0.148 起）

使用 Oracle MySQL 8 和本机 Unix socket。需要 Node.js、Go、Moraine 和对应开发环境，额外驱动由操作者事先安装。仓库根目录下运行以下命令，npm 安装目录仅用于本次测试。

```sh
(
  set -e
  deps=$(mktemp -d)
  trap 'rm -rf "$deps"' EXIT
  npm install --prefix "$deps" --ignore-scripts --no-audit --no-fund mysql2@3.27.0
  go mod download github.com/go-sql-driver/mysql@v1.6.0
  NODE_PATH="$deps/node_modules" python3 -B examples/backend-labs/compare.py
)
```

脚本在临时目录构建三个客户端，使用独立的临时数据库。各客户端串行查询 1,000 个订单编号共五轮，每次准备、绑定、查询并关闭语句，每个进程校验金额总和 2,502,500。先预热一轮，再轮换顺序测三轮。wall_ms 包含进程启动、驱动初始化、连接和关闭，不含编译。驱动实现与版本影响结果，本实验不涉及 HTTP、并发、写入或吞吐极限。

## 本机 HTTP 对照

运行 `python3 -B examples/backend-labs/http_compare.py`，需已有 Go 和 Node.js。每种服务启动三次，轮换顺序，四并发预热 4 次、测量 48 次，逐次新建连接并检查 /health 的状态与 JSON。客户端使用 Python，包含客户端调度开销。测量结束采样单进程 RSS，构建时间使用现有编译器缓存。zh-web 有访问日志与限流，Go 和 Node 为最小处理程序。结果仅用于短程验收。
