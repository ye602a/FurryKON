# Portable BH-02d Strategy & Test Vectors (EXPEED 7 RFC v0.2 Preview)

> **Preview Status**: This directory is a cross-camera preview aligned with [`YCX81/z8-extended` `rfc/subject-service-v0.2`](https://github.com/YCX81/z8-extended/tree/rfc/subject-service-v0.2/docs/rfc/subject-service) (commit `1e5a226fa2950cf1676916c7093b6bd0adaa76ed`, Issue #13). Because the RFC is still an unmerged review draft, details such as S1 small-eye admission (`max(w', h') >= extent` vs. short-edge semantics) may be refined before `main` merges.
>
> **License**: All files in `af_strategies/bh02d_rfc_v02/` are author-original and dual-licensed under **`GPL-3.0-only OR CC-BY-NC-SA-4.0`** (see [`LICENSE-DUAL.md`](LICENSE-DUAL.md)). FurryKON `.npz` / `.ZSP` weights, RANK tables, and icons remain under `CC-BY-NC-SA-4.0` + [`EXCEPTIONS.md`](../../EXCEPTIONS.md).

---

## 简介（简体中文）

按 EXPEED 7 跨机型主体服务标准（RFC v0.2），**SD 卡资产包（`.ZSP` / `.RNK`）仅携带权重、查表与元数据，不包含可执行代码**。本目录提供零机型依赖、可直接嵌入 Z8 / Z6III / Z5II / Zf 等任意 EXPEED 7 底座编译的 **BH-02d 纯 C11 策略源码** 与 **8 组官方一致性测试向量（`S1`–`S8`）**：

- `bh02d.h` / `bh02d.c`：实现 `E7AfStrategyV0`（API v0 / rev 2），操作在标准 `384 × 256` 公共平面上，不含任何固件地址、堆分配、文件读取或可变全局状态；在同父候选配对前自动对跨 bank 重叠同眼候选去重（中心重合或交集面积 ≥ 较小框面积 50%），确保 `secondary` 必为另一只独立真眼且不击穿单眼 3 帧守卫。
- `bh02d_rfc_v02_test_vectors.json`（v1.1.0）：覆盖小眼准入（S1）、掉 bank 恢复（S2）、单眼对侧 3 帧守卫与第 4 帧放行（S3）、同步平移零误保持（S4）、双眼 >1.8× 且 ≥400,001 µs 翻侧（S5）、无参考头兜底（S6）、手动切眼跨遮挡优先及取消（S7）、多兽头状态隔离（S8）。
- `vectors.py`：把 8 组 JSON 向量直接生成独立 C11 回归测试程序，用于验证任意机型 Port 接入后与参考行为逐帧一致。
- `rfc_v02.lock`：锁定上游 `e7_af_strategy_v0.h` 的 SHA-256（不内置第三方头文件，保持许可边界清晰）。

### 其他机型 Port 接入三步法

1. **受信任固件注册表登记 1 行**（按 RFC v0.2，不同主体各自独立登记，不扩展微调参数）：
   ```c
   /* Subject ID: "ye602a.furrykon" (CRC32 = 0x6fd05601), parts = 0x280d0, model = 754 */
   { 0x6fd05601u, 0x280d0u, 754u, "bh-02d" }
   ```
2. **引入 `bh02d.h` + `bh02d.c`** 并在本机 Port 适配层完成：
   - 将 IPU 检测结果经 ROI 逆变换与边界裁切投影到 `384 × 256` 半开框（`E7Candidate`）；
   - 按菜单优先顺序调用 `on_activate` → `on_input` → `on_frame` → `pick`，并将返回的 `(primary, secondary)` 写回本机对焦器；
   - 遇到未登记主体或 `parts` 变更时自动降级到 `basic`。
3. **运行 8 组向量一致性测试**（先拉取 `rfc_v02.lock` 锁定的 `e7_af_strategy_v0.h`）：
   ```bash
   sha256sum -c af_strategies/bh02d_rfc_v02/rfc_v02.lock   # verify upstream header in include dir
   python3 af_strategies/bh02d_rfc_v02/vectors.py > /tmp/test_bh02d_vectors.c
   gcc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined \
       -I /path/to/rfc/include -I af_strategies/bh02d_rfc_v02 \
       /tmp/test_bh02d_vectors.c af_strategies/bh02d_rfc_v02/bh02d.c -o /tmp/test_bh02d_vectors
   /tmp/test_bh02d_vectors
   ```

---

## English Summary

Under the EXPEED 7 cross-camera Subject Service RFC v0.2 (`1e5a226f`), SD subject packages carry **data only** (no executable machine code). This directory packages the camera-agnostic **BH-02d** strategy (`bh02d.h`, `bh02d.c`, implementing `E7AfStrategyV0` API v0 / rev 2) and the 8-scenario conformance suite (`bh02d_rfc_v02_test_vectors.json` v1.1.0 + `vectors.py`) under **`GPL-3.0-only OR CC-BY-NC-SA-4.0`**.

### Integration Checklist for Z8 / Z6III / Z5II / Zf Ports

- **1-line trusted binding**: `{ 0x6fd05601u, 0x280d0u, 754u, "bh-02d" }` (`ye602a.furrykon`, model `754`).
- **Zero camera coupling**: `bh02d.c` holds all state inside caller-owned `Bh02d` context (`sizeof(Bh02d)` bytes), with zero firmware addresses, zero heap allocation, and zero mutable globals; overlapping same-parent eye candidates across banks (identical center or `2 * intersection >= min(area_a, area_b)`) are deduplicated before pairing so `secondary` is always a distinct eye.
- **Verification**: Fetch `e7_af_strategy_v0.h` from `YCX81/z8-extended@1e5a226f` (verified against `rfc_v02.lock`), compile `vectors.py` output with `bh02d.c`, and confirm `PASS S1` through `PASS S8`.
- **Scope note**: Host/vector verification proves algorithmic parity against the 8 scenarios; physical camera AF behavior still requires per-camera port integration and real-hardware testing.
