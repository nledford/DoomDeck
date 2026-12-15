# 0011. Tests run offline, time-limited, and in random order

## Status

Accepted, 2026-12-15.

## Context

AGENTS.md says tests never reach the network and use isolated fixtures. Only one fixture in `tests/test_invariants_behavior.py` enforced the network rule, by patching two `socket` functions. Nothing limited how long a test could run: a hung subprocess test held a CI job until GitHub cancelled it. Tests always ran in file order, so a test that passed only because an earlier test set up shared state went unnoticed.

## Decision

Every pytest run uses three plugins, configured under `[tool.pytest.ini_options]` in `pyproject.toml`:

- pytest-socket with `--disable-socket --allow-unix-socket`. A test that needs a TCP socket marks itself `enable_socket` and says why.
- pytest-timeout with a 60-second limit and the `signal` method, so a hung test fails alone and the session continues.
- pytest-randomly, on in CI and locally. `-p no:randomly` is for reproducing a file-order run, not for everyday use.

`tests/test_check_ratchets.py` fails if the network block or the random order is turned off, or if the timeout is removed or raised above 60 seconds.

## Consequences

- An order-dependent test fails on some seed. The seed is in the pytest header; `--randomly-seed=N` reproduces the order.
- The Hypothesis `ci` profile stays derandomized: it seeds each test from a digest of the test function, so the test order and pytest-randomly's `random.seed()` resets do not change its examples.
- pytest-socket does not reach into subprocesses. Tests that run `install.sh` or the CLI in a subprocess still need their own offline inputs.
- The `signal` timeout needs SIGALRM, which Linux has; a test that blocks signals in C code would not be interrupted.

[CONTRIBUTING.md](../../CONTRIBUTING.md#testing) describes the guards.
