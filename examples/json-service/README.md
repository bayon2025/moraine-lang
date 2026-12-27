# Local JSON record API / 本机 JSON 记录摘要

独立可安装普通包 `records@1.0.0` 接收真实 HTTP 请求，只在 127.0.0.1 上监听。GET /health 检查服务；POST /api/echo 完整校验 JSON 并原样返回；POST /api/summary 读取非负 `value`（≤1000000）及 UTF-8 `label`（解码后≤256B），返回 value × factor + Unicode 标量数量（不是字形数量）。重复被查询的键、错误类型和越界返回400；未知字段不影响计算；echo 不拒绝 JSON 文法本身允许的重复对象键，不是 schema validator。无持久数据、身份验证或公网生产能力。

从 SDK 根目录（独立临时项目）：

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/json-service/provider" -o "$work/records.morpkg"
cp -R "$SDK/examples/json-service/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias records "$work/records.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
```

服务打印 `port=NNNN`；在另一个终端把 PORT 换成真实数字，明确访问本机：

```sh
curl --disable --noproxy '*' --max-time 3 -H 'Content-Type: application/json' --data-binary '{"value":7,"label":"你好😀é👩‍💻"}' "http://127.0.0.1:PORT/api/summary"
```

结果 `{"result":29}`。中文调用同一包，倍率改为4：

```sh
cp -R "$SDK/examples/json-service/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias records "$work/records.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh" --serve
```

相同请求返回 `{"result":36}`。运行显式授权 `net.loopback`，中文还必须使用 `--serve`。服务最多20秒，native 16连接、中文4连接，每连接读取或响应各最多1秒（均受总deadline限制），逐连接处理，无依赖自动授权、隐性联网、存储、代理或 CORS。停止后监听关闭。并发客户端排队，不是并行服务器。

HTTP限额：头2048B≤32字段，每连接一请求并关闭，POST必需规范十进制Content-Length 1–8192和application/json（大小写不敏感、无参数），不接受重复头、TE、Content-Encoding、Expect、Origin、非localhost/127.0.0.1 Host、编码路径。严格校验UTF8及完整JSON，400、404、405、408、413、415、417、431等；带不支持方法和无效分帧的请求可能优先400。超限或未读完整输入可能TCP reset；传输错误可能部分响应，客户端须验证完整Content-Length。没有持久连接、chunked、multipart、TLS、远程监听、路径解码、身份认证或通用应用框架；HTTP只作为本机开发SDK基础。
