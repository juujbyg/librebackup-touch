import QtQuick 2.15
import Lomiri.Components 1.3

ListItem {
    id: entry
    property string iconName
    property string title
    property string subtitle

    height: layout.height + (divider.visible ? divider.height : 0)

    ListItemLayout {
        id: layout
        title.text: entry.title
        title.textFormat: Text.PlainText
        subtitle.text: entry.subtitle
        subtitle.textFormat: Text.PlainText
        subtitle.maximumLineCount: 2
        subtitle.wrapMode: Text.WordWrap

        Icon {
            name: entry.iconName
            width: units.gu(3.5)
            height: width
            SlotsLayout.position: SlotsLayout.Leading
        }
        ProgressionSlot {}
    }
}
