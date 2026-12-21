# Nikon Z5II (C 1.20) 零密钥备份、洁净组装、事务刷写与一键回滚安全手册

> **⚠️ 强烈提醒**：本手册 **仅适用于 Nikon Z5II 固件版本 `C 1.20`（`Ver.01.20.i0`）**（**国行 / 日版 / 美版 / 港版等全球版本均通用**；每台机身独有的 **Unit 14 DRAM 训练参数块** 与尾部 **Units `1432..2047` 校准区** 全程 0 改动）。  
> 在继续前请务必确认：
> 1. **固件版本**：进入相机「设定菜单 → 固件版本」，确认严格为 **`C 1.20`**。若低于 `1.20`（如 `1.00 / 1.10`），请先去尼康官网下载**精确为 `C 1.20`** 的官方固件按标准流程升级（注意：若未来官网已推出 `C 1.30+`，切勿误升超过 `1.20`）；若机身已高于 `1.20`，**请立即停止，切勿强刷或强行降级**。
> 2. **供电与存储卡**：电池电量 **> 70%**，准备一张可格式化的 SD 卡（**必须使用 MBR 分区表 + FAT32**，且插入机身上刻字标记为 **`[1]`** 的 SD 卡槽），并完全理解修改固件存在变砖风险。

---

## 一、安全机制原理（为什么可以安心回退？）

1. **全程 0 解密密钥（路径 A）**：通过上游开源 `AnyZcam` 工具链（SAPP 服务启动模式）直接从自己相机读取明文 128 MiB SPI NOR 备份，不涉及任何尼康专有加密密钥。
2. **绝不触碰引导区、启动参数与校准区**：所有改动被构建脚本的显式硬门禁（不依赖 `assert`，不受 `python -O` 影响）死锁在 `EG` 主固件区（实际写入范围严格落于 NOR Units `22..1241`，远在安全窗 `22..1431` 内），**BootLoader & 逐机 DRAM 训练保存区（Units `0..21`）与传感器/镜头校准尾区（Units `1432..2047`）保持 0 字节改动**。
3. **NAND 事务级一键回滚（`SAPHIST2`）**：`ZFlashCore` 在写入 `.zplugin` 之前，会自动把即将被改写的每一个原厂 64 KiB NOR 单元备份到机身私密 NAND 历史区，且每块擦写前均经 `SCRATCH` 断电保护。后续随时可用一条 `revert` 命令原子还原至 100% 原厂固件。

---

## 二、准备上游开源工具链与制卡（Step 0）

本仓库严格遵守洁净室原则，不包含原厂固件或上游工具二进制。你（或你的 AI Agent）可直接从以下公开开源仓库获取上游工具（均遵循 `CC BY-NC-SA 4.0`，零尼康代码/密钥）：

