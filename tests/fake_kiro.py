#!/usr/bin/env python3
# title:       fake_kiro
# description: Fake kiro-cli for the tests of ccdeck_data.py: answers the ACP JSON-RPC (one JSON object per line on
#              stdin and stdout) like "kiro-cli acp --agent-engine v3", in the mode of FAKE_KIRO_MODE, and logs what
#              it received
# author:      João R C Almeida
# created:     2026-11-28
# type:        read (only writes the log of FAKE_KIRO_LOG)
# usage:       CCDECK_KIRO_COMMAND="python3 tests/fake_kiro.py" FAKE_KIRO_MODE=ok FAKE_KIRO_LOG=FILE python3 ccdeck_data.py
#
# Like the real one: it answers "initialize" and "_kiro/account/getUsage"; a getUsage that arrives before the reply to
# initialize gets an authentication error; it stays open after the replies, until stdin closes.
# FAKE_KIRO_MODE (default ok):
#   ok             success with the data below (FAKE_KIRO_DATA, a JSON object, replaces it)
#   no_data        success without "data" ("Your plan is managed by admin")
#   no_credit      data without a CREDIT item in usageBreakdowns
#   no_limit       CREDIT item with hasLimit false, limit and percentage null
#   rpc_error      JSON-RPC error to getUsage (message "Internal error\ntoken expired", or FAKE_KIRO_MESSAGE)
#   success_false  result with success false (message "Usage is not available", or FAKE_KIRO_MESSAGE)
#   v2             JSON-RPC error "Method not found" to getUsage (the v2 engine)
#   hang           never answers initialize; starts a child process that sleeps, and sleeps (even after stdin closes)
#   slow_init      answers initialize after 0.6 s
#   exit_early     answers initialize, exits when getUsage arrives, without a reply
#   garbage        lines that are not JSON, an empty line, notifications and a reply to an unknown id before each reply
#   null_result    "result": null to getUsage
# SIGTERM: logs what is still in stdin (a message sent just before the end), then exits.
# FAKE_KIRO_IGNORE_TERM=1: ignores SIGTERM (the child of hang too), so only SIGKILL stops it.
# FAKE_KIRO_LOG: one JSON object per line: first {"argv", "cwd", "pid"}; then {"method", "id", "params", "afterInit"}
# for each message received (afterInit: the reply to initialize had already been sent); hang adds {"child": pid}.
# The data is made up: plan KIRO POWER, 1819.81 of 10000 credits, renewal on 2026-12-01.
import json
import os
import select
import signal
import subprocess
import sys
import time

MODE = os.environ.get("FAKE_KIRO_MODE", "ok")
LOG = os.environ.get("FAKE_KIRO_LOG")
SLOW_INIT = 0.6  # seconds before the reply to initialize in slow_init
# what main() has read and not yet handled, and whether the reply to initialize was sent (the SIGTERM handler too)
STATE = {"buffer": b"", "init_replied": False}

DATA = {
    "planName": "KIRO POWER",
    "billingCycleReset": "2026-12-01",
    "overagesEnabled": False,
    "isEnterprise": False,
    "usageBreakdowns": [{
        "resourceType": "CREDIT", "displayName": "Credits", "used": 1819.81, "limit": 10000, "percentage": 18,
        "currentOverages": 0, "overageRate": 0, "overageCharges": 0, "currency": "USD", "hasLimit": True,
    }],
    "overageCapable": False,
}


