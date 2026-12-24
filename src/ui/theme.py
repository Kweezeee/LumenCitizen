"""Dark sci-fi theme stylesheet inspired by Star Citizen cockpit MFDs."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0B0F17;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
}

QFrame#Card, QGroupBox {
    background-color: #131926;
    border: 1px solid #223047;
    border-radius: 10px;
}

QGroupBox {
    margin-top: 14px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #7DD3FC;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
}

QLabel#Title {
    font-size: 17px;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: 0.4px;
}

QLabel#Subtitle {
    font-size: 11px;
    color: #94A3B8;
}

QLabel#SectionHeader {
    font-size: 12px;
    font-weight: 700;
    color: #7DD3FC;
    text-transform: uppercase;
    letter-spacing: 0.8px;
}

QPushButton {
    background-color: #1C273A;
    border: 1px solid #2E3F5C;
    border-radius: 6px;
    padding: 6px 12px;
    color: #E2E8F0;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #25344E;
    border-color: #38BDF8;
}

QPushButton:pressed {
    background-color: #162032;
}

QPushButton:disabled {
    color: #64748B;
    background-color: #111827;
    border-color: #1E293B;
}

QPushButton#PrimaryButton {
    background-color: #0284C7;
    border: 1px solid #38BDF8;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover {
    background-color: #0EA5E9;
}

QPushButton#DangerButton {
    background-color: #3B1822;
    border: 1px solid #7F1D1D;
    color: #FCA5A5;
}

QPushButton#DangerButton:hover {
    background-color: #5C1F2F;
    border-color: #EF4444;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0F1521;
    border: 1px solid #2A3950;
    border-radius: 6px;
    padding: 5px 8px;
    color: #F1F5F9;
    selection-background-color: #0284C7;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #38BDF8;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #131926;
    border: 1px solid #38BDF8;
    color: #F1F5F9;
    selection-background-color: #0284C7;
}

QTabWidget::pane {
    border: 1px solid #223047;
    border-radius: 10px;
    background-color: #131926;
    top: -1px;
}

QTabBar::tab {
    background-color: #0F1521;
    border: 1px solid #223047;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 16px;
    color: #94A3B8;
    font-weight: 600;
    margin-right: 4px;
}

QTabBar::tab:selected {
    background-color: #131926;
    color: #38BDF8;
    border-color: #223047;
}

QTabBar::tab:hover {
    color: #E2E8F0;
}

QTableWidget, QListWidget {
    background-color: #0F1521;
    alternate-background-color: #131C2D;
    border: 1px solid #223047;
    border-radius: 8px;
    gridline-color: #1E2A3D;
    selection-background-color: #1E3A5F;
    selection-color: #FFFFFF;
}

QHeaderView::section {
    background-color: #161E2E;
    color: #7DD3FC;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    padding: 7px 8px;
    border: none;
    border-bottom: 1px solid #223047;
}

QScrollBar:vertical {
    background: #0B0F17;
    width: 10px;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: #2A3950;
    border-radius: 5px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #38BDF8;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #223047;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: #38BDF8;
    border: 1px solid #E0F2FE;
}

QCheckBox {
    spacing: 7px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3A4E6C;
    background-color: #0F1521;
}

QCheckBox::indicator:checked {
    background-color: #0284C7;
    border-color: #38BDF8;
}

QStatusBar {
    background-color: #0D121C;
    border-top: 1px solid #1E293B;
    color: #94A3B8;
    font-size: 11px;
}
"""
