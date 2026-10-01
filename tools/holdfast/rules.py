"""Holdfast — rules, board state, move generation.

The whole game is in this file. `engine.py` only reads from it; nothing here knows
that an opponent exists. Keeping the rules free of any search code is what makes it
safe to rewrite the opponent (Sept 22) without touching the game.

Rules in one paragraph
----------------------
Two players, North and South, on a 6x6 grid where every cell has a fixed yield of
1-3 points. A cell is empty or *held* by one player with a *grip* of 1-4. On your
turn you take exactly one action: PLANT a new grip-1 claim on an empty cell next to
one you already hold; DIG one of your cells (+1 grip, max 4); HARVEST a *mature*
cell of yours -- grip 3 or more -- which banks yield x grip and empties the cell; or
UNDERCUT an enemy cell you have at least three cells around, which loses one grip
for every attacking cell after the first and empties at 0. Then EROSION: every cell you hold with no friendly
orthogonal neighbour loses 1 grip, down to a floor of 1. First to bank 25 points
wins; at the 60-ply limit the larger bank wins.

Three rules carry the whole game.

Erosion never kills a claim, it only pins an isolated one at grip 1 -- so an isolated
claim can never reach maturity, and connection is not a bonus but the precondition
for scoring at all.

Harvesting empties the square it scored from, which can strand the neighbours that
square was joining together. Every score costs you structure.

And harvesting DEPLETES the ground: the square's yield drops by 1, permanently, to a
floor of 0. The points are a single shared pool that both players draw down, which is
the rule that makes this a game rather than a race. Without it -- and the first
working version did not have it -- both engines farm their own half in parallel, the
better farmer wins, and undercutting is never worth a turn because taking something
from the opponent gains you nothing. With it, a rich square you do not take is a rich
square they will.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Iterable, Iterator

SIZE = 6
NCELLS = SIZE * SIZE

EMPTY = 0
NORTH = 1
SOUTH = 2

MAX_GRIP = 4
MAX_YIELD = 3
PLANT_GRIP = 1
HARVEST_MIN_GRIP = 3
EROSION_FLOOR = 1
UNDERCUT_MIN_ATTACKERS = 2
WIN_SCORE = 25
PLY_LIMIT = 60

PLANT = "plant"
DIG = "dig"
HARVEST = "harvest"
UNDERCUT = "undercut"
PASS = "pass"

PLAYER_NAME = {NORTH: "North", SOUTH: "South"}
HOME_ROW = {NORTH: 0, SOUTH: SIZE - 1}

# The default board. Yields are 180-degree rotationally symmetric -- cell (r, c) has
# the same yield as (5-r, 5-c) -- so neither player starts next to the better half.
#
# They are also weighted toward the two middle rows (13 points each, against 8 on
# either home row). That is not decoration. With an evenly scattered board both
# engines simply farmed their own corner and the game finished without the two sides
# ever touching -- a race, not a game. Putting the points in the middle means neither
# player can reach 25 without going where the other one is.
DEFAULT_YIELDS = (
    1, 2, 1, 1, 2, 1,
    2, 1, 2, 1, 1, 2,
    1, 3, 2, 3, 1, 3,
    3, 1, 3, 2, 3, 1,
    2, 1, 1, 2, 1, 2,
    1, 2, 1, 1, 2, 1,
)

# How rich each row is allowed to be when a random board is generated. Same shape as
# the default board: home rows thin, middle rows rich.
ROW_YIELD_POOL = (
    (1, 1, 2),
    (1, 2, 2),
    (1, 2, 3, 3, 3),
)


def _neighbours() -> tuple[tuple[int, ...], ...]:
    out = []
    for i in range(NCELLS):
        r, c = divmod(i, SIZE)
        adj = []
        if r > 0:
            adj.append(i - SIZE)
        if r < SIZE - 1:
            adj.append(i + SIZE)
        if c > 0:
            adj.append(i - 1)
        if c < SIZE - 1:
            adj.append(i + 1)
        out.append(tuple(adj))
    return tuple(out)


NEIGHBOURS = _neighbours()

# Zobrist keys. One key per (cell, owner, grip) combination, one for side to move.
# Banked scores are *not* hashed here -- they are folded into the transposition key
# by the engine, because two positions with identical boards but different scores are
# genuinely different positions and must never share a cached evaluation.
_rng = random.Random(0x486F6C64)  # "Hold"
ZOBRIST = [[[_rng.getrandbits(64) for _ in range(MAX_GRIP + 1)] for _ in range(3)]
           for _ in range(NCELLS)]
ZOBRIST_YIELD = [[_rng.getrandbits(64) for _ in range(MAX_YIELD + 1)]
                 for _ in range(NCELLS)]
ZOBRIST_SIDE = _rng.getrandbits(64)


def attackers_on(state: "State", cell: int, attacker: int) -> int:
    """How many of `attacker`'s squares are orthogonally beside `cell`."""
    return sum(1 for n in NEIGHBOURS[cell] if state.owner[n] == attacker)


