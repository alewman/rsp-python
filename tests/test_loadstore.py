# SPDX-License-Identifier: MIT
"""Rung 2: the COP2 moves and every vector load and store, one test per documented rule.

The programs and expected values are those of nemu64-test's RSP tests (thelemmy, MIT,
pinned 9a8b9f7, ``src/tests/rsp/op_vector_loads.rs``, ``op_vector_stores.rs``,
``op_mfc2_mtc2.rs``, ``op_cfc2_ctc2.rs``; Copyright (c) 2021 lemmy-64), run on real
consoles by their author: the facts (which programs, which data, which results) are
restated here in this repository's assembler syntax, each expectation as the rule its test
writes in its own model; no code is taken. The same alignments, elements, registers and
data as the originals. Each test names its source. The board is test_scalar.py's stand-in.

What a program does, as the originals do: data in DMEM, the instruction under test between
LQVs and SQVs that move registers in and out, BREAK; then DMEM is compared with the model.
Because every test goes through the assembler, it also judges the encodings (SWV as SWC2
opcode 0x0A, decisions.md P2; the offset scales, P8).
"""

import pytest
from test_scalar import Board, li

from rsp_python import RSP, decode

# -- helpers ------------------------------------------------------------------------------


def vec(lanes: list[int]) -> bytes:
    """Eight 16-bit lanes as the sixteen big-endian bytes DMEM holds."""
    return b"".join(lane.to_bytes(2, "big") for lane in lanes)


def put(b: Board, address: int, data: bytes) -> None:
    for i, byte in enumerate(data):
        b.dmem[(address + i) & 0xFFF] = byte


def get(b: Board, address: int, n: int = 16) -> bytes:
    return bytes(b.dmem[(address + i) & 0xFFF] for i in range(n))


def run(b: Board, lines: list[str]) -> Board:
    b.load(0, [*lines, "break"])
    b.run(0, limit=100_000)
    return b


def ls(op: str, vt: int, e: int, offset: int, base: str) -> str:
    sign = "-" if offset < 0 else ""
    return f"{op} $v{vt:02d}[{e}], {sign}{abs(offset):#x}(${base})"


# -- loads: op_vector_loads.rs ------------------------------------------------------------

LOAD_MISALIGNMENTS = (0, 1, 6, 7, 8, 10, 11, 12, 13, 14, 15)
LOAD_ELEMENTS = (0, 1, 4, 5, 6, 8, 12, 14, 15)
DATA = bytes(range(256))


def load_test(op: str, base_offset: int, expected, offset: int = 0x20) -> None:
    """op_vector_loads ``test``: bytes 0..255 at ``base_offset``; for each misalignment and
    element: v1 cleared to bytes 0-15 by LQV, ``op v1[e], offset(a0)`` with a0 = base_offset
    + misalignment, v1 stored to 0x100 + 16 n; v0 and v2 must stay as loaded."""
    b = Board()
    put(b, base_offset, DATA)
    lines = [*li("at", base_offset), ls("lqv", 0, 0, 0, "at"), ls("lqv", 2, 0, 0, "at")]
    lines += li("a1", 0x100)
    for mis in LOAD_MISALIGNMENTS:
        lines += li("a0", base_offset + mis)
        for e in LOAD_ELEMENTS:
            lines += [ls("lqv", 1, 0, 0, "at"), ls(op, 1, e, offset, "a0")]
            lines += [ls("sqv", 1, 0, 0, "a1"), "addiu $a1, $a1, 0x10"]
    lines += [ls("sqv", 0, 0, 0x30, "zero"), ls("sqv", 2, 0, 0x40, "zero")]
    run(b, lines)
    clear = DATA[:16]
    assert get(b, 0x30) == clear, "v0 modified"
    assert get(b, 0x40) == clear, "v2 modified"
    address = 0x100
    for mis in LOAD_MISALIGNMENTS:
        for e in LOAD_ELEMENTS:
            want = bytearray(clear)
            expected(want, e, mis)
            assert get(b, address) == bytes(want), f"{op} e={e} at {base_offset + mis:#x}"
            address += 16


