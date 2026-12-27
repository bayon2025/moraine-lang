# Typed error propagation / 显式错误传播

0.80 uses explicit try to propagate the identical error type. It lets a named non-owning enum with unit and single integer/bool payload variants be the error payload
of existing scalar or owning result types. A real package uses
`Fault::Disabled`, `Fault::Invalid(-1)`, and `Fault::Exhausted(4294967297u64)` rather than magic
error numbers. A caller must match all enum variants. The same nominal
error is preserved when moving an owned Batch result or mapping it into a
scalar count. A different enum with the same variants is not interchangeable.
Existing u8 owned and scalar result ABIs stay unchanged.

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/try-result/provider" -o "$work/data.morpkg"
"$SDK/moraine" package interface "$work/data.morpkg"
cp -R "$SDK/examples/try-result/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Expected output:

```text
count=2
Disabled
Invalid(-1)
byte=255
```

The Exhausted branch is verified via actual LLVM-generated native allocator
fault injection; ordinary execution doesn't artificially fail memory.

Deterministic Chinese (same exact package):

```sh
cp -R "$SDK/examples/try-result/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

Output four lines 0 / 1 / 2 / 1 (last line is the successfully unwrapped vector length). The example explicitly and exhaustively maps
the named enum faults to application output codes (not compiler-assigned
numeric errors). No network, AI or real user data. It's not a general
owned error/recursive algebraic data type.
