"""FurryKON Z5II C 1.20 AArch64 relocation. Only audited instruction forms are accepted."""
from __future__ import annotations


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _signed(value, bits):
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def branch_target(pc, word):
    _require(word & 0x7C000000 == 0x14000000, "Expected B or BL")
    return pc + 4 * _signed(word & 0x3FFFFFF, 26)


def encode_branch(pc, target, link=False):
    delta = target - pc
    _require(not (pc | target) & 3 and -(1 << 27) <= delta < (1 << 27),
             f"Unaligned or out-of-range branch {pc:#x} -> {target:#x}")
    return (0x94000000 if link else 0x14000000) | ((delta >> 2) & 0x3FFFFFF)


def _chain_value(words, index, count):
    reg = words[index] & 31
    value = 0
    for part in range(count):
        op = 0xD2800000 if not part else 0xF2800000
        word = words[index + part]
        if word & ~0x1FFFE0 != op | (part << 21) | reg:
            return None
        value |= ((word >> 5) & 65535) << (16 * part)
    return value


def rewrite_movz_movk(words, index, count, expected, value):
    _require(_chain_value(words, index, count) == expected and 0 <= value < 1 << (16 * count),
             f"Invalid MOVZ/MOVK chain or target at +{index * 4:#x}")
    for part in range(count):
        imm = (value >> (16 * part)) & 65535
        words[index + part] = (words[index + part] & ~0x1FFFE0) | (imm << 5)


def _adrp_add(words, index, pc, new_pc, remap):
    w = words[index]
    rd = w & 31
    _require(index + 1 < len(words) and rd != 31, "Incomplete ADRP pair")
    add = words[index + 1]
    _require(add & 0xFFC003E0 == 0x91000000 | (rd << 5), "Unsupported ADRP without ADD")
    imm = ((w >> 29) & 3) | (((w >> 5) & 0x7FFFF) << 2)
    addr = (pc & ~4095) + (_signed(imm, 21) << 12) + ((add >> 10) & 4095)
    target = remap(addr)
    pages = (target >> 12) - (new_pc >> 12)
    _require(-(1 << 20) <= pages < 1 << 20, "ADRP out of range")
    return (0x90000000 | ((pages & 3) << 29) | (((pages >> 2) & 0x7FFFF) << 5) | rd,
            (add & ~0x3FFC00) | ((target & 4095) << 10))


BSS_REFERENCES = (0x70, 0x264, 0x664, 0x7AC, 0x94C, 0xA64, 0xDE4, 0x1284, 0x16E8)
BSS_PAGE = 0xA04E1E000
S2A_RETURN = 0x401C8C18


def relocate_cave_words(words, old_va, new_va, *, new_s2a_va=None, new_bss_page_va=None):
    """Relocate a complete stream. BH callers must supply both cross-cave targets."""
    _require(not (old_va | new_va) & 3, "Unaligned cave")
    bh = new_s2a_va is not None
    _require(bh == (new_bss_page_va is not None), "Incomplete BH relocation")
    end = old_va + 4 * len(words)
    out = list(words)
    returns, links, pages = [], [], []

    def remap(addr):
        if old_va <= addr < end:
            return addr + new_va - old_va
        if bh and addr == S2A_RETURN:
            return new_s2a_va + 0x18
        if bh and BSS_PAGE <= addr < BSS_PAGE + 4096:
            return new_bss_page_va + addr - BSS_PAGE
        return addr

    for i, w in enumerate(words):
        off = i * 4
        pc, dest = old_va + off, new_va + off
        if w & 0x7C000000 == 0x14000000:
            target = branch_target(pc, w)
            if bh and target == S2A_RETURN:
                _require(not w >> 31, "Expected B to Stage 2A")
                returns.append(off)
            out[i] = encode_branch(dest, remap(target), w >> 31)
        elif w & 0x9F000000 == 0x90000000:
            out[i:i+2] = _adrp_add(words, i, pc, dest, remap)
        else:
            target = None
            if (w & 0xFF000000 == 0x54000000 or w & 0x7E000000 == 0x34000000
                    or w & 0x3B000000 == 0x18000000):
                target = pc + 4 * _signed((w >> 5) & 0x7FFFF, 19)
            elif w & 0x7E000000 == 0x36000000:
                target = pc + 4 * _signed((w >> 5) & 0x3FFF, 14)
            elif w & 0x9F000000 == 0x10000000:
                target = pc + _signed((((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3), 21)
            if target is not None:
                _require(old_va <= target < end, f"Unsupported external PC-relative target at {pc:#x}")
        if bh and w & 0xFFE00000 == 0xD2800000:
            if i + 2 < len(words) and _chain_value(words, i, 3) == BSS_PAGE:
                pages.append(off)
                rewrite_movz_movk(out, i, 3, BSS_PAGE, new_bss_page_va)
            if i + 1 < len(words) and _chain_value(words, i, 2) == S2A_RETURN:
                _require(w & 31 == 30, "Expected X30 return address")
                links.append(off)
                rewrite_movz_movk(out, i, 2, S2A_RETURN, new_s2a_va + 0x18)
    if bh:
        _require(returns == [0x5C4] and links == [0x5BC] and tuple(pages) == BSS_REFERENCES,
                 f"BH relocation references mismatch: {returns}, {links}, {pages}")
    if old_va == new_va and (not bh or (new_s2a_va + 0x18 == S2A_RETURN and new_bss_page_va == BSS_PAGE)):
        _require(tuple(out) == tuple(words), "Golden cave relocation changed instruction stream")
    return tuple(out)