def simple(count):
    """op_vector_loads ``test_simple``: min(16 - e, count(misalignment)) bytes from
    DATA[0x20 + misalignment + i] to bytes e + i."""

    def expected(want, e, mis):
        for i in range(min(16 - e, count(mis))):
            want[e + i] = DATA[mis + i + 0x20]

    return expected


@pytest.mark.parametrize(
    ("op", "base", "size"),
    [
        ("lbv", 0x1000, 1),  # LBV
        ("lsv", 0x1000, 2),  # LSV
        ("lsv", 0xFD0, 2),  # LSV (overflow): wraps from 0xFFF to 0x000
        ("llv", 0x1000, 4),  # LLV
        ("llv", 0xFD0, 4),  # LLV (overflow)
        ("ldv", 0x1000, 8),  # LDV
        ("ldv", 0xFD0, 8),  # LDV (overflow)
    ],
)
def test_scalar_loads_stop_at_byte_15_and_wrap_in_dmem(op, base, size):
    """TEST ROM op_vector_loads LBV, LSV, LLV, LDV and their overflow forms: ``size`` bytes,
    fewer when e + size passes 15; any alignment; the bytes wrap from DMEM's end."""
    load_test(op, base, simple(lambda _mis: size))


@pytest.mark.parametrize("base", [0x1000, 0xFD0])
def test_lqv_loads_to_the_end_of_the_16_byte_line(base):
    """TEST ROM LQV and LQV (end of DMEM): 16 - (address & 15) bytes, never across the line."""
    load_test("lqv", base, simple(lambda mis: 16 - (mis & 15)))


@pytest.mark.parametrize("base", [0x1000, 0xFE0])
def test_lrv_loads_the_line_up_to_the_address(base):
    """TEST ROM LRV and LRV (start of DMEM): the line's first (address & 15) bytes go to
    e + 16 - (address & 15) and on, those past byte 15 dropped. Settles decisions.md P3:
    with the page's ``& ~16`` the line's start would be the address itself, nothing loaded."""

    def expected(want, e, mis):
        for i in range(16 - (mis & 15), 16):
            if e + i > 15:
                break
            want[e + i] = DATA[16 + mis + i]

    load_test("lrv", base, expected)


def unpack(shift: int, factor: int):
    """op_vector_loads ``test_unpack``: lane i = DATA[0x20 + (mis & ~7) + (16 - e + i x
    factor + (mis & 7)) & 15] << shift, all eight lanes."""

    def expected(want, e, mis):
        for i in range(8):
            index = 0x20 + (mis & ~7) + ((16 - e + i * factor + (mis & 7)) & 15)
            data = DATA[index] << shift
            want[2 * i], want[2 * i + 1] = (data >> 8) & 0xFF, data & 0xFF

    return expected


@pytest.mark.parametrize(
    ("op", "base", "shift", "factor"),
    [
        ("lpv", 0x1000, 8, 1),  # LPV
        ("lpv", 0xFD0, 8, 1),  # LPV (end of DMEM)
        ("luv", 0x1000, 7, 1),  # LUV
        ("luv", 0xFD0, 7, 1),  # LUV (end of DMEM)
        ("lhv", 0x1000, 7, 2),  # LHV
        ("lhv", 0xFD0, 7, 2),  # LHV (end of DMEM)
    ],
)
def test_packed_loads(op, base, shift, factor):
    """TEST ROM LPV, LUV, LHV (and at DMEM's end): one byte per lane from the address's
    8-byte boundary, rotated by the misalignment and the element."""
    load_test(op, base, unpack(shift, factor))


