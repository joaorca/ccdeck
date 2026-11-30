"""Tests of the widget JavaScript (package/contents/ui/logic.js and translations.js) in the Qt engine of Plasma.

Runs in QQmlEngine (a QJSEngine with the Qt object: Qt.locale and the locale formats of Date) under a
QCoreApplication, with the system PyQt6 (python3-pyqt6); skipped without it. The local time zone is UTC here, so the
dates and times below do not depend on the machine.

Specification of logic.js (".pragma library", with '.import "translations.js" as Tr'). Pure functions: no root, no
Plasmoid, no Date.now(); the clock comes in "now" (milliseconds, like Date.now()) and the language in "lang" ("en" or
"pt_BR"). An account is a card of the ccdeck_data.py contract.

    alertDecision(account, alerted, highPct)
        -> {alerted: {<id>: true, ...}, crossed: [{key: "fiveHour" | "sevenDay", pct: <number>}, ...]}
        account: the active account (or null); alerted: the "alerted" of the previous call ({} at the start);
        highPct: limit of the alert, default 80. For each window ("fiveHour" then "sevenDay"):
        pct >= highPct: the id goes in "alerted"; it goes in "crossed" only if it was not in the previous "alerted".
        pct null or window missing: the id stays as it was (kept if it was there).
        pct < highPct: the id leaves. Null account or static account (Codex): crossed [] (no alert).
        The ids are opaque to the caller; only ids of the given account are kept.
    suggestion(accounts, highPct)
        -> the account with rank 1, or null when it should not be suggested: it is active, it has free === null,
        or its 5-hour or 7-day pct is >= highPct (default 80).
    loginLabel(login, lang) -> "login expired" | "login %1h" (at least 1) | "login %1d" (whole days, rounded down)
    countdown(iso, lang, now) -> "%1d %2h" | "%1h %2m" | "%1m"; "0m" when the time has passed
    resetText(info, lang, now)
        -> "no open window" without info, without resetsAt or with resetsAt <= now;
        "HH:mm (in <countdown>)" when the reset is today; else "<date and time> (in <countdown>)"
    cardTip(account, lang, now) -> tooltip of the card, the same text the widget shows today, plus
        "Login expired %1" when login.days < 0, and no "null" when free is null. The Kiro card (kind "kiro"):
        "Kiro · <plan> · <credits> · Renews <day> · Read at <date and time>", where <credits> is
        "Credits this month: <used> of <limit>" or, without a limit, "<used> credits used"; "Renews" only with
        resetsOn. A problem adds " · Last read failed: <detail, or the text of the code when it is empty>". Never read
        (credits null): "Kiro · Not read yet · <text of the code>[: <detail>]".
    kiroBarText(account, lang) -> text below the credits bar of the Kiro card: "<used> of <limit> · renews <day>",
        "<used> credits used" without a limit, "Not read yet" with credits null.
    kiroSubtitle(account, lang) -> subtitle of the Kiro card: "<plan> · read <day>", or "Not read yet" when it was
        never read.
    unbreakable(name) -> the name as shown on screen: every "-" becomes U+2011 (non-breaking hyphen), so that a text
        that wraps never breaks inside a name; the rest stays as it is.
    badgeLabel(kind, account, short, lang, highPct) -> text of a badge of a Claude card, long (short false) or short
        (short true, when the name row of the card has no room for the long ones; the name is never cut):
        "shared": "shared" / "compartilhada"; short "" (the badge shows an icon instead of a text).
        "login": long loginLabel(account.login, lang); short without the word: "expired" / "vencido" when
            login.days < 0, "%1h" under a day (at least 1, as loginLabel), else "%1d" (whole days, rounded down).
        "first" (the badge of the #1): long "#1 · use" / "1º · usar" when suggestion([account], highPct) is the
            account, else rankLabel(1); short rankLabel(1) ("#1" / "1º").
        Any other kind: "". highPct as in suggestion (default 80).
    pctColor(pct, highPct, midPct) -> "#rrggbb" (lowercase), the color of a percentage on the cards:
        null or undefined -> "#aeb6be"; 0 -> "#aeb6be" (the gray of "—": both mean "nothing"); under midPct ->
        "#5ee0a0"; under highPct -> "#ffce68"; else "#ff747b". The limits come from the caller (the readonly
        properties of main.qml: 80 and 60).
    compactItems(account, highPct, midPct, lang) -> [{key, label, text, pct, color}, {...}]
        the two blocks of the compact form in a panel (CompactView.qml), always two, in the order "fiveHour",
        "sevenDay"; label "5H" / "7D" (Tr.tr, the same in pt_BR); pct = account[key].pct when it is a number, else
        null; text = pct + "%" or "—"; color = pctColor(pct, highPct, midPct) (the colors of the cards). A null
        account, a static account (Codex, Kiro) or a missing window give pct null, "—" and the gray; never throws.
    compactTip(account, suggested, errorMessage, lang) -> {main, sub}
        the tooltip of the compact form. main: account.name as it is (no non-breaking hyphens), "ccdeck" without an
        account. sub: "5 hours: X · 7 days: Y" (X and Y as the text of compactItems: "9%" or "—"), "No active
        account" without an account; then "\\n" + "Suggestion: switch to <suggested.name>." when suggested is not
        null; then "\\n" + errorMessage when it is not empty.
    The numbers of the Kiro card are whole, in the format of the language ("1,820" / "1.820"); the days have no time
    ("Dec 1" / "01/12", the dateFormat without time). Codes of the problem: "kiro_timeout" ("kiro-cli took too long")
    and "kiro_failed" ("kiro-cli failed").

translations.js keeps resolve, tr, errorText, localeName and dateFormat, and the ERRORS and CATALOG tables. The
timeout message has no number: "ccswap took too long. Refresh to check the active account". The short login badge of
an expired login is the key "expired" ("vencido" in pt_BR).
"""
import json
import os
from pathlib import Path
import re
import time
import unittest

