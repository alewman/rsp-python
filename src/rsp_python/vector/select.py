# SPDX-License-Identifier: MIT
"""Rung 4: the select instructions (VLT, VEQ, VNE, VGE, VCL, VCH, VCR, VMRG) and VMOV, with
the rules by which they read and write VCO, VCC and VCE.

Sources, strongest first:

- TEST ROM: nemu64-test (thelemmy, MIT, pinned 9a8b9f7; Copyright (c) 2021 lemmy-64):
  ``src/tests/rsp/op_vector_arithmetic.rs`` (VLT ... VMRG on consoles for all 16 elements
  and 16 flag presets that reach every combination of a lane's five flag bits) and
  ``op_vmov_vrcp.rs`` (VMOV over every vs field, all 16 elements, vd and vt in v0/v1).
  Their per-lane models are restated here as rules (no code taken); tests/test_arith.py
  and tests/test_reciprocal.py run the same programs. krom's RSPTest/CP2 VLT, VEQ, VCL,
  VCR, SORT and LOADSTORE/TransposeMatrixVMOV (Unlicense) are the board's judges.
- DOC: n64brew "Reality Signal Processor/CPU Core" rev 5539, "Select instructions" and
  "Single-lane instructions" (names and one-line descriptions only: the page gives no
  flag rules, U2; CC BY-SA 4.0, facts only).
- OBSERVED (tier 5, a detector): rsp-ruination's model (run only, through emu-tools-gpl;
  validation/run_rsp_ruination.py).

The flags, per lane i (CPU Core page's names; the bit positions are CFC2's, rung 2):

==========  =========  ======================================================
VCO bit i   carry<i>   VADDC's carry, VSUBC's borrow; VCH's "signs differ"
VCO bit i+8 ne<i>      VSUBC's "not equal"; VCH's "neither 0 nor -1 apart"
VCC bit i   lt<i>      the compare's result; VCL/VCH/VCR's low clip
VCC bit i+8 ge<i>      VCL/VCH/VCR's high clip
VCE bit i   vce<i>     VCH's "the sum is -1" (VCE is 8 bits: decisions.md P14)
==========  =========  ======================================================

Notation as arith.py (``vs<i>``, ``vt<e(i)>``); each handler first copies ``vt<e(i)>``
into ACCUM_LO and reads it from there (arith.py, "Reading vt before writing vd"). Every row
here writes ACCUM_LO<i> = vd<i> and leaves ACCUM_MD and ACCUM_HI unchanged (TEST ROM:
op_vector_arithmetic, all three slices read back). The flags' corners the tests do not
reach are named in decisions.md (P21-P23).
"""

from rsp_python.vector.element import ELEMENT_LANES

LANES = 8
M16 = 0xFFFF
#: An accumulator lane's ACCUM_HI and ACCUM_MD (bits 47-16): the rows here keep them.
ACC_HIGH_BITS = 0xFFFFFFFF0000


def _s16(value):
    """A 16-bit lane read as signed."""
    return value - ((value & 0x8000) << 1)


