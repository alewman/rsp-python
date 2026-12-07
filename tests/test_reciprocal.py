# SPDX-License-Identifier: MIT
"""Rung 5: VRCP, VRCPL, VRCPH, VRSQ, VRSQL, VRSQH and their tables; and VMOV (a rung-4 row
tested by the same file of the original). One test per documented rule.

The programs and expected values are those of nemu64-test's ``op_vmov_vrcp.rs`` and
``stresstests_div.rs`` (thelemmy, MIT, pinned 9a8b9f7; Copyright (c) 2021 lemmy-64), run
on real consoles by their author: the facts (which programs, which data, which results,
and the models the results are compared with) are restated here as rules; no code is
taken. Their model's table definitions came from ares (the original's comment: "ported
from Ares", ISC; scripts/gen_reciprocal.py keeps the notice); they are restated below in
the original's own form (the square root's by its search loop), independently of
scripts/gen_reciprocal.py's, so that the generated tables are checked by a second
statement of the same definition and, through the core, by the console tests'
expectations.

Departures, each named where it happens: ``stresstests_div.rs`` runs all 2^32 inputs on a
console (the model is the hardware's over all of them); here every one of the 65,536 high
halves runs with three low halves (0x0000, 0xFFFF and a pseudo-random one).
``VRCPLHiddenRegisterFlagExists`` runs all 65,536 high halves as the original does.

nemu64-test's assembler writes ``write_vrcp(vd, vt, vs, e)``: in the single-lane rows the
vs field is the destination lane (``vd_elem``; this assembler's syntax ``vrcp $vd,
e(#vs), $vt, e(#e)``, raw fields, as the original's register numbers are).
"""

import random
import subprocess
import sys
from functools import cache
from pathlib import Path

import pytest
from test_loadstore import put, vec
from test_scalar import Board

from rsp_python import assemble
from rsp_python.vector._reciprocal_tables import RCP_TABLE, RSQ_TABLE
from rsp_python.vector.element import ELEMENT_LANES

ROOT = Path(__file__).resolve().parents[1]
M16 = 0xFFFF
M32 = 0xFFFFFFFF


@cache
def word(line: str) -> bytes:
    return assemble(line).to_bytes(4, "big")


def load(b: Board, lines: list[str]) -> None:
    for n, line in enumerate(lines):
        b.imem[4 * n : 4 * n + 4] = word(line)


def lanes(b: Board, address: int) -> tuple[int, ...]:
    data = b.dmem[address : address + 16]
    return tuple(int.from_bytes(data[k : k + 2], "big") for k in range(0, 16, 2))


def lane_op(mnemonic: str, vd: int, vt: int, vs: int, e: int) -> str:
    """The original's ``write_<mnemonic>(vd, vt, vs, e)`` in this assembler's syntax."""
    return f"{mnemonic} $v{vd:02d}, e(#{vs}), $v{vt:02d}, e(#{e})"


def li(reg: str, value: int) -> list[str]:
    return [f"lui ${reg}, {value >> 16:#x}", f"ori ${reg}, ${reg}, {value & M16:#x}"]


# -- the original's definitions, restated in its own form -----------------------------------


