# SPDX-License-Identifier: MIT
"""Rung 4: the adds and subtracts, the compares and clips, VMRG, the logic rows, VNOP and the
undocumented rows, with the flags' update rules; one test per instruction.

The programs and expected values are those of nemu64-test's ``op_vector_arithmetic.rs``
(thelemmy, MIT, pinned 9a8b9f7; Copyright (c) 2021 lemmy-64), run on real consoles by
their author: the facts (which programs, which data, which per-lane results) are restated
here in this repository's assembler syntax and as rules; no code is taken. The board is
test_scalar.py's stand-in.

Each test runs, as the original does, for every element value (16), every VCO preset
(0x0000, 0x00FF, 0xFF00, 0xFFFF) and four VCC/VCE presets ((0x0F33, 0xA9), (0, 0),
(0xFFFF, 0xFF), (0xFFFF, 0)), so that each lane meets every combination of its five flag
bits; and, except the logic rows, a second time with vs's lanes all equal to its lane 0.
Each program first sets the accumulator with VMUDH and VMADN, then for each of five
register arrangements (vd, vs, vt all different; vd = vt; vd = vs; vs = vt; all the same)
sets the flags by CTC2, loads the inputs, runs the instruction, and stores VCO, VCC, VCE,
vd and the three accumulator slices by CFC2, SW, VSAR and SQV. 512 programs per
instruction (256 for the logic rows), each checked as the original checks it.

nemu64-test's assembler writes ``write_vadd(vd, vt, vs, e)``; its tests call vt
``source1`` (the operand the element field broadcasts) and vs ``source2``. Here the syntax
is the page's, ``vadd vd, vs, vt, e``, and the rules below say vs and vt.
"""

from functools import cache

import pytest
from test_loadstore import put, vec
from test_scalar import Board

from rsp_python import assemble
from rsp_python.vector.element import ELEMENT_LANES

M16 = 0xFFFF


@cache
def word(line: str) -> bytes:
    return assemble(line).to_bytes(4, "big")


def load(b: Board, lines: list[str]) -> None:
    for n, line in enumerate(lines):
        b.imem[4 * n : 4 * n + 4] = word(line)


def lanes(b: Board, address: int) -> tuple[int, ...]:
    return tuple(
        int.from_bytes(b.dmem[address + k : address + k + 2], "big") for k in range(0, 16, 2)
    )


def s16(value: int) -> int:
    return value - ((value & 0x8000) << 1)


def li(reg: str, value: int) -> list[str]:
    return [f"lui ${reg}, {value >> 16:#x}", f"ori ${reg}, ${reg}, {value & M16:#x}"]


#: The multiply that sets the accumulator first: VMUDH then VMADN of these two vectors
#: (DMEM 0x00 -> v0, 0x10 -> v1; nemu64-test passes v0 as vt, v1 as vs).
ACC_SETUP_A = (0x7FFF, 0x7FFF, 0x7FFF, 0x0000, 0x0001, 0xFFFF, 0x7FFF, 0x8000)
ACC_SETUP_B = (0x7FFF, 0xFFFF, 0x0010, 0x0000, 0xFFFF, 0xFFFF, 0x7FFF, 0x8000)
#: What the accumulator then holds (nemu64-test's comment and constants): ACCUM_HI and
#: ACCUM_MD stay so after every rung-4 instruction; ACCUM_LO before the instruction.
ACC_HI = (0x3FFF, 0xFFFF, 0x0007, 0x0000, 0xFFFF, 0x0000, 0x3FFF, 0x3FFF)
ACC_MD = (0x4000, 0xFFFF, 0xFFF7, 0x0000, 0xFFFF, 0x0000, 0x4000, 0xC000)
ACC_LO = (0x0001, 0x8001, 0xFFF0, 0x0000, 0xFFFF, 0x0001, 0x0001, 0x0000)
#: v2 after VMADN: the "all three different" arrangement's vd before the instruction.
TARGET_DEFAULT = (0xFFFF, 0x8001, 0xFFFF, 0x0000, 0xFFFF, 0x0001, 0xFFFF, 0xFFFF)

