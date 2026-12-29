# Human-verified tests

A test in this folder was read and confirmed by a human. It is the reference
for what the pipeline has to do: if it fails, the code is wrong, not the test.

`support/` holds the scenario helpers and API mocks. They are protected as
well, because changing them changes what the tests check. Tests outside this
folder may use them.

## What is verified so far

| Part | Status |
|---|---|
| `test_*.py` | rule and test code verified, see the note in each file |
| Counter-checks | done 2026-12-29, see below |
| `support/pipeline_scenario.py`, When and Then | verified: Marius, 2026-12-28 |
| `support/pipeline_scenario.py`, Given | skimmed, **not checked in detail**: Marius, 2026-12-28 |
| `support/overpass_mock.py`, `support/unfallatlas_mock.py`, `support/geotiff_mock.py` | **not verified yet**, only protected against unnoticed changes |

Until all of `support/` is verified, the tests are only as reliable as the helpers
they use.

### Counter-checks

18 typical errors were built into copies of the code, one at a time (4 for
noise, 14 for the rest):

- 14 were found by the verified tests.
- 2 were found only by unit tests: gaps of any length, zebra crossings on
  tempo-30 streets.
- 2 were found by no test: a gap with tempo 30 at only one end, zebra crossings
  up to 50 m away.

`tests/EndToEndTests/test_gap_and_zebra_limits.py` now finds the last two and
the zebra crossings on tempo-30 streets. It is not verified yet.

For the noise potential of München and the noise at facades, 5 and 3 more errors
were built in. The verified tests found all of them.

### Known gaps

Two verified tests are expected failures, because the code does not do what they
ask for yet: corner houses can be assigned to the wrong street, see
`test_facade_noise.py`. When this is fixed, the tests report an unexpected
success and a human removes the marker.

## Rules

- Coding agents do not change, delete, skip or add anything here on their own.
  If a verified test fails, they fix the code or ask.
- New or generated tests start outside this folder and count as unverified.
- Helpers only needed by unverified tests are added outside, e.g. in a subclass
  of `PipelineEndToEndTestCase`.

## Verifying a test

1. **Rule:** is the expected result right? It must follow from a rule, not from
   what the program currently prints.
2. **Code:** does the test build exactly this situation and check this result?
3. **Counter-check:** does the test fail when the rule is removed from the code?

Then move the test here and note name and date at the top of the file:

```python
"""
Noise potential, end to end.

Verified: <name>, <YYYY-MM-DD>
"""
```

The note applies to every test in the file. If the counter-check is not done
yet, the note says so. New end-to-end tests start in `tests/EndToEndTests/`.

## Protection

- `CLAUDE.md` states the rules for coding agents.
- `.claude/settings.json` makes Claude Code ask before it edits files here. This
  does not reliably cover changes made by shell scripts.
- The workflow `verified-tests.yml` fails for pull requests that touch protected
  files until a human sets the label `verified-change`. Pushing new commits
  removes the label, so the final state has to be confirmed.
