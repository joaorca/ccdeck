#!/usr/bin/env python3
# =============================================================
# title:       ccdeck_data
# description: Reads the Claude Code accounts from ccswap (and the last Codex limits and the Kiro credits) for the
#              ccdeck widget, and switches the active account when the widget asks
# author:      João R C Almeida
# created:     2026-11-12
# type:        write (with switch; the Kiro cache in $XDG_CACHE_HOME/ccdeck)
# usage:       python3 ccdeck_data.py [--shared LIST] [switch EMAIL]
# requires:    Python 3.11+
# =============================================================
"""Data script of the ccdeck widget.

Always prints one JSON object on one line:

    {"accounts": [...], "switched": "name"}      ("switched" only after a switch)
    {"error": {"code": "...", "detail": "..."}}

Only numbers, ISO 8601 dates and codes: every text and date shown is formatted by the widget, in its language.
"""
import fcntl
import json
import math
import os
from pathlib import Path
import re
import selectors
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timezone

SCHEMA = 1  # version of the "ccswap list --json" format this script understands
# pace alert: usage more than 5 points above the pace mark (how much of the week has passed); the margin keeps the
# alert quiet at the start of the week
PACE_MARGIN = 5
LIST_TIMEOUT = 40  # seconds for "ccswap list"
SWITCH_TIMEOUT = 90  # seconds for "ccswap switch": longer, so that a slow switch is not stopped halfway
HIGH_PCT = 80  # usage (5 hours or 7 days) from which an account goes to the end of the suggestion
DETAIL_LIMIT = 200  # characters of an error detail
CODEX_TAIL = 1024 * 1024  # bytes read from the end of each Codex session
KIRO_INTERVAL = 600  # seconds between two reads of the Kiro (a failure and a reply without data count too)
KIRO_TIMEOUT = 20  # seconds for the whole talk with kiro-cli
KIRO_KILL_WAIT = 3  # seconds between SIGTERM and SIGKILL to the process group of kiro-cli
KIRO_ARGS = ("acp", "--agent-engine", "v3")
KIRO_CACHE_VERSION = 1
KIRO_STATUSES = ("ok", "no_data", "failed")
DAY = re.compile(r"\d{4}-\d\d-\d\d")
NOT_A_REPLY = object()  # kiro_reply(): the line is not the reply waited for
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


