# SPDX-License-Identifier: MIT
"""Rung 6, first part: the pipeline's time (when each instruction issues), as data keyed by
the decode row. The handlers hold no timing (docs/handler-subset.md); ``RSP.step`` asks this
module what an instruction reads, writes and is, and the core keeps the cycle each one
issues at (``RSP.cycle``), so a board can run the RSP by its cycles
(``RSP.next_issue``).

Sources: n64brew "Reality Signal Processor/CPU Pipeline" (pinned revision, CC BY-SA 4.0,
facts only, tier 3), DOC below. The rules:

- **One instruction a cycle**, but a register written with a latency is not ready until
  then, and an instruction reading it waits (a *stall*): an ordinary scalar result is
  ready to the next instruction (latency 1); a DMEM load's (LB ... LWU) and MFC0's, MFC2's
  and CFC2's after 3 cycles (``lw t0``; ``sll t0`` stalls 2); a vector register written by
  a VU instruction, a vector load or MTC2 after 4 (a dependent VU instruction stalls 3).
  LTV writes, and STV reads, all eight registers of its group (DOC). The accumulator and
  the control registers have no latency (none given: HYPOTHESIS).
- **Branches** take 3 cycles with their delay slot: the instruction after the delay slot
  issues at least two cycles after it (the "bubble"), and a stall in the branch or its slot
  delays the bubble rather than absorbing it (DOC). For a branch not taken: no bubble
  (HYPOTHESIS: the DOC's examples are taken branches; ares v148's source, read for facts,
  adds the bubble only for a taken branch: another emulator's model, not a measurement).
- **A store exactly two cycles after a load** stalls; MFC0, MTC0, MFC2, MTC2, CFC2 and
  CTC2 count as both loads and stores (DOC). The stall's length is not given (rsp-python
  U3): one cycle (HYPOTHESIS; ares v148's source, read for facts, stalls one: another
  emulator's model, not a measurement).
- **Dual issue**: a scalar-unit (SU) instruction and a vector-unit (VU) instruction next to
  each other issue in the same cycle, in either order, except: a branch never pairs with
  the instruction after it (its delay slot never dual-issues); a branch target at an
  address with bit 2 set does not start a pair; a first instruction that writes a vector
  register the second reads or writes; a control register (VCO, VCC, VCE) written by the
  first and read or written by the second, a VU instruction that touches a control
  register counting as both reading and writing it (DOC). If either stalls, both wait
  (DOC): the pair issues when both are ready. The VU instructions are the computational
  ones (the COP2 rows ``vcomp``, ``vsar``, ``vlane``); the vector loads and stores, MFC2,
  MTC2, CFC2 and CTC2 run in the SU (DOC).
- **Not modelled** (rung 6's rest): the pairing bug (single-lane instructions placed
  second checked as if their lane field were a register: OBSERVED by others, unattributed),
  DMEM and IMEM access conflicts, anything a DMA does to the pipeline.

Which control registers each VU row touches (for the pairing rule only): the adds and
subtracts that read or write the carry (VADD, VSUB, VADDC, VSUBC) VCO; the compares (VLT,
VEQ, VNE, VGE) and VMRG VCO and VCC; VCL, VCH, VCR all three (the handlers' effects,
vector/arith.py and select.py). CFC2 and CTC2 name theirs in ``rd`` (0 VCO, 1 VCC, 2 VCE).
"""

from typing import NamedTuple

from rsp_python.decode import decode

#: Control-register bits for the pairing rule.
VCO, VCC, VCE = 1, 2, 4
CONTROL_TOUCH = {
    "VADD": VCO, "VSUB": VCO, "VADDC": VCO, "VSUBC": VCO,
    "VLT": VCO | VCC, "VEQ": VCO | VCC, "VNE": VCO | VCC, "VGE": VCO | VCC, "VMRG": VCO | VCC,
    "VCL": VCO | VCC | VCE, "VCH": VCO | VCC | VCE, "VCR": VCO | VCC | VCE,
}  # fmt: skip
CONTROL_BY_NUMBER = (VCO, VCC, VCE, VCE)  # CFC2/CTC2 rd & 3 (3 reads as VCE: HYPOTHESIS)

#: Latencies in cycles (DOC): a result ready to the next instruction is latency 1.
SCALAR_LATENCY, LOAD_LATENCY, VECTOR_LATENCY = 1, 3, 4

VU_KINDS = frozenset({"vcomp", "vsar", "vlane"})
BRANCH_KINDS = frozenset({"br1", "br2", "jump", "jr", "jalr"})
SCALAR_LOADS = frozenset({"LB", "LH", "LW", "LBU", "LHU", "LWU"})


class OpInfo(NamedTuple):
    """What the pipeline needs of one instruction word."""

    vu: bool  # runs in the vector unit
    gpr_use: tuple[int, ...]  # scalar registers read
    gpr_def: int  # scalar register written (0: none)
    gpr_latency: int
    vr_use: int  # vector registers read (a bit each)
    vr_def: int  # vector registers written (a bit each), ready after VECTOR_LATENCY
    ctl_use: int  # control registers read (VCO, VCC, VCE bits)
    ctl_def: int  # control registers written
    load: bool  # counts as a load for the store-after-load stall
    store: bool  # counts as a store
    branch: bool


