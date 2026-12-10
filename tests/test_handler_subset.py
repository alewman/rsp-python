# SPDX-License-Identifier: MIT
"""The handler subset (docs/handler-subset.md, decision 4), checked on the syntax tree.

The form is sh2-python's (``tests/test_handler_subset.py``, MIT, same family), adapted to
the RSP: 32-bit scalar registers, a vector unit of eight 16-bit lanes with 48-bit
accumulator lanes, and one construct sh2-python does not allow, the lane loop
``for i in range(8)`` (a loop over a constant range, which a generator unrolls).

Every instruction handler (each decode row's ``_op_*`` method, in the module the row
names) and every helper it reaches is parsed with :mod:`ast`, never run, and rejected if
it steps outside the subset: a construct not on the list, a name that is not a parameter,
a local, a module constant or a pure helper, an attribute of ``self`` that is not named
state or a named method, a call that is not a bus method, the BREAK primitive or a listed
helper. Then the effects each handler may have are checked against its row (only the
branches and jumps write ``delay_target``, only BREAK calls ``_break``, only MFC0/MTC0
reach COP0).

**Rung 0 has no handlers**: the scalar unit's arrive with rung 1. So the lint runs today
on the fixtures below (a clean scalar handler, a clean lane-loop vector handler) and on
its seeded faults, each of which it must catch; ``test_written_handlers_keep_to_the_subset``
lints every handler that exists, and ``test_handlers_due_by_this_rung_exist`` names the
ones each rung must add (``CURRENT_RUNG``).

``python tests/test_handler_subset.py`` prints every written handler's footprint.
"""

import ast
import sys
from pathlib import Path

import pytest

from rsp_python._decode import FORMS

SRC = Path(__file__).resolve().parents[1] / "src" / "rsp_python"

#: The rung this repository has reached: every row whose handler is due by it must exist.
CURRENT_RUNG = 5

#: Architectural state a handler may read (start-here.md; names provisional, rung 1-5).
#: ``r``: 32 scalar registers; ``vr``: 32 vector registers of 8 lanes; ``acc``: 8 lanes
#: of 48 bits; ``vco``, ``vcc``, ``vce``: the 16-bit control registers; ``div_in``,
#: ``div_out``, ``div_dp``: the reciprocal unit's state (rung 5); ``pc``: the handler's
#: own address + 4.
READABLE = frozenset({"r", "vr", "acc", "vco", "vcc", "vce", "div_in", "div_out", "div_dp",
                      "pc"})  # fmt: skip
#: ... and write. The indexed ones only through a subscript, never rebound.
WRITABLE = frozenset({"r", "vr", "acc", "vco", "vcc", "vce", "div_in", "div_out", "div_dp",
                      "delay_target"})  # fmt: skip
INDEXED = frozenset({"r", "vr", "acc"})
#: The bus methods (DMEM through the board's memory object; COP0 through its callable).
BUS = frozenset({"_dmem_read8", "_dmem_read16", "_dmem_read32", "_dmem_write8",
                 "_dmem_write16", "_dmem_write32", "_cop0_read", "_cop0_write"})  # fmt: skip
#: BREAK's primitive: the board sets HALT and BROKE (handoff-brief.md, "Boundary").
CONTROL = frozenset({"_break"})
#: Methods the handlers share, linted with the same rules (rung 2: the vector register's
#: byte view, the vector load/store address, the scalar-sized vector loads and stores;
#: rung 4: the undocumented computational rows' common rule).
HELPERS = frozenset({"_vr_byte", "_vr_set_byte", "_vls_address", "_load_scalar",
                     "_store_scalar", "_vzero"})  # fmt: skip
