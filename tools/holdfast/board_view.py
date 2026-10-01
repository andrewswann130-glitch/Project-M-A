"""Rendering the board for a terminal.

Split out from the CLI because the tests render positions too, and because the
Windows side of this is fiddly enough to want one place to fix it: PowerShell's
default code page is cp1252, which cannot encode box-drawing characters or
superscripts, so writing them raises UnicodeEncodeError and the game dies on a
cosmetic detail. `supports_unicode()` asks the actual output stream whether the
glyphs will survive and falls back to ASCII when they will not.
"""
from __future__ import annotations

import os
import sys

from .rules import EMPTY, NCELLS, NORTH, SIZE, SOUTH, State

SUPERSCRIPT = {0: "⁰", 1: "¹", 2: "²", 3: "³"}
MARK = {NORTH: "N", SOUTH: "S"}

ANSI = {
    NORTH: "\033[38;5;39m",   # blue
    SOUTH: "\033[38;5;208m",  # orange
    "dim": "\033[38;5;244m",
    "reset": "\033[0m",
    "bold": "\033[1m",
}


def supports_unicode(stream=None) -> bool:
    stream = stream or sys.stdout
    encoding = getattr(stream, "encoding", None) or "ascii"
    try:
        # Every non-ASCII glyph the renderer can emit, checked in one go: box rule,
        # superscript yields including the zero, the dot, and the ply bar blocks.
        "│┼·¹²³⁰█░".encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def supports_colour(stream=None) -> bool:
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    return bool(getattr(stream, "isatty", lambda: False)())


def render(state: State, *, unicode_ok: bool = True, colour: bool = False,
           highlight: set[int] | None = None) -> str:
    """The board as a block of text.

    A cell reads as owner + grip + yield: `N2` on a yield-3 square prints `N2³`, an
    empty yield-3 square prints `·³`. Grip is what you can lose; yield is what the
    square is worth per point of grip; the product is what harvesting banks.
    """
    highlight = highlight or set()
    if unicode_ok:
        v, tl, tr, bl, br, h = "│", "┌", "┐", "└", "┘", "─"
        cross, tee_d, tee_u, tee_r, tee_l = "┼", "┬", "┴", "├", "┤"
        dot = "·"
        sup = SUPERSCRIPT
    else:
        v, tl, tr, bl, br, h = "|", "+", "+", "+", "+", "-"
        cross = tee_d = tee_u = tee_r = tee_l = "+"
        dot = "."
        sup = {0: "0", 1: "1", 2: "2", 3: "3"}

    def paint(text: str, code: str) -> str:
        return f"{code}{text}{ANSI['reset']}" if colour else text

    seg = h * 5
    top = tl + tee_d.join([seg] * SIZE) + tr
    mid = tee_r + cross.join([seg] * SIZE) + tee_l
    bot = bl + tee_u.join([seg] * SIZE) + br

    lines = ["     " + "".join(f"  {ch}   " for ch in "abcdef"),
             "   " + top]
    for r in range(SIZE):
        cells = []
        for c in range(SIZE):
            i = r * SIZE + c
            y = sup[state.yields[i]]
            if state.owner[i] == EMPTY:
                body = paint(dot, ANSI["dim"]) + paint(y, ANSI["dim"])
                cell = f" {body}  "
            else:
                owner = state.owner[i]
                body = paint(f"{MARK[owner]}{state.grip[i]}", ANSI["bold"] + ANSI[owner])
                cell = f" {body}{paint(y, ANSI['dim'])} "
            if i in highlight:
                cell = f"[{cell[1:-1]}]"
            cells.append(cell)
        lines.append(f" {r + 1} " + v + v.join(cells) + v)
        if r < SIZE - 1:
            lines.append("   " + mid)
    lines.append("   " + bot)
    return "\n".join(lines)


def scoreline(state: State, north_label: str, south_label: str,
              colour: bool = False) -> str:
    def paint(text: str, player: int) -> str:
        return f"{ANSI['bold']}{ANSI[player]}{text}{ANSI['reset']}" if colour else text

    n = (f"{paint('North', NORTH)} ({north_label}) {state.banked[NORTH]:>2} banked"
         f"  +{state.board_value(NORTH):>2} on board")
    s = (f"{paint('South', SOUTH)} ({south_label}) {state.banked[SOUTH]:>2} banked"
         f"  +{state.board_value(SOUTH):>2} on board")
    return f"{n}\n{s}"


def legend(unicode_ok: bool = True) -> str:
    dot = "·" if unicode_ok else "."
    sup = "³" if unicode_ok else "3"
    zero = "\u2070" if unicode_ok else "0"
    return (f"  N3{sup} = North holds it, grip 3, on a yield-3 square "
            f"(mature: harvesting banks 9, and leaves the square at yield 2)\n"
            f"  {dot}{sup}  = empty yield-3 square\n"
            f"  {dot}{zero}  = spent ground -- harvested down to nothing, still "
            f"useful for joining a position together")


def ply_bar(state: State, unicode_ok: bool = True) -> str:
    from .rules import PLY_LIMIT
    used = min(state.ply, PLY_LIMIT)
    width = 30
    filled = round(width * used / PLY_LIMIT)
    block, empty = ("█", "░") if unicode_ok else ("#", "-")
    return f"  ply {used:>2}/{PLY_LIMIT}  {block * filled}{empty * (width - filled)}"


def assert_board_fits(state: State) -> None:
    """Guard against a board that is the wrong size reaching the renderer."""
    if len(state.yields) != NCELLS:
        raise ValueError(f"board has {len(state.yields)} squares, expected {NCELLS}")