#: (result address, vd, vt, vs): nemu64-test's five arrangements, in its order.
ARRANGEMENTS = (
    (0x90 + 80 * 0, 2, 4, 5),
    (0x90 + 80 * 1, 6, 6, 7),
    (0x90 + 80 * 2, 8, 9, 8),
    (0x90 + 80 * 3, 10, 11, 11),
    (0x90 + 80 * 4, 12, 12, 12),
)
VCO_PRESETS = (0x0000, 0x00FF, 0xFF00, 0xFFFF)
VCC_VCE_PRESETS = ((0b00001111_00110011, 0b10101001), (0, 0), (0xFFFF, 0xFF), (0xFFFF, 0))
#: Element names in this assembler's syntax, by value (e = 1 has no name).
ELEMENT_TEXT = (
    "", ", e(#1)", ", e(0q)", ", e(1q)", ", e(0h)", ", e(1h)", ", e(2h)", ", e(3h)",
    *(f", e({n})" for n in range(8)),
)  # fmt: skip


class Lane:
    """One lane's inputs and outputs, as the original's per-lane model sees them: ``t`` is
    vt<e(i)>, ``s`` vs<i>; ``carry``/``ne`` VCO's bits i and i + 8; ``lt``/``ge`` VCC's;
    ``vce`` VCE's bit i; ``vd`` and ``acc`` (ACCUM_LO) the results."""

    __slots__ = ("acc", "carry", "ge", "lt", "ne", "s", "t", "vce", "vd")


def emulate(rule, e, vt_data, vs_data, vco, vcc, vce):
    """The original's model run over eight lanes: (vd, ACCUM_LO, VCO, VCC, VCE)."""
    vd, acc = list(TARGET_DEFAULT), list(ACC_LO)
    for i in range(8):
        lane = Lane()
        lane.t, lane.s = vt_data[ELEMENT_LANES[e][i]], vs_data[i]
        lane.vd, lane.acc = vd[i], acc[i]
        lane.carry, lane.ne = bool(vco >> i & 1), bool(vco >> (i + 8) & 1)
        lane.lt, lane.ge = bool(vcc >> i & 1), bool(vcc >> (i + 8) & 1)
        lane.vce = bool(vce >> i & 1)
        rule(lane)
        vd[i], acc[i] = lane.vd & M16, lane.acc & M16
        vco = (vco & ~(0x101 << i)) | lane.carry << i | lane.ne << (i + 8)
        vcc = (vcc & ~(0x101 << i)) | lane.lt << i | lane.ge << (i + 8)
        vce = (vce & ~(1 << i)) | lane.vce << i
    return tuple(vd), tuple(acc), vco, vcc, vce


def instruction(mnemonic, vd, vs, vt, e):
    """The instruction with these fields. VNOP and VNULL are single-lane rows in this
    assembler's syntax (``vd, e(vs field), vt, e(element)``), written raw so that the
    fields are the same as the original's."""
    if mnemonic in ("vnop", "vnull"):
        return f"{mnemonic} $v{vd:02d}, e(#{vs}), $v{vt:02d}, e(#{e})"
    return f"{mnemonic} $v{vd:02d}, $v{vs:02d}, $v{vt:02d}{ELEMENT_TEXT[e]}"


def program(mnemonic, e, vco, vcc, vce, pre=()):
    lines = [
        "lqv $v00[0], 0x0($zero)",
        "lqv $v01[0], 0x10($zero)",
        "vmudh $v02, $v01, $v00",
        "vmadn $v02, $v01, $v00",
    ]
    for address, vd, vt, vs in ARRANGEMENTS:
        lines += [*li("at", vco), "ctc2 $at, $vco", *li("at", vcc), "ctc2 $at, $vcc"]
        lines += [*li("at", vce), "ctc2 $at, $vce", f"lqv $v{vt:02d}[0], 0x20($zero)"]
        if vt != vs:
            lines.append(f"lqv $v{vs:02d}[0], 0x30($zero)")
        lines += [*pre, instruction(mnemonic, vd, vs, vt, e)]
        lines += ["cfc2 $s0, $vco", "cfc2 $s1, $vcc", "cfc2 $s2, $vce"]
        lines += ["vsar $v03, $v00, $v00, e(#8)", "vsar $v04, $v00, $v00, e(#9)"]
        lines += ["vsar $v05, $v00, $v00, e(#10)"]
        lines += [f"sw $s0, {address:#x}($zero)", f"sw $s1, {address + 4:#x}($zero)"]
        lines += [f"sw $s2, {address + 8:#x}($zero)"]
        for offset, v in ((16, vd), (32, 3), (48, 4), (64, 5)):
            lines.append(f"sqv $v{v:02d}[0], {address + offset:#x}($zero)")
    return [*lines, "break"]


