#!/usr/bin/env python3
# =============================================================
# title:       ccdeck_data
# description: Reads the Claude Code accounts from ccswap (and the last Codex limits) for the ccdeck widget, and
#              switches the active account when the widget asks
# author:      João R C Almeida
# created:     2026-11-12
# type:        write (only with switch)
# usage:       python3 ccdeck_data.py [--shared LIST] [switch EMAIL]
# requires:    Python 3.11+
# =============================================================
"""Data script of the ccdeck widget.

Always prints one JSON object on one line:

    {"accounts": [...], "switched": "name"}      ("switched" only after a switch)
    {"error": {"code": "...", "detail": "..."}}

Only numbers, ISO 8601 dates and codes: every text and date shown is formatted by the widget, in its language.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone

SCHEMA = 1  # version of the "ccswap list --json" format this script understands
# pace alert: usage more than 5 points above the pace mark (how much of the week has passed); the margin keeps the
# alert quiet at the start of the week
PACE_MARGIN = 5
LIST_TIMEOUT = 40  # seconds for "ccswap list"
SWITCH_TIMEOUT = 90  # seconds for "ccswap switch": longer, so that a slow switch is not stopped halfway
HIGH_PCT = 80  # usage (5 hours or 7 days) from which an account goes to the end of the suggestion
DETAIL_LIMIT = 200  # characters of an error detail
CODEX_TAIL = 1024 * 1024  # bytes read from the end of each Codex session
# never starts with "-": the e-mail goes to ccswap as an argument, not as an option
EMAIL = re.compile(r"(?!-)[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
USAGE = "usage: ccdeck_data.py [--shared LIST] [switch EMAIL]"


class DataError(Exception):
    """Error for the widget: {"error": {"code": code, "detail": detail}}."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail


def ccswap(*args):
    """Runs ccswap with ~/.local/bin in the PATH (Plasma does not load the shell PATH)."""
    env = os.environ.copy()
    env["PATH"] = str(Path.home() / ".local/bin") + os.pathsep + env.get("PATH", "/usr/bin:/bin")
    timeout = SWITCH_TIMEOUT if args[:1] == ("switch",) else LIST_TIMEOUT
    return subprocess.run(["ccswap", *args], capture_output=True, text=True, timeout=timeout, env=env)


def call(*args):
    """ccswap(*args); a missing ccswap becomes the ccswap_missing error."""
    try:
        return ccswap(*args)
    except FileNotFoundError as error:
        raise DataError("ccswap_missing", last_line(str(error))) from None


def last_line(text):
    """Last line of text that is not empty, up to DETAIL_LIMIT characters (in a traceback, the line that explains)."""
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1][:DETAIL_LIMIT] if lines else ""


def failure(result):
    """Error message of ccswap: its JSON error, if any, else its text ("" if there is none); only its last line."""
    try:
        data = json.loads(result.stdout)
        message = data.get("error") or data.get("message")
        if isinstance(message, dict):
            message = message.get("message")
        if message:
            return last_line(message)
    except (ValueError, AttributeError):
        pass
    return last_line(result.stderr or result.stdout)


def parse_args(args):
    """[--shared LIST] [switch EMAIL] -> (shared e-mails and names in lower case, e-mail to switch to or None)."""
    args = list(args)
    shared = set()
    if args[:1] == ["--shared"]:
        if len(args) < 2:
            raise DataError("usage", USAGE)
        shared = {item.strip().lower() for item in args[1].split(",") if item.strip()}
        args = args[2:]
    if not args:
        return shared, None
    if len(args) != 2 or args[0] != "switch" or not EMAIL.fullmatch(args[1]):
        raise DataError("usage", USAGE)
    return shared, args[1]


def read_accounts():
    """Claude Code accounts from "ccswap list --json"; raises DataError when they cannot be read."""
    result = call("list", "--json")
    if result.returncode:
        raise DataError("ccswap_failed", failure(result))
    try:
        claude = json.loads(result.stdout)["claude"]
    except (ValueError, KeyError, TypeError):
        raise DataError("ccswap_invalid_json") from None
    if not isinstance(claude, dict):
        raise DataError("ccswap_invalid_json")
    if claude.get("schemaVersion") != SCHEMA:
        raise DataError("schema_mismatch", json.dumps(claude.get("schemaVersion")))
    accounts = claude.get("accounts") or []
    if not isinstance(accounts, list):
        raise DataError("ccswap_invalid_json")
    if not accounts:
        raise DataError("no_accounts")
    for index, account in enumerate(accounts):
        check_account(account, f"accounts[{index}]")
    return accounts


