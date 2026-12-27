# Configured native role / 配置化原生角色验收
A small generic application acceptance project held in ordinary packages `modelsettings@1.0.0` → `modelclient@1.2.0` and `petdemo@1.3.1`. Native and Chinese source use the same compiler, HTTP/TLS/JSON and SDL2 modules. A neutral vector role and actual 480×360 native chat canvas show the Chinese title, status, typed input and actual synthetic TLS reply in the window. Terminal escaped JSON reply output is also preserved. This is not a mature desktop companion or actual Bailian integration, and has no external image, personal data or real model credentials.

From the source SDK root with existing host libcurl+SDL2+zlib development ABI and Python/openssl; optional system CoreText (Mac) or Pango/Cairo/Fontconfig (Linux) plus supported installed system fonts:

    SDK="$(pwd -P)"
    work="$(mktemp -d)"
    "$SDK/moraine" package pack --project "$SDK/examples/model-client/provider" -o "$work/model.morpkg"
    "$SDK/moraine" package pack --project "$SDK/examples/configured-desktop/settings" -o "$work/settings.morpkg"
    cp -R "$SDK/examples/configured-desktop/pet" "$work/pet"
    "$SDK/moraine" package install --project "$work/pet" --alias settings "$work/settings.morpkg"
    "$SDK/moraine" package install --project "$work/pet" --alias model "$work/model.morpkg"
    "$SDK/moraine" package pack --project "$work/pet" -o "$work/pet.morpkg"
    cp -R "$SDK/examples/configured-desktop/app" "$work/app"
    "$SDK/moraine" package install --project "$work/app" --alias pet "$work/pet.morpkg" "$work/settings.morpkg" "$work/model.morpkg"
    "$SDK/moraine" project lock --project "$work/app"
    "$SDK/moraine" project build --locked --project "$work/app"

Start a second terminal from the SDK root and run the actual isolated synthetic TLS service (not a model; its short-lived CA, public config and synthetic credential are freshly created in a 0700 directory and cleaned at exit):

    python3 examples/configured-desktop/fixture.py --seconds 120

Copy only the three printed **paths** (CONFIG, CA, CREDENTIAL_FILE) into a command; never paste a credential value into CLI or source. Hidden explicit synthetic execution:

    SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software "$work/app/.moraine/morpetconfig" CONFIG CA CREDENTIAL_FILE hidden-demo

Expected exact terminal text:

    state=waiting
    state=reply
    "模拟回复: 你好😀é👩‍💻"

For a deliberately visible user-started native run, choose `show` instead of `hidden-demo` and omit dummy env override. Type committed text, Backspace removes the last Unicode scalar (not grapheme), Escape clears the draft, Enter or the Send button with a nonempty draft submits a request (up to eight submissions per visible session). During pending I/O, the loop keeps polling the actual SDL event queue and redraws a waiting progress indicator; Escape or the Cancel button cancels and preserves the draft for Enter/Send to resend, close detaches the request and closes the window. Text editing is paused while pending. After completion/ordinary protocol failure, editing and sending are available again. Successful completion clears the draft; the last validated reply remains visible while editing. The Reset button erases the draft and previous context. Idle budget is 1200 × ≤50ms plus at most eight 3-second requests and scheduling/drawing overhead. Each request has a monotonic three-second deadline. One previous successful user/assistant pair (user ≤256B, reply ≤1024B) is sent with the next user prompt; older turns are discarded, oversized replies remain displayable but clear history, and only in-memory state is retained. Cancellation/error never replaces history. No background language worker, unlimited history, rich text editing, IME composition, personal asset import or real AI. Window text is bounded and wrapped; missing glyphs or clipping show an indicator, while the terminal retains the escaped full reply. Do not enter real private data. Only the synthetic fixture is validated. The user-visible mode is an explicit opt-in and is not automatically opened by tests.

Chinese project: same pinned dependency and actual application, source sets the Chinese role title/system text, hidden/visible mode and initial fixture prompt. Prepare:

    cp -R "$SDK/examples/configured-desktop/zh-app" "$work/zh"
    "$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
    "$SDK/moraine" package install --project "$work/zh" --alias pet "$work/pet.morpkg" "$work/settings.morpkg" "$work/model.morpkg"
    "$SDK/moraine" project lock --project "$work/zh"
    SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software "$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh" --desktop --connect --private-read --arg CONFIG --arg CA --arg CREDENTIAL_FILE --arg hidden-demo

The Chinese preview runner retains the 5-second runtime/64KiB output limit; for a longer deliberate visible session, build its reviewed lowered source via `project build --locked` and explicitly run the resulting native binary with the four path/mode arguments. No AI token is needed for Chinese compilation.

