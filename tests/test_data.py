"""Contract tests for package/contents/code/ccdeck_data.py (no network, fake ccswap, fake kiro-cli).

Specification of the Kiro card (the names below are what the tests call or patch):

    KIRO_INTERVAL = 600   seconds between two reads of the Kiro (a failure and a reply without data count too)
    KIRO_TIMEOUT = 20     seconds for the whole talk with kiro-cli (the tests lower it with mock.patch.object)
    KIRO_KILL_WAIT = 3    seconds between SIGTERM and SIGKILL to the process group of kiro-cli
    kiro_card()           the Kiro card, or None (no kiro-cli, no data, no CREDIT item)
    kiro_or_none()        kiro_card(), or None on any exception (never an error, the Claude accounts stay)
    now()                 the clock (already used by the Claude and Codex cards); every Kiro time comes from it

    Command: shlex.split(CCDECK_KIRO_COMMAND) (default "kiro-cli", with ~/.local/bin first in the PATH), then the
    fixed arguments "acp --agent-engine v3"; cwd: the cache folder; a missing command (FileNotFoundError) is no card.
    Cache: $XDG_CACHE_HOME/ccdeck/kiro.json (default ~/.cache/ccdeck/kiro.json), written at once (temporary file and
    os.replace, nothing else left in the folder); lock: kiro.lock in the same folder (fcntl.flock without waiting;
    busy: only the cache). Content: {"version": 1, "triedAt", "readAt", "status": "ok" | "no_data" | "failed",
    "card": {"plan", "credits"} | null, "problem": {"code", "detail"} | null}; unreadable, not an object or another
    version: empty. kiro-cli runs when there is no cache or now() - triedAt >= KIRO_INTERVAL, never with switch.
    The source fields (from the real reply): data.planName, data.billingCycleReset (the renewal day) and the item of
    data.usageBreakdowns with resourceType "CREDIT" (used, limit, percentage, hasLimit). hasLimit false: no limit.
"""
import ast
import fcntl
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# no __pycache__ next to ccdeck_data.py: kpackagetool6 would install it with the widget
sys.dont_write_bytecode = True

SCRIPT = Path(__file__).resolve().parent.parent / "package" / "contents" / "code" / "ccdeck_data.py"

FAR_FUTURE = "2100-01-01T00:00:00Z"
FAR_FUTURE_EPOCH = 4102444800  # 2100-01-01T00:00:00Z
PAST_EPOCH = 1000000000  # 2001-09-09
PAST = "2000-01-01T00:00:00Z"
# Fixed clock of the tests that depend on "now". The script reads the clock only through its function now() (no
# arguments, returns an aware datetime in UTC); DataTestCase.freeze() patches it. Every "now" of the script goes
# through it: login days, hours until the reset, a Claude reset already past, and the Codex resets_at (epoch, through
# now().timestamp()).
NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
NOW_EPOCH = int(NOW.timestamp())
# "AAAA-MM-DDTHH:MM:SSZ": the only date format of the output (iso())
ISO_Z = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"
FIXTURE = Path(__file__).resolve().parent / "accounts.json"
FAKE_KIRO = Path(__file__).resolve().parent / "fake_kiro.py"


