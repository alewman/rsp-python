# SPDX-License-Identifier: MIT
"""Rung 3: the multiplies, the accumulator, the clamps, VRNDP/VRNDN and VSAR, one test per
documented rule.

The programs and expected values are those of nemu64-test's RSP tests (thelemmy, MIT,
pinned 9a8b9f7, ``src/tests/rsp/op_vmulf.rs`` ... ``op_vsar.rs`` and ``stresstests.rs``;
Copyright (c) 2021 lemmy-64), run on real consoles by their author: the facts (which
programs, which data, which results) are restated here in this repository's assembler
syntax; no code is taken. Each test names its source. The board is test_scalar.py's
stand-in.

nemu64-test's assembler writes ``write_vmulf(vd, vt, vs, e)``: its second register is vt
(the one the element field broadcasts), its third vs. Here the syntax is the page's,
``vmulf vd, vs, vt, e``; the registers are the originals'.

Two departures, each named where it happens:

- ``assemble_set_accumulator_to`` (nemu64-test ``rsp_macros.rs``) sets the accumulator
  with VADDC, VXOR and VADD, rung 4's instructions; VMACQ's test and VRNDP/VRNDN's
  "negative accumulator" tests set the same accumulator values on the core directly.
- ``stresstests.rs`` runs every pair of 16-bit inputs (2^32, about 1h20 per instruction on
  a console); here its models, as restated rules, are run over the boundary values and a
  fixed pseudo-random sample, in the same batches of 32 accumulating steps.
"""

import random
import re
from pathlib import Path

import pytest
from test_loadstore import get, put, vec
from test_scalar import Board, li

from rsp_python import RSP, assemble
from rsp_python.vector.element import ELEMENT_LANES

ROOT = Path(__file__).resolve().parents[1]
CPU_CORE = ROOT / "reference" / "wiki" / "Reality_Signal_Processor--CPU_Core.wiki"

#: nemu64-test's Element names, in this assembler's syntax (CPU Core "Broadcast modifier";
#: e = 1 has no name, ``e(#1)``).
ELEMENT = {
    "All": "", "All1": ", e(#1)", "Q0": ", e(0q)", "Q1": ", e(1q)",
    **{f"H{n}": f", e({n}h)" for n in range(4)},
    **{f"_{n}": f", e({n})" for n in range(8)},
}  # fmt: skip


def vop(op: str, vd: int, vs: int, vt: int, e: str = "") -> str:
    """``op vd, vs, vt`` with the element suffix (``ELEMENT``'s form)."""
    return f"{op} $v{vd:02d}, $v{vs:02d}, $v{vt:02d}{e}"


def vsar(vd: int, e: int) -> str:
    return f"vsar $v{vd:02d}, $v00, $v00, e(#{e})"


def lqv(vt: int, offset: int) -> str:
    return f"lqv $v{vt:02d}[0], {offset:#x}($zero)"


def sqv(vt: int, offset: int) -> str:
    return f"sqv $v{vt:02d}[0], {offset:#x}($zero)"


def lanes(b: Board, address: int) -> tuple[int, ...]:
    data = get(b, address)
    return tuple(int.from_bytes(data[i : i + 2], "big") for i in range(0, 16, 2))


def run(b: Board, lines: list[str], limit: int = 100_000) -> Board:
    b.load(0, [*lines, "break"])
    b.run(0, limit=limit)
    return b


# -- the element field --------------------------------------------------------------------


def test_element_lanes_rule():
    """DOC CPU Core rev 5539, "Broadcast modifier", as its rule (no reference/ needed):
    e = 0, 1 no broadcast; 2-3 each pair reads lane e & 1 of the pair; 4-7 each half reads
    lane e & 3 of the half; 8-15 every lane reads lane e & 7."""
    for i in range(8):
        assert ELEMENT_LANES[0][i] == ELEMENT_LANES[1][i] == i
        for e in (2, 3):
            assert ELEMENT_LANES[e][i] == (i & 6) | (e & 1)
        for e in (4, 5, 6, 7):
            assert ELEMENT_LANES[e][i] == (i & 4) | (e & 3)
        for e in range(8, 16):
            assert ELEMENT_LANES[e][i] == e & 7


def test_element_lanes_are_the_pages_table():
    """DOC CPU Core rev 5539, "Broadcast modifier": the "Lanes being accessed" column of
    all 16 element values (the table nemu64-test's ``get_effective_element_index`` holds
    too; its tests below run e = 0, 1, 1q, 0h-3h and single lanes on consoles)."""
    if not CPU_CORE.exists():
        pytest.skip("reference/ not fetched")
    text = CPU_CORE.read_text()
    section = text.split("=== Broadcast modifier ===", 1)[1].split("===", 1)[0]
    rows = re.findall(r"\|(\d+)\s*\n(?:\|[^\n]*\n){2}\|([0-7](?:,[0-7]){7})", section)
    assert len(rows) == 16
    for element, lanes_text in rows:
        assert ELEMENT_LANES[int(element)] == tuple(int(x) for x in lanes_text.split(","))


# -- the standard programs: op_vmul*.rs, op_vmud*.rs, op_vmac[fu].rs, op_vmad*.rs ----------

#: The two input vectors (DMEM 0x00 -> v0, the vt operand; 0x10 -> v1, vs). op_vmudn and
#: op_vmadn use a different first vector; op_vmulu changes lane 2; op_vmulq has its own.
VT_DATA = (0x0000, 0x0000, 0x0000, 0xE000, 0x8001, 0x8000, 0x7FFF, 0x8000)
VS_DATA = (0x0000, 0x0001, 0xFFFF, 0xFFFF, 0x8000, 0x7FFF, 0x7FFF, 0x8000)
VT_DATA_N = (0x0000, 0x8000, 0xFFFF, 0x8000, 0x8001, 0x8000, 0x7FFF, 0x8000)
VT_DATA_U = (0x0000, 0x0000, 0x0010, 0xE000, 0x8001, 0x8000, 0x7FFF, 0x8000)
VT_DATA_Q = (0x0000, 0x0001, 0x7FFF, 0x7FFF, 0x8000, 0x8000, 0xFFFE, 0xFFFF)
VS_DATA_Q = (0x0000, 0x0001, 0x7FFF, 0xFFFF, 0x7FFF, 0x7FFF, 0x0001, 0x0001)

