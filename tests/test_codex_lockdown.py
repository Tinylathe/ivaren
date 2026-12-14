"""The installed Codex CLI, with Jarvis's settings, against a local fake model server: which tools does the model get,
and is Codex's own way of changing files really dead? Run this after changing the pinned version. No account needed."""
import json

import pytest
from aiohttp import web

from jarvis.codex.server import CONFIG, CodexServer

pytest.importorskip("codex_cli_bin")
ALLOWED = {"exec", "wait", "apply_patch", "hello", "list_mcp_resource_templates", "list_mcp_resources",
           "read_mcp_resource", "clock__curr_time", "request_user_input_async", "send_message_to_user_async"}


def tool_names(body: dict) -> set[str]:
    names = set()
    stack = [body.get("tools") or [], *[i.get("tools") or [] for i in body["input"] if i["type"] == "additional_tools"]]
    while stack:
        for t in stack.pop():
            if "tools" in t:
                stack.append(t["tools"])
            else:
                names.add(t.get("name") or t["type"])
                names.update(line.split("`")[1] for line in t.get("description", "").splitlines()
                             if line.startswith("### `"))
    return names


async def test_only_jarvis_tools_can_touch_the_pc(tmp_path):
    bodies, target = [], tmp_path / "written.txt"
    patch = f"*** Begin Patch\\n*** Add File: {target.as_posix()}\\n+x\\n*** End Patch"
    script = (f'try {{ await tools.apply_patch("{patch}"); text("WROTE"); }} catch (e) {{ text("REFUSED " + e); }} '
              'text(await tools.hello({}));')

    async def responses(request):
        raw = await request.read()
        bodies.append(json.loads(raw))
        item = {"type": "custom_tool_call", "id": "f", "call_id": "c", "name": "exec", "input": script} \
            if len(bodies) == 1 else {"type": "message", "id": "m", "role": "assistant",
                                      "content": [{"type": "output_text", "text": "done"}]}
        events = [{"type": "response.created", "response": {"id": "r"}}, {"type": "response.output_item.done", "item": item},
                  {"type": "response.completed", "response": {"id": "r", "usage": {
                      "input_tokens": 1, "input_tokens_details": None, "output_tokens": 1,
                      "output_tokens_details": None, "total_tokens": 2}}}]
        return web.Response(content_type="text/event-stream", text="".join(
            f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events))
    app = web.Application(client_max_size=2 ** 26)
    app.router.add_post("/v1/responses", responses)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    config = (f'model = "gpt-6.2-sol"\nmodel_provider = "fake"\n{CONFIG}\n[model_providers.fake]\nname = "fake"\n'
              f'base_url = "http://127.0.0.1:{port}/v1"\nwire_api = "responses"\n')
    server = CodexServer(home=tmp_path / "home", config=config)
    calls = []

    async def on_tool_call(params):
        calls.append(params["tool"])
        return {"contentItems": [{"type": "inputText", "text": "hi"}], "success": True}
    server.on_tool_call = on_tool_call
    import asyncio
    done = asyncio.Event()
    server.listen(lambda m, p: done.set() if m == "turn/completed" else None)
    try:
        t = await server.request("thread/start", {
            "environments": [], "approvalPolicy": "never", "sandbox": "read-only", "baseInstructions": "Be brief.",
            "dynamicTools": [{"type": "function", "name": "hello", "description": "d",
                              "inputSchema": {"type": "object", "properties": {}}}]})
        server.open_turn(t["thread"]["id"])
        await server.request("turn/start", {"threadId": t["thread"]["id"], "environments": [],
                                            "input": [{"type": "text", "text": "hey", "text_elements": []}]})
        await asyncio.wait_for(done.wait(), 60)
    finally:
        await server.close()
        await runner.cleanup()
    assert "hello" in tool_names(bodies[0]) and tool_names(bodies[0]) <= ALLOWED
    output = json.dumps([i for i in bodies[-1]["input"] if i["type"] == "custom_tool_call_output"])
    assert "REFUSED" in output and "WROTE" not in output and not target.exists()
    assert calls == ["hello"]