## Configuration and credential contract
Public config is precisely a JSON object with known keys `model` (ASCII letters/digits/._-, 1..64 bytes), `port` (1..65535, always fixed localhost), and `ca_path` (nonempty UTF-8 1..256 bytes). Unknown and duplicate known keys, malformed fields, bounds and any CA path not exactly matching the separately caller-selected CA argument are rejected **before** contacting a service. Config may use valid JSON escapes; no arbitrary endpoint, proxy, redirects, hidden provider discovery or network defaults. Public config ≤2048 bytes, CA file ≤16384 bytes, credential file ≤512 bytes, fully validated b64token without newline. All three files use explicit absolute canonical private paths, owner-only regular files, single hard link, private owner-only parent; `std:io.open_private_arg` no-follow descriptor read only. Path rejection, denied capability, symlink/hardlink, ordinary public permissions, FIFO, oversized/malformed input do not connect. This is not a complete same-UID hostile race or OS sandbox, and the broader explicit file.read capability remains unchanged. Root project requires `file.private.read`, `file.read`, `args`, `net.loopback.client` and `ui.desktop` as audited. The Chinese locked runner additionally requires all explicit flags `--private-read --connect --desktop`, never `--serve`. No automatic permissions; source check/lock/lower and LSP do not execute.

The credential is not part of the public configuration or a model name/URL/source/argv/environment setting. Only the path is in argv. The loader reads exact bounded bytes; it attempts to clear temporary byte storage and passes the separate owned token by read-only borrow. The HTTP adapter clears its own staging/header copy on return. No promise of complete secure memory wiping (OS, allocator, stdio/TLS and caller may retain copies). No real credentials in examples or public artifacts; access to the selected local credential is explicit. Replies are displayed as plain shaped text in the window and escaped terminal data; never interpreted as markup or instructions. Display replaces disallowed controls and Bidi formatting scalars with a visible replacement marker, preserves ordinary Unicode including combining/ZWJ, and bounds expansion. The sample blocks an exact bearer substring in reply output, not every malicious alternative representation; this is not a DLP solution. The synthetic fixture stores only request structure and messages, never bearer values in logs.

## Actual boundaries
Optional installed SDL2 software renderer and CoreText/Pango/Cairo system-font shaping, no arbitrary font path/IME composition/assets and no non-loopback transport. The pure Moraine `blit_mask` draws a 1-byte-per-pixel 0/1 monochrome bitmap up to 128×128, transparent zero, verifies complete shape/values/own-canvas bounds before drawing; native draw failure may leave a partial backbuffer for caller redraw. Permission remains ui.desktop. Test sends real synthetic SDL text/Backspace/Enter and close into the application's own queue, then asserts one actual TLS request with exact Unicode and state draw pixel colors. No actual user keyboard input or visible test windows. Actual pending-I/O tests use delayed synthetic TLS, Escape/resend, close, and repeated success via the same SDL queue; no real keyboard or visible test window. Next priorities are general application usability, supported text editing/IME and separately authorized real provider configuration. Linux uses an explicitly allowed installed system font set; absent CJK may show missing glyphs. Mac uses the system font manager. Backend metrics and fallback can differ; system color emoji glyphs retain native colors where available; shaping and glyph coverage may differ.

## Actual reply frame evidence
For developer capture only, explicitly select the native binary's `hidden-capture` mode with the same three file path arguments. This contacts the selected local synthetic TLS service once, uses the actual reply and the same chat-frame layout, and writes a 480×360 P6 PPM of the **caller's own backbuffer before present** to stdout, not a screen/desktop capture:

    SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software "$work/app/.moraine/morpetconfig" CONFIG CA CREDENTIAL_FILE hidden-capture > "$work/reply.ppm"

No file-write capability is added; your explicit shell redirection creates the file. This binary capture exceeds the Chinese preview runner's 64KiB limit, so is offered only in the native development binary. Actual user desktop windows are never opened by automated tests.

## 0.97 actual image and contextual interaction
The neutral original role is drawn in pure Moraine into a caller-owned RGBA8 bitmap (not a private photograph or bundled artwork); std:desktop.blit_rgba composites it into the actual window. The general blit_png API additionally decodes a strict bounded 8-bit RGBA noninterlaced PNG supplied as bytes, no implicit file access: IHDR/contiguous IDAT/IEND only, CRC, zlib stream and filters 0..4 validated, image dimensions up to 256×256 and 1MiB encoded input. Unsupported PNG features are explicitly rejected, not silently approximated. Standard titlebar move is provided by SDL/window manager; no transparent always-on-top pet or actual multiwindow desktop overlay. Developers can supply their own explicitly obtained valid byte buffer through the generic API; the ordinary demonstration never reads personal asset paths.
Actual isolated SDL keyboard/mouse tests click Send/Cancel/Reset, use Unicode Backspace, cancel while a delayed local TLS server waits, resend, verify server receives exact previous user+assistant and current input, and verify Reset produces a new two-message request without prior context. The hidden native capture remains actual own-canvas evidence, not a desktop screenshot or a claim of human IME or production provider validation.
