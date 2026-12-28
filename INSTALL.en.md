# Install Moraine 0.100.0 (source SDK preview)

[GitHub source installation, extension export and project quickstart / GitHub 安装与实用开发](GETTING-STARTED.md)


Moraine is an Apache-2.0 public source preview; anonymous HTTPS clone of the repository has been verified. It is not yet a stable release. This source SDK requires a separately
installed Python and native toolchain. See [verified platforms](VALIDATION.md).
Use Python 3.11 or 3.12; the tested combinations are Intel macOS with Apple
Clang, and x86-64 Linux with the configured LLVM C library and GNU C tools.
QEMU and OpenSSL are optional for the kernel and signed registry examples,
respectively. The SDK does not bundle a compiler or global installer, and signed
SDK updates are not yet available. An optional local VSIX extension is documented
in [Editor integration](editors/README.md); Marketplace publication is not claimed.

1. Obtain the archive and its expected SHA-256 independently from a trusted
   distributor. Match the digest before extraction. The archive manifest is
   integrity evidence, not a signature or proof of publisher identity.
2. Extract into a new private directory. Example commands (replace the path):

```sh
ARCHIVE=/absolute/path/moraine-0.100.0-sdk.tar.gz
shasum -a 256 "$ARCHIVE"       # on Linux: sha256sum "$ARCHIVE"
# Stop unless the digest matches the independently trusted value.
install_dir="$(mktemp -d)"
tar -xzf "$ARCHIVE" -C "$install_dir"
SDK="$install_dir/moraine-0.100.0"
"$SDK/moraine" --version
"$SDK/moraine" doctor
```

An existing trusted *same-version* SDK can also run
`moraine release verify ARCHIVE --sha256 EXPECTED_DIGEST` before extracting.
Do not run an untrusted SDK to verify itself. If doctor reports missing tools,
prepare them using trusted vendor instructions; Moraine doesn't install them.
Linux LLVM C API fallback requires an explicit path to your trusted installed
LLVM shared library via `MORAINE_LLVM_LIBRARY`.

3. Start a new project separate from the SDK:

```sh
work="$(mktemp -d)"
"$SDK/moraine" project init --template starter --project "$work/hello"
cd "$work/hello"
"$SDK/moraine" project lock
"$SDK/moraine" project run --locked
"$SDK/moraine" project test --locked
```

Expect `Moraine SDK ready` and a passing starter test. Edit main.mor, run
project check, review changes and explicitly re-lock before locked execution.
No Rust, Node, AI token, or network is needed for the starter. Relative input arguments use the caller working directory; --project selects the build root, not the process working directory. Enter the project directory first. A doctor status of present_unverified means strict diagnostic trust checks prevented execution, not proof of compiler failure. Run the starter only after independently trusting your installed tools.

Optional Chinese syntax: copy examples/chinese/hello.zh to the separate work
directory and run `"$SDK/moraine" zh run "$work/hello.zh"`. It is a constrained,
deterministic frontend, not arbitrary natural language or an AI assistant.
See [中文安装](INSTALL.md), [language specification](SPEC.md) and [IDE](IDE.md).

To update, repeat verification/extraction in a new directory and explicitly
choose the new SDK in your editor. Keep existing SDKs for projects pinned to
them. To uninstall, stop its LSP and remove only its extracted directory, not
your projects or locks.
