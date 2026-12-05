# SPDX-License-Identifier: MIT
"""Rung 3: the multiplies, the 48-bit accumulator, the clamps, VRNDP/VRNDN and VSAR.

Sources, strongest first:

- TEST ROM: nemu64-test ``src/tests/rsp`` (thelemmy, MIT, pinned 9a8b9f7; Copyright (c)
  2021 lemmy-64): ``op_vmulf.rs``, ``op_vmulu.rs``, ``op_vmulq.rs``, ``op_vmud[lmnh].rs``,
  ``op_vmacf.rs``, ``op_vmacu.rs``, ``op_vmacq.rs``, ``op_vmad[lmnh].rs``, ``op_vrndp.rs``,
  ``op_vrndn.rs``, ``op_vsar.rs`` and ``stresstests.rs`` (every input pair of VMULF ...
  VMADN against a model). Programs run on consoles by their author; their expected values
  (tables, and the models in ``stresstests.rs`` and ``op_vmacq.rs``) are restated here as
  rules, no code taken; tests/test_multiply.py runs the same programs and expectations.
  krom's RSPTest/CP2 VMULF, VMACF, VMUDL, VMUDN, VMADL, VMADN and VSAR (Unlicense) are the
  board's judges (n64-python validation/run_krom_rsp.py).
- DOC: n64brew "Reality Signal Processor/CPU Core" rev 5539, "Accumulator", "Clamping",
  "Broadcast modifier" and "Computational instructions" (CC BY-SA 4.0, facts only). Where
  the page and the tests disagree, the tests win, cited both ways (decisions.md P15-P17).

The state: ``acc[i]`` is lane i of the accumulator, held as an unsigned 48-bit number
(bits 47-32 ``ACCUM_HI``, 31-16 ``ACCUM_MD``, 15-0 ``ACCUM_LO``: DOC "Accumulator"), and
read as a signed 48-bit number (DOC "Clamping": "always treated as a signed 48-bit
number"). Every sum wraps at 48 bits (TEST ROM: the "accumulator itself overflowed" tests
of VMACU, VMADH, VMADL, VMADM, VMADN, VRNDP and VRNDN: a positive lane wraps to negative
and the clamp then sees the wrapped value).

Operands: ``vs<i>`` is lane i of vs; ``vt<e(i)>`` is the lane the element field picks
(``ELEMENT_LANES``, element.py). "signed" reads a lane as -32768..32767, "unsigned" as
0..65535. Every handler reads all its operands before it writes vd (TEST ROM: each test
repeats its instruction with vd = vs and vd = vt and expects the same result), so it first
computes the eight accumulator lanes, then writes vd from them.

The clamps, each on ``a = acc<i>`` as a signed 48-bit number:

- **signed** (``_clamp_signed``): ``a >> 16`` clamped to -32768..32767 (DOC "Clamping",
  ``clamp_signed``; TEST ROM: every signed multiply's expectations and models).
- **unsigned** (``_clamp_unsigned``, VMULU and VMACU): ``a >> 16`` below 0 gives 0, above
  32767 gives 0xFFFF, else itself (DOC "Clamping", ``clamp_unsigned``: "the saturating
  threshold is 15-bit, but the saturated value is 16-bit"; TEST ROM: VMULU's 0x8000 x
  0x8000 = 0x8000_8000 gives 0xFFFF, stresstests VMULU and VMACU).
- **low** (``_clamp_low``, VMUDL, VMUDN, VMADL, VMADN): ``a``'s low 16 bits while ``a >>
  16`` is within -32768..32767, else 0 (below) or 0xFFFF (above) (TEST ROM: stresstests
  VMADL and VMADN; op_vmadn and op_vmadl overflow). For VMUDL and VMUDN the products can
  never leave the range, so the clamp never acts there (arithmetic, not a hypothesis).
- **quarter** (``_clamp_quarter``, VMULQ and VMACQ): ``a >> 17`` clamped to
  -32768..32767, then its low four bits cleared (TEST ROM: op_vmulq, op_vmacq's model,
  stresstests VMULQ).
"""

from rsp_python.vector.element import ELEMENT_LANES

