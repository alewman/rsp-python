# SPDX-License-Identifier: MIT
"""The RSP's opcode rows, transcribed from the n64brew wiki's tables: the input of
``scripts/gen_decode.py``, which writes ``src/rsp_python/_decode.py``.

What is transcribed is facts (bit patterns and opcode numbers), arranged in this file's own
form; no prose or table of the wiki is copied (the wiki is CC BY-SA 4.0, used for facts
only: emulator-lineage docs/sources.md). Each row cites the page and pinned revision it
comes from (``scripts/pinned_wiki.json``) and the section it is in:

- ``MIPS3``: "MIPS III instructions", revision 4574, section "CPU Instruction Set". The
  scalar unit's rows: the MIPS III set minus what "Reality Signal Processor/CPU Core"
  (section "Missing opcodes") says the RSP lacks (multiply/divide, 64-bit, LWL/LWR/SWL/SWR,
  traps and SYSCALL, branch-likely) and minus what the RSP has no use for (COP1, the
  CP0 forms other than MFC0/MTC0, BCzF/BCzT, LL/SC, CACHE).
- ``CORE``: "Reality Signal Processor/CPU Core", revision 5539: the vector unit's
  loads and stores, single-lane, computational and select instructions, and the VU/SU
  moves.
- ``NEMU``: rows the wiki's tables do not have, named and numbered as nemu64-test's
  assembler writes them (``src/rsp/rsp_assembler.rs`` at 9a8b9f7, MIT, Copyright (c) 2021
  lemmy-64; read for its encodings only). nemu64-test runs each of these on hardware
  (its tests' expected values were captured on real units by its author, not by us).

**The pattern** is 32 characters (spaces between fields are for reading only): ``0`` and
``1`` are the bits that select the instruction; ``z`` is a bit the table writes as 0 in
an operand position ("should be zero"); letters are operand fields. Decode looks only at
the selecting bits: a word with a ``z`` bit set still decodes to its row
(HYPOTHESIS: that the RSP ignores should-be-zero bits as the VR4300 does for most
fields; no hardware evidence either way; settle with a test ROM that runs, say, ``ADDU``
with a non-zero ``sa`` and ``MFC2`` with non-zero low bits on a real unit). The
disassembler prints set ``z`` bits so that every word round-trips. For the ``MIPS3`` rows,
the pattern with ``z`` read as ``0`` is the wiki's pattern exactly (tests/test_tables.py
checks this against the pinned revision when ``reference/wiki/`` is fetched).

**The kind** names the operand layout (``src/rsp_python/disasm.py`` prints each kind; the
fields' bit positions are in ``src/rsp_python/decode.py``).

**Contradictions** in the wiki are written on the rows they touch (``note``), with the
reading chosen and its tag (handoff-brief.md, "Contradictions").
"""

from typing import NamedTuple

#: The pinned pages (scripts/pinned_wiki.json): key -> (title, revision id).
PAGES = {
    "MIPS3": ("MIPS III instructions", 4574),
    "CORE": ("Reality Signal Processor/CPU Core", 5539),
    "NEMU": ("nemu64-test src/rsp/rsp_assembler.rs", "9a8b9f7"),
}


class Row(NamedTuple):
    mnemonic: str
    pattern: str
    kind: str
    page: str
    section: str
    module: str  # the module its handler will live in (handoff-brief.md, "Proposed names")
    rung: int  # the rung that writes its handler (docs/validation.md)
    note: str = ""


S = "CPU Instruction Set"


def scalar(mnemonic: str, pattern: str, kind: str, note: str = "") -> Row:
    return Row(mnemonic, pattern, kind, "MIPS3", S, "scalar", 1, note)


