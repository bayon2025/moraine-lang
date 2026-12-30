# 从零开发后端 API

适用于 Moraine 0.130.1 开发者预览。先做不需要数据库的中文接口，再开发有登录、真实 MySQL、分页和事务的内部业务接口。本文使用独立练习项目和合成数据，不操作已有数据库，不依赖 AI、Node.js 或 IDE。公网生产部署不在本教程范围。

## 1. 安装和确认环境

需要 macOS 或 Linux、Python 3.11/3.12、可用的原生 Clang/LLVM 和 C 工具链。Mac 使用 Xcode Command Line Tools；Linux 使用系统工具链。后面数据库章节才需要 Oracle MySQL 8.x 服务端、客户端和开发库（mysql_config），HTTPS 另需启用 TLS 的受维护 Nginx 和 OpenSSL。不要为了第一个接口安装桌面组件或数据库。

先按[网络安装指南](INSTALL.md#网络安装)安装 SDK 和扩展，完成后跳过下面的离线安装步骤。也可选择离线安装。取得经过可信渠道核验的 0.130.1 离线安装器后，无需 Git：

```sh
shasum -a 256 moraine-0.130.1-install.pyz
# Linux 可用 sha256sum；必须与独立可信渠道提供的摘要比较一致。
python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.130.1-install.pyz --managed
export PATH="$HOME/.local/share/moraine/offline/current:$PATH"
moraine --version
moraine doctor
```

安装器打印确切 PATH（自定义目录时以输出为准），不会编辑 shell 配置。确认上述命令可用后，可将同一行 export 添加到自己的 shell 启动配置中。若收到独立核验过的 bootstrap、可信正式签名源 URL、发行公钥和指纹，可改用在线签名安装。发布渠道需同时提供这些资料；没有时不要运行猜测 URL 或不可信脚本。

```sh
# BOOTSTRAP、SDK_URL、SDK_PUBKEY、SDK_FINGERPRINT 来自已核验的发布资料
python3 -E -s -S -B -X pycache_prefix=/dev/null "$BOOTSTRAP" install --url "$SDK_URL" --version 0.130.1 \
  --public-key "$SDK_PUBKEY" --fingerprint "$SDK_FINGERPRINT"
export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"
moraine --version
moraine doctor
```

完整信任规则见[在线签名安装说明](USER-MANUAL.md)。当前公开源码可按[源码方式](GETTING-STARTED.md)试用已知版本，但本教程后续只使用 PATH 上的已安装命令。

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

得到健康状态和预览 JSON。按 Ctrl+C 停止服务后，打开 `main.zh`，找到函数 `路由`，在它最后一行 `返回 请求.错误(404)` 前插入以下代码（保留四个空格缩进）。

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

SDK 的本机数据库能力要求 **canonical 私有 Unix socket**：socket 与其直接父目录均由当前普通用户拥有，父目录权限 0700。系统 MySQL 的共享 /tmp/mysql.sock、mysql 用户拥有的 socket 或 TCP 连接不符合本模板的约束，不要通过 chmod、chown 或切换 root 来放宽它。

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

后续：阅读 [中文语法](CHINESE.md)、[Web/会话与权限](examples/web/README.md)、[ORM/迁移](examples/orm/README.md)、[包开发与发布](PACKAGES.md)、[Vue 3 同源开发联调示例](examples/vue-records/README.md)。教程中的后端代码与模板使用相同普通扩展机制。扩展市场尚未公开：本地包可 pack/verify，签名索引需发行维护方部署后才可在线安装。

## 8. 从可信 HTTPS 扩展仓库安装（不使用 SDK 内置归档）

上一节 new --template 使用随 SDK 附带的离线示例。若发布者已经提供经您验证的扩展仓库 HTTPS 地址、仓库 ID、独立公钥和指纹，可以真正从网络获取扩展，而无需 Git clone 或手工下载 .morpkg。SDK 签名和扩展签名属于不同信任域。以下环境变量必须由可信发布资料提供，目前还没有公开默认值：

- REGISTRY_URL：扩展仓库的实际 HTTPS 静态快照目录地址
- REGISTRY_ID：已知仓库 ID
- REGISTRY_PUBKEY：可信渠道提供的公钥 PEM 文件
- REGISTRY_FINGERPRINT：独立渠道提供的公钥 SHA-256 指纹

```sh
mkdir -p "$HOME/.config/moraine-registry"
chmod 700 "$HOME/.config/moraine-registry"
trust="$HOME/.config/moraine-registry/trust.json"
cache="$HOME/.config/moraine-registry/cache"
moraine registry trust --repo "$REGISTRY_ID" --public-key "$REGISTRY_PUBKEY" \
  --fingerprint "$REGISTRY_FINGERPRINT" --trust "$trust"
moraine registry fetch --url "$REGISTRY_URL" --trust "$trust" --cache "$cache"
moraine search --cache "$cache" --trust "$trust"
cd "$HOME/moraine-work"
moraine new extension-api --zh
cd extension-api
moraine add web@0.10.0 --cache "$cache" --trust "$trust" --dry-run
moraine add web@0.10.0 --cache "$cache" --trust "$trust"
moraine add orm@0.14.0 --cache "$cache" --trust "$trust"
moraine list
moraine project check --locked
```

fetch 通过 TLS 下载并验签索引、归档及内容摘要，再从经过验证的缓存安装。add 不从 SDK 导出本地包，不自动授予能力，不自动更新其他依赖；项目明确锁定版本及仓库来源。若现有 vendor 是本地归档安装、不同信任源或已锁定依赖冲突，不会自动迁移或降级到无签名模式。已有签名项目升级仍应按[签名仓库教程](REGISTRY.md)显式调整并 resolve --update，再审核及重锁。

在线安装会独立下载 SDK 指定的可信中文前端，离线版则随包提供，`moraine frontend list` 确认；`moraine new --zh` 选择中文工程，不需另装可执行编译器插件。普通扩展仓库不安装或执行 Python 插件。网络 TCP/HTTP 基础能力由 SDK 标准库提供，Web 和 ORM 是可单独下载的业务扩展。当前没有中文前端独立公共安装、公共包市场、默认在线源或生产发行保证。以上流程已用新 HOME、签名 HTTPS 隔离测试仓库验证；只有正式签名源可用后才是互联网发行体验。

## 9. 维护者可复验的首次使用闭环

在隔离测试机准备 Oracle MySQL 8.x、Nginx、OpenSSL、Python 和工具链，在已审阅的 SDK 根执行：

```sh
PYTHONPATH=tests python3 -m unittest -v test_sdk_online.SignedSDKTests.test_first_backend_from_online_install
```

测试先生成**合成**发行密钥、私有 TLS 服务和版本化 SDK，在全新 HOME 中从 HTTPS 下载并安装，随后从另一套已签名扩展快照联网获取 Web/ORM，再做真实 MySQL 查询、事项接口、事务、权限与 HTTPS。缺关键依赖则失败，不把跳过算作完整验收。测试只使用临时数据并清理，不能替代公开真实发行服务器的验收。发布前应由独立人员按真实部署地址再次安装并验收。

完成入门后，从[工单与预算后端实验](examples/backend-labs/README.md)创建两个有不同业务模型的独立工程，练习原子状态流转和避免超支的事务。
