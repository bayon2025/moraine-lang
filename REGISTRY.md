# 签名网络仓库与 SDK 发布

[用户安装指南](INSTALL.md#网络安装) · [包管理](PACKAGES.md)

## 静态发布站点

当前构建器从同一份 SDK 生成安装首页、`install.sh` 和 [Web 手册](BACKEND-TUTORIAL.md) 的网页版本 `web.html`。整站一起部署，避免脚本和安装器版本错配。Bash / Zsh 快速命令信任 HTTPS 站点提供的脚本，脚本内的摘要用于核对下载的安装器，不能独立证明脚本来源。需要独立核验时，使用首页折叠区的手动流程，通过另一个可信渠道比对安装器摘要。两种方式都保留 SDK 和扩展签名检查，只为当前终端设置 PATH。

在线安装独立下载 SDK 核心、中文前端和签名扩展快照。后续 `moraine registry sync` 显式刷新包缓存，不修改项目锁。默认的 `moraine add web` 从已验证的快照取包并记录签名来源。可用 `moraine search --online` 先同步再搜索，或用 `moraine add web --online --dry-run` 同步并预览添加。预览会刷新缓存，项目保持不变。

站点可以托管在 GitHub Pages 的独立分支根目录。仅发布生成的静态文件，保留 `.nojekyll`，不要发布密钥目录或构建工作区。站点使用一个固定的 HTTPS 基地址，服务须支持直接 200、单一准确的 Content-Length 和 identity 编码。

维护者需要两个独立 Ed25519 私钥，存放在仓库外，仅本人可读。首次创建后请离线备份，续签时复用原密钥。以下命令只构建新目录。选择经过验证的平台，按需重复 `--platform`；给 `--vsix` 传入匹配的本地 VS Code 扩展可同时生成独立签名和下载链接。

~~~sh
KEYS="$HOME/.local/share/moraine/publisher"
EXPIRES="$(python3 -c 'import time; print(int(time.time())+80*86400)')"
./moraine release site --url https://bayon2025.github.io/moraine-lang \
  --sdk-key "$KEYS/sdk.pem" --registry-key "$KEYS/registry.pem" \
  --sequence 1 --expires "$EXPIRES" --platform darwin-x86_64 \
  --platform darwin-arm64 --platform linux-x86_64 -o dist/site-1
~~~

**在有效期结束前续签**。同一 SDK 版本请保持构建输入、压缩工具和生成的核心字节不变。下一次传入 `--previous dist/site-1 --sequence 2`，使用新到期时间和新输出目录。之后始终基于最近发布的完整站点继续。SDK 索引列出当前版本，回退使用已安装的历史版本。扩展仓库保留历史包，可添加多个 `--package /path/to/reviewed.morpkg`。复用已有名称与版本而内容不同会被拒绝。扩展包变更必须递增其包版本。新安装器有独立 SHA-256，发布前应通过受信渠道分发实际摘要和指纹。

站点 SDK 索引格式 2 固定核心 `.core` 和中文前端 `.zh` 的摘要，核心里的完整清单再次约束前端。只有全部通过后才进入自检。普通扩展仍是 `.morpkg`，不允许把可执行 Python 前端作为社区包注入。VSIX 为可选手动下载，不会自动安装。现有离线安装和手动签名索引格式 1 保持支持。

## 0.48 可信离线仓库与密钥生命周期

0.47 引入离线签名快照；0.48 增加密钥生命周期及独立回滚状态。以下基础演示仍使用同一 key。使用电脑已有 OpenSSL（支持 Ed25519；本版验证 OpenSSL 3）。普通项目/旧未签名包不需要 OpenSSL；仓库命令需要。以下离线流程不自动联网。

## 合成演示，勿将真实私钥加入项目

在 SDK 根运行。以下 key **仅为本地演示生成**，真实仓库由发布者在独立受保护的环境生成/保存私钥，消费者只接收公钥与独立可信渠道确认的指纹。不要把私钥放入源码、SDK、缓存、仓库、日志或上传给他人。

```sh
SDK="$(pwd)"
work="$(mktemp -d)"
chmod 700 "$work"
cp -R "$SDK/examples/package-resolver-demo" "$work/demo"
cd "$work"
openssl genpkey -algorithm Ed25519 -out demo-private.pem
chmod 600 demo-private.pem
openssl pkey -in demo-private.pem -pubout -out demo-public.pem
"$SDK/moraine" registry fingerprint --public-key demo-public.pem
# 演示：从上面输出人工复制完整 fingerprint；真实环境必须通过独立可信渠道核对。
read -r FINGERPRINT
"$SDK/moraine" registry trust --repo demo --public-key demo-public.pem --fingerprint "$FINGERPRINT" --trust trust.json
"$SDK/moraine" package pack --project demo/number-1 -o n1.morpkg
"$SDK/moraine" package pack --project demo/number-2 -o n2.morpkg
EXPIRES=$(python3 -c 'import time; print(int(time.time())+3600)')
"$SDK/moraine" registry sign --repo demo --sequence 1 --expires "$EXPIRES" --private-key demo-private.pem --output repo1 n1.morpkg
"$SDK/moraine" registry verify --trust trust.json --repository repo1
"$SDK/moraine" registry import --trust trust.json --repository repo1 --cache cache
"$SDK/moraine" package resolve --project demo/app --cache cache --trust trust.json
"$SDK/moraine" project lock --project demo/app
"$SDK/moraine" project run --locked --project demo/app # value=42

"$SDK/moraine" registry sign --repo demo --sequence 2 --expires "$EXPIRES" --private-key demo-private.pem --output repo2 n1.morpkg n2.morpkg
"$SDK/moraine" registry import --trust trust.json --repository repo2 --cache cache
"$SDK/moraine" package resolve --project demo/app --cache cache --trust trust.json
"$SDK/moraine" project run --locked --project demo/app # still value=42
"$SDK/moraine" package resolve --project demo/app --cache cache --trust trust.json --update
"$SDK/moraine" project lock --project demo/app
"$SDK/moraine" project run --locked --project demo/app # value=43
rm demo-private.pem
```

## 边界与威胁模型

- 签名覆盖 canonical JSON 索引、仓库 ID、sequence、expires（UTC Unix 秒），包名/精确版本/归档字节 SHA-256/包内容 SHA-256。独立 trust 使用 Ed25519 SPKI DER 公钥 SHA-256 指纹；不从仓库自动接受公钥。每次签名缓存 resolve 要求明确 --trust，错误不回退未签名。
- 128归档/32MiB，索引256KiB。只接受与签名索引完全一致的归档文件；拒绝额外路径、链接、同版本不同内容、跨仓库ID、错钥、错误签名。导入全量验证/暂存，合作锁内交换，失败尝试回滚；若回滚失败保留旧目录路径。已有 signed cache 必须同一 repo/key 验证，sequence 不得下降，同 seq 不同索引拒绝；新索引累计包含所有旧包，不允许删除或替换。即便旧签名过期可作为更新的历史证据，新索引必须未过期。库自身未签名即旧 local path，不能用 unsigned cache-add 混入。
- 防回滚仅在已接受状态保留、信任文件与系统时钟可信时成立。文件系统读写者可破坏/替换本机状态、删除或还原旧缓存；没有不可回滚硬件时钟/透明日志/在线见证，因此不能宣称抵抗本机同权限攻击或首次收到仍未过期旧索引。锁内归档来源 repo/fingerprint 固定，既有项目锁仍可使用已安装版本离线编译，即使签名索引后来过期；新 resolve/import 拒绝过期。此版无自动轮换、吊销、阈值签名、作者签名或远程获取/发布服务。
- 签名确认发布仓库与归档内容，不代表作者身份、代码质量、许可、无漏洞或程序安全。根项目 capability 审计仍有效，不自动授权、安装脚本或执行程序。密钥轮换/吊销、独立可信源管理与受控传输是后续开发，不默默升级信任。

## 0.48 密钥轮换、吊销和独立回滚状态

信任文件现在应放在缓存外的受保护独立目录，包含活动 key/epoch、已吊销指纹、全局序号 floor、已接受索引哈希和累积包记录。删除 cache **不会**清除 floor。旧0.47信任格式1使用 `registry upgrade-trust --trust trust.json --cache cache` 显式迁移已有缓存的已验签索引；无法恢复已经丢失的更早接受状态。新 trust 默认格式2。legacy 格式1索引视为epoch1，新索引使用签名覆盖 epoch。

沿用前面的临时演示（需尚保留演示签名私钥、且当前 sequence=2；请勿对真实密钥直接套用）：

```sh
openssl genpkey -algorithm Ed25519 -out second-private.pem
chmod 600 second-private.pem
openssl pkey -in second-private.pem -pubout -out second-public.pem
"$SDK/moraine" registry fingerprint --public-key second-public.pem
# 人工从独立可信渠道核对新指纹；演示读取该值。
read -r SECOND_FINGERPRINT
"$SDK/moraine" registry rotation-sign --repo demo --epoch 1 --old-private-key demo-private.pem --new-private-key second-private.pem --output rotation
"$SDK/moraine" registry rotate --trust trust.json --certificate rotation --fingerprint "$SECOND_FINGERPRINT"
"$SDK/moraine" registry sign --repo demo --epoch 2 --sequence 3 --expires "$EXPIRES" --private-key second-private.pem --output repo3 n1.morpkg n2.morpkg
"$SDK/moraine" registry import --trust trust.json --repository repo3 --cache cache
"$SDK/moraine" package resolve --project demo/app --cache cache --trust trust.json --update
"$SDK/moraine" project lock --project demo/app
"$SDK/moraine" project run --locked --project demo/app
```

旧 key 自动列入吊销集合；即便用旧私钥签更新后的 epoch/更高序号也不接受。正常轮换必须是双签并独立核对新指纹；若怀疑旧 key 失陷，不要接受它的签名来证明信任恢复。先 `registry revoke --trust trust.json --fingerprint "$SECOND_FINGERPRINT"` 禁用整个仓库，再从独立可信渠道获得第三方新公钥/新指纹，明确执行：

```sh
"$SDK/moraine" registry recover --trust trust.json --public-key independent-new-public.pem --fingerprint INDEPENDENT_SHA256 --confirm-recovery
```

没有独立可信来源就停止，不自动恢复。后续新 key 必须签当前epoch和**更高于过去的全局 sequence**索引，仍累计保留并重新认证过去已接受包。失陷曾经接受的内容不能由此魔法变回安全，需人工隔离/审查，必要时以新repo身份显式迁移。演示私钥用完删除，不上传。撤销与旋转是信任状态的高风险写操作，不由IDE自动进行。

floor 写入在缓存发布之前：暂存校验失败不前进，状态原子写/同步；若发布失败并恢复旧缓存，floor 已前进则旧缓存不再可解析。使用完全相同已接受签名快照重新 import 即恢复，不能退回旧序号。历史哈希仅用于检查被替换的旧缓存，不能被再次作为新安装来源。复制旧缓存或删除缓存都不重置独立 floor；但信任文件自身被删除/恢复旧备份、系统时间不可信、持久化硬件/同权限外部写入不受保障。历史与吊销列表各最多128项，满时拒绝继续扩展。无远程透明日志或在线恢复权威，未来再设计。旧已安装/锁定项目可继续离线构建；新解析/更新检查当前信任，继任者迁移需要显式 --update 后重新 lock。

## 0.49：显式 HTTPS 获取（未部署真实仓库）

仓库发布者将已经签名的快照目录放在自己明确授权的 HTTPS 静态文件来源；目录中只有 index.json、index.sig 和按 archive SHA256 命名的 .morpkg。获取方先独立核验 trust 公开密钥，已有格式2信任文件；不接受来源站点提供的自动信任。只有主动执行：

```sh
moraine registry fetch --url https://YOUR-AUTHORIZED-HOST/repository --trust /safe/trust.json --cache /safe/cache
moraine package resolve --project ./app --cache /safe/cache --trust /safe/trust.json
moraine project lock --project ./app
moraine project run --locked --project ./app
```

上述 YOUR-AUTHORIZED-HOST 是占位符，**不是已存在仓库**。导入新签名版本只更新缓存，普通 resolve 保留旧版本；明确 --update 并重新审阅/锁定后才改变项目依赖。未联网的 resolve/check/build/run/LSP 保持。签名仓库仍要求独立信任链，TLS 不给包授予能力或可信作者结论。

安全范围：
- TLS1.2+正常证书链/主机名验证，公开IPv4域名一次解析全部地址核验后固定一个地址连接，SNI保持原host。无代理、重定向、跨origin、凭证、query、fragment、任意下载 URL 或路径逃逸。普通公网模式拒绝非global地址、私网/元数据/回环/多播等；IPv6当前不支持。
- 用户可以明确提供 PEM CA 文件，程序只在此次 SSL context 使用，不安装系统 CA。为本地合成服务器测试，唯一私网例外是显式 --allow-loopback --ca-file CA.pem 加字面 URL https://127.0.0.1:PORT/repo，不能用 localhost 或其他私网地址。
- 仅读 GET 固定 index.json/index.sig 与签名中列出的摘要文件。先验签和 epoch/expiry/sequence floor，再下载归档；每响应200、唯一 Content-Length、拒绝转码/压缩，单包/总量上限、5秒 I/O timeout/60秒网络阶段 watchdog。不能替代 OS 防火墙或保证不可中断的系统调用硬实时；不信任/执行任何下载包。任何下载错误保留原缓存/信任/锁，全部验证通过后使用既有事务导入（发布失败精确重试）。
- 实际 Mac/Linux 测试使用临时自签 TLS 证书与独立 Ed25519 合成签名 key，未访问任何真实远程服务，测试私钥不发布或加入SDK。无远程发布/API服务、自动更新、登录或企业代理。生产级认证、可用性/镜像与签名基础设施仍需后续。

## 0.50：发布者静态快照（仅本地生成）

发布者使用独立于消费者/cache 的受保护 publisher.json，首次以 registry trust 固定仓库 ID、独立核对的 Ed25519 公钥指纹。私钥留在本机安全目录（普通文件权限0600）；静态快照绝不包含私钥、证书、信任文件或脚本。本命令不会上传、部署、联网或修改任何已有快照。

假设已经使用 package pack 生成 n1.morpkg / n2.morpkg，并已经独立建立 publisher.json，与前面 demo 相同仓库 ID：

    EXPIRES=$(python3 -c 'import time; print(int(time.time())+86400)')
    "$SDK/moraine" registry publish --repo demo --sequence 1 --expires "$EXPIRES" --private-key demo-private.pem --trust publisher.json --output snapshot1 n1.morpkg
    "$SDK/moraine" registry publish --repo demo --sequence 2 --expires "$EXPIRES" --private-key demo-private.pem --trust publisher.json --previous snapshot1 --output snapshot2 n2.morpkg

- 上一快照必须真实验签或与独立记录的已接受哈希相符；新快照自动累计上一快照归档，不需手动重复旧包。相同包名+版本绝不能替换内容；同序号不同索引、历史回滚、过期输出、错钥/仓库、重复目标路径均拒绝。只发布新目录，验证实际签名与全部归档后才前进独立 floor，再原子重命名目录。相同输入、密钥、epoch、序号和过期秒生成完全相同的索引/签名/归档。
- 轮换使用既有 rotation-sign / rotate 流程更新发布者独立信任；随后显式更高 sequence 与当前 key，旧快照仅作为历史证据，不重新信任旧 key。吊销后必须独立恢复才能发布。已有锁不受发布动作影响。
- 若 floor 已持久化但目录重命名失败，用相同序号、过期秒、原始包和上一快照重试到新目录，索引须与 floor 完全相同；不退回旧序号。如首次接续尚无本机 floor 的现有仓库，可以提供目前真实签名快照作为起点，但不可能凭空证明它是最新版本。完整信任状态丢失或被回滚、系统时间不可信、同权限文件系统攻击不在保证内。保护该状态并保留历史快照，防止多个独立发布者状态各自签发同序号。
- registry sign 仍是低层工具（不会追踪发布者历史）；正常发布使用 publish，不应绕开 publisher floor。此工具不处理 CDN/远端原子部署、远端并发作者、身份审核、权限授予、生产证书管理；须另行审批部署，绝不能把私钥上传静态服务。
- 静态输出恰好符合 0.49 HTTPS fetch 契约。消费者依旧从独立的 trust 文件验签和显式 fetch/resolve/lock。原生端到端测试通过合成 TLS 服务演示旧锁继续42、明确 update 后43。

## 社区包升级预审（0.147 起）

```sh
moraine registry review new.morpkg --previous old.morpkg --deny-new-capabilities
```

file_changes 和 pin_changes 分别列出源文件及依赖内容摘要的新增、删除和修改。启用 --deny-new-capabilities 时，如果新版本声明了额外权限，命令返回非零。未指定旧包时以空权限集比较。此检查只读取归档，不能替代来源签名验证或代码审查。

## 社区自助撤回

使用自己的签名仓库和发布者信任文件。沿用上方命令，在新序号加入撤回参数，无需再次提供归档。

    "$SDK/moraine" registry publish --repo demo --sequence 3 --expires "$EXPIRES" --private-key demo-private.pem --trust publisher.json --previous snapshot2 --output snapshot3 --withdraw number@1.1.0

签名记录保留归档和原摘要，withdrawn 为 true。消费者导入后不再搜索或解析该版本，已锁定的本地 vendor 需自行迁移。后续快照不能恢复同一版本。旧版客户端会拒绝新字段，需先升级。对照历史快照的签名、序号和摘要审计撤回。

## Intel 独立工具链的后续发布

0.161.0 的 Intel Mac 便携归档、归档摘要与签名、`install-portable-intel.sh`、脚本摘要与签名、`portable.html`、`portable-intel-provenance.json` 属于独立工具链发行资产。发布新源码 SDK 时必须保留这些和历史 SDK/VSIX 资产；不要把整站生成器输出直接覆盖删除。若 SDK 版本变化，要更新便携安装器的引导器 SHA-256 和目标 SDK 版本、重新签名脚本并同步摘要与手册；已经签名的便携归档无需重新打包，现有用户可执行 `moraine upgrade --online`。工具链升级或替换第三方工具必须重新完成来源、许可、签名和空 HOME 原生验证。签名 SDK 0.161.0 对应提交 778b2ba，独立发行和文档补充不重新签发同版本 SDK。
