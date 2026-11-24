# Research notes

Magic Chess is not a port of any other engine. Before writing the style layer
I read how other engines approach "personality", took the ideas that survived
contact with the constraints of this project (CPU only, Stockfish 19 search,
no learned policy), and rejected the rest. Nothing was copied: no code, no
network, no evaluation weights, no opening book.

## What was studied

### Stockfish 19 — the base

License: GPL-3.0. Repository: <https://github.com/official-stockfish/Stockfish>,
tag `sf_19`. This is the engine Magic Chess is built on; the exact commit and
the complete list of local changes are in
[../licenses/UPSTREAM.md](../licenses/UPSTREAM.md).

What was taken: the entire engine (search, NNUE inference, tablebases, build
system, UCI). What was added: one self-contained module and three small hook
points, described in [ARCHITECTURE.md](ARCHITECTURE.md).

### Patricia — aggression as a measured property

License: GPL-3.0 (Stockfish derivative). Repository:
<https://github.com/Adam-Kulju/Patricia>. Author's description of the
approach: <https://github.com/Adam-Kulju/Patricia/>. Patricia is, by external
measurement, one of the most aggressive engines available, and it remains
strong — which is the existence proof that "aggressive" and "strong" are not
opposites.

Ideas taken:

* **Aggression must be measured, not claimed.** Patricia's claims are backed by
  Stefan Pohl's Engine Aggressiveness Statistics (EAS), an external tool that
  scores sacrifice rate, short wins and unnecessary draws. Magic Chess adopts
  the same principle in a lightweight form:
  `scripts/style_metrics.py` computes observable statistics (checks, king-zone
  attacks, pawn storms, moves played while materially down, wins from
  material-deficit games) from the PGN of a real match, and those numbers are
  published next to the Elo result instead of an adjective.
* **Draw avoidance matters.** An engine that happily draws is not exciting, no
  matter how sharp its evaluation is. Patricia uses a contempt value for
  avoidable draws. Magic Chess does not add contempt (it would corrupt the
  match against Stockfish 19 and is not a style mechanism in the sense asked
  for here), but the lesson shaped the design: the style term is largest in
  positions with an attack, which are exactly the positions an aggressive
  engine must not steer into a draw.

Ideas rejected: a custom-trained network and filtered training data. They
would violate the requirement to use the unmodified Stockfish 19 network.

### AggroChess — how an aggressive engine fails

License: GPL-3.0 (Rust, independent implementation). Repository:
<https://github.com/PhelRin/AggroChess>. Its own release notes for version 3
are unusually honest about the failure mode of a naive aggressive engine, and
they are worth quoting in substance:

* its v2 evaluation was "about 40 hand-written Tal bonuses stacked on top of
  each other, and they double-counted";
* "king-attack bonuses alone could add up to 15-20 pawns, so the engine kept
  seeing crushing attacks that weren't there and sacrificing into nothing";
* a search bug discarded every quiet move that hung material, which made real
  quiet sacrifices impossible to find.

These are precisely the pitfalls this project had to avoid, and they drove
three decisions:

1. **One term, bounded.** Magic Chess has a single attacking-potential score,
   not a stack of bonuses, and it is clamped to `[-180, +220]` centipawns — a
   fraction of a piece, never 15 pawns.
2. **Material is never free.** Compensation can recover at most **half** of a
   material deficit, so a piece is always still worth at least half a piece.
3. **The search is never overridden.** Quiet sacrifices are found because the
   evaluation likes the resulting attack and the search proves it, not because
   a filter throws away or keeps moves by rule.

### lc0 — search-based personality

License: GPL-3.0. Repository: <https://github.com/LeelaChessZero/lc0>. lc0's
strength comes from a policy/value network plus Monte-Carlo tree search, and
its style is largely learned from self-play data.

Ideas taken: the notion that *style* is best expressed as a preference over
positions rather than as a rule about moves — which is why the main term here
lives in the evaluation, not in move ordering.

Ideas rejected: MCTS, and any learned policy. Both would replace Stockfish 19's
search, and neither is affordable on a CPU at the node counts a match uses.

### Cute Chess — how to run a fair match

License: GPL-3.0. Repository: <https://github.com/cutechess/cutechess>. Cute
Chess is the reference match runner for engine testing; its conventions shaped
`scripts/match.py`:

* every opening is played twice, once per colour,
* both engines get identical time or node budgets and identical hash,
* games are played to a real termination instead of an Elo-based adjudication,
* PGN is the output format, so any tool can re-analyse the games.

`scripts/match.py` is a small, dependency-light implementation of those rules
(it uses `python-chess` for rules and PGN writing, GPL-3.0) rather than a
wrapper around Cute Chess, because Cute Chess availability on GitHub runners is
not guaranteed and a reproducible match matters more than a fancy runner.

## What was deliberately not done

* **No engine delegation.** No move is selected by asking another engine, and
  no engine is used at run time. The reference Stockfish 19 build exists only
  inside the CI job that plays the comparison match.
* **No opening book.** Both sides of every match start from the same short
  mainline openings, and the engine itself has no book.
* **No handcrafted evaluation.** The NNUE network is the only positional
  evaluator; the style term is a bounded correction on top of it, and it is
  zero when `TalFactor` is zero.
* **No borrowed weights or tuning data.** The constants in the style layer are
  documented in [STYLE.md](STYLE.md) and are the author's own.
