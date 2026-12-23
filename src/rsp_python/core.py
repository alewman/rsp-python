# SPDX-License-Identifier: MIT
"""The class ``RSP``: the core's state, its step, and the methods through which the
handlers reach the board (docs/handler-subset.md).

The boundary (handoff-brief.md, "Boundary"; decision 1): the board owns IMEM and DMEM (it
hands the core the two 4 KiB banks), the SP and DPC registers (the core reaches them through
``cop0_read``/``cop0_write``), the HALT/BROKE state and the SP interrupt (``on_break``),
and time. The core owns the registers, the PC and the pending branch.

Time (rung 6, first part, 2026-12-13): the core keeps the pipeline's cycles, not the
board's time. ``next_issue()`` gives the cycle the instruction at ``pc`` will issue at
(``cycle`` + 1, more after a stall or a branch's bubble, ``cycle`` itself as the second of a
dual-issued pair: pipeline.py, DOC); ``step`` executes it and sets ``cycle`` to that. The
board calls ``step`` when its time reaches that cycle while the RSP is not halted
(n64-python's ``sp.py``: 3 half-PClocks an RCP cycle). The order of a step:

1. fetch the word at ``pc`` from IMEM through ``_fetch`` (12-bit PC: DOC, CPU Core "Memory
   access");
2. the pending branch target, if the previous instruction set one, is taken over, and
   ``pc`` becomes this instruction's address + 4, wrapped to 12 bits (the PC wraps from
   0xFFC to 0x000: DOC; TEST ROM: nemu64-test ``wrap_around``);
3. the row's handler runs (``self.pc`` is its address + 4 meanwhile);
4. r0 is cleared (writes to it are discarded);
5. if a branch target was pending, ``pc`` becomes it: the instruction just run was its
   delay slot. So BREAK in a taken branch's delay slot leaves the PC at the target, and
   elsewhere at its own address + 4 (TEST ROM: nemu64-test ``op_break``: 0x1C and 0x8).

An undefined word (no decode row: MULT, the 64-bit opcodes, SYSCALL, the likely branches,
...) changes nothing but the PC (HYPOTHESIS, decisions.md P6: the RSP has no Reserved
Instruction exception (DOC: CPU Core "No traps or exceptions"), and no test program we hold
runs one; settled by a program that runs each undefined word on a console and dumps the
registers). Every row has its handler since rung 5 (``_resolve`` would raise
``NotImplementedError`` for a row without one: the run stops instead of guessing).
"""

from rsp_python.decode import decode
from rsp_python.pipeline import VECTOR_LATENCY, OpInfo, op_info, pairs
from rsp_python.scalar import M32, PC_MASK, Scalar
from rsp_python.vector.arith import Arith
from rsp_python.vector.loadstore import LoadStore
from rsp_python.vector.logic import Logic
from rsp_python.vector.multiply import Multiply
from rsp_python.vector.reciprocal import Reciprocal
from rsp_python.vector.select import Select

DMEM_MASK = 0xFFF


