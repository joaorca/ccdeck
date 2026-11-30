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
# 1. Compiles main.qml, AccountCard.qml, CardGrid.qml, Header.qml, config.qml, configGeneral.qml and CompactView.qml,
#    with the Plasma modules.
# 2. Builds a test QML with the CardGrid of the widget (loaded as it is, the same grid main.qml uses), with the limits
#    of main.qml (its readonly properties), the data of tests/accounts.json and built cases (two badges, expired login,
#    a login at exactly 7 days without a badge, #1 with login, over the pace at 50% and at 85%, an account out of the
#    suggestion (free null, no 7-day usage), long names (a shared account with an expired login, the same as the #1,
#    the same with a login of 1 day, an 18-letter name without a badge and a 26-letter name that wraps at 216), the
#    Kiro card with a problem and an old read, never read, without a limit and with a long plan name, and accounts at
#    0% (active, 5-hour window open, free null)); --demo draws only the accounts of the file (image for the README).
# 3. For each grid width, measures each card: the name (objectName "accountName") is whole (the name with
#    non-breaking hyphens, not truncated, as wide as its text, no "…") and inside the card; it wraps only as the last
#    resort, in "below", when it is wider than the whole name row; the badges (objectName "badge") show the labels of
#    the badgeMode of the card (long or short, by the rule of badge_labels() below) and are not truncated; the
#    badgeMode is the one the widths ask for (long when the long row fits, short when only the short row fits, below
#    otherwise; the widths of the texts are measured with a hidden Text of the test QML, so that the check does not
#    trust the card); in "below", the badges are in the badge row (objectName "badgeRow") under the name; no visible
#    item goes past the card (on the right inside its margin of 9, at the bottom inside its border of 2); the cards of
#    a grid row (the cards whose spans overlap) have the same height (84, or more when one of them is "below") and
#    their name rows start at the same distance from the top. Also checks the texts shown on the marked cards
#    (CHECKS, CONTAINS and ABSENT), that no card shows "null", "undefined" or "NaN", that the Kiro and Codex cards
#    have different icons, that the cards are in the order of the data, that the grid has the width it was given and
#    every card the width of one column (cell_width), that every "0%" shown is gray (#aeb6be, also on the Codex
#    card), and saves a PNG (cards-...png). Without --demo, the same for small sets (one card; three cards; a card in
#    "below" beside a common one: cards-...-one.png, -three.png, -below.png), and at the end the run must have drawn
#    at least one card in each badgeMode when the widths include 216 (so that the short and the below rows are really
#    checked).
# 4. For each width, draws the Header with the accounts of the file (active account, updated 30 s ago), checks that it
#    shows no bad text and fits in the width (no wider, no item past its right edge), that the badge of the active
#    account (objectName "activeName") shows the whole name ("✦ <name>" or "⚠ <name>", non-breaking hyphens, not
#    truncated, inside its badge; it wraps only when it is wider than all the room of the badge), that the title
#    (objectName "title") is whole or hidden, and visible at 588 or more, and saves a PNG (header-...png). Without
#    --demo, the same with the active account renamed to an 18-letter and to a 26-letter name (header-...-long.png,
#    -verylong.png), and with the message of an account with hyphens just activated (header-...-switched.png): the
#    message is whole (wrapped, not truncated) or hidden, shown when the name fits beside the badge (and always at 588
#    or more), and never breaks inside the name (non-breaking hyphens, at least as wide as the name). These header
#    cases also run at 300 and 400 px (HEADER_WIDTHS). With --demo, also draws the widget as on the desktop, the
#    Header above the cards (shot-...png, the image of the README), checks the Header the same way and measures its
#    grid as in 3, as wide as the column.
# 5. Draws the compact form (CompactView.qml, the representation of the widget in a panel) in horizontal panels of 32,
#    44 and 64 px of height and in vertical panels of 36, 48 and 64 px of width, each CompactView inside a RowLayout
#    (horizontal) or a ColumnLayout (vertical), as the panel lays out its applets, with items =
#    Logic.compactItems(account, highPct, midPct, lang) for the cases of compact_cases() (the active account of the
#    file at 9/46; 82/51, 51/88 and 85/90 for the color at 80 in one window, in the other and in both; 0/0; 59/60,
#    79/80 and 100/100; a null pct; no 7-day window; a 26-letter name; no account; Codex). For each case: the visible
#    texts are only "5H", "7D" and the two numbers (no account name, no null/undefined/NaN), not truncated; each
#    number and its bar fill have the color of the rule (pct_color(), the colors of the cards); the fill is as wide as
#    the pct of its track, from its left; the bar is under the number (and, vertical, the label above the number);
#    nothing goes past the component; Layout.minimum = preferred = maximum Width (horizontal) or Height (vertical) is
#    the size of the content (up to 4 px of margin on each side) and the size the component gets, and it fills the
#    thickness of the panel. Saves compact-<lang>-h<height>.png and compact-<lang>-v<width>.png. With --demo, only the
#    active account of tests/accounts.json in a horizontal panel of 44: panel-<lang>.png (docs/panel.png, the image of
#    the README).
# The icons come from the Breeze Dark theme in /usr/share/icons (the cards are dark), when it is installed.
# Default widths: 596 (default size of 620), 588 (cards of 290 px) and 216 (one narrow column: the minimum width of
# 240). Exits with 1 if some QML does not compile, the test QML does not load, a card goes past the edge, a text check
# or the icon check fails or Qt logs a runtime error (TypeError, ReferenceError, "Unable to assign").
# Only the cards and the header run here; the rest of main.qml (DataSource, timers, notification) and the settings
# page are only compiled, so a runtime error there does not fail the check.
#
# Specification of CardGrid.qml (package/contents/ui/, used by main.qml inside its ScrollView and by this check):
#   root: one GridLayout (cards of at least 290 px, columnSpacing and rowSpacing 8); its children are the AccountCard
#     delegates, each with its modelData, in the order of the data (no second block, no wrapper: the cards are found
#     as children of the CardGrid itself). The width comes from the parent (width: scroll.availableWidth in main.qml,
#     width: or Layout.fillWidth here); every card is one column wide, also with fewer cards than columns.
#   properties, set by the parent as main.qml sets them on each AccountCard: accounts (var: the list of cards of
#     ccdeck_data.py, in its order), lang (string), now (real, milliseconds), running (bool), highPct, midPct,
#     loginWarnDays, loginAlertDays (int, the readonly properties of main.qml).
#   signal activate(var account): a card asked to activate the account (main.qml: onActivate: account =>
#     root.switchAccount(account)).
# AccountCard.qml:
#   margins 9; the icon 28 px wide, 9 px before the column of the texts.
#   name row (objectName "nameRow", spacing 6): the name (Text, objectName "accountName", 13 px bold, never elided: as
#     wide as its text, with Logic.unbreakable; as the last resort it wraps, in "below", when it is wider than the
#     whole row, and the card gets taller), the badges, the subtitle of Codex and Kiro (visible only when it has a
#     text; it may elide), and the position: a Text of 11 px ("#2" / "2º", not on the #1 nor on Codex and Kiro) or the
#     badge of the #1.
#   badges (Pill, objectName "badge", property string "label" = Logic.badgeLabel(kind, account, short, lang,
#     highPct)): "shared" (shared accounts), login (login.days < loginWarnDays), "first" (rank 1); in this order.
#     Text of 10 px demibold, never elided; the badge is ceil(text width) + 10 wide; a badge with an empty label (the
#     short "shared") shows a theme icon instead of the text (a Kirigami.Icon) and is 22 wide.
#   readonly property string badgeMode: "long", "short" or "below", from the width of the name row (the widths of its
#     visible items plus 6 between each two) and the room for it (card width - 9 - 28 - 9 - 9):
#     "long": the long labels in the name row, when that row fits;
#     "short": the short labels in the name row, when the long row does not fit and the short one does;
#     "below": otherwise: the name row keeps only the name; the badges (short labels) and the position go to a row
#       under it (objectName "badgeRow", spacing 6, visible only in this mode), and the card gets taller (more than
#       84) so that nothing goes past its bottom edge (inside the border of 2).
#   height 84, or more in "below"; the cards of the same grid row have the same height (the tallest of the row), with
#     their content from the top.
#   The color of a percentage is Logic.pctColor (0% gray #aeb6be).
# CompactView.qml (package/contents/ui/, only QtQuick, QtQuick.Layouts and Kirigami: no Plasmoid; main.qml wraps it
#   in the MouseArea of its compactRepresentation and passes the Layout.* on):
#   properties: items (var, Logic.compactItems(activeAccount, highPct, midPct, lang): two {key, label, text, pct,
#     color}), vertical (bool, Plasmoid.formFactor === PlasmaCore.Types.Vertical), labelColor (color, default
#     Kirigami.Theme.textColor), trackColor (color, default "#3a4148").
#   two blocks (objectName "compactBlock"), 5 hours then 7 days, side by side (horizontal) or one under the other
#     (vertical); in each: the label (Text, objectName "compactLabel", 10 px, labelColor at opacity 0.7), the number
#     (Text, objectName "compactValue", 13 px bold, in the color of the item), the bar (Rectangle, objectName
#     "compactTrack", 34x4, radius 2, trackColor) under the number and its fill (Rectangle, objectName "compactFill",
#     from the left of the track, width track.width * pct / 100, 0 without pct, in the color of the item). In a
#     vertical panel the label is above the number and both texts use fontSizeMode Text.HorizontalFit with
#     minimumPixelSize 8; the track may be narrower than 34 to fit.
#   size: horizontal: Layout.minimumWidth = preferredWidth = maximumWidth = the width of the content (up to 4 px of
#     margin on each side), Layout.fillHeight true; vertical: the same with the heights, Layout.fillWidth true.
# Header.qml: the title (Text, objectName "title") is whole or hidden, never elided; the badge of the active account
#   (Text, objectName "activeName": "✦ <name>", or "⚠ <name>" for a shared account, with Logic.unbreakable) always
#   shows the whole name, wrapping only when it is wider than all the room of the badge; when the row does not fit,
#   the "x s ago" gives way first and then the title hides. A message with a name wraps around the name (never inside
#   it), or hides when the name has no room. No item past the right edge.
import argparse
import copy
from datetime import datetime, timedelta, timezone
import json
import math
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
from PyQt6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression, QQmlProperty  # noqa: E402
from PyQt6.QtQuick import QQuickItem, QQuickView  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CONTENTS = ROOT / "package/contents"
MAIN = CONTENTS / "ui/main.qml"
COMPILED = [MAIN, CONTENTS / "ui/AccountCard.qml", CONTENTS / "ui/CardGrid.qml", CONTENTS / "ui/Header.qml",
            CONTENTS / "config/config.qml", CONTENTS / "ui/configGeneral.qml", CONTENTS / "ui/CompactView.qml"]