try:
    from PyQt6.QtCore import QCoreApplication, QMetaObject, Qt, QUrl, Q_ARG, Q_RETURN_ARG
    from PyQt6.QtQml import QQmlComponent, QQmlEngine
except ImportError:  # no PyQt6: the whole module is skipped
    QQmlEngine = None

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
CONTENTS = UI.parent
LOGIC = UI / "logic.js"
TRANSLATIONS = UI / "translations.js"

# fixed clock: 2026-11-28 12:00 UTC (Saturday)
NOW = 1795867200000
assert time.strftime("%Y-%m-%d %H:%M", time.gmtime(NOW / 1000)) == "2026-11-28 12:00"

ENGINE = None
APP = None


def setUpModule():
    global ENGINE, APP
    if QQmlEngine is None:
        return
    os.environ["TZ"] = "UTC"
    time.tzset()
    APP = QCoreApplication.instance() or QCoreApplication([])
    ENGINE = QQmlEngine()


class Script:
    """One .js file of the widget loaded in the QML engine; call(name, *args) runs one of its functions."""

    def __init__(self, path):
        url = QUrl.fromLocalFile(str(path)).toString()
        source = f"""
import QtQml
import "{url}" as S
QtObject {{
    function call(name, args) {{
        try {{
            var value = S[name].apply(null, JSON.parse(args));
            return JSON.stringify({{value: value === undefined ? null : value}});
        }} catch (error) {{
            return JSON.stringify({{error: String(error)}});
        }}
    }}
    function get(name) {{ return JSON.stringify(S[name]); }}
}}
"""
        component = QQmlComponent(ENGINE)
        component.setData(source.encode(), QUrl.fromLocalFile(str(path.parent / "test-harness.qml")))
        self.errors = [e.toString() for e in component.errors()]
        self.obj = component.create() if not self.errors else None
        self.component = component  # keeps it alive

    def invoke(self, method, *args):
        return QMetaObject.invokeMethod(self.obj, method, Qt.ConnectionType.DirectConnection,
                                        Q_RETURN_ARG("QVariant"), *[Q_ARG("QVariant", a) for a in args])

    def call(self, name, *args):
        reply = json.loads(self.invoke("call", name, json.dumps(list(args))))
        if "error" in reply:
            raise AssertionError(f"{name}{args!r} raised in JavaScript: {reply['error']}")
        return reply["value"]

    def get(self, name):
        text = self.invoke("get", name)
        return None if text is None else json.loads(text)


