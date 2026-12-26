# Nikon Z5II (C 1.20) 零密钥备份、洁净组装、事务刷写与一键回滚安全手册

> **v1.4.0 适用范围** 仅支持 Z5II C 1.20（`Ver.01.20.i0`）且完整原厂 EG SHA-256 匹配的机身。地区名称不能保证兼容。引导区和尾部校准区不参与补丁。
> 在继续前请务必确认：
> 1. **固件版本**：进入相机「设定菜单 → 固件版本」，确认严格为 **`C 1.20`**。若低于 `1.20`（如 `1.00 / 1.10`），请先去尼康官网下载**精确为 `C 1.20`** 的官方固件按标准流程升级（注意：若未来官网已推出 `C 1.30+`，切勿误升超过 `1.20`）；若机身已高于 `1.20`，**请立即停止，切勿强刷或强行降级**。
> 2. **供电与存储卡** 使用充满电的电池或稳定的受控供电。备份存储卡并确认 MBR Entry 0 与 FAT32。刷写有导致设备无法启动的风险。

---

## 一、安全机制与回滚条件

1. **全程 0 解密密钥（路径 A）**：通过上游开源 `AnyZcam` 工具链（SAPP 服务启动模式）直接从自己相机读取明文 128 MiB SPI NOR 备份，不涉及任何尼康专有加密密钥。
2. **绝不触碰引导区、启动参数与校准区**：所有改动被构建脚本的显式硬门禁（不依赖 `assert`，不受 `python -O` 影响）死锁在 `EG` 主固件区（实际写入范围严格落于 NOR Units `22..1241`，远在安全窗 `22..1431` 内），**BootLoader & 逐机 DRAM 训练保存区（Units `0..21`）与传感器/镜头校准尾区（Units `1432..2047`）保持 0 字节改动**。
3. **NAND 事务级一键回滚（`SAPHIST2`）**：`ZFlashCore` 在写入 `.zplugin` 之前，会自动把即将被改写的每一个原厂 64 KiB NOR 单元备份到机身私密 NAND 历史区，且每块擦写前均经 `SCRATCH` 断电保护。仅当历史完整、与当前机身状态匹配且事务空闲时，才按第五节执行常规回滚。

---

## 二、准备上游开源工具链与制卡（Step 0）

