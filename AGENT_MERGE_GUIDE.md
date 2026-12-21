# AGENT_MERGE_GUIDE.md — AI Agent 冷启动全链路落地协议（中文主版 / Cold-Start Agent Guide）

> **适用对象**：第一次阅读本仓库的任意 AI 编程代理（Antigravity、Claude Code、OpenAI Codex、Cursor 等），负责引导普通用户在一台**任意地区（国行 / 日版 / 美版 / 港版等）的原厂 Nikon Z5II（`C 1.20`）或 Nikon Z8（`C 3.11`）**上，从零安全落地 **FurryKON**（`V3.3C` 权重 + `Design B` 曲线 + `Z5II Stage 2A/2B/2C BH-02c` 原生 `< >` 切眼与狼头 UI）。
>
> **核心铁律**：本仓库 **100% Clean-Room**，包含 **0 字节** 尼康原厂固件、原厂指令、解密密钥或成品 `.zplugin`。**未经用户明确逐项确认，Agent 严禁向相机执行任何写入类命令，也严禁将用户的 `P0_*.bin` / `stock_eg*.bin` / `.zplugin` 提交到 Git。**

---

## 一、快速判定：你的用户该走哪条路？（冷启动决策树）

在动手前，先向用户确认两件事：**① 相机型号**、**② 相机「设定菜单 → 固件版本」**、**③ 电脑系统（Windows / macOS / Linux，有无 WSL2 或 Docker）**。

| 场景 | 固件版本 | 推荐路径 | 一句话执行策略 |
| :--- | :--- | :--- | :--- |
| **Nikon Z5II** | **低于 `C 1.20`**（如 `1.00 / 1.01 / 1.10`） | 先官方升级 → 再走 **路径 A / B** | 引导用户去尼康官网下载**精确版本号 `C 1.20`** 的官方固件包（注意：若未来官网默认挂出 `C 1.30+`，**切勿误升超过 `1.20`**），按官方 SD 卡方式升级至 `C 1.20` 后继续。 |
| **Nikon Z5II** | **严格等于 `C 1.20`（`Ver.01.20.i0`）** | **路径 A（推荐 · 0 密钥）** 或 **路径 B（免编译）** | **全球各版本 Z5II 通用**（`EG` 主固件全球一致；每台机身独有的 **Unit 14 DRAM 训练保存块** 与尾部 **Units `1432..2047` 校准区** 均由 `verify-dump` 按 B+ 分层门禁妥善隔离，全程 0 改动）。 |
| **Nikon Z5II** | **高于 `C 1.20`**（未来 `C 1.30+`） | **⛔ 立即止损** | 严禁强刷本仓库 `C 1.20` 补丁，也不要盲目强行降级。等待社区针对新版本重对齐地址偏移（架构原理见 `docs/02_z5ii_expeed7_firmware_architecture.md`）。 |
| **Nikon Z8** | **`C 3.11`** | **Tier 0 热加载（第 5 节）** | 零写机身 ROM，仅组装 `PCNNP754_FURSUIT_V3_3C.BIN` 放 SD 卡由 Fenestra 热加载，拔卡重启即恢复原厂。 |

---

## 二、洁净室边界：哪些本仓库不提供，Agent 应如何合规独立补齐？

本仓库出于法律与安全边界，**不分发**上游刷机二进制、尼康原厂固件或解密密钥。**作为用户的 AI Agent，你需要帮用户本地补齐以下两块独立拼图**：

### 拼图 1：上游开源刷机与制卡工具链（`AnyZcam` 生态，CC BY-NC-SA 4.0，0 尼康代码/密钥）

