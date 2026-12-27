# Synthetic chat-completions client / 合成模型协议客户端

这是普通可安装软件包 modelclient@1.2.0，使用已验证的本机 TLS 客户端和标准 JSON；语言核心没有AI专用关键字。合成服务接受一个 system 和一个 user message，返回一个 assistant choice 和 usage。它不运行AI、不消耗真实Token、不连接百炼/OpenAI或任何外部地址。

从SDK根目录（系统已有libcurl、Python ssl和openssl，均不自动安装）：

    SDK="$(pwd -P)"
    work="$(mktemp -d)"
    "$SDK/moraine" package pack --project "$SDK/examples/model-client/provider" -o "$work/model.morpkg"
    cp -R "$SDK/examples/model-client/app" "$work/app"
    "$SDK/moraine" package install --project "$work/app" --alias model "$work/model.morpkg"
    "$SDK/moraine" project lock --project "$work/app"
    "$SDK/moraine" project build --locked --project "$work/app"
    python3 "$SDK/examples/model-client/fixture.py" --seconds 60

fixture生成短命私有测试CA/证书，本机127.0.0.1不联网，打印port和公开CA路径，结束自动清理密钥。另一终端选择实际 PORT 与公开 CA_PEM：

    "$work/app/.moraine/morchat" PORT "$(cat CA_PEM)" fixture-echo '你好😀' fixture
    "$work/app/.moraine/morchat" PORT "$(cat CA_PEM)" fixture-length '你好😀' fixture

例如第一条输出

    模拟回复: 你好😀
    usage=9,9,18
    finish=stop

usage 是合成fixture根据实际收到的Unicode标量数量计算的假计费统计，不是真实模型tokenizer。length示例实际标识截断。native CLI仅接受固定的合成认证模式 fixture/wrong/inject，绝不接受真实密钥作为参数；公开CA和合成输入可传argv。wrong模拟真实HTTP401，inject模拟注入并在出网前拒绝。

中文使用同一固定依赖和根权限：

    cp -R "$SDK/examples/model-client/zh-app" "$work/zh"
    # 编辑 main.zh：端口填fixture实际数字；证书填公开CA PEM，逐行以\n转义。保留合成令牌和模型名。
    "$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
    "$SDK/moraine" package install --project "$work/zh" --alias model "$work/model.morpkg"
    "$SDK/moraine" project lock --project "$work/zh"
    "$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh" --connect

中文实际传递模型名、system/user文本，通过同一编译器读取拥有型 Completion，输出内容与实际合成usage。没有自动猜写需求、AI翻译或真实模型调用。

## 合同和边界

- 仅 HTTPS 本机localhost/127.0.0.1、显式 net.loopback.client 与公开CA正常校验；无跳验证、代理、redirect、外网、ambient凭据、日志/自动重试。通用 request_bearer 仅POST，显式借用ASCII b64token 1–512B，禁止CR/LF/NUL/空白等注入；请求后擦除本桥自有暂存和Authorization header副本，不承诺调用者或libcurl/OS进程内存完全擦除。示例token是公开合成常量，不得替换为真实秘密。正式凭据安全获取/授权待独立设计。
- 实际POST /v1/chat/completions：model ASCII字母数字._- 1–64B；system≤256B，user 1–1024B严格UTF8，包括emoji/组合字符及NUL；安全JSON字符串编码、messages 两条、stream:false；HTTP与完整响应JSON限额沿用0.90。非通用provider协议/SSE、多轮历史、tools、多模态、计费、模型配置UI或远程连接。
- 仅200+有效shape产生Completion：response model必须匹配请求，choices恰好一项、index=0、assistant role、字符串content≤4096B（允许空）、finish_reason stop/length（后者truncated=true）、usage三非负i32相加无溢出且total一致。被查询重复键、缺字段、错类型/不完整JSON/无效UTF8/超限均拒绝，其他字段忽略。输出为纯文本数据，绝不执行或作为HTML/指令；合成CLI原样写字节，未来不受信模型的UI应按文本安全渲染。
- Fault 名义枚举：Invalid、Unauthorized(status)、RateLimited、Remote(status)、Schema、Transport(u8)、Resource；native示例退出20–26。合法JSON 401/403、429、其他非200分别映射typed error；坏分帧/非法JSON先走传输或schema错误，不回传远端错误正文。客户端不会将未经验证的部分输出视为完成，不自动重试。

这是通用语言应用能力验证，不是百炼已集成或实用生产AI服务。真实外部端点与凭据、流式响应等需以后明确授权和实际验证。

## 可取消模型协议任务 (1.1.0)
complete 原同步行为未改。start 返回代际 i32 任务句柄或 typed Fault，poll、cancel、close、take 共同复用 std:httpclient 的两槽、三秒期限及校验。take 返回同一 Completion/Fault，新增 transport error codes 8 canceled /9 pending/10 stale/11 capacity（既有 Transport(u8) 变体，无新 enum 变体），非流式模型协议。已验证真实合成慢响应中取消、重发和关窗；不接实际百炼、不承诺取消服务器已执行动作。

## 一轮显式上下文 (1.2.0)
旧 complete/start 仍发送两条消息。新增 start_turn(port,ca,token,model,system,user,previous_user,previous_assistant)，明确提供上一对 user(1..256B)/assistant(0..1024B) 和当前 user(1..1024B)，按 system,user,assistant,user 四条形成严格JSON，维持总body≤8192B、UTF8、TLS和同一 typed result。没有隐式历史、网络/密钥读取或自动重试；调用方决定保留/重置，真实合成服务验收实际角色/内容顺序。不是真实百炼、通用provider或流式API。