LANES = 8
M16 = 0xFFFF
M48 = 0xFFFFFFFFFFFF
#: VMULF and VMULU add half of a result step before the clamp (TEST ROM: op_vmulf, op_vmulu,
#: stresstests "+ 0x8000"; DOC: "with rounding"). The accumulating forms add none (TEST
#: ROM: op_vmacf "VMACF" lane 3, acc 0xC000 + 0x4000 gives 0x1_0000; decisions.md P15).
ROUND = 0x8000
#: VMULQ adds 31 to a negative product before it is placed at bit 16 (TEST ROM: op_vmulq,
#: stresstests VMULQ "+ 0x1F0000"); VMACQ moves the accumulator by 32 << 16 (op_vmacq).
VMULQ_ROUND = 31 << 16
VMACQ_STEP = 32 << 16
#: VSAR's element values for the three slices (TEST ROM: op_vsar, e = 8, 9, 10; DOC: the
#: CPU Core page names the slices but not the encoding).
VSAR_HI = 8
VSAR_MD = 9
VSAR_LO = 10


def _s16(value):
    """A 16-bit lane read as signed."""
    return value - ((value & 0x8000) << 1)


def _s48(value):
    """An accumulator lane (48 bits) read as signed."""
    return value - ((value & 0x800000000000) << 1)


def _clamp_signed(a):
    """The signed clamp of accumulator lane ``a`` (the module docstring)."""
    v = _s48(a) >> 16
    if v < -32768:
        return 0x8000
    if v > 32767:
        return 0x7FFF
    return v & M16


def _clamp_unsigned(a):
    """The unsigned clamp of accumulator lane ``a``."""
    v = _s48(a) >> 16
    if v < 0:
        return 0
    if v > 32767:
        return 0xFFFF
    return v


def _clamp_low(a):
    """The low clamp of accumulator lane ``a``: ACCUM_LO while ``a >> 16`` fits 16 signed
    bits, else 0 or 0xFFFF."""
    v = _s48(a) >> 16
    if v < -32768:
        return 0
    if v > 32767:
        return 0xFFFF
    return a & M16


def _clamp_quarter(a):
    """The clamp of VMULQ and VMACQ: ``a >> 17``, signed-clamped, low four bits cleared."""
    v = _s48(a) >> 17
    if v < -32768:
        return 0x8000
    if v > 32767:
        return 0x7FF0
    return v & 0xFFF0