#: Per instruction: its vt data, its vs data, and what precedes it in its test: ``None``
#: (nothing), ``"e"`` (VMULF with the same element, before the first instance only),
#: ``"all"`` (VMULF with no broadcast, before each of the three instances: the
#: accumulating forms), ``"e-each"`` (VMULF with the same element before each: op_vmadn).
PROGRAMS = {
    "vmulf": (VT_DATA, VS_DATA, None),
    "vmulu": (VT_DATA_U, VS_DATA, None),
    "vmulq": (VT_DATA_Q, VS_DATA_Q, None),
    "vmudl": (VT_DATA, VS_DATA, "e"),
    "vmudm": (VT_DATA, VS_DATA, "e"),
    "vmudn": (VT_DATA_N, VS_DATA, None),
    "vmudh": (VT_DATA, VS_DATA, "e"),
    "vmacf": (VT_DATA, VS_DATA, "all"),
    "vmacu": (VT_DATA, VS_DATA, "all"),
    "vmadl": (VT_DATA, VS_DATA, "all"),
    "vmadm": (VT_DATA, VS_DATA, "all"),
    "vmadn": (VT_DATA_N, VS_DATA, "e-each"),
    "vmadh": (VT_DATA, VS_DATA, "all"),
}

#: (instruction, nemu64-test's test name, element, (result, ACCUM_HI, ACCUM_MD, ACCUM_LO)),
#: each row eight lanes, as the originals expect them.
CASES = [
    ("vmulf", "RSP VMULF", "All", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x7FFE, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x7FFE, 0x8000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmulf", "RSP VMULF (e={1})", "All1", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x7FFE, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x7FFE, 0x8000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmulf", "RSP VMULF (e=H0)", "H0", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8002, 0x8002, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0xFFFF, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8002, 0x8002, 0x7FFF),
        (0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x7FFE, 0x7FFE, 0x8000),
    )),
    ("vmulf", "RSP VMULF (e=H1)", "H1", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x8001, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0xFFFF, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x8000, 0x8001, 0x8001, 0x8000),
        (0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x8000),
    )),
    ("vmulu", "RSP VMULU", "All", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x0000, 0x7FFE, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x7FFE, 0x8000),
        (0x8000, 0x8000, 0x7FE0, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmulu", "RSP VMULU (e=H1)", "H1", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0xFFFF, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x8000, 0x8001, 0x8001, 0x8000),
        (0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x8000, 0x8000),
    )),
    ("vmulq", "RSP VMULQ", "All", (
        (0x0000, 0x0000, 0x7FF0, 0xC010, 0x8000, 0x8000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x3FFF, 0xFFFF, 0xC000, 0xC000, 0x0000, 0x0000),
        (0x0000, 0x0001, 0x0001, 0x8020, 0x801F, 0x801F, 0x001D, 0x001E),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    )),
    ("vmulq", "RSP VMULQ (e=H1)", "H1", (
        (0x0000, 0x0000, 0x3FF0, 0x0000, 0x8000, 0x8000, 0xC000, 0xC000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xC000, 0xC000, 0xFFFF, 0xFFFF),
        (0x0000, 0x0001, 0x7FFF, 0x001E, 0x801F, 0x801F, 0x801F, 0x801F),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    )),
    ("vmudl", "RSP VMUDL", "All", (
        (0x0000, 0x0000, 0x0000, 0xDFFF, 0x4000, 0x3FFF, 0x3FFF, 0x4000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0xDFFF, 0x4000, 0x3FFF, 0x3FFF, 0x4000),
    )),
    ("vmudl", "RSP VMUDL (H1)", "H1", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x4000, 0x3FFF, 0x3FFF, 0x4000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x4000, 0x3FFF, 0x3FFF, 0x4000),
    )),
    ("vmudl", "RSP VMUDL (e=_5)", "_5", (
        (0x0000, 0x0000, 0x7FFF, 0x7FFF, 0x4000, 0x3FFF, 0x3FFF, 0x4000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x7FFF, 0x7FFF, 0x4000, 0x3FFF, 0x3FFF, 0x4000),
    )),
    ("vmudm", "RSP VMUDM", "All", (
        (0x0000, 0x0000, 0x0000, 0xFFFF, 0xBFFF, 0x3FFF, 0x3FFF, 0xC000),
        (0x0000, 0x0000, 0x0000, 0xFFFF, 0xFFFF, 0x0000, 0x0000, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0xFFFF, 0xBFFF, 0x3FFF, 0x3FFF, 0xC000),
        (0x0000, 0x0000, 0x0000, 0x2000, 0x8000, 0x8000, 0x0001, 0x0000),
    )),
    ("vmudm", "RSP VMUDM (H1)", "H1", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0xC000, 0x3FFF, 0x3FFF, 0xC000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xC000, 0x3FFF, 0x3FFF, 0xC000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x8000, 0x8000, 0x0000),
    )),
    ("vmudm", "RSP VMUDM (e=_7)", "_7", (
        (0x0000, 0x0000, 0xFFFF, 0xFFFF, 0xC000, 0x3FFF, 0x3FFF, 0xC000),
        (0x0000, 0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0x0000, 0x0000, 0xFFFF),
        (0x0000, 0x0000, 0xFFFF, 0xFFFF, 0xC000, 0x3FFF, 0x3FFF, 0xC000),
        (0x0000, 0x8000, 0x8000, 0x8000, 0x0000, 0x8000, 0x8000, 0x0000),
    )),
    ("vmudn", "RSP VMUDN", "All", (
        (0x0000, 0x8000, 0x0001, 0x8000, 0x8000, 0x8000, 0x0001, 0x0000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0x0000, 0xFFFF),
        (0x0000, 0xFFFF, 0xFFFF, 0x8000, 0xC000, 0xC000, 0x3FFF, 0xC000),
        (0x0000, 0x8000, 0x0001, 0x8000, 0x8000, 0x8000, 0x0001, 0x0000),
    )),
    ("vmudn", "RSP VMUDN (e=H2)", "H2", (
        (0x0000, 0xFFFF, 0x0001, 0x0001, 0x8000, 0x0001, 0x0001, 0x8000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0x0000, 0x0000, 0x0000, 0x0000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0x3FFF, 0x3FFF, 0x3FFF, 0x3FFF),
        (0x0000, 0xFFFF, 0x0001, 0x0001, 0x8000, 0x0001, 0x0001, 0x8000),
    )),
    ("vmudn", "RSP VMUDN (e=_7)", "_7", (
        (0x0000, 0x8000, 0x8000, 0x8000, 0x0000, 0x8000, 0x8000, 0x0000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF),
        (0x0000, 0xFFFF, 0x8000, 0x8000, 0xC000, 0xC000, 0xC000, 0xC000),
        (0x0000, 0x8000, 0x8000, 0x8000, 0x0000, 0x8000, 0x8000, 0x0000),
    )),
    ("vmudh", "RSP VMUDH", "All", (
        (0x0000, 0x0000, 0x0000, 0x2000, 0x7FFF, 0x8000, 0x7FFF, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x3FFF, 0xC000, 0x3FFF, 0x4000),
        (0x0000, 0x0000, 0x0000, 0x2000, 0x8000, 0x8000, 0x0001, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    )),
    ("vmudh", "RSP VMUDH (e=Q1)", "Q1", (
        (0x0000, 0x0000, 0x2000, 0x2000, 0x7FFF, 0x8000, 0x8000, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x4000, 0xC000, 0xC000, 0x4000),
        (0x0000, 0x0000, 0x2000, 0x2000, 0x0000, 0x8000, 0x8000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    )),
    ("vmudh", "RSP VMUDH (e=H0)", "H0", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8000, 0x8000, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x3FFF, 0xC000, 0xC000, 0x3FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x8000, 0xFFFF, 0xFFFF, 0x8000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    )),
    ("vmudh", "RSP VMUDH (e=_7)", "_7", (
        (0x0000, 0x8000, 0x7FFF, 0x7FFF, 0x7FFF, 0x8000, 0x8000, 0x7FFF),
        (0x0000, 0xFFFF, 0x0000, 0x0000, 0x4000, 0xC000, 0xC000, 0x4000),
        (0x0000, 0x8000, 0x8000, 0x8000, 0x0000, 0x8000, 0x8000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    )),
    ("vmacf", "RSP VMACF", "All", (
        (0x0000, 0x0000, 0x0000, 0x0001, 0x7FFF, 0x8000, 0x7FFF, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0001),
        (0x0000, 0x0000, 0x0000, 0x0001, 0xFFFE, 0x0002, 0xFFFC, 0x0000),
        (0x8000, 0x8000, 0x8000, 0x0000, 0x8000, 0x8000, 0x8004, 0x8000),
    )),
    ("vmacf", "RSP VMACF (e=H0)", "H0", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8000, 0x0000, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFE, 0x0003, 0x0000, 0xFFFF),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x7FFE, 0x8000, 0x8000),
    )),
    ("vmacf", "RSP VMACF (e=_5)", "_5", (
        (0x0000, 0xFFFF, 0x0001, 0x0001, 0x7FFF, 0x8000, 0xFFFF, 0x7FFF),
        (0x0000, 0xFFFF, 0x0000, 0x0000, 0x0000, 0xFFFF, 0xFFFF, 0x0001),
        (0x0000, 0xFFFF, 0x0001, 0x0001, 0xFFFF, 0x0002, 0xFFFF, 0x0000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmacu", "RSP VMACU", "All", (
        (0x0000, 0x0000, 0x0000, 0x0001, 0xFFFF, 0x0000, 0xFFFF, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0001),
        (0x0000, 0x0000, 0x0000, 0x0001, 0xFFFE, 0x0002, 0xFFFC, 0x0000),
        (0x8000, 0x8000, 0x8000, 0x0000, 0x8000, 0x8000, 0x8004, 0x8000),
    )),
    ("vmacu", "RSP VMACU (e=H0)", "H0", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFE, 0x0003, 0x0000, 0xFFFF),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x7FFE, 0x8000, 0x8000),
    )),
    ("vmacu", "RSP VMACU (e=_0)", "_0", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x0000, 0x7FFE, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8001, 0x7FFE, 0x8000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmadl", "RSP VMADL", "All", (
        (0x8000, 0x8000, 0x8000, 0x9FFF, 0xC000, 0xBFFF, 0xC001, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0001, 0x7FFF, 0x8001, 0x7FFE, 0x8000),
        (0x8000, 0x8000, 0x8000, 0x9FFF, 0xC000, 0xBFFF, 0xC001, 0xC000),
    )),
    ("vmadl", "RSP VMADL (e=_4)", "_4", (
        (0x8000, 0x8000, 0x0000, 0x4000, 0xC000, 0xBFFF, 0xC001, 0xFFFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0001, 0x0001, 0x7FFF, 0x8001, 0x7FFE, 0x8000),
        (0x8000, 0x8000, 0x0000, 0x4000, 0xC000, 0xBFFF, 0xC001, 0xC000),
    )),
    ("vmadm", "RSP VMADM", "All", (
        (0x0000, 0x0000, 0x0000, 0xFFFF, 0x3FFF, 0xC001, 0x7FFF, 0x4000),
        (0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0000, 0x0000, 0xFFFF, 0x3FFF, 0xC001, 0xBFFD, 0x4000),
        (0x8000, 0x8000, 0x8000, 0xE000, 0x0000, 0x0000, 0x8003, 0x8000),
    )),
    ("vmadm", "RSP VMADM (e=_4)", "_4", (
        (0x0000, 0x0001, 0xFFFF, 0x0000, 0x3FFF, 0xC001, 0x7FFF, 0x4000),
        (0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0x0001, 0xFFFF, 0x0000, 0x3FFF, 0xC001, 0xBFFE, 0x4000),
        (0x8000, 0x0001, 0xFFFF, 0x3FFF, 0x0000, 0x7FFF, 0x8001, 0x0000),
    )),
    ("vmadn", "RSP VMADN", "All", (
        (0x8000, 0x0000, 0x8003, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x8000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0x0000, 0xFFFF, 0x0000, 0x0000),
        (0x0000, 0xFFFF, 0xFFFF, 0x8002, 0x4000, 0x4002, 0xBFFD, 0x4000),
        (0x8000, 0x0000, 0x8003, 0x0000, 0x0000, 0x0000, 0x8003, 0x8000),
    )),
    ("vmadn", "RSP VMADN (e=H3)", "H3", (
        (0x8000, 0x0000, 0x0000, 0x0000, 0x8000, 0x0000, 0x0000, 0x8000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0x0000, 0xFFFF, 0xFFFF, 0x0000),
        (0x0000, 0xFFFF, 0x8002, 0x8002, 0x4000, 0x4002, 0x4002, 0x4000),
        (0x8000, 0x0000, 0x0000, 0x0000, 0x8000, 0x0000, 0x0000, 0x8000),
    )),
    ("vmadn", "RSP VMADN (e=H1)", "H1", (
        (0x8000, 0x0000, 0x0000, 0x0000, 0x8000, 0x0000, 0x0000, 0x8000),
        (0x0000, 0xFFFF, 0xFFFF, 0xFFFF, 0x0000, 0xFFFF, 0xFFFF, 0x0000),
        (0x0000, 0xFFFF, 0x8002, 0x8002, 0x4000, 0x4002, 0x4002, 0x4000),
        (0x8000, 0x0000, 0x0000, 0x0000, 0x8000, 0x0000, 0x0000, 0x8000),
    )),
    ("vmadn", "RSP VMADN (e=_6)", "_6", (
        (0x8000, 0xFFFD, 0x0003, 0x0003, 0x0000, 0xFFFF, 0xFFFF, 0x0000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x0000, 0x0000, 0xFFFF),
        (0x0000, 0x0001, 0x7FFE, 0x7FFE, 0xC001, 0xBFFD, 0xBFFD, 0xC001),
        (0x8000, 0xFFFD, 0x0003, 0x0003, 0x0000, 0x8003, 0x8003, 0x0000),
    )),
    ("vmadh", "RSP VMADH", "All", (
        (0x0000, 0x0000, 0x0000, 0x2000, 0x7FFF, 0x8000, 0x7FFF, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x3FFF, 0xC000, 0x3FFF, 0x4000),
        (0x0000, 0x0000, 0x0000, 0x2000, 0xFFFF, 0x0001, 0x7FFF, 0x8000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmadh", "RSP VMADH (e=Q1)", "Q1", (
        (0x0000, 0x0000, 0x2000, 0x2000, 0x7FFF, 0x8000, 0x8000, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x4000, 0xC000, 0xC000, 0x4000),
        (0x0000, 0x0000, 0x2000, 0x2000, 0x7FFF, 0x0001, 0xFFFE, 0x8000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmadh", "RSP VMADH (e=H1)", "H0", (
        (0x0000, 0x0000, 0x0000, 0x0000, 0x7FFF, 0x8000, 0x8000, 0x7FFF),
        (0x0000, 0x0000, 0x0000, 0x0000, 0x3FFF, 0xC000, 0xC001, 0x4000),
        (0x0000, 0x0000, 0x0000, 0x0000, 0xFFFF, 0x8000, 0x7FFD, 0x0000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
    ("vmadh", "RSP VMADH (e=_7)", "_7", (
        (0x0000, 0x8000, 0x7FFF, 0x7FFF, 0x7FFF, 0x8000, 0x8000, 0x7FFF),
        (0x0000, 0xFFFF, 0x0000, 0x0000, 0x4000, 0xC000, 0xC000, 0x4000),
        (0x0000, 0x8000, 0x8000, 0x8000, 0x7FFF, 0x0001, 0xFFFE, 0x8000),
        (0x8000, 0x8000, 0x8000, 0xC000, 0x8000, 0x8000, 0x8002, 0x8000),
    )),
]  # fmt: skip


def standard_program(op: str, e: str) -> list[str]:
    prefix = PROGRAMS[op][2]
    before = {
        None: ([], []),
        "e": ([vop("vmulf", 2, 1, 0, e)], []),
        "all": ([vop("vmulf", 2, 1, 0)], [vop("vmulf", 2, 1, 0)]),
        "e-each": ([vop("vmulf", 2, 1, 0, e)], [vop("vmulf", 2, 1, 0, e)]),
    }[prefix]
    lines = [lqv(0, 0x00), lqv(1, 0x10), lqv(6, 0x00), lqv(7, 0x10)]
    lines += [*before[0], vop(op, 2, 1, 0, e), vsar(3, 8), vsar(4, 9), vsar(5, 10)]
    lines += [sqv(2, 0x100), sqv(3, 0x110), sqv(4, 0x120), sqv(5, 0x130)]
    # again, destructively: vd = vt (v6), then vd = vs (v7)
    lines += [*before[1], vop(op, 6, 1, 6, e), *before[1], vop(op, 7, 7, 0, e)]
    lines += [sqv(6, 0x140), sqv(7, 0x150)]
    return lines


@pytest.mark.parametrize(
    ("op", "element", "expected"),
    [pytest.param(op, el, rows, id=name) for op, name, el, rows in CASES],
)
def test_standard_programs(op, element, expected):
    """TEST ROM op_<op>.rs: the instruction on fixed data with one element, the three
    accumulator slices read back by VSAR, then again with vd = vt and vd = vs (every source
    lane is read before vd is written). The products, the rounding of VMULF/VMULU only,
    the signs of VMUDM (vs signed, vt unsigned) and VMUDN (vs unsigned, vt signed), the
    48-bit sign extension, the clamps and the broadcast are all in these rows."""
    vt_data, vs_data, _ = PROGRAMS[op]
    b = Board()
    put(b, 0x00, vec(list(vt_data)))
    put(b, 0x10, vec(list(vs_data)))
    run(b, standard_program(op, ELEMENT[element]))
    result, hi, md, lo = expected
    assert lanes(b, 0x100) == result, "result"
    assert (lanes(b, 0x110), lanes(b, 0x120), lanes(b, 0x130)) == (hi, md, lo), "accumulator"
    assert lanes(b, 0x140) == result, "vd = vt"
    assert lanes(b, 0x150) == result, "vd = vs"


# -- the accumulator wraps at 48 bits: the "accumulator itself overflowed" tests -----------


def loop(count: int, line: str) -> list[str]:
    """nemu64-test's loop: li a0, count; the instruction; addiu a0, -1; bgtz a0 back; nop."""
    return [*li("a0", count), line, "addiu $a0, $a0, -1", "bgtz $a0, -3", "sll $zero, $zero, 0"]


def stage(n: int) -> list[str]:
    base = 0x100 + 0x40 * n
    return [vsar(3, 8), vsar(4, 9), vsar(5, 10)] + [
        sqv(v, base + 0x10 * (v - 2)) for v in (2, 3, 4, 5)
    ]


Z6 = (0,) * 6
R8000 = (0x8000,) * 8

#: (name, vt data, vs data, program before the stages, stages, expected per stage).
#: A stage is a list of lines; each is followed by ``stage(n)``.
OVERFLOWS = [
    (
        "VMACF", (0x8000, 0x7FFF, *Z6), (0x8000, 0x8000, *Z6), [vop("vmulf", 2, 1, 0)],
        [loop(65535, vop("vmacf", 2, 1, 0)), loop(3, vop("vmacf", 2, 1, 0))],
        [
            ((0x8000, 0x8000, *Z6), (0x8000, 0x8001, *Z6), (0,) * 8, R8000),
            ((0x8000, 0x7FFF, *Z6), (0x8001, 0x7FFF, *Z6), (0x8000, 0x8003, *Z6), R8000),
        ],
    ),
    (
        "VMACU", (0x8000, 0x7FFF, *Z6), (0x8000, 0x8000, *Z6), [vop("vmulf", 2, 1, 0)],
        [
            loop(65535, vop("vmacu", 2, 1, 0)), loop(3, vop("vmacu", 2, 1, 0)),
            loop(65533, vop("vmacu", 2, 1, 0)),
        ],
        [
            ((0,) * 8, (0x8000, 0x8001, *Z6), (0,) * 8, R8000),
            ((0, 0xFFFF, *Z6), (0x8001, 0x7FFF, *Z6), (0x8000, 0x8003, *Z6), R8000),
            ((0, 0xFFFF, *Z6), (0, 0x0002, *Z6), (0,) * 8, R8000),
        ],
    ),
    (
        "VMADH", (0x8000, 0x7FFF, *Z6), (0x8000, 0x8000, *Z6), [vop("vmulf", 2, 1, 0)],
        [[vop("vmadh", 2, 1, 0), vop("vmadh", 2, 1, 0)], [vop("vmadh", 2, 1, 0)]],
        [
            ((0x8000, 0x8000, *Z6), (0x8000, 0x8000, *Z6), (0x8000, 0x8001, *Z6), R8000),
            ((0x8000, 0x7FFF, *Z6), (0xC000, 0x4001, *Z6), (0x8000, 1, *Z6), R8000),
        ],
    ),
    (
        # VMUDH, VMADH and eight VMADMs bring lane 0 to 7FFF FFFA 0008 (the original's
        # comments), then 25 VMADLs pass the positive end
        "VMADL", (0x7FFF, 0, *Z6), (0x7FFF, 0, *Z6),
        [vop("vmudh", 2, 1, 0), vop("vmadh", 2, 1, 0)] + [vop("vmadm", 2, 1, 0)] * 8,
        [loop(25, vop("vmadl", 2, 1, 0))],
        [((0,) * 8, (0x8000, 0, *Z6), (0,) * 8, (0x3FEF, 0, *Z6))],
    ),
    (
        "VMADM", (0x8000, 0x7FFF, *Z6), (0x7FFF, 0x8000, *Z6), [vop("vmulf", 2, 1, 0)],
        [loop(131075, vop("vmadm", 2, 1, 0)), loop(4, vop("vmadm", 2, 1, 0))],
        [
            ((0x7FFF, 0x7FFF, *Z6), (0x7FFF, 0x7FFF, *Z6), (0x4000, 0xC003, *Z6),
             (0, 0, *(0x8000,) * 6)),
            ((0x8000, 0x7FFF, *Z6), (0x8000, 0x7FFE, *Z6), (0x3FFE, 0xC005, *Z6),
             (0, 0, *(0x8000,) * 6)),
        ],
    ),
    (
        "VMADN", (0x8321, 0x7FEC, *Z6), (0x8123, 0x8123, *Z6), [vop("vmulf", 2, 1, 0)],
        [loop(130000, vop("vmadn", 2, 1, 0)), loop(3176, vop("vmadn", 2, 1, 0))],
        [
            ((0, 0, *(0x8000,) * 6), (0x830D, 0x8000, *Z6), (0x5E14, 0x1CB6, *Z6),
             (0xD876, 0x85C8, *(0x8000,) * 6)),
            ((0xFFFF, 0, *(0x8000,) * 6), (0x7FFF, 0x8320, *Z6), (0xE5CC, 0xACA8, *Z6),
             (0xE1AE, 0x7968, *(0x8000,) * 6)),
        ],
    ),
    (
        "VRNDP", (0x8000, 0x7FFF, 0x7FFF, 0, 0, 0, 0, 0), (0x8000, 0x8000, 0x7FFF, 0, 0, 0, 0, 0),
        [vop("vmudh", 2, 1, 0)],
        [loop(32769, vop("vrndp", 2, 1, 0)), loop(3, vop("vrndp", 2, 1, 0))],
        [
            ((0x8000, 0x8000, 0x7FFF, 0, 0, 0, 0, 0), (0xFFFF, 0xC000, 0x7FFF, 0, 0, 0, 0, 0),
             (0x8000, 0x8000, 0, 0, 0, 0, 0, 0), (0,) * 8),
            ((0x8000, 0x8000, 0x8000, 0, 0, 0, 0, 0), (0xFFFF, 0xC000, 0x8000, 0, 0, 0, 0, 0),
             (0x8000, 0x8000, 0x7FFD, 0, 0, 0, 0, 0), (0,) * 8),
        ],
    ),
    (
        "VRNDN", (0x0001, 0x7FFF, *Z6), (0x8000, 0x8000, *Z6), [vop("vmudh", 2, 1, 0)],
        [loop(32768, vop("vrndn", 2, 1, 0))],
        [((0,) * 8, (0,) * 8, (0,) * 8, (0,) * 8)],
    ),
]  # fmt: skip


@pytest.mark.parametrize(
    ("vt_data", "vs_data", "setup", "stages", "expected"),
    [pytest.param(*case[1:], id=case[0]) for case in OVERFLOWS],
)
def test_the_accumulator_wraps_at_48_bits(vt_data, vs_data, setup, stages, expected):
    """TEST ROM op_vmacf, op_vmacu, op_vmadh, op_vmadl, op_vmadm, op_vmadn, op_vrndp,
    op_vrndn "(accumulator itself overflowed)": a lane is driven past either end of the
    signed 48-bit range; it wraps, and the clamp then reads the wrapped value."""
    b = Board()
    put(b, 0x00, vec(list(vt_data)))
    put(b, 0x10, vec(list(vs_data)))
    lines = [lqv(0, 0x00), lqv(1, 0x10), *setup]
    for n, body in enumerate(stages):
        lines += [*body, *stage(n)]
    run(b, lines, limit=1_000_000)
    for n, (result, hi, md, lo) in enumerate(expected):
        base = 0x100 + 0x40 * n
        got = tuple(lanes(b, base + 0x10 * k) for k in range(4))
        assert got == (result, hi, md, lo), f"stage {n}"


# -- VRNDP and VRNDN: op_vrndp.rs, op_vrndn.rs ---------------------------------------------

RND_ACC_VT = (0x0000, 0x0001, 0x0001, 0x7FFF, 0xFFFF, 0x7FFF, 0x3FFF, 0x8000)
RND_ACC_VS = (0x0000, 0x0001, 0xFFFF, 0xFFFF, 0xFFFF, 0x7FFF, 0x7FFF, 0x7FFF)
RND_INPUT = (0x0000, 0x0001, 0x0002, 0x7FFF, 0xFFFF, 0x8000, 0x8001, 0x8002)


def garbage() -> list[int]:
    """The originals' ``rng()`` fill for the register named by the vs field (which is a
    flag, so its contents do not matter): 13, then + 1234 each time."""
    return [(13 + 1234 * k) & 0xFFFF for k in range(8)]


def rnd_case(op, vs, vt, element, expected):
    b = Board()
    put(b, 0x00, vec(list(RND_ACC_VT)))
    put(b, 0x10, vec(list(RND_ACC_VS)))
    put(b, 0x20, vec(list(RND_INPUT)))
    put(b, 0x30, vec(garbage()))
    lines = [lqv(0, 0x00), lqv(1, 0x10), vop("vmudh", 2, 1, 0), vop("vmadl", 2, 1, 0)]
    lines += [lqv(vt, 0x20)] + ([lqv(vs, 0x30)] if vs != vt else [])
    lines += [vop(op, 2, vs, vt, ELEMENT[element]), vsar(3, 8), vsar(4, 9), vsar(5, 10)]
    lines += [sqv(v, 0x100 + 0x10 * (v - 2)) for v in (2, 3, 4, 5)]
    run(b, lines)
    got = tuple(lanes(b, 0x100 + 0x10 * k) for k in range(4))
    assert got == expected, f"{op} vs={vs} vt={vt} e={element}"


RND_EXPECTED = {
    ("vrndp", "even"): (
        (0, 1, 0xFFFF, 0x8001, 1, 0x7FFF, 0x7FFF, 0x8000),
        (0, 0, 0xFFFF, 0xFFFF, 0, 0x3FFF, 0x1FFF, 0xC000),
        (0, 1, 0xFFFF, 0x8001, 1, 0, 0x4000, 0x8000),
        (0, 1, 0, 0x7FFE, 0xFFFD, 0xBFFF, 0xA000, 0x3FFF),
    ),
    ("vrndp", "odd"): (
        (0, 2, 0xFFFF, 0x8001, 0, 0x7FFF, 0x7FFF, 0x8000),
        (0, 0, 0xFFFF, 0xFFFF, 0, 0x3FFE, 0x1FFE, 0xC000),
        (0, 2, 0xFFFF, 0x8001, 0, 0x8001, 0xC002, 0x8000),
        (0, 0, 0, 0x7FFE, 0xFFFE, 0x3FFF, 0x1FFF, 0x3FFF),
    ),
    ("vrndp", "itself"): (
        (0, 1, 0xFFFF, 0x8001, 0, 0x7FFF, 0x7FFF, 0x8000),
        (0, 0, 0xFFFF, 0xFFFF, 0, 0x3FFF, 0x1FFF, 0xC000),
        (0, 1, 0xFFFF, 0x8001, 0, 0, 0x4000, 0x8000),
        (0, 0, 0, 0x7FFE, 0xFFFE, 0x3FFF, 0x1FFF, 0x3FFF),
    ),
    ("vrndn", "even"): (
        (0, 1, 0xFFFF, 0x8001, 1, 0x7FFF, 0x7FFF, 0x8000),
        (0, 0, 0xFFFF, 0xFFFF, 0, 0x3FFF, 0x1FFF, 0xC000),
        (0, 1, 0xFFFF, 0x8001, 1, 1, 0x4001, 0x7FFF),
        (0, 0, 2, 0xFFFD, 0xFFFE, 0x3FFF, 0x1FFF, 0xC001),
    ),
    ("vrndn", "odd"): (
        (0, 1, 1, 0, 1, 0x7FFF, 0x7FFF, 0x8000),
        (0, 0, 0, 0, 0, 0x3FFF, 0x1FFF, 0xC000),
        (0, 1, 1, 0, 1, 1, 0x4001, 2),
        (0, 0, 0, 0x7FFE, 0xFFFE, 0x3FFF, 0x1FFF, 0x3FFF),
    ),
    ("vrndn", "itself"): (
        (0, 1, 0xFFFF, 0x8001, 1, 0x7FFF, 0x7FFF, 0x8000),
        (0, 0, 0xFFFF, 0xFFFF, 0, 0x3FFF, 0x1FFF, 0xC000),
        (0, 1, 0xFFFF, 0x8001, 1, 1, 0x4001, 0x7FFF),
        (0, 0, 0, 0x7FFE, 0xFFFE, 0x3FFF, 0x1FFF, 0x3FFF),
    ),
}


@pytest.mark.parametrize("op", ["vrndp", "vrndn"])
def test_vrnd_with_an_even_vs_field_adds_vt(op):
    """TEST ROM op_<op> "(even vs)": vs = v0, v2, ..., v30 (vt = v1 for vs = v0, else
    v0): the lane of vt is added unshifted, VRNDP to lanes whose accumulator is not
    negative, VRNDN to the negative ones; the clamp is signed."""
    for vs in range(0, 32, 2):
        rnd_case(op, vs, 1 if vs == 0 else 0, "All", RND_EXPECTED[op, "even"])


@pytest.mark.parametrize("op", ["vrndp", "vrndn"])
def test_vrnd_with_an_odd_vs_field_adds_vt_shifted_by_16(op):
    """TEST ROM op_<op> "(odd vs)": vs = v1, v3, ..., v31, vt = v0: the field's bit 0 is
    a flag, the lane of vt is added shifted left 16."""
    for vs in range(1, 32, 2):
        rnd_case(op, vs, 0, "All", RND_EXPECTED[op, "odd"])


@pytest.mark.parametrize("op", ["vrndp", "vrndn"])
def test_vrnd_overwriting_its_own_vt_with_an_element(op):
    """TEST ROM op_<op> "(overwrite itself with element specifier)": vd = vt = v2, e = 0h,
    vs field 1 (odd)."""
    rnd_case(op, 1, 2, "H0", RND_EXPECTED[op, "itself"])


@pytest.mark.parametrize("op", ["vrndp", "vrndn"])
def test_vrnd_clamps_a_negative_accumulator(op):
    """TEST ROM op_<op> "(Negative accumulator is clamped before writing the result)":
    every lane's accumulator FFFF 0000 0000 (set directly: the original's macro needs rung
    4's VADDC/VXOR/VADD), then the op with vs = vt = v0 (even) and with v1 (odd): both
    results 0x8000 in every lane."""
    b = Board()
    rsp: RSP = b.rsp
    rsp.acc[:] = [0xFFFF_0000_0000] * 8
    data = (0x0000, 0x0001, 0x0002, 0x0003, 0xFFFF, 0xFFFE, 0xFFFD, 0xFFFC)
    put(b, 0x30, vec(list(data)))
    lines = [lqv(0, 0x30), lqv(1, 0x30), vop(op, 2, 0, 0), vop(op, 3, 1, 1)]
    run(b, [*lines, sqv(2, 0x100), sqv(3, 0x110)])
    assert lanes(b, 0x100) == R8000, "even vs"
    assert lanes(b, 0x110) == R8000, "odd vs"


# -- VMACQ: op_vmacq.rs ---------------------------------------------------------------------

VMACQ_MID_TOP = (
    0x0000_0000, 0x0000_001F, 0x0000_0020, 0x0000_0040, 0x0000_0060, 0x0000_FFDF,
    0x0000_FFE0, 0x0000_FFE1, 0x0001_0000, 0x0001_001F, 0x0001_0020, 0x0001_0021,
    0x0001_0021, 0x7001_0020, 0x7001_0040, 0x7001_0060, 0x7000_0000, 0x7000_0020,
    0x7FFF_FFA0, 0x7FFF_FFB0, 0x7FFF_FFC0, 0x7FFF_FFD0, 0x7FFF_FFE0, 0x7FFF_FFF0,
    0x8000_0000, 0x8000_0020, 0x8000_0040, 0x8000_0060, 0xC000_0020, 0xC000_0040,
    0xC000_0060, 0xC001_0000, 0xC001_0019, 0xC001_0020, 0xC001_0021, 0xFFFF_FFA0,
    0xFFFF_FFB0, 0xFFFF_FFC0, 0xFFFF_FFD0, 0xFFFF_FFE0, 0xFFFF_FFF0, 0xFFFF_FFFF,
)  # fmt: skip
VMACQ_LOW = (0x00, 0x11, 0x22, 0x44, 0x88, 0x0F, 0xF0, 0xFF)


def vmacq_model(acc: int) -> tuple[int, int]:
    """op_vmacq's model, restated: a = the accumulator (signed 48 bits); when bit 21 is
    clear, a moves by 0x20_0000 towards zero (by the sign of a >> 22; not at all when that
    is 0); the result is a >> 17 signed-clamped, low four bits cleared."""
    a = acc - ((acc & (1 << 47)) << 1)
    if not a & 0x20_0000:
        if (a >> 22) < 0:
            a += 0x20_0000
        elif (a >> 22) > 0:
            a -= 0x20_0000
    v = a >> 17
    v = 0x8000 if v < -32768 else 0x7FFF if v > 32767 else v & 0xFFFF
    return v & 0xFFF0, a & 0xFFFF_FFFF_FFFF


def test_vmacq_moves_the_accumulator_by_32_and_clamps_at_bit_17():
    """TEST ROM op_vmacq "VMACQ": 42 accumulator values (ACCUM_HI:ACCUM_MD broadcast,
    ACCUM_LO a different value per lane, set directly: the original's macro needs rung 4),
    vs, vt and e arbitrary (ignored: the original draws them at random); the model above."""
    vectors = random.Random(43)
    for mid_top in VMACQ_MID_TOP:
        b = Board()
        rsp: RSP = b.rsp
        rsp.acc[:] = [(mid_top << 16) | low for low in VMACQ_LOW]
        before = list(rsp.acc)
        vs, vt, e = vectors.randrange(32), vectors.randrange(32), vectors.randrange(16)
        run(b, [f"vmacq $v03, $v{vs:02d}, $v{vt:02d}, e(#{e})", sqv(3, 0x100)])
        for i in range(8):
            result, acc = vmacq_model(before[i])
            assert (lanes(b, 0x100)[i], rsp.acc[i]) == (result, acc), f"{mid_top:#x} lane {i}"


# -- VSAR: op_vsar.rs -----------------------------------------------------------------------


def test_vsar_reads_one_slice_and_zero_for_other_elements():
    """TEST ROM op_vsar "VSAR": after VMULF v1 x v2, VSAR with e = 0..14 into a register
    filled with junk: e = 8 ACCUM_HI, 9 ACCUM_MD, 10 ACCUM_LO, every other e zeros; the
    accumulator is not changed by VSAR (each e reads the same VMULF result)."""
    b = Board()
    put(b, 0x00, vec([0xEEEE, 0xFFFF, 0xDDDD, 0xCCCC, 0xBBBB, 0xAAAA, 0x9999, 0x8888]))
    put(b, 0x10, vec([0x0010, 0x0001, 0xFFF1, 0x0200, 0xF1E2, 0x0810, 0x7FFF, 0x8100]))
    put(b, 0x20, vec([0x0020, 0x0002, 0xFFF2, 0x0300, 0xF2E2, 0x0820, 0x7FFF, 0x8200]))
    put(b, 0x30, vec([0x0030, 0x0003, 0xFFF3, 0x0400, 0xF3E2, 0x0830, 0x7FFF, 0x8300]))
    lines = [lqv(0, 0), lqv(1, 0x10), lqv(2, 0x20), lqv(3, 0x30), vop("vmulf", 4, 2, 1)]
    for e in range(15):
        lines += [lqv(5 + e, 0), f"vsar $v{5 + e:02d}, $v00, $v00, e(#{e})"]
        lines += [sqv(5 + e, 0x100 + 16 * e)]
    run(b, lines)
    expected = {
        9: (0x0000, 0x0000, 0x0000, 0x000C, 0x0172, 0x0083, 0x7FFE, 0x7D04),
        10: (0x8400, 0x8004, 0x81A4, 0x8000, 0xDB08, 0x8400, 0x8002, 0x8000),
    }
    for e in range(15):
        assert lanes(b, 0x100 + 16 * e) == expected.get(e, (0,) * 8), f"e={e}"


# -- the stress tests' models: stresstests.rs -----------------------------------------------

M48 = (1 << 48) - 1


def s16(v: int) -> int:
    return v - ((v & 0x8000) << 1)


def s48(v: int) -> int:
    return v - ((v & (1 << 47)) << 1)


def _signed(v: int) -> int:
    return 0x7FFF if v > 32767 else 0x8000 if v < -32768 else v & 0xFFFF


def _low(acc: int) -> int:
    return 0xFFFF if acc > 0x7FFF_FFFF else 0 if acc < -0x8000_0000 else acc & 0xFFFF


def _unsigned(acc: int) -> int:
    return 0 if acc < 0 else 0xFFFF if acc >= 1 << 31 else acc >> 16


#: stresstests.rs's ``cpu_computer`` per instruction, restated: (a = vs lane, b = vt lane,
#: the previous accumulator, stored in 48 bits and sign-extended) -> (result, the new
#: accumulator before it is stored in 48 bits).
STRESS_MODELS = {
    "vmulf": lambda a, b, _: _r(_signed((s16(a) * s16(b) * 2 + 0x8000) >> 16),
                                s16(a) * s16(b) * 2 + 0x8000),
    "vmulu": lambda a, b, _: _r(_unsigned(s16(a) * s16(b) * 2 + 0x8000),
                                s16(a) * s16(b) * 2 + 0x8000),
    "vmudl": lambda a, b, _: _r((a * b) >> 16, (a * b) >> 16),
    "vmudh": lambda a, b, _: _r(_signed(s16(a) * s16(b)), (s16(a) * s16(b)) << 16),
    "vmudm": lambda a, b, _: _r(((s16(a) * b) >> 16) & 0xFFFF, s16(a) * b),
    "vmudn": lambda a, b, _: _r((a * s16(b)) & 0xFFFF, a * s16(b)),
    "vmulq": lambda a, b, _: _q((s16(a) * s16(b)) << 16),
    "vmacf": lambda a, b, acc: _r(_signed(_i32((acc + s16(a) * s16(b) * 2) >> 16)),
                                  acc + s16(a) * s16(b) * 2),
    "vmacu": lambda a, b, acc: _r(_unsigned(acc + s16(a) * s16(b) * 2),
                                  acc + s16(a) * s16(b) * 2),
    "vmadl": lambda a, b, acc: _r(_low(acc + ((a * b) >> 16)), acc + ((a * b) >> 16)),
    "vmadh": lambda a, b, acc: _r(_signed(_i32((acc + ((s16(a) * s16(b)) << 16)) >> 16)),
                                  acc + ((s16(a) * s16(b)) << 16)),
    "vmadm": lambda a, b, acc: _r(_signed((acc + s16(a) * b) >> 16), acc + s16(a) * b),
    "vmadn": lambda a, b, acc: _r(_low(acc + a * s16(b)), acc + a * s16(b)),
}  # fmt: skip


def _r(result: int, acc: int) -> tuple[int, int]:
    return result, acc


def _i32(v: int) -> int:
    """The models' ``as i32``: the low 32 bits, signed (VMACF's and VMADH's clamp input,
    so bits 47-16 of the sum: the clamp sees the accumulator wrapped at 48 bits)."""
    return (v & 0xFFFF_FFFF) - ((v & 0x8000_0000) << 1)


def _q(p: int) -> tuple[int, int]:
    """VMULQ's model: + 0x1F0000 when negative; result a >> 17 clamped, & 0xFFF0."""
    a = p + (0x1F_0000 if p < 0 else 0)
    v = a >> 17
    return (0x8000 if v < -32768 else 0x7FFF if v > 32767 else v & 0xFFFF) & 0xFFF0, a


EDGES = (0x0000, 0x0001, 0x0002, 0x3FFF, 0x4000, 0x7FFE, 0x7FFF, 0x8000, 0x8001, 0xC000,
         0xFFFE, 0xFFFF)  # fmt: skip


def stress_bases() -> tuple[list[int], list[int]]:
    """a bases (eight consecutive lanes from each) and b bases (32 consecutive steps from
    each): the ends of every range, then a fixed pseudo-random sample."""
    sample = random.Random(0x5EED)
    a_bases = [0x0000, 0x3FFC, 0x7FF8, 0x7FFC, 0x8000, 0xBFFC, 0xFFF8]
    a_bases += [sample.randrange(0, 0x10000, 8) for _ in range(9)]
    b_bases = [0x0000, 0x3FF0, 0x7FF0, 0x8000, 0xBFF0, 0xFFE0]
    b_bases += [sample.randrange(0, 0x10000 - 32) for _ in range(6)]
    return a_bases, b_bases


@pytest.mark.parametrize("op", sorted(STRESS_MODELS))
def test_stress_models(op):
    """TEST ROM stresstests.rs, the instruction with vs = v0 = eight consecutive a, vt = v1
    = one b broadcast (``e`` none), b counting up 32 times with the accumulator carried
    (reset to 0 per batch, as the original's VXOR + VMUDN does), each step's result and
    accumulator compared with the original's model (on every a, b pair on a console; here
    on the sample of ``stress_bases`` plus every pair of ``EDGES``)."""
    model = STRESS_MODELS[op]
    rsp = Board().rsp
    rsp.imem[0:4] = assemble(vop(op, 3, 0, 1)).to_bytes(4, "big")
    a_bases, b_bases = stress_bases()
    batches = [(a, b, 32) for a in a_bases for b in b_bases]
    batches += [(a, b, 1) for a in EDGES for b in EDGES]  # one lane per edge pair
    for a_base, b_base, steps in batches:
        rsp.acc[:] = [0] * 8
        model_acc = [0] * 8
        a_lanes = [(a_base + i) & 0xFFFF for i in range(8)]
        rsp.vr[0][:] = a_lanes
        for k in range(steps):
            b = (b_base + k) & 0xFFFF
            rsp.vr[1][:] = [b] * 8
            rsp.set_pc(0)
            rsp.step()
            for i in range(8):
                result, new = model(a_lanes[i], b, s48(model_acc[i]))
                model_acc[i] = new & M48
                assert (rsp.vr[3][i], rsp.acc[i]) == (result, model_acc[i]), (
                    f"{op} a={a_lanes[i]:#06x} b={b:#06x} step {k}"
                )
