# Limitations and honest caveats

This file records what Magic Chess does **not** do, and where the evidence is
thinner than it looks. It exists because an engine project that only lists
successes is not trustworthy.

## Strength

* Magic Chess is built on Stockfish 19. It is not expected to be stronger, and
  the current measurement cannot tell the two apart: 51.0% over 104 games
  (+6.7 Elo) with a 95% interval of -60.7 to +74.6. Two successive builds of
  this engine differed by 4.8 points of score (33 Elo) on the same 104 games,
  which is a reminder of how much of a 104-game result is noise.
* All Elo numbers come from matches at a **fixed node budget** on shared CI
  runners. They measure strength per node, not per second, and they are not
  directly comparable with CCRL, SPCC or any time-controlled list.
* The confidence intervals are approximate (normal approximation on the score
  percentage) and ignore the correlation between the two games of a round.
  An interval that includes zero means "not resolved at this sample size".
* No match against engines other than Stockfish 19 and itself has been run.
  Statements like "strong against humans" would be unsupported and are not
  made.

## Style

* The style term is a heuristic with hand-chosen constants
  ([STYLE.md](STYLE.md)). It was not tuned by an automated search, so it is
  probably not optimal; it is documented and optional so that anyone can
  re-tune it.
* Aggressiveness is measured by the descriptive statistics in
  `scripts/style_metrics.py` (checks, king-zone attacks, pawn storms, material
  deficits, wins from deficits). These are not the industry-standard EAS
  metric: Stefan Pohl's Engine Aggressiveness Statistics tool also scores
  sacrifice rate, short wins and unnecessary draws, and it is not available in
  CI. The numbers here should be read as "is it really playing this style",
  not as an EAS rating.
* The style layer does not use a learned model, an opening book or any
  opponent-specific logic. It cannot adapt to a particular opponent.

## Performance

* The style term costs node throughput (the exact figure is in the benchmark
  results). It is a per-evaluation constant cost, not a search-wide one.
* No profile-guided build is used for the CI test or match binaries; the
  release workflow does use PGO, so the released binaries are faster than the
  ones the matches measure.
* Benchmarks run on `ubuntu-latest` virtual machines, which are shared and
  noisy. Absolute node rates are indicative; ratios between two configurations
  measured in the same job are reliable.

## Portability

* Released binaries target x86-64: AVX2 and SSE4.1+POPCNT. There is no ARM
  release artifact, although the tree builds for `armv8` and `apple-silicon`.
* Windows binaries are cross-compiled with MinGW and tested natively on a
  Windows runner, but not on Windows 10 or on non-x86 Windows.
* Tablebase support is Stockfish's and is untested here: no CI job ships
  Syzygy files, so `SyzygyPath` is exercised only by the upstream code.

## Testing

* Tests drive the engine through UCI. Internal invariants (make/unmake) are
  covered indirectly by perft, not by a dedicated unit-test harness.
* The regression suite pins best moves and scores at a fixed depth. It detects
  unintended changes; it does not prove the pinned values are good moves.
* The sixth perft position is not a published position; its counts come from
  an independent implementation (python-chess), which is an oracle, not a
  proof. Five published positions are also checked against their published
  counts.

## Provenance

* The network is fetched at build time rather than committed, so a build is
  only as trustworthy as the two mirrors and the pinned SHA-256. The hash is
  verified on every build, which pins the content.
* The upstream commit is pinned and re-checked in CI, but the local
  `src/` directory is a copy, not a git submodule: the diff against upstream is
  documented in [../licenses/UPSTREAM.md](../licenses/UPSTREAM.md) rather than
  enforced mechanically. The `stockfish-19-identity` job is what keeps the copy
  honest in practice, because it compares search output against a fresh build
  of the pinned upstream commit.

## Identity with Stockfish 19

* "Identical" in this project means one precise, checkable thing: with
  `TalFactor=0` the engine returns the same bench node count as a from-source
  build of upstream `sf_19` (2,497,913 for `bench 16 1 13`), checked on every
  CI run.
* Play agrees with the bench. A 104-game control match at 15000 nodes between
  Magic Chess with `TalFactor=0` and the upstream binary was not drawn
  (18/68/18), but every one of those 18 pairs was won by the *same colour*, and
  the two engines scored the same as White (55.8%) and as Black (44.2%). That is
  the signature of two identical engines on a White-biased opening set, not of
  two engines that differ.
* The opening set itself is therefore part of the measurement (see below), and
  a 50% match is not a match without decisive games.

## The opening set is White-biased

* In the equal-strength control above, White won 24 games and lost 12, so the
  52 positions hand the first player roughly 12 games of score before either
  engine does anything. All 18 decisive pairs were won by the same colour,
  which means a decisive result in this suite is mostly a property of the
  position, not of the engine.
* Every score in [RESULTS.md](RESULTS.md) is therefore reported per colour as
  well as overall, and differences are read from the per-colour numbers.
