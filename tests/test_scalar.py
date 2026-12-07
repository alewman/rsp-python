# SPDX-License-Identifier: MIT
"""Rung 1: the scalar unit, one test per documented rule.

The programs and expected values are those of nemu64-test's RSP tests (thelemmy, MIT,
pinned 9a8b9f7, ``src/tests/rsp``; Copyright (c) 2021 lemmy-64), run on real consoles by
their author: the facts (which words, which results) are re-stated here in this
repository's assembler syntax; no code is taken. Each test names its source. Where no test
program speaks, the rule's document is named (n64brew "Reality Signal Processor/CPU Core"
rev 5539, "Reality Signal Processor/Interface" rev 5376) or it is marked HYPOTHESIS, as in
the code.

The board is a stand-in (``Board`` below): two 4 KiB banks, a register file for COP0, and
SP_STATUS's HALT and BROKE as BREAK and a SET_HALT write leave them. The real board is
n64-python's ``sp.py``, where SP_STATUS, DMA and the interrupt are judged.
"""

import pytest

from rsp_python import RSP, assemble, decode
from rsp_python._decode import FORMS

HALTED, BROKE = 1, 2


class Board:
    """The least a board must do for the scalar unit to run."""

    def __init__(self) -> None:
        self.dmem = bytearray(0x1000)
        self.imem = bytearray(0x1000)
        self.status = HALTED
        self.cop0 = [0] * 32
        self.cop0_log: list[tuple[str, int, int]] = []
        self.rsp = RSP(self.dmem, self.imem, self.cop0_read, self.cop0_write, self.on_break)

    def cop0_read(self, number: int) -> int:
        self.cop0_log.append(("r", number, self.cop0[number]))
        return self.status if number == 4 else self.cop0[number]

    def cop0_write(self, number: int, value: int) -> None:
        self.cop0_log.append(("w", number, value))
        if number == 4 and value & 2 and not value & 1:  # SET_HALT (DOC: Interface)
            self.status |= HALTED
        else:
            self.cop0[number] = value

    def on_break(self) -> None:
        self.status |= HALTED | BROKE

    def load(self, address: int, lines: list[str]) -> None:
        for line in lines:
            self.imem[address : address + 4] = assemble(line).to_bytes(4, "big")
            address = (address + 4) & 0xFFC

    def run(self, pc: int, limit: int = 10_000) -> None:
        self.rsp.set_pc(pc)
        self.status &= ~(HALTED | BROKE)
        for _ in range(limit):
            self.rsp.step()
            if self.status & HALTED:
                return
        raise AssertionError("the RSP did not halt")

    def word(self, address: int) -> int:
        return int.from_bytes(self.dmem[address : address + 4], "big")

    def put(self, address: int, value: int) -> None:
        self.dmem[address : address + 4] = value.to_bytes(4, "big")


def li(reg: str, value: int) -> list[str]:
    value &= 0xFFFFFFFF
    return [f"lui ${reg}, {value >> 16:#x}", f"ori ${reg}, ${reg}, {value & 0xFFFF:#x}"]


def mem(op: str, rt: str, offset: int, base: str = "zero") -> str:
    sign = "-" if offset < 0 else ""
    return f"{op} ${rt}, {sign}{abs(offset):#x}(${base})"


# -- the PC: 12 bits, wrapping; BREAK -----------------------------------------------------


def test_pc_wraps_from_the_end_of_imem():
    """TEST ROM nemu64-test wrap_around: NOPs at 0xFF8 and 0xFFC, BREAK at 0: PC 4, STATUS 3."""
    b = Board()
    b.load(0xFF8, ["sll $zero, $zero, 0", "sll $zero, $zero, 0"])
    b.load(0, ["break"])
    b.run(0xFF8)
    assert (b.rsp.pc, b.status) == (0x4, HALTED | BROKE)


def test_break_halts_with_broke_and_leaves_the_next_pc():
    """TEST ROM op_break BREAK: NOP, BREAK at 0: PC 8, STATUS 3."""
    b = Board()
    b.load(0, ["sll $zero, $zero, 0", "break"])
    b.run(0)
    assert (b.rsp.pc, b.status) == (0x8, HALTED | BROKE)


