# SPDX-License-Identifier: MIT
"""Disassembler and assembler for RSP words: tooling for traces, tests and readers.

``disassemble(word)`` writes one line; ``assemble(line)`` reads it back to the same word,
for every 32-bit word (tests/test_disasm.py): the two are inverses, so a trace printed
with this module is exact. The syntax is close to GNU as and libdragon's ``rsp.inc``, with
three additions that make the inverse exact:

- **Raw fields.** Where the syntax names a field's meaning (a broadcast ``e(0q)``, a lane
  ``e(3)``), an encoding with no such name is written ``e(#n)``, the field's raw value:
  the broadcast modifier 1 (the second "no broadcast" encoding: CPU Core rev 5539,
  "Broadcast modifier"), and single-lane fields outside the lane forms.
- **Should-be-zero bits.** A word with bits set where its row's pattern has ``z``
  (tests/opcode_rows.py) prints them as a trailing ``{z:0x...}``. Decode ignores them.
- **Undefined words** print as ``.word 0x........``.

Branches print their offset in instructions (``+3``); J and JAL their target as a byte
address (field x 4). With ``pc`` given, a branch or jump also gets a comment naming the
12-bit IMEM address it reaches (CPU Core: "The PC register is 12-bit"); the assembler
ignores comments.

Operand order and register names:

========  ===================================  =========================================
kind      syntax                               rows
========  ===================================  =========================================
r3        ``op $rd, $rs, $rt``                 ADD ... SLTU
shift     ``op $rd, $rt, sa``                  SLL, SRL, SRA
shiftv    ``op $rd, $rt, $rs``                 SLLV, SRLV, SRAV
jr        ``jr $rs``
jalr      ``jalr $rd, $rs``
break     ``break`` or ``break 0x...``         the 20-bit code
imm_s     ``op $rt, $rs, -12``                 ADDI, ADDIU, SLTI, SLTIU (signed)
imm_u     ``op $rt, $rs, 0xffff``              ANDI, ORI, XORI
lui       ``lui $rt, 0x1234``
br2       ``op $rs, $rt, +3``                  BEQ, BNE
br1       ``op $rs, -2``                       BLEZ, BGTZ, BLTZ, BGEZ, BLTZAL, BGEZAL
jump      ``op 0x0000040``                     J, JAL
mem       ``op $rt, -0x4($base)``              LB ... SW
cop0      ``op $rt, $c4``                      MFC0, MTC0
mvec      ``op $rt, $v04[8]``                  MFC2, MTC2 (byte index)
mctl      ``op $rt, $vcc``                     CFC2, CTC2 ($vco $vcc $vce, else $vcN)
vls*      ``op $v08[4], 0x10($base)``          vector loads and stores (byte index;
                                               offset in bytes, the field times the scale)
vcomp     ``op $vd, $vs, $vt, e(0q)``          computational and select
vsar      ``vsar $vd, $vs, $vt, e(#8)``        the element is the accumulator slice, raw
vlane     ``op $vd, e(2), $vt, e(5)``          single-lane: lane of vd, then of vt
========  ===================================  =========================================

Scalar registers use the MIPS ABI names (``$zero $at $v0 ... $ra``); ``$0``-``$31`` are
accepted on input. Vector registers are ``$v00``-``$v31``.
"""

import re

from rsp_python.decode import (
    BY_MNEMONIC,
    code,
    decode,
    imm16,
    ls_element,
    ls_offset,
    rd,
    rs,
    rt,
    sa,
    simm16,
    target,
    vector_element,
)

GPR_NAMES = (
    "zero", "at", "v0", "v1", "a0", "a1", "a2", "a3",
    "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
    "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7",
    "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra",
)  # fmt: skip
GPR_NUMBERS = {name: n for n, name in enumerate(GPR_NAMES)} | {"s8": 30}
CONTROL_NAMES = ("vco", "vcc", "vce")

#: The broadcast modifier's names (CPU Core rev 5539, "Broadcast modifier": GNU syntax).
#: 0 is written by omitting it; 1 (the other "no broadcast") has no name: ``e(#1)``.
ELEMENT_NAMES = {
    2: "0q", 3: "1q", 4: "0h", 5: "1h", 6: "2h", 7: "3h",
    8: "0", 9: "1", 10: "2", 11: "3", 12: "4", 13: "5", 14: "6", 15: "7",
}  # fmt: skip
ELEMENT_NUMBERS = {name: n for n, name in ELEMENT_NAMES.items()}


def _gpr(n: int) -> str:
    return "$" + GPR_NAMES[n]


