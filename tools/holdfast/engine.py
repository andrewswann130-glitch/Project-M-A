"""Holdfast — evaluation and the automated opponents.

Five opponents, deliberately arranged as a ladder so that any two of them can be
played off against each other by `holdfast bench`:

    random    legal move, uniformly at random. The floor.
    greedy    picks the move with the best position *after one ply*. No lookahead.
              This is the BASELINE. It is the thing an improved engine has to beat.
    novice    alpha-beta to a fixed depth of 2.
    standard  iterative deepening alpha-beta, 1 second per move.
    expert    the same search, 3 seconds per move.

`standard` and `expert` share one search. The only difference is the clock, which
means a win by `expert` over `standard` is evidence about depth, and a win by
`standard` over `greedy` is evidence about search itself. Keeping those two
comparisons separate is the whole point of the ladder.

The evaluation is a weighted sum of named terms (see `Weights`). Every weight lives
in one frozen dataclass, so a tuned engine is a different `Weights` instance rather
than a different file, and `make_opponent(level, weights=...)` can put two weightings
against each other with everything else held constant.

Known, measured, and not yet fixed: at short search depths this evaluation is not
worth searching. Depth 2 and depth 4 score about even with the 1-ply baseline that
uses the same evaluation, and only at depth 6 does search pull clear (73% over 30
games). The likely reason is the length of a scoring plan -- plant, dig, dig, harvest
is four of your own moves, so eight plies, and a search that cannot see the harvest at
the end of the plan is choosing between positions it cannot tell apart. That makes
depth per second, not more evaluation terms, the thing to improve first.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, asdict

from .rules import (
    EMPTY, HARVEST_MIN_GRIP, NCELLS, NEIGHBOURS, PLY_LIMIT, UNDERCUT_MIN_ATTACKERS,
    WIN_SCORE,
    DIG, HARVEST, PLANT, UNDERCUT,
    Move, State, undercut_damage,
)

WIN_VALUE = 1_000_000


@dataclass(frozen=True)
class Weights:
    """Everything the evaluation believes, in eight numbers.

    Units are hundredths of a banked point, so `banked = 100` means one banked point
    is worth exactly 1.00 and every other term is priced against it.
    """
    banked: int = 100          # a point in the bank
    on_board: int = 45         # a point of yield x grip still sitting on the board
    mature: int = 35           # per cell at harvestable grip -- points you can actually take
    connected: int = 20        # per cell that has a friendly neighbour
    isolated: int = -28        # per cell of ours stranded at the erosion floor, unable to mature
    exposure: int = -11        # per point of undercut damage the enemy could do to us
    pressure: int = 8          # per point of undercut damage we could do to them
    frontier: int = 4          # per empty cell we could plant on (room to grow)
    tempo: int = 6             # per point of the race to WIN_SCORE we are ahead on
    # Fade on-board value to nothing over the last `horizon` plies, on the theory that
    # unbanked points are worthless once there is no time left to bank them. Measured
    # at depth 3 over 40 games against the baseline: 50.0% with the fade off, 46.2% at
    # horizon 12, 45.0% at horizon 20. It did not help, so it ships off. The switch
    # stays because the idea is worth re-testing once the engine searches deeper.
    horizon: int = 0           # 0 = no fade

    def named(self) -> dict[str, int]:
        return asdict(self)


DEFAULT_WEIGHTS = Weights()


def evaluate(state: State, player: int, w: Weights = DEFAULT_WEIGHTS) -> int:
    """Score the position from `player`'s point of view. Higher is better for them.

    Terminal positions short-circuit to +/- WIN_VALUE, adjusted by ply so that a win
    in three moves is preferred to the same win in nine -- without that adjustment a
    winning engine will shuffle pieces forever because every winning line scores the
    same.
    """
    result = state.winner()
    if result is not None:
        if result == EMPTY:
            return 0
        return (WIN_VALUE - state.ply) if result == player else -(WIN_VALUE - state.ply)

    them = state.opponent(player)
    score = w.banked * (state.banked[player] - state.banked[them])

    board_us = board_them = 0
    connected_us = connected_them = 0
    isolated_us = isolated_them = 0
    mature_us = mature_them = 0
    exposure = pressure = 0
    frontier: set[int] = set()

    for i in range(NCELLS):
        o = state.owner[i]
        if o == EMPTY:
            continue
        value = state.yields[i] * state.grip[i]
        friends = 0
        enemies_of_o = 0
        for n in NEIGHBOURS[i]:
            no = state.owner[n]
            if no == o:
                friends += 1
            elif no != EMPTY:
                enemies_of_o += 1
            elif o == player:
                frontier.add(n)
        # What an undercut would actually take off this cell right now, capped by
        # the grip that is there -- threatening 3 damage against a grip-2 claim is
        # worth no more than threatening 2. `enemies_of_o` is counted above only to
        # keep the loop to one pass; the threshold lives in undercut_damage.
        damage = min(max(0, enemies_of_o - 1) if enemies_of_o >= UNDERCUT_MIN_ATTACKERS
                     else 0, state.grip[i])
        ripe = state.grip[i] >= HARVEST_MIN_GRIP
        if o == player:
            board_us += value
            connected_us += 1 if friends else 0
            isolated_us += 0 if friends else 1
            mature_us += 1 if ripe else 0
            exposure += damage
        else:
            board_them += value
            connected_them += 1 if friends else 0
            isolated_them += 0 if friends else 1
            mature_them += 1 if ripe else 0
            pressure += damage

    # Unbanked points are only worth something if there is still time to bank them.
    # Without this fade the engine hoards: it can always see a bigger harvest one dig
    # further out, so it keeps digging, runs out of plies holding a fat board and a
    # thin bank, and loses the ply-limit tiebreak -- which is decided on the bank. A
    # depth-4 search lost to the 1-ply baseline 41% to 59% doing exactly that.
    if w.horizon > 0:
        left = max(0, PLY_LIMIT - state.ply)
        on_board = w.on_board * min(1.0, left / w.horizon)
    else:
        on_board = w.on_board
    score += int(on_board * (board_us - board_them))
    score += w.mature * (mature_us - mature_them)
    score += w.connected * (connected_us - connected_them)
    score += w.isolated * (isolated_us - isolated_them)
    score += w.exposure * exposure
    score += w.pressure * pressure
    score += w.frontier * len(frontier)

    # The race: being 5 points from the line with the opponent 15 away is worth more
    # than the raw 10-point difference already counted above, because points that
    # cannot be spent before the game ends are not worth anything.
    left_us = max(0, WIN_SCORE - state.banked[player])
    left_them = max(0, WIN_SCORE - state.banked[them])
    score += w.tempo * (left_them - left_us)
    return score


def move_order_key(state: State, move: Move) -> int:
    """Cheap static ordering so alpha-beta gets its best cutoffs early.

    Harvests and killing undercuts change the score, so they are tried first; plants
    are quiet and go last. This is a guess, not an evaluation -- it only decides the
    order in which moves are searched, never which one is played.
    """
    if move.action == HARVEST:
        return 1000 + state.yields[move.cell] * state.grip[move.cell] * 10
    if move.action == UNDERCUT:
        damage = undercut_damage(state, move.cell, state.to_move)
        kills = damage >= state.grip[move.cell]
        return 900 + (200 if kills else 0) + damage * 10
    if move.action == DIG:
        return 500 + state.yields[move.cell] * 10
    if move.action == PLANT:
        return 100 + state.yields[move.cell] * 10
    return 0


class SearchTimeout(Exception):
    """Raised inside the search when the move clock runs out."""


@dataclass
class SearchStats:
    nodes: int = 0
    depth: int = 0
    seconds: float = 0.0
    score: int = 0


class Search:
    """Negamax with alpha-beta, a transposition table, and iterative deepening."""

    def __init__(self, weights: Weights = DEFAULT_WEIGHTS, seed: int | None = None):
        self.weights = weights
        self.tt: dict[tuple, tuple[int, int, int, Move | None]] = {}
        self.stats = SearchStats()
        self._deadline: float | None = None
        # Tie-breaking is random among moves the search scores exactly equally. This
        # costs no strength -- the engine is choosing between positions it cannot tell
        # apart -- and it is what makes a benchmark mean anything. Two deterministic
        # engines on a symmetric board play one game and repeat it, so 30 "games" were
        # 30 copies of the same game and every measurement moved in a single block.
        self.rng = random.Random(seed)

    def _key(self, state: State) -> tuple:
        # Two positions with the same board but different banks are different
        # positions. Leaving the banks out of the key was defect 3 (see the build
        # note): the table returned a cached score for a board it had seen before at
        # a different score, and the engine threw away winning harvests.
        return (state.zobrist, state.banked[1], state.banked[2], state.ply)

    def search(self, state: State, *, depth: int | None = None,
               seconds: float | None = None) -> tuple[Move | None, SearchStats]:
        """Return the best move for the side to move, plus what it cost to find it."""
        started = time.perf_counter()
        self._deadline = None if seconds is None else started + seconds
        self.stats = SearchStats()
        root_player = state.to_move

        moves = state.legal_moves()
        if not moves:
            return None, self.stats
        if len(moves) == 1:
            self.stats.seconds = time.perf_counter() - started
            return moves[0], self.stats

        best = moves[0]
        max_depth = depth if depth is not None else PLY_LIMIT
        d = 1
        while d <= max_depth:
            try:
                score, move = self._root(state, d, root_player, best)
            except SearchTimeout:
                break
            if move is not None:
                best = move
                self.stats.depth = d
                self.stats.score = score
            # A forced win or loss is not going to change with another ply.
            if abs(score) > WIN_VALUE // 2:
                break
            d += 1
        self.stats.seconds = time.perf_counter() - started
        return best, self.stats

    def _root(self, state: State, depth: int, player: int,
              first: Move | None) -> tuple[int, Move | None]:
        moves = state.legal_moves()
        moves.sort(key=lambda m: move_order_key(state, m), reverse=True)
        if first in moves:
            moves.remove(first)
            moves.insert(0, first)

        # Root moves are searched with a FULL window, not with alpha narrowed as the
        # best score improves. Narrowing is the right thing to do everywhere else, but
        # at the root it makes the returned scores unsafe to compare with each other:
        # a move searched with beta pinned to the current best comes back fail-soft,
        # and a fail-soft score that merely *equals* the current best only proves the
        # move is no better -- it is an upper bound, not a value. Grouping those as
        # ties and picking randomly among them therefore let the engine play a move it
        # had never established was as good, and it did: from one midgame position a
        # depth-3 search returned 448 and then played a move worth 379.
        #
        # Pruning still happens at every ply below this one. Only the root pays.
        best_score, best_moves = -WIN_VALUE * 2, []
        for m in moves:
            rec = state.apply(m)
            try:
                score = -self._negamax(state, depth - 1, -WIN_VALUE * 2, WIN_VALUE * 2,
                                       player)
            finally:
                state.undo(rec)
            if score > best_score:
                best_score, best_moves = score, [m]
            elif score == best_score:
                best_moves.append(m)
        if not best_moves:
            return best_score, None
        return best_score, self.rng.choice(best_moves)

    def _negamax(self, state: State, depth: int, alpha: int, beta: int,
                 player: int) -> int:
        self.stats.nodes += 1
        if self._deadline is not None and (self.stats.nodes & 0x3FF) == 0:
            if time.perf_counter() > self._deadline:
                raise SearchTimeout

        side = state.to_move
        perspective = 1 if side == player else -1

        if state.is_over() or depth <= 0:
            return perspective * evaluate(state, player, self.weights)

        key = self._key(state)
        cached = self.tt.get(key)
        tt_move: Move | None = None
        if cached is not None:
            c_depth, c_score, c_flag, c_move = cached
            tt_move = c_move
            if c_depth >= depth:
                if c_flag == 0:
                    return c_score
                if c_flag == 1 and c_score > alpha:
                    alpha = c_score
                elif c_flag == 2 and c_score < beta:
                    beta = c_score
                if alpha >= beta:
                    return c_score

        moves = state.legal_moves()
        moves.sort(key=lambda m: move_order_key(state, m), reverse=True)
        if tt_move is not None and tt_move in moves:
            moves.remove(tt_move)
            moves.insert(0, tt_move)

        original_alpha = alpha
        best_score = -WIN_VALUE * 2
        best_move = None
        for m in moves:
            rec = state.apply(m)
            try:
                score = -self._negamax(state, depth - 1, -beta, -alpha, player)
            finally:
                state.undo(rec)
            if score > best_score:
                best_score, best_move = score, m
            if score > alpha:
                alpha = score
            if alpha >= beta:
                break

        flag = 0 if original_alpha < best_score < beta else (1 if best_score >= beta else 2)
        self.tt[key] = (depth, best_score, flag, best_move)
        return best_score


# --------------------------------------------------------------------------- #
# Opponents
# --------------------------------------------------------------------------- #

class Opponent:
    """Anything that can be handed a position and return a legal move."""
    name = "opponent"

    def choose(self, state: State) -> Move | None:
        raise NotImplementedError

    def last_stats(self) -> SearchStats:
        return SearchStats()

    def __str__(self) -> str:
        return self.name


class RandomOpponent(Opponent):
    name = "random"

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)

    def choose(self, state: State) -> Move | None:
        moves = state.legal_moves()
        return self.rng.choice(moves) if moves else None


class GreedyOpponent(Opponent):
    """The baseline: play the move that looks best one ply from now.

    It has a real evaluation and no lookahead at all, which makes it a fair floor to
    measure search against -- beating it means the search is worth its cost, not
    merely that the other engine knows what a point is.
    """
    name = "greedy"

    def __init__(self, weights: Weights = DEFAULT_WEIGHTS, seed: int | None = None):
        self.weights = weights
        self.rng = random.Random(seed)
        self._stats = SearchStats()

    def choose(self, state: State) -> Move | None:
        started = time.perf_counter()
        moves = state.legal_moves()
        if not moves:
            return None
        me = state.to_move
        best_score, best = None, []
        for m in moves:
            rec = state.apply(m)
            try:
                score = evaluate(state, me, self.weights)
            finally:
                state.undo(rec)
            if best_score is None or score > best_score:
                best_score, best = score, [m]
            elif score == best_score:
                best.append(m)
        self._stats = SearchStats(nodes=len(moves), depth=1,
                                  seconds=time.perf_counter() - started,
                                  score=best_score or 0)
        return self.rng.choice(best)

    def last_stats(self) -> SearchStats:
        return self._stats


class SearchOpponent(Opponent):
    def __init__(self, name: str, *, depth: int | None = None,
                 seconds: float | None = None, weights: Weights = DEFAULT_WEIGHTS,
                 seed: int | None = None):
        self.name = name
        self.depth = depth
        self.seconds = seconds
        self.search_engine = Search(weights, seed=seed)

    def choose(self, state: State) -> Move | None:
        move, _ = self.search_engine.search(state, depth=self.depth, seconds=self.seconds)
        return move

    def last_stats(self) -> SearchStats:
        return self.search_engine.stats


# The ladder. `random` and `greedy` are their own classes; everything above them is
# the same Search with a different budget, which is the point -- it keeps "does search
# help" and "does more search help" as two separate, separately measurable questions.
LEVELS: dict[str, dict] = {
    "random": {},
    "greedy": {},
    "novice": {"depth": 2},
    "standard": {"seconds": 1.0},
    "expert": {"seconds": 3.0},
}


def make_opponent(level: str, seed: int | None = None,
                  weights: Weights = DEFAULT_WEIGHTS) -> Opponent:
    key = level.strip().lower()
    if key not in LEVELS:
        raise ValueError(f"unknown level {level!r} (choose from {', '.join(LEVELS)})")
    if key == "random":
        return RandomOpponent(seed)
    if key == "greedy":
        return GreedyOpponent(weights=weights, seed=seed)
    return SearchOpponent(key, seed=seed, weights=weights, **LEVELS[key])