class Select:
    """The compares, clips, merge and VMOV (mixed into ``RSP``)."""

    # -- the compares: VCC's low half from vs against vt, VCO cleared -----------------------

    def _op_vlt(self, op):
        """VLT vd, vs, vt, e: lt<i> = signed vs<i> < signed vt<e(i)>, or the two equal
        while carry<i> and ne<i> are both set; vd<i> = vs<i> if lt<i>, else vt<e(i)>. Then
        VCC = the eight lt<i> (its high half 0), VCO = 0; VCE unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        vcc = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = acc[i] & M16
            s = vs[i]
            on_equal = (vco >> i) & (vco >> (i + 8)) & 1
            lt = _s16(s) < _s16(t) or (s == t and on_equal == 1)
            result = s if lt else t
            if lt:
                vcc |= 1 << i
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result
        self.vcc = vcc
        self.vco = 0

    def _op_veq(self, op):
        """VEQ vd, vs, vt, e: lt<i> = (vs<i> = vt<e(i)>) and ne<i> clear; vd<i> =
        vt<e(i)>. Then VCC = the eight lt<i> (high half 0), VCO = 0; VCE unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        vcc = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = acc[i] & M16
            if vs[i] == t and not (vco >> (i + 8)) & 1:
                vcc |= 1 << i
            vd[i] = t
        self.vcc = vcc
        self.vco = 0

    def _op_vne(self, op):
        """VNE vd, vs, vt, e: lt<i> = (vs<i> != vt<e(i)>) or ne<i>; vd<i> = vs<i>. Then
        VCC = the eight lt<i> (high half 0), VCO = 0; VCE unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        vcc = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            s = vs[i]
            if s != acc[i] & M16 or (vco >> (i + 8)) & 1:
                vcc |= 1 << i
            acc[i] = (acc[i] & ACC_HIGH_BITS) | s
            vd[i] = s
        self.vcc = vcc
        self.vco = 0

    def _op_vge(self, op):
        """VGE vd, vs, vt, e: lt<i> (here "greater or equal") = signed vs<i> > signed
        vt<e(i)>, or the two equal unless carry<i> and ne<i> are both set; vd<i> = vs<i>
        if set, else vt<e(i)>. Then VCC = the eight bits (high half 0), VCO = 0; VCE
        unchanged."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        vcc = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = acc[i] & M16
            s = vs[i]
            on_equal = (vco >> i) & (vco >> (i + 8)) & 1
            ge = _s16(s) > _s16(t) or (s == t and on_equal == 0)
            result = s if ge else t
            if ge:
                vcc |= 1 << i
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result
        self.vcc = vcc
        self.vco = 0

    # -- the clips: VCL, VCH, VCR -------------------------------------------------------------

    def _op_vcl(self, op):
        """VCL vd, vs, vt, e (clip low, the second half of a VCH pair), by carry<i>:

        - carry<i> set: s = unsigned vs<i> + unsigned vt<e(i)> (17 bits). Unless ne<i> is
          set, lt<i> = (s's low 16 bits are 0 and s has no carry out) or (vce<i> and (the
          low 16 bits are 0 or there is no carry out)); else lt<i> keeps its value. vd<i> =
          -vt<e(i)> (16 bits) if lt<i>, else vs<i>. ge<i> keeps its value.
        - carry<i> clear: unless ne<i> is set, ge<i> = unsigned vs<i> >= unsigned vt<e(i)>;
          else ge<i> keeps its value. vd<i> = vt<e(i)> if ge<i>, else vs<i>. lt<i> keeps
          its value.

        Then VCO = 0 and VCE = 0."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = self.vco
        vce = self.vce
        vcc = self.vcc
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = acc[i] & M16
            s = vs[i]
            ne = (vco >> (i + 8)) & 1
            if (vco >> i) & 1:
                total = s + t
                zero = (total & M16) == 0
                carry = total >> 16
                if not ne:
                    lt = (zero and not carry) or (((vce >> i) & 1) == 1 and (zero or not carry))
                    vcc = (vcc & ~(1 << i)) | (int(lt) << i)
                result = (0x10000 - t) & M16 if (vcc >> i) & 1 else s
            else:
                if not ne:
                    vcc = (vcc & ~(0x100 << i)) | (int(s >= t) << (i + 8))
                result = t if (vcc >> (i + 8)) & 1 else s
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result
        self.vcc = vcc
        self.vco = 0
        self.vce = 0

    def _op_vch(self, op):
        """VCH vd, vs, vt, e (clip high), with t = signed vt<e(i)>, s = signed vs<i>:

        - signs differ (carry<i> = 1): ge<i> = t < 0; lt<i> = s + t <= 0; vce<i> = (s + t
          = -1); ne<i> = s + t is neither 0 nor -1; vd<i> = -t (16 bits) if lt<i>, else s.
        - signs equal (carry<i> = 0): lt<i> = t < 0; ge<i> = s - t >= 0; vce<i> = 0; ne<i>
          = (s != t); vd<i> = t if ge<i>, else s.

        VCO, VCC and VCE are all rewritten (every lane's bits)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vco = 0
        vcc = 0
        vce = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = _s16(acc[i] & M16)
            s = _s16(vs[i])
            if (s < 0) != (t < 0):
                total = s + t
                lt = total <= 0
                vco |= 1 << i
                vco |= int(total != 0 and total != -1) << (i + 8)
                vcc |= int(lt) << i
                vcc |= int(t < 0) << (i + 8)
                vce |= int(total == -1) << i
                result = -t & M16 if lt else s & M16
            else:
                ge = s - t >= 0
                vco |= int(s != t) << (i + 8)
                vcc |= int(t < 0) << i
                vcc |= int(ge) << (i + 8)
                result = t & M16 if ge else s & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result
        self.vco = vco
        self.vcc = vcc
        self.vce = vce

    def _op_vcr(self, op):
        """VCR vd, vs, vt, e (clip, one's complement), with t = signed vt<e(i)>, s = signed
        vs<i>:

        - signs differ: ge<i> = t < 0; lt<i> = s + t < 0; vd<i> = ~t (16 bits) if lt<i>,
          else s.
        - signs equal: lt<i> = t < 0; ge<i> = s - t >= 0; vd<i> = t if ge<i>, else s.

        VCC is rewritten; then VCO = 0 and VCE = 0."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vcc = 0
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            t = _s16(acc[i] & M16)
            s = _s16(vs[i])
            if (s < 0) != (t < 0):
                lt = s + t < 0
                vcc |= int(lt) << i
                vcc |= int(t < 0) << (i + 8)
                result = ~t & M16 if lt else s & M16
            else:
                ge = s - t >= 0
                vcc |= int(t < 0) << i
                vcc |= int(ge) << (i + 8)
                result = t & M16 if ge else s & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result
        self.vcc = vcc
        self.vco = 0
        self.vce = 0

    # -- the merge ----------------------------------------------------------------------------

    def _op_vmrg(self, op):
        """VMRG vd, vs, vt, e: vd<i> = vs<i> if lt<i> (VCC's low half), else vt<e(i)>.
        VCC and VCE unchanged; VCO = 0 (TEST ROM: op_vector_arithmetic VMRG's model clears
        both halves of VCO)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        vcc = self.vcc
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = vs[i] if (vcc >> i) & 1 else acc[i] & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result
        self.vco = 0

    # -- the single-lane move -----------------------------------------------------------------

    def _op_vmov(self, op):
        """VMOV vd[de], vt[e]: de is the vs field's low three bits (the destination lane;
        bits 4-3 ignored); vd<de> = vt<e(de)> (the element field applies as a broadcast,
        read at lane de); no other lane of vd changes. ACCUM_LO<i> = vt<e(i)> for all eight
        lanes. The flags unchanged (TEST ROM: op_vmov_vrcp VMOV, all 32 vs values and 16
        elements, ACCUM_HI and ACCUM_MD read back unchanged; the flags OBSERVED:
        rsp-ruination)."""
        vr = self.vr
        acc = self.acc
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        de = (op >> 11) & 7
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        vd[de] = acc[de] & M16
