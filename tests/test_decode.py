# SPDX-License-Identifier: MIT
"""Rung 0: the decode table is the transcription's, and every encoding decodes as it says.

The reference here is independent of the generator: a word matches a row when each
``0``/``1`` character of the row's transcribed pattern (tests/opcode_rows.py) equals the
word's bit, read character by character. The table's masks (``_decode.py``) and the
decoder (``decode.py``) are checked against it.

"Every encoding" is covered without running 2^32 words: decode reads, for a word with
primary opcode p, only the bits its group of rows selects on (their masks' union). The
tests check that claim, then enumerate every primary opcode and every value of its group's
selecting bits, each with random fill elsewhere.
"""

import random
import subprocess
import sys
from itertools import combinations
from pathlib import Path

import pytest

from opcode_rows import PAGES, ROWS
from rsp_python._decode import FORMS
from rsp_python.decode import BY_MNEMONIC, BY_PRIMARY, decode

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"r3", "shift", "shiftv", "jr", "jalr", "break", "imm_s", "imm_u", "lui", "br1",
         "br2", "jump", "mem", "cop0", "mvec", "mctl", "vcomp", "vsar", "vlane", "vls1", "vls2",
         "vls4", "vls8", "vls16"}  # fmt: skip


def pattern_matches(pattern: str, word: int) -> bool:
    """The independent reading: each 0/1 character against the word's bit."""
    compact = pattern.replace(" ", "")
    return all(c not in "01" or ((word >> (31 - i)) & 1) == int(c) for i, c in enumerate(compact))


def reference(word: int) -> list[str]:
    return [row.mnemonic for row in ROWS if pattern_matches(row.pattern, word)]


def test_generated_table_is_current():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_decode.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_one_form_per_row_in_order():
    assert [f.mnemonic for f in FORMS] == [r.mnemonic for r in ROWS]
    assert len(FORMS) == 140


def test_rows_are_well_formed():
    for row, form in zip(ROWS, FORMS, strict=True):
        compact = row.pattern.replace(" ", "")
        assert len(compact) == 32, row.mnemonic
        assert set(compact) <= set("01zbdefkstz"), row.mnemonic
        assert row.kind in KINDS, row.mnemonic
        assert row.page in PAGES, row.mnemonic
        assert form.mask & form.zero == 0, row.mnemonic
        assert form.match & ~form.mask == 0, row.mnemonic
        assert form.mask >> 26 == 63, f"{row.mnemonic}: the primary opcode always selects"


def test_names_are_unique():
    assert len({f.mnemonic for f in FORMS}) == len(FORMS)
    assert len({f.handler for f in FORMS}) == len(FORMS)
    assert len(BY_MNEMONIC) == len(FORMS)


def test_no_two_rows_overlap():
    """Two rows overlap when some word satisfies both: they agree on their common bits."""
    for a, b in combinations(FORMS, 2):
        common = a.mask & b.mask
        assert (a.match ^ b.match) & common, f"{a.mnemonic} and {b.mnemonic} overlap"


def test_each_row_decodes_to_itself():
    rng = random.Random(0)
    for form in FORMS:
        for _ in range(64):
            word = form.match | (rng.getrandbits(32) & ~form.mask)
            assert decode(word) is form, f"{form.mnemonic}: {word:08x}"
            assert reference(word) == [form.mnemonic]


def _selector_bits(primary: int) -> int:
    """The bits, beyond the primary opcode, that the group's rows select on."""
    union = 0
    for form in BY_PRIMARY[primary]:
        union |= form.mask
    return union & 0x03FFFFFF


def _values(mask: int):
    """Every value of the bits in ``mask`` (each a word with only those bits)."""
    positions = [i for i in range(32) if mask >> i & 1]
    for n in range(1 << len(positions)):
        yield sum(((n >> k) & 1) << p for k, p in enumerate(positions))


def test_every_encoding_decodes_as_the_tables_say():
    """All 2^32 words, by class: (primary opcode, value of the group's selecting bits)."""
    rng = random.Random(1)
    classes = defined = 0
    for primary in range(64):
        selector = _selector_bits(primary)
        assert bin(selector).count("1") <= 11, primary  # COP2: 25-21 and 5-0
        for value in _values(selector):
            classes += 1
            base = primary << 26 | value
            free = ~(0xFC000000 | selector) & 0xFFFFFFFF
            words = [base, base | free] + [base | (rng.getrandbits(32) & free) for _ in range(3)]
            outcomes = set()
            for word in words:
                expected = reference(word)
                assert len(expected) <= 1, f"{word:08x}: {expected}"
                form = decode(word)
                assert (form.mnemonic if form else None) == (expected[0] if expected else None)
                outcomes.add(form.mnemonic if form else None)
            # Only the selecting bits decide: the free bits never change the row.
            assert len(outcomes) == 1, f"{base:08x}: {outcomes}"
            defined += outcomes != {None}
    # Recorded in docs/status.md: the classes enumerated and how many decode to a row.
    assert (classes, defined) == (EXPECTED_CLASSES, EXPECTED_DEFINED)


# 64 primaries: 60 with no sub-selector (1 class each) + SPECIAL (64 functs) + REGIMM (32 rt
# values) + COP0 (32 rs values) + COP2 (rs 25-21 x funct 5-0: 2048) + LWC2, SWC2 (32
# opcodes each), less the 6 primaries counted twice above.
EXPECTED_CLASSES = 58 + 64 + 32 + 32 + 2048 + 32 + 32
# Defined: 23 rows on their primary opcode alone + 19 SPECIAL + 4 REGIMM + 2 COP0 + COP2
# (4 moves x the 64 values of bits 5-0, which the vector rows select on and the moves
# ignore; 64 vector opcodes x the 16 values of bits 24-21, which the vector rows ignore)
# + 12 LWC2 + 12 SWC2.
EXPECTED_DEFINED = 23 + 19 + 4 + 2 + 4 * 64 + 64 * 16 + 12 + 12


def test_undefined_examples():
    """A few words the tables leave undefined: decode says so."""
    for word in (
        0x00000018,  # SPECIAL MULT (CPU Core: no multiply unit)
        0x0000000C,  # SPECIAL SYSCALL (no exceptions)
        0x00000036,  # SPECIAL TNE (no traps; nemu64-test's emulator hook ``emux``)
        0x50000000,  # BEQL (no branch-likely)
        0x88000000,  # LWL
        0xDC000000,  # LD
        0x44000000,  # COP1
        0x48200000,  # COP2 rs=00001 (DMFC: no 64-bit moves)
    ):
        assert decode(word) is None, f"{word:08x}"
    assert decode(0x48400000).mnemonic == "CFC2"  # rs=00010
    assert decode(0x49000000) is None  # COP2 rs=01000 (BC2: not on the RSP's tables)
    assert decode(0xC8006000) is None  # LWC2 opcode 0x0C
    assert decode(0xE800F800) is None  # SWC2 opcode 0x1F


@pytest.mark.parametrize("form", FORMS, ids=lambda f: f.mnemonic)
def test_handler_and_module_named(form):
    assert form.handler == "_op_" + form.mnemonic.lower()
    assert form.module == "scalar.py" or form.module.startswith("vector/")
    assert 1 <= form.rung <= 5
