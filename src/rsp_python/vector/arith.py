# SPDX-License-Identifier: MIT
"""Rung 4: the vector unit's adds and subtracts (VADD, VSUB, VADDC, VSUBC, VABS) and the
undocumented computational rows (VSUT, VADDB, VSUBB, VACCB, VSUCB, VSAD, VSAC, VSUM,
V30, V31, VEXTT, VEXTQ, VEXTN, V59, VINST, VINSQ, VINSN).

Sources, strongest first:

- TEST ROM: nemu64-test ``src/tests/rsp/op_vector_arithmetic.rs`` (thelemmy, MIT, pinned
  9a8b9f7; Copyright (c) 2021 lemmy-64). Each instruction runs on a console for all 16
  element values, with VCO, VCC and VCE preset to 16 combinations that cover every flag
  state, two vs vectors and five register arrangements (vd, vs, vt all different; vd = vt;
  vd = vs; vs = vt; all three the same); its expected values come from a per-lane model
  restated here as rules (no code taken). tests/test_arith.py runs the same programs and
  expectations on this core. krom's RSPTest/CP2 VADD, VSUB, VABS (Unlicense) and the
  RESERVED programs are the board's judges (n64-python validation/run_krom_rsp.py).
- DOC: n64brew "Reality Signal Processor/CPU Core" rev 5539, "Computational instructions"
  (VADD, VADDC, VABS; the page has no VSUB or VSUBC, U1: CC BY-SA 4.0, facts only).
- OBSERVED (tier 5, a detector): rsp-ruination's C model of the vector unit (Dillonb,
  no licence: run only, through emu-tools-gpl ``tools/rsp-ruination``; this repository
  reads only that program's outputs; validation/run_rsp_ruination.py).

Notation as multiply.py: ``vs<i>`` lane i of vs, ``vt<e(i)>`` the lane the element field
picks (``ELEMENT_LANES``), "signed" a lane read as -32768..32767. ``carry<i>`` is VCO's
bit i, ``ne<i>`` VCO's bit i + 8 (the CPU Core page's names for VCO's halves: carry and
not-equal). Every row here writes ACCUM_LO (bits 15-0 of each accumulator lane) and leaves
ACCUM_MD and ACCUM_HI unchanged (TEST ROM: op_vector_arithmetic reads all three slices back
after every instruction; the multiplies set them to known values first).

**Reading vt before writing vd** (TEST ROM: the vd = vt arrangement gives the same results
as the others, with any broadcast). Lane i of vd may be a lane another lane of vt is read
from, so each handler first copies the eight operand lanes ``vt<e(i)>`` into ACCUM_LO (which
it overwrites anyway), then computes lane by lane from ACCUM_LO and ``vs<i>``. This is a
modelling device, not a claim about the datapath; that the single-lane rows leave exactly
``vt<e(i)>`` in ACCUM_LO (TEST ROM: op_vmov_vrcp) is consistent with it.
"""

from rsp_python.vector.element import ELEMENT_LANES

LANES = 8
M16 = 0xFFFF
#: An accumulator lane's ACCUM_HI and ACCUM_MD (bits 47-16): the rows here keep them.
ACC_HIGH_BITS = 0xFFFFFFFF0000


def _s16(value):
    """A 16-bit lane read as signed."""
    return value - ((value & 0x8000) << 1)


def _clamp16(value):
    """A sum clamped to the signed 16-bit range, as a lane (TEST ROM: VADD, VSUB)."""
    if value < -32768:
        return 0x8000
    if value > 32767:
        return 0x7FFF
    return value & M16