class Multiply:
    """The multiplies, VRNDP/VRNDN and VSAR, mixed into ``RSP`` (core.py). Fields: vd bits
    10-6, vs bits 15-11, vt bits 20-16, the element bits 24-21 (DOC "Computational
    instructions")."""

    # -- the products without accumulation --------------------------------------------------

    def _op_vmulf(self, op):
        """VMULF vd, vs, vt, e: acc<i> = signed vs<i> x signed vt<e(i)> x 2 + 0x8000;
        vd<i> = signed clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2 + ROUND) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    def _op_vmulu(self, op):
        """VMULU vd, vs, vt, e: acc<i> = signed vs<i> x signed vt<e(i)> x 2 + 0x8000;
        vd<i> = unsigned clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2 + ROUND) & M48
        for i in range(LANES):
            vd[i] = _clamp_unsigned(acc[i])

    def _op_vmulq(self, op):
        """VMULQ vd, vs, vt, e: p = signed vs<i> x signed vt<e(i)>, placed at bit 16, plus
        31 << 16 when p is negative; vd<i> = quarter clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            p = (_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]])) << 16
            if p < 0:
                p += VMULQ_ROUND
            acc[i] = p & M48
        for i in range(LANES):
            vd[i] = _clamp_quarter(acc[i])

    def _op_vmudl(self, op):
        """VMUDL vd, vs, vt, e: acc<i> = (unsigned vs<i> x unsigned vt<e(i)>) >> 16;
        vd<i> = low clamp of acc<i> (always ACCUM_LO here)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (vs[i] * vt[ELEMENT_LANES[e][i]]) >> 16
        for i in range(LANES):
            vd[i] = _clamp_low(acc[i])

    def _op_vmudm(self, op):
        """VMUDM vd, vs, vt, e: acc<i> = signed vs<i> x unsigned vt<e(i)>; vd<i> = signed
        clamp of acc<i> (always ACCUM_MD here)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (_s16(vs[i]) * vt[ELEMENT_LANES[e][i]]) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    def _op_vmudn(self, op):
        """VMUDN vd, vs, vt, e: acc<i> = unsigned vs<i> x signed vt<e(i)>; vd<i> = low
        clamp of acc<i> (always ACCUM_LO here)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (vs[i] * _s16(vt[ELEMENT_LANES[e][i]])) & M48
        for i in range(LANES):
            vd[i] = _clamp_low(acc[i])

    def _op_vmudh(self, op):
        """VMUDH vd, vs, vt, e: acc<i> = (signed vs<i> x signed vt<e(i)>) << 16; vd<i> =
        signed clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = ((_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]])) << 16) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    # -- the accumulating forms: the same products added to acc<i>, wrapping at 48 bits -----

    def _op_vmacf(self, op):
        """VMACF vd, vs, vt, e: acc<i> += signed vs<i> x signed vt<e(i)> x 2 (no rounding);
        vd<i> = signed clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] + _s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    def _op_vmacu(self, op):
        """VMACU vd, vs, vt, e: acc<i> += signed vs<i> x signed vt<e(i)> x 2 (no rounding);
        vd<i> = unsigned clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] + _s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]]) * 2) & M48
        for i in range(LANES):
            vd[i] = _clamp_unsigned(acc[i])

    def _op_vmacq(self, op):
        """VMACQ vd: vs, vt and e are ignored. With a = acc<i> (signed 48 bits): when bit
        21 of a is clear, a moves 32 << 16 towards zero (up if a >> 22 is negative, down if
        positive, not at all if zero); vd<i> = quarter clamp of a."""
        acc = self.acc
        vd = self.vr[(op >> 6) & 31]
        for i in range(LANES):
            a = _s48(acc[i])
            if (a & VMACQ_STEP) == 0:
                if (a >> 22) < 0:
                    a += VMACQ_STEP
                elif (a >> 22) > 0:
                    a -= VMACQ_STEP
            acc[i] = a & M48
        for i in range(LANES):
            vd[i] = _clamp_quarter(acc[i])

    def _op_vmadl(self, op):
        """VMADL vd, vs, vt, e: acc<i> += (unsigned vs<i> x unsigned vt<e(i)>) >> 16;
        vd<i> = low clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] + ((vs[i] * vt[ELEMENT_LANES[e][i]]) >> 16)) & M48
        for i in range(LANES):
            vd[i] = _clamp_low(acc[i])

    def _op_vmadm(self, op):
        """VMADM vd, vs, vt, e: acc<i> += signed vs<i> x unsigned vt<e(i)>; vd<i> = signed
        clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] + _s16(vs[i]) * vt[ELEMENT_LANES[e][i]]) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    def _op_vmadn(self, op):
        """VMADN vd, vs, vt, e: acc<i> += unsigned vs<i> x signed vt<e(i)>; vd<i> = low
        clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] + vs[i] * _s16(vt[ELEMENT_LANES[e][i]])) & M48
        for i in range(LANES):
            vd[i] = _clamp_low(acc[i])

    def _op_vmadh(self, op):
        """VMADH vd, vs, vt, e: acc<i> += (signed vs<i> x signed vt<e(i)>) << 16; vd<i> =
        signed clamp of acc<i>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] + ((_s16(vs[i]) * _s16(vt[ELEMENT_LANES[e][i]])) << 16)) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    # -- rounding by the accumulator's sign ---------------------------------------------------

    def _op_vrndp(self, op):
        """VRNDP vd, vs, vt, e: x = signed vt<e(i)>, shifted left 16 when bit 0 of the vs
        field is set (the field is a flag, not a register); when acc<i> is not negative,
        acc<i> += x; vd<i> = signed clamp of acc<i>."""
        acc = self.acc
        vt = self.vr[(op >> 16) & 31]
        vd = self.vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        shift = ((op >> 11) & 1) << 4
        for i in range(LANES):
            a = _s48(acc[i])
            if a >= 0:
                acc[i] = (a + (_s16(vt[ELEMENT_LANES[e][i]]) << shift)) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    def _op_vrndn(self, op):
        """VRNDN vd, vs, vt, e: as VRNDP, but x is added when acc<i> is negative."""
        acc = self.acc
        vt = self.vr[(op >> 16) & 31]
        vd = self.vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        shift = ((op >> 11) & 1) << 4
        for i in range(LANES):
            a = _s48(acc[i])
            if a < 0:
                acc[i] = (a + (_s16(vt[ELEMENT_LANES[e][i]]) << shift)) & M48
        for i in range(LANES):
            vd[i] = _clamp_signed(acc[i])

    # -- reading the accumulator --------------------------------------------------------------

    def _op_vsar(self, op):
        """VSAR vd, e: vd<i> = ACCUM_HI<i> for e = 8, ACCUM_MD<i> for 9, ACCUM_LO<i> for
        10, and 0 for every other e; vs and vt are ignored, the accumulator is unchanged
        (TEST ROM: op_vsar, all 15 of e = 0..14; the accumulator reads back unchanged after
        three VSARs in every multiply test)."""
        acc = self.acc
        vd = self.vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            if e == VSAR_HI:
                vd[i] = acc[i] >> 32
            elif e == VSAR_MD:
                vd[i] = (acc[i] >> 16) & M16
            elif e == VSAR_LO:
                vd[i] = acc[i] & M16
            else:
                vd[i] = 0
