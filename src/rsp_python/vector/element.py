# SPDX-License-Identifier: MIT
"""The element field of the computational and select instructions: which lane of vt each
lane i reads (the broadcast modifier). Shared by rung 3's multiplies and rung 4's
arithmetic, select and logic rows; a handler indexes it as ``ELEMENT_LANES[e][i]``.

Sources: DOC n64brew "Reality Signal Processor/CPU Core" rev 5539, "Broadcast modifier"
(its table of the 16 values, "Lanes being accessed"; CC BY-SA 4.0, facts only); TEST ROM
nemu64-test (thelemmy, MIT, 9a8b9f7): its multiply tests run with e = 0, 1 (no
broadcast), 1q, 0h, 1h, 2h, 3h and single lanes on consoles, and their expectations hold
only with this table (tests/test_multiply.py).

- e = 0 and 1: no broadcast, lane i reads lane i.
- e = 2, 3 (``0q``, ``1q``): each pair of lanes reads the pair's lane ``e & 1``.
- e = 4-7 (``0h``-``3h``): each half reads lane ``e & 3`` of the half.
- e = 8-15 (``0``-``7``): every lane reads lane ``e & 7``.
"""

ELEMENT_LANES = (
    (0, 1, 2, 3, 4, 5, 6, 7),
    (0, 1, 2, 3, 4, 5, 6, 7),
    (0, 0, 2, 2, 4, 4, 6, 6),
    (1, 1, 3, 3, 5, 5, 7, 7),
    (0, 0, 0, 0, 4, 4, 4, 4),
    (1, 1, 1, 1, 5, 5, 5, 5),
    (2, 2, 2, 2, 6, 6, 6, 6),
    (3, 3, 3, 3, 7, 7, 7, 7),
    (0, 0, 0, 0, 0, 0, 0, 0),
    (1, 1, 1, 1, 1, 1, 1, 1),
    (2, 2, 2, 2, 2, 2, 2, 2),
    (3, 3, 3, 3, 3, 3, 3, 3),
    (4, 4, 4, 4, 4, 4, 4, 4),
    (5, 5, 5, 5, 5, 5, 5, 5),
    (6, 6, 6, 6, 6, 6, 6, 6),
    (7, 7, 7, 7, 7, 7, 7, 7),
)
