<!-- SPDX-License-Identifier: MIT -->
# Status

Every rung, its command, its count, and the commit and date it was measured at.

## Summary (2026-12-04)

| Rung | Content | State |
| --- | --- | --- |
| 0 | decode generated from the n64brew tables; disassembler; handler lint | **passed** at `b834c4a` |
| 1 | scalar unit, IMEM wrap, DMEM misalignment, BREAK | not started (needs n64-python M2's SP interface) |
| 2-6 | vector moves/loads/stores; multiplies; arithmetic/select/logic; VRCP/VRSQ; pipeline | not started |

Decisions: the four Phase 0 decisions taken, nine chip-level choices provisional
([decisions.md](decisions.md)). No remote.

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

Rung 1 (the scalar unit) with n64-python M2: write `scalar.py` and the class `RSP`, set
`CURRENT_RUNG = 1` in `tests/test_handler_subset.py` (the lint then requires all 48 scalar
handlers), and run nemu64-test's scalar tests and krom's RSPTest/CPU on the board.
