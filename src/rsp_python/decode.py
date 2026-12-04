# SPDX-License-Identifier: MIT
"""Decode: which row of the decode table a 32-bit instruction word is, and its fields.

The table is ``_decode.py`` (generated from the transcription in tests/opcode_rows.py).
A row matches when the word's selecting bits equal its pattern's (``word & mask ==
match``). Rows never overlap (tests/test_decode.py checks every pair), so at most one
matches. Decode never looks at operand fields or should-be-zero bits.

Field positions (DOC: n64brew "MIPS III instructions" rev 4574 for the scalar formats;
"Reality Signal Processor/CPU Core" rev 5539, the field tables of "Loads and stores",
"Single-lane instructions", "Computational instructions" and "VU/SU Moves"):

====================  =======  =========================================================
field                 bits     used by
====================  =======  =========================================================
primary opcode        31-26    every word
``rs`` / ``base``     25-21    scalar; vector loads and stores (``base``)
``rt`` / ``vt``       20-16    scalar; COP2 moves (``rt``); vector (``vt``)
``rd`` / ``vs``       15-11    scalar; COP0/COP2 moves (``rd``/``vs``); vector (``vs``,
                               or ``vd_elem`` in the single-lane group); the vector
                               load/store opcode
``sa`` / ``vd``       10-6     shifts; vector (``vd``)
``funct``             5-0      SPECIAL; vector opcode
element (COP2 ops)    24-21    vector computational, select: the broadcast modifier;
                               single-lane: ``vt_elem``
element (loads)       10-7     vector loads and stores (a byte index); MFC2/MTC2
                               (``vs_elem``, a byte index)
offset (loads)        6-0      vector loads and stores: signed, scaled by the access
immediate             15-0     I-type; branch offsets (in instructions)
target                25-0     J, JAL (in instructions)
code                  25-6     BREAK
====================  =======  =========================================================
"""

from rsp_python._decode import FORMS, Form

#: The rows, grouped by primary opcode (bits 31-26): decode scans only its group.
BY_PRIMARY: tuple[tuple[Form, ...], ...] = tuple(
    tuple(form for form in FORMS if form.match >> 26 == primary) for primary in range(64)
)

#: Each mnemonic's row (mnemonics are unique across the table).
BY_MNEMONIC: dict[str, Form] = {form.mnemonic: form for form in FORMS}


def decode(word: int) -> Form | None:
    """The row ``word`` decodes to, or ``None`` for an undefined encoding."""
    for form in BY_PRIMARY[word >> 26]:
        if word & form.mask == form.match:
            return form
    return None


def rs(word: int) -> int:
    """Bits 25-21: ``rs``, a load's or store's ``base``, a COP move's sub-opcode."""
    return (word >> 21) & 31


def rt(word: int) -> int:
    """Bits 20-16: ``rt``, or the vector register ``vt``."""
    return (word >> 16) & 31


def rd(word: int) -> int:
    """Bits 15-11: ``rd``, COP0's register, COP2's ``vs``, or ``vd_elem``."""
    return (word >> 11) & 31


def sa(word: int) -> int:
    """Bits 10-6: a shift amount, or the vector register ``vd``."""
    return (word >> 6) & 31


def funct(word: int) -> int:
    """Bits 5-0: SPECIAL's function, or the vector unit's opcode."""
    return word & 63


def imm16(word: int) -> int:
    """Bits 15-0, unsigned."""
    return word & 0xFFFF


def simm16(word: int) -> int:
    """Bits 15-0, sign-extended."""
    return (word & 0xFFFF) - ((word & 0x8000) << 1)


def target(word: int) -> int:
    """Bits 25-0: J's and JAL's target, in instructions."""
    return word & 0x3FFFFFF


def code(word: int) -> int:
    """Bits 25-6: BREAK's code field."""
    return (word >> 6) & 0xFFFFF


def vector_element(word: int) -> int:
    """Bits 24-21: the broadcast modifier, or the single-lane group's ``vt_elem``."""
    return (word >> 21) & 15


def ls_opcode(word: int) -> int:
    """Bits 15-11: a vector load's or store's opcode."""
    return (word >> 11) & 31


def ls_element(word: int) -> int:
    """Bits 10-7: a vector load's or store's (or MFC2/MTC2's) byte index."""
    return (word >> 7) & 15


def ls_offset(word: int) -> int:
    """Bits 6-0, sign-extended: a vector load's or store's offset, before scaling."""
    return (word & 0x7F) - ((word & 0x40) << 1)