@pytest.mark.parametrize("offset", [0x20, 0xC0])
def test_lfv(offset):
    """TEST ROM LFV and LFV Zero Extended: a temporary of eight lanes from every fourth
    byte (lane 0 adding e, the others subtracting it), its bytes e..e+7 copied."""

    def expected(want, e, mis):
        address = offset + mis
        aligned, m = address & ~7, address & 7
        picks = [m + e, m + 4 - e, m + 8 - e, m + 12 - e, m + 8 - e, m + 12 - e, m - e, m + 4 - e]
        temp = bytearray()
        for p in picks:
            value = DATA[aligned + (p & 0xF)] << 7
            temp += value.to_bytes(2, "big")
        for i in range(e, e + min(8, 16 - e)):
            want[i] = temp[i]

    load_test("lfv", 0, expected, offset)


def test_lwv_changes_nothing():
    """TEST ROM LWV: "This doesn't seem to exist - the register will be unchanged"
    (decisions.md P4, LWV's half: settled)."""
    load_test("lwv", 0, lambda want, e, mis: None)


LTV_ELEMENTS = (0, 1, 2, 7, 8, 9, 14, 15)
LTV_OFFSETS = (0, 1, 2, 7, 8, 14, 15, 16)
LTV_VT = (0, 1, 2, 7, 8, 9, 18, 25, 31)


@pytest.mark.parametrize("offset", LTV_OFFSETS)
def test_ltv_loads_a_quarter_of_the_registers(offset):
    """TEST ROM LTV (576 cases): lane i of register (vt & ~7) + ((e >> 1) + i) & 7 from
    DATA[0x20 + (offset & ~7) + ((offset & 8) + e + 2i (+1)) & 15]; every other register
    keeps bytes 0-15."""
    clear = DATA[:16]
    for vt in LTV_VT:
        for e in LTV_ELEMENTS:
            b = Board()
            put(b, 0, DATA)
            lines = [ls("lqv", v, 0, 0, "zero") for v in range(32)]
            lines += [*li("a0", offset), ls("ltv", vt, e, 0x20, "a0")]
            lines += [ls("sqv", v, 0, 0x100 + 16 * v, "zero") for v in range(32)]
            run(b, lines)
            expected = [bytearray(clear) for _ in range(32)]
            group, odd, base = vt & ~7, 8 if offset & 8 else 0, 0x20 + (offset & ~7)
            for i in range(8):
                reg = group + (((e >> 1) + i) & 7)
                expected[reg][2 * i] = DATA[base + ((odd + e + 2 * i) & 0xF)]
                expected[reg][2 * i + 1] = DATA[base + ((odd + e + 2 * i + 1) & 0xF)]
            for v in range(32):
                got = get(b, 0x100 + 16 * v)
                assert got == bytes(expected[v]), f"v{v} after ltv v{vt}[{e}] at {offset:#x}"


# -- stores: op_vector_stores.rs ----------------------------------------------------------

REGISTER_DATA = vec([0x1776, 0x8378, 0xE1FE, 0x138F, 0xA42F, 0x156D, 0xCF20, 0x18E2])
MARKER = vec([0xBADB, 0xADBA, 0xDBAD, 0xBADB, 0xADBA, 0xDBAD, 0xBADB, 0xADBA])
PREVIOUS = [
    vec([0x1111, 0x1221, 0x1331, 0x1441, 0x1551, 0x1661, 0x1771, 0x1881]),
    vec([0x2112, 0x2222, 0x2332, 0x2442, 0x2552, 0x2662, 0x2772, 0x2882]),
    vec([0x3113, 0x3223, 0x3333, 0x3443, 0x3553, 0x3663, 0x3773, 0x3883]),
    vec([0x4114, 0x4224, 0x4334, 0x4444, 0x4554, 0x4664, 0x4774, 0x4884]),
]


