# Moraine Pet — Mac 原生窗口实验

这是独立 AppKit 窗口，不依赖 Aura 或浏览器。界面及矢量占位角色由 Swift/AppKit 实现，业务转换和能量计算是实际编译后的 `../chinese/pet-state.zh`。不调用模型、网络、麦克风或数据库，不读取用户文件，不持久化会话。

从 SDK 根运行（已有 Python/LLVM/Clang 和 macOS Swift/AppKit 工具链）：

    python3 examples/pet-window/build.py --out "$HOME/work/MorainePet.app"

必须选择未存在的 .app；构建到同目录临时工作区再原子独占发布。本机签名并验证，不安装、不公证。可在 Finder 手动双击，或由你执行 `open "$HOME/work/MorainePet.app"`。当前只在 Mac x86_64/Apple Swift 5.8.1 验证；Linux 仍可运行核心 `moraine zh run examples/chinese/pet-state.zh --arg 聊天`。其他Mac、架构和Gatekeeper未验证。

按钮即时异步送入固定事件数组，重放本次最多16个参数槽（消息事件占2槽，自动回复占1槽），不通过 shell。等待时允许失败/合成回复，错误可重试，休息/聊天等由中文程序决定是否允许；拒绝保持原状态。新会话调用只读“状态”重新获得初始值，能量状态并未在Swift硬编码。0.70 支持输入1–256 UTF-8字节单行文本，禁止控制/Bidi标记；文本是单独参数而非命令。中文引擎接受后根据精确“你好”“谢谢”或其他返回3种固定离线类别，UI等待0.7秒异步提交显式合成回复事件，展示对应固定文案，不是模型；不落盘，消息会短暂出现在本机进程argv中，请勿输入敏感信息。合成失败/重试/重置、计时器取消及低频状态动画均仅为验收场景。程序必须返回合法的三行/普通事件（发送另有一行类别0拒绝、1问候、2感谢、3其他）（接受或拒绝、四种状态之一、0..3的能量），才接受事务；异常不更新会话。只运行包内固定、校验过的普通可执行文件；采用本机签名后的摘要、5秒超时和64KiB输出上限。正常关闭等待子进程终止并回收；不宣称能抵抗恶意同权限进程、强制杀死宿主或修改整套可信包。

测试模式不激活应用，不显示窗口；真实 NSButton performClick、实际视图的离屏 PNG、拒绝/错误/重试/合成回复/能量/16上限/重置、合成故障进程 timeout/cancel/output overflow 验证。普通窗口由用户主动开启，未在用户机器前台自动操作。

这是 Swift/AppKit 连接真实 Moraine 逻辑的预览，不是完整通用 Moraine GUI 或跨平台桌宠；本例只用于语言可用性验收；下一步应优先标准化文本/资源/ABI/扩展包接口，见 APP-VALIDATION.md，不扩成单独桌宠产品。
