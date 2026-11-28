"""Contract tests for package/contents/code/ccdeck_data.py (no network, fake ccswap)."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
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
        patcher = mock.patch.dict(os.environ, {"CCDECK_CODEX_SESSIONS": self.sessions.name})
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
    """main.qml binds every required property of AccountCard and Header to the property of the same name of root,
    and connects their signals to the actions."""

    UI = SCRIPT.parent.parent / "ui"

    def block(self, component):
        """Text of the "<component> {" block of main.qml, up to its closing brace."""
        text = (self.UI / "main.qml").read_text(encoding="utf-8")
        match = re.search(rf"^\s*(?:delegate: )?{component} \{{", text, re.MULTILINE)
        self.assertIsNotNone(match, f"{component} not found in main.qml")
        depth, i = 0, match.end() - 1
        while True:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            if depth == 0:
                return text[match.end():i]
            i += 1

    def required(self, component):
        """Required properties of the root object of the file (indent 4; the inline components are deeper)."""
        text = (self.UI / f"{component}.qml").read_text(encoding="utf-8")
        return [name for name in re.findall(r"^    required property \w+ (\w+)", text, re.MULTILINE)
                if name != "modelData"]

    def check(self, component):
        block = self.block(component)
        names = self.required(component)
        self.assertTrue(names, component)
        for name in names:
            with self.subTest(component=component, property=name):
                self.assertRegex(block, rf"(?m)^\s*{name}: root\.{name}\s*$")

    def test_account_card(self):
        self.check("AccountCard")
        self.assertRegex(self.block("AccountCard"), r"(?m)^\s*onActivate: account => root\.switchAccount\(account\)\s*$")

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


class FixtureTest(DataTestCase):
    """tests/accounts.json (used by check-qml) has the keys and types that the script writes."""

    def shape_check(self, expected, actual, path):
        if isinstance(expected, dict):
            self.assertIsInstance(actual, dict, path)
            self.assertEqual(set(actual), set(expected), path)
            for key in expected:
                self.shape_check(expected[key], actual[key], f"{path}.{key}")
        elif expected is not None and actual is not None:
            self.assertIs(type(actual), type(expected), path)

    def dates(self, value, path=""):
        """Every resetsAt, expiresAt and seenAt that is not null, with its path."""
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("resetsAt", "expiresAt", "seenAt") and item is not None:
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

    def test_dates_in_utc_z(self):
        for path, value in list(self.dates(self.generated())) + list(self.dates(
                json.loads(FIXTURE.read_text(encoding="utf-8")), "fixture")):
            with self.subTest(path=path):
                self.assertRegex(value, ISO_Z)


if __name__ == "__main__":
    unittest.main()