@pytest.mark.parametrize(("branch", "pc"), [("beq", 0x1C), ("bne", 0x8)])
def test_break_in_a_delay_slot_leaves_the_branch_target(branch, pc):
    """TEST ROM op_break BREAKWithinDelay (taken: PC 0x1C, the target) and
    BREAKWithinDelay2 (not taken: PC 8)."""
    b = Board()
    b.load(0, [f"{branch} $zero, $zero, +6", "break"])
    b.run(0)
    assert (b.rsp.pc, b.status) == (pc, HALTED | BROKE)


def test_set_pc_masks_and_discards_a_pending_branch():
    """TEST ROM nemu64-test PCRegMasking (0xFFFFFFFF reads 0xFFC); DOC Interface SP_PC:
    a write discards a pending branch."""
    b = Board()
    b.rsp.set_pc(0xFFFFFFFF)
    assert b.rsp.pc == 0xFFC
    b.load(0, ["j 0x100", "ori $a0, $zero, 1", "ori $a1, $zero, 2", "break"])
    b.rsp.set_pc(0)
    b.rsp.step()  # J: its target is pending
    b.rsp.set_pc(4)  # the pipeline is discarded
    for _ in range(3):
        b.rsp.step()
    assert (b.rsp.r[4], b.rsp.r[5], b.status & BROKE) == (1, 2, BROKE)


def test_a_halt_keeps_the_pending_branch():
    """DOC Interface, SP_STATUS HALT: a "pause" that keeps "pending writebacks and delay
    slots": a branch stepped, then the RSP halted and restarted, still takes its slot and
    its target."""
    b = Board()
    b.load(0, ["j 0x10", "ori $a0, $zero, 1", "ori $a1, $zero, 2", "break", "break"])
    b.rsp.set_pc(0)
    b.rsp.step()
    # the board halts and later unhalts: nothing reaches the core but the next step
    b.rsp.step()
    b.rsp.step()
    assert (b.rsp.r[4], b.rsp.r[5], b.rsp.pc) == (1, 0, 0x14)


# -- loads: any address, wrapping inside DMEM ---------------------------------------------

LOAD_FILL = {0x000: 0xBADDECAF, 0x004: 0x01234567, 0x008: 0x00000000, 0xFFC: 0xBCAD7E8F}


def run_loads(op: str, cases: list[tuple[str, int]]) -> Board:
    """nemu64-test's load programs: each (base, offset) loaded into s0.., stored at 0x10.."""
    b = Board()
    for address, value in LOAD_FILL.items():
        b.put(address, value)
    lines = li("v0", 6)
    for n, (base, offset) in enumerate(cases):
        lines.append(mem(op, f"s{n}", offset, base))
    for n in range(len(cases)):
        lines.append(mem("sw", f"s{n}", 0x10 + 4 * n))
    lines += [mem(op, "zero", 0), mem("sw", "zero", 0x10 + 4 * len(cases)), "break"]
    b.load(0, lines)
    b.run(0)
    return b


@pytest.mark.parametrize("op", ["lw", "lwu"])
def test_lw_and_lwu_read_four_bytes_anywhere_wrapping_in_dmem(op):
    """TEST ROM op_lw and op_lwu (LWU exists and equals LW): the same eight results."""
    cases = [("zero", 0), ("zero", 1), ("v0", 0x7FFD), ("v0", 0), ("zero", 0xFFC),
             ("zero", 0x1FFD), ("zero", 0x1FFE), ("zero", 0x7FFF)]  # fmt: skip
    b = run_loads(op, cases)
    got = [b.word(0x10 + 4 * n) for n in range(9)]
    assert got == [0xBADDECAF, 0xDDECAF01, 0xAF012345, 0x45670000, 0xBCAD7E8F,
                   0xAD7E8FBA, 0x7E8FBADD, 0x8FBADDEC, 0]  # fmt: skip


