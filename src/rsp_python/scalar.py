# SPDX-License-Identifier: MIT
"""The scalar unit (SU): the 48 handlers of rung 1, the MIPS subset the RSP has.

Sources, strongest first:

- TEST ROM: nemu64-test ``src/tests/rsp`` (thelemmy, MIT, pinned 9a8b9f7): programs run on
  real consoles whose expectations are written in their source (read for facts only, no code
  taken): ``op_lw``/``op_lh``/``op_lb`` (misaligned loads, wrapping inside DMEM), ``op_sh``
  and ``op_sw`` (misaligned stores, wrapping), ``op_lwu`` (LWU exists and equals LW),
  ``op_j``/``op_jal``/``op_jr_jalr`` (targets masked to 12 bits, the link wraps at 4 KiB,
  rs read before rd is written), ``op_branches`` (the AL forms read rs before linking),
  ``op_break`` (the PC BREAK leaves, also in a delay slot), ``op_addi`` (no overflow trap),
  ``wrap_around`` (the PC wraps from 0xFFC to 0x000). krom's RSPTest/CPU (Unlicense) shows
  ADD/ADDU/SUB/SUBU/AND/OR/NOR/XOR and the six shifts on screen, run on the board.
- DOC: n64brew "Reality Signal Processor/CPU Core" rev 5539, "Scalar unit": 32 registers
  of 32 bits; no multiply/divide unit, no 64-bit opcodes or memory accesses, no LWL/LWR/
  SWL/SWR (ordinary loads and stores work at any DMEM address), no likely branches, no traps
  or exceptions, BREAK halts; the PC is 12 bits and wraps from 0xFFC to 0x000; DMEM accesses
  use the low 12 bits of the address. The MIPS III semantics of each opcode otherwise
  (n64brew "MIPS III instructions" rev 4574; the page says standard MIPS documentation
  suffices), on 32-bit registers.

Deviations from a MIPS R4000 that every handler here keeps:

- Registers are 32 bits, held as 0..0xFFFFFFFF: nothing is sign-extended to 64 bits.
- ADD, ADDI and SUB never trap (DOC: "No traps or exceptions"; TEST ROM: ``op_addi``
  0xFFFFFFFF + 0x1234 = 0x1233, and nemu64-test's ``op_add_addu``/``op_sub_subu``).
- Every branch and jump target, and every link value, is a 12-bit IMEM address: the higher
  bits are ignored (DOC; TEST ROM: ``op_j`` jumps to 8 with "a bunch of useless bits set",
  ``op_jr_jalr`` to 0xFFFFF00B as 0x008, JAL at 0xFFC links 0x004).
- Loads and stores go through the core's DMEM methods, which wrap each byte inside DMEM
  (core.py): a word at 0xFFE is bytes 0xFFE, 0xFFF, 0x000, 0x001 (TEST ROM: ``op_lw``
  "LW FROM DMEM[0xFFE]" = 0x7E8FBADD; ``op_sh`` "SH to DMEM[0xFFF] ... wrapped around").

r0 is cleared after every instruction by the core's ``step`` (writes to it are discarded:
TEST ROM, "Load into R0 and ensure it gets ignored"). The handlers keep to the subset of
docs/handler-subset.md; ``self.pc`` is the handler's own address + 4, already wrapped.
"""

M32 = 0xFFFFFFFF
#: The 12-bit PC, word aligned (DOC: CPU Core "Memory access"; TEST ROM: nemu64-test
#: ``PCRegMasking`` reads SP_PC 0xFFC after 0xFFFFFFFF is written).
PC_MASK = 0xFFC


def _s32(value):
    """``value`` (0..2**32-1) as a signed 32-bit number."""
    return (value & M32) - ((value & 0x80000000) << 1)


def _simm16(op):
    """The sign-extended 16-bit immediate (bits 15-0)."""
    return (op & 0xFFFF) - ((op & 0x8000) << 1)


def _branch_target(pc, op):
    """A branch's target: the delay slot's address plus offset x 4, in 12 bits."""
    return (pc + (_simm16(op) << 2)) & PC_MASK


def _address(base, op):
    """A load's or store's address: base + the signed offset. The DMEM methods keep its low
    12 bits (DOC: CPU Core "Memory access")."""
    return (base + _simm16(op)) & M32


