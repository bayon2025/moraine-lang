"""A pinned HTTPS installer, a per-installation package source and a static site builder."""
import argparse
import html
import http.client
import json
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import zipfile

import moraine_registry as registry
import moraine_release as release
import moraine_sdk as sdk
from moraine_fetch import fetch, origin, MAX_CA
from moraine_release import require, read_file, sha, canonical_json, parse_json

ERRORS = (ValueError, OSError, subprocess.TimeoutExpired, http.client.HTTPException)
REPO = "moraine"


def site_address(config):
    # Only the official, fixed GitHub Pages channel has a known fallback.
    # Other publishers and manual registry URLs always use strict public DNS.
    if config["url"] == "https://bayon2025.github.io/moraine-lang" and not config["loopback"]:
        return "185.199.108.153"
    return None


def channel(root):
    folder = sdk.directory(sdk.root_path(root) / "channel")
    config = parse_json(read_file(folder, "source.json", 8192))
    state = sdk.read_state(folder.parent)
    require(isinstance(config, dict) and set(config) == {"url", "sdk", "registry", "loopback"}
            and type(config["loopback"]) is bool and state and state["format"] == 1
            and config["sdk"] == state["fingerprint"], "invalid installation channel")
    trust, _ = registry.trust_file(folder / "trust.json")
    require(trust["repo"] == REPO and trust["fingerprint"] == config["registry"],
            "unexpected package signing key or repository")
    return folder, config


def refresh(folder, config):
    ca = folder / "ca.pem" if config["loopback"] else None
    try:
        return fetch(config["url"] + "/registry", folder / "trust.json", folder / "cache",
                     ca, config["loopback"], public_fallback=site_address(config))
    except http.client.HTTPException as exc:
        raise ValueError("malformed registry response") from exc


def prepare(root, config, keys, ca):
    """Called under the installation lock after SDK verification, before activation."""
    folder = root / "channel"
    if os.path.lexists(folder):
        sdk.directory(folder)
        require(read_file(folder, "source.json", 8192) == canonical_json(config),
                "refusing to replace a pinned channel; use a separate root")
        trust, _ = registry.trust_file(folder / "trust.json")
        require(trust["repo"] == REPO and trust["fingerprint"] == config["registry"],
                "package signing key differs from the installed channel")
        refresh(folder, config)
        return
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "channel"
        stage.mkdir(mode=0o700)
        (stage / "source.json").write_bytes(canonical_json(config))
        (stage / "sdk.pem").write_bytes(keys["sdk"])
        if ca:
            (stage / "ca.pem").write_bytes(read_file(ca.parent, ca.name, MAX_CA))
        public = Path(tmp) / "registry.pem"
        public.write_bytes(keys["registry"])
        registry.create_trust(REPO, public, config["registry"], stage / "trust.json")
        refresh(stage, config)
        os.rename(stage, folder)


def bootstrap():
    parser = argparse.ArgumentParser(description="Install the pinned Moraine preview and signed packages")
    parser.add_argument("--root", type=Path, default=sdk.default_root())
    parser.add_argument("--allow-loopback", action="store_true", help="local test builds only")
    parser.add_argument("--ca-file", type=Path)
    args = parser.parse_args()
    try:
        with zipfile.ZipFile(sys.argv[0]) as bundle:
            config = parse_json(bundle.read("channel.json"))
            keys = {k: bundle.read(k + ".pem") for k in ("sdk", "registry")}
        version = config.pop("version")
        require(args.allow_loopback == config["loopback"] == bool(args.ca_file),
                "only a test site accepts and requires --allow-loopback with --ca-file")
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp) / "sdk.pem"
            public.write_bytes(keys["sdk"])
            sdk.install(args.root, config["url"] + "/sdk", public, config["sdk"], version,
                        args.ca_file, args.allow_loopback, upgrade=True, public_fallback=site_address(config),
                        prepare_channel=lambda root: prepare(root, config, keys, args.ca_file))
        print("Signed packages ready. Run moraine search or moraine registry sync.")
        return 0
    except ERRORS as exc:
        print("Moraine install:", exc, file=sys.stderr)
        return 1


