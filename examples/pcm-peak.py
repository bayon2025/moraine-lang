"""Call the same native Moraine library through Python's standard library."""
import ctypes as ct
from pathlib import Path
import sys

native = ct.CDLL(str(Path(sys.argv[1]).resolve()))
peak = native.moraine_pcm_peak
peak.argtypes = [ct.c_void_p, ct.c_uint32]
peak.restype = ct.c_int32
samples = (ct.c_int16 * 4)(0, 800, -2400, 1500)
edge = (ct.c_int16 * 1)(-32768)
results = peak(samples, len(samples)), peak(edge, len(edge)), peak(None, 0), peak(None, 1)
print("peak={} edge={} empty={} invalid={}".format(*results))
if results != (2400, 32768, 0, -1):
    raise SystemExit(1)
