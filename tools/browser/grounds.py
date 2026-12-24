"""Does the page say that? Statements of an answer held against the text of the pages they are about.

A small model that has to describe ten job postings opens eight, and writes the other two from what such postings usually say:
fluent, likely and wrong. Addresses and prices are checked elsewhere (made_up); this is for the words. It counts, for every statement
that stands near an address, how many of its content words are on the page of that address."""
from __future__ import annotations

import re

STOP = set("a about above after all also am an and any are as at be been being both but by can could did do does each etc for from full had has have "
           "how if in into is it its just may more most must near no nor not of off on only or other our out over own per same should so some "
           "such than that the their them then there these they this those through to under until up very was we were what when where "
           "which while who why will with within would you your "
           # words about the page rather than from it
           "additional address answer apply available based captured complete context current currently described description details direct duties exact "
           "following found given here info information item key link list listed listing location main mentions minimum name note notes "
           "offers opened page pages place position posted posting preferred price provided qualification qualifications quoted read reads "
           "requirement requirements requires responsibilities role says section see shown shows site states stated summary team text title "
           "typically url verbatim various website includes including include related similar".split())
# what is not a claim about the page: the writer's own view, or that something was not there
OWN = re.compile(r"\b(I|I'm|I've|my|me|you|your|you're|fits?|match(es)?|gaps?|recommend\w*|suggest\w*|best|worth|consider|unclear|unknown|not (stated|given|shown|listed|"
                 r"mentioned|specified|found|on the page)|(does|do|did|could|was|were|is|are)(n't| not)|no (separate|mention|information)|standard "
                 r"\w+ preamble)\b", re.I)
DID = re.compile(r"\W*(\d+[.)]\s*)?\W*(then |next |first )?(opened|downloaded|clicked|attached|went|searched|filled|saved|selected|chose|checked|read|visited|looked|"
                 r"logged|submitted|entered|typed|started|applied|ran|used|loaded|sorted|filtered|pressed|copied|compared)\b", re.I)      # what was done
ASIDE = re.compile(r"\W*(#+\s*|\*\*)?.{0,40}\b(notes?|incomplete|caveats?|summary|searched|how i|what i|did|verdict|recommend\w*|bottom line|comparison|conclusion|next steps?)\b", re.I)
URL = re.compile(r"https?://[^\s)\]>\"'<|`]+")


def stems(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[^\W\d_][\w+#]{2,}", text.lower()) if w not in STOP}


def blocks(answer: str) -> list[tuple[list[str], list[str]]]:
    """The parts of an answer between its headings: their lines and addresses."""
    out: list[tuple[list[str], list[str]]] = [([], [])]
    for line in answer.splitlines():
        if re.match(r"\s*(#{1,6}\s|-{3,}\s*$|\*\*\s*\d+[.)a-z]|\d+[.)]\s+\*\*)", line):
            out.append(([], []))
        out[-1][0].append(line)
        out[-1][1].extend(u.rstrip(".,;:!?*_") for u in URL.findall(line))
    return [b for b in out if b[1] and not (b[0][0].lstrip().startswith(("#", "**")) and ASIDE.match(b[0][0]) and not URL.search(b[0][0]))]


def statements(line: str) -> list[str]:
    line = re.sub(r"[*_`>#]+", "", URL.sub(" ", line)).strip(" -•\t")
    line = re.sub(r"^[^:.]{1,60}:\s+", "", line)                     # "Minimum qualifications: …"
    return [x.strip() for x in re.split(r"(?<=[.;])\s+", line) if x.strip()] if len(line) > 160 else [line] if line else []


def whole_titles(line: str, texts: list[str]) -> str:
    """The line without what a page itself cuts short: it shows "The Road to Little ...", the answer has the whole title (from the link's tip)."""
    for t in texts:
        for m in re.finditer(r"([^\n|]{8,}?)\s*(?:\.\.\.|\u2026)", t):
            words = m[1].split()[-4:]
            at = re.search(r"\W+".join(map(re.escape, words)), line, re.I) if len(words) >= 3 else None
            if at:
                line = line[:at.end()] + re.sub(r"^[^|]{0,120}", " ", line[at.end():])
    return line


def unfounded(answer: str, texts: dict[str, str], key=lambda u: u) -> dict[str, list[str]]:
    """Address -> the statements about it that its page does not bear out. texts: the pages seen, by key(address)."""
    out: dict[str, list[str]] = {}
    for lines, urls in blocks(answer):
        urls = list(dict.fromkeys(urls))
        if len(urls) > 3:                                            # (a list or a table: each line is judged by its own address)
            pairs = [(x, [u.rstrip(".,;:!?*_") for u in URL.findall(x)]) for x in lines]
        else:
            pairs = [(x, urls) for x in lines]
        for line, about in pairs:
            seen = [texts[key(u)] for u in about if key(u) in texts]
            if not about:
                continue
            have = set().union(*map(stems, seen)) if seen else None
            if line.rstrip(" *_").endswith(":") and len(line) < 160:         # (it only introduces the list or table below it)
                continue
            for s in statements(whole_titles(line, seen)):
                if have is None:                                     # that page was never opened: do the others (the list it is in) say it?
                    have_ = max((stems(t) for t in texts.values()), key=lambda t: len(t & stems(s)), default=set())
                else:
                    have_ = have
                want = stems(s)
                gone = want - have_
                if len(want) >= 6 and len(gone) >= 3 and len(gone) > 0.35 * len(want) and not OWN.search(s) and not DID.match(s):
                    out.setdefault(about[0], []).append(s)
    return {u: s for u, s in out.items() if len(s) > 1 or key(u) in texts and len(stems(s[0])) >= 9}


def excerpt(text: str, claims: list[str], room: int = 2600) -> str:
    """The part of a page's text that comes closest to the statements."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    want = set().union(*map(stems, claims))
    score = [len(stems(x) & want) + 3 * bool(re.search(r"qualif|require|respons|must|degree|graduat", x, re.I)) for x in lines]
    best, a = -1, 0
    for i in range(len(lines)):                                      # the window of that size with the most of it
        size = n = 0
        for j in range(i, len(lines)):
            size += len(lines[j]) + 1
            if size > room:
                break
            n += score[j]
        if n > best:
            best, a = n, i
    return "\n".join(lines[a:])[:room]
