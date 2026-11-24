# Contributing to Magic Chess

Magic Chess is a derivative of Stockfish 19. Most of the code is upstream
Stockfish, and changes to that code should be sent upstream where they belong:
see [CONTRIBUTING.md in the Stockfish project](https://github.com/official-stockfish/Stockfish/blob/master/CONTRIBUTING.md)
for its guidelines, which this project follows.

The parts unique to Magic Chess are:

* `src/magic/tal.cpp` and `src/magic/tal.h`, the style layer,
* the small hooks that call it from `src/evaluate.cpp` and `src/search.cpp`,
* `tests/`, `scripts/`, `.github/workflows/` and `docs/`.

## Reporting a bug

Include the output of `./magic-chess` followed by

```
uci
bench 16 1 13
```

and say whether `TalFactor` was left at its default. If the bug only appears
with a non-default style setting, say which one.

## Changing the style

The style layer is deliberately a single, bounded evaluation term plus two
small search hooks. If you change it:

1. Keep `TalFactor=0` bit-identical to Stockfish 19. The
   `stockfish-19-identity` CI job enforces that, and it is the property that
   makes every style change measurable.
2. Measure, do not assume. `scripts/match.py` plays a match at a fixed node
   budget, `scripts/style_metrics.py` reports the playing style, and
   `scripts/summarise_tuning.py` compares configurations. A style change that
   is not in a match or a metric is not a change, it is a hope.
3. Fix the docs: `docs/STYLE.md` describes the term and `docs/RESULTS.md`
   holds the measured numbers.

## Tests

```
python3 tests/run_tests.py --engine src/magic-chess --net src/nn-1a298aa575a0.nnue \
    --mates tests/mates.epd --slow
```

Everything here is expected to pass on Linux and on Windows before a change is
merged.

## License

Magic Chess is licensed under the GNU General Public License version 3. By
contributing you agree that your contribution is licensed the same way. See
[Copying.txt](Copying.txt) and [licenses/UPSTREAM.md](licenses/UPSTREAM.md).