def undercut_damage(state: "State", cell: int, attacker: int) -> int:
    """Grip an undercut would take off `cell`, or 0 if it is not encircled enough.

    Damage is one less than the number of attacking squares, and it takes at least
    UNDERCUT_MIN_ATTACKERS of them to do anything at all. That threshold is the
    load-bearing number in the game, and it was set by measurement rather than taste.

    A single adjacent square doing 1 damage deadlocks the game: digging (+1 a turn)
    and undercutting (-1 a turn) cancel exactly, and because the opponent always moves
    between a claim ripening and its owner harvesting it, no contested claim can ever
    be cashed. Two depth-4 engines played 24 games that way and managed 34 harvests
    against 454 undercuts, finishing 8-8 out of 25.

    Requiring three attackers goes too far the other way: encirclement costs more
    turns than it denies, and the same engines played 0.2% undercuts -- a rule that
    exists on paper and never fires.

    At two it is live but not dominant (6-15% of moves depending on search depth),
    and a square with two friendly neighbours has at most two open sides, so the most
    anyone can take from inside a solid shape is 1 grip a turn -- exactly what one dig
    puts back. Solid shapes are defensible; thin chains are not.
    """
    n = attackers_on(state, cell, attacker)
    return n - 1 if n >= UNDERCUT_MIN_ATTACKERS else 0


def idx(r: int, c: int) -> int:
    return r * SIZE + c


def coord(i: int) -> str:
    """Cell index -> human notation, e.g. 0 -> 'a1', 35 -> 'f6'."""
    r, c = divmod(i, SIZE)
    return f"{'abcdef'[c]}{r + 1}"


def parse_coord(text: str) -> int:
    """'c4' -> cell index. Raises ValueError on anything else."""
    t = text.strip().lower()
    if len(t) != 2 or t[0] not in "abcdef" or t[1] not in "123456":
        raise ValueError(f"not a square: {text!r} (expected a1 through f6)")
    return idx(int(t[1]) - 1, "abcdef".index(t[0]))


def symmetric_yields(seed: int) -> tuple[int, ...]:
    """A random board that is still 180-degree symmetric, so it is still fair.

    Used by the benchmark harness to test opponents on boards neither of them has
    seen before -- a tuned evaluation that only wins on DEFAULT_YIELDS has been
    fitted to one position, not to the game.
    """
    rng = random.Random(seed)
    ys = [0] * NCELLS
    for i in range(NCELLS):
        mirror = NCELLS - 1 - i
        if ys[i]:
            continue
        row = i // SIZE
        band = min(row, SIZE - 1 - row)       # 0 = home row, 2 = middle
        v = rng.choice(ROW_YIELD_POOL[band])
        ys[i] = v
        ys[mirror] = v
    return tuple(ys)


@dataclass(frozen=True)
class Move:
    action: str
    cell: int = -1

    def __str__(self) -> str:
        if self.action == PASS:
            return "pass"
        return f"{self.action} {coord(self.cell)}"


PASS_MOVE = Move(PASS)


def parse_move(text: str) -> Move:
    """'dig c4' / 'd c4' / 'c4 dig' -> Move. Raises ValueError with a usable message."""
    parts = text.strip().lower().split()
    if not parts:
        raise ValueError("no move given")
    if parts[0] in ("pass", "p") and len(parts) == 1:
        return PASS_MOVE
    if len(parts) != 2:
        raise ValueError("a move is an action and a square, e.g. 'dig c4'")
    word, square = parts
    # Allow the square first: 'c4 dig' reads naturally to some people.
    if word[0] in "abcdef" and len(word) == 2 and word[1] in "123456":
        word, square = square, word
    actions = {PLANT: PLANT, "pl": PLANT, DIG: DIG, "d": DIG,
               HARVEST: HARVEST, "h": HARVEST, UNDERCUT: UNDERCUT, "u": UNDERCUT}
    if word not in actions:
        raise ValueError(f"unknown action {word!r} (plant, dig, harvest, undercut)")
    return Move(actions[word], parse_coord(square))


