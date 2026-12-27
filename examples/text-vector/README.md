# Owning UTF-8 text vector / 拥有文本向量

A finite text cache owns allocated strings. Explicit transfer is not a
string copy. `textvec_push_move(queue,text)` moves the allocation and resets
the source to an unallocated empty, usable text owner on success; failure
preserves both. `textvec_pop_move(queue,text)` transfers the last element to
an unallocated empty text destination. A nonempty or allocated destination
is rejected, preserving both. Use the normal synchronous text borrow after
taking ownership; direct element references are not supported.

The independently packaged provider creates actual Chinese/emoji data,
returns an owning mixed Batch, and propagates errors. The native consumer
uses a borrowed extracted text; unconsumed entries are destroyed
automatically.

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/text-vector/provider" -o "$work/data.morpkg"
"$SDK/moraine" package interface "$work/data.morpkg"
cp -R "$SDK/examples/text-vector/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Expected:

```text
第二条😀
13
```

The second line is the precise UTF-8 byte length. Chinese consumer:

```sh
cp -R "$SDK/examples/text-vector/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

Expected 第二条😀 and 1 on separate lines. The second result verifies that
transferring the extracted text back into the cache resets its owner to empty.
No AI model, network, real data or external service.
