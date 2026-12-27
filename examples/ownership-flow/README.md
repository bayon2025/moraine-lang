# 条件分支的拥有资源 / Ownership flow

0.76 permits safe explicit consumption through if/else scopes. Returning
a success result from a conditional path can now move a resource declared in
the surrounding scope. Every continuing path must agree on live vs consumed.
Moving/freeing on only one continuing branch is an error; no runtime drop flag
or automatic copy. Loop bodies, match branch bodies and unsafe blocks remain
ownership barriers for outer values.

Real independent ordinary package and consumer:

```sh
SDK="$(pwd -P)"
work="$(mktemp -d)"
"$SDK/moraine" package pack --project "$SDK/examples/ownership-flow/routing" -o "$work/routing.morpkg"
"$SDK/moraine" package interface "$work/routing.morpkg"
cp -R "$SDK/examples/ownership-flow/app" "$work/app"
"$SDK/moraine" package install --project "$work/app" --alias routing "$work/routing.morpkg"
"$SDK/moraine" project lock --project "$work/app"
"$SDK/moraine" project run --locked --project "$work/app"
"$SDK/moraine" project test --locked --project "$work/app"
"$SDK/moraine" zh run "$SDK/examples/ownership-flow/flow.zh"
```

Native output: measured=5, discarded=0, error=2 (three lines).
The Chinese sample prints 成功路径保留资源 and 失败路径释放资源.
Both use the same compiler ownership logic, not an external allocator or AI.
Tests instrument actual LLVM output and the existing runtime to count
allocations and frees, including injected failures. Only normal control flow
is covered; traps or process termination do not promise cleanup.
