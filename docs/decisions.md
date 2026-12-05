<!-- SPDX-License-Identifier: MIT -->
# Decisions

The four open decisions of the Phase 0 handoff ([handoff-brief.md](handoff-brief.md), "Open
decisions for Aubrey"), recorded as taken on 2026-12-04 by the era-3 plan (work-queue
`plan-era3.md`, task era3-06), and the chip-level choices rung 0 had to make, each provisional
in the family's way (take the best-supported default, mark it, keep going; Aubrey does not
rule on chip-level questions).

## The four Phase 0 decisions (taken)

| # | Decision | Status | Where it shows |
| --- | --- | --- | --- |
| 1 | **The RSP is a core of its own**, `rsp-python`, as the CPU rule says (charter: "CPUs always get their own core"). Its board is n64-python; it is built beside n64-python's M2 as vr4300-python is beside M1. | taken | this repository; README |
| 2 | **Plain lane-by-lane Python in the specification**: the vector unit is eight explicit 16-bit lanes and eight 48-bit accumulator lanes, one handler per instruction with the lane rule in its docstring. A SIMD form (one 128-bit value per register, exact) belongs to `rsp-rust-fast` only. | taken | [handler-subset.md](handler-subset.md) (the lane loop); README |
| 3 | **Microcode HLE is a turbo concession, never in this core.** Replacing the graphics or audio microcode with native code changes results; it may exist only as a named switch in `n64-rust-turbo` (or wherever the turbo tier lives), off by default, with its record (charter, "Concessions"). This core runs the microcode the program uploads, instruction by instruction. | taken | README ("What this core is not") |
| 4 | **The restricted handler form from day one** (emulator-lineage docs/proposals/2026-11-jit.md, decision 2; sh2-python's handler subset), adapted to the RSP: the lane loop `for i in range(8)` is allowed, nothing else of loops. The lint (`tests/test_handler_subset.py`) runs from rung 0 on fixtures and seeded faults, and on every handler as it is written. | taken | [handler-subset.md](handler-subset.md) |

Decided in advance by the task brief: package `rsp_python`, class `RSP`; ares (ISC) and cen64
(BSD-3-Clause) RSP code are detectors only; the VRCP/VRSQ tables (U4) are never copied from
them (rung 5's problem).

## Chip-level choices (provisional): P1-P9 at rung 0, P10-P12 at rung 1

| # | Choice | Evidence | Settled by |
| --- | --- | --- | --- |
| P1 | **Decode reads only the selecting bits.** A word with bits set where its table writes 0 in an operand position (``sa`` of ADDU, the low 11 bits of MFC0, bits 6-0 of MFC2) decodes to the same row. The disassembler shows such bits (`{z:0x...}`). | HYPOTHESIS (the VR4300 ignores most such fields; nothing measured for the RSP) | a test ROM that runs such words on a real unit; ares and cen64 as detectors at rung 1 |
| P2 | **SWV is SWC2 opcode 0x0A**, not 0x01 as the CPU Core table (rev 5539) lists it beside SSV's 0x01. | nemu64-test and libdragon both assemble 0x0A; HYPOTHESIS for the wiki's intent | nemu64-test `op_vector_stores` (rung 2) |
| P3 | **LRV aligns with `& ~15`**, not the CPU Core pseudo-code's `& ~16`. | the page's own description and lwl/lwr analogy; HYPOTHESIS | nemu64-test `op_vector_loads` (rung 2) |
| P4 | **LWU is a row** (MIPS III primary 0x27), and **LWV** (LWC2 0x0A) is a row, neither in the CPU Core tables. | nemu64-test assembles and runs both (`op_lwu`; `write_lwv`); MIPS III rev 4574 lists LWU | LWU **settled at rung 1**: it exists and equals LW (TEST ROM: `op_lwu`, restated in tests/test_scalar.py); LWV at rung 2 |
| P5 | **Every COP2 vector opcode is a row**: the 25 the wiki's tables omit (VSUB, VSUBC, VMULQ, VMACQ, VRNDP, VRNDN, and 19 undocumented ones) are named as nemu64-test names them. | nemu64-test runs all 64 on hardware | rungs 3-4 |
| P6 | **Undefined words** (no row: MULT, SYSCALL, COP2 rs 8-15, LWC2 opcodes 12-31, ...) are named undefined. **Rung 1: they change nothing but the PC** (core.py). | HYPOTHESIS (no exceptions on the RSP: CPU Core, "Missing opcodes"; no program we hold runs one; ares and cen64 not consulted) | a program that runs each undefined word on a console and dumps the registers and DMEM |
| P7 | **COP0 c16-c31** (the 5-bit `rd` field) decode as MFC0/MTC0; the core passes the 5-bit number to the board. n64-python M2a chose: they alias c0-c15. | HYPOTHESIS | a program reading c16-c31 on a console |
| P8 | **The vector load/store offset scale** (disassembler only): the access size for LBV-LDV, 16 for LQV/LRV (CPU Core pseudo-code); 8 for LPV/LUV and 16 for LHV/LFV/LWV/LTV. | DOC (CPU Core for the first two groups; nemu64-test and libdragon's assemblers, agreeing, for the rest) | rung 2 |
| P10 | **BREAK's 20-bit code field is ignored.** | HYPOTHESIS (no document gives it a use on the RSP) | none needed unless a program reads it |
| P11 | **The core holds no time**: one `step` is one instruction; the board calls it once per RCP cycle while the RSP is not halted, and owns HALT, BROKE and single step. | design (decision 1's boundary); one instruction a cycle is HYPOTHESIS until rung 6 | rung 6 (`rsp_timing`) |
| P12 | **A halt keeps a pending branch** (the core's `delay_target` survives between steps); **an SP_PC write discards it**. | DOC (Interface: HALT "pauses the pipeline without flushing it"; SP_PC writes "reset the RSP CPU core pipeline") | the halt-mid-sequence bug (U5) is not modelled |
| P9 | **The handler state names** (`r`, `vr`, `acc`, `vco`, `vcc`, `vce`, `div_in`, `div_out`, `div_dp`, `pc`, `delay_target`) and **bus methods** (`_dmem_read8/16/32`, `_dmem_write8/16/32`, `_cop0_read`, `_cop0_write`, `_break`). | design, not hardware | rungs 1-5 may rename or add, updating handler-subset.md and the lint in the same commit |
