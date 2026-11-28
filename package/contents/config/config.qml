// =============================================================
// title:       config
// description: Pages of the ccdeck settings dialog
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       loaded by Plasma
// =============================================================
import QtQuick
import org.kde.plasma.plasmoid
import org.kde.plasma.configuration
import "../ui/translations.js" as Tr

ConfigModel {
    ConfigCategory {
        name: Tr.tr(Tr.resolve(Plasmoid.configuration.language, Qt.locale().uiLanguages), "General")
        icon: "configure"
        source: "configGeneral.qml"
    }
}