def store_test(op: str, base_offset: int, simulate) -> None:
    """op_vector_stores ``test``: for misalignment 0-15 and element 0-15, the four
    PREVIOUS vectors from base_offset - 0x10, REGISTER_DATA in v1 (the marker in v0 and
    v2), ``op v1[e], 0x10(a0)`` with a0 = base_offset + misalignment - 0x10; the four
    vectors compared with ``simulate(previous, 0x10 + misalignment, e)``."""
    for mis in range(16):
        for e in range(16):
            b = Board()
            put(b, 0x500, REGISTER_DATA)
            put(b, 0x510, MARKER)
            for i, v in enumerate(PREVIOUS):
                put(b, base_offset + 16 * i - 0x10, v)
            lines = [*li("at", 0x500), ls("lqv", 0, 0, 0x10, "at"), ls("lqv", 1, 0, 0, "at")]
            lines += [ls("lqv", 2, 0, 0x10, "at"), *li("a0", base_offset + mis - 0x10)]
            lines += [ls(op, 1, e, 0x10, "a0")]
            run(b, lines)
            result = [bytearray(v) for v in PREVIOUS]
            simulate(result, 0x10 + mis, e)
            for i in range(4):
                address = (base_offset + 16 * i - 0x10) & 0xFFF
                got = get(b, address)
                assert got == bytes(result[i]), f"{op} e={e} at {base_offset + mis:#x}"


def store_simple(count):
    """``test_simple``: count(offset) bytes, byte i from REGISTER_DATA[(e + i) & 15]."""

    def simulate(result, offset, e):
        for i in range(count(offset)):
            result[(offset + i) >> 4][(offset + i) & 0xF] = REGISTER_DATA[(e + i) & 0xF]

    return simulate


@pytest.mark.parametrize(("op", "size"), [("sbv", 1), ("ssv", 2), ("slv", 4), ("sdv", 8)])
def test_scalar_stores_wrap_in_the_register(op, size):
    """TEST ROM SBV, SSV, SLV, SDV: ``size`` bytes at any alignment, wrapping inside the
    register."""
    store_test(op, 0x1000, store_simple(lambda _offset: size))


def test_sqv_stores_to_the_end_of_the_line():
    """TEST ROM SQV: 16 - (address & 15) bytes, wrapping inside the register."""
    store_test("sqv", 0x1000, store_simple(lambda offset: 16 - (offset & 0xF)))


@pytest.mark.parametrize("base", [0x1000, 0xFF0, 0xFE0])
def test_srv_stores_the_line_up_to_the_address(base):
    """TEST ROM SRV at three bases: the line's first (address & 15) bytes, from byte
    (e + i) & 15 for i = 16 - (address & 15) .. 15."""

    def simulate(result, offset, e):
        for i in range(16 - (offset & 0xF), 16):
            result[(offset - 16 + i) >> 4][(offset + i) & 0xF] = REGISTER_DATA[(e + i) & 0xF]

    store_test("srv", base, simulate)


def lane(i: int) -> int:
    return int.from_bytes(REGISTER_DATA[2 * (i & 7) : 2 * (i & 7) + 2], "big")


@pytest.mark.parametrize(("op", "shift1", "shift2"), [("spv", 8, 7), ("suv", 7, 8)])
def test_spv_and_suv(op, shift1, shift2):
    """TEST ROM SPV, SUV (``test_pack``): eight bytes at the address, byte i = lane
    (e + i) & 7 shifted by shift1, or by shift2 when (e + i) & 8."""

    def simulate(result, offset, e):
        for i in range(8):
            shift = shift2 if (e + i) & 8 else shift1
            result[(offset + i) >> 4][(offset + i) & 0xF] = (lane(e + i) >> shift) & 0xFF

    store_test(op, 0x1000, simulate)


