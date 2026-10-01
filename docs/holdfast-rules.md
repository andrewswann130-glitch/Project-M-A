# Holdfast — rules

A game for two players on a 6×6 board. Ten minutes to learn, and the interesting
decisions start on about the fourth turn.

> A *holdfast* is the root-like structure kelp uses to grip rock. It is not a root —
> it takes nothing out of the stone. It only holds on, and what it holds on to is
> being worn away underneath it the whole time.

---

## The board

Thirty-six squares. Each one has a fixed **yield** of 1, 2 or 3 points, printed in the
corner of the square. The yields are laid out with 180° rotational symmetry — square
(r, c) always matches square (5−r, 5−c) — so neither player starts next to the better
half of the board.

The two middle rows are worth 13 points each. The two home rows are worth 8. **The
points are in the middle, and the middle is where the other player is.**

A square is either empty or **held** by one player with a **grip** of 1 to 4. Notation
is `a1` to `f6`; North enters on row 1, South on row 6. North moves first.

---

## Your turn: exactly one action

| | | |
|---|---|---|
| **Plant** | `plant c3` | A new claim at grip 1 on an empty square orthogonally adjacent to one you already hold. If you hold nothing, plant anywhere on your home row instead — or anywhere at all, if your home row is full. |
| **Dig** | `dig c3` | +1 grip on a square you hold, to a maximum of 4. |
| **Harvest** | `harvest c3` | Bank **yield × grip** from a **mature** square of yours — grip 3 or more. The square empties, and its yield drops by 1 permanently. |
| **Undercut** | `undercut d4` | An enemy square you have **two or more** squares around loses one grip for every attacking square after the first: 2 around it takes 1, 3 takes 2, all 4 takes 3. At 0 grip the square empties. With fewer than two, you cannot touch it. |

Then, automatically:

**Erosion.** Every square you hold with no friendly orthogonal neighbour loses 1 grip,
down to a floor of 1. Erosion never removes a claim. Which squares erode is decided
from the board as it stood *before* any of them eroded, so two neighbours can never
crumble because of each other.

---

## Winning

First to bank **25 points**. If nobody has by **ply 60** (30 turns each), the larger
bank wins; then the larger holding still on the board; then it is a draw.

---

## The three rules that carry the game

**Erosion pins, it does not kill.** A stranded claim sits at grip 1 forever: dig +1,
erode −1, net nothing. It can never reach grip 3, so it can never be harvested.
Connection is not a bonus — it is the precondition for scoring at all.

**Harvesting costs you structure.** The square you just scored from is now empty, and
it may have been the only thing joining two halves of your position. The neighbours it
was holding together are now stranded, at grip 1, unable to mature. Every score takes
a bite out of the thing that made scoring possible.

**Depletion makes the points a shared pool.** There are 60 points of yield in the
ground at the start and none are ever added. A rich square you leave alone is a rich
square the other player will take, and take from you permanently. This is the rule
that turns the game from two people farming in parallel into two people competing for
the same ground.

## How to think about shape

A square with two friendly neighbours has at most two open sides, so the most anyone
can take from it is 1 grip a turn — exactly what one dig puts back. **Solid shapes are
defensible.** A long thin chain reaching for the middle is not: every square in it has
three open sides, and three attackers take 2 grip at a stroke.

So the shape you build is the whole argument. Sprawl toward the middle to reach the 3s
and you hand them squares to encircle. Stay compact and safe and you are farming 1s
and 2s while the middle goes to someone else.

And the moment a claim of yours reaches grip 3 it becomes worth points and becomes
worth attacking in the same instant. If they can only get one square beside it, it is
yours to ripen at leisure. If they already have three, harvest it now for 9 rather
than next turn for nothing.

---

## Playing it

```bash
export PYTHONPATH=tools          # PowerShell: $env:PYTHONPATH="tools"

python3 -m holdfast play --level standard      # play a game
python3 -m holdfast play --level novice --side north
python3 -m holdfast rules                      # this page, in the terminal
```

At the prompt, type `moves` to list every legal move in the position, `rules` for a
refresher, `quit` to stop. Levels are `random`, `greedy`, `novice`, `standard`,
`expert` — see `docs/build-notes/2026-09-15-holdfast.md` for what each one actually
does and how they measure against each other.