def test_lh_sign_extends_and_wraps():
    """TEST ROM op_lh: DMEM[0x00] 0xFFFFBADD, [0x01] 0xFFFFDDEC, [0x06] 0x4567, [0x03]
    0xFFFFAF01, [0xFFE] 0x7E8F, [0xFFF] 0xFFFF8FBA (wrapped), into r0 ignored."""
    cases = [("zero", 0), ("zero", 1), ("zero", 6), ("zero", 3), ("zero", 0xFFE), ("zero", 0xFFF)]
    b = run_loads("lh", cases)
    got = [b.word(0x10 + 4 * n) for n in range(7)]
    assert got == [0xFFFFBADD, 0xFFFFDDEC, 0x4567, 0xFFFFAF01, 0x7E8F, 0xFFFF8FBA, 0]


def test_lhu_zero_extends_and_wraps():
    """LHU: as LH without the sign (MIPS III; the bytes as TEST ROM op_lh reads them)."""
    cases = [("zero", 0), ("zero", 0xFFF)]
    b = run_loads("lhu", cases)
    assert [b.word(0x10), b.word(0x14)] == [0xBADD, 0x8FBA]


def test_lb_and_lbu():
    """TEST ROM op_lb: [0x00] 0xFFFFFFBA, [0x01] 0xFFFFFFDD, [0x04] 1, [0x06] 0x45,
    [0xFFF] 0xFFFFFF8F; LBU the same bytes zero-extended (MIPS III)."""
    cases = [("zero", 0), ("zero", 1), ("zero", 4), ("zero", 6), ("zero", 0xFFF)]
    b = run_loads("lb", cases)
    assert [b.word(0x10 + 4 * n) for n in range(6)] == [
        0xFFFFFFBA, 0xFFFFFFDD, 1, 0x45, 0xFFFFFF8F, 0]  # fmt: skip
    b = run_loads("lbu", cases)
    assert [b.word(0x10 + 4 * n) for n in range(5)] == [0xBA, 0xDD, 1, 0x45, 0x8F]


# -- stores: any address, wrapping inside DMEM -----------------------------------------------


def test_sw_aligned_masks_the_address():
    """TEST ROM op_sw SWAligned."""
    b = Board()
    lines = li("t0", 0xFFFFF008) + li("t1", 0x10) + li("t2", 0x1016)
    for value, base, offset in [
        (0x12345678, "zero", 0), (0x9ABCDEFF, "zero", 4), (0xEEDDCCBB, "t0", 0),
        (0xAA998877, "t0", 0x1004), (0x66554433, "t1", 0x1000), (0x22110011, "t2", -2),
        (0x94678213, "zero", 0x1FFC),
    ]:  # fmt: skip
        lines += [*li("s0", value), mem("sw", "s0", offset, base)]
    b.load(0, [*lines, "break"])
    b.run(0)
    assert [b.word(a) for a in (0, 4, 8, 0xC, 0x10, 0x14, 0xFFC)] == [
        0x12345678, 0x9ABCDEFF, 0xEEDDCCBB, 0xAA998877, 0x66554433, 0x22110011,
        0x94678213]  # fmt: skip


def test_sw_unaligned_wraps_to_the_start_of_dmem():
    """TEST ROM op_sw SWUnaligned: a word at 0x7FFE writes 0xFFE-0xFFF and 0x000-0x001."""
    b = Board()
    lines = li("s0", 0xBADDECAF) + li("s1", 0x12345678) + li("s2", 0x91827364)
    lines += [mem("sw", "s0", a) for a in range(0, 0x1C, 4)] + [mem("sw", "s0", 0xFFC)]
    lines += [mem("sw", "s1", 5), mem("sw", "s1", 0xE), mem("sw", "s1", 0x17)]
    lines += [mem("sw", "s2", 0x7FFE), "break"]
    b.load(0, lines)
    b.run(0)
    assert [b.word(a) for a in (4, 8, 0xC, 0x10, 0x14, 0x18, 0xFFC, 0)] == [
        0xBA123456, 0x78DDECAF, 0xBADD1234, 0x5678ECAF, 0xBADDEC12, 0x345678AF,
        0xBADD9182, 0x7364ECAF]  # fmt: skip


