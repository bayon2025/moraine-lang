# Owned results / 拥有结果

0.74 verifies a single concrete affine result type, `outcome<string_utf8,u8>`.
An independent package copies a bounded borrowed UTF-8 prefix, returns either
its newly owned text or a typed error (1 length exceeds input, 2 append failed:
invalid UTF-8, capacity or allocation failure). Ownership is transferred with
`move`, never copied. The consumer handles and drops the success branch or
propagates the scalar error. Empty valid text is allowed.

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/owned-result/text" -o "$work/text.morpkg"
"$SDK/moraine" package interface "$work/text.morpkg"
cp -R "$SDK/examples/owned-result/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias text "$work/text.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
"$SDK/moraine" zh run "$SDK/examples/owned-result/flow.zh"
```

Native output (combining accent is preserved):

```text
中文😀é
scalars=5
error=1
```

Chinese output is the first line. No filesystem input, model, network or
external business data. The root application explicitly declares heap and
stream output; installing a package does not grant capabilities.
