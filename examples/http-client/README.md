# Explicit local HTTP(S) JSON client / 本机 HTTPS 客户端

真实可复用普通包 `localclient@1.0.0` 调用 std:httpclient 的系统 libcurl 原生传输，连接仅限 localhost:port 实际127.0.0.1。明确根项目 `net.loopback.client`；普通服务器的 net.loopback 不能替代。HTTPS 必须提供公开 CA PEM 字节，真实 TLS 1.2+ 验证证书链、有效期与 localhost hostname，没有跳过校验/代理/重定向/外部DNS/公网或真实服务密钥。无 AI 调用。

前置：既有系统 libcurl 头与运行库（支持 PROTOCOLS_STR 和 CAINFO_BLOB；测试 Mac 8.7.1 SecureTransport、Linux 8.14.1 OpenSSL），fixture 需要已有 openssl CLI 和Python ssl。不自动安装工具/全局CA或联网。SDK不捆绑libcurl或证书密钥。

在SDK根目录：

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/http-client/provider" -o "$work/localclient.morpkg"
cp -R "$SDK/examples/http-client/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias service "$work/localclient.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project build --project "$work/app" --locked
python3 "$SDK/examples/http-client/fixture.py" --tls --seconds 60
```

fixture 仅生成短命私有CA和叶证书并监听本机，打印 port 和 ca 路径，60秒后停止并删除临时密钥与证书。另一个终端填入实际 PORT 与公开 CA_PEM 路径（非私钥）；以下示例不会连接外网：

```sh
"$work/app/.moraine/morclient" https PORT /health get "" "$(cat CA_PEM)"
"$work/app/.moraine/morclient" https PORT /echo post '{"text":"你好😀é👩‍💻"}' "$(cat CA_PEM)"
```

实际分别得到 HTTP状态200和JSON `{"ok":1}`，200及服务端生成的 `{"text":"回声: 你好😀é👩‍💻"}`。HTTP调试fixture可不加 --tls，客户端用 http 与空CA；不能自动TLS降级。这里argv只传公开CA和合成请求，不支持凭据，不要把密钥传进argv。

中文项目显式选端口/HTTPS和CA公钥证书，调用同一普通包：

```sh
cp -R "$SDK/examples/http-client/zh-app" "$work/zh"
# 编辑 main.zh：端口设为fixture实际数字；HTTPS时安全连接设真，证书设为公开CA PEM文本（以\n转义每行）。
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias service "$work/localclient.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh" --connect
```

输出服务端真实回声而非客户端硬编码。中文项目必须同时声明 capability 和 --connect，当前分别运行服务(--serve)或客户端(--connect)而非组合运行，CA文本仅公开测试证书、无需token。

## 协议范围
- 本机GET或JSON POST（旧同步API及0.96协作式异步API），ASCII origin-form路径≤256B（无URL、编码/双斜线/相对段/fragment），port1–65535，POST有效JSON 1–8192B，GET无body，公开CA≤16KiB，不能指定其他主机/URL、代理、redirect、cookie、Authorization或自定义headers。
- 响应HTTP/1.0/1.1，最多4096B头/32字段，单次最终状态200–599（3xx拒绝），必须单一Content-Length 1–8192及 application/json（可选 charset=utf-8），拒绝TE/chunked、Content-Encoding、重复分帧/类型、非法格式/超限与不完整body。完整JSON+UTF8再返回 owned Reply(status,body)，HTTP错误4xx/5xx仍返回状态和已验证JSON，非成功状态由调用者显式判断。
- 连接1.5秒，总3秒，libcurl每次新连接并清理，禁止SSLKEYLOGFILE及自动重试/重定向；失败不返回部分body，临时输入/输出缓冲区清理。TLS验证失败不会自动回落HTTP。
- 错误u8：1输入/分帧/重定向，2 TLS，3 timeout，4 transport，5上限，6非法JSON，7分配；示例echo协议8非200。native morclient 失败退出10+error，未输出响应。合法公共CA基于现有TLS引擎正常验证，不是证书指纹固定/全网络安全沙箱；没有通用公网HTTP、流式SSE、鉴权、模型或生产客户端、跨平台支持承诺。

## 协作式异步 API (0.96)
同一 std:httpclient 及 net.loopback.client 权限。start 和 start_bearer 明确复制当前借用，返回 outcome<i32,u8>；最多两个代际句柄（含未 take 的完成结果），无需后台线程。poll(handle,0) 不等待 socket，0 pending / 1 terminal / negative invalid；可显式等待至250ms。deadline 自登记起3秒，未 poll 不发包。take pending err9且不消费；terminal take消费、cancel pending→err8、close直接废弃，均不撤回服务已收到的副作用；stale err10、capacity err11。显式结束请求；正常退出亦清理。本机限定、TLS校验、JSON/分帧/长度限制完全沿用同步API。自有凭据副本擦除但不承诺库/OS内存彻底擦除；非通用async/线程共享，pure worker不允transport effect。
