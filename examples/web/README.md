# 中文 Web 与 MySQL 商城

## 公共响应示例（SDK 0.163.0，Web 0.14.0）

在 SDK 目录外运行 `moraine new reply-api --template zh-web --responses --port 8765`。进入 reply-api，执行 `moraine project build --locked` 和 `./.moraine/server`。用 GET /demo、/denied、/missing 分别验证成功、手写错误及框架错误。示例源文件 [responses.zh](responses.zh) 会复制到项目的 公共/响应.zh。修改后执行 `moraine zh prepare --project . --locked main.zh` 再构建。完整流程见 [第 13 章](../../BACKEND-TUTORIAL.md#13-用中文函数定义自己的-json-响应01630)。

**中文团队工作台** · [网络安装](https://bayon2025.github.io/moraine-lang/)后运行 `moraine doctor --web` 和 `moraine web office-demo`。使用 Oracle MySQL 8 与 Nginx，体验多团队权限、审计、文件传输、账号令牌轮换和原生 API 导出。详见[在线手册第 10 章](https://bayon2025.github.io/moraine-lang/web.html#ch10)。

本地 0.163.0 随附 Web 0.14.0 和 ORM 0.13.0，已发布的 0.162.0 随附 Web 0.12.0。在 SDK 目录外运行。原生编译需要 Python、Clang 和 SDK 对应工具链。商城演示还需要已安装的 Oracle MySQL 8.x 服务端、客户端、开发库和 mysql_config。

~~~sh
moraine web demo
~~~

演示创建 zh-shop 工程，编译原生程序，在独立临时 MySQL 的 Unix socket 上建表，用随机令牌通过 HTTP 创建用户、普通订单、商品和采购单，再查询并核对内容。演示还会创建第二个用户、修改姓名、读回核对、删除并检查剩余用户。演示同时核验统一分页、关联包含及订单详情。退出时关闭服务并清理临时数据，不读取现有数据库配置。

## 标准独立 MySQL 与部署（0.162.0）

使用 `moraine new admin --template zh-admin --mysql-tls` 或 zh-office，按 [第 12 章](../../BACKEND-TUTORIAL.md) 配置真实业务库。相同工程支持私有 Socket 和显式 host/port/CA 的 TCP/TLS，不允许两种字段同时存在，不自动初始化线上数据或降级连接。部署前使用 `moraine web check-config --mysql-tls` 并给出实际项目及私有配置；HTTPS serve 在报告 ready 前验证实际数据库就绪。

## 中文团队管理后台

先运行 `moraine web admin-demo`。需要已安装的 Oracle MySQL 8.x、mysql_config 和本机编译工具链。演示在临时目录创建数据库和服务，用 HTTP 检查登录、角色权限、团队和成员操作、事务冲突、断线恢复与注销。演示只启动和停止自己的临时数据库，退出后清理数据。

要保留工程，在 SDK 外执行以下命令。

~~~sh
moraine new admin --template zh-admin --port 8765
cd admin
moraine web routes --list
moraine web routes --check
moraine project build --locked
~~~

在专用空数据库中审阅并执行生成的 schema.sql。运行账号只需该库的 SELECT、INSERT、UPDATE 和 DELETE。用权限为 0600 的私有 JSON 文件提供 socket、user、password、schema 和下方摘要型 accounts；旧版兼容配置可使用顶层 token（管理员登录凭据）与可选 reader_token（只读登录凭据）。旧格式应使用各自独立的 32 至 128 字节随机值。配置文件放在项目外。启动命令为 `./.moraine/admin /绝对路径/admin.json`，监听地址为 127.0.0.1。

### 生成摘要型登录凭据

Web 0.12.0 的命名账号推荐使用 256 位随机登录令牌和 SHA-256 摘要，而不是在服务配置中长期保存原始登录令牌。仅在可信终端**显式执行**下列命令：

```sh
moraine web account-token --id 1 --role admin
moraine web account-token --id 2 --role reader
```

每次执行都会独立生成高熵随机令牌，输出一份 JSON：`account` 含 ID、角色与 64 个小写十六进制字符的 `token_sha256` 摘要，可直接复制进私有配置的 `accounts` 数组；`login_token` 是 64 个小写十六进制字符的原始登录凭据，只在此次命令输出。请妥善保存在密码管理器或等价秘密保管处；不要写入仓库、服务配置、URL、日志或截图。重复运行会生成**不同**的令牌，不是查询或恢复旧秘密。

```json
{
  "socket": "/absolute/path/mysql.sock",
  "user": "admin_api",
  "password": "<替换为数据库连接密码>",
  "schema": "admin",
  "accounts": [
    {"id": 1, "role": "admin", "token_sha256": "<命令输出的64字符小写十六进制摘要>"},
    {"id": 2, "role": "reader", "token_sha256": "<另一次命令输出的摘要>"}
  ]
}
```

客户端以原始 `login_token` 发起 POST /auth/login，不是摘要。登录后改用服务返回的临时会话令牌；服务在会话表内只存摘要，摘要不能当作 bearer 重放。摘要比较遍历固定长度，且不会在日志中输出令牌或摘要。登录请求与响应的短暂内存、已认证的工作进程和数据库连接密码仍需保护，不承诺进程内存完全擦除。

**这只适用于密码学随机、高熵令牌，不是人类密码存储方案。** SHA-256 不是密码 KDF，不支持自选口令、低熵令牌、用户密码注册或恢复；需要密码登录时应引入专门身份系统与密码哈希方案。默认全局请求限速保持不变；未实现公网按账号/IP 登录失败限流、身份安全审计或分布式认证。

旧命名账号的 `token` 字段（32–128 字节可打印 ASCII）及旧顶层双角色配置仍兼容，方便逐账号迁移，但不建议长期保留这些明文登录凭据。在同一命名账号数组 `accounts` 中可混用旧 token 与新 token_sha256 **于不同账号**；服务启动时对所有命名账号统一摘要查重，重复账号 ID、重复明文/摘要对应凭据、同一账号两个凭据字段、把某个摘要误作另一账号凭据、非法摘要、顶层 token_sha256/reader_token_sha256 或混用命名和顶层凭据均拒绝启动。逐个替换账号时通过上述命令重新生成令牌，修改该账号配置（不保留旧 token 字段）并重启服务；重启使全部进程内会话失效，原令牌不可继续登录。没有自动迁移或重写您的文件。

### 登录与角色

用 POST /auth/login 和空 JSON 对象登录。Authorization 请求头使用 Bearer 加一个空格与原始登录凭据（摘要型配置使用签发的 login_token，不能发送配置摘要）。成功时返回 token 与 expires_in（900 秒）。之后业务请求使用返回的会话令牌，不能直接使用登录凭据。GET /auth/me 查看角色，POST /auth/logout 配合空 JSON 对象注销。GET /health 只检查服务是否在运行。

默认的旧配置兼容原行为：每个角色同时保留一个进程内会话，同角色重新登录会替换旧会话，管理员和只读角色互不影响。

旧版命名账号兼容形式如下（新项目推荐上面的摘要方式）。在私有 JSON 配置中以 `accounts` 替代顶层 `token` 和 `reader_token`，不可混用。以下占位令牌须独立随机生成后替换：

```json
{
  "socket": "/absolute/path/mysql.sock",
  "user": "admin_api",
  "password": "<替换>",
  "schema": "admin",
  "accounts": [
    {"id": 1, "role": "admin", "token": "<独立随机凭据>"},
    {"id": 2, "role": "reader", "token": "<另一独立随机凭据>"}
  ]
}
```

支持 1 至 16 个账号，账号 ID 为 1 至 255 的唯一整数，角色仅为 `admin` 或 `reader`。旧明文登录凭据须唯一，长度 32 至 128 字节，使用无空格可打印 ASCII；摘要方式则必须使用上述 256 位随机小写十六进制原始令牌。配置无效时服务退出（退出码 3），不打印凭据。

每个命名账号最多保留四个有效会话。第五个登录返回 409，不踢掉已有设备；请先注销设备或等待会话过期。会话有效期为登录起 900 秒，不会随访问自动延长。各账号的会话独立，即使角色相同也互不影响。会话仅在进程内保存，重启后需重新登录。登录凭据只能用于登录，业务请求及注销使用会话令牌。

| 方法和路径 | 请求及结果 |
|---|---|
| POST /auth/login | 登录凭据，空 JSON 对象；返回随机会话令牌与有效期 |
| GET /auth/me | 会话令牌；旧配置返回 role，命名账号额外返回 account_id |
| POST /auth/logout | 会话令牌，空 JSON 对象；只注销当前会话 |
| POST /auth/logout-all | 会话令牌，空 JSON 对象；只注销当前账号的全部会话，旧配置注销当前角色的唯一会话 |

这是本机回环团队管理 API 的会话与角色授权示例，而非完整生产身份平台。管理员可写、只读账号可读团队资料；不提供按团队成员 ID 的行级授权，团队成员记录不具备登录能力。生产公网部署仍需专门的 TLS、身份凭据轮换或密码哈希/注册、持久化或分布式会话、按账号的安全审计及登录保护。禁止将示例私有配置公开提交。

| 方法和路径 | 权限 | 请求或结果 |
|---|---|---|
| POST /teams | 管理员 | `{"id":1,"name":"研发组","seats":5}`，名额范围 1 至 500 |
| GET /teams、GET /members | 已登录 | 支持 page 和 limit 分页 |
| POST /members | 管理员 | `{"id":7,"name":"小林","team_id":1}`，事务内占用一个名额 |
| PUT /members/7 | 管理员 | `{"name":"小林同学","team_id":1}`，不可借改名转组 |
| GET /members/team/7 | 已登录 | 查询成员所属团队 |
| GET /teams/members/1 | 已登录 | 查询团队成员列表，支持 offset |
| DELETE /teams/1 | 管理员 | 只允许删除空团队 |

写入成功返回 `{"ok":true}`，业务错误返回 `{"ok":false,"error":409}` 等，error 对应 HTTP 状态。400 表示参数错误，401 表示未登录，403 表示权限不足，404 表示未找到，405 表示方法错误，409 表示名额或数据冲突，503 表示服务暂不可用。连接断开、超时和协议层拒绝不保证有 JSON 正文。

### 有界并行业务处理

中文后台模板在已验证的 Unix 本机回环环境使用 `task.worker`。父进程单线程完成 HTTP 帧接收、限速、登录、注销、身份核验和请求授权快照；父进程不连接 MySQL。有效业务请求最多两个同时执行，每个工作子进程使用自己的 MySQL 连接池（单一连接）和事务，独占已接收的客户端连接。所有既有业务接口均按原路由逻辑执行，包括读取、写入和事务回滚；满载的新业务请求立即返回 503，不排无限队列、不隐式重放。健康检查和会话操作不占业务工作槽。

已接纳业务按接纳时的身份执行；注销使之后的新请求失效，但不会撤回已经执行或可能已经提交的数据库事务。默认每个子进程处理一次请求后回收；连接关闭后没有常驻父进程数据库连接。服务停止接收并最多等待 5 秒让已接纳的请求完成，超时仅结束自身工作进程。强制停止/连接断开时提交结果可能不确定，客户端不应自动重试非幂等写入。数据库不可用时业务返回 503；健康检查只表示父进程运行，不是数据库就绪检查。

`task.worker` 是显式能力，不是通用语言线程接口。限制为已接纳本机 HTTP 连接，必须在父进程从未初始化 MySQL 原生客户端、没有打开的文件/目录/原子写句柄、没有后台多线程的条件下使用；子进程不可再派生。普通 Web/商城模板保留原串行执行方式；这里没有提供跨进程连接池、分布式会话、跨主机部署、持久队列或公网生产级承诺。新项目用 `moraine new admin --template zh-admin` 生成。0.127.0 提供显式 `std:net.worker_start_bounded(listener, token, limit)`（1..8）供应用自行设定有界配额；原 worker_start 保持默认2。见[两个后端实验](../backend-labs/README.md)，没有自动扩容或无限排队。

### 复用工作进程和 MySQL 连接

0.159.0 的新建 zh-admin 项目和后端实验可在启动前设置 `MORAINE_WORKER_REUSE=1`。父进程通过私有 Unix socket 把完整请求与连接交给空闲子进程，每次只交一件。工作进程重新解析请求，独占一个池，借出时 ping，归还时清理事务和会话。单个子进程最多服务 256 次，父进程观测空闲约 600 毫秒后回收。登录、注销等会话变更使旧工作进程退出复用。自写服务修改会话表后同样要调用 `网络.轮换工作进程()`。不要把请求数据保存在全局变量中。

另设 `MORAINE_WORKER_QUEUE=1` 可为满载请求提供 4 个等待位置，最多等待 100 毫秒，出队后重新检查身份。连接失效时当前请求可能收到 503，出错进程结束，新请求重新建池。提交结果不明时先查业务记录，不自动重放写入。用 `MORAINE_WORKER_METRICS=1` 并持续读取标准输出管道，观察 worker_reuse、db_connect、db_acquire 和 db_release。升级旧 SDK 不会自动改写已有项目模板。

### HTTPS 本机安全部署

使用已安装、受维护且启用 TLS 的 Nginx（运行 `nginx -V` 检查当前系统版本）。部署入口不安装 Nginx、不会启动系统默认 Nginx、不会修改其配置，也不会创建公网服务。macOS 与 Unix 源码模型；本批在 macOS 隔离环境使用 Nginx 1.19.8 和 OpenSSL 1.1.1k 仅作功能验证，不代表旧版本适合生产；其他平台需独立验收。

以新建的 `zh-admin` 项目、已检查的业务路由和已准备、锁定的源码为基础。准备私有数据库配置、受信 CA 签发的匹配主机名的完整服务器证书链和未加密的服务器私钥。配置文件与私钥必须由当前用户拥有、对组和其他用户无访问权限（建议 0600）；证书及 CA 同样要求当前用户拥有的普通文件，不允许组或他人写入；输入文件不能是符号链接。不要把这些文件放进 Git。

```sh
moraine web serve --project ./admin \
  --config /absolute/private/admin.json \
  --cert /absolute/private/server-chain.pem \
  --key /absolute/private/server-key.pem \
  --hostname localhost --port 8443 \
  --ca /absolute/private/test-ca.pem
```

`--ca` 只指定部署启动探针信任的 CA；使用系统已信任的正式证书时可省略。启动探针始终进行证书链和 hostname/SNI 验证，无不安全选项。客户端也需独立信任同一 CA，例如：

```sh
curl --cacert /absolute/private/test-ca.pem https://localhost:8443/health
curl --cacert /absolute/private/test-ca.pem https://localhost:8443/ready
```

`GET /health` 是父进程存活检查，不接触数据库。 `GET /ready` 在一个独立的有界工作进程内连接 MySQL，并对 teams 与 team_members 各执行一次限制为一行的真实 SELECT；空表可用，数据库不可用、表不可读或工作进程满载返回 503，仅返回通用状态，不返回数据或凭据。这两条路径由模板保留，不能注册为业务路由。

TLS 代理只监听 127.0.0.1，后端也只监听 127.0.0.1；前者验证 Host 并使用 TLS 1.2/1.3，向后者只传固定 Host: localhost、Authorization、内容类型和长度等必要头，客户端提供的 Forwarded / X-Forwarded-* 等不信任、不用于授权。请求体最多 8192 字节，拒绝 chunked 输入、有限连接/超时，不自动重试任何上游请求。服务只输出方法号和状态码，不写入含请求 URL、Authorization、私有配置内容的访问日志。配置及 TLS 输入在独立私有临时目录建立受限快照，正常停止或失败退出均清理。Ctrl+C 或 SIGTERM 前台停止时先排空代理再停止后端；如需强制终止，仅回收自己启动的进程组。更新配置/证书需重启，不自动使用新的文件。若后端崩溃或请求中断，数据库已收到的 SQL 可能仍提交，客户端不能据此假定未写入；请先查业务状态，再考虑显式重试。

启动出现端口冲突、文件权限不安全、证书链/名称不符或后端无法启动时，命令失败并关闭已启动的组件。数据库暂不可用期间可启动，但 readiness 不通过，业务 503，恢复后新请求可执行。后端回环端口并非本机多用户隔离边界，不能把该示例直接部署为共享主机上的公网服务。代理直接生成的 400/413/502 等错误不保证 JSON。公网代理、ACME/证书续期、系统级用户隔离、防火墙、持久审计和跨主机运维仍需独立安全配置及验收。

### 可选阶段诊断

默认仍只输出旧版访问日志，不改变并发、权限、超时或拒绝行为。使用 0.129.0 及以上重新编译的 worker 服务（如 `zh-admin`、后端实验），若需要诊断，在既有 HTTPS 命令前设置 `MORAINE_WORKER_METRICS=1`：

```bash
MORAINE_WORKER_METRICS=1 moraine web serve --project ./admin --config "$CONFIG" \
  --cert "$CERT" --key "$KEY" --ca "$CA" --hostname localhost --port 8443
```

服务端必须由持续消费 stdout 的管道启动（HTTPS 监督器自带后端管道）；裸二进制仅在 stdout 是管道时启用。这一模式将服务进程的管道写入设为非阻塞，保留原访问日志行，新增固定事件：

```json
{"metric":"worker_capacity","count":1,"errors":1,"elapsed_us":0}
```

- `rate_limit`：完成帧超过全局限额，HTTP 429；`pending_capacity`：未完成收包超过容量，HTTP 503；`frame_capacity`：收包缓冲耗尽。
- `worker_capacity`：子进程占满；`worker_fork_failed`、`worker_invalid`、`worker_flush_failed`：实际失败路径；`worker_abnormal_exit`、`worker_reap_missing`、`worker_forced_stop`：子进程生命周期异常/强制停止，不都是 HTTP 响应。
- `worker_total`：子进程从进入 fork 子分支到 finish 的耗时微秒，errors 表示该子进程报告状态码不小于 500；不包含父端收包、派发和网络往返。
- `db_connect`（打开/池创建含端点校验）、`db_acquire`、`db_prepare`、`db_step`（执行与结果步进）、`db_commit`、`db_rollback`、`db_release`：每个正常结束 worker 累计实际调用次数、失败次数（原操作返回失败）与单调时钟总微秒。查询步数不是 SQL 条数，显式事务结束不覆盖底层隐式回滚，失败不一定对应 HTTP 5xx（例如业务冲突）。阶段耗时不能作为每个调用的分位数。

TLS 监督器只接受这些固定名称和范围内整数，既不输出 SQL、路径、原始错误字符串，也不输出凭据或业务数据。输出不是可靠账本：拥塞时原子非阻塞写可丢失日志，异常退出的子进程可能只留下生命周期事件；必须对照客户端和业务数据，不能从观测缺失推断成功。请让前台监督器的日志持续流动。诊断不修改原有调度、会话撤销、事务或连接隔离，不会自动重试或扩大网络范围。

### Linux 部署验收

`tools/linux_validate.py` 是源代码 SDK 自带的严格验收入口，不安装依赖、不访问实际业务库，不将跳过测试算作通过。运行前准备系统受维护的 Nginx、OpenSSL、Oracle MySQL 8.x 服务端/客户端/开发库，以及 Python 3.11/3.12 和原生工具链；普通用户执行，使用私有临时 Unix socket，不能用 MariaDB 客户端或服务端替代。

```sh
# 从 SDK 源码或已核验的 SDK 根目录运行
python3 tools/linux_validate.py
```

默认完整模式必须通过真实 Oracle MySQL、并行业务、HTTPS 部署、源安装、编译、LSP 及网络回收测试，任一依赖缺失、测试跳过或私有 AF_UNIX socket 被宿主系统拒绝均退出非零。若 Linux 环境没有 Clang，可以在独立核验本机 LLVM 和 GCC 后显式设置 `MORAINE_LLVM_LIBRARY=/本机真实路径/libLLVM.so`。

分范围诊断时显式选择：`--scope core`（安装、编译、中文 LSP、原生 TCP/fork）；`--scope proxy`（真实原生 Web + nginx TLS，不包含数据库）；`--scope mysql-abi`（真实 Oracle 客户端 ABI 编译、链接与加载，不包含数据库连接）。这些模式即使成功也不会标为完整部署通过。

0.123.0 在 Debian 13.7 x86_64 已验证原生 SDK、Oracle 8.4.13.1 ABI、Nginx 1.26.3 TLS；该隔离环境拒绝 AF_UNIX，故未完成真实 MySQL 服务的 Linux 端到端验收。已验证的 macOS Intel 0.122.0 完整后台独立记录见 [验证台账](../../VALIDATION.md)。其他架构与 Windows 不声明本批已验证。

仓库 CI 的手动 `strict_linux_deploy` 输入仅调用预先准备、专用于测试的临时 Linux x64 runner（标签 `moraine-deploy`），不在普通 push/PR 或开发电脑上启动数据库；需要事先配置受信依赖和私有 Unix socket 支持。没有注册该 runner 时请直接在隔离 Linux 主机使用上述命令，不将队列或跳测视为验收成功。

### 扩展后台

[中文入口](admin/main.zh)定义了八条业务路由。[模型](admin/models.json)使用 relations 从团队查成员，使用 belongs_to 从成员查团队。indexes 支持至多八个以 idx_ 开头的索引，每个包含一至四个不同的整数列。执行 `moraine orm generate models.json --from-schema 旧模型.json -o 迁移目录` 可生成增量 SQL。需提高模型版本，修改或删除既有索引会被拒绝。命令不连接数据库，也不会自动执行 DDL。

改动接口声明后运行 `moraine web routes --write`，再运行 `moraine zh prepare --locked --project . main.zh` 并重新构建。路由清单只列出业务声明和显式中间件，健康检查和身份路由由入口单独处理。

## 先试一个不需要数据库的服务

~~~sh
moraine new hello --template zh-web --port 8765
moraine project build --locked --project hello
./hello/.moraine/server
~~~

另开终端运行 `curl -i http://127.0.0.1:8765/health`，应返回 200 和 `{"ok":true}`。首行输出为端口，省略 --port 或传 0 会自动分配。Ctrl+C 或 SIGTERM 请求退出。手动构建时，编辑 main.zh 后先执行 `moraine zh prepare --locked --project hello hello/main.zh`，再重新构建。开发时也可以用限时的 `moraine run --project hello --prepare --serve`。

### 保存后自动重启（SDK 0.102.0）

在可信的中文工程中运行开发命令。指定固定端口后，重启时可以沿用原地址。

~~~sh
moraine new api --template zh-web --port 8765
moraine dev --project api --serve
~~~

另开终端执行 `curl -i http://127.0.0.1:8765/health`。把 api/main.zh 中的 `"/health"` 改成 `"/ready"` 并保存，看到启动消息后访问新路径。语法错误时原服务继续运行，修复并保存后重试。Ctrl+C 停止。端口为 0 时每次启动都可能分配不同端口。

已按下文完成数据库和私有配置的商城可运行：

~~~sh
moraine dev --project shop --serve --private-read -- /绝对路径/config.json
~~~

开发命令会通过中文插件更新生成的 .mor 入口和 moraine.lock，再执行锁定构建。路由变化时先执行 `moraine web routes --write --project shop`，dev 只检查路由。不会自动迁移数据库。项目清单变更后需重新启动 dev，配置文件内容变更不会触发重启。

这是持续运行的本机原生程序，沿用调用目录，无运行时限。轮询项目中的 .zh、.mor、moraine.json、moraine.lock 和 routes.json，跳过隐藏子目录和 node_modules。原生工程仍需在源码变化后显式执行 `moraine project lock`。切换进程会短暂中断服务，内存状态不会保留。新程序启动后异常退出会等待下次编辑，不自动回滚。


新建的 zh-web 可用以下请求预览用户对象，无需数据库或令牌。示例只在本机回环地址提供服务，不保存数据。

~~~sh
curl -i http://127.0.0.1:8765/users/preview -H 'Content-Type: application/json' -d '{"姓名":"林夏","年龄":18}'
~~~

预览成功返回 200 和声明过的两个字段。年龄必须为非负整数。缺字段、重复目标字段、字段类型错误或 JSON 格式错误返回 400。其他已支持的请求方法返回 405。请求体受 Web 服务 8192 字节上限约束。该路由位于 zh-web，和 zh-shop 的 /users 接口独立。

[中文模板](zh-app/main.zh)中的路由是普通函数。请求拥有头和正文缓冲区，处理时借用请求，退出匹配分支后释放。可直接写 `匹配 网页.读取请求(客户)`。外层负责关闭每个连接。读取失败时已尝试发送错误响应。

~~~text
函数 路由(请求: 借用 网页.Request) 返回 整数
    若 请求.匹配路径("/health")
        若 请求.请求方法() != 1
            返回 请求.仅读取()
        返回 请求.成功响应(200)
    返回 请求.错误(404)
~~~

已有工程可先用 `moraine add web --dry-run` 查看权限，再运行 `moraine add web`。在根清单声明 heap、net.loopback，输出日志另需 stdout、stderr，修改清单后重新运行 `moraine project lock`。中文插件可用 `导入 网页 "pkg:web"`，原生源码可用 `import web "pkg:web";`。[web 0.12.0 源码](provider/web.mor)包含两套入口。请求方法 1 至 5 分别表示 GET、POST、PUT、PATCH、DELETE。匹配路径忽略查询串，路径编号只接受无查询串的正整数详情路径。

## 在本机保留商城数据

~~~sh
moraine new shop --template zh-shop --port 8765
moraine project build --locked --project shop
~~~

1. 在独立空库中审阅并执行 shop/schema.sql。它和 ORM 包由同一份 shop/models.json 生成。运行账号只需该库的 SELECT、INSERT、UPDATE、DELETE 权限。模板不会自动迁移已有表。
2. 在项目外创建仅当前用户可访问的目录（0700），其中新建 config.json（0600），使用真实绝对路径，避免软链接、硬链接。以下为字段示意，替换套接字、账号、密码、库名和令牌。使用 `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` 在本地生成令牌，勿提交配置或令牌。
3. 运行 `./shop/.moraine/shop /绝对路径/config.json`。启动时仍需可用的 MySQL。返回码 1 至 6 依次指参数、私有文件、令牌、数据库字段、初始连接、监听错误，8 表示监听运行失败。运行中连接池失效时，业务接口返回 503，健康检查仍可访问。下一次通过认证的业务请求会尝试重建空池。服务不会自动重放写操作。

~~~json
{
  "socket": "/private/tmp/mysql.sock",
  "user": "shop_api",
  "password": "<替换>",
  "schema": "shop",
  "token": "<替换为随机令牌>"
}
~~~

### 可选只读身份

商城旧静态鉴权入口只接受顶层 token 和可选 reader_token；命名 accounts 或摘要字段会拒绝启动，避免误用中文后台的会话配置。

`token` 保留原有管理员权限。需要只读访问时，在上述私有配置里增加 `reader_token` 字符串，使用另一次独立生成的随机值并重启。两个令牌均为 32 至 128 字节，不能相同。未配置时禁用只读身份。重复字段、非法长度、非字符串或两个令牌相同时启动失败，退出码为 3。

| 请求 | 匿名或无效令牌 | 只读令牌 | 管理员令牌 |
|---|---|---|---|
| GET /health | 公开 | 公开 | 公开 |
| GET /users、/users/page、/users/:id | 401 | 允许 | 允许 |
| 其余业务读取与全部写入 | 401 | 403 | 允许 |

客户端仍发送 `Authorization: Bearer <令牌>`。只读身份可查看全部用户的编号和姓名，不能查看关联订单。授权由服务端决定。商城的 `路由` 先限制只读路径和方法，接口再检查 `使用 权限验证("用户查看")`。新增路径默认不开放给只读身份。自定义项目需同时配置入口限制和接口声明。

旧项目仍可保留原依赖。采用新版认证时请对照新建的 zh-shop 更新 Web 包、锁文件、凭据读取、请求入口、路由和接口声明。直接构造原生 Request 的代码需要适配新增字段，建议使用 Web 包提供的读取函数。


[商城代码](shop/main.zh)仅对 GET /health 免认证，表示进程存活。其余请求都需一个 `Authorization: Bearer <token>` 请求头。POST 和 PUT 使用 application/json 和明确的 Content-Length。

| 方法与路径 | 请求或用途 |
|---|---|
| POST /users | `{"id":1,"name":"林夏"}` |
| GET /users?offset=0 | 每页最多 20 人 |
| GET /users/search?min_id=1&limit=10&offset=0 | 编号不小于 min_id，按编号降序。必填 min_id 为正整数，limit 为 1 到 20 |
| GET /users/by-name?name=%E6%9E%97%E5%A4%8F&offset=0 | 按姓名查询林夏，编号升序。name 解码后为 1 至 48 个 UTF-8 字节 |
| GET /users/count | 全部用户总数 |
| GET /users/search/count?min_id=1 | 编号不小于 min_id 的用户总数 |
| GET /products/available/count?name=%E8%8C%B6%E6%9D%AF&min=0&max=5 | 符合名称和库存区间且库存大于零的商品记录数 |
| GET /users/1 | 用户详情 |
| PUT /users/1 | `{"name":"小雨"}` |
| DELETE /users/1 | 有关联订单时返回 409 |
| POST /orders | `{"id":100,"user_id":1,"title":"茶杯","amount":1299}`，金额为非负整数分 |
| GET /orders?user_id=1&offset=0 | 按用户分页，必须提供 user_id |
| GET /products?offset=0 | 按商品编号升序，每页最多 20 件 |
| POST /products | `{"id":7,"name":"茶杯","stock":3}`，库存允许为零 |
| GET /products/7 | 查询商品和剩余库存 |
| POST /purchases | `{"id":10,"user_id":1,"product_id":7,"quantity":1}` |
| GET /purchases?user_id=1&offset=0 | 按用户分页，返回下单时的商品名称 title |

编号使用正 i32，姓名和标题限制为 1 至 48 个 UTF-8 字节。详情不存在返回 404，重复主键或外键冲突返回 409。无效令牌返回 401，重复请求头在解析阶段返回 400。

## 库存与采购统计

以下 GET 请求都需要商城令牌。

| 路径示例 | 返回内容 |
|---|---|
| /products/available?name=%E8%8C%B6%E6%9D%AF&min=0&max=5 | 查询名称为茶杯且库存介于 0 至 5 的商品，排除零库存。按库存升序、编号升序，支持 offset，每页最多 20 件 |
| /products/stats?min=2&max=5 | 统计库存为 2 至 5 件的所有商品，包含上下界。返回 count、sum、avg、min 和 max |
| /products/alerts?min_id=4&low=3&high=12&offset=0 | 编号至少为 4，且库存不超过 3 或至少为 12。按编号升序，每页最多 20 件 |
| /products/range?min=0&max=5&offset=0 | 库存含上下界，按库存降序、编号升序，每页最多 20 件。min、max 必填，倒置返回 400 |
| /users/purchases/1 | 用户 1 的采购单，可带 offset。用户不存在返回 404，用户没有采购单返回空数组 |
| /purchases/summary?user_id=1 | count 为采购单数，sum 为购买总件数。无记录时均为零，不检查用户是否存在 |

第二十四批商城在 Product 上启用对象映射，用[多个条件](../../CHINESE.md#第二十四批-orm-多条件查询)同时比较名称和库存。在售接口要求 name、min、max，名称解码后为 1 至 48 个 UTF-8 字节，库存上下界均为非负整数且包含边界。原库存区间接口继续包含零库存。升级自原版第二十三批不需要改表，可用新建 zh-shop 对照合并 ORM 0.8.0、依赖锁、模型和中文接口，再生成路由、准备并编译。

统计只覆盖 purchases，不包含普通 orders。用户编号用于筛选，商城仍使用共享令牌，未提供按登录用户划分的访问权限。

## 按用户和商品筛选采购单

带上与其他接口相同的 Bearer 令牌，访问 `GET /purchases/search?user_id=1&product_id=7&limit=5&offset=0`。两个编号均为必填正整数，limit 必填且取 1 至 20，offset 为非负整数，默认 0。按采购单编号降序返回，编号由客户端指定，不代表实际下单时间。无匹配记录时返回空数组。翻页时把 offset 加上 limit。并发插入时偏移分页可能重复或遗漏记录。

原有 /purchases 仍只按用户查询，按编号升序排列。新接口需要第十九批商城的 [模型定义](shop/models.json) 和路由，安装通用 orm 样例不会生成采购单模型。

## 库存预警

第二十七批商城使用 ORM 0.11.0 的[条件分组](../../CHINESE.md#第二十七批-orm-条件分组)。GET /products/alerts 需要商城令牌，min_id 为正整数，low 和 high 为非负整数，三项必填。low 必须小于 high，否则返回 400。两个阈值都包含在结果内，offset 默认为 0。

## 库存汇总

第二十六批商城使用 ORM 0.10.0 的[聚合统计](../../CHINESE.md#第二十六批-orm-聚合统计)。GET /products/stats 使用商城令牌，min 和 max 必填且为非负整数，下界大于上界时返回 400。没有匹配记录时返回 `{"count":0,"sum":null,"avg":null,"min":null,"max":null}`。库存为零的商品仍会计入满足条件的记录。

## 获取分页总数

第二十五批使用[链式计数](../../CHINESE.md#第二十五批-orm-计数)和 ORM 0.9.0。计数接口要求同样的商城令牌，成功返回 `{"count":21}` 这样的对象。前端请求总数时只传筛选参数，不传 limit 和 offset。列表接口保留原有数组格式。并发写入时，两次请求的结果可能有差异。

## 用户对象映射

第二十三批商城的 [ORM 链式查询](../../CHINESE.md#第二十三批-orm-链式查询) 使用专用 ORM 0.8.0。两个用户筛选接口的 offset 均可省略，空结果返回 200 和空数组。姓名中的加号需编码为 %2B。原版第二十二批商城升级时无需改表，可新建 zh-shop 对照合并模型包、依赖版本、锁和业务代码，随后重新生成路由并编译。

第二十二批商城使用[中文修改和删除接口](../../CHINESE.md#第二十二批按路径编号修改和删除)。PUT /users/1 可以只传姓名，正文中的 id 如有提供，必须是与路径一致且只出现一次的整数。旧项目迁移时，用新声明替换原来的修改和删除函数，并从 routes.json 移除 PUT 和 DELETE 的 /users/:id 登记，随后按下方步骤重新生成路由、准备并编译。

第二十一批商城的 POST /users 和 POST /orders 使用[请求绑定和校验](../../CHINESE.md#第二十一批请求绑定和校验)。用户姓名和订单标题均为 1 至 48 个 UTF-8 字节。用户编号、单号必须为正数，订单金额可为零。两条提交路由均已在 main.zh 中声明，迁移时从 routes.json 移除对应条目，再重新生成路由。

商城在 [models.json](shop/models.json) 的 User 上启用 `"objects":true`。中文代码将编号和姓名映射到 id 和 name。POST /users 接收 JSON 并验证编号及姓名，PUT /users/:id 继续使用路径编号和请求体的 name。GET /users 和 GET /users/:id 先取出带类型的数据，再由中文插件生成 JSON。其他模型仍可继续使用原接口。

已有第十八批商城可在新目录创建 zh-shop，对照合并 models.json、main.zh 和生成的模型包，更新依赖与锁。仅增加 objects 并提升包版本不会改变数据库表结构。自定义项目请先用 orm generate --from-schema 核对生成的 migration.sql。

## 查询响应

Web 0.5.0 支持把一次查询的结果直接交给列表响应或详情响应。第十九批商城使用专用 ORM 0.6.0，用户和商品在模型里启用 `"find_json":true`，生成按编号查询并转成 JSON 的函数。通用 ORM 示例的默认行为不变。

~~~text
函数 查询商品(请求: 借用 网页.Request, 连接: 整数, 编号: 整数) 返回 结果<整数, 字节>
    设 数据 = 模型.查询商品文本(连接, 编号)
    返回 成功(网页.详情响应(请求.响应句柄(), 移动 数据))
~~~

列表响应和详情响应只接收已序列化的 JSON 结果。成功返回 200，空列表返回 `[]`。详情查询的错误码 2 表示无记录，返回 404。其他详情错误和所有列表查询错误返回 503。响应句柄只供当前请求使用，发出一次响应后由服务循环关闭连接。移动后不能再次使用数据。

`请求.正整数查询参数("user_id")` 要求正整数，`请求.非负整数字段("stock")` 和 `请求.非负长整数字段("amount")` 允许零。模板将上述校验失败映射为 400。

第十至十三批原版商城已有四张表，本批仅增加生成方法，无需改表。可新建 zh-shop 工程，合并自定义业务与路由，再运行 `moraine web routes --write` 和 `moraine zh prepare --project . --locked main.zh`。定制过模型的项目应先比较模型和生成的迁移脚本。

## 采购事务与升级

普通 /orders 仍只记录标题和金额。/purchases 单独记录采购明细，数量须为正 i32。下单先按商品编号和剩余库存执行条件扣减，然后读取商品名称并写入采购单。两步共用同一连接和 InnoDB 事务。库存不足、商品不存在、用户不存在或单号重复均返回 409。提交结果不确定或响应中断时，请按原单号核对采购记录，避免换新单号重复扣库存。此示例不处理支付。

[商城模型](shop/models.json) 的 Product 声明 `"decrement":"stock"`，生成 `模型.扣减商品库存(连接, 商品号, 数量)` 和 `Product_decrement_stock`。每个模型可指定一个非外键 i32 字段。返回 1 表示扣减成功，0 表示条件未满足，负数表示参数或数据库错误。通用 `moraine add orm` 仍提供两表样例。

升级第九批原版商城时，保留旧版 models.json，在两个项目的上级目录执行以下命令。先备份数据库并审核 migration.sql，确认只新增 products、purchases 两张表，再执行迁移。新模板已带新版模型包，定制过的业务和路由需合并到新工程。

~~~sh
moraine new shop14 --template zh-shop
moraine orm generate shop14/models.json --from-schema shop/models.json -o upgrade
~~~

## 增加商城接口

第二十批 zh-shop 支持在 main.zh 的路由生成标记外直接声明[中文接口](../../CHINESE.md#第二十批中文接口声明)。例如在文件末尾增加以下接口并执行下方命令，就能用同一份用户数据测试新路径。

~~~text
接口 获取 "/people" 人员列表
    返回 分页 用户资料
~~~

接口与原有路由合计最多 64 条，同一方法和路径只能登记一次。迁移时删除对应的旧登记。旧版 [routes.json](shop/routes.json) 每行登记方法、路径、处理函数。比如给用户详情增加别名，在数组末尾追加一项 `["GET", "/members/:id", "查询用户"]`。在商城目录运行以下命令。

~~~sh
moraine web routes
moraine web routes --write
moraine web routes --check
moraine zh prepare --project . --locked main.zh
moraine project build --locked --project .
~~~

默认只预览。--write 先检查完整中文草稿和锁定依赖，成功后仅替换 main.zh 中两条 moraine web routes 标记之间的分发代码。业务函数写在标记外。--check 对比生成区并检查草稿，不修改文件，可用于持续集成。修改接口声明或 routes.json 后需再次生成、准备并编译，运行时不读取路由表。旧工程可新建 zh-shop 对照迁移，升级 web 至当前 0.12.0 并同步锁定依赖。

- 最多 64 条，支持 GET、POST、PUT、PATCH、DELETE。静态路径优先，动态参数限末尾 /:id，值为正 i32，详情路径不带查询串。路径不匹配返回 404，非法编号返回 400，方法不匹配返回 405 和 Allow。
- 静态处理函数签名为 `函数 用户列表(请求: 借用 网页.Request, 连接: 整数) 返回 结果<整数, 字节>`。动态处理函数多一个末尾参数 `编号: 整数`。成功返回已发送的状态，校验失败由外层统一返回 400。
- /health 是保留的公开探活路径。其余路由共用商城的令牌验证和连接池，新增接口继承相同规则。纯 zh-web 模板仍使用直接路由函数。
- `请求.正整数字段("id")` 要求正 i32，`请求.必填文本("name", 48u32)` 要求 1 至 48 个 UTF-8 字节，`请求.分页偏移()` 对缺失的 offset 默认取零。

## 并发接收与运行日志

两个模板都使用 `网页.接收就绪请求(服务, 6, 64)`，原生入口为 `web.accept_ready`。原有的 `web.accept` 仍可用于串行接收。修改模板参数后重新生成并构建。旧项目需要同步更新 SDK、web 依赖和接收循环才能使用新能力。

- 第二个参数是同时接收的连接上限，范围 1 至 6。请求头和正文共享从接入开始的 3 秒期限，超时返回 408，满载时新连接尝试返回 503。
- 第三个参数是每个监听器每秒准入的完整请求数，必须大于零。第一个完整请求开启一秒固定窗口。超过限额返回 429 和 `Retry-After: 1`，健康检查也计入额度。额度按整个服务共享。
- 接收函数返回正数时，调用方负责读取和关闭连接。0 表示请求退出，负的 HTTP 状态表示已处理拒绝，-1 至 -4 表示网络层错误。
- 首行输出端口，后续每行输出 JSON，例如 `{"method_code":1,"status":200}`。方法码 0 表示尚未交给路由，负状态表示发送或响应错误。连接池离线和恢复分别记录 `pool_offline`、`pool_restored` 事件。日志不记录请求头、令牌、路径、正文或数据库密码。运行时需持续读取 stdout。

## 当前边界

只监听 IPv4 回环，使用 localhost 或 127.0.0.1。并发接收请求，路由、数据库操作和响应发送仍串行执行，慢 SQL 仍可能影响其他请求。一个连接一次请求，无分块传输和长连接。头最多 2048 字节，JSON 请求和成功响应最多 8192 字节。单一共享令牌无法区分用户权限。此模板用于本机开发和集成验证，尚缺公网 TLS、分用户鉴权和进程监管。

## ORM 对象关系 API

商城的 ORM 0.12.0 示例增加两条需要令牌的只读 API：`GET /users/orders?user_id=1&limit=10&offset=0` 读取指定用户的订单，默认偏移 0，编号不存在返回 404；`GET /users/with-orders?limit=20&offset=0` 分页读取用户并包含嵌套订单数组。两者限制父页或直接订单页最多 20 条。包含中每个用户最多 127 张订单，超出会返回 503；若完整 JSON 响应超过 8192 字节，也返回 503，建议缩小独立分页接口的条数。模型仍是同一套 ORM 表结构，示例不使用真实业务数据库。


## 订单事务

商城下单现在使用中文插件的 `事务(连接, 保存采购(...))`：只有库存扣减与采购单写入同时成功才提交；失败则自动回滚并保留业务冲突状态。连接开始、提交或回滚异常统一返回 HTTP 503，不自动重试可能已提交的订单；详情见 [事务文档](../../CHINESE.md#中文事务与自动回滚mysql)。


## 统一分页与业务 API

0.163.0 商城模板使用 Web 0.14.0 与 ORM 0.13.0（与 0.12.0 表结构相同）。旧的裸数组接口保持不变，新接口明确使用 `page`、`limit`，返回：

~~~json
{"total":4,"page":2,"limit":2,"offset":2,"items":[{"id":3,"name":"用户三"},{"id":4,"name":"用户四"}]}
~~~

page 默认为 1，从 1 开始；limit 默认 20，允许 1–20；offset 由页码计算，若客户端显式提供需与计算值一致。total 是筛选后全部匹配记录数，超出末页返回空数组；关联包含分页统计父记录。计数与列表在同一连接事务内执行，Web 封装校验数组、数量、分页关系和 8192 字节响应上限。

| 路径（GET） | 额外参数及含义 |
|---|---|
| /users/page | 所有用户，主键升序 |
| /products/page | 所有商品，主键升序 |
| /products/available/page | name、min、max；库存 > 0，库存升序、主键次排序 |
| /orders/page | user_id；订单主键降序，缺失用户 404 |
| /users/with-orders/page | 用户分页，含按主键升序的 orders 数组 |
| /purchases/page | user_id；采购主键降序，缺失用户 404 |
| /purchases/search/page | user_id、product_id；按两个条件计数与读取 |

总数为母集合数量；包含页仍保留每个父记录最多 127 个子记录的限制。超限或响应过大返回 503，建议改用关联独立分页。参数错误返回 400。所有业务接口（含旧接口）均需要示例私有配置中的 Bearer 令牌；无效令牌 401，权限不足 403，错误方法 405，数据库冲突 409。

用户、商品、订单均支持创建、列表、详情、更新、删除。更新允许正文省略 id，以路径主键为准；若提供与路径不一致的 id、无效字段或结构未声明的额外字段则返回 400，不写入。严格解析仅在这三个更新接口启用，创建接口保持原有行为。存在外键引用的资源删除返回 409。采购记录提供创建、详情、分页、筛选与统计：库存扣减＋采购单写入由事务保障，故不开放直接 PUT/DELETE 篡改历史采购或绕过库存规则（返回 405）。实际退款、退货或撤销需要独立业务状态和补偿设计，不在此示例隐式实现。

该示例是本地真实 MySQL/HTTP 的可运行后端样板，不是已完成生产安全治理的商城系统：当前只有管理员和只读两种共享身份，不具备每个用户的权限范围隔离，也没有公网 TLS、会话轮换、审计或高并发服务治理。集成时应按业务要求补齐。