随附的 `mksappatch.py` 基于 [ZFlashCore a4e9eb9](https://github.com/AnyZcam/ZFlashCore/blob/a4e9eb9/host/mksappatch.py)，含两处 Z5II C 1.20 扩展，即 `FW_VERSIONS` 和 NOR EG `EXTENTS`。公开载荷目录仍登记 C 1.10，设备端检查不能代替主机端完整 EG 哈希验证。升级工具链前应单独确认载荷兼容性。

> **⚠️ 上游 `ZFlashCore v0.2.1`（`a4e9eb9` / `41095cdf`）已知问题提醒（`archive=orphan`）**：
> 上游 `0.2.1` 放开了 `check` / `install` 的固件号匹配，允许刷入声明为 `C 1.20`（`0x00010014`）的 `.zplugin`，但 `payload/history_mixed.c:29` 仍残留 `m->firmware != dev->firmware`（Z5II 内置目录为 `C 1.10` / `0x0001000a`）。因此使用 `ZFlashCore 0.2.1` 成功安装并看到 `DONE PLUGIN active` 后，首次查询 `history` 会报 `HISTORY state=orphaned revertable=no`（`detail=10` / `archive=orphan`），导致常规 `revert` 暂时不可用。
> - **此时切勿惊慌，更不要执行 `history purge`**！若回读 NOR 完整 EG 与保护区哈希均匹配且已确认设备空闲，通常不影响正常开机（是否继续按现状使用及后续任何写入仍由你自行评估授权）；建议保留现有 NAND `SAPHIST2` 归档，等待上游 [AnyZcam/ZFlashCore#1](https://github.com/AnyZcam/ZFlashCore/issues/1) 修复并发布新版 SAPP 后，先只读核验 `history` 再执行常规 `revert`。
> - 若在上游修复前确需立即恢复原厂，请勿使用 `--force`，改用你提前切出并校验过的 `backups/stock_eg_c120.bin` 执行常规 `ZFlashCli flash eg`（覆盖完整 1,220 个 NOR 单元，默认流程成功后会清除 NAND 回滚历史，详见第五节应急恢复）。

构建产物为 `out/` 下的 `SAPP-Z5II-*.bin`。核对目标机型和构建标识后，部署到卡根目录时重命名为 `SAPPLED.BIN`，只保留这一个匹配文件。

本仓库严格遵守洁净室原则，不包含原厂固件或上游工具二进制。你（或你的 AI Agent）可直接从以下公开开源仓库获取上游工具（均遵循 `CC BY-NC-SA 4.0`，零尼康代码/密钥）：

| 上游开源项目 | 地址 | 用途 |
| :--- | :--- | :--- |
| **ZFlashKit**（图形界面） | [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit) · [anyz.cam](https://anyz.cam) | macOS 12+ / Windows 11 图形化工具：一键制作 MBR+FAT32 启动卡、图解按键进入 SAPP、图形化一键安装/回滚 `.zplugin` |
| **ZFlashCore**（卡内启动程序） | [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore) | 正式发行版（`dev_extract=0`）用于日常安装/回滚；**若需零密钥导出 128 MiB `P0_read1.bin` 全盘备份**，需在 Linux / WSL2 / **Docker `ubuntu:24.04`**（安装 `gcc-aarch64-linux-gnu`、`python3`、`python3-capstone`）用 `python3 scripts/build.py --model z5ii --dev-extract` 编译开发提取版（`dev_extract=1`，核对实际命令能力和固件兼容性后再继续） |
| **ZFlashCli**（跨平台命令行） | [AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli) | Windows / macOS / Linux 通用 Go 客户端（`go build -o ZFlashCli .`）；完整命令契约见上游 `docs/GUIDE-PRODUCTION.md` 与 `docs/GUIDE-DEV.md` |
| **cardtool**（跨平台制卡工具） | [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool) | Windows / macOS / Linux 自动将 SD 卡转为 **MBR 分区表**（保留已有文件）并规范写入 `SAPPLED.BIN`（`go build ./cmd/cardtool`） |

### 1. 安装本仓库 Python 依赖（全平台通用，无需 PyTorch）
```bash
pip install -r requirements.txt
```

### 2. 制作 SAPP SD 卡的 4 条硬性规则
1. **分区表必须为 MBR Entry 0 + FAT32**：相机底层卡引导器**不支持 GPT**！64GB 及以上 SDXC 卡默认常为 exFAT/GPT，极易导致开机直接进了正常拍照界面——强烈建议使用 `ZFlashKit` 或 `cardtool add-mbr` + `cardtool boot` 自动制卡，不要盲目手格。
2. **根目录有且仅有一个 `SAPPLED*.BIN`**（文件名长度 `<= 60` 字符，标准命名为 `SAPPLED.BIN`），否则残留的旧 `SAPPLED*.BIN` 会遮蔽新文件。
3. 本项目实机记录为物理槽 `[1]`、`[2]` 留空。[上游指南](https://github.com/AnyZcam/ZFlashCli/blob/5ef61fa/docs/GUIDE-PRODUCTION.md#L183-L184) 写作 slot 2，编号对应关系尚未确认，操作前核对所用载荷与机身图示。
4. **进入 SAPP 模式**：
   - 关闭相机，将 SAPP 卡插入已核实的槽位，另一槽留空；
   - 按 `ZFlashKit` 的 Z5II 实机按键图解（同时按住 **监视器模式键 + `AF-ON` + 快门键**），将电源开关拨至 `ON`；
   - 成功进入 SAPP 后：**机身屏幕全黑、背部存储卡读写灯规律闪烁**（例如闪 3 下停一下）；此时用 USB-C 线连接电脑。
   - 若正常进入拍摄界面，重新检查物理卡槽、分区、文件名、载荷版本与按键时序。
   - 退出前请阅读第五节。主机端命令结束不能证明设备空闲，断线时保持供电。

### 3. 确认正确串口（Windows 严禁误选 COM1！）
- **Windows (PowerShell)**：严格筛选 `VID_1209&PID_0001`（免驱 USB CDC-ACM 串口）：
  ```powershell
  Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -match 'VID_1209&PID_0001' } | Select-Object Name, PNPDeviceID
  ```
  记下对应的 `COMx`（例如 `COM3`）。
- **macOS**：`ls /dev/cu.usbmodem*`
- **Linux**：默认自动识别 `/dev/serial/by-id/usb-1209_0001-if00`（配合上游 `99-zfc-usb.rules`）。

---

## 三、获取并校验原厂 C 1.20 基准输入（二选一）

### 路径 A（强烈推荐 · 零密钥 + 自带离线救砖全盘备份）
使用 `ZFlashCore` 的 **`--dev-extract` (`dev_extract=1`)** 卡内程序进入 SAPP，连续两次拉取完整 128 MiB SPI NOR（**注意命令是 `nor-pull`，不是 `nor-read`！**）：

```bash
# 1. 先只读确认机型为 Z5II 且 dev_extract == true
ZFlashCli --tty COM3 hello
ZFlashCli --tty COM3 ver

# 2. 连续双读 128 MiB 全盘 NOR（Windows 若未绑定 EP0 WinUSB 可按需加 --no-ep0）
ZFlashCli --tty COM3 nor-pull 0 0x08000000 --out backups/P0_read1.bin
ZFlashCli --tty COM3 nor-pull 0 0x08000000 --out backups/P0_read2.bin
```

同机双读逐字节比较完整 P0。跨机身固定指纹覆盖 79,915,381 B 原厂 EG 与 8 个锚点。Unit 14 的内容及尾部校准区可能因机身而异。
```bash
python furrykon_cli.py verify-dump --p0 backups/P0_read1.bin --p0-second backups/P0_read2.bin
```
确认返回码为 `0`、`ready_for_auto_flash: true` 且 `boot_warnings: []` 后，请立即将 `P0_read1.bin` 设为只读并多处冷备份，同时记下输出的 **`bootloader_full_crc32`** 供刷后同机对比！

> **同时顺手切出一份纯原厂 EG 应急恢复档**（仅 `79,915,381 B`，供极端情况下 `ZFlashCli flash eg` 安全救回，绝不包含你的引导区与校准区）：
> ```bash
> python furrykon_cli.py extract-eg --p0 backups/P0_read1.bin --out backups/stock_eg_c120.bin
> ```

### 路径 B（已有独立原厂 EG，仅供离线组装）
请提供合法取得的 Z5II C 1.20 原厂明文 EG。独立 `--eg` 仅供离线构包，`ready_for_auto_flash=false`、`device_identity_verified=false`、`bootloader_verified=null`。若多出 2 字节，裁去尾部并报告 `trailer_stripped=true`、`trailer_verified=false`，仅对主体做 SHA-256 验证。禁止与 `--p0-second` 同用。
```bash
python furrykon_cli.py verify-dump --eg backups/stock_eg_c120.bin
```
如需本机完整冷备份，请使用路径 A。所有离线报告的设备身份字段均为未认证，须另外确认实际连接设备。

### 校验失败快速分诊
| `verify-dump` 输出 | 最常见原因 | 处理方式 |
| :--- | :--- | :--- |
| `dual_read_same_file_rejected: true` | `--p0` 与 `--p0-second` 指向了同一个文件 | 必须通过 USB 拉取两份独立文件后再校验 |
| `dual_read_identical: false` | USB 线材/接口抖动导致传输丢包 | 换线/换口重新双读，绝不继续构建 |
| `stock_eg_ok: false` 且引导代码已知 | 固件不同、数据损坏或已有修改 | 停止写入，先只读核对版本、备份和插件历史 |
| `stock_eg_ok: false` 且 `bootloader_code_known: false` | 机身不是纯净原厂 Z5II `C 1.20` | 立即停止；低于 `1.20` 请先官升精确 `C 1.20`，高于 `1.20` 暂不支持 |
| `stock_eg_ok: true` 但 `boot_warnings` 非空 | 遇到未见过的出厂 BootLoader 批次或非标准参数区布局 | 允许离线构建，但请**先暂停自动刷机**并附只读诊断信息反馈社区复核 |

---

## 四、本地洁净组装与全量离线完整性校验（Tier 1）

v1.4.0 · `model/weights/furrykon_754_v3_3c_designB_curves.json` (LF) · SHA-256 `364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9`

在电脑本地一行命令完成「FP16 权重注入 → Design B 低 Gate 曲线 → Stage 2A/2B/2D `BH-02d` 双眼防跳补丁 → 狼头图标与菜单 → SAPLUGIN v6 全量离线回放完整性校验」（全程不接触相机）：

```bash
# 路径 A（使用 --p0）：
python furrykon_cli.py build-z5ii \
  --p0 backups/P0_read1.bin \
  --profile z5ii-full \
  --out-dir build/z5ii

# 或路径 B（使用 --eg）：
python furrykon_cli.py build-z5ii \
  --eg backups/stock_eg_c120.bin \
  --profile z5ii-full \
  --out-dir build/z5ii
```

如需复现 v1.0.5 / v1.0.6 的 Stage 2C `BH-02c`，将上述参数替换为 `--profile z5ii-bh02c`。回退包名为 `z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin`，下文安装示例使用默认的 `BH-02d` 包。

**无叠加且未跳过模块的标准构建核验**：
- `"offline_replay_verified": true`
- 内置图标下，两种 Full 配置和 `z5ii-bh02c` 均修改 45 个单元，`z5ii-model-only` 修改 25 个单元。四者要求 `offline_regression_verified=true`。自定义图标按内容识别，须独立复核变化范围。
- 仅默认 `z5ii-full` 搭配原版四枚图标要求命中实机双黄金摘要。另外三套标准配置只核验各自的离线基线。自定义图标不应用标准摘要，报告中 `offline_regression_verified=false`。
  - `"eg_result_sha256": "5ea6af5317c1ec0207bc86cf817efed193a99abe02dcda4dad6fa9926c844fed"`（`matches_live_verified_golden_eg: true`）
  - `"plugin_sha256": "aebfaa5e4fbc2f3211aa97c56f13cb7fb0b63a4f7da601af1c9a7570c79e4ae0"`（`matches_live_verified_golden_plugin: true`）

### v1.4.0 可选：开启一次部署 · 免重刷 SD 卡模型热切（`--with-sd-hotload`）

若希望之后更换同骨架自训模型（如未来 V4 / Kiger）或临时切回原厂飞机时无需再次进 SAPP 刷机，在 `build-z5ii` 命令追加 `--with-sd-hotload`（别名 `--with-sd-loader-b41`）：

```bash
# 1. 构建带 Stage B4-2 热切引擎的插件（修改 49 个单元，默认输出 z5ii-fursuit-v3_3c-stage2d-bh02d-c120-sd-b41.zplugin）
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --profile z5ii-full --with-sd-hotload --out-dir ../z5ii-build

# 2. 离线校验 5,658 段骨架与 714,372 个 FP16 权重，并写入 exFAT 存储卡
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --mode stock --out-dir <SD_ROOT>
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --weights <custom.npz> --out-dir <SD_ROOT>
python furrykon_cli.py prepare-z5ii-sd --safe-flag --out-dir <SD_ROOT>
```

- **构建核验与刷写回滚**：刷入 `z5ii-fursuit-v3_3c-stage2d-bh02d-c120-sd-b41.zplugin`（49 单元；默认图标下目标 EG `b422fb39...8e95`、`.zplugin` `87e974c9...fca7`、`build_tag=b41-04593ae2`；仅支持纯原厂飞机或 V3.3C 作为 ROM 底包）即可一次部署到位；其 `matches_live_verified_golden_*` 保持 `false`（仅用于 45 单元纯 `v1.1.0` 基线），请核对 `offline_replay_verified: true` 及 `sd_loader_b41` 字段。
- **使用热切卡注意事项**：
  1. 机身内**所有已插入的 SD 卡均须为 exFAT 格式**（或另一槽留空，避免 FAT32 对 `SAFE.FLAG` 返回 `0x80001001` 锁入 `SAFE`）。
  2. `prepare-z5ii-sd` 默认 `--req auto`（原厂飞机/V3.3C 写 `'1'`，自定义同骨架模型写 `'3'`；强制同模写入用 `--req 2`）；若目标目录已有 `SAFE.FLAG`，工具仅告警而绝不自动删除，需手动移除后才会生效。
  3. LiveView 状态下直接插卡约 `~142–169 ms` 自动热切，拔卡或插入含 `SAFE.FLAG` 的卡约 `~156–169 ms` 自动回滚回机内 ROM 模型。**一旦锁入 `SAFE`（含拔卡回滚后）或 `REJECTED`，热切后台任务会在本次开机内安全退出；需先开关机重启相机一次，才能再热切下一张模型卡。**

### v1.2 · 叠加第三方修改（仅离线）

1. 保留第三节校验过的**纯原厂**输入。查明第三方插件或已修改 EG 的作者、版本和来源。两者任选其一，不要把已修改 EG 传给 `--eg`。
2. 第一个示例先在 `[0/2]` 预检阶段校验 SAPLUGIN v6 的机型、版本、原厂摘要、记录与 CRC（不支持 v5 或 v7 多成员 bundle），再在内存回放。第二个示例读入 79,915,381 字节 EG，可带额外两字节未验证尾部，并保留已有 UI。裸 EG 缺少插件的来源校验，须自行核实与同一原厂版本的关系。

```bash
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --stack-zplugin other.zplugin --out-dir build/stack
python furrykon_cli.py build-z5ii --eg backups/stock_eg_c120.bin --base-eg patched.eg --no-ui --out-dir build/base
```

3. 叠加或跳过模块时，默认输出文件名为 `<profile>-custom-c120.zplugin`（如 `z5ii-full-custom-c120.zplugin`）及同名 `.zplugin.json`；在同一 `--out-dir` 试不同组合时建议传入 `--out <自定义文件名.zplugin>` 避免静默覆盖。打开 `.zplugin.json`，核对 `stack_source`、`stack_input_name`、`stack_input_sha256`、两层各自的变化字节数与 `third_party_touched_phys_nor_units` / `furrykon_touched_phys_nor_units`、`relocated_caves`、`bss_allocation`、`skipped_modules` 和 `offline_replay_verified`。叠加和跳过模块的包均不会命中实机黄金标记（`offline_regression_verified=false`，`--no-ui` 时 `default_icons=null`）。
4. 对照[契约](../z5ii/patch_manifest.json)、冲突报错（`REFUSED: PatchConflictError: ...`）及附带重试提示定位首个差异字节。保留第三方 UI 用 `--no-ui`。保留其 BA2 用 `--no-ba2`，主 CLI 会自动选 `rank_table_754_v3_3c.bin`（0.30/0.50/0.80）。AF 钩子被占用可用 `--no-af-hooks`。模型或排序表已修改则换输入。三个跳过选项均不可与 `z5ii-model-only` 并用。
5. 遇到启动栈冲突优先停用 AF 钩子。若第三方已把 BSS 扩到 `0x0220A000`，继续向上扩会与启动栈重叠 `0x3000` 字节。仅在独立验证环境显式添加 `--allow-low-bss-page`，尝试 `0xA02C14000`。该实验页仍受启动栈上限约束，无法保证其他模块或设备不会使用它。

**回滚语义**　构包固定使用 `original=stock_eg`、`patched=composed_eg`。两层共用一次安装事务，有有效历史时 `revert` 原子恢复纯原厂 EG，也会撤销第三方修改。**注意**：若当前使用上游 `ZFlashCore 0.2.1`，受前述 `archive=orphan` 已知问题影响，刷后常规 `revert` 暂不可用——切勿执行 `history purge`，务必提前保留第三节切出的 `backups/stock_eg_c120.bin` 以便急需恢复时按第五节应急流程处理。不要在已安装第三方包的机身上直接叠装。离线校验不代表实机兼容。

### 可选：使用自定义图标（`--icons-dir`）
默认使用内置 1px 细描边狼头图标。如需更换，准备包含以下 4 个 **8-bit 灰度 PNG** 的目录并通过 `--icons-dir <目录>` 传入（构建器自动强制校验尺寸、zlib `wbits` 与原厂字节上限）：
- `paw_1693_72x36.png`（`72×36`，`<= 394 B`，`wbits <= 12`）
- `paw_16a1_64x32.png`（`64×32`，`<= 367 B`，`wbits <= 12`）
- `paw_169f_24x32.png`（`24×32`，`<= 244 B`，`wbits <= 10`）
- `paw_16a0_28x36.png`（`28×36`，`<= 361 B`，`wbits <= 11`）

---

## 五、事务刷写、升级、回滚与应急恢复

以下示例使用默认 Full。必须先验证目标机身、载荷兼容性及原厂基线，确认设备空闲并取得用户授权。独立 EG 不能提供目标机身验证。历史为空只能证明没有存档。

### 方式 1（最省心）：使用 `ZFlashKit` 图形界面
进入 SAPP 模式连接 USB-C 后，打开 [ZFlashKit](https://anyz.cam)：
- **首次安装**：直接选择 `build/z5ii/z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin`，点击 **Install**；
- **升级覆盖**：先点 **Revert** 还原原厂，再选新版 `.zplugin` 点 **Install**；
- **卸载**：确认历史可用且事务空闲后点 **Revert**，再复查结果。

### 方式 2：使用 `ZFlashCli` 命令行（Windows / macOS / Linux 通用）

> **关键原则**：**永远先查 `history`！** 全新原厂机 `history` 为 `state=empty`，**不要在空历史状态盲目执行 `revert`**；只有已安装旧版插件（`state=present`）需要升级时，才先 `revert` 再 `install`。

#### 1. 检查当前插件历史状态
```bash
ZFlashCli --tty <PORT> history
```

#### 2A. 全新原厂机首次安装（`history` 显示 `state=empty`）
```bash
# 1) 上传写入存储卡并可能覆盖同名文件，check 预检不安装插件
# 2) 正式事务安装（install 直接引用上一步刚上传好的远端文件名；执行前可用 ZFlashCli install --help 核对当前版本语法）
# 3) 复查 history（注意：上游 ZFlashCore 0.2.1 存在已知 Bug 会误报 orphaned，详见本节第 3 项说明）
ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin
ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin
ZFlashCli --tty <PORT> history
```

#### 2B. 已有插件升级重刷（`history` 显示 `state=present`）
```bash
# 先还原旧插件并确认 state=empty，再 check + install 新包
ZFlashCli --tty <PORT> revert
ZFlashCli --tty <PORT> history
ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin
ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin
```

#### 3. 刷后必看核验项
1. 所有预期单元均回报 `status=ok`，结尾回报 `DONE PLUGIN active` 且无 `ERR PLUGIN`。
   - **注意（上游 `ZFlashCore 0.2.1` 已知问题）**：若刷后查 `history` 报 `HISTORY state=orphaned revertable=no`（`detail=10`、`status 0` 显示 `archive=orphan`），系上游 `0.2.1` 的 `payload/history_mixed.c:29` 固件号校验遗漏所致（追踪见 [AnyZcam/ZFlashCore#1](https://github.com/AnyZcam/ZFlashCore/issues/1)）。**请勿执行 `history purge`**；在确认 `install` 成功且设备空闲（`activity_name=idle`、`detached=false`）后再正常退出，保留 NAND 归档等待上游修复版 SAPP 只读复查。
2. *(仅在使用 `dev_extract=1` 构建时可用；正式版 `ZFlashCore` 已刻意禁用 `nor-hash`)*：执行 `ZFlashCli --tty <PORT> nor-hash 0x0 0x160000`，确认**严格等于本机刷前 `verify-dump` 输出的 `bootloader_full_crc32`**（同机自比证明 BootLoader 与 Unit 14 DRAM 参数区 0 改动；另可抽查 `nor-hash 0x0 0xE0000`，参考机代码区为 `67d95559`）。

退出前必须执行下方第 5 项中的正常空闲检查。

#### 4. 使用可用的安装历史回滚
确认安装历史完整、与当前插件匹配且事务空闲后执行：
```bash
ZFlashCli --tty <PORT> revert
ZFlashCli --tty <PORT> history   # 确认回到 state=empty
```

#### 5. 正常退出、USB 断线与真实断电

- **正常空闲退出**。核对 `status 0`、`status 3` 和 `history`，确认 `activity_name=idle`、`detached=false` 且事务结果符合预期，方可按载荷说明退出、移除启动卡。电脑端命令结束不足以证明设备已空闲。
- **USB 断线但机身仍有电**。保持供电，严禁抠电池、重启或盲重试。尤其在 `in_doubt=true` 时，设备可能仍在写入。恢复连接后只读查询状态和历史。无法确认空闲时暂停一切写入及断电操作。
- **真实断电**。不要常规启动。恢复稳定供电后直接进入 SAPP，检查历史及事务阶段。若出现 `present/degraded` 与 `PREPARED/REVERTING`，按[上游事务恢复说明](https://github.com/AnyZcam/ZFlashCli/blob/5ef61fa/docs/GUIDE-PRODUCTION.md#L273-L294)复核并经授权恢复。状态不明时停止。
- **历史已丢失**。只有在独立确认机型、版本、原厂 EG 摘要和恢复方案后，才可考虑应急恢复。默认 `flash eg` 成功后会清除 NAND 上的回滚历史，后续无法再依赖原归档执行 `revert`。

- 历史已丢失时的应急命令示例，仅适用于已核实且经单独授权的默认恢复流程。
  ```bash
  ZFlashCli --tty <PORT> flash eg --upload --in backups/stock_eg_c120.bin
  ```
  默认 `flash eg` 先检查输入，NOR 写入限于 EG。成功后会清除 NAND 回滚历史。严禁整盘覆盖或写入他机备份。

---

## 六、实机验收与机内必查设置

1. **菜单与图标** Full 配置（未加 `--no-ui`）下检查照片、视频与 i 菜单的第二项。菜单文案覆盖简体中文、繁体中文、英文和日文四种语言。前三种显示 `Furry`，日文显示 `ケモノ`。其他语言保留原厂飞机文案，图标与顺序仍会变化。**若本次构包启用了 `--no-ui` 或 `z5ii-model-only`，机内菜单不会出现 `Furry` 和狼头图标，请在拍摄对象侦测中选择原厂「飞机 / Airplanes」（或第三方保留的 754 槽位入口）进行对焦验收，切勿误以为刷写未生效。**
2. **激活主体侦测的推荐对焦设置（新手最容易漏掉！）**：
   - 尼康原厂逻辑下，**单点 AF（`[  ]`）不会运行主体侦测**；同时请显式将对焦模式设为 **`AF-C`**（避免停在 `AF-A`），主体侦测选为 **`Furry`**。
   - **单兽头 / 移动跟拍**：使用 **自动区域 AF** 或 **宽区域 AF（S/L/C1/C2）**，默认 `BH-02d` 可稳锁兽眼、避免单眼闪烁引发的高频左右跳眼。
   - **多兽头同框合照（3 人及以上）**：强烈推荐切换至原厂 **「3D 跟踪 + `Furry`」**（将起始点对准目标兽头半按/AF-ON 咬住，即可稳定跟随该个体、不被旁边等大兽头抢主），或使用 **宽区域 AF（S/C1）** / 在自动区域下拨动方向键手动锁定主角。
3. **兽眼对焦与 `< >` 切眼验收**：对准正脸双眼可见的兽装，确认绿色眼部对焦框旁出现 `< >` 切眼箭头，拨动多重选择器左右键（或摇杆 / 宽区域 `Fn` 切眼）丝滑切换左右眼，按 `OK` 取消手动眼锁定。
4. **（可选）SD 卡热切只读核验（Windows WPD）**：若刷入了 `--with-sd-hotload` 版本，首次在 Windows 上请先编译一次桥接（`pwsh -NoProfile -ExecutionPolicy Bypass -File studio\bridge\build_bridge.ps1`，或直接运行一次 `studio\Launch_FurryKON_Studio.vbs`），正常开机连上 USB-C 后运行 `python studio/z5ii_ptp_companion.py sd-diag`（加 `--json` 查看完整事件环）或打开 `FurryKON × FPW Studio` 核对版本号（`FurryKON v1.4.0-sd-rw` / `b41-04593ae2`）、生效模型 CRC32、闭门耗时与内存水位（状态排错见 [studio/README.md](../studio/README.md)）；确认所有已插卡均为 exFAT 后即可插入 `prepare-z5ii-sd` 制好的热切卡体验实时无感切换。
