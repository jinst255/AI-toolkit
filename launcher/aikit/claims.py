"""Does a resume or letter claim things its owner never said? Models like to copy the skills a job posting asks for into the resume. This compares the
words: what stands in the text (names of tools, skills, numbers) but nowhere in the person's own notes. No model is asked."""
from __future__ import annotations

import re

ABOUT_ME = re.compile(r"resume|résumé|curriculum|(^|[^a-z])cv([^a-z]|$)|cover.?letter|application|linkedin|portfolio|profile|(^|[^a-z])bio([^a-z]|$)", re.I)
POSTING = re.compile(r"must.have|nice to have|requirements|responsibilities|qualifications|you will\b|we are looking|we're looking|the ideal candidate|"
                     r"what you.ll do|preferred:|apply (now|by)|per hour|salary range", re.I)
COMMON = set("""a about above across after again all also am an and any are as at available be because been before being best better between both but by can
clear clearly communication company contact contribute could daily day days dear deliver design detail detailed did do does doing done down during each education
effective effectively efficient email ensure ensuring environment environments equipment etc every excellent experience experienced expertise few first focus focused for from full fully
get give good great had hand hands hands-on has have he help her here high highly him his hiring how i if in include includes including into is it its itself job jobs join
just keep key knowledge known large last learn learning level like local maintain maintained maintaining make making manager many maximum may me member minimum more
most must my name need needs new next no not now of off on one only open opportunity or other our out over own part passion passionate people per perform performed performing personal
phone position practical present process processes professional professionals proficient profile project projects proven provide quality range ready related relevant reliable reliability responsible
responsibilities result results role safe same school see self self-study several she should sincerely skill skilled skills small so solid some strong study such summary support system systems take
task tasks team teams technical technician than that the their them then there these they thing things this those through time timely to together tool tools track under up us use used using
variety various very via want was we well were what when where which while who why wide will with within without work worked worker working works workflow workflows would write writing written year years you your
background bring build building built bachelor degree eager field hardware software electronics electronic engineer engineering test tests tested testing repair repairs repaired solution solutions
""".split())
WORD = re.compile(r"[A-Za-zÀ-ÿ][\w+#./-]*[\w+#]|\d[\d,.]*\s?[%+kK]?")


def _stem(w: str) -> str:
    w = w.lower().strip(".-/,")
    for end in ("ization", "isation", "izing", "ments", "ment", "ings", "ing", "ers", "er", "ies", "ied", "es", "ed", "s", "y"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[:-len(end)]
    return w


def _terms(text: str) -> dict[str, str]:
    """stem -> the word as it stands there (parts of "ARM/ESP32" and "well-written" count one by one as well)."""
    out: dict[str, str] = {}
    for m in WORD.finditer(re.sub(r"https?://\S+|\S+@\S+", " ", text)):
        w = m[0].strip(".,-/ ")
        for x in {w, *re.split(r"[/-]", w)}:
            if len(x) > 1 or x.isdigit():
                out.setdefault(_stem(x), x)
    return out


def _named(w: str) -> bool:
    """SCPI, ESP32, KiCad, C++, IPC-A-610: names of things, not sentence words."""
    return bool(re.search(r"[A-Z].*[A-Z]|[A-Za-z]\d|\d[A-Za-z]|[+#]", w)) and not re.fullmatch(r"[A-Z]+", w) or bool(re.fullmatch(r"[A-Z]{2,}[0-9]*", w)) and len(w) <= 6


def borrowed(text: str, mine: str, posting: str = "") -> tuple[list[str], list[str]]:
    """(words that come from the posting but not from the person, names and numbers that come from neither)."""
    have, theirs = _terms(mine), _terms(posting)
    flat, digits = re.sub(r"[^a-z0-9]", "", mine.lower()), set(re.findall(r"\d+", mine))
    listed = {_stem(x.strip(" *_.")) for ln in text.splitlines() if ln.count(",") >= 2 for x in re.split(r"[,;:|()&]", ln) if re.fullmatch(r"[*_ ]*[A-Z][\w+#.-]*[ .*_]*", x)}
    known = lambda s, w: s in have or w.lower() in COMMON or s in COMMON or len(s) > 3 and re.sub(r"[^a-z0-9]", "", s) in flat  # noqa: E731
    a, b, parts = [], [], set()
    for s, w in sorted(_terms(text).items(), key=lambda x: -len(x[1])):       # (whole names first: "IPC-A-610" is not also "610")
        if s in parts or known(s, w):
            continue
        bits = [x for x in re.split(r"[/-]", w) if x]
        number = re.fullmatch(r"\d[\d,.]*\s?[%+kK]?", w)
        if number:
            n = re.sub(r"\D", "", w)
            if n in digits or 1990 <= int(n or 0) < 2036:
                continue
        elif len(bits) > 1 and all(known(_stem(x), x) for x in bits):
            continue
        if s in theirs:
            a.append(w)
        elif number or _named(w) and w.lower() not in ("ii", "iii", "iv") or s in listed:
            b.append(w)
        else:
            continue
        parts |= {_stem(x) for x in bits}
    order = lambda w: text.find(w)  # noqa: E731
    return sorted(a, key=order), sorted(b, key=order)


def lines_with(text: str, words: list[str], n: int = 8) -> list[str]:
    """The lines where they stand, to judge them in context."""
    out = []
    for ln in text.splitlines():
        hit = [w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", ln)]
        if hit:
            out.append(f"“{ln.strip()[:170]}” → {', '.join(hit)}")
    return out[:n]
