"""Holdfast — an original two-player game and the engine that plays it.

    rules.py       the game: state, legality, erosion, termination. Knows nothing
                   about search.
    engine.py      evaluation, alpha-beta search, and the five opponents.
    board_view.py  rendering, including the ASCII fallback for Windows terminals.
    cli.py         play / selfplay / bench / rules.

BUS 3221, Sept 15 build. Written and tested by Andrew Swann.
"""
from .rules import Move, State, new_game  # noqa: F401
from .engine import Search, Weights, evaluate, make_opponent  # noqa: F401

__all__ = ["Move", "State", "new_game", "Search", "Weights", "evaluate", "make_opponent"]