def check(mnemonic, rule, vt_data, vs_data, *, pre=(), variations=True):
    """The original's ``run_test_with_emulation_all_flags_and_elements`` (and, with
    ``variations``, its ``..._vector2_variations``): every element, VCO and VCC/VCE preset;
    returns the number of programs run."""
    runs = 0
    b = Board()
    for vs_variant in (vs_data, (vs_data[0],) * 8) if variations else (vs_data,):
        for e in range(16):
            for vco in VCO_PRESETS:
                for vcc, vce in VCC_VCE_PRESETS:
                    b.dmem[:] = bytes(0x1000)
                    put(b, 0x00, vec(ACC_SETUP_A))
                    put(b, 0x10, vec(ACC_SETUP_B))
                    put(b, 0x20, vec(vt_data))
                    put(b, 0x30, vec(vs_variant))
                    load(b, program(mnemonic, e, vco, vcc, vce, pre))
                    b.run(0, limit=1000)
                    runs += 1
                    apart = emulate(rule, e, vt_data, vs_variant, vco, vcc, vce)
                    same = emulate(rule, e, vt_data, vt_data, vco, vcc, vce)
                    for address, vd, vt, vs in ARRANGEMENTS:
                        want_vd, want_acc, want_vco, want_vcc, want_vce = (
                            same if vt == vs else apart
                        )
                        where = f"{mnemonic} vd={vd} vs={vs} vt={vt} e={e}"
                        where += f" flags={vco:#x},{vcc:#x},{vce:#x}"
                        # as the original: vd is checked for the first arrangement, or when
                        # the instruction writes something other than the default there
                        if vd == 2 or want_vd != TARGET_DEFAULT:
                            assert lanes(b, address + 16) == want_vd, where
                        assert b.word(address) & M16 == want_vco, where
                        assert b.word(address + 4) & M16 == want_vcc, where
                        assert b.word(address + 8) & 0xFF == want_vce, where
                        assert lanes(b, address + 64) == want_acc, where
                        assert lanes(b, address + 48) == ACC_MD, where
                        assert lanes(b, address + 32) == ACC_HI, where
    return runs


# -- the rules, restated from the original's per-lane models --------------------------------


def clamp(value):
    return min(max(value, -32768), 32767)


def rule_vadd(x):
    unclamped = s16(x.s) + s16(x.t) + x.carry
    x.vd, x.acc, x.carry, x.ne = clamp(unclamped), unclamped, False, False


def rule_vsub(x):
    unclamped = s16(x.s) - s16(x.t) - x.carry
    x.vd, x.acc, x.carry, x.ne = clamp(unclamped), unclamped, False, False


def rule_vabs(x):
    if s16(x.s) < 0:
        if x.t == 0x8000:
            x.acc, x.vd = 0x8000, 0x7FFF
        else:
            x.acc = x.vd = -s16(x.t)
    elif x.s == 0:
        x.acc = x.vd = 0
    else:
        x.acc = x.vd = x.t


def rule_vaddc(x):
    total = x.t + x.s
    x.vd = x.acc = total
    x.carry, x.ne = total > M16, False


def rule_vsubc(x):
    difference = x.s - x.t
    x.vd = x.acc = difference
    x.ne, x.carry = difference != 0, difference < 0


def rule_vlt(x):
    on_equal = x.ne and x.carry
    x.ge = False
    x.lt = s16(x.s) < s16(x.t) or (x.t == x.s and on_equal)
    x.carry = x.ne = False
    x.vd = x.acc = x.s if x.lt else x.t


def rule_veq(x):
    x.ge = False
    x.lt = x.t == x.s and not x.ne
    x.carry = x.ne = False
    x.vd = x.acc = x.t


def rule_vne(x):
    x.ge = False
    x.lt = x.t != x.s or x.ne
    x.carry = x.ne = False
    x.vd = x.acc = x.s


def rule_vge(x):
    on_equal = not (x.ne and x.carry)
    x.ge = False
    x.lt = s16(x.s) > s16(x.t) or (x.t == x.s and on_equal)
    x.carry = x.ne = False
    x.vd = x.acc = x.s if x.lt else x.t


def rule_vmrg(x):
    x.vd = x.acc = x.s if x.lt else x.t
    x.carry = x.ne = False


def rule_vcl(x):
    if x.carry:
        total = x.s + x.t
        zero, carry_out = (total & M16) == 0, total > M16
        if not x.ne:
            x.lt = (zero and not carry_out) or (x.vce and (zero or not carry_out))
        x.vd = -s16(x.t) if x.lt else x.s
    else:
        if not x.ne:
            x.ge = x.s >= x.t
        x.vd = x.t if x.ge else x.s
    x.acc = x.vd
    x.carry = x.ne = x.vce = False


