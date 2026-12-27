"""Explicit x86 no-libc linker and optional QEMU Multiboot-v1 smoke driver."""
import argparse
import os
import re
import selectors
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time

from moraine import Compiler, Error, Modules, check_profile

RUNTIME=Path(__file__).resolve().parent/'bare'
USER_PROGRAM=RUNTIME.parent/'examples/user-apps/probe.mor'
APP_MAGIC=0x5050414d
APP_VERSION=1
APP_HEADER=struct.Struct('<III')
APP_MAX_PAYLOAD=4096
ARCHIVE_MAGIC=0x3153464d
ARCHIVE_VERSION=1
ARCHIVE_HEADER=struct.Struct("<IIII")
ARCHIVE_ENTRY=struct.Struct("<32sIIII")
ARCHIVE_MAX_ENTRIES=16
ARCHIVE_MAX_FILE=4096
ARCHIVE_MAX_SIZE=ARCHIVE_HEADER.size+ARCHIVE_MAX_ENTRIES*(ARCHIVE_ENTRY.size+APP_HEADER.size+APP_MAX_PAYLOAD)
ARCHIVE_NAME=re.compile(r"[a-z0-9][a-z0-9_.-]{0,30}\Z")
MULTIBOOT='multiboot-x86'
LINUX='linux-x86_64'
KERNEL='kernel-x86'
I386=('i386-unknown-none-elf','--32','elf_i386')
TARGETS={MULTIBOOT:I386,KERNEL:I386,LINUX:('x86_64-unknown-linux-gnu','--64','elf_x86_64')}
MAGIC=0x1badb002
MAX_IMAGE=16*1024*1024
ABI={'platform_write':(['ptr'],'unit'),'platform_char':(['u32'],'unit')}
KERNEL_ABI={**ABI,'platform_read':([], 'u32'),'platform_idle':([], 'unit'),
            'platform_ticks':([], 'u32'),'platform_layout':(['u32'], 'u32'),
            'platform_boot_info':([], 'u32'),'platform_boot_u32':(['u32'], 'u32'),'platform_boot_u8':(['u32'], 'u32'),
            'platform_page_slots':([], 'u32'),'platform_physical_load':(['u32'], 'u32'),
            'platform_physical_store':(['u32','u32'], 'unit'),'platform_physical_zero':(['u32'], 'unit'),
            'platform_schedule_word':(['u32'],'u32'),'platform_schedule_set':(['u32','u32'],'unit'),
            'platform_context_init':(['u32','u32'],'unit'),'platform_context_valid':(['u32','u32'],'u32'),
            'platform_irq_off':([],'u32'),'platform_irq_restore':(['u32'],'unit'),
            'platform_yield':([],'unit'),'platform_busy_probe':(['u32','u32'],'u32'),
            'platform_cr0':([],'u32'),'platform_cr2':([],'u32'),'platform_cr3':([],'u32'),'platform_cr4':([],'u32'),
            'platform_pg_on':(['u32'],'u32'),'platform_pg_off':(['u32','u32'],'unit'),
            'platform_pg_use':(['u32'],'unit'),'platform_pg_invalidate':(['u32'],'unit'),
            'platform_probe_ro':(['u32','u32'],'u32'),'platform_probe_absent':(['u32'],'u32'),
            'platform_archive_buf':([],'u32'),'platform_user_copy':(['u32','u32','u32'],'unit'),'platform_user_enter':(['u32'],'unit'),
            'platform_user_word':(['u32'],'u32'),'platform_user_set':(['u32','u32'],'unit'),
            'platform_breakpoint':([], 'unit'),'platform_fault':([], 'unit'),'platform_finish':(['u32'],'unit')}
KERNEL_EXPORTS={'moraine_entry':(['u32'],'u32'),'moraine_trap':(['u32'],'unit'),'moraine_panic':(['u32'],'unit'),
                'moraine_schedule':(['u32','u32'],'u32'),'moraine_task':(['u32'],'unit'),
                'moraine_page_panic':(['u32','u32'],'unit'),'moraine_syscall':(['u32','u32','u32'],'u32')}


def require(condition,message):
    if not condition:raise ValueError(message)


