<!-- SPDX-License-Identifier: MIT -->
# Status

Every rung, its command, its count, and the commit and date it was measured at.

## Summary (2026-12-04, rung 2)

| Rung | Content | State |
| --- | --- | --- |
| 0 | decode generated from the n64brew tables; disassembler; handler lint | **passed** at `b834c4a` |
| 1 | scalar unit, IMEM wrap, DMEM misalignment, BREAK | **passed** at `9794500` (core and unit tests); board judges through n64-python M2a (below) |
| 2 | COP2 moves (MFC2, MTC2, CFC2, CTC2), every vector load and store | **passed** at `b1bde2a` (handlers, unit tests, seeded faults) and `4d69e27` (`_fetch` for the board; counts below); board judges through n64-python M2b |
| 3-6 | multiplies; arithmetic/select/logic; VRCP/VRSQ; pipeline | not started |

Decisions: the four Phase 0 decisions taken; chip-level choices provisional
([decisions.md](decisions.md): P1-P9 from rung 0, P4's LWU settled and P10-P12 added at
rung 1; P2, P3, P4's LWV and P8 settled and P13-P14 added at rung 2). No remote.

## Rung 2, measured at `4d69e27` (2026-12-04)

Commands (from the repository root):

```sh
nice .venv/bin/python -m pytest -q                                  # CPython 3.14.4
PYPY_GC_NURSERY=1M nice .venv-pypy/bin/python -m pytest -q          # PyPy 7.3.23 (3.11.15)
.venv/bin/ruff check . && .venv/bin/ruff format --check .           # ruff 0.16.8
python3 scripts/seeded_faults.py --python .venv-pypy/bin/python     # about 1.5 min
# the board judges, from ../n64-python (its docs/status.md, M2b):
python3 validation/run_krom_rsp.py --python .venv-pypy/bin/python
```

| Check | Result |
| --- | --- |
| pytest, CPython 3.14.4 | **513 passed** (454 of rungs 0-1 + 59 in `tests/test_loadstore.py`) |
| pytest, PyPy 7.3.23 | **513 passed** |
| ruff check, ruff format --check | clean |
| handler lint (`CURRENT_RUNG = 2`) | **76 / 76** handlers written (48 scalar + 28 rung 2), each within the subset with its five shared helpers; the 26 seeded lint faults still caught |
| `tests/test_loadstore.py` | 59 tests: nemu64-test's `op_vector_loads` (LBV, LSV, LLV, LDV and the three overflow forms, LQV and LQV at DMEM's end, LRV and LRV at DMEM's start, LPV/LUV/LHV at two bases, LFV and LFV zero-extended, LWV, LTV's 576 cases), `op_vector_stores` (SBV, SSV, SLV, SDV, SQV, SRV at three bases, SPV, SUV, SHV, SFV, SWV, each over 16 alignments x 16 elements; STV's 720 cases), `op_mfc2_mtc2` (MTC2, MFC2), `op_cfc2_ctc2` (CTC2CFC2, both weird-index tests) restated; SWC2 0x01 is SSV and 0x0A SWV; the vector state's names; the board's `_fetch`/`_dmem_*` hooks |
| seeded faults (`scripts/seeded_faults.py`) | **18 / 18 caught**: rung 1's 10, the brief's six (LQV crossing its 16-byte line, LRV with `& ~16`, SWV decoded at 0x01, LTV writing the wrong register of the group, CFC2 not sign-extending VCO, the element field ignored on a store) and two more (MTC2 wrapping at e = 15, a vector load clamping at DMEM's end) |
| krom RSPTest/CP2/LOADSTORE through n64-python (LTV, LWV, TransposeMatrix) | **3 / 3 PASS**, each pixel-identical to its picture (n64-python docs/status.md, M2b, at `2ea6983`); TransposeMatrixVMOV waits for VMOV (rung 5) |
| krom RSPTest/CPU and MEM/IMEM through n64-python | unchanged: 14 / 14 and PASS |
| nemu64-test's rung-2 tests on the board | **not run**: era3-28's runner (`validation/run_nemu64.py` in n64-python) has not landed; their expectations are this rung's unit tests instead (tier 3 facts, run on the core) |

Verified versus assumed: verified are every vector load, store and move against
nemu64-test's hardware-run expectations (on the core) and krom's LOADSTORE verdicts and
pictures (on the board). Assumed: that each vector access is byte by byte (P13: only a CPU
collision could tell, and n64-python's collision lanes are HYPOTHESIS too); that LWV makes
no DMEM access; the scalar unit's assumptions of rung 1.

## Rung 1, measured at `9794500` (2026-12-04)

Commands (from the repository root):

```sh
nice .venv/bin/python -m pytest -q                                  # CPython 3.14.4
PYPY_GC_NURSERY=1M nice .venv-pypy/bin/python -m pytest -q          # PyPy 7.3.23 (3.11.15)
.venv/bin/ruff check . && .venv/bin/ruff format --check .           # ruff 0.16.8
python3 scripts/seeded_faults.py --python .venv/bin/python          # about 1 min
# the board judges, from ../n64-python (its docs/status.md, M2a):
python3 validation/run_krom_rsp.py --python .venv-pypy/bin/python
```

| Check | Result |
| --- | --- |
| pytest, CPython 3.14.4 | **454 passed** (370 of rung 0 + 84 in `tests/test_scalar.py`) |
| pytest, PyPy 7.3.23 | **454 passed** |
| handler lint (`CURRENT_RUNG = 1`) | **48 / 48** scalar handlers written, each within the subset; the 26 seeded lint faults still caught |
| `tests/test_scalar.py` | 84 tests: nemu64-test's RSP scalar expectations restated (wrap_around, op_break x3, PCRegMasking, op_lw/lwu/lh/lb, op_sw x2, op_sh x2, op_sb, op_j, op_jal, op_jr_jalr x6, op_branches x27 cases, op_addi, the shifts' overwrite case), 24 missing MIPS instructions undefined and inert, the vector rows refusing to run, COP0 numbering, the RSP halting itself |
| seeded faults (`scripts/seeded_faults.py`) | **10 / 10 caught**: the brief's four (PC not wrapping at 4 KiB; a misaligned DMEM word load clamping instead of wrapping; BREAK not reaching the board; DADDU decoded as ADDU) and six more (JAL's link not wrapping, SRA logical, r0 kept, BGEZAL linking before reading rs, SP_PC keeping a pending branch, ADDI trapping) |
| krom RSPTest/CPU through n64-python (14 programs) | **14 / 14 PASS**, 14 / 14 match their picture's verdict text (n64-python docs/status.md, M2a) |
| krom RSPTest/MEM/IMEM through n64-python | **PASS**: the PC wraps from 0xFFC to 0x000, a delay slot across the wrap; pixel-identical to its picture |
| nemu64-test's RSP scalar tests on the board | **not run**: no runner yet (era3-28 builds `validation/run_nemu64.py` in n64-python, and the libdragon IPL3 needs vr4300-python rung 3). Their expectations are this rung's unit tests instead (tier 3 facts, run here on the core, not on the board) |

Verified versus assumed: verified are the scalar results against nemu64-test's hardware-run
expectations (on the core) and krom's on-screen verdicts (on the board). Assumed: what an
undefined word does (P6, now a no-op), whether c16-c31 alias c0-c15 (P7, the board's
choice), one instruction per RCP cycle (rung 6), the BREAK code field's irrelevance.

## Rung 0, measured at `b834c4a` (2026-12-04)

Commands (from the repository root, after `python -I scripts/fetch_references.py`):

```sh
nice .venv/bin/python -m pytest -q                                  # CPython 3.14.4
PYPY_GC_NURSERY=1M nice .venv-pypy/bin/python -m pytest -q          # PyPy 7.3.23 (3.11.15)
.venv/bin/ruff check . && .venv/bin/ruff format --check .           # ruff 0.16.8
python scripts/gen_decode.py --check
```

| Check | Result |
| --- | --- |
| pytest, CPython 3.14.4 | **370 passed** |
| pytest, PyPy 7.3.23 | **370 passed** |
| pytest without `reference/` (fresh worktree) | 362 passed, 8 skipped (the wiki and detector tests) |
| ruff check, ruff format --check | clean |
| `_decode.py` against the transcription | current, 140 forms |
| decode rows | 140: 48 from "MIPS III instructions" rev 4574, 66 from "RSP/CPU Core" rev 5539, 26 from nemu64-test's assembler |
| every encoding (by class) | 2,298 classes (primary opcode x its group's selecting bits), 1,352 defined, each as the transcribed pattern says; 0 overlapping pairs of rows |
| rows against the pinned wiki pages | 48/48 `MIPS3` patterns, 65/65 `CORE` numbers (SWV the recorded contradiction), 26/26 `NEMU` rows absent from the page, 23 "missing" instructions without a row |
| nemu64-test encodings (9a8b9f7) | 140/140 instructions decode to their names; `emux` (SPECIAL 54) undefined, as it should be |
| libdragon encodings (e356bf3) | 70/70 macros decode to their names |
| disassembler round trip | 302 words per row (42,280) + 50,000 random words; 29 hand-checked lines; 10 malformed lines rejected |
| handler lint | 2 clean fixtures pass; **26/26 seeded faults caught**; 3 owner checks pass; 0 handlers written (none due at rung 0) |

Verified versus assumed: the decode table is verified against the documents and two
assemblers, not against hardware decode (no evidence of that kind exists for us). The
choices in decisions.md P1-P9 are assumed.

## Next

Rung 3 (multiplies and the accumulator, clamping) with n64-python M2c: write
`vector/multiply.py` (VMULF, VMULU, VMULQ, VMUDL/M/N/H and the accumulating forms, VMACQ,
VRNDN/VRNDP, VSAR), set `CURRENT_RUNG = 3`, restate nemu64-test's `op_vmu*`, `op_vma*`,
`op_vmulq`, `op_vmacq`, `op_vrnd*`, `op_vsar` and the multiply stress tests as unit tests,
and run krom's RSPTest/CP2 multiply programs on the board. When era3-28's nemu64-test runner
lands, run the RSP scalar group and the rung-2 groups through the board too.
