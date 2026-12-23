---
status: approved
issue: 34
tiers:
  1: "light — a few lines in two files, with an existing check"
files:
  - plan/2026-12-23-34-language-change-missed.md
  - providers/OmarchyMenu.qml
  - tests/translation_check.py
dependencies: []
---

# Plan: a language change always reaches the menu

## Why

`omarchy-language` empties the language file and then writes it. A change that lands while the empty
file is being read is missed, and the menu stays in English.

## Proposed outcome

- **O1.** The menu follows every language change.
- **O2.** `translation_check.py` does not fail on its own cleanup.

## Design

Read the language file once more, 250 ms after a change. The test's temporary folder ignores a file
quickshell writes late. Rejected: a longer wait in the test, which would hide O1.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 the menu follows every language change | repeated runs of `translation_check.py`, before and after | pre-merge |
| O2 the test does not fail on its own cleanup | the same runs | pre-merge |

## Steps

1. `providers/OmarchyMenu.qml` and `tests/translation_check.py`, as in the issue's patch → verify by O1, O2 and `nix flake check`
   Deps: none
   Traps: none
   Skills: none

## Rollback

Revert the commit.

## Deviations

- Step 1: O2's cleanup error also hit `palette_route_check.py`, in this pull request's own CI, so all
  22 tests that start quickshell get the same setting. `palette_commands_check.py` read the rows
  within the 25 ms typing pause after `/tr`; it now waits for the `/` list to go.

## Evidence

- 1: ac6433c
- 1: `nix build .#checks.x86_64-linux.quickshell` → rc 0
- 1 red: `translation_check.py`, 820 runs before the change → 18 failures
- O1: `translation_check.py` → before: 2 of 820 runs missed the change; after: 0 of 2000. With a 0 to 4 ms gap between emptying and writing the file: 3 of 240 before, 0 of 240 after
- O2: the same runs → 16 cleanup errors before, 0 after
- O2: `nix build` of the whole quickshell check, 8 separate builds, 4 at a time → 8 of 8 passed; before, 2 of 6 failed locally and 1 of 1 in CI

## Review triage

- codex-diff r1: 0 findings
