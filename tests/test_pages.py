"""The three WebView2 windows share the same state, sign and local files."""
import re
import shutil
import subprocess

import pytest

from ivaren.ui.server import STATIC


@pytest.mark.parametrize("page", ["index", "display", "pill"])
def test_shared_assets(page):
    html = (STATIC / f"{page}.html").read_text(encoding="utf-8")
    assert re.search(r'<canvas[^>]+id="loop"[^>]+aria-hidden="true"', html)
    assert 'id="state"' in html
    assets = re.findall(r'(?:href|src)="([^"#]+)"', html)
    for shared in ("base.css", "key.js", "spindle.js", "live.js"):
        assert f"/static/{shared}" in assets
    for url in assets:
        assert url.startswith("/static/") and (STATIC / url.removeprefix("/static/")).is_file()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_live_turn_and_confirmation():
    """Drive the actual socket handler with no server, account, audio, or real browser."""
    script = r"""
const assert = require("node:assert/strict");
const elements = {};
const document = {
  body: {dataset: {}}, hidden: false, addEventListener() {}, querySelector() {},
  querySelectorAll: selector => selector === "canvas.spindle" ? [{}] : [],
  getElementById: id => elements[id] ??= {},
};
const location = {host: "localhost"};
const window = {ivarenKey: "k"};
let socket, levels, opened = 0;
class WebSocket {
  static OPEN = 1;
  constructor() { socket = this; this.readyState = 1; opened++; }
  close() { this.readyState = 3; this.onclose?.(); }
}
const createSpindle = () => ({
  setState() {}, run() {}, setLevels(...args) { levels = args; }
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
  send("ui",{action:"mute"});
  assert.equal(session.display,"muted");
  send("ui",{action:"unmute"});
  assert.equal(session.display,"idle");
  send("mic",{mic:{ok:false,problem:"gone"}});
  assert.equal(session.display,"nomic");
  send("mic",{mic:{ok:true}});
  send("state",{state:"listening"});
  send("heard",{});
  assert.equal(session.display,"heard");
  send("transcript",{text:"next"});
  assert.equal(session.display,"listening");
  // Hidden: no connection. Shown again: one new connection, and everything is read again.
  window.ivarenShown(false);
  assert.equal(socket.readyState,3);
  assert.notEqual(session.display,"offline");
  assert.equal(opened,1);
  window.ivarenShown(true);
  assert.equal(opened,2);
  await socket.onopen();
  assert.equal(session.display,"thinking");
  send("chat_switched",{});
  assert.deepEqual(session.messages,[]);
})().catch(error => {console.error(error);process.exitCode=1;});
"""
    subprocess.run(["node"], input=script, encoding="utf-8", check=True, timeout=10)



# A very small page for app.js: elements keep their children and text, nothing is laid out or drawn.
APP_PAGE = r"""
const assert = require("node:assert/strict");
class Text { constructor(data) { this.data = data; } appendData(more) { this.data += more; } }
class El {
  constructor() { this.kids = []; this.dataset = {}; this.style = {}; this.hidden = false; this.value = ""; this.classList = {add() {}}; }
  get firstChild() { return this.kids[0]; }
  get lastChild() { return this.kids.at(-1); }
  get children() { return this.kids.filter((k) => k instanceof El); }
  get firstElementChild() { if (!this.children[0]) this.append(new El()); return this.children[0]; }
  get lastElementChild() { return this.children.at(-1) || this.firstElementChild; }
  get textContent() { return this.kids.map((k) => (k instanceof Text ? k.data : k.textContent)).join(""); }
  set textContent(text) { this.kids = text ? [new Text(text)] : []; }
  append(...items) { for (const item of items) this.insertBefore(typeof item === "string" ? new Text(item) : item); }
  insertBefore(item, next) {
    item.parent?.kids.splice(item.parent.kids.indexOf(item), 1);
    item.parent = this;
    this.kids.splice(next ? this.kids.indexOf(next) : this.kids.length, 0, item);
  }
  remove() { this.parent?.kids.splice(this.parent.kids.indexOf(this), 1); this.parent = null; }
  replaceWith(item) { this.parent.insertBefore(item, this); this.remove(); }
  replaceChildren(...items) { this.kids = []; this.append(...items); }
  setAttribute() {} hasAttribute() { return false; } toggleAttribute() {} addEventListener() {} focus() {}
  matches() { return false; }
}
const elements = {};
const document = {
  body: new El(), hidden: false, activeElement: new El(), fonts: {ready: Promise.resolve()},
  getElementById: (id) => (elements[id] ??= new El()), createElement: () => new El(), createElementNS: () => new El(),
  addEventListener() {}, querySelector() {}, querySelectorAll: () => [],
};
document.getElementById("chat-input").form = new El();
const location = {host: "localhost"}, window = {ivarenKey: "k"};
class ResizeObserver { observe() {} }
let frames = [];
const requestAnimationFrame = (draw) => frames.push(draw);
const updateDetails = () => {}, renderDetails = () => {}, openDetails = () => {}, closeDetails = () => {};
const createSpindle = () => ({setState() {}, run() {}, setLevels() {}});
let socket;
class WebSocket {
  static OPEN = 1;
  constructor() { socket = this; this.readyState = 1; }
  close() { this.readyState = 3; this.onclose?.(); }
}
let snapshot = {ts: 1, state: "idle", messages: []};
const fetch = async () => ({ok: true, json: async () => snapshot});
"""


def run_app_page(steps):
    """live.js and app.js together in node, with `steps` run after the page is connected."""
    script = APP_PAGE + "".join((STATIC / name).read_text(encoding="utf-8") for name in ("live.js", "app.js"))
    script += r"""
const event = (kind, data) => { socket.onmessage({data: JSON.stringify({kind, ...data})}); frames.splice(0).forEach((draw) => draw()); };
const shown = () => $("messages").children.map((row) => row.lastChild.textContent);
(async () => {
  await socket.onopen();
""" + steps + r"""
})().catch(error => {console.error(error);process.exitCode=1;});
"""
    subprocess.run(["node"], input=script, encoding="utf-8", check=True, timeout=10)


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_retry_is_offered_only_for_the_request_that_failed():
    run_app_page(r"""
  event("transcript", {ts: 2, text: "add milk"});
  event("reply_done", {ts: 3, text: "Done."});
  event("error", {ts: 4, message: "no text for the follow-up"});
  assert.equal($("retry").hidden, true);  // "add milk" was answered: sending it again would do it twice
  event("transcript", {ts: 5, text: "what time is it"});
  event("reply_delta", {ts: 6, text: "It is"});
  event("error", {ts: 7, message: "lost the connection"});
  assert.equal($("retry").hidden, false);
  $("retry").onclick();
  assert.deepEqual(shown(), ["add milk", "Done.", "what time is it", "what time is it"]);
""")


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_half_written_reply_does_not_end_up_in_an_older_one_after_the_window_was_hidden():
    run_app_page(r"""
  event("transcript", {ts: 2, text: "show me code"});
  event("reply_delta", {ts: 3, text: "Here:\n```\nprint(1)\n```\nDone"});
  window.ivarenShown(false);
  snapshot = {ts: 9, state: "idle", messages: [
    {who: "typed", text: "hi", ts: 4}, {who: "ivaren", text: "Hello.", ts: 5},
    {who: "typed", text: "show me code", ts: 6}, {who: "ivaren", text: "Another day.", ts: 7}]};
  window.ivarenShown(true);
  await socket.onopen();
  assert.deepEqual(shown(), ["hi", "Hello.", "show me code", "Another day."]);
""")
