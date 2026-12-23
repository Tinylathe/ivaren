"""Duet uses the same state and local assets in all three WebView2 windows."""
import re
import shutil
import subprocess

import pytest

from ivaren.ui.server import STATIC


@pytest.mark.parametrize("page", ["index", "arc", "pill"])
def test_duet_assets(page):
    html = (STATIC / f"{page}.html").read_text(encoding="utf-8")
    assert re.search(r'<canvas[^>]+id="loop"[^>]+aria-hidden="true"', html)
    assert 'id="state"' in html
    assets = re.findall(r'(?:href|src)="([^"]+)"', html)
    for shared in ("duet.css", "key.js", "loop.js", "live.js"):
        assert f"/static/{shared}" in assets
    for url in assets:
        assert url.startswith("/static/") and (STATIC / url.removeprefix("/static/")).is_file()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_live_turn_and_confirmation():
    """Drive the actual socket handler with no server, account, audio, or real browser."""
    script = r"""
const assert = require("node:assert/strict");
const elements = {};
const document = {body: {dataset: {}}, querySelectorAll: () => [], getElementById: id => elements[id] ??= {}};
const location = {host: "localhost"};
const window = {ivarenKey: "k"};
let socket, levels;
class WebSocket {
  static OPEN = 1;
  constructor() { socket = this; this.readyState = 1; }
}
const createLoop = () => ({
  setState() {}, start() {}, setLevels(...args) { levels = args; }
});
const fetch = async () => ({ok:true, json:async () => ({
  ts:10, state:"thinking", clock_offset_minutes:-60,
  messages:[{who:"typed", text:"test"}], muted:true, confirm:null
})});
"""
    script += (STATIC / "live.js").read_text(encoding="utf-8")
    script += r"""
(async () => {
  listen(() => {});
  const send = (kind, data) => socket.onmessage({data:JSON.stringify({kind,...data})});
  const restore = socket.onopen();
  send("transcript", {ts:9, text:"test"});
  send("reply_delta", {ts:11, text:"partial"});
  await restore;
  assert.equal(session.messages.length,1);
  assert.equal(session.pending,"partial");
  assert.equal(session.display,"thinking");
  assert.equal(localTime(0),"23:00");
  send("mic_level",{level:.5,voice:.2});
  assert.deepEqual(levels,[.5,.2]);
  send("computer",{action:"Opening a document"});
  assert.equal(session.display,"working");
  send("confirm",{question:"Continue?"});
  send("state",{state:"listening"});
  send("transcript",{text:"yes",typed:true});
  assert.equal(session.display,"confirm");
  send("confirm",{question:"Continue?",answer:false});
  assert.equal(session.display,"working");
  send("reply_done",{text:"Stopped here",interrupted:true});
  assert.equal(session.pending,"");
  assert.equal(session.messages.at(-1).stopped,true);
  assert.equal(session.messages.at(-1).text,"Stopped here");
  assert.equal(session.activity,null);
  send("state",{state:"idle"});
  assert.equal(session.display,"idle");
  send("chat_switched",{});
  assert.deepEqual(session.messages,[]);
})().catch(error => {console.error(error);process.exitCode=1;});
"""
    subprocess.run(["node"], input=script, encoding="utf-8", check=True, timeout=10)