def test_sh_aligned_and_unaligned():
    """TEST ROM op_sh SHAligned and SHUnaligned (0x7FFF: one byte at 0xFFF, one at 0x000)."""
    b = Board()
    lines = li("s0", 0xBADDECAF)
    lines += [mem("sw", "s0", a) for a in (0, 4, 8, 0xC, 0x10, 0x14, 0xFFC)]
    lines += li("t0", 0xFFFFF008) + li("t1", 0x10) + li("t2", 0x1017)
    for value, base, offset in [
        (0x12345678, "zero", 0), (0x9ABCDEFF, "zero", 6), (0xEEDDCCBB, "t0", 0),
        (0xAA998877, "t0", 0x1006), (0x66554433, "t1", 0x1000), (0x22110011, "t2", -1),
        (0x43349821, "zero", 0xFFE),
    ]:  # fmt: skip
        lines += [*li("s0", value), mem("sh", "s0", offset, base)]
    b.load(0, [*lines, "break"])
    b.run(0)
    assert [b.word(a) for a in (0, 4, 8, 0xC, 0x10, 0x14, 0xFFC)] == [
        0x5678ECAF, 0xBADDDEFF, 0xCCBBECAF, 0xBADD8877, 0x4433ECAF, 0xBADD0011,
        0xBADD9821]  # fmt: skip
    b = Board()
    lines = li("t0", 8) + li("s0", 0xBADDECAF) + li("s1", 0x12345678) + li("s2", 0x91827364)
    lines += [mem("sw", "s0", a) for a in (0, 4, 8, 0xC, 0xFFC)]
    lines += [mem("sh", "s1", 5), mem("sh", "s1", 3, "t0"), mem("sh", "s2", 0x7FFF), "break"]
    b.load(0, lines)
    b.run(0)
    assert [b.word(a) for a in (4, 8, 0xC, 0xFFC, 0)] == [
        0xBA5678AF, 0xBADDEC56, 0x78DDECAF, 0xBADDEC73, 0x64DDECAF]  # fmt: skip


def test_sb():
    """TEST ROM op_sb."""
    b = Board()
    lines = li("s0", 0xBADDECAF)
    lines += [mem("sw", "s0", a) for a in (0, 4, 8, 0xC, 0x10, 0x14, 0xFFC)]
    lines += li("t0", 0xFFFFF00A) + li("t1", 0x10) + li("t2", 0x1012)
    for value, base, offset in [
        (0x12345678, "zero", 0), (0x9ABCDEFF, "zero", 5), (0xEEDDCCBB, "t0", 0),
        (0xAA998877, "t0", 0x1005), (0x22110011, "t2", -1), (0x43349821, "zero", 0xFFF),
    ]:  # fmt: skip
        lines += [*li("s0", value), mem("sb", "s0", offset, base)]
    b.load(0, [*lines, "break"])
    b.run(0)
    assert [b.word(a) for a in (0, 4, 8, 0xC, 0x10, 0xFFC)] == [
        0x78DDECAF, 0xBAFFECAF, 0xBADDBBAF, 0xBADDEC77, 0xBA11ECAF, 0xBADDEC21]  # fmt: skip


# -- jumps and branches: 12-bit targets, links that wrap ---------------------------------


@pytest.mark.parametrize("op", ["j", "jal"])
def test_j_and_jal_across_the_end_of_imem(op):
    """TEST ROM op_j and op_jal: at 0xFFC, target 0xFFFF008 (high bits ignored): the delay
    slot at 0x000 runs, 0x004 is skipped, 0x008 runs; JAL links 0x004."""
    b = Board()
    b.load(0xFF4, ["ori $ra, $zero, 0", "ori $a0, $zero, 1", f"{op} 0xffff008"])
    b.load(0, ["ori $a0, $a0, 2", "ori $a0, $a0, 4", "ori $a0, $a0, 8",
               mem("sw", "a0", 0), mem("sw", "ra", 4), "break"])  # fmt: skip
    b.run(0xFF4)
    assert (b.word(0), b.word(4)) == (11, 4 if op == "jal" else 0)