def inspect_image(path,kind):
    path=Path(path)
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode),'image must be a regular file')
        blob=stream.read(MAX_IMAGE+1)
    require(52<=len(blob)<=MAX_IMAGE,'invalid image size')
    is32=kind in (MULTIBOOT,KERNEL)
    require(blob[:7]==b'\x7fELF'+bytes([1 if is32 else 2,1,1]),'expected little-endian ELF32/ELF64 for selected target')
    header=struct.Struct('<HHIIIIIHHHHHH' if is32 else '<HHIQQQIHHHHHH')
    phdr=struct.Struct('<IIIIIIII' if is32 else '<IIQQQQQQ')
    shdr=struct.Struct('<IIIIIIIIII' if is32 else '<IIQQQQIIQQ')
    sym=struct.Struct('<IIIBBH' if is32 else '<IBBHQQ')
    def bounds(off,size):
        require(off<=len(blob) and size<=len(blob)-off,'truncated ELF table or section')
    bounds(16,header.size)
    typ,machine,version,entry,phoff,shoff,_,ehsize,phent,phnum,shent,shnum,shstr=header.unpack_from(blob,16)
    require((typ,machine,version)==(2,3 if is32 else 62,1),'expected a final linked ET_EXEC for selected x86 machine')
    require(ehsize==16+header.size and phent==phdr.size and shent==shdr.size,'invalid ELF table entry size')
    require(0<phnum<=128 and 0<shstr<shnum<=512,'invalid ELF table counts')
    bounds(phoff,phent*phnum);bounds(shoff,shent*shnum)
    loads=[]
    for i in range(phnum):
        fields=phdr.unpack_from(blob,phoff+i*phent)
        if is32:p_type,off,addr,physical,file_size,mem_size,flags,align=fields
        else:p_type,flags,off,addr,physical,file_size,mem_size,align=fields
        require(p_type not in (2,3),'dynamic loader or interpreter is prohibited')
        if p_type==0x6474e551:require(not flags&1,'executable stack is prohibited')
        if p_type!=1:continue
        bounds(off,file_size)
        require(mem_size>=file_size and mem_size>0 and not (flags&1 and flags&2),'invalid or writable-executable load segment')
        require(align<=1 or (align&(align-1)==0 and off%align==addr%align),'misaligned ELF load segment')
        if is32:require(physical==addr and addr>=0x100000 and addr+mem_size<=0x400000,'Multiboot loads must use identity addresses within the kernel range')
        loads.append((off,addr,file_size,mem_size,flags))
    require(any(addr<=entry<addr+size and flags&1 for _,addr,size,_,flags in loads),'entry is not mapped in executable code')
    raw_sections=[shdr.unpack_from(blob,shoff+i*shent) for i in range(shnum)]
    def section_bytes(section):
        off,size=section[4:6];bounds(off,size);return blob[off:off+size]
    def name(strings,index):
        require(index<len(strings),'invalid ELF string index')
        end=strings.find(b'\0',index)
        require(end>=0,'unterminated ELF string')
        return strings[index:end].decode('ascii','replace')
    strings=section_bytes(raw_sections[shstr])
    sections={}
    symbols={}
    for section in raw_sections[1:]:
        label=name(strings,section[0]);section_type=section[1];size=section[5]
        require(label not in sections,'duplicate ELF section name')
        sections[label]=section
        if section_type!=8:bounds(section[4],size) # NOBITS is not stored in the file.
        require(section_type not in (6,11) and (section_type not in (4,9) or size==0),
                'dynamic symbols, dependencies or unresolved relocations are prohibited')
        if section_type!=2:continue
        link,entsize=section[6],section[9]
        require(link<shnum and entsize==sym.size and size%entsize==0,'invalid ELF symbol table')
        names=section_bytes(raw_sections[link]);data=section_bytes(section)
        for i in range(entsize,size,entsize): # skip the reserved null symbol
            values=sym.unpack_from(data,i)
            if is32:index,value,_,_,_,index_section=values
            else:index,_,_,index_section,value,_=values
            label=name(names,index)
            require(index_section!=0,'undefined ELF symbol: '+label)
            if label:symbols[label]=value
    require(all(label in symbols for label in ('_start','moraine_entry',*ABI)),'missing entry or platform symbols')
    require(symbols['_start']==entry,'ELF entry differs from _start')
    summary={'format':kind,'entry':hex(entry),'segments':len(loads),'undefined':0,'relocations':0,'dynamic':False}
    if is32:
        require('.multiboot' in sections and '.bss' in sections,'missing Multiboot header or stack section')
        _,mtype,mflags,maddr,off,size,*_=sections['.multiboot']
        require(mtype==1 and mflags&2 and off%4==0 and size==12 and off<8192-48,
                'Multiboot v1 header is not in the compatible first 8 KiB search area')
        require(any(segment_off<=off and off+size<=segment_off+file_size and addr+off-segment_off==maddr
                    for segment_off,addr,file_size,_,_ in loads),'Multiboot header is not mapped in the image')
        magic,flags,checksum=struct.unpack_from('<III',blob,off)
        require(magic==MAGIC and flags==0 and (magic+flags+checksum)&0xffffffff==0,'invalid Multiboot magic, flags or checksum')
        lo,hi=symbols.get('stack_bottom',0),symbols.get('stack_top',0)
        require(hi-lo==16384 and hi%16==0 and any(addr<=lo<hi<=addr+mem and perms&2 and lo>=addr+file
                    for _,addr,file,mem,perms in loads),'expected a writable, aligned 16 KiB zero-fill stack')
        summary.update(multiboot_offset=off,stack_bytes=hi-lo)
        if kind==KERNEL:
            start,end,counter=(symbols.get(n,0) for n in ('idt_table','idt_end','tick_count'))
            require(end-start==2048 and start%16==0 and counter%4==0 and end<=counter<lo and
                    any(addr<=start<end<=counter<addr+mem and perms&2 and start>=addr+size
                        for _,addr,size,mem,perms in loads),'expected the 256-gate IDT and timer counter in writable zero-fill memory')
            require(all(k in symbols for k in KERNEL_EXPORTS),'missing Moraine kernel exception handlers')
            boot,slots,slots_end=(symbols.get(n,0) for n in ('boot_info','page_slots','page_slots_end'))
            require(boot%4==0 and slots%16==0 and hi<=boot<boot+4<=slots and slots_end-slots==16384 and
                    any(addr+size<=boot<slots_end<=addr+mem and perms&2 for _,addr,size,mem,perms in loads),
                    'expected separate writable 4096-entry page metadata inside the kernel')
            words,frames,schedule_end=(symbols.get(n,0) for n in ('scheduler_words','context_frames','scheduler_end'))
            require(words%16==0 and frames-words==128 and schedule_end-frames==12 and words>=slots_end and
                    any(addr+size<=words<schedule_end<=addr+mem and perms&2 for _,addr,size,mem,perms in loads),
                    'expected bounded scheduler and frame pointers inside the kernel')
            pf,pf_end=(symbols.get(n,0) for n in ('pf_expected_pc','pf_end'))
            require(pf%16==0 and pf_end-pf==16 and pf>=schedule_end and
                    any(addr+size<=pf<pf_end<=addr+mem and perms&2 for _,addr,size,mem,perms in loads),
                    'expected bounded page-fault probe state inside the reserved kernel')
            tss,tss_end,trap_lo,trap_hi=(symbols.get(n,0) for n in ('tss32','tss32_end','user_trap_stack','user_trap_stack_top'))
            require(tss%16==0 and tss_end-tss==104 and trap_lo>=tss_end and trap_hi-trap_lo==16384 and trap_hi%16==0 and
                    any(addr+size<=tss<trap_hi<=addr+mem and perms&2 for _,addr,size,mem,perms in loads),
                    'expected a TSS and separate zero-fill kernel trap stack')
            require('.user_image' not in sections and 'moraine_user_start' not in symbols and 'moraine_user_program' not in symbols,
                    'kernel must not contain an embedded user application')
            summary.update(idt_bytes=end-start,timer_counter=hex(counter),page_slot_bytes=slots_end-slots,
                           scheduler_bytes=schedule_end-words,paging_probe_bytes=pf_end-pf,tss_bytes=tss_end-tss,
                           user_trap_stack_bytes=trap_hi-trap_lo)
        else:require('idt_table' not in symbols,'interactive kernel requires kernel-x86 check or bare console')
    return summary


