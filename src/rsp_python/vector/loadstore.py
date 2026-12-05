# SPDX-License-Identifier: MIT
"""Rung 2: the COP2 moves (MFC2, MTC2, CFC2, CTC2) and every vector load and store.

Sources, strongest first:

- TEST ROM: nemu64-test ``src/tests/rsp`` (thelemmy, MIT, pinned 9a8b9f7; Copyright (c)
  2021 lemmy-64): ``op_vector_loads.rs``, ``op_vector_stores.rs``, ``op_mfc2_mtc2.rs``,
  ``op_cfc2_ctc2.rs``. Programs run on consoles by their author, whose expected values
  (written in their source as a model of each instruction, and in their "Findings" and
  "Lessons learned" comments) are restated here as rules; no code is taken, and each rule
  below names its test. tests/test_loadstore.py runs the same programs and expectations.
  krom's RSPTest/CP2/LOADSTORE (Unlicense: LTV, STV, LWV, SWV, the transpose idiom) is the
  board's judge (n64-python validation/run_krom_rsp.py).
- DOC: n64brew "Reality Signal Processor/CPU Core" rev 5539, "Loads and stores", "Scalar
  loads", "Scalar stores", "128-bit vector loads" and "VU/SU Moves" (CC BY-SA 4.0, facts
  only). Where the page and the hardware-run test disagree, the test wins (the brief's rule)
  and both are cited: decisions.md P2 (SWV), P3 (LRV), P4 (LWV), P8 (the offset scales).

The register file is ``vr[v][lane]``, 16-bit lanes; byte ``b`` of a register (0-15,
big-endian, as the page numbers them) is lane ``b >> 1``, its high half when ``b`` is even.
The helpers ``_vr_byte`` and ``_vr_set_byte`` are that mapping and nothing else.

Rules common to the loads and stores (TEST ROM unless marked):

- The address is ``GPR[base] + offset x scale`` with the 7-bit signed offset, scale 1, 2, 4,
  8 for B/S/L/D, 16 for Q/R, 8 for P/U, 16 for H/F/W/T (decisions.md P8: the scales nemu64-
  test's assembler writes, under which its hardware-run expectations hold; the CPU Core
  page's pseudo-code for the first two groups). Its low 12 bits pick a DMEM byte, and every
  byte of an access wraps inside DMEM (op_vector_loads "LSV/LLV/LDV (overflow)" at 0xFFx).
- Each byte is one ``_dmem_read8``/``_dmem_write8`` (HYPOTHESIS, decisions.md P13: what the
  board sees as one access of the 128-bit memory; no program we hold tells them apart, except
  through a CPU collision, n64-python decisions.md).
- **Loads** never wrap inside the register: bytes that would pass byte 15 are not loaded
  (op_vector_loads, "Findings"; DOC: "fewer bytes are processed"). **Stores** wrap inside
  the register: the source byte is ``(element + i) & 15`` (op_vector_stores, "Findings";
  DOC: "the element access wraps within the vector and a full-size store is always
  performed").
"""

DMEM_MASK = 0xFFF
M32 = 0xFFFFFFFF

#: LFV: for lane k of its temporary, the byte read is aligned + (misalignment + SIGN[k] x e
#: + ADD[k]) & 15 (TEST ROM: op_vector_loads LFV, its eight ``temp.set16`` lines, lane 0
#: the only one adding e).
LFV_SIGN = (1, -1, -1, -1, -1, -1, -1, -1)
LFV_ADD = (0, 4, 8, 12, 8, 12, 0, 4)

#: SFV: per element 0-15, whether the store writes register data (1) or zeros (0), and the
#: four source lanes (TEST ROM: op_vector_stores SFV's table: e = 0, 1, 4, 5, 8, 11, 12, 15
#: store lanes; every other e stores four zero bytes).
SFV_VALID = (1, 1, 0, 0, 1, 1, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1)
SFV_LANES = (
    (0, 1, 2, 3), (6, 7, 4, 5), (0, 0, 0, 0), (0, 0, 0, 0),
    (1, 2, 3, 0), (7, 4, 5, 6), (0, 0, 0, 0), (0, 0, 0, 0),
    (4, 5, 6, 7), (0, 0, 0, 0), (0, 0, 0, 0), (3, 0, 1, 2),
    (5, 6, 7, 4), (0, 0, 0, 0), (0, 0, 0, 0), (0, 1, 2, 3),
)  # fmt: skip


