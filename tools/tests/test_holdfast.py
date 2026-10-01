"""Completion test for Holdfast — the game, the search, and the renderer.

Run:  python3 tools/tests/test_holdfast.py      (from the repo root)
  or: python3 -m pytest tools/tests -q

Tests 8, 10, 14 and 15 are regression tests. Each one stands on a defect this code
actually had; `docs/build-notes/2026-09-15-holdfast.md` says what each one broke and
how it was found. Test 14 is the one that matters most: it checks the fast search
against a slow, obviously-correct one, and it is the only test here that could have
caught a search that was quietly playing the wrong move.
"""
import io
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from holdfast import board_view as view                                  # noqa: E402
from holdfast.engine import (                                            # noqa: E402
    DEFAULT_WEIGHTS, GreedyOpponent, RandomOpponent, Search, evaluate,
    make_opponent,
)
from holdfast.rules import (                                             # noqa: E402
    EMPTY, EROSION_FLOOR, HARVEST_MIN_GRIP, MAX_GRIP, NORTH, PLY_LIMIT, SOUTH,
    UNDERCUT_MIN_ATTACKERS, WIN_SCORE,
    DIG, HARVEST, PLANT, UNDERCUT,
    Move, coord, idx, new_game, parse_coord, parse_move, symmetric_yields,
)

failures = []


def check(name, cond, detail=""):
    """Print a result AND assert it.

    Same shape as tools/tests/test_importer.py, and for the same reason: without the
    assert, pytest reports every test as passing however check() was called.
    """
    if cond:
        print(f"PASS  {name}")
    else:
        print(f"FAIL  {name}  {detail}")
        failures.append(name)
    assert cond, f"{name}  {detail}"


def board(*claims, yields=None, to_move=NORTH, banked=None):
    """Build a position directly. `claims` are (square, owner, grip) triples."""
    st = new_game(yields)
    for square, owner, grip in claims:
        i = parse_coord(square)
        st.owner[i] = owner
        st.grip[i] = grip
    st.to_move = to_move
    if banked:
        st.banked.update(banked)
    st.zobrist = st._compute_zobrist()
    return st


# --------------------------------------------------------------------------- #
# The rules
# --------------------------------------------------------------------------- #

def test_1_opening_is_the_home_row():
    st = new_game()
    moves = st.legal_moves()
    ok = (len(moves) == 6
          and all(m.action == PLANT for m in moves)
          and {coord(m.cell) for m in moves} == {"a1", "b1", "c1", "d1", "e1", "f1"})
    check("1. North opens with six plants, all on row 1", ok,
          f"got {[str(m) for m in moves]}")


def test_2_erosion_floors_at_one_and_never_removes():
    st = new_game()
    st.apply(Move(PLANT, parse_coord("c1")))     # isolated, so it erodes at once
    i = parse_coord("c1")
    check("2. an isolated claim erodes to the floor and stays on the board",
          st.owner[i] == NORTH and st.grip[i] == EROSION_FLOOR,
          f"owner={st.owner[i]} grip={st.grip[i]}")


def test_3_an_isolated_claim_can_never_mature():
    """Dig +1, erode -1: a stranded claim is on a treadmill. This is the rule that
    makes connection the precondition for scoring rather than a bonus."""
    st = board(("c3", NORTH, 1))
    for _ in range(6):
        st.apply(Move(DIG, parse_coord("c3")))
        st.to_move = NORTH                        # let North move again, repeatedly
    grip = st.grip[parse_coord("c3")]
    check("3. an isolated claim cannot be dug past the erosion floor",
          grip <= EROSION_FLOOR, f"grip reached {grip}")


def test_4_a_connected_claim_can_be_dug_to_maturity():
    st = board(("c3", NORTH, 1), ("c4", NORTH, 1))
    for _ in range(MAX_GRIP):
        st.apply(Move(DIG, parse_coord("c3")))
        st.to_move = NORTH
    check("4. a connected claim digs all the way to the grip cap",
          st.grip[parse_coord("c3")] == MAX_GRIP,
          f"grip {st.grip[parse_coord('c3')]}")


