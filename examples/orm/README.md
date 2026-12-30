# 中文 MySQL ORM 预览

0.151 支持在 `moraine orm query` 中重复使用 `--any` 生成括号内的 OR 条件，与 `--where` 组合。详见[团队成员查询示例](../../BACKEND-TUTORIAL.md#orm-组合查询)。

## 具名查询与跨表筛选（0.159.0）

从 SDK 根目录生成一个新模型版本，保留原 schema。条件只接受字段名和比较运算符，值在调用时依次绑定。中英文字段名可以混用。

~~~sh
out=$(mktemp -d)
./moraine orm query examples/orm/models.json --model 订单 --name range_by_user \
  --zh 查询用户订单区间 --version 0.2.0 --where 用户编号 --where '金额分>=' \
  --where '金额分<' --sort 金额分 --order 降序 --relation 用户编号 > "$out/queries.json"
./moraine orm generate "$out/queries.json" -o "$out/models"
~~~

导入生成的模型包后可调用 `模型.查询用户订单区间(连接, 用户编号, 下限, 上限, 每页数量, 偏移)`。条件按 AND 组合，金额相同按编号升序排列。`--relation` 单独生成按外键查询用户和关联订单的方法，不对查询结果自动执行 JOIN。

要按用户姓名筛选订单，可以把第一个条件改为 `--where 用户编号.姓名`，此时第一个筛选参数改传姓名。生成器按外键引用生成单层 IN 子查询，只返回订单字段。若要返回关联列，可在具名查询中设置 `"project":{"title":"user_id.name"}`，以用户名替换输出标题。使用 `groups` 可组合多组 OR 条件，见 [Web 手册第 11 章](../../BACKEND-TUTORIAL.md#11-升级与回退)。

SDK 0.104.0 的中文插件支持 `用户资料.查询().排序(编号, 升序).分页(2, 10).获取()`。可与条件、关联查询、包含组合。沿用原有链式查询包接口，无需修改数据库表。[分页规则与完整示例](../../CHINESE.md)


安装 SDK 后，在 SDK 目录外执行：

~~~sh
moraine orm demo
~~~

需要本机已安装 Oracle MySQL 8.x 的服务端、客户端、开发库、mysql_config 及原生编译工具。
命令在私有临时目录创建一套关闭 TCP 的独立数据库，建立示例表，运行[中文商城](zh-app/main.zh)
并检查事务回滚。只使用合成凭据，退出时清理该实例。第一次输出为林夏，第二行是用户 1 的订单 JSON。

## 在项目中使用

~~~sh
moraine new 商城 --template zh-orm
~~~

工程包含示例源码、精确锁定的 orm 包和所需能力。模板使用模拟账号并要求一个临时数据库的 socket 路径作为参数，
请用上面的 demo 直接体验。已有锁定项目可以运行以下命令，安装时不连接数据库、不授予权限。

~~~sh
moraine add orm --dry-run
moraine add orm
moraine list
~~~

实际导入前需在根项目已有权限基础上声明 heap、db.mysql.local，并使用 moraine project lock
同步清单。中文修改后用 moraine run --prepare。示例为函数内片段，连接是从 std:mysql 打开或借出的句柄，
姓名和标题是文本变量，写入时请检查返回值。

~~~text
导入 模型 "pkg:orm"

函数 新建订单(连接: 整数, 标题: 借用 文本) 返回 整数
    返回 模型.创建订单(连接, 100, 1, 借用 标题, 1299i64)
~~~

| 中文调用 | 原生接口 | 返回 |
|---|---|---|
| 创建用户(连接, 编号, 借用 姓名) | User_create | 写入行数 |
| 查询用户(连接, 编号) | User_find | 结果<模型.User, 字节> |
| 用户姓名(借用 当前用户) | User_get_name | 结果<文本, 字节> |
| 用户转文本(借用 当前用户) | User_json | JSON 对象文本结果 |
| 更新订单(连接, 编号, 用户编号, 借用 标题, 金额分) | Order_update | 匹配行数 |
| 删除订单(连接, 编号) | Order_delete | 删除行数 |
| 分页查询订单(连接, 偏移量) | Order_page | JSON 数组文本结果 |
| 按用户编号查询订单(连接, 用户编号, 偏移量) | Order_by_user_id | 外键等值过滤后的 JSON 数组文本结果 |

写入函数返回负数表示错误，更新和删除返回 0 表示没有匹配行。按主键查询的错误 2 表示未找到，
1 表示查询或解码失败。列表无结果时返回 []，按 id 升序、每页最多 20 条，偏移量从 0 起。
所有值通过预编译语句绑定，函数返回前释放语句。事务由业务代码在同一个连接上显式管理。
关联通过数据库外键和参数化查询完成，不提供 SQL JOIN 或懒加载；启用对象关系后支持有界的嵌套 JSON。
金额按分存 i64。JSON 用十进制数字，浏览器处理大整数时要注意精度。

## 自定义模型与迁移

复制 [models.json](models.json) 到自己的工程，按需修改，执行：

~~~sh
moraine orm generate models.json -o .generated
moraine add ./.generated/orm.morpkg
~~~

输出目录必须不存在。生成的 orm.mor 可审阅，orm.morpkg 是通过包接口编译检查的普通源码包。
生成的 schema.sql 供空数据库建表使用，需独立审阅和执行。生成器不会连接业务库。
同一项目只能安装一份 orm；自定义模型应在安装默认包之前选好。
生成目录建议放在项目之外或项目隐藏目录下，避免生成的 .mor 成为项目锁的输入。

每份清单支持 1–8 个模型，name 使用大写开头的 ASCII 类型名，zh 为中文名。
表名和字段名使用小写字母开头的 ASCII 字母、数字、下划线，请避开 MySQL 保留字。
id 是应用传入的正 i32 主键。每个模型另设 1–7 个非空字段，支持 i32、i64、text；
拥有型记录至少要有一个 text 字段，文本读写上限 1024 UTF-8 字节。
references 用于引用清单中更早的模型，类型须为 i32。创建和全量更新的参数顺序与清单一致。

~~~sh
moraine orm generate next.json --from-schema models.json -o .next
~~~

提高 version 后可生成 migration.sql，只支持新增表，或为已有表新增显式指定整数 default 的整数列。
旧记录使用该默认值。改名、删除、改类型及未提供默认值的新增列需手工迁移。
migration.sql 只比较两份模型文件，不检测线上表结构，不记录迁移历史。

## 自定义组合查询

在单个模型中增加可选的 queries 属性。以下片段来自商城 Purchase 模型。

~~~json
{
  "queries": [
    {"name":"by_buyer_product","zh":"筛选采购单","where":["user_id","product_id"],"order":"desc"}
  ]
}
~~~

每个模型最多声明 8 个查询。where 为 0 至 7 个互不重复的列名，可以包含 id。各条件按声明顺序绑定并用 AND 组合。字符串列名表示等值匹配。空数组表示不过滤。order 可取 asc 或 desc，默认按主键 id 排序。字段和排序由生成器校验，运行时只传值。

~~~text
设 数据 = 模型.筛选采购单(连接, 用户, 商品, 条数, 偏移)
~~~

原生函数名为 Purchase_query_by_buyer_product。最后两个参数为 i32，条数取 1 至 128，偏移从 0 开始，参数越界返回失败。页大小先校验再转为十进制数字，偏移和过滤值均由预处理语句绑定。HTTP 接口还要考虑响应字节上限，商城将每页限制为 20 条。调整查询声明后需要重新生成和安装模型包，单独修改查询不会改动表结构。

## 区间、关联和统计

在 queries 中声明 `{"name":"stock_range","zh":"库存区间查询","where":[["stock",">="],["stock","<="]],"sort":"stock","order":"desc"}`。支持 =、<、>、<=、>=，同一列可使用不同运算符。sort 选择一个模型列，非主键排序自动追加 id ASC。

在有外键的子模型上显式配置以下属性。单独增加这些选项无需修改表结构。

~~~json
{
  "relations": ["user_id"],
  "summary": {"by":"user_id","sum":"quantity"}
}
~~~

在商城 Purchase 模型中，`用户.按用户编号关联采购单(连接, 偏移)` 根据已查出的用户主键再查一页采购单，按 id 升序，最多 20 条。读取父对象与子记录分别访问数据库，批量读取多个父对象时不会合并查询。

`模型.统计采购单(连接, 用户编号)` 按一个外键值统计全部匹配行，返回含 count 和 sum 的 JSON 文本。每个模型可定义一组统计，求和列须为 i32 或 i64，无匹配行时两项均为零。总和以十进制数字写入 JSON，客户端解析大整数时需注意精度。

## 对象分页

给模型增加布尔选项 `"objects":true`，提高包版本后重新生成并安装模型包。以 User 为例，新增 User_objects(conn,offset) 和中文别名分页读取用户对象。它们返回拥有各列向量的 User_Page 结果。组件内用一条参数化 SELECT 查询一页，收集完成或读取失败时均释放语句。每页 20 条，按编号升序。没有启用该选项的模型保留原接口。

[中文映射示例](../../CHINESE.md) 使用本地结构调用创建、更新、查询、分页查询。通用 orm 两表示例默认未开启此选项，完整项目可用 zh-shop 模板生成。


## 一对多对象关系

在父、子模型都设置 `"objects":true`，并在子模型的 `relations` 列表中声明已验证的外键，例如 Order 的 `user_id`。重新生成并安装即可，无需修改已有表结构。

生成的普通原生包公开 `User_relation_Order_user_id(conn,id,sort,descending,pagesize,offset)`，返回 `outcome<Order_Page,u8>`；同时提供 `User_include_Order_user_id(conn,id)` 返回有界 JSON 数组。两者都使用参数绑定，不接受任意 SQL。包含按主键升序，每个父记录最多 127 个子记录，超限失败（第 128 条为单次查询溢出哨兵）。中文前端只识别生成包真正声明的关联，支持 `用户.关联查询(订单资料)` 及 `用户资料.查询().包含(订单资料).获取全部()`。详情与限制见 [中文 ORM 关联说明](../../CHINESE.md#orm-一对多关联与包含)。


0.127.0 模型可显式声明 `"compare_set":"status"`，字段须为非外键 i32。生成 `Model_compare_set_status(conn,id,previous,next_value)` 及中文 `比较更新模型状态`；只执行同一列旧值匹配和 id 匹配的参数化 UPDATE，成功返回1、无匹配返回0、数据库错误保留负值。拒绝同旧新值；不提供通用任意 WHERE 更新。业务状态机仍由应用校验。见[工单实际例程](../backend-labs/README.md)。