# ---------------------------------------------------------------------------------------
# The scalar unit (rung 1). MIPS III instructions rev 4574; RSP CPU Core rev 5539,
# "Missing opcodes", says which MIPS forms the RSP lacks.
# ---------------------------------------------------------------------------------------
SCALAR = [
    # SPECIAL (primary 000000), selected by the function field, bits 5-0.
    scalar("SLL", "000000 zzzzz ttttt ddddd kkkkk 000000", "shift"),
    scalar("SRL", "000000 zzzzz ttttt ddddd kkkkk 000010", "shift"),
    scalar("SRA", "000000 zzzzz ttttt ddddd kkkkk 000011", "shift"),
    scalar("SLLV", "000000 sssss ttttt ddddd zzzzz 000100", "shiftv"),
    scalar("SRLV", "000000 sssss ttttt ddddd zzzzz 000110", "shiftv"),
    scalar("SRAV", "000000 sssss ttttt ddddd zzzzz 000111", "shiftv"),
    scalar("JR", "000000 sssss zzzzzzzzzzzzzzz 001000", "jr"),
    # The wiki has two JALR lines (``rd, rs`` and ``rs`` with rd = 11111); one row here,
    # the general one: ``jalr rs`` is the assembler's spelling of rd = 31.
    scalar("JALR", "000000 sssss zzzzz ddddd zzzzz 001001", "jalr"),
    scalar(
        "BREAK",
        "000000 kkkkkkkkkkkkkkkkkkkk 001101",
        "break",
        "BREAK halts the RSP and sets BROKE (CPU Core: no exceptions; DOC); its code field is"
        " ignored by the RSP as far as any document says (HYPOTHESIS, rung 1: op_break).",
    ),
    scalar("ADD", "000000 sssss ttttt ddddd zzzzz 100000", "r3"),
    scalar("ADDU", "000000 sssss ttttt ddddd zzzzz 100001", "r3"),
    scalar("SUB", "000000 sssss ttttt ddddd zzzzz 100010", "r3"),
    scalar("SUBU", "000000 sssss ttttt ddddd zzzzz 100011", "r3"),
    scalar("AND", "000000 sssss ttttt ddddd zzzzz 100100", "r3"),
    scalar("OR", "000000 sssss ttttt ddddd zzzzz 100101", "r3"),
    scalar("XOR", "000000 sssss ttttt ddddd zzzzz 100110", "r3"),
    scalar("NOR", "000000 sssss ttttt ddddd zzzzz 100111", "r3"),
    scalar("SLT", "000000 sssss ttttt ddddd zzzzz 101010", "r3"),
    scalar("SLTU", "000000 sssss ttttt ddddd zzzzz 101011", "r3"),
    # REGIMM (primary 000001), selected by the rt field, bits 20-16. No branch-likely.
    scalar("BLTZ", "000001 sssss 00000 ffffffffffffffff", "br1"),
    scalar("BGEZ", "000001 sssss 00001 ffffffffffffffff", "br1"),
    scalar("BLTZAL", "000001 sssss 10000 ffffffffffffffff", "br1"),
    scalar("BGEZAL", "000001 sssss 10001 ffffffffffffffff", "br1"),
    # Primary opcodes.
    scalar("J", "000010 kkkkkkkkkkkkkkkkkkkkkkkkkk", "jump"),
    scalar("JAL", "000011 kkkkkkkkkkkkkkkkkkkkkkkkkk", "jump"),
    scalar("BEQ", "000100 sssss ttttt ffffffffffffffff", "br2"),
    scalar("BNE", "000101 sssss ttttt ffffffffffffffff", "br2"),
    scalar("BLEZ", "000110 sssss zzzzz ffffffffffffffff", "br1"),
    scalar("BGTZ", "000111 sssss zzzzz ffffffffffffffff", "br1"),
    scalar("ADDI", "001000 sssss ttttt kkkkkkkkkkkkkkkk", "imm_s"),
    scalar("ADDIU", "001001 sssss ttttt kkkkkkkkkkkkkkkk", "imm_s"),
    scalar("SLTI", "001010 sssss ttttt kkkkkkkkkkkkkkkk", "imm_s"),
    scalar("SLTIU", "001011 sssss ttttt kkkkkkkkkkkkkkkk", "imm_s"),
    scalar("ANDI", "001100 sssss ttttt kkkkkkkkkkkkkkkk", "imm_u"),
    scalar("ORI", "001101 sssss ttttt kkkkkkkkkkkkkkkk", "imm_u"),
    scalar("XORI", "001110 sssss ttttt kkkkkkkkkkkkkkkk", "imm_u"),
    scalar("LUI", "001111 zzzzz ttttt kkkkkkkkkkkkkkkk", "lui"),
    scalar("LB", "100000 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar("LH", "100001 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar("LW", "100011 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar("LBU", "100100 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar("LHU", "100101 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar(
        "LWU",
        "100111 bbbbb ttttt ffffffffffffffff",
        "mem",
        "U6. MIPS III's LWU (rev 4574 lists it). The CPU Core page excludes 64-bit memory"
        " accesses (LD, SD, LDL, SDL) but does not name LWU, a 32-bit load; nemu64-test has"
        " op_lwu, run on hardware. Decoded here as a row: HYPOTHESIS that it exists and on"
        " 32-bit registers equals LW; rung 1's op_lwu settles it.",
    ),
    scalar("SB", "101000 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar("SH", "101001 bbbbb ttttt ffffffffffffffff", "mem"),
    scalar("SW", "101011 bbbbb ttttt ffffffffffffffff", "mem"),
]

# COP0 (primary 010000): only the moves. The wiki's generic MFCz/MTCz lines (0100xx with
# xx = 00); the RSP's c0-c15 are the board's SP and DPC registers (CPU Core, "Memory
# access"; ../n64-python docs/rsp.md). The rd field is 5 bits; what c16-c31 do is the
# board's question (HYPOTHESIS: they alias c0-c15; rung 1 with n64-python M2).
COP0 = [
    Row("MFC0", "010000 00000 ttttt ddddd zzzzzzzzzzz", "cop0", "MIPS3", S, "scalar", 1),
    Row("MTC0", "010000 00100 ttttt ddddd zzzzzzzzzzz", "cop0", "MIPS3", S, "scalar", 1),
]

# ---------------------------------------------------------------------------------------
# COP2, the vector unit. CPU Core rev 5539.
# ---------------------------------------------------------------------------------------
MOVES = "VU/SU Moves"
COP2_MOVES = [
    # Field table: COP2 | opcode (25-21) | rt | vs | vs_elem (10-7) | 0 (6-0).
    # vs_elem is a byte offset into the register (CPU Core: "not a broadcast modifier").
    Row("MFC2", "010010 00000 ttttt sssss eeee zzzzzzz", "mvec", "CORE", MOVES, "loadstore", 2),
    Row("CFC2", "010010 00010 ttttt sssss zzzz zzzzzzz", "mctl", "CORE", MOVES, "loadstore", 2,
        "CFC2/CTC2 ignore vs_elem (CPU Core); written z here for that reason. vs 0-2 are"
        " VCO, VCC, VCE; what 3-31 select is U2's (nemu64-test op_cfc2_ctc2 writes them)."),
    Row("MTC2", "010010 00100 ttttt sssss eeee zzzzzzz", "mvec", "CORE", MOVES, "loadstore", 2),
    Row("CTC2", "010010 00110 ttttt sssss zzzz zzzzzzz", "mctl", "CORE", MOVES, "loadstore", 2),
]  # fmt: skip


def lwc2(
    mnemonic: str, op: int, scale: int, section: str, page: str = "CORE", note: str = ""
) -> Row:
    """LWC2 (primary 110010): base | vt | opcode (15-11) | element (10-7) | offset (6-0)."""
    return Row(mnemonic, f"110010 bbbbb ttttt {op:05b} eeee fffffff", f"vls{scale}", page,
               section, "loadstore", 2, note)  # fmt: skip


def swc2(
    mnemonic: str, op: int, scale: int, section: str, page: str = "CORE", note: str = ""
) -> Row:
    """SWC2 (primary 111010): the same layout as LWC2."""
    return Row(mnemonic, f"111010 bbbbb ttttt {op:05b} eeee fffffff", f"vls{scale}", page,
               section, "loadstore", 2, note)  # fmt: skip


LS = "Loads and stores"
# The offset scale (bytes per unit of the 7-bit signed offset) is the access size for the
# scalar group (CPU Core pseudo-code: ``offset * access_size``) and 16 for LQV/LRV (CPU
# Core pseudo-code: ``offset * 16``). For the packed and transpose groups the page gives
# no scale: 8 for LPV/LUV and 16 for LHV/LFV/LWV/LTV are nemu64-test's and libdragon's
# (rsp_assembler.rs ``offset >> 3`` / ``>> 4``; rsp.inc makeLsInstructionDouble / Quad),
# DOC, both assemblers agreeing. The scale is the disassembler's only; execution is rung 2.
LRV_NOTE = (
    "Contradiction (CPU Core rev 5539, 128-bit vector loads, LRV pseudo-code): ``addr = end &"
    " ~16``. Clearing bit 4 alone does not give 'the previous 128-bit aligned byte' the"
    " page's description and its lwl/lwr analogy ask for; ``& ~15`` does. Chosen reading:"
    " ``addr = end & ~15`` (HYPOTHESIS; settle with nemu64-test op_vector_loads' LRV cases"
    " at rung 2, whose expected values were captured on hardware). The same pseudo-code's"
    " ``VPR[vt][element..addr+size]`` is read as ``element..element+size``. Decode is not"
    " affected."
)
SWV_NOTE = (
    "Contradiction (CPU Core rev 5539, 'List of all loads and stores opcodes'): the table"
    " lists swv in the Transpose group with opcode 0x01, the number it gives lsv/ssv two"
    " groups above, so as written two stores share 0x01. nemu64-test (WC2OP::W = 10) and"
    " libdragon (rsp.inc: ``swv, 0b01010``) both assemble SWV as 0x0A. Chosen reading: SWV"
    " is SWC2 opcode 0x0A, SSV keeps 0x01 (HYPOTHESIS for the wiki's intent; settle with"
    " nemu64-test op_vector_stores' SWV cases at rung 2)."
)
LWV_NOTE = (
    "Not in the wiki's table (its text says 'lwv' once, in LQV's description, apparently for"
    " lqv). nemu64-test assembles LWV as LWC2 opcode 0x0A (WC2OP::W) and runs it on hardware;"
    " libdragon has no lwv. Row from nemu64-test; behaviour rung 2 (HYPOTHESIS until then)."
)
LOADS_STORES = [
    lwc2("LBV", 0x00, 1, LS), lwc2("LSV", 0x01, 2, LS), lwc2("LLV", 0x02, 4, LS),
    lwc2("LDV", 0x03, 8, LS), lwc2("LQV", 0x04, 16, LS), lwc2("LRV", 0x05, 16, LS, note=LRV_NOTE),
    lwc2("LPV", 0x06, 8, LS), lwc2("LUV", 0x07, 8, LS), lwc2("LHV", 0x08, 16, LS),
    lwc2("LFV", 0x09, 16, LS), lwc2("LWV", 0x0A, 16, LS, page="NEMU", note=LWV_NOTE),
    lwc2("LTV", 0x0B, 16, LS),
    swc2("SBV", 0x00, 1, LS), swc2("SSV", 0x01, 2, LS), swc2("SLV", 0x02, 4, LS),
    swc2("SDV", 0x03, 8, LS), swc2("SQV", 0x04, 16, LS), swc2("SRV", 0x05, 16, LS),
    swc2("SPV", 0x06, 8, LS), swc2("SUV", 0x07, 8, LS), swc2("SHV", 0x08, 16, LS),
    swc2("SFV", 0x09, 16, LS), swc2("SWV", 0x0A, 16, LS, note=SWV_NOTE),
    swc2("STV", 0x0B, 16, LS),
]  # fmt: skip


def vec(
    mnemonic: str,
    funct: int,
    module: str,
    rung: int,
    section: str,
    page: str = "CORE",
    kind: str = "vcomp",
    note: str = "",
) -> Row:
    """COP2 with bit 25 set: element (24-21) | vt | vs | vd | opcode (5-0).

    The single-lane group uses the same bits as vt_elem (24-21) | vt | vd_elem (15-11) |
    vd | opcode (CPU Core, "Single-lane instructions")."""
    return Row(mnemonic, f"010010 1 eeee ttttt sssss ddddd {funct:06b}", kind, page, section,
               module, rung, note)  # fmt: skip


COMP = "Computational instructions"
SEL = "Select instructions"
LANE = "Single-lane instructions"
UNDOC = (
    "Not in the wiki's tables. Named and numbered as nemu64-test's assembler does; its"
    " op_vector_arithmetic runs it on hardware. What it does is rung 4's (U1, U2)."
)
VRND = (
    "Not in the wiki's tables (U1). nemu64-test op_vrndp/op_vrndn. libdragon (rsp.inc,"
    " makeVrndpOp) uses the vs field as a flag (1: the operand pre-shifted by 16): rung 3."
)
VQ = "Not in the wiki's tables (U1). nemu64-test op_vmulq/op_vmacq: rung 3."
VSAR = (
    "The element field selects the accumulator slice: 8 high, 9 middle, 10 low (nemu64-test"
    " VSARAccumulator; libdragon COP2_ACC_HI/MD/LO), not a broadcast: the disassembler"
    " prints it raw, ``e(#8)``."
)
VECTOR = [
    vec("VMULF", 0x00, "multiply", 3, COMP), vec("VMULU", 0x01, "multiply", 3, COMP),
    vec("VRNDP", 0x02, "multiply", 3, COMP, "NEMU", note=VRND),
    vec("VMULQ", 0x03, "multiply", 3, COMP, "NEMU", note=VQ),
    vec("VMUDL", 0x04, "multiply", 3, COMP), vec("VMUDM", 0x05, "multiply", 3, COMP),
    vec("VMUDN", 0x06, "multiply", 3, COMP), vec("VMUDH", 0x07, "multiply", 3, COMP),
    vec("VMACF", 0x08, "multiply", 3, COMP), vec("VMACU", 0x09, "multiply", 3, COMP),
    vec("VRNDN", 0x0A, "multiply", 3, COMP, "NEMU", note=VRND),
    vec("VMACQ", 0x0B, "multiply", 3, COMP, "NEMU", note=VQ),
    vec("VMADL", 0x0C, "multiply", 3, COMP), vec("VMADM", 0x0D, "multiply", 3, COMP),
    vec("VMADN", 0x0E, "multiply", 3, COMP), vec("VMADH", 0x0F, "multiply", 3, COMP),
    vec("VADD", 0x10, "arith", 4, COMP),
    vec("VSUB", 0x11, "arith", 4, COMP, "NEMU",
        note="Not in the wiki's table (U1; start-here.md). nemu64-test and libdragon agree."),
    vec("VSUT", 0x12, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VABS", 0x13, "arith", 4, COMP), vec("VADDC", 0x14, "arith", 4, COMP),
    vec("VSUBC", 0x15, "arith", 4, COMP, "NEMU",
        note="Not in the wiki's table (U1; start-here.md). nemu64-test and libdragon agree."),
    vec("VADDB", 0x16, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VSUBB", 0x17, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VACCB", 0x18, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VSUCB", 0x19, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VSAD", 0x1A, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VSAC", 0x1B, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VSUM", 0x1C, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VSAR", 0x1D, "multiply", 3, COMP, kind="vsar", note=VSAR),
    vec("V30", 0x1E, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("V31", 0x1F, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VLT", 0x20, "select", 4, SEL), vec("VEQ", 0x21, "select", 4, SEL),
    vec("VNE", 0x22, "select", 4, SEL), vec("VGE", 0x23, "select", 4, SEL),
    vec("VCL", 0x24, "select", 4, SEL), vec("VCH", 0x25, "select", 4, SEL),
    vec("VCR", 0x26, "select", 4, SEL), vec("VMRG", 0x27, "select", 4, SEL),
    vec("VAND", 0x28, "logic", 4, COMP), vec("VNAND", 0x29, "logic", 4, COMP),
    vec("VOR", 0x2A, "logic", 4, COMP), vec("VNOR", 0x2B, "logic", 4, COMP),
    vec("VXOR", 0x2C, "logic", 4, COMP), vec("VNXOR", 0x2D, "logic", 4, COMP),
    vec("V46", 0x2E, "logic", 4, COMP, "NEMU", note=UNDOC),
    vec("V47", 0x2F, "logic", 4, COMP, "NEMU", note=UNDOC),
    vec("VRCP", 0x30, "reciprocal", 5, LANE, kind="vlane"),
    vec("VRCPL", 0x31, "reciprocal", 5, LANE, kind="vlane"),
    vec("VRCPH", 0x32, "reciprocal", 5, LANE, kind="vlane"),
    vec("VMOV", 0x33, "select", 4, LANE, kind="vlane"),
    vec("VRSQ", 0x34, "reciprocal", 5, LANE, kind="vlane"),
    vec("VRSQL", 0x35, "reciprocal", 5, LANE, kind="vlane"),
    vec("VRSQH", 0x36, "reciprocal", 5, LANE, kind="vlane"),
    vec("VNOP", 0x37, "logic", 4, LANE, kind="vlane"),
    vec("VEXTT", 0x38, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VEXTQ", 0x39, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VEXTN", 0x3A, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("V59", 0x3B, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VINST", 0x3C, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VINSQ", 0x3D, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VINSN", 0x3E, "arith", 4, COMP, "NEMU", note=UNDOC),
    vec("VNULL", 0x3F, "logic", 4, LANE, kind="vlane"),
]  # fmt: skip

ROWS: list[Row] = [*SCALAR, *COP0, *COP2_MOVES, *LOADS_STORES, *VECTOR]
