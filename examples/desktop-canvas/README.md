# Bounded native desktop canvas / 原生桌面画布
A reusable ordinary package `desktopcanvas@1.0.0`, with an actual compiled Moraine meter, links the optional existing SDL2 software renderer. No browser, AI, network, file/clipboard access, global keyboard capture or pet-specific builtins. The sample is a neutral interaction acceptance project, not an application framework or polished product.

From an SDK root, use a new disposable folder. macOS requires an existing SDL2 development package discoverable by `pkg-config sdl2`; Linux supports the installed SDL2 runtime SONAME `libSDL2-2.0.so.0`. No installation is automatic.

    scratch=$(mktemp -d)
    ./moraine package pack --project examples/desktop-canvas/provider -o "$scratch/canvas.morpkg"
    cp -R examples/desktop-canvas/app "$scratch/app"
    ./moraine package install --project "$scratch/app" --alias canvas "$scratch/canvas.morpkg"
    ./moraine project lock --project "$scratch/app"
    ./moraine project build --locked --project "$scratch/app"
    SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software "$scratch/app/.moraine/morcanvas" hidden

Expect `canvas closed`. This exercises native drawing/readback/present/close, NOT screenshots of a displayed Linux desktop. To deliberately open a normal visible window yourself, run the executable with `show` instead (no dummy override). The meter reacts to clicks within its rectangle; sample ends on close or after at most 120 polls of ≤20 ms each, excluding drawing/platform scheduling.

Chinese uses the same fixed-version ordinary package and compiler, with explicit execution permission:

    cp -R examples/desktop-canvas/zh-app "$scratch/zh"
    ./moraine zh lower --project "$scratch/zh" "$scratch/zh/main.zh" > "$scratch/zh/main.mor"
    ./moraine package install --project "$scratch/zh" --alias canvas "$scratch/canvas.morpkg"
    ./moraine project lock --project "$scratch/zh"
    SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software ./moraine zh run --desktop --locked --project "$scratch/zh" "$scratch/zh/main.zh"

Expected `画布已关闭`. The Chinese example explicitly requests a hidden window; `--desktop` is required even for hidden runs. A missing root `ui.desktop` capability rejects check/lock/build; dependencies cannot grant it. Native entry points are explicit user actions; no automatic visible or hidden run during check/diagnose/lower/LSP.

## Contract
Single fixed-size 32–1280 × 32–960 own canvas, main thread only, explicit `open(title,width,height,hidden)`, positive generation handle. Title 1–128 valid UTF-8 bytes, no NUL/ASCII controls. Invalid/obsolete/wrong-thread returns -1, native failure -2; explicit close invalidates old handle and releases renderer/window/video. Normal process exit closes an outstanding window; forced process termination or OS failure is not language-level deterministic cleanup. No multiwindow, arbitrary pointers, resize, scaling, GPU/shaders, image/font rendering, system tray, global keyboard, clipboard or full IME composition. Software solid RGBA rectangles strictly within canvas; own backbuffer pixel read before present, not screen capture. Backend may quantize color/ignore alpha; no claim of compositor or display pixel fidelity. Present returns submission success only, not proof of visible pixels.

`poll(handle,0..250)` examines at most 32 real SDL queued events. 0 = no supported event in this call (including backend timeout/no-event), 1 = close, 2/3 = key down/up (SDL2 keycode), 4/5 = own-canvas mouse button down/up (button 1–5 and bounded coordinates), 6 = committed UTF-8 text. SDL may coalesce/drop events, including on full queue; no exactly-once delivery guarantee. The next successful poll resets the previous snapshot. Close event requires explicit application cleanup. Text input defaults off, explicit opt-in, no raw keylogging; explicit transition flushes pending text events. One committed event at most 31 bytes, valid UTF-8, no ASCII control/NUL; insufficient `read_text` target is unchanged. No text composition, history or credential APIs. Tests send only synthetic events into the isolated application's own real SDL queue, not system keyboard/mouse. Host capability is a source-level permission, not an OS sandbox; no hostile same-process foreign library or external display server guarantee.

Optionally capture the actual example's own hidden software backbuffer (not the desktop/compositor) as a PPM file:

    SDL_VIDEODRIVER=dummy SDL_RENDER_DRIVER=software "$scratch/app/.moraine/morcanvas" capture > "$scratch/canvas.ppm"

The sample uses the same package `draw` routine, reads real 320×180 RGB pixels before present and writes PPM to stdout. No input files, screenshot permission or new filesystem capability; your shell redirection explicitly creates the selected output.

0.94 also introduces `blit_mask` (ordinary pure Moraine bounded byte mask rendering; no new ABI) and a separate [configured role application](../configured-desktop/README.md) consuming the same desktop bridge.

0.95 optional `std:desktoptext` provides system font shaping independent of ordinary rectangle-only std:desktop. Use a caller-owned vec_i32 initialized with five entries and read-only UTF-8 text; measure/draw return 0 success and full width,height,lines,missing-glyphs,clipped metrics (first five entries). Regular glyphs use requested RGB, system color glyphs retain their native colors when available, and requested opacity applies to all glyphs. No arbitrary font files, rich text, guaranteed identical emoji coverage or screen read. See [SPEC](../../SPEC.md#095可选-hosted-stddesktoptext) and the actual [configured role text UI](../configured-desktop/README.md). Existing SDL-only applications do not link text dependencies.
