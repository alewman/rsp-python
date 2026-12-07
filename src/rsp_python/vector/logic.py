# SPDX-License-Identifier: MIT
"""Rung 4: the logic instructions (VAND, VNAND, VOR, VNOR, VXOR, VNXOR), the undocumented
logic rows V46 and V47, and the two rows that do nothing, VNOP and VNULL.

Sources, strongest first:

- TEST ROM: nemu64-test ``src/tests/rsp/op_vector_arithmetic.rs`` (thelemmy, MIT, pinned
  9a8b9f7; Copyright (c) 2021 lemmy-64): each logic row on consoles for all 16 elements
  and 16 flag presets, five register arrangements; V46 and V47 by its ``run_vzero``
  (ACCUM_LO = vs + vt, vd = 0), VNOP and VNULL by its ``run_noop`` (nothing changes: not
  vd, not the accumulator, not the flags). Restated as rules; tests/test_arith.py runs
  the same programs. krom's RSPTest/CP2 VAND, VOR, VXOR, VNOP (Unlicense) are the board's
  judges.
- DOC: n64brew "Reality Signal Processor/CPU Core" rev 5539, "Computational instructions"
  (CC BY-SA 4.0, facts only).
- OBSERVED (tier 5): rsp-ruination's model (run only, through emu-tools-gpl).

Notation as arith.py. Every logic row writes ACCUM_LO<i> = vd<i>, leaves ACCUM_MD and
ACCUM_HI and the flags unchanged, and reads vt<e(i)> into ACCUM_LO before writing vd
(arith.py, "Reading vt before writing vd").
"""

from rsp_python.vector.element import ELEMENT_LANES

LANES = 8
M16 = 0xFFFF
#: An accumulator lane's ACCUM_HI and ACCUM_MD (bits 47-16): the rows here keep them.
ACC_HIGH_BITS = 0xFFFFFFFF0000


class Logic:
    """The logic rows, V46/V47, VNOP and VNULL (mixed into ``RSP``)."""

    def _op_vand(self, op):
        """VAND vd, vs, vt, e: ACCUM_LO<i> = vd<i> = vs<i> & vt<e(i)>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = vs[i] & acc[i] & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result

    def _op_vnand(self, op):
        """VNAND vd, vs, vt, e: ACCUM_LO<i> = vd<i> = ~(vs<i> & vt<e(i)>) (16 bits)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = ~(vs[i] & acc[i]) & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result

    def _op_vor(self, op):
        """VOR vd, vs, vt, e: ACCUM_LO<i> = vd<i> = vs<i> | vt<e(i)>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = (vs[i] | acc[i]) & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result

    def _op_vnor(self, op):
        """VNOR vd, vs, vt, e: ACCUM_LO<i> = vd<i> = ~(vs<i> | vt<e(i)>) (16 bits)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = ~(vs[i] | acc[i]) & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result

    def _op_vxor(self, op):
        """VXOR vd, vs, vt, e: ACCUM_LO<i> = vd<i> = vs<i> ^ vt<e(i)>."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = (vs[i] ^ acc[i]) & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result

    def _op_vnxor(self, op):
        """VNXOR vd, vs, vt, e: ACCUM_LO<i> = vd<i> = ~(vs<i> ^ vt<e(i)>) (16 bits)."""
        vr = self.vr
        acc = self.acc
        vs = vr[(op >> 11) & 31]
        vt = vr[(op >> 16) & 31]
        vd = vr[(op >> 6) & 31]
        e = (op >> 21) & 15
        for i in range(LANES):
            acc[i] = (acc[i] & ACC_HIGH_BITS) | vt[ELEMENT_LANES[e][i]]
        for i in range(LANES):
            result = ~(vs[i] ^ acc[i]) & M16
            acc[i] = (acc[i] & ACC_HIGH_BITS) | result
            vd[i] = result

    def _op_v46(self, op):
        """V46 (0x2E, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)> (16 bits); vd<i> = 0;
        the flags unchanged (arith.py's ``_vzero``)."""
        self._vzero(op)

    def _op_v47(self, op):
        """V47 (0x2F, undocumented): ACCUM_LO<i> = vs<i> + vt<e(i)> (16 bits); vd<i> = 0;
        the flags unchanged (arith.py's ``_vzero``)."""
        self._vzero(op)

    def _op_vnop(self, op):
        """VNOP (0x37): nothing changes, whatever its fields hold (TEST ROM:
        op_vector_arithmetic VNOP, run with every register arrangement and element)."""

    def _op_vnull(self, op):
        """VNULL (0x3F, undocumented): nothing changes, as VNOP (TEST ROM:
        op_vector_arithmetic VNULL)."""