def upgrade(root, version, preview):
    folder, config = channel(root)
    sdk.install(root, config["url"] + "/sdk", folder / "sdk.pem", config["sdk"], version,
                folder / "ca.pem" if config["loopback"] else None, config["loopback"],
                upgrade=True, preview=preview, public_fallback=site_address(config))


def sync():
    folder, config = channel(sdk.default_root())
    return refresh(folder, config)


def defaults(args):
    """Never change the source of local archives, explicit caches or source-checkout projects."""
    explicit = args.cache or args.trust or (args.action == "add" and
               (args.dependency or args.package.endswith(".morpkg")))
    require(not (explicit and (args.online or args.bundled)), "select a single package source")
    if explicit or args.bundled:
        return
    root = sdk.default_root()
    if not (Path(__file__).resolve().parent.parent == root / "versions"
            and os.path.lexists(root / "channel")):
        require(not args.online, "no online installation channel; use the site installer")
        return
    folder, config = channel(root)
    if args.online:
        refresh(folder, config)
    args.cache, args.trust = folder / "cache", folder / "trust.json"


def make_installer(site, config, keys, files):
    parts = {name: files[name] for name in (*release.SDK_MODULES, "moraine_capabilities.py", "moraine_sdk.py", "moraine_online.py")}
    parts.update({k + ".pem": data for k, data in keys.items()})
    parts["channel.json"] = canonical_json(config)
    parts["__main__.py"] = b"from moraine_online import bootstrap\nraise SystemExit(bootstrap())\n"
    installer = site / "install.pyz"
    with zipfile.ZipFile(installer, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, data in sorted(parts.items()):
            bundle.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    checksum = sha(installer.read_bytes())
    (site / "install.pyz.sha256").write_text(checksum + "  install.pyz\n")
    return checksum


def install_command(url, checksum, loopback=False):
    flags = ' --allow-loopback --ca-file "${CURL_CA_BUNDLE:?absolute test CA path required}"' if loopback else ''

    return f"""(
  for tool in curl python3 clang openssl; do
    command -v "$tool" >/dev/null || {{ echo "Moraine: missing $tool" >&2; exit 1; }}
  done
  python3 -I -S -c 'import sys; sys.exit(sys.version_info[:2] not in ((3,11),(3,12)))' ||
    {{ echo "Moraine: Python 3.11 or 3.12 required" >&2; exit 1; }}
  d=$(mktemp -d) || exit 1
  trap 'rm -rf "$d"' EXIT
  cd "$d" || exit 1
  curl -q -fsS --proto '=https' --max-time 90 {shlex.quote(url + '/install.pyz')} -o install.pyz &&
  python3 -I -S -c 'import hashlib,sys; sys.exit(hashlib.sha256(open("install.pyz","rb").read()).hexdigest() != "{checksum}")' ||
    {{ echo "Moraine: download or SHA-256 verification failed" >&2; exit 1; }}
  python3 -E -s -S -B -X pycache_prefix=/dev/null install.pyz{flags}
)"""


def editor_link(site, path, version, key):
    if not path:
        return ""
    name = f"moraine-language-{version}.vsix"
    dest = site / name
    data = read_file(path.parent, path.name, release.MAX_GZIP)
    dest.write_bytes(data)
    with zipfile.ZipFile(dest) as package:
        meta = package.getinfo("extension/package.json")
        require(meta.file_size <= release.MAX_FILE, "oversized VSIX manifest")
        info = parse_json(package.read(meta))
        require(info["version"] == version and info["name"] == "moraine-language"
                and info["publisher"] == "moraine-local", "unexpected VSIX identity")
    (site / (name + ".sha256")).write_text(sha(data) + "  " + name + "\n")
    signature = registry.openssl("pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", dest)
    registry.verify_signature(data, signature, registry.public_der(key, private=True))
    (site / (name + ".sig")).write_bytes(signature)
    return (f'<p><a href="{name}" download>下载 VS Code 扩展</a> · '
            f'<a href="{name}.sha256">SHA-256</a> · <a href="{name}.sig" download>签名</a></p>')


def web_manual(source, version):
    """Render the tutorial's small Markdown subset without a build dependency."""
    def inline(line):
        def link(match):
            label, path = match.groups()
            if path == "https://bayon2025.github.io/moraine-lang/":
                path = "index.html"
            else:
                require(re.fullmatch(r"[\w./#-]+", path), "unexpected tutorial link")
                path = "https://github.com/bayon2025/moraine-lang/blob/main/" + path
            return f'<a href="{path}">{label}</a>'
        line = re.sub(r"\[([^]]+)\]\(([^)]+)\)", link, html.escape(line))
        line = re.sub(r"`([^`]+)`", r"<code>\1</code>", line)
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)

    toc, body = [], []
    table = False
    lines = iter(source.splitlines())
    for line in lines:
        if table and not line.startswith("|"):
            body.append("</table></div>")
            table = False
        if not line or line.startswith("<!--"):
            continue
        if line.startswith("```"):
            code = []
            for row in lines:
                if row == "```":
                    break
                code.append(row)
            else:
                raise ValueError("unclosed tutorial code block")
            body.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
        elif line.startswith("|"):
            if line.startswith("|---"):
                continue
            cell = "td" if table else "th"
            if not table:
                body.append('<div class="scroll"><table>')
                table = True
            body.append("<tr>" + "".join(f"<{cell}>{inline(v.strip())}</{cell}>"
                        for v in line.strip("|").split("|")) + "</tr>")
        elif line.startswith("## "):
            anchor = f"ch{len(toc)+1}"
            title = inline(line[3:])
            toc.append(f'<a href="#{anchor}">{title}</a>')
            body.append(f'<h2 id="{anchor}">{title}</h2>')
        elif line.startswith("### "):
            body.append("<h3>" + inline(line[4:]) + "</h3>")
        elif line.startswith("# "):
            body.append("<h1>" + inline(line[2:]) + "</h1>")
        else:
            body.append("<p>" + inline(line) + "</p>")
    return ('<main class="book"><aside><b>Web · v' + html.escape(version) + '</b>' +
            "".join(toc) + "</aside><article>" + "\n".join(body) + "</article></main>")


