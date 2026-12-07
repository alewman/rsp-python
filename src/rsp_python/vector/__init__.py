# SPDX-License-Identifier: MIT
"""The vector unit's handlers, one module per family (docs/handler-subset.md): rung 2's
``loadstore.py`` (the COP2 moves and every vector load and store), rung 3's ``multiply.py``
(the multiplies, the accumulator, VRNDP/VRNDN, VSAR) and ``element.py`` (the element
field's lanes, shared by every computational row); rung 4's ``arith.py`` (adds,
subtracts, VABS, the undocumented rows), ``select.py`` (compares, clips, VMRG, VMOV) and
``logic.py`` (the logic rows, VNOP, VNULL); rung 5's ``reciprocal.py`` and its generated
``_reciprocal_tables.py``."""
