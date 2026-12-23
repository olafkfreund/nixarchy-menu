#!/usr/bin/env python3
"""The provider translates the default rows the way the stock menu does.

olafkfreund/nixarchy#2270. Runs the real OmarchyMenu provider in quickshell
and changes the language file under it, as Setup > Region > Language does:

  a  no language file             -> English
  b  $XDG_CONFIG_HOME/.../language = de -> the de catalog's labels
  c  the same file = xx (no catalog) -> English
  d  the same file = de again     -> German, with no restart
  e  in German, "opacity"         -> finds Window Opacity by its English label

Expected labels come from the Omarchy tree under test (OMARCHY_PATH), never
from the provider. The user's own rows are laid over every phase: they are
merged after translation, so they are never translated.

PLUGIN_DIR picks the provider (default: this repository). --require names ids
that must be present with a German label different from the English one.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

repo = Path(__file__).resolve().parents[1]
plugin = Path(os.environ.get("PLUGIN_DIR") or repo)
OMARCHY = os.environ["OMARCHY_PATH"]

parser = argparse.ArgumentParser()
parser.add_argument("--require", default=os.environ.get("REQUIRE_IDS", ""))
require = [i for i in parser.parse_args().require.split(",") if i]

USER_ROWS = {"system.shutdown": "My shutdown", "mine": "Mine"}
# The word must be only in the English label, so it is found through searchTerms alone.
SEARCH_ID, SEARCH_QUERY = "appearance.windows.transparency", "opacity"


def strip_jsonc(raw):
    # The same two rules as MenuModel.js stripJsonc.
    raw = re.sub(r"^\s*//[^\n]*(\n|$)", "", raw, flags=re.M)
    return re.sub(r",(\s*[}\]])", r"\1", raw)


menu = json.loads(strip_jsonc(Path(OMARCHY, "default/omarchy/omarchy-menu.jsonc").read_text(encoding="utf-8")))
if isinstance(menu.get("items"), dict):
    menu = menu["items"]
catalog = json.loads(Path(OMARCHY, "default/i18n/de/menu.json").read_text(encoding="utf-8"))

# MenuModel.normalizeItem: a row with no label shows its id; the merge injects root as "Go".
english = {i: (v.get("label") if isinstance(v, dict) else None) or i for i, v in menu.items()}
english["root"] = "Go"
german = {}
for i, label in english.items():
    entry = catalog.get(i)
    german[i] = entry["label"] if isinstance(entry, dict) and entry.get("label") else label
for i in require + [SEARCH_ID]:
    assert i in english, f"{i} is not a default row in {OMARCHY}: is this the tree you meant?"
    assert german[i] != english[i], f"{i} reads {english[i]!r} in both languages, so it proves nothing"
raw_row = menu[SEARCH_ID]
aliases = raw_row.get("aliases") or []
elsewhere = " ".join([SEARCH_ID, german[SEARCH_ID]] + ([aliases] if isinstance(aliases, str) else aliases)).lower()
assert SEARCH_QUERY in english[SEARCH_ID].lower() and SEARCH_QUERY not in elsewhere, \
    f"{SEARCH_QUERY!r} must be in {SEARCH_ID}'s English label and nowhere else the provider searches"
for table in (english, german):
    table.update(USER_ROWS)
expect = {"a": english, "b": german, "c": english, "d": german}

with tempfile.TemporaryDirectory(prefix="nixarchy-menu-translation-", ignore_cleanup_errors=True) as temp:
    work = Path(temp)
    for folder in ["providers", "core"]:
        shutil.copytree(plugin / folder, work / folder)
        for q in [work / folder, *(work / folder).rglob("*")]:
            q.chmod(q.stat().st_mode | 0o200)
    (work / "qs").symlink_to(OMARCHY + "/shell")
    home = work / "home"
    config = home / ".config"
    (config / "omarchy/extensions").mkdir(parents=True)
    (config / "omarchy/extensions/omarchy-menu.jsonc").write_text(
        json.dumps({"system.shutdown": {"label": "My shutdown"},
                    "mine": {"label": "Mine", "action": "never-run"}}), encoding="utf-8")
    # Not $HOME/.config: only a provider that reads XDG_CONFIG_HOME finds it.
    xdg_config = work / "xdg-config"
    (xdg_config / "omarchy").mkdir(parents=True)
    language = xdg_config / "omarchy/language"

    (work / "shell.qml").write_text("""import QtQuick
