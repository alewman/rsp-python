<!-- SPDX-License-Identifier: MIT -->
# The handler subset

The instruction handlers keep to a small, declared part of Python, so that a reader, a
cached interpreter or a code generator can read each one as data: what it reads, what it
writes, which accesses it makes and in what order. Decision 4 ([decisions.md](decisions.md))
takes this form from day one; it is sh2-python's (`docs/handler-subset.md` there, 2026-11-25,
the pilot of emulator-lineage docs/proposals/2026-11-jit.md), adapted to the RSP.
`tests/test_handler_subset.py` checks it on the syntax tree.

**At rung 5, all 140 handlers exist**: the 48 scalar ones (`scalar.py`, rung 1), the 28
COP2 moves and vector loads and stores (`vector/loadstore.py`, rung 2), the 17
multiplies, VRNDP/VRNDN and VSAR (`vector/multiply.py`, rung 3), the 41 rows of rung 4
(`vector/arith.py` 22: VADD, VSUB, VABS, VADDC, VSUBC and 17 undocumented rows;
`vector/select.py` 9: VLT, VEQ, VNE, VGE, VCL, VCH, VCR, VMRG, VMOV; `vector/logic.py` 10:
the six logic rows, the undocumented V46 and V47, VNOP, VNULL) and the six reciprocal rows
(`vector/reciprocal.py`, rung 5); the lint passes on each. The lint also runs on two
fixtures (a scalar form and a lane-loop vector form) and on 35 seeded faults, each of which
it must catch (26 until 2026-12-10, when the builtin rule added `max` and `min` as
candidates, `int` with two arguments, an integer method off the list, and `bit_length` with
an argument, on a comparison, on `True`, on a helper's name, and not called). `CURRENT_RUNG` in the test says which rows' handlers must exist (5: every
row).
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
| `vco`, `vcc` (16 bits), `vce` (8 bits: decisions.md P14) | yes | yes |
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
accesses (handoff-brief.md, "Boundary"). The vector loads and stores make one byte access
per byte (rung 2's choice, HYPOTHESIS: decisions.md P13), so the list did not grow. The
board may override these methods, and the core's instruction fetch `_fetch` (not a handler
method: `step` calls it), to see the RSP's accesses: n64-python does, for the CPU/RSP
collision rule.

## Shared helpers (the lint's `HELPERS`, rung 2)

Methods several handlers call, linted with the same rules as a handler (they may return a
value): `_vr_byte(v, b)` and `_vr_set_byte(v, b, value)`, a vector register's byte view
(byte `b` is lane `b >> 1`, its high half when `b` is even); `_vls_address(op, shift)`,
a vector load's or store's address (`GPR[base] + offset << shift`, 12 bits);
`_load_scalar(op, size, shift)` and `_store_scalar(op, size, shift)`, LBV-LDV and SBV-SDV;
`_vzero(op)` (rung 4), the rule the 19 undocumented computational rows share (ACCUM_LO =
vs + vt<e(i)>, vd = 0). Their footprints are folded into each caller's.

Pure module-level helpers (rungs 4-5): `_s16`, `_clamp16` (arith.py, select.py);
`_leading_zeros` (`32 - x.bit_length()` since 2026-12-10, before that five comparisons; Rust
`x.leading_zeros()` on a u32), `_magnitude`, `_rcp`, `_rsq`, `_sign_extend16`
(reciprocal.py). The reciprocal tables are integer tuples imported from the generated
`vector/_reciprocal_tables.py`, as `ELEMENT_LANES` is from `element.py`.

**No scratch storage** (rung 4): a handler has no temporary vector, and lane i of vd may be
a lane another lane of vt is read from (vd = vt with a broadcast). The rung-4 rows and the
single-lane rows therefore copy the eight operand lanes vt<e(i)> into ACCUM_LO first, which
each of them overwrites anyway, and compute from there (decisions.md P22: a modelling
device, consistent with the console tests, not a hardware claim). A code generator sees two
lane loops.

## Constructs

Allowed: assignment, augmented assignment, tuple unpacking, `if`/`elif`/`else`, the
conditional expression, `return` (helpers only); integer constants and the module's integer
constants and constant tables (tuples of integers, such as the broadcast table, read by
subscript only), including a table imported by name from another module of the package
when it is integer data there (rung 3: `ELEMENT_LANES` from `vector/element.py`, indexed
`ELEMENT_LANES[e][i]`, shared by the multiplies and rung 4's rows); `+ - *`, `& | ^ ~ << >>`, unary `-`, comparisons, `not and or`, `in`
against a tuple of constants; **the lane loop**, `for i in range(N)` with `N` an integer or a
module constant and no `else`, which a generator unrolls; calls of the methods above, of
shared methods listed in the lint's `HELPERS` (below), and of pure module-level helpers
that see no `self`; the builtins listed below (`range` in a lane loop only).

Not allowed: any other loop (`while`, a loop over a value), `break`, `continue`,
comprehensions, lambdas, nested functions, `try`, `with`, `raise`, `global`, `nonlocal`,
imports, `/`, `//`, `%`, `**`, floats, strings other than the docstring, lists, dicts, sets,
`None`, `is`, attribute chains (the one listed integer method aside), `getattr` and every
builtin not listed below, a host hook. So: **no dynamic dispatch, no I/O, no hidden state.**

### Builtins

Aubrey's rule (2026-12-10; emulator-lineage docs/proposals/2026-11-decisions.md, J2): a
builtin is allowed in handlers and pure helpers only if it is **pure and deterministic,
with no hidden state; integer-only; and given an exact Rust equivalent here**. A named
primitive with a one-instruction Rust form is easier for a generator to read than the hand
code it replaces (sh4-python's bit-count loop ran 28x slower on PyPy; this core's
`_leading_zeros` was five comparisons doing what `leading_zeros` does). The lint
(`BUILTINS`, `BUILTIN_ARITY`, `INT_METHODS` in tests/test_handler_subset.py) and this table
change together.

| Python | Rust equivalent | Notes |
| --- | --- | --- |
| `x.bit_length()` | `32 - x.leading_zeros()` on a u32 (`u32::BITS - x.leading_zeros()`); `64 -` on a u64; on a signed value `BITS - x.unsigned_abs().leading_zeros()` | called on an integer, no arguments; `_leading_zeros` (the reciprocal unit) |
| `int(c)` | `c as u32` / `u32::from(c)` (`c` a bool) | one argument |
| `bool(x)` | `x != 0` | one argument |
| `range(N)` | `0..N` | one argument, an integer or module constant, only as a lane loop's iterator |

Candidates, **not allowed** until a handler or helper would use one: `abs(x)` (`x.abs()` /
`unsigned_abs()`), `min(a, b)` (`a.min(b)`), `max(a, b)` (`a.max(b)`); `_clamp16` stays two
comparisons (a clamp with a mask, not a plain `min`/`max`). The lint takes
`x.bit_length()`'s receiver as an integer unless it can see otherwise: a comparison, `not`,
a boolean operation, `bool(...)`, a tuple, a non-integer constant (`True` included), `self`
or a function's name is rejected.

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
