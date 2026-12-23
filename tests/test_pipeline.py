# SPDX-License-Identifier: MIT
"""Rung 6, first part: the cycle each instruction issues at (pipeline.py).

Each case is one of the examples of n64brew "Reality Signal Processor/CPU Pipeline" (DOC,
pinned revision, facts restated in this repository's assembler syntax), or a rule the page
states, or a choice pipeline.py marks HYPOTHESIS. ``issues`` runs a program from 0 and
returns the cycle each instruction issued at, counted from the first."""

import pytest

from rsp_python import RSP, assemble


def issues(lines: list[str], count: int | None = None, start: int = 0) -> list[int]:
    dmem, imem = bytearray(0x1000), bytearray(0x1000)
    address = start
    for line in lines:
        line = "sll $zero, $zero, 0" if line == "nop" else line
        imem[address : address + 4] = assemble(line).to_bytes(4, "big")
        address += 4
    rsp = RSP(dmem, imem, lambda n: 0, lambda n, v: None, lambda: None)
    rsp.set_pc(start)
    out = []
    for _ in range(len(lines) if count is None else count):
        t = rsp.next_issue()
        rsp.step()
        assert rsp.cycle == t
        out.append(t)
    return [t - out[0] for t in out]


def test_one_instruction_a_cycle():
    assert issues(["addiu $a0, $a0, 1", "addiu $a1, $a0, 1", "addiu $a2, $a1, 1"]) == [0, 1, 2]


def test_vector_result_latency_4():
    """DOC: vsubc then a dependent vlt stalls 3 cycles; with three vnops between, none."""
    assert issues(["vsubc $v02, $v10, $v11", "vlt $v02, $v02, $v12"]) == [0, 4]
    assert issues(["vsubc $v02, $v10, $v11", "vnop", "vnop", "vnop",
                   "vlt $v02, $v02, $v12"]) == [0, 1, 2, 3, 4]  # fmt: skip


def test_load_latency_3():
    """DOC: lw then a dependent sll stalls 2 cycles."""
    assert issues(["lw $t0, 0($s0)", "sll $t0, $t0, 2"]) == [0, 3]
    assert issues(["lw $t0, 0($s0)", "addiu $a0, $a0, 1", "sll $t0, $t0, 2"]) == [0, 1, 3]


def test_mfc0_latency_3():
    """DOC: MFC0, MFC2 and CFC2 have a 3-cycle latency."""
    assert issues(["mfc0 $t0, $c7", "bne $t0, $zero, -1", "nop"], 2) == [0, 3]
    assert issues(["mfc2 $t0, $v04[4]", "sll $t1, $t0, 2"]) == [0, 3]


def test_vector_load_and_ltv_latency():
    """DOC: lpv then a dependent vaddc stalls 3; ltv writes its whole group."""
    assert issues(["lqv $v00, 0x0($s0)", "vaddc $v00, $v01, $v00"]) == [0, 4]
    assert issues(["ltv $v08, 0x0($s0)", "vaddc $v00, $v11, $v11"]) == [0, 4]
    assert issues(["ltv $v08, 0x0($s0)", "vaddc $v00, $v16, $v16"]) == [0, 0]  # pairs


def test_taken_branch_bubble():
    """DOC: a branch, its delay slot, one bubble: the target issues 3 cycles after."""
    prog = ["addiu $t0, $zero, 1", "bne $t0, $zero, +2", "addiu $a1, $a1, 1",
            "addiu $a2, $a2, 1", "addiu $a0, $a0, 1"]  # fmt: skip
    assert issues(prog, 4) == [0, 1, 2, 4]


def test_bubble_after_a_stalled_delay_slot():
    """DOC: a stall in the delay slot delays the bubble, not absorbed by it."""
    prog = ["lw $a0, 0($s0)", "bne $t0, $zero, +2", "addiu $a0, $a0, 8",
            "nop", "addiu $a0, $a0, 1"]  # fmt: skip
    dmem_t0 = issues(["addiu $t0, $zero, 1", *prog], 5)
    assert dmem_t0[1:] == [1, 2, 4, 6]  # lw 1, bne 2, slot 3 + 1 stall = 4, target 6


def test_branch_not_taken_has_no_bubble():
    """HYPOTHESIS (pipeline.py): no bubble for a branch not taken."""
    assert issues(["bne $zero, $zero, +2", "nop", "nop", "nop"]) == [0, 1, 2, 3]


def test_store_two_cycles_after_a_load():
    """DOC: a store exactly two cycles after a load stalls (one cycle, HYPOTHESIS); MFC0
    and MTC0 count as both."""
    assert issues(["lw $t0, 0($s0)", "nop", "sqv $v04, 0x0($s1)"]) == [0, 1, 3]
    assert issues(["lw $t0, 0($s0)", "nop", "mtc0 $v0, $c4"]) == [0, 1, 3]
    assert issues(["lw $t0, 0($s0)", "nop", "mfc0 $v0, $c4"]) == [0, 1, 3]
    assert issues(["mtc2 $t0, $v04[2]", "nop", "sw $t8, 4($s1)"]) == [0, 1, 3]
    assert issues(["lw $t0, 0($s0)", "nop", "nop", "sw $t8, 4($s1)"]) == [0, 1, 2, 3]


