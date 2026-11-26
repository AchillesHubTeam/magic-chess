# The Tal style layer

Magic Chess tries to play like Mikhail Tal: attack the king, accept material
risk when the attack is real, and defend accurately when the opponent is the
one attacking. This document describes exactly how that is implemented and why
it does not turn into random sacrifices.

Everything here lives in `src/magic/tal.{h,cpp}` and is wired into the engine
in three places (see [ARCHITECTURE.md](ARCHITECTURE.md)).

## 1. Attacking potential

For both colours, in a single pass, the engine computes a small "pressure"
record for the side to move and its opponent.

**Zone coverage.** The king zone is the eight squares around the enemy king.
Every pawn, knight, bishop, rook and queen of the attacking side contributes
the number of zone squares it covers, weighted by piece type:

| attacker | weight per covered zone square |
| --- | --- |
| pawn | 2 |
| knight | 3 |
| bishop | 3 |
| rook | 4 |
| queen | 6 |

**Direct attackers.** Every piece of the attacking side that attacks the enemy
king square itself counts 9. This is the sharpest single signal available, so
it is weighted accordingly.

**Lines.** A rook or queen on a line through the king adds 7 (rook/queen) or 6
(bishop/queen), an enemy king with no pawn of its own on its file adds 5, and a
completely open king file adds a further 4.

These are summed into `units`, a cheap integer. A typical quiet middlegame
position scores 0-20, a normal attacking position 35-55, a crushing attack
80-100.

**Exposure.** The number of king flight squares that the attacking side does
not control maps to a bonus: 0 free squares +26, 1 +18, 2 +8, and a king with
5 or more free squares -6. The last term matters: a snug king should not be
rewarded for "attacking potential" that cannot be converted.

## 2. The attacking curve

The raw units pass through a deliberately super-linear curve:

```
attack(u) = 0                                if u <= 14
          = min(115, (u - 14)^2 / 58)        otherwise        [centipawns]
```

This is the heart of the style. A small attack is free, so ordinary
positional play is untouched. A serious attack grows quadratically, so the
engine prefers positions with real attacking potential even at a material
cost. The curve is clamped at 115 cp so that no style term can ever decide a
game on its own.

## 3. Material compensation

Tal sacrificed material when the attack was worth it, and Magic Chess does the
same, but with hard limits:

```
raw = 0                                              if units < 30 or deficit <= 0
    = min(deficit_cp / 2, (units - 24) * 3)           otherwise

edge = units - units_them                             (our pressure minus theirs)
conf = clamp((edge + 6) * 100 / 26, 0, 100)           (0 below -6, 100 at +20)
compensation = raw * (200 - guard) / 200 + (raw * conf / 100) * guard / 200
```

Three properties are deliberate:

* **Only for a winning attack, not merely for an attack.** The `guard` term
  (UCI option `TalGuard`, default 200, i.e. fully on) is the lesson of the
  first strength match: with the ungated term the engine declined a recapture
  that was available to it in 8 of the 18 games it lost, went a piece down
  with no compensation in return, and gave away 27 Elo doing it. An attack
  only buys material back when it is actually stronger than the opponent's,
  because the opponent gets a move too. Gating it was worth 17 Elo in a
  six-configuration grid over the same 104 games, and cut the voluntary
  material concessions in lost games from 8 of 18 to 2 of 19.

* **At most half the deficit.** The engine can be tempted by an attack, but it
  can never value a piece as free. A queen sacrifice for a strong attack is
  still scored as being down a queen by at least half its value.
* **Only for real attacks.** Below 30 units of pressure, compensation is
  exactly zero, so the engine will not give away material for a vague
  initiative.

The term is applied to both sides, so an opponent who is down material while
attacking is credited in exactly the same way. The engine therefore defends
against Tal-style compensation as accurately as it uses it.

## 4. Putting it together

```
attackTerm  = attack(units_me) + exposure_me
defenceTerm = (attack(units_them) + max(0, exposure_them)) * w / 4
              w = 4 when we are behind on material and on pressure, else 3
compTerm    = compensation(me) - compensation(them)

bonus_cp = (attackTerm - defenceTerm) * TalAttack   / 100
         + compTerm                  * TalSacrifice / 100
bonus_cp = bonus_cp * TalFactor / 100
bonus_cp = clamp(bonus_cp, -180, +220)
```

and then converted to Stockfish internal units (`bonus_cp * 208 / 100`, because
Stockfish 19 values a pawn at 208 internally) and added to the NNUE evaluation
before the fifty-move-rule damping.

The defence term is scaled by 3/4 rather than 1 so the engine leans toward
attack without becoming reckless: a slightly weaker attack on our own king is
a risk to be weighed, not a veto. It is scaled by 4/4 in exactly one case,
being behind on material *and* on pressure at the same time, because there
the counter-attack is not a risk to be weighed, it is the game.

## 5. Search hooks (off by default)

Two search changes were built to turn preference into play. Both are still in
the engine and both are **disabled by default**, because a 52-opening match at
15000 nodes showed they cost more than they bought (see
[RESULTS.md](RESULTS.md)): the siege relief changed no move at all in 104 games
at `TalSiege=50`, and the root tie-break scored worse than the plain evaluation
term. The shipped style is therefore an evaluation style, not a search trick.

