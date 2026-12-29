#!/usr/bin/env python3
"""Strict Linux acceptance gate; never installs dependencies or skips selected tests."""
import argparse
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"tests"))

CORE=("test_release","test_capabilities","test_net","test_lsp","test_zh",
      "test_sdk_online.SignedSDKTests.test_normal_runtime_no_sdk_bytecode_cache")
PROXY=("test_deploy.ProxyContractTests",)
DATABASE=("test_mysql","test_admin","test_deploy.DeploymentTests",
          "test_sdk_online.SignedSDKTests.test_first_backend_from_online_install","test_backend_labs")


def require(condition,message):
    if not condition:
        raise RuntimeError(message)


def probe(tool,*args):
    binary=shutil.which(tool)
    require(binary is not None,f"required tool not found: {tool}")
    result=subprocess.run([binary,*args],capture_output=True,text=True,timeout=15)
    require(result.returncode==0,f"required tool failed: {tool}")
    text=(result.stdout+"\n"+result.stderr).strip().splitlines()
    print(f"{tool}: {text[0] if text else 'available'}",flush=True)
    return result.stdout.strip()


def mysql_toolchain():
    version=probe("mysql_config","--version")
    require(re.fullmatch(r"8\.\d+\.\d+",version) is not None,
            "Oracle MySQL 8.x client development ABI required (MariaDB is not accepted)")


def mysql_local():
    mysql_toolchain()
    probe("mysqld","--no-defaults","--version")
    probe("openssl","version")
    from test_mysql import fixture
    require(fixture.installed(),"Oracle MySQL 8 server/client tools not available")
    require(os.geteuid()!=0,"run the disposable MySQL fixture as an unprivileged user")
    try:
        with tempfile.TemporaryDirectory(prefix="mor-linux-probe-",dir="/tmp") as folder:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
                sock.bind(str(Path(folder)/"probe.sock"));sock.listen(1)
    except OSError as exc:
        raise RuntimeError(f"strict deployment gate requires private AF_UNIX sockets: {exc}") from None


def tls_toolchain():
    probe("nginx","-V");probe("openssl","version")


def run_suite(names,label):
    suite=unittest.defaultTestLoader.loadTestsFromNames(names)
    require(suite.countTestCases()>0,f"{label}: no tests discovered")
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    require(result.wasSuccessful() and not result.skipped,
            f"{label}: {len(result.failures)} failures, {len(result.errors)} errors, {len(result.skipped)} skips")
    print(f"{label}: {result.testsRun} tests passed, zero skips",flush=True)


def abi_build():
    from moraine_web import build
    mysql_toolchain()
    with tempfile.TemporaryDirectory(prefix="mor-linux-abi-") as folder:
        binary=build(Path(folder).resolve(),"zh-admin","admin")
        require(binary.is_file(),"locked zh-admin binary not generated")
        result=subprocess.run([binary],capture_output=True,timeout=10)
        require(result.returncode==1 and not result.stderr,
                "native admin binary did not load the Oracle runtime normally")
    print("Oracle MySQL ABI: locked native admin compiled, linked and loaded; no database connection claimed",flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope",choices=("full","core","proxy","mysql-abi"),default="full",
        help="full requires every real dependency and test; narrower scopes explicitly do not certify deployment")
    args=parser.parse_args(argv)
    try:
        require(sys.platform.startswith("linux"),"this acceptance gate is for actual Linux hosts")
        print(f"Linux target: {platform.machine()} / Python {platform.python_version()} / {args.scope}",flush=True)
        # Preflight all required dependencies before running selected tests.
        if args.scope in ("full","proxy"):tls_toolchain()
        if args.scope=="full":mysql_local()
        if args.scope in ("full","core","proxy","mysql-abi"):
            probe(os.environ.get("CC","cc"),"--version")
            if os.environ.get("MORAINE_LLVM_LIBRARY"):
                require(Path(os.environ["MORAINE_LLVM_LIBRARY"]).is_file(),"configured LLVM library missing")
            else:probe("clang","--version")
        if args.scope in ("full","core"):run_suite(CORE,"Core/SDK/LSP/native worker")
        if args.scope in ("full","proxy"):run_suite(PROXY,"Native HTTPS proxy")
        if args.scope in ("full","mysql-abi"):abi_build()
        if args.scope=="full":run_suite(DATABASE,"Real Oracle MySQL and HTTPS deployment")
        print("FULL DEPLOYMENT GATE PASSED" if args.scope=="full" else
              f"{args.scope.upper()} SCOPE PASSED — full deployment not certified",flush=True)
        return 0
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
        print(f"Linux acceptance failed: {exc}",file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