def iso(minutes):
    """UTC ISO date so many minutes after NOW."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW / 1000 + minutes * 60))


def card(**kw):
    """A Claude card as ccdeck_data.py writes it; kw replaces the fields."""
    data = {"kind": "claude", "number": 1, "name": "team-1", "email": "team-1@example.com", "active": False,
            "shared": False, "rank": 2, "free": 66,
            "fiveHour": {"pct": 40, "resetsAt": "2026-11-28T15:30:00Z"},
            "sevenDay": {"pct": 34, "resetsAt": "2026-12-02T08:00:00Z", "expected": 50, "overPace": False},
            "login": {"days": 26.5, "expiresAt": "2026-12-25T08:00:00Z"}}
    data.update(kw)
    return data


CODEX = {"kind": "codex", "name": "Codex", "static": True, "active": False,
         "seenAt": "2026-11-20T15:30:00Z",
         "fiveHour": {"pct": 0, "resetsAt": None},
         "sevenDay": {"pct": 10, "resetsAt": "2026-12-01T00:00:00Z", "expected": None, "overPace": False}}


def kiro(**kw):
    """The Kiro card as ccdeck_data.py writes it (made-up data); kw replaces the fields."""
    data = {"kind": "kiro", "name": "Kiro", "static": True, "active": False, "plan": "KIRO POWER",
            "readAt": "2026-11-28T11:50:00Z",
            "credits": {"used": 1819.81, "limit": 10000, "pct": 18, "resetsOn": "2026-12-01"},
            "problem": None}
    data.update(kw)
    return data


KIRO_NO_LIMIT = {"used": 1819.81, "limit": None, "pct": None, "resetsOn": "2026-12-01"}
FAILED = {"code": "kiro_failed", "detail": "token expired"}
TIMEOUT = {"code": "kiro_timeout", "detail": ""}
NEVER_READ = {"plan": None, "readAt": None, "credits": None}
# the new texts of the Kiro card and their pt_BR
KIRO_TEXTS = {
    "Credits": "Créditos",
    "%1 of %2 · renews %3": "%1 de %2 · renova em %3",
    "%1 credits used": "%1 créditos usados",
    "read %1": "lido %1",
    "Credits this month: %1 of %2": "Créditos do mês: %1 de %2",
    "Read at %1": "Lido em %1",
    "Renews %1": "Renova em %1",
    "Not read yet": "Ainda não lido",
    "Last read failed: %1": "A última leitura falhou: %1",
    "kiro-cli took too long": "kiro-cli demorou demais",
    "kiro-cli failed": "kiro-cli falhou",
}
# the texts of the compact form (WC-17) and their pt_BR
COMPACT_TEXTS = {
    "5H": "5H",
    "7D": "7D",
    "5 hours: %1 · 7 days: %2": "5 horas: %1 · 7 dias: %2",
    "No active account": "Nenhuma conta ativa",
    "Suggestion: switch to %1.": "Sugestão: trocar para %1.",
}
# the colors of pctColor
GRAY, GREEN, YELLOW, RED = "#aeb6be", "#5ee0a0", "#ffce68", "#ff747b"


@unittest.skipUnless(QQmlEngine is not None, "PyQt6 (python3-pyqt6) is not installed")
class JsTestCase(unittest.TestCase):
    path = None

    def setUp(self):
        if not self.path.exists():
            self.fail(f"{self.path.relative_to(CONTENTS.parent.parent)} does not exist")
        self.js = Script(self.path)
        if self.js.errors:
            self.fail(f"{self.path.name} does not load: {self.js.errors}")


class AlertTest(JsTestCase):
    """The decision of the 80% notification."""
    path = LOGIC

    def active(self, p5, p7, email="team-1@example.com"):
        return card(email=email, active=True, fiveHour={"pct": p5, "resetsAt": iso(60)},
                    sevenDay={"pct": p7, "resetsAt": iso(3000), "expected": 50, "overPace": False})

    def sequence(self, readings, high=None):
        """Number of windows crossed at each reading (p5, p7) of the same active account."""
        alerted, counts = {}, []
        for p5, p7 in readings:
            args = [self.active(p5, p7), alerted] + ([high] if high is not None else [])
            decision = self.js.call("alertDecision", *args)
            alerted = decision["alerted"]
            counts.append(len(decision["crossed"]))
        return counts

    def test_once_per_crossing(self):
        self.assertEqual(self.sequence([(85, 10), (86, 10), (90, 10)]), [1, 0, 0])

    def test_again_only_after_falling_below_80(self):
        self.assertEqual(self.sequence([(85, 10), (79, 10), (81, 10)]), [1, 0, 1])

    def test_null_pct_keeps_the_key(self):
        # 85, 86, null, 87 is one notification, not two
        self.assertEqual(self.sequence([(85, 10), (86, 10), (None, 10), (87, 10)]), [1, 0, 0, 0])

    def test_missing_window_keeps_the_key(self):
        alerted = self.js.call("alertDecision", self.active(85, 10), {})["alerted"]
        account = self.active(85, 10)
        del account["fiveHour"]
        alerted = self.js.call("alertDecision", account, alerted)["alerted"]
        self.assertEqual(self.js.call("alertDecision", self.active(88, 10), alerted)["crossed"], [])

    def test_80_alerts_79_does_not(self):
        self.assertEqual(self.sequence([(79, 79)]), [0])
        self.assertEqual(self.sequence([(80, 10)]), [1])
        self.assertEqual(self.sequence([(10, 80)]), [1])

    def test_crossed_lists_both_windows_in_order(self):
        decision = self.js.call("alertDecision", self.active(85, 92), {})
        self.assertEqual(decision["crossed"], [{"key": "fiveHour", "pct": 85}, {"key": "sevenDay", "pct": 92}])

    def test_each_window_on_its_own(self):
        self.assertEqual(self.sequence([(85, 10), (85, 90), (10, 90)]), [1, 1, 0])

    def test_skips_codex(self):
        codex = dict(CODEX, fiveHour={"pct": 95, "resetsAt": iso(60)})
        self.assertEqual(self.js.call("alertDecision", codex, {})["crossed"], [])

    def test_skips_kiro(self):
        account = kiro(credits={"used": 9500, "limit": 10000, "pct": 95, "resetsOn": "2026-12-01"})
        decision = self.js.call("alertDecision", account, {})
        self.assertEqual(decision, {"alerted": {}, "crossed": []})

    def test_no_active_account(self):
        self.assertEqual(self.js.call("alertDecision", None, {})["crossed"], [])

    def test_other_account_alerts_on_its_own(self):
        alerted = self.js.call("alertDecision", self.active(85, 10), {})["alerted"]
        other = self.active(85, 10, email="team-2@example.com")
        self.assertEqual(len(self.js.call("alertDecision", other, alerted)["crossed"]), 1)

    def test_limit_comes_from_the_caller(self):
        # highPct is the readonly property of main.qml
        self.assertEqual(self.sequence([(85, 10), (91, 10)], high=90), [0, 1])


class SuggestionTest(JsTestCase):
    """The notification suggests the #1 only if it can be used."""
    path = LOGIC

    def accounts(self, **first):
        return [card(name="active", email="active@example.com", active=True, rank=3),
                card(name="first", email="first@example.com", rank=1, **first),
                card(name="second", email="second@example.com", rank=2)]

    def suggested(self, accounts, *high):
        value = self.js.call("suggestion", accounts, *high)
        return value and value["name"]

    def test_suggests_the_first(self):
        self.assertEqual(self.suggested(self.accounts()), "first")

    def test_not_when_first_is_active(self):
        accounts = self.accounts(active=True)
        accounts[0]["active"] = False
        self.assertIsNone(self.suggested(accounts))

    def test_not_when_free_is_null(self):
        self.assertIsNone(self.suggested(self.accounts(free=None)))

    def test_not_when_seven_day_at_80(self):
        week = {"pct": 80, "resetsAt": iso(3000), "expected": 50, "overPace": True}
        self.assertIsNone(self.suggested(self.accounts(sevenDay=week, free=20)))

    def test_seven_day_at_79(self):
        week = {"pct": 79, "resetsAt": iso(3000), "expected": 50, "overPace": True}
        self.assertEqual(self.suggested(self.accounts(sevenDay=week, free=21)), "first")

    def test_not_when_five_hour_at_80(self):
        self.assertIsNone(self.suggested(self.accounts(fiveHour={"pct": 80, "resetsAt": iso(60)})))

    def test_five_hour_at_79(self):
        self.assertEqual(self.suggested(self.accounts(fiveHour={"pct": 79, "resetsAt": iso(60)})), "first")

    def test_no_first(self):
        self.assertIsNone(self.suggested([card(rank=2), card(rank=3)]))

    def test_ignores_kiro(self):
        self.assertEqual(self.suggested(self.accounts() + [CODEX, kiro()]), "first")
        self.assertIsNone(self.suggested([card(rank=2), CODEX, kiro()]))

    def test_limit_comes_from_the_caller(self):
        five = {"pct": 85, "resetsAt": iso(60)}
        self.assertEqual(self.suggested(self.accounts(fiveHour=five), 90), "first")


