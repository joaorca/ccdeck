// =============================================================
// title:       configGeneral
// description: General page of the ccdeck settings: language and shared accounts
// author:      João R C Almeida
// created:     2026-11-28
// type:        write (widget settings, through the Plasma settings dialog)
// usage:       loaded by Plasma (contents/config/config.qml)
// =============================================================
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.plasmoid
import "translations.js" as Tr

KCM.SimpleKCM {
    id: page

    // filled and read back by the Plasma settings dialog (contents/config/main.xml); the Default ones come with them
    property string cfg_language
    property string cfg_languageDefault
    property alias cfg_sharedAccounts: sharedField.text
    property string cfg_sharedAccountsDefault

    // texts in the language the widget uses now (the saved setting)
    readonly property string lang: Tr.resolve(Plasmoid.configuration.language, Qt.locale().uiLanguages)

    Kirigami.FormLayout {
        QQC2.ComboBox {
            id: languageBox
            Kirigami.FormData.label: Tr.tr(page.lang, "Language:")
            textRole: "text"
            valueRole: "value"
            // wide enough for the longest option (the desktop style does not grow the box with the text)
            implicitContentWidthPolicy: QQC2.ComboBox.WidestText
            model: [
                { text: Tr.tr(page.lang, "System default"), value: "system" },
                { text: "English", value: "en" },
                { text: "Português (Brasil)", value: "pt_BR" }
            ]
            onActivated: page.cfg_language = currentValue
            // a new model (the texts changed language) puts the index back at 0: point it at the setting again
            onModelChanged: currentIndex = indexOfValue(page.cfg_language)
            Component.onCompleted: currentIndex = indexOfValue(page.cfg_language)
        }

        QQC2.TextField {
            id: sharedField
            Kirigami.FormData.label: Tr.tr(page.lang, "Shared accounts:")
            placeholderText: Tr.tr(page.lang, "e-mails or names, separated by commas")
        }

        QQC2.Label {
            Layout.fillWidth: true
            text: Tr.tr(page.lang, "Accounts you share with other people: they always come last in the suggestion and get the \"shared\" badge.")
            wrapMode: Text.Wrap
            font: Kirigami.Theme.smallFont
        }
    }
}