| 上游仓库 | 用途 | Agent 本地获取方式 |
| :--- | :--- | :--- |
| **[AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit)**（[anyz.cam](https://anyz.cam)） | macOS 12+ / Windows 11 图形化客户端：一键制卡、图解进 SAPP、图形化一键安装/回滚 `.zplugin` | 直接让用户从官网下载安装包（走**路径 B** 时最省心） |
| **[AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore)** | 放入 SD 卡根目录的 SAPP 服务启动程序（`SAPPLED.BIN`） | **正式版（`v0.2.1+`, `dev_extract=0`）**：含 `hello/info/history/check/install/revert/flash eg`，但**刻意禁用了 `nor-pull` 与 `nor-hash`**。<br>**开发提取版（`dev_extract=1`）**：走**路径 A** 时本地编译，**同时包含只读全盘备份（`nor-pull`/`nor-hash`）与完整安装/回滚能力**。<br>*(注：上游 `ZFlashCore` 目录即使列为 Z5II `C 1.10`，其 `check`/`install` 仅约束 `NIKON/Z5II`、长度上限 `<= 80,050,549 B` 与 128,286 条原像校验，`flash eg` 亦兼容；但**严禁依赖机端代替主机侧版本识别**，必须始终以本仓库 `verify-dump` 的完整 `C 1.20` `EG` SHA-256 为硬门禁！)* |
| **[AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli)** | 跨平台（Win/macOS/Linux）Go 命令行客户端 | `git clone` 后 `go build -o ZFlashCli .`（先读上游 `docs/GUIDE-PRODUCTION.md` 与 `docs/GUIDE-DEV.md` 核对最新子命令参数） |
| **[AnyZcam/cardtool](https://github.com/AnyZcam/cardtool)** | 跨平台 MBR+FAT32 制卡工具 | `git clone` 后 `go build ./cmd/cardtool`，避免手动格式化成 GPT 导致无法进 SAPP |

> **如何替纯 Windows / macOS 用户编译 `ZFlashCore --dev-extract`（路径 A 关键）？**
> - **有 Linux 或 Windows WSL2（Ubuntu 24.04）**：安装 `aarch64-linux-gnu-gcc`、`python3`、`python3-capstone`，在 `ZFlashCore` 仓库内阅读其 `README.md` / `scripts/build.py`，执行 `python3 scripts/build.py --model z5ii --dev-extract` 即可产出 `SAPPLED.BIN`。
> - **没有 WSL2（纯 Windows / macOS）但装有 Docker Desktop**：直接拉一个临时 `ubuntu:24.04` 容器挂载 `ZFlashCore` 目录，在容器内 `apt-get update && apt-get install -y gcc-aarch64-linux-gnu python3 python3-capstone` 后运行同一条 `python3 scripts/build.py --model z5ii --dev-extract`，几分钟就能零污染编译出 `SAPPLED.BIN`！
> - **既不想装 WSL2 也不想装 Docker**：改走下面的 **路径 B**。

### 拼图 2：用户自己的原厂 Z5II `C 1.20` 明文基准输入（二选一）

- **路径 A（强烈推荐 · 全程 0 解密密钥 + 附带本机救砖冷备份）**：
  - 完全不需要任何尼康固件密钥，也无需下载官方加密固件包！
  - 直接用上面编好的 `ZFlashCore`（`dev_extract=1`）+ `ZFlashCli nor-pull` 从用户自己的 Z5II 相机里拉出两份 128 MiB 明文全盘备份（`P0_read1.bin`、`P0_read2.bin`），再传给 `furrykon_cli.py --p0`。
  - **额外优势**：同一张 `dev_extract=1` 卡拉完备份后，**无需换卡**即可直接继续完成 `check` → `install` → `nor-hash` 全流程；且用户手里永久留有一份独一无二的本机校准尾区冷备份。
- **路径 B（免编译 `dev_extract` · 配合官网 `ZFlashKit` 图形界面安装）**：
  - 本仓库不提供、也不内置任何尼康官方固件解密密钥。如果用户希望直接用官网现成的 `ZFlashKit` 而不自己编译 `dev_extract=1`，**Agent 应引导用户自主合法获取本机基准 `EG`**：
    1. 让用户自行前往尼康官方网站下载其相机对应的官方 `Z5II C 1.20` 固件更新文件；
    2. Agent 自行检索并查阅公开的尼康固件研究社区开源工具（例如公开仓库 [WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool) 及同类开源固件解析项目），由用户在其本地依法解包得到明文 `EG` 段（`79,915,381 B`，或带 2 字节尼康 CRC 尾的 `79,915,383 B`）；
    3. 运行 `python furrykon_cli.py verify-dump --eg <stock_eg_c120.bin>` 验证 SHA-256 严格等于 `d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c` 后，直接 `--eg` 构建 `.zplugin` 并拖进官网 `ZFlashKit` 安装。
  - *(注意：若社区工具暂不支持某版本解包，或用户想保留完整救砖冷备份，**请始终优先走零密钥的路径 A**。)*

---

## 三、Z5II `C 1.20` 六步标准执行状态机（含强制人工确认点）

### 阶段 0：准备本仓库离线构建环境（Python 3.10+ & NumPy，无需 PyTorch）

```bash
pip install -r requirements.txt
```

### 阶段 1：制作 SAPP 启动卡并引导用户进入 SAPP 模式

向用户逐项确认以下 **4 条实机硬规**：
1. **电量 > 70%**，备份好卡内原有照片（制卡可能格式化 SD 卡）；
2. **分区表必须为 MBR（Entry 0）+ FAT32**（Z5II 卡引导器**不支持 GPT**！大容量 SDXC 默认常为 exFAT/GPT，必须用 `AnyZcam/cardtool` 或 `ZFlashKit` 制作，不要直接靠系统资源管理器手格）；
3. **根目录有且仅有一个 `SAPPLED*.BIN`**（文件名长度 `<= 60` 字符，标准命名为 `SAPPLED.BIN`，清理掉任何旧的 `SAPPLED*.BIN` 防止遮蔽）；
4. **物理插槽强制规则（实机验证）**：将 SAPP 卡插入机身上刻字标记为 **`[1]`** 的 SD 卡槽，**拔空 `[2]` 号卡槽**。（注：部分早期上游对照表曾把底层编号写作 slot 2，实机务必以机身物理刻字 **`[1]`** 为准。）

**引导用户进入 SAPP 模式**：
- 相机保持 `OFF`，槽 `[1]` 插入 SAPP 卡、槽 `[2]` 留空；
- 按住 **`监视器模式键` + `AF-ON` + `快门键`** 不放，将电源开关拨至 `ON`；
- **成功特征**：**屏幕保持全黑 + 机身背部存储卡读写灯规律闪烁**（例如闪 3 下停一下）。此时用可靠的数据线（USB-C）连上电脑。

> **⚠️ 陌生 Agent 必知排错表（进不去 / 退不出 / 找不到串口）**
> | 现象 | 真实原因 | 立即处理办法 |
> | :--- | :--- | :--- |
> | 按组合键开机后**直接亮屏进了正常拍照界面** | ① 卡插了 `[2]` 槽或 `[2]` 槽没拔空；② 卡是 GPT 分区表非 MBR+FAT32；③ 根目录有多个 `SAPPLED*.BIN` 或文件名不对；④ 三个按键未在拨 `ON` 前按死 | 逐一核对上述 4 项，使用 `cardtool` 重新检查分区表 |
> | 灯规律闪烁时，**拨动电源开关到 `OFF` 完全没反应** | **完全正常！** SAPP 驻留态下物理电源开关不触发常规关机 | **不要慌！** 确认电脑端命令已执行完毕 → 拔掉 USB-C 线 → **直接抠出电池静置 3 秒** → 取出 `[1]` 槽 SAPP 卡 → 装回电池正常开机 |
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

校验双读一致性与 `C 1.20` 不可变指纹（自动忽略各机独有的 `1432..2047` 校准尾区）：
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
  - `bootloader_full_crc32`（`0x0..0x160000`）：**每台 Z5II 独有！** 因 `Unit 14`（`0xE0000..0xEFFFF`）存有逐机 DRAM 训练保存块（`SAVE..ENDM`），不同机身的该值必然不同，请记下此值作为**本机刷前/刷后 `nor-hash 0x0 0x160000` 零改动对比基线**。
  - `bootloader_code_crc32`（`Units 0..13`, `0x0..0xE0000`）：已知参考机为 `67d95559`（`bootloader_code_known: true`），且 `boot_params_layout_ok: true`、`boot_u15_erased: true`、`boot_reserved_erased: true`。
  - 若 `ready_for_auto_flash: false` 且 `boot_warnings` 非空（例如未见过的硬件批次 `Units 0..13` 或异常参数布局）：**虽然原厂 `EG` 已匹配并允许离线构包，但 Agent 必须暂停自动刷写并提示用户先人工/社区复核**！

**校验失败自动分诊**：
- `dual_read_same_file_rejected: true` → `--p0` 与 `--p0-second` 指向了同一个文件，必须重新拉取两份独立备份；
- `dual_read_identical: false` → USB 线/口传输抖动，换线重拉，绝不凑合继续；
- `stock_eg_ok: false` 且 `bootloader_code_known: true` → 机身内极可能已刷过其他 `.zplugin` 尚未还原，先运行 `ZFlashCli --tty <PORT> history` 与 `revert` 还原原厂，再重新拉取纯净 `P0_read1.bin`；
- `stock_eg_ok: false` 且 `bootloader_code_known: false` → 输入不是纯净原厂 Z5II `C 1.20`，**立即停止**。

**顺手切出原厂应急 `EG`（路径 A 强烈建议，1 秒完成）**：
```bash
python furrykon_cli.py extract-eg --p0 backups/P0_read1.bin --out backups/stock_eg_c120.bin
```
同时提醒用户把 `backups/P0_read1.bin` 和 `backups/stock_eg_c120.bin` 设为只读并异地备份。

---

### 阶段 3：纯离线本地洁净组装与全量回放验签（不碰相机）

```bash
# 路径 A（使用 --p0；路径 B 替换为 --eg backups/stock_eg_c120.bin）
python furrykon_cli.py build-z5ii \
  --p0 backups/P0_read1.bin \
  --profile z5ii-full \
  --out-dir build/z5ii
```

可选配置档（`--profile`）：
- **`z5ii-full`** *（主推黄金版）*：`V3.3C` + `valopt_g25_35`（`0.25/0.35/0.80`）+ Stage 2A（模式 6 隔离防跳）+ Stage 2B（BA2 全局 Top-32 + 动态 ROI `1.5×/1.8×`）+ Stage 2C `BH-02c`（取景器原生 `< >` 切眼 + Role 1 同步 + 3 帧抗闪回 + `OK` 取消）+ `Furry`/`ケモノ` 第 2 位菜单与 1px 狼头图标；
- `z5ii-full-g20_30`：同满血版，但启用极限远景小眼曲线表（`0.20/0.30/0.80`）；
- `z5ii-model-only`：0 代码改动 / 0 UI 改动，仅替换 `754` 权重 + 原厂 BA2 安全曲线表（`0.30/0.50/0.80`）；
- 可选 `--icons-dir <目录>` 传入 4 个自定义 8-bit 灰度 PNG（构建器自动校验尺寸、字节数与 zlib `wbits`）。

**刷前必核对的 4 项离线输出（缺一不可，必须展示给用户）**：
1. `offline_replay_verified == true`
2. `touched_unit_count == 45`（全部严格落在 NOR Units `22..1431`；引导区 `0..21`、校准尾区 `1432..2047`、UI `Unit 239` 与共享 `Unit 1000` 均为 **0 改动**）
3. 默认图标 `z5ii-full` 下：`eg_result_sha256 == "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12"`（`matches_live_verified_golden_eg == true`）
4. 默认图标 `z5ii-full` 下：`plugin_sha256 == "bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308"`（`matches_live_verified_golden_plugin == true`）

---

### 阶段 4：🚦 强制人工确认点 → 事务安全刷写 / 升级 / 回滚

**在执行任何写操作前，Agent 必须暂停并向用户明确汇报：**
> 「已通过全部离线回放验签与双黄金 SHA-256 核验（仅修改 `EG` 内 45 块单元，0 改动引导区与校准区）。请确认：① 黄金备份已妥善保存；② 电池电量 > 70%；③ SAPP 卡位于机身 `[1]` 槽；④ 串口为 `<PORT>`（`VID_1209&PID_0001`）；⑤ 同意开始写入相机 NOR。」

得到用户明确答复后，二选一执行：

#### 方式 1（最省心）：图形界面 `ZFlashKit`（[anyz.cam](https://anyz.cam)）
打开 `ZFlashKit`，选 `build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin` 点击 **Install**（若升级覆盖旧插件，先点 **Revert** 再点 **Install**）。

#### 方式 2（命令行）：`ZFlashCli`（路径 A 可直接沿用当前 `dev_extract=1` 卡，无需换卡）
1. **永远先查 `history`**（**切勿**在 `state=empty` 的纯净原厂机上盲目跑 `revert`！）：
   ```bash
   ZFlashCli --tty <PORT> history
   ```
   - 若为 `state=empty`（纯净原厂机）：直接进入下一步 `check` + `install`；
   - 若为 `state=present`（已有旧插件）：先跑 `ZFlashCli --tty <PORT> revert`，再查 `history` 确认回到 `state=empty`。
2. **先只读干跑 `check`（同步上传 `.zplugin` 到远端），再正式 `install`（引用刚上传的文件名）**：
   ```bash
   # 说明：--upload --in <本地路径> 会将文件传给相机端并做只读预检，
   # 因此下一条 install 只需传远端文件名（执行前可先跑 ZFlashCli install --help 核对当前 CLI 语法）
   ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
   ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
   ZFlashCli --tty <PORT> history
   ```
3. **刷后引导区 0 改动抽查（仅 `dev_extract=1` 可用；正式版刻意禁用 `nor-hash`）**：
   ```bash
   # 1) 同机整段零改动自检：必须严格等于本机刷前 `verify-dump` 输出的 `bootloader_full_crc32`！
   ZFlashCli --tty <PORT> nor-hash 0x0 0x160000
   # 2) （可选）不含逐机 DRAM 参数区 (u14..15) 的代码区核对：参考机为 67d95559
   ZFlashCli --tty <PORT> nor-hash 0x0 0xE0000
   ```
4. **随时一键还原 & 极端断电救援**：
   - **日常还原原厂**：进 SAPP 后执行 `ZFlashCli --tty <PORT> revert`（自动从机身 NAND `SAPHIST2` 原子还原原厂 45 块单元）；
   - **刷写中途断线/断电**：**严禁尝试正常开机！** 直接用按键重新进 SAPP 模式，执行 `ZFlashCli --tty <PORT> history` 与 `revert`（`ZFlashCore` 会自动从 NAND `SCRATCH` 补回撕裂单元）；
   - **极端终极兜底（若误清过历史区）**：用阶段 2 切出的 `backups/stock_eg_c120.bin` 执行 `ZFlashCli --tty <PORT> flash eg --upload --in backups/stock_eg_c120.bin`（**只写 NOR `EG` 区，绝不碰引导区 `0..21` 与校准区 `1432..2047`**）。

---

### 阶段 5：安全退出 SAPP 与实机验收清单

1. 拔下 USB-C 线 → **抠出电池静置 3 秒** → 取出 `[1]` 槽 SAPP 卡（或将卡内 `SAPPLED.BIN` 重命名/移走）→ 装回电池开机；
2. 检查照片/视频「AF/MF 拍摄对象侦测选项」及 `i` 菜单：第 2 行为 **`Furry`**（日语 `ケモノ`）+ 1px 狼头图标；`人物 / 动物 / 鸟类 / 车辆` 全部保留且正常工作；
3. **新手必设的对焦区域（极重要！）**：
   - 尼康原厂**单点 AF** 不运行主体侦测！
   - 引导用户将机身切到 **`AF-C`** + **宽区域 AF（S/L/C1/C2）/ 3D 跟踪 / 自动区域 AF**，主体侦测选 **`Furry`**；
4. 对准可见双眼的兽装，验证绿框旁出现 `< >` 切眼箭头、多重选择器/摇杆可丝滑切换左右眼，按 `OK` 取消手动锁定。

---

## 四、Nikon Z8 `C 3.11` 路线（Tier 0 · Fenestra SD 热加载 · 零写 ROM）

官方 `Z_8_0311.bin` 为加密固件；Z8 用户可在本地使用开源 [WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool) 自行从合法官方包提取原厂 `pcnnp_754_airplane.bin`（SHA-256 `3962a9c1...c44`），再用本仓库组装 [WonderLantern/Fenestra](https://github.com/WonderLantern/Fenestra) / [YCX81/fenestra-z8](https://github.com/YCX81/fenestra-z8) 热加载文件：

```bash
python furrykon_cli.py build-z8 \
  --stock-model "<你的原厂_pcnnp_754_airplane.bin>" \
  --out-dir build/z8
```
预期产物：`build/z8/PCNNP754_FURSUIT_V3_3C.BIN`（`1,540,614 B`，SHA-256 `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd`）。

---

## 五、全量校验指纹表（Exact Verification Digests）

| 产物 | 字节数 | 要求精确 SHA-256 | 用途 |
| :--- | ---: | :--- | :--- |
| `pcnnp_754_fursuit_v3_3c.bin` | `1,540,736` | `7902ba5c8c3f51dd08548dff9c4c7153c0921c0b176ab46850b01f5c79f9745f` | Z5II C 1.20 (`P0 0x025F0000`) |
| `PCNNP754_FURSUIT_V3_3C.BIN` | `1,540,614` | `c51824ed32192f95378b1992b1d27604440128c16e12ad4862af17a396c535dd` | Z8 C 3.11 Fenestra SD 热加载 (`slot=4, tag=754`) |
| `rank_table_754_v3_3c_designB_valopt_g25_35.bin` | `48,068` | `e3cb29170a1dafd9e69c4a845281111a3e2fbb839bcbc6e234a068b1f8b03821` | Z5II `z5ii-full` 主推表 (`0.25/0.35/0.80`) |
| `rank_table_754_v3_3c_designB_valopt_g20_30.bin` | `48,068` | `5f1ec75fccfeb16f2205ab7972aeae4f3f297339558b904a87738dffba5cbb6b` | Z5II `z5ii-full-g20_30` 极限远景表 (`0.20/0.30/0.80`) |
| `rank_table_754_v3_3c.bin` | `48,068` | `ec141b22776d816cae8029e32c361048704a9960c539c55b845a0ad90d2dbc96` | Z5II 原厂 BA2 / `z5ii-model-only` (`0.30/0.50/0.80`) |
| `z5ii-full` Result Patched EG | `79,915,381` | `01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12` | 实机验证黄金补丁 EG |
| `z5ii-full` `.zplugin`（默认图标） | 确定性 | `bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308` | 实机验证黄金 SAPLUGIN v6 包 |

> **关键 BA2 隔离规则**：严禁把低 Gate 表（`g25_35` / `g20_30`）配给未打补丁的原厂 BA2（`Unit 500`），否则细尺度弱候选会挤爆原厂 32 槽先到先得缓冲导致大兽头掉失。`furrykon_cli.py` 已通过 `--profile` 自动硬锁，请勿手动混搭。

---

## 六、Machine-Readable Integration Contract (`JSON` · English Compact Summary)

> **English Cold-Start Quick Rule**: Check camera is **Nikon Z5II `C 1.20`** (any region; update to exact `C 1.20` if lower, **STOP** if higher) → **Path A (Zero Keys, Recommended)**: compile `AnyZcam/ZFlashCore` (`--model z5ii --dev-extract`, via Linux / WSL2 / Docker `ubuntu:24.04`) + `ZFlashCli` + `cardtool`, prepare MBR+FAT32 SD card in **physical Slot `[1]`** (Slot `[2]` empty), dual-read `nor-pull 0 0x08000000` → `verify-dump --p0 --p0-second` → `extract-eg` → `build-z5ii --profile z5ii-full` → require explicit human approval → `history` → (`revert` only if `state=present`) → `check --upload --in <local.zplugin>` → `install <filename>` → remove USB, pull battery 3s, remove SAPP card → set `AF-C` + Wide/3D/Auto-area AF + `Furry`. **Path B (No `dev_extract` build)**: user lawfully obtains & locally decrypts their own official Z5II `C 1.20` plaintext `EG` (`d6280b26...6c44c`) via community open-source tools, builds via `--eg`, and installs with stock `ZFlashKit` GUI (`https://anyz.cam`).

```json
{
  "project": "FurryKON",
  "release": "v1.0.3_V3.3C_Stage2C_BH02c_Golden",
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
    "all_regions_supported": true,
    "p0_size_bytes": 134217728,
    "eg_size_bytes": 79915381,
    "physical_sapp_sd_slot_label": "1",
    "sd_partition_requirement": "MBR_entry_0_FAT32_no_GPT",
    "bootloader_code_u0_13_crc32_ref": "67d95559",
    "bootloader_code_u0_13_sha256_ref": "547cd90db295a6f680f2cf70e02bf7bf64eab299a3d6af92e8adaae0a5cc1b10",
    "bootloader_full_u0_21_crc32_note": "Per-camera baseline (Unit 14 contains per-body DRAM training SAVE..ENDM); compare before vs after on the SAME body",
    "stock_eg_sha256": "d6280b2678ec68883189520ebfb24e03f1371a5b44303c015d9ae5a5d556c44c",
    "stock_754_sha256": "3962a9c1c2f2e0fb298cde36fa4254805d7d19495af88e732c33417c83db3c44",
    "stock_rank_table_sha256": "3f5bb2f98df106cbaa2e0a3b7e4e4a282f675774138f88bf5496c12de2919a32",
    "golden_full_eg_result_sha256": "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12",
    "golden_full_zplugin_sha256": "bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308",
    "safe_nor_unit_window": [22, 1431]
  }
}
```