import Quickshell
import "providers"
ShellRoot {
  OmarchyMenu { id: menu }
  property var expect: %s
  property var order: ["a", "b", "c", "d"]
  property int phase: 0
  property double since: Date.now()
  function mismatches(want) {
    var out = []
    for (var id in want) {
      var row = menu.items[id]
      var got = row ? row.label : "<missing>"
      if (got !== want[id]) out.push(id + ": " + JSON.stringify(got) + " != " + JSON.stringify(want[id]))
    }
    for (var have in menu.items)
      if (!(have in want)) out.push(have + ": unexpected row")
    return out
  }
  function search() {
    var all = {}
    for (var id in menu.items) all[id] = true
    menu.whenResults = all
    menu.visibleCache = ({})
    menu.pathCache = ({})
    var rows = menu.query({scope: "", sub: "", query: "%s", rawQuery: "%s",
                           settings: {confirmDestructive: true}, pending: function() {}})
    if (rows.some(function(r) { return r.id === "%s" })) console.log("PASS e")
    else console.log("FAIL e " + JSON.stringify(rows.map(function(r) { return r.id }).slice(0, 8)))
    Qt.quit()
  }
  Timer { interval: 100; running: true; repeat: true; onTriggered: {
    var name = order[phase]
    if (name === undefined) return
    var bad = menu.rowsLoaded ? mismatches(expect[name]) : ["rows not loaded"]
    if (bad.length === 0) {
      console.log("PASS " + name)
      phase += 1
      since = Date.now()
      if (name === "d") search()
      else console.log("READY " + name)
    } else if (Date.now() - since > 10000) {
      console.log("FAIL " + name + " " + bad.slice(0, 5).join(" | "))
      Qt.quit()
    }
  } }
}
""" % (json.dumps(expect), SEARCH_QUERY, SEARCH_QUERY, SEARCH_ID), encoding="utf-8")

    # A fresh environment, so the caller's own language file and config are never read.
    env = {k: os.environ[k] for k in ("PATH", "QML2_IMPORT_PATH", "QT_PLUGIN_PATH") if k in os.environ}
    for name, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"),
                      ("XDG_STATE_HOME", ".local/state"), ("XDG_CACHE_HOME", ".cache")):
        (home / sub).mkdir(parents=True, exist_ok=True)
        env[name] = str(home / sub)
    env["XDG_CONFIG_HOME"] = str(xdg_config)
    runtime = work / "runtime"
    runtime.mkdir(mode=0o700)
    env.update(HOME=str(home), XDG_RUNTIME_DIR=str(runtime), OMARCHY_PATH=OMARCHY, LC_ALL="C.UTF-8",
               QT_QPA_PLATFORM="offscreen", QT_QPA_PLATFORMTHEME="generic", QT_QUICK_BACKEND="software",
               QML_IMPORT_PATH=str(work))

    # Written as omarchy-language writes it: `echo "$code" >"$language_file"`.
    next_language = {"a": "de", "b": "xx", "c": "de"}
    proc = subprocess.Popen(["quickshell", "-p", str(work / "shell.qml")], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    killed = threading.Event()
    watchdog = threading.Timer(120, lambda: (killed.set(), proc.kill()))
    watchdog.start()
    assert proc.stdout is not None
    lines = []
    for line in proc.stdout:
        lines.append(line)
        ready = re.search(r"\bREADY ([a-d])\b", line)
        if ready and ready.group(1) in next_language:
            language.write_text(next_language[ready.group(1)] + "\n", encoding="utf-8")
    status = proc.wait()
    watchdog.cancel()
    output = "".join(lines)

failures = [line for line in output.splitlines() if re.search(r"\bFAIL [a-e]\b", line)]
missing = [p for p in "abcde" if not re.search(rf"\bPASS {p}\b", output)]
if killed.is_set():
    failures.append("quickshell was killed after 120 s")
elif status != 0:
    failures.append(f"quickshell exited {status}")
if failures or missing:
    print(output[-4000:])
    raise SystemExit(f"translation check failed: {failures or 'no PASS for ' + ', '.join(missing)}")
print(f"PASS translation: {len(english)} rows in English and German, live language changes, English search terms")
