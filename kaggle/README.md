# NNUE fine-tune on Kaggle

The fine-tune runs as three Kaggle kernels chained by `scripts/kaggle_run.py`:

| kernel | machine | job |
| --- | --- | --- |
| `qun1122/mc-data` | CPU, 4 vCPU | self-play at a fixed node budget, writes `data.binpack` |
| `qun1122/mc-train` | GPU | deserialises the shipped network, trains, writes `candidate.nnue` |
| `qun1122/mc-gate` | CPU, 4 vCPU | 400-game match of candidate against the shipped network |

The source tree reaches the kernels as the private dataset
`qun1122/magic-chess-src`, built from `git archive HEAD`. Kaggle unpacks the
uploaded archive, so the kernels look for the tree by its build files instead of
trusting a fixed path, and copy it to `/tmp` because the input mount is
read-only.

## Why the trainer revision is pinned

A fine-tune is only meaningful if the trainer reads the shipped network exactly
as the engine does. `scripts/nnue_roundtrip.py` checks that directly: it
deserialises `nn-1a298aa575a0.nnue` at a candidate revision, writes it back and
compares the bytes. The revision that round-trips byte for byte is
`ac06a7dd510ef595e057b9eb8a2949496692dd02` with
`Full_Threats+PP_3Wide+HalfKAv2_hm^`, which is what `DEFAULTS` in the driver
uses.

## Running it

```
python scripts/kaggle_run.py upload            # refresh the source dataset
python scripts/kaggle_run.py push --stage data --data-minutes 660 --nodes 2000
python scripts/kaggle_run.py push --stage train --train-minutes 480
python scripts/kaggle_run.py push --stage gate --games 400
```

`scripts/kaggle_overnight.ps1` does the same unattended: it waits for the data
session, pushes the trainer, then the gate, appending every status to
`kaggle/pipeline.log`.

## Quotas and why the gate runs at 15k nodes

Kaggle gives 30 GPU hours a week free and CPU sessions are free, so the data
generation that limits quality here costs nothing. Training on 900-node
self-play scores is noisy, and a network tuned on it can easily be weaker than
the one it started from at the 15k nodes the engine actually plays at, so
`scripts/nnue_gate.py` plays 400 games at 15k nodes with both colours of each
opening and only reports `adopt` above a 52.5% score. A negative result is a
valid outcome and is recorded as such.

## Credentials

`.kaggle/access_token` holds the API token and `.kaggle/username` the account
name; both are gitignored and read by the driver, which passes the token to the
CLI through `KAGGLE_API_TOKEN`.