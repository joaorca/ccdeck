// =============================================================
// title:       CompactView
// description: Compact form of the ccdeck widget in a panel: 5H and 7D of the active account, each number with a thin
//              bar of its window under it
// author:      João R C Almeida
// created:     2026-11-29
// type:        read
// usage:       in the compactRepresentation of main.qml, with items = Logic.compactItems(...)
// =============================================================
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: view
    // the two blocks, from Logic.compactItems: [{key, label, text, pct, color}]
    property var items: []
    // a vertical panel: the blocks one under the other, the label above the number
    property bool vertical: false
    property color labelColor: Kirigami.Theme.textColor
    property color trackColor: "#3a4148"

    // space before and after the content along the panel, and on each side across a vertical panel
    readonly property int margin: 4
    readonly property int side: 2
    // the bar under each number and the space above it; the space between the label and the number
    readonly property int trackWidth: 34
    readonly property int trackHeight: 4
    readonly property int barGap: 2
    readonly property int labelGap: 6
    // the length of the widget along the panel: as long as its content
    readonly property real length: (vertical ? blocks.implicitHeight : blocks.implicitWidth) + 2 * margin

    implicitWidth: vertical ? trackWidth + 2 * side : length
    implicitHeight: vertical ? length : blocks.implicitHeight
    Layout.minimumWidth: vertical ? 0 : length
    Layout.preferredWidth: vertical ? -1 : length
    Layout.maximumWidth: vertical ? Number.POSITIVE_INFINITY : length
    Layout.minimumHeight: vertical ? length : 0
    Layout.preferredHeight: vertical ? length : -1
    Layout.maximumHeight: vertical ? length : Number.POSITIVE_INFINITY
    Layout.fillWidth: vertical
    Layout.fillHeight: !vertical

    Grid {
        id: blocks
        columns: view.vertical ? 1 : 2
        spacing: view.vertical ? 6 : 10
        x: view.vertical ? view.side : view.margin
        y: view.vertical ? view.margin : (view.height - height) / 2

        Repeater {
            model: view.items || []

            Item {
                id: block
                objectName: "compactBlock"
                required property var modelData
                readonly property real pct: typeof modelData.pct === "number" ? Math.min(Math.max(modelData.pct, 0), 100) : 0

                width: view.vertical ? view.width - 2 * view.side
                    : label.implicitWidth + view.labelGap + Math.max(value.implicitWidth, view.trackWidth)
                height: view.vertical ? label.height + value.height + view.barGap + track.height
                    : Math.max(label.height, value.height + view.barGap + track.height)

                Text {
                    id: label
                    objectName: "compactLabel"
                    text: block.modelData.label
                    textFormat: Text.PlainText
                    color: view.labelColor
                    opacity: 0.7
                    font.pixelSize: 10
                    width: view.vertical ? block.width : implicitWidth
                    horizontalAlignment: view.vertical ? Text.AlignHCenter : Text.AlignLeft
                    fontSizeMode: view.vertical ? Text.HorizontalFit : Text.FixedSize
                    minimumPixelSize: 8
                    y: view.vertical ? 0 : (block.height - height) / 2
                }

                Text {
                    id: value
                    objectName: "compactValue"
                    text: block.modelData.text
                    textFormat: Text.PlainText
                    color: block.modelData.color
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    width: view.vertical ? block.width : implicitWidth
                    horizontalAlignment: view.vertical ? Text.AlignHCenter : Text.AlignLeft
                    fontSizeMode: view.vertical ? Text.HorizontalFit : Text.FixedSize
                    minimumPixelSize: 8
                    x: view.vertical ? 0 : label.implicitWidth + view.labelGap
                    y: view.vertical ? label.height : (block.height - height - view.barGap - track.height) / 2
                }

                // the bar of the window: the track and its fill from the left, in the color of the number
                Rectangle {
                    id: track
                    objectName: "compactTrack"
                    width: view.vertical ? Math.min(view.trackWidth, block.width) : view.trackWidth
                    height: view.trackHeight
                    radius: 2
                    color: view.trackColor
                    x: view.vertical ? (block.width - width) / 2 : value.x
                    y: value.y + value.height + view.barGap

                    Rectangle {
                        objectName: "compactFill"
                        width: track.width * block.pct / 100
                        height: track.height
                        radius: 2
                        color: block.modelData.color
                    }
                }
            }
        }
    }
}
