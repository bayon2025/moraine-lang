# Actual local MySQL record package / 真正本机 MySQL 记录

普通包 mysqlrecords@1.0.0 使用可选 std:mysql，真实 Oracle MySQL 8.x libmysqlclient prepared statements，不是 SQLite 模拟或 mysql 命令拼接。本示例仅在已有安装的本机Unix socket进行显式数据库访问；无外网、无默认连接、无真实凭据发现、无任何现有生产库。SDK不捆绑MySQL，不自动安装；平台没有既有Oracle MySQL 8.x开发头/库和mysql_config时，source check仍工作，native build明确拒绝。实际MySQL native server验收仅在已有此依赖的机器，Linux未装开发头/服务则显式跳过真实DB测试。

从SDK根目录，只运行新的合成fixture（需要现有Oracle MySQL 8.x mysqld/mysql/mysql_config，同版本client库和头）：

    SDK="$(pwd -P)"
    work="$(mktemp -d)"
    "$SDK/moraine" package pack --project "$SDK/examples/mysql-records/provider" -o "$work/mysql.morpkg"
    cp -R "$SDK/examples/mysql-records/app" "$work/app"
    "$SDK/moraine" package install --project "$work/app" --alias records "$work/mysql.morpkg"
    "$SDK/moraine" project lock --project "$work/app"
    "$SDK/moraine" project build --locked --project "$work/app"
    python3 "$SDK/examples/mysql-records/fixture.py" --seconds 120

fixture使用全新700临时空datadir，no-defaults、skip-networking、mysqlx=OFF、独立Unix socket/pid/log、隔离HOME、合成moraine_fixture数据库和受限账号。启动检查自身socket/datadir/skip-networking/mysqlx；不会探测或停止其他mysqld。结束关停自己并移除自己的临时datadir。切勿把任何实际数据库socket或凭据传给这个示例。另一终端以fixture打印的真实SOCKET替换下面参数：

    "$work/app/.moraine/mormysql" SOCKET add
    "$work/app/.moraine/mormysql" SOCKET get
    "$work/app/.moraine/mormysql" SOCKET rollback
    "$work/app/.moraine/mormysql" SOCKET update
    "$work/app/.moraine/mormysql" SOCKET get
    "$work/app/.moraine/mormysql" SOCKET delete

真实写入/查询、提交/回滚、更新、删除；首次get为-17及含Unicode、NUL和SQL注入形状的原样文本，第二次get为2147483647及更新😀。独立进程重开和真实server重启后保留已提交合成数据（同一fixture datadir），回滚不保存。fixture停止后临时数据自动清理。示例认证仅合成常量，不能替换成真实秘密。

中文同包：

    cp -R "$SDK/examples/mysql-records/zh-app" "$work/zh"
    # 修改 main.zh 里的套接字为fixture实际绝对SOCKET（非真实数据库）。
    "$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
    "$SDK/moraine" package install --project "$work/zh" --alias records "$work/mysql.morpkg"
    "$SDK/moraine" project lock --project "$work/zh"
    "$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"

输出27、中文😀及实际NUL；同一编译器和显式db.mysql.local。与 SQLite db.local 区别，net.loopback/client亦不能替代。Chinese runner仍使用私有临时执行目录，只有显式socket可访问所选fixture，绝不搜寻现有服务。

## 连接池和加密连接

[中文查询服务](../zh-direct-stdlib/mysql-api.zh) 在启动时创建 2 个连接，每次请求借出一个，
使用完毕后先释放语句，再归还连接。应用退出时关闭整个池。连接池是标准库功能，
本目录的 mysqlrecords 演示包仍采用单次操作打开和关闭的方式。

| 中文成员 | std:mysql | 返回值 |
|---|---|---|
| 创建连接池 | pool_open(socket, user, password, schema, count) | 正整数池句柄 |
| 借出连接 | acquire(pool) | 每次借出使用新句柄，池满立即返回 -3 |
| 归还连接 | release(pool, conn) | 回滚未提交事务，重置会话、字符集和自动提交，成功返回 0 |
| 连接池大小 | pool_size(pool) | 尚未剔除的连接数，含已借出连接 |
| 关闭连接池 | pool_close(pool) | 存在已借出连接时返回 -3，成功返回 0 |
| 加密连接 | open_tls(host, port, ca, user, password, schema) | 独立连接，使用 close 关闭 |
| 创建加密连接池 | pool_open_tls(host, port, ca, user, password, schema, count) | 与本机池共享容量限制 |

