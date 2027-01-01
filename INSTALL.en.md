# Install Moraine 0.198.0 (source SDK preview)

The online installer reuses HTTPS connections within a download phase. It retries a timed-out file once on a fresh connection. The socket timeout is 12 seconds. The official SDK and registry each have a 180-second deadline. Other sources have 60 seconds per phase, including retries. Certificate, signature and digest failures stop installation.

[GitHub source installation, extension export and project quickstart / GitHub 安装与实用开发](GETTING-STARTED.md)


Moraine is an Apache-2.0 public source preview; anonymous HTTPS clone of the repository has been verified. It is not yet a stable release. This source SDK requires a separately
installed Python and native toolchain. See [verified platforms](VALIDATION.md).
Use Python 3.11 or 3.12; on supported Unix hosts the official `moraine` launcher and its SDK child interpreters ignore Python-specific environment paths, skip site initialization, and neither read SDK bytecode caches nor create bytecode. The interpreter itself, OS and toolchain must still be trusted.  the tested combinations are Intel macOS with Apple
Clang, and x86-64 Linux with the configured LLVM C library and GNU C tools.
QEMU and OpenSSL are optional for the kernel and signed registry examples,
respectively. The SDK does not bundle the native compiler or a system-level installer, and signed
SDK updates are available through the pinned channel. See the [user and publisher manual](USER-MANUAL.md). An optional local VSIX extension is documented
in [Editor integration](editors/README.md); Marketplace publication is not claimed.

For a clean machine, see the [GitHub Pages installer](https://bayon2025.github.io/moraine-lang/) and [checksum-pinned command](INSTALL.md#网络安装). Use curl, Python 3.11/3.12, Clang and OpenSSL 3. The [Intel Mac portable developer preview](https://bayon2025.github.io/moraine-lang/portable.html) is now public for macOS 13+ and bundles Python, the compiler and OpenSSL. The new Intel installer also configures a stable zsh PATH in ~/.zprofile and ~/.zshrc; a fresh terminal can run moraine --version. It reuses an existing portable SDK without downloading it again. For Bash, the current shell receives PATH and persistent configuration is optional. Other platforms still use the source SDK. The CLI uses a publisher signature but is not Apple-notarized. Run `moraine registry sync` to refresh signed packages or `moraine upgrade --online --dry-run` to preview a signed update.

From the 0.197.0 or earlier network preview, rerun the [online installer](https://bayon2025.github.io/moraine-lang/) to use the updated download policy. Run `moraine versions --verify`, then `moraine doctor --web`. The new `moraine web office-demo` uses Oracle MySQL 8 and Nginx. See the [Web handbook](https://bayon2025.github.io/moraine-lang/web.html#ch10).

For an upgrade from 0.129.0 or older, use the independently verified new installer; older SDK managers do not allow the newly added deployment/validation/tutorial files. The 0.127.0 SDK added two backend lab examples and their acceptance tests; 0.128.0 added a sustained-load tool; 0.130.0 adds the online installer, tests and site template. Update the verified installer. For managed versions, verify the installer first, then run
`python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.198.0-install.pyz --managed` and use its printed PATH.
Run `moraine versions --verify --json` to check all local receipts. Add `--dry-run` to an upgrade command to verify the archive without installing it. Use `moraine rollback` to select the highest installed version below the current one.
Run `moraine versions` to list installations, `moraine upgrade --archive "$ARCHIVE" --sha256 "$SHA256"`
with a trusted local SDK tarball and an independently verified checksum.
After rolling back to 0.195.0, the old manager rejects the newer manifest. If 0.198.0 is still installed, run
`"$HOME/.local/share/moraine/sdk/versions/0.198.0/moraine" use 0.198.0` for a default signed installation, then `moraine versions --verify`. Substitute your managed root for `$HOME/.local/share/moraine/sdk` for offline or custom installations. Preview removal of an inactive version with
`moraine uninstall VERSION --dry-run`. Omit `--dry-run` to remove that version.
Offline installs default to `~/.local/share/moraine/offline`. Signed updates use
a separate root. Manual updates outside the online channel require an explicit URL, version, public key and fingerprint.
Use `--root DIR` to manage a different installation.

For the optional single-file installer, verify the trusted distributor's SHA-256 before executing the file.
Run `python3 -E -s -S -B -X pycache_prefix=/dev/null moraine-0.198.0-install.pyz` and use the printed PATH export in your shell.
The installer verifies the bundled SDK archive and runs a native Chinese sample before publishing into a new
directory (override with `--prefix`). From outside that directory, run `moraine new hello --zh`,
then `cd hello` and `moraine run`. After editing main.zh, use `moraine run --prepare` to refresh the locked entry.
Omit `--zh` for a native project. The following steps cover the alternative tar archive.

1. Obtain the archive and its expected SHA-256 independently from a trusted
   distributor. Match the digest before extraction. The archive manifest is
   integrity evidence, not a signature or proof of publisher identity.
2. Extract into a new private directory. Example commands (replace the path):

```sh
ARCHIVE=/absolute/path/moraine-0.198.0-sdk.tar.gz
shasum -a 256 "$ARCHIVE"       # on Linux: sha256sum "$ARCHIVE"
# Stop unless the digest matches the independently trusted value.
install_dir="$(mktemp -d)"
tar -xzf "$ARCHIVE" -C "$install_dir"
SDK="$install_dir/moraine-0.198.0"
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

For offline updates, repeat verification/extraction in a new directory and explicitly
choose the new SDK in your editor. Keep existing SDKs for projects pinned to
them. To uninstall, stop its LSP and remove only its extracted directory, not
your projects or locks.


## Generate a random admin login credential

Web 0.14.0 accepts a named account with a SHA-256 token verifier. For each account, explicitly run:

```sh
moraine web account-token --id 1 --role admin
moraine web account-token --id 2 --role reader
```

Copy the returned `account` object into the private JSON configuration's `accounts` array. Store the separately returned `login_token` securely; the command generates a new 256-bit random token on each invocation and displays it only as that invocation's output. Do not put the raw token in the configuration, repository, URL, logs or screenshots. Keep the configuration and TLS key private. Send the original login token (not the verifier) in the HTTPS Authorization Bearer header to POST /auth/login, then use the temporary session token for business requests. Session verification stores only digests in the current admin session table.

Existing named `token` and legacy top-level two-role configurations remain compatible for migration, but plaintext login credentials are not recommended for deployment. Replace individual named accounts with fresh descriptors and restart (which invalidates all existing sessions). Duplicate identities or credentials, verifier-as-token aliases, mixed top-level/named credentials, and two credential fields in a single account are rejected. This is for generated high-entropy service tokens, **not human passwords**: SHA-256 is not a password KDF, and the example does not provide public-facing login abuse protection, distributed sessions, complete identity management or production certification. See the [API and deployment guide](examples/web/README.md#生成摘要型登录凭据).