def iso_in(hours):
    """Date so many hours after the fixed clock NOW (use with freeze())."""
    return (NOW + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def acc(number, email, active=False, p5=None, p7=None, reset5=None, reset7=FAR_FUTURE, expected=None, login=None):
    """One account in the ccswap list --json format."""
    usage = {}
    if p5 is not None or reset5:
        usage["fiveHour"] = {"pct": p5, "resetsAt": reset5}
    if p7 is not None or reset7:
        usage["sevenDay"] = {"pct": p7, "resetsAt": reset7}
        if expected is not None:
            usage["sevenDay"]["expectedPct"] = expected
    data = {"number": number, "email": email, "active": active, "usage": usage}
    if login is not None:
        data["loginExpiresAt"] = login
    return data


def listing(accounts, schema=1):
    return {"claude": {"schemaVersion": schema, "accounts": accounts}}


def done(stdout="", stderr="", code=0):
    return subprocess.CompletedProcess(["ccswap"], code, stdout=stdout, stderr=stderr)


class FakeCcswap:
    """Fake for the module's ccswap(*args). Records calls; 'switch' changes the active account."""

    def __init__(self, accounts, schema=1):
        self.accounts = accounts
        self.schema = schema
        self.calls = []
        self.switch_result = None  # a CompletedProcess to return instead of switching
        self.switch_effective = True
        self.list_result = None  # a CompletedProcess or an exception to use for 'list'

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "list":
            if isinstance(self.list_result, Exception):
                raise self.list_result
            if self.list_result is not None:
                return self.list_result
            return done(json.dumps(listing(self.accounts, self.schema)))
        if args[0] == "switch":
            if self.switch_result is not None:
                return self.switch_result
            if self.switch_effective:
                for a in self.accounts:
                    a["active"] = a["email"].lower() == args[1].lower()
            return done("{}")
        raise AssertionError(f"unexpected ccswap call: {args}")

    def switch_calls(self):
        return [c for c in self.calls if c[0] == "switch"]


class DataTestCase(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("ccdeck_data", SCRIPT)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.sessions = tempfile.TemporaryDirectory()
        self.addCleanup(self.sessions.cleanup)
        # no test reaches the real kiro-cli or the real cache: a command that does not exist and a cache folder of
        # the test (KiroTestCase points the command to tests/fake_kiro.py)
        self.cache_home = tempfile.TemporaryDirectory()
        self.addCleanup(self.cache_home.cleanup)
        patcher = mock.patch.dict(os.environ, {"CCDECK_CODEX_SESSIONS": self.sessions.name,
                                               "CCDECK_KIRO_COMMAND": str(Path(self.cache_home.name) / "no-kiro-cli"),
                                               "XDG_CACHE_HOME": self.cache_home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def freeze(self, moment=NOW):
        """Fixes the clock of the script at moment: patches the function now() of the module."""
        if not callable(getattr(self.mod, "now", None)):
            self.fail("ccdeck_data.now() does not exist: it is the clock the tests fix")
        patcher = mock.patch.object(self.mod, "now", return_value=moment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_with(self, accounts, args=None, fake=None):
        self.fake = fake or FakeCcswap(accounts)
        self.mod.ccswap = self.fake
        return self.mod.execute(args or [])

    def claude(self, result):
        return [a for a in result["accounts"] if a["kind"] == "claude"]

    def by_name(self, result):
        return {a["name"]: a for a in self.claude(result)}

    def write_codex(self, line, name="rollout.jsonl", sub="2100/01/01"):
        folder = Path(self.sessions.name) / sub
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(line + "\n", encoding="utf-8")

    def codex_line(self, primary, secondary, timestamp="2026-11-20T15:30:00Z"):
        return json.dumps({"timestamp": timestamp,
                           "payload": {"rate_limits": {"primary": primary, "secondary": secondary}}})

    def no_error(self, result):
        """No error and the Claude accounts still there (a Codex defect never erases them)."""
        self.assertNotIn("error", result, result.get("error"))
        self.assertTrue(self.claude(result))

    def codex(self, result):
        """The Codex card, or None."""
        return next((a for a in result["accounts"] if a["kind"] == "codex"), None)


class ContractTest(DataTestCase):
    def test_account_fields_and_types(self):
        result = self.run_with([acc(1, "personal@example.com", True, p5=40.4, p7=33.6, reset5=FAR_FUTURE,
                                    expected=20.2, login=FAR_FUTURE)])
        self.assertNotIn("error", result)
        a = result["accounts"][0]
        self.assertEqual(a["kind"], "claude")
        self.assertIs(type(a["number"]), int)
        self.assertEqual(a["name"], "personal")
        self.assertEqual(a["email"], "personal@example.com")
        self.assertIs(a["active"], True)
        self.assertIs(a["shared"], False)
        self.assertIs(type(a["rank"]), int)
        self.assertIs(type(a["free"]), int)
        self.assertEqual(a["fiveHour"], {"pct": 40, "resetsAt": FAR_FUTURE})
        seven = a["sevenDay"]
        self.assertEqual(seven["pct"], 34)
        self.assertIs(type(seven["pct"]), int)
        self.assertEqual(seven["resetsAt"], FAR_FUTURE)
        self.assertEqual(seven["expected"], 20)
        self.assertIs(seven["overPace"], True)
        self.assertEqual(set(a["fiveHour"]), {"pct", "resetsAt"})
        self.assertEqual(set(seven), {"pct", "resetsAt", "expected", "overPace"})
        self.assertEqual(set(a), {"kind", "number", "name", "email", "active", "shared", "rank", "free",
                                  "fiveHour", "sevenDay", "login"})
        self.assertNotIn("switched", result)

    def test_free_is_100_minus_seven_day_usage(self):
        result = self.run_with([acc(1, "personal@example.com", p7=33.6), acc(2, "team-1@example.com", p7=0),
                                acc(3, "team-2@example.com", p7=100)])
        free = {a["name"]: a["free"] for a in result["accounts"]}
        self.assertEqual(free, {"personal": 66, "team-1": 100, "team-2": 0})

    def test_pct_null_without_usage(self):
        result = self.run_with([{"number": 1, "email": "personal@example.com", "active": False}])
        a = result["accounts"][0]
        self.assertEqual(a["fiveHour"], {"pct": None, "resetsAt": None})
        self.assertIsNone(a["sevenDay"]["pct"])
        self.assertIsNone(a["sevenDay"]["resetsAt"])
        self.assertIsNone(a["sevenDay"]["expected"])
        self.assertIs(a["sevenDay"]["overPace"], False)
        self.assertIsNone(a["free"])  # without 7-day usage the account is out of the suggestion
        self.assertIsNone(a["login"])

    def test_order_by_number_shared_last(self):
        accounts = [acc(3, "team-2@example.com"), acc(1, "shared@example.com"), acc(2, "team-1@example.com")]
        result = self.run_with(accounts, ["--shared", "shared"])
        self.assertEqual([a["number"] for a in result["accounts"]], [2, 3, 1])
        self.assertEqual([a["shared"] for a in result["accounts"]], [False, False, True])

    def test_order_by_number_without_shared(self):
        accounts = [acc(3, "team-2@example.com"), acc(1, "personal@example.com"), acc(2, "team-1@example.com")]
        result = self.run_with(accounts)
        self.assertEqual([a["number"] for a in result["accounts"]], [1, 2, 3])
        self.assertFalse(any(a["shared"] for a in result["accounts"]))


class ShareArgTest(DataTestCase):
    def accounts(self):
        return [acc(1, "Shared@Example.com"), acc(2, "team-1@example.com"), acc(3, "team-2@example.com")]

    def shared_names(self, value):
        result = self.run_with(self.accounts(), ["--shared", value])
        self.assertNotIn("error", result)
        return {a["name"] for a in self.claude(result) if a["shared"]}

    def test_by_full_email(self):
        self.assertEqual(self.shared_names("shared@example.com"), {"Shared"})

    def test_by_local_part(self):
        self.assertEqual(self.shared_names("shared"), {"Shared"})

    def test_case_insensitive(self):
        self.assertEqual(self.shared_names("TEAM-1"), {"team-1"})
        self.assertEqual(self.shared_names("TEAM-2@EXAMPLE.COM"), {"team-2"})

    def test_list_with_spaces(self):
        self.assertEqual(self.shared_names("  shared , team-2@example.com  "), {"Shared", "team-2"})

    def test_empty_value_means_none(self):
        self.assertEqual(self.shared_names(""), set())

    def test_unknown_value_ignored(self):
        self.assertEqual(self.shared_names("nobody"), set())

    def test_shared_with_switch(self):
        accounts = self.accounts()
        result = self.run_with(accounts, ["--shared", "shared", "switch", "team-1@example.com"])
        self.assertEqual(result["switched"], "team-1")
        self.assertEqual(result["accounts"][-1]["name"], "Shared")


class RankTest(DataTestCase):
    def ranks(self, accounts, args=None):
        result = self.run_with(accounts, args)
        self.assertNotIn("error", result)
        return {a["name"]: a["rank"] for a in self.claude(result)}

    def test_rank_is_permutation(self):
        accounts = [acc(n, f"team-{n}@example.com", p5=n * 10, p7=n * 15) for n in range(1, 6)]
        ranks = self.ranks(accounts)
        self.assertEqual(sorted(ranks.values()), [1, 2, 3, 4, 5])

    def test_shared_ranks_last_even_if_best(self):
        ranks = self.ranks([acc(1, "shared@example.com", p7=0), acc(2, "team-1@example.com", p7=70),
                            acc(3, "team-2@example.com", p7=90, p5=10)], ["--shared", "shared"])
        self.assertEqual(ranks["shared"], 3)

    def test_high_usage_goes_to_the_end(self):
        ranks = self.ranks([acc(1, "team-1@example.com", p7=85), acc(2, "team-2@example.com", p5=80, p7=10),
                            acc(3, "team-3@example.com", p7=79, p5=79)])
        self.assertEqual(ranks["team-3"], 1)
        self.assertEqual({ranks["team-1"], ranks["team-2"]}, {2, 3})

    def test_shared_after_high_usage(self):
        ranks = self.ranks([acc(1, "shared@example.com", p7=0), acc(2, "team-1@example.com", p7=95)],
                           ["--shared", "shared"])
        self.assertEqual(ranks, {"team-1": 1, "shared": 2})

    def test_loses_more_slack_per_hour_first(self):
        # a: 50 free in 10 h (5 per hour); b: 80 free in 100 h (0.8 per hour)
        self.freeze()
        ranks = self.ranks([acc(1, "team-b@example.com", p7=20, reset7=iso_in(100)),
                            acc(2, "team-a@example.com", p7=50, reset7=iso_in(10))])
        self.assertEqual(ranks, {"team-a": 1, "team-b": 2})

    def test_same_reset_more_free_first(self):
        ranks = self.ranks([acc(1, "team-1@example.com", p7=60), acc(2, "team-2@example.com", p7=10),
                            acc(3, "team-3@example.com", p7=30)])
        self.assertEqual(ranks, {"team-2": 1, "team-3": 2, "team-1": 3})


class WindowTest(DataTestCase):
    def one(self, **kw):
        return self.run_with([acc(1, "personal@example.com", **kw)])["accounts"][0]

    def test_expected_only_in_seven_day_with_reset(self):
        a = self.one(p5=10, reset5=FAR_FUTURE, p7=30, expected=25.4)
        self.assertEqual(a["sevenDay"]["expected"], 25)
        self.assertNotIn("expected", a["fiveHour"])

    def test_expected_null_without_resets_at(self):
        a = self.one(p7=30, reset7=None, expected=25)
        self.assertIsNone(a["sevenDay"]["expected"])
        self.assertIsNone(a["sevenDay"]["resetsAt"])
        self.assertIs(a["sevenDay"]["overPace"], False)

    def test_expected_null_when_ccswap_sends_none(self):
        a = self.one(p7=30)
        self.assertIsNone(a["sevenDay"]["expected"])
        self.assertIs(a["sevenDay"]["overPace"], False)

    def test_over_pace_margin_edge(self):
        self.assertIs(self.one(p7=45, expected=40)["sevenDay"]["overPace"], False)  # expected + 5
        self.assertIs(self.one(p7=46, expected=40)["sevenDay"]["overPace"], True)  # expected + 6
        self.assertIs(self.one(p7=10, expected=40)["sevenDay"]["overPace"], False)

    def test_five_hour_resets_at_null_without_window(self):
        a = self.one(p5=0, reset5=None, p7=1)
        self.assertEqual(a["fiveHour"], {"pct": 0, "resetsAt": None})

    def test_pct_rounded(self):
        a = self.one(p5=59.6, reset5=FAR_FUTURE, p7=0.4)
        self.assertEqual(a["fiveHour"]["pct"], 60)
        self.assertEqual(a["sevenDay"]["pct"], 0)


class LoginTest(DataTestCase):
    def login(self, value):
        return self.run_with([acc(1, "personal@example.com", login=value)])["accounts"][0]["login"]

    def test_valid_future_date(self):
        login = self.login(FAR_FUTURE)
        self.assertGreater(login["days"], 1000)
        self.assertIs(type(login["days"]), float)
        end = datetime.fromisoformat(login["expiresAt"].replace("Z", "+00:00"))
        self.assertEqual(end, datetime(2100, 1, 1, tzinfo=timezone.utc))

    def test_valid_past_date_is_negative(self):
        login = self.login("2000-01-01T00:00:00Z")
        self.assertLess(login["days"], 0)

    def test_date_with_offset(self):
        login = self.login("2100-01-01T03:00:00+03:00")
        end = datetime.fromisoformat(login["expiresAt"].replace("Z", "+00:00"))
        self.assertEqual(end, datetime(2100, 1, 1, tzinfo=timezone.utc))

    def test_invalid_date_is_null(self):
        self.assertIsNone(self.login("not-a-date"))

    def test_date_without_timezone_is_null(self):
        self.assertIsNone(self.login("2100-01-01T00:00:00"))

    def test_missing_is_null(self):
        self.assertIsNone(self.login(None))
        self.assertIsNone(self.login(""))


class CodexTest(DataTestCase):
    def test_absent_when_folder_empty(self):
        result = self.run_with([acc(1, "personal@example.com")])
        self.assertEqual([a["kind"] for a in result["accounts"]], ["claude"])

    def test_absent_when_folder_missing(self):
        os.environ["CCDECK_CODEX_SESSIONS"] = str(Path(self.sessions.name) / "nope")
        result = self.run_with([acc(1, "personal@example.com")])
        self.assertEqual([a["kind"] for a in result["accounts"]], ["claude"])

    def test_absent_without_rate_limits(self):
        self.write_codex(json.dumps({"timestamp": "2026-11-20T15:30:00Z", "payload": {"type": "message"}}))
        result = self.run_with([acc(1, "personal@example.com")])
        self.assertEqual([a["kind"] for a in result["accounts"]], ["claude"])

    def test_present_is_last_card(self):
        self.write_codex(self.codex_line({"used_percent": 42.4, "resets_at": FAR_FUTURE_EPOCH},
                                         {"used_percent": 7.6, "resets_at": FAR_FUTURE_EPOCH}))
        result = self.run_with([acc(2, "team-1@example.com"), acc(1, "shared@example.com")], ["--shared", "shared"])
        self.assertEqual([a["kind"] for a in result["accounts"]], ["claude", "claude", "codex"])
        codex = result["accounts"][-1]
        self.assertEqual(codex["name"], "Codex")
        self.assertNotIn("logo", codex)
        self.assertIs(codex["static"], True)
        self.assertIs(codex["active"], False)
        self.assertEqual(datetime.fromisoformat(codex["seenAt"].replace("Z", "+00:00")),
                         datetime(2026, 11, 20, 15, 30, tzinfo=timezone.utc))
        self.assertEqual(codex["fiveHour"]["pct"], 42)
        self.assertEqual(codex["sevenDay"]["pct"], 8)
        for window in (codex["fiveHour"], codex["sevenDay"]):
            end = datetime.fromisoformat(window["resetsAt"].replace("Z", "+00:00"))
            self.assertEqual(end, datetime(2100, 1, 1, tzinfo=timezone.utc))
        self.assertIsNone(codex["sevenDay"]["expected"])
        self.assertIs(codex["sevenDay"]["overPace"], False)

    def test_elapsed_window_is_zero_without_reset(self):
        self.write_codex(self.codex_line({"used_percent": 90, "resets_at": PAST_EPOCH},
                                         {"used_percent": 55, "resets_at": FAR_FUTURE_EPOCH}))
        codex = self.run_with([acc(1, "personal@example.com")])["accounts"][-1]
        self.assertEqual(codex["kind"], "codex")
        self.assertEqual(codex["fiveHour"], {"pct": 0, "resetsAt": None})
        self.assertEqual(codex["sevenDay"]["pct"], 55)

    def test_picks_last_event_in_file(self):
        first = self.codex_line({"used_percent": 10, "resets_at": FAR_FUTURE_EPOCH},
                                {"used_percent": 10, "resets_at": FAR_FUTURE_EPOCH})
        last = self.codex_line({"used_percent": 77, "resets_at": FAR_FUTURE_EPOCH},
                               {"used_percent": 20, "resets_at": FAR_FUTURE_EPOCH})
        self.write_codex(first + "\n" + last)
        codex = self.run_with([acc(1, "personal@example.com")])["accounts"][-1]
        self.assertEqual(codex["fiveHour"]["pct"], 77)

    def test_seen_at_null_without_timestamp(self):
        line = json.dumps({"payload": {"rate_limits": {"primary": {"used_percent": 5, "resets_at": FAR_FUTURE_EPOCH},
                                                       "secondary": {"used_percent": 5, "resets_at": FAR_FUTURE_EPOCH}}}})
        self.write_codex(line)
        codex = self.run_with([acc(1, "personal@example.com")])["accounts"][-1]
        self.assertIsNone(codex["seenAt"])


class ErrorTest(DataTestCase):
    def code(self, result):
        self.assertEqual(set(result), {"error"})
        self.assertEqual(set(result["error"]), {"code", "detail"})
        return result["error"]["code"]

    def with_list(self, list_result):
        fake = FakeCcswap([])
        fake.list_result = list_result
        return self.run_with([], fake=fake)

    def test_usage(self):
        for args in (["bogus"], ["switch"], ["switch", "not-an-email"], ["switch", "a@example.com", "x"],
                     ["--shared"], ["--bogus", "x"]):
            with self.subTest(args=args):
                result = self.run_with([acc(1, "a@example.com")], args)
                self.assertEqual(self.code(result), "usage")
                self.assertTrue(result["error"]["detail"])
                self.assertEqual(self.fake.switch_calls(), [])

    def test_ccswap_missing(self):
        result = self.with_list(FileNotFoundError("ccswap"))
        self.assertEqual(self.code(result), "ccswap_missing")
        self.assertIn("ccswap", result["error"]["detail"])

    def test_ccswap_failed_json_message(self):
        result = self.with_list(done(json.dumps({"error": {"message": "boom"}}), code=1))
        self.assertEqual(self.code(result), "ccswap_failed")
        self.assertEqual(result["error"]["detail"], "boom")

    def test_ccswap_failed_text(self):
        result = self.with_list(done("", "plain failure\n", code=2))
        self.assertEqual(self.code(result), "ccswap_failed")
        self.assertEqual(result["error"]["detail"], "plain failure")

    def test_invalid_json(self):
        self.assertEqual(self.code(self.with_list(done("not json"))), "ccswap_invalid_json")
        self.assertEqual(self.code(self.with_list(done(json.dumps({"other": 1})))), "ccswap_invalid_json")

    def test_claude_not_an_object(self):
        self.assertEqual(self.code(self.with_list(done(json.dumps({"claude": [1]})))), "ccswap_invalid_json")

    def test_schema_mismatch(self):
        fake = FakeCcswap([acc(1, "a@example.com")], schema=2)
        result = self.run_with([], fake=fake)
        self.assertEqual(self.code(result), "schema_mismatch")
        self.assertEqual(str(result["error"]["detail"]), "2")

    def test_no_accounts(self):
        result = self.run_with([])
        self.assertEqual(self.code(result), "no_accounts")
        self.assertEqual(result["error"]["detail"], "")

    def test_timeout(self):
        result = self.with_list(subprocess.TimeoutExpired(["ccswap"], 40))
        self.assertEqual(self.code(result), "timeout")
        self.assertEqual(result["error"]["detail"], "")

    def test_unexpected(self):
        # an account without e-mail is ccswap_invalid_json; unexpected is any other failure
        result = self.with_list(RuntimeError("boom"))
        self.assertEqual(self.code(result), "unexpected")
        self.assertEqual(result["error"]["detail"], "boom")


class SwitchTest(DataTestCase):
    def accounts(self):
        return [acc(1, "personal@example.com", True), acc(2, "team-1@example.com"), acc(3, "team-2@example.com")]

    def test_not_found(self):
        result = self.run_with(self.accounts(), ["switch", "ghost@example.com"])
        self.assertEqual(result, {"error": {"code": "not_found", "detail": "ghost@example.com"}})
        self.assertEqual(self.fake.switch_calls(), [])

    def test_already_active_does_not_switch(self):
        result = self.run_with(self.accounts(), ["switch", "personal@example.com"])
        self.assertEqual(self.fake.switch_calls(), [])
        self.assertEqual(result["switched"], "personal")
        self.assertEqual(len(self.claude(result)), 3)

    def test_success(self):
        result = self.run_with(self.accounts(), ["switch", "team-1@example.com"])
        self.assertNotIn("error", result)
        self.assertEqual(self.fake.switch_calls(), [("switch", "team-1@example.com", "--json")])
        self.assertEqual(result["switched"], "team-1")
        active = {a["name"]: a["active"] for a in self.claude(result)}
        self.assertEqual(active, {"personal": False, "team-1": True, "team-2": False})

    def test_success_with_different_case(self):
        result = self.run_with(self.accounts(), ["switch", "Team-1@Example.com"])
        self.assertEqual(result["switched"], "team-1")
        self.assertEqual(self.fake.switch_calls(), [("switch", "team-1@example.com", "--json")])

    def test_switch_failed(self):
        fake = FakeCcswap(self.accounts())
        fake.switch_result = done(json.dumps({"error": {"message": "locked"}}), code=1)
        result = self.run_with([], ["switch", "team-1@example.com"], fake=fake)
        self.assertEqual(result, {"error": {"code": "switch_failed", "detail": "locked"}})

    def test_switch_mismatch(self):
        fake = FakeCcswap(self.accounts())
        fake.switch_effective = False
        result = self.run_with([], ["switch", "team-1@example.com"], fake=fake)
        self.assertEqual(result, {"error": {"code": "switch_mismatch", "detail": ""}})
        self.assertEqual(len(fake.switch_calls()), 1)

    def test_switch_timeout(self):
        fake = FakeCcswap(self.accounts())
        fake.switch_result = None

        def slow(*args):
            if args[0] == "switch":
                raise subprocess.TimeoutExpired(["ccswap"], 40)
            return FakeCcswap.__call__(fake, *args)

        self.mod.ccswap = slow
        result = self.mod.execute(["switch", "team-1@example.com"])
        self.assertEqual(result["error"]["code"], "timeout")


class UnusableTest(DataTestCase):
    """An account that cannot be used (usageStatus not "ok", no 7-day usage, login expired) has free null and
    ranks after everything, after the shared ones too; rank stays a permutation 1..n."""

    def result(self, unusable, args=("--shared", "shared")):
        accounts = [unusable, acc(2, "shared@example.com", p7=0), acc(3, "team-1@example.com", p7=95)]
        result = self.run_with(accounts, list(args))
        self.assertNotIn("error", result, result.get("error"))
        return self.by_name(result)

    def check_last(self, unusable):
        cards = self.result(unusable)
        self.assertIsNone(cards["bad"]["free"])
        self.assertEqual({n: c["rank"] for n, c in cards.items()}, {"team-1": 1, "shared": 2, "bad": 3})

    def test_usage_status_not_ok(self):
        bad = acc(1, "bad@example.com", p5=0, p7=0)
        bad["usageStatus"] = "relogin_required"
        self.check_last(bad)

    def test_usage_null(self):
        bad = acc(1, "bad@example.com")
        bad["usage"] = None
        self.check_last(bad)

    def test_usage_null_with_status_ok(self):
        bad = acc(1, "bad@example.com")
        bad["usage"] = None
        bad["usageStatus"] = "ok"
        self.check_last(bad)

    def test_seven_day_missing(self):
        self.check_last(acc(1, "bad@example.com", p5=10, reset5=FAR_FUTURE, reset7=None))

    def test_seven_day_pct_null(self):
        self.check_last(acc(1, "bad@example.com", p5=10, p7=None, reset7=FAR_FUTURE))

    def test_login_expired(self):
        self.check_last(acc(1, "bad@example.com", p5=0, p7=0, login=PAST))

    def test_status_ok_is_usable(self):
        good = acc(1, "good@example.com", p5=0, p7=0)
        good["usageStatus"] = "ok"
        cards = self.result(good)
        self.assertEqual(cards["good"]["free"], 100)
        self.assertEqual(cards["good"]["rank"], 1)

    def test_without_usage_status_uses_usage(self):
        # old ccswap format, without usageStatus: the usage decides
        cards = self.result(acc(1, "good@example.com", p5=0, p7=0))
        self.assertEqual(cards["good"]["free"], 100)
        self.assertEqual(cards["good"]["rank"], 1)

    def test_several_unusable_keep_permutation(self):
        bad1 = acc(1, "bad-1@example.com", p7=0)
        bad1["usageStatus"] = "relogin_required"
        bad2 = acc(2, "bad-2@example.com")
        bad2["usage"] = None
        result = self.run_with([bad1, bad2, acc(3, "team-1@example.com", p7=50), acc(4, "shared@example.com", p7=0)],
                               ["--shared", "shared"])
        ranks = {a["name"]: a["rank"] for a in self.claude(result)}
        self.assertEqual(sorted(ranks.values()), [1, 2, 3, 4])
        self.assertEqual((ranks["team-1"], ranks["shared"]), (1, 2))
        self.assertEqual({ranks["bad-1"], ranks["bad-2"]}, {3, 4})

    def test_card_order_does_not_change(self):
        # the cards stay in the ccswap number order (shared last); only the rank moves
        bad = acc(1, "bad@example.com", p7=0)
        bad["usageStatus"] = "relogin_required"
        result = self.run_with([acc(2, "team-1@example.com", p7=10), bad])
        self.assertEqual([a["number"] for a in self.claude(result)], [1, 2])


class PctTest(DataTestCase):
    """pct limited to 0..100; pct that is not a number is null."""

    def one(self, **kw):
        result = self.run_with([acc(1, "personal@example.com", **kw)])
        self.assertNotIn("error", result, result.get("error"))
        return result["accounts"][0]

    def test_pct_above_100(self):
        a = self.one(p5=150, reset5=FAR_FUTURE, p7=130)
        self.assertEqual(a["fiveHour"]["pct"], 100)
        self.assertEqual(a["sevenDay"]["pct"], 100)
        self.assertEqual(a["free"], 0)

    def test_pct_below_0(self):
        a = self.one(p5=-5, reset5=FAR_FUTURE, p7=-20)
        self.assertEqual(a["fiveHour"]["pct"], 0)
        self.assertEqual(a["sevenDay"]["pct"], 0)
        self.assertEqual(a["free"], 100)

    def test_pct_text_is_null(self):
        a = self.one(p5="40", reset5=FAR_FUTURE, p7="30")
        self.assertIsNone(a["fiveHour"]["pct"])
        self.assertIsNone(a["sevenDay"]["pct"])
        self.assertIsNone(a["free"])

    def test_pct_not_finite_is_null(self):
        a = self.one(p5=float("nan"), reset5=FAR_FUTURE, p7=float("inf"), expected=float("-inf"))
        self.assertIsNone(a["fiveHour"]["pct"])
        self.assertIsNone(a["sevenDay"]["pct"])
        self.assertIsNone(a["sevenDay"]["expected"])
        self.assertIsNone(a["free"])


class DuplicateNumberTest(DataTestCase):
    def test_repeated_number_keeps_both_accounts(self):
        # the position is by account index, not by number
        result = self.run_with([acc(1, "team-1@example.com", p7=10), acc(1, "team-2@example.com", p7=50)])
        self.assertNotIn("error", result, result.get("error"))
        ranks = {a["name"]: a["rank"] for a in self.claude(result)}
        self.assertEqual(ranks, {"team-1": 1, "team-2": 2})


class HighUsageEdgeTest(DataTestCase):
    """80% (>=) goes to the end, 79% does not; in 5 hours and in 7 days. In each case the account near 80 would be
    first by the slack per hour (reset in 1 h) if the 80% rule did not hold."""

    def first(self, near):
        self.freeze()
        far = acc(2, "far@example.com", p5=0, p7=10, reset7=FAR_FUTURE)
        result = self.run_with([near, far])
        self.assertNotIn("error", result, result.get("error"))
        return next(a["name"] for a in self.claude(result) if a["rank"] == 1)

    def test_seven_day_80_goes_to_the_end(self):
        self.assertEqual(self.first(acc(1, "near@example.com", p5=0, p7=80, reset7=iso_in(1))), "far")

    def test_seven_day_79_stays(self):
        self.assertEqual(self.first(acc(1, "near@example.com", p5=0, p7=79, reset7=iso_in(1))), "near")

    def test_five_hour_80_goes_to_the_end(self):
        self.assertEqual(self.first(acc(1, "near@example.com", p5=80, reset5=iso_in(1), p7=0, reset7=iso_in(1))),
                         "far")

    def test_five_hour_79_stays(self):
        self.assertEqual(self.first(acc(1, "near@example.com", p5=79, reset5=iso_in(1), p7=0, reset7=iso_in(1))),
                         "near")


class ResetDateTest(DataTestCase):
    """Invalid or timezone-less resetsAt becomes null (5 hours and 7 days), the card goes on; resetsAt normalized
    to UTC with Z; a reset already past closes the window."""

    def one(self, **kw):
        result = self.run_with([acc(1, "personal@example.com", **kw)])
        self.assertNotIn("error", result, result.get("error"))
        return result["accounts"][0]

    def test_invalid_five_hour(self):
        for value in ("not-a-date", "soon", "2100-01-01T00:00:00"):
            with self.subTest(value=value):
                a = self.one(p5=40, reset5=value, p7=10)
                self.assertIsNone(a["fiveHour"]["resetsAt"])

    def test_invalid_seven_day(self):
        for value in ("not-a-date", "2100-01-01T00:00:00"):
            with self.subTest(value=value):
                a = self.one(p7=40, reset7=value, expected=10)
                self.assertIsNone(a["sevenDay"]["resetsAt"])
                self.assertIsNone(a["sevenDay"]["expected"])
                self.assertIs(a["sevenDay"]["overPace"], False)

    def test_invalid_date_keeps_the_other_accounts(self):
        result = self.run_with([acc(1, "team-1@example.com", p7=40, reset7="not-a-date"),
                                acc(2, "team-2@example.com", p7=10)])
        self.assertNotIn("error", result, result.get("error"))
        self.assertEqual(len(self.claude(result)), 2)

    def test_resets_at_normalized_to_utc_z(self):
        a = self.one(p5=10, reset5="2100-01-01T03:00:00.123456+03:00", p7=10,
                     reset7="2100-01-02T00:00:00.5+00:00")
        self.assertEqual(a["fiveHour"]["resetsAt"], "2100-01-01T00:00:00Z")
        self.assertEqual(a["sevenDay"]["resetsAt"], "2100-01-02T00:00:00Z")

    def test_past_five_hour_reset_closes_the_window(self):
        a = self.one(p5=90, reset5=PAST, p7=10)
        self.assertEqual(a["fiveHour"], {"pct": 0, "resetsAt": None})

    def test_past_seven_day_reset_closes_the_window(self):
        a = self.one(p7=95, reset7=PAST, expected=90)
        self.assertEqual(a["sevenDay"], {"pct": 0, "resetsAt": None, "expected": None, "overPace": False})
        self.assertEqual(a["free"], 100)

    def test_reset_equal_to_now_closes_the_window(self):
        self.freeze()
        a = self.one(p5=90, reset5=iso_in(0), p7=95, reset7=iso_in(0), expected=90)
        self.assertEqual(a["fiveHour"], {"pct": 0, "resetsAt": None})
        self.assertEqual(a["sevenDay"], {"pct": 0, "resetsAt": None, "expected": None, "overPace": False})

    def test_past_reset_does_not_count_as_high_usage(self):
        # team-2 had 95% in a week that already turned over: now it is 0%, ahead of team-1 at 50%
        result = self.run_with([acc(1, "team-1@example.com", p7=50), acc(2, "team-2@example.com", p7=95, reset7=PAST)])
        ranks = {a["name"]: a["rank"] for a in self.claude(result)}
        self.assertEqual(ranks, {"team-2": 1, "team-1": 2})


class LoginClockTest(DataTestCase):
    """With the clock fixed, the exact days."""

    def login(self, value):
        self.freeze()
        return self.run_with([acc(1, "personal@example.com", p7=0, login=value)])["accounts"][0]["login"]

    def test_36_hours_is_1_5_days(self):
        login = self.login(iso_in(36))
        self.assertEqual(login, {"days": 1.5, "expiresAt": iso_in(36)})

    def test_12_hours_ago_is_minus_0_5(self):
        self.assertEqual(self.login(iso_in(-12))["days"], -0.5)

    def test_rounded_to_2_places(self):
        # 10 minutes = 0.006944... days
        self.assertEqual(self.login(iso_in(1 / 6))["days"], 0.01)


class AccountValidationTest(DataTestCase):
    """A required field that is not valid is ccswap_invalid_json with the path of the field (without the
    value); an optional field of the wrong type is taken as missing."""

    def invalid(self, accounts):
        result = self.run_with(accounts)
        self.assertEqual(set(result), {"error"}, result)
        self.assertEqual(result["error"]["code"], "ccswap_invalid_json")
        return result["error"]["detail"]

    def test_email_missing(self):
        self.assertEqual(self.invalid([{"number": 1, "active": False}]), "accounts[0].email")

    def test_email_not_an_email(self):
        detail = self.invalid([acc(1, "team-1@example.com"), acc(2, "not an e-mail")])
        self.assertEqual(detail, "accounts[1].email")
        self.assertNotIn("not an e-mail", detail)

    def test_email_not_text(self):
        bad = acc(1, "team-1@example.com")
        bad["email"] = 42
        self.assertEqual(self.invalid([bad]), "accounts[0].email")

    def test_number_invalid(self):
        for value in (None, "1", True, 1.5):
            with self.subTest(value=value):
                bad = acc(1, "team-1@example.com")
                bad["number"] = value
                self.assertEqual(self.invalid([acc(2, "team-2@example.com"), bad]), "accounts[1].number")

    def test_number_missing(self):
        bad = acc(1, "team-1@example.com")
        del bad["number"]
        self.assertEqual(self.invalid([bad]), "accounts[0].number")

    def test_accounts_not_a_list(self):
        fake = FakeCcswap([])
        fake.list_result = done(json.dumps({"claude": {"schemaVersion": 1,
                                                       "accounts": {"a": acc(1, "team-1@example.com")}}}))
        result = self.run_with([], fake=fake)
        self.assertEqual(result, {"error": {"code": "ccswap_invalid_json", "detail": ""}})

    def test_account_not_an_object(self):
        self.assertTrue(self.invalid([acc(1, "team-1@example.com"), 5]).startswith("accounts[1]"))

    def optional(self, **fields):
        good = acc(1, "team-1@example.com", p5=10, reset5=FAR_FUTURE, p7=20, expected=10)
        good.update(fields)
        result = self.run_with([good])
        self.assertNotIn("error", result, result.get("error"))
        return result["accounts"][0]

    def test_usage_text_is_missing(self):
        a = self.optional(usage="full")
        self.assertEqual(a["fiveHour"], {"pct": None, "resetsAt": None})
        self.assertIsNone(a["sevenDay"]["pct"])
        self.assertIsNone(a["free"])

    def test_window_text_is_missing(self):
        a = self.optional(usage={"fiveHour": "x", "sevenDay": {"pct": 20, "resetsAt": FAR_FUTURE}})
        self.assertEqual(a["fiveHour"], {"pct": None, "resetsAt": None})
        self.assertEqual(a["sevenDay"]["pct"], 20)

    def test_resets_at_not_text_is_missing(self):
        a = self.optional(usage={"fiveHour": {"pct": 10, "resetsAt": 123},
                                 "sevenDay": {"pct": 20, "resetsAt": ["x"], "expectedPct": 10}})
        self.assertIsNone(a["fiveHour"]["resetsAt"])
        self.assertIsNone(a["sevenDay"]["resetsAt"])

    def test_expected_text_is_missing(self):
        a = self.optional(usage={"sevenDay": {"pct": 20, "resetsAt": FAR_FUTURE, "expectedPct": "10"}})
        self.assertIsNone(a["sevenDay"]["expected"])
        self.assertIs(a["sevenDay"]["overPace"], False)

    def test_active_not_bool_is_missing(self):
        self.assertIs(self.optional(active="yes")["active"], False)

    def test_login_not_text_is_missing(self):
        self.assertIsNone(self.optional(loginExpiresAt=4102444800)["login"])


class DetailTest(DataTestCase):
    """The detail is the last line that is not empty, up to 200 characters."""

    TRACEBACK = "Traceback (most recent call last):\n  File \"ccswap\", line 1\nRuntimeError: locked\n\n"

    def detail(self, result, code):
        self.assertEqual(result["error"]["code"], code)
        return result["error"]["detail"]

    def with_list(self, list_result):
        fake = FakeCcswap([])
        fake.list_result = list_result
        return self.run_with([], fake=fake)

    def test_ccswap_failed_last_line(self):
        self.assertEqual(self.detail(self.with_list(done("", self.TRACEBACK, code=1)), "ccswap_failed"),
                         "RuntimeError: locked")

    def test_ccswap_failed_json_message_last_line(self):
        result = self.with_list(done(json.dumps({"error": {"message": "first\nsecond"}}), code=1))
        self.assertEqual(self.detail(result, "ccswap_failed"), "second")

    def test_switch_failed_last_line(self):
        fake = FakeCcswap([acc(1, "personal@example.com", True), acc(2, "team-1@example.com")])
        fake.switch_result = done("", self.TRACEBACK, code=1)
        result = self.run_with([], ["switch", "team-1@example.com"], fake=fake)
        self.assertEqual(self.detail(result, "switch_failed"), "RuntimeError: locked")

    def test_unexpected_last_line(self):
        self.assertEqual(self.detail(self.with_list(RuntimeError("first\n\nsecond line\n")), "unexpected"),
                         "second line")

    def test_long_detail_cut_to_200(self):
        line = "x" * 150 + "y" * 350
        detail = self.detail(self.with_list(done("", "first\n" + line + "\n", code=1)), "ccswap_failed")
        self.assertLessEqual(len(detail), 200)
        self.assertTrue(detail.startswith("x" * 150), detail)


class ArgsTest(DataTestCase):
    def test_email_starting_with_dash_is_usage(self):
        # it would reach ccswap as an option
        accounts = [acc(1, "personal@example.com", True), acc(2, "-team@example.com")]
        result = self.run_with(accounts, ["switch", "-team@example.com"])
        self.assertEqual(result.get("error", {}).get("code"), "usage", result)
        self.assertEqual(self.fake.switch_calls(), [])

    def test_shared_after_switch_is_usage(self):
        # the order is fixed, [--shared LIST] [switch EMAIL]
        accounts = [acc(1, "personal@example.com", True), acc(2, "team-1@example.com")]
        result = self.run_with(accounts, ["switch", "team-1@example.com", "--shared", "personal"])
        self.assertEqual(result["error"]["code"], "usage")
        self.assertEqual(self.fake.switch_calls(), [])


class CallSequenceTest(DataTestCase):
    """list, switch, list; and the time limit of each ccswap call (list 40 s, switch 90 s)."""

    def accounts(self):
        return [acc(1, "personal@example.com", True), acc(2, "team-1@example.com")]

    def test_switch_is_list_switch_list(self):
        result = self.run_with(self.accounts(), ["--shared", "personal", "switch", "team-1@example.com"])
        self.assertNotIn("error", result, result.get("error"))
        self.assertEqual(self.fake.calls, [("list", "--json"), ("switch", "team-1@example.com", "--json"),
                                           ("list", "--json")])

    def test_already_active_is_list_list(self):
        self.run_with(self.accounts(), ["switch", "personal@example.com"])
        self.assertEqual(self.fake.calls, [("list", "--json"), ("list", "--json")])

    def test_read_is_one_list(self):
        self.run_with(self.accounts())
        self.assertEqual(self.fake.calls, [("list", "--json")])

    def test_timeout_of_each_call(self):
        with mock.patch.object(self.mod.subprocess, "run", return_value=done()) as run:
            self.mod.ccswap("list", "--json")
            self.mod.ccswap("switch", "team-1@example.com", "--json")
        (list_args, list_kw), (switch_args, switch_kw) = run.call_args_list
        self.assertEqual(list_args[0][:2], ["ccswap", "list"])
        self.assertEqual(list_kw["timeout"], 40)
        self.assertEqual(switch_args[0][:2], ["ccswap", "switch"])
        self.assertEqual(switch_kw["timeout"], 90)

    def test_high_pct_constant(self):
        # the 80% of the ranking in one constant
        self.assertEqual(getattr(self.mod, "HIGH_PCT", None), 80)


class QmlLimitsTest(DataTestCase):
    """The limits of main.qml (readonly properties passed to logic.js) and the 80% of the script are the same."""

    def limits(self):
        text = (SCRIPT.parent.parent / "ui" / "main.qml").read_text(encoding="utf-8")
        return {name: int(value) for name, value in
                re.findall(r"^\s*readonly property int (highPct|midPct|loginWarnDays|loginAlertDays): (\d+)\s*$",
                           text, re.MULTILINE)}

    def test_values(self):
        self.assertEqual(self.limits(), {"highPct": 80, "midPct": 60, "loginWarnDays": 7, "loginAlertDays": 2})

    def test_high_pct_matches_the_script(self):
        self.assertEqual(self.limits().get("highPct"), self.mod.HIGH_PCT)


class QmlBindingsTest(unittest.TestCase):
    """main.qml binds every required property of CardGrid and Header to the property of the same name of root, and
    CardGrid binds every required property of AccountCard to its own property of the same name; the signals reach the
    actions (a click on a card: AccountCard.activate -> CardGrid.activate -> root.switchAccount)."""

    UI = SCRIPT.parent.parent / "ui"

    def block(self, component, file="main.qml"):
        """Text of the "<component> {" block of file, up to its closing brace."""
        text = (self.UI / file).read_text(encoding="utf-8")
        match = re.search(rf"^\s*(?:delegate: )?{component} \{{", text, re.MULTILINE)
        self.assertIsNotNone(match, f"{component} not found in {file}")
        depth, i = 0, match.end() - 1
        while True:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            if depth == 0:
                return text[match.end():i]
            i += 1

    def required(self, component):
        """Required properties of the root object of the file (indent 4; the inline components are deeper)."""
        path = self.UI / f"{component}.qml"
        self.assertTrue(path.exists(), f"{path.name} does not exist")
        text = path.read_text(encoding="utf-8")
        return [name for name in re.findall(r"^    required property \w+ (\w+)", text, re.MULTILINE)
                if name != "modelData"]

    def root_id(self, file):
        """The id of the root object of file (indent 4)."""
        match = re.search(r"^    id: (\w+)\s*$", (self.UI / file).read_text(encoding="utf-8"), re.MULTILINE)
        self.assertIsNotNone(match, f"the root of {file} has no id")
        return match.group(1)

    def check(self, component, file="main.qml", owner="root"):
        block = self.block(component, file)
        names = self.required(component)
        self.assertTrue(names, component)
        for name in names:
            with self.subTest(component=component, property=name):
                self.assertRegex(block, rf"(?m)^\s*{name}: {owner}\.{name}\s*$")

    def test_card_grid(self):
        self.check("CardGrid")
        self.assertRegex(self.block("CardGrid"), r"(?m)^\s*onActivate: account => root\.switchAccount\(account\)\s*$")

    def test_account_card(self):
        # the cards are drawn by CardGrid (main.qml has no AccountCard of its own)
        self.assertNotRegex((self.UI / "main.qml").read_text(encoding="utf-8"), r"(?m)^\s*(?:delegate: )?AccountCard \{")
        owner = self.root_id("CardGrid.qml")
        self.check("AccountCard", "CardGrid.qml", owner)
        self.assertRegex(self.block("AccountCard", "CardGrid.qml"),
                         rf"(?m)^\s*onActivate: account => {owner}\.activate\(account\)\s*$")

    def test_header(self):
        self.check("Header")
        self.assertRegex(self.block("Header"), r"(?m)^\s*onRefreshRequested: root\.refresh\(\)\s*$")


class CodexDefectTest(DataTestCase):
    """A defect in the Codex sessions never becomes an error; the Claude accounts go on."""

    GOOD = {"used_percent": 30, "resets_at": FAR_FUTURE_EPOCH}

    def run_codex(self, *lines, name="rollout.jsonl"):
        self.write_codex("\n".join(lines), name=name)
        result = self.run_with([acc(1, "personal@example.com", p7=0)])
        self.no_error(result)
        return self.codex(result)

    def five_hour(self, primary):
        """fiveHour of the Codex card with this primary (the secondary is valid)."""
        codex = self.run_codex(self.codex_line(primary, self.GOOD))
        self.assertIsNotNone(codex)
        return codex["fiveHour"]

    def test_broken_link(self):
        folder = Path(self.sessions.name) / "2100/01/02"
        folder.mkdir(parents=True)
        os.symlink(folder / "missing.jsonl", folder / "broken.jsonl")
        codex = self.run_codex(self.codex_line(self.GOOD, self.GOOD))
        self.assertIsNotNone(codex)  # the valid file is still read
        self.assertEqual(codex["fiveHour"]["pct"], 30)

    def test_rate_limits_list(self):
        line = json.dumps({"timestamp": "2026-11-20T15:30:00Z", "payload": {"rate_limits": [1, 2]}})
        self.assertIsNone(self.run_codex(line))

    def test_rate_limits_null(self):
        line = json.dumps({"timestamp": "2026-11-20T15:30:00Z", "payload": {"rate_limits": None}})
        self.assertIsNone(self.run_codex(line))

    def test_primary_text(self):
        codex = self.run_codex(self.codex_line("abc", self.GOOD))
        if codex is not None:
            self.assertEqual(codex["fiveHour"], {"pct": None, "resetsAt": None})

    def test_primary_missing(self):
        line = json.dumps({"timestamp": "2026-11-20T15:30:00Z", "payload": {"rate_limits": {"secondary": self.GOOD}}})
        codex = self.run_codex(line)
        self.assertEqual(codex["fiveHour"], {"pct": None, "resetsAt": None})
        self.assertEqual(codex["sevenDay"]["pct"], 30)

    def test_used_percent_text(self):
        self.assertIsNone(self.five_hour({"used_percent": "42", "resets_at": FAR_FUTURE_EPOCH})["pct"])

    def test_used_percent_null(self):
        self.assertIsNone(self.five_hour({"used_percent": None, "resets_at": FAR_FUTURE_EPOCH})["pct"])

    def test_used_percent_bool(self):
        self.assertIsNone(self.five_hour({"used_percent": True, "resets_at": FAR_FUTURE_EPOCH})["pct"])

    def test_resets_at_text(self):
        self.assertEqual(self.five_hour({"used_percent": 40, "resets_at": "2100-01-01"}),
                         {"pct": None, "resetsAt": None})

    def test_resets_at_in_milliseconds(self):
        # not guessed as milliseconds: out of range
        self.assertEqual(self.five_hour({"used_percent": 40, "resets_at": NOW_EPOCH * 1000 + 3600000}),
                         {"pct": None, "resetsAt": None})

    def test_used_percent_not_finite(self):
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value):
                self.assertEqual(self.five_hour({"used_percent": value, "resets_at": FAR_FUTURE_EPOCH}),
                                 {"pct": None, "resetsAt": None})

    def test_resets_at_not_finite(self):
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value):
                self.assertEqual(self.five_hour({"used_percent": 40, "resets_at": value}),
                                 {"pct": None, "resetsAt": None})

    def test_resets_at_missing(self):
        # without a reset there is no way to know if the usage still holds
        self.assertEqual(self.five_hour({"used_percent": 40}), {"pct": None, "resetsAt": None})

    def test_resets_at_equal_to_now(self):
        self.freeze()
        self.assertEqual(self.five_hour({"used_percent": 90, "resets_at": NOW_EPOCH}), {"pct": 0, "resetsAt": None})

    def test_resets_at_after_now(self):
        self.freeze()
        window = self.five_hour({"used_percent": 90, "resets_at": NOW_EPOCH + 60})
        self.assertEqual(window, {"pct": 90, "resetsAt": "2026-11-28T12:01:00Z"})

    def test_deeply_nested_json(self):
        line = '{"payload": {"rate_limits": ' + "[" * 100000 + "]" * 100000 + "}}"
        self.run_codex(line)

    def test_unreadable_file(self):
        if os.geteuid() == 0:
            self.skipTest("root reads any file")
        self.write_codex(self.codex_line(self.GOOD, self.GOOD), name="old.jsonl")
        os.utime(Path(self.sessions.name) / "2100/01/01/old.jsonl", (1000, 1000))
        self.write_codex(self.codex_line({"used_percent": 99, "resets_at": FAR_FUTURE_EPOCH}, self.GOOD),
                         name="new.jsonl")
        unreadable = Path(self.sessions.name) / "2100/01/01/new.jsonl"
        unreadable.chmod(0)
        self.addCleanup(unreadable.chmod, 0o600)
        result = self.run_with([acc(1, "personal@example.com", p7=0)])
        self.no_error(result)
        self.assertEqual(self.codex(result)["fiveHour"]["pct"], 30)

    def write_many(self, count, with_data):
        """count session files, the newest first in mtime; with_data: index (0 = newest) of the one with limits."""
        for i in range(count):
            line = self.codex_line(self.GOOD, self.GOOD) if i == with_data else json.dumps({"payload": {}})
            self.write_codex(line, name=f"s{i}.jsonl")
            os.utime(Path(self.sessions.name) / f"2100/01/01/s{i}.jsonl", (2000000 - i * 1000,) * 2)

    def test_only_the_5_newest_files(self):
        self.write_many(6, with_data=5)
        result = self.run_with([acc(1, "personal@example.com", p7=0)])
        self.no_error(result)
        self.assertIsNone(self.codex(result))

    def test_fifth_newest_file_is_read(self):
        self.write_many(6, with_data=4)
        result = self.run_with([acc(1, "personal@example.com", p7=0)])
        self.assertIsNotNone(self.codex(result))

    def test_only_the_last_megabyte(self):
        # limits before the last megabyte are not read: the cut falls exactly at the start of the JSON of a line with
        # the limits (after filler lines and a prefix), so only a read that drops the first, cut line skips it
        megabyte = 1024 * 1024
        limits = self.codex_line(self.GOOD, self.GOOD)
        message = json.dumps({"payload": {"type": "message", "text": "z" * 1000}})
        before = "\n".join([message] * 300)
        # after the limits: exactly one megabyte with the line break of the limits and the last one of the file
        size = megabyte - len(limits) - 2
        after = [message] * (size // (len(message) + 1))
        after.append("z" * (size - len("\n".join(after)) - 1))
        content = "\n".join([before, "x" * 100 + limits] + after)
        self.assertEqual(len(content) + 1 - megabyte, len(before) + 1 + 100)  # the cut point
        self.assertIsNone(self.run_codex(content))

    def test_limits_at_the_end_of_a_big_file(self):
        filler = "\n".join([json.dumps({"payload": {"type": "message", "text": "z" * 1000}})] * 1500)
        codex = self.run_codex(filler, self.codex_line(self.GOOD, self.GOOD))
        self.assertEqual(codex["fiveHour"]["pct"], 30)


# the Kiro card as the fake kiro-cli gives it in the "ok" mode (renewal 2026-12-01, after NOW)
KIRO_CREDITS = {"used": 1819.81, "limit": 10000, "pct": 18, "resetsOn": "2026-12-01"}
# a card kept in the cache, different from the fake, to tell a cached card from a new read
CACHED = {"plan": "KIRO PRO", "credits": {"used": 500.5, "limit": 1000, "pct": 50, "resetsOn": "2026-12-01"}}
KIRO_KEYS = {"kind", "name", "static", "active", "plan", "readAt", "credits", "problem"}
CACHE_KEYS = {"version", "triedAt", "readAt", "status", "card", "problem"}


def iso_at(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def credit(**fields):
    """data of a getUsage reply with one CREDIT item; fields replace those of the item."""
    item = {"resourceType": "CREDIT", "displayName": "Credits", "used": 1819.81, "limit": 10000, "percentage": 18,
            "hasLimit": True, "currency": "USD"}
    item.update(fields)
    return {"planName": "KIRO POWER", "billingCycleReset": "2026-12-01", "usageBreakdowns": [item]}


def alive(pid):
    """The process exists and is not a zombie (a zombie has already stopped)."""
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return state != "Z"


class KiroTestCase(DataTestCase):
    """The script with the fake kiro-cli (tests/fake_kiro.py), the clock at NOW and the cache of the test."""

    def setUp(self):
        super().setUp()
        self.freeze()
        self.logs = tempfile.TemporaryDirectory()
        self.addCleanup(self.logs.cleanup)
        self.log = Path(self.logs.name) / "kiro.log"

    @property
    def cache_dir(self):
        return Path(self.cache_home.name) / "ccdeck"

    @property
    def cache_file(self):
        return self.cache_dir / "kiro.json"

    def require(self, name):
        """A name of the specification at the top of this file; fails (not an error) while it does not exist."""
        if not hasattr(self.mod, name):
            self.fail(f"ccdeck_data.{name} does not exist")
        return getattr(self.mod, name)

    def lower(self, name, value):
        """Patches the constant name of the module (KIRO_TIMEOUT, KIRO_KILL_WAIT) for this test."""
        self.require(name)
        patcher = mock.patch.object(self.mod, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def use_kiro(self, mode="ok", data=None, message=None, ignore_term=False):
        """Points CCDECK_KIRO_COMMAND to the fake kiro-cli in this mode."""
        os.environ.update({"CCDECK_KIRO_COMMAND": shlex.join([sys.executable, "-I", str(FAKE_KIRO)]),
                           "FAKE_KIRO_MODE": mode, "FAKE_KIRO_LOG": str(self.log)})
        for key, value in (("FAKE_KIRO_DATA", data and json.dumps(data)), ("FAKE_KIRO_MESSAGE", message),
                           ("FAKE_KIRO_IGNORE_TERM", "1" if ignore_term else None)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def read(self, args=None):
        """execute() with one Claude account; no error."""
        result = self.run_with([acc(1, "personal@example.com", True, p7=10), acc(2, "team-1@example.com", p7=20)],
                               args)
        self.no_error(result)
        return result

    def kiro(self, result):
        """The Kiro card, or None."""
        return next((a for a in result["accounts"] if a["kind"] == "kiro"), None)

    def card(self, args=None):
        """The Kiro card of a read; fails without one."""
        kiro = self.kiro(self.read(args))
        self.assertIsNotNone(kiro, "no Kiro card")
        return kiro

    def entries(self):
        """What the fake kiro-cli logged, one dict per line ([] when it never ran)."""
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def runs(self):
        """How many times the fake kiro-cli started."""
        return sum(1 for e in self.entries() if "argv" in e)

    def methods(self):
        return [e["method"] for e in self.entries() if "method" in e]

    def write_cache(self, minutes_ago, status="ok", card=CACHED, read_minutes_ago=None, problem=None, version=1):
        """A cache tried so many minutes before NOW; readAt read_minutes_ago (default: the same) when there is a
        card."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        read = minutes_ago if read_minutes_ago is None else read_minutes_ago
        entry = {"version": version, "triedAt": iso_at(NOW - timedelta(minutes=minutes_ago)),
                 "readAt": iso_at(NOW - timedelta(minutes=read)) if card else None,
                 "status": status, "card": card, "problem": problem}
        self.cache_file.write_text(json.dumps(entry), encoding="utf-8")
        return entry

    def cache(self):
        return json.loads(self.cache_file.read_text(encoding="utf-8"))


class KiroTest(KiroTestCase):
    """The Kiro card from a read of kiro-cli (fake): fields, order, messages and values."""

    def test_card_fields_and_types(self):
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(set(kiro), KIRO_KEYS)
        self.assertEqual(kiro["name"], "Kiro")
        self.assertIs(kiro["static"], True)
        self.assertIs(kiro["active"], False)
        self.assertEqual(kiro["plan"], "KIRO POWER")
        self.assertEqual(kiro["readAt"], "2026-11-28T12:00:00Z")  # the clock of the read
        self.assertEqual(kiro["credits"], KIRO_CREDITS)
        self.assertEqual(set(kiro["credits"]), {"used", "limit", "pct", "resetsOn"})
        self.assertIs(type(kiro["credits"]["pct"]), int)
        self.assertIsNone(kiro["problem"])
        self.assertNotIn("logo", kiro)

    def test_last_card_after_codex(self):
        self.write_codex(self.codex_line({"used_percent": 10, "resets_at": FAR_FUTURE_EPOCH},
                                         {"used_percent": 20, "resets_at": FAR_FUTURE_EPOCH}))
        self.use_kiro("ok")
        result = self.read()
        self.assertEqual([a["kind"] for a in result["accounts"]], ["claude", "claude", "codex", "kiro"])

    def test_last_card_without_codex(self):
        self.use_kiro("ok")
        self.assertEqual([a["kind"] for a in self.read()["accounts"]], ["claude", "claude", "kiro"])

    def test_claude_accounts_do_not_change(self):
        without = self.read()
        self.use_kiro("ok")
        self.assertEqual(self.claude(self.read()), self.claude(without))

    def test_command_arguments_and_folder(self):
        self.use_kiro("ok")
        self.card()
        start = next(e for e in self.entries() if "argv" in e)
        self.assertEqual(start["argv"], ["acp", "--agent-engine", "v3"])
        self.assertEqual(Path(start["cwd"]).resolve(), self.cache_dir.resolve())

    def test_only_initialize_then_get_usage(self):
        self.use_kiro("ok")
        self.card()
        messages = [e for e in self.entries() if "method" in e]
        self.assertEqual([m["method"] for m in messages], ["initialize", "_kiro/account/getUsage"])
        init, usage = messages
        self.assertEqual(init["id"], 1)
        self.assertEqual(init["params"]["protocolVersion"], 1)
        self.assertEqual(init["params"]["clientCapabilities"], {})
        self.assertEqual(init["params"]["clientInfo"]["name"], "ccdeck")
        self.assertIsInstance(init["params"]["clientInfo"]["version"], str)
        self.assertEqual(usage["id"], 2)
        self.assertEqual(usage["params"], {})
        self.assertIs(usage["afterInit"], True)  # sent only after the reply to initialize

    def test_waits_for_the_reply_to_initialize(self):
        # the reply to initialize comes 0.6 s late; a getUsage sent before it gets an authentication error
        self.use_kiro("slow_init")
        kiro = self.card()
        self.assertIsNone(kiro["problem"])
        self.assertEqual(kiro["credits"], KIRO_CREDITS)
        self.assertEqual(self.methods(), ["initialize", "_kiro/account/getUsage"])
        self.assertTrue(all(e["afterInit"] for e in self.entries() if e.get("method") == "_kiro/account/getUsage"))

    def test_never_sends_a_prompt(self):
        for mode in ("ok", "rpc_error", "no_data", "garbage"):
            with self.subTest(mode=mode):
                self.log.unlink(missing_ok=True)
                self.cache_file.unlink(missing_ok=True)
                self.use_kiro(mode)
                self.read()
                self.assertTrue(self.methods(), "the fake kiro-cli was not called")
                self.assertTrue(set(self.methods()) <= {"initialize", "_kiro/account/getUsage"}, self.methods())
                self.assertFalse([m for m in self.methods() if m.startswith("session/")])

    def test_ignores_lines_that_are_not_replies(self):
        # text, an empty line, notifications and a reply to another id before each reply
        self.use_kiro("garbage")
        kiro = self.card()
        self.assertIsNone(kiro["problem"])
        self.assertEqual(kiro["credits"], KIRO_CREDITS)

    def test_pct_from_used_and_limit(self):
        # 1870 of 10000 is 18.7 -> 19, not the 18 that the server rounded
        self.use_kiro("ok", data=credit(used=1870, percentage=18))
        self.assertEqual(self.card()["credits"]["pct"], 19)

    def test_pct_limited_to_100(self):
        self.use_kiro("ok", data=credit(used=12000.5, percentage=120))
        self.assertEqual(self.card()["credits"]["pct"], 100)

    def test_used_rounded_to_2_places(self):
        self.use_kiro("ok", data=credit(used=1819.8149))
        self.assertEqual(self.card()["credits"]["used"], 1819.81)

    def test_resets_on_date(self):
        self.use_kiro("ok", data=dict(credit(), billingCycleReset="2026-12-01"))
        self.assertEqual(self.card()["credits"]["resetsOn"], "2026-12-01")

    def test_resets_on_date_and_time_with_zone_is_the_utc_date(self):
        # 2026-11-30 23:00 at -03:00 is 2026-12-01 02:00 UTC
        self.use_kiro("ok", data=dict(credit(), billingCycleReset="2026-11-30T23:00:00-03:00"))
        self.assertEqual(self.card()["credits"]["resetsOn"], "2026-12-01")

    def test_resets_on_invalid_is_null(self):
        for value in ("soon", "", 20261201, None):
            with self.subTest(value=value):
                self.cache_file.unlink(missing_ok=True)
                self.use_kiro("ok", data=dict(credit(), billingCycleReset=value))
                kiro = self.card()
                self.assertIsNone(kiro["credits"]["resetsOn"])
                self.assertEqual(kiro["credits"]["pct"], 18)

    def test_renewal_already_past_is_zero(self):
        # renewal before today (UTC): a new month, the usage is at zero
        self.use_kiro("ok", data=dict(credit(), billingCycleReset="2026-11-27"))
        credits = self.card()["credits"]
        self.assertEqual(credits["pct"], 0)
        self.assertEqual(credits["used"], 0)

    def test_renewal_today_keeps_the_usage(self):
        self.use_kiro("ok", data=dict(credit(), billingCycleReset="2026-11-28"))
        credits = self.card()["credits"]
        self.assertEqual(credits["pct"], 18)
        self.assertEqual(credits["used"], 1819.81)

    def test_without_limit(self):
        self.use_kiro("no_limit")
        credits = self.card()["credits"]
        self.assertIsNone(credits["limit"])
        self.assertIsNone(credits["pct"])
        self.assertEqual(credits["used"], 1819.81)

    def test_has_limit_false_wins_over_a_zero_limit(self):
        self.use_kiro("ok", data=credit(hasLimit=False, limit=0, percentage=0))
        credits = self.card()["credits"]
        self.assertIsNone(credits["limit"])
        self.assertIsNone(credits["pct"])

    def test_without_data_no_card(self):
        # "Your plan is managed by admin": success without data
        self.use_kiro("no_data")
        self.assertIsNone(self.kiro(self.read()))
        self.assertEqual(self.runs(), 1)
        cache = self.cache()
        self.assertEqual(cache["status"], "no_data")
        self.assertIsNone(cache["card"])
        self.assertEqual(cache["triedAt"], "2026-11-28T12:00:00Z")

    def test_without_credit_item_no_card(self):
        self.use_kiro("no_credit")
        self.assertIsNone(self.kiro(self.read()))
        self.assertEqual(self.runs(), 1)

    def test_without_kiro_cli_no_card_and_no_cache(self):
        # the command of DataTestCase does not exist
        result = self.read()
        self.assertIsNone(self.kiro(result))
        self.assertFalse(self.cache_file.exists())

    def test_default_command_is_kiro_cli_in_local_bin(self):
        # without CCDECK_KIRO_COMMAND: "kiro-cli", found in ~/.local/bin even when the PATH does not have it
        home = Path(self.logs.name) / "home"
        local_bin = home / ".local/bin"
        local_bin.mkdir(parents=True)
        wrapper = local_bin / "kiro-cli"
        wrapper.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -I {shlex.quote(str(FAKE_KIRO))} \"$@\"\n",
                           encoding="utf-8")
        wrapper.chmod(0o755)
        self.use_kiro("ok")
        del os.environ["CCDECK_KIRO_COMMAND"]
        empty = Path(self.logs.name) / "empty"
        empty.mkdir()
        os.environ.update({"HOME": str(home), "PATH": str(empty)})
        kiro = self.card()
        self.assertEqual(kiro["plan"], "KIRO POWER")
        self.assertEqual(self.runs(), 1)

    def test_script_sends_only_initialize_and_get_usage(self):
        # read from the code: the fake may stop before it logs a message sent just before the end
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "kiro_send"]
        methods = []
        for call in calls:
            self.assertEqual(len(call.args), 2, ast.unparse(call))
            message = call.args[1]
            self.assertIsInstance(message, ast.Dict, ast.unparse(call))
            fields = {key.value: value for key, value in zip(message.keys, message.values)
                      if isinstance(key, ast.Constant)}
            self.assertIsInstance(fields.get("method"), ast.Constant, ast.unparse(call))
            methods.append(fields["method"].value)
        self.assertEqual(sorted(methods), ["_kiro/account/getUsage", "initialize"])

    def test_renewal_already_past_has_no_day(self):
        # the next renewal is not known yet (as the resetsAt of a window already past)
        self.use_kiro("ok", data=dict(credit(), billingCycleReset="2026-11-27"))
        self.assertIsNone(self.card()["credits"]["resetsOn"])

    def test_without_kiro_cli_creates_no_cache_folder(self):
        # a path that is not a file (the command of DataTestCase), and a name that is not in the PATH
        self.assertIsNone(self.kiro(self.read()))
        self.assertFalse(self.cache_dir.exists())
        empty = Path(self.logs.name) / "empty"
        empty.mkdir()
        os.environ.update({"CCDECK_KIRO_COMMAND": "kiro-cli-that-does-not-exist", "PATH": str(empty),
                           "HOME": str(Path(self.logs.name) / "home")})
        self.assertIsNone(self.kiro(self.read()))
        self.assertFalse(self.cache_dir.exists())


class KiroFailureTest(KiroTestCase):
    """A failure of kiro-cli: the card stays with the last good read (or "—") and the problem."""

    def problem(self, kiro, code):
        self.assertIsNotNone(kiro["problem"], "no problem in the card")
        self.assertEqual(set(kiro["problem"]), {"code", "detail"})
        self.assertEqual(kiro["problem"]["code"], code)
        self.assertIsInstance(kiro["problem"]["detail"], str)
        return kiro["problem"]["detail"]

    def assert_never_read(self, kiro):
        self.assertIsNone(kiro["plan"])
        self.assertIsNone(kiro["readAt"])
        self.assertIsNone(kiro["credits"])

    def test_rpc_error_without_good_read(self):
        self.use_kiro("rpc_error")
        kiro = self.card()
        self.assertEqual(set(kiro), KIRO_KEYS)
        self.assertEqual(self.problem(kiro, "kiro_failed"), "token expired")  # the last line of error.message
        self.assert_never_read(kiro)
        cache = self.cache()
        self.assertEqual(cache["status"], "failed")
        self.assertEqual(cache["triedAt"], "2026-11-28T12:00:00Z")
        self.assertIsNone(cache["card"])
        self.assertIsNone(cache["readAt"])
        self.assertEqual(cache["problem"], {"code": "kiro_failed", "detail": "token expired"})

    def test_rpc_error_keeps_the_last_good_read(self):
        self.write_cache(minutes_ago=11, read_minutes_ago=11)
        self.use_kiro("rpc_error")
        kiro = self.card()
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.problem(kiro, "kiro_failed"), "token expired")
        self.assertEqual(kiro["plan"], CACHED["plan"])
        self.assertEqual(kiro["credits"], CACHED["credits"])
        self.assertEqual(kiro["readAt"], "2026-11-28T11:49:00Z")  # when it was read, not now
        cache = self.cache()
        self.assertEqual(cache["status"], "failed")
        self.assertEqual(cache["triedAt"], "2026-11-28T12:00:00Z")
        self.assertEqual(cache["readAt"], "2026-11-28T11:49:00Z")
        self.assertEqual(cache["card"], CACHED)

    def test_success_false(self):
        self.use_kiro("success_false")
        self.assertEqual(self.problem(self.card(), "kiro_failed"), "Usage is not available")

    def test_v2_engine_method_not_found(self):
        self.use_kiro("v2")
        self.assertEqual(self.problem(self.card(), "kiro_failed"), "Method not found")

    def test_detail_is_the_last_line_up_to_200(self):
        self.use_kiro("rpc_error", message="first line\n" + "x" * 300 + "\n\n")
        detail = self.problem(self.card(), "kiro_failed")
        self.assertEqual(detail, "x" * 200)

    def test_exit_before_the_reply_fails_without_waiting(self):
        self.use_kiro("exit_early")
        started = time.monotonic()
        kiro = self.card()
        self.assertLess(time.monotonic() - started, 5)  # the end of the output is seen, not the time limit
        self.problem(kiro, "kiro_failed")
        self.assert_never_read(kiro)

    def test_success_clears_the_problem(self):
        self.write_cache(minutes_ago=11, status="failed", problem={"code": "kiro_failed", "detail": "token expired"})
        self.use_kiro("ok")
        kiro = self.card()
        self.assertIsNone(kiro["problem"])
        self.assertEqual(kiro["plan"], "KIRO POWER")
        self.assertIsNone(self.cache()["problem"])
        self.assertEqual(self.cache()["status"], "ok")

    def wait_gone(self, pids):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and any(alive(pid) for pid in pids):
            time.sleep(0.05)
        return [pid for pid in pids if alive(pid)]

    def hang_pids(self):
        pids = [e["pid"] for e in self.entries() if "pid" in e] + [e["child"] for e in self.entries() if "child" in e]
        self.assertEqual(len(pids), 2, f"the fake kiro-cli did not start its child: {self.entries()}")
        for pid in pids:  # the test never leaves a process behind, even when the script does
            self.addCleanup(self.kill, pid)
        return pids

    @staticmethod
    def kill(pid):
        if alive(pid):
            try:
                os.kill(pid, 9)
            except OSError:
                pass

    def test_time_limit_stops_the_process_group(self):
        self.lower("KIRO_TIMEOUT", 1)
        self.use_kiro("hang")
        started = time.monotonic()
        kiro = self.card()
        elapsed = time.monotonic() - started
        pids = self.hang_pids()
        self.assertLess(elapsed, 4)  # 1 s and the SIGTERM (the fake stops with it)
        self.problem(kiro, "kiro_timeout")
        self.assert_never_read(kiro)
        self.assertEqual(self.wait_gone(pids), [], "kiro-cli or its child is still running")
        self.assertEqual(self.cache()["status"], "failed")

    def test_time_limit_kills_a_process_that_ignores_sigterm(self):
        self.lower("KIRO_TIMEOUT", 1)
        self.lower("KIRO_KILL_WAIT", 0.5)
        self.use_kiro("hang", ignore_term=True)
        started = time.monotonic()
        kiro = self.card()
        elapsed = time.monotonic() - started
        pids = self.hang_pids()
        self.assertLess(elapsed, 4.5)
        self.problem(kiro, "kiro_timeout")
        self.assertEqual(self.wait_gone(pids), [], "kiro-cli or its child is still running after SIGKILL")

    def test_time_limit_keeps_the_last_good_read(self):
        self.lower("KIRO_TIMEOUT", 1)
        self.write_cache(minutes_ago=30)
        self.use_kiro("hang")
        kiro = self.card()
        self.hang_pids()
        self.problem(kiro, "kiro_timeout")
        self.assertEqual(kiro["credits"], CACHED["credits"])

    def test_exception_keeps_the_claude_accounts(self):
        without = self.read()
        self.require("kiro_or_none")
        with mock.patch.object(self.mod, "kiro_card", side_effect=RuntimeError("boom"), create=False):
            result = self.read()
        self.assertIsNone(self.kiro(result))
        self.assertEqual(self.claude(result), self.claude(without))

    def test_null_result_fails_at_once(self):
        self.lower("KIRO_TIMEOUT", 5)
        self.use_kiro("null_result")
        started = time.monotonic()
        kiro = self.card()
        self.assertLess(time.monotonic() - started, 3)  # not the time limit
        self.problem(kiro, "kiro_failed")
        self.assertEqual(self.cache()["status"], "failed")

    def test_command_that_cannot_run_is_a_failure(self):
        # found, but without permission to run: a failure in the cache, not a missing kiro-cli
        program = Path(self.logs.name) / "kiro-cli"
        program.write_text("#!/bin/sh\n", encoding="utf-8")
        program.chmod(0o644)
        os.environ["CCDECK_KIRO_COMMAND"] = str(program)
        kiro = self.card()
        self.problem(kiro, "kiro_failed")
        self.assert_never_read(kiro)
        self.assertEqual(self.cache()["status"], "failed")
        self.assertEqual(self.cache()["problem"]["code"], "kiro_failed")

    def test_ccswap_error_is_still_an_error(self):
        self.use_kiro("ok")
        fake = FakeCcswap([])
        fake.list_result = done(stderr="boom", code=1)
        result = self.run_with([], fake=fake)
        self.assertEqual(set(result), {"error"})
        self.assertEqual(result["error"]["code"], "ccswap_failed")


class KiroCacheTest(KiroTestCase):
    """kiro-cli at most every KIRO_INTERVAL seconds, with the last result in the cache; never on a switch."""

    def test_constants(self):
        self.assertEqual(self.require("KIRO_INTERVAL"), 600)
        self.assertEqual(self.require("KIRO_TIMEOUT"), 20)
        self.assertEqual(self.require("KIRO_KILL_WAIT"), 3)

    def test_read_is_written_to_the_cache(self):
        self.use_kiro("ok")
        self.card()
        cache = self.cache()
        self.assertEqual(cache["version"], 1)
        self.assertEqual(cache["status"], "ok")
        self.assertEqual(cache["triedAt"], "2026-11-28T12:00:00Z")
        self.assertEqual(cache["readAt"], "2026-11-28T12:00:00Z")
        self.assertEqual(cache["card"], {"plan": "KIRO POWER", "credits": KIRO_CREDITS})
        self.assertIsNone(cache["problem"])
        # written at once: no temporary file left; only the cache and the lock
        self.assertTrue({p.name for p in self.cache_dir.iterdir()} <= {"kiro.json", "kiro.lock"},
                        sorted(p.name for p in self.cache_dir.iterdir()))

    def test_cache_has_only_the_normalized_fields(self):
        self.use_kiro("ok")
        self.card()
        cache = self.cache()
        self.assertEqual(set(cache), CACHE_KEYS)
        self.assertEqual(set(cache["card"]), {"plan", "credits"})
        self.assertEqual(set(cache["card"]["credits"]), {"used", "limit", "pct", "resetsOn"})
        text = self.cache_file.read_text(encoding="utf-8")
        for raw in ("usageBreakdowns", "billingCycleReset", "overageRate", "isEnterprise", "currency", "planName"):
            self.assertNotIn(raw, text)

    def test_cache_default_folder(self):
        home = Path(self.logs.name) / "home"
        home.mkdir()
        del os.environ["XDG_CACHE_HOME"]
        os.environ["HOME"] = str(home)
        self.use_kiro("ok")
        self.card()
        self.assertTrue((home / ".cache/ccdeck/kiro.json").is_file())

    def test_5_minutes_uses_the_cache(self):
        self.write_cache(minutes_ago=5)
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(self.runs(), 0)
        self.assertEqual(kiro["plan"], CACHED["plan"])
        self.assertEqual(kiro["credits"], CACHED["credits"])
        self.assertEqual(kiro["readAt"], "2026-11-28T11:55:00Z")
        self.assertIsNone(kiro["problem"])

    def test_10_minutes_reads_again(self):
        self.write_cache(minutes_ago=10)
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(self.runs(), 1)
        self.assertEqual(kiro["plan"], "KIRO POWER")
        self.assertEqual(kiro["readAt"], "2026-11-28T12:00:00Z")

    def test_just_under_10_minutes_uses_the_cache(self):
        self.cache_dir.mkdir(parents=True)
        entry = self.write_cache(minutes_ago=0)
        entry["triedAt"] = iso_at(NOW - timedelta(seconds=599))
        self.cache_file.write_text(json.dumps(entry), encoding="utf-8")
        self.use_kiro("ok")
        self.card()
        self.assertEqual(self.runs(), 0)

    def test_failure_also_waits_10_minutes(self):
        self.write_cache(minutes_ago=5, status="failed", read_minutes_ago=40,
                         problem={"code": "kiro_failed", "detail": "token expired"})
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(self.runs(), 0)
        self.assertEqual(kiro["problem"], {"code": "kiro_failed", "detail": "token expired"})
        self.assertEqual(kiro["credits"], CACHED["credits"])
        self.assertEqual(kiro["readAt"], "2026-11-28T11:20:00Z")

    def test_failure_without_good_read_from_the_cache(self):
        self.write_cache(minutes_ago=5, status="failed", card=None,
                         problem={"code": "kiro_timeout", "detail": ""})
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(self.runs(), 0)
        self.assertEqual(kiro["problem"]["code"], "kiro_timeout")
        self.assertIsNone(kiro["credits"])
        self.assertIsNone(kiro["plan"])
        self.assertIsNone(kiro["readAt"])

    def test_no_data_also_waits_10_minutes(self):
        self.write_cache(minutes_ago=5, status="no_data", card=None)
        self.use_kiro("ok")
        self.assertIsNone(self.kiro(self.read()))
        self.assertEqual(self.runs(), 0)

    def test_two_reads_in_a_row_call_once(self):
        self.use_kiro("ok")
        first = self.card()
        second = self.card()
        self.assertEqual(self.runs(), 1)
        self.assertEqual(first, second)

    def test_broken_cache_reads_again(self):
        fresh = {"triedAt": iso_at(NOW - timedelta(minutes=1)), "readAt": iso_at(NOW - timedelta(minutes=1)),
                 "status": "ok", "card": CACHED, "problem": None}
        cases = {"not json": "{broken", "a list": json.dumps([fresh]), "version 2": json.dumps(dict(fresh, version=2)),
                 "no version": json.dumps(fresh), "empty": "", "triedAt invalid": json.dumps(
                     dict(fresh, version=1, triedAt="yesterday"))}
        for name, text in cases.items():
            with self.subTest(cache=name):
                self.log.unlink(missing_ok=True)
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                self.cache_file.write_text(text, encoding="utf-8")
                self.use_kiro("ok")
                kiro = self.card()
                self.assertEqual(self.runs(), 1)
                self.assertEqual(kiro["plan"], "KIRO POWER")
                self.assertEqual(self.cache()["version"], 1)

    def lock(self):
        """Holds kiro.lock as another ccdeck_data.py would (released at the end of the test)."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        handle = open(self.cache_dir / "kiro.lock", "a+")
        self.addCleanup(handle.close)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_busy_lock_uses_the_cache(self):
        self.write_cache(minutes_ago=30)
        self.lock()
        self.use_kiro("ok")
        started = time.monotonic()
        kiro = self.card()
        self.assertLess(time.monotonic() - started, 2)  # does not wait for the lock
        self.assertEqual(self.runs(), 0)
        self.assertEqual(kiro["plan"], CACHED["plan"])

    def test_busy_lock_without_cache_no_card(self):
        self.lock()
        self.use_kiro("ok")
        self.assertIsNone(self.kiro(self.read()))
        self.assertEqual(self.runs(), 0)

    def switch_args(self):
        return ["switch", "team-1@example.com"]

    def test_switch_does_not_call_kiro_cli(self):
        self.use_kiro("ok")
        result = self.read(self.switch_args())
        self.assertEqual(result["switched"], "team-1")
        self.assertEqual(self.runs(), 0)
        self.assertIsNone(self.kiro(result))
        self.assertFalse(self.cache_file.exists())

    def test_switch_shows_the_cache_even_when_old(self):
        self.write_cache(minutes_ago=60)
        self.use_kiro("ok")
        kiro = self.card(self.switch_args())
        self.assertEqual(self.runs(), 0)
        self.assertEqual(kiro["plan"], CACHED["plan"])
        self.assertEqual(kiro["readAt"], "2026-11-28T11:00:00Z")
        self.assertEqual(self.cache()["triedAt"], "2026-11-28T11:00:00Z")  # the cache is not touched

    def test_cache_written_before_the_renewal(self):
        # read before the renewal day, shown after it: a new month, at zero and without the day
        card = {"plan": "KIRO PRO", "credits": {"used": 500.5, "limit": 1000, "pct": 50, "resetsOn": "2026-11-27"}}
        self.write_cache(minutes_ago=5, card=card)
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(self.runs(), 0)
        self.assertEqual(kiro["credits"], {"used": 0, "limit": 1000, "pct": 0, "resetsOn": None})

    def test_tried_in_the_future_reads_again(self):
        # the clock went back: a triedAt after now is old, not fresh for hours
        self.write_cache(minutes_ago=-60)
        self.use_kiro("ok")
        kiro = self.card()
        self.assertEqual(self.runs(), 1)
        self.assertEqual(kiro["plan"], "KIRO POWER")


class FixtureTest(DataTestCase):
    """tests/accounts.json (used by check-qml) has the keys and types that the script writes."""

    def shape_check(self, expected, actual, path):
        if isinstance(expected, dict):
            self.assertIsInstance(actual, dict, path)
            self.assertEqual(set(actual), set(expected), path)
            for key in expected:
                self.shape_check(expected[key], actual[key], f"{path}.{key}")
        elif self.number(expected) and self.number(actual):
            pass  # a number of the contract may be whole or not (Kiro credits: 10000 or 1819.81)
        elif expected is not None and actual is not None:
            self.assertIs(type(actual), type(expected), path)

    @staticmethod
    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def dates(self, value, path=""):
        """Every resetsAt, expiresAt, seenAt and readAt that is not null, with its path."""
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("resetsAt", "expiresAt", "seenAt", "readAt") and item is not None:
                    yield f"{path}.{key}", item
                else:
                    yield from self.dates(item, f"{path}.{key}")
        elif isinstance(value, list):
            for i, item in enumerate(value):
                yield from self.dates(item, f"{path}[{i}]")

    def generated(self):
        """Output of the script with the fake ccswap, every field present, dates as ccswap writes them."""
        self.freeze()
        full = acc(1, "personal@example.com", True, p5=40, reset5="2026-11-28T15:00:00.403145+00:00", p7=30,
                   reset7="2026-12-02T08:00:00.178466+00:00", expected=20, login="2026-12-25T08:35:54Z")
        full["usageStatus"] = "ok"
        self.write_codex(self.codex_line({"used_percent": 10, "resets_at": NOW_EPOCH + 3600},
                                         {"used_percent": 20, "resets_at": NOW_EPOCH + 86400}))
        result = self.run_with([full, acc(2, "shared@example.com", p7=10)], ["--shared", "shared"])
        self.assertNotIn("error", result, result.get("error"))
        return result

    def test_fixture_cards_have_the_keys_and_types_of_the_script(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        result = self.generated()
        self.assertEqual(set(fixture), set(result) - {"switched"})
        for kind in ("claude", "codex"):
            references = [a for a in result["accounts"] if a["kind"] == kind]
            cards = [a for a in fixture["accounts"] if a["kind"] == kind]
            self.assertTrue(references and cards, kind)
            for i, card in enumerate(cards):
                self.shape_check(references[0], card, f"{kind}[{i}]")

    def generated_kiro(self):
        """The Kiro card of the script with the fake kiro-cli (every field present)."""
        self.freeze()
        os.environ.update({"CCDECK_KIRO_COMMAND": shlex.join([sys.executable, "-I", str(FAKE_KIRO)]),
                           "FAKE_KIRO_MODE": "ok"})
        result = self.run_with([acc(1, "personal@example.com", True, p7=10)])
        self.assertNotIn("error", result, result.get("error"))
        kiro = next((a for a in result["accounts"] if a["kind"] == "kiro"), None)
        self.assertIsNotNone(kiro, "no Kiro card with the fake kiro-cli")
        return kiro

    def test_fixture_kiro_cards_have_the_keys_and_types_of_the_script(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cards = [a for a in fixture["accounts"] if a["kind"] == "kiro"]
        self.assertTrue(cards, "tests/accounts.json has no Kiro card")
        reference = self.generated_kiro()
        for i, card in enumerate(cards):
            self.shape_check(reference, card, f"kiro[{i}]")
        self.assertEqual(fixture["accounts"][-1]["kind"], "kiro")  # the last card, after Codex

    def test_dates_in_utc_z(self):
        for path, value in list(self.dates(self.generated())) + list(self.dates(
                json.loads(FIXTURE.read_text(encoding="utf-8")), "fixture")):
            with self.subTest(path=path):
                self.assertRegex(value, ISO_Z)


if __name__ == "__main__":
    unittest.main()
