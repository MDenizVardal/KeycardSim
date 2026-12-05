"""The application palette: light, with greyed-out disabled controls."""

from PySide6.QtGui import QColor, QPalette

ENABLED = {
    QPalette.ColorRole.Window: "#f5f6f8",
    QPalette.ColorRole.WindowText: "#1f2933",
    QPalette.ColorRole.Base: "#ffffff",
    QPalette.ColorRole.AlternateBase: "#eef0f3",
    QPalette.ColorRole.Text: "#1f2933",
    QPalette.ColorRole.Button: "#e8ebef",
    QPalette.ColorRole.ButtonText: "#1f2933",
    QPalette.ColorRole.Highlight: "#2563eb",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.ToolTipBase: "#ffffff",
    QPalette.ColorRole.ToolTipText: "#1f2933",
    QPalette.ColorRole.PlaceholderText: "#7b8794",
}
DISABLED = {
    QPalette.ColorRole.Text: "#9aa5b1",
    QPalette.ColorRole.ButtonText: "#9aa5b1",
    QPalette.ColorRole.WindowText: "#9aa5b1",
    QPalette.ColorRole.Button: "#eef0f3",
}


def light_palette() -> QPalette:
    palette = QPalette()
    for role, color in ENABLED.items():
        palette.setColor(role, QColor(color))
    for role, color in DISABLED.items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(color))
    return palette