def test_dual_issue_either_order():
    """DOC: an SU and a VU instruction next to each other issue together."""
    assert issues(["vand $v02, $v04, $v06", "addu $t0, $t0, $t1"]) == [0, 0]
    assert issues(["addu $t0, $t0, $t1", "vand $v02, $v04, $v06"]) == [0, 0]
    assert issues(["addu $t0, $t0, $t1", "vand $v02, $v04, $v06",
                   "addu $t1, $t1, $t1", "vand $v03, $v04, $v06"]) == [0, 0, 1, 1]  # fmt: skip
    assert issues(["vand $v02, $v04, $v06", "vand $v03, $v04, $v06"]) == [0, 1]


def test_no_dual_issue_on_vector_conflicts():
    """DOC: the first writes a vector register the second reads or writes: no pair; the
    other order pairs."""
    assert issues(["vand $v04, $v30, $v31", "lqv $v04, 0x0($s0)"]) == [0, 1]
    assert issues(["vand $v04, $v30, $v31", "mfc2 $t0, $v04[4]"]) == [0, 4]
    assert issues(["mfc2 $t0, $v04[4]", "vand $v04, $v30, $v31"]) == [0, 0]


def test_no_dual_issue_on_control_conflicts():
    """DOC: ctc2 VCO then vadd (reads VCO); vmrg then ctc2 VCC."""
    assert issues(["ctc2 $t0, $vco", "vadd $v00, $v01, $v02"]) == [0, 1]
    assert issues(["vmrg $v00, $v01, $v02", "ctc2 $t0, $vcc"]) == [0, 1]
    assert issues(["vmrg $v00, $v01, $v02", "ctc2 $t0, $vce"]) == [0, 0]


def test_no_dual_issue_in_a_delay_slot_or_at_a_misaligned_target():
    """DOC: the delay slot never dual-issues; a branch target pairs only if 8-byte
    aligned."""
    assert issues(["bne $zero, $zero, +2", "vand $v02, $v04, $v06", "addu $t0, $t0, $t1"]) \
        == [0, 1, 2]  # fmt: skip
    aligned = [
        "addiu $t0, $zero, 1",
        "bne $t0, $zero, +2",
        "nop",
        "nop",
        "addu $t0, $t0, $t1",
        "vand $v02, $v04, $v06",
    ]  # target 0x10: pairs
    assert issues(aligned, 5) == [0, 1, 2, 4, 4]
    misaligned = ["addiu $t0, $zero, 1", "bne $t0, $zero, +3", "nop", "nop", "nop",
                  "addu $t0, $t0, $t1", "vand $v02, $v04, $v06"]  # fmt: skip
    assert issues(misaligned, 5, start=0)[3:] == [4, 5]  # target 0x14 does not pair


def test_a_pair_waits_for_both():
    """DOC: if either stalls, both wait."""
    assert issues(["lw $t0, 0($s0)", "addu $t1, $t0, $t0", "vand $v02, $v04, $v06"]) == [0, 3, 3]


def test_set_pc_discards_the_pipeline():
    """DOC: SP_PC writes reset the pipeline (pending writebacks: HYPOTHESIS that the
    latencies go with them)."""
    dmem, imem = bytearray(0x1000), bytearray(0x1000)
    for i, line in enumerate(["lw $t0, 0($s0)", "sll $t0, $t0, 2"]):
        imem[4 * i : 4 * i + 4] = assemble(line).to_bytes(4, "big")
    rsp = RSP(dmem, imem, lambda n: 0, lambda n, v: None, lambda: None)
    rsp.step()
    rsp.set_pc(4)
    assert rsp.next_issue() == rsp.cycle + 1


@pytest.mark.parametrize(
    "first, planned, at, new, issued",
    [
        # the word at the PC: a NOP planned at 1 becomes a reader of the load's register
        ("lw $t0, 0($s0)", ["nop", "nop"], 4, "addu $t1, $t0, $t0", [3, 4]),
        # ... and the reader, planned at 3, a NOP
        ("lw $t0, 0($s0)", ["addu $t1, $t0, $t0", "nop"], 4, "nop", [1, 2]),
        # the word after it: a pair planned with a VU row that then waits for nothing
        ("nop", ["addiu $t1, $zero, 1", "vand $v02, $v04, $v06"], 8, "nop", [1, 2]),
        # ... and a pair that only the new word makes
        ("nop", ["addiu $t1, $zero, 1", "nop"], 8, "vand $v02, $v04, $v06", [1, 1]),
    ],
)
def test_the_plan_follows_the_words(first, planned, at, new, issued):
    """P34: the host asks next_issue, IMEM changes, and the core goes on as one that never
    asked (what a save and a load leave: the plan is not state)."""

    def word(line):
        return assemble("sll $zero, $zero, 0" if line == "nop" else line).to_bytes(4, "big")

    for asked in (True, False):
        dmem, imem = bytearray(0x1000), bytearray(0x1000)
        for i, line in enumerate([first, *planned]):
            imem[4 * i : 4 * i + 4] = word(line)
        rsp = RSP(dmem, imem, lambda n: 0, lambda n, v: None, lambda: None)
        rsp.step()
        start = rsp.cycle
        if asked:
            rsp.next_issue()
        imem[at : at + 4] = word(new)
        out = []
        for _ in range(2):
            rsp.step()
            out.append(rsp.cycle - start)
        assert out == issued, asked


@pytest.mark.parametrize("word", [0x0000000C, 0x00000000, 0xFC000000])
def test_every_word_has_a_timing(word):
    """BREAK, NOP and an undefined word: one cycle, no operands."""
    from rsp_python.pipeline import op_info

    info = op_info(word)
    assert set(info.gpr_use) <= {0} and not info.gpr_def and not info.vr_use
    assert not info.branch and not info.load and not info.store
