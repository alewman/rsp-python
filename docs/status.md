<!-- SPDX-License-Identifier: MIT -->
# Status

Every rung, its command, its count, and the commit and date it was measured at.

## Summary (2026-12-04, rung 1)

| Rung | Content | State |
| --- | --- | --- |
| 0 | decode generated from the n64brew tables; disassembler; handler lint | **passed** at `b834c4a` |
| 1 | scalar unit, IMEM wrap, DMEM misalignment, BREAK | **passed** at `9794500` (core and unit tests); board judges through n64-python M2a (below) |
| 2-6 | vector moves/loads/stores; multiplies; arithmetic/select/logic; VRCP/VRSQ; pipeline | not started |

Decisions: the four Phase 0 decisions taken; chip-level choices provisional
([decisions.md](decisions.md): P1-P9 from rung 0, P4 settled and P10-P12 added at rung 1).
No remote.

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

Rung 2 (vector moves, loads and stores) with n64-python M2b: write `vector/loadstore.py` and
the COP2 moves, set `CURRENT_RUNG = 2`, and run nemu64-test `op_vector_loads`,
`op_vector_stores`, `op_mfc2_mtc2`, `op_cfc2_ctc2` (through era3-28's runner when it exists)
and krom's RSPTest/CP2 LOADSTORE on the board; settle P2 (SWV) and P3 (LRV). When
era3-28's nemu64-test runner lands, run the RSP scalar group through the board too.
