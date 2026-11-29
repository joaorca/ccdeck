// =============================================================
// title:       AccountCard
// description: One card of the ccdeck widget: the usage bars, the badges and the tooltip of an
//              account; a click asks to activate it
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       delegate of the cards grid in main.qml
// =============================================================
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import "translations.js" as Tr
import "logic.js" as Logic

Rectangle {
    id: card
    // the account: one card of the ccdeck_data.py output (set by the Repeater)
    required property var modelData
    // language of the texts, the clock (milliseconds) and whether a read is running, from main.qml
    required property string lang
    required property real now
    required property bool running
    // limits of the colors and of the login badge, from the readonly properties of main.qml
    required property int highPct
    required property int midPct
    required property int loginWarnDays
    required property int loginAlertDays
    // click on a card that is not active and not static (Codex, Kiro)
    signal activate(var account)

    // login badge: yellow under loginWarnDays days, red under loginAlertDays
    function loginLabel(login) {
        return Logic.loginLabel(login, card.lang);
    }

    // position in the suggestion: "#2" / "2º"
    function rankLabel(rank) {
        return Logic.rankLabel(rank, card.lang);
    }

    // time left until a reset, by the clock (card.now): "3d 12h", "4h 15m" or "12m"
    function countdown(iso) {
        return Logic.countdown(iso, card.lang, card.now);
    }

    // short weekday of a reset in the widget language: "Wed" / "qua"
    function weekday(iso) {
        // the Portuguese short names end with a period ("qua."); without it, as in the 3-letter English ones
        return Qt.locale(Tr.localeName(card.lang)).dayName(new Date(iso).getDay(), Locale.ShortFormat).replace(/\.$/, "");
    }

    // subtitle of the Codex card (the day of the last session read) and of the Kiro card (plan and day of the read)
    function subtitle(a) {
        if (a.kind === "kiro") return Logic.kiroSubtitle(a, card.lang);
        if (a.kind !== "codex") return "";
        return a.seenAt ? Tr.tr(card.lang, "ChatGPT · session of %1", [Logic.formatDate(a.seenAt, card.lang, false)]) : "ChatGPT";
    }

    function cardTip(a) {
        return Logic.cardTip(a, card.lang, card.now);
    }

    component Pill: Rectangle {
        id: pill
        required property string label
        required property color tint
        implicitWidth: Math.ceil(pillText.implicitWidth) + 10
        implicitHeight: 16
        // shrinks with an ellipsis when the name row does not fit; the whole text is in the card tooltip
        // fillWidth with the text size as maximum: without it the layout keeps the badge at its preferred size
        Layout.fillWidth: true
        Layout.minimumWidth: Math.min(implicitWidth, 20)
        Layout.preferredWidth: implicitWidth
        Layout.maximumWidth: implicitWidth
        radius: 8
        color: Qt.rgba(tint.r, tint.g, tint.b, 0.18)
        border.width: 1
        border.color: Qt.rgba(tint.r, tint.g, tint.b, 0.6)
        Text {
            id: pillText
            anchors.centerIn: parent
            width: Math.min(Math.ceil(implicitWidth), pill.width - 8)
            elide: Text.ElideRight
            text: pill.label
            textFormat: Text.PlainText
            color: pill.tint
            font.pixelSize: 10
            font.weight: Font.DemiBold
        }
    }

    component Usage: ColumnLayout {
        id: usage
        required property string label
        required property var window
        // weekday of the reset below the bar (7-day bar of the Claude accounts)
        property bool showWeekday: false
        // text below the bar instead of the countdown (Kiro credits)
        property string note: ""
        readonly property var pct: window && window.pct !== undefined ? window.pct : null
        // how much of the window has passed (7-day bar only): usage left of the mark is below the pace
        readonly property var expected: window && window.expected !== undefined ? window.expected : null
        // no reset, or a reset already past: the window has turned over
        readonly property bool closed: Logic.closed(window, card.now)
        readonly property color levelColor: pct >= card.highPct ? "#ff747b" : pct >= card.midPct ? "#ffce68" : "#5ee0a0"
        // orange: usage more than 5 points above the mark; ccdeck_data.py decides (PACE_MARGIN). The red of 80% or
        // more stays
        readonly property bool overPace: !!window && window.overPace === true
        readonly property color barColor: overPace && pct < card.highPct ? "#ff9b54" : levelColor
        spacing: 3
        RowLayout {
            Layout.fillWidth: true
            Text {
                text: usage.label
                color: "#9aa4ae"
                font.pixelSize: 10
                font.weight: Font.DemiBold
                font.capitalization: Font.AllUppercase
                font.letterSpacing: 1
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                elide: Text.ElideRight
            }
            Text {
                text: usage.pct === null ? "—" : usage.pct + "%"
                color: usage.pct === null ? "#aeb6be" : usage.levelColor
                font.pixelSize: 15
                font.weight: Font.Bold
            }
        }
        Rectangle {
            id: track
            Layout.fillWidth: true
            implicitHeight: 5
            radius: 2.5
            color: "#3a4148"
            Rectangle {
                width: parent.width * Math.max(0, Math.min(100, usage.pct || 0)) / 100
                height: parent.height
                radius: 2.5
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: usage.pct >= card.midPct || usage.overPace ? Qt.darker(usage.barColor, 1.3) : "#4fb3c8" }
                    GradientStop { position: 1; color: usage.barColor }
                }
            }
            // marks at 25, 50 and 75% when there is no pace (5-hour bar)
            Repeater {
                model: usage.expected === null ? [0.25, 0.5, 0.75] : []
                delegate: Rectangle {
                    required property real modelData
                    x: track.width * modelData
                    width: 1
                    height: track.height
                    color: "#20262b"
                    opacity: 0.6
                }
            }
            // pace mark: where the usage would be if it were spread evenly over the week
            Rectangle {
                visible: usage.expected !== null
                x: Math.max(0, Math.min(track.width - width, track.width * (usage.expected || 0) / 100 - width / 2))
                y: -3
                width: 2
                height: track.height + 6
                radius: 1
                color: "#e8ecef"
                opacity: 0.85
            }
        }
        Text {
            Layout.fillWidth: true
            text: usage.note ? usage.note : usage.pct === null ? Tr.tr(card.lang, "No data") : usage.closed ? Tr.tr(card.lang, "No open window")
                : Tr.tr(card.lang, "in %1", [card.countdown(usage.window.resetsAt)])
                  + (usage.showWeekday ? " · " + card.weekday(usage.window.resetsAt) : "")
            color: "#aeb6be"
            font.pixelSize: 10
            elide: Text.ElideRight
        }
    }

    Layout.fillWidth: true
    Layout.preferredHeight: 84
    Layout.minimumWidth: 0
    radius: 10
    color: hover.hovered && !modelData.active && !modelData.static && !card.running ? "#d848535d" : "#b8343b42"
    border.width: modelData.active ? 2 : 1
    border.color: modelData.active ? "#8de4bb" : modelData.rank === 1 ? "#4fb3c8" : "#59626b"

    RowLayout {
        anchors.fill: parent
        anchors.margins: 9
        spacing: 9
        // generic icon of the theme, by the kind of the card: a terminal for the Claude Code accounts, code for Codex,
        // code context for Kiro; green background on the active account
        Rectangle {
            Layout.alignment: Qt.AlignTop
            implicitWidth: 28
            implicitHeight: 28
            radius: 7
            color: card.modelData.active ? "#31674d" : card.modelData.static ? "#24504a" : "#45362f"
            Kirigami.Icon {
                anchors.centerIn: parent
                width: 18
                height: 18
                source: card.modelData.kind === "kiro" ? "code-context-symbolic"
                    : card.modelData.kind === "codex" ? "format-text-code-symbolic" : "utilities-terminal-symbolic"
                fallback: "utilities-terminal-symbolic"
                // drawn in one color, so that it shows on the dark card with any icon theme
                isMask: true
                color: "#e8ecef"
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 5
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: card.modelData.name
                    textFormat: Text.PlainText
                    color: "#f1f3f5"
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    // shrinks with an ellipsis down to 60 px when the row does not fit; the
                    // whole name is in the card tooltip
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.minimumWidth: Math.min(implicitWidth, 60)
                    Layout.preferredWidth: implicitWidth
                    Layout.maximumWidth: implicitWidth
                }
                Pill {
                    visible: card.modelData.shared === true
                    label: Tr.tr(card.lang, "shared")
                    tint: "#b48cf0"
                }
                Pill {
                    visible: !!card.modelData.login && card.modelData.login.days < card.loginWarnDays
                    label: card.modelData.login ? card.loginLabel(card.modelData.login) : ""
                    tint: card.modelData.login && card.modelData.login.days < card.loginAlertDays ? "#ff747b" : "#ffce68"
                }
                Text {
                    text: card.subtitle(card.modelData)
                    textFormat: Text.PlainText
                    // yellow when the last read of the Kiro failed
                    color: card.modelData.problem ? "#ffce68" : "#aeb6be"
                    font.pixelSize: 11
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                Text {
                    visible: !card.modelData.static && card.modelData.rank !== 1
                    text: card.modelData.static ? "" : card.rankLabel(card.modelData.rank)
                    color: "#aeb6be"
                    font.pixelSize: 11
                }
                Pill {
                    visible: card.modelData.rank === 1
                    // "use" only when the #1 can be suggested (not active, not out of the suggestion, under 80%)
                    label: Logic.suggestion([card.modelData], card.highPct) ? Tr.tr(card.lang, "#%1 · use", [1]) : card.rankLabel(1)
                    tint: "#4fb3c8"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Usage { visible: card.modelData.kind !== "kiro"; Layout.fillWidth: true; Layout.preferredWidth: 1; label: Tr.tr(card.lang, "5 hours"); window: card.modelData.fiveHour }
                Usage { visible: card.modelData.kind !== "kiro"; Layout.fillWidth: true; Layout.preferredWidth: 1; label: Tr.tr(card.lang, "7 days"); window: card.modelData.sevenDay; showWeekday: !card.modelData.static }
                // Kiro: one bar with the credits of the month
                Usage {
                    visible: card.modelData.kind === "kiro"
                    Layout.fillWidth: true
                    label: Tr.tr(card.lang, "Credits")
                    window: card.modelData.kind === "kiro" ? card.modelData.credits : null
                    note: card.modelData.kind === "kiro" ? Logic.kiroBarText(card.modelData, card.lang) : ""
                }
            }
        }
    }
    Controls.ToolTip.visible: hover.hovered
    Controls.ToolTip.text: card.cardTip(card.modelData)
    HoverHandler {
        id: hover
        cursorShape: card.running ? Qt.BusyCursor : card.modelData.active || card.modelData.static ? Qt.ArrowCursor : Qt.PointingHandCursor
    }
    TapHandler {
        enabled: !card.running && !card.modelData.active && !card.modelData.static
        onTapped: card.activate(card.modelData)
    }
    Accessible.role: Accessible.Button
    Accessible.name: card.modelData.static ? card.modelData.name
        : card.modelData.active ? Tr.tr(card.lang, "%1, active account", [card.modelData.name])
        : Tr.tr(card.lang, "Activate %1", [card.modelData.name])
    Accessible.onPressAction: card.activate(card.modelData)
}
