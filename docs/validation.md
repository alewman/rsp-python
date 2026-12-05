<!-- SPDX-License-Identifier: MIT -->
# Validation: the RSP's oracles and rungs (proposed)

No tier-1 or tier-2 source exists that we hold: no die model, and Nintendo's "RSP
Programmer's Guide" (leaked; ultra64.ca; facts only) was not fetched. The judges are tier-3
hardware-run test ROMs. Pins are in `../n64-python/scripts/pinned_repos.json`; when
this repository is built, it pins its own copies the same way.

| Oracle | Tier | Licence | Pin | Decides |
| --- | --- | --- | --- | --- |
| nemu64-test `tests/rsp` (thelemmy) | 3 | MIT | `9a8b9f7` | 243 tests in 57 modules: every scalar op (incl. `op_lwu`, `op_break`, `wrap_around`), every multiply and MAC (incl. VMULQ, VMACQ), VRNDN/VRNDP, VSAR, VMOV/VRCP, vector loads and stores, CFC2/CTC2, MFC2/MTC2, stress tests (VMULF/VMULU, division); plus `rsp_timing` (4) |
| n64-systemtest (lemmy-64) | 3 | MIT | `196f542` | the predecessor; RSP section |
| krom RSPTest (CPU, CP2, DMAAlignment-SP, MEM, XBUS) | 3 | Unlicense | `7085543` | results on screen; hardware photos beside many |
| rsp-ruination (Dillonb) | 3 | none stated: a closed box, run from `$EMU_TOOLS_GPL` only (emu-tools-gpl `tools/rsp-ruination`, era3-44; this side reads only its documented outputs) | `511b838` | a vector "torture test" |
| libdragon `tests/` (rsp, rspq) | 3 | Unlicense | `e356bf3` | RSP queue and DMA behaviour as libdragon relies on it |
| ares `ares/n64/rsp`, cen64 `rsp/` | 5 | ISC, BSD-3-Clause | as pinned | readable comparators (detectors) |
| MAME 0.285 `rsp` device | 5 | closed box | | **not usable yet**: its trace of krom's RSPCPUADD showed 20 instructions (vr4300-python mame-oracle.md trap 4) |

## Rungs (each with its exit test)

| Rung | Content | Exit test |
| --- | --- | --- |
| 0 | decode (from the wiki's opcode tables, checked against nemu64-test's assembler encodings, MIT), disassembler, handler lint | every encoding decodes as the tables say; disassembly round-trips; the lint passes and catches its seeded faults. **Passed 2026-12-04** (docs/status.md) |
| 1 | scalar unit, IMEM wrap, DMEM misalignment, BREAK | nemu64-test RSP scalar tests; krom RSPTest/CPU. **Passed 2026-12-04** (below; nemu64-test's on the core as unit tests, its board runner still to come) |
| 2 | vector moves, loads and stores (all forms) | nemu64-test `op_vector_loads`, `op_vector_stores`, `op_mfc2_mtc2`, `op_cfc2_ctc2`; krom CP2 load/store tests. **Passed 2026-12-04** (below; nemu64-test's on the core as unit tests, krom's on the board) |
| 3 | multiplies and accumulator, clamping | the `op_vmu*`, `op_vma*`, `op_vmulq`, `op_vmacq`, `op_vrnd*`, `op_vsar` tests; the stress tests; krom CP2 multiply programs. **Passed 2026-12-04** (below; nemu64-test's on the core as unit tests, the stress tests' models on a sample, krom's on the board) |
| 4 | add/sub/compare/select/logic and flags | `op_vector_arithmetic`; rsp-ruination |
| 5 | VRCP/VRSQ and their tables | `op_vmov_vrcp`, `stresstests_div` |
| 6 | pipeline: dual issue, latencies, stalls, the pairing bug | `rsp_timing`; n64-python M6 timing |

The rungs run on n64-python's M2 board (they need SP DMA, IMEM/DMEM from the CPU, the SP
interrupt), so this core is built alongside M2 as vr4300-python is alongside M1.

## Rung 0 (2026-12-04)

What "every encoding decodes as the tables say" means here, and how it is checked
(`tests/test_decode.py`, `test_tables.py`, `test_detectors.py`, `test_disasm.py`,
`test_handler_subset.py`; counts and commit in docs/status.md):

- **The tables.** `tests/opcode_rows.py` transcribes 140 rows: 48 from "MIPS III
  instructions" rev 4574 (the scalar unit, MFC0, MTC0), 66 from "Reality Signal
  Processor/CPU Core" rev 5539 (COP2 moves, vector loads and stores, the vector opcodes the
  page lists), and 26 the page lacks, named and numbered as nemu64-test's assembler does (25
  vector opcodes and LWV). `test_tables.py` reads the pinned revisions and checks every
  `MIPS3` row's pattern and every `CORE` row's number against them, that every `NEMU` row is
  really absent from the page, that the page still says what the two recorded contradictions
  say it says, and that the instructions the page calls missing have no row.
