# AGENT_MERGE_GUIDE.md — AI Agent 冷启动全链路落地协议（中文主版 / Cold-Start Agent Guide）

> **v1.4.0** 面向 Z5II C 1.20 离线构包（支持纯原厂复现、**Stage B4-2 实机验证的免重刷 SD 卡模型热切 `--with-sd-hotload` / `prepare-z5ii-sd`** 及第三方叠加/重定位）、Z8 C 3.11 完整六层离线构包（含双 bank 多头 `BH-02d`，已完成 Unicorn + QEMU 11.1.1 验证，待实体 Z8 实机验收）、跨机型 EXPEED 7 `PCNNP 754` 模型离线组装（`build-model`）与全系尼康 Z 桌面工作站（含只读 `0x94F0` 热切诊断）。所有写入均须单独确认。
>
> **核心铁律**：本仓库 **100% Clean-Room**，包含 **0 字节** 尼康原厂固件、原厂指令、解密密钥或成品 `.zplugin`。**未经用户明确逐项确认，Agent 严禁向相机执行任何写入类命令，也严禁将用户的 `P0_*.bin` / `stock_eg*.bin` / `.zplugin` 提交到 Git。**

---

## 一、快速判定：你的用户该走哪条路？（冷启动决策树）

在动手前，先向用户确认三件事：**① 相机型号**、**② 相机「设定菜单 → 固件版本」**、**③ 电脑系统（Windows / macOS / Linux，有无 WSL2 或 Docker）**。

| 场景 | 固件版本 | 推荐路径 | 一句话执行策略 |
| :--- | :--- | :--- | :--- |
| **Nikon Z5II** | **低于 `C 1.20`**（如 `1.00 / 1.01 / 1.10`） | 先官方升级 → 再走 **路径 A / B** | 引导用户去尼康官网下载**精确版本号 `C 1.20`** 的官方固件包（注意：若未来官网默认挂出 `C 1.30+`，**切勿误升超过 `1.20`**），按官方 SD 卡方式升级至 `C 1.20` 后继续。 |
| **Nikon Z5II** | **C 1.20** | 路径 A 优先 | 只接受完整 EG SHA-256 匹配的原厂输入。区域名称与固件版本号本身不足以判定兼容性。 |
| **Nikon Z5II** | **高于 `C 1.20`**（未来 `C 1.30+`） | **⛔ 立即止损** | 严禁强刷本仓库 `C 1.20` 补丁，也不要盲目强行降级。等待社区针对新版本重对齐地址偏移（架构原理见 `docs/02_z5ii_expeed7_firmware_architecture.md`）。 |
| **Nikon Z8 六层插件** | **C 3.11** | 第四节离线构包 | 用 `build-z8-plugin` 校验原厂 MAIN 和回放结果。Z8 实机未验收，不套用 Z5II 刷写和回退步骤。 |
| **Nikon Z8 / 其他 EXPEED 7 机型** | `C 3.11` / 同骨架 `754` | 通用模型离线组装（第四节） | 用 `build-model`（兼容别名 `build-z8`）输出 `PCNNP 754` 与 `Z8M1` 容器（仅容器头不同的同骨架机型可加 `--allow-compatible-header`）；运行时另行验证。 |

---

## 二、洁净室边界：哪些本仓库不提供，Agent 应如何合规独立补齐？

本仓库出于法律与安全边界，**不分发**上游刷机二进制、尼康原厂固件或解密密钥。**作为用户的 AI Agent，你需要帮用户本地补齐以下两块独立拼图**：

### 拼图 1：上游开源刷机与制卡工具链（`AnyZcam` 生态，CC BY-NC-SA 4.0，0 尼康代码/密钥）