@dataclass
class State:
    """A complete position. Mutated in place by `apply`, restored by `undo`.

    Copy-free make/unmake matters: the search visits tens of thousands of nodes and
    deep-copying a board at every one of them was measurably slower than recording
    what changed.
    """
    owner: bytearray = field(default_factory=lambda: bytearray(NCELLS))
    grip: bytearray = field(default_factory=lambda: bytearray(NCELLS))
    yields: bytearray = field(default_factory=lambda: bytearray(DEFAULT_YIELDS))
    banked: dict[int, int] = field(default_factory=lambda: {NORTH: 0, SOUTH: 0})
    to_move: int = NORTH
    ply: int = 0
    zobrist: int = 0

    def __post_init__(self):
        if self.zobrist == 0:
            self.zobrist = self._compute_zobrist()

    def _compute_zobrist(self) -> int:
        h = 0
        for i in range(NCELLS):
            h ^= ZOBRIST[i][self.owner[i]][self.grip[i]]
            h ^= ZOBRIST_YIELD[i][self.yields[i]]
        if self.to_move == SOUTH:
            h ^= ZOBRIST_SIDE
        return h

    def clone(self) -> "State":
        return State(bytearray(self.owner), bytearray(self.grip),
                     bytearray(self.yields), dict(self.banked), self.to_move,
                     self.ply, self.zobrist)

    # ---------- queries ----------

    def opponent(self, player: int | None = None) -> int:
        p = self.to_move if player is None else player
        return SOUTH if p == NORTH else NORTH

    def cells_of(self, player: int) -> list[int]:
        return [i for i in range(NCELLS) if self.owner[i] == player]

    def holds_any(self, player: int) -> bool:
        return player in self.owner

    def has_friend(self, i: int, player: int) -> bool:
        return any(self.owner[n] == player for n in NEIGHBOURS[i])

    def ground_left(self) -> int:
        """Total yield still in the ground. Falls as squares are harvested; when it
        reaches 0 there is nothing left on the board worth taking."""
        return sum(self.yields)

    def board_value(self, player: int) -> int:
        """Points sitting on the board -- what the player would bank by harvesting
        everything, ignoring that it takes a turn per cell. Not the same as `banked`,
        and the two are never added together outside the evaluation function."""
        return sum(self.yields[i] * self.grip[i]
                   for i in range(NCELLS) if self.owner[i] == player)

    # ---------- move generation ----------

    def legal_moves(self) -> list[Move]:
        me = self.to_move
        them = self.opponent()
        moves: list[Move] = []
        mine = self.cells_of(me)

        if mine:
            frontier = set()
            candidates: set[int] = set()
            for i in mine:
                if self.grip[i] < MAX_GRIP:
                    moves.append(Move(DIG, i))
                if self.grip[i] >= HARVEST_MIN_GRIP:
                    moves.append(Move(HARVEST, i))
                for n in NEIGHBOURS[i]:
                    if self.owner[n] == EMPTY:
                        frontier.add(n)
                    elif self.owner[n] == them:
                        candidates.add(n)
            moves.extend(Move(UNDERCUT, i) for i in sorted(candidates)
                         if attackers_on(self, i, me) >= UNDERCUT_MIN_ATTACKERS)
            moves.extend(Move(PLANT, i) for i in sorted(frontier))
            # One cell can be undercut from several of your cells; that is one move,
            # not several, and a duplicated move would be searched twice for nothing.
            seen = set()
            deduped = []
            for m in moves:
                if m not in seen:
                    seen.add(m)
                    deduped.append(m)
            return deduped

        # Holding nothing: re-enter on your home row, or anywhere if it is full.
        home = [idx(HOME_ROW[me], c) for c in range(SIZE)]
        openings = [i for i in home if self.owner[i] == EMPTY]
        if not openings:
            openings = [i for i in range(NCELLS) if self.owner[i] == EMPTY]
        if not openings:
            return [PASS_MOVE]
        return [Move(PLANT, i) for i in openings]

    # ---------- make / unmake ----------

    def apply(self, move: Move) -> dict:
        """Play `move` for the side to move. Returns an undo record."""
        me = self.to_move
        changed: list[tuple[int, int, int]] = []  # (cell, prev_owner, prev_grip)
        depleted: list[tuple[int, int]] = []      # (cell, prev_yield)

        def deplete_yield(i: int) -> None:
            before = self.yields[i]
            after = max(0, before - 1)
            if after == before:
                return
            depleted.append((i, before))
            self.zobrist ^= ZOBRIST_YIELD[i][before]
            self.yields[i] = after
            self.zobrist ^= ZOBRIST_YIELD[i][after]

        def set_cell(i: int, owner: int, grip: int) -> None:
            changed.append((i, self.owner[i], self.grip[i]))
            self.zobrist ^= ZOBRIST[i][self.owner[i]][self.grip[i]]
            self.owner[i] = owner
            self.grip[i] = grip
            self.zobrist ^= ZOBRIST[i][owner][grip]

        banked_before = self.banked[me]

        if move.action == PLANT:
            set_cell(move.cell, me, PLANT_GRIP)
        elif move.action == DIG:
            set_cell(move.cell, me, min(MAX_GRIP, self.grip[move.cell] + 1))
        elif move.action == HARVEST:
            self.banked[me] += self.yields[move.cell] * self.grip[move.cell]
            set_cell(move.cell, EMPTY, 0)
            # Depletion: ground that has been harvested is worth one less next time,
            # down to nothing. This is what stops the game being two players farming
            # their own half in parallel -- the points are a shared, finite pool, so
            # taking a rich square early and denying it to the other side is worth a
            # turn. Without it, undercutting could never be worth playing.
            deplete_yield(move.cell)
        elif move.action == UNDERCUT:
            damage = undercut_damage(self, move.cell, me)
            if damage <= 0:
                raise ValueError(
                    f"{coord(move.cell)} is not encircled by at least "
                    f"{UNDERCUT_MIN_ATTACKERS} of your squares")
            left = self.grip[move.cell] - damage
            if left <= 0:
                set_cell(move.cell, EMPTY, 0)
            else:
                set_cell(move.cell, self.owner[move.cell], left)
        elif move.action != PASS:
            raise ValueError(f"unknown action {move.action!r}")

        # Erosion. Which cells erode is decided from the board as it stands *before*
        # any of them erode, so two neighbouring cells cannot each crumble because the
        # other one did. Erosion never removes a claim -- it floors at 1 -- which is
        # what makes an isolated claim permanently immature rather than temporary.
        eroding = [i for i in range(NCELLS)
                   if self.owner[i] == me and self.grip[i] > EROSION_FLOOR
                   and not self.has_friend(i, me)]
        for i in eroding:
            set_cell(i, me, self.grip[i] - 1)

        self.to_move = self.opponent(me)
        self.zobrist ^= ZOBRIST_SIDE
        self.ply += 1
        return {"changed": changed, "depleted": depleted, "player": me,
                "banked_before": banked_before}

    def undo(self, rec: dict) -> None:
        for i, before in reversed(rec["depleted"]):
            self.zobrist ^= ZOBRIST_YIELD[i][self.yields[i]]
            self.yields[i] = before
            self.zobrist ^= ZOBRIST_YIELD[i][before]
        for i, owner, grip in reversed(rec["changed"]):
            self.zobrist ^= ZOBRIST[i][self.owner[i]][self.grip[i]]
            self.owner[i] = owner
            self.grip[i] = grip
            self.zobrist ^= ZOBRIST[i][owner][grip]
        self.banked[rec["player"]] = rec["banked_before"]
        self.to_move = rec["player"]
        self.zobrist ^= ZOBRIST_SIDE
        self.ply -= 1

    # ---------- termination ----------

    def winner(self) -> int | None:
        """NORTH, SOUTH, EMPTY (drawn) or None if the game is still running."""
        n, s = self.banked[NORTH], self.banked[SOUTH]
        # Play stops the moment someone reaches WIN_SCORE, so in a legally played game
        # only one side can be over the line. The comparison is here for positions
        # handed in from outside a game -- a test fixture, a saved position.
        if n >= WIN_SCORE or s >= WIN_SCORE:
            if n == s:
                return EMPTY
            return NORTH if n > s else SOUTH
        if self.ply >= PLY_LIMIT:
            if n != s:
                return NORTH if n > s else SOUTH
            bn, bs = self.board_value(NORTH), self.board_value(SOUTH)
            if bn != bs:
                return NORTH if bn > bs else SOUTH
            return EMPTY
        return None

    def is_over(self) -> bool:
        return self.winner() is not None


def new_game(yields: Iterable[int] | None = None, first: int = NORTH) -> State:
    ys = bytearray(DEFAULT_YIELDS if yields is None else yields)
    if len(ys) != NCELLS:
        raise ValueError(f"a board needs {NCELLS} yields, got {len(ys)}")
    if any(y > MAX_YIELD for y in ys):
        raise ValueError(f"yields must be {MAX_YIELD} or less")
    return State(yields=ys, to_move=first)


def play_through(state: State, moves: Iterable[Move]) -> State:
    """Apply a sequence of moves, for tests and for replaying a saved game."""
    for m in moves:
        state.apply(m)
    return state


def iter_legal(state: State) -> Iterator[Move]:
    yield from state.legal_moves()