def test_5_harvest_requires_maturity():
    st = board(("c3", NORTH, HARVEST_MIN_GRIP - 1), ("c4", NORTH, 2))
    harvests = [m for m in st.legal_moves() if m.action == HARVEST]
    check("5. an immature claim offers no harvest", harvests == [],
          f"offered {[str(m) for m in harvests]}")


def test_6_harvest_banks_yield_times_grip_and_empties():
    st = board(("c3", NORTH, 3), ("c4", NORTH, 2))
    i = parse_coord("c3")
    expected = st.yields[i] * 3
    st.apply(Move(HARVEST, i))
    check("6. harvesting banks yield x grip and empties the square",
          st.banked[NORTH] == expected and st.owner[i] == EMPTY,
          f"banked {st.banked[NORTH]}, expected {expected}")


def test_7_harvest_depletes_the_ground():
    st = board(("c3", NORTH, 3), ("c4", NORTH, 2))
    i = parse_coord("c3")
    before = st.yields[i]
    st.apply(Move(HARVEST, i))
    check("7. harvested ground loses a point of yield, permanently",
          st.yields[i] == before - 1, f"{before} -> {st.yields[i]}")

    spent = board(("c3", NORTH, 3), ("c4", NORTH, 2), yields=[0] * 36)
    spent.apply(Move(HARVEST, parse_coord("c3")))
    check("7b. depletion floors at zero and banks nothing from spent ground",
          spent.yields[parse_coord("c3")] == 0 and spent.banked[NORTH] == 0)


def test_8_undercut_needs_encirclement():
    """REGRESSION. A single adjacent square used to be able to undercut for 1 grip a
    turn, which cancels a dig exactly. Because the opponent always moves between a
    claim ripening and its owner harvesting it, no contested claim could ever be
    cashed: two depth-4 engines played 24 games with 454 undercuts and 34 harvests.
    """
    lone = board(("c3", SOUTH, 3), ("c4", SOUTH, 2), ("c2", NORTH, 2), to_move=NORTH)
    attacks = [m for m in lone.legal_moves() if m.action == UNDERCUT]
    check("8. one adjacent square cannot undercut anything", attacks == [],
          f"offered {[str(m) for m in attacks]}")

    pair = board(("c3", SOUTH, 3), ("c4", SOUTH, 2),
                 ("c2", NORTH, 2), ("b3", NORTH, 2), to_move=NORTH)
    attacks = [m for m in pair.legal_moves() if m.action == UNDERCUT]
    check(f"8b. {UNDERCUT_MIN_ATTACKERS} adjacent squares can",
          [str(m) for m in attacks] == ["undercut c3"],
          f"offered {[str(m) for m in attacks]}")


def test_9_undercut_damage_and_removal():
    st = board(("c3", SOUTH, 3), ("c4", SOUTH, 2),
               ("c2", NORTH, 2), ("b3", NORTH, 2), to_move=NORTH)
    st.apply(Move(UNDERCUT, parse_coord("c3")))
    check("9. two attackers take one grip", st.grip[parse_coord("c3")] == 2,
          f"grip {st.grip[parse_coord('c3')]}")

    st = board(("c3", SOUTH, 2), ("c2", NORTH, 2), ("b3", NORTH, 2),
               ("d3", NORTH, 2), ("c4", NORTH, 2), to_move=NORTH)
    st.apply(Move(UNDERCUT, parse_coord("c3")))
    check("9b. four attackers take three grip, which empties a grip-2 claim",
          st.owner[parse_coord("c3")] == EMPTY)


