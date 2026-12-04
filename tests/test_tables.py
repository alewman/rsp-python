# SPDX-License-Identifier: MIT
"""Rung 0: the transcription (tests/opcode_rows.py) against the pinned wiki revisions.

Reads ``reference/wiki/`` (``python -I scripts/fetch_references.py``; git-ignored, so
these tests skip when it is absent) and checks, row by row:

- each ``MIPS3`` row's pattern, with ``z`` read as ``0``, is one of the patterns
  "MIPS III instructions" rev 4574 gives that mnemonic;
- each ``CORE`` row's number is the one "Reality Signal Processor/CPU Core" rev 5539 gives,
  except where the row records a contradiction (SWV), and then the page still says what
  the note says it says;
- each ``NEMU`` row is absent from the page's tables (so citing nemu64-test for it is
  honest);
- the instructions the CPU Core page says the RSP lacks have no row.

The fetch script checks each page's SHA-256 against its pin, so the text read here is the
pinned revision's.
"""

import re
from pathlib import Path

import pytest

from opcode_rows import ROWS

WIKI = Path(__file__).resolve().parents[1] / "reference" / "wiki"
MIPS3 = WIKI / "MIPS_III_instructions.wiki"
CORE = WIKI / "Reality_Signal_Processor--CPU_Core.wiki"

pytestmark = pytest.mark.skipif(
    not (MIPS3.exists() and CORE.exists()),
    reason="reference/wiki not fetched (python -I scripts/fetch_references.py)",
)


def mips3_patterns() -> dict[str, list[str]]:
    """Mnemonic -> the instruction-word patterns of its ``| NAME | ... | pattern`` lines."""
    out: dict[str, list[str]] = {}
    for line in MIPS3.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) == 5 and cells[0] == "" and re.fullmatch(r"[A-Z0-9z]+", cells[1]):
            out.setdefault(cells[1], []).append(cells[4].replace(" ", ""))
    return out


def core_numbers() -> dict[str, list[int]]:
    """Name -> every number a CPU Core table row gives it (``|0xNN`` then ``|<code>..``)."""
    text = CORE.read_text(encoding="utf-8")
    out: dict[str, list[int]] = {}
    pattern = re.compile(r"^\|\s*(0x[0-9A-Fa-f]+)\s*\n\|\s*((?:<code>\w+</code>[\s/]*)+)", re.M)
    for match in pattern.finditer(text):
        for name in re.findall(r"<code>(\w+)</code>", match.group(2)):
            out.setdefault(name.upper(), []).append(int(match.group(1), 16))
    return out


def row_number(row) -> int:
    """The number a CORE table would give the row: its sub-opcode field."""
    compact = row.pattern.replace(" ", "")
    if compact.startswith(("110010", "111010")):  # LWC2/SWC2: opcode, bits 15-11
        return int(compact[16:21], 2)
    if compact[6] == "1":  # COP2 vector: opcode, bits 5-0
        return int(compact[26:32], 2)
    return int(compact[6:11], 2)  # COP2 moves: bits 25-21


def test_mips3_rows_match_the_page():
    patterns = mips3_patterns()
    rows = [r for r in ROWS if r.page == "MIPS3"]
    assert len(rows) == 46 + 2  # the scalar unit, MFC0 and MTC0
    for row in rows:
        ours = row.pattern.replace(" ", "").replace("z", "0")
        name = {"MFC0": "MFCz", "MTC0": "MTCz"}.get(row.mnemonic, row.mnemonic)
        theirs = [p.replace("xx", "00") for p in patterns.get(name, [])]
        assert ours in theirs, f"{row.mnemonic}: {ours} not in {theirs}"


def test_core_rows_match_the_page():
    numbers = core_numbers()
    rows = [r for r in ROWS if r.page == "CORE"]
    assert len(rows) == 4 + 23 + 39  # moves; loads and stores less LWV; 64 vector less 25
    for row in rows:
        given = numbers.get(row.mnemonic)
        assert given, f"{row.mnemonic} is not in the page's tables"
        if row.mnemonic == "SWV":
            continue  # the recorded contradiction, below
        assert row_number(row) in given, f"{row.mnemonic}: {row_number(row):#x} vs {given}"


def test_nemu_rows_are_not_on_the_page():
    numbers = core_numbers()
    rows = [r for r in ROWS if r.page == "NEMU"]
    assert len(rows) == 25 + 1  # 25 vector opcodes and LWV
    for row in rows:
        assert row.mnemonic not in numbers, f"{row.mnemonic} is on the page: cite it"


def test_swv_contradiction_is_as_recorded():
    """The page gives swv 0x01, lsv/ssv's number; the row takes 0x0A and says why."""
    numbers = core_numbers()
    assert numbers["SWV"] == [0x01]
    assert 0x01 in numbers["SSV"]
    (swv,) = (r for r in ROWS if r.mnemonic == "SWV")
    assert row_number(swv) == 0x0A
    assert "Contradiction" in swv.note and "HYPOTHESIS" in swv.note


def test_lrv_contradiction_is_as_recorded():
    text = CORE.read_text(encoding="utf-8")
    assert "addr = end & ~16" in text
    (lrv,) = (r for r in ROWS if r.mnemonic == "LRV")
    assert "~16" in lrv.note and "~15" in lrv.note and "HYPOTHESIS" in lrv.note


def test_missing_opcodes_have_no_row():
    """CPU Core, "Missing opcodes": named there, absent here."""
    text = CORE.read_text(encoding="utf-8")
    missing = ["MULT", "MULTU", "DIV", "DIVU", "MFHI", "MFLO", "MTHI", "MTLO", "DADDIU",
               "DSRL", "LD", "SD", "LDL", "SDL", "LWL", "LWR", "SWL", "SWR", "SYSCALL",
               "TGE", "TLT", "BEQL", "BLEZL"]  # fmt: skip
    ours = {r.mnemonic for r in ROWS}
    for name in missing:
        assert name in text, f"{name} is not named on the page"
        assert name not in ours, f"{name} has a row"