@pytest.mark.parametrize("link", ["jal 0x10", "jalr $ra, $a0", "bgezal $zero, +5"])
def test_a_link_from_0xff8_wraps_to_0x000(link):
    """The link is a 12-bit IMEM address like the PC (DOC CPU Core "Memory access"; the
    TEST ROM case is at 0xFFC: op_jal, 0x004). From 0xFF8 the address after the delay slot
    is 0x1000, so the link is 0x000."""
    b = Board()
    b.rsp.r[4] = 0x10
    b.load(0xFF8, [link, "sll $zero, $zero, 0"])
    b.load(0x10, ["break"])
    b.run(0xFF8)
    assert (b.rsp.r[31], b.rsp.pc) == (0, 0x14)


@pytest.mark.parametrize(
    ("jalr", "slot", "rd"),
    [(False, "plain", "ra"), (False, "change target", "ra"), (True, "plain", "v0"),
     (True, "change target", "v0"), (True, "change rd", "v0"), (True, "plain", "at")],
)  # fmt: skip
def test_jr_and_jalr(jalr, slot, rd):
    """TEST ROM op_jr_jalr, its six cases: from 0xFFC to 0xFFFFF00B (reaches 0x008); a
    change of the target register in the delay slot does not move the jump; JALR links
    0x004; a write to rd in the delay slot wins; rd == rs jumps to the old rs."""
    b = Board()
    lines = ["ori $s0, $zero, 0", "ori $s1, $zero, 0", "ori $s2, $zero, 0",
             "ori $ra, $zero, 0x1234", "lui $at, 0xffff", "ori $at, $at, 0xf00b"]  # fmt: skip
    b.load(0xFE4, [*lines, f"jalr ${rd}, $at" if jalr else "jr $at"])
    delay = {"plain": "addiu $s0, $s0, 1", "change target": "ori $at, $zero, 0x4",
             "change rd": f"ori ${rd}, $zero, 0x7654"}[slot]  # fmt: skip
    b.load(0, [delay, "addiu $s1, $s1, 1", "addiu $s2, $s2, 1", mem("sw", "s0", 0),
               mem("sw", "s1", 4), mem("sw", "s2", 8), mem("sw", rd, 0xC), "break"])  # fmt: skip
    b.run(0xFE4)
    if slot == "plain":
        assert b.word(0) == 1
    assert (b.word(4), b.word(8)) == (0, 1)
    expected = 0x1234 if not jalr else (0x7654 if slot == "change rd" else 0x004)
    assert b.word(0xC) == expected


BRANCH_CASES = [
    ("beq $a0, $a1, +2", 1, 2, False), ("beq $a0, $a1, +2", 5, 5, True),
    ("beq $a0, $a0, +2", 7, 0, True), ("bne $a0, $a1, +2", 1, 2, True),
    ("bne $a0, $a1, +2", 5, 5, False), ("bne $zero, $zero, +2", 0, 0, False),
    ("blez $a0, +2", 0, 0, True), ("blez $a0, +2", 1, 0, False),
    ("blez $a0, +2", 0x80000000, 0, True), ("blez $a0, +2", 0x7FFFFFFF, 0, False),
    ("bgtz $a0, +2", 0, 0, False), ("bgtz $a0, +2", 1, 0, True),
    ("bgtz $a0, +2", 0xFFFFFFFF, 0, False), ("bltz $a0, +2", 0xFFFF0000, 0, True),
    ("bltz $a0, +2", 0x7FFFFFFF, 0, False), ("bltz $zero, +2", 0, 0, False),
    ("bgez $a0, +2", 0, 0, True), ("bgez $a0, +2", 0xFFFFFFFF, 0, False),
    ("bltzal $a0, +2", 0xFFFFFFFF, 0, True), ("bltzal $a0, +2", 1, 0, False),
    ("bgezal $a0, +2", 0, 0, True), ("bgezal $a0, +2", 0xFFFF0000, 0, False),
    ("bltzal $ra, +2", 0xFFFF0000, 0, True), ("bltzal $ra, +2", 0x7FFFFFFF, 0, False),
    ("bgezal $ra, +2", 0x7FFFFFFF, 0, True), ("bgezal $ra, +2", 0xFFFFFFFF, 0, False),
    ("bgezal $zero, +2", 0, 0, True),
]  # fmt: skip