#: Builtins a handler or helper may name: each pure and deterministic, with no hidden
#: state, integer-only, and given an exact Rust equivalent in docs/handler-subset.md
#: ("Builtins"; Aubrey 2026-12-10), each with its argument count. ``range`` only as a lane
#: loop's iterator (``for i in 0..N``).
BUILTINS = frozenset({"int", "bool", "range"})
BUILTIN_ARITY = {"int": 1, "bool": 1, "range": 1}
#: Integer methods, called on an integer with no arguments: ``x.bit_length()`` is Rust's
#: ``32 - x.leading_zeros()`` on a u32 (``64 -`` on a u64). Same rule as BUILTINS.
INT_METHODS = frozenset({"bit_length"})


def _not_an_integer(node: ast.expr, functions: dict) -> bool:
    """Whether the lint can see that ``node`` is not an integer (a bool, a tuple, a string,
    a function); a name or an arithmetic expression it takes as one."""
    if isinstance(node, ast.Constant):
        return type(node.value) is not int
    if isinstance(node, ast.Tuple | ast.Compare | ast.BoolOp):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id == "bool"
    if isinstance(node, ast.Name):
        return node.id in functions or node.id in BUILTINS or node.id == "self"
    return False


BRANCHES = {"J", "JAL", "JR", "JALR", "BEQ", "BNE", "BLEZ", "BGTZ", "BLTZ", "BGEZ", "BLTZAL",
            "BGEZAL"}  # fmt: skip
EFFECT_OWNERS = {
    "delay_target": {"_op_" + m.lower() for m in BRANCHES},
    "_break": {"_op_break"},
    "_cop0_read": {"_op_mfc0"},
    "_cop0_write": {"_op_mtc0"},
}

ALLOWED_NODES = (
    ast.FunctionDef, ast.arguments, ast.arg, ast.Expr, ast.Assign, ast.AugAssign, ast.If,
    ast.For, ast.Return, ast.Name, ast.Attribute, ast.Subscript, ast.Constant, ast.Tuple,
    ast.Call, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Load,
    ast.Store,
    ast.Add, ast.Sub, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift, ast.RShift,
    ast.USub, ast.Invert, ast.Not, ast.And, ast.Or,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In,
)  # fmt: skip


def _is_int_data(node: ast.expr) -> bool:
    """An integer expression, or a tuple (of tuples) of them: a constant table."""
    return all(
        isinstance(n, ast.BinOp | ast.UnaryOp | ast.Tuple | ast.Load | ast.operator | ast.unaryop)
        or (isinstance(n, ast.Constant) and type(n.value) is int)
        for n in ast.walk(node)
    )


class Module:
    """One source file: its integer constants and tables, pure helpers and methods."""

    def __init__(self, path: Path, tree: ast.Module) -> None:
        self.path = path
        self.constants: set[str] = set()
        self.functions: dict[str, ast.FunctionDef] = {}
        self.methods: dict[str, ast.FunctionDef] = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("rsp_python."):
                # A constant table shared between modules (rung 3: vector/element.py's
                # ELEMENT_LANES): a constant here only if it is integer data there.
                source = SRC.joinpath(*node.module.split(".")[1:]).with_suffix(".py")
                shared = Module(source, ast.parse(source.read_text(), filename=str(source)))
                for alias in node.names:
                    if alias.asname is None and alias.name in shared.constants:
                        self.constants.add(alias.name)
            elif isinstance(node, ast.Assign) and _is_int_data(node.value):
                for target in node.targets:
                    self.constants.update(t.id for t in ast.walk(target) if isinstance(t, ast.Name))
            elif isinstance(node, ast.FunctionDef):
                self.functions[node.name] = node
            elif isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef):
                        self.methods[item.name] = item


#: The modules the decode table names (scalar.py, vector/*.py), those that exist.
MODULE_PATHS = sorted({form.module for form in FORMS})
MODULE_FILES = {
    name: Module(SRC / name, ast.parse((SRC / name).read_text(), filename=name))
    for name in MODULE_PATHS
    if (SRC / name).exists()
}


class Footprint:
    def __init__(self) -> None:
        self.reads: set[str] = set()
        self.writes: set[str] = set()
        self.calls: set[str] = set()


