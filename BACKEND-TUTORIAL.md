# Moraine Web 开发手册

从一个返回 JSON 的中文接口开始，再做一个带角色权限的团队事项后台。前两个章节只用 SDK 和本机工具链。第 3 至 7 章使用专用测试数据库，所有练习请在新目录中完成。第 8 章单独演示网络扩展包。

| 想完成的功能 | 从哪里开始 | 如何确认 |
|---|---|---|
| 自定义成功、失败和框架响应 | 第 13 章，公共响应函数 | /denied 返回 HTTP 401 和业务码 10001 |
| 返回第一条 JSON | 第 2 章，中文路由 | GET /hello 返回 200 |
| 保存并查询事项 | 第 3 至 6 章，模型、路由、MySQL | POST /tasks 返回 201，分页读到新记录 |
| 限制写入权限 | 第 6 章，登录和角色 | 未登录返回 401，只读用户创建返回 403 |
| 防止重复扣减 | 第 6 章，团队名额事务 | 重复创建返回 409，剩余名额不变 |
| 本机 TLS 联调 | 第 7 章，HTTPS | 验证证书并检查 /ready |
| 体验中文团队工作台 | 第 10 章，真实 MySQL 和浏览器 | 切换团队、管理授权和下载文件 |
| 升级 SDK 和 Web 包 | 第 11 章，升级与回退 | 验证 0.225.0 并完成锁定构建 |
| 从仓库添加依赖 | 第 8 章，签名包 | 锁定检查通过 |

## 1. 安装和确认环境

从 0.220.0 或更早的网络版升级时，请重新运行安装页的一行命令，再执行 `moraine versions --verify`。旧版项目请先备份，工作台数据库升级步骤见第 10 章。

