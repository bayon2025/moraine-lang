# Bounded native task group / 有界原生任务组

A real independent package computes deterministic numeric scores
in a bounded parallel group. The worker is a pure u32-to-u32 function
and calls a specialized generic integer helper. It cannot access shared
mutable data, perform I/O or spawn another group.

```moraine
let done:u32=try parallel_map(score,borrow inputs,borrow mut outputs,workers);
```

The caller preallocates equal-length u32 vectors. Native pthreads read
immutable inputs, use disjoint scratch output positions, join, and only
then publish the ordered results. A spawn failure joins every started
thread and leaves the caller's output unchanged. No escaping task
handles, async, cancellation, or prescribed execution time.

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/task-group/provider" -o "$work/data.morpkg"
"$SDK/moraine" package interface "$work/data.morpkg"
cp -R "$SDK/examples/task-group/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Expected:

```text
732928
11
```

The first is a native parallel checksum of 128 synthetic records, checked
per-element against the sequential worker. The second verifies an
independent consumer directly choosing the package's worker for eleven
records. Invalid worker count returns a typed error.

Chinese invokes the actual same group through its explicitly declared
and locked package:

```sh
cp -R "$SDK/examples/task-group/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

Output 1 confirms the exact checksum. Both root and package capability
contracts are checked; no automatic capability grant, AI model, real
data, service or network. Chinese does not yet have direct mutable
borrow syntax; the package provides the safe group operation.