class KiroFailure(Exception):
    """kiro-cli did not give the usage: the problem of the Kiro card (code kiro_timeout or kiro_failed)."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail


def version():
    """Version of the widget (package/metadata.json), sent to kiro-cli as clientInfo; "" if it cannot be read."""
    try:
        data = json.loads((Path(__file__).resolve().parents[2] / "metadata.json").read_text(encoding="utf-8"))
        return str(data["KPlugin"]["Version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def kiro_folder():
    """Folder of the Kiro cache and lock: $XDG_CACHE_HOME/ccdeck (default ~/.cache/ccdeck)."""
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ccdeck"


def kiro_path():
    """The PATH of kiro-cli: ~/.local/bin first (Plasma does not load the shell PATH)."""
    return str(Path.home() / ".local/bin") + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")


def kiro_command():
    """kiro-cli (CCDECK_KIRO_COMMAND replaces it, split like a shell; tests) and the fixed arguments; None when the
    program is not found (a name not in the PATH, or a path that is not a file)."""
    parts = shlex.split(os.environ.get("CCDECK_KIRO_COMMAND") or "kiro-cli")
    if not parts:
        return None
    if os.sep in parts[0]:
        program = parts[0] if os.path.isfile(parts[0]) else None
    else:
        program = shutil.which(parts[0], path=kiro_path())
    return [program, *parts[1:], *KIRO_ARGS] if program else None


def kiro_send(process, message):
    """Writes one JSON-RPC message on one line to kiro-cli."""
    try:
        process.stdin.write((json.dumps(message) + "\n").encode())
        process.stdin.flush()
    except OSError:  # kiro-cli has already closed its input
        raise KiroFailure("kiro_failed") from None


def kiro_reply(line, wanted):
    """The result of the reply with the id wanted, or NOT_A_REPLY for any other line (text, notification, other id).
    A JSON-RPC error, or a null result, raises KiroFailure (with the last line of the error message)."""
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        return NOT_A_REPLY
    if not isinstance(message, dict) or "method" in message:
        return NOT_A_REPLY
    reply_id = message.get("id")
    if type(reply_id) is not int or reply_id != wanted:
        return NOT_A_REPLY
    if "error" in message:
        error = message["error"]
        raise KiroFailure("kiro_failed", last_line(error.get("message", "") if isinstance(error, dict) else error))
    result = message.get("result", NOT_A_REPLY)
    if result is None:  # a reply without a result: waiting would only reach the time limit
        raise KiroFailure("kiro_failed")
    return result


def kiro_talk(process):
    """initialize, its reply, then _kiro/account/getUsage; returns its result. Nothing else is sent (a prompt would
    spend credits). The whole talk has KIRO_TIMEOUT seconds."""
    deadline = time.monotonic() + KIRO_TIMEOUT
    kiro_send(process, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": 1, "clientCapabilities": {},
                                   "clientInfo": {"name": "ccdeck", "version": version()}}})
    wanted = 1
    buffer = b""
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise KiroFailure("kiro_timeout")
            if not selector.select(remaining):
                continue
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:  # kiro-cli ended before the reply
                raise KiroFailure("kiro_failed")
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                result = kiro_reply(line.decode(errors="replace"), wanted)
                if result is NOT_A_REPLY:
                    continue
                if wanted == 2:
                    return result
                wanted = 2
                kiro_send(process, {"jsonrpc": "2.0", "id": 2, "method": "_kiro/account/getUsage", "params": {}})


def kiro_stop(process):
    """Closes the input of kiro-cli, then stops its whole process group: SIGTERM, KIRO_KILL_WAIT seconds, SIGKILL."""
    for stream in (process.stdin, process.stdout):
        try:
            stream.close()
        except OSError:
            pass
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except OSError:  # the group has already ended
        pass
    try:
        process.wait(KIRO_KILL_WAIT)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)  # what is left of the group (kiro-cli or its children)
    except OSError:
        pass
    process.wait()


def kiro_rpc(command, folder):
    """Result of _kiro/account/getUsage from command ("kiro-cli acp"), run in folder with ~/.local/bin in the PATH. A
    kiro-cli gone since it was found raises FileNotFoundError; any other failure raises KiroFailure."""
    env = os.environ.copy()
    env["PATH"] = kiro_path()
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, cwd=folder, env=env, start_new_session=True)
    except FileNotFoundError:
        raise
    except OSError as error:  # found but cannot run (no permission, for example)
        raise KiroFailure("kiro_failed", last_line(error.strerror or "")) from None
    try:
        return kiro_talk(process)
    finally:
        kiro_stop(process)


def renewal_day(value):
    """Renewal day ("AAAA-MM-DD") from a date, or from a date and time with time zone (its UTC date); None if it is
    not valid."""
    if isinstance(value, str) and DAY.fullmatch(value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            return None
    moment = parse_time(value)
    return moment.astimezone(timezone.utc).date().isoformat() if moment else None


def kiro_normalized(result):
    """The fields of the card from the getUsage result: {"plan", "credits"}; None without data or without a CREDIT
    item. A result that is not a success raises KiroFailure with its message."""
    if not isinstance(result, dict):
        raise KiroFailure("kiro_failed")
    if result.get("success") is not True:
        message = result.get("message")
        raise KiroFailure("kiro_failed", last_line(message) if isinstance(message, str) else "")
    data = section(result, "data")
    items = data.get("usageBreakdowns")
    item = next((i for i in items if isinstance(i, dict) and i.get("resourceType") == "CREDIT"),
                None) if isinstance(items, list) else None
    if item is None:
        return None
    used = item.get("used") if is_number(item.get("used")) else None
    limit = item.get("limit") if is_number(item.get("limit")) and item.get("hasLimit") is not False else None
    if limit is None and item.get("hasLimit") is False:
        pct = None
    elif limit is not None and limit > 0 and used is not None:
        pct = percent(used / limit * 100)
    else:
        pct = percent(item.get("percentage"))
    plan = data.get("planName")
    return {"plan": plan if isinstance(plan, str) else None,
            "credits": {"used": round(used, 2) if used is not None else None, "limit": limit, "pct": pct,
                        "resetsOn": renewal_day(data.get("billingCycleReset"))}}


def kiro_load(folder):
    """The Kiro cache; None when it is missing, unreadable, not valid or of another version."""
    try:
        entry = json.loads((folder / "kiro.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(entry, dict) or entry.get("version") != KIRO_CACHE_VERSION:
        return None
    if not parse_time(entry.get("triedAt")) or entry.get("status") not in KIRO_STATUSES:
        return None
    card, problem = entry.get("card"), entry.get("problem")
    if card is not None and not (isinstance(card, dict) and isinstance(card.get("credits"), dict)
                                 and parse_time(entry.get("readAt"))):
        return None
    if problem is not None and not (isinstance(problem, dict) and isinstance(problem.get("code"), str)):
        return None
    return entry


def kiro_save(folder, entry):
    """Writes the cache at once: a temporary file in the same folder, then os.replace."""
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, prefix="kiro.", suffix=".tmp",
                                         delete=False)
    try:
        with handle:
            json.dump(entry, handle, ensure_ascii=False)
        os.replace(handle.name, folder / "kiro.json")
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise


def kiro_read(command, folder, old):
    """Reads the Kiro now; the new cache entry, or None when kiro-cli is missing. A failure keeps the last good read
    of old."""
    tried = iso(now())
    try:
        card = kiro_normalized(kiro_rpc(command, folder))
    except FileNotFoundError:
        return None
    except KiroFailure as failure:
        kept = old.get("card") if old else None
        return {"version": KIRO_CACHE_VERSION, "triedAt": tried, "readAt": old["readAt"] if kept else None,
                "status": "failed", "card": kept, "problem": {"code": failure.code, "detail": failure.detail}}
    if card is None:
        return {"version": KIRO_CACHE_VERSION, "triedAt": tried, "readAt": None, "status": "no_data", "card": None,
                "problem": None}
    return {"version": KIRO_CACHE_VERSION, "triedAt": tried, "readAt": tried, "status": "ok", "card": card,
            "problem": None}


def fresh(entry):
    """The cache entry was tried less than KIRO_INTERVAL seconds ago (a try in the future, after the clock went back,
    is old)."""
    return entry is not None and 0 <= (now() - parse_time(entry["triedAt"])).total_seconds() < KIRO_INTERVAL


def kiro_output(entry):
    """The Kiro card from a cache entry; None without an entry or without data. A renewal day already past (UTC) is
    a new month: the usage is at zero and the day is no longer known."""
    if entry is None or entry["status"] == "no_data":
        return None
    card = entry["card"]
    credits = dict(card["credits"]) if card else None
    if credits and isinstance(credits.get("resetsOn"), str) and credits["resetsOn"] < now().date().isoformat():
        credits.update(used=0 if credits.get("used") is not None else None,
                       pct=0 if credits.get("pct") is not None else None, resetsOn=None)
    return {"kind": "kiro", "name": "Kiro", "static": True, "active": False,
            "plan": card.get("plan") if card else None, "readAt": entry["readAt"] if card else None,
            "credits": credits, "problem": entry["problem"]}


def kiro_card(switching=False):
    """The Kiro card, or None (no kiro-cli, no data, no CREDIT item). kiro-cli runs only when the cache is older than
    KIRO_INTERVAL and the lock is free, never on a switch (then only the cache)."""
    folder = kiro_folder()
    entry = kiro_load(folder)
    if switching or fresh(entry):
        return kiro_output(entry)
    command = kiro_command()
    if command is None:  # no kiro-cli: no card, and nothing is created in the cache folder
        return None
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "kiro.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # another ccdeck_data.py is reading the Kiro: its cache is enough
            return kiro_output(entry)
        entry = kiro_load(folder)  # it may have been written while waiting for the lock
        if fresh(entry):
            return kiro_output(entry)
        entry = kiro_read(command, folder, entry)
        if entry is None:
            return None
        kiro_save(folder, entry)
        return kiro_output(entry)


def kiro_or_none(switching=False):
    """kiro_card(), or None when it fails: a defect in the Kiro card never erases the Claude accounts."""
    try:
        return kiro_card(switching)
    except Exception:  # any failure of the Kiro card only hides it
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
        kiro = kiro_or_none(switching=bool(target))
        if kiro:
            payload["accounts"].append(kiro)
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
