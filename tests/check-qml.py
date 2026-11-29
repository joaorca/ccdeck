#!/usr/bin/env python3
# title:       check-qml
# description: Compiles the QML of the widget and draws the cards (and the header) off screen to find a card that goes
#              past the edge
# author:      João R C Almeida
# created:     2026-11-28
# type:        read (only writes the images in the output folder)
# usage:       python3 tests/check-qml.py [--lang en|pt_BR] [--demo] [--out FOLDER] [WIDTH ...]
#
# No install and no Plasma: uses the system PyQt6 (python3-pyqt6) in offscreen mode.
# 1. Compiles main.qml, AccountCard.qml, Header.qml, config.qml and configGeneral.qml, with the Plasma modules.
# 2. Builds a test QML with a grid of AccountCard (the component of the widget, loaded as it is), with the limits of
#    main.qml (its readonly properties), the data of tests/accounts.json and built cases (two badges, expired login,
#    a login at exactly 7 days without a badge, #1 with login, over the pace at 50% and at 85%, an account out of the
#    suggestion (free null, no 7-day usage), a long name whose name and badges must shrink to fit, and the Kiro card
#    with a problem and an old read, never read, without a limit and with a long plan name); --demo draws only the
#    accounts of the file (image for the README).
# 3. For each grid width, measures the name row of each card, checks the texts shown on the marked cards (CHECKS,
#    CONTAINS and ABSENT), that no card shows "null", "undefined" or "NaN" and that the Kiro and Codex cards have
#    different icons, and saves a PNG (cards-...png).
# 4. For each width, draws the Header with the accounts of the file (active account, updated 30 s ago), checks that it
#    shows no bad text and saves a PNG (header-...png). With --demo, also draws the widget as on the desktop, the
#    Header above the cards (shot-...png, the image of the README).
# The icons come from the Breeze Dark theme in /usr/share/icons (the cards are dark), when it is installed.
# Default widths: 596 (default size of 620), 588 (cards of 290 px) and 216 (one narrow column: the minimum width of
# 240). Exits with 1 if some QML does not compile, the test QML does not load, a card goes past the edge, a text check
# or the icon check fails or Qt logs a runtime error (TypeError, ReferenceError, "Unable to assign").
# Only the cards and the header run here; the rest of main.qml (DataSource, timers, notification) and the settings
# page are only compiled, so a runtime error there does not fail the check.
import argparse
import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# the Qt log goes to the journal by default; here it must reach the terminal
os.environ["QT_FORCE_STDERR_LOGGING"] = "1"
from PyQt6.QtCore import QPointF, QTimer, QUrl, qInstallMessageHandler  # noqa: E402
from PyQt6.QtGui import QColor, QGuiApplication, QIcon  # noqa: E402
from PyQt6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402
from PyQt6.QtQuick import QQuickItem, QQuickView  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CONTENTS = ROOT / "package/contents"
MAIN = CONTENTS / "ui/main.qml"
COMPILED = [MAIN, CONTENTS / "ui/AccountCard.qml", CONTENTS / "ui/Header.qml", CONTENTS / "config/config.qml",
            CONTENTS / "ui/configGeneral.qml"]
