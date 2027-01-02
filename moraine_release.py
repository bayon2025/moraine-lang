"""Reproducible, offline source release archives and strict integrity checks."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
import tempfile
import zlib
import zipfile

ROOT=Path(__file__).resolve().parent
MANIFEST='RELEASE-MANIFEST.json'
FORMAT=1
MAX_FILES=1024  # 0.93 source inventory exceeds 512; fixed cap plus exact allowlist/byte limits.
MAX_FILE=2*1024*1024
MAX_DATA=16*1024*1024
MAX_TAR=32*1024*1024
MAX_GZIP=16*1024*1024
VERSION_RE=re.compile(r'[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?\Z')
# Deliberate source-only release contents; no directory walk, caches, vendor installs,
# generated images, lockfiles, local user documents, or historical dist artifacts.
REQUIRED=frozenset("""
examples/zh-systems/box.zh
examples/zh-systems/transfer.zh
examples/zh-systems/single-cancel.zh
examples/zh-systems/schedule.zh
examples/zh-systems/generic-owner.zh
examples/zh-systems/try-owner.zh
examples/cabi/main.zh
examples/cabi/main.mor
examples/cabi/measure.c
examples/cabi/measure.mor
examples/zh-systems/send.zh
examples/zh-systems/receive.zh
examples/zh-systems/session.zh
examples/zh-systems/records.zh
examples/zh-systems/pipeline.zh
examples/zh-systems/transform.zh
examples/zh-systems/batch.zh
examples/zh-systems/borrow-owner.zh
examples/zh-systems/queue.zh
examples/zh-systems/cancel.zh
examples/zh-systems/provider.zh
examples/zh-systems/consumer.zh
examples/zh-systems/priority.zh
examples/zh-systems/async.zh
examples/zh-systems/channel.zh
examples/zh-systems/defer.zh
examples/zh-systems/pipe.zh
examples/zh-systems/policy.mor
examples/zh-systems/consumer.mor
stdlib/vector.mor
examples/zh-systems/vector.zh
tests/test_language_stage.py
examples/zh-systems/rules.zh
examples/zh-systems/rules.mor
examples/zh-systems/buttons.zh
examples/zh-systems/controls.zh
examples/zh-systems/network.zh
examples/zh-systems/tasks.zh
examples/zh-systems/options.zh
examples/zh-systems/README.md
examples/zh-systems/files.zh
examples/zh-systems/process.zh
tests/test_zh_systems.py
examples/systems/bench.go
examples/systems/bench.mor
examples/systems/bench.rs
examples/systems/compare.py
examples/systems/consumer.c
examples/systems/portable.mor
examples/systems/targets.json
examples/systems/buttons.mor
examples/systems/native.c
examples/systems/native.py
examples/systems/network.mor
examples/systems/tasks.mor
examples/systems/options.mor
examples/systems/traits.mor
examples/systems/collections.mor
examples/systems/process.mor
examples/systems/README.md
examples/systems/files.mor
tests/test_systems.py
moraine
moraine.py
moraine_online.py
tests/test_online_site.py
tools/site.html
moraine_capabilities.py
moraine_bare.py
moraine_doctor.py
moraine_fmt.py
moraine_llvm.py
moraine_lsp.py
moraine_packages.py
moraine_archive.py
moraine_deps.py
moraine_dev.py
tests/test_dev.py
moraine_web.py
moraine_deploy.py
moraine_storage.py
examples/web/provider/web.mor
examples/web/responses.zh
tests/test_sdk_responses.py
examples/web/provider/moraine.json
examples/web/zh-app/main.zh
examples/web/zh-app/moraine.json
examples/web/admin/main.zh
examples/web/office/files.zh
examples/web/office/index.html
examples/web/admin/routes.json
examples/web/admin/models.json
examples/web/admin/moraine.json
examples/web/shop/main.zh
examples/web/shop/routes.json
examples/web/shop/models.json
examples/web/shop/moraine.json
examples/web/README.md
tests/test_web.py
tests/test_admin.py
tests/test_backend_labs.py
examples/backend-labs/compare.py
examples/backend-labs/http_compare.py
examples/backend-labs/create.py
examples/backend-labs/measure.py
examples/backend-labs/sustained.py
examples/backend-labs/service.zh
examples/backend-labs/tickets.zh
examples/backend-labs/tickets.json
examples/backend-labs/budget.zh
examples/backend-labs/budget.json
examples/backend-labs/README.md
tests/test_deploy.py
moraine_orm.py
examples/orm/models.json
examples/orm/runtime.mor
examples/orm/zh-app/main.zh
examples/orm/zh-app/moraine.json
examples/orm/README.md
tests/test_orm.py
tests/test_orm_relations.py
tests/test_zh_transactions.py
tests/test_web_pagination.py
tests/test_sdk_online.py
tests/test_deps.py
moraine_interface.py
moraine_cabi.py
moraine_resolve.py
moraine_registry.py
moraine_fetch.py
moraine_release.py
moraine_skill.py
skills/moraine/SKILL.md
skills/moraine/manifest.json
tests/test_skill.py
moraine_sdk.py
moraine_version.py
moraine_frontends.py
extensions/zh/frontend.py
LICENSE
THIRD_PARTY_NOTICES.md
CONTRIBUTING.md
SECURITY.md
README.md
ROADMAP.md
CHINESE.md
INSTALL.md
USER-MANUAL.md
STANDARD-LIBRARY.md
REGISTRY.md
START.md
IDE.md
SPEC.md
TOUR.md
BOOT.md
KERNEL.md
SDK.md
PACKAGES.md
tools/sdk_smoke.py
tools/linux_validate.py
tools/install_sdk.py
tools/quickstart.py
tests/test_quickstart.py
tests/test_logic.py
tests/test_loop_control.py
tests/test_rest_http.py
tests/test_http_query.py
tests/test_json64.py
GETTING-STARTED.md
BACKEND-TUTORIAL.md
tools/release_preflight.py
INSTALL.en.md
tests/test_release_preflight.py
bare/kernel-x86.S
bare/linux-x86_64.S
bare/multiboot-x86.S
bare/multiboot-x86.ld
bare/serial-i386.inc
bare/user-app.S
bare/user-app.ld
stdlib/core.mor
stdlib/fs.mor
stdlib/ws.mor
stdlib/ws.c
examples/systems/websocket.mor
stdlib/host.c
stdlib/http.mor
stdlib/io.mor
stdlib/cli.mor
stdlib/json.mor
stdlib/net.mor
stdlib/stats.mor
stdlib/text.mor
stdlib/path.mor
stdlib/bytes.mor
stdlib/checksum.mor
stdlib/hash.mor
stdlib/time.mor
stdlib/utf8.mor
stdlib/vector.c
stdlib/map.c
stdlib/textmap.c
stdlib/task.c
editors/README.md
editors/vscode/language-configuration.json
editors/vscode/zh-language-configuration.json
editors/vscode/package.json
editors/vscode/.vscodeignore
editors/vscode/LICENSE
editors/vscode/README.md
editors/vscode/extension.js
editors/vscode/policy.js
editors/vscode/policy.test.js
editors/vscode/extension.test.js
editors/vscode/package-lock.json
editors/vscode/syntaxes/moraine.tmLanguage.json
editors/vscode/syntaxes/moraine-zh.tmLanguage.json
examples/boot-files/binary.bin
examples/boot-files/empty.bin
examples/boot-files/sample.txt
examples/borrow-packet/host.c
examples/borrow-packet/main.mor
examples/borrow-packet/packets.mor
examples/callback.mor
examples/core-stats/main.mor
examples/core-target.mor
examples/count-newlines.mor
examples/editor-demo/main.mor
examples/editor-demo/moraine.json
examples/editor-demo/score.mor
examples/freestanding-boot/checksum.mor
examples/freestanding-boot/main.mor
examples/freestanding.mor
examples/host.c
examples/kernel-console/boot-archive.mor
examples/kernel-console/main.mor
examples/kernel-console/memory-map.mor
examples/kernel-console/user.mor
examples/morconfig/fixtures/sample.txt
examples/morconfig/main.mor
examples/morconfig/moraine.json
examples/morcopy/main.mor
examples/morcopy/moraine.json
examples/morfind/fixtures/sample/README.md
examples/morfind/fixtures/sample/src/中文 日志.txt
examples/morfind/fixtures/sample/日志目录/other.txt
examples/morfind/format.mor
examples/morfind/main.mor
examples/mordirstat/main.mor
examples/morproduce/main.mor
examples/morupdate/main.mor
examples/morupdate/moraine.json
examples/morproduce/moraine.json
examples/mordirstat/moraine.json
examples/mordirstat/fixtures/中文.txt
examples/mordirstat/fixtures/second.txt
examples/mordirstat/fixtures/skip.log
examples/mordebug/main.mor
examples/mordebug/math.mor
examples/mordebug/moraine.json
examples/morbatch/main.mor
examples/morbatch/moraine.json
examples/morpipe/main.mor
examples/morpipe/resources.mor
examples/morpipe/moraine.json
examples/morcommand/main.mor
examples/morcommand/command.mor
examples/morcommand/moraine.json
examples/morstate/main.mor
examples/morstate/machine.mor
examples/morstate/moraine.json
examples/mortags/main.mor
examples/mortags/moraine.json
examples/morcount/main.mor
examples/morcount/moraine.json
examples/morstring/main.mor
examples/morinspect/main.mor
examples/morpacket/main.mor
examples/morcodec/main.mor
examples/morcodec/moraine.json
examples/zh-direct-stdlib/README.md
examples/zh-direct-stdlib/codec.zh
examples/zh-direct-stdlib/http.zh
examples/zh-direct-stdlib/json.zh
examples/zh-direct-stdlib/sqlite.zh
examples/zh-direct-stdlib/mysql-api.zh
examples/zh-http-demo/app/moraine.json
examples/zh-http-demo/app/main.zh
examples/zh-http-demo/petapi/moraine.json
examples/zh-http-demo/petapi/api.mor
examples/zh-module-library/README.md
examples/zh-module-library/lib.zh
examples/zh-module-library/pricing.json
examples/zh-module-library/main.zh
examples/zh-package-demo/app/moraine.json
examples/zh-package-demo/app/main.zh
examples/zh-package-demo/petmath/moraine.json
examples/zh-package-demo/petmath/math.mor
examples/chinese/hello.zh
examples/chinese/records.zh
examples/chinese/collections.zh
examples/chinese/filter.zh
examples/chinese/objects.zh
examples/mortextout/main.mor
examples/mortextout/moraine.json
examples/chinese/sum.zh
examples/chinese/branch.zh
examples/chinese/pet-state.zh
examples/zh-text-input/README.md
examples/package-interface/README.md
examples/package-interface/baseline/moraine.json
examples/package-interface/baseline/measure.mor
examples/package-interface/compatible/moraine.json
examples/package-interface/compatible/measure.mor
examples/package-interface/breaking/moraine.json
examples/package-interface/breaking/measure.mor
examples/package-interface/consumer/moraine.json
examples/package-interface/consumer/main.mor
examples/zh-text-input/app/main.zh
examples/zh-text-input/app/moraine.json
examples/zh-text-input/textcheck/check.mor
examples/zh-text-input/textcheck/moraine.json
examples/zh-text-input/textmeasure/measure.mor
examples/zh-text-input/textmeasure/moraine.json
examples/pet-window/build.py
examples/pet-window/PetWindow.swift
examples/pet-window/README.md
APP-VALIDATION.md
examples/mormulti/main.mor
examples/mormulti/math.mor
examples/mormulti/moraine.json
examples/morcompose/main.mor
examples/morcompose/math.mor
examples/morcompose/moraine.json
examples/morfloat/main.mor
examples/morfloat/moraine.json
examples/morstreamcopy/main.mor
examples/morstreamcopy/moraine.json
examples/morrecords/main.mor
examples/morrecords/moraine.json
examples/morrecords/fixtures/sample.txt
examples/morrecords/fixtures/empty.txt
examples/morhash/main.mor
examples/morhash/moraine.json
examples/morhash/fixtures/abc.txt
examples/morhash/fixtures/empty.txt
examples/morpacket/moraine.json
examples/morinspect/moraine.json
examples/morstring/moraine.json
examples/morsort/main.mor
examples/morsort/sort.mor
examples/morsort/moraine.json
examples/morgeneric/main.mor
examples/morgeneric/math.mor
examples/morgeneric/moraine.json
examples/morfind/moraine.json
examples/morlog/fixtures/sample.txt
examples/morresult/main.mor
examples/morresult/config.mor
examples/morresult/moraine.json
examples/morresult/fixtures/valid.json
examples/morresult/fixtures/missing.json
examples/morresult/fixtures/invalid.json
examples/morresult/fixtures/range.json
examples/morresult/fixtures/duplicate.json
examples/morjson/main.mor
examples/morjson/moraine.json
examples/morjson/fixtures/sample.json
examples/morjson/fixtures/invalid.json
examples/morlog/main.mor
examples/morlog/moraine.json
examples/morserve/http.mor
examples/morserve/main.mor
examples/morserve/moraine.json
examples/morvec/main.mor
examples/morvec/moraine.json
examples/morvec/fixtures/sample.txt
examples/morutf8/main.mor
examples/morutf8/moraine.json
examples/morutf8/fixtures/sample.txt
examples/morutf8/fixtures/invalid.bin
examples/mortask/main.mor
examples/mortask/math.mor
examples/mortask/moraine.json
examples/morstat/fixtures/empty.txt
examples/morstat/fixtures/letters.txt
examples/morstat/main.mor
examples/morstat/moraine.json
examples/owned-buffer-host.c
examples/owned-buffer.mor
examples/package-demo/main.mor
examples/package-demo/moraine.json
examples/package-archive-demo/offset/moraine.json
examples/package-archive-demo/offset/offset.mor
examples/package-archive-demo/math/moraine.json
examples/package-archive-demo/math/math.mor
examples/package-archive-demo/app/moraine.json
examples/package-archive-demo/app/main.mor
examples/package-resolver-demo/number-1/moraine.json
examples/package-resolver-demo/number-1/number.mor
examples/package-resolver-demo/number-2/moraine.json
examples/package-resolver-demo/number-2/number.mor
examples/package-resolver-demo/app/moraine.json
examples/package-resolver-demo/app/main.mor
examples/morreport/report/moraine.json
examples/morreport/report/report.mor
examples/morreport/app/moraine.json
examples/morreport/app/main.mor
examples/morapi/square/moraine.json
examples/morapi/square/square.mor
examples/morapi/app/moraine.json
examples/morapi/app/main.mor
examples/morcalc/math/moraine.json
examples/morcalc/math/math.mor
examples/morcalc/library/moraine.json
examples/morcalc/library/lib.mor
examples/morcalc/consumer.c
examples/package-demo/user.mor
examples/package-demo/vendor/math/math.mor
examples/package-demo/vendor/math/moraine.json
examples/package-demo/vendor/math/vendor/offset/moraine.json
examples/package-demo/vendor/math/vendor/offset/offset.mor
examples/pcm-peak-host.c
examples/pcm-peak.mor
examples/pcm-peak.py
examples/resource-report/host.c
examples/resource-report/main.mor
examples/resource-report/score.mor
examples/save-packet-host.c
examples/save-packet.mor
examples/sdk.json
examples/stream-stat/main.mor
examples/user-apps/abi.mor
examples/user-apps/archive-abi.mor
examples/user-apps/archive-deny.mor
examples/user-apps/cat.mor
examples/user-apps/count.mor
examples/user-apps/hello.mor
examples/user-apps/probe.mor
examples/user-apps/stat.mor
tests/test_bare.py
tests/test_bare_app.py
tests/test_bare_archive.py
tests/test_capabilities.py
tests/test_compiler.py
tests/test_compiler_stress.py
tests/test_doctor.py
tests/test_formatter.py
tests/test_hosted_io.py
tests/test_generics.py
tests/test_fs_tools.py
tests/test_dir_content.py
tests/test_atomic_files.py
tests/test_atomic_update.py
tests/test_kernel.py
tests/test_kernel_boot_archive.py
tests/test_kernel_memory_map.py
tests/test_lsp.py
tests/test_cli_layers.py
tests/test_http_api.py
tests/test_cabi_library.py
tests/test_json.py
tests/test_json_utf8_member.py
tests/test_net.py
tests/test_packages.py
tests/test_package_archive.py
tests/test_package_resolve.py
tests/test_registry.py
tests/test_registry_fetch.py
tests/test_parallel.py
tests/test_project_init.py
tests/test_sdk_profiles.py
tests/test_sdk_smoke.py
tests/test_text_tools.py
tests/test_time_path_text.py
tests/test_bytes.py
tests/test_codec.py
tests/test_zh_http.py
tests/test_zh_state.py
tests/test_text_input.py
tests/test_package_interface.py
tests/test_owned_outcome.py
tests/test_vector_outcomes.py
tests/test_ownership_flow.py
tests/test_record_outcomes.py
tests/test_enum_errors.py
examples/typed-error/README.md
examples/typed-error/app/main.mor
examples/typed-error/app/moraine.json
examples/typed-error/provider/data.mor
examples/typed-error/provider/moraine.json
examples/typed-error/zh-app/main.zh
examples/typed-error/zh-app/moraine.json
examples/payload-error/README.md
examples/payload-error/app/main.mor
examples/payload-error/app/moraine.json
examples/payload-error/provider/data.mor
examples/payload-error/provider/moraine.json
examples/payload-error/zh-app/main.zh
examples/payload-error/zh-app/moraine.json
tests/test_try_result.py
examples/try-result/README.md
examples/try-result/app/main.mor
examples/try-result/app/moraine.json
examples/try-result/provider/data.mor
examples/try-result/provider/moraine.json
examples/try-result/zh-app/main.zh
examples/try-result/zh-app/moraine.json
tests/test_nested_owned.py
examples/nested-record/README.md
examples/nested-record/app/main.mor
examples/nested-record/app/moraine.json
examples/nested-record/provider/data.mor
examples/nested-record/provider/metrics.mor
examples/nested-record/provider/moraine.json
examples/nested-record/zh-app/main.zh
examples/nested-record/zh-app/moraine.json
tests/test_mixed_owned.py
examples/mixed-record/README.md
examples/mixed-record/app/main.mor
examples/mixed-record/app/moraine.json
examples/mixed-record/provider/data.mor
examples/mixed-record/provider/metrics.mor
examples/mixed-record/provider/moraine.json
examples/mixed-record/zh-app/main.zh
examples/mixed-record/zh-app/moraine.json
tests/test_record_borrow.py
examples/borrow-record/README.md
examples/borrow-record/app/main.mor
examples/borrow-record/app/moraine.json
examples/borrow-record/provider/data.mor
examples/borrow-record/provider/metrics.mor
examples/borrow-record/provider/moraine.json
examples/borrow-record/zh-app/main.zh
examples/borrow-record/zh-app/moraine.json
tests/test_generic_vector.py
examples/generic-vector/README.md
examples/generic-vector/app/main.mor
examples/generic-vector/app/moraine.json
examples/generic-vector/provider/data.mor
examples/generic-vector/provider/moraine.json
examples/generic-vector/zh-app/main.zh
examples/generic-vector/zh-app/moraine.json
tests/test_text_vector.py
examples/text-vector/README.md
examples/text-vector/app/main.mor
examples/text-vector/app/moraine.json
examples/text-vector/provider/data.mor
examples/text-vector/provider/moraine.json
examples/text-vector/zh-app/main.zh
examples/text-vector/zh-app/moraine.json
tests/test_task_group.py
examples/task-group/README.md
examples/task-group/app/main.mor
examples/task-group/app/moraine.json
examples/task-group/provider/data.mor
examples/task-group/provider/moraine.json
examples/task-group/zh-app/main.zh
examples/task-group/zh-app/moraine.json
examples/json-service/README.md
examples/json-service/app/main.mor
examples/json-service/app/moraine.json
examples/json-service/provider/api.mor
examples/json-service/provider/moraine.json
examples/json-service/zh-app/main.zh
examples/json-service/zh-app/moraine.json
tests/test_http_json.py
tests/test_incremental_http.py
stdlib/sqlite.mor
stdlib/sqlite.c
stdlib/sqlite_abi.h
examples/sqlite-records/README.md
examples/sqlite-records/app/moraine.json
examples/sqlite-records/app/main.mor
examples/sqlite-records/provider/moraine.json
examples/sqlite-records/provider/records.mor
examples/sqlite-records/zh-app/moraine.json
examples/sqlite-records/zh-app/main.zh
tests/test_sqlite.py
stdlib/jsonwrite.mor
examples/record-crud/README.md
examples/vue-records/README.md
examples/vue-records/bridge.mjs
examples/vue-records/package.json
examples/vue-records/package-lock.json
examples/vue-records/vite.config.js
examples/vue-records/index.html
examples/vue-records/src/main.js
examples/vue-records/src/App.vue
examples/vue-records/src/style.css
examples/vue-records/test_e2e.py
examples/record-crud/app/moraine.json
examples/record-crud/app/main.mor
examples/record-crud/provider/moraine.json
examples/record-crud/provider/api.mor
examples/record-crud/provider/storage.mor
examples/record-crud/zh-app/moraine.json
examples/record-crud/zh-app/main.zh
examples/record-crud/zh-dev-app/main.zh
examples/record-crud/zh-dev-app/moraine.json
examples/record-crud/zh-rest-dev-app/main.zh
examples/record-crud/zh-rest-dev-app/moraine.json
tests/test_record_crud.py
stdlib/httpclient.c
stdlib/httpclient.mor
examples/http-client/README.md
examples/http-client/fixture.py
examples/http-client/app/moraine.json
examples/http-client/app/main.mor
examples/http-client/provider/moraine.json
examples/http-client/provider/api.mor
examples/http-client/zh-app/moraine.json
examples/http-client/zh-app/main.zh
tests/test_http_client.py
tests/test_async_http_client.py
examples/model-client/README.md
examples/model-client/fixture.py
examples/model-client/app/moraine.json
examples/model-client/app/main.mor
examples/model-client/provider/moraine.json
examples/model-client/provider/chat.mor
examples/model-client/zh-app/moraine.json
examples/model-client/zh-app/main.zh
tests/test_model_client.py
stdlib/mysql.c
stdlib/mysql.mor
stdlib/mysql_sql.c
stdlib/mysql_sql.h
examples/mysql-records/README.md
examples/mysql-records/fixture.py
examples/mysql-records/app/moraine.json
examples/mysql-records/app/main.mor
examples/mysql-records/provider/moraine.json
examples/mysql-records/provider/records.mor
examples/mysql-records/zh-app/moraine.json
examples/mysql-records/zh-app/main.zh
tests/test_mysql.py
stdlib/desktop.c
stdlib/desktop_abi.h
stdlib/desktop.mor
examples/desktop-canvas/README.md
examples/desktop-canvas/provider/moraine.json
examples/desktop-canvas/provider/canvas.mor
examples/desktop-canvas/app/moraine.json
examples/desktop-canvas/app/main.mor
examples/desktop-canvas/zh-app/moraine.json
examples/desktop-canvas/zh-app/main.zh
tests/test_desktop.py
tests/test_desktop_image.py
examples/configured-desktop/README.md
examples/configured-desktop/fixture.py
examples/configured-desktop/settings/moraine.json
examples/configured-desktop/settings/settings.mor
examples/configured-desktop/pet/moraine.json
examples/configured-desktop/pet/pet.mor
examples/configured-desktop/app/moraine.json
examples/configured-desktop/app/main.mor
examples/configured-desktop/zh-app/moraine.json
examples/configured-desktop/zh-app/main.zh
tests/test_configured_desktop.py
stdlib/desktoptext.c
stdlib/desktoptext_abi.h
stdlib/desktoptext.mor
tests/test_desktoptext.py
examples/record-result/README.md
examples/record-result/app/main.mor
examples/record-result/app/moraine.json
examples/record-result/bundle/bundle.mor
examples/record-result/bundle/moraine.json
examples/record-result/zh-app/main.zh
examples/record-result/zh-app/moraine.json
examples/ownership-flow/README.md
examples/ownership-flow/flow.zh
examples/ownership-flow/app/main.mor
examples/ownership-flow/app/moraine.json
examples/ownership-flow/routing/routing.mor
examples/ownership-flow/routing/moraine.json
examples/vector-result/README.md
examples/vector-result/flow.zh
examples/vector-result/app/main.mor
examples/vector-result/app/moraine.json
examples/vector-result/series/series.mor
examples/vector-result/series/moraine.json
examples/owned-result/README.md
examples/owned-result/flow.zh
examples/owned-result/app/main.mor
examples/owned-result/app/moraine.json
examples/owned-result/text/text.mor
examples/owned-result/text/moraine.json
tests/test_pet_window.py
tests/test_zh_package.py
tests/test_zh_prepare.py
tests/test_zh_stdlib.py
tests/test_zh_text.py
tests/test_zh_text_helpers.py
tests/test_zh.py
tests/test_multi_generic.py
tests/test_composition.py
tests/test_float.py
tests/test_streamcopy.py
tests/test_records.py
tests/test_hash.py
tests/test_utf8.py
tests/test_typed_outcome.py
tests/test_enums.py
tests/test_payload_enums.py
tests/test_owned_records.py
tests/test_maps.py
tests/test_textmaps.py
tests/test_strings.py
tests/test_vectors.py
tests/test_release.py
""".strip().splitlines())
OPTIONAL=frozenset({'VALIDATION.md','RELEASE.md'})
ALLOWED=REQUIRED|OPTIONAL


def require(condition,message):
    if not condition:raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalized_mode(path):
    return 0o755 if path=='moraine' else 0o644


def valid_version(version):
    return isinstance(version,str) and VERSION_RE.fullmatch(version)


def source_version(blob):
    text=blob.decode('utf-8')
    match=re.search(r"^VERSION\s*=\s*['\"]([0-9.]+)['\"]\s*$",text,re.M)
    require(match is not None and valid_version(match[1]),'invalid release source version')
    return match[1]


def canonical_json(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')


def parse_json(blob):
    def unique(pairs):
        result={}
        for key,value in pairs:
            require(key not in result,'duplicate release manifest key')
            result[key]=value
        return result
    def nonfinite(value):raise ValueError('invalid release manifest number')
    try:return json.loads(blob.decode('utf-8'),object_pairs_hook=unique,parse_constant=nonfinite)
    except RecursionError:raise ValueError('release manifest nesting exceeds limit') from None


def read_file(root,path,limit):
    parts=Path(path).parts
    require(parts and not Path(path).is_absolute() and all(p not in ('','.','..') for p in parts),'invalid release input path')
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
        source=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        with os.fdopen(source,'rb') as stream:
            info=os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink==1,'release input is not a regular non-linked file: '+str(path))
            data=stream.read(limit+1)
        require(len(data)<=limit,'release input exceeds byte limit: '+str(path))
        return data
    finally:os.close(fd)


def manifest_for(version,files):
    return {'format':FORMAT,'version':version,'files':[
        {'path':name,'mode':normalized_mode(name),'size':len(data),'sha256':sha(data)}
        for name,data in sorted(files.items())]}


def tar_bytes(version,files,manifest):
    prefix='moraine-'+version+'/'
    all_files={**files,MANIFEST:manifest}
    sink=io.BytesIO()
    with tarfile.open(fileobj=sink,mode='w',format=tarfile.USTAR_FORMAT) as archive:
        for name,data in sorted(all_files.items()):
            entry=tarfile.TarInfo(prefix+name)
            entry.type=tarfile.REGTYPE
            entry.size=len(data)
            entry.mode=normalized_mode(name)
            entry.uid=entry.gid=entry.mtime=0
            entry.uname=entry.gname=''
            archive.addfile(entry,io.BytesIO(data))
    result=sink.getvalue()
    require(len(result)<=MAX_TAR,'release tar exceeds size limit')
    return result


def gzip_bytes(data):
    sink=io.BytesIO()
    with gzip.GzipFile(filename='',fileobj=sink,mode='wb',compresslevel=9,mtime=0) as output:
        output.write(data)
    result=sink.getvalue()
    require(len(result)<=MAX_GZIP,'release gzip exceeds size limit')
    return result


def decode_gzip(data):
    require(10<=len(data)<=MAX_GZIP and data[:4]==b'\x1f\x8b\x08\x00' and data[4:8]==b'\x00'*4,
            'release must use a single gzip stream with zero timestamp and no extra fields')
    try:
        decoder=zlib.decompressobj(31)
        raw=decoder.decompress(data,MAX_TAR+1)
    except zlib.error:raise ValueError('invalid gzip release') from None
    require(len(raw)<=MAX_TAR and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
            'truncated, oversized or multiple gzip streams')
    return raw


ZH_PATH="extensions/zh/frontend.py"

def verified_payload(data, *, zh=None):
    raw=decode_gzip(data)
    files={};version=None;total=0;manifest=None
    try:
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
            for member in archive:
                require(len(files)+(manifest is not None)<MAX_FILES,'release exceeds file count limit')
                name=member.name
                prefix,separator,path=name.partition('/')
                require(separator and prefix.startswith('moraine-') and valid_version(prefix.removeprefix('moraine-')),
                        'invalid release archive prefix')
                found=prefix.removeprefix('moraine-')
                if version is None:version=found
                require(found==version and path in (ALLOWED|{MANIFEST}),
                        'unexpected, absolute or traversal release path: '+name)
                require(path not in files and not (path==MANIFEST and manifest is not None),'duplicate release member: '+path)
                require(member.type==tarfile.REGTYPE and member.mode==normalized_mode(path) and
                        member.uid==member.gid==member.mtime==0 and not member.uname and not member.gname and
                        not member.linkname and not member.pax_headers and not member.sparse,
                        'release member is not normalized regular data: '+path)
                require(0<=member.size<=MAX_FILE,'release member exceeds size limit')
                total+=member.size
                require(total<=MAX_DATA,'release payload exceeds size limit')
                stream=archive.extractfile(member)
                require(stream is not None,'release data missing')
                content=stream.read(member.size+1)
                require(len(content)==member.size,'truncated release member')
                if path==MANIFEST:manifest=content
                else:files[path]=content
    except (tarfile.TarError,EOFError) as error:raise ValueError('invalid release tar: '+str(error)) from None
    # Online format 2 transports the executable frontend separately. The core
    # retains the complete manifest, so its digest pins the frontend as well.
    if zh is not None:
        require(ZH_PATH not in files and 0<len(zh)<=MAX_FILE and total+len(zh)<=MAX_DATA
                and len(files)+2<=MAX_FILES,'invalid detached Chinese frontend')
        files[ZH_PATH]=zh
    require(version is not None and manifest is not None and REQUIRED<=files.keys(),'release manifest or required source files missing')
    require(source_version(files['moraine_version.py'])==version,'release source version does not match archive version')
    expected=manifest_for(version,files)
    declared=parse_json(manifest)
    require(declared==expected and manifest==canonical_json(expected),'release manifest or file digest mismatch')
    # Exact canonical tar comparison rejects hidden extension records, alternate names,
    # changed metadata/padding, and ignored trailing records even if a tar parser accepts them.
    transported=files if zh is None else {k:v for k,v in files.items() if k!=ZH_PATH}
    require(raw==tar_bytes(version,transported,manifest),'release tar is noncanonical or contains hidden/trailing data')
    return {'version':version,'files':len(files),'sha256':sha(data)}, files


def verify_bytes(data):
    return verified_payload(data)[0]


SDK_MODULES=("moraine_release.py","moraine_fetch.py","moraine_packages.py","moraine_registry.py",
             "moraine_resolve.py","moraine_archive.py")

def build_installer(output, root=ROOT):
    output=Path(output).absolute()
    require(output.suffix=='.pyz', 'installer output must end in .pyz')
    require(not output.exists() and not output.is_symlink(), 'installer output already exists')
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        archive=Path(work)/'sdk.tar.gz'
        build_release(archive,root)
        data=archive.read_bytes()
        summary,files=verified_payload(data)
        staged=Path(work)/'installer.pyz'
        with zipfile.ZipFile(staged,'w') as bundle:
            for name,content in [('__main__.py',files['tools/install_sdk.py']),
                                 *((name,files[name]) for name in (*SDK_MODULES,'moraine_sdk.py')),
                                 ('sdk.tar.gz',data)]:
                bundle.writestr(zipfile.ZipInfo(name),content)
        digest=sha(staged.read_bytes())
        os.link(staged,output)
    return {'version':summary['version'],'installer':output,'sha256':digest}


def build_bootstrap(output,root=ROOT):
    """Small deterministic trusted installer; the remote SDK is not bundled."""
    root=Path(root).resolve(strict=True);output=Path(output).absolute()
    require(output.suffix==".pyz" and not output.exists() and not output.is_symlink(),
            "bootstrap output must be a new .pyz file")
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        staged=Path(work)/"bootstrap.pyz"
        files={"__main__.py":read_file(root,"moraine_sdk.py",MAX_FILE)}
        files.update({name:read_file(root,name,MAX_FILE) for name in (*SDK_MODULES,"moraine_online.py","moraine_sdk.py")})
        with zipfile.ZipFile(staged,"w") as bundle:
            for name,content in sorted(files.items()):
                bundle.writestr(zipfile.ZipInfo(name),content)
        digest=sha(staged.read_bytes());os.link(staged,output)
    return {"bootstrap":output,"sha256":digest}


def build_release(output,root=ROOT):
    root=Path(root).resolve(strict=True)
    output=Path(output).absolute()
    require(not output.is_symlink() and (not output.exists() or output.is_file()),'output must be a regular non-symlink file')
    require(output.resolve() not in {root/path for path in ALLOWED},'release output cannot overwrite an included source')
    files={};total=0
    for name in sorted(ALLOWED):
        try:content=read_file(root,name,MAX_FILE)
        except FileNotFoundError:
            if name in OPTIONAL:continue
            raise
        files[name]=content;total+=len(content)
        require(len(files)<MAX_FILES and total<=MAX_DATA,'release payload exceeds structural limits')
    version=source_version(files['moraine_version.py'])
    manifest=canonical_json(manifest_for(version,files))
    data=gzip_bytes(tar_bytes(version,files,manifest))
    summary=verify_bytes(data)
    with tempfile.TemporaryDirectory(prefix='.moraine-release-',dir=output.parent) as work:
        stage=Path(work)/'release.tar.gz'
        stage.write_bytes(data)
        os.replace(stage,output)
    return summary


def verify_release(path,expected_sha256=None):
    path=Path(path).absolute()
    data=read_file(path.parent.resolve(strict=True),path.name,MAX_GZIP)
    if expected_sha256 is not None:
        require(re.fullmatch(r'[0-9a-fA-F]{64}',expected_sha256) is not None,'invalid expected SHA-256')
        require(sha(data)==expected_sha256.lower(),'external SHA-256 mismatch')
    return verify_bytes(data)


def main(argv,root=None):
    if argv and argv[0]=="site":
        from moraine_online import publish_site
        return publish_site(argv[1:])
    if argv and argv[0]=="sign-sdk":
        from moraine_sdk import main as sdk_main
        return sdk_main(["sign",*argv[1:]])
    parser=argparse.ArgumentParser(prog='moraine release',description=__doc__)
    commands=parser.add_subparsers(dest='action',required=True)
    commands.add_parser("site",help="build a signed HTTPS installation site and extension registry (no upload)")
    build=commands.add_parser('build')
    build.add_argument('-o','--output',type=Path,required=True)
    installer=commands.add_parser('installer',help='build a standalone offline Python installer')
    installer.add_argument('-o','--output',type=Path,required=True)
    bootstrap=commands.add_parser("bootstrap",help="build a trusted version-pinned online SDK installer candidate")
    bootstrap.add_argument("-o","--output",type=Path,required=True)
    commands.add_parser("sign-sdk",help="locally sign SDK index with publisher key (no upload)")
    verify=commands.add_parser('verify')
    verify.add_argument('archive',type=Path)
    verify.add_argument('--sha256',help='Independently obtained expected archive SHA-256 (not a signature)')
    args=parser.parse_args(argv)
    try:
        if args.action=='verify':
            summary=verify_release(args.archive,args.sha256)
        else:
            builder={'installer':build_installer,'bootstrap':build_bootstrap,'build':build_release}[args.action]
            summary=builder(args.output,ROOT if root is None else root)
        print(' '.join(f'{key}={value}' for key,value in summary.items()))
        return 0
    except (OSError,ValueError,UnicodeError) as error:
        print('moraine release: '+str(error),file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main(sys.argv[1:]))
