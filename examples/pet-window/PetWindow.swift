import AppKit
import CryptoKit
import Darwin

struct Snapshot: Equatable {
    let accepted: Bool
    let state: String
    let energy: Int
    let replyKind: Int?
    init(accepted:Bool,state:String,energy:Int,replyKind:Int?=nil) {
        self.accepted=accepted;self.state=state;self.energy=energy;self.replyKind=replyKind
    }
}
enum EngineError: Error { case invalid, failed, cancelled, timeout, output }
enum PetEvent: String, CaseIterable {
    case chat = "聊天", reply = "合成回复", fail = "失败", retry = "重试", rest = "休息", status = "状态", send = "发送"
}
struct Command {
    let event: PetEvent
    let text: String?
    init(_ event:PetEvent,text:String?=nil) {self.event=event;self.text=text}
    var arguments:[String] { [event.rawValue]+(text.map{[$0]} ?? []) }
    var valid:Bool {
        if event == .send {return text.map(validMessage) ?? false}
        return text == nil
    }
}
func validMessage(_ text:String)->Bool {
    guard (1...256).contains(text.utf8.count) else {return false}
    return !text.unicodeScalars.contains { scalar in
        let c=scalar.value
        return c<32 || (127...159).contains(c) || c==1564 || c==8206 || c==8207 ||
            (8232...8238).contains(c) || (8294...8297).contains(c) || c==65279
    }
}
// The UI only decodes the documented engine protocol. Transition/energy and the
// reply category for a send event stay in the compiled Chinese program.
func decode(_ data: Data, commands: [Command]) throws -> Snapshot {
    guard !commands.isEmpty, commands.flatMap(\.arguments).count<=16, data.count <= 65536,
          let text=String(data:data,encoding:.utf8) else {throw EngineError.output}
    let lines=text.components(separatedBy:"\n")
    let expected=commands.reduce(1){$0+($1.event == .send ? 4:3)}
    guard lines.count==expected, lines.last=="" else {throw EngineError.output}
    var at=0, last:Snapshot?
    for command in commands {
        let accepted=lines[at],state=lines[at+1],energy=lines[at+2]
        guard ["接受事件","拒绝事件"].contains(accepted),
              ["空闲","等待","已回复（合成）","错误"].contains(state),
              ["0","1","2","3"].contains(energy),let value=Int(energy) else {throw EngineError.output}
        at += 3
        var kind:Int?
        if command.event == .send {
            let category=lines[at];at += 1
            guard ["0","1","2","3"].contains(category),let k=Int(category),
                  (accepted=="接受事件" && state=="等待" && k>0) || (accepted=="拒绝事件" && k==0)
            else {throw EngineError.output}
            kind=k
        }
        last=Snapshot(accepted:accepted=="接受事件",state:state,energy:value,replyKind:kind)
    }
    guard let final=last else {throw EngineError.output}
    return final
}

final class Capture {
    private let lock = NSLock()
    private var out = Data(), err = Data()
    private(set) var excess = false
    func append(_ data: Data, stderr: Bool) {
        lock.lock(); defer { lock.unlock() }
        if data.count > 65536 - out.count - err.count { excess = true; return }
        if excess { return }
        if stderr { err.append(data) } else { out.append(data) }
    }
    func result() -> (Data, Data, Bool) {
        lock.lock(); defer { lock.unlock() }; return (out, err, excess)
    }
}