class Arith:
    """The adds, subtracts and undocumented computational rows (mixed into ``RSP``)."""

    def _op_vadd(self, op):
        """VADD vd, vs, vt, e: s = signed vs<i> + signed vt<e(i)> + carry<i>; ACCUM_LO<i>
        = s's low 16 bits; vd<i> = s clamped to -32768..32767; then VCO = 0 (both halves of
        every lane). VCC and VCE unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            s = _s16(vs[i]) + _s16(acc[i] & M16) + ((vco >> i) & 1)
            acc[i] = (acc[i] & ACC_HIGH_BITS) | (s & M16)
            vd[i] = _clamp16(s)
        self.vco = 0

    def _op_vsub(self, op):
        """VSUB vd, vs, vt, e: s = signed vs<i> - signed vt<e(i)> - carry<i>; ACCUM_LO<i>
        = s's low 16 bits; vd<i> = s clamped to -32768..32767; then VCO = 0. VCC and VCE
        unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            s = _s16(vs[i]) - _s16(acc[i] & M16) - ((vco >> i) & 1)
            acc[i] = (acc[i] & ACC_HIGH_BITS) | (s & M16)
            vd[i] = _clamp16(s)
        self.vco = 0

    def _op_vabs(self, op):
        """VABS vd, vs, vt, e: by the sign of vs<i>: negative, r = -vt<e(i)> (for vt<e(i)>
        = 0x8000, ACCUM_LO<i> = 0x8000 and vd<i> = 0x7FFF); zero, r = 0; positive, r =
        vt<e(i)>. ACCUM_LO<i> = vd<i> = r. The flags unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = acc[i] & M16
            s = vs[i]
            if s & 0x8000:
                low = (0x10000 - t) & M16
                result = 0x7FFF if t == 0x8000 else low
            elif s == 0:
                low = 0
                result = 0
            else:
                low = t
                result = t
            acc[i] = (acc[i] & ACC_HIGH_BITS) | low
            vd[i] = result

    def _op_vaddc(self, op):
        """VADDC vd, vs, vt, e: s = unsigned vs<i> + unsigned vt<e(i)> (the carry in is not
        added); ACCUM_LO<i> = vd<i> = s's low 16 bits; carry<i> = bit 16 of s, ne<i> = 0.
        VCC and VCE unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            s = vs[i] + (acc[i] & M16)
            acc[i] = (acc[i] & ACC_HIGH_BITS) | (s & M16)
            vd[i] = s & M16
            vco |= (s >> 16) << i
        self.vco = vco

    def _op_vsubc(self, op):
        """VSUBC vd, vs, vt, e: d = unsigned vs<i> - unsigned vt<e(i)> (the borrow in is
        not subtracted); ACCUM_LO<i> = vd<i> = d's low 16 bits; carry<i> = (d < 0), ne<i>
        = (d != 0). VCC and VCE unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            d = vs[i] - (acc[i] & M16)
            acc[i] = (acc[i] & ACC_HIGH_BITS) | (d & M16)
            vd[i] = d & M16
            if d < 0:
                vco |= 1 << i
            if d != 0:
                vco |= 0x100 << i
        self.vco = vco

    # -- the undocumented rows: ACCUM_LO = vs + vt, vd = 0 (decisions.md P5) --------------

    def _vzero(self, op):
        """The undocumented computational rows' rule: ACCUM_LO<i> = (vs<i> + vt<e(i)>)'s
        low 16 bits; vd<i> = 0; the flags unchanged (TEST ROM: op_vector_arithmetic's
        ``run_vzero``, every one of these rows on consoles)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | ((vs[i] + (acc[i] & M16)) & M16)
            vd[i] = 0

    def _op_vsut(self, op):
        """VSUT (0x12, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vaddb(self, op):
        """VADDB (0x16, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vsubb(self, op):
        """VSUBB (0x17, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vaccb(self, op):
        """VACCB (0x18, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vsucb(self, op):
        """VSUCB (0x19, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vsad(self, op):
        """VSAD (0x1A, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vsac(self, op):
        """VSAC (0x1B, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vsum(self, op):
        """VSUM (0x1C, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0. (On a
        console it needs three instructions after a multiply, or the multiply's late
        accumulator write lands after it: nemu64-test's note; rung 6's pipeline.)"""
        self._vzero(op)

    def _op_v30(self, op):
        """V30 (0x1E, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0 (VSUM's
        pipeline note applies)."""
        self._vzero(op)

    def _op_v31(self, op):
        """V31 (0x1F, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0 (VSUM's
        pipeline note applies)."""
        self._vzero(op)

    def _op_vextt(self, op):
        """VEXTT (0x38, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vextq(self, op):
        """VEXTQ (0x39, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vextn(self, op):
        """VEXTN (0x3A, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_v59(self, op):
        """V59 (0x3B, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vinst(self, op):
        """VINST (0x3C, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vinsq(self, op):
        """VINSQ (0x3D, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)

    def _op_vinsn(self, op):
        """VINSN (0x3E, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)>; vd<i> = 0."""
        self._vzero(op)
