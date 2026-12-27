# 拥有向量结果 / Owned vector results

The same affine result mechanism as 0.74 extends to exactly three existing
growable vector element types. No type conversion despite identical internal
descriptor layout. Error stays u8. Input copying is explicit in copy_bytes,
then ownership transfers without copying the allocation. The package is
ordinary source, not a compiler built-in.

From the SDK root, create a separate consumer:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/vector-result/series" -o "$work/series.morpkg"
"$SDK/moraine" package interface "$work/series.morpkg"
cp -R "$SDK/examples/vector-result/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias series "$work/series.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
"$SDK/moraine" zh run "$SDK/examples/vector-result/flow.zh"
```

Native output:

```text
bytes=3
signed=-2147483648,2147483647
unsigned=0,4294967295
error=1
```

Chinese output: 向量包含两个元素. The fixture tests 0/127/255 binary data,
signed/unsigned extreme values and typed error. The source project declares
heap and output, package heap; installing never grants capabilities.
