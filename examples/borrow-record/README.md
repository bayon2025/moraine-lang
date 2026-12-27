# Shared nonescaping record views / 非逃逸只读结构借用

A package groups a text label and computed numeric rows in Metrics, then owns
Metrics and a raw byte vector in Batch. The nested Metrics also contains a signed bias and boolean active flag; Batch has a numeric sequence. The consumer borrows a complete object repeatedly, compares shared views, updates the still-owned value after the call and moves it through a package function. A failed construction or propagation
cleans only live resources. Whole record moves are explicit; nested leaf
indexing and borrowing do not move the leaf. No file, database or network
access is involved.

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/borrow-record/provider" -o "$work/data.morpkg"
"$SDK/moraine" package interface "$work/data.morpkg"
cp -R "$SDK/examples/borrow-record/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Expected:

```text
中文😀
31
3
```

Chinese can use the same package through its explicit owned-result public
contract (not declare nested structures or access their fields directly yet):

```sh
cp -R "$SDK/examples/borrow-record/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

Output 30 and 3 on separate lines. Neither mode uses an AI model.