# the folder of the widget QML (AccountCard, Header) and logic.js, imported by the test QML
UI = QUrl.fromLocalFile(str(CONTENTS / "ui")).toString()
LOGIC = QUrl.fromLocalFile(str(CONTENTS / "ui/logic.js")).toString()
# limits that main.qml passes to each AccountCard (its readonly properties)
LIMITS = ("highPct", "midPct", "loginWarnDays", "loginAlertDays")
DATA = HERE / "accounts.json"
# when tests/accounts.json was generated: the countdowns are computed from it, so the images do not change with the date
GENERATED = datetime(2026, 11, 28, 20, 26, 13, tzinfo=timezone.utc)
# runtime errors of the QML (a broken binding) that fail the check
RUNTIME_ERRORS = ("TypeError", "ReferenceError", "Unable to assign")
runtime_errors = []
# texts that a marked card (key "check" in its data) must show, in each language (one text or a list, each the whole
# text of an item)
CHECKS = {
    "login-expired": {"en": "login expired", "pt_BR": "login vencido"},
    "login-1d": {"en": "login 1d", "pt_BR": "login 1d"},
    "free-null": {"en": "—", "pt_BR": "—"},
    # Kiro: one credits bar, its percentage
    "kiro": {"en": ["18%", "Credits"], "pt_BR": ["18%", "Créditos"]},
    "kiro-problem": {"en": "18%", "pt_BR": "18%"},
    "kiro-never": {"en": "—", "pt_BR": "—"},
    "kiro-no-limit": {"en": "—", "pt_BR": "—"},
}
# parts of texts that a marked card must show (each inside the text of some item), in each language
CONTAINS = {
    # below the bar "1,820 of 10,000 · renews Dec 1"; the plan in the subtitle
    "kiro": {"en": ["of 10,000", "KIRO POWER"], "pt_BR": ["de 10.000", "KIRO POWER"]},
    "kiro-problem": {"en": ["of 10,000", "KIRO POWER"], "pt_BR": ["de 10.000", "KIRO POWER"]},
    "kiro-never": {"en": ["Not read yet"], "pt_BR": ["Ainda não lido"]},
    "kiro-no-limit": {"en": ["1,820 credits used"], "pt_BR": ["1.820 créditos usados"]},
    "kiro-long": {"en": ["KIRO EXAMPLE PLAN"], "pt_BR": ["KIRO EXAMPLE PLAN"]},
}
# start of a text that a marked card must not show, in each language (one or a list): the login badge only under 7
# days; the Kiro card has no 5-hour or 7-day bar and is not ChatGPT
KIRO_ABSENT = {"en": ["5 hours", "7 days", "ChatGPT"], "pt_BR": ["5 horas", "7 dias", "ChatGPT"]}
ABSENT = {
    "login-7d": {"en": "login ", "pt_BR": "login "},
    "kiro": KIRO_ABSENT,
    "kiro-never": KIRO_ABSENT,
    "kiro-no-limit": KIRO_ABSENT,
}
# texts that no card may show (a null or a broken number in a binding)
BAD_TEXTS = ("null", "undefined", "NaN")


def qt_message(mode, context, message):
    """Prints every Qt message and keeps the runtime errors of the QML."""
    bad = any(e in message for e in RUNTIME_ERRORS)
    if bad:
        runtime_errors.append(message)
    print(f"  {'RUNTIME ERROR' if bad else 'qt'}: {message}", file=sys.stderr)


def limits():
    """Values of the limits in main.qml, as {name: number}."""
    text = MAIN.read_text(encoding="utf-8")
    found = dict(re.findall(r"^\s*readonly property int (\w+): (\d+)\s*$", text, re.MULTILINE))
    missing = [name for name in LIMITS if name not in found]
    if missing:
        sys.exit(f"limits not found in main.qml: {missing}")
    return {name: int(found[name]) for name in LIMITS}


def compile_qml(path):
    engine = QQmlEngine()
    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(path)), QQmlComponent.CompilationMode.PreferSynchronous)
    print(f"compiling {path.relative_to(ROOT)}: {comp.status().name}")
    for e in comp.errors():
        print("  ", e.toString())
    return comp.status() == QQmlComponent.Status.Ready


