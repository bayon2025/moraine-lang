# Local SQLite record package / 本机 SQLite 记录

真实普通依赖 recorddb@1.0.0 使用系统已存在的 SQLite 引擎（不是模拟数据库、Python脚本或MySQL）。通过 std:sqlite 的 prepared SQL + 真实参数绑定、UTF8与NULL、显式事务、finalize/close 完成记录写入与跨进程读取。例子不联网。

从 SDK 根目录，仅在新建的私有实验目录运行：

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/sqlite-records/provider" -o "$work/recorddb.morpkg"
cp -R "$SDK/examples/sqlite-records/app" "$work/app"
chmod 700 "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias records "$work/recorddb.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project build --locked --project "$work/app"
(cd "$work/app" && .moraine/morrecordsdb add)
(cd "$work/app" && .moraine/morrecordsdb get)
(cd "$work/app" && .moraine/morrecordsdb rollback)
```

依次输出 stored、-17、rolled back。前两次独立进程可读到同一 records.db，回滚的合成行不会保存。标签 `你好😀é👩‍💻' ; DROP TABLE records;--` 按原字节绑定，而非 SQL 拼接，表和 NULL 保持。第二次 add 因主键冲突返回非零且不会覆盖记录。

同一包的中文项目：

```sh
cp -R "$SDK/examples/sqlite-records/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias records "$work/recorddb.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

输出27，实际在中文 runner 私有临时目录内写入、关闭、重开并查询。runner 不会自动把数据库复制到用户项目，跨进程持久化可用上面的 native 程序。无需 AI Token。根项目显式 db.local，不由依赖自动授予。所有数据均为合成示例。

## 限制与安全
- 仅支持系统 SQLite ≥3.31 的 macOS/Linux hosted，Linux 直接链接既有 libsqlite3.so.0，macOS 链接系统 libsqlite3；无安装、远程连接、通用驱动、ORM、MySQL。
- 用户选定的 cwd 必须是本人所有且无组/其他权限的私有目录（例如 mktemp -d）。只能单个 ASCII basename（字母数字、下划线、连字符，.db 后缀，≤64B），禁止 URI、路径跳转、链接、特殊文件、已有 journal/wal/shm。新文件以0600独占创建，既有受信本程序数据库须本人所有、无组其他权限、单硬链接、≤16MiB。非恶意同权限并发者的沙箱，也不适用于不受信任的SQLite数据库文件；崩溃残留 sidecar 需人工处理，绝不自动删或重建原DB。
- 单连接、最多8活跃语句 generation tokens，最多16匿名问号参数且全部明确绑定。仅允许普通主库表的 SELECT/INSERT/UPDATE/DELETE、CREATE TABLE/INDEX、事务和少量纯聚合函数；不允许 ATTACH、用户PRAGMA、临时表/触发器/视图/虚表、extension、批量SQL。显式 finalize（即使失败也消耗有效句柄），close拒绝尚有语句；关闭回滚未提交事务。每条语句单次执行，每次 step VM 指令预算及250ms busy timeout；不是全查询时间/内存/进程隔离。约束新增长文件的page limit；不保证对抗恶意同权限文件系统竞态。
- UTF8 文本最大4096B，可含NUL，绑定拷贝。读取严格动态类型，NULL不是空串或0；仅支持读i32与UTF8（其他列类型可用 kind 区分）。失败输出缓冲区不可使用，失败绑定必须处理；没有任意类型隐式转换。业务数据和SQL是分离参数，不能把用户输入拼成 SQL。需要实际生产数据库安全、性能、可靠备份、连接池与迁移等后续工程。
