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
No unverified personal copyright attribution has been added.

If future distributions bundle third-party components or their object code,
review their exact licenses, required source availability, exceptions and
notice obligations before release.
