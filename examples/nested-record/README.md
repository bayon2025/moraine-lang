# Bounded nested owning records / 嵌套拥有结构

A package groups a text label and computed numeric rows in Metrics, then owns
Metrics and a raw byte vector in Batch. A failed construction or propagation
cleans only live resources. Whole record moves are explicit; nested leaf
indexing and borrowing do not move the leaf. No file, database or network
access is involved.

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/nested-record/provider" -o "$work/data.morpkg"
"$SDK/moraine" package interface "$work/data.morpkg"
cp -R "$SDK/examples/nested-record/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Expected:

```text
中文😀
19
3
```

Chinese can use the same package through its explicit owned-result public
contract (not declare nested structures or access their fields directly yet):

```sh
cp -R "$SDK/examples/nested-record/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

Output 19 and 3 on separate lines. Neither mode uses an AI model.