def _vr(n: int) -> str:
    return f"$v{n:02d}"


def _hex(value: int) -> str:
    return f"-0x{-value:x}" if value < 0 else f"0x{value:x}"


def _signed(value: int) -> str:
    return f"{value:+d}"


def _broadcast(e: int) -> str:
    return f"e({ELEMENT_NAMES[e]})" if e in ELEMENT_NAMES else f"e(#{e})"


def _lane_d(n: int) -> str:
    """``vd_elem`` (5 bits): ``e(n)`` for lanes 0-7, raw above."""
    return f"e({n})" if n < 8 else f"e(#{n})"


def _lane_t(n: int) -> str:
    """``vt_elem`` (4 bits): the lane forms are 8-15 (``e(0)``-``e(7)``), raw below."""
    return f"e({n - 8})" if n >= 8 else f"e(#{n})"


def _imem(address: int) -> str:
    return f"  # 0x{address & 0xFFF:03x}"


def disassemble(word: int, pc: int | None = None) -> str:
    """One line for ``word`` (``pc``: its IMEM address, for branch and jump comments)."""
    word &= 0xFFFFFFFF
    form = decode(word)
    if form is None:
        return f".word 0x{word:08x}"
    op = form.mnemonic.lower()
    kind = form.kind
    comment = ""
    if kind == "r3":
        text = f"{op} {_gpr(rd(word))}, {_gpr(rs(word))}, {_gpr(rt(word))}"
    elif kind == "shift":
        text = f"{op} {_gpr(rd(word))}, {_gpr(rt(word))}, {sa(word)}"
    elif kind == "shiftv":
        text = f"{op} {_gpr(rd(word))}, {_gpr(rt(word))}, {_gpr(rs(word))}"
    elif kind == "jr":
        text = f"{op} {_gpr(rs(word))}"
    elif kind == "jalr":
        text = f"{op} {_gpr(rd(word))}, {_gpr(rs(word))}"
    elif kind == "break":
        text = op if code(word) == 0 else f"{op} 0x{code(word):x}"
    elif kind == "imm_s":
        text = f"{op} {_gpr(rt(word))}, {_gpr(rs(word))}, {simm16(word)}"
    elif kind == "imm_u":
        text = f"{op} {_gpr(rt(word))}, {_gpr(rs(word))}, 0x{imm16(word):x}"
    elif kind == "lui":
        text = f"{op} {_gpr(rt(word))}, 0x{imm16(word):x}"
    elif kind in ("br1", "br2"):
        regs = _gpr(rs(word)) if kind == "br1" else f"{_gpr(rs(word))}, {_gpr(rt(word))}"
        text = f"{op} {regs}, {_signed(simm16(word))}"
        if pc is not None:
            comment = _imem(pc + 4 + simm16(word) * 4)
    elif kind == "jump":
        text = f"{op} 0x{target(word) * 4:07x}"
        if pc is not None:
            comment = _imem(target(word) * 4)
    elif kind == "mem":
        text = f"{op} {_gpr(rt(word))}, {_hex(simm16(word))}({_gpr(rs(word))})"
    elif kind == "cop0":
        text = f"{op} {_gpr(rt(word))}, $c{rd(word)}"
    elif kind == "mvec":
        index = f"[{ls_element(word)}]" if ls_element(word) else ""
        text = f"{op} {_gpr(rt(word))}, {_vr(rd(word))}{index}"
    elif kind == "mctl":
        n = rd(word)
        name = CONTROL_NAMES[n] if n < 3 else f"vc{n}"
        text = f"{op} {_gpr(rt(word))}, ${name}"
    elif kind.startswith("vls"):
        scale = int(kind[3:])
        index = f"[{ls_element(word)}]" if ls_element(word) else ""
        offset = _hex(ls_offset(word) * scale)
        text = f"{op} {_vr(rt(word))}{index}, {offset}({_gpr(rs(word))})"
    elif kind in ("vcomp", "vsar"):
        e = vector_element(word)
        text = f"{op} {_vr(sa(word))}, {_vr(rd(word))}, {_vr(rt(word))}"
        if e:
            text += ", " + (_broadcast(e) if kind == "vcomp" else f"e(#{e})")
    elif kind == "vlane":
        if word & ~form.mask & ~form.zero & 0xFFFFFFFF == 0:
            text = op  # every operand field zero: ``vnop``
        else:
            text = (
                f"{op} {_vr(sa(word))}, {_lane_d(rd(word))}, "
                f"{_vr(rt(word))}, {_lane_t(vector_element(word))}"
            )
    else:  # pragma: no cover - a kind the table names and this function does not
        raise ValueError(f"no syntax for kind {kind!r}")
    if word & form.zero:
        text += f" {{z:0x{word & form.zero:08x}}}"
    return text + comment