def build(kind,source,output,negative=False):
    require(sys.platform.startswith('linux'),'bare build currently requires GNU as/ld on Linux')
    source=Path(source).resolve()
    output=Path(output).absolute()
    require(not output.is_symlink() and (not output.exists() or output.is_file()),'output must be a regular non-symlink file')
    require(output.resolve()!=source,'output cannot overwrite source')
    triple,asm_mode,emulation=TARGETS[kind]
    graph=Modules(source,profile="kernel")
    compiler=Compiler(graph.parse(source),triple)
    ir=compiler.compile()
    require(not graph.hosted and not compiler.heap,'freestanding target forbids std:io or heap allocation')
    entry=compiler.funcs.get('moraine_entry')
    require(entry and entry[4]=='export' and [t for _,t in entry[1]]==['u32'] and entry[2]=='u32',
            'freestanding entry must be export fn moraine_entry(negative: u32) -> u32')
    exports={name:([t for _,t in params],ret) for name,(_,params,ret,_,mode) in compiler.funcs.items() if mode=='export'}
    expected=KERNEL_EXPORTS if kind==KERNEL else {'moraine_entry':(['u32'],'u32')}
    require(exports==expected,'invalid freestanding entry and handler exports for '+kind)
    abi=KERNEL_ABI if kind==KERNEL else ABI
    check_profile(compiler,"kernel",abi)
    assembler=shutil.which('as')
    linker=shutil.which('ld')
    require(bool(assembler and linker),'GNU assembler and linker are required')
    with tempfile.TemporaryDirectory(prefix='.moraine-bare-',dir=output.parent) as d:
        scratch=Path(d)
        startup=scratch/'start.o';image=scratch/'image.elf'
        library=os.environ.get('MORAINE_LLVM_LIBRARY')
        def assemble_ir(code,name):
            module=scratch/(name+'.ll')
            module.write_text(code,encoding='utf-8')
            obj=scratch/(name+'.o')
            if library:
                from moraine_llvm import emit_object
                emit_object(library,module,obj,triple)
            else:
                subprocess.run(['clang','-target',triple,'-ffreestanding','-fno-pic','-fno-pie','-c',str(module),'-o',str(obj)],check=True)
            return obj
        objects=[assemble_ir(ir,'body')]
        subprocess.run([assembler,asm_mode,'-I',str(RUNTIME),'--defsym',f'MORAINE_NEGATIVE={int(negative)}','-o',str(startup),str(RUNTIME/(kind+'.S'))],check=True)
        args=[linker,'-m',emulation,'-nostdlib','-static','--no-undefined','--build-id=none','-z','noexecstack']
        args+=['-T',str(RUNTIME/'multiboot-x86.ld')] if kind in (MULTIBOOT,KERNEL) else ['-e','_start']
        subprocess.run([*args,'-o',str(image),str(startup),*map(str,objects)],check=True)
        summary=inspect_image(image,kind)
        os.replace(image,output)
    return summary