def _state_of(node: ast.expr, aliases: dict[str, str]) -> str | None:
    """The indexed state an expression names: ``self.vr``, an alias, ``self.vr[d]``."""
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and node.attr in INDEXED
    ):
        return node.attr
    if isinstance(node, ast.Name):
        return aliases.get(node.id)
    if isinstance(node, ast.Subscript) and _state_of(node.value, aliases) == "vr":
        return "vr[]"  # one vector register: its lanes are indexed in turn
    return None


def check_function(
    fn: ast.FunctionDef, module: Module, *, method: bool, handler: bool
) -> tuple[list[str], Footprint]:
    """The subset's violations in one function, and what it touches."""
    where = f"{module.path.name}:{fn.name}"
    errors: list[str] = []
    fp = Footprint()

    def bad(node: ast.AST, why: str) -> None:
        errors.append(f"{where} line {getattr(node, 'lineno', fn.lineno)}: {why}")

    args = fn.args
    params = [a.arg for a in args.args]
    if args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs or args.defaults:
        bad(fn, "only plain positional parameters, no defaults")
    if fn.decorator_list:
        bad(fn, "no decorators")
    if method and (not params or params[0] != "self"):
        bad(fn, "a method's first parameter is self")
    if handler and params != ["self", "op"]:
        bad(fn, f"a handler takes (self, op), not {params}")

    local = set(params)
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            local.add(node.id)
    aliases: dict[str, str] = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            state = _state_of(node.value, aliases)
            if isinstance(target, ast.Name) and state:
                aliases[target.id] = state

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(fn):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    body = fn.body
    docstring = (
        body[0].value
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
        else None
    )
    annotations = {
        id(n)
        for a in [fn.returns, *(arg.annotation for arg in args.args)]
        if a is not None
        for n in ast.walk(a)
    }

    for node in ast.walk(fn):
        if id(node) in annotations:
            continue
        if node is not fn and isinstance(node, ast.FunctionDef):
            bad(node, "no nested functions")
            continue
        if not isinstance(node, ALLOWED_NODES):
            bad(node, f"{type(node).__name__} is outside the subset")
            continue
        if isinstance(node, ast.For):
            # The lane loop: ``for i in range(N)``, N an integer or a module constant.
            it = node.iter
            ok = (
                isinstance(node.target, ast.Name)
                and not node.orelse
                and isinstance(it, ast.Call)
                and isinstance(it.func, ast.Name)
                and it.func.id == "range"
                and len(it.args) == 1
                and not it.keywords
                and (
                    (isinstance(it.args[0], ast.Constant) and type(it.args[0].value) is int)
                    or (isinstance(it.args[0], ast.Name) and it.args[0].id in module.constants)
                )
            )
            if not ok:
                bad(node, "loops only as 'for name in range(constant)'")
        elif isinstance(node, ast.Constant):
            if node is docstring:
                continue
            if type(node.value) not in (int, bool):
                bad(node, f"constant {node.value!r}: only integers")
        elif isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators, strict=True):
                if isinstance(op, ast.In) and not (
                    isinstance(right, ast.Tuple)
                    and all(isinstance(e, ast.Constant) for e in right.elts)
                ):
                    bad(node, "'in' only against a tuple of constants")
        elif isinstance(node, ast.Return):
            if handler and node.value is not None:
                bad(node, "a handler returns nothing")
        elif isinstance(node, ast.Name):
            name = node.id
            if name == "self":
                parent = parents.get(node)
                if not method:
                    bad(node, "a pure helper does not see self")
                elif not (isinstance(parent, ast.Attribute) and parent.value is node):
                    bad(node, "self only as self.<name>")
            elif isinstance(node.ctx, ast.Load) and not (
                name in local
                or name in module.constants
                or name in module.functions
                or name in BUILTINS
            ):
                bad(node, f"name {name!r} is not a parameter, local, constant or helper")
            elif isinstance(node.ctx, ast.Store) and name in module.constants:
                bad(node, f"assigns the module constant {name}")
        elif isinstance(node, ast.Attribute):
            base = node.value
            attr = node.attr
            parent = parents.get(node)
            if attr in INT_METHODS and not (isinstance(base, ast.Name) and base.id == "self"):
                if not (isinstance(parent, ast.Call) and parent.func is node):
                    bad(node, f"{attr} only called")
                elif parent.args or parent.keywords:
                    bad(node, f".{attr}() takes no arguments")
                if _not_an_integer(base, module.functions):
                    bad(node, f".{attr}() on a value that is not an integer")
                continue
            if not (isinstance(base, ast.Name) and base.id == "self"):
                bad(node, f"attribute .{node.attr} of something other than self")
                continue
            if isinstance(parent, ast.Call) and parent.func is node:
                if attr in BUS or attr in CONTROL or attr in HELPERS:
                    fp.calls.add(attr)
                else:
                    bad(node, f"self.{attr}() is not a bus method, _break or a helper")
            elif isinstance(node.ctx, ast.Store):
                if attr not in WRITABLE or attr in INDEXED:
                    bad(node, f"self.{attr} may not be assigned")
                fp.writes.add(attr)
            elif attr in READABLE:
                fp.reads.add(attr)
                if isinstance(parent, ast.AugAssign) and parent.target is node:
                    fp.writes.add(attr)
            elif attr in WRITABLE:
                if not isinstance(parent, ast.AugAssign):
                    bad(node, f"self.{attr} is write-only")
                fp.writes.add(attr)
            else:
                bad(node, f"self.{attr} is not named state")
        elif isinstance(node, ast.Subscript):
            state = _state_of(node.value, aliases)
            constant = isinstance(node.value, ast.Name) and node.value.id in module.constants
            constant = constant or (
                isinstance(node.value, ast.Subscript)
                and isinstance(node.value.value, ast.Name)
                and node.value.value.id in module.constants
            )
            if state is None and not constant:
                bad(node, "only r, vr, acc and constant tables are indexed")
            elif constant and isinstance(node.ctx, ast.Store):
                bad(node, "a constant table is read-only")
            elif state is not None:
                root = "vr" if state == "vr[]" else state
                fp.reads.add(root)
                if isinstance(node.ctx, ast.Store):
                    if state == "vr":
                        bad(node, "a vector register is written lane by lane: vr[v][lane]")
                    fp.writes.add(root)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id not in module.functions and func.id not in BUILTINS:
                    bad(node, f"call of {func.id!r}: not a pure helper of this module")
                elif func.id == "range" and not isinstance(parents.get(node), ast.For):
                    bad(node, "range() only as a lane loop's iterator")
                elif func.id in module.functions:
                    fp.calls.add(func.id)
                elif len(node.args) != BUILTIN_ARITY[func.id] or node.keywords:
                    bad(node, f"{func.id} takes exactly {BUILTIN_ARITY[func.id]} argument(s)")
            elif not isinstance(func, ast.Attribute):
                bad(node, "calls only by name")
    return errors, fp