@pytest.mark.parametrize(("branch", "v1", "v2", "taken"), BRANCH_CASES)
def test_branches(branch, v1, v2, taken):
    """TEST ROM op_branches: the branch at 0xFFC, its slot at 0x000 always runs, 0x004 runs
    only when not taken, 0x008 always; the AL forms link 4 whether taken or not, and decide
    on rs's old value when rs is ra (BLTZALTestRA, BGEZALTestRA); PC 0x20 after BREAK."""
    b = Board()
    value_reg = "ra" if "$ra" in branch else "a0"
    lines = li("ra", 0) + li(value_reg, v1) + li("a1", v2)
    lines += li("s1", 0) + li("s2", 0) + li("s3", 0)
    start = 0xFFC - 4 * len(lines)
    b.load(start, [*lines, branch])
    b.load(0, ["addiu $s1, $s1, 1", "addiu $s2, $s2, 1", "addiu $s3, $s3, 1",
               mem("sw", "ra", 0), mem("sw", "s1", 4), mem("sw", "s2", 8), mem("sw", "s3", 0xC),
               "break"])  # fmt: skip
    b.run(start)
    linked = branch.split()[0] in ("bltzal", "bgezal")
    assert b.word(0) == (4 if linked else 0)
    assert (b.word(4), b.word(8), b.word(0xC)) == (1, 0 if taken else 1, 1)
    assert b.rsp.pc == 0x20


# -- arithmetic, logic, shifts, comparisons ----------------------------------------------


def run_regs(lines: list[str]) -> list[int]:
    b = Board()
    b.load(0, [*lines, "break"])
    b.run(0)
    return b.rsp.r


def test_add_and_addi_never_trap():
    """DOC CPU Core "No traps or exceptions"; TEST ROM op_addi: 0xFFFFFFFF + 0x1234 =
    0x1233, + -1 = 0xFFFFFFFE; ADD and SUB as ADDU and SUBU (op_add_addu, op_sub_subu)."""
    r = run_regs(
        li("a0", 0xFFFFFFFF) + li("a1", 0x7FFFFFFF) + li("a2", 1)
        + ["addi $t0, $a0, 0x1234", "addi $t1, $a0, -1", "add $t2, $a1, $a2",
           "sub $t3, $zero, $a2", "addiu $t4, $a1, 1", "addu $t5, $a0, $a0",
           "subu $t6, $a2, $a1", "addi $zero, $a0, 5"]
    )  # fmt: skip
    assert r[8:15] == [0x1233, 0xFFFFFFFE, 0x80000000, 0xFFFFFFFF, 0x80000000, 0xFFFFFFFE,
                       0x80000002]  # fmt: skip
    assert r[0] == 0


def test_logic_and_lui():
    r = run_regs(
        li("a0", 0xF0F0F0F0) + li("a1", 0xFF00FF00)
        + ["and $t0, $a0, $a1", "or $t1, $a0, $a1", "xor $t2, $a0, $a1", "nor $t3, $a0, $a1",
           "andi $t4, $a0, 0xffff", "ori $t5, $zero, 0x8000", "xori $t6, $a0, 0xffff",
           "lui $t7, 0x8001"]
    )  # fmt: skip
    assert r[8:16] == [0xF000F000, 0xFFF0FFF0, 0x0FF00FF0, 0x000F000F, 0xF0F0, 0x8000,
                       0xF0F00F0F, 0x80010000]  # fmt: skip


def test_shifts_on_32_bit_registers():
    """SRA copies bit 31 (32-bit registers); the variable shifts take rs & 31 and read rs
    before rd is written (TEST ROM op_shifts, *WithShiftAmountOverwrite)."""
    r = run_regs(
        li("a0", 0x80000001) + li("a1", 33)
        + ["sll $t0, $a0, 4", "srl $t1, $a0, 4", "sra $t2, $a0, 4", "sllv $t3, $a0, $a1",
           "srlv $t4, $a0, $a1", "srav $t5, $a0, $a1", "sll $t6, $a0, 31", "sra $t7, $a0, 31",
           "or $s0, $a1, $zero", "sllv $s0, $a0, $s0"]
    )  # fmt: skip
    assert r[8:16] == [0x00000010, 0x08000000, 0xF8000000, 0x00000002, 0x40000000, 0xC0000000,
                       0x80000000, 0xFFFFFFFF]  # fmt: skip
    assert r[16] == 0x00000002


