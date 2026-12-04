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
| rsp-ruination (Dillonb) | 3 | none stated: a closed box, run from `$EMU_TOOLS_GPL` only | `511b838` | a vector "torture test" |
| libdragon `tests/` (rsp, rspq) | 3 | Unlicense | `e356bf3` | RSP queue and DMA behaviour as libdragon relies on it |
| ares `ares/n64/rsp`, cen64 `rsp/` | 5 | ISC, BSD-3-Clause | as pinned | readable comparators (detectors) |
| MAME 0.285 `rsp` device | 5 | closed box | | **not usable yet**: its trace of krom's RSPCPUADD showed 20 instructions (vr4300-python mame-oracle.md trap 4) |

## Rungs (each with its exit test)

| Rung | Content | Exit test |
| --- | --- | --- |
| 0 | decode (from the wiki's opcode tables, checked against nemu64-test's assembler encodings, MIT), disassembler, handler lint | every encoding decodes as the tables say; disassembly round-trips; the lint passes and catches its seeded faults. **Passed 2026-12-04** (docs/status.md) |
| 1 | scalar unit, IMEM wrap, DMEM misalignment, BREAK | nemu64-test RSP scalar tests; krom RSPTest/CPU |
| 2 | vector moves, loads and stores (all forms) | nemu64-test `op_vector_loads`, `op_vector_stores`, `op_mfc2_mtc2`, `op_cfc2_ctc2`; krom CP2 load/store tests |
| 3 | multiplies and accumulator, clamping | the `op_vmu*`, `op_vma*`, `op_vmulq`, `op_vmacq`, `op_vrnd*`, `op_vsar` tests; the stress tests |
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