final class Engine {
    private let queue = DispatchQueue(label: "moraine.pet.engine")
    private let lock = NSLock()
    private var cancelled = false
    private let executable: URL
    init() {
        executable = Bundle.main.resourceURL!.appendingPathComponent("PetEngine", isDirectory: false)
    }
    var didStart: ((Int32) -> Void)?
    func cancel() { lock.lock(); cancelled = true; lock.unlock() }
    private func isCancelled() -> Bool { lock.lock(); defer { lock.unlock() }; return cancelled }
    func run(_ events: [Command], completion: @escaping (Result<Snapshot, Error>) -> Void) {
        queue.async {
            let result = Result { try self.runSync(events) }
            DispatchQueue.main.async { completion(result) }
        }
    }
    private func runSync(_ events: [Command]) throws -> Snapshot {
        guard !isCancelled() else { throw EngineError.cancelled }
        guard (1...16).contains(events.flatMap(\.arguments).count), events.allSatisfy(\.valid) else { throw EngineError.invalid }
        let info = try executable.resourceValues(forKeys: [.isRegularFileKey,.isSymbolicLinkKey,.fileSizeKey])
        guard info.isRegularFile == true, info.isSymbolicLink != true,
              let n = info.fileSize, n > 0, n <= 5*1024*1024 else { throw EngineError.invalid }
        let bytes = try Data(contentsOf: executable)
        let hash = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        guard hash == expectedEngineSHA256 else { throw EngineError.invalid }
        let p = Process(), stdout = Pipe(), stderr = Pipe()
        p.executableURL = executable
        p.arguments = events.flatMap(\.arguments)
        p.environment = ["PATH":"/usr/bin:/bin", "LANG":"en_US.UTF-8"]
        p.currentDirectoryURL = Bundle.main.resourceURL!
        p.standardInput = FileHandle.nullDevice; p.standardOutput = stdout; p.standardError = stderr
        let capture = Capture(), group = DispatchGroup()
        try p.run()
        if let started=didStart { let pid=p.processIdentifier; DispatchQueue.main.async {started(pid)} }
        stdout.fileHandleForWriting.closeFile(); stderr.fileHandleForWriting.closeFile()
        for (handle, isErr) in [(stdout.fileHandleForReading,false),(stderr.fileHandleForReading,true)] {
            group.enter()
            DispatchQueue.global(qos: .utility).async {
                defer { handle.closeFile();group.leave() }
                while true {
                    let chunk = handle.readData(ofLength:4096)
                    if chunk.isEmpty { return }
                    capture.append(chunk,stderr:isErr)
                }
            }
        }
        let until = ProcessInfo.processInfo.systemUptime + 5
        var failure: EngineError?
        while p.isRunning {
            if isCancelled() { failure = .cancelled }
            else if capture.result().2 { failure = .output }
            else if ProcessInfo.processInfo.systemUptime >= until { failure = .timeout }
            if failure != nil {
                p.terminate()
                let grace = ProcessInfo.processInfo.systemUptime + 0.25
                while p.isRunning && ProcessInfo.processInfo.systemUptime < grace { Thread.sleep(forTimeInterval:0.01) }
                if p.isRunning { _ = Darwin.kill(p.processIdentifier, SIGKILL) }
                break
            }
            Thread.sleep(forTimeInterval:0.01)
        }
        p.waitUntilExit()
        group.wait()
        if let failure = failure { throw failure }
        if isCancelled() { throw EngineError.cancelled }
        let (out,err,excess) = capture.result()
        guard !excess, err.isEmpty, p.terminationReason == .exit, p.terminationStatus == 0 else { throw EngineError.failed }
        return try decode(out,commands:events)
    }
}