def rule_vch(x):
    t, s = s16(x.t), s16(x.s)
    x.carry = (t ^ s) < 0
    if x.carry:
        x.ge = t < 0
        total = t + s
        x.lt = total <= 0
        x.vce = total == -1
        x.ne = total != 0 and t != ~s
        x.vd = -t if x.lt else s
    else:
        x.lt = t < 0
        difference = s - t
        x.ge = difference >= 0
        x.vce = False
        x.ne = difference != 0
        x.vd = t if x.ge else s
    x.acc = x.vd


def rule_vcr(x):
    t, s = s16(x.t), s16(x.s)
    if (t ^ s) < 0:
        x.ge = t < 0
        x.lt = t + s < 0
        x.vd = ~t if x.lt else s
    else:
        x.lt = t < 0
        x.ge = s - t >= 0
        x.vd = t if x.ge else s
    x.acc = x.vd
    x.carry = x.ne = x.vce = False


def logic(f):
    def rule(x):
        x.vd = x.acc = f(x.t, x.s)

    return rule


def rule_vzero(x):
    """The original's ``run_vzero``: ACCUM_LO = vs + vt, vd = 0, flags unchanged."""
    x.acc = x.t + x.s
    x.vd = 0


def rule_noop(x):
    """The original's ``run_noop``: nothing changes."""


#: The inputs (vt's data, vs's data) each test of the original uses.
ADD_DATA = (
    (0, 1, 0x8000, 0xFFFF, 0x7FFF, 0x8001, 0x8000, 0x0001),
    (0, 2, 0x7FFF, 0x7FFF, 0x7FFF, 0x8001, 0xFFFF, 0xFFFF),
)
SUB_DATA = (
    (0, 1, 0x0010, 0xFFFF, 0x7FFF, 0x7FFF, 0x7FFF, 0x8000),
    (0, 2, 0x7FFF, 0x7FFF, 0x0000, 0xFFFF, 0xFFFE, 0x7FFF),
)
ABS_DATA = (
    (0x1234, 0x1234, 0x8765, 0x0001, 0xFFFF, 0x0000, 0x7FFF, 0x8000),
    (0x0000, 0x0002, 0x0002, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF),
)
ADDC_DATA = (
    (0x0001, 0x7FFF, 0xF000, 0xF000, 0xFFFF, 0x8000, 0xFFFF, 0xFFFF),
    (0x0001, 0x7FFF, 0x1000, 0xF001, 0xFFFF, 0xFFFF, 0x8000, 0x0001),
)
SUBC_DATA = (
    (0x0001, 0x0002, 0xFFFF, 0x0000, 0xFFFF, 0x0050, 0x0050, 0x0050),
    (0x0003, 0x0003, 0x0000, 0xFFFF, 0xFFFF, 0x004F, 0x0050, 0x0051),
)
COMPARE_DATA = (
    (0x1234, 0x1234, 0x1234, 0xF234, 0xF234, 0xF234, 0xF234, 0x1234),
    (0x1234, 0x1233, 0x1235, 0xF233, 0xF234, 0xF235, 0x1234, 0xF234),
)
MERGE_DATA = (
    (0x1111, 0x2222, 0x3333, 0x4444, 0x5555, 0x6666, 0x7777, 0x8888),
    (0xAAAA, 0xBBBB, 0xCCCC, 0xDDDD, 0xEEEE, 0xFFFF, 0xEFEF, 0xEFEF),
)
LOGIC_DATA = (
    (0x1111, 0x1245, 0x3333, 0x4444, 0xB0C5, 0x6666, 0x0000, 0xFFFF),
    (0xFF0F, 0xEF20, 0x0000, 0xFFFF, 0x3312, 0x0000, 0xEFEF, 0xEFEF),
)
CLIP_DATA = (
    (0x0000, 0x0001, 0x7FFE, 0x7FFF, 0x8000, 0xFFFE, 0xFFFF, 0x0000),
    (0x8000, 0xFFFE, 0xFFFF, 0x0000, 0x0000, 0x0001, 0x7FFE, 0x7FFF),
)
ZERO_DATA = (
    (0, 1, 0x0010, 0xFFFF, 0x7FFF, 0x7FFF, 0x7FFF, 0xFFFF),
    (0, 2, 0x7FFF, 0x7FFF, 0x0000, 0xFFFF, 0xFFFE, 0xFFFF),
)
#: VSUM, V30 and V31 run after three NOPs on consoles (the original's note: with fewer, a
#: multiply's late accumulator write lands after them; rung 6's pipeline). Kept here.
THREE_NOPS = ("sll $zero, $zero, 0",) * 3
AFTER_NOPS = ("vsum", "v30", "v31")

