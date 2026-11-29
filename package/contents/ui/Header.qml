// =============================================================
// title:       Header
// description: Title row of the ccdeck widget: status dot, title, badge of the active account, when
//              it was updated and the refresh button
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       at the top of main.qml
// =============================================================
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import "translations.js" as Tr
import "logic.js" as Logic

RowLayout {
    id: header
    // state of the widget, from main.qml
    required property string lang
    required property real now
    required property bool running
    required property string errorMessage
    required property var activeAccount
    // account to suggest (or null), named in the tooltip of a shared active account
    required property var suggested
    required property string switching
    required property string switched
    required property real updatedAt
    // the refresh button was clicked
    signal refreshRequested()
    spacing: 8
    // no name is ever cut: when the row does not fit, the "x s ago" gives way first, then the title hides; a message
    // with a name keeps room for the name and wraps, and hides only when even without the title there is no room for
    // the name. The row: dot, title, badge, status and button, 8 px between each two
    readonly property real fixedWidth: 9 + 8 + (badge.visible ? badge.implicitWidth + 8 : 0) + 8 + 24
    // room for the text of the badge with only the dot, the button and an empty status around it: as a last resort,
    // a name wider than that wraps into more lines
    readonly property real badgeRoom: width - (9 + 8) - (8 + 8 + 24) - 16
    readonly property bool messageFits: width >= fixedWidth + status.nameWidth
    readonly property bool titleFits: width >= fixedWidth + Math.ceil(title.implicitWidth) + 8
        + status.Layout.minimumWidth
    Rectangle {
        implicitWidth: 9
        implicitHeight: 9
        radius: 4.5
        color: header.errorMessage ? "#ff747b" : header.running ? "#ffce68" : "#5ee0a0"
    }
    Text {
        id: title
        objectName: "title"
        // whole or hidden, never cut
        visible: header.titleFits
        Layout.preferredWidth: Math.ceil(implicitWidth)
        text: Tr.tr(header.lang, "Accounts")
        color: "#aab4be"
        font.pixelSize: 13
        font.weight: Font.Bold
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 2
    }
    Rectangle {
        id: badge
        visible: header.activeAccount !== null
        // as wide as the whole name, never less (taller when the name wraps)
        implicitWidth: Math.min(Math.ceil(badgeText.implicitWidth), Math.floor(header.badgeRoom)) + 16
        implicitHeight: badgeText.lineCount > 1 ? Math.ceil(badgeText.implicitHeight) + 6 : 20
        Layout.minimumWidth: implicitWidth
        radius: 10
        border.width: 1
        // active account is a shared one: orange badge with ⚠ (do not let it reach 100%)
        readonly property bool shared: header.activeAccount !== null && header.activeAccount.shared === true
        border.color: shared ? "#ffb27a" : "#b48cf0"
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: badge.shared ? "#c2571f" : "#7b5ce0" }
            GradientStop { position: 1; color: badge.shared ? "#e0823c" : "#c560d0" }
        }
        Text {
            id: badgeText
            objectName: "activeName"
            anchors.centerIn: parent
            width: Math.min(implicitWidth, Math.floor(header.badgeRoom))
            // anywhere, so that the symbol stays with the name (the name has no break point of its own)
            wrapMode: Text.WrapAnywhere
            horizontalAlignment: Text.AlignHCenter
            text: (badge.shared ? "⚠ " : "✦ ")
                + (header.activeAccount ? Logic.unbreakable(header.activeAccount.name) : "")
            textFormat: Text.PlainText
            color: "#ffffff"
            font.pixelSize: 11
            font.weight: Font.DemiBold
        }
        Controls.ToolTip.visible: badgeHover.hovered
        Controls.ToolTip.text: shared ? Tr.tr(header.lang, "The active account is shared with other people: do not let it reach 100%")
            + (header.suggested ? ". " + Tr.tr(header.lang, "Suggestion: %1", [header.suggested.name]) : "")
            : Tr.tr(header.lang, "Active account")
        HoverHandler { id: badgeHover }
    }
    Text {
        id: status
        readonly property int seconds: Math.max(0, Math.round((header.now - header.updatedAt) / 1000))
        // a message with the name of an account (activating, activated) wraps instead of being cut, and keeps room
        // for the name; the other texts ("x s ago") give way first
        // shown with non-breaking hyphens: the message wraps around the name, never inside it
        readonly property string accountName:
            Logic.unbreakable(header.switching || (header.running ? "" : header.switched))
        readonly property real nameWidth: accountName ? Math.ceil(statusFont.advanceWidth(accountName + "…")) : 0
        text: accountName && !header.messageFits ? ""
            : header.switching ? Tr.tr(header.lang, "Activating %1…", [accountName])
            : header.running ? Tr.tr(header.lang, "Updating…")
            : header.switched ? Tr.tr(header.lang, "Account %1 activated. It takes effect with the next message.", [accountName])
            : header.updatedAt ? (seconds < 60 ? Tr.tr(header.lang, "%1 s ago", [seconds]) : Tr.tr(header.lang, "%1 min ago", [Math.floor(seconds / 60)]))
            : Tr.tr(header.lang, "Loading…")
        textFormat: Text.PlainText
        color: "#8f99a3"
        font.pixelSize: 11
        horizontalAlignment: Text.AlignRight
        elide: accountName ? Text.ElideNone : Text.ElideRight
        wrapMode: accountName ? Text.Wrap : Text.NoWrap
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: accountName && header.messageFits ? Math.min(Math.ceil(implicitWidth), nameWidth) : 0
        FontMetrics { id: statusFont; font.pixelSize: 11 }
        Controls.ToolTip.visible: statusHover.hovered && truncated
        Controls.ToolTip.text: text
        HoverHandler { id: statusHover }
    }
    Controls.ToolButton {
        icon.name: "view-refresh"
        text: Tr.tr(header.lang, "Refresh now")
        display: Controls.AbstractButton.IconOnly
        implicitWidth: 24
        implicitHeight: 24
        enabled: !header.running
        onClicked: header.refreshRequested()
        Controls.ToolTip.visible: hovered
        Controls.ToolTip.text: text
        Accessible.name: text
    }
}