| 上游仓库 | 用途 | Agent 本地获取方式 |
| :--- | :--- | :--- |
| **[AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit)**（[anyz.cam](https://anyz.cam)） | macOS 12+ / Windows 11 图形化客户端：一键制卡、图解进 SAPP、图形化一键安装/回滚 `.zplugin` | 直接让用户从官网下载安装包，使用前核对所附载荷与机身版本 |
| [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore) | SAPP 载荷 | 正式版关闭 `nor-pull` 与 `nor-hash`。路径 A 需要 `dev_extract=1`，须核对 `hello` 和 `ver`。 |
| **[AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli)** | 跨平台（Win/macOS/Linux）Go 命令行客户端 | `git clone` 后 `go build -o ZFlashCli .`（先读上游 `docs/GUIDE-PRODUCTION.md` 与 `docs/GUIDE-DEV.md` 核对最新子命令参数） |
| **[AnyZcam/cardtool](https://github.com/AnyZcam/cardtool)** | 跨平台 MBR+FAT32 制卡工具 | `git clone` 后 `go build ./cmd/cardtool`，避免手动格式化成 GPT 导致无法进 SAPP |

随附的 `mksappatch.py` 基于 [ZFlashCore a4e9eb9](https://github.com/AnyZcam/ZFlashCore/blob/a4e9eb9/host/mksappatch.py)，含两处 Z5II C 1.20 扩展，即 `FW_VERSIONS` 和 NOR EG `EXTENTS`。公开载荷目录仍登记 C 1.10，设备端检查不能代替主机端完整 EG 哈希验证。升级工具链前应单独确认载荷兼容性。

> **⚠️ 上游 `ZFlashCore v0.2.1`（`a4e9eb9` / `41095cdf`）已知问题（Agent 必读）**：
> 上游 `0.2.1` 放开了 `check` / `install` 的固件号匹配，但 `payload/history_mixed.c:29` 仍残留 `m->firmware != dev->firmware`（Z5II 内置目录为 `C 1.10` / `0x0001000a`，而 Z5II `C 1.20` `.zplugin` 声明为 `0x00010014`）。因此安装成功回报 `DONE PLUGIN active` 后，首次查询 `history` 会报 `HISTORY state=orphaned revertable=no`（`detail=10`、`archive=orphan`），常规 `revert` 暂时不可用。
> - **Agent 严禁因此建议或执行 `history purge`、`revert` 或 `flash --force`**！应核对 `install` 单元校验全部 `status=ok`、设备处于 `activity_name=idle` 且 `detached=false` 后，保留现有 NAND `SAPHIST2` 归档，等待上游 [AnyZcam/ZFlashCore#1](https://github.com/AnyZcam/ZFlashCore/issues/1) 发布修复版 SAPP 再只读复查 `history`。
> - 若用户在上游修复前确需立即恢复原厂，须在取得用户单独授权后使用校验通过的原厂 `backups/stock_eg_c120.bin` 走常规 `ZFlashCli flash eg`（覆盖完整 1,220 个 NOR 单元，成功后会清除 NAND 回滚历史，切勿加 `--force`）。

构建产物为 `out/` 下的 `SAPP-Z5II-*.bin`。核对目标机型和构建标识后，部署到卡根目录时重命名为 `SAPPLED.BIN`，只保留这一个匹配文件。

> **如何替纯 Windows / macOS 用户编译 `ZFlashCore --dev-extract`（路径 A 关键）？**
> - **有 Linux 或 Windows WSL2（Ubuntu 24.04）**：安装 `aarch64-linux-gnu-gcc`、`python3`、`python3-capstone`，在 `ZFlashCore` 仓库内阅读其 `README.md` / `scripts/build.py`，执行 `python3 scripts/build.py --model z5ii --dev-extract` 并核对输出清单。
> - **没有 WSL2（纯 Windows / macOS）但装有 Docker Desktop**：直接拉一个临时 `ubuntu:24.04` 容器挂载 `ZFlashCore` 目录，在容器内 `apt-get update && apt-get install -y gcc-aarch64-linux-gnu python3 python3-capstone` 后运行同一条 `python3 scripts/build.py --model z5ii --dev-extract`。
> - **既不想装 WSL2 也不想装 Docker**：改走下面的 **路径 B**。

### 拼图 2：用户自己的原厂 Z5II `C 1.20` 明文基准输入（二选一）

- **路径 A（强烈推荐 · 全程 0 解密密钥 + 附带本机救砖冷备份）**：
  - 完全不需要任何尼康固件密钥，也无需下载官方加密固件包！
  - 直接用上面编好的 `ZFlashCore`（`dev_extract=1`）+ `ZFlashCli nor-pull` 从用户自己的 Z5II 相机里拉出两份 128 MiB 明文全盘备份（`P0_read1.bin`、`P0_read2.bin`），再传给 `furrykon_cli.py verify-dump --p0 P0_read1.bin --p0-second P0_read2.bin`。
  - 保留含本机校准尾区的离线备份。复用开发卡前须单独确认其支持所需命令及该固件版本。
- **路径 B（已有合法的独立原厂 EG，仅供离线组装）**
  - 本仓库不提供固件或密钥。
    1. 确认输入为 Z5II C 1.20 的明文原厂 EG。
    2. 主体长度必须为 79,915,381 B，可带 2 字节尾部。
    3. 运行 `python furrykon_cli.py verify-dump --eg <stock_eg_c120.bin>` 验证 SHA-256 严格等于 `d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c` 后，可离线构包。
  - 独立 `--eg` 仅供离线构包，`ready_for_auto_flash=false`、`device_identity_verified=false`、`bootloader_verified=null`。若多出 2 字节，裁去尾部并报告 `trailer_stripped=true`、`trailer_verified=false`，仅对主体做 SHA-256 验证。禁止与 `--p0-second` 同用。

---

## 三、Z5II `C 1.20` 六步标准执行状态机（含强制人工确认点）

### 阶段 0：准备本仓库离线构建环境（Python 3.10+ & NumPy，无需 PyTorch）

```bash
pip install -r requirements.txt
```

### 阶段 1：制作 SAPP 启动卡并引导用户进入 SAPP 模式

向用户逐项确认以下 **4 条实机硬规**：
1. 使用充满电的电池或稳定的受控供电，先备份存储卡；
2. **分区表必须为 MBR（Entry 0）+ FAT32**（Z5II 卡引导器**不支持 GPT**！大容量 SDXC 默认常为 exFAT/GPT，必须用 `AnyZcam/cardtool` 或 `ZFlashKit` 制作，不要直接靠系统资源管理器手格）；
3. **根目录有且仅有一个 `SAPPLED*.BIN`**（文件名长度 `<= 60` 字符，标准命名为 `SAPPLED.BIN`，清理掉任何旧的 `SAPPLED*.BIN` 防止遮蔽）；
4. 本项目实机记录为物理槽 `[1]`、`[2]` 留空。[上游指南](https://github.com/AnyZcam/ZFlashCli/blob/5ef61fa/docs/GUIDE-PRODUCTION.md#L183-L184) 写作 slot 2，编号对应关系尚未确认，操作前核对所用载荷与机身图示。

**引导用户进入 SAPP 模式**：
- 相机保持 `OFF`，已核实的卡槽插入 SAPP 卡，另一槽留空；
- 按住 **`监视器模式键` + `AF-ON` + `快门键`** 不放，将电源开关拨至 `ON`；
- **成功特征**：**屏幕保持全黑 + 机身背部存储卡读写灯规律闪烁**（例如闪 3 下停一下）。此时用可靠的数据线（USB-C）连上电脑。

> **⚠️ 陌生 Agent 必知排错表（进不去 / 退不出 / 找不到串口）**
> | 现象 | 真实原因 | 立即处理办法 |
> | :--- | :--- | :--- |
> | 按组合键开机后**直接亮屏进了正常拍照界面** | ① 卡槽与载荷不匹配或另一槽未留空；② 卡是 GPT 分区表非 MBR+FAT32；③ 根目录有多个 `SAPPLED*.BIN` 或文件名不对；④ 三个按键未在拨 `ON` 前按死 | 逐一核对上述 4 项，使用 `cardtool` 重新检查分区表 |
> | 电源开关无响应 | 可能处于 SAPP 驻留态或事务仍在运行 | 保持供电，按阶段 4 查询设备状态，禁止仅凭主机进程结束拔电池 |
> | Windows 找不到串口或 `ZFlashCli` 报 EP0 / WinUSB 错 | 误选了主板 `COM1`，或 Windows 未给接口 2 绑 WinUSB | ① 用下方命令严格筛选 `VID_1209&PID_0001`（**严禁碰 `COM1`**）；② 查 `ZFlashCli --help`，若支持可加 `--no-ep0` 走纯串口；③ **切勿在正常拍照 MTP 模式下用 Zadig 换驱动** |

**精准定位串口命令**：
- **Windows (PowerShell)**：
  ```powershell
  Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -match 'VID_1209&PID_0001' } | Select-Object Name, PNPDeviceID
  ```
- **macOS**：`ls /dev/cu.usbmodem*`
- **Linux**：`/dev/serial/by-id/usb-1209_0001-if00`（配合上游 udev 规则）

---

### 阶段 2：双读拉取黄金备份并校验（路径 A）

```bash
# 1. 只读握手，确认 model == Z5II 且 dev_extract == true
ZFlashCli --tty <PORT> hello
ZFlashCli --tty <PORT> ver

# 2. 连续双读完整 128 MiB SPI NOR（注意必须是 nor-pull，不是 nor-read！）
ZFlashCli --tty <PORT> nor-pull 0 0x08000000 --out backups/P0_read1.bin
ZFlashCli --tty <PORT> nor-pull 0 0x08000000 --out backups/P0_read2.bin
```
*(执行前先用 `ZFlashCli --help` / `ZFlashCli nor-pull --help` 核对本地编译版本参数；Windows 如遇 EP0 报错可按需加 `--no-ep0`。)*

同机两次 P0 必须逐字节一致，包括校准尾区。同型号跨机身适配判断仅采用固定固件指纹。
```bash
# 路径 A（--p0）
python furrykon_cli.py verify-dump \
  --p0 backups/P0_read1.bin \
  --p0-second backups/P0_read2.bin

# 或路径 B（--eg）
python furrykon_cli.py verify-dump \
  --eg backups/stock_eg_c120.bin
```

**放行硬门槛（B+ 分层门禁）**：
- **硬门槛（退出码必须为 `0`）**：`offline_build_allowed: true`（即 `stock_eg_ok`、`stock_754_ok`、`stock_rank_table_ok`、`stock_anchor_units_ok` 全部为 `true`，且路径 A 两次独立备份逐字节一致、`dual_read_same_file_rejected: false`）。
- **引导区分层观察（路径 A 专属）**：
  - `bootloader_full_crc32` 包含 Unit 14 逐机参数，可能因机身而异。只记录为同机刷前刷后对比基线。
  - `bootloader_code_crc32`（`Units 0..13`, `0x0..0xE0000`）：已知参考机为 `67d95559`（`bootloader_code_known: true`），且 `boot_params_layout_ok: true`、`boot_u15_erased: true`、`boot_reserved_erased: true`。
  - 单份 P0 和独立 EG 都不能自动放行。路径 A 必须双读一致、`boot_warnings=[]`、`ready_for_auto_flash=true`。文件验证不会认证当前连接设备，仍须人工确认目标机身和载荷。

**校验失败自动分诊**：
- `dual_read_same_file_rejected: true` → `--p0` 与 `--p0-second` 指向了同一个文件，必须重新拉取两份独立备份；
- `dual_read_identical: false` → USB 线/口传输抖动，换线重拉，绝不凑合继续；
- 原厂 EG 不匹配时停止写入。已知引导代码不能证明曾安装插件，应先只读核对固件版本和历史状态。
- `stock_eg_ok: false` 且 `bootloader_code_known: false` → 输入不是纯净原厂 Z5II `C 1.20`，**立即停止**。

**顺手切出原厂应急 `EG`（路径 A 强烈建议，1 秒完成）**：
```bash
python furrykon_cli.py extract-eg --p0 backups/P0_read1.bin --out backups/stock_eg_c120.bin
```
同时提醒用户把 `backups/P0_read1.bin` 和 `backups/stock_eg_c120.bin` 设为只读并异地备份。

---

### 阶段 3：纯离线本地洁净组装与全量回放完整性校验（不碰相机）

```bash
# 路径 A（使用 --p0；路径 B 替换为 --eg backups/stock_eg_c120.bin）
python furrykon_cli.py build-z5ii \
  --p0 backups/P0_read1.bin \
  --profile z5ii-full \
  --out-dir build/z5ii
```

可选配置档（`--profile`）：
- **`z5ii-full`** *（主推黄金版）*：`V3.3C` + `valopt_g25_35`（`0.25/0.35/0.80`）+ Stage 2A（模式 6 隔离防跳）+ Stage 2B（BA2 全局 Top-32 + 动态 ROI `1.5×/1.8×`）+ Stage 2D `BH-02d`（双眼中点与头部几何防跳，保留原生 `< >` 切眼、`Role 1` 同步和 `OK` 取消）+ `Furry`/`ケモノ` 第 2 位菜单与 1px 狼头图标；
- `z5ii-full-g20_30`：同满血版，但启用极限远景小眼曲线表（`0.20/0.30/0.80`）；
- `--profile z5ii-bh02c` 复现 v1.0.5 / v1.0.6 的 Stage 2C `BH-02c`，回退包名为 `z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin`。
- `z5ii-model-only`：0 代码改动 / 0 UI 改动，仅替换 `754` 权重 + 原厂 BA2 安全曲线表（`0.30/0.50/0.80`）；
- 可选 `--icons-dir <目录>` 传入 4 个自定义 8-bit 灰度 PNG（构建器自动校验尺寸、字节数与 zlib `wbits`）。

**按实际配置向用户展示离线输出。第 2 至 4 项只核对无叠加、无模块跳过的标准配置，第 3、4 项还要求默认 Full 和内置图标**：
1. `offline_replay_verified == true`
2. 使用内置图标时，两个 Full 配置和 `z5ii-bh02c` 均修改 45 个单元，`z5ii-model-only` 修改 25 个。四者都要求 `offline_regression_verified=true`。自定义图标须单独核对改动范围，不能声明命中黄金结果。
3. 默认图标 `z5ii-full` 下：`eg_result_sha256 == "5ea6af5317c1ec0207bc86cf817efed193a99abe02dcda4dad6fa9926c844fed"`（`matches_live_verified_golden_eg == true`）
4. 默认图标 `z5ii-full` 下：`plugin_sha256 == "aebfaa5e4fbc2f3211aa97c56f13cb7fb0b63a4f7da601af1c9a7570c79e4ae0"`（`matches_live_verified_golden_plugin == true`）

#### v1.4.0 可选：一次部署 · 免重刷 SD 卡模型热切（`--with-sd-hotload` + `prepare-z5ii-sd`）

如果用户希望刷一次后免重刷即可通过 SD 卡热切未来 V4 / Kiger 同骨架权重或切回原厂飞机，在 `build-z5ii` 中附加 `--with-sd-hotload`（等价别名 `--with-sd-loader-b41`；纯只读诊断用 `--with-sd-loader-ro`，两者互斥）：

```bash
# 1. 构建 49 单元热切固件（默认输出 z5ii-fursuit-v3_3c-stage2d-bh02d-c120-sd-b41.zplugin）
python furrykon_cli.py build-z5ii \
  --p0 backups/P0_read1.bin \
  --profile z5ii-full \
  --with-sd-hotload \
  --out-dir ../z5ii-build

# 2. 离线校验并生成 exFAT SD 卡热切文件（--out-dir 必须指向仓库外或 SD 卡根目录）
#    --req auto 会对原厂飞机/V3.3C 写 '1'，对其他合法同骨架自定义模型自动写 '3'
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --mode stock --out-dir <SD_ROOT>
python furrykon_cli.py prepare-z5ii-sd --p0 backups/P0_read1.bin --weights <custom.npz> --out-dir <SD_ROOT>
python furrykon_cli.py prepare-z5ii-sd --z8m1 <PCNNP754_CUSTOM.BIN> --out-dir <SD_ROOT>
python furrykon_cli.py prepare-z5ii-sd --safe-flag --out-dir <SD_ROOT>   # 应急旁路/回滚卡
```

**Agent 必须向用户说明并核对的 6 条硬规**：
1. **构建报告预期**：`z5ii-full --with-sd-hotload` 修改 **49 个 NOR 单元**（含可执行空洞 Unit 29、10 处 IPU 钩子 Unit 201、1 处 PTP 钩子 Unit 128 与 1 处启动注册钩子 Unit 214，共新增 4 单元），`offline_replay_verified` 必须为 `true`；其 `matches_live_verified_golden_*` 与 `offline_regression_verified` 为 `false` 属设计预期（它们仅对应 45 单元纯 `v1.1.0` 基线），请核对 `sd_loader_b41` 字段及对应构建产物摘要（`z5ii-full` 默认图标下目标 EG `b422fb39...8e95`、`.zplugin` `87e974c9...fca7`、`build_tag=b41-04593ae2`）。
2. **ROM 底包限制**：开启 `--with-sd-hotload` / `--with-sd-loader-ro` 时，最终固件 ROM 内的 `754` 模型必须是纯原厂飞机或 V3.3C（若叠加了修改过 754 槽的其他第三方底包，构建器会自动拒绝）。
3. **每次开机一轮热切规则**：一旦拔卡回滚、插入 `SAFE.FLAG`、或因异常锁入 `SAFE` / `REJECTED`，热切后台任务会在本次开机内安全退出；**如需再热切下一张模型卡，必须先将相机开关机重启一次**。
4. **双卡 exFAT 规则**：实机热切时，插入机身的 SD 卡必须**均为 exFAT**（或只插一张 exFAT 卡、另一槽留空）。若另一槽插了 FAT32 卡，相机会因 8.3 文件名拒绝探测 `SAFE.FLAG`（`0x80001001`）而安全锁进 `SAFE` 状态阻止热切。
5. **已有 `SAFE.FLAG` 与 `--req` 档位**：`prepare-z5ii-sd` 默认 `--req auto`（原厂飞机/V3.3C 写 `'1'`，自定义同骨架模型写 `'3'`；强制同模写入用 `--req 2`）。写入目录时若检测到已有 `SAFE.FLAG` 会主动告警但**绝不自动删除**；确认需要热切时由用户手动移除 `SAFE.FLAG`。
6. **只读联机核验（Windows WPD）**：`sd-diag` 与 `FurryKON × FPW Studio` 依赖 Windows WPD 桥接，首次使用前需先运行一次 `pwsh -NoProfile -ExecutionPolicy Bypass -File studio\bridge\build_bridge.ps1`（或双击运行一次 `studio\Launch_FurryKON_Studio.vbs`）。刷完退出 SAPP 正常开机连接 USB-C 后，运行 `python studio/z5ii_ptp_companion.py sd-diag`（加 `--json` 看完整 64 条事件环）或打开 `FurryKON × FPW Studio` 只读确认 `project_version == "FurryKON v1.4.0-sd-rw"`、`build_tag == "b41-04593ae2"`、`live_754_crc32`、闭门耗时与 32-bit `quiet_diag`（排错表见 [studio/README.md](studio/README.md)）。若 `state == FAULT_ISOLATED (8)`，提示用户重启相机即恢复 ROM。

#### v1.2 叠加构建与分诊

读 [z5ii/patch_manifest.json](z5ii/patch_manifest.json) 后，保留独立的原厂输入，按来源二选一。插件须为同一原厂 C 1.20 的 SAPLUGIN v6（不支持 v5 或 v7 多成员 bundle），已修改 EG 须独立确认来源和摘要。

```bash
python furrykon_cli.py build-z5ii --p0 backups/P0_read1.bin --stack-zplugin other.zplugin --out-dir build/stack
python furrykon_cli.py build-z5ii --eg backups/stock_eg_c120.bin --base-eg patched.eg --no-ui --out-dir build/base
```

- 默认输出名为 `<profile>-custom-c120.zplugin`（例如 `z5ii-full-custom-c120.zplugin`）及同名 `.zplugin.json`。在同一输出目录测试多种组合时务必指定 `--out <自定义名.zplugin>` 或独立 `--out-dir`，防止互相覆盖。
- 确认 `offline_replay_verified=true`，分别报告 `stack_source`、`stack_input_name`、`stack_input_sha256`、`third_party_changed_bytes`、`furrykon_changed_bytes`、`third_party_touched_phys_nor_units`、`furrykon_touched_phys_nor_units`、`relocated_caves`、`bss_allocation`、`skipped_modules`。叠加或跳过模块时，两项 `matches_live_verified_golden_*` 与 `offline_regression_verified` 均为 `false`（且 `--no-ui` 下 `default_icons` 为 `null`），均属正常预期。
- 遇到 `REFUSED: PatchConflictError: ...` 时立即停止（构建器会在 `[0/2]` 预检阶段提前拦截），记录层、VA、EG 偏移、NOR 单元、前像摘要与附带重试提示。可选 `--no-ui`、`--no-ba2`（主 CLI 自动换用安全曲线）或 `--no-af-hooks`。模型或排序表冲突需更换第三方输入。禁止自动开启实验性 `--allow-low-bss-page`。
- 仅交付从纯原厂回放的单个组合插件。回滚依赖可用历史，恢复目标是纯原厂；**注意上游 `ZFlashCore 0.2.1` 当前存在 `archive=orphan` 已知问题**，若在修复前刷入叠加包且急需恢复，须使用提前校验好的 `backups/stock_eg_c120.bin` 按阶段 4 应急流程恢复（勿盲跑 `history purge`）。第三方兼容性和实机验收单列，保留阶段 4 人工确认。

---

### 阶段 4：🚦 强制人工确认点 → 事务安全刷写 / 升级 / 回滚

**在执行任何写操作前，Agent 必须暂停并向用户明确汇报：**
> 逐项报告实际配置、回放结果、修改单元数、摘要、目标机身与固件、串口、载荷、备份及供电状态。请用户明确确认本次写入。以下命令以默认 Full 为例，禁止把其他配置替换成此示例文件。

独立 EG 的离线流程到此结束。写入前须另行核对目标机身、双读备份、载荷兼容性、历史和事务空闲状态。得到用户明确答复后，二选一执行。

#### 方式 1（最省心）：图形界面 `ZFlashKit`（[anyz.cam](https://anyz.cam)）
打开 `ZFlashKit`，选 `build/z5ii/z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin` 点击 **Install**（若升级覆盖旧插件，先点 **Revert** 再点 **Install**）。

#### 方式 2（命令行）：`ZFlashCli`（先确认当前载荷兼容）
1. **永远先查 `history`**（**切勿**在 `state=empty` 的纯净原厂机上盲目跑 `revert`！）：
   ```bash
   ZFlashCli --tty <PORT> history
   ```
   - `state=empty` 仅表示历史为空。仍需确认原厂基线、设备身份、载荷和空闲状态。
   - 若为 `state=present`（已有旧插件）：先跑 `ZFlashCli --tty <PORT> revert`，再查 `history` 确认回到 `state=empty`。
2. **先上传到存储卡并用 `check` 预检，再正式 `install`（引用刚上传的文件名）**：
   ```bash
   # 上传会写存储卡并可能覆盖同名文件。预检不安装插件。
   # 因此下一条 install 只需传远端文件名（执行前可先跑 ZFlashCli install --help 核对当前 CLI 语法）
   ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin
   ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2d-bh02d-c120.zplugin
   ZFlashCli --tty <PORT> history
   ```
   - **上游 `ZFlashCore 0.2.1` 异常处理**：若 `install` 已回报 `DONE PLUGIN active` 且所有预期单元（默认基线 45 单元；开启 `--with-sd-hotload` 为 49 单元；`z5ii-model-only` 为 25 单元）均回报 `status=ok`，但随后的 `history` 报 `HISTORY state=orphaned revertable=no`（`detail=10`、`archive=orphan`），此为上游 `0.2.1` `payload/history_mixed.c:29` 遗留版本比对所致（见 [AnyZcam/ZFlashCore#1](https://github.com/AnyZcam/ZFlashCore/issues/1)）。**严禁执行 `history purge` 或盲试 `revert`**；核对 `status 0` / `status 3` 为 `activity_name=idle`、`detached=false` 后即可按下方步骤正常退出，保留 NAND 归档等上游修复版只读复查。
3. **刷后引导区 0 改动抽查（仅 `dev_extract=1` 可用；正式版刻意禁用 `nor-hash`）**：
   ```bash
   # 1) 同机整段零改动自检：必须严格等于本机刷前 `verify-dump` 输出的 `bootloader_full_crc32`！
   ZFlashCli --tty <PORT> nor-hash 0x0 0x160000
   # 2) （可选）仅核对代码区 Units 0..13：参考机为 67d95559
   ZFlashCli --tty <PORT> nor-hash 0x0 0xE0000
   ```
4. **退出与故障恢复**

- **正常空闲退出**。核对 `status 0`、`status 3` 和 `history`，确认 `activity_name=idle`、`detached=false` 且事务结果符合预期，方可按载荷说明退出、移除启动卡。电脑端命令结束不足以证明设备已空闲。
- **USB 断线但机身仍有电**。保持供电，严禁抠电池、重启或盲重试。尤其在 `in_doubt=true` 时，设备可能仍在写入。恢复连接后只读查询状态和历史。无法确认空闲时暂停一切写入及断电操作。
- **真实断电**。不要常规启动。恢复稳定供电后直接进入 SAPP，检查历史及事务阶段。若出现 `present/degraded` 与 `PREPARED/REVERTING`，按[上游事务恢复说明](https://github.com/AnyZcam/ZFlashCli/blob/5ef61fa/docs/GUIDE-PRODUCTION.md#L273-L294)复核并经授权恢复。状态不明时停止。
- **历史已丢失**。只有在独立确认机型、版本、原厂 EG 摘要和恢复方案后，才可考虑应急恢复。默认 `flash eg` 成功后会清除 NAND 上的回滚历史，后续无法再依赖原归档执行 `revert`。

---

### 阶段 5：安全退出 SAPP 与实机验收清单

1. 仅在完成上述正常空闲退出检查后移除 SAPP 卡，恢复常规启动。
2. Full 配置（未加 `--no-ui`）检查照片、视频和 i 菜单第二项。菜单文案覆盖简体中文、繁体中文、英文和日文四种语言。前三种显示 `Furry`，日文显示 `ケモノ`。其他语言保留原厂飞机文案，图标与顺序仍会变化。**若本次构包启用了 `--no-ui` 或 `z5ii-model-only`，机内不会出现 `Furry` 文案与狼头图标，请在拍摄对象侦测中选择原厂「飞机 / Airplanes」（或第三方改写后的 754 槽位入口）进行验收，切勿误判为刷写失败。**
3. **新手必设的对焦区域（极重要！）**：
   - 尼康原厂**单点 AF** 不运行主体侦测！
   - 引导用户将机身切到 **`AF-C`** + **宽区域 AF（S/L/C1/C2）/ 3D 跟踪 / 自动区域 AF**，主体侦测选 **`Furry`**；
4. 对准可见双眼的兽装，验证绿框旁出现 `< >` 切眼箭头、多重选择器/摇杆可丝滑切换左右眼，按 `OK` 取消手动锁定。

---

## 四、Z8 插件与跨机型模型组装

### Z8 C 3.11 六层插件

```bash
python furrykon_cli.py build-z8-plugin --eg stock_z8_c311_main.bin --profile z8-full --out-dir ../z8-build
```

- `--eg` 和 `--p0` 二选一。按 [Z8 清单](z8/patch_manifest.json) 校验原厂 MAIN。默认 `z8-full` 使用 `valopt_g25_35`，`z8-full-g20_30` 切换阈值，`z8-core` 保留模型、排序表、BA2 和 UI，`z8-model-only` 只写模型与原厂兼容排序表。
- 另选 `--base-eg` 或 `--stack-zplugin` 叠加。检查 JSON 的输入摘要、双方 NOR 单元、`relocated_caves`、`bss_allocation` 与回放状态。可用 `--no-ui`、`--no-ba2`（回到 0.30/0.50/0.80）或 `--no-af-hooks`（跳过三层 AF 和扩页）。Z8 只向上分配，原厂起共两页。模型或排序表冲突须更换底包。
- 四种配置均通过离线回放。Unicorn 已验证 AF 指令路径，QEMU 已验证 `z8-full` 两种布局的冷启动、实时取景与菜单。两个实机黄金标志始终为 `false`。Z8 实机 AF 和 CFexpress SAPP 回退仍待验证。

### 通用模型离线组装

自训 `V3.3C` 权重为纯 FP16 数值参数，无单机型硬件绑定。Z8 `C 3.11` 原厂 `754` 与 Z5II `C 1.20` 逐字节一致；若其他 EXPEED 7 机型（如 Zf / Z6III / Z9 / Z50II / ZR）仅 176 B 容器头不同但拥有完全一致的 `5,681` 条不可变指令图骨架（SHA-256 `fb4d6dce...e8c2`），可附加 `--allow-compatible-header` 安全装配。

**Z8 纯权重热加载**推荐搭配 [YCX81/z8-extended](https://github.com/YCX81/z8-extended#memory-card-layout)（由原厂 Z8 `C 3.11` 构建的 `C 4.71`）。先确认所用版本支持 754 槽及 Z8M1 容器，再将 `PCNNP754_FURSUIT_V3_3C.BIN` 复制为卡根目录下的 `FWEXT/PCNNP754.BIN`，旧目录为 `FENESTRA/`。零刷写仅指已装兼容运行时后的权重更换。上游目录说明未列出该文件，该路径只验证了离线组装。与上游协调的 `--with-furrykon` 外部适配器仍在 [Phase 2.3 计划](ROADMAP.md)中。

```bash
python furrykon_cli.py build-model \
  --stock-model "<你的原厂_pcnnp_754_airplane.bin>" \
  --out-dir build/model
# （保留 build-z8 兼容别名；其他同骨架 EXPEED 7 机型可附加 --allow-compatible-header）
```
预期产物：`build/model/PCNNP754_FURSUIT_V3_3C.BIN`（`1,540,614 B`，SHA-256 `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd`）。

---

## 五、全量校验指纹表（Exact Verification Digests）

| 产物 | 字节数 | 要求精确 SHA-256 | 用途 |
| :--- | ---: | :--- | :--- |
| `pcnnp_754_fursuit_v3_3c.bin` | `1,540,736` | `7902ba5c8c3f51dd08548dff9c4c7153c0921c0b176ab46850b01f5c79f9745f` | Z5II C 1.20 (`P0 0x025F0000`) |
| `PCNNP754_FURSUIT_V3_3C.BIN` | `1,540,614` | `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd` | Z8 C 3.11 Z8M1 离线容器 (`slot=4, tag=754`) |
| `rank_table_754_v3_3c_designB_valopt_g25_35.bin` | `48,068` | `e3cb29170a1dafd9e69c4a845281111a3e2fbb839bcbc6e234a068b1f8b03821` | Z5II `z5ii-full` 主推表 (`0.25/0.35/0.80`) |
| `rank_table_754_v3_3c_designB_valopt_g20_30.bin` | `48,068` | `5f1ec75fccfeb16f2205ab7972aeae4f3f297339558b904a87738dffba5cbb6b` | Z5II `z5ii-full-g20_30` 极限远景表 (`0.20/0.30/0.80`) |
| `rank_table_754_v3_3c.bin` | `48,068` | `ec141b22776d816cae8029e32c361048704a9960c539c55b845a0ad90d2dbc96` | Z5II 原厂 BA2 / `z5ii-model-only` (`0.30/0.50/0.80`) |
| `z5ii-full` Result Patched EG | `79,915,381` | `5ea6af5317c1ec0207bc86cf817efed193a99abe02dcda4dad6fa9926c844fed` | 实机验证黄金补丁 EG |
| `z5ii-full` `.zplugin`（默认图标） | 确定性 | `aebfaa5e4fbc2f3211aa97c56f13cb7fb0b63a4f7da601af1c9a7570c79e4ae0` | 实机验证黄金 SAPLUGIN v6 包（45 单元） |
| `z5ii-full --with-sd-hotload` Result EG | `79,915,381` | `b422fb39e59beda233cf2b9d3a49ca848bc27baa754e85be220163fa224f8e95` | `v1.4.0` Stage B4-2 热切目标 EG（`b41-04593ae2`） |
| `z5ii-full --with-sd-hotload` `.zplugin` | `5,631,100` | `87e974c9279f9361121fdf7ae33ff2f3708b167bce9d803cf5d2593d0aeefca7` | `v1.4.0` Stage B4-2 热切插件（49 单元，默认图标） |

> **关键 BA2 隔离规则**：严禁把低 Gate 表（`g25_35` / `g20_30`）配给未打补丁的原厂 BA2（`Unit 500`），否则细尺度弱候选会挤爆原厂 32 槽先到先得缓冲导致大兽头掉失。`furrykon_cli.py` 已通过 `--profile` 自动硬锁，请勿手动混搭。

---

## 六、Machine-Readable Integration Contract (`JSON` · English Compact Summary)

> **v1.4.0** Verify the exact stock EG, two independent P0 reads, target identity, payload compatibility and idle state before requesting approval. A standalone EG permits offline builds only. Keep power connected after USB loss. Follow the recovery section for actual power loss. A successful default `flash eg` purges NAND revert history.

```json
{
  "project": "FurryKON",
  "release": "v1.4.0_Z5II_Stage_B4_2_SD_Hotload",
  "stock_golden_baseline": "v1.1.0_V3.3C_Stage2D_BH02d_Golden",
  "patch_contract": "z5ii/patch_manifest.json",
  "stack_inputs_one_of": ["--stack-zplugin", "--base-eg"],
  "module_skips": ["--no-ui", "--no-ba2", "--no-af-hooks"],
  "allow_low_bss_page_by_default": false,
  "rollback_target": "pure stock C 1.20",
  "z5ii_sd_hotload": {
    "build_flag": "--with-sd-hotload",
    "build_flag_alias": "--with-sd-loader-b41",
    "readonly_observer_flag": "--with-sd-loader-ro",
    "default_output_name_full": "z5ii-fursuit-v3_3c-stage2d-bh02d-c120-sd-b41.zplugin",
    "units_touched_full": 49,
    "project_version": "FurryKON v1.4.0-sd-rw",
    "build_tag": "b41-04593ae2",
    "z5ii_full_sd_rw_eg_sha256": "b422fb39e59beda233cf2b9d3a49ca848bc27baa754e85be220163fa224f8e95",
    "z5ii_full_sd_rw_plugin_sha256": "87e974c9279f9361121fdf7ae33ff2f3708b167bce9d803cf5d2593d0aeefca7",
    "prepare_command": "prepare-z5ii-sd",
    "diag_command": "python studio/z5ii_ptp_companion.py sd-diag",
    "card_layout": {
      "model_path": "FWEXT/PCNNP754.BIN",
      "request_path": "FURRYKON/Z5II.REQ",
      "safe_flag_paths": ["SAFE.FLAG", "FWEXT/SAFE.FLAG", "FENESTRA/SAFE.FLAG", "FURRYKON/SAFE.FLAG"],
      "filesystem_rule": "All inserted SD cards must be exFAT (or leave second slot empty); FAT32 triggers 0x80001001 on SAFE.FLAG and latches SAFE"
    }
  },
  "z8_c311": {
    "command": "build-z8-plugin",
    "patch_contract": "z8/patch_manifest.json",
    "profiles": ["z8-full", "z8-full-g20_30", "z8-core", "z8-model-only"],
    "physical_camera_verified": false
  },
  "z8_weights_candidate": "FWEXT/PCNNP754.BIN",
  "slot": "754",
  "classes": {"body": 3, "head": 6, "eye": 7},
  "anchors_px": [[11, 11], [35, 35], [90, 90], [175, 175]],
  "input_spec": {"width": 384, "height": 256, "format": "RGB_planar_8bit", "gamma": "Nikon_129pt_AF_LUT_P0_04B0A834"},
  "upstream_open_source_tools": {
    "zflashkit_gui": "https://github.com/AnyZcam/ZFlashKit",
    "zflashcore": "https://github.com/AnyZcam/ZFlashCore",
    "zflashcli": "https://github.com/AnyZcam/ZFlashCli",
    "cardtool": "https://github.com/AnyZcam/cardtool"
  },
  "z5ii_c120_invariants": {
    "requires_exact_stock_eg": true,
    "standalone_eg_auto_flash": false,
    "curves_lf_sha256": "364788fbe86fc7e02cc0408900295df8ea394f2b50c76e83d344d8a5d636a9f9",
    "p0_size_bytes": 134217728,
    "eg_size_bytes": 79915381,
    "physical_sapp_sd_slot_observed": "1",
    "upstream_slot_conflict": true,
    "sd_partition_requirement": "MBR_entry_0_FAT32_no_GPT",
    "bootloader_code_u0_13_crc32_ref": "67d95559",
    "bootloader_code_u0_13_sha256_ref": "547cd90db295a6f680f2cf70e02bf7bf64eab299a3d6af92e8adaae0a5cc1b10",
    "bootloader_full_u0_21_crc32_note": "Per-camera baseline (Unit 14 contains per-body DRAM training SAVE..ENDM); compare before vs after on the SAME body",
    "stock_eg_sha256": "d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c",
    "stock_754_sha256": "3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44",
    "stock_rank_table_sha256": "3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32",
    "golden_full_eg_result_sha256": "5ea6af5317c1ec0207bc86cf817efed193a99abe02dcda4dad6fa9926c844fed",
    "golden_full_zplugin_sha256": "aebfaa5e4fbc2f3211aa97c56f13cb7fb0b63a4f7da601af1c9a7570c79e4ae0",
    "safe_nor_unit_window": [22, 1431]
  }
}
```
