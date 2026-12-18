"""Arithmetic for models that get it wrong now and then: a safe calculator, and a check of the sums written in a text
("(120 + 16) × 12 + 140 = 1,868"). Used by research, the Agent and the browser agent."""
from __future__ import annotations

import ast
import math
import operator
import re

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod,
       ast.FloorDiv: operator.floordiv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCTIONS = {"sum": lambda *a: math.fsum(a), "round": round, "min": min, "max": max, "abs": abs, "sqrt": math.sqrt,
             "mean": lambda *a: math.fsum(a) / len(a)}
SIGNS = str.maketrans({"×": "*", "·": "*", "⋅": "*", "÷": "/", "−": "-", "–": "-", "$": " ", "€": " ", "£": " ", "\u00a0": " ", "\u202f": " "})


def calculate(expression: str) -> float:
    """The value of a sum. ValueError when it is anything else."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", str(expression).translate(SIGNS))
    text = re.sub(r"(?<=[\d)])\s*[x]\s*(?=[\d(])", "*", text).replace("^", "**").strip()
    if len(text) > 2000:
        raise ValueError("too long")

    def go(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](go(n.operand))
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 200 or abs(a) > 1e6):
                raise ValueError("too large")
            return OPS[type(n.op)](a, b)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCTIONS and not n.keywords:
            args = [x for a in n.args for x in ([go(e) for e in a.elts] if isinstance(a, (ast.List, ast.Tuple)) else [go(a)])]
            return FUNCTIONS[n.func.id](*args)
        raise ValueError("only numbers, + - * / ( ) and " + ", ".join(FUNCTIONS))
    try:
        v = float(go(ast.parse(text, mode="eval").body))
    except (SyntaxError, TypeError, ZeroDivisionError, OverflowError, MemoryError, RecursionError) as e:
        raise ValueError(str(e) or "not a sum") from None
    if not math.isfinite(v):
        raise ValueError("no finite result")
    return v


def show(v: float) -> str:
    return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.4f}".rstrip("0").rstrip(".")


SIDE = re.compile(r"[\d.,$€£×·⋅*+\-−–/÷()\s x]+")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def told(line: str) -> tuple[str, str, bool, str] | None:
    """A sum told in words: "$30 × 4 × 12 = $1,440, plus $35 × 4 = $140 activation, plus tax = $192 → $1,748"."""
    parts = re.split(r"→|⇒|\bfor a total of\b|\bin all:|\bcomes to\b", line)
    end = re.match(r"\s*[~≈$€£]*\s*(\d[\d,]*(?:\.\d+)?)(?!\s*[%\d×·⋅*x/+])", parts[1]) if len(parts) == 2 else None
    if not end or re.search(r"\b(minus|less|off|discount|credit|save|or)\b", parts[0], re.I):
        return None
    pieces, values = re.split(r",?\s*\bplus\b", parts[0]), []
    for piece in pieces:
        after = re.findall(r"[=≈]\s*[~$€£]*\s*(\d[\d,]*(?:\.\d+)?)(?!\s*[%×·⋅*x/+])", piece)
        money = re.findall(r"[$€£]\s*(\d[\d,]*(?:\.\d+)?)", piece)
        if after:
            values.append(after[-1])
        elif len(money) == 1 and not re.search(r"[×·⋅*/%]|\d\s*x\s*\d|\b(per|each|every)\b", piece):
            values.append(money[0])
        else:
            return None
    if len(values) < 2 or values[-1].strip(",") == end[1].strip(","):       # (the last one is the running total already)
        return None
    num = lambda n: float(n.replace(",", ""))  # noqa: E731
    v = math.fsum(map(num, values))
    return f"{' + '.join(values)} → {end[1]}", show(round(v, 2)), abs(v - num(end[1])) <= 0.51 + v * 0.0005, end[1]


def checked(text: str) -> list[tuple[str, str, bool, str]]:
    """The sums in a text: (as written, the right result, whether it is what was written, what stands after the =). Only plain ones it is sure about:
    numbers and signs on the left, a number on the right."""
    out = []
    for line in re.sub(r"\*\*|__|`|\\(?=[*$])", "", str(text)).splitlines():
        if sum_ := told(line):
            out.append(sum_)
        parts = re.split(r"\s*(?<![<>=!:])(=|≈)(?!=)\s*", line)
        for i in range(0, len(parts) - 2, 2):
            left = SIDE.findall(parts[i])[-1:] if SIDE.search(parts[i]) and SIDE.findall(parts[i])[-1] and \
                parts[i].endswith(SIDE.findall(parts[i])[-1]) else []
            right = re.match(r"\s*[~$€£]*\s*(-?\d[\d,]*(?:\.\d+)?)(\s*%)?", parts[i + 2])
            if not left or not right or right[2]:
                continue
            a = left[0].strip().strip(",.").strip()
            before = parts[i][:len(parts[i]) - len(left[0])]
            if len(NUM.findall(a)) < 2 or re.match(r"[+*/×÷·⋅x)−–-]", a) or a.count("(") != a.count(")") or \
                    re.search(r"(%|\w[(]?|\b(of|per|plus|minus|times|by|and|half|twice|double|to|from|every))\s*$" if not left[0][:1].isspace() else
                              r"(%|\b(of|per|plus|minus|times|by|and|half|twice|double|to|from|every))$", before, re.I):
                continue                     # (words in between, "30 a line × 4": not all of the sum is there)
            rest = parts[i + 2][right.end():]
            if re.match(r"\s*[×·⋅*+/÷x−-]\s*[$€£(]*\d", rest):
                try:                         # "= 288 + 1,188 + 60 = 1,536": the next step of the same sum
                    want = calculate(SIDE.match(parts[i + 2])[0].strip().rstrip(".,"))
                except ValueError:
                    continue
                places, after = 2, SIDE.match(parts[i + 2])[0]
            else:
                want, places = float(right[1].replace(",", "")), len(right[1].partition(".")[2])
                after = right[1]
            try:
                v = calculate(a)
            except ValueError:
                continue
            slack = 0.51 * 10 ** -places + (abs(v) * 0.02 if parts[i + 1] == "≈" or re.match(r"\s*~", parts[i + 2]) else abs(v) * 0.0005)
            out.append((f"{a} {parts[i + 1]} {right[0].strip()}", show(round(v, 2)), abs(v - want) <= slack, after))
    return list(dict.fromkeys(out))


def wrong(text: str) -> list[tuple[str, str]]:
    """Those that do not add up: [("(120 + 16) × 12 + 140 = 1,868", "1,772")]."""
    return [(a, b) for a, b, fine, _ in checked(text) if not fine]


def results(text: str) -> list[str]:
    """The numbers after the = of the sums that do add up."""
    return [n for _, _, fine, after in checked(text) if fine for n in NUM.findall(after)]


MIND = re.compile(r"((?:^|[.!?>]\s)\W*correction\b\W{0,4}:|\bone correction to flag\b|\b(oh|no),? wait\b|\bwait,|\bscratch that\b|\bon second thought\b|"
                  r"\blet me (correct|redo|recalculate|re-?check)\b|\bmy (first|earlier|initial) (pass|answer|draft|table)\b.{0,80}\b(wrong|mistake)|"
                  r"\bthat was wrong\b)", re.I | re.M)


def wavers(text: str) -> str:
    """Where a text corrects itself on the way ("All four have. … Correction: three of four"): the reader sees both."""
    m = MIND.search(str(text))
    return re.sub(r"\s+", " ", str(text)[max(0, m.start() - 20):m.end() + 60]).strip() if m else ""


def complaint(text: str) -> str:
    """What to tell the model about them ("" when all is well)."""
    bad = wrong(text)
    return "These sums are wrong: " + "; ".join(f"“{a}” should be {b}" for a, b in bad[:10]) if bad else ""


def second_look(text: str) -> str:
    """The same, and whether an answer changes its mind halfway."""
    seen = wavers(text)
    return ". ".join(x for x in (complaint(text), seen and f"The answer corrects itself on the way (“{seen}”): write it again with only what "
                                 "is right, so that its beginning, its tables and its end say the same") if x)


def follows(asked: set[str], text: str, known: set[str]) -> set[str]:
    """Which of these numbers follow from known ones by the plain sums people do in a text (28 × 4; 120 + 16; 136 × 12 + 140;
    1,536 − 1,344), using only numbers that stand in the text itself."""
    here = {n.replace(",", "").rstrip(".") for n in NUM.findall(text)}
    have = {float(n) for n in here if n in known or (n.rstrip("0").rstrip(".") if "." in n else n) in known or n.isdigit() and int(n) <= 12} | {12.0}
    left, out = {n: float(n) for n in asked if NUM.fullmatch(n)}, set()
    others = {n: float(n) for n in here if float(n) not in have}         # (steps in between that are written down too)
    todo = {**others, **left}
    for _ in range(4):
        base = sorted(have)[:70]
        two = {round(x, 2) for a in base for b in base for x in (a * b, a + b, a - b, *([a / b] if b else []))}
        new = {n for n, v in todo.items() if round(v, 2) in two or any(round(v - a, 2) in {round(b * c, 2) for b in base for c in base if c <= 60}
                                                                    for a in (base if len(base) <= 40 else []))}
        if not new:
            break
        have |= {todo.pop(n) for n in new}
        out |= new & set(left)
    return out