def expires(days):
    """Login that expires in so many days after GENERATED, as ccdeck_data.py writes it."""
    return {"days": days, "expiresAt": (GENERATED + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")}


def accounts(demo):
    data = json.loads(DATA.read_text(encoding="utf-8"))["accounts"]
    if demo:
        return data
    byname = {a["name"]: a for a in data}
    extra = []

    def add(base, **kw):
        a = copy.deepcopy(byname[base])
        a.update(kw)
        extra.append(a)

    add("shared", login=expires(1.5), check="login-1d")
    add("team-3", login=expires(0.4))
    add("team-2", rank=1, login=expires(6.2))
    add("team-6", login=expires(-0.5), check="login-expired")
    add("team-1", login=expires(7.0), check="login-7d")
    # out of the suggestion (unusable): free null, without 7-day usage, last in the rank
    add("team-5", rank=len(data) + 1, free=None, check="free-null",
        sevenDay={"pct": None, "resetsAt": None, "expected": None, "overPace": False})
    week = copy.deepcopy(byname["team-4"]["sevenDay"])
    week.update(pct=85, overPace=True)
    add("team-4", sevenDay=week)
    week = copy.deepcopy(byname["team-2"]["sevenDay"])
    week.update(pct=50, overPace=True)
    add("team-2", sevenDay=week, rank=3, free=50)
    # long name: the badges must shrink so that the row fits in the card
    long = {"name": "shared-account1", "email": "shared-account1@example.com"}
    add("shared", **long, login=expires(-0.5))
    add("shared", **long, login=expires(-0.5), rank=1)
    # Kiro: as in the file; the last read failed (the read is 3 days old); never read (only the problem); no limit;
    # a long plan name in the subtitle
    add("Kiro", check="kiro")
    add("Kiro", check="kiro-problem", readAt=(GENERATED - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        problem={"code": "kiro_failed", "detail": "token expired"})
    add("Kiro", check="kiro-never", plan=None, readAt=None, credits=None, problem={"code": "kiro_timeout", "detail": ""})
    add("Kiro", check="kiro-no-limit",
        credits={"used": 1819.81, "limit": None, "pct": None, "resetsOn": "2026-12-01"})
    add("Kiro", check="kiro-long", plan="KIRO EXAMPLE PLAN WITH A LONG NAME")
    return data + extra


def test_qml(width, lang, demo):
    # --demo: a margin like the widget's, which also keeps the offscreen pointer (at 0, 0) off the first card
    margin = 12 if demo else 0
    card_limits = "\n".join(f"                            {name}: {value}" for name, value in limits().items())
    return f"""
import QtQuick
import QtQuick.Layouts
import "{UI}"
Rectangle {{
    id: root
    color: "#20262b"
    width: {width + 2 * margin}
    height: grid.implicitHeight + {2 * margin}
    property string lang: {json.dumps(lang)}
    property real now: Date.parse({json.dumps(GENERATED.strftime("%Y-%m-%dT%H:%M:%SZ"))})
    property var accounts: {json.dumps(accounts(demo), ensure_ascii=False)}
                GridLayout {{
                    id: grid
                    objectName: "grid"
                    x: {margin}
                    y: {margin}
                    readonly property int cardMinWidth: 290
                    width: {width}
                    columns: Math.max(1, Math.floor((width + columnSpacing) / (cardMinWidth + columnSpacing)))
                    columnSpacing: 8
                    rowSpacing: 8
                    Repeater {{
                        model: root.accounts
                        delegate: AccountCard {{
                            lang: root.lang
                            now: root.now
                            running: false
{card_limits}
                        }}
                    }}
                }}
}}
"""


def header_qml(width, lang, demo):
    """Test QML of the Header: the accounts of the file, the active one in the badge, updated 30 seconds ago."""
    margin = 12 if demo else 0
    data = json.loads(DATA.read_text(encoding="utf-8"))["accounts"]
    return f"""
import QtQuick
import "{UI}"
import "{LOGIC}" as Logic
Rectangle {{
    id: root
    color: "#20262b"
    width: {width + 2 * margin}
    height: header.implicitHeight + {2 * margin}
    property var accounts: {json.dumps(data, ensure_ascii=False)}
    property real now: Date.parse({json.dumps(GENERATED.strftime("%Y-%m-%dT%H:%M:%SZ"))})
    Header {{
        id: header
        objectName: "header"
        x: {margin}
        y: {margin}
        width: {width}
        lang: {json.dumps(lang)}
        now: root.now
        running: false
        errorMessage: ""
        activeAccount: root.accounts.find(a => a.active) || null
        suggested: Logic.suggestion(root.accounts, {limits()["highPct"]})
        switching: ""
        switched: ""
        updatedAt: root.now - 30000
    }}
}}
"""


def texts(item):
    """Texts of the visible Text items inside item."""
    found = []
    for child in item.childItems():
        if not child.isVisible():
            continue
        value = child.property("text")
        if isinstance(value, str) and value:
            found.append(value)
        found += texts(child)
    return found


def listed(table, md, lang):
    """The texts of table for the check of the card in lang, always as a list."""
    value = table.get(md.get("check"), {}).get(lang)
    return [] if value is None else [value] if isinstance(value, str) else list(value)


def check_texts(md, shown, lang):
    """Problems with the texts of one card: a marked card without its text, or a bad text."""
    problems = [f"shows {t!r}" for t in shown if any(bad in t for bad in BAD_TEXTS)]
    problems += [f"does not show {e!r}" for e in listed(CHECKS, md, lang) if e not in shown]
    problems += [f"does not show a text with {e!r}" for e in listed(CONTAINS, md, lang)
                 if not any(e in t for t in shown)]
    for absent in listed(ABSENT, md, lang):
        problems += [f"shows {t!r}" for t in shown if t.startswith(absent)]
    return problems


def icon_sources(item):
    """Sources of the visible theme icons (Kirigami.Icon) inside item."""
    found = []
    for child in item.childItems():
        if not child.isVisible():
            continue
        if child.property("isMask") is not None and child.property("source") is not None:
            source = child.property("source")
            found.append(source.toString() if hasattr(source, "toString") else str(source))
        found += icon_sources(child)
    return found


def render(app, qml_path, png_path, lang="en"):
    """Draws and measures; returns how many cards go past the edge or fail a text check, or None if the test QML does
    not load."""
    view = QQuickView()
    view.setSource(QUrl.fromLocalFile(str(qml_path)))
    for e in view.errors():
        print("  ERROR", e.toString())
    if view.errors():
        return None
    view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    view.show()
    result = {"overflow": 0}

    def measure():
        try:
            icons = {}  # icon sources of each kind of card
            grid = view.rootObject().findChild(QQuickItem, "grid")
            for card in grid.childItems():
                md = card.property("modelData")
                if md is None:
                    continue
                md = md.toVariant() if hasattr(md, "toVariant") else md
                col = card.childItems()[0].childItems()[1]
                head = col.childItems()[0]
                visible = [c for c in head.childItems() if c.isVisible()]
                right = max(c.mapToItem(card, QPointF(c.width(), 0)).x() for c in visible)
                over = right > card.width() - 9 + 0.5
                problems = check_texts(md, texts(card), lang)
                icons.setdefault(md.get("kind"), set()).update(icon_sources(card))
                result["overflow"] += over or bool(problems)
                parts = " ".join(f"{(c.property('text') or c.property('label'))!r}:{c.width():.0f}" for c in visible)
                print(f"  {md.get('name'):16} card {card.width():.0f} {'PAST THE EDGE' if over else 'ok':14} {parts}")
                for problem in problems:
                    print(f"  {md.get('name'):16} TEXT CHECK: {problem}")
            # the icon comes from the kind of the card: Kiro is not drawn as Codex
            print(f"  icons: {', '.join(f'{kind}={sorted(found)}' for kind, found in sorted(icons.items()))}")
            if icons.get("kiro") and icons.get("codex") and icons["kiro"] & icons["codex"]:
                print(f"  Kiro                 ICON CHECK: same icon as Codex {sorted(icons['kiro'] & icons['codex'])}")
                result["overflow"] += 1
            view.grabWindow().save(str(png_path))
        finally:
            app.quit()

    QTimer.singleShot(500, measure)
    app.exec()
    return result["overflow"]


def shot_qml(width, lang):
    """Test QML of the whole widget as on the desktop: its frame, the Header above and the cards of the file below
    (only --demo, for the README)."""
    data = json.loads(DATA.read_text(encoding="utf-8"))["accounts"]
    card_limits = "\n".join(f"                    {name}: {value}" for name, value in limits().items())
    return f"""
import QtQuick
import QtQuick.Layouts
import "{UI}"
import "{LOGIC}" as Logic
Item {{
    id: root
    width: {width + 24}
    height: frame.height
    property var accounts: {json.dumps(data, ensure_ascii=False)}
    property string lang: {json.dumps(lang)}
    property real now: Date.parse({json.dumps(GENERATED.strftime("%Y-%m-%dT%H:%M:%SZ"))})
    // the frame of fullRepresentation in main.qml
    Rectangle {{
        id: frame
        width: parent.width
        height: column.implicitHeight + 24
        color: "#ed20262b"
        radius: 18
        border.color: "#526068"
        border.width: 1
        ColumnLayout {{
            id: column
            x: 12
            y: 12
            width: {width}
            spacing: 8
            Header {{
                objectName: "header"
                Layout.fillWidth: true
                lang: root.lang
                now: root.now
                running: false
                errorMessage: ""
                activeAccount: root.accounts.find(a => a.active) || null
                suggested: Logic.suggestion(root.accounts, {limits()["highPct"]})
                switching: ""
                switched: ""
                updatedAt: root.now - 30000
            }}
            GridLayout {{
                Layout.fillWidth: true
                readonly property int cardMinWidth: 290
                columns: Math.max(1, Math.floor(({width} + columnSpacing) / (cardMinWidth + columnSpacing)))
                columnSpacing: 8
                rowSpacing: 8
                Repeater {{
                    model: root.accounts
                    delegate: AccountCard {{
                    lang: root.lang
                    now: root.now
                    running: false
{card_limits}
                    }}
                }}
            }}
        }}
    }}
}}
"""


def render_header(app, qml_path, png_path, transparent=False):
    """Draws the header (alone, or at the top of the whole widget); returns how many bad texts it shows, or None if the
    test QML does not load. transparent: the image keeps the transparency around the frame."""
    view = QQuickView()
    if transparent:
        view.setColor(QColor(0, 0, 0, 0))
    view.setSource(QUrl.fromLocalFile(str(qml_path)))
    for e in view.errors():
        print("  ERROR", e.toString())
    if view.errors():
        return None
    view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    view.show()
    result = {"bad": 0}

    def measure():
        try:
            header = view.rootObject().findChild(QQuickItem, "header")
            shown = texts(header)
            problems = [f"shows {t!r}" for t in shown if any(bad in t for bad in BAD_TEXTS)]
            result["bad"] = len(problems)
            print(f"  header {header.width():.0f}: {' | '.join(repr(t) for t in shown)}")
            for problem in problems:
                print(f"  header TEXT CHECK: {problem}")
            view.grabWindow().save(str(png_path))
        finally:
            app.quit()

    QTimer.singleShot(500, measure)
    app.exec()
    return result["bad"]


def main():
    parser = argparse.ArgumentParser(description="Compiles the QML of the widget and draws the cards off screen.")
    parser.add_argument("widths", nargs="*", type=int, default=[596, 588, 216], help="grid width in pixels")
    parser.add_argument("--lang", choices=["en", "pt_BR"], default="en", help="language of the texts (default: en)")
    parser.add_argument("--demo", action="store_true", help="only the accounts of tests/accounts.json, no built cases")
    parser.add_argument("--out", help="folder for the images (default: a new temporary folder)")
    args = parser.parse_args()
    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="check-qml-"))
    out.mkdir(parents=True, exist_ok=True)

    qInstallMessageHandler(qt_message)
    app = QGuiApplication(sys.argv[:1])
    # icons of the theme offscreen (no Plasma platform theme here): Breeze Dark, as the cards are dark
    QIcon.setThemeSearchPaths(QIcon.themeSearchPaths() + ["/usr/share/icons"])
    QIcon.setThemeName("breeze-dark")
    ok = all([compile_qml(path) for path in COMPILED])
    total, broken, header_bad = 0, False, 0
    for width in args.widths:
        suffix = f"{args.lang}-{width}{'-demo' if args.demo else ''}"
        qml_path = out / f"cards-{suffix}.qml"
        qml_path.write_text(test_qml(width, args.lang, args.demo), encoding="utf-8")
        print(f"width {width}:")
        count = render(app, qml_path, out / f"cards-{suffix}.png", args.lang)
        broken = broken or count is None
        total += count or 0
        qml_path = out / f"header-{suffix}.qml"
        qml_path.write_text(header_qml(width, args.lang, args.demo), encoding="utf-8")
        count = render_header(app, qml_path, out / f"header-{suffix}.png")
        broken = broken or count is None
        header_bad += count or 0
        if args.demo:
            qml_path = out / f"shot-{suffix}.qml"
            qml_path.write_text(shot_qml(width, args.lang), encoding="utf-8")
            count = render_header(app, qml_path, out / f"shot-{suffix}.png", transparent=True)
            broken = broken or count is None
            header_bad += count or 0
    print(f"images in {out}")
    drawn = ("test QML did not load" if broken else
             f"{total} card(s) past the edge or failing a text or icon check, {header_bad} bad text(s) in the header")
    print(f"result: {'compiles' if ok else 'does NOT compile'}, {drawn}, {len(runtime_errors)} runtime error(s)")
    sys.exit(0 if ok and not broken and total == 0 and header_bad == 0 and not runtime_errors else 1)


if __name__ == "__main__":
    main()
