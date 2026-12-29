# 中文直接使用标准库 / Direct Chinese standard library

不再需要给每个函数写包装包。固定语法和所有权由同一编译器负责；不会因为导入而自动扩大权限。这些例程使用 SDK 标准库。MySQL 示例仅使用临时测试账号。

在 SDK 根目录运行：

~~~sh
SDK="$(pwd -P)"
"$SDK/moraine" zh run "$SDK/examples/zh-direct-stdlib/codec.zh"
~~~

codec 将两个字节写入 0x1234（4660），再以相反操作读取，检查结果和原始字节；成功退出 0，无输出。

## 实际本机 SQLite

以下在新的临时项目目录中写入合成记录。需要系统 SQLite ≥3.31。

~~~sh
work="$(mktemp -d)"
"$SDK/moraine" project init --name directdb --project "$work/db"
chmod 700 "$work/db"
cp "$SDK/examples/zh-direct-stdlib/sqlite.zh" "$work/db/main.zh"
cat > "$work/db/moraine.json" <<'JSON'
{"version":1,"name":"directdb","entry":"main.mor","capabilities":["heap","db.local"]}
JSON
"$SDK/moraine" zh lower --project "$work/db" "$work/db/main.zh" > "$work/db/main.mor.new" &&
  mv "$work/db/main.mor.new" "$work/db/main.mor"
"$SDK/moraine" project lock --project "$work/db"
"$SDK/moraine" zh run --project "$work/db" --locked "$work/db/main.zh"
"$SDK/moraine" project build --project "$work/db" --locked
(cd "$work/db" && ./.moraine/directdb)
~~~

有界 zh run 在临时快照中运行，不写项目数据库；最后普通可执行文件才在明确私有目录持久化 direct.db。SQLite 运行时要求真实当前目录权限为 700、数据库文件 600。记录以参数绑定写入最大 i64 ID 和中文标题，独立查询：

~~~sh
python3 - "$work/db/direct.db" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    print(db.execute('select id, title from records').fetchall())
PY
~~~

预期 [(9223372036854775807, '中文记录')]。

## 实际本机 HTTP 接口

~~~sh
"$SDK/moraine" project init --name directhttp --project "$work/http"
cp "$SDK/examples/zh-direct-stdlib/http.zh" "$work/http/main.zh"
cat > "$work/http/moraine.json" <<'JSON'
{"version":1,"name":"directhttp","entry":"main.mor","capabilities":["heap","stdout","stderr","net.loopback"]}
JSON
"$SDK/moraine" zh lower --project "$work/http" "$work/http/main.zh" > "$work/http/main.mor.new" &&
  mv "$work/http/main.mor.new" "$work/http/main.mor"
"$SDK/moraine" project lock --project "$work/http"
"$SDK/moraine" zh run --project "$work/http" --locked "$work/http/main.zh" --serve
~~~

程序输出实际随机本机端口，5秒内在另一个终端请求一次 GET http://127.0.0.1:<端口>/health，响应200、JSON {"status":"中文接口正常"}，随后关闭。其他路径404，正确路径的非 GET 请求405，严格解析/重复查询参数错误400；未授权 --serve 无法由中文运行器发起服务。这是一次性路由示范，不是长期运行或生产服务器；长期 CRUD 可用已提供的 zh-rest-dev 普通包模板。只监听本机回环，不提供登录鉴权、跨域或公网部署。

## 更快的已锁定项目方式（0.100.0）

在 SDK 根目录，使用 quickstart create zh-direct-codec / zh-direct-http / zh-direct-sqlite，目标必须是尚不存在且 SDK 外的目录。例如：

~~~sh
"$SDK/moraine" quickstart create zh-direct-sqlite "$work/quick-db"
cd "$work/quick-db"
# 编辑 main.zh
"$SDK/moraine" zh prepare --project . --locked main.zh
"$SDK/moraine" project build --locked
./.moraine/directdb
~~~

prepare 不运行、不构建、不改权限/依赖。仅在原锁有效时显式更新生成入口和锁。

## 真实中文 JSON 字段与结果文本（0.100.0）

~~~sh
"$SDK/moraine" zh run "$SDK/examples/zh-direct-stdlib/json.zh"
~~~

从合成 JSON 请求读取名称、转义中文数量字段，显式解码字节向量、校验 UTF-8、在普通函数中创建拥有文本并调用标准库序列化，预期输出 {"名称":"商品","数量":42}。不使用业务包装包，不联网。对于超出 JS Number 精度的 ID，请使用十进制文本。

## 中文 HTTP 查询 MySQL

[mysql-api.zh](mysql-api.zh) 在本机回环端口接收 GET /records/81，用预编译语句绑定路径编号，
返回 `{"数值":-17}`。在 SDK 根目录执行以下命令，可自动创建临时项目、隔离数据库、测试记录和客户端，
完成实际编译及五次请求后清理。需要本机已有 Oracle MySQL 8.x 服务端、开发库和 mysql_config，
缺少依赖时测试会显示 skipped。

~~~sh
PYTHONPATH=tests python3 -m unittest -v test_mysql.MysqlNativeTests.test_zh_http_mysql
~~~

示例的套接字是占位路径，测试只替换临时副本。仅允许 heap、stdout、stderr、net.loopback、
db.mysql.local。本例使用双连接池，借出前检查存活，全部失效时在执行 SQL 前重建。服务串行处理最多五个请求，接受连接的总等待期限为 20 秒，单次请求网络期限为
2 秒。仅用于本地查询演示，模拟凭据不可用于实际数据库。缺记录返回 404，编号无效返回 400，
不支持的请求方法返回 405，查询失败返回 503。
