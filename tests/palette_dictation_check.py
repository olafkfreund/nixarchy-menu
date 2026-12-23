#!/usr/bin/env python3
"""Exercise the palette's actual dictation routing with fake audio and clipboard."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
OMARCHY = os.environ.get("OMARCHY_PATH", "/usr/share/omarchy")
# The hotkey's second tap reaches the palette as the shell's hide(): it calls
# close() and then drops the plugin from its open set, and the panel Loader
# unloads any plugin outside that set unless its manifest is keepLoaded. Without
# the flag the tap starts dictation and the window is destroyed a tick later.
manifest = json.loads((root/'manifest.json').read_text())
assert manifest.get('keepLoaded') is True, 'manifest.json must set "keepLoaded": true; tap-to-dictate depends on it'
with tempfile.TemporaryDirectory(prefix='nixarchy-menu-palette-', ignore_cleanup_errors=True) as temp:
    work = Path(temp)
    project = work/'project'
    shutil.copytree(root, project, ignore=shutil.ignore_patterns('.git', '.claude', '.agents', '.codex', 'tests', '__pycache__'))
    # The source may be a read-only store path; make the copy writable.
    for q in [project, *(project).rglob("*")]: q.chmod(q.stat().st_mode | 0o200)
    for name, target in [('qs', OMARCHY + '/shell'), ('Commons', OMARCHY + '/shell/Commons'), ('Ui', OMARCHY + '/shell/Ui')]:
        (work/name).symlink_to(target)
    p=project/'NixarchyMenu.qml'
    s=p.read_text().replace('  id: root\n', '''  id: root
  property alias testVoice: root.voice
  property alias testSearch: search
  property alias testTransfer: clipboardTransfer
  property alias testCard: card
  property alias testPanel: panel
''',1).replace('  PanelWindow {','  Window {\n    transientParent: null\n    width: 1000; height: 800')
    s=s.replace('    anchors { top: true; bottom: true; left: true; right: true }\n','')
    s='\n'.join(line for line in s.splitlines() if 'exclusionMode:' not in line and 'WlrLayershell.' not in line)
    p.write_text(s)
    (project/'voice/VoiceSession.qml').write_text('''import QtQuick
Item {
  property var host: null
  property bool detected: true
  property string version: "test"
  property string command: "fake"
  property string daemonState: "idle"
  property string phase: "idle"
  readonly property bool active: phase !== "idle"
  property string liveText: ""
  property var history: []
  property real level: 0
  signal partial(string text)
  signal transcribed(string text)
  signal nothingHeard()
  signal failed(string message)
  function refresh() {}
  function start() { phase = "listening"; return true }
  function stop() { phase = "transcribing" }
  function cancel() { phase = "idle" }
}
''')
    # The back-navigation checks need a provider view: Translate's, which ships off.
    (work/'.config/omarchy').mkdir(parents=True)
    (work/'.config/omarchy/nixarchy-menu.json').write_text(json.dumps({"version": 1, "providers": {"translate": {"enabled": True}}}))
    helper=work/'copy.py'
    helper.write_text('import pathlib,sys\np=pathlib.Path(__file__).parent\n(p/sys.argv[1]).write_text(sys.stdin.read() if sys.argv[1]=="clipboard" else "pasted")\n')
    cfg=work/'shell.qml'
    cfg.write_text('''import QtQuick
import QtTest
import Quickshell
import "project"
ShellRoot {
  id: test
  property int stage: 0
  property string text: "Open the document, please.\\nKeep  two spaces! 🐈"
  // On failure stop every stage timer, then quit outside any nested event loop.
  function check(ok, message) { if (!ok) { console.log("FAIL", message); test.stage = -1; Qt.callLater(Qt.quit); throw Error(message) } }
  NixarchyMenu { id: palette; omarchyPath: "''' + OMARCHY + '''" }
  TestCase { id: keys; name: "KeyDriver"; when: false }
  Timer { interval: 250; running: true; onTriggered: {
    palette.testTransfer.copyCommand = ["python3", %s, "clipboard"]
    palette.testTransfer.pasteCommand = ["python3", %s, "paste"]
    palette.open('{}')
    palette.dismiss('{}')
    test.check(!palette.opened && palette.testVoice.phase === "idle", "dismiss() closes without starting dictation")
    palette.open('{}')
    palette.close()
    test.check(palette.opened && palette.testVoice.phase === "listening", "close() as the second tap still starts dictation")
    palette.cancel()
    test.check(!palette.opened && palette.testVoice.phase === "idle", "cancel() stops the tap's recording")
    palette.open('{}')
    palette.perform({type:"dictate"}, {title:"Dictate to Clipboard"})
    test.check(palette.dictationMode && palette.testVoice.phase === "listening", "extension starts recording")
    palette.testVoice.partial(test.text)
    test.check(palette.testSearch.text === test.text, "live prose preserved")
    palette.testPanel.requestActivate()
    palette.testSearch.forceActiveFocus()
    test.stage = 10
  } }
  Timer { interval: 80; running: true; repeat: true; onTriggered: {
    // Activation is asynchronous; a key sent before the field has focus is lost.
    if (test.stage !== 10 || !palette.testSearch.activeFocus) return
    // keyClick runs a nested event loop in which this repeating timer can fire
    // again; leave the stage first so a re-entrant tick finds nothing to do.
    test.stage = 11
    keys.keyClick(Qt.Key_Return, Qt.ControlModifier)
    test.check(palette.dictationPending === "paste" && palette.opened, "Ctrl+Enter waits for final: " + JSON.stringify({pending: palette.dictationPending, opened: palette.opened, phase: palette.testVoice.phase, mode: palette.dictationMode, focus: palette.testSearch.activeFocus}))
    palette.testVoice.phase = "idle"
    palette.testVoice.transcribed(test.text + " Final correction.")
    test.stage = 1
  } }
  Timer { interval: 25; running: true; repeat: true; onTriggered: {
    if (test.stage === 1 && !palette.testTransfer.busy) {
      test.stage = 11   // re-entrancy guard, as above: this block calls keyClick
      test.check(!palette.opened, "copy closes palette")
      // Enter followed by Escape must discard the pending copy.
      palette.open('{}'); palette.perform({type:"dictate"}, {title:"Dictate"})
      palette.testVoice.partial("discard me")
      keys.keyClick(Qt.Key_Return)
      test.check(palette.dictationPending === "copy", "Enter queues copy")
      keys.keyClick(Qt.Key_Escape)
      palette.testVoice.transcribed("must never overwrite clipboard")
      test.check(!palette.testTransfer.busy && !palette.dictationPending, "Escape cancels pending copy")
      // A final transcript on hotkey release stays open for review.
      palette.open('{}'); palette.perform({type:"dictate"}, {title:"Dictate"})
      palette.testVoice.phase = "idle"
      palette.testVoice.transcribed(test.text)
      test.check(palette.opened && !palette.testTransfer.busy && palette.testSearch.text === test.text, "stop alone preserves review")
      palette.runQuery()
      test.check(palette.current.preview === test.text, "dictation preview contains prose")
      // Normal voice search exposes the same raw prose as a fallback.
      palette.open('{}'); palette.voiceBegin("tap")
      palette.testVoice.partial(test.text)
      palette.testVoice.phase = "idle"
      palette.testVoice.transcribed(test.text)
      palette.runQuery()
      var found = -1
      for (var i = 0; i < palette.rows.length; i++) if (palette.rows[i].id === "copy-query") found = i
      test.check(found >= 0, "copy fallback exists after normal dictation")
      test.check(palette.rows[found].action.text === test.text, "fallback keeps original unnormalized speech")
      palette.selected = found; palette.selectionTouched = true
      palette.activate(true)
      test.stage = 2
    } else if (test.stage === 2 && !palette.testTransfer.busy && palette.registry.services["translate"] && palette.registry.services["translate"].instance) {
      test.check(!palette.opened, "fallback copies and closes normal palette")
      palette.open('{"query":"typed replacement"}')
      palette.runQuery()
      var copies = palette.rows.filter(function(row) { return row.id === "copy-query" })
      test.check(copies.length === 1 && copies[0].action.text === "typed replacement", "new query forgets prior speech")
      var selected = palette.selected
      palette.voiceRawText = "Original spoken request, please."
      palette.showProviderView("translate")
      palette.voiceRawText = "" // A follow-up voice session clears the host transcript.
      test.check(palette.providerViewActive, "provider view opens inside palette")
      test.check(palette.goBack(), "host handles back from provider view")
      test.check(palette.opened && !palette.providerViewActive && palette.testSearch.text === "typed replacement" && palette.selected === selected, "back restores results and selection without closing")
      test.check(palette.voiceRawText === "Original spoken request, please.", "back restores original query prose after voice follow-ups")
      palette.open('{"scope":"translate","title":"Translate"}')
      palette.showProviderView("translate");palette.goBack()
      test.check(palette.opened && palette.scope === "translate", "back keeps the parent provider scope")
      console.log("PASS: dictation keys, final correction, cancellation, raw prose, model bypass")
      Qt.quit(); test.stage = 3
    }
  } }
  Timer { interval: 20000; running: true; onTriggered: { console.log("FAIL timeout", test.stage); Qt.quit() } }
}
''' % (json.dumps(str(helper)),json.dumps(str(helper))))
    env=os.environ.copy(); env.pop('DISPLAY',None)
    env.update(HOME=str(work), XDG_RUNTIME_DIR=str(work), QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME='generic', QT_QUICK_BACKEND='software', QML_IMPORT_PATH=str(work))
    result=subprocess.run(['quickshell','-p',str(cfg)],env=env,capture_output=True,text=True,timeout=120)
    output=result.stdout+result.stderr
    assert 'PASS: dictation keys' in output and 'FAIL' not in output, output
    assert (work/'clipboard').read_text() == 'Open the document, please.\nKeep  two spaces! 🐈'
    assert (work/'paste').read_text() == 'pasted'
    print('PASS: palette dictation keys, final correction, cancellation, raw prose, model bypass')