# --- The assembler --------------------------------------------------------------------

_Z = re.compile(r"\s*\{z:(0x[0-9a-fA-F]+)\}\s*$")
_MEM = re.compile(r"^(-?0x[0-9a-fA-F]+|-?\d+)\((\$\w+)\)$")
_VINDEX = re.compile(r"^(\$v\d\d)(?:\[(\d+)\])?$")
_ELEMENT = re.compile(r"^e\((#?)(\w+)\)$")


def _int(text: str) -> int:
    return int(text, 0)


def _gpr_number(text: str) -> int:
    if not text.startswith("$"):
        raise ValueError(f"expected a scalar register, got {text!r}")
    name = text[1:]
    if name.isdigit() and int(name) < 32:
        return int(name)
    if name in GPR_NUMBERS:
        return GPR_NUMBERS[name]
    raise ValueError(f"unknown scalar register {text!r}")


def _vr_number(text: str) -> int:
    match = re.fullmatch(r"\$v(\d\d)", text)
    if not match or int(match.group(1)) > 31:
        raise ValueError(f"expected a vector register $v00-$v31, got {text!r}")
    return int(match.group(1))


def _element(text: str, names: dict[str, int] | None, lane_base: int | None) -> int:
    match = _ELEMENT.fullmatch(text)
    if not match:
        raise ValueError(f"expected an element e(...), got {text!r}")
    raw, body = match.groups()
    if raw:
        return int(body, 0)
    if names is not None:
        if body not in names:
            raise ValueError(f"unknown broadcast modifier {text!r}")
        return names[body]
    lane = int(body)
    if not 0 <= lane <= 7:
        raise ValueError(f"lane out of range in {text!r}")
    return lane + (lane_base or 0)


def _field(value: int, bits: int, what: str) -> int:
    if not 0 <= value < (1 << bits):
        raise ValueError(f"{what} {value} does not fit in {bits} bits")
    return value


def _signed_field(value: int, bits: int, what: str) -> int:
    if not -(1 << (bits - 1)) <= value < (1 << (bits - 1)):
        raise ValueError(f"{what} {value} does not fit in {bits} signed bits")
    return value & ((1 << bits) - 1)


def assemble(line: str) -> int:
    """The word ``line`` (in :func:`disassemble`'s syntax) stands for."""
    text = _strip_comment(line)
    zero = 0
    match = _Z.search(text)
    if match:
        zero = _int(match.group(1))
        text = text[: match.start()].strip()
    if text.startswith(".word"):
        if zero:
            raise ValueError("{z:...} does not apply to .word")
        return _field(_int(text[5:].strip()), 32, ".word")
    mnemonic, _, rest = text.partition(" ")
    form = BY_MNEMONIC.get(mnemonic.upper())
    if form is None:
        raise ValueError(f"unknown mnemonic {mnemonic!r}")
    args = [a.strip() for a in rest.split(",")] if rest.strip() else []
    word = form.match | _operands(form.kind, args)
    if zero & ~form.zero:
        raise ValueError(f"{{z:0x{zero:08x}}} sets bits outside {form.mnemonic}'s zero mask")
    return word | zero


def _strip_comment(line: str) -> str:
    """Drop a trailing ``# ...`` comment without cutting a raw element ``e(#n)``."""
    out = re.sub(r"e\(#", "e(\0", line)
    out = out.split("#", 1)[0]
    return out.replace("\0", "#").strip()


def _need(args: list[str], count: int, kind: str) -> None:
    if len(args) != count:
        raise ValueError(f"{kind} takes {count} operands, got {len(args)}: {args}")


