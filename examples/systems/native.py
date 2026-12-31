"""Run with the absolute path printed by project build --shared."""
import ctypes
import sys

lib = ctypes.CDLL(sys.argv[1])
lib.demo_answer.argtypes = []
lib.demo_answer.restype = ctypes.c_int32
print(lib.demo_answer())