class PctColorTest(JsTestCase):
    """Color of a percentage on the cards: 0% is gray, like "—"."""
    path = LOGIC

    def color(self, *args):
        try:
            return self.js.call("pctColor", *args)
        except AssertionError as error:
            if "of undefined" in str(error) and "apply" in str(error):
                self.fail("logic.js has no function pctColor(pct, highPct, midPct)")
            raise

    def test_limits_of_main_qml(self):
        cases = [(None, "#aeb6be"), (0, "#aeb6be"), (1, "#5ee0a0"), (59, "#5ee0a0"), (60, "#ffce68"),
                 (79, "#ffce68"), (80, "#ff747b"), (100, "#ff747b")]
        for pct, color in cases:
            with self.subTest(pct=pct):
                self.assertEqual(self.color(pct, 80, 60), color)

    def test_limits_come_from_the_caller(self):
        cases = [(0, "#aeb6be"), (69, "#5ee0a0"), (70, "#ffce68"), (89, "#ffce68"), (90, "#ff747b")]
        for pct, color in cases:
            with self.subTest(pct=pct):
                self.assertEqual(self.color(pct, 90, 70), color)


class UnbreakableTest(JsTestCase):
    """A name on screen has no line break point at its hyphens."""
    path = LOGIC

    def test_hyphens(self):
        for name, shown in (("shared-account-long-name", "shared\u2011account\u2011long\u2011name"),
                            ("team-3", "team\u20113"), ("personal", "personal"), ("", "")):
            with self.subTest(name=name):
                self.assertEqual(self.js.call("unbreakable", name), shown)


class BadgeLabelTest(JsTestCase):
    """Texts of the badges of a Claude card, long and short, in en and pt_BR."""
    path = LOGIC

    def label(self, kind, account, short, lang, high=80):
        try:
            return self.js.call("badgeLabel", kind, account, short, lang, high)
        except AssertionError as error:
            if "of undefined" in str(error) and "apply" in str(error):
                self.fail("logic.js has no function badgeLabel(kind, account, short, lang, highPct)")
            raise

    def check(self, kind, account, en, pt, high=80):
        """en and pt: (long, short)."""
        for lang, (long, short) in (("en", en), ("pt_BR", pt)):
            with self.subTest(kind=kind, lang=lang):
                self.assertEqual(self.label(kind, account, False, lang, high), long)
                self.assertEqual(self.label(kind, account, True, lang, high), short)

    def test_shared(self):
        # short: no text, the badge shows an icon
        self.check("shared", card(shared=True), ("shared", ""), ("compartilhada", ""))

    def test_login(self):
        cases = [(-0.5, ("login expired", "expired"), ("login vencido", "vencido")),
                 (0.4, ("login 9h", "9h"), ("login 9h", "9h")),
                 (0.01, ("login 1h", "1h"), ("login 1h", "1h")),
                 (1.5, ("login 1d", "1d"), ("login 1d", "1d")),
                 (6.2, ("login 6d", "6d"), ("login 6d", "6d"))]
        for days, en, pt in cases:
            with self.subTest(days=days):
                self.check("login", card(login={"days": days, "expiresAt": iso(days * 1440)}), en, pt)

    def test_first_suggested(self):
        self.check("first", card(rank=1), ("#1 · use", "#1"), ("1º · usar", "1º"))

    def test_first_not_suggested(self):
        # active, out of the suggestion (free null) or at 80% or more: no "use", short or long
        cases = [("active", card(rank=1, active=True)), ("free null", card(rank=1, free=None)),
                 ("7-day at 85%", card(rank=1, sevenDay={"pct": 85, "resetsAt": "2026-12-02T08:00:00Z",
                                                         "expected": 50, "overPace": True}))]
        for label, account in cases:
            with self.subTest(case=label):
                self.check("first", account, ("#1", "#1"), ("1º", "1º"))

    def test_first_limit_comes_from_the_caller(self):
        account = card(rank=1, sevenDay={"pct": 85, "resetsAt": "2026-12-02T08:00:00Z", "expected": 50,
                                         "overPace": True})
        self.check("first", account, ("#1 · use", "#1"), ("1º · usar", "1º"), high=90)

    def test_other_kind(self):
        for short in (False, True):
            with self.subTest(short=short):
                self.assertEqual(self.label("rank", card(), short, "en"), "")


class LabelTest(JsTestCase):
    """Texts of the card in en and pt_BR."""
    path = LOGIC

    def test_login_label(self):
        cases = [(-0.5, "login expired", "login vencido"), (0.4, "login 9h", "login 9h"),
                 (0.01, "login 1h", "login 1h"), (1.5, "login 1d", "login 1d"), (6.2, "login 6d", "login 6d")]
        for days, en, pt in cases:
            with self.subTest(days=days):
                login = {"days": days, "expiresAt": iso(days * 1440)}
                self.assertEqual(self.js.call("loginLabel", login, "en"), en)
                self.assertEqual(self.js.call("loginLabel", login, "pt_BR"), pt)

    def test_countdown(self):
        cases = [(3 * 1440 + 12 * 60 + 5, "3d 12h"), (4 * 60 + 15, "4h 15m"), (12.5, "12m"), (0, "0m"), (-30, "0m")]
        for minutes, text in cases:
            with self.subTest(minutes=minutes):
                self.assertEqual(self.js.call("countdown", iso(minutes), "en", NOW), text)
                self.assertEqual(self.js.call("countdown", iso(minutes), "pt_BR", NOW), text)

    def test_reset_text_without_window(self):
        for info in (None, {"pct": 0, "resetsAt": None}):
            with self.subTest(info=info):
                self.assertEqual(self.js.call("resetText", info, "en", NOW), "no open window")
                self.assertEqual(self.js.call("resetText", info, "pt_BR", NOW), "sem janela aberta")

    def test_reset_text_today(self):
        info = {"pct": 40, "resetsAt": "2026-11-28T15:30:00Z"}
        self.assertEqual(self.js.call("resetText", info, "en", NOW), "15:30 (in 3h 30m)")
        self.assertEqual(self.js.call("resetText", info, "pt_BR", NOW), "15:30 (em 3h 30m)")

    def test_reset_text_other_day(self):
        info = {"pct": 34, "resetsAt": "2026-12-02T08:00:00Z"}
        self.assertEqual(self.js.call("resetText", info, "en", NOW), "Dec 2, 08:00 (in 3d 20h)")
        self.assertEqual(self.js.call("resetText", info, "pt_BR", NOW), "02/12 08:00 (em 3d 20h)")

    def test_reset_text_past_is_no_window(self):
        # a reset already past is a closed window
        for resets in (iso(-5), iso(0)):
            with self.subTest(resetsAt=resets):
                info = {"pct": 90, "resetsAt": resets}
                self.assertEqual(self.js.call("resetText", info, "en", NOW), "no open window")


