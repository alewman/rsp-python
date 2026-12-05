# SPDX-License-Identifier: MIT
"""rsp-python: a readable, pure-Python core for the Nintendo 64's RSP.

Rung 0 (docs/validation.md): the decode table (``_decode.py``, generated from the
transcription in tests/opcode_rows.py), decode (``decode.py``) and the disassembler and
assembler (``disasm.py``). Rung 1: the class ``RSP`` (``core.py``) and the scalar unit's
48 handlers (``scalar.py``). Rung 2: the COP2 moves and the vector loads and stores
(``vector/loadstore.py``, 28 handlers); the vector unit's computational rows raise
``NotImplementedError`` until rungs 3-5 write them.
"""

from rsp_python._decode import FORMS, Form
from rsp_python.core import RSP
from rsp_python.decode import decode
from rsp_python.disasm import assemble, disassemble

__all__ = ["FORMS", "RSP", "Form", "assemble", "decode", "disassemble"]