def landing(site, config, checksum, index, platforms, files, vsix):
    # Keep the invocation last so a truncated function body cannot run.
    body = install_command(config["url"], checksum, config["loopback"])
    script = "#!/bin/sh\nmoraine_install() " + body + "\nmoraine_install\n"
    (site / "install.sh").write_text(script, encoding="utf-8")
    script_url = shlex.quote(config["url"] + "/install.sh")
    activate = ' && export PATH="$HOME/.local/share/moraine/sdk/current:$PATH"'
    values = dict(VERSION=config["version"], URL=config["url"], SHA256=checksum,
                  SDK_FP=config["sdk"], REGISTRY_FP=config["registry"],
                  COMMAND=f"(set -o pipefail && curl -qfsS {script_url} | sh)" + activate,
                  VERIFIED=body + activate,
                  PLATFORMS=", ".join(sorted(set(platforms))),
                  EXPIRES=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(index["expires"])))
    page = files["tools/site.html"].decode().replace("{{VSIX}}", vsix)
    for key, value in values.items():
        page = page.replace("{{" + key + "}}", html.escape(value))
    items = "".join("<li><code>" + html.escape(p["name"]) + "</code><span>" +
                    html.escape(p["version"]) + "</span></li>" for p in index["packages"])
    (site / "index.html").write_text(page.replace("{{PACKAGES}}", items), encoding="utf-8")
    manual = web_manual(files["BACKEND-TUTORIAL.md"].decode(), config["version"])
    (site / "web.html").write_text(page.split("<main>")[0].replace("<title>安装 Moraine", "<title>Web 开发手册 · Moraine")
        .replace('href="#', 'href="index.html#').replace('href="web.html"', 'href="index.html"')
        .replace('>Web 手册</a>', '>安装 SDK</a>') + manual + page[page.index("<footer>"):], encoding="utf-8")
    (site / ".nojekyll").touch()