# the folder of the widget QML (CardGrid, AccountCard, Header) and logic.js, imported by the test QML
UI = QUrl.fromLocalFile(str(CONTENTS / "ui")).toString()
LOGIC = QUrl.fromLocalFile(str(CONTENTS / "ui/logic.js")).toString()
# limits that main.qml passes to the CardGrid (its readonly properties)
LIMITS = ("highPct", "midPct", "loginWarnDays", "loginAlertDays")
DATA = HERE / "accounts.json"
# when tests/accounts.json was generated: the countdowns are computed from it, so the images do not change with the date
GENERATED = datetime(2026, 11, 28, 20, 26, 13, tzinfo=timezone.utc)
# runtime errors of the QML (a broken binding) that fail the check
RUNTIME_ERRORS = ("TypeError", "ReferenceError", "Unable to assign")
runtime_errors = []
# badge modes drawn in this run (the end of main() asks for all three when the widths include 216)
modes_seen = set()
# texts that a marked card (key "check" in its data) must show, in each language (one text or a list, each the whole
# text of an item); the badges are checked for every card by badge_labels()
CHECKS = {
    "free-null": {"en": "—", "pt_BR": "—"},
    # Kiro: one credits bar, its percentage
    "kiro": {"en": ["18%", "Credits"], "pt_BR": ["18%", "Créditos"]},
    "kiro-problem": {"en": "18%", "pt_BR": "18%"},
    "kiro-never": {"en": "—", "pt_BR": "—"},
    "kiro-no-limit": {"en": "—", "pt_BR": "—"},
    # at 0%: the card with its bars, the 0% in gray (checked for every card)
    "zero-active": {"en": ["5 hours", "7 days", "0%"], "pt_BR": ["5 horas", "7 dias", "0%"]},
    "zero-open": {"en": ["5 hours", "7 days", "0%"], "pt_BR": ["5 horas", "7 dias", "0%"]},
    "zero-free-null": {"en": ["5 hours", "7 days", "0%"], "pt_BR": ["5 horas", "7 dias", "0%"]},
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
# the card: height, margin around its content, the icon and the space after it, the spacing of the name and badge rows
HEIGHT = 84
MARGIN = 9
BORDER = 2
ICON = 28
ICON_GAP = 9
ROW_SPACING = 6
# fonts of the name, of the badges and of the position (pixel size, weight as in QML: 400 normal, 600 demibold, 700
# bold); the badge is its text + 10, the icon badge 22
NAME_FONT = (13, 700)
BADGE_FONT = (10, 600)
RANK_FONT = (11, 400)
# the status of the header ("x s ago", the messages)
STATUS_FONT = (11, 400)
BADGE_PAD = 10
ICON_BADGE = 22
MODES = ("long", "short", "below")
# a row that fits or misses by less than this is not judged (the rounding of the layout)
TOLERANCE = 3
# the columns of the grid: cards of at least 290 px, 8 px between them
CARD_MIN_WIDTH = 290
GAP = 8
# the gray of "—" and of 0%; the border of the suggested #1
GRAY = "#aeb6be"
# the other colors of a percentage (Logic.pctColor): under midPct, under highPct, at highPct or more
GREEN, YELLOW, RED = "#5ee0a0", "#ffce68", "#ff747b"
FIRST_BORDER = "#4fb3c8"
# the 18-letter name of the long cases (card without a badge; the active account in the header)
LONG_NAME = "design-team-backup"
# a 26-letter name: wider than the room of the name row of a card at 216 and of the header badge at 216; as a last
# resort it wraps (never cut, never past the edge)
VERY_LONG_NAME = "design-team-backup-account"
# a name with hyphens, in the message of an account just activated: the message wraps around the name, never inside it
HYPHEN_NAME = "shared-account-long-name"
# the names are shown with non-breaking hyphens (U+2011), so that a line never breaks inside a name
NB_HYPHEN = "\u2011"
# header widths between the narrow and the wide ones, where the messages wrap
HEADER_WIDTHS = (300, 400)
# the header around the badge of the active account when the title and the status give way: the dot, the button, the
# spacing between them and the padding of the badge
HEADER_AROUND_BADGE = 9 + 24 + 3 * 8 + 16
# the compact form in a panel (CompactView.qml): the thickness of a horizontal panel (its height) and of a vertical
# one (its width); the color of the panel strip and the space around each applet in the test QML (drawing only)
PANEL_HEIGHTS = (32, 44, 64)
PANEL_WIDTHS = (36, 48, 64)
PANEL_COLOR = "#2a2e32"
# text color of a Breeze Dark panel: outside Plasma, Kirigami.Theme.textColor is dark
PANEL_TEXT = "#fcfcfc"
PANEL_PAD = 6
# labels of the two blocks, written again here (the same in pt_BR)
COMPACT_LABELS = {"en": ("5H", "7D"), "pt_BR": ("5H", "7D")}
# the bar under each number (width, height in a horizontal panel) and its track; the label of 10 px, the number of
# 13 px bold; in a vertical panel the texts shrink to fit the width (Text.HorizontalFit) down to 8 px
TRACK = (34, 4)
TRACK_COLOR = "#3a4148"
LABEL_FONT = 10
VALUE_FONT = (13, 700)
COMPACT_MIN_FONT = 8
# room the CompactView may leave around its content, on each side along the panel
COMPACT_MARGIN = 4
# texts of the badges, written again here so that the check does not trust the widget
WORDS = {
    "en": {"shared": "shared", "login expired": "login expired", "login": "login", "expired": "expired",
           "use": "use"},
    "pt_BR": {"shared": "compartilhada", "login expired": "login vencido", "login": "login", "expired": "vencido",
              "use": "usar"},
}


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


def shown_name(name):
    """A name as the widget shows it: with non-breaking hyphens."""
    return (name or "").replace("-", NB_HYPHEN)


def rank_label(rank, lang):
    """Position in the suggestion: "#2" / "2º"."""
    return f"{rank}º" if lang == "pt_BR" else f"#{rank}"


def suggestable(a, high):
    """The rule of Logic.suggestion for one account with rank 1, written again: not active, free not null, no window
    at high or more."""
    if a.get("rank") != 1 or a.get("active") or a.get("free") is None:
        return False
    windows = [a.get("fiveHour"), a.get("sevenDay")]
    return not any(isinstance(w, dict) and w.get("pct") is not None and w["pct"] >= high for w in windows)


def badge_labels(a, short, lang):
    """Labels of the badges of a card, in their order, long or short (the rule of Logic.badgeLabel, written again);
    "" is the icon badge (the short "shared")."""
    lim, words = limits(), WORDS[lang]
    labels = []
    if a.get("static"):
        return labels
    if a.get("shared") is True:
        labels.append("" if short else words["shared"])
    login = a.get("login")
    if login and login["days"] < lim["loginWarnDays"]:
        days = login["days"]
        if days < 0:
            labels.append(words["expired"] if short else words["login expired"])
        else:
            value = f"{max(1, math.floor(days * 24))}h" if days < 1 else f"{math.floor(days)}d"
            labels.append(value if short else f"{words['login']} {value}")
    if a.get("rank") == 1:
        first = rank_label(1, lang)
        labels.append(first if short or not suggestable(a, lim["highPct"]) else f"{first} · {words['use']}")
    return labels


def cell_width(width):
    """Width of each card in a grid of that width, written again here: columns of at least CARD_MIN_WIDTH px with GAP
    between them, all of the same width (also when there are fewer cards than columns)."""
    columns = max(1, (width + GAP) // (CARD_MIN_WIDTH + GAP))
    return (width - (columns - 1) * GAP) / columns


def small_sets():
    """Small lists of accounts of the file, with fewer cards than columns at 596 and 588 (one card), or a last row
    with one card (three cards), and a card with its badges below the name (a long shared name with a login badge)
    beside a common one, so that the cards of a row of two columns must take the same height. Returns {name:
    accounts}."""
    data = json.loads(DATA.read_text(encoding="utf-8"))["accounts"]
    byname = {a["name"]: a for a in data}
    pick = lambda *names: [copy.deepcopy(byname[name]) for name in names]  # noqa: E731
    below = pick("shared", "team-2")
    below[0].update(name=HYPHEN_NAME, email=f"{HYPHEN_NAME}@example.com", login=expires(1.5))
    return {"one": pick("team-2"), "three": pick("team-2", "team-1", "team-4"), "below": below}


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
    # login expired: ccdeck_data.py sets free to null, so it is out of the suggestion (last in the rank)
    add("team-6", login=expires(-0.5), check="login-expired", free=None, rank=len(data) + 3)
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
    # long names: the name is never cut; the badges get short and, if that is not enough, go below the name
    long = {"name": "shared-account1", "email": "shared-account1@example.com"}
    add("shared", **long, login=expires(-0.5), check="long-two")
    add("shared", **long, login=expires(-0.5), rank=1, check="long-first")
    zero_week = {"pct": 0, "resetsAt": "2026-12-02T08:00:00Z", "expected": 50, "overPace": False}
    add("shared", **long, check="long-login", login=expires(1.5), free=100,
        fiveHour={"pct": 0, "resetsAt": None}, sevenDay=zero_week)
    add("team-1", name=LONG_NAME, email=f"{LONG_NAME}@example.com", check="long-name")
    # wider than the name row at 216: the name wraps (the last resort), the card gets taller
    add("team-4", name=VERY_LONG_NAME, email=f"{VERY_LONG_NAME}@example.com", check="very-long-name")
    # Kiro: as in the file; the last read failed (the read is 3 days old); never read (only the problem); no limit;
    # a long plan name in the subtitle
    add("Kiro", check="kiro")
    add("Kiro", check="kiro-problem", readAt=(GENERATED - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        problem={"code": "kiro_failed", "detail": "token expired"})
    add("Kiro", check="kiro-never", plan=None, readAt=None, credits=None, problem={"code": "kiro_timeout", "detail": ""})
    add("Kiro", check="kiro-no-limit",
        credits={"used": 1819.81, "limit": None, "pct": None, "resetsOn": "2026-12-01"})
    add("Kiro", check="kiro-long", plan="KIRO EXAMPLE PLAN WITH A LONG NAME")
    # at 0%: the 0% in gray
    add("team-3", check="zero-active", fiveHour={"pct": 0, "resetsAt": None}, sevenDay=zero_week)
    add("personal", check="zero-open",
        fiveHour={"pct": 0, "resetsAt": (GENERATED + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")})
    add("personal", check="zero-free-null", free=None, rank=len(data) + 2)
    return data + extra


# hidden Text of the test QML that measures the texts of the cards
PROBE = '    Text { objectName: "probe"; visible: false; textFormat: Text.PlainText }'


def test_qml(width, lang, demo, data=None):
    """Test QML of the CardGrid: the accounts of the file and the built cases (only the file with demo), or data."""
    # --demo: a margin like the widget's, which also keeps the offscreen pointer (at 0, 0) off the first card
    margin = 12 if demo else 0
    card_limits = "\n".join(f"        {name}: {value}" for name, value in limits().items())
    return f"""
import QtQuick
import "{UI}"
Rectangle {{
    id: root
    color: "#20262b"
    width: {width + 2 * margin}
    height: grid.implicitHeight + {2 * margin}
    property string lang: {json.dumps(lang)}
    property real now: Date.parse({json.dumps(GENERATED.strftime("%Y-%m-%dT%H:%M:%SZ"))})
    property var accounts: {json.dumps(accounts(demo) if data is None else data, ensure_ascii=False)}
{PROBE}
    CardGrid {{
        id: grid
        objectName: "cardGrid"
        x: {margin}
        y: {margin}
        width: {width}
        accounts: root.accounts
        lang: root.lang
        now: root.now
        running: false
{card_limits}
    }}
}}
"""


def header_data(active_name=None):
    """The accounts of the file; active_name renames the active account."""
    data = json.loads(DATA.read_text(encoding="utf-8"))["accounts"]
    if active_name:
        for a in data:
            if a.get("active"):
                a.update(name=active_name, email=f"{active_name}@example.com")
    return data


def header_qml(width, lang, demo, active_name=None, switched=""):
    """Test QML of the Header: the accounts of the file, the active one in the badge, updated 30 seconds ago;
    switched: the name of the account just activated (the message with the name)."""
    margin = 12 if demo else 0
    return f"""
import QtQuick
import "{UI}"
import "{LOGIC}" as Logic
Rectangle {{
    id: root
    color: "#20262b"
    width: {width + 2 * margin}
    height: header.implicitHeight + {2 * margin}
    property var accounts: {json.dumps(header_data(active_name), ensure_ascii=False)}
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
        switched: {json.dumps(switched)}
        updatedAt: root.now - 30000
    }}
{PROBE}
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


def named(item, name):
    """Items inside item (at any depth) with the objectName name."""
    found = []
    for child in item.childItems():
        if child.objectName() == name:
            found.append(child)
        found += named(child, name)
    return found


def visible_named(item, name):
    """The visible items inside item with the objectName name (and every parent up to item visible)."""
    found = []
    for child in item.childItems():
        if not child.isVisible():
            continue
        if child.objectName() == name:
            found.append(child)
        found += visible_named(child, name)
    return found


def visible_items(item):
    """Every visible item inside item, at any depth."""
    found = []
    for child in item.childItems():
        if child.isVisible():
            found.append(child)
            found += visible_items(child)
    return found


def visible_texts(item):
    """The visible Text items inside item, with their text and their color, as [(text, "#rrggbb")]."""
    found = []
    for child in item.childItems():
        if not child.isVisible():
            continue
        value, color = child.property("text"), child.property("color")
        if isinstance(value, str) and value and isinstance(color, QColor):
            found.append((value, color.name()))
        found += visible_texts(child)
    return found


def text_items(item):
    """The visible items inside item that have a text (Text), at any depth."""
    return [c for c in visible_items(item) if isinstance(c.property("text"), str) and c.property("truncated") is not None]


def cards_of(block):
    """The cards of a block (the delegates with a modelData), in the order of the screen (row, then column)."""
    found = []
    for card in block.childItems():
        md = card.property("modelData")
        if md is None:
            continue
        found.append((card, md.toVariant() if hasattr(md, "toVariant") else md))
    return sorted(found, key=lambda pair: (round(pair[0].y()), round(pair[0].x())))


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


def text_width(probe, text, font):
    """Width of a text in the font (pixel size, weight), measured by the hidden Text of the test QML."""
    QQmlProperty(probe, "font.pixelSize").write(font[0])
    QQmlProperty(probe, "font.weight").write(font[1])
    probe.setProperty("text", text)
    return float(probe.property("implicitWidth"))


def row_width(probe, md, lang, short):
    """Width the name row of a card asks for with the long or the short labels: the name, the badges and the position
    (not for the #1, which has its badge, nor for static cards), with ROW_SPACING between each two."""
    widths = [text_width(probe, shown_name(md.get("name")), NAME_FONT)]
    for label in badge_labels(md, short, lang):
        widths.append(ICON_BADGE if label == "" else math.ceil(text_width(probe, label, BADGE_FONT)) + BADGE_PAD)
    if not md.get("static") and md.get("rank") != 1:
        widths.append(text_width(probe, rank_label(md.get("rank"), lang), RANK_FONT))
    return sum(widths) + ROW_SPACING * (len(widths) - 1)


def allowed_modes(probe, md, lang, room):
    """The badge modes that the widths allow for a card (more than one when a row fits or misses by less than
    TOLERANCE)."""
    if md.get("static") or not badge_labels(md, False, lang):
        # nothing to shrink: the name row as it is, unless even the name and the position do not fit
        need = row_width(probe, md, lang, False)
        return {"long"} if need <= room - TOLERANCE else {"below"} if need >= room + TOLERANCE else {"long", "below"}
    allowed = set()
    long, short = row_width(probe, md, lang, False), row_width(probe, md, lang, True)
    if long <= room + TOLERANCE:
        allowed.add("long")
    if long > room - TOLERANCE:
        if short <= room + TOLERANCE:
            allowed.add("short")
        if short > room - TOLERANCE:
            allowed.add("below")
    return allowed


def card_problems(card, md, lang, probe):
    """Problems of the name, the badges, the badge mode and the edges of one card."""
    problems = []
    mode = card.property("badgeMode")
    if mode not in MODES:
        problems.append(f"badgeMode is {mode!r}, expected one of {MODES}")
        return problems, mode
    modes_seen.add(mode)
    room = card.width() - MARGIN - ICON - ICON_GAP - MARGIN
    allowed = allowed_modes(probe, md, lang, room)
    if mode not in allowed:
        problems.append(f"badgeMode {mode!r}, the widths ask for {sorted(allowed)} (room {room:.0f}, long row"
                        f" {row_width(probe, md, lang, False):.0f}, short row {row_width(probe, md, lang, True):.0f})")
    # the name: whole (with non-breaking hyphens), as wide as its text, inside the card; it wraps only when it is wider
    # than the whole name row (the last resort, in "below")
    names = visible_named(card, "accountName")
    if len(names) != 1:
        problems.append(f"{len(names)} visible names (objectName \"accountName\"), expected 1")
    for name in names:
        text = name.property("text")
        if text != shown_name(md.get("name")):
            problems.append(f"the name shows {text!r}, expected {shown_name(md.get('name'))!r}")
        if "…" in (text or ""):
            problems.append(f"the name {text!r} has an ellipsis")
        if name.property("truncated"):
            problems.append(f"the name {text!r} is truncated")
        natural = text_width(probe, shown_name(md.get("name")), NAME_FONT)
        if name.property("lineCount") > 1:
            if natural <= room - TOLERANCE:
                problems.append(f"the name {text!r} wraps, but its {natural:.0f} px fit in the row of {room:.0f}")
            if mode != "below":
                problems.append(f"the name {text!r} wraps in mode {mode!r}, expected only in \"below\"")
            if name.width() > room + 0.5:
                problems.append(f"the name {text!r} is {name.width():.1f} wide, the row {room:.0f}")
        elif name.property("implicitWidth") > name.width() + 0.5:
            problems.append(f"the name {text!r} is {name.width():.1f} wide, its text"
                            f" {name.property('implicitWidth'):.1f}")
    # the badges: the labels of the mode, in their order, not truncated; the icon badge has an icon
    badges = visible_named(card, "badge")
    labels = [b.property("label") for b in badges]
    expected = badge_labels(md, mode != "long", lang)
    if labels != expected:
        problems.append(f"badges {labels!r} in mode {mode!r}, expected {expected!r}")
    for badge in badges:
        for item in text_items(badge):
            if item.property("truncated"):
                problems.append(f"the badge {badge.property('label')!r} is truncated")
        if badge.property("label") == "" and not icon_sources(badge):
            problems.append("the short \"shared\" badge has no icon")
    # the rows: one name row; the badge row only in "below", with the badges
    rows = visible_named(card, "nameRow")
    if len(rows) != 1:
        problems.append(f"{len(rows)} visible name rows (objectName \"nameRow\"), expected 1")
    below = visible_named(card, "badgeRow")
    if mode == "below":
        if len(below) != 1:
            problems.append(f"{len(below)} visible badge rows (objectName \"badgeRow\") in \"below\", expected 1")
        elif badges and any(b not in visible_named(below[0], "badge") for b in badges):
            problems.append("a badge outside the badge row in \"below\"")
        if card.height() <= HEIGHT + 0.5:
            problems.append(f"height {card.height():.0f} in \"below\", expected more than {HEIGHT}")
    elif below:
        problems.append(f"a visible badge row in mode {mode!r}")
    # no visible item past the card: on the right inside its margin; at the bottom inside its border (the text below
    # the bars of the card of 84 already reaches into the bottom margin)
    for item in visible_items(card):
        if item.width() <= 0 or item.height() <= 0:
            continue
        corner = item.mapToItem(card, QPointF(item.width(), item.height()))
        what = item.property("text") or item.property("label") or item.objectName() or type(item).__name__
        if corner.x() > card.width() - MARGIN + 0.5:
            problems.append(f"{what!r} ends at x {corner.x():.1f}, past {card.width() - MARGIN:.0f}")
        if corner.y() > card.height() - BORDER + 0.5:
            problems.append(f"{what!r} ends at y {corner.y():.1f}, past {card.height() - BORDER:.0f}")
    return problems, mode


def check_grid(root, lang, width):
    """Measures the CardGrid (objectName "cardGrid") inside root, given that width; prints each card and returns how
    many fail a check (name, badges, edge, text, order, height, width, color or icon)."""
    result = {"overflow": 0}
    icons = {}  # icon sources of each kind of card
    grid = root.findChild(QQuickItem, "cardGrid")
    probe = root.findChild(QQuickItem, "probe")
    if grid is None or probe is None:
        print("  GRID CHECK: no CardGrid (objectName \"cardGrid\") or no probe in the test QML")
        return 1
    # the grid has the width it was given, and every card the width of one column
    if abs(grid.width() - width) > 0.5:
        print(f"  GRID CHECK: the grid is {grid.width():.1f} wide, expected {width}")
        result["overflow"] += 1
    cell = cell_width(width)
    cards = cards_of(grid)
    given = root.property("accounts")
    given = given.toVariant() if hasattr(given, "toVariant") else given
    # the cards in the order of the data
    wanted = [a.get("check") or a.get("name") for a in given]
    shown = [md.get("check") or md.get("name") for _, md in cards]
    if shown != wanted:
        print(f"  GRID CHECK: the grid shows {shown}, expected {wanted}")
        result["overflow"] += 1
    zeros = {}  # how many "0%" each kind of card shows
    modes = {}  # badge mode of each card
    for card, md in cards:
        problems, mode = card_problems(card, md, lang, probe)
        modes[id(card)] = mode
        if abs(card.width() - cell) > 0.5:
            problems.append(f"width {card.width():.1f}, expected {cell:.1f} (one column)")
        shown = visible_texts(card)
        problems += check_texts(md, [t for t, _ in shown], lang)
        problems += [f"shows {t!r} in {color}, expected {GRAY}" for t, color in shown
                     if t == "0%" and color != GRAY]
        zeros[md.get("kind")] = zeros.get(md.get("kind"), 0) + sum(t == "0%" for t, _ in shown)
        if md.get("rank") == 1 and not md.get("active"):
            border = QQmlProperty(card, "border.color").read()
            color = border.name() if isinstance(border, QColor) else border
            if color != FIRST_BORDER:
                problems.append(f"border {color}, expected {FIRST_BORDER} on the #1")
        icons.setdefault(md.get("kind"), set()).update(icon_sources(card))
        result["overflow"] += bool(problems)
        parts = " ".join(f"{(c.property('text') if c.property('text') is not None else c.property('label'))!r}"
                         f":{c.width():.0f}" for c in visible_named(card, "accountName") + visible_named(card, "badge"))
        print(f"  {md.get('name'):18} {str(mode):6} {card.width():.0f}x{card.height():.0f}"
              f" {'FAILS' if problems else 'ok':6} {parts}")
        for problem in problems:
            print(f"  {md.get('name'):18} CHECK: {problem}")
    # the cards of a grid row have the same height: 84, or more when one of them is "below"
    # a row: the cards whose spans overlap on the vertical (a shorter card would sit lower in its row, not at its y)
    rows = []  # [top, bottom, cards]
    for card in sorted((card for card, _ in cards), key=lambda c: c.y()):
        if rows and card.y() < rows[-1][1]:
            rows[-1][1] = max(rows[-1][1], card.y() + card.height())
            rows[-1][2].append(card)
        else:
            rows.append([card.y(), card.y() + card.height(), [card]])
    for top, _, row in rows:
        y = round(top)
        heights = sorted({round(card.height(), 1) for card in row})
        tall = any(modes.get(id(card)) == "below" for card in row)
        # the content starts at the top of a stretched card: the name rows of the row line up
        tops = sorted({round(r.mapToItem(card, QPointF(0, 0)).y(), 1) for card in row
                       for r in visible_named(card, "nameRow")})
        if len(tops) > 1:
            print(f"  GRID CHECK: the row at y {y} has name rows at {tops} from the top of their cards, expected one")
            result["overflow"] += 1
        if len(heights) != 1:
            print(f"  GRID CHECK: the row at y {y} has cards of heights {heights}, expected one height")
            result["overflow"] += 1
        elif not tall and abs(heights[0] - HEIGHT) > 0.5:
            print(f"  GRID CHECK: the row at y {y} is {heights[0]:.0f} high without a \"below\" card, expected {HEIGHT}")
            result["overflow"] += 1
    # the Codex card at 0/0 shows its "0%" (and so it was checked in gray above)
    if any(md.get("kind") == "codex" for _, md in cards) and not zeros.get("codex"):
        print("  Codex                ZERO CHECK: the Codex card shows no \"0%\"")
        result["overflow"] += 1
    # the icon comes from the kind of the card: Kiro is not drawn as Codex
    print(f"  icons: {', '.join(f'{kind}={sorted(found)}' for kind, found in sorted(icons.items()))}")
    if icons.get("kiro") and icons.get("codex") and icons["kiro"] & icons["codex"]:
        print(f"  Kiro                 ICON CHECK: same icon as Codex {sorted(icons['kiro'] & icons['codex'])}")
        result["overflow"] += 1
    return result["overflow"]


def render(app, qml_path, png_path, width, lang="en"):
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
            result["overflow"] = check_grid(view.rootObject(), lang, width)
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
    card_limits = "\n".join(f"                {name}: {value}" for name, value in limits().items())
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
{PROBE}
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
            CardGrid {{
                objectName: "cardGrid"
                Layout.fillWidth: true
                accounts: root.accounts
                lang: root.lang
                now: root.now
                running: false
{card_limits}
            }}
        }}
    }}
}}
"""


def header_problems(header, width, active):
    """Problems of the title and of the badge of the active account (active: the account, or None)."""
    problems = []
    titles = named(header, "title")
    if len(titles) != 1:
        problems.append(f"{len(titles)} titles (objectName \"title\"), expected 1")
    for title in titles:
        if title.isVisible() and title.property("truncated"):
            problems.append(f"the title {title.property('text')!r} is truncated (it must be whole or hidden)")
        if width >= 588 and not title.isVisible():
            problems.append(f"the title is hidden at {width}, where it fits")
    if active is None:
        return problems
    names = visible_named(header, "activeName")
    if len(names) != 1:
        problems.append(f"{len(names)} visible badges of the active account (objectName \"activeName\"), expected 1")
    expected = ("⚠ " if active.get("shared") is True else "✦ ") + shown_name(active["name"])
    room = width - HEADER_AROUND_BADGE
    for name in names:
        text = name.property("text")
        if text != expected:
            problems.append(f"the active badge shows {text!r}, expected {expected!r}")
        if name.property("truncated"):
            problems.append(f"the active badge {text!r} is truncated")
        if name.property("lineCount") > 1:
            # the last resort: only a name wider than the whole room of the badge wraps
            if name.property("implicitWidth") <= room - TOLERANCE:
                problems.append(f"the active badge {text!r} wraps, but its {name.property('implicitWidth'):.0f} px fit"
                                f" in {room:.0f}")
        elif name.property("implicitWidth") > name.width() + 0.5:
            problems.append(f"the active badge {text!r} is {name.width():.1f} wide, its text"
                            f" {name.property('implicitWidth'):.1f}")
        right = name.mapToItem(header, QPointF(name.width(), 0)).x()
        if right > width + 0.5:
            problems.append(f"the active badge ends at {right:.1f}, past the column of {width}")
        # the text inside its badge (the rounded rectangle around it)
        badge = name.parentItem()
        left, end = name.mapToItem(badge, QPointF(0, 0)).x(), name.mapToItem(badge, QPointF(name.width(), 0)).x()
        if left < -0.5 or end > badge.width() + 0.5:
            problems.append(f"the active name spans {left:.1f} to {end:.1f}, past its badge of {badge.width():.1f}")
    return problems


def render_header(app, qml_path, png_path, width, transparent=False, grid=False, lang="en", active_name=None,
                  switched=None):
    """Draws the header (alone, or at the top of the whole widget) in a column of that width; returns (bad texts or
    an overflow in the header, cards that fail a check), or None if the test QML does not load. The header must fit
    in the width: it is not wider and no visible item goes past its right edge; the title is whole or hidden; the
    active account shows its whole name. transparent: the image keeps the transparency around the frame. grid: the
    whole widget, whose CardGrid is measured as in render(). active_name: the active account was renamed. switched:
    the name in the message of an activated account, which must be shown whole (the message wraps, never cut)."""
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
    result = {"bad": 0, "cards": 0}
    active = next((a for a in header_data(active_name) if a.get("active")), None)

    def measure():
        try:
            if grid:
                result["cards"] = check_grid(view.rootObject(), lang, width)
            header = view.rootObject().findChild(QQuickItem, "header")
            shown = texts(header)
            problems = [f"shows {t!r}" for t in shown if any(bad in t for bad in BAD_TEXTS)]
            if header.width() > width + 0.5:
                problems.append(f"is {header.width():.1f} wide, the column is {width}")
            visible = [c for c in header.childItems() if c.isVisible()]
            right = max((c.mapToItem(header, QPointF(c.width(), 0)).x() for c in visible), default=0)
            if right > width + 0.5:
                problems.append(f"an item ends at {right:.1f}, past the column of {width}")
            problems += header_problems(header, width, active)
            if switched:
                probe = view.rootObject().findChild(QQuickItem, "probe")
                messages = [c for c in text_items(header)
                            if shown_name(switched) in c.property("text") and c.objectName() != "activeName"]
                # the name has no break point (non-breaking hyphens) and the message is at least as wide as the name:
                # the name stays on one line
                need = text_width(probe, shown_name(switched), STATUS_FONT)
                # whole or hidden: hidden only when even without the title the name has no room beside the badge of
                # the active account (the dot, the button and the spacing around); shown at 588 or more
                badges = [n.parentItem() for n in visible_named(header, "activeName")]
                room = width - (HEADER_AROUND_BADGE - 16) - sum(b.width() for b in badges)
                fits = room >= text_width(probe, shown_name(switched) + "…", STATUS_FONT) + TOLERANCE
                if len(messages) > 1 or ((width >= 588 or fits) and not messages):
                    problems.append(f"{len(messages)} visible messages with {switched!r}, expected 1"
                                    f" (room {room:.0f})")
                for message in messages:
                    if message.property("truncated"):
                        problems.append(f"the message {message.property('text')!r} is truncated")
                    if message.width() <= 0:
                        problems.append(f"the message {message.property('text')!r} has no room")
                    elif message.width() + 0.5 < need:
                        problems.append(f"the message is {message.width():.1f} wide, the name {need:.1f}: the name"
                                        f" breaks")
            result["bad"] = len(problems)
            print(f"  header {header.width():.0f}: {' | '.join(repr(t) for t in shown)}")
            for problem in problems:
                print(f"  header TEXT CHECK: {problem}")
            view.grabWindow().save(str(png_path))
        finally:
            app.quit()

    QTimer.singleShot(500, measure)
    app.exec()
    return result["bad"], result["cards"]


def header_runs(app, out, suffix, width, lang, demo):
    """Draws the header at that width: with the accounts of the file and, without demo, with the active account
    renamed to a long and to a very long name, and with the message of an account with hyphens just activated. Returns
    how many problems the header has, or None if a test QML does not load."""
    cases = [("", None, "")]
    if not demo:
        cases += [("-long", LONG_NAME, ""), ("-verylong", VERY_LONG_NAME, ""), ("-switched", None, HYPHEN_NAME)]
    bad = 0
    for tail, active_name, switched in cases:
        qml_path = out / f"header-{suffix}{tail}.qml"
        qml_path.write_text(header_qml(width, lang, demo, active_name, switched), encoding="utf-8")
        if tail:
            print(f"width {width}, header{' with active ' + active_name if active_name else ''}"
                  f"{' with the message of ' + switched if switched else ''}:")
        count = render_header(app, qml_path, out / f"header-{suffix}{tail}.png", width, active_name=active_name,
                              switched=switched or None)
        if count is None:
            return None
        bad += count[0]
    return bad


def pct_color(pct):
    """The rule of Logic.pctColor, written again with the limits of main.qml: gray without data or at 0, green under
    midPct, yellow under highPct, red at highPct or more."""
    lim = limits()
    if pct is None or pct == 0:
        return GRAY
    return RED if pct >= lim["highPct"] else YELLOW if pct >= lim["midPct"] else GREEN


def compact_expected(account, lang):
    """The two blocks of the compact form for the account (the rule of Logic.compactItems, written again), as
    [(label, text, pct, color)] in the order 5 hours, 7 days: a null account, a static one or a missing window has
    no pct ("—", gray)."""
    found = []
    for key, label in zip(("fiveHour", "sevenDay"), COMPACT_LABELS[lang]):
        window = account.get(key) if account and not account.get("static") else None
        pct = window.get("pct") if isinstance(window, dict) else None
        if isinstance(pct, bool) or not isinstance(pct, (int, float)):
            pct = None
        found.append((label, "—" if pct is None else f"{pct}%", pct, pct_color(pct)))
    return found


def compact_cases(demo):
    """Cases of the compact form, as [(name, account or None)]: the active account of the file (9% and 46%) and,
    without demo, the same account with other numbers (the colors at 80 in one window, in the other, in both; 0; the
    limits 59/60, 79/80 and 100; a null pct; a missing window; a long name), no account and Codex (static)."""
    data = json.loads(DATA.read_text(encoding="utf-8"))["accounts"]
    active = next(a for a in data if a.get("active"))
    if demo:
        return [("demo", active)]
    byname = {a["name"]: a for a in data}

    def pcts(p5, p7, **kw):
        a = copy.deepcopy(active)
        a["fiveHour"] = dict(a["fiveHour"], pct=p5)
        a["sevenDay"] = dict(a["sevenDay"], pct=p7)
        a.update(kw)
        return a

    no_week = copy.deepcopy(active)
    del no_week["sevenDay"]
    return [("9-46", copy.deepcopy(active)), ("82-51", pcts(82, 51)), ("51-88", pcts(51, 88)),
            ("85-90", pcts(85, 90)), ("0-0", pcts(0, 0)), ("59-60", pcts(59, 60)), ("79-80", pcts(79, 80)),
            ("100-100", pcts(100, 100)), ("null-46", pcts(None, 46)), ("no-7d", no_week),
            ("long-name", pcts(9, 46, name=VERY_LONG_NAME, email=f"{VERY_LONG_NAME}@example.com")),
            ("none", None), ("codex", copy.deepcopy(byname["Codex"]))]


def compact_qml(vertical, thickness, lang, cases, demo):
    """Test QML of the compact form: one panel strip per case (a horizontal panel of that height, the strips one under
    the other, or a vertical panel of that width, the strips side by side), each with a CompactView inside a RowLayout
    (horizontal) or a ColumnLayout (vertical), as the panel lays out its applets: the CompactView sets its own
    Layout.* (the check reads them back)."""
    lim = limits()
    layout = "ColumnLayout" if vertical else "RowLayout"
    strips = []
    for i, (name, account) in enumerate(cases):
        if vertical:
            size = (f"width: {thickness}\n            height: layout{i}.implicitHeight + {2 * PANEL_PAD}")
            place = f"y: {PANEL_PAD}\n                width: parent.width"
        else:
            size = (f"height: {thickness}\n            width: layout{i}.implicitWidth + {2 * PANEL_PAD}")
            place = f"x: {PANEL_PAD}\n                height: parent.height"
        strips.append(f"""
        Rectangle {{
            objectName: "panel"
            color: "{PANEL_COLOR}"
            {size}
            {layout} {{
                id: layout{i}
                {place}
                spacing: 0
                CompactView {{
                    objectName: "compact"
                    property string caseName: {json.dumps(name)}
                    property var account: ({json.dumps(account, ensure_ascii=False)})
                    readonly property string layoutSizes: JSON.stringify([Layout.minimumWidth, Layout.preferredWidth,
                        Layout.maximumWidth, Layout.minimumHeight, Layout.preferredHeight, Layout.maximumHeight,
                        Layout.fillWidth, Layout.fillHeight])
                    vertical: {json.dumps(vertical)}
                    labelColor: "{PANEL_TEXT}"
                    items: Logic.compactItems(account, {lim["highPct"]}, {lim["midPct"]}, {json.dumps(lang)})
                }}
            }}
        }}""")
    margin = 0 if demo else 8
    return f"""
import QtQuick
import QtQuick.Layouts
import "{UI}"
import "{LOGIC}" as Logic
Rectangle {{
    id: root
    color: "#1b1e20"
    width: strips.implicitWidth + {2 * margin}
    height: strips.implicitHeight + {2 * margin}
    {"Row" if vertical else "Column"} {{
        id: strips
        x: {margin}
        y: {margin}
        spacing: 8
{"".join(strips)}
    }}
}}
"""


def rect_in(item, ancestor):
    """(left, top, right, bottom) of item in the coordinates of ancestor."""
    top_left = item.mapToItem(ancestor, QPointF(0, 0))
    bottom_right = item.mapToItem(ancestor, QPointF(item.width(), item.height()))
    return top_left.x(), top_left.y(), bottom_right.x(), bottom_right.y()


def read(item, name):
    """A property of an item by its QML name (also grouped, as font.pixelSize; an enum as fontSizeMode comes as its
    number), read by a QML expression in the context of the item."""
    value, undefined = QQmlExpression(QQmlEngine.contextForObject(item), item, f"Number({name})").evaluate()
    return None if undefined else value


def compact_problems(compact, account, lang, vertical, thickness):
    """Problems of one CompactView: its texts and colors against the rule, its bars, its size in the panel and nothing
    past its edges."""
    problems = []
    expected = compact_expected(account, lang)
    blocks = visible_named(compact, "compactBlock")
    if len(blocks) != 2:
        return [f"{len(blocks)} visible blocks (objectName \"compactBlock\"), expected 2"]
    # the 5-hour block first: on the left (horizontal) or above (vertical)
    first, second = rect_in(blocks[0], compact), rect_in(blocks[1], compact)
    if vertical and second[1] < first[3] - 0.5:
        problems.append(f"the 7-day block starts at y {second[1]:.1f}, above the end of the 5-hour one {first[3]:.1f}")
    if not vertical and second[0] < first[2] - 0.5:
        problems.append(f"the 7-day block starts at x {second[0]:.1f}, before the end of the 5-hour one {first[2]:.1f}")
    for block, (label, text, pct, color) in zip(blocks, expected):
        where = f"block {label!r}"
        parts = {name: visible_named(block, name) for name in ("compactLabel", "compactValue", "compactTrack")}
        fills = named(block, "compactFill")
        wrong = [f"{len(found)} {name}" for name, found in parts.items() if len(found) != 1]
        if len(fills) != 1:
            wrong.append(f"{len(fills)} compactFill")
        if wrong:
            problems.append(f"{where}: {', '.join(wrong)}, expected one of each")
            continue
        label_item, value, track, fill = parts["compactLabel"][0], parts["compactValue"][0], parts["compactTrack"][0], fills[0]
        if label_item.property("text") != label:
            problems.append(f"{where}: the label shows {label_item.property('text')!r}, expected {label!r}")
        if value.property("text") != text:
            problems.append(f"{where}: the number shows {value.property('text')!r}, expected {text!r}")
        if value.property("color").name() != color:
            problems.append(f"{where}: the number {text!r} is {value.property('color').name()}, expected {color}")
        if track.property("color").name() != TRACK_COLOR:
            problems.append(f"{where}: the track is {track.property('color').name()}, expected {TRACK_COLOR}")
        if not vertical and (abs(track.width() - TRACK[0]) > 0.5 or abs(track.height() - TRACK[1]) > 0.5):
            problems.append(f"{where}: the track is {track.width():.1f}x{track.height():.1f}, expected"
                            f" {TRACK[0]}x{TRACK[1]}")
        if vertical and (abs(track.height() - TRACK[1]) > 0.5 or track.width() > thickness + 0.5):
            problems.append(f"{where}: the track is {track.width():.1f}x{track.height():.1f}, expected a height of"
                            f" {TRACK[1]} and at most {thickness} wide")
        # the fill: from the left of the track, as wide as the pct of it, in the color of the number
        want = track.width() * min(max(pct or 0, 0), 100) / 100
        shown = fill.width() if fill.isVisible() else 0.0
        if abs(shown - want) > 0.5:
            problems.append(f"{where}: the fill is {shown:.1f} wide, expected {want:.1f} ({pct}% of {track.width():.1f})")
        if want > 0:
            if fill.property("color").name() != color:
                problems.append(f"{where}: the fill is {fill.property('color').name()}, expected {color}")
            fill_rect, track_rect = rect_in(fill, compact), rect_in(track, compact)
            if abs(fill_rect[0] - track_rect[0]) > 0.5 or abs(fill_rect[1] - track_rect[1]) > 0.5:
                problems.append(f"{where}: the fill starts at {fill_rect[0]:.1f},{fill_rect[1]:.1f}, the track at"
                                f" {track_rect[0]:.1f},{track_rect[1]:.1f}")
        # the bar under the number; in a vertical panel, the label above the number too
        label_rect, value_rect, track_rect = rect_in(label_item, compact), rect_in(value, compact), rect_in(track, compact)
        if track_rect[1] < value_rect[3] - 0.5:
            problems.append(f"{where}: the bar starts at y {track_rect[1]:.1f}, above the end of the number"
                            f" {value_rect[3]:.1f}")
        if vertical and value_rect[1] < label_rect[3] - 0.5:
            problems.append(f"{where}: the number starts at y {value_rect[1]:.1f}, above the end of the label"
                            f" {label_rect[3]:.1f}")
        # fonts: label 10 px, number 13 px bold; in a vertical panel they shrink to fit the width, down to 8 px
        if vertical:
            for name, item in (("label", label_item), ("number", value)):
                if read(item, "fontSizeMode") != 1 or read(item, "minimumPixelSize") != COMPACT_MIN_FONT:
                    problems.append(f"{where}: the {name} has fontSizeMode {read(item, 'fontSizeMode')} and"
                                    f" minimumPixelSize {read(item, 'minimumPixelSize')}, expected 1 (HorizontalFit)"
                                    f" and {COMPACT_MIN_FONT}")
        else:
            if read(label_item, "font.pixelSize") != LABEL_FONT:
                problems.append(f"{where}: the label is {read(label_item, 'font.pixelSize')} px, expected {LABEL_FONT}")
            if (read(value, "font.pixelSize"), read(value, "font.weight")) != VALUE_FONT:
                problems.append(f"{where}: the number is {read(value, 'font.pixelSize')} px weight"
                                f" {read(value, 'font.weight')}, expected {VALUE_FONT}")
    # only the two labels and the two numbers; no account name and no null
    shown = [t for t, _ in visible_texts(compact)]
    want = [part for label, text, _, _ in expected for part in (label, text)]
    if sorted(shown) != sorted(want):
        problems.append(f"shows {shown!r}, expected only {want!r}")
    problems += [f"shows {t!r}" for t in shown if any(bad in t for bad in BAD_TEXTS)]
    if account and account.get("name"):
        problems += [f"shows the account name in {t!r}" for t in shown
                     if account["name"] in t or shown_name(account["name"]) in t]
    for item in text_items(compact):
        if item.property("truncated"):
            problems.append(f"the text {item.property('text')!r} is truncated")
        if read(item, "contentWidth") > item.width() + 0.5:
            problems.append(f"the text {item.property('text')!r} is {read(item, 'contentWidth'):.1f} wide, its item"
                            f" {item.width():.1f}")
    # nothing past the edges of the component
    width, height = compact.width(), compact.height()
    rects = [rect_in(item, compact) for item in visible_items(compact)]
    for item, (left, top, right, bottom) in zip(visible_items(compact), rects):
        if left < -0.5 or top < -0.5 or right > width + 0.5 or bottom > height + 0.5:
            problems.append(f"{item.objectName() or type(item).__name__} spans {left:.1f},{top:.1f} to"
                            f" {right:.1f},{bottom:.1f}, past the component of {width:.1f}x{height:.1f}")
    # its size in the panel: as long as its content along the panel (minimum = preferred = maximum), the whole
    # thickness of the panel across it
    sizes = json.loads(compact.property("layoutSizes"))
    along, across, index = ((height, width, 3) if vertical else (width, height, 0))
    content = (max(r[3] for r in rects) - min(r[1] for r in rects) if vertical
               else max(r[2] for r in rects) - min(r[0] for r in rects)) if rects else 0
    name = "Height" if vertical else "Width"
    minimum, preferred, maximum = sizes[index:index + 3]
    if minimum is None or preferred is None or maximum is None or not (minimum == preferred == maximum):
        problems.append(f"Layout.minimum{name} {minimum}, preferred{name} {preferred}, maximum{name} {maximum}:"
                        f" expected the same value")
    elif not content - 0.5 <= minimum <= content + 2 * COMPACT_MARGIN + 0.5:
        problems.append(f"Layout.minimum{name} is {minimum}, the content {content:.1f} (at most"
                        f" {COMPACT_MARGIN} px of margin on each side)")
    if minimum is not None and abs(along - minimum) > 0.5:
        problems.append(f"the component is {along:.1f} long in the panel, its Layout.minimum{name} {minimum}")
    fill = sizes[6] if vertical else sizes[7]
    if not fill or abs(across - thickness) > 0.5:
        problems.append(f"the component is {across:.1f} across a panel of {thickness}"
                        f" (Layout.fill{'Width' if vertical else 'Height'} {fill})")
    return problems


def render_compact(app, qml_path, png_path, lang, vertical, thickness, cases):
    """Draws and checks the compact form in every case; returns how many cases fail a check, or None if the test QML
    does not load."""
    view = QQuickView()
    view.setSource(QUrl.fromLocalFile(str(qml_path)))
    for e in view.errors():
        print("  ERROR", e.toString())
    if view.errors():
        return None
    view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
    view.show()
    result = {"bad": 0}
    accounts_of = dict(cases)

    def measure():
        try:
            compacts = named(view.rootObject(), "compact")
            if len(compacts) != len(cases):
                print(f"  COMPACT CHECK: {len(compacts)} CompactView drawn, expected {len(cases)}")
                result["bad"] += 1
            for compact in compacts:
                case = compact.property("caseName")
                problems = compact_problems(compact, accounts_of[case], lang, vertical, thickness)
                shown = " ".join(t for t, _ in visible_texts(compact))
                print(f"  {case:<10} {compact.width():5.1f}x{compact.height():<5.1f} {shown}")
                for problem in problems:
                    print(f"  {case:<10} COMPACT CHECK: {problem}")
                result["bad"] += 1 if problems else 0
            view.grabWindow().save(str(png_path))
        finally:
            app.quit()

    QTimer.singleShot(500, measure)
    app.exec()
    return result["bad"]


def compact_runs(app, out, lang, demo):
    """The compact form in horizontal panels of PANEL_HEIGHTS and vertical panels of PANEL_WIDTHS, with every case
    (compact-<lang>-h<height>.png, compact-<lang>-v<width>.png); with demo, only the active account of the file in a
    horizontal panel of 44 (panel-<lang>.png, the image of the README: docs/panel.png). Returns how many cases fail a
    check, or None if a test QML does not load."""
    cases = compact_cases(demo)
    runs = [(False, 44, f"panel-{lang}")] if demo else (
        [(False, h, f"compact-{lang}-h{h}") for h in PANEL_HEIGHTS]
        + [(True, w, f"compact-{lang}-v{w}") for w in PANEL_WIDTHS])
    bad = 0
    for vertical, thickness, name in runs:
        qml_path = out / f"{name}.qml"
        qml_path.write_text(compact_qml(vertical, thickness, lang, cases, demo), encoding="utf-8")
        print(f"compact form, {'vertical' if vertical else 'horizontal'} panel of {thickness}:")
        count = render_compact(app, qml_path, out / f"{name}.png", lang, vertical, thickness, cases)
        if count is None:
            return None
        bad += count
    return bad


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
        count = render(app, qml_path, out / f"cards-{suffix}.png", width, args.lang)
        broken = broken or count is None
        total += count or 0
        # fewer cards than columns: every card still one column wide
        if not args.demo:
            for name, data in small_sets().items():
                qml_path = out / f"cards-{suffix}-{name}.qml"
                qml_path.write_text(test_qml(width, args.lang, args.demo, data), encoding="utf-8")
                print(f"width {width}, set {name!r}:")
                count = render(app, qml_path, out / f"cards-{suffix}-{name}.png", width, args.lang)
                broken = broken or count is None
                total += count or 0
        count = header_runs(app, out, suffix, width, args.lang, args.demo)
        broken = broken or count is None
        header_bad += count or 0
        if args.demo:
            # the whole widget (the image of the README): the grid as wide as the column, its cards measured too
            qml_path = out / f"shot-{suffix}.qml"
            qml_path.write_text(shot_qml(width, args.lang), encoding="utf-8")
            print(f"width {width}, whole widget:")
            count = render_header(app, qml_path, out / f"shot-{suffix}.png", width, transparent=True, grid=True,
                                  lang=args.lang)
            broken = broken or count is None
            header_bad += count[0] if count else 0
            total += count[1] if count else 0
    # the header alone at widths between the narrow and the wide ones, where the messages wrap
    if not args.demo:
        for width in HEADER_WIDTHS:
            count = header_runs(app, out, f"{args.lang}-{width}", width, args.lang, args.demo)
            broken = broken or count is None
            header_bad += count or 0
    # the built cases must reach the short and the below rows at 216, or those rows were not checked
    if not args.demo and 216 in args.widths and not broken:
        missing = [mode for mode in MODES if mode not in modes_seen]
        if missing:
            print(f"MODE CHECK: no card drawn in badgeMode {missing}")
            total += len(missing)
    # the compact form in a panel
    compact_bad = compact_runs(app, out, args.lang, args.demo)
    print(f"images in {out}")
    drawn = ("test QML did not load" if broken else
             f"{total} card(s) past the edge or failing a text or icon check,"
             f" {header_bad} bad text(s) or overflow(s) in the header")
    compact = ("compact form: test QML did not load" if compact_bad is None else
               f"compact form: {compact_bad} case(s) failing a check")
    print(f"result: {'compiles' if ok else 'does NOT compile'}, {drawn}, {compact},"
          f" {len(runtime_errors)} runtime error(s)")
    sys.exit(0 if ok and not broken and total == 0 and header_bad == 0 and compact_bad == 0 and not runtime_errors
             else 1)


if __name__ == "__main__":
    main()
