<!-- SPDX-License-Identifier: MIT -->
# Status

The first section is the latest change, of 2026-12-23, with the counts it renewed. The second
is the whole state as checked on 2026-12-22 at `3d726e5`, before that change. After them: the
summary by rung, then every rung's command, count, commit and date as measured, newest
first, kept as written.

## The sitting of 2026-12-23: the issue plan follows the words

An independent review found that `next_issue()`'s answer was kept by the PC alone: when the
host rewrote IMEM between the question and the step (a CPU store or a DMA while the RSP is
halted, or running), the new instruction was timed as the old one, while a core restored
from a snapshot, which does not hold the plan, timed it as itself. The plan now holds the
words at `pc` and `pc + 4` too and is made again when either changed (decision P34:
HYPOTHESIS for the console, whose fetch may already be latched). Results and snapshot fields
are otherwise unchanged. Counts of the day; the table below is older:

| Check | Command | Count, 2026-12-23 |
| --- | --- | --- |
| Unit tests | `.venv/bin/python -m pytest -q`, the same on PyPy | **677 passed** on each (4 new, each failing on the code before) |
| Seeded faults | `python3 scripts/seeded_faults.py --python .venv-pypy/bin/python` | **53 / 53** caught (2 new) |
| ruff; the generated tables | `ruff check .`, `ruff format --check .`; `gen_decode.py --check`, `gen_reciprocal.py --check` | clean; current |

Through the board: n64-python's status.md, the same date. **This is behaviour** (timing):
rsp-rust and rsp-rust-fast, at `3feb211`, have it to carry; n64-python pins it (`f157d60`)
since the same day. On CPython the unit tests were run once more at `b169d2c`: 677 passed with
`reference/` fetched, 668 passed and 9 skipped without; the generated tables are current there.

## The state on 2026-12-22 (`3d726e5`), before that change

The code is that of `3feb211` (2026-12-13): `git diff 3feb211 3d726e5 -- src tests validation`
shows two comments in `src/rsp_python/pipeline.py` and one in
`validation/run_rsp_ruination.py`, no behaviour.

Words used below: a **rung** is one numbered stage of the work with its own checks; a
**detector** is another program run as a closed box, whose agreement is OBSERVED and never
hardware accuracy; **classified** means a difference whose cause is written down; **seeded
faults** are one-line faults put into the code on purpose to show the checks can fail;
"through the board" means run in n64-python, the whole console, with this core as its RSP.