#: (nemu64-test's test name, mnemonic, rule, data, whether vs's variation runs, prefix)
CASES = [
    ("RSP VADD", "vadd", rule_vadd, ADD_DATA, True, ()),
    ("RSP VSUB", "vsub", rule_vsub, SUB_DATA, True, ()),
    ("RSP VABS", "vabs", rule_vabs, ABS_DATA, True, ()),
    ("RSP VADDC", "vaddc", rule_vaddc, ADDC_DATA, True, ()),
    ("RSP VSUBC", "vsubc", rule_vsubc, SUBC_DATA, True, ()),
    ("RSP VLT", "vlt", rule_vlt, COMPARE_DATA, True, ()),
    ("RSP VEQ", "veq", rule_veq, COMPARE_DATA, True, ()),
    ("RSP VNE", "vne", rule_vne, COMPARE_DATA, True, ()),
    ("RSP VGE", "vge", rule_vge, COMPARE_DATA, True, ()),
    ("RSP VMRG", "vmrg", rule_vmrg, MERGE_DATA, True, ()),
    ("RSP VAND", "vand", logic(lambda t, s: t & s), LOGIC_DATA, False, ()),
    ("RSP VNAND", "vnand", logic(lambda t, s: ~(t & s)), LOGIC_DATA, False, ()),
    ("RSP VOR", "vor", logic(lambda t, s: t | s), LOGIC_DATA, False, ()),
    ("RSP VNOR", "vnor", logic(lambda t, s: ~(t | s)), LOGIC_DATA, False, ()),
    ("RSP VXOR", "vxor", logic(lambda t, s: t ^ s), LOGIC_DATA, False, ()),
    ("RSP VNXOR", "vnxor", logic(lambda t, s: ~(t ^ s)), LOGIC_DATA, False, ()),
    ("RSP VCL", "vcl", rule_vcl, CLIP_DATA, False, ()),
    ("RSP VCH", "vch", rule_vch, CLIP_DATA, False, ()),
    ("RSP VCR", "vcr", rule_vcr, CLIP_DATA, False, ()),
    ("RSP VNOP", "vnop", rule_noop, ZERO_DATA, True, ()),
    ("RSP VNULL", "vnull", rule_noop, ZERO_DATA, True, ()),
    *(
        (f"RSP {m.upper()}", m, rule_vzero, ZERO_DATA, True, THREE_NOPS if m in AFTER_NOPS else ())
        for m in ("vsut", "vaddb", "vsubb", "vaccb", "vsucb", "vsad", "vsac", "vsum", "vextt",
                  "vextq", "vextn", "vinst", "vinsq", "vinsn", "v30", "v31", "v46", "v47", "v59")
    ),
]  # fmt: skip


@pytest.mark.parametrize(
    ("name", "mnemonic", "rule", "data", "variations", "pre"), CASES, ids=[c[0] for c in CASES]
)
def test_op_vector_arithmetic(name, mnemonic, rule, data, variations, pre):
    """nemu64-test op_vector_arithmetic, the test of this name: every element, flag preset
    and register arrangement, as on the console."""
    vt_data, vs_data = data
    runs = check(mnemonic, rule, vt_data, vs_data, pre=pre, variations=variations)
    assert runs == (512 if variations else 256)


def test_vnop_writes_nothing_with_any_fields():
    """VNOP's and VNULL's fields are ignored: whatever vd, vs, vt and e say, nothing changes
    (TEST ROM: op_vector_arithmetic runs them with every arrangement and element)."""
    b = Board()
    for i, v in enumerate(b.rsp.vr):
        v[:] = [(i * 8 + k) * 0x111 & M16 for k in range(8)]
    b.rsp.acc[:] = [0x123456789ABC + k for k in range(8)]
    b.rsp.vco, b.rsp.vcc, b.rsp.vce = 0x1234, 0x5678, 0x9A
    before = ([v[:] for v in b.rsp.vr], b.rsp.acc[:], b.rsp.vco, b.rsp.vcc, b.rsp.vce)
    load(b, ["vnop $v01, e(3), $v02, e(5)", "vnull $v03, e(#4), $v05, e(#3)", "break"])
    b.run(0)
    assert ([v[:] for v in b.rsp.vr], b.rsp.acc[:], b.rsp.vco, b.rsp.vcc, b.rsp.vce) == before