def log(entry):
    if LOG:
        with open(LOG, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


def send(message):
    try:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()
    except (BrokenPipeError, ValueError):
        pass


def garbage():
    """What the real one may write between replies: text, an empty line, notifications, a reply to another id."""
    if MODE != "garbage":
        return
    try:
        sys.stdout.write("kiro-cli starting...\n\n{not json\n")
        sys.stdout.flush()
    except BrokenPipeError:
        pass
    send({"jsonrpc": "2.0", "method": "session/notification", "params": {"update": "loading"}})
    send({"jsonrpc": "2.0", "id": 99, "result": {"success": True}})


def error(request_id, code, message):
    send({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def usage_reply(request_id):
    """Reply to getUsage in the mode; exit_early exits without one."""
    message = os.environ.get("FAKE_KIRO_MESSAGE")
    if MODE == "exit_early":
        sys.exit(0)
    garbage()
    if MODE == "rpc_error":
        return error(request_id, -32603, message or "Internal error\ntoken expired")
    if MODE == "v2":
        return error(request_id, -32601, "Method not found")
    if MODE == "success_false":
        return send({"jsonrpc": "2.0", "id": request_id,
                     "result": {"success": False, "message": message or "Usage is not available"}})
    if MODE == "null_result":
        return send({"jsonrpc": "2.0", "id": request_id, "result": None})
    if MODE == "no_data":
        return send({"jsonrpc": "2.0", "id": request_id,
                     "result": {"success": True, "message": "Your plan is managed by admin"}})
    data = json.loads(json.dumps(DATA))
    if MODE == "ok" and os.environ.get("FAKE_KIRO_DATA"):
        data = json.loads(os.environ["FAKE_KIRO_DATA"])
    elif MODE == "no_credit":
        data["usageBreakdowns"][0]["resourceType"] = "AGENTIC_REQUEST"
    elif MODE == "no_limit":
        data["usageBreakdowns"][0].update(hasLimit=False, limit=None, percentage=None)
    send({"jsonrpc": "2.0", "id": request_id,
          "result": {"success": True, "message": f"Plan: {data.get('planName')}", "data": data}})


def hang():
    """Never answers: a child that sleeps (to check that the whole group is stopped), then sleeps."""
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM})  # the child inherits the mask
    child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])
    log({"child": child.pid})
    while True:
        time.sleep(1)


def messages():
    """The whole lines of STATE["buffer"] that are JSON objects (taken out of the buffer)."""
    while b"\n" in STATE["buffer"]:
        line, STATE["buffer"] = STATE["buffer"].split(b"\n", 1)
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict):
            yield message


def log_message(message):
    log({"method": message.get("method"), "id": message.get("id"), "params": message.get("params"),
         "afterInit": STATE["init_replied"]})


def terminated(signum, frame):
    """SIGTERM: logs the messages still in stdin (without answering), then exits."""
    while select.select([0], [], [], 0)[0]:
        chunk = os.read(0, 65536)
        if not chunk:
            break
        STATE["buffer"] += chunk
    STATE["buffer"] += b"\n"
    for message in messages():
        log_message(message)
    os._exit(143)


def main():
    if os.environ.get("FAKE_KIRO_IGNORE_TERM") == "1":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        signal.signal(signal.SIGTERM, terminated)
    # SIGTERM only while waiting in select: never between a read and its log
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    log({"argv": sys.argv[1:], "cwd": os.getcwd(), "pid": os.getpid()})
    init_due = None  # (monotonic time, id) of the reply to initialize still to send
    while True:
        timeout = None if init_due is None else max(0.0, init_due[0] - time.monotonic())
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM})
        ready, _, _ = select.select([0], [], [], timeout)
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
        if init_due is not None and time.monotonic() >= init_due[0]:
            garbage()
            send({"jsonrpc": "2.0", "id": init_due[1],
                  "result": {"protocolVersion": 1, "agentCapabilities": {}, "authMethods": []}})
            STATE["init_replied"], init_due = True, None
        if not ready:
            continue
        chunk = os.read(0, 65536)
        if not chunk:
            return
        STATE["buffer"] += chunk
        for message in messages():
            method, request_id = message.get("method"), message.get("id")
            log_message(message)
            if method == "initialize":
                if MODE == "hang":
                    hang()
                init_due = (time.monotonic() + (SLOW_INIT if MODE == "slow_init" else 0), request_id)
            elif method == "_kiro/account/getUsage":
                if not STATE["init_replied"]:
                    error(request_id, -32000, "Authentication required: not logged in")
                else:
                    usage_reply(request_id)
            elif request_id is not None:
                error(request_id, -32601, "Method not found")


if __name__ == "__main__":
    main()