class RSP(Scalar, LoadStore, Multiply, Arith, Select, Logic, Reciprocal):
    """The N64's RSP core. ``dmem`` and ``imem`` are the board's 4 KiB banks (bytearrays,
    big-endian words); ``cop0_read(n)`` and ``cop0_write(n, value)`` reach the board's
    register ``n`` (0-31 as the instruction gives it); ``on_break()`` is BREAK's effect on
    the board (HALT, BROKE, the interrupt if INTBREAK)."""

    def __init__(self, dmem, imem, cop0_read, cop0_write, on_break) -> None:
        self.dmem = dmem
        self.imem = imem
        self.cop0_read = cop0_read
        self.cop0_write = cop0_write
        self.on_break = on_break
        self.r = [0] * 32
        # the vector unit's state: 32 registers of eight 16-bit lanes (rung 2), the
        # accumulator (rung 3: eight lanes, each an unsigned 48-bit number read as signed;
        # vector/multiply.py), VCO and VCC (16 bits) and VCE (8 bits: TEST ROM, nemu64-test
        # op_cfc2_ctc2, CTC2 of 0x11223344 reads back 0x44), the reciprocal unit (rung 5,
        # vector/reciprocal.py: div_in the latched high half, div_dp whether it is loaded,
        # div_out the last result's high half)
        self.vr = [[0] * 8 for _ in range(32)]
        self.acc = [0] * 8
        self.vco = self.vcc = self.vce = 0
        self.div_in = self.div_out = self.div_dp = 0
        self.pc = 0
        self.delay_target = -1  # the pending branch target, -1 for none
        self.instructions = 0
        self._handlers: dict[int, object] = {}  # instruction word -> bound handler
        # the pipeline's time (rung 6, pipeline.py): the cycle the last instruction issued
        # at, the cycle each register is ready at, the last load's cycle, the earliest
        # cycle after a taken branch's bubble, whether the next instruction is the second
        # of a pair (it issues at ``cycle``) or may not start one, and the plan
        # ``next_issue`` made: (pc, the words at pc and pc + 4 it was made from, the issue
        # cycle, whether the two pair). The plan is a cache, never state: next_issue makes
        # it again when the PC or either word is no longer the one it was made from
        # (decisions.md P34), so a restored core, whose plan is None, goes on as the core
        # it was taken from.
        self.cycle = 0
        self._gpr_ready = [0] * 32
        self._vr_ready = [0] * 32
        self._load_at = -8
        self._bubble_at = 0
        self._pair_next = False
        self._no_pair = False
        self._plan: tuple[int, int, int, int, bool] | None = None
        self._infos: dict[int, OpInfo] = {}  # instruction word -> its OpInfo

    # -- the board's controls ---------------------------------------------------------------

    def set_pc(self, value: int) -> None:
        """SP_PC written: the PC takes bits 11-2, and the pipeline is discarded, so a
        pending branch is forgotten (DOC: Interface, SP_PC "Writes will also reset the RSP
        CPU core pipeline, so any pending writeback or branch are discarded")."""
        self.pc = value & PC_MASK
        self.delay_target = -1
        # ... and the pipeline's pending writebacks, bubble and pairing with it (DOC, as
        # above; that the latencies go too is HYPOTHESIS: "pending writeback" discarded)
        self._gpr_ready = [0] * 32
        self._vr_ready = [0] * 32
        self._load_at = -8
        self._bubble_at = 0
        self._pair_next = self._no_pair = False
        self._plan = None

    def step(self) -> None:
        """Execute one instruction (the module's order), at the cycle ``next_issue`` gives
        (rung 6: pipeline.py)."""
        pc = self.pc
        t = self.next_issue()  # the plan, as made for the words IMEM holds now
        pair = self._plan[4]
        op = self._fetch(pc)
        handler = self._handlers.get(op)
        if handler is None:
            handler = self._resolve(op)
        target = self.delay_target
        self.delay_target = -1
        self.pc = (pc + 4) & PC_MASK
        handler(op)
        self.r[0] = 0
        if target >= 0:
            self.pc = target
        self.instructions += 1
        # the pipeline: this instruction issued at ``t``; its results' ready cycles
        info = self._info(op)
        self.cycle = t
        self._plan = None
        if info.gpr_def:
            self._gpr_ready[info.gpr_def] = t + info.gpr_latency
        bits = info.vr_def
        if bits:
            ready = self._vr_ready
            done = t + VECTOR_LATENCY
            while bits:
                low = bits & -bits
                ready[low.bit_length() - 1] = done
                bits ^= low
        if info.load:
            self._load_at = t
        self._pair_next = pair
        if target >= 0:  # a taken branch's delay slot: the bubble; a misaligned target
            self._bubble_at = t + 2
            self._no_pair = bool(target & 4)
        else:
            self._no_pair = info.branch  # the delay slot never starts a pair

    def next_issue(self) -> int:
        """The cycle the instruction at ``pc`` will issue at (``cycle`` + 1 without stalls,
        ``cycle`` as the second of a pair): pipeline.py's rules, from the state the
        instructions before it left and the words IMEM holds at the call. Changes nothing but
        the plan ``step`` then follows. When the host rewrites IMEM between two calls (a CPU
        store or a DMA, the RSP halted or running) the answer is the new words': the
        instruction that will execute decides its own operands and pairing (decisions.md
        P34)."""
        pc = self.pc
        # the words as IMEM holds them (not through ``_fetch``: a board's override
        # there is the instruction fetch itself, with its side effects)
        word = self._peek(pc)
        after = self._peek((pc + 4) & PC_MASK)
        plan = self._plan
        if plan is not None and plan[0] == pc and plan[1] == word and plan[2] == after:
            return plan[3]
        pair = False
        if self._pair_next:
            t = self.cycle
        else:
            info = self._info(word)
            t = self._ready(info, max(self.cycle + 1, self._bubble_at))
            if not info.branch and not self._no_pair:
                second = self._info(after)
                if pairs(info, second):  # if either stalls, both wait (DOC)
                    t = self._ready(second, t)
                    pair = True
        self._plan = (pc, word, after, t, pair)
        return t

    def _ready(self, info: OpInfo, t: int) -> int:
        """The first cycle from ``t`` at which ``info``'s operands are ready, then the
        store-after-load stall (pipeline.py)."""
        ready = self._gpr_ready
        for g in info.gpr_use:
            if ready[g] > t:
                t = ready[g]
        bits = info.vr_use
        if bits:
            vready = self._vr_ready
            while bits:
                low = bits & -bits
                at = vready[low.bit_length() - 1]
                if at > t:
                    t = at
                bits ^= low
        if info.store and t == self._load_at + 2:
            t += 1  # one cycle: HYPOTHESIS (U3)
        return t

    def _peek(self, pc: int) -> int:
        imem = self.imem
        return (imem[pc] << 24) | (imem[pc + 1] << 16) | (imem[pc + 2] << 8) | imem[pc + 3]

    def _info(self, word: int) -> OpInfo:
        info = self._infos.get(word)
        if info is None:
            info = self._infos[word] = op_info(word)
        return info

    def _fetch(self, pc: int) -> int:
        """The instruction word at ``pc`` in IMEM (big-endian). A board that models the
        CPU's collisions with the RSP in IMEM overrides this, as it may the ``_dmem_*``
        methods below (n64-python's ``sp.py`` does: the boundary of handoff-brief.md, "the
        board decides collisions with the CPU")."""
        imem = self.imem
        return (imem[pc] << 24) | (imem[pc + 1] << 16) | (imem[pc + 2] << 8) | imem[pc + 3]

    def _resolve(self, op: int):
        form = decode(op)
        if form is None:
            handler = self._undefined
        else:
            handler = getattr(self, form.handler, None)
            if handler is None:
                raise NotImplementedError(
                    f"{form.mnemonic} ({form.handler}): its handler comes with rung {form.rung}"
                )
        self._handlers[op] = handler
        return handler

    def _undefined(self, op: int) -> None:
        """An undefined word: no effect (HYPOTHESIS, the module docstring)."""

    # -- the handlers' bus methods (docs/handler-subset.md) ------------------------------
    # DMEM: the low 12 bits of each byte's address, so a misaligned access wraps inside
    # DMEM (DOC: CPU Core "Memory access"; TEST ROM: nemu64-test op_lw, op_sh, op_sw).

    def _dmem_read8(self, address: int) -> int:
        return self.dmem[address & DMEM_MASK]

    def _dmem_read16(self, address: int) -> int:
        dmem = self.dmem
        return (dmem[address & DMEM_MASK] << 8) | dmem[(address + 1) & DMEM_MASK]

    def _dmem_read32(self, address: int) -> int:
        dmem = self.dmem
        return (
            (dmem[address & DMEM_MASK] << 24)
            | (dmem[(address + 1) & DMEM_MASK] << 16)
            | (dmem[(address + 2) & DMEM_MASK] << 8)
            | dmem[(address + 3) & DMEM_MASK]
        )

    def _dmem_write8(self, address: int, value: int) -> None:
        self.dmem[address & DMEM_MASK] = value & 0xFF

    def _dmem_write16(self, address: int, value: int) -> None:
        dmem = self.dmem
        dmem[address & DMEM_MASK] = (value >> 8) & 0xFF
        dmem[(address + 1) & DMEM_MASK] = value & 0xFF

    def _dmem_write32(self, address: int, value: int) -> None:
        dmem = self.dmem
        dmem[address & DMEM_MASK] = (value >> 24) & 0xFF
        dmem[(address + 1) & DMEM_MASK] = (value >> 16) & 0xFF
        dmem[(address + 2) & DMEM_MASK] = (value >> 8) & 0xFF
        dmem[(address + 3) & DMEM_MASK] = value & 0xFF

    def _cop0_read(self, number: int) -> int:
        """MFC0's access: a sync point (the board's register, at the RSP's time)."""
        return self.cop0_read(number) & M32

    def _cop0_write(self, number: int, value: int) -> None:
        """MTC0's access: a sync point."""
        self.cop0_write(number, value & M32)

    def _break(self) -> None:
        """BREAK's effect, the board's: HALT and BROKE set, the SP interrupt if INTBREAK."""
        self.on_break()


__all__ = ["RSP"]