| 上游开源项目 | 地址 | 用途 |
| :--- | :--- | :--- |
| **ZFlashKit**（图形界面） | [AnyZcam/ZFlashKit](https://github.com/AnyZcam/ZFlashKit) · [anyz.cam](https://anyz.cam) | macOS 12+ / Windows 11 图形化工具：一键制作 MBR+FAT32 启动卡、图解按键进入 SAPP、图形化一键安装/回滚 `.zplugin` |
| **ZFlashCore**（卡内启动程序） | [AnyZcam/ZFlashCore](https://github.com/AnyZcam/ZFlashCore) | 正式发行版（`v0.2.1+`, `dev_extract=0`）用于日常安装/回滚；**若需零密钥导出 128 MiB `P0_read1.bin` 全盘备份**，需在 Linux / WSL2 / **Docker `ubuntu:24.04`**（安装 `gcc-aarch64-linux-gnu`、`python3`、`python3-capstone`）用 `python3 scripts/build.py --model z5ii --dev-extract` 编译开发提取版（`dev_extract=1`，同时支持拉取备份与后续直接 `check`/`install`，无需来回换卡） |
| **ZFlashCli**（跨平台命令行） | [AnyZcam/ZFlashCli](https://github.com/AnyZcam/ZFlashCli) | Windows / macOS / Linux 通用 Go 客户端（`go build -o ZFlashCli .`）；完整命令契约见上游 `docs/GUIDE-PRODUCTION.md` 与 `docs/GUIDE-DEV.md` |
| **cardtool**（跨平台制卡工具） | [AnyZcam/cardtool](https://github.com/AnyZcam/cardtool) | Windows / macOS / Linux 自动将 SD 卡转为 **MBR 分区表**（保留已有文件）并规范写入 `SAPPLED.BIN`（`go build ./cmd/cardtool`） |

### 1. 安装本仓库 Python 依赖（全平台通用，无需 PyTorch）
```bash
pip install -r requirements.txt
```

### 2. 制作 SAPP SD 卡的 4 条硬性规则
1. **分区表必须为 MBR Entry 0 + FAT32**：相机底层卡引导器**不支持 GPT**！64GB 及以上 SDXC 卡默认常为 exFAT/GPT，极易导致开机直接进了正常拍照界面——强烈建议使用 `ZFlashKit` 或 `cardtool add-mbr` + `cardtool boot` 自动制卡，不要盲目手格。
2. **根目录有且仅有一个 `SAPPLED*.BIN`**（文件名长度 `<= 60` 字符，标准命名为 `SAPPLED.BIN`），否则残留的旧 `SAPPLED*.BIN` 会遮蔽新文件。
3. **实机卡槽必须插机身上标记为 `[1]` 的卡槽**：请将制作好的 SAPP 卡插入机身刻字 **`[1]`** 的 SD 卡槽，并**拔空 `[2]` 号卡槽**。（注：部分上游文档曾将底层控制器编号写作 slot 2，实机测试明确以机身刻字 **`[1]`** 槽为准。）
4. **进入 SAPP 模式**：
   - 将 SAPP 卡插入机身 **`[1]`** 槽，关闭相机；
   - 按 `ZFlashKit` 的 Z5II 实机按键图解（同时按住 **监视器模式键 + `AF-ON` + 快门键**），将电源开关拨至 `ON`；
   - 成功进入 SAPP 后：**机身屏幕全黑、背部存储卡读写灯规律闪烁**（例如闪 3 下停一下）；此时用 USB-C 线连接电脑。
   - *进不去排错*：若按组合键后**直接亮屏进了正常拍照界面**，99% 是 ① SD 卡未插在机身刻字 `[1]` 槽或 `[2]` 槽未拔空；② 卡为 GPT 分区表而非 MBR+FAT32；③ 根目录残留多个 `SAPPLED*.BIN`；④ 三个按键未在拨 `ON` 前按死。
   - *退出提示*：处于 SAPP 闪烁等待时拨动电源开关到 `OFF` **无响应属完全正常现象（不是变砖）**；所有电脑端命令返回结束后，拔下 USB-C 线、**抠出电池静置 3 秒再装回**，并取出槽 `[1]` 的 SAPP 卡（或重命名卡内 `SAPPLED.BIN`）即可正常开机。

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

使用本仓库 CLI 校验双读一致性与 `C 1.20` 硬门禁（B+ 分层检查：硬验 79,915,381 B 完整原厂 `EG` 与 8 个锚点单元 SHA-256，自动隔离每台机身独有的 **Unit 14 DRAM 训练参数块** 与尾部校准区 Units `1432..2047`，并打印你这台机身专属的 `bootloader_full_crc32` 基线）：
```bash
python furrykon_cli.py verify-dump --p0 backups/P0_read1.bin --p0-second backups/P0_read2.bin
```
确认返回码为 `0`、`ready_for_auto_flash: true` 且 `boot_warnings: []` 后，请立即将 `P0_read1.bin` 设为只读并多处冷备份，同时记下输出的 **`bootloader_full_crc32`** 供刷后同机对比！

> **同时顺手切出一份纯原厂 EG 应急恢复档**（仅 `79,915,381 B`，供极端情况下 `ZFlashCli flash eg` 安全救回，绝不包含你的引导区与校准区）：
> ```bash
> python furrykon_cli.py extract-eg --p0 backups/P0_read1.bin --out backups/stock_eg_c120.bin
> ```

### 路径 B（备选 · 使用本地已解出的原厂 C 1.20 `EG` 配合正式版 `ZFlashKit`）
本仓库不包含也不提供任何尼康官方固件或解密密钥。如果你没有编译 `dev_extract=1` 的环境、希望直接用官网正式版 `ZFlashKit` 安装，可由你（或你的 AI Agent）在本地自行合规完成：从尼康官网下载官方 `Z5II C 1.20` 固件包，并参考公开开源的尼康固件研究社区工具（如 [WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool) 等社区项目文档）在本地解出明文原厂 `EG`（`79,915,381 B`，或带 2 字节 CRC 尾的 `79,915,383 B`），随后直接传入 `--eg` 校验并构建：
```bash
python furrykon_cli.py verify-dump --eg backups/stock_eg_c120.bin
```
*(若社区工具暂不支持该版本或希望拥有完整本机救砖全盘备份，请始终优先使用全程零密钥的**路径 A**。)*

### 校验失败快速分诊
| `verify-dump` 输出 | 最常见原因 | 处理方式 |
| :--- | :--- | :--- |
| `dual_read_same_file_rejected: true` | `--p0` 与 `--p0-second` 指向了同一个文件 | 必须通过 USB 拉取两份独立文件后再校验 |
| `dual_read_identical: false` | USB 线材/接口抖动导致传输丢包 | 换线/换口重新双读，绝不继续构建 |
| `stock_eg_ok: false` 且 `bootloader_code_known: true` | 机身之前已刷过其他 `.zplugin` 尚未还原 | 先执行 `ZFlashCli --tty <PORT> history` 与 `revert` 还原原厂，再重新拉取 |
| `stock_eg_ok: false` 且 `bootloader_code_known: false` | 机身不是纯净原厂 Z5II `C 1.20` | 立即停止；低于 `1.20` 请先官升精确 `C 1.20`，高于 `1.20` 暂不支持 |
| `stock_eg_ok: true` 但 `boot_warnings` 非空 | 遇到未见过的出厂 BootLoader 批次或非标准参数区布局 | 允许离线构建，但请**先暂停自动刷机**并附只读诊断信息反馈社区复核 |

---

## 四、本地洁净组装与全量离线验签（Tier 1）

在电脑本地一行命令完成「FP16 权重注入 → Design B 低 Gate 曲线 → Stage 2A/2B/2C `BH-02c` 补丁 → 狼头图标与菜单 → SAPLUGIN v6 全量离线回放验签」（全程不接触相机）：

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

**成功核验标准**：
- `"offline_replay_verified": true`
- `"touched_unit_count": 45`（所有单元严格落于 `22..1431`，引导区 `0..21` 与校准区 `1432..2047` 为 0 改动）
- 默认图标下同时匹配实机黄金双哈希：
  - `"eg_result_sha256": "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12"`（`matches_live_verified_golden_eg: true`）
  - `"plugin_sha256": "bbd544c1cb81236ee8d43be96efe760b325f1cbac0d42a83d9c056ed5f4e9308"`（`matches_live_verified_golden_plugin: true`）

### 可选：使用自定义图标（`--icons-dir`）
默认使用内置 1px 细描边狼头图标。如需更换，准备包含以下 4 个 **8-bit 灰度 PNG** 的目录并通过 `--icons-dir <目录>` 传入（构建器自动强制校验尺寸、zlib `wbits` 与原厂字节上限）：
- `paw_1693_72x36.png`（`72×36`，`<= 394 B`，`wbits <= 12`）
- `paw_16a1_64x32.png`（`64×32`，`<= 367 B`，`wbits <= 12`）
- `paw_169f_24x32.png`（`24×32`，`<= 244 B`，`wbits <= 10`）
- `paw_16a0_28x36.png`（`28×36`，`<= 361 B`，`wbits <= 11`）

---

## 五、事务刷写、升级、回滚与应急恢复

### 方式 1（最省心）：使用 `ZFlashKit` 图形界面
进入 SAPP 模式连接 USB-C 后，打开 [ZFlashKit](https://anyz.cam)：
- **首次安装**：直接选择 `build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin`，点击 **Install**；
- **升级覆盖**：先点 **Revert** 还原原厂，再选新版 `.zplugin` 点 **Install**；
- **随时卸载**：点 **Revert** 即可原子还原出厂 `C 1.20`。

### 方式 2：使用 `ZFlashCli` 命令行（Windows / macOS / Linux 通用）

> **关键原则**：**永远先查 `history`！** 全新原厂机 `history` 为 `state=empty`，**不要在空历史状态盲目执行 `revert`**；只有已安装旧版插件（`state=present`）需要升级时，才先 `revert` 再 `install`。

#### 1. 检查当前插件历史状态
```bash
ZFlashCli --tty <PORT> history
```

#### 2A. 全新原厂机首次安装（`history` 显示 `state=empty`）
```bash
# 1) 只读干跑校验（--upload --in 会先将本地 .zplugin 传给机身端并预检，不写任何 Flash）
# 2) 正式事务安装（install 直接引用上一步刚上传好的远端文件名；执行前可用 ZFlashCli install --help 核对当前版本语法）
# 3) 复查 history 确认激活（路径 A 可直接沿用同一张 dev_extract=1 启动卡，无需换卡）
ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
ZFlashCli --tty <PORT> history
```

#### 2B. 已有插件升级重刷（`history` 显示 `state=present`）
```bash
# 先还原旧插件并确认 state=empty，再 check + install 新包
ZFlashCli --tty <PORT> revert
ZFlashCli --tty <PORT> history
ZFlashCli --tty <PORT> check --upload --in build/z5ii/z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
ZFlashCli --tty <PORT> install z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin
```

#### 3. 刷后必看核验项
1. 全部 45 块 NOR 单元均回报 `status=ok`，结尾无报错且 `history` 显示插件已激活；
2. *(仅在使用 `dev_extract=1` 构建时可用；正式版 `ZFlashCore` 已刻意禁用 `nor-hash`)*：执行 `ZFlashCli --tty <PORT> nor-hash 0x0 0x160000`，确认**严格等于本机刷前 `verify-dump` 输出的 `bootloader_full_crc32`**（同机自比证明 BootLoader 与 Unit 14 DRAM 参数区 0 改动；另可抽查 `nor-hash 0x0 0xE0000`，参考机代码区为 `67d95559`）。

确认无误后：拔掉 USB-C 线 → **取出电池静置 3 秒再装回** → 取出槽 `[1]` 的 SAPP 卡（或删除/重命名 `SAPPLED.BIN`）→ 正常开机！

#### 4. 随时一键还原原厂固件
进入 SAPP 模式后执行：
```bash
ZFlashCli --tty <PORT> revert
ZFlashCli --tty <PORT> history   # 确认回到 state=empty
```

#### 5. 极端情况应急恢复（断电 / 历史区被清空）
- **刷写或回滚中途断电/断线**：**切勿尝试正常开机！** 直接用按键组合重新进 SAPP 模式，执行 `ZFlashCli --tty <PORT> revert`，上游 `ZFlashCore` 会自动识别撕裂单元并从 NAND `SCRATCH` 逐块恢复原厂。
- **若误操作执行过 `history purge` 导致无法 `revert`**：可用第三节切出的本机原厂 `stock_eg_c120.bin` 执行：
  ```bash
  ZFlashCli --tty <PORT> flash eg --upload --in backups/stock_eg_c120.bin
  ```
  `flash eg` 会自动做写入前校验，且**严格只写 NOR EG 区（`0x160000+`），绝不触碰引导区（`0..21`）或校准区（`1432..2047`）**。严禁将整盘 128 MiB `P0_read1.bin` 或他机备份直接覆写引导区或校准区！

---

## 六、实机验收与机内必查设置

1. **菜单与图标**：照片/视频「拍摄对象侦测选项」与 `i` 菜单中，`Furry`（日语 `ケモノ`）位于第 2 位并显示专属 1px 狼头图标；`人物 / 动物 / 鸟类 / 车辆` 全部保留且零回归。
2. **激活主体侦测的对焦区域设置（新手最容易漏掉！）**：
   - 尼康原厂逻辑下，**单点 AF（`[  ]`）不会运行主体侦测**。
   - 请将对焦模式设为 **`AF-C`**，AF 区域模式设为 **宽区域 AF（S/L/C1/C2）/ 3D 跟踪 / 自动区域 AF**，主体侦测选为 **`Furry`**。
3. **兽眼对焦与 `< >` 切眼验收**：对准正脸双眼可见的兽装，确认绿色眼部对焦框旁出现 `< >` 切眼箭头，拨动多重选择器左右键（或摇杆 / 宽区域 `Fn` 切眼）丝滑切换左右眼，按 `OK` 取消手动眼锁定。