def read_regular(path,limit,label):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode),label+' must be a regular file')
        blob=stream.read(limit+1)
    require(len(blob)<=limit,label+' exceeds size limit')
    return blob

def inspect_app_bytes(blob):
    # Format only, not approval to trust arbitrary user code.
    require(APP_HEADER.size+1<=len(blob)<=APP_HEADER.size+APP_MAX_PAYLOAD,'invalid app size')
    magic,version,size=APP_HEADER.unpack_from(blob)
    require(magic==APP_MAGIC and version==APP_VERSION,'invalid app magic or version')
    require(size==len(blob)-APP_HEADER.size and 0<size<=APP_MAX_PAYLOAD,'app payload length mismatch')
    return {'format':'MAPP','version':version,'payload_bytes':size,'entry_offset':0}

def inspect_app(path):
    return inspect_app_bytes(read_regular(path,APP_HEADER.size+APP_MAX_PAYLOAD,'app'))

def inspect_archive_bytes(blob):
    require(ARCHIVE_HEADER.size<=len(blob)<=ARCHIVE_MAX_SIZE,'invalid archive size')
    magic,version,count,table_bytes=ARCHIVE_HEADER.unpack_from(blob)
    require(magic==ARCHIVE_MAGIC and version==ARCHIVE_VERSION,'invalid archive magic or version')
    require(0<count<=ARCHIVE_MAX_ENTRIES and table_bytes==count*ARCHIVE_ENTRY.size,'invalid archive table size')
    cursor=ARCHIVE_HEADER.size+table_bytes
    require(cursor<=len(blob),'truncated archive table')
    names=set();apps=0;files=0
    for i in range(count):
        raw,kind,offset,length,reserved=ARCHIVE_ENTRY.unpack_from(blob,ARCHIVE_HEADER.size+i*ARCHIVE_ENTRY.size)
        name,zero,padding=raw.partition(b'\0')
        require(zero and not any(padding),'archive name must be NUL-terminated with zero padding')
        try:name=name.decode('ascii')
        except UnicodeDecodeError:raise ValueError('archive name must be ASCII') from None
        require(ARCHIVE_NAME.fullmatch(name) and name not in names,'invalid or duplicate archive name')
        names.add(name)
        require(reserved==0 and offset==cursor and length<=len(blob)-cursor,'invalid archive entry bounds or reserved word')
        content=blob[cursor:cursor+length]
        if kind==1:
            inspect_app_bytes(content)
            apps+=1
        elif kind==2:
            require(length<=ARCHIVE_MAX_FILE,'archive data file exceeds 4096 bytes')
            files+=1
        else:raise ValueError('unknown archive entry kind')
        cursor+=length
    require(cursor==len(blob),'archive has trailing or missing payload bytes')
    return {'format':'MFS1','version':version,'entries':count,'apps':apps,'files':files,'bytes':len(blob)}

def inspect_archive(path):
    return inspect_archive_bytes(read_regular(path,ARCHIVE_MAX_SIZE,'archive'))