def check_account(account, path):
    """A required field that is not valid is a broken format: ccswap_invalid_json with the path of the field (never
    its value). The optional fields are checked where they are read: of the wrong type, they count as missing."""
    if not isinstance(account, dict):
        raise DataError("ccswap_invalid_json", path)
    number = account.get("number")
    if not isinstance(number, int) or isinstance(number, bool):
        raise DataError("ccswap_invalid_json", f"{path}.number")
    email = account.get("email")
    if not isinstance(email, str) or not EMAIL.fullmatch(email):
        raise DataError("ccswap_invalid_json", f"{path}.email")


def short(account):
    """Name of the account: the part of the e-mail before the @."""
    return account["email"].split("@")[0]


def is_shared(account, shared):
    """Shared account: its e-mail or its name is in the --shared list (any case)."""
    email = account["email"].lower()
    return email in shared or email.split("@")[0] in shared


def now():
    """The clock of the script, in UTC (the tests fix it)."""
    return datetime.now(timezone.utc)


def parse_time(value):
    """Date with time zone from an ISO 8601 text; None if it is not text, not valid or has no time zone."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def is_number(value):
    """A finite number (not bool, NaN or Infinity, which JSON from Python may carry)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isinstance(value, int) or math.isfinite(value)


def section(data, key):
    """data[key] when it is an object, else {} (an optional field of the wrong type counts as missing)."""
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def iso(moment):
    """UTC ISO 8601 date that JavaScript reads, such as "2026-12-02T07:59:59Z"."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def percent(value):
    """Whole percentage limited to 0..100; None if it is not a number."""
    return max(0, min(100, int(round(value)))) if is_number(value) else None


def window(info):
    """5-hour window: usage and reset time (null without an open window or with a date that is not valid). A reset
    already past closes the window: the usage is at zero (ccswap only reads the usage every few minutes)."""
    end = parse_time(info.get("resetsAt"))
    if end and end <= now():
        return {"pct": 0, "resetsAt": None}
    return {"pct": percent(info.get("pct")), "resetsAt": iso(end) if end else None}


def week(info):
    """7-day window: adds the pace mark (how much of the week has passed) and the pace alert (usage above the mark,
    with a margin)."""
    result = window(info)
    result["expected"] = percent(info.get("expectedPct")) if result["resetsAt"] else None
    result["overPace"] = (result["pct"] is not None and result["expected"] is not None
                          and result["pct"] > result["expected"] + PACE_MARGIN)
    return result


def login(account):
    """Days until the account login expires, and when; None if ccswap does not say or the date is not valid."""
    end = parse_time(account.get("loginExpiresAt"))
    if not end:
        return None
    days = (end - now()).total_seconds() / 86400
    return {"days": round(days, 2), "expiresAt": iso(end)}


def hours_left(info):
    """Hours until the reset of a window of the output (resetsAt already normalized), at least 0.1; None without it."""
    end = parse_time(info.get("resetsAt"))
    if not end:
        return None
    return max(0.1, (end - now()).total_seconds() / 3600)


def usable(account, card):
    """The account can be suggested: ccswap does not report a usage problem (usageStatus, when present), the 7-day
    usage is known and the login has not expired."""
    status = account.get("usageStatus")
    if isinstance(status, str) and status != "ok":
        return False
    if card["sevenDay"]["pct"] is None:
        return False
    return not (card["login"] and card["login"]["days"] < 0)


def rank_key(card):
    """Order of the suggestion: usable accounts that are not shared (under HIGH_PCT before at or above it; then the
    one that loses more free share per hour until its weekly reset), the shared ones, and last the unusable ones."""
    if card["free"] is None:
        return (2,)
    five, seven = card["fiveHour"]["pct"] or 0, card["sevenDay"]["pct"]
    high = five >= HIGH_PCT or seven >= HIGH_PCT
    return (1 if card["shared"] else 0, high, -card["free"] / (hours_left(card["sevenDay"]) or 168))


def cards(accounts, shared):
    """Claude Code accounts in the ccswap number order, the shared ones last, each with its place in the suggestion
    (by the index of the account, so a repeated number does not lose one)."""
    result = []
    for account in accounts:
        usage = section(account, "usage")
        card = {
            "kind": "claude", "number": account["number"], "name": short(account), "email": account["email"],
            "active": account.get("active") is True, "shared": is_shared(account, shared),
            "rank": None, "free": None,
            "fiveHour": window(section(usage, "fiveHour")),
            "sevenDay": week(section(usage, "sevenDay")),
            "login": login(account),
        }
        if usable(account, card):
            card["free"] = 100 - card["sevenDay"]["pct"]
        result.append(card)
    for position, card in enumerate(sorted(result, key=rank_key), 1):
        card["rank"] = position
    return sorted(result, key=lambda card: (card["shared"], card["number"]))


def codex_window(data, moment):
    """One window of the Codex rate_limits in the format of the Claude accounts. Usage that is not a number, or a
    reset missing, not a number or out of range: no data. Reset already past: the window has turned over, at zero."""
    if not isinstance(data, dict) or not is_number(data.get("used_percent")):
        return {"pct": None, "resetsAt": None}
    reset = data.get("resets_at")
    if not is_number(reset):
        return {"pct": None, "resetsAt": None}
    if reset <= moment.timestamp():
        return {"pct": 0, "resetsAt": None}
    try:
        end = datetime.fromtimestamp(reset, timezone.utc)
    except (ValueError, OverflowError, OSError):  # out of range (in milliseconds, for example): not guessed
        return {"pct": None, "resetsAt": None}
    return {"pct": percent(data["used_percent"]), "resetsAt": iso(end)}


def seen_at(event):
    """When the Codex session wrote its limits; None without a valid timestamp."""
    moment = parse_time(event.get("timestamp"))
    return iso(moment) if moment else None


def modified(file):
    """When a session file changed; 0 if it cannot be read (a broken link, for example)."""
    try:
        return file.stat().st_mtime
    except OSError:
        return 0


def tail(file):
    """Lines of the last CODEX_TAIL bytes of a file, without the first one when it was cut."""
    with file.open("rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(0, size - CODEX_TAIL))
        lines = handle.read().decode(errors="replace").splitlines()
    return lines[1:] if size > CODEX_TAIL else lines


def codex_card():
    """Last rate_limits written by the Codex CLI in its 5 most recent sessions; None if there is none.

    The folder is ~/.codex/sessions; the CCDECK_CODEX_SESSIONS variable replaces it (tests)."""
    folder = Path(os.environ.get("CCDECK_CODEX_SESSIONS") or Path.home() / ".codex/sessions")
    files = sorted(folder.glob("**/*.jsonl"), key=modified, reverse=True)
    for file in files[:5]:
        try:
            lines = tail(file)
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                event = json.loads(line)
                limits = event["payload"]["rate_limits"]
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
            if not isinstance(limits, dict) or not limits:
                continue
            moment = now()
            return {
                "kind": "codex", "name": "Codex", "static": True, "active": False,
                "seenAt": seen_at(event),
                "fiveHour": codex_window(limits.get("primary"), moment),
                "sevenDay": {**codex_window(limits.get("secondary"), moment), "expected": None, "overPace": False},
            }
    return None


def codex_or_none():
    """codex_card(), or None when it fails: a defect in the Codex sessions never erases the Claude accounts."""
    try:
        return codex_card()
    except Exception:  # any failure of the Codex card only hides it
        return None


def execute(args):
    """Reads the accounts (with switch EMAIL, switches first); returns the object the widget reads."""
    try:
        shared, target = parse_args(args)
        switched = None
        if target:
            account = next((a for a in read_accounts() if a["email"].lower() == target.lower()), None)
            if not account:
                raise DataError("not_found", target)
            if not account.get("active"):
                result = call("switch", account["email"], "--json")
                if result.returncode:
                    raise DataError("switch_failed", failure(result))
            accounts = read_accounts()
            active = next((a for a in accounts if a.get("active")), None)
            if not active or active["email"].lower() != target.lower():
                raise DataError("switch_mismatch")
            switched = short(active)
        else:
            accounts = read_accounts()
        payload = {"accounts": cards(accounts, shared)}
        codex = codex_or_none()
        if codex:
            payload["accounts"].append(codex)
        if switched:
            payload["switched"] = switched
    except DataError as error:
        payload = {"error": {"code": error.code, "detail": error.detail}}
    except subprocess.TimeoutExpired:
        payload = {"error": {"code": "timeout", "detail": ""}}
    except Exception as error:  # any other failure: the widget always gets JSON
        payload = {"error": {"code": "unexpected", "detail": last_line(error)}}
    return payload


def main():
    print(json.dumps(execute(sys.argv[1:]), ensure_ascii=False))


if __name__ == "__main__":
    main()