class Scalar:
    """The scalar unit's handlers, mixed into ``RSP`` (core.py)."""

    # -- shifts ------------------------------------------------------------------------

    def _op_sll(self, op):
        """SLL rd, rt, sa: rt shifted left by sa, 32 bits kept."""
        r = self.r
        r[(op >> 11) & 31] = (r[(op >> 16) & 31] << ((op >> 6) & 31)) & M32

    def _op_srl(self, op):
        """SRL rd, rt, sa: rt shifted right by sa with zeros."""
        r = self.r
        r[(op >> 11) & 31] = r[(op >> 16) & 31] >> ((op >> 6) & 31)

    def _op_sra(self, op):
        """SRA rd, rt, sa: rt shifted right by sa, bit 31 copied in (32-bit registers: no
        upper half to shift in, unlike the VR4300's SRA)."""
        r = self.r
        r[(op >> 11) & 31] = (_s32(r[(op >> 16) & 31]) >> ((op >> 6) & 31)) & M32

    def _op_sllv(self, op):
        """SLLV rd, rt, rs: by rs & 31, rs read before rd is written (TEST ROM:
        ``SLLVWithShiftAmountOverwrite``)."""
        r = self.r
        r[(op >> 11) & 31] = (r[(op >> 16) & 31] << (r[(op >> 21) & 31] & 31)) & M32

    def _op_srlv(self, op):
        """SRLV rd, rt, rs: logical, by rs & 31."""
        r = self.r
        r[(op >> 11) & 31] = r[(op >> 16) & 31] >> (r[(op >> 21) & 31] & 31)

    def _op_srav(self, op):
        """SRAV rd, rt, rs: arithmetic, by rs & 31."""
        r = self.r
        r[(op >> 11) & 31] = (_s32(r[(op >> 16) & 31]) >> (r[(op >> 21) & 31] & 31)) & M32

    # -- jumps through registers, BREAK ---------------------------------------------------

    def _op_jr(self, op):
        """JR rs: to rs's low 12 bits, word aligned, after the delay slot (TEST ROM:
        ``op_jr_jalr``: 0xFFFFF00B reaches 0x008; a change of rs in the delay slot does not
        move the jump)."""
        self.delay_target = self.r[(op >> 21) & 31] & PC_MASK

    def _op_jalr(self, op):
        """JALR rd, rs: rs read first, then rd = the address after the delay slot, 12 bits
        (TEST ROM: ``op_jr_jalr``: JALR at 0xFFC links 0x004; rd == rs still jumps to the
        old rs; a write to rd in the delay slot wins over the link)."""
        r = self.r
        target = r[(op >> 21) & 31] & PC_MASK
        r[(op >> 11) & 31] = (self.pc + 4) & PC_MASK
        self.delay_target = target

    def _op_break(self, op):
        """BREAK: the RSP halts and BROKE is set, with the SP interrupt if INTBREAK (DOC:
        CPU Core "No traps or exceptions"; Interface, SP_STATUS). The board does it
        (``_break``); the code field is ignored (HYPOTHESIS: no document gives it a use).
        The PC left behind is this instruction's + 4, or the branch target when BREAK sits
        in a taken branch's delay slot (TEST ROM: ``op_break``, the core's ``step``)."""
        self._break()

    # -- three-register arithmetic and logic ---------------------------------------------

    def _op_add(self, op):
        """ADD rd, rs, rt: the 32-bit sum; no overflow trap (DOC; TEST ROM)."""
        r = self.r
        r[(op >> 11) & 31] = (r[(op >> 21) & 31] + r[(op >> 16) & 31]) & M32

    def _op_addu(self, op):
        """ADDU rd, rs, rt: the 32-bit sum."""
        r = self.r
        r[(op >> 11) & 31] = (r[(op >> 21) & 31] + r[(op >> 16) & 31]) & M32

    def _op_sub(self, op):
        """SUB rd, rs, rt: the 32-bit difference; no overflow trap (DOC; TEST ROM)."""
        r = self.r
        r[(op >> 11) & 31] = (r[(op >> 21) & 31] - r[(op >> 16) & 31]) & M32

    def _op_subu(self, op):
        """SUBU rd, rs, rt: the 32-bit difference."""
        r = self.r
        r[(op >> 11) & 31] = (r[(op >> 21) & 31] - r[(op >> 16) & 31]) & M32

    def _op_and(self, op):
        """AND rd, rs, rt."""
        r = self.r
        r[(op >> 11) & 31] = r[(op >> 21) & 31] & r[(op >> 16) & 31]

    def _op_or(self, op):
        """OR rd, rs, rt."""
        r = self.r
        r[(op >> 11) & 31] = r[(op >> 21) & 31] | r[(op >> 16) & 31]

    def _op_xor(self, op):
        """XOR rd, rs, rt."""
        r = self.r
        r[(op >> 11) & 31] = r[(op >> 21) & 31] ^ r[(op >> 16) & 31]

    def _op_nor(self, op):
        """NOR rd, rs, rt: 32 bits."""
        r = self.r
        r[(op >> 11) & 31] = ~(r[(op >> 21) & 31] | r[(op >> 16) & 31]) & M32

    def _op_slt(self, op):
        """SLT rd, rs, rt: 1 if rs < rt as signed 32-bit numbers, else 0."""
        r = self.r
        r[(op >> 11) & 31] = 1 if _s32(r[(op >> 21) & 31]) < _s32(r[(op >> 16) & 31]) else 0

    def _op_sltu(self, op):
        """SLTU rd, rs, rt: 1 if rs < rt unsigned, else 0."""
        r = self.r
        r[(op >> 11) & 31] = 1 if r[(op >> 21) & 31] < r[(op >> 16) & 31] else 0

    # -- REGIMM branches ----------------------------------------------------------------

    def _op_bltz(self, op):
        """BLTZ rs, offset: taken if rs < 0 (signed 32-bit)."""
        if self.r[(op >> 21) & 31] & 0x80000000:
            self.delay_target = _branch_target(self.pc, op)

    def _op_bgez(self, op):
        """BGEZ rs, offset: taken if rs >= 0."""
        if not self.r[(op >> 21) & 31] & 0x80000000:
            self.delay_target = _branch_target(self.pc, op)

    def _op_bltzal(self, op):
        """BLTZAL rs, offset: r31 = the address after the delay slot (12 bits) whether
        taken or not; rs read before r31 is written (TEST ROM: ``op_branches``
        ``BLTZALTestRA``, RA 4 for a branch at 0xFFC, decided by RA's old value)."""
        r = self.r
        taken = r[(op >> 21) & 31] & 0x80000000
        r[31] = (self.pc + 4) & PC_MASK
        if taken:
            self.delay_target = _branch_target(self.pc, op)

    def _op_bgezal(self, op):
        """BGEZAL rs, offset: as BLTZAL, taken if rs >= 0 (TEST ROM: ``BGEZALTestRA``)."""
        r = self.r
        taken = not r[(op >> 21) & 31] & 0x80000000
        r[31] = (self.pc + 4) & PC_MASK
        if taken:
            self.delay_target = _branch_target(self.pc, op)

    # -- jumps -------------------------------------------------------------------------

    def _op_j(self, op):
        """J target: target x 4, 12 bits (TEST ROM: ``op_j``)."""
        self.delay_target = (op << 2) & PC_MASK

    def _op_jal(self, op):
        """JAL target: r31 = the address after the delay slot, 12 bits (TEST ROM:
        ``op_jal``: JAL at 0xFFC links 0x004 and jumps to 8)."""
        self.r[31] = (self.pc + 4) & PC_MASK
        self.delay_target = (op << 2) & PC_MASK

    # -- two-register branches ---------------------------------------------------------

    def _op_beq(self, op):
        """BEQ rs, rt, offset."""
        r = self.r
        if r[(op >> 21) & 31] == r[(op >> 16) & 31]:
            self.delay_target = _branch_target(self.pc, op)

    def _op_bne(self, op):
        """BNE rs, rt, offset."""
        r = self.r
        if r[(op >> 21) & 31] != r[(op >> 16) & 31]:
            self.delay_target = _branch_target(self.pc, op)

    def _op_blez(self, op):
        """BLEZ rs, offset: taken if rs <= 0 (signed 32-bit)."""
        if _s32(self.r[(op >> 21) & 31]) <= 0:
            self.delay_target = _branch_target(self.pc, op)

    def _op_bgtz(self, op):
        """BGTZ rs, offset: taken if rs > 0 (signed 32-bit)."""
        if _s32(self.r[(op >> 21) & 31]) > 0:
            self.delay_target = _branch_target(self.pc, op)

    # -- immediates --------------------------------------------------------------------

    def _op_addi(self, op):
        """ADDI rt, rs, immediate: the sign-extended immediate added; no overflow trap
        (DOC; TEST ROM: ``op_addi``)."""
        r = self.r
        r[(op >> 16) & 31] = (r[(op >> 21) & 31] + _simm16(op)) & M32

    def _op_addiu(self, op):
        """ADDIU rt, rs, immediate: the sign-extended immediate added."""
        r = self.r
        r[(op >> 16) & 31] = (r[(op >> 21) & 31] + _simm16(op)) & M32

    def _op_slti(self, op):
        """SLTI rt, rs, immediate: 1 if rs < the sign-extended immediate, signed."""
        r = self.r
        r[(op >> 16) & 31] = 1 if _s32(r[(op >> 21) & 31]) < _simm16(op) else 0

    def _op_sltiu(self, op):
        """SLTIU rt, rs, immediate: the immediate sign-extended to 32 bits, then compared
        unsigned (MIPS III)."""
        r = self.r
        r[(op >> 16) & 31] = 1 if r[(op >> 21) & 31] < (_simm16(op) & M32) else 0

    def _op_andi(self, op):
        """ANDI rt, rs, immediate: zero-extended."""
        r = self.r
        r[(op >> 16) & 31] = r[(op >> 21) & 31] & (op & 0xFFFF)

    def _op_ori(self, op):
        """ORI rt, rs, immediate: zero-extended."""
        r = self.r
        r[(op >> 16) & 31] = r[(op >> 21) & 31] | (op & 0xFFFF)

    def _op_xori(self, op):
        """XORI rt, rs, immediate: zero-extended."""
        r = self.r
        r[(op >> 16) & 31] = r[(op >> 21) & 31] ^ (op & 0xFFFF)

    def _op_lui(self, op):
        """LUI rt, immediate: the immediate in bits 31-16."""
        self.r[(op >> 16) & 31] = (op & 0xFFFF) << 16

    # -- loads and stores (DMEM, any address, wrapping inside DMEM) -----------------------

    def _op_lb(self, op):
        """LB rt, offset(base): a byte, sign-extended to 32 bits."""
        r = self.r
        value = self._dmem_read8(_address(r[(op >> 21) & 31], op))
        r[(op >> 16) & 31] = (value - ((value & 0x80) << 1)) & M32

    def _op_lh(self, op):
        """LH rt, offset(base): two bytes at any address, sign-extended (TEST ROM:
        ``op_lh``, DMEM[0xFFF] gives 0xFFFF8FBA: the second byte is DMEM[0x000])."""
        r = self.r
        value = self._dmem_read16(_address(r[(op >> 21) & 31], op))
        r[(op >> 16) & 31] = (value - ((value & 0x8000) << 1)) & M32

    def _op_lw(self, op):
        """LW rt, offset(base): four bytes at any address (TEST ROM: ``op_lw``)."""
        r = self.r
        r[(op >> 16) & 31] = self._dmem_read32(_address(r[(op >> 21) & 31], op))

    def _op_lbu(self, op):
        """LBU rt, offset(base): a byte, zero-extended."""
        r = self.r
        r[(op >> 16) & 31] = self._dmem_read8(_address(r[(op >> 21) & 31], op))

    def _op_lhu(self, op):
        """LHU rt, offset(base): two bytes at any address, zero-extended."""
        r = self.r
        r[(op >> 16) & 31] = self._dmem_read16(_address(r[(op >> 21) & 31], op))

    def _op_lwu(self, op):
        """LWU rt, offset(base): as LW on 32-bit registers (TEST ROM: ``op_lwu``, "it
        seems to do the same thing as LW"; settles decisions.md P4/U6)."""
        r = self.r
        r[(op >> 16) & 31] = self._dmem_read32(_address(r[(op >> 21) & 31], op))

    def _op_sb(self, op):
        """SB rt, offset(base): rt's low byte."""
        r = self.r
        self._dmem_write8(_address(r[(op >> 21) & 31], op), r[(op >> 16) & 31] & 0xFF)

    def _op_sh(self, op):
        """SH rt, offset(base): rt's low two bytes at any address (TEST ROM: ``op_sh``)."""
        r = self.r
        self._dmem_write16(_address(r[(op >> 21) & 31], op), r[(op >> 16) & 31] & 0xFFFF)

    def _op_sw(self, op):
        """SW rt, offset(base): rt at any address (TEST ROM: ``op_sw``)."""
        r = self.r
        self._dmem_write32(_address(r[(op >> 21) & 31], op), r[(op >> 16) & 31])

    # -- COP0: the board's SP and DP registers ----------------------------------------------

    def _op_mfc0(self, op):
        """MFC0 rt, c(rd): the board's register rd (c0-c7 SP, c8-c15 DPC: DOC, Interface);
        a sync point. rd's fifth bit is passed through: whether c16-c31 alias c0-c15 is
        the board's (decisions.md P7)."""
        self.r[(op >> 16) & 31] = self._cop0_read((op >> 11) & 31)

    def _op_mtc0(self, op):
        """MTC0 rt, c(rd): rt to the board's register rd; a sync point."""
        self._cop0_write((op >> 11) & 31, self.r[(op >> 16) & 31])