def test_10_apply_and_undo_restore_everything():
    """REGRESSION. When harvesting learned to deplete the ground, the undo record
    only covered owner and grip, so a search that harvested and backed the move out
    left the board one point poorer than it found it -- and the incremental Zobrist
    hash disagreed with the position it was supposed to describe, which silently
    poisons the transposition table.
    """
    rng = random.Random(4)
    st = new_game(symmetric_yields(21))
    bad = []
    for _ in range(120):
        if st.is_over():
            break
        before = (bytes(st.owner), bytes(st.grip), bytes(st.yields),
                  dict(st.banked), st.to_move, st.ply, st.zobrist)
        move = rng.choice(st.legal_moves())
        rec = st.apply(move)
        st.undo(rec)
        after = (bytes(st.owner), bytes(st.grip), bytes(st.yields),
                 dict(st.banked), st.to_move, st.ply, st.zobrist)
        if before != after:
            bad.append(str(move))
        st.apply(rng.choice(st.legal_moves()))
    check("10. apply then undo restores the position exactly, hash included",
          not bad, f"broke on {bad[:3]}")


def test_11_incremental_hash_matches_a_fresh_one():
    rng = random.Random(9)
    st = new_game(symmetric_yields(33))
    for _ in range(40):
        if st.is_over():
            break
        st.apply(rng.choice(st.legal_moves()))
    check("11. the incrementally updated Zobrist hash matches a recomputed one",
          st.zobrist == st._compute_zobrist())


def test_12_erosion_is_decided_before_it_is_applied():
    """Two claims side by side both have a friend. Neither may erode because the
    other one did -- erosion reads the board as it stood before any of it happened."""
    st = board(("c3", NORTH, 3), ("c4", NORTH, 3), ("f6", SOUTH, 2))
    st.apply(Move(DIG, parse_coord("c3")))
    ok = st.grip[parse_coord("c3")] == 4 and st.grip[parse_coord("c4")] == 3
    check("12. neighbouring claims do not erode each other", ok,
          f"c3={st.grip[parse_coord('c3')]} c4={st.grip[parse_coord('c4')]}")


def test_13_every_game_terminates():
    rng = random.Random(1)
    lengths = []
    for g in range(30):
        st = new_game(symmetric_yields(900 + g))
        while not st.is_over():
            moves = st.legal_moves()
            if not moves:
                break
            st.apply(rng.choice(moves))
        lengths.append(st.ply)
    check("13. thirty random games all terminate inside the ply limit",
          all(n <= PLY_LIMIT for n in lengths), f"longest {max(lengths)}")


# --------------------------------------------------------------------------- #
# The opponent
# --------------------------------------------------------------------------- #

def _plain_negamax(state, depth, player):
    """Negamax with no alpha-beta, no transposition table and no move ordering.

    Slow and obviously correct. It exists only to be disagreed with.
    """
    if state.is_over() or depth <= 0:
        sign = 1 if state.to_move == player else -1
        return sign * evaluate(state, player, DEFAULT_WEIGHTS)
    best = None
    for m in state.legal_moves():
        rec = state.apply(m)
        try:
            value = -_plain_negamax(state, depth - 1, player)
        finally:
            state.undo(rec)
        best = value if best is None else max(best, value)
    return best


def test_14_alpha_beta_agrees_with_plain_negamax():
    """REGRESSION, and the most important test here.

    Alpha-beta, a transposition table and move ordering are all supposed to be pure
    speed: the move they pick must be worth exactly what an exhaustive search says the
    position is worth. This test is the only thing that checks that, and it caught a
    real one. Root moves were searched with alpha narrowed to the best score so far,
    which makes the returned scores fail-soft -- a score that merely *equals* the
    current best proves the move is no better, not that it is equal. Those were being
    collected as ties and one was picked at random. From one midgame position the
    search reported 448 and played a move worth 379.
    """
    rng = random.Random(11)
    checked = mismatched = 0
    for trial in range(20):
        st = new_game(symmetric_yields(600 + trial))
        for _ in range(rng.randint(4, 14)):
            if st.is_over():
                break
            st.apply(rng.choice(st.legal_moves()))
        if st.is_over():
            continue
        checked += 1
        player = st.to_move
        reference = _plain_negamax(st.clone(), 3, player)
        move, _ = Search(seed=1).search(st.clone(), depth=3)
        probe = st.clone()
        probe.apply(move)
        if -_plain_negamax(probe, 2, player) != reference:
            mismatched += 1
    check(f"14. alpha-beta picks a move worth the full-width value ({checked} positions)",
          mismatched == 0, f"{mismatched} disagreed")