class CardTipTest(JsTestCase):
    path = LOGIC

    def tip(self, account, lang):
        return self.js.call("cardTip", account, lang, NOW)

    def test_claude_account(self):
        self.assertEqual(self.tip(card(), "en"),
                         "Click to activate team-1 · Suggestion: #2 · 66% · 5h: 15:30 (in 3h 30m)"
                         " · 7d: Dec 2, 08:00 (in 3d 20h) · Pace: 50% of the week has passed"
                         " · Login expires Dec 25, 08:00")
        self.assertEqual(self.tip(card(), "pt_BR"),
                         "Clique para ativar team-1 · Sugestão: 2º · 66% · 5h: 15:30 (em 3h 30m)"
                         " · 7d: 02/12 08:00 (em 3d 20h) · Ritmo: 50% da semana já passou"
                         " · Login vence em 25/12 08:00")

    def test_active_shared_without_pace_and_login(self):
        week = {"pct": 34, "resetsAt": "2026-12-02T08:00:00Z", "expected": None, "overPace": False}
        account = card(active=True, shared=True, rank=1, sevenDay=week, login=None)
        self.assertEqual(self.tip(account, "en"),
                         "Active account · Shared with other people: do not let it reach 100%"
                         " · Suggestion: #1 · 66% · 5h: 15:30 (in 3h 30m) · 7d: Dec 2, 08:00 (in 3d 20h)")
        self.assertEqual(self.tip(account, "pt_BR"),
                         "Conta ativa · Compartilhada com outras pessoas: não deixar chegar a 100%"
                         " · Sugestão: 1º · 66% · 5h: 15:30 (em 3h 30m) · 7d: 02/12 08:00 (em 3d 20h)")

    def test_login_expired(self):
        # a date already past is not "expires"
        account = card(login={"days": -0.5, "expiresAt": "2026-11-28T00:00:00Z"})
        self.assertTrue(self.tip(account, "en").endswith(" · Login expired Nov 28, 00:00"), self.tip(account, "en"))
        self.assertTrue(self.tip(account, "pt_BR").endswith(" · Login venceu em 28/11 00:00"),
                        self.tip(account, "pt_BR"))

    def test_codex(self):
        self.assertEqual(self.tip(CODEX, "en"),
                         "Codex · Data from the last session (Nov 20, 15:30) · 5h: no open window"
                         " · 7d: Dec 1, 00:00 (in 2d 12h)")
        self.assertEqual(self.tip(CODEX, "pt_BR"),
                         "Codex · Dados da última sessão (20/11 15:30) · 5h: sem janela aberta"
                         " · 7d: 01/12 00:00 (em 2d 12h)")

    def test_free_null(self):
        account = card(free=None, rank=5, sevenDay={"pct": None, "resetsAt": None, "expected": None,
                                                    "overPace": False})
        for lang in ("en", "pt_BR"):
            with self.subTest(lang=lang):
                tip = self.tip(account, lang)
                for bad in ("null", "undefined", "NaN"):
                    self.assertNotIn(bad, tip)

    def test_kiro(self):
        self.assertEqual(self.tip(kiro(), "en"),
                         "Kiro · KIRO POWER · Credits this month: 1,820 of 10,000 · Renews Dec 1"
                         " · Read at Nov 28, 11:50")
        self.assertEqual(self.tip(kiro(), "pt_BR"),
                         "Kiro · KIRO POWER · Créditos do mês: 1.820 de 10.000 · Renova em 01/12"
                         " · Lido em 28/11 11:50")

    def test_kiro_with_a_problem_keeps_the_last_read(self):
        account = kiro(readAt="2026-11-25T09:00:00Z", problem=FAILED)
        self.assertEqual(self.tip(account, "en"),
                         "Kiro · KIRO POWER · Credits this month: 1,820 of 10,000 · Renews Dec 1"
                         " · Read at Nov 25, 09:00 · Last read failed: token expired")
        self.assertEqual(self.tip(account, "pt_BR"),
                         "Kiro · KIRO POWER · Créditos do mês: 1.820 de 10.000 · Renova em 01/12"
                         " · Lido em 25/11 09:00 · A última leitura falhou: token expired")

    def test_kiro_timeout_without_detail(self):
        account = kiro(problem=TIMEOUT)
        self.assertTrue(self.tip(account, "en").endswith(" · Last read failed: kiro-cli took too long"),
                        self.tip(account, "en"))
        self.assertTrue(self.tip(account, "pt_BR").endswith(" · A última leitura falhou: kiro-cli demorou demais"),
                        self.tip(account, "pt_BR"))

    def test_kiro_never_read(self):
        self.assertEqual(self.tip(kiro(**NEVER_READ, problem=FAILED), "en"),
                         "Kiro · Not read yet · kiro-cli failed: token expired")
        self.assertEqual(self.tip(kiro(**NEVER_READ, problem=FAILED), "pt_BR"),
                         "Kiro · Ainda não lido · kiro-cli falhou: token expired")
        self.assertEqual(self.tip(kiro(**NEVER_READ, problem=TIMEOUT), "en"), "Kiro · Not read yet · kiro-cli took too long")
        self.assertEqual(self.tip(kiro(**NEVER_READ, problem=TIMEOUT), "pt_BR"),
                         "Kiro · Ainda não lido · kiro-cli demorou demais")

    def test_kiro_without_limit(self):
        self.assertEqual(self.tip(kiro(credits=KIRO_NO_LIMIT), "en"),
                         "Kiro · KIRO POWER · 1,820 credits used · Renews Dec 1 · Read at Nov 28, 11:50")
        self.assertEqual(self.tip(kiro(credits=KIRO_NO_LIMIT), "pt_BR"),
                         "Kiro · KIRO POWER · 1.820 créditos usados · Renova em 01/12 · Lido em 28/11 11:50")

    def test_kiro_without_renewal_day(self):
        credits = {"used": 1819.81, "limit": 10000, "pct": 18, "resetsOn": None}
        for lang in ("en", "pt_BR"):
            with self.subTest(lang=lang):
                tip = self.tip(kiro(credits=credits), lang)
                self.assertNotIn("Renew", tip)
                self.assertNotIn("Renova", tip)
                for bad in ("null", "undefined", "NaN"):
                    self.assertNotIn(bad, tip)

    def test_kiro_is_not_chatgpt_or_codex(self):
        for lang in ("en", "pt_BR"):
            with self.subTest(lang=lang):
                tip = self.tip(kiro(), lang)
                for other in ("ChatGPT", "Codex", "5h:", "7d:", "session", "sessão"):
                    self.assertNotIn(other, tip)


