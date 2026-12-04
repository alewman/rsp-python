# SPDX-License-Identifier: MIT
"""rsp-python: a readable, pure-Python core for the Nintendo 64's RSP.

Rung 0 (docs/validation.md): the decode table (``_decode.py``, generated from the
transcription in tests/opcode_rows.py), decode (``decode.py``) and the disassembler and
assembler (``disasm.py``). No instruction runs yet: the class ``RSP`` arrives with rung 1.
"""

from rsp_python._decode import FORMS, Form
from rsp_python.decode import decode
from rsp_python.disasm import assemble, disassemble

__all__ = ["FORMS", "Form", "assemble", "decode", "disassemble"]