private let ink = NSColor(srgbRed:0.15,green:0.22,blue:0.29,alpha:1)
private let muted = NSColor(srgbRed:0.35,green:0.42,blue:0.49,alpha:1)
private let accent = NSColor(srgbRed:0.13,green:0.43,blue:0.34,alpha:1)
private let cream = NSColor(srgbRed:0.95,green:0.88,blue:0.72,alpha:1)
final class PetArt: NSView {
    var state="状态" {didSet {needsDisplay=true}}
    var resting=false {didSet {needsDisplay=true}}
    private(set) var tick=0
    private var timer:Timer?
    var animating:Bool {timer != nil}
    override var isFlipped: Bool {true}
    func start(reduced:Bool) {
        stop()
        if reduced {tick=0;needsDisplay=true;return}
        timer=Timer.scheduledTimer(withTimeInterval:0.125,repeats:true){[weak self] _ in
            guard let self=self else{return}
            self.tick=(self.tick+1)%64;self.needsDisplay=true
        }
    }
    func stop() {timer?.invalidate();timer=nil}
    deinit {timer?.invalidate()}
    override func draw(_ dirtyRect:NSRect) {
        let phase=Double(tick)*Double.pi/8
        let offset=(state=="已回复（合成）" ? 3.0 : 1.5)*sin(phase)
        let dark=NSColor(srgbRed:0.39,green:0.31,blue:0.22,alpha:1)
        let shadow=NSColor(srgbRed:0.78,green:0.75,blue:0.69,alpha:0.3)
        shadow.setFill();NSBezierPath(ovalIn:NSRect(x:44,y:137,width:110,height:11)).fill()
        NSGraphicsContext.saveGraphicsState()
        let transform=AffineTransform(translationByX:0,byY:offset);(transform as NSAffineTransform).concat()
        // A small neutral mochi creature: fixed silhouette, ears, paws and cheek details.
        cream.setFill()
        for x in [49.0,125.0] {NSBezierPath(ovalIn:NSRect(x:x,y:11,width:31,height:45)).fill()}
        let body=NSBezierPath(roundedRect:NSRect(x:31,y:30,width:136,height:105),xRadius:47,yRadius:47)
        body.fill()
        let belly=NSColor(srgbRed:0.99,green:0.95,blue:0.85,alpha:1)
        belly.setFill();NSBezierPath(ovalIn:NSRect(x:72,y:97,width:55,height:33)).fill()
        let blush=NSColor(srgbRed:0.96,green:0.68,blue:0.62,alpha:0.7)
        blush.setFill()
        for x in [49.0,132.0] {NSBezierPath(ovalIn:NSRect(x:x,y:82,width:17,height:8)).fill()}
        let blink=(tick%32==28 || tick%32==29 || resting)
        dark.setFill();dark.setStroke()
        for x in [72.0,116.0] {
            if blink {
                let eye=NSBezierPath();eye.move(to:NSPoint(x:x,y:74));eye.line(to:NSPoint(x:x+9,y:74));eye.lineWidth=2.5;eye.lineCapStyle = .round;eye.stroke()
            } else {NSBezierPath(ovalIn:NSRect(x:x,y:65,width:9,height:13)).fill()}
        }
        let mouth=NSBezierPath();mouth.move(to:NSPoint(x:88,y:88))
        if state=="错误" {mouth.curve(to:NSPoint(x:112,y:88),controlPoint1:NSPoint(x:94,y:78),controlPoint2:NSPoint(x:106,y:78))}
        else if state=="等待" || resting {mouth.line(to:NSPoint(x:112,y:88))}
        else {mouth.curve(to:NSPoint(x:112,y:88),controlPoint1:NSPoint(x:94,y:99),controlPoint2:NSPoint(x:106,y:99))}
        mouth.lineWidth=2.6;mouth.lineCapStyle = .round;mouth.stroke()
        NSGraphicsContext.restoreGraphicsState()
        if state=="等待" {
            for i in 0..<3 {
                accent.withAlphaComponent(i == (tick/2)%3 ? 1 : 0.24).setFill()
                NSBezierPath(ovalIn:NSRect(x:79+CGFloat(i)*14,y:0,width:7,height:7)).fill()
            }
        } else if state=="已回复（合成）" {
            accent.withAlphaComponent(tick%8<4 ? 0.9:0.35).setFill()
            let star=NSBezierPath();star.move(to:NSPoint(x:174,y:22));star.line(to:NSPoint(x:178,y:32));star.line(to:NSPoint(x:188,y:36));star.line(to:NSPoint(x:178,y:40));star.line(to:NSPoint(x:174,y:50));star.line(to:NSPoint(x:170,y:40));star.line(to:NSPoint(x:160,y:36));star.line(to:NSPoint(x:170,y:32));star.close();star.fill()
        } else if state=="错误" {
            let mark=NSBezierPath();mark.move(to:NSPoint(x:178,y:23));mark.line(to:NSPoint(x:178,y:35));mark.lineWidth=3;mark.lineCapStyle = .round
            NSColor.systemOrange.setStroke();mark.stroke();NSColor.systemOrange.setFill();NSBezierPath(ovalIn:NSRect(x:176,y:39,width:4,height:4)).fill()
        } else if resting {
            let style:[NSAttributedString.Key:Any]=[.font:NSFont.systemFont(ofSize:13,weight:.semibold),.foregroundColor:muted]
            ("zZ" as NSString).draw(at:NSPoint(x:166,y:21+sin(phase)*2),withAttributes:style)
        }
    }
}
final class Canvas: NSView {
    override var isFlipped: Bool { true }
    override func draw(_ dirtyRect:NSRect) {
        NSColor(srgbRed:0.93,green:0.95,blue:0.97,alpha:1).setFill();dirtyRect.fill()
        NSColor.white.setFill();NSBezierPath(roundedRect:NSRect(x:20,y:20,width:480,height:600),xRadius:25,yRadius:25).fill()
        NSColor(srgbRed:0.91,green:0.95,blue:0.94,alpha:1).setFill()
        NSBezierPath(roundedRect:NSRect(x:42,y:260,width:436,height:62),xRadius:15,yRadius:15).fill()
        NSColor(srgbRed:0.95,green:0.96,blue:0.97,alpha:1).setFill()
        NSBezierPath(roundedRect:NSRect(x:42,y:329,width:436,height:27),xRadius:11,yRadius:11).fill()
        NSColor(srgbRed:0.91,green:0.96,blue:0.93,alpha:1).setFill()
        NSBezierPath(roundedRect:NSRect(x:42,y:356,width:436,height:29),xRadius:11,yRadius:11).fill()
    }
}