class KiroTextTest(JsTestCase):
    """Texts of the Kiro card outside the tooltip: below the credits bar and the subtitle."""
    path = LOGIC

    def text(self, name, account, lang):
        try:
            return self.js.call(name, account, lang)
        except AssertionError as error:
            if "of undefined" in str(error) and "apply" in str(error):
                self.fail(f"logic.js has no function {name}(account, lang)")
            raise

    def test_bar_text(self):
        self.assertEqual(self.text("kiroBarText", kiro(), "en"), "1,820 of 10,000 · renews Dec 1")
        self.assertEqual(self.text("kiroBarText", kiro(), "pt_BR"), "1.820 de 10.000 · renova em 01/12")

    def test_bar_text_with_a_problem_is_the_same(self):
        self.assertEqual(self.text("kiroBarText", kiro(problem=FAILED), "en"), "1,820 of 10,000 · renews Dec 1")

    def test_bar_text_without_limit(self):
        self.assertEqual(self.text("kiroBarText", kiro(credits=KIRO_NO_LIMIT), "en"), "1,820 credits used")
        self.assertEqual(self.text("kiroBarText", kiro(credits=KIRO_NO_LIMIT), "pt_BR"), "1.820 créditos usados")

    def test_bar_text_never_read(self):
        account = kiro(**NEVER_READ, problem=TIMEOUT)
        self.assertEqual(self.text("kiroBarText", account, "en"), "Not read yet")
        self.assertEqual(self.text("kiroBarText", account, "pt_BR"), "Ainda não lido")

    def test_whole_numbers_in_the_language(self):
        credits = {"used": 0.4, "limit": 1000000, "pct": 0, "resetsOn": "2026-12-01"}
        self.assertEqual(self.text("kiroBarText", kiro(credits=credits), "en"), "0 of 1,000,000 · renews Dec 1")
        self.assertEqual(self.text("kiroBarText", kiro(credits=credits), "pt_BR"), "0 de 1.000.000 · renova em 01/12")

    def test_subtitle(self):
        self.assertEqual(self.text("kiroSubtitle", kiro(), "en"), "KIRO POWER · read Nov 28")
        self.assertEqual(self.text("kiroSubtitle", kiro(), "pt_BR"), "KIRO POWER · lido 28/11")

    def test_subtitle_with_an_old_read(self):
        account = kiro(readAt="2026-11-25T09:00:00Z", problem=FAILED)
        self.assertEqual(self.text("kiroSubtitle", account, "en"), "KIRO POWER · read Nov 25")

    def test_subtitle_never_read(self):
        account = kiro(**NEVER_READ, problem=FAILED)
        self.assertEqual(self.text("kiroSubtitle", account, "en"), "Not read yet")
        self.assertEqual(self.text("kiroSubtitle", account, "pt_BR"), "Ainda não lido")


def windows(p5, p7):
    """The two windows of a Claude card with these pcts."""
    return {"fiveHour": {"pct": p5, "resetsAt": "2026-11-28T15:30:00Z"},
            "sevenDay": {"pct": p7, "resetsAt": "2026-12-02T08:00:00Z", "expected": 50, "overPace": False}}


def item(key, pct, color):
    """One block of compactItems, as the rule says."""
    label = {"fiveHour": "5H", "sevenDay": "7D"}[key]
    return {"key": key, "label": label, "text": "—" if pct is None else f"{pct}%", "pct": pct, "color": color}


