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

None yet.

## Evidence

## Review triage
