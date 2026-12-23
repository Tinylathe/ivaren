"""A stand-in for `codex app-server`: just enough of its JSON-RPC protocol for the tests.

State lives in files in CODEX_HOME: "signed_in" (the plan) and "calls.jsonl" (what Ivaren asked).
"""
import json
import os
import sys
from pathlib import Path

HOME = Path(os.environ["CODEX_HOME"])
MODELS = [{"model": "big", "isDefault": True, "hidden": False,
           "supportedReasoningEfforts": [{"reasoningEffort": e} for e in ("low", "medium", "high")]},
          {"model": "small", "isDefault": False, "hidden": False,
           "supportedReasoningEfforts": [{"reasoningEffort": "low"}]}]
LIMITS = {"primary": {"usedPercent": 12, "windowDurationMins": 43200, "resetsAt": 4000000000}, "secondary": None}


def send(**m):
    sys.stdout.write(json.dumps(m) + "\n")
    sys.stdout.flush()


def note(method, **params):
    send(method=method, params=params)


def finish(thread, turn, status="completed", error=None):
    note("turn/completed", threadId=thread, turn={"id": turn, "status": status, "error": error})


def say(thread, turn, item, *parts):
    for p in parts:
        note("item/agentMessage/delta", threadId=thread, turnId=turn, itemId=item, delta=p)


def main():
    signed, n, waiting = HOME / "signed_in", 0, {}
    for line in sys.stdin:
        m = json.loads(line)
        with (HOME / "calls.jsonl").open("a") as f:
            f.write(json.dumps({**m, "env": sorted(k for k in os.environ if "KEY" in k.upper() or "TOKEN" in k.upper())}) + "\n")
        method, p, i = m.get("method"), m.get("params") or {}, m.get("id")
        if method is None:  # the answer to our tool call
            thread, turn = waiting.pop(i)
            say(thread, turn, "b", json.dumps(m.get("result") or m.get("error")))
            finish(thread, turn)
        elif method == "config/read":
            if (HOME / "no_config_answer").exists():
                send(id=i, error={"code": -32600, "message": "boom"})
                continue
            on = (HOME / "ignores_config").exists()
            send(id=i, result={"config": {"sandbox_mode": "read-only", "approval_policy": "never", "features": {
                f: on for f in ("shell_tool", "unified_exec", "apps", "plugins", "hooks")}}})
        elif method == "account/read" and (HOME / "account_error").exists():
            send(id=i, error={"code": -32600, "message": "no access for x@y.z"})
        elif method == "account/read":
            send(id=i, result={"account": {"type": "chatgpt", "planType": signed.read_text(), "email": "x@y.z"}
                               if signed.exists() else None})
        elif method == "account/login/start" and (HOME / "stuck_login").exists():
            pass
        elif method == "account/login/start":
            send(id=i, result={"type": "chatgpt", "loginId": "L", "authUrl": "https://auth.example/x"})
            if not (HOME / "slow_login").exists():
                ok = not (HOME / "bad_login").exists()
                if ok:
                    signed.write_text("free")
                note("account/login/completed", loginId="L", success=ok, error=None if ok else "Access denied")
        elif method == "account/logout":
            signed.unlink(missing_ok=True)
            send(id=i, result={})
        elif method == "account/rateLimits/read":
            send(id=i, result={"rateLimits": LIMITS})
        elif method == "model/list":
            send(id=i, result={"data": MODELS})
        elif method == "thread/start":
            n += 1
            send(id=i, result={"thread": {"id": f"t{n}"}})
        elif method == "thread/resume":
            if p["threadId"] == "gone":
                send(id=i, error={"code": -32600, "message": "no rollout found for thread id gone"})
            else:
                send(id=i, result={"thread": {"id": p["threadId"]}})
        elif method == "turn/start":
            n += 1
            thread, turn, text = p["threadId"], f"turn{n}", p["input"][0]["text"]
            send(id=i, result={"turn": {"id": turn, "status": "inProgress"}})
            note("item/agentMessage/delta", threadId="another", turnId="x", itemId="z", delta="NOT MINE")
            if "crash" in text:
                os._exit(3)
            elif "limit" in text:
                finish(thread, turn, "failed", {"message": "limit", "codexErrorInfo": "usageLimitExceeded"})
            elif "hang" in text:
                say(thread, turn, "a", "Working")
            elif "tool:" in text:
                say(thread, turn, "a", "One moment.")
                waiting[900 + n] = (thread, turn)
                name, args = text.split("tool:", 1)[1].split("|", 1)
                send(id=900 + n, method="item/tool/call", params={
                    "threadId": thread, "turnId": turn, "callId": "c", "namespace": None, "tool": name,
                    "arguments": json.loads(args)})
            elif "approval" in text:
                waiting[900 + n] = (thread, turn)
                send(id=900 + n, method="item/commandExecution/requestApproval", params={"threadId": thread})
            else:
                say(thread, turn, "a", "Hel", "lo.")
                finish(thread, turn)
        elif method == "turn/interrupt":
            send(id=i, result={})
            finish(p["threadId"], p["turnId"], "interrupted")
        elif i is not None:
            send(id=i, result={})


main()
