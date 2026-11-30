// =============================================================
// title:       ccdeck
// description: Plasma 6 cards with the usage of the Claude Code accounts (from ccswap) and of Codex, refreshed every
//              minute; a click on a card makes that account the active one
// author:      João R C Almeida
// created:     2026-11-12
// type:        write (switches the account on click)
// usage:       install package/ with kpackagetool6
// =============================================================
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Plasma5Support
import org.kde.notification
import "translations.js" as Tr
import "logic.js" as Logic

PlasmoidItem {
    id: root
    // default and minimum size of the widget
    readonly property int fullWidth: 620
    readonly property int fullHeight: 520
    readonly property int minWidth: 240
    readonly property int minHeight: 400
    // width of the popup in a panel: two columns of cards (2 x 290 + 8) plus the margins (2 x 12) and room for the
    // scroll bar, which appears with many accounts and would otherwise leave room for one column only
    readonly property int popupWidth: 640
    // in a panel (horizontal or vertical): the compact form, and a click opens the cards in a popup; elsewhere (the
    // desktop, a window) the cards, as before
    readonly property bool inPanel: Plasmoid.formFactor === PlasmaCore.Types.Horizontal
        || Plasmoid.formFactor === PlasmaCore.Types.Vertical
    // the size of the cards only off a panel: in a panel the item is as long as the compact form
    width: inPanel ? undefined : fullWidth
    height: inPanel ? undefined : fullHeight
    Layout.minimumWidth: inPanel ? 0 : minWidth
    Layout.minimumHeight: inPanel ? 0 : minHeight
    preferredRepresentation: inPanel ? compactRepresentation : fullRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground

    // limits of the colors, of the 80% alert and of the login badge (passed to AccountCard and logic.js);
    // ccdeck_data.py has its own HIGH_PCT for the order of the suggestion
    readonly property int highPct: 80
    readonly property int midPct: 60
    readonly property int loginWarnDays: 7
    readonly property int loginAlertDays: 2

    // language of the texts: the widget setting ("system", "en" or "pt_BR"); "system" follows the Plasma language
    readonly property string lang: Tr.resolve(Plasmoid.configuration.language, Qt.locale().uiLanguages)
    // accounts shared with other people (e-mails or names, separated by commas), from the widget settings
    readonly property string sharedAccounts: Plasmoid.configuration.sharedAccounts
    property bool running: false
    // the settings changed during a read: read again when it ends
    property bool refreshPending: false
    property var accounts: []
    // last error of the data script, as {code, detail}; the message follows the language
    property var lastError: null
    readonly property string errorMessage: lastError ? Tr.errorText(lang, lastError.code, lastError.detail) : ""
    property real updatedAt: 0
    property real now: Date.now()
    readonly property var activeAccount: accounts.find(a => a.active) || null
    // account to suggest: the #1, only when it can be used and is not the active one
    readonly property var suggested: Logic.suggestion(accounts, highPct)
    // text of the compact form for screen readers: the name of the active account, its two windows, the suggestion and
    // the error; no tooltip on hover (empty texts: Plasma shows none)
    readonly property var compactTip: Logic.compactTip(activeAccount, suggested, errorMessage, lang)
    toolTipMainText: ""
    toolTipSubText: ""
    property string switching: ""
    // account activated by the last click, until the next read
    property string switched: ""
    readonly property string helperPath: decodeURIComponent(Qt.resolvedUrl("../code/ccdeck_data.py").toString().replace(/^file:\/\//, ""))
    // false while the widget is being created: the change handlers below also run then
    property bool started: false

    // the settings changed: read again now (the shared accounts change the order and the badges)
    onSharedAccountsChanged: settingsChanged()
    onLangChanged: settingsChanged()
    Component.onCompleted: started = true

    // text between single quotes for the shell: the script path, the shared accounts and the e-mail
    function quote(text) {
        return "'" + String(text).replace(/'/g, "'\\''") + "'";
    }

    // command of the data script, built at each read with the shared accounts of the settings
    function command() {
        return "python3 " + quote(helperPath) + " --shared " + quote(sharedAccounts);
    }

    // runs the data script, with extraArgs after the shared accounts ("" or " switch 'EMAIL'")
    function run(extraArgs) {
        running = true;
        executable.connectSource(command() + extraArgs);
    }

    function refresh() {
        if (running) return;
        switched = "";
        run("");
    }

    // settings changed: read now, or as soon as the read that is running ends; not at startup, when the first read
    // comes from the 60-second timer
    function settingsChanged() {
        if (!started) return;
        if (running) refreshPending = true;
        else refresh();
    }

    function switchAccount(account) {
        if (running || account.active || account.static) return;
        switching = account.name;
        switched = "";
        lastError = null;
        // switch by e-mail: the account number changes with "ccswap move", the e-mail does not
        run(" switch " + quote(account.email));
    }

    Plasma5Support.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []
        onNewData: function(sourceName, data) {
            disconnectSource(sourceName);
            root.running = false;
            root.switching = "";
            try {
                const payload = JSON.parse(data.stdout);
                if (payload.error) {
                    root.lastError = payload.error;
                } else if (Array.isArray(payload.accounts)) {
                    root.accounts = payload.accounts;
                    root.checkAlerts();
                    root.lastError = null;
                    root.updatedAt = Date.now();
                    root.now = root.updatedAt;
                    if (payload.switched) root.switched = payload.switched;
                } else {
                    root.lastError = { code: "invalid_response", detail: "" };
                }
            } catch (error) {
                root.lastError = { code: "unexpected", detail: Logic.lastLine(data.stderr || String(error)) };
            }
            if (root.refreshPending) {
                root.refreshPending = false;
                root.refresh();
            }
        }
    }

    // Plasma notification when the active account crosses 80% (5 hours or 7 days); once per crossing, kept only in
    // memory
    property var alerted: ({})
    Component {
        id: notificationComponent
        Notification {
            componentName: "plasma_workspace"
            eventId: "notification"
            iconName: "dialog-warning"
            onClosed: destroy()
        }
    }

    function checkAlerts() {
        const a = activeAccount;
        const decision = Logic.alertDecision(a, alerted, highPct);
        alerted = decision.alerted;
        if (!decision.crossed.length) return;
        const crossed = decision.crossed.map(c => c.key === "fiveHour" ? Tr.tr(lang, "5 hours at %1%", [c.pct])
            : Tr.tr(lang, "7 days at %1%", [c.pct]));
        // a new notification for each alert: reusing the same object may only update an old one that is still open
        const notice = notificationComponent.createObject(root, {
            title: Tr.tr(lang, "Account %1 reached %2%", [a.name, highPct]),
            text: crossed.join(" · ") + (suggested ? ". " + Tr.tr(lang, "Suggestion: switch to %1.", [suggested.name]) : ".")
        });
        if (notice) notice.sendEvent();
    }

    // clock of the "updated ... ago" and of the countdowns
    Timer {
        interval: 10000
        running: true
        repeat: true
        onTriggered: root.now = Date.now()
    }

    Timer {
        interval: 60000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    // the compact form in a panel: a click opens or closes the popup with the cards; the state is kept on press, as in
    // the DefaultCompactRepresentation of Plasma, so that the click that closes the popup does not open it again
    compactRepresentation: MouseArea {
        property bool wasExpanded: false
        implicitWidth: compact.implicitWidth
        implicitHeight: compact.implicitHeight
        Layout.minimumWidth: compact.Layout.minimumWidth
        Layout.preferredWidth: compact.Layout.preferredWidth
        Layout.maximumWidth: compact.Layout.maximumWidth
        Layout.minimumHeight: compact.Layout.minimumHeight
        Layout.preferredHeight: compact.Layout.preferredHeight
        Layout.maximumHeight: compact.Layout.maximumHeight
        Layout.fillWidth: compact.Layout.fillWidth
        Layout.fillHeight: compact.Layout.fillHeight
        hoverEnabled: true
        Accessible.role: Accessible.Button
        Accessible.name: root.compactTip.main
        Accessible.description: root.compactTip.sub
        onPressed: wasExpanded = root.expanded
        onClicked: root.expanded = !wasExpanded

        CompactView {
            id: compact
            anchors.fill: parent
            items: Logic.compactItems(root.activeAccount, root.highPct, root.midPct, root.lang)
            vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
        }
    }

    fullRepresentation: Rectangle {
        implicitWidth: root.inPanel ? root.popupWidth : root.fullWidth
        implicitHeight: root.fullHeight
        // in a panel, also the minimum: Plasma keeps the size of the popup from its first opening (popupWidth in the
        // applet config) and would keep a narrower one
        Layout.minimumWidth: root.inPanel ? root.popupWidth : root.minWidth
        Layout.minimumHeight: root.minHeight
        color: "#ed20262b"
        radius: 18
        border.color: "#526068"
        border.width: 1

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8

            // title: status dot, name, badge of the active account, when it was updated and the refresh button
            Header {
                Layout.fillWidth: true
                lang: root.lang
                now: root.now
                running: root.running
                errorMessage: root.errorMessage
                activeAccount: root.activeAccount
                suggested: root.suggested
                switching: root.switching
                switched: root.switched
                updatedAt: root.updatedAt
                onRefreshRequested: root.refresh()
            }

            Text {
                visible: root.errorMessage.length > 0
                text: root.errorMessage
                textFormat: Text.PlainText
                color: "#ff8080"
                wrapMode: Text.Wrap
                font.pixelSize: 12
                Layout.fillWidth: true
            }

            Controls.ScrollView {
                id: scroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: availableWidth
                Controls.ScrollBar.horizontal.policy: Controls.ScrollBar.AlwaysOff

                // the cards: the Claude Code accounts, then Codex and Kiro, in the order of the data
                CardGrid {
                    width: scroll.availableWidth
                    accounts: root.accounts
                    lang: root.lang
                    now: root.now
                    running: root.running
                    highPct: root.highPct
                    midPct: root.midPct
                    loginWarnDays: root.loginWarnDays
                    loginAlertDays: root.loginAlertDays
                    showTips: !root.inPanel
                    onActivate: account => root.switchAccount(account)
                }
            }
        }
    }
}
