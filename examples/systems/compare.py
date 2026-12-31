"""One CPU workload. Includes process startup and output, not a language ranking."""
import json
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def call(*args):
    return subprocess.check_output(args, timeout=180, text=True).strip()


def compare(work, rounds=9):
    tools = {'Moraine': [ROOT/'moraine','--version'], 'Rust':['rustc','--version'], 'Go':['go','version']}
    versions = {name:call(*command) for name,command in tools.items()}
    builds = {
        'Moraine': [[ROOT/'moraine','ir',HERE/'bench.mor','-o',work/'bench.ll'],
                    ['clang','-O2',work/'bench.ll',ROOT/'stdlib/host.c','-o',work/'Moraine']],
        'Rust': [['rustc','-C','opt-level=2',HERE/'bench.rs','-o',work/'Rust']],
        'Go': [['go','build','-o',work/'Go',HERE/'bench.go']],
    }
    state = 3
    for _ in range(8_000_000):
        state = (state*251+17)%65521
    names = list(builds)
    samples = {name:[] for name in names}
    for name,commands in builds.items():
        for command in commands:
            call(*command)
        if call(work/name,'a','b') != str(state):
            raise ValueError('wrong warm-up result: '+name)
    for index in range(rounds):
        start = index % len(names)
        for name in names[start:]+names[:start]:
            before = time.perf_counter_ns()
            result = call(work/name,'a','b')
            elapsed = (time.perf_counter_ns()-before)/1e6
            if result != str(state):
                raise ValueError('result mismatch: '+name)
            samples[name].append(round(elapsed,3))
    return dict(host=platform.platform(), versions=versions, clang=call('clang','--version').splitlines()[0],
                iterations=8_000_000, expected=state, samples_ms=samples,
                median_ms={k:statistics.median(v) for k,v in samples.items()})


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(compare(Path(folder)),indent=2))