| Check | Command | Latest count | Recorded |
| --- | --- | --- | --- |
| Unit tests, CPython 3.14.4 | `.venv/bin/python -m pytest -q` | **673 passed** with `reference/` fetched; **664 passed, 9 skipped** without (the tests that read the wiki pages and the two assemblers' sources) | rerun 2026-12-22 at `3d726e5`, both ways |
| Unit tests, PyPy 7.3.23 | `PYPY_GC_NURSERY=1M .venv-pypy/bin/python -m pytest -q` | **673 passed** | rerun 2026-12-22 against the package at `3feb211` (n64-python's pinned install) |
| Decode table; reciprocal tables | `python3 scripts/gen_decode.py --check`; `python3 scripts/gen_reciprocal.py --check` | current (140 forms); current | rerun 2026-12-22 at `3d726e5` |
| ruff | `.venv/bin/ruff check . && .venv/bin/ruff format --check .` | clean (42 files) | rerun 2026-12-22 at `3d726e5` |
| Seeded faults | `python3 scripts/seeded_faults.py --python .venv-pypy/bin/python` | **51 / 51** caught (rungs 1-5's 43, the pipeline's 8) | `3feb211`, 2026-12-13 |
| rsp-ruination's vector model (a detector) | `EMU_TOOLS_GPL=... python3 validation/run_rsp_ruination.py` | stream **1,310,720 / 1,310,720** records equal; random states 81,920 records, 6,143 classified, **0 unexplained** | `8c574c0`, 2026-12-07; "0 unexplained, as at rung 5" at `3feb211`, 2026-12-13 |
| Through the board: krom's RSPTest | n64-python `validation/run_krom_rsp.py` | **48 / 55 PASS, 7 classified** (CP2 31 / 38) | n64-python `31fbffb` with this core at `3feb211`, 2026-12-13 |
| Through the board: nemu64-test | n64-python `validation/run_nemu64.py`, `--build timing` | every RSP group passes in the base build (1032 / 1040; the 8 failures are the CPU's); `rsp_timing` **4 / 4** | n64-python's status.md, 2026-12-18 and 2026-12-13 |
| Through the board: the 6105 IPL3's RSP poll loop | n64-python `validation/run_pif_boot.py` | 7 cycles a pass, which Ocarina of Time's boot check needs and ares v148 gives (OBSERVED) | n64-python `31fbffb`, 2026-12-13 |

**Not rerun on 2026-12-22.** The seeded faults (about an hour) and the detector (it needs the
separate GPL tools repository), on a shared machine; the board's rows are n64-python's.

**Upstream and downstream.** This is the top of its line. On 2026-12-22 n64-python
(`pyproject.toml`), rsp-rust and rsp-rust-fast (`scripts/fetch_rsppython.sh` in each) all
followed `3feb211`, and nothing was waiting to travel; the section above has what changed on
2026-12-23.

**Branches.** `main` is the line; `public-2026-12-21` is merged into it.

**Owed.** The rest of rung 6 (the pairing bug, memory-port conflicts, DMA's effect on the
pipeline: P33) and the choices only a console run would settle ("Next", at the end); a
continuous-integration workflow.

## Summary by rung

| Rung | Content | State |
| --- | --- | --- |
| 0 | decode generated from the n64brew tables; disassembler; handler lint | **passed** at `b834c4a` |
| 1 | scalar unit, IMEM wrap, DMEM misalignment, BREAK | **passed** at `9794500` (core and unit tests); board judges through n64-python M2a (below) |
| 2 | COP2 moves (MFC2, MTC2, CFC2, CTC2), every vector load and store | **passed** at `b1bde2a` (handlers, unit tests, seeded faults) and `4d69e27` (`_fetch` for the board; counts below); board judges through n64-python M2b |
| 3 | multiplies, the 48-bit accumulator, clamping, VRNDP/VRNDN, VMACQ, VSAR, the element table | **passed** at `9759b15` (handlers, unit tests, seeded faults); board judges through n64-python M2c (below) |
| 4 | adds and subtracts, compares, clips, merge, logic, VMOV, VNOP, the undocumented rows; the flags' update rules | **passed** at `8c574c0` (handlers, unit tests, seeded faults, the rsp-ruination detector); board judges through n64-python M2d |
| 5 | VRCP, VRCPL, VRCPH, VRSQ, VRSQL, VRSQH; the tables | **passed** at `8c574c0` (handlers, generated tables, unit tests, seeded faults); board judges through n64-python M2d |
| 6 | pipeline: dual issue, latencies, stalls, the pairing bug | **first part 2026-12-13**: the cycle each instruction issues at (latencies, the branch bubble, the store-after-load stall, dual issue: pipeline.py, decisions P28-P33, tests/test_pipeline.py); the pairing bug and memory conflicts not yet |

Decisions: the four Phase 0 decisions taken; chip-level choices provisional
([decisions.md](decisions.md): P1-P9 from rung 0, P4's LWU settled and P10-P12 added at
rung 1; P2, P3, P4's LWV and P8 settled and P13-P14 added at rung 2; P5 settled for
VMULQ, VMACQ, VRNDP and VRNDN and P15-P20 added at rung 3; P5 settled for VSUB, VSUBC and
the 19 undocumented rows and P21-P27 added at rungs 4-5; P28-P33 at rung 6's first part).
Remote: https://github.com/alewman/rsp-python (it had none through rung 5).

## Rung 6, first part, measured at `3feb211` (2026-12-13)

Recorded from the commit's gate (its message); the commands are those of rungs 4 and 5
below.

| Check | Result |
| --- | --- |
| pytest, CPython 3.14.4 and PyPy 7.3.23 | **673 passed** (646 of rungs 0-5, 9 for the handler subset's builtins on 2026-12-10, 18 in `tests/test_pipeline.py`); re-run 2026-12-21 on CPython without `reference/` fetched: 664 passed, 9 skipped (the tests that read the wiki pages and the detectors' sources) |
| seeded faults | **51 / 51 caught** (PyPy): rungs 1-5's 43 and 8 for the pipeline |
| rsp-ruination's model | **0 unexplained**, as at rung 5 |
| the board (n64-python, its decisions.md "The 6105 boot check") | Ocarina of Time's 6105 boot check passes with this pipeline: 7 cycles a pass of the IPL3's RSP poll loop, as ares v148 gives (OBSERVED); one instruction a cycle (P11) failed it |

Not yet: the pairing bug, DMEM/IMEM port conflicts, DMA's effect on the pipeline (P33).

## Rungs 4 and 5, measured at `8c574c0` (2026-12-07)

Commands (from the repository root):

```sh
nice .venv/bin/python -m pytest -q                                  # CPython 3.14.4
PYPY_GC_NURSERY=1M nice .venv-pypy/bin/python -m pytest -q          # PyPy 7.3.23 (3.11.15)
.venv/bin/ruff check . && .venv/bin/ruff format --check .           # ruff 0.16.8
python3 scripts/gen_reciprocal.py --check
python3 scripts/seeded_faults.py --python .venv-pypy/bin/python     # about an hour on a loaded machine
export EMU_TOOLS_GPL="<your emu-tools-gpl checkout>"
python3 validation/run_rsp_ruination.py --python .venv-pypy/bin/python   # about 40 s
# the board judges, from ../n64-python (its docs/status.md, M2d):
python3 validation/run_krom_rsp.py --python .venv-pypy/bin/python
```

| Check | Result |
| --- | --- |
| pytest, CPython 3.14.4 | **646 passed** (585 of rungs 0-3, less rung 1's "vector rows wait" test, now "every row has its handler"; + 41 in `tests/test_arith.py` + 20 in `tests/test_reciprocal.py`) |
| pytest, PyPy 7.3.23 | **646 passed** |
| ruff check, ruff format --check | clean |
| `scripts/gen_reciprocal.py --check` | current (512 + 512 entries) |
| handler lint (`CURRENT_RUNG = 5`) | **140 / 140** handlers written (93 of rungs 1-3 + 41 rung 4 + 6 rung 5), each within the subset; one shared helper added (`_vzero`); the reciprocal tables imported as integer data from `vector/_reciprocal_tables.py`; the 26 seeded lint faults still caught |
| `tests/test_arith.py` | 41 tests, nemu64-test `op_vector_arithmetic`: every one of its tests over 16 elements x 16 flag presets x (2 or 1) vs variations x 5 register arrangements, 19,456 programs, each checked on vd, VCO, VCC, VCE and the three accumulator slices; VNOP/VNULL ignoring their fields |
| `tests/test_reciprocal.py` | 20 tests, nemu64-test `op_vmov_vrcp` and `stresstests_div`: the tables generated and current, and equal to a second statement of the definitions; the 1,024 entries read back through the core; all 65,536 16-bit inputs of VRCP and VRSQ; the 32 chosen 32-bit inputs; the stress tests on 196,608 inputs per pair (every high half x 3 low halves; the console runs all 2^32); VMOV's 2,048 and each reciprocal row's 2,880 register/element programs; HighUsesOutput in the original's order; the latch's 32 combinations and its flag over all 65,536 high halves |
| seeded faults (`scripts/seeded_faults.py`) | **43 / 43 caught** (PyPy, run on `8c574c0`'s tree; the CPython run was not repeated this rung): rungs 1-3's 30; the brief's six (VADDC not setting VCO; VCL reading the other half of VCE, lane i ^ 4; VMRG selecting by VCO; VRCPH not latching; VRSQ's table index off by one; VSUT executing as VNOP) and seven more (VADD ignoring the carry in, VCH never setting VCE, VLT ignoring VCO on equal lanes, VRCP keeping the latch loaded as rsp-ruination's model does, ~x replaced by -x below -32768, VMOV ignoring the element, VNXOR leaving ACCUM_LO alone) |
| rsp-ruination's model (OBSERVED, a detector: emu-tools-gpl `rspr-model` at c766413) | stream: **1,310,720 / 1,310,720 records equal** (40 opcodes x 4 slices x 512 tests x 16 elements); random states: 81,920 records, 75,777 equal, **6,143 classified** (latch-after-use 4,074; vrcp-clears-latch 1,987; vcl-sum-0x10000 32; acc-reads-vt-after-write 13; combinations of these 37), **0 unexplained** (validation.md, rungs 4-5) |
| krom RSPTest/CP2 through n64-python (rsp-python `8c574c0`) | all 38: **31 PASS, 7 classified** (VMULQ's picture laid out apart; VINST, VINSQ, VINSN, VSUM, V30/V31 and VNULL's ACCUM_LO against krom's check data, where nemu64-test asserts the core's answer: n64-python docs/status.md, M2d); the 27 earlier krom RSP programs unchanged (27 / 27) |
| nemu64-test's rung-4 and rung-5 tests on the board | **not run**: era3-28's runner (`validation/run_nemu64.py` in n64-python) has not landed (checked 2026-12-07); their expectations are this rung's unit tests (tier 3 facts, run on the core) |

Verified versus assumed: verified are the 47 rung-4/5 rows' results, accumulator slices and
flags against nemu64-test's hardware-run expectations on the core (at the tests' data and
flag presets), the tables and the reciprocal function over every 16-bit input and a
sample of 32-bit inputs, the latch's rules, and krom's CP2 verdicts on the board.
Corroborated, not verified: the rung-4 rules at other data (rsp-ruination's model agrees on
every stream record). Assumed: that the single-lane rows leave the flags alone (P23,
OBSERVED only); the classified RESERVED rows' reading (a late accumulator write, rung 6);
div_in's value after use (unobservable); timing (rung 6).

## Rung 3, measured at `9759b15` (2026-12-04)

Commands (from the repository root):

```sh
nice .venv/bin/python -m pytest -q                                  # CPython 3.14.4
PYPY_GC_NURSERY=1M nice .venv-pypy/bin/python -m pytest -q          # PyPy 7.3.23 (3.11.15)
.venv/bin/ruff check . && .venv/bin/ruff format --check .           # ruff 0.16.8
python3 scripts/seeded_faults.py --python .venv-pypy/bin/python     # a few minutes
# the board judges, from ../n64-python (its docs/status.md, M2c):
python3 validation/run_krom_rsp.py --python .venv-pypy/bin/python
```

| Check | Result |
| --- | --- |
| pytest, CPython 3.14.4 | **585 passed** (513 of rungs 0-2 + 72 in `tests/test_multiply.py`) |
| pytest, PyPy 7.3.23 | **585 passed** |
| ruff check, ruff format --check | clean |
| handler lint (`CURRENT_RUNG = 3`) | **93 / 93** handlers written (48 scalar + 28 rung 2 + 17 rung 3), each within the subset; `ELEMENT_LANES` read from `vector/element.py` (the lint now accepts a constant table imported from a package module, if it is integer data there); the 26 seeded lint faults still caught |
| `tests/test_multiply.py` | 72 tests: nemu64-test's standard programs (39: `op_vmulf` x4, `op_vmulu` x2, `op_vmulq` x2, `op_vmudl` x3, `op_vmudm` x3, `op_vmudn` x3, `op_vmudh` x4, `op_vmacf` x3, `op_vmacu` x3, `op_vmadl` x2, `op_vmadm` x2, `op_vmadn` x4, `op_vmadh` x4; each with the three slices and the vd = vs, vd = vt repeats), the eight "accumulator itself overflowed" programs (VMACF, VMACU, VMADH, VMADL, VMADM, VMADN, VRNDP, VRNDN; up to about 533,000 instructions each), `op_vrndp`/`op_vrndn` (even vs x16, odd vs x16, overwrite-itself, negative clamp: 8 tests), `op_vmacq` (42 accumulators), `op_vsar` (e = 0..14), `stresstests.rs`'s 13 models over a sample (below), the element table against the CPU Core page and as its rule |
| seeded faults (`scripts/seeded_faults.py`) | **30 / 30 caught** (CPython and PyPy): rungs 1-2's 18; the brief's six (VMACF's rounding constant, run both ways because VMACF has none on hardware: VMACF adding 0x8000 and VMULF missing it; VMUDN's signed operand swapped; the accumulator not sign-extended to 48 bits, as VMUDN's product kept in 32 bits and as `_s48` reading unsigned; VSAR e = 9 reading ACCUM_HI; element 2 (0q) as 4 (0h), and 3 (1q) as 5 (1h); VMULU's clamp passing 0x8000) and three more (VMADH's sum not wrapped at 48 bits, VRNDP ignoring the vs flag, VMACQ's bit-21 test inverted) |
| krom RSPTest/CP2 VMULF, VMACF, VMUDL, VMUDN, VMADL, VMADN, VSAR through n64-python (rsp-python `9759b15`) | **7 / 7 PASS**, each pixel-identical to its picture (480 / 480 rows); the CP2 programs that need only rungs 2-3 are these seven and LOADSTORE's three (n64-python docs/status.md, M2c) |
| krom RSPTest/CPU, MEM/IMEM, DMAAlignment-SP, CP2/LOADSTORE through n64-python | unchanged: 14 / 14, PASS, 2 / 2, 3 / 3 (all 27: **27 / 27**, 27 / 27 verdict text, 23 pixel-identical) |
| nemu64-test's rung-3 tests on the board | **not run**: era3-28's runner (`validation/run_nemu64.py` in n64-python) has not landed (checked 2026-12-04); their expectations are this rung's unit tests (tier 3 facts, run on the core) |

The stress sample: `stresstests.rs` runs all 2^32 input pairs per instruction on a console
(1h20 each); here its models (restated, including their 48-bit storage between steps and
VMACF's and VMADH's `as i32` clamp input) run for 16 a-bases (eight consecutive lanes
each: the ends of every range and nine pseudo-random) x 12 b-bases (32 accumulating steps
each, as the original's batches) plus all 144 pairs of 12 boundary values, for VMULF,
VMULU, VMULQ, VMUDL, VMUDM, VMUDN, VMUDH, VMACF, VMACU, VMADL, VMADM, VMADN, VMADH.

Verified versus assumed: verified are the 17 instructions' results and accumulators
against nemu64-test's hardware-run expectations on the core (fixed data, every element
form they use, the 48-bit wrap at both ends, VMACQ's 42 cases, VSAR's 15 elements, and the
stress models on a sample, not on all pairs) and krom's verdicts and pictures on the board.
Assumed: VSAR e = 15 reads zero (P17: op_vsar stops at 14); that the multiplies leave VCO,
VCC and VCE alone (P20: krom's programs read them back as their check data, nothing
stronger); VMACQ near the 48-bit ends (its model says the sign cannot change); timing
(rung 6).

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

The rest of rung 6: the pairing bug, memory-port conflicts and DMA's effect on the pipeline
(P33), and the undocumented rows' accumulator write timing that krom's RESERVED pictures
suggest. (Done since this section was first written: rung 6's first part, `3feb211`,
2026-12-13; nemu64-test's runner landed in n64-python on 2026-12-07 and its RSP groups and
`rsp_timing` pass through the board, as "Current state" records.) Open choices to
settle by a console run: P23 (the single-lane rows and the flags), P17 (VSAR e = 15), P20
(the multiplies and the flags).
