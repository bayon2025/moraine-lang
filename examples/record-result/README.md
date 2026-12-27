# Nominal owning record results / 拥有结构结果

An ordinary public owned record with existing leaf resource fields may be
the success payload of a result with u8 error. A producer transfers the entire
record; the caller may consume it or rewrap it, and normal cleanup releases
members in reverse declaration order. Same field names or identical layout
do not make distinct declarations interchangeable. Inactive error storage
is zero and never unpacked as an owner. No stable binary ABI is claimed.

From the trusted SDK root, prepare separate scratch projects:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/record-result/bundle" -o "$work/bundle.morpkg"
"$SDK/moraine" package interface "$work/bundle.morpkg"
cp -R "$SDK/examples/record-result/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias bundle "$work/bundle.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Output:

```text
中文😀
values=2
tag=1
error=2
```

Optional deterministic Chinese project, same exact package (lower to new
source and explicitly lock, no implicit package update):

```sh
cp -R "$SDK/examples/record-result/zh-app" "$work/zh-app"
"$SDK/moraine" zh lower --project "$work/zh-app" "$work/zh-app/main.zh" > "$work/zh-app/main.mor"
"$SDK/moraine" package install --project "$work/zh-app" --alias bundle "$work/bundle.morpkg"
"$SDK/moraine" project lock --project "$work/zh-app"
"$SDK/moraine" zh run --project "$work/zh-app" --locked "$work/zh-app/main.zh"
```

Expected two lines: 批次包含两个元素 / 失败结果已清理.
The Chinese example names the package's public native record type, matches
and rewraps it, and calls its real typed count API. It does not declare
arbitrary owned records or expose all field/index operations in Chinese.
No external services or real user data.