def _operands(kind: str, args: list[str]) -> int:
    """The operand bits of a ``kind`` instruction."""
    if kind == "r3":
        _need(args, 3, kind)
        d, s, t = (_gpr_number(a) for a in args)
        return s << 21 | t << 16 | d << 11
    if kind == "shift":
        _need(args, 3, kind)
        return (
            _gpr_number(args[1]) << 16
            | _gpr_number(args[0]) << 11
            | _field(_int(args[2]), 5, "sa") << 6
        )
    if kind == "shiftv":
        _need(args, 3, kind)
        d, t, s = (_gpr_number(a) for a in args)
        return s << 21 | t << 16 | d << 11
    if kind == "jr":
        _need(args, 1, kind)
        return _gpr_number(args[0]) << 21
    if kind == "jalr":
        _need(args, 2, kind)
        return _gpr_number(args[1]) << 21 | _gpr_number(args[0]) << 11
    if kind == "break":
        return _field(_int(args[0]), 20, "code") << 6 if args else 0
    if kind == "imm_s":
        _need(args, 3, kind)
        imm = _signed_field(_int(args[2]), 16, "immediate")
        return _gpr_number(args[1]) << 21 | _gpr_number(args[0]) << 16 | imm
    if kind == "imm_u":
        _need(args, 3, kind)
        imm = _field(_int(args[2]), 16, "immediate")
        return _gpr_number(args[1]) << 21 | _gpr_number(args[0]) << 16 | imm
    if kind == "lui":
        _need(args, 2, kind)
        return _gpr_number(args[0]) << 16 | _field(_int(args[1]), 16, "immediate")
    if kind == "br2":
        _need(args, 3, kind)
        offset = _signed_field(_int(args[2]), 16, "offset")
        return _gpr_number(args[0]) << 21 | _gpr_number(args[1]) << 16 | offset
    if kind == "br1":
        _need(args, 2, kind)
        return _gpr_number(args[0]) << 21 | _signed_field(_int(args[1]), 16, "offset")
    if kind == "jump":
        _need(args, 1, kind)
        address = _int(args[0])
        if address & 3:
            raise ValueError(f"jump target {args[0]} is not a multiple of 4")
        return _field(address >> 2, 26, "target")
    if kind == "mem":
        _need(args, 2, kind)
        match = _MEM.fullmatch(args[1])
        if not match:
            raise ValueError(f"expected offset($base), got {args[1]!r}")
        offset = _signed_field(_int(match.group(1)), 16, "offset")
        return _gpr_number(match.group(2)) << 21 | _gpr_number(args[0]) << 16 | offset
    if kind == "cop0":
        _need(args, 2, kind)
        match = re.fullmatch(r"\$c(\d+)", args[1])
        if not match:
            raise ValueError(f"expected $cN, got {args[1]!r}")
        return _gpr_number(args[0]) << 16 | _field(int(match.group(1)), 5, "c") << 11
    if kind == "mvec":
        _need(args, 2, kind)
        match = _VINDEX.fullmatch(args[1])
        if not match:
            raise ValueError(f"expected $vNN[index], got {args[1]!r}")
        index = _field(int(match.group(2) or 0), 4, "index")
        return _gpr_number(args[0]) << 16 | _vr_number(match.group(1)) << 11 | index << 7
    if kind == "mctl":
        _need(args, 2, kind)
        name = args[1].lstrip("$")
        if name in CONTROL_NAMES:
            n = CONTROL_NAMES.index(name)
        elif re.fullmatch(r"vc\d+", name):
            n = _field(int(name[2:]), 5, "control register")
        else:
            raise ValueError(f"expected $vco, $vcc, $vce or $vcN, got {args[1]!r}")
        return _gpr_number(args[0]) << 16 | n << 11
    if kind.startswith("vls"):
        _need(args, 2, kind)
        scale = int(kind[3:])
        vt = _VINDEX.fullmatch(args[0])
        mem = _MEM.fullmatch(args[1])
        if not vt or not mem:
            raise ValueError(f"expected $vNN[index], offset($base), got {args}")
        index = _field(int(vt.group(2) or 0), 4, "index")
        offset = _int(mem.group(1))
        if offset % scale:
            raise ValueError(f"offset {offset} is not a multiple of {scale}")
        field = _signed_field(offset // scale, 7, "offset")
        return _gpr_number(mem.group(2)) << 21 | _vr_number(vt.group(1)) << 16 | index << 7 | field
    if kind in ("vcomp", "vsar"):
        if not args:
            return 0
        if len(args) not in (3, 4):
            raise ValueError(f"vcomp takes 3 or 4 operands, got {args}")
        vd, vs, vt = (_vr_number(a) for a in args[:3])
        e = _field(_element(args[3], ELEMENT_NUMBERS, None), 4, "element") if len(args) == 4 else 0
        return e << 21 | vt << 16 | vs << 11 | vd << 6
    if kind == "vlane":
        if not args:
            return 0
        _need(args, 4, kind)
        vd = _vr_number(args[0])
        de = _field(_element(args[1], None, 0), 5, "vd_elem")
        vt = _vr_number(args[2])
        se = _field(_element(args[3], None, 8), 4, "vt_elem")
        return se << 21 | vt << 16 | de << 11 | vd << 6
    raise ValueError(f"no syntax for kind {kind!r}")  # pragma: no cover
