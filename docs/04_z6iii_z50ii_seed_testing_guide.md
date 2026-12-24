# Z6III 与 Z50II 种子机主只读探测指南 / Read-only seed testing

本轮只需一份 `probe_report.json`。已有两份独立的原厂 P0 备份可直接跳到第 3 步。全程不向机身 NOR 或 NAND 写入任何数据。开发版 SAPP 也有写入能力，请仅执行下列查询和读取命令。

## 1. 核对版本，在电脑上制卡

在相机「设定菜单 → 固件版本」核对机型与 C 版本。版本不符请停下，无需为本次探测升级或降级。表中链接指向尼康官方版本说明。

| 目标机身 | 在 [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore) 根目录只执行对应的一行 | 核对 `out/` 产物 | NOR 单元 |
| --- | --- | --- | --- |
| [Z6III C 2.01](https://downloadcenter.nikonimglib.com/en/download/fw/574.html) | `python3 scripts/build.py --model z6iii --dev-extract` | `SAPP-Z6III-*.bin` | 128 KiB |
| [Z50II C 1.11](https://downloadcenter.nikonimglib.com/en/download/fw/605.html) | `python3 scripts/build.py --model z50ii --dev-extract` | `SAPP-Z50II-*.bin` | 64 KiB |

1. 按上游说明准备 Ubuntu、AArch64 交叉编译器和 Python 依赖。确认所用上游版本支持对应机型和读取命令。SAPP 涉及底层硬件，遇到不确定的版本或操作请停止。
2. 准备已备份的独立存储卡，按[上游制卡规则](https://github.com/AnyZcam/ZFlashCli/blob/main/docs/GUIDE-PRODUCTION.md)核对 MBR 第一分区与 FAT32。在电脑上将对应文件复制到卡根目录并命名为 `SAPPLED.BIN`，只留一个匹配文件。
3. 保持稳定供电，关机插卡。Z6III 使用 CFexpress 槽 1，Z50II 使用 SD 卡。按 [ZFlashKit](https://github.com/AnyZcam/ZFlashKit) 对应机型图示按键开机进入 SAPP，再通过 USB 连接电脑。

## 2. 同机独立双读

在仓库旁新建私人目录 `seed/`，在其中新建空的 `backups/`。以下命令均在 `seed/` 中执行。将 `COM3` 换成实际端口，按需将 `ZFlashCli` 换成本机客户端名 `sapp`。先按[开发版指南](https://github.com/AnyZcam/ZFlashCli/blob/main/docs/GUIDE-DEV.md)查询设备。

```bash
ZFlashCli --tty COM3 hello
ZFlashCli --tty COM3 ver
```

确认机型正确、`dev_extract` 已启用且支持 `nor-pull` 后，连续读两次完整 NOR。每次都要成功结束，不能复制第一份充当第二份。

```bash
ZFlashCli --tty COM3 nor-pull 0 0x08000000 --out backups/P0_read1.bin
ZFlashCli --tty COM3 nor-pull 0 0x08000000 --out backups/P0_read2.bin
```

每份应为 134,217,728 字节。确认设备空闲后依上游说明退出。若读取中断，保持供电并先核实设备状态。

## 3. 离线探测，只分享 JSON

使用 Python 3.10+ 和 NumPy。按机型二选一，所有输出必须在仓库外。请使用示例中的中性文件名，报告保留输入文件名并去掉目录。

```bash
python ../FurryKON/furrykon_cli.py probe-expeed7 --model z6iii --p0 backups/P0_read1.bin --p0-second backups/P0_read2.bin --out-report probe_report.json
```

```bash
python ../FurryKON/furrykon_cli.py probe-expeed7 --model z50ii --p0 backups/P0_read1.bin --p0-second backups/P0_read2.bin --out-report probe_report.json
```

- 检查 `dual_read_identical` 为 `true`。同一文件或任意字节不一致都会失败。失败时不要使用旧报告。`target_fw` 是所选配置的目标版本，无法代替相机菜单核对。
- `pcnnp_containers` 记录模型及不可变指令骨架。`rank_tables` 记录符合 12 条概率曲线和门槛特征的候选，只有 `exact_z5ii_754_rank_match` 为 `true` 才确认与参考表逐字节相同。未找到匹配也有参考价值。
- EG 仅取 `[0x160000, 0x05980000)`，排除整个引导区（含逐机 DRAM 参数）和校准尾区（含 `0x06300000` 的序列号）。Z6III 优先使用已知长度，若后方有数据则采用 `trimmed_ff_span`。Z50II 直接剪掉末尾连续 `0xFF`。`trimmed_non_ff_len` 供对照小版本差异，推算长度不能用于恢复或刷写。
- 目前只有 Z5II 的 P0 已核实引导代码范围。Z6III、Z50II 等其他机型的 `bootloader_code_crc32` 均为 `null`，避免公开逐机参数的校验信息。
- **只将 `probe_report.json` 的文本发到 GitHub Discussions。绝不向 GitHub 或群聊上传 `P0_read1.bin`、`P0_read2.bin`、`stock_eg.bin`、模型或任何 `.bin`。** 标准错误流中的 `bootloader_full_crc32` 含逐机参数的校验信息，仅留本机。不要分享终端截图。

### 可选的本地导出

在上面对应命令末尾追加 `--out-eg stock_eg.bin`。若恰有一个 `compatible_with_v33c_weights` 为 `true` 的模型，可追加 `--out-stock-754 stock_754.bin`。两者都含原厂字节，只能私存。已有独立 EG 可用 `--eg stock_eg.bin` 替代两个 P0 参数，此时无法验证双读或输入来源，请勿使用手工截短的 P0。

```bash
python ../FurryKON/furrykon_cli.py build-model --stock-model stock_754.bin --out-dir model_build
```

若仅骨架匹配且容器摘要不同，复核报告后可追加 `--allow-compatible-header`。组装结果只供离线分析。

## 4. 两阶段适配计划

1. **Stage 1 · 0-code model-only**。验证原厂 754 模型或 5,681 条指令骨架，离线复核权重装配，不改代码或 UI。
2. **Stage 2 · Full Stage 2A/2B/2D + UI**。逐版本核对候选排序、动态 ROI、双眼切换与菜单。Z6III 需按 128 KiB 单元核对边界并用 `z63-qemu` 离线验证。Z50II 需按 64 KiB 单元检查 DX 裁切、坐标与眼框。两台机身均待独立实机验收。

## English summary

Check **Nikon Z6III C 2.01** or **Nikon Z50II C 1.11** in the camera menu. Build only the matching `--dev-extract` image above. Use the model-specific card and startup instructions, confirm the device and read capability, then run both `nor-pull` commands. Issue no camera writes. From a private folder beside the repository, run the matching `probe-expeed7` command and check `dual_read_identical`. Only share the text of `probe_report.json` after reviewing its input basename. Keep all binaries, terminal logs and the local boot CRC private. Stage 1 checks offline model assembly. Stage 2 needs separate firmware, UI and hardware validation.

[CC BY-NC-SA 4.0](../LICENSE) · [EXCEPTIONS.md](../EXCEPTIONS.md)