def _find(name: str) -> tuple[Module, ast.FunctionDef]:
    for module in MODULE_FILES.values():
        if name in module.methods:
            return module, module.methods[name]
    raise KeyError(name)


def _closure(module: Module, fn: ast.FunctionDef) -> tuple[list[str], Footprint]:
    """Lint a handler and every helper it reaches; its footprint, helpers folded in."""
    errors, fp = check_function(fn, module, method=True, handler=True)
    seen: set[str] = set()
    pending = list(fp.calls)
    while pending:
        callee = pending.pop()
        if callee in seen or callee in BUS or callee in CONTROL:
            continue
        seen.add(callee)
        if callee in HELPERS:
            helper_module, helper = _find(callee)
            more, sub = check_function(helper, helper_module, method=True, handler=False)
        else:
            more, sub = check_function(
                module.functions[callee], module, method=False, handler=False
            )
        errors += more
        fp.reads |= sub.reads
        fp.writes |= sub.writes
        fp.calls |= sub.calls
        pending += sub.calls
    return errors, fp


def _effect_errors(name: str, fp: Footprint) -> list[str]:
    return [
        f"{name} touches {effect}, which only {sorted(owners)} may"
        for effect, owners in EFFECT_OWNERS.items()
        if (effect in fp.writes or effect in fp.calls) and name not in owners
    ]