TCP 入口强制验证 CA 和服务器身份，无明文回退。host 为 ASCII 域名或 IPv4，port 为 1–65535，
ca 为可信 PEM 文件的绝对路径。项目须显式声明 db.mysql.local 和 db.mysql.tls，
中文项目运行另需 `moraine run --mysql-tls`。只传入明确的测试凭据，切勿把实际密码写入源码。
本机 socket 项目无需 TLS 权限。测试仅在隔离的回环实例上执行，不代表已接入公网数据库。

进程共 8 个物理连接槽，包含独立连接。调用为同步串行，支持交错使用多个连接，不支持多个线程同时调用。
池创建失败会清理部分连接。活跃语句阻止归还，归还前必须 finalize。
借出时检查存活，归还时若重置失败则丢弃连接。池不保存用于重新连接的密码，不隐式补充失效连接；
当容量降为 0 时，应用可关闭并重建。不要在连接中断后自动重试可能已提交的写入。

分页示例 `SELECT id,label FROM records WHERE value=? AND id=? ORDER BY id LIMIT 20 OFFSET ?`。
参数从 1 开始，最后绑定非负偏移量，所有参数合计最多 8 个。

## 通用接口和边界

- 明确绝对canonical Unix socket 路径，父目录本人所有且无group/other权限，socket本人所有、真实socket、单链接，basename仅ASCII字母数字_/连字符+.sock，长度受平台限制；MYSQL_PROTOCOL_SOCKET强制无TCP，禁本地文件上传/cleartext插件，明确schema/用户名/密码字节，无配置/默认socket或环境密码，UTF8连接。信任所选本人私有socket/服务，非对抗同权限竞态或恶意server的沙箱。凭据仅显式借用，清理自有暂存，不保证libmysqlclient/调用者进程内存擦除；不记录错误正文/密码。
- 仅简单单库表 prepared SQL 白名单语法：SELECT显式列 FROM 单表，可选 WHERE 列=? AND 列=? 和 ORDER BY 列[ASC/DESC]，必须 LIMIT 字面1–128，可选 OFFSET ?；INSERT INTO 单表(列...) VALUES(?,...)；UPDATE 单表 SET 列=? ... WHERE 列=?；DELETE FROM 单表 WHERE 列=?。ASCII未引号标识符，最多8参数/8列，SQL≤4096B，无注释、分号、多语句、任意表达式/函数、DDL、跨schema、文件或任意SQL通道。建表/授权由用户独立管理，本fixture限定合成schema，业务调用者需确保实际授权和WHERE唯一性。不是通用SQL/ORM。
- 最多八个连接，每个连接一个活动 statement，使用正整数generation token，不是所有权指针，明确begin/commit/rollback，close拒绝活跃statement，关闭尝试回滚未提交事务。prepare成功后全部匿名参数显式绑定，i32、i64、u64、UTF8含NUL≤4096B、NULL；一次step执行，返回1行/0完成/负错误，受限SELECT最多128行，读取元数据并拒绝非支持类型、截断、溢出。列0-based，参数1-based。read_i32严格动态整数且有界，read_text精确UTF8，NULL与0/空区别；失败弃输出。affected仅成功完成的DML，i32范围。UPDATE 采用 CLIENT_FOUND_ROWS，返回匹配行数，重复保存相同值仍匹配 1 行，目标不存在返回 0。finalize消耗有效句柄，必须显式执行。2s连接/read/write各超时，非全查询硬deadline，不保证整条查询的硬截止时间。
- 错误负1无效/-2路径/-3忙/-4上限/-1000-MySQL native error；read typed errors。真实库不存在时编译明确失败，不降级、不伪造。系统MySQL client库及其许可证由用户既有发行版提供，SDK仅含窄绑定和普通包；开源发布前审查最终许可、平台支持与第三方依赖，不代表生产MySQL集群接通。