- **Every encoding.** Decode reads, for a word with primary opcode p, only the bits p's rows
  select on (the test checks this). All 2,298 classes (primary opcode x value of its group's
  selecting bits) are enumerated, each with random and all-ones fill elsewhere: each decodes
  to the row whose transcribed pattern it matches, read character by character (a reference
  independent of the generator), or to nothing; no two rows overlap (every pair checked).
- **Detectors.** Every instruction nemu64-test's assembler writes (all 140 rows; its `emux`
  hook, SPECIAL function 54, decodes as undefined) and every one of libdragon's 70 RSP
  macros decodes to the row of its name.
- **Contradictions** (handoff-brief.md) on their rows in `tests/opcode_rows.py`: SWV's
  opcode (chosen 0x0A, HYPOTHESIS; settle at rung 2 with `op_vector_stores`) and LRV's mask
  (chosen `& ~15`, HYPOTHESIS; settle at rung 2 with `op_vector_loads`). The pipeline
  contradictions (vector write latency 3 or 4, MFC0 latency 2 or 3) stay for rung 6.
- **Disassembler.** `assemble(disassemble(w)) == w` for 302 words per row (random
  operands and should-be-zero bits) and 50,000 random words; 29 lines checked by hand.
- **Handler lint.** Two clean fixtures pass; 26 seeded faults are each caught; it lints
  every written handler (none at rung 0).

Not checked at rung 0, and why: what an undefined word does (no evidence: rung 1); whether
should-be-zero bits are really ignored (HYPOTHESIS P1 in decisions.md); anything that runs.

## Rung 1 (2026-12-04)

The scalar unit (`scalar.py`, 48 handlers) and the class `RSP` (`core.py`); counts and
commits in docs/status.md. How each judge reaches the core:

- **krom's RSPTest/CPU (14 programs) and MEM/IMEM, through n64-python's board** (M2a,
  `validation/run_krom_rsp.py` there): the CPU uploads RSP code by SP DMA, starts the RSP,
  and prints the DMEM results with PASS or FAIL; the board reads the frame buffer. 14 / 14
  and IMEM pass and match their pictures' verdict text. This is the rung's judge on the
  board: real programs, real SP DMA, the RSP in the board's timeline. Its reach (the
  instructions in their RSP code): ADD, ADDU, ADDI, ADDIU, AND, ANDI, OR, ORI, XOR, XORI,
  NOR, SUB, SUBU, the six shifts, LW, SW, SH, what `la`/`li` expand to (LUI, ORI, ADDIU),
  BREAK, J, and the PC's wrap with a delay slot across it; not the branches, the links,
  the misaligned or wrapping DMEM accesses, the byte and halfword loads, COP0.
- **nemu64-test's RSP scalar tests, on the core** (`tests/test_scalar.py`): their programs
  and expected values (hardware-run by their author; MIT) restated in this repository's
  assembler syntax and run on a stand-in board (two banks, HALT/BROKE). This covers what krom
  does not: misaligned loads and stores wrapping inside DMEM, LWU, every branch with its
  delay slot and links, BREAK in a delay slot, J/JAL/JR/JALR across the end of IMEM. It is
  the same evidence (tier 3) run on the core rather than on the board: the board run waits
  for n64-python's nemu64-test runner (era3-28), which needs vr4300-python rungs 2-3.