class CompactItemsTest(JsTestCase):
    """The two blocks of the compact form in a panel: 5H and 7D of the active account, with the colors of the cards."""
    path = LOGIC

    def items(self, account, high=80, mid=60, lang="en"):
        try:
            return self.js.call("compactItems", account, high, mid, lang)
        except AssertionError as error:
            if "of undefined" in str(error) and "apply" in str(error):
                self.fail("logic.js has no function compactItems(account, highPct, midPct, lang)")
            raise

    def check(self, p5, p7, c5, c7, high=80, mid=60):
        account = card(active=True, **windows(p5, p7))
        self.assertEqual(self.items(account, high, mid),
                         [item("fiveHour", p5, c5), item("sevenDay", p7, c7)])

    def test_both_under_the_middle(self):
        self.check(9, 46, GREEN, GREEN)

    def test_five_hour_at_80_only(self):
        self.check(82, 51, RED, GREEN)

    def test_seven_day_at_80_only(self):
        self.check(51, 88, GREEN, RED)

    def test_both_at_80(self):
        self.check(85, 90, RED, RED)

    def test_zero_is_gray(self):
        self.check(0, 0, GRAY, GRAY)

    def test_limits_of_main_qml(self):
        cases = [(1, GREEN), (59, GREEN), (60, YELLOW), (79, YELLOW), (80, RED), (100, RED)]
        for pct, color in cases:
            with self.subTest(pct=pct):
                self.check(pct, 9, color, GREEN)
                self.check(9, pct, GREEN, color)

    def test_limits_come_from_the_caller(self):
        cases = [(69, GREEN), (70, YELLOW), (85, YELLOW), (89, YELLOW), (90, RED)]
        for pct, color in cases:
            with self.subTest(pct=pct):
                self.check(pct, pct, color, color, high=90, mid=70)

    def test_null_pct(self):
        self.check(None, 46, GRAY, GREEN)
        self.check(9, None, GREEN, GRAY)

    def test_pct_that_is_not_a_number(self):
        account = card(active=True, fiveHour={"pct": "50", "resetsAt": None}, sevenDay={"resetsAt": None})
        self.assertEqual(self.items(account), [item("fiveHour", None, GRAY), item("sevenDay", None, GRAY)])

    def test_missing_window(self):
        account = card(active=True, **windows(9, 46))
        del account["fiveHour"]
        self.assertEqual(self.items(account), [item("fiveHour", None, GRAY), item("sevenDay", 46, GREEN)])
        account = card(active=True, **windows(9, 46))
        account["sevenDay"] = None
        self.assertEqual(self.items(account), [item("fiveHour", 9, GREEN), item("sevenDay", None, GRAY)])

    def test_no_account(self):
        self.assertEqual(self.items(None), [item("fiveHour", None, GRAY), item("sevenDay", None, GRAY)])

    def test_static_account(self):
        # Codex has numbers (0 and 10) and Kiro its credits, but neither is the active Claude account
        for account in (CODEX, kiro()):
            with self.subTest(kind=account["kind"]):
                self.assertEqual(self.items(account), [item("fiveHour", None, GRAY), item("sevenDay", None, GRAY)])

    def test_labels_in_both_languages(self):
        account = card(active=True, **windows(9, 46))
        for lang in ("en", "pt_BR"):
            with self.subTest(lang=lang):
                found = self.items(account, 80, 60, lang)
                self.assertEqual([i["label"] for i in found], ["5H", "7D"])
                self.assertEqual([i["text"] for i in found], ["9%", "46%"])


class CompactTipTest(JsTestCase):
    """Tooltip of the compact form: the name of the active account (the panel does not show it) and the suggestion."""
    path = LOGIC

    def tip(self, account, suggested, error, lang="en"):
        try:
            return self.js.call("compactTip", account, suggested, error, lang)
        except AssertionError as error:
            if "of undefined" in str(error) and "apply" in str(error):
                self.fail("logic.js has no function compactTip(account, suggested, errorMessage, lang)")
            raise

    def active(self, p5=9, p7=46, name="team-3"):
        return card(active=True, name=name, email=f"{name}@example.com", rank=4, **windows(p5, p7))

    def test_normal(self):
        self.assertEqual(self.tip(self.active(), None, ""),
                         {"main": "team-3", "sub": "5 hours: 9% · 7 days: 46%"})
        self.assertEqual(self.tip(self.active(), None, "", "pt_BR"),
                         {"main": "team-3", "sub": "5 horas: 9% · 7 dias: 46%"})

    def test_with_suggestion(self):
        suggested = card(name="team-1", rank=1)
        self.assertEqual(self.tip(self.active(), suggested, ""),
                         {"main": "team-3", "sub": "5 hours: 9% · 7 days: 46%\nSuggestion: switch to team-1."})
        self.assertEqual(self.tip(self.active(), suggested, "", "pt_BR"),
                         {"main": "team-3", "sub": "5 horas: 9% · 7 dias: 46%\nSugestão: trocar para team-1."})

    def test_without_suggestion(self):
        for error in ("", None):
            with self.subTest(error=error):
                self.assertNotIn("\n", self.tip(self.active(), None, error)["sub"])

    def test_no_account(self):
        self.assertEqual(self.tip(None, None, ""), {"main": "ccdeck", "sub": "No active account"})
        self.assertEqual(self.tip(None, None, "", "pt_BR"), {"main": "ccdeck", "sub": "Nenhuma conta ativa"})

    def test_no_account_with_suggestion(self):
        self.assertEqual(self.tip(None, card(name="team-1", rank=1), ""),
                         {"main": "ccdeck", "sub": "No active account\nSuggestion: switch to team-1."})

    def test_with_error(self):
        error = "ccswap list failed: boom"
        self.assertEqual(self.tip(self.active(), None, error),
                         {"main": "team-3", "sub": "5 hours: 9% · 7 days: 46%\n" + error})
        self.assertEqual(self.tip(None, None, error), {"main": "ccdeck", "sub": "No active account\n" + error})

    def test_with_suggestion_and_error(self):
        error = "O ccswap list falhou: boom"
        self.assertEqual(self.tip(self.active(), card(name="team-1", rank=1), error, "pt_BR"),
                         {"main": "team-3",
                          "sub": "5 horas: 9% · 7 dias: 46%\nSugestão: trocar para team-1.\n" + error})

    def test_window_without_data(self):
        self.assertEqual(self.tip(self.active(None, 46), None, "")["sub"], "5 hours: — · 7 days: 46%")
        account = self.active()
        del account["sevenDay"]
        self.assertEqual(self.tip(account, None, "")["sub"], "5 hours: 9% · 7 days: —")
        self.assertEqual(self.tip(self.active(0, 0), None, "")["sub"], "5 hours: 0% · 7 days: 0%")

    def test_name_with_hyphens_as_it_is(self):
        # a tooltip is not a wrapping text: the names keep their plain hyphens
        name, other = "shared-account-long-name", "team-1"
        tip = self.tip(self.active(name=name), card(name=other, rank=1), "")
        self.assertEqual(tip["main"], name)
        self.assertTrue(tip["sub"].endswith("Suggestion: switch to team-1."))
        self.assertNotIn("‑", tip["main"] + tip["sub"])


