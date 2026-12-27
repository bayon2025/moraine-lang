# 中文直接使用标准库 / Direct Chinese standard library

不再需要给每个函数写包装包。固定语法和所有权由同一编译器负责；不会因为导入而自动扩大权限。三个例程不需要第三方 .morpkg、账号或 AI Token。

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