- **Not judged by any program we hold:** what an undefined word does (P6: chosen no-op), the
  BREAK code field (P10), c16-c31 (P7, the board's choice), timing (rung 6).

What rung 1 settled: P4 and U6 (LWU exists and equals LW: nemu64-test `op_lwu`), the link
and target masking (12 bits, also from 0xFFC: `op_jal`, `op_jr_jalr`), BREAK's PC in a
delay slot (the target: `op_break`), misaligned DMEM wrapping at 0xFFF (`op_lw`, `op_sh`,
`op_sw`).

## Rung 2 (2026-12-04)

The COP2 moves and the 24 vector loads and stores (`vector/loadstore.py`, 28 handlers);
counts and commits in docs/status.md. How each judge reaches the core:

- **nemu64-test's four rung-2 files, on the core** (`tests/test_loadstore.py`, 59 tests):
  `op_vector_loads` (LBV, LSV, LLV, LDV and their overflow forms at DMEM's end, LQV, LRV,
  LPV, LUV, LHV at two bases each, LFV and its zero-extended form, LWV, LTV's 576 cases),
  `op_vector_stores` (SBV, SSV, SLV, SDV, SQV, SRV at three bases, SPV, SUV, SHV, SFV, SWV
  over 16 alignments x 16 elements each, STV's 720 cases), `op_mfc2_mtc2` (MTC2 at all 16
  elements, the spill check; MFC2 at all 16, MFC2 into r0) and `op_cfc2_ctc2` (the widths
  and sign extension, CFC2 and CTC2 at all 32 numbers). Their programs, data and
  expectations are restated in this repository's assembler syntax and run on the stand-in
  board; every program goes through the assembler, so the encodings (SWV at 0x0A, the
  offset scales) are judged with the behaviour. The same evidence (tier 3) run on the core
  rather than on the board: n64-python's nemu64-test runner (era3-28) does not exist yet.
- **krom's RSPTest/CP2/LOADSTORE, through n64-python's board** (M2b,
  `validation/run_krom_rsp.py` there): LTV (eight LTVs into one register group, eight
  STVs), LWV (eight LWVs and eight SWVs at elements 0-14) and TransposeMatrix (the
  LTV/SWV and STV/LTV transpose idioms). 3 / 3 PASS, each pixel-identical to its picture
  (480 / 480 rows). bass, krom's assembler, encodes LWV and SWV as opcode 0x0A as well
  (words `0xC8015101`, `0xE8015101` in the ROMs). TransposeMatrixVMOV waits for VMOV
  (rung 5).
- **Not judged by any program we hold:** whether LWV reads DMEM (P4: no access made); the
  width of the vector unit's DMEM accesses (P13: byte by byte); timing (rung 6).

What rung 2 settled: P2 (SWV is 0x0A), P3 (LRV's `& ~15`), P4's LWV half (no effect), P8
(the offset scales), and P14 (VCE's 8 bits, CFC2/CTC2's `n & 3`). Where the page and the
tests disagree (SWV's opcode, LRV's mask, VCE's width), the hardware-run tests win, cited
both ways in decisions.md.

## Rung 3 (2026-12-04)

The multiplies, the accumulator, the clamps, VRNDP/VRNDN, VMACQ and VSAR
(`vector/multiply.py`, 17 handlers) and the element table (`vector/element.py`, shared with
rung 4); counts and commits in docs/status.md. How each judge reaches the core:

- **nemu64-test's rung-3 files, on the core** (`tests/test_multiply.py`): the standard
  programs of `op_vmulf`, `op_vmulu`, `op_vmulq`, `op_vmudl`, `op_vmudm`, `op_vmudn`,
  `op_vmudh`, `op_vmacf`, `op_vmacu`, `op_vmadl`, `op_vmadm`, `op_vmadn`, `op_vmadh` (39
  cases over elements none, `#1`, 1q, 0h-3h and single lanes: result, the three slices
  through VSAR, and the vd = vt and vd = vs repeats); the eight "accumulator itself
  overflowed" programs (a lane driven past either end of 48 bits by loops of up to 131,075
  iterations); `op_vrndp`/`op_vrndn` (the vs field's flag over all 32 values, an element on
  its own output, the clamp of a negative accumulator); `op_vmacq` (42 accumulators);
  `op_vsar` (e = 0..14). The same evidence (tier 3) run on the core rather than on the board:
  n64-python's nemu64-test runner (era3-28) does not exist yet.
- **nemu64-test's `stresstests.rs`, its models on a sample**: on a console it runs every pair
  of 16-bit inputs per instruction against a model, so the model is the hardware's behaviour
  over all 2^32 pairs (tier 3). Here the 13 models (restated as rules) run over a fixed
  sample (16 x 8 a-lanes, 12 x 32 accumulating b-steps, and all pairs of 12 boundary values):
  a test of this core against the hardware's model, not a rerun of the hardware's exhaustive
  check.
- **krom's RSPTest/CP2 VMULF, VMACF, VMUDL, VMUDN, VMADL, VMADN, VSAR, through n64-python's
  board** (M2c, `validation/run_krom_rsp.py`): each program's RSP code is LQV, the two
  multiplies of its name (VMULF/VMULU, VMACF/VMACU, VMUDL/VMUDM, VMUDN/VMUDH, VMADL/VMADM,
  VMADN/VMADH; VSAR's is VMADN then VSAR of each slice), SQV of the results and the
  accumulator, CFC2 of VCO/VCC; the CPU prints each against its check data. 7 / 7 PASS,
  each pixel-identical to its picture (480 / 480 rows). These and LOADSTORE's three are the
  CP2 programs that need only rungs 2-3 (a scan of each `.asm`'s RSP section); the rest
  need rungs 4-5.
- **The element table**: the CPU Core page's "Broadcast modifier" table (DOC) is checked
  against `ELEMENT_LANES` when `reference/` is present, and its rule without it; the
  hardware tests use e = 0, 1, 1q, 0h, 1h, 2h, 3h, 0, 4, 5, 6, 7 (no test we hold runs 0q or
  the single lanes 1-3 on a multiply: the page alone stands for those rows).
- **Not judged by any program we hold:** VSAR e = 15 (P17); whether the multiplies touch
  VCO/VCC/VCE beyond krom reading them back unchanged (P20); VMACQ next to the 48-bit ends;
  timing (rung 6).

What rung 3 settled: P5 for VMULQ, VMACQ, VRNDP and VRNDN (they exist and do what
nemu64-test's tests say); P15 (VMACF and VMACU add no rounding constant, against the page's
"Like VMULF"); P16 (the four clamps, and VMUDL/VMUDN/VMADL/VMADN's being the low one, against
the page's "signed clamping"); P18 (the VRNDP/VRNDN vs field is a flag, bit 0); P19 (the
accumulator wraps at 48 bits and the clamps read the wrapped value).
