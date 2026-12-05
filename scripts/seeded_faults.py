#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Seeded one-line faults in the core: each applied to a fresh copy of ``src/``, ``tests/``
and ``scripts/`` (new timestamps, no ``reference/``, so the reference-reading tests skip), the unit
tests run against the copy, and each fault must be caught (methodology: a gate that cannot
fail proves nothing).

    python3 scripts/seeded_faults.py                       # this interpreter
    python3 scripts/seeded_faults.py --python .venv-pypy/bin/python

The first four are the brief's (era3-29): the PC not wrapping at 4 KiB, a misaligned DMEM
load not wrapping inside DMEM, BREAK not reaching the board (so SP_STATUS gets neither HALT
nor BROKE), a 64-bit opcode decoded as legal. The rest aim at the scalar unit's other
documented rules. Board-side faults (SP_STATUS, DMA, the interrupt) are n64-python's
``scripts/seeded_faults.py``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FAULTS = [
    (
        "PC does not wrap at 4 KiB",
        "src/rsp_python/core.py",
        "self.pc = (pc + 4) & PC_MASK",
        "self.pc = (pc + 4) & 0x1FFC",
    ),
    (
        "misaligned DMEM word load clamps at 0xFFF instead of wrapping",
        "src/rsp_python/core.py",
        "| dmem[(address + 3) & DMEM_MASK]",
        "| dmem[min((address & DMEM_MASK) + 3, DMEM_MASK)]",
    ),
    (
        "BREAK does not reach the board (no HALT, no BROKE)",
        "src/rsp_python/core.py",
        "        self.on_break()",
        "        self.instructions += 0",
    ),
    (
        "a 64-bit opcode decoded as legal (DADDU as ADDU)",
        "src/rsp_python/_decode.py",
        "mask=0xFC00003F,\n        match=0x00000021,",
        "mask=0xFC000033,\n        match=0x00000021,",
    ),
    (
        "JAL's link does not wrap at 4 KiB",
        "src/rsp_python/scalar.py",
        "        self.r[31] = (self.pc + 4) & PC_MASK",
        "        self.r[31] = self.pc + 4",
    ),
    (
        "SRA shifts in zeros",
        "src/rsp_python/scalar.py",
        "r[(op >> 11) & 31] = (_s32(r[(op >> 16) & 31]) >> ((op >> 6) & 31)) & M32",
        "r[(op >> 11) & 31] = r[(op >> 16) & 31] >> ((op >> 6) & 31)",
    ),
    (
        "r0 not cleared after an instruction",
        "src/rsp_python/core.py",
        "        self.r[0] = 0",
        "        self.r[0] = self.r[0]",
    ),
    (
        "BGEZAL links after reading rs's new value",
        "src/rsp_python/scalar.py",
        "        taken = not r[(op >> 21) & 31] & 0x80000000\n"
        "        r[31] = (self.pc + 4) & PC_MASK",
        "        r[31] = (self.pc + 4) & PC_MASK\n"
        "        taken = not r[(op >> 21) & 31] & 0x80000000",
    ),
    (
        "SP_PC write keeps a pending branch",
        "src/rsp_python/core.py",
        "        self.pc = value & PC_MASK\n        self.delay_target = -1",
        "        self.pc = value & PC_MASK",
    ),
    (
        "ADDI traps on overflow (result discarded)",
        "src/rsp_python/scalar.py",
        "        r[(op >> 16) & 31] = (r[(op >> 21) & 31] + _simm16(op)) & M32\n\n"
        "    def _op_addiu",
        "        if 0 <= r[(op >> 21) & 31] + _simm16(op) <= M32:\n"
        "            r[(op >> 16) & 31] = (r[(op >> 21) & 31] + _simm16(op)) & M32\n\n"
        "    def _op_addiu",
    ),
]


def run(python: str, tree: Path) -> bool:
    """True when the unit tests fail on ``tree`` (the fault was caught)."""
    done = subprocess.run(
        ["nice", "taskset", "-c", "0-19,21-31", "timeout", "600",
         python, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
        cwd=tree, capture_output=True, text=True, check=False,
    )  # fmt: skip
    return done.returncode != 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    args.python = os.path.abspath(args.python)  # the tests run in another directory
    caught = 0
    with tempfile.TemporaryDirectory(prefix="rsp-faults-") as tmp:
        clean = Path(tmp) / "clean"
        for part in ("src", "tests", "scripts"):
            shutil.copytree(ROOT / part, clean / part, copy_function=shutil.copyfile,
                            ignore=shutil.ignore_patterns("__pycache__"))  # fmt: skip
        shutil.copyfile(ROOT / "pyproject.toml", clean / "pyproject.toml")
        if run(args.python, clean):
            print("the clean tree fails: no fault can be judged")
            return 1
        for n, (name, path, old, new) in enumerate(FAULTS):
            tree = Path(tmp) / f"fault{n}"
            shutil.copytree(clean, tree, copy_function=shutil.copyfile)
            source = (tree / path).read_text()
            if source.count(old) != 1:
                print(f"{name}: the fault's text is not found exactly once in {path}")
                return 1
            (tree / path).write_text(source.replace(old, new))
            hit = run(args.python, tree)
            caught += hit
            print(f"{'caught' if hit else 'MISSED'}: {name}")
    print(f"{caught} / {len(FAULTS)} caught")
    return 0 if caught == len(FAULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