def test_comparisons():
    """SLT/SLTI signed, SLTU unsigned, SLTIU with the immediate sign-extended then compared
    unsigned (MIPS III)."""
    r = run_regs(
        li("a0", 0xFFFFFFFF) + li("a1", 1)
        + ["slt $t0, $a0, $a1", "sltu $t1, $a0, $a1", "slti $t2, $a0, 0", "sltiu $t3, $a1, -1",
           "sltiu $t4, $a0, -1", "slti $t5, $a1, -5", "slt $t6, $a1, $a0", "sltu $t7, $a1, $a0"]
    )  # fmt: skip
    assert r[8:16] == [1, 0, 1, 1, 0, 0, 0, 1]


# -- what the RSP does not have ------------------------------------------------------------

#: Words for MIPS instructions the RSP lacks (DOC CPU Core "Missing opcodes"): the 64-bit
#: arithmetic and shifts, the multiply/divide unit, the 64-bit and misaligned memory
#: accesses, the likely branches, SYSCALL and the traps.
MISSING = {
    "DADDU": 0x0085102D, "DADD": 0x0085102C, "DSUBU": 0x0085102F, "DADDIU": 0x64820001,
    "DADDI": 0x60820001, "DSLL": 0x00041038, "DSRL32": 0x0004103E, "DSLLV": 0x00A41014,
    "MULT": 0x00850018, "DIVU": 0x0085001B, "MFHI": 0x00001010, "MTLO": 0x00800013,
    "LD": 0xDC820000, "SD": 0xFC820000, "LDL": 0x68820000, "SDR": 0xB4820000,
    "LWL": 0x88820000, "SWR": 0xB8820000, "BEQL": 0x50850001, "BGEZALL": 0x04930001,
    "SYSCALL": 0x0000000C, "TEQ": 0x00850034, "TGEI": 0x04880001, "LL": 0xC0820000,
}  # fmt: skip


@pytest.mark.parametrize("name", sorted(MISSING))
def test_missing_instructions_are_undefined_and_change_nothing(name):
    """No row decodes them; run, they change nothing but the PC (HYPOTHESIS P6: no
    exception exists to take; core.py)."""
    word = MISSING[name]
    assert decode(word) is None
    b = Board()
    b.rsp.r[4], b.rsp.r[5] = 0x7FFFFFFF, 3
    b.imem[0:4] = word.to_bytes(4, "big")
    b.load(4, ["break"])
    before = list(b.rsp.r)
    b.run(0)
    assert b.rsp.r == before
    assert b.rsp.pc == 8
    assert not any(b.dmem)


def test_every_row_has_its_handler():
    """Since rung 5 no row is left without a handler (core.py's ``_resolve`` raised
    NotImplementedError for the vector rows until their rung)."""
    b = Board()
    for form in FORMS:
        assert callable(getattr(b.rsp, form.handler, None)), form.mnemonic


# -- COP0: the board's registers ----------------------------------------------------------


def test_mfc0_and_mtc0_reach_the_board_with_the_register_number():
    """The core passes rd as the word gives it (0-31); the board decides what c16-c31 are
    (decisions.md P7)."""
    b = Board()
    b.cop0[9] = 0x12345678
    b.load(0, ["mfc0 $a0, $c9", "ori $a1, $zero, 0x55", "mtc0 $a1, $c20", "break"])
    b.run(0)
    assert b.rsp.r[4] == 0x12345678
    assert b.cop0_log == [("r", 9, 0x12345678), ("w", 20, 0x55)]


def test_the_rsp_can_halt_itself_without_broke():
    """TEST ROM nemu64-test registers.rs (lesson): the RSP sets SET_HALT through c4 and
    stops with BROKE clear (the board's rule; the stand-in board here does it)."""
    b = Board()
    b.load(0, ["ori $a0, $zero, 2", "mtc0 $a0, $c4", "break"])
    b.run(0)
    assert (b.status, b.rsp.pc) == (HALTED, 8)
