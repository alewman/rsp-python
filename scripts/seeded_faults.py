#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Seeded one-line faults in the core: each applied to a fresh copy of ``src/``, ``tests/``
and ``scripts/`` (new timestamps, no ``reference/``, so the reference-reading tests skip), the unit
tests run against the copy, and each fault must be caught (methodology: a gate that cannot
fail proves nothing).

    python3 scripts/seeded_faults.py                       # this interpreter
    python3 scripts/seeded_faults.py --python .venv-pypy/bin/python

The first four are the brief's (era3-29): the PC not wrapping at 4 KiB, a misaligned DMEM
load not wrapping inside DMEM, BREAK not reaching the board (so SP_STATUS gets neither HALT
nor BROKE), a 64-bit opcode decoded as legal. The rest aim at the scalar unit's other
documented rules; rung 2 (era3-42) adds the brief's six for the vector loads, stores and
moves (LQV crossing its line, LRV with ``& ~16``, SWV at opcode 0x01, LTV's register, CFC2's
sign extension, an ignored element) and two more; rung 3 (era3-43) the brief's six for
the multiplies (VMACF's rounding constant, both ways; VMUDN's signed operand; the 48-bit
sign extension, two ways; VSAR's slice; a q element as an h; VMULU's clamp at 0x8000) and
three more; rungs 4-5 (era3-45) the brief's six (VADDC not setting VCO, VCL reading the
wrong half of VCE, VMRG reading VCO instead of VCC, VRCPH not latching, VRSQ's table index
off by one, an undocumented row as VNOP) and seven more; rung 6's first part (2026-12-13)
eight for the pipeline's time (MFC0's latency, the vector latency, the branch bubble, which
units pair, the vector conflict, the store-after-load stall, the delay slot and a misaligned
target pairing). Board-side faults (SP_STATUS, DMA, the
interrupt, the CPU/RSP collisions) are n64-python's ``scripts/seeded_faults.py``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FAULTS = [
    (
        "PC does not wrap at 4 KiB",
        "src/rsp_python/core.py",
        "self.pc = (pc + 4) & PC_MASK",
        "self.pc = (pc + 4) & 0x1FFC",
    ),
    (
        "misaligned DMEM word load clamps at 0xFFF instead of wrapping",
        "src/rsp_python/core.py",
        "| dmem[(address + 3) & DMEM_MASK]",
        "| dmem[min((address & DMEM_MASK) + 3, DMEM_MASK)]",
    ),
    (
        "BREAK does not reach the board (no HALT, no BROKE)",
        "src/rsp_python/core.py",
        "        self.on_break()",
        "        self.instructions += 0",
    ),
    (
        "a 64-bit opcode decoded as legal (DADDU as ADDU)",
        "src/rsp_python/_decode.py",
        "mask=0xFC00003F,\n        match=0x00000021,",
        "mask=0xFC000033,\n        match=0x00000021,",
    ),
    (
        "JAL's link does not wrap at 4 KiB",
        "src/rsp_python/scalar.py",
        "        self.r[31] = (self.pc + 4) & PC_MASK",
        "        self.r[31] = self.pc + 4",
    ),
    (
        "SRA shifts in zeros",
        "src/rsp_python/scalar.py",
        "r[(op >> 11) & 31] = (_s32(r[(op >> 16) & 31]) >> ((op >> 6) & 31)) & M32",
        "r[(op >> 11) & 31] = r[(op >> 16) & 31] >> ((op >> 6) & 31)",
    ),
    (
        "r0 not cleared after an instruction",
        "src/rsp_python/core.py",
        "        self.r[0] = 0",
        "        self.r[0] = self.r[0]",
    ),
    (
        "BGEZAL links after reading rs's new value",
        "src/rsp_python/scalar.py",
        "        taken = not r[(op >> 21) & 31] & 0x80000000\n"
        "        r[31] = (self.pc + 4) & PC_MASK",
        "        r[31] = (self.pc + 4) & PC_MASK\n"
        "        taken = not r[(op >> 21) & 31] & 0x80000000",
    ),
    (
        "SP_PC write keeps a pending branch",
        "src/rsp_python/core.py",
        "        self.pc = value & PC_MASK\n        self.delay_target = -1",
        "        self.pc = value & PC_MASK",
    ),
    (
        "ADDI traps on overflow (result discarded)",
        "src/rsp_python/scalar.py",
        "        r[(op >> 16) & 31] = (r[(op >> 21) & 31] + _simm16(op)) & M32\n\n"
        "    def _op_addiu",
        "        if 0 <= r[(op >> 21) & 31] + _simm16(op) <= M32:\n"
        "            r[(op >> 16) & 31] = (r[(op >> 21) & 31] + _simm16(op)) & M32\n\n"
        "    def _op_addiu",
    ),
    # rung 2 (era3-42): the brief's six, then two more
    (
        "LQV crosses its 16-byte line",
        "src/rsp_python/vector/loadstore.py",
        "        count = 16 - (address & 15)\n        for i in range(16):\n"
        "            if i < count and e + i < 16:",
        "        count = 16\n        for i in range(16):\n            if i < count and e + i < 16:",
    ),
    (
        "LRV aligns with the page's & ~16",
        "src/rsp_python/vector/loadstore.py",
        "        count = address & 15\n        start = address & ~15\n"
        "        for k in range(16):\n            if k < count and e",
        "        count = address - (address & ~16)\n        start = address & ~16\n"
        "        for k in range(16):\n            if k < count and e",
    ),
    (
        "SWV decoded at SWC2 opcode 0x01 (the CPU Core table's number)",
        "src/rsp_python/_decode.py",
        "mask=0xFC00F800,\n        match=0xE8005000,",
        "mask=0xFC00F800,\n        match=0xE8000800,",
    ),
    (
        "LTV writes the wrong register of the group (e ignored)",
        "src/rsp_python/vector/loadstore.py",
        "vr[group + (((e >> 1) + i) & 7)][i] = (hi << 8) | lo",
        "vr[group + (i & 7)][i] = (hi << 8) | lo",
    ),
    (
        "CFC2 does not sign-extend VCO",
        "src/rsp_python/vector/loadstore.py",
        "            value = _s16(self.vco)",
        "            value = self.vco",
    ),
    (
        "the element field ignored on the scalar-sized stores",
        "src/rsp_python/vector/loadstore.py",
        "            if i < size:\n"
        "                self._dmem_write8(address + i, self._vr_byte(v, (e + i) & 15))",
        "            if i < size:\n"
        "                self._dmem_write8(address + i, self._vr_byte(v, i & 15))",
    ),
    (
        "MTC2 at e = 15 wraps its low byte to byte 0",
        "src/rsp_python/vector/loadstore.py",
        "        if e < 15:\n            self._vr_set_byte(v, e + 1, value)",
        "        self._vr_set_byte(v, (e + 1) & 15, value)",
    ),
    (
        "a vector load does not wrap at the end of DMEM (LDV clamps)",
        "src/rsp_python/vector/loadstore.py",
        "                self._vr_set_byte(v, e + i, self._dmem_read8(address + i))\n\n"
        "    def _store_scalar",
        "                self._vr_set_byte(v, e + i, self._dmem_read8(min(address + i, 0xFFF)))\n\n"
        "    def _store_scalar",
    ),
    # rung 3 (era3-43): the brief's six (the first in both directions: VMACF adds no
    # rounding constant on hardware, decisions.md P15), then three more
    (
        "VMACF adds VMULF's rounding constant (the page's 'like VMULF')",
        "src/rsp_python/vector/multiply.py",
        "            acc[i] = (acc[i] + _s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2) & M48\n"
        "        for i in range(LANES):\n            vd[i] = _clamp_signed(acc[i])",
        "            acc[i] = (acc[i] + _s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2 + ROUND)"
        " & M48\n        for i in range(LANES):\n            vd[i] = _clamp_signed(acc[i])",
    ),
    (
        "VMULF's rounding constant missing",
        "src/rsp_python/vector/multiply.py",
        "            acc[i] = (_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2 + ROUND) & M48\n"
        "        for i in range(LANES):\n            vd[i] = _clamp_signed(acc[i])",
        "            acc[i] = (_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2) & M48\n"
        "        for i in range(LANES):\n            vd[i] = _clamp_signed(acc[i])",
    ),
    (
        "VMUDN's sign on the wrong operand (vs signed, vt unsigned)",
        "src/rsp_python/vector/multiply.py",
        "            acc[i] = (vs[i] * _s16(vt[ELEMENT_LANES[e][i]])) & M48",
        "            acc[i] = (_s16(vs[i]) * vt[ELEMENT_LANES[e][i]]) & M48",
    ),
    (
        "the accumulator not sign-extended to 48 bits (VMUDN's product kept in 32)",
        "src/rsp_python/vector/multiply.py",
        "            acc[i] = (vs[i] * _s16(vt[ELEMENT_LANES[e][i]])) & M48",
        "            acc[i] = (vs[i] * _s16(vt[ELEMENT_LANES[e][i]])) & 0xFFFFFFFF",
    ),
    (
        "the accumulator read as unsigned (no sign extension from bit 47)",
        "src/rsp_python/vector/multiply.py",
        "    return value - ((value & 0x800000000000) << 1)",
        "    return value",
    ),
    (
        "VSAR e = 9 reads ACCUM_HI instead of ACCUM_MD",
        "src/rsp_python/vector/multiply.py",
        "                vd[i] = (acc[i] >> 16) & M16",
        "                vd[i] = acc[i] >> 32",
    ),
    (
        "element 2 (0q) broadcasting as 4 (0h)",
        "src/rsp_python/vector/element.py",
        "    (0, 0, 2, 2, 4, 4, 6, 6),",
        "    (0, 0, 0, 0, 4, 4, 4, 4),",
    ),
    (
        "element 3 (1q) broadcasting as 5 (1h)",
        "src/rsp_python/vector/element.py",
        "    (1, 1, 3, 3, 5, 5, 7, 7),",
        "    (1, 1, 1, 1, 5, 5, 5, 5),",
    ),
    (
        "VMULU's unsigned clamp passes 0x8000 through",
        "src/rsp_python/vector/multiply.py",
        "    if v < 0:\n        return 0\n    if v > 32767:\n        return 0xFFFF\n    return v\n",
        "    if v < 0:\n        return 0\n    if v > 32768:\n        return 0xFFFF\n    return v\n",
    ),
    (
        "VMADH's sum not wrapped at 48 bits",
        "src/rsp_python/vector/multiply.py",
        "acc[i] = (acc[i] + ((_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]])) << 16)) & M48",
        "acc[i] = acc[i] + ((_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]])) << 16)",
    ),
    (
        "VRNDP ignores the vs field's flag (never shifts by 16)",
        "src/rsp_python/vector/multiply.py",
        "        shift = ((op >> 11) & 1) << 4\n        for i in range(LANES):\n"
        "            a = _s48(acc[i])\n            if a >= 0:",
        "        shift = 0\n        for i in range(LANES):\n"
        "            a = _s48(acc[i])\n            if a >= 0:",
    ),
    (
        "VMACQ moves the accumulator when bit 21 is set",
        "src/rsp_python/vector/multiply.py",
        "            if (a & VMACQ_STEP) == 0:",
        "            if (a & VMACQ_STEP) != 0:",
    ),
    # rungs 4-5 (era3-45): the brief's six, then seven more
    (
        "VADDC does not set VCO's carry",
        "src/rsp_python/vector/arith.py",
        "            vco |= (s >> 16) << i",
        "            vco |= 0 << i",
    ),
    (
        "VCL reads the other half of VCE (lane i ^ 4)",
        "src/rsp_python/vector/select.py",
        "(((vce >> i) & 1) == 1 and (zero or not carry))",
        "(((vce >> (i ^ 4)) & 1) == 1 and (zero or not carry))",
    ),
    (
        "VMRG selects by VCO instead of VCC",
        "src/rsp_python/vector/select.py",
        "            result = vs[i] if (vcc >> i) & 1 else acc[i] & M16",
        "            result = vs[i] if (self.vco >> i) & 1 else acc[i] & M16",
    ),
    (
        "VRCPH does not latch the high half",
        "src/rsp_python/vector/reciprocal.py",
        "        self.div_in = high\n        self.div_dp = 1\n\n    def _op_vrsq(",
        "        self.div_dp = 1\n\n    def _op_vrsq(",
    ),
    (
        "VRSQ's table index off by one",
        "src/rsp_python/vector/reciprocal.py",
        "RSQ_TABLE[index]",
        "RSQ_TABLE[(index + 1) & 511]",
    ),
    (
        "an undocumented row (VSUT) executes as VNOP",
        "src/rsp_python/vector/arith.py",
        '"""VSUT (0x12, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""\n'
        "        self._vzero(op)",
        '"""VSUT (0x12, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""',
    ),
    (
        "VADD ignores the carry in",
        "src/rsp_python/vector/arith.py",
        "            s = _s16(vs[i]) + _s16(acc[i] & M16) + ((vco >> i) & 1)",
        "            s = _s16(vs[i]) + _s16(acc[i] & M16)",
    ),
    (
        "VCH never sets VCE",
        "src/rsp_python/vector/select.py",
        "                vce |= int(total == -1) << i",
        "                vce |= 0",
    ),
    (
        "VLT ignores VCO on equal lanes",
        "src/rsp_python/vector/select.py",
        "            lt = _s16(s) < _s16(t) or (s == t and on_equal == 1)",
        "            lt = _s16(s) < _s16(t)",
    ),
    (
        "VRCP keeps the latch loaded (rsp-ruination's model)",
        "src/rsp_python/vector/reciprocal.py",
        "        self.div_out = result >> 16\n        self.div_dp = 0\n\n    def _op_vrcpl(",
        "        self.div_out = result >> 16\n\n    def _op_vrcpl(",
    ),
    (
        "a negative input below -32768 takes -x, not ~x, as its magnitude",
        "src/rsp_python/vector/reciprocal.py",
        "        return x ^ M32",
        "        return (0x100000000 - x) & M32",
    ),
    (
        "VMOV ignores the element field (vd<de> = vt<de>)",
        "src/rsp_python/vector/select.py",
        "        vd[de] = acc[de] & M16",
        "        vd[de] = vt[de]",
    ),
    (
        "a logic row (VNXOR) leaves ACCUM_LO alone",
        "src/rsp_python/vector/logic.py",
        "            result = ~(vs[i] ^ acc[i]) & M16\n"
        "            acc[i] = (acc[i] & ACC_HIGH_BITS) | result",
        "            result = ~(vs[i] ^ acc[i]) & M16\n            acc[i] = acc[i]",
    ),
    # rung 6, first part (2026-12-13): the pipeline's time (pipeline.py, core.next_issue)
    (
        "MFC0's result has latency 1, not 3",
        "src/rsp_python/pipeline.py",
        "            return OpInfo(False, (), rt, LOAD_LATENCY, 0, 0, 0, 0, True, True, False)\n"
        "        return OpInfo(False, (rt,), 0, SCALAR_LATENCY, 0, 0, 0, 0, True, True, False)\n"
        '    if kind == "mvec":',
        "            return OpInfo(False, (), rt, SCALAR_LATENCY, 0, 0, 0, 0, True, True, False)\n"
        "        return OpInfo(False, (rt,), 0, SCALAR_LATENCY, 0, 0, 0, 0, True, True, False)\n"
        '    if kind == "mvec":',
    ),
    (
        "a vector register's latency 3, not 4",
        "src/rsp_python/pipeline.py",
        "SCALAR_LATENCY, LOAD_LATENCY, VECTOR_LATENCY = 1, 3, 4",
        "SCALAR_LATENCY, LOAD_LATENCY, VECTOR_LATENCY = 1, 3, 3",
    ),
    (
        "a taken branch has no bubble",
        "src/rsp_python/core.py",
        "            self._bubble_at = t + 2",
        "            self._bubble_at = t + 1",
    ),
    (
        "two VU (or two SU) instructions dual-issue, an SU and a VU do not",
        "src/rsp_python/pipeline.py",
        "        first.vu != second.vu",
        "        first.vu == second.vu",
    ),
    (
        "a pair forms although the first writes a vector register the second reads",
        "src/rsp_python/pipeline.py",
        "        and not first.vr_def & (second.vr_use | second.vr_def)",
        "        and not first.vr_def & second.vr_def",
    ),
    (
        "the store-after-load stall at three cycles instead of two",
        "src/rsp_python/core.py",
        "        if info.store and t == self._load_at + 2:",
        "        if info.store and t == self._load_at + 3:",
    ),
    (
        "a delay slot starts a pair",
        "src/rsp_python/core.py",
        "            self._no_pair = info.branch  # the delay slot never starts a pair",
        "            self._no_pair = False",
    ),
    (
        "a branch target with bit 2 set starts a pair",
        "src/rsp_python/core.py",
        "            self._no_pair = bool(target & 4)",
        "            self._no_pair = bool(target & 8)",
    ),
    # 2026-12-23: the plan follows the words (P34)
    (
        "the issue plan kept when the word at the PC changed",
        "src/rsp_python/core.py",
        " and plan[1] == word and plan[2] == after:",
        " and plan[2] == after:",
    ),
    (
        "the issue plan kept when the word after it changed",
        "src/rsp_python/core.py",
        " and plan[1] == word and plan[2] == after:",
        " and plan[1] == word:",
    ),
]


