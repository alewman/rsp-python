<!-- SPDX-License-Identifier: MIT -->
# The handler subset

The instruction handlers keep to a small, declared part of Python, so that a reader, a
cached interpreter or a code generator can read each one as data: what it reads, what it
writes, which accesses it makes and in what order. Decision 4 ([decisions.md](decisions.md))
takes this form from day one; it is sh2-python's (`docs/handler-subset.md` there, 2026-11-25,
the pilot of emulator-lineage docs/proposals/2026-11-jit.md), adapted to the RSP.
`tests/test_handler_subset.py` checks it on the syntax tree.

**At rung 1 the 48 scalar handlers exist** (`scalar.py`) and the lint passes on each; the
vector unit's arrive with rungs 2-5. The lint also runs on two fixtures (a scalar form and a
lane-loop vector form) and on 26 seeded faults, each of which it must catch.
`CURRENT_RUNG` in the test says which rows' handlers must exist (1: all 48 scalar rows).
`python tests/test_handler_subset.py` prints each handler's footprint.

## What a handler is

- **One per decode row.** `_decode.py` names each row's handler (`_op_` + the mnemonic in
  lower case: `_op_addu`, `_op_vmulf`) and the module it lives in (`scalar.py`;
  `vector/multiply.py`, `arith.py`, `select.py`, `logic.py`, `reciprocal.py`,
  `loadstore.py`), from the handoff's proposed names. An `_op_` method anywhere else, or
  without a row, fails the lint.
- **Signature `(self, op)`, no return value.** `op` is the 32-bit word; the handler takes its
  fields with shifts and masks (decode.py's table of field positions).
- **The lane rule in the docstring.** A vector handler's docstring says, per lane, what it
  computes (decision 2).

## The state a handler may touch (names provisional: decisions.md P9)

| State | Read | Written |
| --- | --- | --- |
| `r[0..31]` (32-bit scalar registers) | yes | by subscript only, never rebound |
| `vr[0..31][0..7]` (16-bit lanes) | yes | lane by lane only (`vr[v][i] = ...`, or through `vd = self.vr[d]`), never a whole register |
| `acc[0..7]` (48-bit lanes) | yes | by subscript only |
| `vco`, `vcc`, `vce` (16 bits) | yes | yes |
| `div_in`, `div_out`, `div_dp` (the reciprocal unit, rung 5) | yes | yes |
| `pc` (the handler's own address + 4) | yes | no |
| `delay_target` | no | only the branches and jumps |

`r`, `vr` and `acc` may be bound to locals (`r = self.r`) and indexed through them; so may
one vector register (`vd = self.vr[d]`). Nothing else of the chip or the board is visible:
no memory object, no clock, no host hook, no pipeline state.

## Accesses: only the named methods

| Method | What | Who |
| --- | --- | --- |
| `_dmem_read8`, `_dmem_read16`, `_dmem_read32` | a DMEM read (low 12 bits of the address; misaligned allowed: CPU Core, "Memory access") | loads, vector loads |
| `_dmem_write8`, `_dmem_write16`, `_dmem_write32` | a DMEM write | stores, vector stores |
| `_cop0_read`, `_cop0_write` | the board's c0-c15 (SP and DPC registers): a **sync point** | MFC0, MTC0 only |
| `_break` | BREAK: the board sets HALT and BROKE (and the interrupt if INTBREAK) | BREAK only |

Each DMEM access is one the board may need to order against the XBUS and the CPU's DMEM
accesses (handoff-brief.md, "Boundary"). Whether the vector loads and stores make byte
accesses or wider ones is rung 2's decision; the list grows there if needed.

## Constructs

Allowed: assignment, augmented assignment, tuple unpacking, `if`/`elif`/`else`, the
conditional expression, `return` (helpers only); integer constants and the module's integer
constants and constant tables (tuples of integers, such as the broadcast table, read by
subscript only); `+ - *`, `& | ^ ~ << >>`, unary `-`, comparisons, `not and or`, `in`
against a tuple of constants; **the lane loop**, `for i in range(N)` with `N` an integer or a
module constant and no `else`, which a generator unrolls; calls of the methods above, of
shared methods listed in the lint's `HELPERS` (none yet), and of pure module-level helpers
that see no `self`; the builtins `int`, `bool` and `range` (in a lane loop only).

Not allowed: any other loop (`while`, a loop over a value), `break`, `continue`,
comprehensions, lambdas, nested functions, `try`, `with`, `raise`, `global`, `nonlocal`,
imports, `/`, `//`, `%`, `**`, floats, strings other than the docstring, lists, dicts, sets,
`None`, `is`, attribute chains, `getattr` and other builtins, a host hook. So: **no dynamic
dispatch, no I/O, no hidden state.**

## Effects owned by their rows

The lint checks, after folding in every helper a handler reaches: only the branches and
jumps write `delay_target`; only BREAK calls `_break`; only MFC0 calls `_cop0_read` and only
MTC0 `_cop0_write`. A block of handlers without these is a pure register and DMEM transform:
the points where another domain can see the RSP are its COP0 accesses, BREAK, and the DMEM
accesses the board orders against the XBUS.

## Timing

Handlers hold no timing. The RSP's pipeline (dual issue, latencies, stalls: rung 6) will be
data keyed by row, as sh2-python's pipeline classes are; when it lands, the lint gains the
check that links a handler's accesses to its row's timing.