def test_shv():
    """TEST ROM SHV: byte i = bits 14-7 of bytes e + 2i, e + 2i + 1, to (address & ~7) +
    ((address & 7) + 2i) & 15."""

    def simulate(result, offset, e):
        a, b = offset & 7, offset - (offset & 7)
        for i in range(8):
            index = e + 2 * i
            data = (REGISTER_DATA[index & 0xF] << 8) | REGISTER_DATA[(index + 1) & 0xF]
            address = b + ((a + 2 * i) & 0xF)
            result[address >> 4][address & 0xF] = (data >> 7) & 0xFF

    store_test("shv", 0x1000, simulate)


SFV_SOURCES = {
    0: (0, 1, 2, 3), 1: (6, 7, 4, 5), 4: (1, 2, 3, 0), 5: (7, 4, 5, 6),
    8: (4, 5, 6, 7), 11: (3, 0, 1, 2), 12: (5, 6, 7, 4), 15: (0, 1, 2, 3),
}  # fmt: skip


def test_sfv():
    """TEST ROM SFV: four bytes to every fourth address; the source lanes depend on e, and
    for the eight other elements the bytes are 0."""

    def simulate(result, offset, e):
        a, b = offset & 7, offset - (offset & 7)
        for i in range(4):
            data = (lane(SFV_SOURCES[e][i]) >> 7) & 0xFF if e in SFV_SOURCES else 0
            address = b + ((a + 4 * i) & 0xF)
            result[address >> 4][address & 0xF] = data

    store_test("sfv", 0x1000, simulate)


def test_swv_rotates_the_register_into_16_bytes():
    """TEST ROM SWV (assembled as SWC2 0x0A: decisions.md P2 settled): byte i from
    (e + i) & 15 to (address & ~7) + ((address & 7) + i) & 15."""

    def simulate(result, offset, e):
        for i in range(16):
            address = (offset & ~7) + (((offset & 7) + i) & 0xF)
            result[address >> 4][address & 0xF] = REGISTER_DATA[(e + i) & 0xF]

    store_test("swv", 0x1000, simulate)


def test_swc2_opcode_1_is_ssv_and_10_is_swv():
    """decisions.md P2: the CPU Core table's SWV at 0x01 would collide with SSV; the
    hardware-run tests above store as SSV with 0x01 and as SWV with 0x0A."""
    assert decode(0xE8000800).mnemonic == "SSV"
    assert decode(0xE8005000).mnemonic == "SWV"


STV_OFFSETS = (0, 1, 2, 3, 7, 8, 14, 15, 16, 23)
PREVIOUS_00 = vec([0xFFEE, 0xEEDD, 0xDDCC, 0xCCBB, 0xBBCC, 0xCCDD, 0xDDEE, 0xEEFF])
PREVIOUS_10 = vec([0xBBAA, 0xAA99, 0x9988, 0x8877, 0x7788, 0x8899, 0x99AA, 0xAABB])


@pytest.mark.parametrize("offset", STV_OFFSETS)
def test_stv_stores_from_a_quarter_of_the_registers(offset):
    """TEST ROM STV (720 cases): byte i to (offset & ~7) + (offset + i) & 15, from
    register (vt & ~7) + ((i >> 1) - ((offset & ~7) >> 1) + (e >> 1)) & 7, its byte
    (i + (offset & ~7)) & 15."""
    registers = [bytes((v * 16 + j) & 0xFF for j in range(16)) for v in range(32)]
    for vt in LTV_VT:
        for e in LTV_ELEMENTS:
            b = Board()
            for v in range(32):
                put(b, 0x500 + 16 * v, registers[v])
            put(b, 0, PREVIOUS_00)
            put(b, 0x10, PREVIOUS_10)
            lines = [*li("a0", 0x500)]
            lines += [ls("lqv", v, 0, 16 * v, "a0") for v in range(32)]
            lines += [*li("a0", (offset - 0x10) & 0xFFFFFFFF), ls("stv", vt, e, 0x10, "a0")]
            run(b, lines)
            want = bytearray(PREVIOUS_00 + PREVIOUS_10)
            aligned = offset & ~7
            for i in range(16):
                reg = (vt & ~7) + (((i >> 1) - (aligned >> 1) + (e >> 1)) & 7)
                want[aligned + ((offset + i) & 15)] = registers[reg][(i + aligned) & 15]
            assert get(b, 0, 32) == bytes(want), f"stv v{vt}[{e}] to {offset:#x}"