def test_15_ascii_fallback_when_the_terminal_cannot_take_unicode():
    """REGRESSION. The board is drawn with box-drawing characters and superscript
    yields. PowerShell's default code page is cp1252, which cannot encode either, so
    printing the board raised UnicodeEncodeError and the game died on decoration.
    Andrew's machine is the Windows one, so this is not a theoretical platform.
    """
    cp1252 = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    utf8 = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    check("15. a cp1252 terminal is detected as unable to take the box characters",
          view.supports_unicode(cp1252) is False and view.supports_unicode(utf8) is True)

    st = board(("c3", NORTH, 3), ("d4", SOUTH, 2))
    plain = view.render(st, unicode_ok=False)
    try:
        plain.encode("cp1252")
        encodable = True
    except UnicodeEncodeError:
        encodable = False
    check("15b. the ASCII board encodes cleanly as cp1252", encodable)
    check("15c. the ASCII board still shows both players and their grips",
          "N3" in plain and "S2" in plain)


def test_16_search_beats_random_every_time():
    wins = 0
    games = 10
    for g in range(games):
        st = new_game(symmetric_yields(4000 + g))
        players = {NORTH: make_opponent("novice", seed=g), SOUTH: RandomOpponent(g)}
        while not st.is_over():
            move = players[st.to_move].choose(st)
            if move is None:
                break
            st.apply(move)
        wins += 1 if st.winner() == NORTH else 0
    check(f"16. the search beats random in all {games} games", wins == games,
          f"won {wins}")


def test_17_engines_only_ever_return_legal_moves():
    bad = []
    for level in ("random", "greedy", "novice"):
        st = new_game(symmetric_yields(77))
        engine = make_opponent(level, seed=3)
        other = GreedyOpponent(seed=4)
        players = {NORTH: engine, SOUTH: other}
        while not st.is_over():
            legal = st.legal_moves()
            move = players[st.to_move].choose(st)
            if move is None:
                break
            if move not in legal:
                bad.append(f"{level}: {move}")
                break
            st.apply(move)
    check("17. every opponent returns only legal moves", not bad, f"{bad}")


def test_18_move_notation_round_trips():
    ok = all(parse_coord(coord(i)) == i for i in range(36))
    check("18. square notation round-trips for all 36 squares", ok)
    check("18b. 'dig c4' and 'c4 dig' parse the same",
          parse_move("dig c4") == parse_move("c4 dig") == Move(DIG, parse_coord("c4")))
    for junk in ("", "dig", "dig z9", "sing c4", "dig c4 c5"):
        try:
            parse_move(junk)
            check(f"18c. {junk!r} is rejected", False, "accepted")
            break
        except ValueError:
            pass
    else:
        check("18c. malformed moves are rejected with a message", True)


def test_19_a_win_is_scored_the_moment_it_is_banked():
    st = board(("c3", NORTH, 3), ("c4", NORTH, 2),
               banked={NORTH: WIN_SCORE - 1, SOUTH: 0})
    check("19. the game is not over at one point short", st.winner() is None)
    st.apply(Move(HARVEST, parse_coord("c3")))
    check("19b. banking past the line ends the game immediately",
          st.winner() == NORTH and st.banked[NORTH] >= WIN_SCORE)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print()
    if failures:
        print(f"{len(failures)} FAILED: {', '.join(failures)}")
        return 1
    print(f"all {len(tests)} test groups passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