NOTHING = OpInfo(False, (), 0, SCALAR_LATENCY, 0, 0, 0, 0, False, False, False)


def _group(v: int) -> int:
    """The eight registers of ``v``'s group (LTV, STV)."""
    return 0xFF << (v & 24)


def op_info(word: int) -> OpInfo:
    """The pipeline's view of ``word`` (an undefined word: an SU instruction that reads and
    writes nothing, HYPOTHESIS as its effect is, decisions.md P6)."""
    form = decode(word)
    if form is None:
        return NOTHING
    kind, name = form.kind, form.mnemonic
    rs, rt, rd, sa = (word >> 21) & 31, (word >> 16) & 31, (word >> 11) & 31, (word >> 6) & 31
    if kind in VU_KINDS:
        touch = CONTROL_TOUCH.get(name, 0)
        if name in ("VNOP", "VNULL"):
            use = dst = 0
        elif kind == "vsar":
            use, dst = 0, 1 << sa
        elif kind == "vlane":
            use, dst = 1 << rt, 1 << sa
        else:
            use, dst = (1 << rd) | (1 << rt), 1 << sa
        return OpInfo(True, (), 0, SCALAR_LATENCY, use, dst, touch, touch, False, False, False)
    if kind in ("shift",):
        return OpInfo(False, (rt,), rd, SCALAR_LATENCY, 0, 0, 0, 0, False, False, False)
    if kind in ("shiftv", "r3"):
        return OpInfo(False, (rs, rt), rd, SCALAR_LATENCY, 0, 0, 0, 0, False, False, False)
    if kind in ("imm_s", "imm_u"):
        return OpInfo(False, (rs,), rt, SCALAR_LATENCY, 0, 0, 0, 0, False, False, False)
    if kind == "lui":
        return OpInfo(False, (), rt, SCALAR_LATENCY, 0, 0, 0, 0, False, False, False)
    if kind == "mem":
        if name in SCALAR_LOADS:
            return OpInfo(False, (rs,), rt, LOAD_LATENCY, 0, 0, 0, 0, True, False, False)
        return OpInfo(False, (rs, rt), 0, SCALAR_LATENCY, 0, 0, 0, 0, False, True, False)
    if kind == "br2":
        return OpInfo(False, (rs, rt), 0, SCALAR_LATENCY, 0, 0, 0, 0, False, False, True)
    if kind == "br1":
        link = 31 if name.endswith("AL") else 0
        return OpInfo(False, (rs,), link, SCALAR_LATENCY, 0, 0, 0, 0, False, False, True)
    if kind == "jump":
        link = 31 if name == "JAL" else 0
        return OpInfo(False, (), link, SCALAR_LATENCY, 0, 0, 0, 0, False, False, True)
    if kind == "jr":
        return OpInfo(False, (rs,), 0, SCALAR_LATENCY, 0, 0, 0, 0, False, False, True)
    if kind == "jalr":
        return OpInfo(False, (rs,), rd, SCALAR_LATENCY, 0, 0, 0, 0, False, False, True)
    if kind == "cop0":
        if name == "MFC0":
            return OpInfo(False, (), rt, LOAD_LATENCY, 0, 0, 0, 0, True, True, False)
        return OpInfo(False, (rt,), 0, SCALAR_LATENCY, 0, 0, 0, 0, True, True, False)
    if kind == "mvec":
        if name == "MFC2":
            return OpInfo(False, (), rt, LOAD_LATENCY, 1 << rd, 0, 0, 0, True, True, False)
        return OpInfo(False, (rt,), 0, SCALAR_LATENCY, 0, 1 << rd, 0, 0, True, True, False)
    if kind == "mctl":
        ctl = CONTROL_BY_NUMBER[rd & 3]
        if name == "CFC2":
            return OpInfo(False, (), rt, LOAD_LATENCY, 0, 0, ctl, 0, True, True, False)
        return OpInfo(False, (rt,), 0, SCALAR_LATENCY, 0, 0, 0, ctl, True, True, False)
    if kind.startswith("vls"):
        loading = name.startswith("L")
        regs = _group(rt) if name in ("LTV", "STV") else 1 << rt
        if loading:
            return OpInfo(False, (rs,), 0, SCALAR_LATENCY, 0, regs, 0, 0, True, False, False)
        return OpInfo(False, (rs,), 0, SCALAR_LATENCY, regs, 0, 0, 0, False, True, False)
    return NOTHING  # BREAK


def pairs(first: OpInfo, second: OpInfo) -> bool:
    """Whether ``second`` may issue in the same cycle as ``first`` (the DOC's register
    rules; the caller checks the branch and alignment rules)."""
    return (
        first.vu != second.vu
        and not first.vr_def & (second.vr_use | second.vr_def)
        and not first.ctl_def & (second.ctl_use | second.ctl_def)
    )


__all__ = ["NOTHING", "OpInfo", "op_info", "pairs"]
