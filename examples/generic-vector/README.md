# Integer-domain vectors / 整数域参数化向量

One independent package implements a factory, maximum and writable first
element using explicit integer-domain generic functions. All fixed-width
integer types use one checked vector runtime with the actual element width.

```moraine
pub fn make<T:integer>(a:T,b:T)->outcome<vec<T>,u8>{
    using rows:vec<T> = vec::<T>();
    if !vec_push(rows,a){return err::<vec<T>,u8>(1u8);}
    if !vec_push(rows,b){return err::<vec<T>,u8>(1u8);}
    return ok::<vec<T>,u8>(move rows);
}
```

From the SDK root:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/generic-vector/provider" -o "$work/data.morpkg"
"$SDK/moraine" package interface "$work/data.morpkg"
cp -R "$SDK/examples/generic-vector/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
```

Expected: 18446744073709551615. The application really stores this 64-bit
unsigned value, also stores the signed 64-bit minimum/maximum and u16 data,
checks a typed pop, and changes a u64 element through a mutable view.

Deterministic Chinese, using the exact same generic package:

```sh
cp -R "$SDK/examples/generic-vector/zh-app" "$work/zh"
"$SDK/moraine" zh lower --project "$work/zh" "$work/zh/main.zh" > "$work/zh/main.mor"
"$SDK/moraine" package install --project "$work/zh" --alias data "$work/data.morpkg"
"$SDK/moraine" project lock --project "$work/zh"
"$SDK/moraine" zh run --project "$work/zh" --locked "$work/zh/main.zh"
```

Expected: 1, verifying the exact 64-bit unsigned maximum; no AI model or
network. The current domain is fixed-width integers, not an arbitrary T
container or an owning-object vector. Existing vec_u8, vec_i32, vec_u32
spelling and legacy byte vec_pop return type remain compatible.
