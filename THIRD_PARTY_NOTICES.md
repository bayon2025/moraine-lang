# Third-party notices and source provenance

The Moraine source preview uses Apache-2.0 for project-owned material; see
[LICENSE](LICENSE) and the [official Apache License 2.0 text](https://www.apache.org/licenses/LICENSE-2.0.txt).
This document records dependencies and references. It does not grant rights in
material owned by third parties, represent a legal guarantee of provenance,
or modify the license terms.

## External tools and interfaces

Moraine uses separately installed tools and published interfaces. This
source-only preview does not bundle their executables, shared libraries,
firmware, toolchains, or editor products. Each remains governed by its own
license and distribution terms. Consult the exact installed version and
its accompanying notices:

- [Python and its standard library](https://docs.python.org/3/license.html)
  provide the host CLI and test infrastructure.
- [LLVM and Clang](https://llvm.org/LICENSE.txt) provide LLVM IR compilation,
  optional LLVM C-API object emission, and compiler/linker functionality.
  Apple-provided toolchain distributions may have additional terms.
- [GNU Binutils](https://www.gnu.org/software/binutils/) provide the GNU
  assembler, linker and object-copy tools needed for the supported Linux x86
  freestanding build path. They are invoked externally.
- [QEMU](https://www.qemu.org/docs/master/about/license.html) provides the
  optional isolated system emulator for kernel and user-mode demonstrations.
  Firmware used by QEMU, including BIOS implementations supplied separately,
  may have its own license and notices.
- The native hosted examples use the host C toolchain and platform C runtime.
  IDE integration includes Moraine source files for language configuration
  and grammar, not the [Visual Studio Code](https://code.visualstudio.com/)
  product or a third-party editor runtime.

Published programming interfaces and hardware references used in developing
or validating the kernel include LLVM IR, GNU Multiboot v1, the Intel IA-32
architecture manuals, serial hardware documentation, the Linux x86-64
system-call table, and QEMU device behavior. Detailed references appear in
[BOOT.md](BOOT.md) and [KERNEL.md](KERNEL.md). These references are not
assertions that source code from those projects is relicensed under
Apache-2.0.

## Project material and fixtures

The included Moraine compiler/CLI, standard-library modules, example
programs, build and test sources, and small offline package demonstration
form the source preview. The archive and statistics demonstrations use
small synthetic text, empty, and binary test fixtures. The nested
`examples/package-demo/vendor/` directories contain the local demonstration
packages for the offline resolver; they are not a downloaded package
registry or bundled external package manager.

A review of the draft source inventory did not identify bundled third-party
executables, external libraries, firmware, or dependency installations.
This is an inventory finding, not an audited history of every source line.
Before public distribution, confirm the ownership and redistribution rights
of project source, documentation, examples, and any contributions; retain
any attribution or notices required by provenance that is subsequently
identified. Do not reuse company, customer, or other private material.
No unverified personal copyright attribution has been added. No independent NOTICE is currently asserted as complete; before public distribution, review the actual provenance and any required preserved NOTICE text, rather than fabricating attribution. External tools are not included in the SDK.

If future distributions bundle third-party components or their object code,
review their exact licenses, required source availability, exceptions and
notice obligations before release.

The optional Mac-only desktop validation example is locally compiled with Apple Swift and AppKit/CryptoKit platform frameworks. The source SDK contains the example source, not the Apple compiler or platform frameworks. Any separately built local application is a preview artifact and requires its own redistribution and platform review before public release. It uses only neutral project-created vector shapes and synthetic test messages, no user photographs or private media.

## Optional system SQLite (0.88)

SQLite engine is supplied by the host OS, not redistributed in the SDK. The narrow fallback C declarations in stdlib/sqlite_abi.h are derived from the public-domain SQLite C API declarations/constants in the installed Apple SDK sqlite3.h (SQLite 3.39.5); actual Linux system ABI is linked and tested. No third-party engine source or binary is bundled.

## Optional system libcurl (0.90)

std:httpclient links the host-provided libcurl and its TLS backend only when imported; no libcurl/TLS binary, source or generated certificate keys are redistributed. Local synthetic fixtures use existing Python ssl and OpenSSL/LibreSSL command-line tools, in ephemeral private directories. License/notice for host libraries remains with their distribution.

## Optional system Oracle MySQL client (0.92)

std:mysql uses existing host Oracle MySQL 8.x client development ABI via mysql_config/pkg-config; the SDK includes no third-party MySQL headers, server or library binaries and does not install them. Fixture requires user-existing mysqld/mysql and creates only temporary synthetic state. This is a system dependency, not bundled redistribution; review applicable third-party linking/distribution license terms before any public binary release.

## Optional installed SDL2 (0.93)
[SDL2](https://www.libsdl.org/) supplies the optional native window/event/software-rendering backend and is separately installed, not bundled. SDL2 is distributed under the zlib license; review the exact platform library and its dependencies before distributing linked application binaries. `desktop_abi.h` contains a small set of stable public SDL2 C interface declarations/constants for systems with only its runtime; the macOS build uses installed headers and checks the event ABI. No SDL engine source, third-party executable, artwork or user input is bundled.

## Optional system text rendering (0.95)
macOS uses Apple's separately supplied CoreText, CoreGraphics and CoreFoundation system frameworks. Linux uses existing [Pango](https://www.pango.org/), [Cairo](https://www.cairographics.org/), [Fontconfig](https://www.freedesktop.org/wiki/Software/fontconfig/) and GObject shared runtimes with narrow opaque public C interface declarations in desktoptext_abi.h. No engines, third-party font byte data, private font artifacts or external source binaries are bundled. Linux optionally uses explicit installed public system font files (Noto CJK, DejaVu, Liberation, Noto symbol/emoji) and installed system bitmap scaling rules; font selection/availability and licensing vary by system. Consult actual separate licenses/redistribution terms before distributing linked application binaries, never silently bundle fonts.

## Optional existing system zlib (0.97)
The optional SDL own-canvas decoder calls the installed zlib C API for bounded PNG inflation and CRC32. zlib headers/library are supplied separately by the host and are not bundled; zlib uses the zlib license. Review actual linked platform artifacts before redistribution. The neutral role bitmap is generated by project source, no user image or third-party art bundled.

## Optional Vue 3 front-end example

Vue and Vite with their Vue plugin are separately installed npm dependencies,
pinned in the example's lockfile. No third-party package source or compiled
assets are bundled. Review the exact licenses of installed packages and
generated artifacts before distributing a front-end build. The SDK itself
does not require Node.js or npm.

## Optional Visual Studio Code-compatible language extension (0.99.7)

The source extension uses Microsoft's [vscode-languageclient](https://github.com/microsoft/vscode-languageserver-node) 9.0.1, pinned with its transitive runtime dependencies in `editors/vscode/package-lock.json`. Its LSP client/protocol/types/JSON-RPC packages use MIT; semver and minimatch use ISC, and their brace-expansion and balanced-match dependencies use MIT. Exact third-party notices/license files remain included in the locally packaged VSIX. The optional Microsoft `@vscode/vsce` packaging tool and its development dependencies are separately installed and pinned, excluded from runtime packages. The packaging tool’s minimatch dependency is explicitly pinned to 11.0.28 to avoid the reported vulnerable ranges; the runtime client keeps its own compatible 5.x dependency. The source SDK contains no downloaded npm dependency, VSIX, editor executable or Marketplace token.

## 独立 Intel Mac 工具链（0.161.0 开发者预览，独立于源码 SDK）

公开便携包仅适用于 Intel macOS 13+。随包保留 Python 3.12.16（Astral python-build-standalone 20261215）的上游完整 Python 及依赖许可证、构建元数据；Zig 0.13.0 的官方二进制、原样 macOS 目标头与源码、LLVM/Clang/LLD 18.1.7 bootstrap、zlib 1.3.1、zstd 1.5.2 构建及许可文件、APSL 2.0 文本；OpenSSL 3.5.10 LTS 使用校验过的官方源归档静态构建。包内 PROVENANCE.json 列出精确来源、SHA-256、选择的组件和签名变更；[公开来源清单](https://bayon2025.github.io/moraine-lang/portable-intel-provenance.json)。原上游 Zig 程序字节不修改；Python/OpenSSL 工具做 macOS ad-hoc 完整性签名；归档另有发行者 Ed25519 签名，未做 Apple Developer ID 公证。未包含 Apple 专有框架二进制、系统 MySQL、Nginx、Swift 或 SDL。第三方组件保留自己的许可，不被 Moraine Apache-2.0 再许可。