def lint(module: Module, fn: ast.FunctionDef) -> list[str]:
    """Every violation of one handler: the subset, its helpers, its effects."""
    errors, fp = _closure(module, fn)
    return errors + _effect_errors(fn.name, fp)


WRITTEN = sorted(
    (form.handler, form.module)
    for form in FORMS
    if form.module in MODULE_FILES and form.handler in MODULE_FILES[form.module].methods
)


def test_written_handlers_keep_to_the_subset():
    """Every handler that exists (none at rung 0, the 48 scalar ones at rung 1, the 28
    moves, loads and stores at rung 2, the 17 multiplies, VRNDP/VRNDN and VSAR at rung 3,
    the 41 adds, selects, logic rows, VMOV, VNOP and undocumented rows at rung 4 and the six
    reciprocal rows at rung 5; docs/status.md counts them)."""
    errors = []
    for name, path in WRITTEN:
        module = MODULE_FILES[path]
        errors += lint(module, module.methods[name])
    assert not errors, "\n".join(errors)
    assert len(WRITTEN) == {0: 0, 1: 48, 2: 76, 3: 93, 5: 140}.get(CURRENT_RUNG, len(WRITTEN))


def test_handlers_due_by_this_rung_exist():
    due = {form.handler for form in FORMS if form.rung <= CURRENT_RUNG}
    assert due <= {name for name, _ in WRITTEN}, sorted(due - {n for n, _ in WRITTEN})


def test_no_stray_op_methods():
    """An ``_op_`` method lives in the module its row names, and has a row."""
    handlers = {form.handler: form.module for form in FORMS}
    for path, module in MODULE_FILES.items():
        for name in module.methods:
            if name.startswith("_op_"):
                assert handlers.get(name) == path, f"{path}: {name}"


# -- the lint on fixtures, and proof that it can fail -------------------------------------

_PRELUDE = (
    "M32 = 0xFFFFFFFF\n"
    "LANES = 8\n"
    "ELEMENT_LANES = ((0, 1, 2, 3, 4, 5, 6, 7), (0, 0, 2, 2, 4, 4, 6, 6))\n"
    "\n"
    "def _s16(v):\n"
    "    return (v & 0xFFFF) - ((v & 0x8000) << 1)\n"
    "\n"
)


def _lint_source(body: str, name: str = "_op_x") -> list[str]:
    source = _PRELUDE + f"class X:\n    def {name}(self, op):\n" + body
    module = Module(Path("seeded.py"), ast.parse(source))
    return lint(module, module.methods[name])


#: Form examples only, not the specification: the real handlers are rung 1's and 4's.
CLEAN_SCALAR = (
    '        """A scalar form: rd = rs + rt, 32 bits."""\n'
    "        r = self.r\n"
    "        d = (op >> 11) & 31\n"
    "        r[d] = (r[(op >> 21) & 31] + r[(op >> 16) & 31]) & M32\n"
    "        r[d] = r[d] | self._dmem_read8(r[d] & 0xFFF)\n"
    "        r[d] = (32 - r[d].bit_length()) | int(r[d] == 0)\n"
)
CLEAN_VECTOR = (
    '        """A lane form: vd<i> = vs<i> & vt<e(i)>, acc low lanes the same."""\n'
    "        vr = self.vr\n"
    "        vs = vr[(op >> 11) & 31]\n"
    "        vt = vr[(op >> 16) & 31]\n"
    "        vd = vr[(op >> 6) & 31]\n"
    "        e = (op >> 21) & 1\n"
    "        for i in range(LANES):\n"
    "            value = vs[i] & vt[ELEMENT_LANES[e][i]]\n"
    "            self.acc[i] = (self.acc[i] & ~0xFFFF) | value\n"
    "            vd[i] = value\n"
    "        self.vcc = 0\n"
)


