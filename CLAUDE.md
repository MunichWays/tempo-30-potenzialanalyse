# Tempo 30 potential analysis

## Tests

Run all tests from the repository root (needs `pip install -r requirements.txt`):

```
python -m unittest discover -s tests -t .
```

## Human-verified tests

`tests/verified/` holds tests a human has checked, and the helpers they use.

- Never change, delete, skip or add files there unless the user explicitly asks
  for that change. This also applies to shell commands and scripts.
- If a verified test fails, fix the code. If you think the test is wrong, explain
  why and ask.
- Put new tests outside this folder and never mark a test as verified yourself.
- Never set the pull request label `verified-change`; only a human does that.

See `tests/verified/README.md`.
