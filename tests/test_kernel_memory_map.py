"""Host execution of the production Moraine parser with synthetic firmware memory."""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PARSER = ROOT / "examples/kernel-console/memory-map.mor"

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
static unsigned char mem[0x10000];
extern uint32_t probe(uint32_t info, uint32_t end, uint32_t field);
uint32_t platform_boot_u8(uint32_t a) {
    assert(a >= 4096 && a < sizeof mem);
    return mem[a];
}
uint32_t platform_boot_u32(uint32_t a) {
    assert(a >= 4096 && a <= sizeof mem - 4);
    return mem[a] | (uint32_t)mem[a+1]<<8 | (uint32_t)mem[a+2]<<16 | (uint32_t)mem[a+3]<<24;
}
static void put(uint32_t a, uint32_t v) {
    for (unsigned i=0;i<4;i++) mem[a+i] = (unsigned char)(v>>(8*i));
}
#define INFO 0x1000
#define MAP 0x2000
static void entry(uint32_t addr,uint32_t lo,uint32_t hi,uint32_t length,uint32_t lenhi,uint32_t type) {
    put(addr,20);put(addr+4,lo);put(addr+8,hi);put(addr+12,length);put(addr+16,lenhi);put(addr+20,type);
}
static void base(void) {
    memset(mem,0,sizeof mem);
    put(INFO,0x24f);put(INFO+16,0x3000);put(INFO+20,0);put(INFO+44,96);put(INFO+48,MAP);put(INFO+64,0x3100);
    entry(MAP,0,0,0x9f000,0,1);
    entry(MAP+24,0x9f000,0,0x61000,0,2);
    entry(MAP+48,0x100000,0,0x3f00000,0,1);
    entry(MAP+72,0,1,0x200000,0,1);
}
static void expect(uint32_t a,uint32_t b,uint32_t c,uint32_t d) {
    const uint32_t values[]={a,b,c,d};
    for (uint32_t i=0;i<4;i++) {
        uint32_t actual=probe(INFO,0x120001,i);
        if(actual!=values[i]){fprintf(stderr,"field %u got %u expected %u\n",i,actual,values[i]);exit(1);}
    }
}
int main(void) {
    base();expect(0x121000,4096,4,65);
    base();put(INFO+20,1);put(INFO+24,0x4000);put(0x4000,0x200000);put(0x4004,0x210001);put(0x4008,0x3200);expect(0x211000,4096,4,65);
    base();put(INFO+44,95);expect(0,0,0,0);
    base();put(MAP+72,19);expect(0,0,0,0);
    base();put(MAP+72,0xffffffff);expect(0,0,0,0);
    base();put(INFO,0x24f|128);expect(0,0,0,0);
    base();put(INFO,0x24f & ~64);expect(0,0,0,0);
    base();entry(MAP+72,0xffffffff,0xffffffff,2,0,1);expect(0,0,0,0);
    base();entry(MAP+72,0x200000,0,0x100000,0,2);expect(0,0,0,0);
    base();memset(mem+0x3000,'x',4096);expect(0,0,0,0);
    base();put(INFO+20,65);expect(0,0,0,0);
    base();put(INFO+48,0xfffffff0);expect(0,0,0,0);
    base();entry(MAP+48,0x100000,0,0x100000,0,1);entry(MAP+72,0x300000,0,0x400000,0,1);expect(0x300000,1024,4,5);
    base();entry(MAP+48,0x100000,0,0x100000,0,1);entry(MAP+72,0x40000000,0,0x200000,0,1);expect(0x121000,223,4,3);
    assert(probe(0xffffffff,0x120000,0)==0);
    puts("multiboot synthetic parser passed");
}
"""


class MemoryMapTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "native compiler required")
    def test_actual_parser(self):
        with tempfile.TemporaryDirectory() as t:
            work = pathlib.Path(t)
            shutil.copyfile(PARSER, work / "memory-map.mor")
            (work / "probe.mor").write_text(
                'import mem "memory-map.mor";\n'
                'export fn probe(info:u32,end:u32,field:u32)->u32 {return mem.discover(info,end,field);}'
            )
            (work / "test.c").write_text(HARNESS)
            def run(*args):
                result = subprocess.run(args, cwd=work, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            run(sys.executable, str(ROOT / "moraine.py"), "obj", "probe.mor", "-o", "probe.o")
            run("cc", "test.c", "probe.o", "-o", "test")
            run(str(work / "test"))


if __name__ == "__main__":
    unittest.main()
