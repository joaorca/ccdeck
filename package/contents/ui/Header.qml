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
    Rectangle {
        implicitWidth: 9
        implicitHeight: 9
        radius: 4.5
        color: header.errorMessage ? "#ff747b" : header.running ? "#ffce68" : "#5ee0a0"
    }
    Text {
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
        implicitWidth: badgeText.implicitWidth + 16
        implicitHeight: 20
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
            anchors.centerIn: parent
            text: (badge.shared ? "⚠ " : "✦ ") + (header.activeAccount ? header.activeAccount.name : "")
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
        readonly property int seconds: Math.max(0, Math.round((header.now - header.updatedAt) / 1000))
        text: header.switching ? Tr.tr(header.lang, "Activating %1…", [header.switching])
            : header.running ? Tr.tr(header.lang, "Updating…")
            : header.switched ? Tr.tr(header.lang, "Account %1 activated. It takes effect with the next message.", [header.switched])
            : header.updatedAt ? (seconds < 60 ? Tr.tr(header.lang, "%1 s ago", [seconds]) : Tr.tr(header.lang, "%1 min ago", [Math.floor(seconds / 60)]))
            : Tr.tr(header.lang, "Loading…")
        textFormat: Text.PlainText
        color: "#8f99a3"
        font.pixelSize: 11
        horizontalAlignment: Text.AlignRight
        elide: Text.ElideRight
        Layout.fillWidth: true
        Layout.minimumWidth: 0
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
