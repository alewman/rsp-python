#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""rsp-ruination's vector model as a detector: its records replayed on this core.

rsp-ruination (Dillonb, pinned 511b838) has no licence: this repository never fetches,
keeps or reads it. emu-tools-gpl builds its C model of the vector unit as a program,
``rspr-model`` (``$EMU_TOOLS_GPL/tools/rsp-ruination``, era3-44), whose README documents
the interface used here and nothing more: in stream mode (``--ruination``) it writes the
torture test's own input sequence as self-contained records, ``<input state> => status=ok
op=NAME e=E <output state>``; in case mode it reads input states and writes the same
records. Each record's input half is loaded into a fresh core, the instruction word is
executed, and every piece of state the record's output half names is compared.

What a record is worth (the tool's README, "What the outputs are worth"): the C model's
answer, computed on the host. Its author tuned it until the ROM ran clean on his console,
which nobody here has seen happen: a detector (OBSERVED, tier 5), not a measurement. Where
it and nemu64-test (hardware-run, MIT) disagree, nemu64-test wins and the record is
classified, not fixed to match (the brief's rule; decisions.md P21-P25).

    export EMU_TOOLS_GPL=/data/emu/emu-tools-gpl            # (the path is the machine's)
    python3 validation/run_rsp_ruination.py --python .venv-pypy/bin/python
    python3 validation/run_rsp_ruination.py --op vcl --tests 64 --show 5

Default sample per opcode: four slices of 512 tests (the stream's tests 0, 31,752, 63,504
and 95,256 onward; 16 records each, one per element), 32,768 records an opcode, 1,310,720
for the 40; plus a case-mode sample of 2,048 records per opcode from pseudo-random states
(every flag, the accumulator and the divider's latch random; the stream starts from zero
and reaches only the states its own sequence leads to).

Exit status 0 when every record is equal or classified (no unexplained difference).
"""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rsp_python import RSP  # noqa: E402
from rsp_python.vector.element import ELEMENT_LANES  # noqa: E402

M16 = 0xFFFF
SLICE_FIRSTS = (0, 31_752, 63_504, 95_256)


def tool() -> Path:
    base = os.environ.get("EMU_TOOLS_GPL")
    if not base:
        raise SystemExit("EMU_TOOLS_GPL is not set (emu-tools-gpl's checkout)")
    path = Path(base) / "tools" / "rsp-ruination" / "build" / "rspr-model"
    if not path.exists():
        raise SystemExit(f"{path} not built: emu-tools-gpl tools/rsp-ruination/build.py")
    return path


def lanes(text: str) -> list[int]:
    return [int(text[k : k + 4], 16) for k in range(0, 32, 4)]


def fields(half: str) -> dict[str, str]:
    return dict(token.split("=", 1) for token in half.split())


def fresh_core() -> RSP:
    return RSP(bytearray(0x1000), bytearray(0x1000), lambda n: 0, lambda n, v: None, lambda: None)


def load(core: RSP, state: dict[str, str]) -> None:
    for v in range(32):
        core.vr[v][:] = lanes(state[f"v{v}"]) if f"v{v}" in state else [0] * 8
    hi = lanes(state.get("acch", "0" * 32))
    md = lanes(state.get("accm", "0" * 32))
    lo = lanes(state.get("accl", "0" * 32))
    for i in range(8):
        core.acc[i] = (hi[i] << 32) | (md[i] << 16) | lo[i]
    core.vcc = int(state.get("vcc", "0"), 16)
    core.vco = int(state.get("vco", "0"), 16)
    core.vce = int(state.get("vce", "0"), 16)
    core.div_in = int(state.get("divin", "0"), 16)
    core.div_out = int(state.get("divout", "0"), 16)
    core.div_dp = int(state.get("divin_loaded", "0"))


def observe(core: RSP, names: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in names:
        if name.startswith("v") and name[1:].isdigit():
            out[name] = "".join(f"{x:04X}" for x in core.vr[int(name[1:])])
        elif name == "acch":
            out[name] = "".join(f"{a >> 32:04X}" for a in core.acc)
        elif name == "accm":
            out[name] = "".join(f"{(a >> 16) & M16:04X}" for a in core.acc)
        elif name == "accl":
            out[name] = "".join(f"{a & M16:04X}" for a in core.acc)
        elif name in ("vcc", "vco"):
            out[name] = f"{getattr(core, name):04X}"
        elif name == "vce":
            out[name] = f"{core.vce:02X}"
        elif name == "divin":
            out[name] = f"{core.div_in:04X}"
        elif name == "divout":
            out[name] = f"{core.div_out:04X}"
        elif name == "divin_loaded":
            out[name] = str(core.div_dp)
    return out


def _lanes_vcl_sum_10000(state: dict[str, str]) -> int:
    """The lanes (as a VCC low-half mask) where VCL reads carry<i> = 1, ne<i> = 0 and
    unsigned vs<i> + vt<e(i)> = 0x10000 exactly."""
    word = int(state["insn"], 16)
    vs = lanes(state[f"v{(word >> 11) & 31}"])
    vt = lanes(state[f"v{(word >> 16) & 31}"])
    e = (word >> 21) & 15
    vco = int(state["vco"], 16)
    mask = 0
    for i in range(8):
        t = vt[ELEMENT_LANES[e][i]]
        if (vco >> i) & 1 and not (vco >> (i + 8)) & 1 and vs[i] + t == 0x10000:
            mask |= 1 << i
    return mask


def _broadcast(vector: str, e: int) -> str:
    """A register's text with the element field applied as a broadcast (ACCUM_LO's form)."""
    v = lanes(vector)
    return "".join(f"{v[ELEMENT_LANES[e][i]]:04X}" for i in range(8))


def classify(op: str, state: dict, result: dict, got: dict, differing: set[str]) -> str | None:
    """A known disagreement between the model and the core, where the core follows
    nemu64-test (hardware-run): the classes that together explain every differing piece of
    state (joined with '+'), or None if any is unexplained. Each class is checked by its
    condition, not by its opcode alone (docs/validation.md, rungs 4-5):

    - ``vcl-sum-0x10000``: VCL with carry<i> set, ne<i> clear and vs<i> + vt<e(i)> =
      0x10000 (low half 0 with a carry out). The model's lt<i> is not nemu64-test's
      ``(zero and not carry) or (vce and (zero or not carry))``; op_vector_arithmetic VCL
      runs exactly these pairs (0x8000 + 0x8000, 0xFFFF + 0x0001, 0x0001 + 0xFFFF) with
      vce<i> both 0 and 1 on consoles. Only lt<i> differs: vd<i> is -vt<e(i)> or vs<i>, the
      same number when the two sum to 0x10000.
    - ``vrcp-clears-latch``: VRCP or VRSQ with the latch loaded: the model keeps div_dp,
      the core empties it (nemu64-test VRCPHSetsInputForVRCPL: VRCPH, then VRCP or VRSQ,
      then VRCPL or VRSQL reads no high half: 0x9E1B / 0xC2FF on consoles).
    - ``latch-after-use``: VRCPL or VRSQL: the model zeroes div_in, the core keeps it. Not
      observable: div_in is read only while div_dp = 1, and only VRCPH/VRSQH set div_dp,
      writing div_in as they do (both leave div_dp = 0 here).
    - ``acc-reads-vt-after-write``: a single-lane row with vd = vt: the model's ACCUM_LO is
      the broadcast of vt as the row left it (lane de rewritten), the core's of vt as it
      was (nemu64-test's RegisterCombinations tests run vd = vt for every element and
      expect ACCUM_LO = the input vt, on consoles).
    - ``negative-low-zero``: VRCPL or VRSQL with the latch loaded, a negative high half
      and a low half of 0 (x = h << 16, h >= 0x8000): only vd<de> differs. The core takes
      ~x as the magnitude below -32768 (nemu64-test's model, which ``stresstests_div``
      compares with a console's RSP for every 32-bit input); the model's differs by one
      unit in these inputs.
    """
    word = int(state["insn"], 16)
    e = (word >> 21) & 15
    vt = (word >> 16) & 31
    vd = (word >> 6) & 31
    left = set(differing)
    found: list[str] = []
    if op == "vcl" and left == {"vcc"}:
        diff = int(got["vcc"], 16) ^ int(result["vcc"], 16)
        if diff and not diff & 0xFF00 and not diff & ~_lanes_vcl_sum_10000(state):
            found.append("vcl-sum-0x10000")
            left.discard("vcc")
    if (
        op in ("vrcp", "vrsq")
        and "divin_loaded" in left
        and state["divin_loaded"] == "1"
        and result["divin_loaded"] == "1"
        and got["divin_loaded"] == "0"
    ):
        found.append("vrcp-clears-latch")
        left.discard("divin_loaded")
    if (
        op in ("vrcpl", "vrsql")
        and "divin" in left
        and result["divin"] == "0000"
        and result["divin_loaded"] == got["divin_loaded"] == "0"
    ):
        found.append("latch-after-use")
        left.discard("divin")
    single_lane = ("vrcp", "vrcpl", "vrcph", "vrsq", "vrsql", "vrsqh", "vmov")
    if (
        op in single_lane
        and "accl" in left
        and vd == vt
        and got["accl"] == _broadcast(state[f"v{vt}"], e)
        and result["accl"] == _broadcast(result[f"v{vd}"], e)
    ):
        found.append("acc-reads-vt-after-write")
        left.discard("accl")
    if (
        op in ("vrcpl", "vrsql")
        and f"v{vd}" in left
        and state["divin_loaded"] == "1"
        and int(state["divin"], 16) & 0x8000
        and lanes(state[f"v{vt}"])[e & 7] == 0
    ):
        de = (word >> 11) & 7
        model, core = lanes(result[f"v{vd}"]), lanes(got[f"v{vd}"])
        if all(model[i] == core[i] for i in range(8) if i != de):
            found.append("negative-low-zero")
            left.discard(f"v{vd}")
    return "+".join(found) if found and not left else None


def compare(lines: list[str], show: int) -> tuple[Counter, list[str]]:
    counts: Counter = Counter()
    shown: list[str] = []
    core = fresh_core()
    for line in lines:
        if " => " not in line:
            continue
        left, right = line.split(" => ", 1)
        state = fields(left)
        result = fields(right)
        if result.get("status") != "ok":
            counts["unsupported"] += 1
            continue
        op = result["op"]
        load(core, state)
        word = int(state["insn"], 16)
        handler = core._handlers.get(word) or core._resolve(word)
        handler(word)
        names = [n for n in result if n not in ("status", "op", "e")]
        got = observe(core, names)
        differing = {n for n in names if got[n] != result[n]}
        if not differing:
            counts["equal"] += 1
            continue
        cls = classify(op, state, result, got, differing)
        counts[f"classified:{cls}" if cls else f"unexplained:{op}"] += 1
        if cls is None and len(shown) < show:
            shown.append(
                f"{line}\n    core: " + " ".join(f"{n}={got[n]}" for n in sorted(differing))
            )
    return counts, shown


def stream(op: str, first: int, tests: int) -> list[str]:
    done = subprocess.run(
        [str(tool()), "--ruination", "--op", op, "--tests", str(tests), "--first", str(first)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.splitlines()


def random_cases(op: str, funct: int, count: int, seed: int) -> list[str]:
    """Case-mode input lines: random registers, accumulator, flags and divider state."""
    rng = random.Random(f"{seed}:{op}")
    edges = (0x0000, 0x0001, 0x7FFF, 0x8000, 0x8001, 0xFFFF, 0xFFFE)

    def lane() -> int:
        return rng.choice(edges) if rng.random() < 0.3 else rng.getrandbits(16)

    def vector() -> str:
        return "".join(f"{lane():04X}" for _ in range(8))

    out = []
    for _ in range(count):
        e = rng.randrange(16)
        vs, vt, vd = rng.randrange(32), rng.randrange(32), rng.randrange(32)
        insn = 0x4A000000 | e << 21 | vt << 16 | vs << 11 | vd << 6 | funct
        regs = {f"v{r}": vector() for r in {vs, vt, vd}}
        out.append(
            f"insn={insn:08X} "
            + " ".join(f"{k}={v}" for k, v in regs.items())
            + f" acch={vector()} accm={vector()} accl={vector()}"
            + f" vcc={rng.getrandbits(16):04X} vco={rng.getrandbits(16):04X}"
            + f" vce={rng.getrandbits(8):02X} divin={rng.getrandbits(16):04X}"
            + f" divin_loaded={rng.getrandbits(1)} divout={rng.getrandbits(16):04X}"
        )
    return out


def cases(lines: list[str]) -> list[str]:
    done = subprocess.run(
        [str(tool()), "-"], input="\n".join(lines) + "\n", capture_output=True, text=True,
        check=True,
    )  # fmt: skip
    return done.stdout.splitlines()


def job(args: tuple[str, int, int, int, int, int]) -> tuple[str, Counter, list[str]]:
    op, funct, tests, random_count, seed, show = args
    total: Counter = Counter()
    shown: list[str] = []
    for first in SLICE_FIRSTS:
        counts, more = compare(stream(op, first, tests), show - len(shown))
        total += counts
        shown += more
    if random_count:
        counts, more = compare(cases(random_cases(op, funct, random_count, seed)), 0)
        total.update({f"random:{k}": v for k, v in counts.items()})
        if show > len(shown):
            _, more = compare(cases(random_cases(op, funct, random_count, seed)), show)
            shown += more[: show - len(shown)]
    return op, total, shown


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--python", help="re-run under this interpreter (PyPy is faster)")
    parser.add_argument("--op", help="opcodes, comma-separated (default: all 40)")
    parser.add_argument("--tests", type=int, default=512, help="tests per slice (default 512)")
    parser.add_argument("--random", type=int, default=2048, help="random cases per opcode")
    parser.add_argument("--seed", type=int, default=45)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--show", type=int, default=3, help="unexplained records to print")
    args = parser.parse_args()
    if args.python and os.path.realpath(args.python) != os.path.realpath(sys.executable):
        argv = [a for a in sys.argv[1:] if not a.startswith("--python")]
        if "--python" in sys.argv[1:]:
            k = sys.argv.index("--python")
            argv = sys.argv[1:k] + sys.argv[k + 2 :]
        env = {**os.environ, "PYPY_GC_NURSERY": "1M"}
        return subprocess.call(
            ["nice", "taskset", "-c", "0-19,21-31", args.python, __file__, *argv], env=env
        )
    listing = subprocess.run([str(tool()), "--list-ops"], capture_output=True, text=True,
                             check=True).stdout.split()  # fmt: skip
    ops = dict(zip(listing[::2], (int(f, 16) for f in listing[1::2]), strict=True))
    chosen = args.op.split(",") if args.op else list(ops)
    work = [(op, ops[op], args.tests, args.random, args.seed, args.show) for op in chosen]
    grand: Counter = Counter()
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for op, counts, shown in pool.map(job, work):
            grand += counts
            bad = sum(v for k, v in counts.items() if "unexplained" in k)
            classified = sum(v for k, v in counts.items() if "classified" in k)
            equal = counts["equal"] + counts["random:equal"]
            print(f"{op:6} equal {equal:7}  classified {classified:6}  unexplained {bad:6}")
            for text in shown:
                print("  " + text.replace("\n", "\n  "))
    equal = grand["equal"] + grand["random:equal"]
    classified = sum(v for k, v in grand.items() if "classified" in k)
    bad = sum(v for k, v in grand.items() if "unexplained" in k)
    print(f"total: {equal + classified + bad} records; equal {equal}, classified {classified},"
          f" unexplained {bad}")  # fmt: skip
    for key in sorted(k for k in grand if "classified" in k):
        print(f"  {key}: {grand[key]}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