def pack_archive(output,apps,files):
    output=Path(output).absolute()
    require(not output.is_symlink() and (not output.exists() or output.is_file()),'output must be a regular non-symlink file')
    entries=[(1,item) for item in apps]+[(2,item) for item in files]
    require(0<len(entries)<=ARCHIVE_MAX_ENTRIES,'archive requires 1..16 entries')
    table=[];data=[];names=set()
    cursor=ARCHIVE_HEADER.size+len(entries)*ARCHIVE_ENTRY.size
    for kind,item in entries:
        name,equals,filename=item.partition('=')
        require(equals and filename and ARCHIVE_NAME.fullmatch(name) and name not in names,'expected unique flat lowercase NAME=PATH archive entry')
        names.add(name)
        source=Path(filename).resolve()
        require(source!=output.resolve() and (not output.exists() or not source.samefile(output)),'output cannot overwrite an archive source')
        content=read_regular(source,APP_HEADER.size+APP_MAX_PAYLOAD if kind==1 else ARCHIVE_MAX_FILE,'archive entry')
        if kind==1:inspect_app_bytes(content)
        table.append(ARCHIVE_ENTRY.pack(name.encode('ascii'),kind,cursor,len(content),0));data.append(content);cursor+=len(content)
    blob=ARCHIVE_HEADER.pack(ARCHIVE_MAGIC,ARCHIVE_VERSION,len(entries),len(entries)*ARCHIVE_ENTRY.size)+b''.join(table+data)
    summary=inspect_archive_bytes(blob)
    with tempfile.TemporaryDirectory(prefix='.moraine-archive-',dir=output.parent) as d:
        scratch=Path(d)/'archive.mfs'
        scratch.write_bytes(blob)
        os.replace(scratch,output)
    return summary


def build_app(source,output,package_graph=None):
    require(sys.platform.startswith('linux'),'app build currently requires GNU as/ld/objcopy on Linux')
    source=Path(source).resolve()
    output=Path(output).absolute()
    require(not output.is_symlink() and (not output.exists() or output.is_file()),'output must be a regular non-symlink file')
    require(output.resolve()!=source,'output cannot overwrite source')
    triple,asm_mode,emulation=I386
    graph=Modules(source,profile="user",package_graph=package_graph)
    parsed=graph.parse(source)
    compiler=Compiler(parsed,triple)
    from moraine_capabilities import enforce
    enforce(graph,parsed,package_graph)
    ir=compiler.compile()
    require(not graph.hosted and not compiler.heap,'ring3 app may not link hosted runtime or heap')
    exports={n:([t for _,t in p],r) for n,(_,p,r,_,m) in compiler.funcs.items() if m=='export'}
    require(exports=={'moraine_user_program':(['u32'],'u32')},'invalid ring3 application entry')
    check_profile(compiler,"user")
    assembler,linker,objcopy=(shutil.which(x) for x in ('as','ld','objcopy'))
    require(bool(assembler and linker and objcopy),'GNU assembler, linker and objcopy are required')
    with tempfile.TemporaryDirectory(prefix='.moraine-app-',dir=output.parent) as d:
        scratch=Path(d)
        start=scratch/'start.o';body=scratch/'body.o';module=scratch/'body.ll';elf=scratch/'app.elf';payload=scratch/'payload';result=scratch/'app.mapp'
        module.write_text(ir,encoding='utf-8')
        library=os.environ.get('MORAINE_LLVM_LIBRARY')
        if library:
            from moraine_llvm import emit_object
            emit_object(library,module,body,triple)
        else:
            subprocess.run(['clang','-target',triple,'-ffreestanding','-fno-pic','-fno-pie','-c',str(module),'-o',str(body)],check=True)
        subprocess.run([assembler,asm_mode,'-o',str(start),str(RUNTIME/'user-app.S')],check=True)
        subprocess.run([linker,'-m',emulation,'-nostdlib','-static','--no-undefined','--build-id=none','-z','noexecstack','--orphan-handling=error',
                        '-T',str(RUNTIME/'user-app.ld'),'-o',str(elf),str(start),str(body)],check=True)
        subprocess.run([objcopy,'-O','binary','--only-section=.payload',str(elf),str(payload)],check=True)
        data=payload.read_bytes()
        require(0<len(data)<=APP_MAX_PAYLOAD,'app payload exceeds one page')
        result.write_bytes(APP_HEADER.pack(APP_MAGIC,APP_VERSION,len(data))+data)
        summary=inspect_app(result)
        os.replace(result,output)
    return summary


def emulator():
    return shutil.which('qemu-system-i386') or shutil.which('qemu-system-x86_64')