final class PetController: NSObject, NSApplicationDelegate, NSWindowDelegate, NSTextFieldDelegate {
    let engine = Engine()
    let screen = Canvas(frame:NSRect(x:0,y:0,width:520,height:640))
    let window: NSWindow
    let art = PetArt(frame:NSRect(x:160,y:82,width:200,height:152))
    private var history:[Command]=[]
    private var replyTimer:Timer?
    private var pendingKind:Int?
    private var latestMessage=""
    private var input:NSTextField!, send:NSButton!, chatBubble:NSTextField!, replyBubble:NSTextField!
    private var slots:Int {history.flatMap(\.arguments).count}
    private var busy=false, closing=false
    private(set) var snapshot: Snapshot?
    private var status: NSTextField!, energy: NSTextField!, note: NSTextField!, count: NSTextField!
    private var buttons:[PetEvent:NSButton]=[:]
    private var reset:NSButton!
    private var test: Bool
    private var cancelTest: Bool
    private var screenshot: URL?
    private var callback: (() -> Void)?
    private var stateFrames:[String:Data]=[:]
    init(test:Bool,screenshot:URL?,cancelTest:Bool=false) {
        self.test=test;self.screenshot=screenshot;self.cancelTest=cancelTest
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:520,height:640),styleMask:[.titled,.closable,.miniaturizable],backing:.buffered,defer:false)
        super.init()
        window.title="Moraine · 桌宠实验";window.contentView=screen;window.delegate=self
        screen.appearance=NSAppearance(named:.aqua)
        setup()
    }
    @discardableResult private func label(_ text:String,_ x:CGFloat,_ y:CGFloat,_ w:CGFloat,_ h:CGFloat,_ size:CGFloat,_ color:NSColor, bold:Bool=false,center:Bool=false)->NSTextField {
        let l=NSTextField(labelWithString:text);l.frame=NSRect(x:x,y:y,width:w,height:h)
        l.font = bold ? .systemFont(ofSize:size,weight:.semibold) : .systemFont(ofSize:size)
        l.textColor=color;l.alignment=center ? .center : .left
        screen.addSubview(l);return l
    }
    private func setup() {
        label("MORAINE / 原生桌宠",42,42,265,24,15,ink,bold:true)
        label("离线 · 合成示例",350,42,128,24,12,accent,bold:true)
        screen.addSubview(art)
        status=label("正在读取状态…",42,224,436,33,23,ink,bold:true,center:true)
        label("能量",62,279,160,26,16,ink,bold:true)
        energy=label("— / 3",330,275,128,34,25,accent,bold:true,center:true)
        chatBubble=label("你：尚未发送",58,332,403,23,13,ink)
        replyBubble=label("桌宠：离线示例，等你打招呼",58,359,403,24,13,accent)
        for l in [chatBubble!,replyBubble!] {l.lineBreakMode = .byTruncatingTail}
        input=NSTextField(frame:NSRect(x:42,y:396,width:342,height:34))
        input.placeholderString="输入一句话（请勿输入秘密）";input.font = .systemFont(ofSize:14)
        input.delegate=self;input.cell?.usesSingleLineMode=true
        input.target=self;input.action=#selector(sendTapped(_:));input.setAccessibilityLabel("离线聊天消息")
        screen.addSubview(input)
        send=NSButton(title:"发送",target:self,action:#selector(sendTapped(_:)));send.bezelStyle = .rounded
        send.frame=NSRect(x:388,y:395,width:90,height:36);screen.addSubview(send)
        note=label("中文原生程序处理明确的本机事件",44,441,432,25,12,muted,center:true)
        let choices:[PetEvent]=[.chat,.reply,.fail,.retry,.rest]
        for (i,event) in choices.enumerated() {
            let b=NSButton(title:event.rawValue,target:self,action:#selector(tapped(_:)))
            b.bezelStyle = .rounded;b.tag=i
            b.frame=NSRect(x:42+CGFloat(i%3)*148,y:481+CGFloat(i/3)*46,width:140,height:38)
            b.font = .systemFont(ofSize:15,weight:.medium);b.setAccessibilityLabel(event.rawValue)
            screen.addSubview(b);buttons[event]=b
        }
        reset=NSButton(title:"新会话",target:self,action:#selector(resetTapped(_:)));reset.bezelStyle = .rounded
        reset.frame=NSRect(x:338,y:527,width:140,height:38);reset.font = .systemFont(ofSize:15,weight:.medium)
        screen.addSubview(reset)
        count=label("0 / 16 参数槽",44,587,190,25,12,muted)
        label("无网络、无模型、无持久化",275,587,203,25,12,muted,center:true)
        updateControls()
    }
    private func updateControls() {
        for (event,b) in buttons {
            b.isEnabled = !busy && !closing && snapshot != nil && slots<16 &&
                (replyTimer == nil || event == .fail || event == .reply)
        }
        input.isEnabled = !busy && !closing && replyTimer == nil && slots<=13 && snapshot != nil
        send.isEnabled=input.isEnabled
        reset.isEnabled = !busy && !closing
        count.stringValue="\(slots) / 16 参数槽"
    }
    func applicationDidFinishLaunching(_ notification:Notification) {
        if !test {window.center();window.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true)}
        art.start(reduced:!test && NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)
        if !test {NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(motionChanged),name:NSWorkspace.accessibilityDisplayOptionsDidChangeNotification,object:nil)}
        if cancelTest {
            engine.didStart={ [weak self] pid in print("test-child-pid=\(pid)");fflush(stdout);self?.requestClose() }
        } else if test {
            engine.didStart={pid in print("test-child-pid=\(pid)");fflush(stdout)}
            callback={ [weak self] in self?.testInitial() }
        }
        submit([],label:"读取状态")
    }
    @objc private func tapped(_ sender:NSButton) {
        let choices:[PetEvent]=[.chat,.reply,.fail,.retry,.rest]
        guard !busy,!closing,slots<16,choices.indices.contains(sender.tag),sender.isEnabled else {return}
        let event=choices[sender.tag];stopReply()
        submit(history+[Command(event)],label:event.rawValue)
    }
    @objc private func sendTapped(_ sender:Any) {
        guard !busy,!closing,replyTimer==nil,slots<=13,snapshot != nil else {return}
        let text=input.stringValue
        guard validMessage(text) else {note.stringValue="请输入1–256 UTF-8字节的单行文本（无控制符）";return}
        submit(history+[Command(.send,text:text)],label:"发送")
    }
    @objc private func resetTapped(_ sender:NSButton) {
        guard !busy,!closing else{return}
        stopReply();submit([],label:"新会话")
    }
    private func stopReply() {replyTimer?.invalidate();replyTimer=nil}
    private func scheduleReply() {
        stopReply()
        guard pendingKind != nil,slots<16,!closing else{return}
        replyTimer=Timer.scheduledTimer(withTimeInterval:0.7,repeats:false){[weak self] _ in
            guard let self=self else{return}
            self.replyTimer=nil
            guard !self.closing,!self.busy,self.snapshot?.state=="等待",self.slots<16 else {self.updateControls();return}
            self.submit(self.history+[Command(.reply)],label:"合成回复")
        }
    }
    private func replyText(_ kind:Int?)->String {
        switch kind {
        case 1:return "你好呀！很高兴见到你。"
        case 2:return "不客气，我陪着你。"
        default:return "收到了！这是离线合成回应。"
        }
    }
    private func submit(_ events:[Command],label:String) {
        busy=true;note.stringValue="正在运行中文原生程序…";updateControls()
        engine.run(events.isEmpty ? [Command(.status)] : events) { [weak self] result in
            guard let self=self else {return}
            self.busy=false
            if self.closing {NSApp.terminate(nil);return}
            switch result {
            case .success(let v):
                self.snapshot=v;self.history=events
                self.status.stringValue=v.state;self.art.state=v.state
                self.art.resting=v.accepted && events.last?.event == .rest
                self.energy.stringValue="\(v.energy) / 3"
                self.note.stringValue=events.isEmpty ? "本机初始状态 · 未调用模型" : (v.accepted ? "\(label) · 已接受（合成状态）" : "\(label) · 拒绝，原状态保留")
                if events.isEmpty {
                    self.pendingKind=nil;self.latestMessage="";self.input.stringValue=""
                    self.chatBubble.stringValue="你：尚未发送";self.chatBubble.toolTip=nil;self.replyBubble.stringValue="桌宠：离线示例，等你打招呼"
                } else if v.accepted {
                    switch events.last?.event {
                    case .send:
                        self.pendingKind=v.replyKind
                        self.latestMessage=events.last?.text ?? ""
                        self.chatBubble.stringValue="你："+self.latestMessage;self.chatBubble.toolTip=self.latestMessage
                        self.replyBubble.stringValue="桌宠：正在准备合成回应…"
                        self.input.stringValue="";self.scheduleReply()
                    case .retry:
                        if self.pendingKind != nil {self.replyBubble.stringValue="桌宠：正在重试合成回应…";self.scheduleReply()}
                    case .reply:
                        self.replyBubble.stringValue="合成回复："+self.replyText(self.pendingKind)+"（非模型）"
                        self.pendingKind=nil
                    case .fail:
                        self.replyBubble.stringValue="桌宠：合成失败，可重试"
                    case .rest:
                        self.pendingKind=nil;self.replyBubble.stringValue="桌宠：休息一下"
                    case .chat:
                        self.pendingKind=nil;self.replyBubble.stringValue="桌宠：等待合成事件"
                    default:break
                    }
                }
            case .failure:
                self.note.stringValue="原生程序失败；未更新会话"
            }
            self.updateControls()
            let next=self.callback;self.callback=nil;next?()
        }
    }
    func controlTextDidBeginEditing(_ obj:Notification) {
        if let editor=input.currentEditor() as? NSTextView {
            editor.isAutomaticQuoteSubstitutionEnabled=false
            editor.isAutomaticDashSubstitutionEnabled=false
            editor.isAutomaticSpellingCorrectionEnabled=false
            editor.isContinuousSpellCheckingEnabled=false
            editor.isAutomaticTextReplacementEnabled=false
        }
    }
    @objc private func motionChanged() {
        if !closing && window.isVisible && !window.isMiniaturized {
            art.start(reduced:NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)
        }
    }
    func windowDidMiniaturize(_ notification:Notification) {art.stop()}
    func windowDidDeminiaturize(_ notification:Notification) {if !closing {art.start(reduced:NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)}}
    func applicationDidHide(_ notification:Notification) {art.stop()}
    func applicationDidUnhide(_ notification:Notification) {if !closing && !window.isMiniaturized {art.start(reduced:NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)}}
    private func requestClose() {
        closing=true;stopReply();art.stop();engine.cancel();updateControls()
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        if test {print("timers-stopped=\(!art.animating && replyTimer==nil)");fflush(stdout)}
        // Do not wait on AppKit's main thread. The worker reaps its child and
        // completes before we issue the final termination request.
        if !busy {NSApp.terminate(nil)}
    }
    func windowWillClose(_ notification:Notification) {requestClose()}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        closing=true;stopReply();art.stop();engine.cancel();updateControls()
        return busy ? .terminateCancel : .terminateNow
    }

    // This mode never orders a window front, activates an application, or queries a user profile.
    private func require(_ ok:Bool,_ name:String) {
        if !ok {fputs("FAIL: "+name+"\n",stderr);exit(1)}
    }
    private func testInitial() {
        require(snapshot == Snapshot(accepted:true,state:"空闲",energy:3),"initial native state")
        for malformed in [Data(),Data("接受事件\n等待\n9\n".utf8),Data([0xff]),Data("接受事件\n未知\n2\n".utf8),Data("接受事件\n等待\n2\nextra\n".utf8)] {
            require((try? decode(malformed,commands:[Command(.chat)])) == nil,"strict output rejection")
        }
        if let frame=capture(art) {stateFrames["idle"]=frame}
        require((try? decode(Data("接受事件\n等待\n2\n0\n".utf8),commands:[Command(.send,text:"你好")]))==nil,"invalid send output category")
        let sequence:[(PetEvent,Snapshot)]=[
            (.chat,Snapshot(accepted:true,state:"等待",energy:2)),
            (.chat,Snapshot(accepted:false,state:"等待",energy:2)),
            (.fail,Snapshot(accepted:true,state:"错误",energy:2)),
            (.retry,Snapshot(accepted:true,state:"等待",energy:1)),
            (.reply,Snapshot(accepted:true,state:"已回复（合成）",energy:1)),
            (.rest,Snapshot(accepted:true,state:"空闲",energy:2))]
        testStep(sequence,0)
    }
    private func testStep(_ sequence:[(PetEvent,Snapshot)],_ at:Int) {
        if at==sequence.count {testCap();return}
        let (event,want)=sequence[at]
        callback={ [weak self] in
            guard let self=self else{return}
            self.require(self.snapshot==want && self.history.count==at+1,"button "+event.rawValue)
            if let frame=self.capture(self.art) {
                if at==0 {self.stateFrames["waiting"]=frame}
                if at==2 {self.stateFrames["error"]=frame}
                if at==4 {self.stateFrames["reply"]=frame}
                if at==5 {self.stateFrames["rest"]=frame}
            }
            self.testStep(sequence,at+1)
        }
        buttons[event]!.performClick(nil)
    }
    private func testCap() {
        if history.count==16 {
            require(buttons.values.allSatisfy{ !$0.isEnabled } && reset.isEnabled,"event limit")
            callback={ [weak self] in
                guard let self=self else{return}
                self.require(self.history.isEmpty && self.snapshot == Snapshot(accepted:true,state:"空闲",energy:3),"reset through button")
                self.testMotion()
            }
            reset.performClick(nil);return
        }
        callback={ [weak self] in
            guard let self=self else{return}
            self.require(self.snapshot == Snapshot(accepted:true,state:"空闲",energy:3),"rest within event limit")
            self.testCap()
        }
        buttons[.rest]!.performClick(nil)
    }

    private func capture(_ view:NSView)->Data? {
        view.layoutSubtreeIfNeeded()
        guard let rep=view.bitmapImageRepForCachingDisplay(in:view.bounds) else {return nil}
        view.cacheDisplay(in:view.bounds,to:rep)
        return rep.representation(using:.png,properties:[:])
    }
    private func testMotion() {
        require(stateFrames.count==5 && Set(stateFrames.values).count==5,"five distinct state frames")
        art.start(reduced:true)
        require(!art.animating && art.tick==0,"reduced motion")
        art.start(reduced:false)
        guard let first=capture(art) else {require(false,"animation first frame");return}
        let phase=art.tick
        DispatchQueue.main.asyncAfter(deadline:.now()+0.38) { [weak self] in
            guard let self=self else{return}
            guard let second=self.capture(self.art) else {self.require(false,"second frame");return}
            self.require(self.art.tick != phase && second != first,"actual timer changes rendered frame")
            if let path=self.screenshot {
                let prefix=path.deletingPathExtension().path
                do {
                    for (state,png) in self.stateFrames {try png.write(to:URL(fileURLWithPath:prefix+"-"+state+".png"),options:.withoutOverwriting)}
                    try first.write(to:URL(fileURLWithPath:prefix+"-tick0.png"),options:.withoutOverwriting)
                    try second.write(to:URL(fileURLWithPath:prefix+"-tick1.png"),options:.withoutOverwriting)
                } catch {self.require(false,"state frames")}
            }
            self.input.stringValue="a"+String(repeating:"x",count:256)
            self.send.performClick(nil)
            self.require(self.history.isEmpty && self.note.stringValue.contains("256"),"oversized UI message refused")
            self.testChat(text:"失败",kind:3,next:{
                self.callback={self.testChat(text:"你好",kind:1,next:{self.testCaptureReply()})}
                self.reset.performClick(nil)
            })
        }
    }
    private func testChat(text:String,kind:Int,next:@escaping()->Void) {
        input.stringValue=text
        callback={ [weak self] in
            guard let self=self else{return}
            self.require(self.snapshot==Snapshot(accepted:true,state:"等待",energy:2,replyKind:kind),"native send data vs event")
            self.require(self.replyTimer != nil && self.latestMessage==text && self.slots==2,"message channel")
            self.callback={ [weak self] in
                guard let self=self else{return}
                self.require(self.snapshot==Snapshot(accepted:true,state:"已回复（合成）",energy:2),"actual synthetic reply timer")
                self.require(self.replyBubble.stringValue.contains(self.replyText(kind)) && self.slots==3,"native reply category rendered")
                next()
            }
        }
        send.performClick(nil)
    }
    private func testCaptureReply() {
        do {
            if let path=screenshot {
                guard let png=capture(screen) else {throw EngineError.failed}
                try png.write(to:path,options:.withoutOverwriting)
            }
        } catch {require(false,"screenshot")}
        // Reset an actual pending auto-reply and wait past its former deadline.
        callback={ [weak self] in
            guard let self=self else{return}
            self.input.stringValue="谢谢"
            self.callback={ [weak self] in
                guard let self=self else{return}
                self.require(self.replyTimer != nil && self.snapshot?.replyKind==2,"second native classification")
                self.callback={
                    self.require(self.history.isEmpty && self.replyTimer==nil,"reset cancelled reply timer")
                    DispatchQueue.main.asyncAfter(deadline:.now()+0.85){
                        self.require(self.snapshot==Snapshot(accepted:true,state:"空闲",energy:3) && self.history.isEmpty,"no stale callback after reset")
                        self.input.stringValue="你好"
                        self.callback={
                            self.require(self.replyTimer != nil,"pending reply before close")
                            print("PASS native AppKit button sequence, output validation, bounded engine, reset, offscreen screenshot, animation, native chat, cancelled timers")
                            self.requestClose()
                        }
                        self.send.performClick(nil)
                    }
                }
                self.reset.performClick(nil)
            }
            self.send.performClick(nil)
        }
        reset.performClick(nil)
    }

}

@main struct PetMain {
    static func main() {
        let argv=CommandLine.arguments
        let cancelTest=argv.count==2 && argv[1]=="--self-test-cancel"
        let screenshotTest=argv.count==3 && argv[1]=="--self-test"
        let test=cancelTest || screenshotTest
        if argv.count != 1 && !test {fputs("Unsupported arguments\n",stderr);exit(2)}
        let app=NSApplication.shared
        app.setActivationPolicy(test ? .prohibited : .regular)
        let controller=PetController(test:test,screenshot:screenshotTest ? URL(fileURLWithPath:argv[2]) : nil,cancelTest:cancelTest)
        app.delegate=controller
        app.run()
    }
}