def rcp_table_value(index: int) -> int:
    if index == 0:
        return 0xFFFF
    return ((((1 << 34) // (index + 512)) + 1) >> 8) & M16


def rsq_table_value(index: int) -> int:
    a = index + 256 if index < 256 else ((index - 256) << 1) + 512
    b = 1 << 17
    increment = 512  # the largest b with a * b * b < 2^44, by its search
    while increment:
        while a * (b + increment) * (b + increment) < (1 << 44):
            b += increment
        increment >>= 1
    return (b >> 1) & M16


RCP_DATA = tuple(rcp_table_value(i) for i in range(512))
RSQ_DATA = tuple(rsq_table_value(i) for i in range(512))


def _model(value: int, square_root: bool) -> int:
    """The original's ``rcp``/``rsq``: 0 and -32768 fixed; above -32768 (as an unsigned
    32-bit number, above 0xFFFF_8000) the input is first decremented; a negative input is
    complemented, the table indexed from the bits after the leading one, the result shifted
    and complemented back. Shifts by 32 wrap to 0, as Rust's ``wrapping_shl`` does."""
    if value == 0:
        return 0x7FFFFFFF
    if value == 0xFFFF8000:
        return 0xFFFF0000
    adjusted = value - 1 if value > 0xFFFF8000 else value
    negative = bool(adjusted & 0x80000000)
    positive = ~adjusted & M32 if negative else adjusted
    shift = 32 - positive.bit_length() + 1
    shifted = (positive << (shift & 31)) & M32
    if square_root:
        index = (shifted >> 24) | ((shift & 1) << 8)
        result = (0x40000000 | (RSQ_DATA[index] << 14)) >> ((32 - shift) >> 1)
    else:
        index = shifted >> 23
        result = (0x40000000 | (RCP_DATA[index] << 14)) >> (32 - shift)
    return ~result & M32 if negative else result


def rcp(value: int) -> int:
    return _model(value, False)


def rsq(value: int) -> int:
    return _model(value, True)


def sext(value: int) -> int:
    """``value as i16 as u32``."""
    return value | 0xFFFF0000 if value & 0x8000 else value


# -- the tables -------------------------------------------------------------------------------


def test_tables_are_generated_and_current():
    """scripts/gen_reciprocal.py --check: the committed tables are its output."""
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_reciprocal.py"), "--check"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr


def test_tables_equal_the_originals_definitions():
    """The generated tables (isqrt for the square root) against the original's statement
    of the same definitions (its search loop): 512 + 512 entries."""
    assert len(RCP_TABLE) == len(RSQ_TABLE) == 512
    assert RCP_TABLE == RCP_DATA
    assert RSQ_TABLE == RSQ_DATA


@pytest.fixture(scope="module")
def board() -> Board:
    return Board()


def run(b: Board, limit: int = 1000) -> None:
    b.run(0, limit=limit)


def test_rcp_table_read_back(board):
    """TEST ROM op_vmov_vrcp RCPTable: VRCP of 0x1000 + 8i, then VRCPH; (the 32-bit result
    >> 2) without bit 16 is entry i, for all 512."""
    b = board
    load(b, ["lqv $v00[0], 0x0($zero)", lane_op("vrcp", 1, 0, 1, 8), lane_op("vrcph", 1, 0, 0, 8),
             "sqv $v01[0], 0x100($zero)", "break"])  # fmt: skip
    for i, expected in enumerate(RCP_DATA):
        put(b, 0, vec([0x1000 + (i << 3)] * 8))
        run(b)
        assert (b.word(0x100) >> 2) & ~0x10000 == expected, i


def test_rsq_table_read_back(board):
    """TEST ROM op_vmov_vrcp RSQTable: VRSQ of 0x1000 + 16i (i < 256) or 0x2000 + 32(i -
    256), then VRSQH; (the 32-bit result >> 8) without bit 16 is entry i, for all 512."""
    b = board
    load(b, ["lqv $v00[0], 0x0($zero)", lane_op("vrsq", 1, 0, 1, 8), lane_op("vrsqh", 1, 0, 0, 8),
             "sqv $v01[0], 0x100($zero)", "break"])  # fmt: skip
    for i, expected in enumerate(RSQ_DATA):
        value = 0x2000 + ((i - 256) << 5) if i > 255 else 0x1000 + (i << 4)
        put(b, 0, vec([value] * 8))
        run(b)
        assert (b.word(0x100) >> 8) & ~0x10000 == expected, i


# -- every 16-bit input, chosen 32-bit inputs, the stress tests' sample -------------------------


@pytest.mark.parametrize(("mnemonic", "model"), [("vrcp", rcp), ("vrsq", rsq)])
def test_all_16_bit_values(board, mnemonic, model):
    """TEST ROM op_vmov_vrcp VRCPValues, VRSQValues: the input in lane 0 of v0, the row
    writing lane 1 of v0 (vs field 1); for all 65,536 inputs, lane 1 = the model's low 16
    bits of the sign-extended input."""
    b = board
    load(b, ["lqv $v00[0], 0x40($zero)", lane_op(mnemonic, 0, 0, 1, 8),
             "sqv $v00[0], 0x100($zero)", "break"])  # fmt: skip
    for value in range(0x10000):
        b.put(0x40, value << 16)
        run(b)
        assert b.word(0x100) & M16 == model(sext(value)) & M16, hex(value)


TEST_VALUES_32 = (
    0, 1, 2, 0x2000, 0x7FFF, 0x8000, 0x8001, 0xFFFF, 0x7FFF_FFFE, 0x7FFF_FFFF, 0x8000_0000,
    0x8000_0001, 0x8000_0002, 0x8040_0000, 0xC000_0000, 0xC000_0002, 0xDEAD_F00D,
    0xFFFE_FFFF, 0xFFFF_0000, 0xFFFF_0001, 0xFFFF_0012, 0xFFFF_7FFF, 0xFFFF_8000,
    0xFFFF_8001, 0xFFFF_801E, 0xFFFF_801F, 0xFFFF_8020, 0xFFFF_8021, 0xFFFF_8040,
    0xFFFF_FFFD, 0xFFFF_FFFE, 0xFFFF_FFFF,
)  # fmt: skip


PAIRS = [("vrcph", "vrcpl", rcp), ("vrsqh", "vrsql", rsq)]


def program_32(high: str, low: str) -> list[str]:
    """The original's 32-bit sequence: VRCPH v0[2], v0[0] (latch lane 0, the high half);
    VRCPL v0[3], v0[1] (the low half); VRCPH v0[2], v0[0] (write the result's high half)."""
    return ["lqv $v00[0], 0x0($zero)", lane_op(high, 0, 0, 2, 8), lane_op(low, 0, 0, 3, 9),
            lane_op(high, 0, 0, 2, 8), "sqv $v00[0], 0x100($zero)", "break"]  # fmt: skip


@pytest.mark.parametrize(
    ("high", "low", "model"), [("vrcph", "vrcpl", rcp), ("vrsqh", "vrsql", rsq)]
)
def test_32_bit_values(board, high, low, model):
    """TEST ROM op_vmov_vrcp VRCP32Bit, VRSQ32Bit: the 32 inputs at DMEM 0 (lanes 0-1 of
    v0); the 32-bit result is lanes 2-3."""
    b = board
    load(b, program_32(high, low))
    for value in TEST_VALUES_32:
        b.put(0, value)
        run(b)
        assert b.word(0x104) == model(value), hex(value)


@pytest.mark.parametrize(
    ("high", "low", "model"), [("vrcph", "vrcpl", rcp), ("vrsqh", "vrsql", rsq)]
)
def test_stress_sample(board, high, low, model):
    """TEST ROM stresstests_div VRCP32 and VRSQ32 (all 2^32 inputs on a console, against the
    model): here every high half with the low halves 0x0000, 0xFFFF and one pseudo-random,
    196,608 inputs (the module docstring's departure)."""
    b = board
    load(b, program_32(high, low))
    rng = random.Random(45)
    for h in range(0x10000):
        for low_half in (0x0000, 0xFFFF, rng.getrandbits(16)):
            value = (h << 16) | low_half
            b.put(0, value)
            run(b)
            assert b.word(0x104) == model(value), hex(value)


# -- every register and element arrangement --------------------------------------------------

ACC_TOP, ACC_MID, ACC_LOW = 0x0123, 0x4567, 0x89AB
VD_PRE = (0x0000, 0x1001, 0x2002, 0x3003, 0x4004, 0x5005, 0x6006, 0x7007)
VS_DATA = (0xDECA, 0xF15B, 0xADC0, 0xFFEE, 0xDECA, 0xF15B, 0xADC0, 0xFFEE)
VS_REGISTERS = (0, 1, 2, 3, 15, 16, 17, 30, 31)

#: nemu64-test rsp_macros.rs ``assemble_set_accumulator_to`` (v0 top, v1 mid, v2 low; v3,
#: v4, v5 scratch; $at): VADDC/VXOR/VADD/VADDC add one to the top where mid is negative,
#: four VMUDH/VMADH by 0x4000 place it at bit 32, a VMADH by 1 adds mid at bit 16, and a
#: VADDC with zero sets ACCUM_LO. It uses rung 4's VADDC, VXOR and VADD.
SET_ACCUMULATOR = [
    "mtc2 $zero, $v04[0]", *li("at", 0x4000), "mtc2 $at, $v04[2]", *li("at", 1),
    "mtc2 $at, $v04[4]",
    "vaddc $v03, $v01, $v01", "vxor $v03, $v03, $v03", "vadd $v03, $v03, $v04, e(0)",
    "vaddc $v03, $v00, $v03",
    "vmudh $v05, $v03, $v04, e(1)", "vmadh $v05, $v03, $v04, e(1)",
    "vmadh $v05, $v03, $v04, e(1)", "vmadh $v05, $v03, $v04, e(1)",
    "vmadh $v05, $v01, $v04, e(2)",
    "vaddc $v05, $v02, $v04, e(0)",
]  # fmt: skip


def register_case(b, emit, emulate, vt_data, vd, vs, vt, e, apply_element):
    """The original's ``run_test`` (with ``check_accumulators``): the accumulator set to
    0x0123_4567_89AB in every lane, vs, vd and vt loaded, the rows run, vd and the three
    slices stored and checked."""
    b.dmem[:] = bytes(0x1000)
    put(b, 0x00, vec([ACC_TOP] * 8))
    put(b, 0x10, vec([ACC_MID] * 8))
    put(b, 0x20, vec([ACC_LOW] * 8))
    put(b, 0x30, vec(VD_PRE))
    put(b, 0x40, vec(vt_data))
    put(b, 0x50, vec(VS_DATA))
    b.rsp.vr[:] = [[0] * 8 for _ in range(32)]
    lines = ["lqv $v00[0], 0x0($zero)", "lqv $v01[0], 0x10($zero)", "lqv $v02[0], 0x20($zero)"]
    lines += SET_ACCUMULATOR
    lines += [f"lqv $v{vs:02d}[0], 0x50($zero)", f"lqv $v{vd:02d}[0], 0x30($zero)"]
    lines += [f"lqv $v{vt:02d}[0], 0x40($zero)", *emit(vd, vt, vs, e)]
    lines += [f"sqv $v{vd:02d}[0], 0x100($zero)", "vsar $v04, $v00, $v00, e(#8)"]
    lines += ["vsar $v05, $v00, $v00, e(#9)", "vsar $v06, $v00, $v00, e(#10)"]
    lines += ["sqv $v04[0], 0x110($zero)", "sqv $v05[0], 0x120($zero)"]
    lines += ["sqv $v06[0], 0x130($zero)", "break"]
    load(b, lines)
    run(b)
    broadcast = tuple(vt_data[ELEMENT_LANES[e][i]] for i in range(8))
    where = f"vd={vd} vs={vs} vt={vt} e={e} vt_data={vt_data[0]:#x}"
    assert lanes(b, 0x110) == (ACC_TOP,) * 8, where
    assert lanes(b, 0x120) == (ACC_MID,) * 8, where
    assert lanes(b, 0x130) == broadcast, where
    expected = []
    for i in range(8):
        if i == vs & 7:
            source = broadcast[i] if apply_element else vt_data[e & 7]
            expected.append(emulate(source))
        else:
            expected.append(vt_data[i] if vd == vt else VD_PRE[i])
    assert lanes(b, 0x100) == tuple(expected), where


def test_vmov_register_combinations(board):
    """TEST ROM op_vmov_vrcp VMOV: vt and vd in v0/v1, every vs field (0-31), every element:
    vd<vs & 7> = vt<e(vs & 7)>; ACCUM_LO = vt<e(i)>; ACCUM_HI and ACCUM_MD unchanged. 2,048
    programs."""
    vt_data = (0x0880, 0x0990, 0x0AA0, 0x0BB0, 0x0CC0, 0x0DD0, 0x0EE0, 0x0FF0)
    count = 0
    for vt in (0, 1):
        for vd in (0, 1):
            for vs in range(32):
                for e in range(16):
                    register_case(board, lambda vd, vt, vs, e: [lane_op("vmov", vd, vt, vs, e)],
                                  lambda value: value, vt_data, vd, vs, vt, e, True)  # fmt: skip
                    count += 1
    assert count == 2048


def _then(first, second):
    """The original's two-row emitters: ``first`` into v31 (vt and vs the same), then
    ``second`` into vd."""
    return lambda vd, vt, vs, e: [lane_op(first, 31, vt, vs, e), lane_op(second, vd, vt, vs, e)]


LANE_CASES = [
    ("RSP VRCP", lambda vd, vt, vs, e: [lane_op("vrcp", vd, vt, vs, e)],
     lambda v: rcp(sext(v)) & M16),
    ("RSP VRCPH", _then("vrcp", "vrcph"), lambda v: rcp(sext(v)) >> 16),
    ("RSP VRCPL", _then("vrcp", "vrcpl"), lambda v: rcp(sext(v)) & M16),
    ("RSP VRSQ", lambda vd, vt, vs, e: [lane_op("vrsq", vd, vt, vs, e)],
     lambda v: rsq(sext(v)) & M16),
    ("RSP VRSQL", _then("vrsq", "vrsql"), lambda v: rsq(sext(v)) & M16),
    ("RSP VRSQH", _then("vrsq", "vrsqh"), lambda v: rsq(sext(v)) >> 16),
]  # fmt: skip


@pytest.mark.parametrize(("name", "emit", "emulate"), LANE_CASES, ids=[c[0] for c in LANE_CASES])
def test_register_combinations(board, name, emit, emulate):
    """TEST ROM op_vmov_vrcp "<row> (register and element combinations)": vt and vd in
    v0/v1, vs in (0, 1, 2, 3, 15, 16, 17, 30, 31), every element, and five starting values
    i (lanes i .. i + 7): vd<vs & 7> = the model of vt<e & 7>, ACCUM_LO = vt<e(i)>. 2,880
    programs."""
    count = 0
    for vt in (0, 1):
        for vd in (0, 1):
            for vs in VS_REGISTERS:
                for e in range(16):
                    for start in (0, 1835, 31456, 32767, 65535):
                        vt_data = tuple((start + k) & M16 for k in range(8))
                        register_case(board, emit, emulate, vt_data, vd, vs, vt, e, False)
                        count += 1
    assert count == 2880


# -- the latch: VRCPH/VRSQH write the last result's high half and load the input -------------


#: nemu64-test's testlist.rs order of the HighUsesOutput tests (VRSQL twice, as listed):
#: each leaves the latch loaded with 0xE834 by its VRSQH, and the next one's VRCPL or VRSQL
#: reads it (the latch outlives the RSP's halt between the console's programs).
HIGH_USES_OUTPUT = (("vrcp", 0xFFFA), ("vrcpl", 0xFFFF), ("vrsql", 0xFFFE), ("vrsq", 0xFE5B),
                    ("vrsql", 0xFFFE))  # fmt: skip


def test_high_uses_output():
    """TEST ROM op_vmov_vrcp HighUsesOutputVRxxTest, in the original's order on one RSP:
    after ``first`` of 0xE834, VRCPH, VRCPH, VRSQH, VRSQH each write the result's high
    half (as often as asked). The VRCPL and VRSQL cases hold only with the latch the case
    before left loaded (0xE834 << 16 | 0xE834); with it empty they would give 0xFFFA and
    0xFE5B: the original's expectations show the latch surviving a halt and a restart."""
    b = Board()
    for first, expected in HIGH_USES_OUTPUT:
        b.dmem[:] = bytes(0x1000)
        put(b, 0, vec([0xE834] * 8))
        load(b, ["lqv $v00[0], 0x0($zero)", lane_op(first, 1, 0, 1, 8),
                 lane_op("vrcph", 2, 0, 0, 8), lane_op("vrcph", 3, 0, 0, 8),
                 lane_op("vrsqh", 4, 0, 0, 8), lane_op("vrsqh", 5, 0, 0, 8),
                 "sqv $v02[0], 0x100($zero)", "sqv $v02[0], 0x110($zero)",
                 "sqv $v03[0], 0x120($zero)", "sqv $v04[0], 0x130($zero)", "break"])  # fmt: skip
        run(b)
        for address in (0x100, 0x110, 0x120, 0x130):
            assert b.word(address) >> 16 == expected, (first, hex(address))


def test_vrcph_sets_input_for_vrcpl_and_vrsql(board):
    """TEST ROM op_vmov_vrcp "VRCPH sets input for VRCPL": 32 combinations of VRCPH or
    VRSQH twice (the latch is not a stack), VRCPL or VRSQL twice (the first uses and empties
    it), VRCPH or VRSQH again, VRCP or VRSQ (which empties it), VRCPL or VRSQL; with 0xE834
    in every lane: first read 0xFFFA (VRCPL) or 0x5BC2 (VRSQL), second 0x9E1B or 0xC2FF,
    and after VRCP/VRSQ 0x9E1B or 0xC2FF."""
    b = board
    for i in range(32):
        b.dmem[:] = bytes(0x1000)
        put(b, 0, vec([0xE834] * 8))
        high = "vrcph" if i & 1 else "vrsqh"
        low = "vrcpl" if i & 2 else "vrsql"
        again = "vrcph" if i & 4 else "vrsqh"
        clear = "vrcp" if i & 8 else "vrsq"
        last = "vrcpl" if i & 16 else "vrsql"
        load(b, ["lqv $v00[0], 0x0($zero)", lane_op(high, 31, 0, 0, 8), lane_op(high, 30, 0, 0, 8),
                 lane_op(low, 2, 0, 0, 8), lane_op(low, 3, 0, 0, 8), lane_op(again, 31, 0, 0, 8),
                 lane_op(clear, 31, 0, 0, 8), lane_op(last, 4, 0, 0, 8),
                 "sqv $v02[0], 0x100($zero)", "sqv $v03[0], 0x110($zero)",
                 "sqv $v04[0], 0x120($zero)", "break"])  # fmt: skip
        run(b)
        first, second = (0xFFFA, 0x9E1B) if i & 2 else (0x5BC2, 0xC2FF)
        assert b.word(0x100) >> 16 == first, i
        assert b.word(0x110) >> 16 == second, i
        assert b.word(0x120) >> 16 == (0x9E1B if i & 16 else 0xC2FF), i


def test_the_latch_has_a_flag_of_its_own(board):
    """TEST ROM op_vmov_vrcp "RSP hidden flag register": VRCPH latches the high half (lane
    0), then VRCPL twice with lane 1 as the low half: the two results differ for every one
    of the 65,536 high halves (low half 0xE834, or 0x1234 for the high half 0xFFFF), so the
    latch's "loaded" state is not a reserved value."""
    b = board
    load(b, ["lqv $v00[0], 0x0($zero)", lane_op("vrcph", 31, 0, 0, 8),
             lane_op("vrcpl", 2, 0, 0, 9), lane_op("vrcpl", 3, 0, 0, 9),
             "sqv $v02[0], 0x100($zero)", "sqv $v03[0], 0x110($zero)", "break"])  # fmt: skip
    for upper in range(0x10000):
        lower = 0x1234 if upper == 0xFFFF else 0xE834
        b.put(0, (upper << 16) | lower)
        run(b)
        assert b.word(0x100) != b.word(0x110), hex(upper)
