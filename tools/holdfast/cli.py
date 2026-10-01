"""Holdfast — command line: play a game, watch two engines play, or benchmark them.

    export PYTHONPATH=tools              # PowerShell: $env:PYTHONPATH="tools"
    python3 -m holdfast play --level standard
    python3 -m holdfast selfplay --a expert --b greedy --show
    python3 -m holdfast bench --a standard --b greedy --games 40 --seed 7
    python3 -m holdfast rules
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time

from . import board_view as view
from .engine import LEVELS, Opponent, make_opponent
from .rules import (
    DEFAULT_YIELDS, EMPTY, HARVEST_MIN_GRIP, MAX_GRIP, NORTH, PLAYER_NAME,
    PLY_LIMIT, SOUTH, WIN_SCORE,
    HARVEST, UNDERCUT,
    Move, State, coord, new_game, parse_move, symmetric_yields,
)

start_ground = sum(DEFAULT_YIELDS)

RULES_TEXT = f"""
HOLDFAST

A 6x6 grid. Every square has a fixed yield of 1, 2 or 3 points, laid out with
180-degree rotational symmetry so neither side starts next to the better half.
A square is empty or held by one player with a GRIP of 1 to {MAX_GRIP}.

North enters on row 1, South on row 6. North moves first.

On your turn, take exactly one action:

  plant <sq>     a new claim, grip 1, on an empty square orthogonally next to one
                 you already hold. Holding nothing, you plant anywhere on your home
                 row instead (anywhere at all if your home row is full).
  dig <sq>       +1 grip on a square you hold, to a maximum of {MAX_GRIP}.
  harvest <sq>   bank yield x grip from a MATURE square of yours -- grip
                 {HARVEST_MIN_GRIP} or more. The square empties AND its yield drops
                 by 1, permanently. Harvested ground is spent ground.
  undercut <sq>  an enemy square you have THREE OR MORE squares around loses one
                 grip for every attacking square after the first -- 3 around it takes
                 2 grip, all 4 takes 3. At 0 grip it empties. Fewer than three and
                 you cannot touch it.

Then EROSION, automatically: every square you hold with no friendly orthogonal
neighbour loses 1 grip, down to a floor of 1. Which squares erode is decided before
any of them erode, so two neighbours never crumble because of each other.

First to bank {WIN_SCORE} points wins. If no one has by ply {PLY_LIMIT}, the larger
bank wins, then the larger holding on the board, then it is a draw.

Where the game lives
--------------------
Erosion never takes a claim off the board -- it pins an isolated one at grip 1.
A pinned claim can never reach maturity, so it can never be harvested. Connection
is not a bonus; it is the precondition for scoring at all.

And harvesting empties the square it scored from. That square may have been the
only thing joining two halves of your position, so cashing in can strand the
neighbours that made the harvest possible. Every score costs you structure.

Depletion makes the points a shared pool rather than two private ones. There are
{start_ground} points of yield in the ground at the start and no more are ever added,
so a rich square you leave alone is a rich square the other side will take. This is
what gives undercutting a reason to exist.

Undercutting banks nothing itself, and it needs three squares around the target, so
it is several turns of work in plain sight. That threshold is the most important
number in the game, because a square with two friendly neighbours has at most two open
sides and therefore cannot be encircled by three. A solid shape is safe. A long thin
chain is not: every square in it has three open sides.