def qemu_args(image,firmware_dir=None,ram_mib=32,app=None,archive=None):
    qemu=emulator()
    require(bool(qemu),'no QEMU system x86 emulator on PATH; image checked but not booted')
    args=[qemu,'-no-user-config','-nodefaults','-machine','pc','-accel','tcg',
          '-m',f'{ram_mib}M','-nic','none','-display','none','-monitor','none','-serial','stdio',
          '-no-reboot','-device','isa-debug-exit,iobase=0xf4,iosize=4','-kernel',str(Path(image).resolve())]
    require(app is None or archive is None,'app and archive are mutually exclusive boot modules')
    module=app if app is not None else archive
    if module is not None:
        module=Path(module).resolve()
        if app is not None:inspect_app(module)
        else:inspect_archive(module)
        require(',' not in str(module) and not any(c.isspace() for c in str(module)),'module path cannot contain QEMU module delimiters or whitespace')
        args+=['-initrd',str(module)]
    if firmware_dir is not None:
        require(firmware_dir.is_dir(),'firmware directory does not exist')
        args[1:1]=['-L',str(firmware_dir.resolve())]
    return args


def boot(image,negative,expected,timeout,firmware_dir=None):
    inspect_image(image,MULTIBOOT)
    proc=subprocess.run(qemu_args(image,firmware_dir),stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
    text=proc.stdout.decode('utf-8','replace')
    if text:print(text,end='' if text.endswith('\n') else '\n')
    if proc.stderr:print(proc.stderr.decode('utf-8','replace').rstrip(),file=sys.stderr)
    status=35 if negative else 33
    require(proc.returncode==status and expected in text.splitlines(),
            f'QEMU boot verification failed (process status {proc.returncode}, expected {status} and serial marker {expected!r})')
    print(f'QEMU confirmed {"negative" if negative else "positive"} serial marker (guest exit device status {status})')


class ConsoleProbe:
    """Bounded, prompt-driven host-side serial assertions (never a guest simulator)."""
    def __init__(self,process,timeout):
        self.process=process;self.deadline=time.monotonic()+timeout
        self.select=selectors.DefaultSelector()
        self.select.register(process.stdout,selectors.EVENT_READ,True)
        self.select.register(process.stderr,selectors.EVENT_READ,False)
        self.buffer=b'';self.stderr=b'';self.bytes=0

    def remaining(self):
        left=self.deadline-time.monotonic()
        if left<=0:raise subprocess.TimeoutExpired('QEMU serial console',0)
        return left

    def until(self,pattern):
        while True:
            while b'\n' in self.buffer:
                raw,self.buffer=self.buffer.split(b'\n',1)
                line=raw.decode('utf-8','replace').rstrip('\r')
                print(line,flush=True)
                found=re.fullmatch(pattern,line)
                if found:return found
            require(bool(self.select.get_map()),'QEMU UART ended before '+pattern+': '+self.stderr.decode(errors='replace')[:256])
            for key,_ in self.select.select(self.remaining()):
                chunk=os.read(key.fd,4096)
                if not chunk:self.select.unregister(key.fileobj);continue
                self.bytes+=len(chunk)
                require(self.bytes<=65536,'QEMU UART transcript exceeded limit')
                if key.data:self.buffer+=chunk
                else:self.stderr+=chunk

    def send(self,command,expected):
        self.process.stdin.write(command.encode('ascii')+b'\n')
        self.process.stdin.flush()
        return self.until(expected)

    def exit(self,expected):
        actual=self.process.wait(timeout=self.remaining())
        require(actual==expected,f'wrong QEMU exit status {actual}, expected {expected}')
        print(f'QEMU serial console confirmed (guest exit device status {actual})')


def console(image,firmware_dir,timeout,test=False,panic=False,ram_mib=32,page_panic=False,app=None,archive=None):
    require(not test or archive is None,"--test is the legacy standalone app probe; use raw console for archive sessions")
    if test and app is None:
        with tempfile.TemporaryDirectory(prefix="moraine-console-app-") as d:
            app=Path(d)/"probe.mapp"
            build_app(USER_PROGRAM,app)
            return console(image,firmware_dir,timeout,test,panic,ram_mib,page_panic,app)
    summary=inspect_image(image,KERNEL)
    args=qemu_args(image,firmware_dir,ram_mib,app,archive)
    if not test:
        result=subprocess.call(args)
        return 0 if result==33 else result
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as process:
        probe=ConsoleProbe(process,timeout)
        try:
            probe.until(r'MORAINE KERNEL READY')
            if page_panic:
                probe.send('pgpanic',r'PANIC #PF addr=1073750016 error=0')
                probe.exit(37)
                return 0
            if panic:
                probe.send('panic',r'PANIC vector=6')
                probe.exit(37)
                return 0
            mem=probe.send('mem',r'MEM rx=(\d+):(\d+) rw=(\d+):(\d+) stack=(\d+):(\d+) idt=(\d+):(\d+)')
            a,b,c,d,e,f,g,h=map(int,mem.groups())
            require(a==1048576 and a<b<=c<=g<h<=e<f<=d and h-g==summary['idt_bytes'] and f-e==summary['stack_bytes'],
                    'kernel-reported memory ranges did not match the linked layout')
            probe.send('help',r'HELP mem pages pagecheck exhaust schedule schedfail paging pgfail pgpanic user userpf usergp userfail ticks trap panic help exit')
            pages=probe.send('pages',r'PAGES base=(\d+) count=(\d+) records=(\d+) usable-mib=(\d+)')
            base,count,records,usable=map(int,pages.groups())
            require(base%4096==0 and base>=d and 2<=count<=4096 and 0<records<=256 and
                    base+count*4096<=ram_mib*1048576 and 0<usable<=ram_mib,
                    'invalid reported managed range')
            checked=probe.send('pagecheck',r'PAGECHECK PASS first=(\d+) second=(\d+) zero=1 reuse=1 stale=1')
            require(tuple(map(int,checked.groups()))==(base,base+4096),'wrong allocator addresses')
            probe.send('exhaust',rf'EXHAUST PASS count={count}')
            probe.send('pagecheck',r'PAGECHECK PASS first=\d+ second=\d+ zero=1 reuse=1 stale=1')
            probe.send('abcdefghijklmnopqrst',r'ERR line-too-long')
            probe.send('not-a-command',r'ERR unknown-command')
            probe.send('schedfail',r'SCHED unavailable rollback=1')
            for _ in range(2):
                probe.process.stdin.write(b'schedule\n')
                probe.process.stdin.flush()
                row=r'TASK (\d+) stack=(\d+) begin=(\d+) busy-end=(\d+) slept=(\d+) preemptions=(\d+) registers=(\d+)'
                one=tuple(map(int,probe.until(row).groups()))
                two=tuple(map(int,probe.until(row).groups()))
                require(one[:2]==(1,base) and two[:2]==(2,base+4096),'task stacks were not distinct checked pages')
                require(0<(two[3]-one[2])%2**32<2**31 and 0<(one[3]-two[2])%2**32<2**31,
                        'busy windows did not overlap')
                require(all(5<=t[4]<=20 and t[5]>0 and t[6]==1 for t in (one,two)),
                        'tasks did not wake on time or preserve context across IRQ0')
                probe.until(r'SCHED PASS overlap=1 wake=1 reaped=2')
            probe.send('pages',rf'PAGES base={base} count={count} records={records} usable-mib={usable}')
            probe.send('pagecheck',r'PAGECHECK PASS first=\d+ second=\d+ zero=1 reuse=1 stale=1')
            probe.send('pgfail',r'PAGING unavailable rollback=4')
            for _ in range(2):
                entry=probe.send('paging',r'PAGING va=1073741824 a-dir=(\d+) b-dir=(\d+) a-phys=(\d+) b-phys=(\d+) a=286331153 b=572662306')
                physical=tuple(map(int,entry.groups()))
                require(len(set(physical))==4 and all(p%4096==0 and base<=p<base+count*4096 for p in physical),
                        'paging directories and backing pages were not distinct owned frames')
                probe.until(r'PF readonly addr=1073745920 error=3')
                probe.until(r'PF absent addr=1073745920 error=0')
                probe.until(r'PF kernel-ro addr=1048576 error=3')
                probe.until(r'SCHED PASS overlap=1 wake=1 reaped=2')
                done=probe.until(r'PAGING PASS cr0-restored=1 invlpg=1 reaped=(\d+)')
                require(7<=int(done[1])<=12,'incorrect number of paging frames reaped')
            probe.send('pages',rf'PAGES base={base} count={count} records={records} usable-mib={usable}')
            probe.send('exhaust',rf'EXHAUST PASS count={count}')
            probe.send('userfail',r'USER unavailable rollback=4')
            for command,expected in (
                ('user',r'USER cpl=3 status=exit code=42 report=1337 denied=1 irqs=([1-9]\d*)'),
                ('userpf',r'USER cpl=3 status=pf addr=1048576 error=5'),
                ('usergp',r'USER cpl=3 status=gp ip=(\d+) error=0'),
                ('user',r'USER cpl=3 status=exit code=42 report=1337 denied=1 irqs=([1-9]\d*)'),
            ):
                row=probe.send(command,expected)
                if command=='usergp':require(1073741824<=int(row[1])<1073745920,'#GP did not come from user code')
                restored=probe.until(r'USER PASS cr0-restored=1 reaped=(\d+)')
                require(7<=int(restored[1])<=12,'incorrect number of user frames reaped')
            probe.send('pages',rf'PAGES base={base} count={count} records={records} usable-mib={usable}')
            probe.send('exhaust',rf'EXHAUST PASS count={count}')
            before=int(probe.send('ticks',r'TICKS (\d+)')[1])
            # No input is sent during this interval. An IRQ, not the command count, advances ticks.
            time.sleep(min(0.25,probe.remaining()))
            after=int(probe.send('ticks',r'TICKS (\d+)')[1])
            require(after>before,f'IRQ0 ticks did not advance while the console was idle: {before} -> {after}')
            print(f'Confirmed asynchronous IRQ0 during idle: {before} -> {after}')
            probe.send('trap',r'TRAP vector=3')
            probe.until(r'TRAP returned')
            probe.send('ticks',r'TICKS (\d+)')
            probe.send('exit',r'BYE')
            probe.exit(33)
        finally:
            probe.select.close()
            if process.poll() is None:process.kill()
    return 0


def main(argv,package_graph=None):
    cli=argparse.ArgumentParser(prog='moraine bare',description=__doc__)
    commands=cli.add_subparsers(dest='action',required=True)
    compile_cli=commands.add_parser('build')
    compile_cli.add_argument('kind',choices=TARGETS)
    compile_cli.add_argument('source',type=Path)
    compile_cli.add_argument('-o','--output',type=Path,required=True)
    compile_cli.add_argument('--negative',action='store_true')
    app_build=commands.add_parser('app-build')
    app_build.add_argument('source',type=Path)
    app_build.add_argument('-o','--output',type=Path,required=True)
    app_check=commands.add_parser('app-check')
    app_check.add_argument('app',type=Path)
    archive_pack=commands.add_parser('archive-pack')
    archive_pack.add_argument('-o','--output',type=Path,required=True)
    archive_pack.add_argument('--app',action='append',default=[],metavar='NAME=PATH')
    archive_pack.add_argument('--file',action='append',default=[],metavar='NAME=PATH')
    archive_check=commands.add_parser('archive-check')
    archive_check.add_argument('archive',type=Path)
    check=commands.add_parser('check')
    check.add_argument('kind',choices=TARGETS)
    check.add_argument('image',type=Path)
    smoke=commands.add_parser('boot')
    smoke.add_argument('image',type=Path)
    smoke.add_argument('--negative',action='store_true')
    smoke.add_argument('--expect')
    smoke.add_argument('--firmware-dir',type=Path,help='existing local QEMU firmware directory')
    smoke.add_argument('--timeout',type=int,choices=range(1,31),default=10,metavar='1..30')
    interactive=commands.add_parser('console')
    interactive.add_argument('image',type=Path)
    boot_module=interactive.add_mutually_exclusive_group()
    boot_module.add_argument('--app',type=Path,help='one independently built MAPP module')
    boot_module.add_argument('--archive',type=Path,help='one checked MFS1 read-only archive module')
    interactive.add_argument('--test',action='store_true',help='script and verify the actual QEMU UART')
    fault=interactive.add_mutually_exclusive_group()
    fault.add_argument('--panic',action='store_true',help='script the deliberate UD2 exception instead of normal exit')
    fault.add_argument('--page-panic',action='store_true',help='script an unhandled genuine ring0 page fault')
    interactive.add_argument('--firmware-dir',type=Path)
    interactive.add_argument('--ram-mib',type=int,choices=range(8,1025),default=32,metavar='8..1024')
    interactive.add_argument('--timeout',type=int,choices=range(1,31),default=15,metavar='1..30')
    args=cli.parse_args(argv)
    try:
        if args.action=='console':
            if (args.panic or args.page_panic) and not args.test:cli.error('--panic/--page-panic require --test')
            return console(args.image,args.firmware_dir,args.timeout,args.test,args.panic,args.ram_mib,args.page_panic,args.app,args.archive)
        if args.action=='boot':
            marker=args.expect if args.expect is not None else (
                'MORAINE FAIL sum=30' if args.negative else 'MORAINE PASS sum=30')
            boot(args.image,args.negative,marker,args.timeout,args.firmware_dir)
        elif args.action in ('archive-pack','archive-check'):
            summary=pack_archive(args.output,args.app,args.file) if args.action=='archive-pack' else inspect_archive(args.archive)
            print(' '.join(f'{k}={v}' for k,v in summary.items()))
        elif args.action in ('app-build','app-check'):
            summary=build_app(args.source,args.output,package_graph=package_graph) if args.action=='app-build' else inspect_app(args.app)
            print(' '.join(f'{k}={v}' for k,v in summary.items()))
        else:
            summary=(build(args.kind,args.source,args.output,args.negative) if args.action=='build'
                     else inspect_image(args.image,args.kind))
            print(' '.join(f'{k}={v}' for k,v in summary.items()))
        return 0
    except Error as err:
        print(f'moraine bare: {err.token.origin}: {err.message}',file=sys.stderr)
    except subprocess.TimeoutExpired:
        print('moraine bare: QEMU did not complete before the deadline',file=sys.stderr)
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError) as err:
        print('moraine bare: '+str(err),file=sys.stderr)
    return 1
