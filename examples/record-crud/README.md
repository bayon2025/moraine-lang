# Record CRUD / 真实本机记录管理 API

这是一个独立可安装普通应用包 `recordcrud@1.2.0`，不是语言内置业务、Python模拟服务或产品UI。真实 Moraine 路由接收 HTTP JSON，SQLite 数据层参数绑定、事务和持久化；`std:jsonwrite` 序列化 Unicode 文本、NUL、控制字符及 i32 极值。无 AI Token。

从SDK根目录创建独立私有实验项目（系统已有SQLite ≥3.31）：

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/record-crud/provider" -o "$work/records.morpkg"
cp -R "$SDK/examples/record-crud/app" "$work/app"
chmod 700 "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias records "$work/records.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project build --project "$work/app" --locked
(cd "$work/app" && .moraine/morcrud write)
```

打印 `port=NNNN`，另一个终端将 PORT 换为真实端口（服务最多20秒网络deadline、20连接，串行；可重新启动）：

```sh
base=http://127.0.0.1:PORT
curl --disable --noproxy '*' --max-time 3 "$base/health"
curl --disable --noproxy '*' --max-time 3 -H 'Content-Type: application/json' --data-binary '{"id":7,"value":21,"label":"你好😀"}' "$base/records/create"
curl --disable --noproxy '*' --max-time 3 "$base/record?id=7"
curl --disable --noproxy '*' --max-time 3 -H 'Content-Type: application/json' --data-binary '{"id":7,"value":-17,"label":"更新👩‍💻"}' "$base/records/update"
curl --disable --noproxy '*' --max-time 3 "$base/records"
curl --disable --noproxy '*' --max-time 3 -H 'Content-Type: application/json' --data-binary '{"id":7}' "$base/records/delete"
```

首次 create=201，read 返回 `{"id":7,"value":21,"label":"你好😀"}`；update/delete=200。每次查询/操作真实SQLite；重复ID create=409、缺失记录read/update/delete=404、无效输入400。删除前停止再重开 native，读到持久化记录。重启 `(cd "$work/app" && .moraine/morcrud query)` 允许4个查询请求，POST统一403。query模式初始化schema但不允许HTTP行变更；不是文件系统/数据库只读模式。若传输中断，已提交事务不回滚，客户端须重新查询确认，而非盲目重试。根项目 `net.loopback` 与 `db.local` 必须独立声明，缺一不可。

| Route | Contract |
|---|---|
| GET /health | JSON ok=1；服务已初始化 |
| GET /record?id=N | 单条 |
| GET /records 或 /records?after=N | ID升序，每页最多4条，下一页after=最后一条ID；无结果[] |
| POST /records/create | JSON id,value,label；201 |
| POST /records/update | JSON id,value,label；200 |
| POST /records/delete | JSON id；200 |

id 为1–1000000，value为完整i32，label为解码后≤256B UTF-8（允许空及NUL）。查询参数精准单项；POST只收标准 application/json、明确 Content-Length、≤8192B完整JSON、头≤2048B。重复所读JSON字段、错误类型、非法UTF-8和surrogate、越界拒绝；其他字段忽略，不是完整schema验证。Origin、非本机 Host、chunked、编码路径等沿用std:http拒绝规则。SQLite临时锁争用/一般存储错误=503，失败事务回滚；回滚失败终止整个会话并尝试关闭连接。所有响应都有精确字节Content-Length且关闭连接。没有跨进程连接池、远程协议、TLS、登录身份鉴权或防恶意本机进程权限隔离；写模式仅允许显式授权的本机实验，任何本机进程可访问，不应装敏感数据或共享端口。DB路径和资源限制同 [std:sqlite 示例](../sqlite-records/README.md)。

## 中文调用同一独立包

```sh
cp -R "$SDK/examples/record-crud/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias records "$work/records.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh" --serve
```

真实中文控制 `允许修改` 真/假；重新 lower/lock 后假=POST403，GET仍可用。中文运行最多4连接，临时隔离数据库不自动复制到用户项目。Native 跨进程持久化在前面独立目录验证。部署级鉴权、生产数据库/MySQL和正式公共HTTP框架不在本版本能力内。

## 1.1.0 本机开发服务

普通包新增 serve_dev(port, limit, write)，只在回环127.0.0.1监听，每次accept最长30秒，空闲超时继续，单请求读取和响应各自限时，总连接上限1–100000；不再给开发进程固定20秒截止。短样例serve的合同、路由和限制不变。显式启动 native app 的 dev-write 或 dev-query（默认8765），或者使用新 zh-crud-dev 模板并编译 lower 后的入口。按 Ctrl+C 停止或达到连接上限自动退出；操作同一项目合成SQLite文件。非生产服务，不改变Origin、Host或其他安全验证。详见[开发快速起步](../../GETTING-STARTED.md)。

## 1.2.0 常规 REST 路由（独立选择）

同一个本地 SQLite 数据层，新增 `serve_rest(port, limit, write)` 与 `serve_rest_dev(port, limit, write)`。旧入口及其 POST 子路径完全保留。原生应用参数 `rest-dev-write` / `rest-dev-query` 启动 8765 回环服务；中文模板可把 `记录.serve_dev(...)` 改成 `记录.serve_rest_dev(...)`，重新 lower 和 locked build。REST 模式：

| 方法 | 路径 | 正文/作用 |
|---|---|---|
| GET | /records 或 /records?after=7 | 分页列表 |
| GET | /records/7 | 单条记录 |
| POST | /records | {"id":7,"value":1,"label":"中文"} |
| PUT | /records/7 | {"value":2,"label":"更新"}，完整替换，路径 ID 为准 |
| DELETE | /records/7 | 无正文 |
| PATCH | /records/7 | 405（部分更新语义不在本示例实现） |

示例仍受只读/可修改模式、回环限制和同一 SQLite 参数化事务约束。验证失败不写库，不能把这个开发服务直接暴露至外网。实际回归包含删除/查询/完整替换、拒绝部分替换、重启后持久化和独立 SQLite 读取。
