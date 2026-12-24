"""How fast is it writing? The server sends text in pieces. A piece is one token with llama.cpp, but several with Strata, which guesses ahead
(and holds a tool call back until much of it is there): counting pieces showed 11 tokens/s for 18. So: how many characters a token has is
learned from the server's own count at the end of each reply, and characters are counted."""
from __future__ import annotations

import time

_sum = {"tokens": 0.0, "chars": 0.0, "pieces": 0.0}          # of the last replies (older ones fade out)


class Pace:
    def __init__(self) -> None:
        self.pieces, self.chars, self.first, self.t0 = 0, 0, 0, 0.0

    def add(self, text: str) -> None:
        if not self.t0:                              # (what came before the clock started does not count)
            self.t0, self.first = time.time(), len(text)
        self.pieces += 1
        self.chars += len(text)

    def now(self) -> float:
        """Tokens per second so far."""
        if _sum["tokens"] and _sum["tokens"] < _sum["pieces"] * 1.1:       # one token in each piece: exact
            n = self.pieces - 1
        else:
            n = (self.chars - self.first) * (_sum["tokens"] / _sum["chars"] if _sum["chars"] else 0.28)
        return n / max(time.time() - self.t0, 1e-3)

    def counted(self, tokens: int) -> None:
        """The server's own count of this reply."""
        if tokens and self.chars:
            for k, v in (("tokens", tokens), ("chars", self.chars), ("pieces", self.pieces)):
                _sum[k] = _sum[k] * 0.8 + v