def build_site(args):
    from tools.quickstart import PACKAGES, export
    url = args.url.rstrip("/")
    origin(url, args.allow_loopback, True if args.allow_loopback else None)
    output = args.output.absolute()
    require(not os.path.lexists(output), "site destination must be new")
    require((args.sequence == 1) == (args.previous is None),
            "use sequence 1 for a new site, otherwise provide --previous SITE")
    keys = {"sdk": args.sdk_key, "registry": args.registry_key}
    config = {k: sha(registry.public_der(path, private=True)) for k, path in keys.items()}
    require(config["sdk"] != config["registry"], "use separate SDK and registry keys")
    public = {k: registry.openssl("pkey", "-in", path, "-pubout") for k, path in keys.items()}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        site = work / "site"
        site.mkdir()
        archive = work / "sdk.tar.gz"
        release.build_release(archive)
        summary, files = release.verified_payload(archive.read_bytes())
        config.update(version=summary["version"], url=url, loopback=args.allow_loopback)
        sdk.sign_index([archive], args.platform, args.sequence, args.expires,
                       args.sdk_key, site / "sdk", split_zh=True)
        if args.previous:
            raw = read_file(args.previous / "sdk", sdk.INDEX, sdk.MAX_INDEX)
            registry.verify_signature(raw, read_file(args.previous / "sdk", sdk.SIGNATURE, 64),
                                      registry.public_der(args.sdk_key, private=True))
            old = sdk.index_shape(parse_json(raw))
            require(old["sequence"] < args.sequence, "SDK sequence must advance")
            new = parse_json((site / "sdk" / sdk.INDEX).read_bytes())["releases"][0]
            for entry in old["releases"]:
                sdk.check_upgrade(entry["version"], config["version"])
                require(entry["version"] != config["version"] or entry["sha256"] == new["sha256"],
                        "refusing to replace SDK bytes for an existing version")
        trust = work / "trust.json"
        key = work / "registry.pem"
        key.write_bytes(public["registry"])
        registry.create_trust(REPO, key, config["registry"], trust)
        packages = work / "packages"
        packages.mkdir()
        for name in sorted(PACKAGES):
            export(name, packages, work)
        registry.publish(REPO, args.sequence, args.expires, args.registry_key,
                         [*sorted(packages.glob("*.morpkg")), *args.package],
                         site / "registry", trust, args.previous / "registry" if args.previous else None)
        index = parse_json((site / "registry" / registry.INDEX).read_bytes())
        checksum = make_installer(site, config, public, files)
        link = editor_link(site, args.vsix, config["version"], args.sdk_key)
        landing(site, config, checksum, index, args.platform, files, link)
        for k, data in public.items():
            (site / (k + ".pem")).write_bytes(data)
        output.mkdir()
        os.replace(site, output)
    return dict(config, installer_sha256=checksum, packages=len(index["packages"]))


def publish_site(argv):
    parser = argparse.ArgumentParser(prog="moraine release site", description="Build a signed static HTTPS site locally")
    parser.add_argument("--url", required=True)
    parser.add_argument("--sdk-key", type=Path, required=True)
    parser.add_argument("--registry-key", type=Path, required=True)
    parser.add_argument("--platform", choices=sorted(sdk.PLATFORMS), action="append", required=True)
    parser.add_argument("--sequence", type=int, required=True)
    parser.add_argument("--expires", type=int, required=True, help="Unix seconds, within 90 days")
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--vsix", type=Path, help="include and sign a matching VS Code extension")
    parser.add_argument("--package", type=Path, action="append", default=[], help="additional reviewed .morpkg")
    parser.add_argument("--allow-loopback", action="store_true", help="only for local HTTPS tests")
    parser.add_argument("-o", "--output", type=Path, required=True)
    try:
        print(json.dumps(build_site(parser.parse_args(argv)), sort_keys=True))
        return 0
    except (*ERRORS, zipfile.BadZipFile, KeyError, subprocess.CalledProcessError) as exc:
        print("moraine release site:", exc, file=sys.stderr)
        return 1