打开[安装页](https://bayon2025.github.io/moraine-lang/)，复制适合当前版本的安装命令。Intel Mac（macOS 13+）推荐独立安装，工具链自带 Python、Clang 兼容编译器及 OpenSSL；其他支持平台的源码 SDK 需要自行准备 Python 3.11/3.12、Clang、OpenSSL 3 和 curl。安装后在同一个终端检查工具链和中文扩展。

```sh
moraine --version
moraine doctor
moraine frontend list
```

中文扩展列表应包含 `zh .zh installed`。Intel Mac 新版独立安装器会配置 zsh 稳定 PATH，新开的系统终端及更新后的代码工坊终端可以直接使用。旧安装可重复运行新版安装入口，无需再次下载。源码 SDK 安装器仅设置当前终端，新终端使用下行；不同渠道的 PATH 不要混用。

```sh
export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
```

数据库章节需要 Oracle MySQL 8.x 服务端、客户端和开发库（mysql_config），HTTPS 章节还要 Nginx。其他安装方式见[安装指南](INSTALL.md)。

## 2. 第一个中文接口（无数据库）

新建练习目录；下面所有工程均在 SDK 外。

```sh
mkdir -p "$HOME/moraine-work"
cd "$HOME/moraine-work"
moraine new hello-api --template zh-web --port 8765
cd hello-api
moraine list
moraine project build --locked
./.moraine/server
```

在另一终端（服务默认回环，有限请求数与空闲时间）：

```sh
curl --noproxy '*' http://127.0.0.1:8765/health
curl --noproxy '*' -H 'Content-Type: application/json' \
  -d '{"姓名":"小林","年龄":25}' http://127.0.0.1:8765/users/preview
```

两次请求均返回 200。第一条响应是 `{"ok":true}`，第二条是 `{"姓名":"小林","年龄":25}`。预览接口只校验并返回数据，不写入数据库。按 Ctrl+C 停止服务后，打开 `main.zh`，找到函数 `路由`，在它最后一行 `返回 请求.错误(404)` 前插入以下代码（保留四个空格缩进）。

<!-- first-route -->
```text
    若 请求.匹配路径("/hello")
        若 请求.请求方法() != 1
            返回 请求.仅读取()
        设 正文: 文本 = 文本()
        若 !追加文本(正文, "{\"message\":\"你好，Moraine\"}")
            返回 请求.错误(503)
        返回 请求.响应(200, 正文)
```

```sh
moraine zh prepare --project . --locked main.zh
moraine project build --locked
./.moraine/server
# 另一终端:
curl --noproxy '*' http://127.0.0.1:8765/hello
```

期望 `{"message":"你好，Moraine"}`。带合法 JSON 正文的 POST /hello 返回 405（缺少必要 Content-Type 可能先返回 415）。若端口占用，改 main.zh 中的监听端口再 prepare/build，或监听 0 以使用系统分配的端口。开发模式可用 `moraine dev --serve` 自动重新编译并重启；重启会丢失进程内状态。

### 读懂路由和响应

`请求.匹配路径` 只判断 URL 路径。继续用 `请求.请求方法()` 限定 GET，方法错误时由 `仅读取` 返回 405。`文本()` 新建响应缓冲区，追加失败就提前返回 503。案例使用固定 JSON，处理用户输入时请用结构映射与序列化，避免把输入直接拼进 JSON。

在服务还在运行的终端旁另开窗口，加上 -i 查看状态行和响应头。下面两次请求应分别得到 405 和 404。

```sh
curl --noproxy '*' -i -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8765/hello
curl --noproxy '*' -i http://127.0.0.1:8765/missing
```

## 3. 后台工程组织

安装好 Oracle MySQL 8.x 后，先运行 `moraine web admin-demo`。它使用独立临时数据库，自动清理，不读取现有数据库连接。练习用自己的专用空数据库；下面将真正增加一张模型表和两个 API。

```sh
cd "$HOME/moraine-work"
moraine new team-api --template zh-admin
cd team-api
moraine web routes --list
moraine project check --locked
```

| 文件 | 用途 |
|---|---|
| main.zh | 中文业务代码、接口和服务入口；日常编辑这里 |
| main.mor | 中文前端生成英文核心代码；不要手改 |
| models.json | ORM 模型描述 |
| schema.sql | 初始化数据库的 DDL（只用于空数据库） |
| routes.json | 旧式显式路由表；中文接口声明自动进入生成区 |
| moraine.json | 项目入口、能力和依赖版本 |
| moraine.lock | 依赖与源文件哈希；不要手改 |
| vendor/ | 局部扩展源码；不要手改已经锁定的包 |
| .moraine/ | 项目编译输出 |

上面的模板会自动创建 main.zh、main.mor、moraine.json、moraine.lock、依赖目录、模型、路由表和初始 schema.sql，不需要手动新建这些文件。日常编写中文程序只改中文业务源码；涉及持久化结构时再编辑 models.json。不要复制或修改 main.mor 中自动生成的 zh_ 开头标识符，也不要手改 vendor 下已锁定的依赖。修改中文接口后按第 4 章生成路由、准备源码及编译。

## 4. 新增事项模型、读写接口

在 `models.json` 的 models 数组末尾加一个对象（注意逗号），把顶部 version 从 0.14.0 改为 0.15.0，这是练习工程自己的 ORM 包版本。

<!-- task-model -->
```json
{"name":"Task","zh":"事项","table":"tasks","objects":true,"fields":[
  {"name":"title","zh":"标题","type":"text"},
  {"name":"priority","zh":"优先级","type":"i32"}
]}
```

生成、核验新包和 DDL：

```sh
moraine orm generate models.json -o generated
moraine package verify generated/orm.morpkg
```

把 `moraine.json` 中 dependencies.orm 的 version 改为 `0.15.0`；保留 path 为 `vendor/orm`。将旧供应包先移到工程外的新备份路径（若备份已存在，请先另选路径）。安装命令不会覆盖原目录。

```sh
mv vendor/orm ../team-api-orm-0.14.0-backup
moraine package install --alias orm generated/orm.morpkg
cp generated/schema.sql schema.sql
moraine project lock
```

上面的 lock 在还没有修改中文代码时重锁已审核的新依赖。已有数据库不得再次运行 schema.sql，应先生成并审核增量迁移；参见[ORM 迁移教程](examples/orm/README.md)。

现在在 main.zh 中 `# moraine web routes begin` 标记之前（不要改生成区）添加：

<!-- task-routes -->
```text
结构 事项资料 映射 模型.Task
    编号: 整数 映射 "id" 校验 正数
    标题: 文本 映射 "title" 校验 字节范围(1, 64)
    优先级: 整数 映射 "priority" 校验 整数范围(1, 5)

接口 获取 "/tasks" 事项列表
    使用 登录验证
    使用 权限验证("团队查看")
    返回 统一分页 事项资料

接口 提交 "/tasks" 创建事项
    使用 登录验证
    使用 管理员验证
    设 事项 = 请求.严格解析为<事项资料>()
    返回 事项资料.创建(事项)

```

每次新增接口，先生成路由，再准备和编译：

```sh
moraine web routes --write
moraine web routes --check
moraine zh prepare --project . --locked main.zh
moraine project build --locked
```

`统一分页` 返回 items、total、page 等分页数据。这里继续使用模板中已有的只读权限名，所有已登录人员可读、管理员可写；这不是按记录所有人授权。ID、标题、优先级经过严格解析及范围检查。

## 5. 专用数据库与私有配置

代码工坊中文后台工程点击运行，选择“启动专用开发库”：首次为本工程新建独立 MySQL 私有实例并导入 schema.sql，停止服务后保留数据。之后运行直接复用，不自动覆盖已存在的表或导入新 schema。也可选择“查看官方配置手册”或“选择已有配置”，按以下步骤准备专用库及项目外私有 JSON。无需数据库的 zh-web 模板可直接运行。 工程工具 → 数据库管理可查看 Socket、数据库名及管理账号，点击复制本机密码。Navicat 新建 MySQL 连接，主机 localhost，高级设置使用 Socket 文件，无 TCP 端口。管理账号仅具备本项目库权限，与应用最小权限账号分离。停止工程会关闭专用数据库，数据保留；下次运行再连接。

0.162.0 的默认本机后台模板要求 **canonical 私有 Unix socket**（0.162.0显式启用的 MySQL TLS 模板见第 12 章）：socket 与其直接父目录均由当前普通用户拥有，父目录权限 0700。系统 MySQL 的共享 /tmp/mysql.sock、mysql 用户拥有的 socket 或 TCP 连接不符合本模板的约束，不要通过 chmod、chown 或切换 root 来放宽它。

### 启动一个独立练习数据库

准备 Oracle MySQL 8.x 的 mysqld、mysql、mysql_config 和 OpenSSL；`command -v mysqld` 必须找到实际安装的 8.x。以下脚本只创建自己的全新临时数据目录、私有 socket 和专用练习库，不连接、不启动、不停止已有 MySQL 实例，不监听 TCP。脚本不需要 sudo，保持当前普通登录用户执行。练习结束后停止并清除自己的临时数据库；需要持久化数据的正式开发请另行设计受支持的私有实例，勿直接套用这个销毁式脚本。

在已生成 schema.sql 的 team-api 工程目录，将下面保存为 `course-db.sh`，执行 `bash course-db.sh`，保持此终端打开。所有宿主配置、登录路径和临时数据均独立。脚本中的初始密码为空的 root 仅用于引导独占私有 socket，不能用于共享主机或公网；应用使用随机密码及仅练习库 DML 权限的 course_api。

<!-- course-db-script -->
```bash
#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$(id -u)" -ne 0 || { echo "请用普通用户运行"; exit 1; }
test -f schema.sql || { echo "请在已生成 schema.sql 的工程目录运行"; exit 1; }
mysql_config --version | grep -E '^8[.]'
mysqld_path=$(python3 -c 'import pathlib,shutil; print(pathlib.Path(shutil.which("mysqld")).resolve(strict=True))')
basedir=$(dirname "$(dirname "$mysqld_path")")
mysql_path="$basedir/bin/mysql"
test -x "$mysql_path"
"$mysqld_path" --no-defaults --version | grep -E 'Ver 8[.]'
work=$(mktemp -d /tmp/moraine-course-db.XXXXXX)
work=$(cd "$work" && pwd -P)
chmod 700 "$work"
dbpid=""
cleanup() {
  if [[ -n "$dbpid" ]] && kill -0 "$dbpid" 2>/dev/null; then
    kill -TERM "$dbpid" || true
    for ((tries=0; tries<60; tries++)); do
      kill -0 "$dbpid" 2>/dev/null || break
      sleep 0.5
    done
    if kill -0 "$dbpid" 2>/dev/null; then kill -KILL "$dbpid" || true; fi
    wait "$dbpid" || true
  fi
  # work 仅为本次 mktemp 创建的专用练习目录。
  rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
mkdir -m 700 "$work/data" "$work/home" "$work/temp"
socket="$work/course.sock"
python3 -c 'import os,sys; assert len(os.fsencode(sys.argv[1])) < 104, "socket path too long"' "$socket"
export HOME="$work/home"
export MYSQL_TEST_LOGIN_FILE="$work/home/isolated-login.cnf"
export TMPDIR="$work/temp"
opts=(--no-defaults "--basedir=$basedir" "--datadir=$work/data"
      --skip-networking --mysqlx=OFF --skip-log-bin)
"$mysqld_path" "${opts[@]}" --initialize-insecure "--log-error=$work/init.log"
"$mysqld_path" "${opts[@]}" "--socket=$socket" "--pid-file=$work/mysqld.pid" \
  "--log-error=$work/server.log" "--tmpdir=$work/temp" \
  --innodb-buffer-pool-size=32M --max-connections=12 --performance-schema=OFF \
  --skip-name-resolve --secure-file-priv=NULL --local-infile=OFF --event-scheduler=OFF &
dbpid=$!
admin=("$mysql_path" --no-defaults --protocol=SOCKET "--socket=$socket"
       --user=root --skip-password --batch --raw --skip-column-names --connect-timeout=2)
ready=0
for ((attempt=0; attempt<120; attempt++)); do
  kill -0 "$dbpid" 2>/dev/null || { tail -n 15 "$work/server.log"; exit 1; }
  if [[ -S "$socket" ]] && identity=$("${admin[@]}" --execute='SELECT @@socket,@@datadir,@@skip_networking' 2>/dev/null); then
    expected=$(printf '%s\t%s/\t1' "$socket" "$work/data")
    [[ "$identity" == "$expected" ]] || { echo "实例身份核验失败"; exit 1; }
    ready=1
    break
  fi
  sleep 0.5
done
[[ "$ready" = 1 ]] || { echo "练习实例启动超时"; exit 1; }
python3 -c 'import os,stat,sys; p=sys.argv[1]; d=os.stat(os.path.dirname(p)); s=os.stat(p); assert os.path.realpath(p)==p and stat.S_ISSOCK(s.st_mode) and d.st_uid==s.st_uid==os.getuid() and stat.S_IMODE(d.st_mode)==0o700' "$socket"
password=$(openssl rand -hex 32)
printf "CREATE DATABASE moraine_course CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;\nCREATE USER 'course_api'@'localhost' IDENTIFIED BY '%s';\nGRANT SELECT,INSERT,UPDATE,DELETE ON moraine_course.* TO 'course_api'@'localhost';\n" "$password" | "${admin[@]}"
"${admin[@]}" moraine_course < schema.sql
printf '\n练习数据库已就绪，仅本机私有 socket。\nsocket=%s\nuser=course_api\npassword=%s\nschema=moraine_course\n' "$socket" "$password"
unset password
printf '请保持终端打开；关闭 API 后，在这里按 Enter 停止并销毁本次练习库。\n'
read -r _
```

从输出取得 socket、密码、用户名、库名，在另一个终端继续 API 配置；不要把密码复制到仓库、聊天或截图。数据仅用于练习。退出前先关闭 API（见第 6、7 节），再回到数据库终端按 Enter；脚本只关闭自身启动的 PID 并清理本次 mktemp 目录。下一次执行会新建空数据库和不同 socket、密码，需要重新填写配置。若您已有满足上述私有 socket 条件的独立开发实例，可手工建一个空数据库、创建仅有 DML 权限的运行账号并导入 schema.sql；不要使用已有业务库或长期 root 连接。

生成两个应用登录凭据：

```sh
moraine web account-token --id 1 --role admin
moraine web account-token --id 2 --role reader
```

命令显示随机原始 login_token 与 account 摘要。只将 account 对象复制到私有配置；原始 login_token 在密码管理器保存，不入 Git 或配置。以下用私人目录，先限制权限再编辑：

```sh
mkdir -p "$HOME/.config/moraine-course"
chmod 700 "$HOME/.config/moraine-course"
(umask 077; touch "$HOME/.config/moraine-course/admin.json")
chmod 600 "$HOME/.config/moraine-course/admin.json"
```

用编辑器填写 JSON（占位必须替换）。配置文件在工程之外，并使用实际 canonical 路径：`cd "$HOME/.config/moraine-course" && pwd -P` 返回的绝对目录，再拼接 /admin.json；不得用符号链接作为配置文件。若 HOME 本身是符号链接，下文启动命令中的路径也用该 canonical 绝对路径替换。

```json
{
  "socket": "/实际路径/mysql.sock",
  "user": "course_api",
  "password": "<数据库专用账号密码>",
  "schema": "moraine_course",
  "accounts": [
    {"id":1,"role":"admin","token_sha256":"<第一个命令的64字符摘要>"},
    {"id":2,"role":"reader","token_sha256":"<第二个命令的64字符摘要>"}
  ]
}
```

此方案用于随机高熵服务令牌，不支持自选人类密码；请勿把 SHA-256 当作密码 KDF。

## 6. 运行、登录与验收

```sh
./.moraine/admin "$HOME/.config/moraine-course/admin.json"
```

首行显示实际监听端口（模板默认 0 自动分配）。另开终端，设置 base（下面端口替换为实际值），先检查服务存活与数据库就绪。模板 /ready 检查团队和成员表，不是对任意自定义模型的全量探测；本教程还会调用新 API 验证事项表。部署仅限本机单用户；HTTP curl 命令行头可能被同权限本机进程读取，勿在共享主机上使用真实凭据。

```sh
base=http://127.0.0.1:实际端口
curl --noproxy '*' "$base/health"
curl --noproxy '*' "$base/ready"
```

使用原始 login_token 登录（下面 read 命令避免写入 shell 历史；不要显示 xtrace、保存实际令牌到命令记录或截图）。会话 token 在响应中，复制到临时变量；有效期 900 秒。

```sh
set +x
printf '管理员 login_token: '
read -r -s LOGIN_TOKEN; printf '\n'
SESSION=$(curl --noproxy '*' -sS -H "Authorization: Bearer $LOGIN_TOKEN" \
  -H 'Content-Type: application/json' -d '{}' "$base/auth/login" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
unset LOGIN_TOKEN
curl --noproxy '*' -H "Authorization: Bearer $SESSION" \
  -H 'Content-Type: application/json' -d '{"id":1,"title":"实现接口","priority":2}' "$base/tasks"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" "$base/tasks?page=1&limit=10"
```

期望创建 201、分页 200，非法优先级或额外字段 400；无会话 401；reader 创建 403。用同一会话运行团队与成员事务：

```sh
curl --noproxy '*' -H "Authorization: Bearer $SESSION" \
  -H 'Content-Type: application/json' -d '{"id":1,"name":"研发组","seats":2}' "$base/teams"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" \
  -H 'Content-Type: application/json' -d '{"id":1,"team_id":1,"name":"小林"}' "$base/members"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" \
  -H 'Content-Type: application/json' -d '{"id":1,"team_id":1,"name":"重复成员"}' "$base/members"
curl --noproxy '*' -H "Authorization: Bearer $SESSION" "$base/teams"
```

首次创建成功；第二次成员 ID 冲突返回 409，扣减名额和创建成员整个事务回滚，所以团队剩余名额为 1。源码中的 加入团队 函数即“扣减名额 + 新增成员”，事务失败返回失败分支；不是靠前端手工补偿。业务中需要为新的多步写入实现同样显式事务。

```sh
curl --noproxy '*' -H "Authorization: Bearer $SESSION" \
  -H 'Content-Type: application/json' -d '{}' "$base/auth/logout"
unset SESSION
```

### 复用连接与检查故障

先停止前面的服务。在新建的 0.159.0 团队后台中，以下命令打开进程复用和有界排队。服务重启后需要重新登录。先读 /ready，再在同一会话连续读取 /tasks，确认结果一致。

```sh
MORAINE_WORKER_REUSE=1 MORAINE_WORKER_QUEUE=1 ./.moraine/admin "$HOME/.config/moraine-course/admin.json"
```

每个工作进程独占一个连接池，每次借出前检查连接，归还时清理事务。数据库断开后请求可能返回 503。恢复数据库后再次查询 /ready。对于提交结果未知的写入，先核对业务记录再决定如何处理。练习数据库退出就会清空，不能用于持久化。详见[连接与排队设置](examples/web/README.md)。

### 按团队属性筛选成员

在 team-api 中生成另一份候选模型。按团队名和成员编号下界筛选，保持原始 models.json 不变。下例承接第 4 章的 0.15.0 版本。

```sh
moraine orm query models.json --model 成员 --name by_team --zh 按团队名筛选成员 --version 0.16.0 \
  --where 团队编号.名称 --where '编号>=' --sort 编号 > filtered.json
moraine orm generate filtered.json -o filtered
```

点号左边是当前模型的外键字段，右边是父表字段。生成的查询依次接收连接、团队名称、编号下界、每页条数和偏移量。值通过参数绑定传入，只返回成员列。请先检查生成物，需要使用时再按第 4 章更新包和锁文件。

## 7. 本机 HTTPS 和故障诊断

关闭直接 HTTP 服务。准备受信 CA 签发的 localhost 证书、匹配私钥，私钥 0600，文件在工程外。安装并验证受维护的 Nginx 和 OpenSSL。使用真实文件位置替换变量：

只想试用本机 HTTPS、没有自己的 CA 时，用以下独立**测试专用**证书流程（在项目外创建新目录；不会写系统 CA 或真实证书）：

```sh
tls_dir=$(mktemp -d)
chmod 700 "$tls_dir"
(
  umask 077
  cd "$tls_dir"
  openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=Moraine test only CA' \
    -addext 'basicConstraints=critical,CA:TRUE' -keyout ca-key.pem -out ca.pem
  openssl req -newkey rsa:2048 -nodes -subj '/CN=localhost' -keyout key.pem -out cert.csr
  printf 'subjectAltName=DNS:localhost\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n' > ext.cnf
  openssl x509 -req -in cert.csr -CA ca.pem -CAkey ca-key.pem -CAcreateserial \
    -out cert.pem -days 1 -extfile ext.cnf
)
CERT="$tls_dir/cert.pem"
KEY="$tls_dir/key.pem"
CA="$tls_dir/ca.pem"
```

```sh
moraine web serve --project . --config "$HOME/.config/moraine-course/admin.json" \
  --cert "$CERT" --key "$KEY" --ca "$CA" --hostname localhost --port 8443
# 另开终端
curl --cacert "$CA" --noproxy '*' https://localhost:8443/health
curl --cacert "$CA" --noproxy '*' https://localhost:8443/ready
```

使用上述变量启动 serve，另一终端需要将 CA 指向同一个目录下的 ca.pem，再执行 curl。练习完成、服务停止后删除该次专用临时目录；切勿把这组私钥或测试 CA 用于生产。不要用 -k 绕过验证。详见[HTTPS 部署边界](examples/web/README.md#https-本机安全部署)。真实公网需要额外隔离、身份系统、审计、证书管理与持续运维，当前不保证。

| 问题 | 排查 |
|---|---|
| 找不到 moraine / 版号错误 | 检查安装器打印 PATH、command -v moraine、moraine versions |
| 无编译器或 mysql_config | moraine doctor，按操作系统安装受支持依赖 |
| 路由变化或锁过期 | 路由变化先 routes --write；普通中文源码 prepare --locked；显式修改依赖后审阅并 project lock |
| 400/401/403 | 检查字段类型、必填项、当前会话令牌和角色 |
| 409 | 查询业务状态，检查 ID 冲突或名额；不要自动重复非幂等写入 |
| 503 | 检查 /health 与 /ready、socket、运行账号权限、schema；并行业务槽有限 |
| TLS 验证错误 | 检查 CA、证书链和 localhost 主机名；不要跳过验证 |

后续：阅读 [中文语法](CHINESE.md)、[Web/会话与权限](examples/web/README.md)、[ORM/迁移](examples/orm/README.md)、[包开发与发布](PACKAGES.md)、[Vue 3 同源开发联调示例](examples/vue-records/README.md)。教程中的后端代码与模板使用相同普通扩展机制。官方签名仓库提供预览包，暂未开放社区自助发布。

## 8. 从签名仓库添加 Web 和 ORM

在线安装已配置官方仓库。新建一个空项目练习依赖管理，避免与前面模板自带的本地包混用。同步需要联网，之后可在有效缓存中查询。先预览变更，再写入依赖与锁文件。

```sh
cd "$HOME/moraine-work"
moraine new extension-api --zh
cd extension-api
moraine registry sync
moraine search web
moraine add web --dry-run
moraine add web
moraine add orm
moraine list
moraine project check --locked
```

安装包不会自动授予网络或数据库权限。仓库的 orm 是示例模型，自己的业务表按第 4 章生成。MySQL 驱动由标准库提供。中文前端跟随 SDK 独立下载和校验，普通扩展包不能替换编译器插件。自建仓库和独立信任配置见[签名仓库教程](REGISTRY.md)。

## 9. 维护者可复验的首次使用闭环

在隔离测试机准备 Oracle MySQL 8.x、Nginx、OpenSSL、Python 和工具链，在已审阅的 SDK 根执行：

```sh
PYTHONPATH=tests python3 -m unittest -v test_sdk_online.SignedSDKTests.test_first_backend_from_online_install
```

测试先生成**合成**发行密钥、私有 TLS 服务和版本化 SDK，在全新 HOME 中从 HTTPS 下载并安装，随后从另一套已签名扩展快照联网获取 Web/ORM，再做真实 MySQL 查询、事项接口、事务、权限与 HTTPS。缺关键依赖则失败，不把跳过算作完整验收。测试只使用临时数据并清理，不能替代公开真实发行服务器的验收。发布前应由独立人员按真实部署地址再次安装并验收。

完成入门后，从[工单与预算后端实验](examples/backend-labs/README.md)创建两个有不同业务模型的独立工程，练习原子状态流转和避免超支的事务。

## 10. 中文团队工作台（0.159.0）

完成第 1 章的网络安装后，在终端执行下面的命令。需要 Python 3.11 或 3.12、Clang、OpenSSL 3、Nginx、Oracle MySQL 8.x 的 mysqld、mysql 和 mysql_config。以普通用户运行。演示只监听本机，使用临时私有数据库，退出后数据清空。

```sh
moraine doctor --web
moraine web office-demo
```

诊断命令检查平台、编译环境和外部工具路径，可加 `--json`。工具存在不代表版本匹配或数据库可用。等终端显示 HTTP ready 后打开 http://127.0.0.1:8765/ 。端口占用可加 `--port 8877`。终端显示三枚临时登录令牌，请避免录屏或共享终端。演示使用本机 HTTP，下面的独立项目可启用 TLS。

1. 用管理员令牌登录，查看预置的产品组和研发组。创建编号 3、名额 4 的团队，再添加一名团队编号为 3 的成员。团队剩余名额应变为 3。
2. 选择一个小文件，填入附件编号 7 和团队编号 3。上传后按编号下载。下载文件以 attachment-7.bin 保存，内容与原文件一致。附件编号全库唯一。
3. 在只读账号授权区把账号 2 分配给团队 3，保留原授权。退出后用账号 2 的令牌登录，在下拉框中切换团队 1、3 查看各自成员。授权变更后可以直接点击“刷新授权”。账号 3 仍属于研发组，下载团队 3 的文件会收到 403。只读账号没有写入权限。
4. 点击页面右上角的接口文档链接查看 OpenAPI JSON。用 Ctrl+C 停止服务并清理演示环境。

### 在工作台查授权历史和修改姓名（0.160.0 源码版）

在源码仓库执行 `./moraine web office-demo`，用管理员登录。给账号 2 分配团队 2，再撤销这一项。打开“授权历史”，输入账号 2 并查询。最上面两条应依次是单项撤销、分配团队。点“显示全部”恢复全部账号。演示初始化时直接写入的授权没有变更流水。

每页最多 20 条，按流水号从大到小排列。授权变更后列表回到筛选结果的第一页。其他管理员可能同时操作，翻页期间有新记录时可重新查询。只读账号不能查看流水。

| 管理员接口 | 用途 |
|---|---|
| GET /grant-audit?offset=0 | 全部账号的授权变更 |
| GET /grant-audit/2?offset=20 | 账号 2 的第二页 |

返回数组中的 `id` 为十进制字符串，`actor` 为操作人编号，`account_id` 为只读账号编号。正的 `team_id` 表示分配，负数表示撤销对应团队，0 表示撤销全部。页面显示的是历史编号，不能据此推断当前权限。

在成员行点击“改名”，输入新姓名并确认。姓名限 1–64 个 UTF-8 字节。改名保留编号、团队和剩余名额，不改变登录账号，也不写入授权历史。

已有 0.159.0 工作台可以沿用原库。用新模板在另一个目录生成工程，合并 main.zh 的授权历史函数和接口，再运行 `moraine web routes --write` 和 `moraine project build --locked`。用新版 SDK 重启控制台。未添加这两个接口的旧工程会隐藏历史区域。

### 成员完整生命周期与附件目录（0.161.0）

成员行可改名、调动和移除。先创建两个团队，再添加成员。调动时填写目标团队编号，成功后原团队名额加一、目标团队名额减一；移除归还一个名额。目标满员、原团队已变化或重复提交返回 409，任何一步失败均回滚。成员编号不可通过改名改变。

管理员可按成员编号查询操作审计，包含添加、改名、跨团队调动和移除。每页最多 20 条，流水号与 UTC Unix 微秒时间戳（created_at_us）用字符串保存精度，浏览器显示本地时间。原/新团队为 0 分别表示添加/移除，二者相等表示改名。审计与成员和名额变更在同一 MySQL 事务内提交，不记录演示直接初始化的 SQL。

| 管理员接口 | 请求 |
|---|---|
| POST /members/move/10 | {"from":1,"to":2} |
| POST /members/remove/10 | {"from":2} |
| GET /member-audit?offset=0 | 全部成员操作 |
| GET /member-audit/10?offset=20 | 成员 10 的下一页 |

“小附件”区可按团队查看文件编号和名称，直接下载或由管理员删除。只读账号自动使用当前授权团队，切换或撤权后清空旧列表。`GET /teams/files/1?offset=0` 每页最多 20 条，不返回附件内容；下载仍需独立鉴权。二进制对象库仍按编号访问，暂不提供目录列表。

已有 0.160 工程先备份并停止服务，在测试副本合入新模板的成员和附件接口与代码。确认原库没有 member_audit 表后运行下列增量 DDL；不要重新导入完整 schema.sql。再生成路由、重锁和编译，使用新版 SDK 重启。旧工程未声明新路由时，控制台不会显示相应入口。既有成员不补造历史。

```sql
CREATE TABLE member_audit (
 id BIGINT AUTO_INCREMENT PRIMARY KEY,
 actor INT NOT NULL, member_id INT NOT NULL, old_team INT NOT NULL, new_team INT NOT NULL,
 created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6),
 created_at_us BIGINT NOT NULL DEFAULT (CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(6))*1000000 AS SIGNED)),
 INDEX member_history (member_id,id)
) ENGINE=InnoDB;
```

### 创建自己的工程

以下命令会创建一个新项目。如果 office 目录已经存在，请换一个项目目录名。

```sh
mkdir -p "$HOME/moraine-work"
cd "$HOME/moraine-work"
moraine new office --template zh-office
cd office
moraine web openapi > openapi.json
moraine project build --locked
```

编辑 main.zh 中的中文接口。上传使用严格结构校验和标准库 Base64 解码。附件与团队通过外键关联，存储在 MySQL 中，服务端不会按客户端文件名写磁盘。浏览器通过 JSON 发送数据，当前每份原文件限 1–768 字节，文件名限 1–96 个 UTF-8 字节。更大的文件请使用下面的二进制接口。

| 方法和路径 | 身份 | 行为 |
|---|---|---|
| POST /files | 管理员 | 提交 id、team_id、filename、payload，成功返回 201 |
| GET /files/{id} | 管理员或所属团队只读账号 | 返回附件 JSON，payload 为 Base64 |
| DELETE /files/{id} | 管理员 | 成功返回 200，记录不存在返回 404 |

下面是一份内容为 hello 的请求体，要求编号 3 的团队已存在。

```json
{"id":7,"team_id":3,"filename":"hello.txt","payload":"aGVsbG8="}
```

### 启动带管理页的 HTTPS 服务

按第 5 章使用本工程 schema.sql 初始化独立空数据库、准备私有账号配置，再按第 7 章准备证书。不要向已有数据库直接导入整份 schema.sql。使用浏览器访问时需要浏览器信任的 localhost 证书。

```sh
moraine web serve --console --project . --config "$HOME/.config/moraine-course/admin.json" \
  --cert "$CERT" --key "$KEY" --ca "$CA" --hostname localhost --port 8443
```

管理页位于 https://localhost:8443/ 。管理页和 /openapi.json 无需登录即可读取，业务数据受会话保护。页面来自 SDK，定制业务路由后需自行适配前端。路由变化时先执行第 4 章的生成、准备和编译步骤，再重新导出文档、重启服务。文档覆盖账号后台的声明式路由、守卫和常见严格请求结构，手写响应和自定义校验仍需人工核对。此部署仅限本机联调。

### 上传二进制文件

`office-demo` 自动启用临时附件库。管理员登录后，在二进制文件区填入团队编号 1、文件编号 7，选择一个 1 MiB 的文件并上传。用相同编号下载，再切换只读账号验证下载权限。停止演示会清空文件。

独立项目默认关闭这项功能。需要保留文件时，在上面的 HTTPS 启动命令末尾追加 `--storage "$HOME/.config/moraine-course/objects"`。父目录须已存在，路径不能经过符号链接。首次启动请提供新目录或当前用户独占的空目录，后续使用同一目录，保留其中的隐藏标记文件。启动后访问 /openapi.json 查看新增接口。

文件地址为 `/objects/{team}/{id}`，两个编号均为 1 至 2147483647 的整数。下面假设已登录并将会话令牌保存在变量 SESSION 中。

```sh
url=https://localhost:8443/objects/1/7
curl --cacert "$CA" -f -H "Authorization: Bearer $SESSION" \
  -H 'Content-Type: application/octet-stream' -T ./sample.bin "$url"
curl --cacert "$CA" -f -H "Authorization: Bearer $SESSION" -o ./copy.bin "$url"
cmp ./sample.bin ./copy.bin
curl --cacert "$CA" -f -H "Authorization: Bearer $SESSION" -X DELETE "$url"
```

管理员 PUT 时需提供 Content-Length，文件限 1 字节至 16 MiB，同一团队下编号重复返回 409。管理员 DELETE 成功返回 204。管理员可下载所有团队的文件，只读账号只能下载所属团队的文件。SDK 代理按 64 KiB 分块传输，同时最多处理四个请求。未支持 multipart、断点续传和磁盘总配额。

文件独立于 MySQL，备份时需同时保存附件目录。团队创建时由 MySQL 触发器分配新的代号，同编号重建后旧文件不再可见。删除前应清理二进制文件，旧文件不会自动从磁盘删除。每个数据库须使用独立目录，重建库或恢复旧备份时不能混用其他时期的目录。0.141 的文件需在旧环境下载后重新上传。没有跨库事务，仅用于本机联调。

### 管理账号和授权

0.150 的工作台使用 Web 0.11.0 和新增的授权、审计、团队代号表。旧工程请先在新目录生成模板、使用独立空库验收。初始化 schema.sql 的数据库用户需要创建触发器的权限。运行服务用第 5 章的命名账号配置。演示中账号 1 是管理员，账号 2 和 3 是只读账号。账号由配置文件预先定义，修改令牌或角色后重启服务。不要把已有编号重新分配给其他人。

| 请求 | 调用人 | 用法 |
|---|---|---|
| GET /grants?offset=0 | 管理员 | 按团队编号、账号编号列出最多 20 条授权 |
| POST /grants | 命名管理员 | 发送 `{"id":2,"team_id":1}`，同一账号可加入多个团队，重复分配同一团队返回 409 |
| POST /grants/revoke | 命名管理员 | 发送 `{"id":2,"team_id":1}`，仅撤销指定团队，未授权时返回 409 |
| DELETE /grants/2 | 命名管理员 | 撤销账号 2 的全部授权，后续请求重新检查权限 |
| GET /scope | 已获授权的命名账号 | 查看编号最小的已授权团队，未分配时返回 403 |
| GET /scopes?offset=0 | 命名账号 | 本人授权记录，每页 20 条，未分配时返回空数组 |
| GET /scope/3 | 管理员或团队 3 的只读账号 | 读取团队 3 详情 |
| GET /teams/members/1?offset=0 | 管理员或所属团队只读账号 | 查看团队 1 的成员，每页最多 20 条 |

升级 0.149 工作台时，先备份并停止旧服务，再将新版模板代码与项目修改合并。仅限已确认 team_grants 原主键为 id 的 0.149 库，在测试副本执行下列迁移。新项目直接使用模板生成的 schema.sql。不要单独用 ORM 生成的基础表定义覆盖模板追加的复合主键、触发器和审计表。

```sql
ALTER TABLE team_grants DROP PRIMARY KEY, ADD PRIMARY KEY (id,team_id);
```

team_grants.id 表示账号编号，需与 team_id 组合定位唯一授权。不要用单字段查找或更新方法操作某一条授权。产生多团队记录后，恢复旧程序前须恢复对应的旧库备份。

全局列表 /teams、/members 和按成员反查团队仅向管理员开放。管理员角色独立于团队授权。授权接口只接受启动配置中的命名只读账号。移除账号前先撤销其授权。已下载的文件无法通过撤权收回。

在本工程的数据库中查询授权记录。team_id 为正表示新增，为负表示撤销相应编号的团队，0 表示全部撤销。API 的授权变更与日志在同一事务中提交，演示预置数据和手工 SQL 不经过此接口。

```sql
SELECT id, actor, account_id, team_id, created_at
FROM grant_audit ORDER BY id DESC LIMIT 20;
```

### 管理命名账号（0.151）

在第 5 章创建的私有配置目录内执行。以下示例假设账号 4 从未使用。每次变更都生成一份新配置，原文件保持不变，输出路径已存在时命令会拒绝写入。

```sh
cd "$HOME/.config/moraine-course"
moraine web accounts list --config admin.json
moraine web accounts add --config admin.json --id 4 --role reader -o added.json
moraine web accounts list --config added.json
```

add 的输出含一次性显示的 login_token。请妥善保存，避免将命令输出写入日志。使用 added.json 替换服务启动参数中的配置路径，重启服务，再用管理员账号为 4 分配团队。list 只显示编号、角色和退役编号。

```sh
moraine web accounts rotate --config added.json --id 4 -o rotated.json
```

使用 rotated.json 重启后新令牌生效，旧令牌失效。配置文件不会自动切换。服务重启时所有进程内会话失效。

移除账号前，先在管理页撤销该账号的全部授权，再执行以下命令，并改用 removed.json 重启。

```sh
moraine web accounts remove --config rotated.json --id 4 -o removed.json
```

remove 只修改账号配置，不连接数据库。退役编号保存在新配置的 retired_ids 中，沿用此配置时不能再次分配。回退配置可能恢复旧凭据，旧副本也要按私有配置保管。命令支持 1–16 个命名账号，编号 1–255，令牌字段为 token_sha256。变更后至少保留一个管理员。当前没有密码登录、自助注册或配置热加载。

### 导出原生 API

在已准备好的 office 工程中执行。输出目录必须尚不存在，私有配置由运行时单独提供。

```sh
moraine web export --project . -o ../office-api
cd ../office-api
./api "$HOME/.config/moraine-course/admin.json"
```

程序将本机监听端口写到标准输出。另开终端访问该端口的 /ready 检查数据库。目录包含可执行文件、schema.sql、openapi.json 和记录平台与文件摘要的 manifest.json。已有数据库不要重复导入。原生 API 含中文业务逻辑、账号会话及 MySQL 小附件，不含管理网页、TLS 代理和 /objects 二进制服务。需兼容的操作系统、CPU、MySQL 客户端动态库及其依赖。构建机仍需 SDK、Python 和 Clang。

### ORM 组合查询

在 office 工程执行以下命令，得到新的模型草稿。传参顺序为全部 --where、全部 --any、分页条数、偏移量，连接在最前面。

```sh
moraine orm query models.json --model 成员 --name selected --zh 查询指定成员 \
  --version 0.18.0 --where 团队编号 --any 编号 --any 姓名 > selected.json
moraine orm generate selected.json -o selected-models
```

条件相当于 `team_id = ? AND (id = ? OR name = ?)`。--any 需要两个以上本表条件，全部过滤项合计不超过七个。外键关联条件可放在 --where。项目使用新接口前按第 4 章替换模型包并重新锁定。

## 11. 升级与回退

从 0.220.0 或更早的网络版升级，请在 [安装页](https://bayon2025.github.io/moraine-lang/) 重新运行一行安装命令。新版安装器可以复用连接并重试超时请求。公开安装提供源码 SDK，需要 Python 3.11 或 3.12、Clang、OpenSSL 3 和 curl。Intel Mac 已提供[独立工具链预览](INSTALL.md)，无需自行安装 Python、Clang 和 OpenSSL；其他平台独立发行仍待验证。

### 确认版本和扩展

```sh
export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
moraine versions --verify
moraine --version
moraine registry sync
moraine search web
```

使用已发布的 0.162.0 时，搜索结果包含 Web 0.12.0。0.225.0 随附 Web 0.14.0。SDK 升级会保留已有项目的依赖。在使用 web 别名的项目副本中先预览，再更新并锁定构建。

```sh
moraine update web --online --dry-run
moraine update web --online
moraine project build --locked
```

需要回退时，先用 `moraine versions --verify` 确认安装记录。若仍保留 0.151.0，可运行 `moraine rollback --version 0.151.0`。切回新版请直接运行 `"$HOME/.local/share/moraine/sdk/versions/0.225.0/moraine" use 0.225.0`。切换 SDK 不会恢复项目文件、锁文件或数据库。

### 处理过载和数据库断线

启用 `MORAINE_WORKER_QUEUE=1` 后，可用 `MORAINE_QUEUE_MS=50` 将等待限制在 50 毫秒。有效范围为 1 至 100，默认 100。Web 0.12.0 在 503 响应中提示等待一秒。遇到写入超时或提交失败先核对业务记录，避免重复提交。

原生项目可用 `std:mysql` 的 `pool_replace` 替换空闲连接池。需提供新凭据并预留新池所需的连接槽，成功后使用返回的新池编号。详情见[使用手册](USER-MANUAL.md)。

### 查询关联列

以订单模型为例，在命名查询中加入以下两个属性。订单的 title 输出将取关联用户的 name，数据库原值保持不变。两个组之间用 AND，组内用 OR。参数按字段出现顺序绑定，全部条件合计最多七个。

```json
{
  "project": {"title": "user_id.name"},
  "groups": [["user_id", ["id", ">"]], [["amount", ">="], "title"]]
}
```

更多示例见 [ORM 指南](examples/orm/README.md)、[社区签名仓库与版本撤回](REGISTRY.md)和[本机压测与三语言 HTTP 对照](examples/backend-labs/README.md)。

## 12. 从专用开发库到独立 MySQL 服务器（0.162.0）

本节需要 0.162.0 或更高版本的 SDK。请先运行 `moraine --version`。如果代码工坊仍使用 0.161.0，请在独立终端使用新版命令生成新工程。升级 SDK 不会重写已有项目，旧模板仅修改 JSON 无法启用 TLS。请对照新工程迁移业务代码与配置，保留原工程和数据库备份。线上数据库、账号和授权由部署方提前准备。

### 12.1 创建可切换连接方式的后台工程

```sh
moraine new team-api --template zh-admin --mysql-tls --port 8765
cd team-api
moraine project check --locked
```

完整团队工作台可用 zh-office 模板配合同一选项。该选项明确声明 db.mysql.local 和 db.mysql.tls，两种连接方式按私有配置选择，不自动尝试另一种方式。未选此选项的旧模板行为保持不变。

本地仍能使用上文的私有 socket 配置；需要 TCP 时必须提供 host、port 和 ca，且不能同时提供 socket。应用只使用明确的库名、受限运行账号与可信 CA；不会自动扫描本机数据库，不支持关闭证书校验或明文 TCP 回退。

### 12.2 在独立数据库服务器准备业务库

由数据库管理员在已安装的 Oracle MySQL 8 或兼容的已验收服务中创建专用空库，导入本工程 schema.sql，创建只允许业务服务器连入的运行账号。以下为示意，替换账号来源地址、数据库名和高强度随机密码：

```sql
CREATE DATABASE moraine_app CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER 'moraine_api'@'<API服务器私网IP>' IDENTIFIED BY '<随机密码>' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE, DELETE ON moraine_app.* TO 'moraine_api'@'<API服务器私网IP>';
```

使用数据库管理账号导入 schema.sql，运行账号不需要建表权限。已有库请先备份、审核并实际执行增量迁移，而不是重新运行整份 schema.sql。使用 Navicat 或 mysql 客户端管理数据库；验证数据库仅在计划的私网及防火墙范围内可访问，不开放公网 3306。托管数据库按照提供商的权限配置和 CA 下载说明操作。

### 12.3 私有连接配置与部署前检查

把配置放在工程外，仅允许运行用户读取，权限 0600。示例中的 CA 文件必须是可信数据库 CA，使用真实证书匹配的 DNS 主机名。替换全部占位符：

```json
{
  "host": "db.example.internal",
  "port": 3306,
  "ca": "/absolute/private/mysql-ca.pem",
  "user": "moraine_api",
  "password": "<专用数据库账号密码>",
  "schema": "moraine_app",
  "accounts": [
    {"id": 1, "role": "admin", "token_sha256": "<64字符SHA256摘要>"}
  ]
}
```

用 moraine web account-token --id 1 --role admin 生成登录令牌与摘要（见第 5 章）。密码和原始登录令牌都不应进入源码、日志、截图或 Git；数据库登录和业务 API 登录是两套凭据。

```sh
chmod 600 /absolute/private/database.json
moraine web check-config --project . \
  --config /absolute/private/database.json --mysql-tls
moraine project build --locked
./.moraine/admin /absolute/private/database.json
```

check-config 校验配置格式、能力声明、端口和 CA 内容，输出脱敏摘要，明确不会连接数据库。第二个终端请求 http://127.0.0.1:8765/health 和 /ready，前者只表示 HTTP 存活，后者发出真实数据库查询。任一数据库认证、证书或网络故障会使 /ready 失败，不会切回 Socket 或明文 TCP。修改私有连接配置后重启进程。

### 12.4 HTTPS 部署与原生交付

在带 MySQL 客户端开发库的目标平台构建；目前验证在本机隔离环境，不能使用 Mac 二进制直接部署到 Linux。目标机器不需要 Python、Clang 或 Moraine SDK 来运行导出的原生二进制，但需要匹配的 MySQL 客户端动态库及其系统依赖。

先用锁定工程做前台 HTTPS 联调：

```sh
moraine web serve --project . --config /absolute/private/database.json \
  --mysql-tls --cert /absolute/private/server-chain.pem \
  --key /absolute/private/server-key.pem --hostname localhost --port 8443 \
  --ca /absolute/private/test-ca.pem
```

服务器证书与数据库 CA 是不同概念。启动器验证服务 HTTPS 证书，同时在对代理报告 ready 之前执行真实 TLS 数据库 /ready 检查；不满足则退出并回收本次进程。代理只监听本机回环，尚不代表完成公网生产发布。

导出不含凭据的原生 API（输出目录必须尚不存在）：

```sh
moraine web export --project . -o ./release --deploy-guide
```

导出目录包含 api、schema.sql、openapi.json 和 manifest.json（目标平台/CPU、权限、支持的数据库连接方式和文件摘要）。可选 --deploy-guide 要求启用 MySQL TLS 的模板及固定端口，同时生成 database.tls.example.json、moraine-api.service.example、nginx-moraine-api.conf.example 和 DEPLOY.md，所有文件均无真实凭据并列入摘要清单。示例需要更换域名、证书路径及账号，不能直接启用。默认不加此选项时保留原来的四个文件。先核对清单，将 api 安装到受控服务目录，另行配置运行用户拥有的私有 JSON 和 CA 文件。固定监听端口的服务可由 Linux systemd 等进程管理器运行。外部 Nginx / 负载均衡器负责公网 HTTPS、安全的 Host 转发、限流、防火墙、监控和证书续期，API 本体只监听回环。没有自动部署或修改任何线上系统的步骤。

生产验收仍包括目标 Linux 实机、真实云数据库的网络与 CA、备份恢复、监控告警、负载测试、身份安全和增量迁移。不要把本机回环验收等同于完整生产验收。

## 13. 用中文函数定义自己的 JSON 响应（0.163.0）

本章使用 SDK 0.225.0 和 Web 0.14.0。只用终端即可完成，无需代码工坊、Node 或数据库。先用 `moraine --version` 和 `moraine new --help` 确认本机有 `--responses`。本地开发版可以把源码仓库绝对路径放到 PATH 首位，在仓库外创建项目。

### 13.1 运行第一个示例

```sh
moraine new reply-api --template zh-web --responses --port 8765
cd reply-api
moraine list
moraine zh diagnose --project . --locked --checked-sources main.zh
moraine project build --locked
./.moraine/server
```

另开终端请求以下地址，观察 HTTP 状态行和 JSON 正文。

```sh
curl -i http://127.0.0.1:8765/demo
curl -i http://127.0.0.1:8765/denied
curl -i http://127.0.0.1:8765/no-such-route
```

`/demo` 返回 HTTP 200，data 是嵌套对象。

```json
{"code":0,"message":"成功","data":{"id":1,"name":"张三"}}
```

`/denied` 返回 HTTP 401，保留 WWW-Authenticate 头，业务码与 HTTP 状态码可以不同。

```json
{"code":10001,"message":"请先登录","data":null}
```

### 13.2 把公共逻辑放在一个文件

main.zh 的开头声明依赖、公共文件和统一处理函数。公共文件可以直接使用入口中的包别名。入口与公共文件在同一个命名空间，函数名须唯一。

```text
导入 网页 "pkg:web"
引入 "公共/响应.zh"
注册响应 统一响应
```

在路由中直接调用工程自己的函数。下面两个分支展示相应的写法。

```text
若 请求.匹配路径("/denied")
    返回 失败响应(请求, 401, 10001, "请先登录")
若 请求.匹配路径("/demo")
    设 用户资料 = JSON.构建({"id": 1, "name": "张三"})
    返回 成功响应(请求, 用户资料)
```

打开 `公共/响应.zh`。生成的成功正文和失败正文供手写路由与框架共用。如果希望返回 status、msg、result，只改这两个函数里的键名即可。例子中的数据是已序列化的 JSON 文本，`JSON.原值` 验证后将其作为对象、数组或标量嵌入。普通文本变量会自动转义并加双引号。

```text
函数 成功正文(数据: 借用 文本) 返回 结果<文本, 字节>
    返回 JSON.构建({
        "status": 0,
        "msg": "成功",
        "result": JSON.原值(数据)
    })

函数 失败正文(错误码: 整数, 提示: 借用 文本) 返回 结果<文本, 字节>
    返回 JSON.构建({"status": 错误码, "msg": 提示, "result": 空})
```

只想让一个接口使用独立协议时，在返回整数的路由里直接发送完整 JSON。`请求.JSON响应` 会跳过全局处理，正文不会再包一层。

```text
若 请求.匹配路径("/external")
    返回 请求.JSON响应(403, {"reason": "禁止访问", "data": 空})
```

停止旧服务，保存文件，再执行以下命令。`zh diagnose` 只做草稿检查。`zh prepare` 重新生成 main.mor 和锁文件，拒绝未经锁定的依赖变化。`project build` 编译已准备的入口，不会自动合并修改过的中文源码。

```sh
moraine zh diagnose --project . --locked --checked-sources main.zh
moraine zh prepare --project . --locked main.zh
moraine project build --locked
./.moraine/server
```

### 13.3 让内置登录、错误和分页复用同一规范

`注册响应 统一响应` 将项目函数绑定到 Web 的响应处理。函数签名为 `函数 统一响应(状态: 整数, 数据: 借用 文本) 返回 结果<文本, 字节>`。成功返回完整 JSON 文本，返回 `失败(0u8)` 可保留该次默认响应。普通 `请求.响应`、`请求.成功响应`、`请求.错误`、认证、身份及分页都可以经过此函数。不要在处理函数里递归发送响应。请求还没进入业务处理时的连接失败、解析拒绝和过载保护可能没有业务 JSON。

```sh
moraine new team-api --template zh-admin --responses --mysql-tls --port 8765
```

数据库准备与第 12 章相同。使用示例默认字段时，登录令牌从 `data.token` 读取，列表从 `data.items` 读取。改名时同步更新客户端。未开启 `--responses` 的工程沿用原有协议。已锁旧版 Web 的项目先审查升级差异，建议用新目录对照迁移。zh-office 自带前端依赖原协议，暂不开放这个开关。

完整正文上限 8192 个 UTF-8 字节，动态文本经过 JSON 编码前最多 1024 字节。可用状态码包括 200、201、400、401、403、404、409、413、415、417、422、429、500 和 503。405 请用 `请求.拒绝方法(掩码)` 生成正确的 Allow。超限或非法 JSON 不能原样发送。

### 13.4 查询当前 SDK 的专家资料

```sh
moraine skill list
moraine skill show --json
moraine skill read response-example --lines 80
```

技能随 SDK 一起安装。上面的命令只读取本地资料，既不会调用模型，也不会启动应用或连接数据库。IDE 可根据本机 SDK 版本及工程锁选择参考资料。具体工具是否允许执行由调用方决定。

## 14. 系统编程与工程检查（0.195.0）

从 0.164 到 0.195，SDK 增加了系统编程示例、异步任务取消、独占容器、跨包导航和工程检查。可从[中文示例](examples/zh-systems/README.md)入门，也可查看[英文核心示例](examples/systems/README.md)。

在已有锁文件的项目根目录执行以下命令。

```sh
moraine --version
moraine project audit --project . --locked
moraine skill read zh-systems
```

先检查依赖图、能力和测试用例数量，再运行项目测试。工程检查不会启动服务，也不会执行测试。

## 15. 转交容器与取消单个任务（0.197.0）

0.196.0 起，函数能用拥有结果转交独占盒和优先队列。[容器示例](examples/zh-systems/transfer.zh)在成功分支取出队列最小值，输出 -2。

0.197.0 增加了按任务号取消的能力。例如同一信箱接收两个计算任务，调用方只想停止其中一个，可以用 `启动任务` 取得任务号，再调用 `取消单个任务(任务号)`。工作函数应定期检查 `任务已取消()`。旧接口 `取消任务(信箱)` 仍会关闭整个信箱。

[单任务取消示例](examples/zh-systems/single-cancel.zh)验证另一个任务仍能返回 49。运行步骤见[中文系统编程示例](examples/zh-systems/README.md)。异步工作函数只支持受限计算，不可直接访问数据库或网络。

## 16. 网络安装与超时恢复（0.198.0）

从 [安装页](https://bayon2025.github.io/moraine-lang/) 重新运行安装命令，使用新版下载策略。SDK 和扩展仓库各自复用 HTTPS 连接。单次套接字操作超时为 12 秒，超时后新建连接重试该文件一次。官方 SDK 和官方扩展仓库各有 180 秒下载时限，其他来源各为 60 秒。两者都包含重试时间。

若仍超时，待网络恢复后重新执行安装命令。已有安装的用户可在终端核对当前版本，确认项目仍可使用。

```sh
moraine --version
moraine versions --verify
moraine search web
```

若提示证书、签名或摘要错误，请停止安装并核对官方来源。不要关闭校验，也无需删除原有 SDK。

官方站点在一次解析中校验全部 IPv4 地址。若结果中包含已知的官方地址，会优先使用它；重试时可切换到同批校验过的另一地址，仍按原域名验证证书。

## 17. 导入别名重构与任务调度（0.200.0）

0.199.0 起，在锁定工程的入口文件里对导入别名按 F2，可以一起修改别名声明和使用它的特征约束。编辑器保留 `pkg:rules` 路径和依赖源码。改名后请保存源文件，按项目流程重新生成入口并更新工程锁。详见[编辑器手册](IDE.md)。

0.200.0 新增 `调度任务`。当 8 个执行槽位全忙时，可再排队 64 项。信箱容量不足仍会返回错误 2。排队顺序决定领取顺序，完成顺序由实际执行决定。可以按任务号取消，或关闭信箱并等已受理的任务完成。

[批量计算示例](examples/zh-systems/schedule.zh)验证 32 项计算的合计值。[运行步骤](examples/zh-systems/README.md)包含权限声明和工程检查。异步工作函数仍限于纯计算。

## 18. 容器借用、集合与调度（0.210.0）

0.201.0 起，用 `<元素: 整数类型>` 定义函数，同一份代码可以为八种整数类型构造独占盒或优先队列。[泛型示例](examples/zh-systems/generic-owner.zh)展示了显式类型参数与移动语义。

0.202.0 起，若上层函数和下层函数返回相同类型的错误，可以用 `尝试` 接收容器。下层失败时，上层立即返回原错误。成功时，容器归当前作用域所有。

```text
函数 读取首项(允许: 布尔) 返回 结果<整数, 字节>
    设 队列 = 尝试 准备队列(允许)
    返回 取最小(队列)
```

在源码仓库根目录运行 `./moraine zh run examples/zh-systems/try-owner.zh`。[完整示例](examples/zh-systems/try-owner.zh)检查错误码 7，随后输出 -2。

### 0.203.0 · 泛型调用的结果推导

本地泛型函数保留显式类型实参，接收变量可省略类型。例如 `设 待取 = 排队::<整数>(甲, 乙)`，随后 `设 队列 = 尝试 移动 待取`。也可合写为 `设 队列 = 尝试 排队::<整数>(甲, 乙)`。移动后不能再次使用原结果。运行 `./moraine zh run examples/zh-systems/generic-owner.zh`。

### 0.204.0 · 容器只读借用

`函数 读值(盒子: 借用 独占盒<整数>) 返回 结果<整数, 字节>` 用 `读取盒(盒子)` 读值。`查看最小(队列)` 不出队，空队列返回失败。调用时写 `读值(借用 容器)`。运行 `./moraine zh run examples/zh-systems/borrow-owner.zh`。

### 0.205.0 · 容器可变借用

形参 `队列: 借用 可变 优先队列<整数>` 可修改队列，调用时传 `借用 可变 待办`。独占盒同理。一次调用中，同一容器只能有一个可变借用且不能同时只读借用。运行 `./moraine zh run examples/zh-systems/borrow-owner.zh`。

### 0.206.0 · 同类型列表批量追加

`名单.追加全部(来源)` 按顺序复制整数、文本或结构体列表。清空来源不会影响名单。禁止追加自身和修改正在遍历的目标。运行 `./moraine zh run examples/zh-systems/batch.zh`。

### 0.207.0 · 文本与整数集合、数值字典

主函数可使用 `集合<文本>()`、`集合<无符号整数>()`，支持添加、删除、包含、数量与清空。`字典<文本, 无符号整数>()` 也可使用无符号整数键，写入同键会覆盖，读取返回结果。见 `examples/zh-systems/batch.zh`。

### 0.208.0 · 整数列表过滤、映射和排序

`数列.过滤(保留)` 保序筛选，`数列.映射(加倍)` 调用同类型本地函数，`数列.排序()` 使用最小堆升序排列。三者都修改原列表，遍历期间禁止调用。见 `examples/zh-systems/transform.zh`。

### 0.209.0 · 跨通道轮转调度

工作槽位空出时，从上次领取的通道之后循环查找有等待任务的通道。每个通道内按入队顺序领取，完成顺序由运行时间决定。等待超时不取消任务。双通道示例见 `examples/zh-systems/schedule.zh`。

### 0.210.0 · 万项数据处理验收

运行 `./moraine zh run examples/zh-systems/pipeline.zh`。示例构造从 10000 到 0 的倒序列表，过滤零、升序排列，逐项核对并通过可变借用写入优先队列。最后只读检查最小值和总数。成功退出码为 0，无需数据库或代码工坊。

## 19. 桌面窗口与控件

使用 `std:desktop` 和 SDL2，项目声明 `heap` 与 `ui.desktop`，运行时显式传入 `--desktop`。单窗口，主线程绘制。

### 0.211.0 · 窗口布局与边框

`桌面.窗口宽度(窗口)`、`桌面.窗口高度(窗口)` 返回画布尺寸，失效句柄返回 -1。`桌面.边框(窗口, 左, 上, 宽, 高, 颜色)` 在指定范围内绘制一像素边框，最小 2×2，越界拒绝绘制。见 `examples/zh-systems/buttons.zh`。

### 0.212.0 · 独立控件事件循环

`桌面.控件事件(窗口, 毫秒)` 兼容 `等待事件` 的 0～6，并增加 7 窗内移动、8 失焦、9 请求重绘。移动时 `桌面.鼠标键(窗口)` 为 1 表示左键按住。失焦时应取消拖动。每次等待 0～250 毫秒。见 `buttons.zh`。

### 0.213.0 · 复选框与键盘焦点

`桌面.复选框(窗口, 左, 上, 边长, 选中, 聚焦, 底色, 强调色)` 接受 12～256 像素的边长。`命中复选框` 不包含右、下边界。`切换焦点(当前, 数量, 反向)` 支持 1～256 项，序号从零起。见 `examples/zh-systems/controls.zh`。

### 0.214.0 · 滑块与位置换算

`桌面.滑块(窗口, 左, 上, 宽, 数值, 聚焦, 底色, 强调色)` 高 24 像素，宽至少 32，数值为 0～100。`滑块值(左, 宽, 横坐标)` 把两端外的位置限制在端点。重绘前清除旧画面。见 `examples/zh-systems/controls.zh`。

### 0.215.0 · 交互灯光面板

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

## 20. 本机 TCP、WebSocket 与文件传输

以下接口用于 IPv4 回环连接。所有示例都要求显式锁定工程。

### 0.216.0 · TCP 长度前缀记录

`网络.接收记录(连接, 限期)` 读取两字节大端长度和 0～1200 字节载荷，返回长度。`网络.发送记录(连接, 限期)` 发送当前数据缓冲，成功返回 0。失败后关闭连接。见 `examples/zh-systems/records.zh`。

### 0.217.0 · WebSocket 文本与二进制消息

`网络.接收消息(连接, 限期)` 返回 1 表示 UTF-8 文本，2 表示二进制，负数表示关闭或错误。用 `网络.数据长度(连接)` 取长度，`网络.发送消息(连接, 种类, 限期)` 发送当前缓冲。每条最多 1200 字节、64 帧（含控制帧）。见 `examples/zh-systems/session.zh`。

### 0.218.0 · WebSocket 双向关闭

`网络.关闭会话(连接, 1000, 限期)` 发出关闭帧，随后接收对端关闭，返回 -5 时释放 TCP 句柄。对端先关闭则自动应答。关闭后消息接口禁止继续写入。示例 `session.zh` 回送三条消息后主动关闭，整个会话共用 5 秒限期。

### 0.219.0 · 限长文件接收与原子提交

`文件.接收文件(连接, 目录, 文件名参数序号, 限期)` 使用本机参数确定新文件名，不覆盖已有目标。协议为四字节大端长度、最多 1 MiB 原始数据和结束字节 1。返回 0 表示成功，1 表示已提交但临时清理失败，负数表示失败。服务模式传参数需同时授权目录访问。见 `receive.zh`。

### 0.220.0 · 本机文件传输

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

## 21. 本机 C ABI 与静态库

本章演示显式调用可信本机库的方法。原生代码拥有当前进程的权限。

### 0.221.0 · 浮点标量跨 C ABI

在受支持的 64 位目标上，`extern "C" fn factor(x:f32)->f64;` 对应 C 的 `double factor(float)`。调用仍需 `unsafe`。导出、头文件和标量库支持 f32 与 f64。内核及用户态受限配置仍禁止浮点。

### 0.222.0 · 核验 C ABI 库包

`./moraine cabi verify 目录` 检查目标平台、标量签名、文件清单和内容摘要，输出 `abi_sha256`。用 `--sha256` 对照独立留存的清单摘要。校验不会加载库，也不能证明库的来源或真实机器码签名。

### 0.223.0 · 打包第三方静态库

`cabi pack --archive measure.a --declarations examples/cabi/measure.mor --name measure --version 1.0.0 -o bundle` 生成头文件、静态库与清单并打印清单摘要。声明须由开发者对照 C 头文件审核，函数名使用包名前缀。只接受普通静态归档，使用本机目标。见 `examples/cabi/measure.c`。

### 0.224.0 · 锁定项目链接静态库

`project build --locked --c-bundle 目录 --abi-sha256 摘要` 要求显式声明 `ffi` 和 `unsafe`，逐项匹配项目及依赖里的外部声明，链接校验后的静态库副本。仅限本机可执行文件。摘要独立于 `moraine.lock`，应由构建配置另行固定。见 `examples/cabi/main.mor`。

### 0.225.0 · 中文项目调用 C 静态库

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