# -- moves: op_mfc2_mtc2.rs, op_cfc2_ctc2.rs ----------------------------------------------


def test_mtc2_writes_two_bytes_and_drops_the_second_at_15():
    """TEST ROM MTC2: 0x12345678 to v0..v15 at e = 0..15: bytes e, e + 1 = 0x56, 0x78; at
    e = 15 only byte 15 (0x56), and v16 untouched."""
    cleared = vec([0xAABB, 0xCCDD, 0xEEFF, 0xABBA, 0xBCCB, 0xCDDC, 0xEFFE, 0xACCA])
    b = Board()
    put(b, 0, cleared)
    lines = [ls("lqv", v, 0, 0, "zero") for v in range(17)]
    lines += li("at", 0x12345678)
    lines += [f"mtc2 $at, $v{v:02d}[{v}]" for v in range(16)]
    lines += [ls("sqv", v, 0, 0x100 + 16 * v, "zero") for v in range(17)]
    run(b, lines)
    for e in range(16):
        want = bytearray(cleared)
        want[e] = 0x56
        if e < 15:
            want[e + 1] = 0x78
        assert get(b, 0x100 + 16 * e) == bytes(want), f"MTC2 e={e}"
    assert get(b, 0x100 + 16 * 16) == cleared, "MTC2 e=15 spilled into v16"


def test_mfc2_sign_extends_and_wraps_at_15():
    """TEST ROM MFC2: bytes e and (e + 1) & 15, sign-extended; MFC2 into r0 changes
    nothing."""
    test1 = vec([0x1122, 0x3344, 0x5566, 0x7788, 0x9887, 0x7665, 0x5443, 0x3221])
    b = Board()
    put(b, 0, test1)
    put(b, 0x10, vec([0xDEAD] * 8))
    lines = [ls("lqv", 5, 0, 0, "zero"), ls("lqv", 6, 0, 0x10, "zero")]
    gprs = ["t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7"]
    gprs += ["s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7"]
    for e, gpr in enumerate(gprs):
        lines += [*li(gpr, 0xEEEEEEEE), f"mfc2 ${gpr}, $v05[{e}]"]
    lines += [f"sw ${gpr}, {4 * i:#x}($zero)" for i, gpr in enumerate(gprs)]
    lines += [*li("at", 0), "mfc2 $zero, $v05[0]", "sw $zero, 0x40($at)"]
    run(b, lines)
    for e in range(16):
        value = (test1[e] << 8) | test1[(e + 1) & 0xF]
        want = (value - ((value & 0x8000) << 1)) & 0xFFFFFFFF
        assert b.word(4 * e) == want, f"MFC2 e={e}"
    assert b.word(0x40) == 0


def test_ctc2_cfc2_widths_and_sign_extension():
    """TEST ROM CTC2CFC2: VCO and VCC keep 16 bits and read back sign-extended; VCE keeps
    8 bits, never sign-extended."""
    b = Board()
    lines = [*li("at", 0x12345678), *li("a0", 0x87654321), *li("a1", 0x11223344)]
    lines += ["ctc2 $at, $vco", "ctc2 $a0, $vcc", "ctc2 $a1, $vce"]
    lines += ["cfc2 $s0, $vco", "cfc2 $s1, $vcc", "cfc2 $s2, $vce"]
    lines += [*li("at", 0x12348678), *li("a0", 0x87658321), *li("a1", 0x11223384)]
    lines += ["ctc2 $at, $vco", "ctc2 $a0, $vcc", "ctc2 $a1, $vce"]
    lines += ["cfc2 $s3, $vco", "cfc2 $s4, $vcc", "cfc2 $s5, $vce"]
    lines += [f"sw $s{i}, {4 * i:#x}($zero)" for i in range(6)]
    run(b, lines)
    want = [0x5678, 0x4321, 0x44, 0xFFFF8678, 0xFFFF8321, 0x84]
    assert [b.word(4 * i) for i in range(6)] == want