def tr_keys():
    """English texts passed as literals to Tr.tr(lang, "...") in the QML and JS of the widget, with the file."""
    keys = []
    files = [f for f in sorted(CONTENTS.rglob("*")) if f.suffix in (".qml", ".js") and f.name != "translations.js"]
    for file in files:
        text = file.read_text(encoding="utf-8")
        for match in re.finditer(r"\bTr\.tr\(", text):
            # skip the first argument (it may have parentheses), up to the comma at depth 0
            i, depth = match.end(), 0
            while i < len(text) and not (text[i] == "," and depth == 0):
                depth += {"(": 1, ")": -1}.get(text[i], 0)
                i += 1
            literal = re.match(r'\s*("(?:[^"\\]|\\.)*")', text[i + 1:])
            if literal:
                keys.append((file.name, json.loads(literal.group(1))))
    return keys


class TranslationTest(JsTestCase):
    """Every English text has pt_BR, the %n match, resolve, errorText and dateFormat."""
    path = TRANSLATIONS

    def test_every_key_used_has_pt_br(self):
        catalog = self.js.get("CATALOG")["pt_BR"]
        keys = tr_keys()
        self.assertGreater(len(keys), 40)
        used = [(name, key) for name, key in keys] + [("ERRORS", v) for v in self.js.get("ERRORS").values()]
        missing = sorted({f"{name}: {key}" for name, key in used if key not in catalog})
        self.assertEqual(missing, [])

    def test_kiro_texts_have_pt_br(self):
        catalog = self.js.get("CATALOG")["pt_BR"]
        for key, value in KIRO_TEXTS.items():
            with self.subTest(key=key):
                self.assertEqual(catalog.get(key), value)

    def test_compact_texts_have_pt_br(self):
        catalog = self.js.get("CATALOG")["pt_BR"]
        for key, value in COMPACT_TEXTS.items():
            with self.subTest(key=key):
                self.assertEqual(catalog.get(key), value)

    def test_compact_texts_are_used(self):
        # the keys of the compact form are passed to Tr.tr in the widget (logic.js or CompactView.qml)
        used = {key for _, key in tr_keys()}
        for key in COMPACT_TEXTS:
            with self.subTest(key=key):
                self.assertTrue(key in used, f"{key!r} is not passed to Tr.tr in logic.js or a .qml")

    def test_expired_word(self):
        self.assertEqual(self.js.get("CATALOG")["pt_BR"].get("expired"), "vencido")

    def test_placeholders_match(self):
        for key, value in self.js.get("CATALOG")["pt_BR"].items():
            with self.subTest(key=key):
                self.assertEqual(sorted(re.findall(r"%\d", key)), sorted(re.findall(r"%\d", value)))

    def test_resolve(self):
        cases = [(("system", ["pt-BR"]), "pt_BR"), (("system", ["fr"]), "en"), (("system", []), "en"),
                 (("system", ["fr", "pt-PT"]), "pt_BR"), (("system", ["en-US", "pt-BR"]), "en"),
                 (("en", ["pt-BR"]), "en"), (("pt_BR", ["en-US"]), "pt_BR"), ((None, None), "en")]
        for args, lang in cases:
            with self.subTest(args=args):
                self.assertEqual(self.js.call("resolve", *args), lang)

    def test_error_text_with_detail_in_the_text(self):
        self.assertEqual(self.js.call("errorText", "en", "not_found", "x@example.com"),
                         "Account x@example.com was not found in ccswap.")
        self.assertEqual(self.js.call("errorText", "pt_BR", "not_found", "x@example.com"),
                         "Conta x@example.com não encontrada no ccswap.")

    def test_error_text_with_detail_after_a_colon(self):
        self.assertEqual(self.js.call("errorText", "en", "ccswap_failed", "boom"), "ccswap list failed: boom")
        self.assertEqual(self.js.call("errorText", "pt_BR", "ccswap_failed", "boom"), "O ccswap list falhou: boom")

    def test_error_text_without_detail(self):
        self.assertEqual(self.js.call("errorText", "en", "ccswap_failed", ""), "ccswap list failed.")
        self.assertEqual(self.js.call("errorText", "en", "ccswap_failed", None), "ccswap list failed.")

    def test_error_text_unknown_code(self):
        self.assertEqual(self.js.call("errorText", "en", "bogus", ""), "Could not read the accounts.")

    def test_timeout_without_number(self):
        # list 40 s, switch 90 s; the message does not say a number
        en = self.js.call("errorText", "en", "timeout", "")
        pt = self.js.call("errorText", "pt_BR", "timeout", "")
        self.assertEqual(en, "ccswap took too long. Refresh to check the active account.")
        self.assertNotRegex(pt, r"\d")
        self.assertNotEqual(pt, en)

    def test_date_format(self):
        self.assertEqual(self.js.call("dateFormat", "en", False), "MMM d")
        self.assertEqual(self.js.call("dateFormat", "en", True), "MMM d, HH:mm")
        self.assertEqual(self.js.call("dateFormat", "pt_BR", False), "dd/MM")
        self.assertEqual(self.js.call("dateFormat", "pt_BR", True), "dd/MM HH:mm")
        self.assertEqual(self.js.call("dateFormat", "fr", False), "MMM d")

    def test_locale_name(self):
        self.assertEqual(self.js.call("localeName", "pt_BR"), "pt_BR")
        self.assertEqual(self.js.call("localeName", "fr"), "en_US")


if __name__ == "__main__":
    unittest.main()