So the shape you build is the whole argument. Sprawl toward the middle to reach the
3s and you hand them squares to encircle; stay compact and safe and you are farming
1s and 2s while the middle goes to someone else.
""".strip()


def _fmt_stats(opp: Opponent) -> str:
    st = opp.last_stats()
    if not st.nodes:
        return ""
    return f"  [depth {st.depth}, {st.nodes:,} nodes, {st.seconds * 1000:.0f} ms]"


def describe(state: State, move: Move, player: int) -> str:
    """One line of plain English for a move that has just been applied."""
    if move.action == HARVEST:
        return f"{PLAYER_NAME[player]} harvests {coord(move.cell)}"
    if move.action == UNDERCUT:
        return f"{PLAYER_NAME[player]} undercuts {coord(move.cell)}"
    return f"{PLAYER_NAME[player]} {move.action}s {coord(move.cell)}"


def show(state: State, north: str, south: str, unicode_ok: bool, colour: bool,
         highlight: set[int] | None = None) -> None:
    print()
    print(view.render(state, unicode_ok=unicode_ok, colour=colour, highlight=highlight))
    print(view.ply_bar(state, unicode_ok))
    print(view.scoreline(state, north, south, colour))


def announce(state: State, north: str, south: str) -> None:
    result = state.winner()
    print()
    if result == EMPTY:
        print("Drawn.")
    else:
        label = north if result == NORTH else south
        print(f"{PLAYER_NAME[result]} ({label}) wins "
              f"{state.banked[result]}-{state.banked[state.opponent(result)]}.")


def cmd_play(args) -> int:
    unicode_ok = view.supports_unicode() and not args.ascii
    colour = view.supports_colour() and not args.no_color
    you = NORTH if args.side == "north" else SOUTH
    engine = make_opponent(args.level, seed=args.seed)
    state = new_game(symmetric_yields(args.board) if args.board else None)
    north_label = "you" if you == NORTH else engine.name
    south_label = "you" if you == SOUTH else engine.name

    print(f"\nHoldfast — you are {PLAYER_NAME[you]} against {engine.name}.")
    print(view.legend(unicode_ok))
    print("  moves: plant c3 / dig c3 / harvest c3 / undercut d4"
          "   (also: moves, rules, quit)")

    last: set[int] = set()
    while not state.is_over():
        show(state, north_label, south_label, unicode_ok, colour, last)
        if state.to_move == you:
            move = prompt_move(state)
            if move is None:
                print("\nStopped.")
                return 0
        else:
            started = time.perf_counter()
            move = engine.choose(state)
            if move is None:
                break
            elapsed = time.perf_counter() - started
            print(f"\n{engine.name} plays {move}"
                  f"  ({elapsed:.1f}s){_fmt_stats(engine)}")
        player = state.to_move
        state.apply(move)
        last = {move.cell} if move.cell >= 0 else set()
        if state.to_move == you:
            print(f"  -> {describe(state, move, player)}")

    show(state, north_label, south_label, unicode_ok, colour, last)
    announce(state, north_label, south_label)
    return 0


def prompt_move(state: State) -> Move | None:
    """Read a legal move from the player. Returns None if they want out."""
    legal = state.legal_moves()
    while True:
        try:
            raw = input(f"\n{PLAYER_NAME[state.to_move]}> ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if not raw:
            continue
        low = raw.lower()
        if low in ("quit", "q", "exit", "resign"):
            return None
        if low in ("moves", "m", "?"):
            by_action: dict[str, list[str]] = {}
            for m in legal:
                by_action.setdefault(m.action, []).append(coord(m.cell))
            for action, squares in by_action.items():
                print(f"  {action:<9} {' '.join(sorted(squares))}")
            continue
        if low == "rules":
            print(RULES_TEXT)
            continue
        try:
            move = parse_move(raw)
        except ValueError as exc:
            print(f"  {exc}")
            continue
        if move not in legal:
            print(f"  {move} is not legal here. Type 'moves' to see what is.")
            continue
        return move


def play_one(a: Opponent, b: Opponent, yields=None, first: int = NORTH,
             on_move=None) -> State:
    """Play a complete game. `a` is North, `b` is South."""
    state = new_game(yields, first=first)
    players = {NORTH: a, SOUTH: b}
    while not state.is_over():
        engine = players[state.to_move]
        move = engine.choose(state)
        if move is None:
            break
        player = state.to_move
        state.apply(move)
        if on_move:
            on_move(state, move, player, engine)
    return state


def cmd_selfplay(args) -> int:
    unicode_ok = view.supports_unicode() and not args.ascii
    colour = view.supports_colour() and not args.no_color
    a, b = make_opponent(args.a, seed=args.seed), make_opponent(args.b, seed=args.seed)
    yields = symmetric_yields(args.board) if args.board else None

    def on_move(state, move, player, engine):
        if args.show:
            print(f"\nply {state.ply:>2}  {describe(state, move, player)}"
                  f"{_fmt_stats(engine)}")
            print(view.render(state, unicode_ok=unicode_ok, colour=colour,
                              highlight={move.cell} if move.cell >= 0 else None))
            print(view.scoreline(state, a.name, b.name, colour))

    state = play_one(a, b, yields, on_move=on_move)
    if not args.show:
        show(state, a.name, b.name, unicode_ok, colour)
    announce(state, a.name, b.name)
    return 0


def cmd_bench(args) -> int:
    """Play `games` games between two levels and report the result.

    Every pairing is played twice on each board, once with each engine moving
    first, because North moves first and that is worth something. Reporting a win
    rate from games where one engine always had the first move would measure the
    advantage of moving first as if it were the strength of the engine.
    """
    a_level, b_level = args.a, args.b
    results = {"a": 0, "b": 0, "draw": 0}
    margins: list[int] = []
    a_ms: list[float] = []
    b_ms: list[float] = []
    a_nodes: list[int] = []
    started = time.perf_counter()

    boards = args.games // 2 + args.games % 2
    game_no = 0
    for board_no in range(boards):
        yields = symmetric_yields(args.seed * 1000 + board_no)
        for swap in (False, True):
            if game_no >= args.games:
                break
            game_no += 1
            a = make_opponent(a_level, seed=args.seed + game_no)
            b = make_opponent(b_level, seed=args.seed + game_no)
            north, south = (b, a) if swap else (a, b)

            def on_move(state, move, player, engine):
                st = engine.last_stats()
                if not st.nodes:
                    return
                if engine is a:
                    a_ms.append(st.seconds * 1000)
                    a_nodes.append(st.nodes)
                else:
                    b_ms.append(st.seconds * 1000)

            state = play_one(north, south, yields, on_move=on_move)
            winner = state.winner()
            a_side = SOUTH if swap else NORTH
            b_side = NORTH if swap else SOUTH
            margins.append(state.banked[a_side] - state.banked[b_side])
            if winner == EMPTY or winner is None:
                results["draw"] += 1
                outcome = "draw"
            elif winner == a_side:
                results["a"] += 1
                outcome = f"{a_level}"
            else:
                results["b"] += 1
                outcome = f"{b_level}"
            if args.verbose:
                print(f"  game {game_no:>3}  board {board_no}  "
                      f"{'B-A' if swap else 'A-B'}  "
                      f"{state.banked[a_side]:>2}-{state.banked[b_side]:<2} "
                      f"{outcome} in {state.ply} plies")

    total = max(1, results["a"] + results["b"] + results["draw"])
    elapsed = time.perf_counter() - started
    score = results["a"] + 0.5 * results["draw"]
    print()
    print(f"{a_level} vs {b_level}   {args.games} games, seed {args.seed}")
    print(f"  {a_level:<9} {results['a']:>3} wins")
    print(f"  {b_level:<9} {results['b']:>3} wins")
    print(f"  {'drawn':<9} {results['draw']:>3}")
    print(f"  score      {score / total:.1%} for {a_level}")
    print(f"  margin     {statistics.mean(margins):+.1f} banked points on average "
          f"(median {statistics.median(margins):+.0f})")
    if a_ms:
        print(f"  {a_level:<9} {statistics.mean(a_ms):>6.0f} ms/move, "
              f"{statistics.mean(a_nodes):>9,.0f} nodes/move")
    if b_ms:
        print(f"  {b_level:<9} {statistics.mean(b_ms):>6.0f} ms/move")
    print(f"  wall clock {elapsed:.1f}s")
    return 0


def cmd_rules(args) -> int:
    print(RULES_TEXT)
    print()
    print(view.legend(view.supports_unicode() and not args.ascii))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="holdfast", description="Holdfast — a game with an automated opponent.")
    p.add_argument("--ascii", action="store_true",
                   help="plain ASCII board (forced automatically when the terminal "
                        "cannot encode the box-drawing characters)")
    p.add_argument("--no-color", action="store_true", help="no ANSI colour")
    sub = p.add_subparsers(dest="command", required=True)

    play = sub.add_parser("play", help="play against the computer")
    play.add_argument("--level", default="standard", choices=sorted(LEVELS))
    play.add_argument("--side", default="south", choices=("north", "south"))
    play.add_argument("--board", type=int, default=0,
                      help="seed for a random (still symmetric) board; 0 = the standard board")
    play.add_argument("--seed", type=int, default=None)
    play.set_defaults(func=cmd_play)

    sp = sub.add_parser("selfplay", help="watch two levels play each other")
    sp.add_argument("--a", default="standard", choices=sorted(LEVELS))
    sp.add_argument("--b", default="greedy", choices=sorted(LEVELS))
    sp.add_argument("--board", type=int, default=0)
    sp.add_argument("--seed", type=int, default=1)
    sp.add_argument("--show", action="store_true", help="print the board after every move")
    sp.set_defaults(func=cmd_selfplay)

    bench = sub.add_parser("bench", help="play two levels off against each other")
    bench.add_argument("--a", default="standard", choices=sorted(LEVELS))
    bench.add_argument("--b", default="greedy", choices=sorted(LEVELS))
    bench.add_argument("--games", type=int, default=20)
    bench.add_argument("--seed", type=int, default=1)
    bench.add_argument("--verbose", action="store_true", help="one line per game")
    bench.set_defaults(func=cmd_bench)

    rules = sub.add_parser("rules", help="print the rules")
    rules.set_defaults(func=cmd_rules)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
