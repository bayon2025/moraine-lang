# Contributing / 贡献

Use Python 3.11 or 3.12 and a supported native toolchain. The verified combinations and unsupported targets are in [VALIDATION.md](VALIDATION.md). Before submitting a change, run:

```sh
./moraine doctor
python3 -m unittest discover -s tests -v
python3 tools/sdk_smoke.py
```

Platform-specific tests may skip when GNU/Linux tooling or QEMU is unavailable; report what actually ran. Add a focused regression for behavior changes. SDK archives use an explicit file list; add necessary redistributable source deliberately and test `release build` and `release verify`. From a clean Git checkout run `python3 tools/release_preflight.py --tracked`; while developing with untracked new source, `--eligible` checks ordinary Git eligibility but is not CI evidence. Keep local outputs, private paths, unrelated experiments, secrets, and third-party binaries out of commits and releases.

Submit only material you have the right to contribute under the project's [Apache-2.0 license](LICENSE). If you include third-party work, identify the source, license, and notices so it can be reviewed; don't assume build dependencies are bundled.

请在合适平台运行测试并如实标注跳过项。不要提交本地缓存、机器路径、密钥、公司项目片段或工具链二进制。加入第三方材料前标明来源与许可，确认可分发。