def _offset(op):
    """Bits 6-0, the load's or store's offset, sign-extended (before scaling)."""
    return (op & 0x7F) - ((op & 0x40) << 1)


def _s16(value):
    """A 16-bit value sign-extended to 32 bits, as a register holds it."""
    return (value - ((value & 0x8000) << 1)) & M32


class LoadStore:
    """The COP2 moves and the vector loads and stores, mixed into ``RSP`` (core.py)."""

    # -- shared helpers (the lint's HELPERS) ------------------------------------------------

    def _vr_byte(self, v, b):
        """Byte ``b`` (0-15, big-endian) of vector register ``v``."""
        lane = self.vr[v][(b >> 1) & 7]
        if b & 1:
            return lane & 0xFF
        return lane >> 8

    def _vr_set_byte(self, v, b, value):
        """Byte ``b`` (0-15) of vector register ``v`` becomes ``value``; its lane's other
        byte is kept."""
        vd = self.vr[v]
        lane = (b >> 1) & 7
        if b & 1:
            vd[lane] = (vd[lane] & 0xFF00) | (value & 0xFF)
        else:
            vd[lane] = (vd[lane] & 0x00FF) | ((value & 0xFF) << 8)

    def _vls_address(self, op, shift):
        """GPR[base] + offset << shift, in 12 bits (the scale: decisions.md P8)."""
        return (self.r[(op >> 21) & 31] + (_offset(op) << shift)) & DMEM_MASK

    def _load_scalar(self, op, size, shift):
        """LBV/LSV/LLV/LDV: ``size`` bytes from the address (any alignment, wrapping in
        DMEM) to bytes e.. of vt, stopping at byte 15."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, shift)
        for i in range(8):
            if i < size and e + i < 16:
                self._vr_set_byte(v, e + i, self._dmem_read8(address + i))

    def _store_scalar(self, op, size, shift):
        """SBV/SSV/SLV/SDV: ``size`` bytes, from vt byte (e + i) & 15, to the address
        (any alignment, wrapping in DMEM)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, shift)
        for i in range(8):
            if i < size:
                self._dmem_write8(address + i, self._vr_byte(v, (e + i) & 15))

    # -- moves between the scalar and the vector unit ---------------------------------------

    def _op_mfc2(self, op):
        """MFC2 rt, vs[e]: bytes e and (e + 1) & 15 of vs, sign-extended from 16 bits
        (TEST ROM: op_mfc2_mtc2 MFC2, "for e==15, there IS wrap-around"; DOC: VU/SU
        Moves). r0 stays 0 (the core clears it)."""
        v = (op >> 11) & 31
        e = (op >> 7) & 15
        value = (self._vr_byte(v, e) << 8) | self._vr_byte(v, (e + 1) & 15)
        self.r[(op >> 16) & 31] = _s16(value)

    def _op_mtc2(self, op):
        """MTC2 rt, vs[e]: rt's bits 15-8 to byte e, bits 7-0 to byte e + 1; at e = 15
        only byte 15 is written, nothing wraps to byte 0 or the next register (TEST ROM:
        op_mfc2_mtc2 MTC2; DOC: VU/SU Moves)."""
        v = (op >> 11) & 31
        e = (op >> 7) & 15
        value = self.r[(op >> 16) & 31]
        self._vr_set_byte(v, e, value >> 8)
        if e < 15:
            self._vr_set_byte(v, e + 1, value)

    def _op_cfc2(self, op):
        """CFC2 rt, vc: the control register the low two bits of rd name, 0 VCO, 1 VCC, 2
        and 3 VCE (TEST ROM: op_cfc2_ctc2 CFC2WeirdIndexes, all 32 numbers); VCO and VCC
        sign-extended from 16 bits, VCE (8 bits) never (TEST ROM: CTC2CFC2, 0xFFFF8678
        and 0x00000084). The element field is ignored (DOC)."""
        n = (op >> 11) & 3
        if n == 0:
            value = _s16(self.vco)
        elif n == 1:
            value = _s16(self.vcc)
        else:
            value = self.vce
        self.r[(op >> 16) & 31] = value

    def _op_ctc2(self, op):
        """CTC2 rt, vc: rt to the control register the low two bits of rd name (as CFC2):
        VCO and VCC keep 16 bits, VCE 8 (TEST ROM: op_cfc2_ctc2 CTC2CFC2, 0x11223344 reads
        back 0x44; CTC2WeirdIndexes, numbers 3-31 write the register n & 3 names)."""
        n = (op >> 11) & 3
        value = self.r[(op >> 16) & 31]
        if n == 0:
            self.vco = value & 0xFFFF
        elif n == 1:
            self.vcc = value & 0xFFFF
        else:
            self.vce = value & 0xFF

    # -- loads (LWC2) -------------------------------------------------------------------------

    def _op_lbv(self, op):
        """LBV vt[e], offset(base): one byte to byte e (TEST ROM: op_vector_loads LBV)."""
        self._load_scalar(op, 1, 0)

    def _op_lsv(self, op):
        """LSV vt[e], offset x 2(base): two bytes to bytes e.., stopping at 15 (TEST ROM:
        op_vector_loads LSV, LSV (overflow))."""
        self._load_scalar(op, 2, 1)

    def _op_llv(self, op):
        """LLV vt[e], offset x 4(base): four bytes (TEST ROM: LLV, LLV (overflow))."""
        self._load_scalar(op, 4, 2)

    def _op_ldv(self, op):
        """LDV vt[e], offset x 8(base): eight bytes (TEST ROM: LDV, LDV (overflow))."""
        self._load_scalar(op, 8, 3)

    def _op_lqv(self, op):
        """LQV vt[e], offset x 16(base): the bytes from the address to the end of its
        16-byte line, to bytes e.., stopping at 15; never past the line, so never across the
        end of DMEM (TEST ROM: op_vector_loads LQV, LQV (end of DMEM); DOC: 128-bit vector
        loads)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        count = 16 - (address & 15)
        for i in range(16):
            if i < count and e + i < 16:
                self._vr_set_byte(v, e + i, self._dmem_read8(address + i))

    def _op_lrv(self, op):
        """LRV vt[e], offset x 16(base): the bytes from the start of the address's 16-byte
        line (``address & ~15``) up to, not including, the address; the byte k of them goes
        to vt byte e + 16 - (address & 15) + k, if that is at most 15 (TEST ROM:
        op_vector_loads LRV, LRV (start of DMEM); decisions.md P3: the page's ``& ~16`` is
        overruled, its ``& ~15`` reading settled)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        count = address & 15
        start = address & ~15
        for k in range(16):
            if k < count and e + 16 - count + k < 16:
                self._vr_set_byte(v, e + 16 - count + k, self._dmem_read8(start + k))

    def _op_lpv(self, op):
        """LPV vt[e], offset x 8(base): lane i = the byte at (address & ~7) + ((address &
        7) - e + i) & 15, in bits 15-8; all eight lanes are written (TEST ROM:
        op_vector_loads LPV, LPV (end of DMEM))."""
        vt = self.vr[(op >> 16) & 31]
        e = (op >> 7) & 15
        address = self._vls_address(op, 3)
        start = address & ~7
        for i in range(8):
            vt[i] = self._dmem_read8(start + (((address & 7) - e + i) & 15)) << 8

    def _op_luv(self, op):
        """LUV vt[e], offset x 8(base): as LPV, the byte in bits 14-7 (TEST ROM:
        op_vector_loads LUV, LUV (end of DMEM))."""
        vt = self.vr[(op >> 16) & 31]
        e = (op >> 7) & 15
        address = self._vls_address(op, 3)
        start = address & ~7
        for i in range(8):
            vt[i] = self._dmem_read8(start + (((address & 7) - e + i) & 15)) << 7

    def _op_lhv(self, op):
        """LHV vt[e], offset x 16(base): as LUV with every other byte, lane i from
        (address & ~7) + ((address & 7) - e + 2i) & 15 (TEST ROM: op_vector_loads LHV,
        LHV (end of DMEM))."""
        vt = self.vr[(op >> 16) & 31]
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        for i in range(8):
            vt[i] = self._dmem_read8(start + (((address & 7) - e + 2 * i) & 15)) << 7

    def _op_lfv(self, op):
        """LFV vt[e], offset x 16(base): a temporary of eight lanes, lane k = the byte at
        (address & ~7) + ((address & 7) + LFV_SIGN[k] x e + LFV_ADD[k]) & 15 in bits 14-7;
        then its bytes e .. e + 7 (stopping at 15) go to the same bytes of vt (TEST ROM:
        op_vector_loads LFV, LFV Zero Extended)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        for b in range(16):
            if e <= b < e + 8:
                k = b >> 1
                lane = (
                    self._dmem_read8(start + (((address & 7) + LFV_SIGN[k] * e + LFV_ADD[k]) & 15))
                    << 7
                )
                if b & 1:
                    self._vr_set_byte(v, b, lane)
                else:
                    self._vr_set_byte(v, b, lane >> 8)

    def _op_lwv(self, op):
        """LWV vt[e], offset x 16(base): no effect; the register is unchanged (TEST ROM:
        op_vector_loads LWV, "doesn't seem to exist - the register will be unchanged", for
        nine elements and eleven alignments; krom RSPTest/CP2/LOADSTORE/LWV agrees on the
        board). Whether it reads DMEM is not observable here: no access is made
        (HYPOTHESIS, decisions.md P4)."""

    def _op_ltv(self, op):
        """LTV vt[e], offset x 16(base): eight registers, the group of vt (vt & ~7): lane i
        goes to register (vt & ~7) + ((e >> 1) + i) & 7, from the two bytes at
        (address & ~7) + ((address & 8) + e + 2i) & 15 and the one after it, & 15 (TEST ROM:
        op_vector_loads LTV, 576 cases; the other 24 registers untouched)."""
        vr = self.vr
        group = (op >> 16) & 24
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        odd = address & 8
        for i in range(8):
            hi = self._dmem_read8(start + ((odd + e + 2 * i) & 15))
            lo = self._dmem_read8(start + ((odd + e + 2 * i + 1) & 15))
            vr[group + (((e >> 1) + i) & 7)][i] = (hi << 8) | lo

    # -- stores (SWC2) ------------------------------------------------------------------------

    def _op_sbv(self, op):
        """SBV vt[e], offset(base): byte e (TEST ROM: op_vector_stores SBV)."""
        self._store_scalar(op, 1, 0)

    def _op_ssv(self, op):
        """SSV vt[e], offset x 2(base): bytes e, (e + 1) & 15 (TEST ROM: SSV)."""
        self._store_scalar(op, 2, 1)

    def _op_slv(self, op):
        """SLV vt[e], offset x 4(base): four bytes, wrapping in the register (TEST ROM:
        SLV; DOC: "slv with element=15 stores VPR[vt][15,0..2]")."""
        self._store_scalar(op, 4, 2)

    def _op_sdv(self, op):
        """SDV vt[e], offset x 8(base): eight bytes, wrapping in the register (TEST ROM:
        SDV)."""
        self._store_scalar(op, 8, 3)

    def _op_sqv(self, op):
        """SQV vt[e], offset x 16(base): to the end of the address's 16-byte line, from vt
        byte (e + i) & 15 (TEST ROM: op_vector_stores SQV)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        count = 16 - (address & 15)
        for i in range(16):
            if i < count:
                self._dmem_write8(address + i, self._vr_byte(v, (e + i) & 15))

    def _op_srv(self, op):
        """SRV vt[e], offset x 16(base): from the start of the address's 16-byte line up to,
        not including, the address; byte k from vt byte (e + 16 - (address & 15) + k) & 15
        (TEST ROM: op_vector_stores SRV, at three bases)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        count = address & 15
        start = address & ~15
        for k in range(16):
            if k < count:
                self._dmem_write8(start + k, self._vr_byte(v, (e + 16 - count + k) & 15))

    def _op_spv(self, op):
        """SPV vt[e], offset x 8(base): eight bytes at the address (any alignment): byte i
        is lane (e + i) & 7 shifted right by 8, or by 7 when (e + i) & 8 (TEST ROM:
        op_vector_stores SPV)."""
        vt = self.vr[(op >> 16) & 31]
        e = (op >> 7) & 15
        address = self._vls_address(op, 3)
        for i in range(8):
            if (e + i) & 8:
                self._dmem_write8(address + i, vt[(e + i) & 7] >> 7)
            else:
                self._dmem_write8(address + i, vt[(e + i) & 7] >> 8)

    def _op_suv(self, op):
        """SUV vt[e], offset x 8(base): as SPV with the shifts swapped, 7 normally and 8
        when (e + i) & 8 (TEST ROM: op_vector_stores SUV)."""
        vt = self.vr[(op >> 16) & 31]
        e = (op >> 7) & 15
        address = self._vls_address(op, 3)
        for i in range(8):
            if (e + i) & 8:
                self._dmem_write8(address + i, vt[(e + i) & 7] >> 8)
            else:
                self._dmem_write8(address + i, vt[(e + i) & 7] >> 7)

    def _op_shv(self, op):
        """SHV vt[e], offset x 16(base): eight bytes to (address & ~7) + ((address & 7) +
        2i) & 15, byte i = bits 14-7 of vt bytes e + 2i and e + 2i + 1 (both & 15) (TEST
        ROM: op_vector_stores SHV)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        for i in range(8):
            value = (self._vr_byte(v, (e + 2 * i) & 15) << 8) | self._vr_byte(
                v, (e + 2 * i + 1) & 15
            )
            self._dmem_write8(start + (((address & 7) + 2 * i) & 15), value >> 7)

    def _op_sfv(self, op):
        """SFV vt[e], offset x 16(base): four bytes to (address & ~7) + ((address & 7) +
        4i) & 15, byte i = bits 14-7 of lane SFV_LANES[e][i]; for the eight elements
        SFV_VALID marks 0, four zero bytes (TEST ROM: op_vector_stores SFV)."""
        vt = self.vr[(op >> 16) & 31]
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        for i in range(4):
            value = 0
            if SFV_VALID[e]:
                value = vt[SFV_LANES[e][i]] >> 7
            self._dmem_write8(start + (((address & 7) + 4 * i) & 15), value)

    def _op_swv(self, op):
        """SWV vt[e], offset x 16(base): all sixteen bytes, byte i from vt byte (e + i) &
        15 to (address & ~7) + ((address & 7) + i) & 15: a rotation inside the 16 bytes
        from the address's 8-byte boundary (TEST ROM: op_vector_stores SWV, assembled as
        SWC2 opcode 0x0A; krom RSPTest/CP2/LOADSTORE/LWV's SWV half on the board;
        decisions.md P2, settled)."""
        v = (op >> 16) & 31
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        for i in range(16):
            self._dmem_write8(start + (((address & 7) + i) & 15), self._vr_byte(v, (e + i) & 15))

    def _op_stv(self, op):
        """STV vt[e], offset x 16(base): sixteen bytes from the eight registers of vt's
        group: with s = address & ~7, byte i goes to s + (address + i) & 15, from register
        (vt & ~7) + ((i >> 1) - (s >> 1) + (e >> 1)) & 7, its byte (i + s) & 15 (TEST ROM:
        op_vector_stores STV, 720 cases)."""
        group = (op >> 16) & 24
        e = (op >> 7) & 15
        address = self._vls_address(op, 4)
        start = address & ~7
        for i in range(16):
            v = group + (((i >> 1) - (start >> 1) + (e >> 1)) & 7)
            self._dmem_write8(start + ((address + i) & 15), self._vr_byte(v, (i + start) & 15))
