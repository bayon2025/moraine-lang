#!/usr/bin/env python3
"""Build a fresh, locally ad-hoc signed Mac AppKit example. No installation/network."""
import argparse
import hashlib
import pathlib
import platform
import plistlib
import shutil
import subprocess
import tempfile

HERE=pathlib.Path(__file__).resolve().parent
SDK=HERE.parents[1]
SOURCE=SDK/"examples/chinese/pet-state.zh"

def run(*args):
    subprocess.run([str(a) for a in args],check=True,timeout=90)

def build(output, source=SOURCE):
    if platform.system()!="Darwin":
        raise ValueError("The AppKit window is Mac-only; Linux may run pet-state.zh")
    output=output.absolute()
    if output.suffix!=".app" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new .app path; existing output is never replaced")
    if not output.parent.is_dir():
        raise ValueError("Output parent must already exist")
    with tempfile.TemporaryDirectory(prefix=".moraine-pet-",dir=output.parent) as tmp:
        work=pathlib.Path(tmp)
        app=work/output.name
        contents=app/"Contents";mac=contents/"MacOS";resources=contents/"Resources"
        mac.mkdir(parents=True);resources.mkdir()
        mor=work/"pet-state.mor"
        with mor.open("xb") as f:
            subprocess.run([str(SDK/"moraine"),"zh","transpile",str(source)],stdout=f,check=True,timeout=45)
        engine=resources/"PetEngine"
        run(SDK/"moraine","build",mor,"-o",engine)
        # Sign the engine first because signing may change its bytes. Compile the
        # host with the resulting digest and seal the bundle without re-signing it.
        run("codesign","--force","--sign","-","--timestamp=none",engine)
        final_digest=hashlib.sha256(engine.read_bytes()).hexdigest()
        generated=work/"EngineDigest.swift";generated.write_text(f'let expectedEngineSHA256 = "{final_digest}"\n')
        shutil.copyfile(source,resources/"pet-state.zh")
        shutil.copyfile(mor,resources/"pet-state.mor")
        run("xcrun","swiftc","-O","-framework","AppKit",HERE/"PetWindow.swift",generated,"-o",mac/"MorainePet")
        plist={"CFBundleName":"Moraine Pet","CFBundleDisplayName":"Moraine 桌宠实验","CFBundleIdentifier":"org.moraine.preview.pet","CFBundleVersion":"70","CFBundleShortVersionString":"0.70","CFBundleExecutable":"MorainePet","CFBundlePackageType":"APPL","LSMinimumSystemVersion":"13.0","NSHighResolutionCapable":True}
        (contents/"Info.plist").write_bytes(plistlib.dumps(plist))
        run("codesign","--force","--sign","-","--timestamp=none",app)
        run("codesign","--verify","--deep","--strict",app)
        if hashlib.sha256(engine.read_bytes()).hexdigest()!=final_digest:
            raise ValueError("Engine changed after sealing")
        if output.exists() or output.is_symlink():
            raise ValueError("Output appeared during build; refusing replacement")
        # Darwin renamex_np with RENAME_EXCL is atomic and never replaces output.
        import ctypes
        libc=ctypes.CDLL(None,use_errno=True)
        rename=libc.renamex_np;rename.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint];rename.restype=ctypes.c_int
        import os
        if rename(os.fsencode(app),os.fsencode(output),4)!=0:
            raise OSError(ctypes.get_errno(),"exclusive output publish failed")
    print(output)
    print("engine-sha256="+final_digest)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--out",required=True,type=pathlib.Path)
    try:build(p.parse_args().out)
    except (ValueError,OSError,subprocess.SubprocessError) as e:p.exit(1,str(e)+"\n")
