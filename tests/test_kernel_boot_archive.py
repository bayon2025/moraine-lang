"""Execute the actual Moraine MFS1 parser with strict synthetic physical reads."""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PARSER = ROOT / "examples/kernel-console/boot-archive.mor"
HARNESS = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define BASE 4096u
#define A 16u
#define B 64u
static unsigned char mem[65536];
static uint32_t bound;
extern uint32_t verify(uint32_t b,uint32_t n);
extern uint32_t get_count(uint32_t b,uint32_t n);
extern uint32_t get_field(uint32_t b,uint32_t n,uint32_t id,uint32_t f);
extern uint32_t get_name(uint32_t b,uint32_t n,uint32_t id,uint32_t i);
extern uint32_t find(uint32_t b,uint32_t n,uint32_t mode);
uint32_t platform_boot_u8(uint32_t a) {
    assert(a >= BASE && a-BASE < bound); return mem[a-BASE];
}
uint32_t platform_boot_u32(uint32_t a) {
    assert(a >= BASE && bound >= 4 && a-BASE <= bound-4);
    uint32_t off=a-BASE;
    return (uint32_t)mem[off] | (uint32_t)mem[off+1]<<8 | (uint32_t)mem[off+2]<<16 | (uint32_t)mem[off+3]<<24;
}
static void put(uint32_t off,uint32_t v) {
    for (unsigned i=0;i<4;i++) mem[off+i]=(unsigned char)(v>>(8*i));
}
static void base(void) {
    memset(mem,0,sizeof mem);
    memcpy(mem,"MFS1",4);put(4,1);put(8,2);put(12,96);
    memcpy(mem+A,"demo.app",8);put(A+32,1);put(A+36,112);put(A+40,13);
    memcpy(mem+B,"note.txt",8);put(B+32,2);put(B+36,125);put(B+40,3);
    memcpy(mem+112,"MAPP",4);put(116,1);put(120,1);mem[124]=42;
    memcpy(mem+125,"abc",3);bound=128;
}
static void bad(void) {
    assert(!verify(BASE,bound));assert(!get_count(BASE,bound));
    assert(!get_field(BASE,bound,1,0));assert(!get_name(BASE,bound,1,0));
    assert(!find(BASE,bound,0));
}
int main(void) {
    base();assert(verify(BASE,bound));assert(get_count(BASE,bound)==2);
    assert(get_field(BASE,bound,1,0)==112);assert(get_field(BASE,bound,1,1)==13);
    assert(get_field(BASE,bound,2,0)==125);assert(get_field(BASE,bound,2,1)==3);
    assert(get_field(BASE,bound,1,2)==1);assert(get_field(BASE,bound,2,2)==2);
    assert(get_name(BASE,bound,1,0)=='d');assert(get_name(BASE,bound,2,8)==0);
    assert(get_name(BASE,bound,0,0)==0);assert(get_name(BASE,bound,3,0)==0);
    assert(get_name(BASE,bound,1,32)==0);assert(!get_field(BASE,bound,1,3));
    assert(!get_field(BASE,bound,0,0));assert(!get_field(BASE,bound,3,0));
    assert(find(BASE,bound,0)==2);assert(find(BASE,bound,1)==0);assert(find(BASE,bound,2)==0);
    assert(find(BASE,bound,3)==0);assert(find(BASE,bound,4)==0);
    assert(!verify(0xffffffff,16));assert(!verify(0x3ffffff0,32));assert(!verify(1,16));assert(!verify(BASE,65537));
    for (unsigned n=0;n<128;n++) {base();bound=n;bad();}
    base();bound++;bad();
    base();mem[0]='X';bad();
    base();put(4,2);bad();
    base();put(8,17);bad();
    base();put(8,0xffffffff);bad();
    base();put(12,95);bad();
    base();put(12,0xffffffff);bad();
    base();mem[A]='.';bad();
    base();mem[A+2]='/';bad();
    base();mem[A+2]='A';bad();
    base();mem[A+2]=0x80;bad();
    base();mem[A+31]='x';bad();
    base();memset(mem+A,'x',32);bad();
    base();memcpy(mem+B,mem+A,32);bad();
    base();put(A+32,3);bad();
    base();put(A+36,111);bad();
    base();put(A+36,113);bad();
    base();put(B+36,124);bad();
    base();put(B+36,126);bad();
    base();put(A+40,0xffffffff);bad();
    base();put(B+44,1);bad();
    base();mem[112]='X';bad();
    base();put(116,2);bad();
    base();put(120,0);bad();
    base();put(120,2);bad();
    base();put(A+40,12);put(B+36,124);put(B+40,4);bad();
    // Size cap independent of module bounds.
    base();bound=125+4097;put(B+40,4097);bad();
    base();bound=125+4096;put(B+40,4096);assert(verify(BASE,bound));
    base();put(A+40,4109);put(120,4097);put(B+36,112+4109);bound=112+4109+3;bad();
    base();put(A+40,4108);put(120,4096);put(B+36,112+4108);bound=112+4108+3;assert(verify(BASE,bound));
    // Empty file and empty archive are valid. Names up to 31 bytes.
    base();put(B+40,0);bound=125;assert(verify(BASE,bound));assert(get_field(BASE,bound,2,2)==2);
    base();memset(mem+B,'q',31);assert(verify(BASE,bound));
    base();put(8,0);put(12,0);bound=16;assert(verify(BASE,bound));assert(get_count(BASE,bound)==0);
    puts("MFS1 synthetic parser passed");
}
"""
PROBE = '''
import arc "boot-archive.mor";
export fn verify(b:u32,n:u32)->u32 { if arc.validate(b,n) {return 1u32;}return 0u32; }
export fn get_count(b:u32,n:u32)->u32 {return arc.count(b,n);}
export fn get_field(b:u32,n:u32,id:u32,f:u32)->u32 {return arc.entry(b,n,id,f);}
export fn get_name(b:u32,n:u32,id:u32,i:u32)->u32 {return arc.name_byte(b,n,id,i);}
export fn find(b:u32,n:u32,mode:u32)->u32 {
    let query:[u32;8]=[110u32,111u32,116u32,101u32,46u32,116u32,120u32,116u32];
    let missing:[u32;4]=[110u32,111u32,0u32,101u32];
    let over:[u32;1]=[366u32];
    if mode==0u32 {return arc.lookup(b,n,slice(query,0u32,8u32));}
    if mode==1u32 {return arc.lookup(b,n,slice(query,0u32,4u32));}
    if mode==2u32 {return arc.lookup(b,n,slice(query,0u32,0u32));}
    if mode==3u32 {return arc.lookup(b,n,slice(missing,0u32,4u32));}
    return arc.lookup(b,n,slice(over,0u32,1u32));
}
'''


class BootArchiveTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "native compiler required")
    def test_actual_parser(self):
        with tempfile.TemporaryDirectory() as t:
            work = pathlib.Path(t)
            shutil.copyfile(PARSER, work / "boot-archive.mor")
            (work / "probe.mor").write_text(PROBE)
            (work / "test.c").write_text(HARNESS)
            def run(*args):
                result = subprocess.run(args, cwd=work, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            run(sys.executable, str(ROOT / "moraine.py"), "obj", "probe.mor", "-o", "probe.o")
            run("cc", "test.c", "probe.o", "-o", "test")
            run(str(work / "test"))


if __name__ == "__main__":
    unittest.main()