def run(python: str, tree: Path) -> bool:
    """True when the unit tests fail on ``tree`` (the fault was caught)."""
    done = subprocess.run(
        ["nice", "taskset", "-c", "0-19,21-31", "timeout", "600",
         python, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
        cwd=tree, capture_output=True, text=True, check=False,
    )  # fmt: skip
    return done.returncode != 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    args.python = os.path.abspath(args.python)  # the tests run in another directory
    caught = 0
    with tempfile.TemporaryDirectory(prefix="rsp-faults-") as tmp:
        clean = Path(tmp) / "clean"
        for part in ("src", "tests", "scripts"):
            shutil.copytree(ROOT / part, clean / part, copy_function=shutil.copyfile,
                            ignore=shutil.ignore_patterns("__pycache__"))  # fmt: skip
        shutil.copyfile(ROOT / "pyproject.toml", clean / "pyproject.toml")
        if run(args.python, clean):
            print("the clean tree fails: no fault can be judged")
            return 1
        for n, (name, path, old, new) in enumerate(FAULTS):
            tree = Path(tmp) / f"fault{n}"
            shutil.copytree(clean, tree, copy_function=shutil.copyfile)
            source = (tree / path).read_text()
            if source.count(old) != 1:
                print(f"{name}: the fault's text is not found exactly once in {path}")
                return 1
            (tree / path).write_text(source.replace(old, new))
            hit = run(args.python, tree)
            caught += hit
            print(f"{'caught' if hit else 'MISSED'}: {name}")
    print(f"{caught} / {len(FAULTS)} caught")
    return 0 if caught == len(FAULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
