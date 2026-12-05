# SPDX-License-Identifier: MIT
"""The vector unit's handlers, one module per family (docs/handler-subset.md): rung 2's
``loadstore.py`` (the COP2 moves and every vector load and store), rung 3's ``multiply.py``
(the multiplies, the accumulator, VRNDP/VRNDN, VSAR) and ``element.py`` (the element
field's lanes, shared with rung 4); rungs 4-5 add ``arith.py``, ``select.py``,
``logic.py`` and ``reciprocal.py``."""
