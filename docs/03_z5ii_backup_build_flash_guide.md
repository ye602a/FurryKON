# Nikon Z5II (C 1.20) 零密钥备份、洁净组装、事务刷写与一键回滚安全手册

> **⚠️ 强烈提醒**：本手册 **仅适用于 Nikon Z5II 固件版本 `C 1.20`（`Ver.01.20.i0`）**。  
> 在继续前请确认：**电池电量 > 70%**，已准备好一张可格式化的 SD 卡（必须插入相机 **SD 槽 1**），并完全理解修改相机固件存在变砖风险。

---

## 一、安全机制原理（为什么可以安心回退？）

1. **全程 0 解密密钥**：通过开源 `ZFlashCore` / `ZFlashKit`（SAPP 模式）从相机直接读取明文 128 MiB SPI NOR 备份，不涉及任何尼康加密密钥。
2. **绝不触碰引导区与校准区**：所有改动被构建脚本的硬门禁死锁在 `EG` 主固件区（NOR Units `22..1431`），**BootLoader（Units `0..21`）与每台机身独有的传感器/镜头校准尾区（Units `1432..2047`）保持 0 字节改动**。
3. **NAND 事务级一键回滚（`SAPHIST2`）**：`ZFlashCore` 在写入 `.zplugin` 之前，会自动把即将被改写的每一个原厂 64 KiB NOR 单元备份到机身 NAND 历史区。后续随时可用一条 `revert` 命令原子还原至 100% 原厂固件；即使极端情况无法正常开机，只要 BootLoader 未损，依然可通过 SD 槽 1 进入 SAPP 模式用你的黄金双读备份 `P0_read1.bin` 全盘救回。

---

## 二、准备环境与双读黄金备份（Step 0 · 强制不可跳过）

1. **安装 Python 依赖**（仅需 Python 3.10+ & NumPy，无需 PyTorch）：
   ```bash
   pip install -r requirements.txt
   ```
2. **准备上游开源 `ZFlashCore` / `ZFlashKit` 工具链**：
   - 按上游 `ZFlashCore` 开源项目指引，为 Z5II `C 1.20` 准备 `SAPPLED-Z5II.BIN`（放到 FAT32 SD 卡根目录，插入 **SD 槽 1**）以及主机端 `ZFlashCli.exe`。
3. **进入 SAPP 模式**：
   - 将装有 `SAPPLED-Z5II.BIN` 的 SD 卡插入 **槽 1**，USB-C 连接电脑，开机进入 SAPP（机身黑屏、SD 读写灯规律闪烁）。
   - *提示*：在 SAPP 闪烁等待状态下拨动机身电源开关可能无响应，属正常现象；操作全部完成后直接取下电池再装回即可冷启动。
4. **确认正确串口（严禁误选 COM1！）**：
   在 Windows PowerShell 中只筛选 `VID_1209&PID_0001`：
   ```powershell
   Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -match 'VID_1209&PID_0001' } | Select-Object Name, PNPDeviceID
   ```
   记下对应的 `COMx`（例如 `COM3`）。
5. **连续双读 128 MiB NOR 并验证字节 100% 一致**：
   ```powershell
   ZFlashCli.exe --tty COM3 --no-ep0 nor-read 0x0 0x8000000 --out backups\P0_read1.bin
   ZFlashCli.exe --tty COM3 --no-ep0 nor-read 0x0 0x8000000 --out backups\P0_read2.bin
   ```
   接着使用本仓库整合工具校验（会自动核对双读完全一致、BootLoader CRC-32 `96372dab`、Stock EG SHA-256 及 `754` 切片哈希，并自动忽略每台相机不同的尾部校准区）：
   ```powershell
   python furrykon_cli.py verify-dump --p0 backups\P0_read1.bin --p0-second backups\P0_read2.bin
   ```
   **必须看到全部 `true` 且返回码为 `0` 后**，将 `P0_read1.bin` 设为只读并多处冷备份！

---

## 三、本地洁净组装与全量离线验签（Tier 1）

在电脑本地一行命令完成“纯权重注入 → 曲线组装 → Stage 2A/2B/2C `BH-02c` 补丁 → 图标/菜单 → SAPLUGIN v6 全量离线回放校验”（全程不接触相机）：

```powershell
python furrykon_cli.py build-z5ii `
  --p0 backups\P0_read1.bin `
  --profile z5ii-full `
  --out-dir build\z5ii
```

**成功核验标准**：
- 终端输出 `"offline_replay_verified": true`
- `"touched_unit_count": 45`（所有单元均在 `22..1431` 之间）
- 默认图标下 `"eg_result_sha256": "01c26570de9395290796f884e7930d1771d9098bd90e365abb6d943d1989ce12"` 与 `"matches_live_verified_golden_eg": true`

### 可选：使用自定义图标（`--icons-dir`）
默认使用内置 1px 细描边狼头图标。如需更换自己的图标，准备包含以下 4 个 **8-bit 灰度 PNG** 的目录并通过 `--icons-dir <目录>` 传入（构建器会自动强制校验尺寸、zlib `wbits` 与原厂槽字节上限）：
- `paw_1693_72x36.png`（`72×36`，`<= 394 B`，`wbits <= 12`）
- `paw_16a1_64x32.png`（`64×32`，`<= 367 B`，`wbits <= 12`）
- `paw_169f_24x32.png`（`24×32`，`<= 244 B`，`wbits <= 10`）
- `paw_16a0_28x36.png`（`28×36`，`<= 361 B`，`wbits <= 11`）

---

## 四、事务刷写、校验与一键回滚

### 1. 首次安装或升级（务必先 `revert` 清空旧事务，再 `check` + `install` + 核对 BootLoader）
```powershell
$plugin = 'build\z5ii\z5ii-fursuit-v3_3c-stage2c-bh02c-c120.zplugin'
ZFlashCli.exe --tty COM3 --no-ep0 batch `
  revert `
  --next check --upload --in $plugin `
  --next install (Split-Path -Leaf $plugin) `
  --next nor-hash 0x0 0x160000
```
**刷后必看 3 项结果**：
1. 全部 45 块 NOR 单元均回报 `status=ok`；
2. 结尾出现 `DONE PLUGIN active`；
3. `nor-hash 0x0 0x160000` 严格等于 **`96372dab`**（证明 BootLoader 零改动）。

确认无误后，拔掉 USB-C 线、取出电池静置 3 秒再装回、取出槽 1 的 SAPP 卡（或删除/重命名 `SAPPLED-Z5II.BIN`）即可正常开机验收！

### 2. 随时一键还原原厂固件
进入 SAPP 模式后执行单条命令：
```powershell
ZFlashCli.exe --tty COM3 --no-ep0 batch revert --next nor-hash 0x0 0x160000
```
即可 100% 原子恢复为出厂 C 1.20。

---

## 五、实机验收建议清单

1. **菜单与图标**：照片/视频「拍摄对象侦测选项」与 `i` 菜单中，`Furry`（日语 `ケモノ`）位于第 2 位并显示专属图标。
2. **全模式零回归**：依次切至 `人物 / 动物 / 鸟类 / 车辆 / 自动 / 单点 / 3D 跟踪`，确认全部功能正常。
3. **兽眼对焦与 `< >` 切眼**：在 `Furry` + 广域/自动区域模式下对准正脸兽装双眼，观察对焦框旁出现 `< >` 切眼箭头，按多重选择器左右键（或摇杆 / 宽区域 `Fn` 切换眼睛）丝滑切眼，按 `OK` 取消手动眼锁定。
