# SPDX-License-Identifier: MIT
"""Rung 0: the disassembler and assembler are inverses, and the syntax says what it should.

Round trip: ``assemble(disassemble(w)) == w`` for every row with random operands and
random should-be-zero bits, for random words (most undefined), and with ``pc`` comments.
Then a few lines checked by hand against the wiki's examples and the field tables.
"""

import random

import pytest

from rsp_python._decode import FORMS
from rsp_python.decode import decode
from rsp_python.disasm import assemble, disassemble


@pytest.mark.parametrize("form", FORMS, ids=lambda f: f.mnemonic)
def test_round_trip_every_row(form):
    rng = random.Random(form.mnemonic)
    words = [form.match, form.match | (0xFFFFFFFF & ~form.mask)]
    words += [form.match | (rng.getrandbits(32) & ~form.mask) for _ in range(300)]
    for word in words:
        text = disassemble(word)
        assert assemble(text) == word, f"{word:08x} -> {text!r}"
        assert assemble(disassemble(word, pc=rng.randrange(0, 0x1000, 4))) == word


def test_round_trip_random_words():
    rng = random.Random(2026_12_04)
    undefined = 0
    for _ in range(50_000):
        word = rng.getrandbits(32)
        text = disassemble(word)
        assert assemble(text) == word, f"{word:08x} -> {text!r}"
        undefined += text.startswith(".word")
    assert undefined > 0


def test_should_be_zero_bits_are_printed_and_kept():
    word = 0x00851021 | 0x1F << 6  # ADDU with sa = 31
    assert decode(word).mnemonic == "ADDU"
    assert disassemble(word) == "addu $v0, $a0, $a1 {z:0x000007c0}"
    assert assemble("addu $v0, $a0, $a1 {z:0x000007c0}") == word


@pytest.mark.parametrize(
    ("text", "word"),
    [
        # Scalar forms (MIPS III instructions rev 4574 patterns).
        ("addu $v0, $a0, $a1", 0x00851021),
        ("sll $zero, $zero, 0", 0x00000000),
        ("srav $t0, $t1, $t2", 0x01494007),
        ("jr $ra", 0x03E00008),
        ("jalr $ra, $t0", 0x0100F809),
        ("break", 0x0000000D),
        ("addiu $sp, $sp, -16", 0x27BDFFF0),
        ("ori $t0, $zero, 0xffff", 0x3408FFFF),
        ("lui $at, 0x8000", 0x3C018000),
        ("beq $zero, $zero, -1", 0x1000FFFF),
        ("bgezal $s0, +4", 0x06110004),
        ("j 0x0000ffc", 0x080003FF),
        ("lw $t2, -0x4($a0)", 0x8C8AFFFC),
        ("mtc0 $t0, $c4", 0x40882000),
        # COP2 moves: vs_elem is a byte index (CPU Core: "mtc2 a1, $v04,e(4)" is vs_elem 8).
        ("mtc2 $a1, $v04[8]", 0x48852400),
        ("cfc2 $t0, $vcc", 0x48480800),
        # Loads and stores: element is a byte index, offset in bytes (the field x scale).
        ("lqv $v08, 0x0($s0)", 0xCA082000),
        ("lrv $v00, 0x10($a0)", 0xC8802801),
        ("lsv $v01[4], 0x2($s0)", 0xCA010A01),
        ("swv $v03, -0x10($zero)", 0xE803507F),
        ("ltv $v08[2], 0x0($s1)", 0xCA285900),
        # Computational: broadcast names (CPU Core, "Broadcast modifier").
        ("vaddc $v01, $v01, $v04, e(1)", 0x4B240854),
        ("vmulf $v00, $v01, $v02, e(0q)", 0x4A420800),
        ("vxor $v00, $v00, $v00", 0x4A00002C),
        ("vsar $v05, $v00, $v00, e(#8)", 0x4B00015D),
        # Single-lane: CPU Core's example ``vmov $v01, e(4), $v05, e(6)``: vt_elem 8+6.
        ("vmov $v01, e(4), $v05, e(6)", 0x4BC52073),
        ("vnop", 0x4A000037),
        ("vrcp $v02, e(0), $v03, e(#0)", 0x4A0300B0),
        (".word 0x0000000c", 0x0000000C),
    ],
)
def test_known_lines(text, word):
    assert assemble(text) == word, f"{text!r}: {assemble(text):08x} != {word:08x}"
    assert disassemble(word) == text


def test_pc_comments():
    assert disassemble(0x1440FFFE, pc=0x100) == "bne $v0, $zero, -2  # 0x0fc"
    assert disassemble(0x10000000, pc=0xFFC) == "beq $zero, $zero, +0  # 0x000"  # 12-bit wrap
    assert disassemble(0x0C000400, pc=0) == "jal 0x0001000  # 0x000"  # IMEM wraps at 4 KB


@pytest.mark.parametrize(
    "bad",
    [
        "frob $t0",  # unknown mnemonic
        "addu $t0, $t1",  # operand count
        "addiu $t0, $t0, 40000",  # immediate range
        "lqv $v00, 0x8($zero)",  # not a multiple of the scale
        "lqv $v00, 0x400($zero)",  # offset out of range (7-bit signed x 16)
        "vmulf $v00, $v01, $v32",  # no such register
        "vmulf $v00, $v01, $v02, e(9q)",  # no such modifier
        "j 0x2",  # not a multiple of 4
        "addu $v0, $a0, $a1 {z:0x00000001}",  # outside ADDU's zero mask
        ".word 0x100000000",
    ],
)
def test_assembler_rejects(bad):
    with pytest.raises(ValueError):
        assemble(bad)
