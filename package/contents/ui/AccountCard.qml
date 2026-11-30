// =============================================================
// title:       AccountCard
// description: One card of the ccdeck widget: the usage bars, the badges and the tooltip of an
//              account; a click asks to activate it
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       delegate of CardGrid.qml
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
    // the tooltip of the card on hover (off in the popup of the panel)
    property bool showTip: true
    // click on a card that is not active and not static (Codex, Kiro)
    signal activate(var account)

    // badges of a Claude card before the position, in this order: "shared" and the login badge (under loginWarnDays
    // days: yellow, red under loginAlertDays); the badge of the #1 takes the place of the position
    readonly property var badgeKinds: {
        var a = modelData, kinds = [];
        if (a.static)
            return kinds;
        if (a.shared === true)
            kinds.push({kind: "shared", tint: "#b48cf0"});
        if (a.login && a.login.days < loginWarnDays)
            kinds.push({kind: "login", tint: a.login.days < loginAlertDays ? "#ff747b" : "#ffce68"});
        return kinds;
    }
    readonly property bool isFirst: !modelData.static && modelData.rank === 1
    readonly property bool hasPosition: !modelData.static && modelData.rank !== 1
    // the name is never cut: "long" when the name row fits with the long badges, "short" when it fits with the short
    // ones ("3d", the icon for "shared"), "below" otherwise (the badges and the position go to a row under the name)
    readonly property real nameRoom: width - 9 - 28 - 9 - 9
    readonly property string badgeMode: nameRowWidth(false) <= nameRoom ? "long"
        : nameRowWidth(true) <= nameRoom ? "short" : "below"
    readonly property var badges: badgeKinds.map(b => ({label: badgeLabel(b.kind, badgeMode !== "long"), tint: b.tint}))
    FontMetrics { id: badgeFont; font.pixelSize: 10; font.weight: Font.DemiBold }
    FontMetrics { id: rankFont; font.pixelSize: 11 }

    function badgeLabel(kind, short) {
        return Logic.badgeLabel(kind, card.modelData, short, card.lang, card.highPct);
    }

    // width of a badge: its text + 10, or 22 for the icon badge (empty label)
    function badgeWidth(label) {
        return label === "" ? 22 : Math.ceil(badgeFont.advanceWidth(label)) + 10;
    }

    // width the name row asks for with the long or the short badges: name, badges and position, 6 px between each two
    // (each rounded up to a whole pixel, as the layout does)
    function nameRowWidth(short) {
        var widths = [Math.ceil(accountName.implicitWidth)];
        badgeKinds.forEach(b => widths.push(badgeWidth(badgeLabel(b.kind, short))));
        if (isFirst)
            widths.push(badgeWidth(badgeLabel("first", short)));
        if (hasPosition)
            widths.push(Math.ceil(rankFont.advanceWidth(rankLabel(modelData.rank))));
        return widths.reduce((sum, w) => sum + w, 0) + 6 * (widths.length - 1);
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

    // a badge, never cut (badgeMode picks the labels that fit); an empty label shows the icon of "shared"
    component Pill: Rectangle {
        id: pill
        objectName: "badge"
        required property string label
        required property color tint
        implicitWidth: label === "" ? 22 : Math.ceil(pillText.implicitWidth) + 10
        implicitHeight: 16
        Layout.minimumWidth: implicitWidth
        radius: 8
        color: Qt.rgba(tint.r, tint.g, tint.b, 0.18)
        border.width: 1
        border.color: Qt.rgba(tint.r, tint.g, tint.b, 0.6)
        Text {
            id: pillText
            visible: pill.label !== ""
            anchors.centerIn: parent
            text: pill.label
            textFormat: Text.PlainText
            color: pill.tint
            font.pixelSize: 10
            font.weight: Font.DemiBold
        }
        Kirigami.Icon {
            visible: pill.label === ""
            anchors.centerIn: parent
            width: 12
            height: 12
            source: "system-users-symbolic"
            fallback: "group"
            isMask: true
            color: pill.tint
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
        // gray with no data or at 0%, then green, yellow and red by the limits
        readonly property color levelColor: Logic.pctColor(pct, card.highPct, card.midPct)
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
                color: usage.levelColor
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
    // taller with the badge row under the name, and with each extra line of a name that wraps; the cards of a grid
    // row take the height of the tallest
    Layout.preferredHeight: (badgeMode === "below" ? 84 + 16 + 5 : 84)
        + (accountName.lineCount > 1
            ? accountName.implicitHeight * (accountName.lineCount - 1) / accountName.lineCount : 0)
    Layout.fillHeight: true
    Layout.minimumWidth: 0
    radius: 10
    color: hover.hovered && !modelData.active && !modelData.static && !card.running ? "#d848535d" : "#b8343b42"
    border.width: modelData.active ? 2 : 1
    border.color: modelData.active ? "#8de4bb" : modelData.rank === 1 ? "#4fb3c8" : "#59626b"

    // from the top: on a card stretched to the height of a taller one in its grid row, the rows stay aligned
    RowLayout {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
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
                objectName: "nameRow"
                Layout.fillWidth: true
                spacing: 6
                // the name and its badges, from the left; the position stays on the right
                Row {
                    spacing: 6
                    Layout.fillWidth: !subtitle.visible
                    Layout.minimumWidth: implicitWidth
                    Text {
                        id: accountName
                        objectName: "accountName"
                        anchors.verticalCenter: parent.verticalCenter
                        text: Logic.unbreakable(card.modelData.name)
                        textFormat: Text.PlainText
                        color: "#f1f3f5"
                        font.pixelSize: 13
                        font.weight: Font.Bold
                        // never cut: the badges get short or go below the name instead; as a last resort, a name wider
                        // than the whole row wraps into more lines
                        width: Math.min(implicitWidth, card.nameRoom)
                        wrapMode: Text.Wrap
                    }
                    Repeater {
                        model: card.badgeMode === "below" ? [] : card.badges
                        delegate: Pill {
                            required property var modelData
                            anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                            label: modelData.label
                            tint: modelData.tint
                        }
                    }
                }
                Text {
                    id: subtitle
                    visible: text !== ""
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
                    visible: card.hasPosition && card.badgeMode !== "below"
                    text: card.hasPosition ? card.rankLabel(card.modelData.rank) : ""
                    color: "#aeb6be"
                    font.pixelSize: 11
                }
                Pill {
                    visible: card.isFirst && card.badgeMode !== "below"
                    // "use" only when the #1 can be suggested (not active, not out of the suggestion, under 80%)
                    label: card.badgeLabel("first", card.badgeMode !== "long")
                    tint: "#4fb3c8"
                }
            }
            // "below": the badges (short) and the position under the name
            RowLayout {
                objectName: "badgeRow"
                visible: card.badgeMode === "below"
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: card.badgeMode === "below" ? card.badges : []
                    delegate: Pill {
                        required property var modelData
                        label: modelData.label
                        tint: modelData.tint
                    }
                }
                Item {
                    Layout.fillWidth: true
                }
                Text {
                    visible: card.hasPosition
                    text: card.hasPosition ? card.rankLabel(card.modelData.rank) : ""
                    color: "#aeb6be"
                    font.pixelSize: 11
                }
                Pill {
                    visible: card.isFirst
                    label: card.badgeLabel("first", true)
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
    Controls.ToolTip.visible: card.showTip && hover.hovered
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
