# streeteasy-monitor

Watches StreetEasy for new rentals. Public repo: nothing personal goes in it, including in tests and samples.

- `docs/plans/` is work not built yet; `docs/specs/` is what the code does now. A change in behavior changes its
  spec in the same pull request.
- Every test's docstring starts with the scenario it covers (`"""storage 1.2: ..."""`). `scripts/trace.py` checks
  that each scenario has a test and each test names a scenario.
- `scripts/check` runs everything (`CHECK_FAST=1` skips the tests). Pull requests merge only after CI passes.
- Tests never use the network. Don't run searches against StreetEasy to test a change, and never send a message.
- Be polite to StreetEasy: slow requests, stop when refused, never retry a captcha.
