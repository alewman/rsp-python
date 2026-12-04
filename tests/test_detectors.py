# SPDX-License-Identifier: MIT
"""Rung 0: the decode table against two assemblers' encodings (detectors, not judges).

- **nemu64-test** ``src/rsp/rsp_assembler.rs`` at 9a8b9f7 (MIT, Copyright (c) 2021
  lemmy-64): each ``write_<name>`` function and the enum values it encodes with (``OP``,
  ``SpecialOP``, ``RegimmOP``, ``CP0OP``, ``CP2OP``, ``WC2OP``, ``VectorOp``). Read for its
  encodings only; nothing of it is copied here (the parsing below is ours).
- **libdragon** ``include/rsp.inc`` at e356bf3 (Unlicense): its ``makeOpInstruction``,
  ``makeSingleLaneInstruction``, ``makeVrndpOp``, ``makeLs*Instruction`` and ``makeMxc2Op``
  lines, and the ``vectorOp`` lines of ``vnop`` and ``vsar``.

For each instruction an assembler names, the word its selecting fields make (operands
zero) must decode to the row of the same name. Agreement is two assemblers' word against
the wiki's tables: both assemblers' encodings run on hardware (nemu64-test's verdicts, and
libdragon's microcode), so a disagreement would point at the table. It is still not a
hardware measurement of decode.

Skipped when ``reference/src`` is not fetched (``python -I scripts/fetch_references.py``).
"""

import re
from pathlib import Path

import pytest

from rsp_python._decode import FORMS
from rsp_python.decode import decode

SRC = Path(__file__).resolve().parents[1] / "reference" / "src"
NEMU = SRC / "nemu64-test" / "src" / "rsp" / "rsp_assembler.rs"
LIBDRAGON = SRC / "libdragon" / "include" / "rsp.inc"

#: nemu64-test helpers that are not instructions of their own name.
NEMU_ALIASES = {
    "bgtz_backwards": "BGTZ",  # BGTZ to an earlier label
    "ctc2_any_index": "CTC2",
    "cfc2_any_index": "CFC2",
    "vsar_any_index": "VSAR",
}
#: nemu64-test encodings that are not RSP instructions: decode must call them undefined.
NEMU_UNDEFINED = {
    "emux": "SPECIAL function 54 (TNE): the test's own emulator hook, not in the RSP's set",
}


def _enums(text: str) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for name, body in re.findall(r"enum (\w+) \{(.*?)\n\}", text, re.S):
        out[name] = {k: int(v, 0) for k, v in re.findall(r"^\s*(\w+) = (\w+),", body, re.M)}
    return out


def nemu64_words() -> dict[str, int]:
    """write_<name> -> the word its selecting fields make, operands zero."""
    text = NEMU.read_text(encoding="utf-8")
    enums = _enums(text)
    op, cp2 = enums["OP"], enums["CP2OP"]
    out: dict[str, int] = {}
    for name, body in re.findall(r"pub fn write_(\w+)\(.*?\{(.*?)\n    \}", text, re.S):
        call = re.search(r"self\.write_(\w+)\(\s*(\w+)::(\w+)(?:,\s*(\w+)::(\w+))?", body)
        if name == "emux":
            out[name] = 54
            continue
        if not call:
            continue  # pseudo-instructions built from others (li, nop)
        how, _enum, member, _enum2, member2 = call.groups()
        if how in ("main_immediate", "main_jump"):
            word = op[member] << 26
        elif how == "special":
            word = enums["SpecialOP"][member]
        elif how == "regimm":
            word = op["REGIMM"] << 26 | enums["RegimmOP"][member] << 16
        elif how == "cop0":
            word = op["COP0"] << 26 | enums["CP0OP"][member] << 21
        elif how == "cop2":
            word = op["COP2"] << 26 | cp2[member] << 21
        elif how == "wc2":
            word = op[member] << 26 | enums["WC2OP"][member2] << 11
        elif how in ("vector", "vector_e"):
            word = op["COP2"] << 26 | cp2["VECTOR"] << 21 | enums["VectorOp"][member]
        else:
            continue  # write_ctc2 -> write_ctc2_any_index and the like: counted there
        out[name] = word
    return out


def libdragon_words() -> dict[str, int]:
    """Instruction name -> the word its selecting fields make, operands zero."""
    text = LIBDRAGON.read_text(encoding="utf-8")
    cop2, vector = 0x12 << 26, 0x12 << 26 | 1 << 25
    out: dict[str, int] = {}
    for name, value in re.findall(r"^makeOpInstruction (\w+), (0b[01]+)", text, re.M):
        out[name] = vector | int(value, 0)
    for name, value in re.findall(r"^makeSingleLaneInstruction (\w+), (0b[01]+)", text, re.M):
        out[name] = vector | int(value, 0)
    for name, value, flag in re.findall(r"^makeVrndpOp (\w+),\s*(0b[01]+), (\d)", text, re.M):
        out[name] = vector | int(flag) << 11 | int(value, 0)  # the flag is the vs field
    for mode, name, value in re.findall(
        r"^makeLsInstruction\w+ (load|store), \w+, (\w+), (0b[01]+)", text, re.M
    ):
        out[name] = (0x32 if mode == "load" else 0x3A) << 26 | int(value, 0) << 11
    for name, value in re.findall(r"^makeMxc2Op (\w+), (0x[0-9a-fA-F]+)", text, re.M):
        out[name] = cop2 | int(value, 0) << 21
    vnop = re.search(r"\.macro vnop\n\s*vectorOp (0b[01]+)", text)
    vsar = re.search(r"\.macro vsarInternal.*?vectorOp (0b[01]+)", text, re.S)
    assert vnop and vsar
    out["vnop"] = vector | int(vnop.group(1), 0)
    out["vsar"] = vector | int(vsar.group(1), 0) | 8 << 21  # COP2_ACC_HI in the element
    return out


@pytest.mark.skipif(not NEMU.exists(), reason="nemu64-test not fetched")
def test_nemu64_test_encodings_decode_to_their_names():
    words = nemu64_words()
    agree = []
    for name, word in sorted(words.items()):
        form = decode(word)
        if name in NEMU_UNDEFINED:
            assert form is None, f"{name}: {word:08x} decodes to {form and form.mnemonic}"
            continue
        expected = NEMU_ALIASES.get(name, name.upper())
        assert form is not None, f"{name}: {word:08x} is undefined here"
        assert form.mnemonic == expected, f"{name}: {word:08x} decodes to {form.mnemonic}"
        agree.append(expected)
    # Recorded in docs/status.md: nemu64-test's assembler writes every row of the table.
    assert set(agree) == {f.mnemonic for f in FORMS}
    assert len(set(agree)) == 140


@pytest.mark.skipif(not LIBDRAGON.exists(), reason="libdragon not fetched")
def test_libdragon_encodings_decode_to_their_names():
    words = libdragon_words()
    for name, word in sorted(words.items()):
        form = decode(word)
        expected = {"vrndn16": "VRNDN", "vrndp16": "VRNDP"}.get(name, name.upper())
        assert form is not None, f"{name}: {word:08x} is undefined here"
        assert form.mnemonic == expected, f"{name}: {word:08x} decodes to {form.mnemonic}"
    # Recorded in docs/status.md: libdragon's 32 computational and select instructions, 7
    # single-lane, 4 rounding forms (vrndn, vrndn16, vrndp, vrndp16), 23 loads and stores
    # (no lwv), mfc2 and mtc2, vnop and vsar.
    assert len(words) == 32 + 7 + 4 + 23 + 2 + 2, len(words)