The hooks remain available for experiments, and they are described here so the
code and the documentation agree.

**Siege relief (late-move reductions).** A position is a *siege* when the side
to move attacks the enemy king with at least two pieces, or with one piece
while still holding the queen. In a siege, non-capture non-check moves are
reduced by `720 * TalSiege * TalFactor / 10000` in Stockfish's 1/1024-ply
reduction units, i.e. about 0.7 plies at the default settings. Attacking moves
are therefore searched deeper, which is exactly where a sacrifice is either
proven or refuted.

**Root tie-break.** At the root, among moves whose score is within
`TalWindow` centipawns of the best move, the engine prefers the move that
leaves the strongest attack, by the same scoring function used for the
evaluation term. The best move is only reordered to the front when it is
genuinely near-equal (the window defaults to 12 cp), the search is not a
multi-PV search, and no score is decisive or tablebase-derived. This is a
tie-break, not a replacement for the search: it can only choose among moves the
search already considers equally good.

The tie-break runs once, after the iteration loop has finished, and it only
reorders the root list: the search has already run, so it changes which
near-equal move is played and never how much was searched. That is deliberate.
It is what keeps `bench` totals and the Stockfish 19 identity check exact even
with the tie-break enabled, and it is why a test cannot detect the feature by
comparing node counts -- see `TalTrace` below. Moves that failed low are
candidates too, scored at the far edge of the window: they are legal choices
inside it, and skipping them used to leave the tie-break with nothing to pick.

**Attack-first move ordering (`TalOrder`).** The move picker normally sorts quiet
moves by history. With `TalOrder` on, a quiet move that attacks squares of the
enemy king zone is searched earlier. Ordering changes which lines are visited
first, never a score, so it cannot lose material by itself: the search still
refutes what is refuted. This is the cheap way to get more attacking lines per
node.

**Trap tie-break (`TalTrap`, `TalDepth`).** The opponent is not perfect; a
shallow searcher does not see what is coming. After each candidate root move,
`Search::Worker::weak_search()` -- a small alpha-beta with no transposition
table, no pruning, no extensions and no node counting -- plays the position as a
depth-`TalDepth` player. The gap between our deep score and that shallow view is
the opponent's blind spot; among moves already within `TalWindow` of the best,
the engine prefers the one with the largest gap. It is a tie-break over moves
the search already rates equal, and it is off by default. The probe never
touches the search's tables, never counts nodes, and is inert when `TalFactor`
is 0, so bench numbers and the Stockfish 19 identity check are unaffected.

The ranking is `ourScore + (TalTrap/100) * theirShallowScore`, so the weight
interpolates from "pure score, no change" at 0 to "pure blind-spot ranking
inside the window" at 100. An earlier version multiplied the trap by our own
score as well, which double-counted our score: the highest-scoring move always
won, no reordering ever happened, and the first measurements of the tie-break
were measurements of nothing.

**`TalTrace`.** Off by default. When on, a search from depth 4 upwards prints
one line, `info string tal top <score> window <cp> cand <n> root <i> trap <i>`,
saying how many root moves the window held and which one each tie-break picked
(0 means the search's own best move stayed in front). Every decision this
engine makes about style is meant to be inspectable, and this is the same idea
at the root: the policy reports itself instead of being inferred from a node
count that it cannot change.

## 6. Why this is not "random sacrifices"

* Every term is bounded, and the material term can recover at most half of a
  deficit.
* Compensation requires 30+ units of attacking pressure *and* a positive
  pressure edge over the opponent; below either threshold the term is zero.
  Attacking is the best defence here, but only attacks that are actually
  stronger than the counter-attack are allowed to buy material.
* The opponent's attack is subtracted, so giving material away for nothing is
  punished twice: once by the material deficit and once by the opponent's
  attack.
* The search still has the last word. The evaluation shifts preferences;
  alpha-beta still refutes a move that loses by force.
* With `TalFactor=0` every one of these terms disappears, and CI verifies that
  the engine then reproduces Stockfish 19's bench node count exactly
  (2,497,913) against a from-source build of the pinned upstream commit.

## 7. Options

| option | default | what it does |
| --- | --- | --- |
| `TalFactor` | 100 | master gain; 0 turns the layer off |
| `TalAttack` | 150 | scales the attacking term and the defence term |
| `TalSacrifice` | 150 | scales the material-compensation term |
| `TalSiege` | 0 | scales the late-move-reduction relief (off by default) |
| `TalRoot` | 0 | scales the root tie-break gain (off by default) |
| `TalWindow` | 12 | root tie-break window in centipawns |
| `TalGuard` | 200 | how strictly compensation demands a real pressure edge; 0 restores the ungated term |
| `TalOrder` | 0 | attack-first ordering weight for quiet moves (off by default) |
| `TalTrap` | 0 | weight of the shallow-opponent trap tie-break at the root (off by default) |
| `TalDepth` | 3 | plies the modelled opponent is allowed to see (1-5) |
| `TalTrace` | false | print each root tie-break decision as an `info string` |

All values are integers in 0-200 except `TalWindow` (0-50), `TalDepth` (1-5) and the
boolean `TalTrace`. Every option is
read into a process-wide knob struct when it changes, so changing an option
through UCI takes effect immediately, without a restart.