def test_cfc2_reads_number_and_3():
    """TEST ROM CFC2WeirdIndexes: CFC2 n for n = 0-31 reads VCO, VCC, VCE, VCE by n & 3."""
    b = Board()
    lines = [*li("at", 0x8678), *li("a0", 0x8321), *li("a1", 0x84)]
    lines += ["ctc2 $at, $vco", "ctc2 $a0, $vcc", "ctc2 $a1, $vce"]
    for n in range(32):
        lines += [*li("s0", 0), f"cfc2 $s0, $vc{n}", f"sw $s0, {4 * n:#x}($zero)"]
    run(b, lines)
    for n in range(32):
        assert b.word(4 * n) == (0xFFFF8678, 0xFFFF8321, 0x84, 0x84)[n & 3], f"CFC2 {n}"


def test_ctc2_writes_number_and_3():
    """TEST ROM CTC2WeirdIndexes: CTC2 n writes the register n & 3 names (3: VCE)."""
    b = Board()
    lines = [*li("at", 0x8678), *li("a0", 0x8321), *li("a1", 0x84)]
    lines += ["ctc2 $at, $vco", "ctc2 $a0, $vcc", "ctc2 $a1, $vce"]
    for n in range(32):
        lines += [*li("s0", n), f"ctc2 $s0, $vc{n}", f"cfc2 $s1, $vc{n & 3}"]
        lines += [f"sw $s1, {4 * n:#x}($zero)"]
    run(b, lines)
    assert [b.word(4 * n) for n in range(32)] == list(range(32))


def test_the_vector_state_is_named_as_the_lint_says():
    """docs/handler-subset.md: 32 registers of eight lanes, VCO/VCC/VCE start at 0."""
    rsp = RSP(bytearray(0x1000), bytearray(0x1000), lambda n: 0, lambda n, v: None, lambda: 0)
    assert len(rsp.vr) == 32 and all(len(v) == 8 for v in rsp.vr)
    assert (rsp.vco, rsp.vcc, rsp.vce) == (0, 0, 0)


def test_the_board_can_take_the_fetch_and_the_dmem_accesses():
    """core.py: ``_fetch`` and the ``_dmem_*`` methods are the board's to override (n64-python
    models the CPU's collisions there); every vector load and store goes through them."""

    class Seen(RSP):
        def __init__(self, board):
            super().__init__(board.dmem, board.imem, board.cop0_read, board.cop0_write,
                             board.on_break)  # fmt: skip
            self.log = []

        def _fetch(self, pc):
            self.log.append(("fetch", pc))
            return super()._fetch(pc)

        def _dmem_read8(self, address):
            self.log.append(("r8", address & 0xFFF))
            return super()._dmem_read8(address)

        def _dmem_write8(self, address, value):
            self.log.append(("w8", address & 0xFFF))
            super()._dmem_write8(address, value)

    b = Board()
    b.rsp = Seen(b)
    run(b, [ls("lqv", 1, 0, 0x10, "zero"), ls("sdv", 1, 0, 0x28, "zero")])
    assert [x for x in b.rsp.log if x[0] == "fetch"] == [("fetch", 0), ("fetch", 4), ("fetch", 8)]
    assert [x for x in b.rsp.log if x[0] == "r8"] == [("r8", 0x10 + i) for i in range(16)]
    assert [x for x in b.rsp.log if x[0] == "w8"] == [("w8", 0x28 + i) for i in range(8)]
