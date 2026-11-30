// =============================================================
// title:       CardGrid
// description: Cards of the ccdeck widget in one grid: columns of cards of at least 290 px, all of the same width
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       inside the ScrollView of main.qml (width: scroll.availableWidth)
// =============================================================
import QtQuick
import QtQuick.Layouts

GridLayout {
    id: grid
    // the cards of the ccdeck_data.py output, in its order
    required property var accounts
    // language of the texts, the clock (milliseconds) and whether a read is running, from main.qml
    required property string lang
    required property real now
    required property bool running
    // limits of the colors and of the login badge, from the readonly properties of main.qml
    required property int highPct
    required property int midPct
    required property int loginWarnDays
    required property int loginAlertDays
    // the tooltips of the cards (off in the popup of the panel)
    property bool showTips: true
    // a card asked to activate the account
    signal activate(var account)

    // cards of at least 290 px: the number of columns follows the width of the widget; every card is one column wide,
    // also when there are fewer cards than columns
    readonly property int cardMinWidth: 290
    readonly property int gap: 8
    readonly property real cellWidth: Math.max(0, (width - (columns - 1) * gap) / columns)
    columns: Math.max(1, Math.floor((width + gap) / (cardMinWidth + gap)))
    columnSpacing: gap
    rowSpacing: gap
    // the cards have a maximum width (cellWidth), which would also cap the grid inside a parent layout; the width
    // comes from the parent
    Layout.maximumWidth: Number.POSITIVE_INFINITY

    Repeater {
        model: grid.accounts
        delegate: AccountCard {
            lang: grid.lang
            now: grid.now
            running: grid.running
            highPct: grid.highPct
            midPct: grid.midPct
            loginWarnDays: grid.loginWarnDays
            loginAlertDays: grid.loginAlertDays
            showTip: grid.showTips
            Layout.preferredWidth: grid.cellWidth
            Layout.maximumWidth: grid.cellWidth
            onActivate: account => grid.activate(account)
        }
    }
}