@pytest.mark.parametrize("body", [CLEAN_SCALAR, CLEAN_VECTOR], ids=["scalar", "vector"])
def test_the_lint_passes_a_clean_handler(body):
    assert _lint_source(body) == []


@pytest.mark.parametrize(
    "fault",
    [
        "        while op:\n            op = 0\n",  # a loop that is not a lane loop
        "        for i in range(op):\n            self.r[i] = 0\n",  # a run-time bound
        "        for i in (1, 2):\n            self.r[i] = 0\n",  # a loop over a tuple
        "        for i in range(8):\n            break\n",  # break
        "        print(op)\n",  # I/O
        "        getattr(self, '_op_nop')(op)\n",  # dynamic dispatch
        "        self._table[op](self, op)\n",  # dispatch through a table
        "        self.r[1] = self.r[2] // 3\n",  # division
        "        self.clock += 1\n",  # timing written by a handler
        "        self.dmem[0] = 1\n",  # below the bus methods: the board's memory
        "        self.board.sp_status = 1\n",  # reaching into the board
        "        self.on_break()\n",  # a host hook
        "        self.r = [0] * 32\n",  # rebinding the register file
        "        self.vr[1] = self.vr[2]\n",  # a whole vector register, not lane by lane
        "        x = self.delay_target\n",  # reading write-only state
        "        self.r[1] = UNKNOWN\n",  # a name from nowhere
        "        self.r[1] = len('ab')\n",  # a builtin off the list
        "        self.vco = 1.5\n",  # a float
        "        self.r[1] = [op][0]\n",  # a list
        "        self.r[1] = (lambda: op)()\n",  # a lambda
        "        ELEMENT_LANES[0] = 1\n",  # writing a constant table
        "        return 1\n",  # a handler's return value
        "        global M32\n        M32 = 2\n",  # hidden state
        "        self._break()\n",  # BREAK's effect outside BREAK
        "        self.delay_target = 4\n",  # a branch's effect outside the branches
        "        self.r[1] = self._cop0_read(4)\n",  # COP0 outside MFC0
        # The builtin rule (Aubrey 2026-12-10): pure integer builtins with a Rust equivalent.
        "        self.r[1] = max(op, 1)\n",  # a candidate builtin, not yet allowed
        "        self.r[1] = min(op, 1)\n",  # a candidate builtin, not yet allowed
        "        self.r[1] = int(op, 2)\n",  # a listed builtin with the wrong arity
        "        self.r[1] = op.to_bytes(4)\n",  # an integer method off the list
        "        self.r[1] = op.bit_length(2)\n",  # bit_length with an argument
        "        self.r[1] = (op > 1).bit_length()\n",  # bit_length on a comparison
        "        self.r[1] = True.bit_length()\n",  # bit_length on a bool
        "        self.r[1] = _s16.bit_length()\n",  # bit_length on a helper
        "        self.r[1] = op.bit_length\n",  # bit_length not called
    ],
)
def test_the_lint_catches_a_seeded_fault(fault):
    assert _lint_source(fault), fault


def test_effects_are_allowed_to_their_owners():
    assert _lint_source("        self._break()\n", "_op_break") == []
    assert _lint_source("        self.delay_target = 4\n", "_op_j") == []
    assert _lint_source("        self.r[1] = self._cop0_read(4)\n", "_op_mfc0") == []


def _footprints() -> list[str]:
    lines = []
    for name, path in WRITTEN:
        module = MODULE_FILES[path]
        _, fp = _closure(module, module.methods[name])
        bus = sorted(fp.calls & (BUS | CONTROL))
        lines.append(
            f"{name:16} reads {','.join(sorted(fp.reads)) or '-':32} "
            f"writes {','.join(sorted(fp.writes)) or '-':24} bus {','.join(bus) or '-'}"
        )
    return lines or ["no handlers written yet (rung 0)"]


if __name__ == "__main__":
    print("\n".join(_footprints()))
    sys.exit(0)
