"""Opt-in LLVM C API backend for building Moraine IR without a Clang CLI."""
from __future__ import annotations

import ctypes as c
import os
import tempfile
from pathlib import Path


class LLVMError(RuntimeError):
    """A requested LLVM backend operation failed."""


def emit_object(
    library: str, source: Path, output: Path, triple: str, pic: bool = False, debug: bool = False
) -> None:
    """Parse and verify LLVM IR, then emit a native object at the requested triple.

    The caller selects an explicit libLLVM path and the linker. LLVM 15+ opaque
    pointer IR is expected; supported architectures are x86 and AArch64 when
    the selected library exports their initializers.
    """
    libpath = Path(library)
    if not libpath.is_absolute() or not libpath.is_file():
        raise LLVMError("MORAINE_LLVM_LIBRARY must be the absolute path to an existing libLLVM")
    source = Path(source).resolve()
    output = Path(output).resolve()
    if source == output:
        raise LLVMError("LLVM object output must differ from its input")
    arch = triple.split("-", 1)[0].lower()
    if arch in {"x86_64", "amd64", "i386", "i486", "i586", "i686", "x86"}:
        backend = "X86"
    elif arch in {"aarch64", "aarch64_be", "arm64"}:
        backend = "AArch64"
    else:
        raise LLVMError(f"Unsupported LLVM C API target architecture: {arch}")

    ptr, char, integer = c.c_void_p, c.c_char_p, c.c_int
    pp = c.POINTER(ptr)
    try:
        llvm = c.CDLL(str(libpath))
    except OSError as exc:
        raise LLVMError(f"Cannot load libLLVM: {exc}") from exc

    def bind(name, result, *args):
        try:
            fn = getattr(llvm, name)
        except AttributeError as exc:
            raise LLVMError(f"libLLVM does not export {name}") from exc
        fn.restype = result
        fn.argtypes = list(args)
        return fn

    dispose_message = bind("LLVMDisposeMessage", None, ptr)

    def checked(status, message, operation):
        try:
            if status:
                detail = c.string_at(message).decode("utf-8", "replace") if message.value else "unknown error"
                raise LLVMError(f"{operation}: {detail.strip()}")
        finally:
            if message.value:
                dispose_message(message)

    for part in ("TargetInfo", "Target", "TargetMC", "AsmPrinter"):
        bind(f"LLVMInitialize{backend}{part}", None)()

    # Bind lifecycle functions first, so a missing symbol cannot leak objects.
    context_create = bind("LLVMContextCreate", ptr)
    context_dispose = bind("LLVMContextDispose", None, ptr)
    module_dispose = bind("LLVMDisposeModule", None, ptr)
    machine_dispose = bind("LLVMDisposeTargetMachine", None, ptr)
    data_dispose = bind("LLVMDisposeTargetData", None, ptr)
    buffer_create = bind("LLVMCreateMemoryBufferWithContentsOfFile", integer, char, pp, pp)
    parse = bind("LLVMParseIRInContext", integer, ptr, ptr, pp, pp)
    verify = bind("LLVMVerifyModule", integer, ptr, integer, pp)
    target_for = bind("LLVMGetTargetFromTriple", integer, char, pp, pp)
    machine_create = bind("LLVMCreateTargetMachine", ptr, ptr, char, char, char, integer, integer, integer)
    data_create = bind("LLVMCreateTargetDataLayout", ptr, ptr)
    data_string = bind("LLVMCopyStringRepOfTargetData", ptr, ptr)
    set_target = bind("LLVMSetTarget", None, ptr, char)
    set_layout = bind("LLVMSetDataLayout", None, ptr, char)
    emit = bind("LLVMTargetMachineEmitToFile", integer, ptr, ptr, char, integer, pp)

    ctx = context_create()
    if not ctx:
        raise LLVMError("Could not create LLVM context")
    mod = ptr()
    machine = layout = layout_string = None
    temporary = None
    try:
        buffer, err = ptr(), ptr()
        checked(buffer_create(os.fsencode(source), c.byref(buffer), c.byref(err)), err, "Read IR")
        err = ptr()
        # LLVMParseIRInContext consumes the memory buffer on both outcomes.
        checked(parse(ctx, buffer, c.byref(mod), c.byref(err)), err, "Parse IR")
        err = ptr()
        # LLVMReturnStatusAction=2: report invalid IR rather than aborting.
        checked(verify(mod, 2, c.byref(err)), err, "Verify IR")
        target, err = ptr(), ptr()
        triple_bytes = triple.encode("ascii")
        checked(target_for(triple_bytes, c.byref(target), c.byref(err)), err, "Choose target")
        # LLVMCodeGenLevelDefault=2, LLVMRelocPIC=2, LLVMRelocDefault=0,
        # LLVMCodeModelDefault=0.
        machine = machine_create(target, triple_bytes, b"generic", b"", 0 if debug else 2, 2 if pic else 0, 0)
        if not machine:
            raise LLVMError(f"Could not create LLVM target machine for {triple}")
        layout = data_create(machine)
        if not layout:
            raise LLVMError("Could not obtain LLVM target data layout")
        layout_string = data_string(layout)
        if not layout_string:
            raise LLVMError("Could not serialize LLVM target data layout")
        set_target(mod, triple_bytes)
        set_layout(mod, c.string_at(layout_string))
        # Only replace the output after a successful emit. The parent must
        # already exist; the compiler's normal output policy owns it.
        fd, name = tempfile.mkstemp(prefix=f".{output.name}.", dir=output.parent)
        os.close(fd)
        temporary = Path(name)
        err = ptr()
        # LLVMObjectFile=1.
        checked(emit(machine, mod, os.fsencode(temporary), 1, c.byref(err)), err, "Emit object")
        if temporary.stat().st_size == 0:
            raise LLVMError("LLVM emitted an empty object")
        os.replace(temporary, output)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        if layout_string:
            dispose_message(layout_string)
        if layout:
            data_dispose(layout)
        if machine:
            machine_dispose(machine)
        if mod.value:
            module_dispose(mod)
        context_dispose(ctx)
