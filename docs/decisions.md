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

## Chip-level choices (provisional): P1-P9 at rung 0, P10-P12 at rung 1, P13-P14 at rung 2

| # | Choice | Evidence | Settled by |
| --- | --- | --- | --- |
| P1 | **Decode reads only the selecting bits.** A word with bits set where its table writes 0 in an operand position (``sa`` of ADDU, the low 11 bits of MFC0, bits 6-0 of MFC2) decodes to the same row. The disassembler shows such bits (`{z:0x...}`). | HYPOTHESIS (the VR4300 ignores most such fields; nothing measured for the RSP) | a test ROM that runs such words on a real unit; ares and cen64 as detectors at rung 1 |
| P2 | **SWV is SWC2 opcode 0x0A**, not 0x01 as the CPU Core table (rev 5539) lists it beside SSV's 0x01. | **Settled at rung 2** (TEST ROM): nemu64-test `op_vector_stores` runs SWV assembled as 0x0A on consoles and its expectations hold (a rotation of all 16 bytes from the address's 8-byte boundary), and SSV as 0x01; krom's RSPTest/CP2/LOADSTORE/LWV and TransposeMatrix (bass assembles SWV as 0x0A too: word `0xE8015101` in their ROMs) pass on the board pixel-identical to their hardware pictures. The table's 0x01 is a typo in the wiki (cited both ways: DOC rev 5539 says 0x01; three assemblers and two hardware-run tests say 0x0A) | settled |
| P3 | **LRV aligns with `& ~15`**, not the CPU Core pseudo-code's `& ~16`. | **Settled at rung 2** (TEST ROM): nemu64-test `op_vector_loads` LRV and LRV (start of DMEM) load the first `address & 15` bytes of the address's 16-byte line into bytes `e + 16 - (address & 15)`.. (those past 15 dropped); with `& ~16` an address inside a line (bit 4 clear) would load nothing. The page's description and lwl/lwr analogy agree with `& ~15`; its pseudo-code does not (DOC rev 5539, cited as the overruled reading) | settled |
| P4 | **LWU is a row** (MIPS III primary 0x27), and **LWV** (LWC2 0x0A) is a row, neither in the CPU Core tables. | nemu64-test assembles and runs both (`op_lwu`; `write_lwv`); MIPS III rev 4574 lists LWU | LWU **settled at rung 1**: it exists and equals LW (TEST ROM: `op_lwu`). LWV **settled at rung 2**: it decodes and changes nothing (TEST ROM: nemu64-test `op_vector_loads` LWV, "doesn't seem to exist - the register will be unchanged", 99 cases; krom RSPTest/CP2/LOADSTORE/LWV, bass's 0x0A encoding, passes on the board pixel-identical to its picture). Whether it reads DMEM is not observable without a collision: the core makes no access (HYPOTHESIS) |
| P5 | **Every COP2 vector opcode is a row**: the 25 the wiki's tables omit (VSUB, VSUBC, VMULQ, VMACQ, VRNDP, VRNDN, and 19 undocumented ones) are named as nemu64-test names them. | nemu64-test runs all 64 on hardware | rungs 3-4 |
| P6 | **Undefined words** (no row: MULT, SYSCALL, COP2 rs 8-15, LWC2 opcodes 12-31, ...) are named undefined. **Rung 1: they change nothing but the PC** (core.py). | HYPOTHESIS (no exceptions on the RSP: CPU Core, "Missing opcodes"; no program we hold runs one; ares and cen64 not consulted) | a program that runs each undefined word on a console and dumps the registers and DMEM |
| P7 | **COP0 c16-c31** (the 5-bit `rd` field) decode as MFC0/MTC0; the core passes the 5-bit number to the board. n64-python M2a chose: they alias c0-c15. | HYPOTHESIS | a program reading c16-c31 on a console |
| P8 | **The vector load/store offset scale**: the access size for LBV-LDV (1, 2, 4, 8), 16 for LQV/LRV; 8 for LPV/LUV and 16 for LHV/LFV/LWV/LTV (and the same for the stores). | **Settled at rung 2** (TEST ROM): every nemu64-test load and store test writes its offset in bytes and its assembler scales it by these numbers (`rsp_assembler.rs` `write_l*v`/`write_s*v`: `>> 0..4`); the expectations, which depend on the scaled address, hold on consoles and on this core (tests/test_loadstore.py). DOC for the first two groups (CPU Core pseudo-code `offset * access_size`, `offset * 16`) | settled |
| P10 | **BREAK's 20-bit code field is ignored.** | HYPOTHESIS (no document gives it a use on the RSP) | none needed unless a program reads it |
| P11 | **The core holds no time**: one `step` is one instruction; the board calls it once per RCP cycle while the RSP is not halted, and owns HALT, BROKE and single step. | design (decision 1's boundary); one instruction a cycle is HYPOTHESIS until rung 6 | rung 6 (`rsp_timing`) |
| P12 | **A halt keeps a pending branch** (the core's `delay_target` survives between steps); **an SP_PC write discards it**. | DOC (Interface: HALT "pauses the pipeline without flushing it"; SP_PC writes "reset the RSP CPU core pipeline") | the halt-mid-sequence bug (U5) is not modelled |
| P13 | **A vector load or store is one byte access per byte** (`_dmem_read8`/`_dmem_write8`), in the order of the bytes. | HYPOTHESIS: the pages we hold do not give DMEM's access width (a whole LQV is one instruction, so the hardware presumably reads wider than a byte), and nothing we hold observes it except a CPU collision, whose byte lanes are n64-python's choice too | a console program racing CPU accesses against vector loads; rung 6 if timing needs the width |
| P14 | **VCE holds 8 bits; CFC2 and CTC2 select by the low two bits of rd** (0 VCO, 1 VCC, 2 and 3 VCE); CFC2 sign-extends VCO and VCC from 16 bits, never VCE. | TEST ROM: nemu64-test `op_cfc2_ctc2` (CTC2 of 0x11223344 to VCE reads back 0x44; all 32 numbers for CFC2 and CTC2). The CPU Core page says three 16-bit registers and names only 0-2 (DOC, overruled on the width of VCE) | settled |
| P9 | **The handler state names** (`r`, `vr`, `acc`, `vco`, `vcc`, `vce`, `div_in`, `div_out`, `div_dp`, `pc`, `delay_target`) and **bus methods** (`_dmem_read8/16/32`, `_dmem_write8/16/32`, `_cop0_read`, `_cop0_write`, `_break`). | design, not hardware | rungs 1-5 may rename or add, updating handler-subset.md and the lint in the same commit |
