"""Main PySide6 window for LumenCitizen."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCloseEvent, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..bindings import TEMPLATE_FACTORIES, evaluate_binding, new_binding_id
from ..controller import AppController
from ..models import (
    AppSettings,
    DeviceInfo,
    HomeAssistantConfig,
    HomeAssistantMapping,
    LedBinding,
    LedMode,
    LedState,
    Profile,
    default_home_assistant_mappings,
)
from ..storage import (
    build_default_dual_evo_profile,
    delete_profile,
    export_profile,
    import_profile,
    list_profiles,
    load_profile,
    save_profile,
    save_settings,
)
from ..telemetry_signals import (
    MASTER_MODES,
    SIGNAL_BY_ID,
    SIGNAL_CATALOG,
    SignalType,
    format_signal_value,
)
from ..vkb_catalog import quantize_color_for_hardware
from .dialogs import (
    MODE_LABELS,
    AddCustomLedDialog,
    AddVirtualDeviceDialog,
    BindingEditorDialog,
    HomeAssistantMappingDialog,
    SettingsDialog,
    format_ha_match_display,
)

logger = logging.getLogger(__name__)


def resource_path(relative: str) -> Path:
    """Resolve bundled asset paths cleanly in both dev and frozen PyInstaller .exe modes."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent.parent))
    return base / relative


def load_app_icon() -> QIcon:
    """Load the official LumenCitizen icon with a painted fallback if assets are missing."""
    for rel in ("assets/LumenCitizen.ico", "assets/LumenCitizen-icon.png"):
        path = resource_path(rel)
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#0F172A"))
    p.setPen(QColor("#38BDF8"))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setBrush(QColor("#00E65A"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(20, 20, 24, 24)
    p.end()
    return QIcon(pix)


class LedDotWidget(QWidget):
    """Animated circular LED indicator dot showing color & blink state."""

    def __init__(self, size: int = 16, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self._color = QColor("#1E293B")
        self._lit = False
        self.setFixedSize(size + 6, size + 6)

    def set_appearance(self, hex_color: str, lit: bool) -> None:
        self._color = QColor(hex_color) if lit else QColor("#1E293B")
        self._lit = lit
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() // 2
        cy = self.height() // 2
        r = self._size // 2
        if self._lit:
            glow = QColor(self._color)
            glow.setAlpha(75)
            p.setBrush(glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(cx - r - 3, cy - r - 3, (r + 3) * 2, (r + 3) * 2)
        p.setBrush(self._color)
        p.setPen(QColor("#475569") if not self._lit else QColor("#E2E8F0"))
        p.drawEllipse(cx - r, cy - r, r * 2, r * 2)
        p.end()


class MainWindow(QMainWindow):
    """Main desktop application window."""

    # Thread-safe signals for marshaling background updates onto the Qt GUI thread
    _sig_snapshot = Signal(dict)
    _sig_led_states = Signal(dict)
    _sig_status = Signal(str, str)
    _sig_error = Signal(str)
    _sig_devices = Signal(list)
    _sig_ha_status = Signal(str, str)
    _sig_ha_entities = Signal(list, list)
    _sig_ha_action = Signal(str, str)

    def __init__(self, settings: AppSettings, profile: Profile) -> None:
        super().__init__()
        self.setWindowTitle("LumenCitizen")
        self.setWindowIcon(load_app_icon())
        self.resize(1320, 860)
        self.setMinimumSize(1040, 700)

        self.settings = settings
        self.profile = profile
        self._quitting = False
        self._shutdown_done = False
        self._selected_device_filter: str = ""  # "" = All Devices
        self._blink_phase = 0
        self._device_led_dots: dict[tuple[str, int], tuple[LedDotWidget, Any]] = {}
        self._sim_widgets: dict[str, QWidget] = {}
        self._live_value_items: dict[str, QTableWidgetItem] = {}

        # Wire controller with Qt signal emitters
        self.controller = AppController(
            settings=settings,
            profile=profile,
            on_snapshot=lambda s: self._sig_snapshot.emit(s),
            on_led_states=lambda ls: self._sig_led_states.emit(ls),
            on_status=lambda st, msg: self._sig_status.emit(st, msg),
            on_error=lambda err: self._sig_error.emit(err),
            on_devices_changed=lambda devs: self._sig_devices.emit(devs),
            on_ha_status=lambda st, msg: self._sig_ha_status.emit(st, msg),
            on_ha_entities=lambda lights, scenes: self._sig_ha_entities.emit(lights, scenes),
            on_ha_action=lambda summary, svc: self._sig_ha_action.emit(summary, svc),
        )

        self._sig_snapshot.connect(self._on_snapshot_ui)
        self._sig_led_states.connect(self._on_led_states_ui)
        self._sig_status.connect(self._on_status_ui)
        self._sig_error.connect(self._on_error_ui)
        self._sig_devices.connect(self._on_devices_ui)
        self._sig_ha_status.connect(self._on_ha_status_ui)
        self._sig_ha_entities.connect(self._on_ha_entities_ui)
        self._sig_ha_action.connect(self._on_ha_action_ui)

        self._build_ui()
        self._build_tray()

        # Blink animation timer (updates indicator dots visually without sending USB traffic)
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._tick_blink_preview)
        self._anim_timer.start(180)

        self.controller.start()
        self._refresh_profile_combo()
        self._refresh_bindings_table()

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._perform_shutdown)

    # ------------------------------------------------------------------ UI setup

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(14, 12, 14, 10)
        outer.setSpacing(10)

        # --- Top Header Bar ---
        top_card = QFrame()
        top_card.setObjectName("Card")
        top_layout = QHBoxLayout(top_card)
        top_layout.setContentsMargins(14, 10, 14, 10)
        top_layout.setSpacing(12)

        brand_icon_path = resource_path("assets/LumenCitizen-icon.png")
        if brand_icon_path.exists():
            icon_lbl = QLabel()
            pix = QPixmap(str(brand_icon_path)).scaled(
                38,
                38,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon_lbl.setPixmap(pix)
            icon_lbl.setFixedSize(40, 40)
            top_layout.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_lbl = QLabel("LumenCitizen")
        title_lbl.setObjectName("Title")
        self.vehicle_lbl = QLabel("VKB LEDs & Home Assistant for Star Citizen")
        self.vehicle_lbl.setObjectName("Subtitle")
        title_col.addWidget(title_lbl)
        title_col.addWidget(self.vehicle_lbl)
        top_layout.addLayout(title_col)

        top_layout.addStretch()

        # Status pills
        self.sc_status_pill = QLabel("● Telemetry: Starting")
        self.sc_status_pill.setStyleSheet(self._pill_style("#334155", "#E2E8F0"))
        self.hw_status_pill = QLabel("● VKB: Scanning")
        self.hw_status_pill.setStyleSheet(self._pill_style("#334155", "#E2E8F0"))
        self.ha_status_pill = QLabel("● HA: Starting")
        self.ha_status_pill.setStyleSheet(self._pill_style("#334155", "#E2E8F0"))
        top_layout.addWidget(self.sc_status_pill)
        top_layout.addWidget(self.hw_status_pill)
        top_layout.addWidget(self.ha_status_pill)

        # Profile selector
        top_layout.addSpacing(8)
        top_layout.addWidget(QLabel("Profile:"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(170)
        self.profile_combo.currentIndexChanged.connect(self._on_profile_selected)
        top_layout.addWidget(self.profile_combo)

        profile_menu_btn = QPushButton("Manage ▾")
        p_menu = QMenu(profile_menu_btn)
        p_menu.addAction("New Profile…", self._new_profile)
        p_menu.addAction("Duplicate Profile…", self._duplicate_profile)
        p_menu.addSeparator()
        p_menu.addAction("Import Profile JSON…", self._import_profile)
        p_menu.addAction("Export Profile JSON…", self._export_profile)
        p_menu.addSeparator()
        p_menu.addAction("Reset to Default Dual EVO", self._reset_default_profile)
        p_menu.addAction("Delete Current Profile", self._delete_profile)
        profile_menu_btn.setMenu(p_menu)
        top_layout.addWidget(profile_menu_btn)

        settings_btn = QPushButton("⚙ Settings")
        settings_btn.clicked.connect(self._open_settings)
        top_layout.addWidget(settings_btn)

        outer.addWidget(top_card)

        # --- Main Splitter ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        # Left Sidebar: VKB Devices & Live LEDs
        sidebar = QFrame()
        sidebar.setObjectName("Card")
        sidebar.setMinimumWidth(290)
        sidebar.setMaximumWidth(370)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 12, 12, 12)
        side_layout.setSpacing(8)

        side_hdr = QHBoxLayout()
        hdr_lbl = QLabel("VKB Devices & LEDs")
        hdr_lbl.setObjectName("SectionHeader")
        side_hdr.addWidget(hdr_lbl)
        side_hdr.addStretch()
        rescan_btn = QPushButton("Rescan")
        rescan_btn.clicked.connect(self.controller.rescan_devices)
        side_hdr.addWidget(rescan_btn)
        side_layout.addLayout(side_hdr)

        # Device filter toggle button
        self.all_devices_btn = QPushButton("Show All Devices' Bindings")
        self.all_devices_btn.setCheckable(True)
        self.all_devices_btn.setChecked(True)
        self.all_devices_btn.clicked.connect(lambda: self._select_device_filter(""))
        side_layout.addWidget(self.all_devices_btn)

        self.devices_scroll = QScrollArea()
        self.devices_scroll.setWidgetResizable(True)
        self.devices_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.devices_container = QWidget()
        self.devices_vbox = QVBoxLayout(self.devices_container)
        self.devices_vbox.setContentsMargins(0, 0, 2, 0)
        self.devices_vbox.setSpacing(8)
        self.devices_vbox.addStretch()
        self.devices_scroll.setWidget(self.devices_container)
        side_layout.addWidget(self.devices_scroll, 1)

        add_dev_row = QHBoxLayout()
        add_virtual_btn = QPushButton("+ Virtual Device")
        add_virtual_btn.clicked.connect(self._add_virtual_device)
        add_led_btn = QPushButton("+ Custom LED")
        add_led_btn.clicked.connect(self._add_custom_led)
        add_dev_row.addWidget(add_virtual_btn)
        add_dev_row.addWidget(add_led_btn)
        side_layout.addLayout(add_dev_row)

        splitter.addWidget(sidebar)

        # Right Area: Tabs (Bindings Menu + Telemetry & Simulator + Home Assistant)
        tabs = QTabWidget()
        tabs.addTab(self._build_bindings_tab(), "LED Bindings Menu")
        tabs.addTab(self._build_telemetry_tab(), "Telemetry & Simulator")
        tabs.addTab(self._build_ha_tab(), "Home Assistant")
        splitter.addWidget(tabs)
        splitter.setSizes([320, 880])

        outer.addWidget(splitter, 1)

        self.statusBar().showMessage(self.controller.backend_note)

    def _build_bindings_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.filter_lbl = QLabel("Showing: All Devices")
        self.filter_lbl.setObjectName("Subtitle")
        toolbar.addWidget(self.filter_lbl)
        toolbar.addStretch()

        add_btn = QPushButton("+ Add Binding")
        add_btn.setObjectName("PrimaryButton")
        add_btn.clicked.connect(self._add_binding)
        toolbar.addWidget(add_btn)

        template_btn = QPushButton("Quick Templates ▾")
        t_menu = QMenu(template_btn)
        for label, factory in TEMPLATE_FACTORIES.items():
            t_menu.addAction(label, lambda f=factory: self._add_template_binding(f))
        template_btn.setMenu(t_menu)
        toolbar.addWidget(template_btn)

        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(self._edit_selected_binding)
        toolbar.addWidget(edit_btn)

        dup_btn = QPushButton("Duplicate")
        dup_btn.clicked.connect(self._duplicate_selected_binding)
        toolbar.addWidget(dup_btn)

        del_btn = QPushButton("Delete")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._delete_selected_binding)
        toolbar.addWidget(del_btn)

        layout.addLayout(toolbar)

        self.bindings_table = QTableWidget(0, 7)
        self.bindings_table.setAlternatingRowColors(True)
        self.bindings_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.bindings_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.bindings_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.bindings_table.setHorizontalHeaderLabels(
            ["On", "Binding Name", "Device & LED", "Telemetry Signal", "Live Value", "LED Output", "Priority"]
        )
        hdr = self.bindings_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.bindings_table.verticalHeader().setDefaultSectionSize(38)
        self.bindings_table.setMinimumHeight(300)
        self.bindings_table.doubleClicked.connect(self._edit_selected_binding)
        layout.addWidget(self.bindings_table, 1)

        hint = QLabel(
            "Tip: Double-click any binding to edit its colors, blinking mode, or state rules. "
            "Use 'Identify / Flash' on the left to find which physical LED is which."
        )
        hint.setObjectName("Subtitle")
        layout.addWidget(hint)
        return tab

    def _build_telemetry_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        sim_box = QGroupBox("Interactive Telemetry Simulator (test LEDs without Star Citizen)")
        sim_layout = QVBoxLayout(sim_box)

        top_note = QHBoxLayout()
        note = QLabel(
            "LumenCitizen auto-connects to Star Citizen when the game is running. "
            "Use the controls below anytime to preview LEDs in Simulator mode."
        )
        note.setObjectName("Subtitle")
        note.setWordWrap(True)
        top_note.addWidget(note, 1)
        self.sim_mode_btn = QPushButton(
            "Switch to Live Auto-Connect" if self.settings.simulate_telemetry else "Auto-Connect Live (Active)"
        )
        self.sim_mode_btn.clicked.connect(self._toggle_telemetry_mode)
        top_note.addWidget(self.sim_mode_btn)
        sim_layout.addLayout(top_note)

        grid = QGridLayout()
        grid.setSpacing(10)

        # Animated Landing Gear & VTOL buttons
        gear_btn = QPushButton("Toggle Landing Gear (Up ↔ Down)")
        gear_btn.setObjectName("PrimaryButton")
        gear_btn.clicked.connect(lambda: self._sim_toggle_deploy("flight.gear"))
        grid.addWidget(gear_btn, 0, 0)

        vtol_btn = QPushButton("Toggle VTOL Thrusters")
        vtol_btn.clicked.connect(lambda: self._sim_toggle_deploy("flight.vtol"))
        grid.addWidget(vtol_btn, 0, 1)

        # Master Mode selector
        mm_holder = QHBoxLayout()
        mm_holder.addWidget(QLabel("Master Mode:"))
        mm_combo = QComboBox()
        for m in MASTER_MODES:
            mm_combo.addItem(m, m)
        mm_combo.currentTextChanged.connect(lambda txt: self._sim_set("vehicle.master_mode", txt))
        mm_holder.addWidget(mm_combo)
        mm_wrap = QWidget()
        mm_wrap.setLayout(mm_holder)
        grid.addWidget(mm_wrap, 0, 2)

        # Boolean quick toggles
        bool_signals = [
            ("vehicle.lights_enabled", "Exterior Lights"),
            ("ifcs.coupled", "IFCS Coupled"),
            ("ifcs.cruise_mode", "Cruise Control"),
            ("ifcs.speed_limiter", "Speed Limiter"),
            ("flight.is_landed", "Ship Landed"),
            ("ifcs.g_safe", "G-Safe"),
            ("power.engines", "Engines Power"),
            ("power.weapons", "Weapons Power"),
            ("power.powerplants", "Powerplants"),
        ]
        for idx, (sig_id, title) in enumerate(bool_signals):
            chk = QCheckBox(title)
            spec = SIGNAL_BY_ID.get(sig_id)
            chk.setChecked(bool(spec.default_value) if spec else False)
            chk.toggled.connect(lambda checked, s=sig_id: self._sim_set(s, checked))
            self._sim_widgets[sig_id] = chk
            grid.addWidget(chk, 1 + idx // 3, idx % 3)

        # Hull Health slider
        health_row = QHBoxLayout()
        health_row.addWidget(QLabel("Hull Health:"))
        health_slider = QSlider(Qt.Orientation.Horizontal)
        health_slider.setRange(0, 100)
        health_slider.setValue(100)
        health_val_lbl = QLabel("100%")
        health_val_lbl.setMinimumWidth(42)

        def _on_health(pct: int) -> None:
            health_val_lbl.setText(f"{pct}%")
            self._sim_set("vehicle.health", pct / 100.0)

        health_slider.valueChanged.connect(_on_health)
        health_row.addWidget(health_slider, 1)
        health_row.addWidget(health_val_lbl)
        health_wrap = QWidget()
        health_wrap.setLayout(health_row)
        grid.addWidget(health_wrap, 4, 0, 1, 3)

        sim_layout.addLayout(grid)
        layout.addWidget(sim_box)

        # Live telemetry values table
        live_lbl = QLabel("Live Telemetry Signals")
        live_lbl.setObjectName("SectionHeader")
        layout.addWidget(live_lbl)

        self.live_table = QTableWidget(len(SIGNAL_CATALOG), 4)
        self.live_table.setAlternatingRowColors(True)
        self.live_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.live_table.setHorizontalHeaderLabels(["Category", "Signal", "Value", "Description"])
        lhdr = self.live_table.horizontalHeader()
        lhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        lhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        lhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        lhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for row, sig in enumerate(SIGNAL_CATALOG):
            self.live_table.setItem(row, 0, QTableWidgetItem(sig.category))
            self.live_table.setItem(row, 1, QTableWidgetItem(sig.label))
            val_item = QTableWidgetItem(format_signal_value(sig.signal_id, sig.default_value))
            val_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.live_table.setItem(row, 2, val_item)
            self.live_table.setItem(row, 3, QTableWidgetItem(sig.description))
            self._live_value_items[sig.signal_id] = val_item
        self.live_table.verticalHeader().setDefaultSectionSize(32)
        self.live_table.setMinimumHeight(300)
        layout.addWidget(self.live_table, 1)
        scroll.setWidget(tab)
        return scroll

    def _build_ha_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        ha_cfg = self.settings.home_assistant

        # --- Connection & label config ---
        cfg_box = QGroupBox("Home Assistant Connection (label-scoped smart lights)")
        cfg_layout = QVBoxLayout(cfg_box)
        form = QFormLayout()
        form.setSpacing(8)

        self.ha_enabled_check = QCheckBox("Enable Home Assistant smart light sync")
        self.ha_enabled_check.setChecked(ha_cfg.enabled)
        form.addRow(self.ha_enabled_check)

        self.ha_url_edit = QLineEdit(ha_cfg.url)
        self.ha_url_edit.setPlaceholderText("http://homeassistant.local:8123")
        form.addRow("Server URL:", self.ha_url_edit)

        token_row = QHBoxLayout()
        self.ha_token_edit = QLineEdit(ha_cfg.token)
        self.ha_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ha_token_edit.setPlaceholderText("Long-Lived Access Token (stored locally in config.local.json)")
        show_token_btn = QPushButton("Show")
        show_token_btn.setCheckable(True)
        show_token_btn.toggled.connect(
            lambda checked: self.ha_token_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        token_row.addWidget(self.ha_token_edit, 1)
        token_row.addWidget(show_token_btn)
        form.addRow("Access Token:", token_row)

        opts_row = QHBoxLayout()
        self.ha_label_edit = QLineEdit(ha_cfg.label)
        self.ha_label_edit.setPlaceholderText("Star Citizen")
        self.ha_timeout_spin = QDoubleSpinBox()
        self.ha_timeout_spin.setRange(0.5, 30.0)
        self.ha_timeout_spin.setSingleStep(0.5)
        self.ha_timeout_spin.setSuffix(" s")
        self.ha_timeout_spin.setValue(ha_cfg.timeout_seconds)
        opts_row.addWidget(self.ha_label_edit, 1)
        opts_row.addSpacing(12)
        opts_row.addWidget(QLabel("Timeout:"))
        opts_row.addWidget(self.ha_timeout_spin)
        form.addRow("Entity Label:", opts_row)

        cfg_layout.addLayout(form)

        btn_row = QHBoxLayout()
        save_ha_btn = QPushButton("Save & Refresh HA Entities")
        save_ha_btn.setObjectName("PrimaryButton")
        save_ha_btn.clicked.connect(self._save_ha_settings)
        refresh_ha_btn = QPushButton("Refresh HA Entities")
        refresh_ha_btn.clicked.connect(self._refresh_ha_entities_clicked)
        test_ha_btn = QPushButton("Test Home Assistant Lights")
        test_ha_btn.clicked.connect(self._test_ha_lights_clicked)
        btn_row.addWidget(save_ha_btn)
        btn_row.addWidget(refresh_ha_btn)
        btn_row.addWidget(test_ha_btn)
        btn_row.addStretch()
        cfg_layout.addLayout(btn_row)

        self.ha_status_label = QLabel("Status: Initializing…")
        self.ha_status_label.setObjectName("Subtitle")
        self.ha_status_label.setWordWrap(True)
        cfg_layout.addWidget(self.ha_status_label)

        self.ha_last_action_label = QLabel("Last HA action: None yet")
        self.ha_last_action_label.setObjectName("Subtitle")
        cfg_layout.addWidget(self.ha_last_action_label)

        layout.addWidget(cfg_box)

        # --- Discovered entities (strictly label-filtered) ---
        ent_box = QGroupBox("Discovered Labeled Entities (only light.* and scene.* are controlled)")
        ent_layout = QHBoxLayout(ent_box)

        lights_col = QVBoxLayout()
        lights_col.addWidget(QLabel("Lights (light.*)"))
        self.ha_lights_list = QListWidget()
        self.ha_lights_list.setMinimumHeight(88)
        self.ha_lights_list.setMaximumHeight(130)
        lights_col.addWidget(self.ha_lights_list)
        ent_layout.addLayout(lights_col, 1)

        scenes_col = QVBoxLayout()
        scenes_col.addWidget(QLabel("Scenes (scene.*)"))
        self.ha_scenes_list = QListWidget()
        self.ha_scenes_list.setMinimumHeight(88)
        self.ha_scenes_list.setMaximumHeight(130)
        scenes_col.addWidget(self.ha_scenes_list)
        ent_layout.addLayout(scenes_col, 1)

        layout.addWidget(ent_box)

        # --- Event -> HA Mappings table ---
        map_hdr = QHBoxLayout()
        map_lbl = QLabel("Telemetry → Home Assistant Mappings")
        map_lbl.setObjectName("SectionHeader")
        map_hdr.addWidget(map_lbl)
        map_hdr.addStretch()

        add_ha_btn = QPushButton("+ Add Mapping")
        add_ha_btn.setObjectName("PrimaryButton")
        add_ha_btn.clicked.connect(self._add_ha_mapping)
        map_hdr.addWidget(add_ha_btn)

        edit_ha_btn = QPushButton("Edit")
        edit_ha_btn.clicked.connect(self._edit_selected_ha_mapping)
        map_hdr.addWidget(edit_ha_btn)

        dup_ha_btn = QPushButton("Duplicate")
        dup_ha_btn.clicked.connect(self._duplicate_selected_ha_mapping)
        map_hdr.addWidget(dup_ha_btn)

        del_ha_btn = QPushButton("Delete")
        del_ha_btn.setObjectName("DangerButton")
        del_ha_btn.clicked.connect(self._delete_selected_ha_mapping)
        map_hdr.addWidget(del_ha_btn)

        reset_map_btn = QPushButton("Reset Defaults")
        reset_map_btn.clicked.connect(self._reset_ha_mappings)
        map_hdr.addWidget(reset_map_btn)
        layout.addLayout(map_hdr)

        self.ha_mappings_table = QTableWidget(0, 6)
        self.ha_mappings_table.setAlternatingRowColors(True)
        self.ha_mappings_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.ha_mappings_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.ha_mappings_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.ha_mappings_table.setHorizontalHeaderLabels(
            ["On", "Name", "Signal", "Condition", "Action / Service", "Priority"]
        )
        mhdr = self.ha_mappings_table.horizontalHeader()
        mhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        mhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        mhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        mhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        mhdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        mhdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.ha_mappings_table.verticalHeader().setDefaultSectionSize(34)
        self.ha_mappings_table.setMinimumHeight(320)
        self.ha_mappings_table.doubleClicked.connect(self._edit_selected_ha_mapping)
        layout.addWidget(self.ha_mappings_table, 1)

        ha_hint = QLabel(
            "Tip: Double-click any mapping to edit its telemetry signal, color, brightness, transition, or scene."
        )
        ha_hint.setObjectName("Subtitle")
        layout.addWidget(ha_hint)

        self._refresh_ha_mappings_table()
        scroll.setWidget(tab)
        return scroll

    def _build_tray(self) -> None:
        self._tray = QSystemTrayIcon(load_app_icon(), self)
        self._tray.setToolTip("LumenCitizen")
        self._tray_menu = QMenu(self)
        show_act = QAction("Show Window", self)
        show_act.triggered.connect(self._restore_from_tray)
        ha_test_act = QAction("Test Home Assistant Lights", self)
        ha_test_act.triggered.connect(self._test_ha_lights_clicked)
        ha_refresh_act = QAction("Refresh HA Entities", self)
        ha_refresh_act.triggered.connect(self._refresh_ha_entities_clicked)
        quit_act = QAction("Quit", self)
        quit_act.triggered.connect(self._force_quit)
        self._tray_menu.addAction(show_act)
        self._tray_menu.addSeparator()
        self._tray_menu.addAction(ha_test_act)
        self._tray_menu.addAction(ha_refresh_act)
        self._tray_menu.addSeparator()
        self._tray_menu.addAction(quit_act)
        self._tray.setContextMenu(self._tray_menu)
        self._tray.activated.connect(
            lambda reason: self._restore_from_tray()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
        self._tray.show()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()

    def _perform_shutdown(self) -> None:
        """Stop timers/threads, save state, and hide the tray icon exactly once."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._anim_timer.stop()
        try:
            save_profile(self.profile)
            save_settings(self.settings)
        except Exception as exc:
            logger.warning("Failed saving state during shutdown: %s", exc)
        try:
            self.controller.stop()
        except Exception as exc:
            logger.warning("Failed stopping controller during shutdown: %s", exc)
        if hasattr(self, "_tray"):
            self._tray.hide()

    def _force_quit(self) -> None:
        self._quitting = True
        self._perform_shutdown()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    # ------------------------------------------------------------ Style helpers

    @staticmethod
    def _pill_style(bg: str, fg: str) -> str:
        return (
            f"background-color: {bg}; color: {fg}; border-radius: 11px; "
            f"padding: 4px 10px; font-size: 11px; font-weight: 600;"
        )

    # ------------------------------------------------------------ Controller slots

    def _on_status_ui(self, state: str, message: str) -> None:
        styles = {
            "connected": ("#064E3B", "#6EE7B7", "● Telemetry: LIVE"),
            "simulator": ("#1E3A5F", "#7DD3FC", "● Telemetry: SIMULATOR"),
            "waiting": ("#1E3A5F", "#93C5FD", "● Telemetry: Waiting for SC"),
            "connecting": ("#451A03", "#FCD34D", "● Telemetry: Connecting"),
            "error": ("#4C0519", "#FDA4AF", "● Telemetry: Error"),
            "disconnected": ("#1E293B", "#94A3B8", "● Telemetry: Off"),
        }
        bg, fg, label = styles.get(state, ("#1E293B", "#CBD5E1", f"● {state}"))
        self.sc_status_pill.setText(label)
        self.sc_status_pill.setStyleSheet(self._pill_style(bg, fg))
        self.sc_status_pill.setToolTip(message)
        self.statusBar().showMessage(message)

    def _on_error_ui(self, message: str) -> None:
        self.statusBar().showMessage(f"⚠ {message}", 8000)

    def _on_ha_status_ui(self, state: str, message: str) -> None:
        styles = {
            "ready": ("#064E3B", "#6EE7B7", "● HA: Ready"),
            "warning": ("#451A03", "#FCD34D", "● HA: 0 Entities"),
            "unconfigured": ("#1E293B", "#94A3B8", "● HA: Setup Needed"),
            "disabled": ("#1E293B", "#64748B", "● HA: Off"),
            "error": ("#4C0519", "#FDA4AF", "● HA: Error"),
        }
        bg, fg, label = styles.get(state, ("#1E293B", "#CBD5E1", f"● HA: {state}"))
        self.ha_status_pill.setText(label)
        self.ha_status_pill.setStyleSheet(self._pill_style(bg, fg))
        self.ha_status_pill.setToolTip(message)
        if hasattr(self, "ha_status_label"):
            self.ha_status_label.setText(f"Status: {message}")

    def _on_ha_entities_ui(self, lights: list[str], scenes: list[str]) -> None:
        if hasattr(self, "ha_lights_list"):
            self.ha_lights_list.clear()
            self.ha_lights_list.addItems(lights if lights else ["(none discovered)"])
        if hasattr(self, "ha_scenes_list"):
            self.ha_scenes_list.clear()
            self.ha_scenes_list.addItems(scenes if scenes else ["(none discovered)"])

    def _on_ha_action_ui(self, summary: str, service: str) -> None:
        if hasattr(self, "ha_last_action_label"):
            self.ha_last_action_label.setText(f"Last HA action: {summary} ({service})")

    def _collect_ha_config_from_ui(self) -> HomeAssistantConfig:
        return HomeAssistantConfig(
            enabled=self.ha_enabled_check.isChecked(),
            url=self.ha_url_edit.text().strip(),
            token=self.ha_token_edit.text().strip(),
            label=self.ha_label_edit.text().strip() or "Star Citizen",
            timeout_seconds=float(self.ha_timeout_spin.value()),
            mappings=list(self.settings.home_assistant.mappings),
        )

    def _save_ha_settings(self) -> None:
        cfg = self._collect_ha_config_from_ui()
        self.settings.home_assistant = cfg
        save_settings(self.settings)
        self.controller.update_ha_config(cfg, refresh=True)
        self.statusBar().showMessage("Saved Home Assistant configuration.", 4000)

    def _refresh_ha_entities_clicked(self) -> None:
        if hasattr(self, "ha_url_edit"):
            cfg = self._collect_ha_config_from_ui()
            self.settings.home_assistant = cfg
            save_settings(self.settings)
            self.controller.update_ha_config(cfg, refresh=False)
        self.controller.refresh_ha_entities()
        self.statusBar().showMessage("Refreshing Home Assistant labeled entities…", 3000)

    def _test_ha_lights_clicked(self) -> None:
        if hasattr(self, "ha_url_edit"):
            cfg = self._collect_ha_config_from_ui()
            self.settings.home_assistant = cfg
            save_settings(self.settings)
            self.controller.update_ha_config(cfg, refresh=False)
        self.controller.test_ha_lights()
        self.statusBar().showMessage("Sending test pulse to labeled Home Assistant lights…", 4000)

    def _persist_ha_mappings(self) -> None:
        save_settings(self.settings)
        self.controller.update_ha_config(self.settings.home_assistant, refresh=False)
        self._refresh_ha_mappings_table()

    def _selected_ha_mapping_index(self) -> int:
        if not hasattr(self, "ha_mappings_table"):
            return -1
        row = self.ha_mappings_table.currentRow()
        if 0 <= row < len(self.settings.home_assistant.mappings):
            return row
        return -1

    def _add_ha_mapping(self) -> None:
        _lights, scenes = self.controller.ha_client.get_discovered_entities()
        dlg = HomeAssistantMappingDialog(available_scenes=scenes, parent=self)
        if dlg.exec() == HomeAssistantMappingDialog.DialogCode.Accepted:
            self.settings.home_assistant.mappings.append(dlg.build_mapping())
            self._persist_ha_mappings()

    def _edit_selected_ha_mapping(self) -> None:
        idx = self._selected_ha_mapping_index()
        if idx < 0:
            return
        _lights, scenes = self.controller.ha_client.get_discovered_entities()
        target = self.settings.home_assistant.mappings[idx]
        dlg = HomeAssistantMappingDialog(mapping=target, available_scenes=scenes, parent=self)
        if dlg.exec() == HomeAssistantMappingDialog.DialogCode.Accepted:
            self.settings.home_assistant.mappings[idx] = dlg.build_mapping()
            self._persist_ha_mappings()

    def _duplicate_selected_ha_mapping(self) -> None:
        idx = self._selected_ha_mapping_index()
        if idx < 0:
            return
        target = self.settings.home_assistant.mappings[idx]
        copy_data = target.to_dict()
        base_name = target.name or target.signal_id
        copy_data["name"] = f"{base_name} (Copy)"
        self.settings.home_assistant.mappings.append(HomeAssistantMapping.from_dict(copy_data))
        self._persist_ha_mappings()

    def _delete_selected_ha_mapping(self) -> None:
        idx = self._selected_ha_mapping_index()
        if idx < 0:
            return
        del self.settings.home_assistant.mappings[idx]
        self._persist_ha_mappings()

    def _reset_ha_mappings(self) -> None:
        self.settings.home_assistant.mappings = default_home_assistant_mappings()
        self._persist_ha_mappings()

    def _toggle_ha_mapping_enabled(self, index: int, enabled: bool) -> None:
        if 0 <= index < len(self.settings.home_assistant.mappings):
            self.settings.home_assistant.mappings[index].enabled = enabled
            save_settings(self.settings)
            self.controller.update_ha_config(self.settings.home_assistant, refresh=False)

    def _refresh_ha_mappings_table(self) -> None:
        if not hasattr(self, "ha_mappings_table"):
            return
        mappings = self.settings.home_assistant.mappings
        self.ha_mappings_table.setRowCount(len(mappings))
        for row, m in enumerate(mappings):
            chk = QCheckBox()
            chk.setChecked(m.enabled)
            chk.toggled.connect(lambda checked, idx=row: self._toggle_ha_mapping_enabled(idx, checked))
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(10, 0, 0, 0)
            hl.addWidget(chk)
            self.ha_mappings_table.setCellWidget(row, 0, holder)

            self.ha_mappings_table.setItem(row, 1, QTableWidgetItem(m.name or m.signal_id))
            sig = SIGNAL_BY_ID.get(m.signal_id)
            self.ha_mappings_table.setItem(row, 2, QTableWidgetItem(sig.label if sig else m.signal_id))
            self.ha_mappings_table.setItem(row, 3, QTableWidgetItem(format_ha_match_display(m.match)))

            if m.scene:
                action_text = f"scene.turn_on → {m.scene}"
            else:
                parts = [m.service]
                if m.rgb_color is not None:
                    r, g, b = m.rgb_color[:3]
                    parts.append(f"#{r:02X}{g:02X}{b:02X}")
                if m.brightness_pct is not None:
                    parts.append(f"{m.brightness_pct}%")
                if m.transition is not None:
                    parts.append(f"{m.transition}s")
                action_text = " • ".join(parts)
            action_item = QTableWidgetItem(action_text)
            if m.service == "light.turn_on" and m.rgb_color is not None and len(m.rgb_color) >= 3:
                action_item.setForeground(QColor(*m.rgb_color[:3]))
            self.ha_mappings_table.setItem(row, 4, action_item)

            prio_item = QTableWidgetItem(str(m.priority))
            prio_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.ha_mappings_table.setItem(row, 5, prio_item)

    def _on_devices_ui(self, devices: list[DeviceInfo]) -> None:
        count = len(devices)
        if self.controller.is_hardware_simulated:
            self.hw_status_pill.setText(f"● VKB: {count} Virtual")
            self.hw_status_pill.setStyleSheet(self._pill_style("#1E3A5F", "#7DD3FC"))
        elif count > 0:
            self.hw_status_pill.setText(f"● VKB: {count} Connected")
            self.hw_status_pill.setStyleSheet(self._pill_style("#064E3B", "#6EE7B7"))
        else:
            self.hw_status_pill.setText("● VKB: None Found")
            self.hw_status_pill.setStyleSheet(self._pill_style("#451A03", "#FCD34D"))

        # Rebuild sidebar device cards
        self._device_led_dots.clear()
        while self.devices_vbox.count() > 1:
            item = self.devices_vbox.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for dev in devices:
            card = self._create_device_card(dev)
            self.devices_vbox.insertWidget(self.devices_vbox.count() - 1, card)

        self._refresh_bindings_table()
        self._tick_blink_preview()

    def _create_device_card(self, dev: DeviceInfo) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        is_selected = self._selected_device_filter == dev.device_key
        if is_selected:
            card.setStyleSheet("QFrame#Card { border: 1px solid #38BDF8; background-color: #162235; }")

        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(10, 8, 10, 8)
        vbox.setSpacing(6)

        hdr = QHBoxLayout()
        name_btn = QPushButton(dev.display_name)
        name_btn.setFlat(True)
        name_btn.setStyleSheet("text-align: left; font-weight: 700; color: #F1F5F9; padding: 0; border: none;")
        name_btn.clicked.connect(lambda _c=False, k=dev.device_key: self._select_device_filter(k))
        hdr.addWidget(name_btn, 1)

        badge = QLabel("SIM" if dev.simulated else f"{dev.product_id:04X}")
        badge.setStyleSheet(
            "background: #1E293B; color: #94A3B8; font-size: 10px; "
            "padding: 2px 6px; border-radius: 4px;"
        )
        hdr.addWidget(badge)
        vbox.addLayout(hdr)

        custom_ids = {s.led_id for s in self.profile.custom_leds.get(dev.device_key, [])}
        for spec in dev.leds:
            row = QHBoxLayout()
            row.setSpacing(6)
            dot = LedDotWidget(size=12)
            self._device_led_dots[(dev.device_key, spec.led_id)] = (dot, spec.hw_type)
            row.addWidget(dot)

            lbl = QLabel(f"#{spec.led_id} {spec.name}")
            lbl.setStyleSheet("font-size: 12px; color: #CBD5E1;")
            lbl.setToolTip(spec.description)
            row.addWidget(lbl, 1)

            flash_btn = QPushButton("Flash")
            flash_btn.setFixedHeight(22)
            flash_btn.setStyleSheet("font-size: 10px; padding: 1px 7px;")
            flash_btn.clicked.connect(
                lambda _c=False, k=dev.device_key, lid=spec.led_id: self.controller.flash_led(k, lid)
            )
            row.addWidget(flash_btn)

            if spec.led_id in custom_ids:
                remove_btn = QPushButton("×")
                remove_btn.setFixedSize(22, 22)
                remove_btn.setObjectName("DangerButton")
                remove_btn.setToolTip(f"Remove custom LED #{spec.led_id}")
                remove_btn.setStyleSheet("font-size: 12px; padding: 0px; font-weight: 700;")
                remove_btn.clicked.connect(
                    lambda _c=False, k=dev.device_key, lid=spec.led_id, nm=spec.name: self._remove_custom_led(
                        k, lid, nm
                    )
                )
                row.addWidget(remove_btn)

            vbox.addLayout(row)

        return card

    def _on_snapshot_ui(self, snapshot: dict[str, Any]) -> None:
        v_name = snapshot.get("vehicle.name")
        if v_name:
            self.vehicle_lbl.setText(f"Active Vehicle: {v_name}")
        for sig_id, item in self._live_value_items.items():
            if sig_id in snapshot:
                item.setText(format_signal_value(sig_id, snapshot[sig_id]))
        self._refresh_bindings_live_columns(snapshot)

    def _on_led_states_ui(self, _states: dict[str, dict[int, LedState]]) -> None:
        self._tick_blink_preview()
        self._refresh_bindings_live_columns(self.controller.get_latest_snapshot())

    def _tick_blink_preview(self) -> None:
        self._blink_phase = (self._blink_phase + 1) % 24
        all_states = self.controller.get_latest_led_states()
        for (dev_key, led_id), (dot, hw_type) in self._device_led_dots.items():
            state = all_states.get(dev_key, {}).get(led_id, LedState.off())
            if not state.enabled or state.mode == LedMode.OFF:
                dot.set_appearance("#000000", False)
                continue
            lit = True
            if state.mode == LedMode.BLINK_SLOW:
                lit = (self._blink_phase % 8) < 4
            elif state.mode == LedMode.BLINK_FAST:
                lit = (self._blink_phase % 4) < 2
            elif state.mode == LedMode.BLINK_VERY_FAST:
                lit = (self._blink_phase % 2) == 0
            elif state.mode == LedMode.PULSE:
                lit = (self._blink_phase % 6) < 4
            hex_col = quantize_color_for_hardware(state.color1, hw_type)
            dot.set_appearance(hex_col, lit and hex_col != "#000000")

    # ------------------------------------------------------------ Filtering & table

    def _select_device_filter(self, device_key: str) -> None:
        self._selected_device_filter = device_key
        self.all_devices_btn.setChecked(device_key == "")
        if not device_key:
            self.filter_lbl.setText("Showing: All Devices")
        else:
            dev = next((d for d in self.controller.get_devices() if d.device_key == device_key), None)
            self.filter_lbl.setText(f"Showing: {dev.display_name if dev else device_key}")
        self._on_devices_ui(self.controller.get_devices())

    def _visible_bindings(self) -> list[LedBinding]:
        if not self._selected_device_filter:
            return list(self.profile.bindings)
        return [b for b in self.profile.bindings if b.device_key == self._selected_device_filter]

    def _refresh_bindings_table(self) -> None:
        bindings = self._visible_bindings()
        devices_by_key = {d.device_key: d for d in self.controller.get_devices()}
        snapshot = self.controller.get_latest_snapshot()

        self.bindings_table.setRowCount(len(bindings))
        for row, b in enumerate(bindings):
            chk = QCheckBox()
            chk.setChecked(b.enabled)
            chk.toggled.connect(lambda checked, bid=b.binding_id: self._toggle_binding_enabled(bid, checked))
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(10, 0, 0, 0)
            hl.addWidget(chk)
            self.bindings_table.setCellWidget(row, 0, holder)

            name_item = QTableWidgetItem(b.name)
            name_item.setData(Qt.ItemDataRole.UserRole, b.binding_id)
            self.bindings_table.setItem(row, 1, name_item)

            dev = devices_by_key.get(b.device_key)
            dev_name = dev.display_name if dev else (b.device_label or b.device_key)
            led_spec = dev.get_led(b.led_id) if dev else None
            led_name = f"#{b.led_id} {led_spec.name}" if led_spec else f"LED #{b.led_id}"
            self.bindings_table.setItem(row, 2, QTableWidgetItem(f"{dev_name}  →  {led_name}"))

            sig = SIGNAL_BY_ID.get(b.signal_id)
            self.bindings_table.setItem(row, 3, QTableWidgetItem(sig.label if sig else b.signal_id))

            val_str = format_signal_value(b.signal_id, snapshot.get(b.signal_id))
            val_item = QTableWidgetItem(val_str)
            val_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.bindings_table.setItem(row, 4, val_item)

            out_state = evaluate_binding(b, snapshot)
            out_item = QTableWidgetItem(self._format_led_output(out_state))
            out_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if out_state and out_state.enabled:
                shown_hex = (
                    quantize_color_for_hardware(out_state.color1, led_spec.hw_type)
                    if led_spec is not None
                    else out_state.color1
                )
                out_item.setForeground(QColor(shown_hex))
            self.bindings_table.setItem(row, 5, out_item)

            prio_item = QTableWidgetItem(str(b.priority))
            prio_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.bindings_table.setItem(row, 6, prio_item)

    def _refresh_bindings_live_columns(self, snapshot: dict[str, Any]) -> None:
        bindings = self._visible_bindings()
        if len(bindings) != self.bindings_table.rowCount():
            return
        devices_by_key = {d.device_key: d for d in self.controller.get_devices()}
        for row, b in enumerate(bindings):
            val_item = self.bindings_table.item(row, 4)
            out_item = self.bindings_table.item(row, 5)
            if val_item:
                val_item.setText(format_signal_value(b.signal_id, snapshot.get(b.signal_id)))
            if out_item:
                st = evaluate_binding(b, snapshot)
                out_item.setText(self._format_led_output(st))
                if st and st.enabled:
                    dev = devices_by_key.get(b.device_key)
                    led_spec = dev.get_led(b.led_id) if dev else None
                    shown_hex = (
                        quantize_color_for_hardware(st.color1, led_spec.hw_type)
                        if led_spec is not None
                        else st.color1
                    )
                    out_item.setForeground(QColor(shown_hex))
                else:
                    out_item.setForeground(QColor("#64748B"))

    @staticmethod
    def _format_led_output(state: LedState | None) -> str:
        if state is None:
            return "No Match"
        if not state.enabled or state.mode == LedMode.OFF:
            return "OFF"
        return f"ON • {MODE_LABELS.get(state.mode, state.mode.value)}"

    # ------------------------------------------------------------ Binding actions

    def _selected_binding_id(self) -> str | None:
        row = self.bindings_table.currentRow()
        if row < 0:
            return None
        item = self.bindings_table.item(row, 1)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _toggle_binding_enabled(self, binding_id: str, enabled: bool) -> None:
        for b in self.profile.bindings:
            if b.binding_id == binding_id:
                b.enabled = enabled
                break
        self._persist_and_apply()

    def _add_binding(self) -> None:
        devices = self.controller.get_devices()
        if not devices:
            QMessageBox.information(
                self,
                "No Devices",
                "Plug in a VKB device or click '+ Virtual Device' to add one first.",
            )
            return
        dlg = BindingEditorDialog(
            devices=devices,
            default_device_key=self._selected_device_filter or devices[0].device_key,
            on_flash_led=self.controller.flash_led,
            parent=self,
        )
        if dlg.exec() == BindingEditorDialog.DialogCode.Accepted:
            self.profile.bindings.append(dlg.build_binding())
            self._persist_and_apply()
            self._refresh_bindings_table()

    def _add_template_binding(self, factory) -> None:
        devices = self.controller.get_devices()
        if not devices:
            QMessageBox.information(self, "No Devices", "Add a virtual device or plug in a VKB stick first.")
            return
        target_dev = next(
            (d for d in devices if d.device_key == self._selected_device_filter),
            devices[0],
        )
        default_led = target_dev.leds[0].led_id if target_dev.leds else 0
        binding = factory(
            device_key=target_dev.device_key,
            led_id=default_led,
            device_label=target_dev.display_name,
        )
        dlg = BindingEditorDialog(
            devices=devices,
            binding=binding,
            on_flash_led=self.controller.flash_led,
            parent=self,
        )
        if dlg.exec() == BindingEditorDialog.DialogCode.Accepted:
            self.profile.bindings.append(dlg.build_binding())
            self._persist_and_apply()
            self._refresh_bindings_table()

    def _edit_selected_binding(self) -> None:
        bid = self._selected_binding_id()
        if not bid:
            return
        target = next((b for b in self.profile.bindings if b.binding_id == bid), None)
        if target is None:
            return
        dlg = BindingEditorDialog(
            devices=self.controller.get_devices(),
            binding=target,
            on_flash_led=self.controller.flash_led,
            parent=self,
        )
        if dlg.exec() == BindingEditorDialog.DialogCode.Accepted:
            updated = dlg.build_binding()
            for idx, b in enumerate(self.profile.bindings):
                if b.binding_id == bid:
                    self.profile.bindings[idx] = updated
                    break
            self._persist_and_apply()
            self._refresh_bindings_table()

    def _duplicate_selected_binding(self) -> None:
        bid = self._selected_binding_id()
        if not bid:
            return
        target = next((b for b in self.profile.bindings if b.binding_id == bid), None)
        if target is None:
            return
        copy_data = target.to_dict()
        copy_data["binding_id"] = new_binding_id()
        copy_data["name"] = f"{target.name} (Copy)"
        self.profile.bindings.append(LedBinding.from_dict(copy_data))
        self._persist_and_apply()
        self._refresh_bindings_table()

    def _delete_selected_binding(self) -> None:
        bid = self._selected_binding_id()
        if not bid:
            return
        self.profile.bindings = [b for b in self.profile.bindings if b.binding_id != bid]
        self._persist_and_apply()
        self._refresh_bindings_table()

    # ------------------------------------------------------------ Simulator helpers

    def _update_sim_mode_button(self) -> None:
        self.sim_mode_btn.setText(
            "Switch to Live Auto-Connect"
            if self.settings.simulate_telemetry
            else "Auto-Connect Live (Active)"
        )

    def _toggle_telemetry_mode(self) -> None:
        self.settings.simulate_telemetry = not self.settings.simulate_telemetry
        save_settings(self.settings)
        self._update_sim_mode_button()
        self.controller.restart_telemetry()

    def _enable_simulator_mode(self) -> None:
        self.settings.simulate_telemetry = True
        save_settings(self.settings)
        self._update_sim_mode_button()
        self.controller.restart_telemetry()

    def _sim_set(self, signal_id: str, value: Any) -> None:
        if not self.settings.simulate_telemetry:
            self._enable_simulator_mode()
        self.controller.simulator.set_value(signal_id, value)

    def _sim_toggle_deploy(self, signal_id: str) -> None:
        if not self.settings.simulate_telemetry:
            self._enable_simulator_mode()
        self.controller.simulator.toggle_deployment(signal_id)

    # ------------------------------------------------------------ Devices & LEDs

    def _add_virtual_device(self) -> None:
        dlg = AddVirtualDeviceDialog(self)
        if dlg.exec() == AddVirtualDeviceDialog.DialogCode.Accepted:
            dev = self.controller.add_virtual_device(dlg.selected_model_id())
            self.statusBar().showMessage(f"Added virtual device: {dev.display_name}", 4000)

    def _add_custom_led(self) -> None:
        devices = self.controller.get_devices()
        if not devices:
            QMessageBox.information(self, "No Devices", "Select or add a VKB device first.")
            return
        target_key = self._selected_device_filter or devices[0].device_key
        dlg = AddCustomLedDialog(self)
        if dlg.exec() == AddCustomLedDialog.DialogCode.Accepted:
            spec = dlg.build_spec()
            self.controller.add_or_update_custom_led(target_key, spec)
            save_profile(self.profile)
            self.statusBar().showMessage(f"Added custom LED #{spec.led_id} ({spec.name})", 4000)

    def _remove_custom_led(self, device_key: str, led_id: int, led_name: str = "") -> None:
        linked = [
            b for b in self.profile.bindings
            if b.device_key == device_key and b.led_id == led_id
        ]
        label = f"#{led_id} ({led_name})" if led_name else f"#{led_id}"
        if linked:
            ans = QMessageBox.question(
                self,
                "Remove Custom LED",
                f"Custom LED {label} is used by {len(linked)} binding(s).\n\n"
                "Remove this custom LED anyway? (Its bindings will remain until deleted.)",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.controller.remove_custom_led(device_key, led_id)
        save_profile(self.profile)
        self.statusBar().showMessage(f"Removed custom LED {label}", 4000)

    # ------------------------------------------------------------ Profiles & Settings

    def _refresh_profile_combo(self) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        names = list_profiles()
        if self.profile.name not in names:
            names.insert(0, self.profile.name)
        for n in names:
            self.profile_combo.addItem(n)
        idx = self.profile_combo.findText(self.profile.name)
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        self.profile_combo.blockSignals(False)

    def _on_profile_selected(self, index: int) -> None:
        if index < 0:
            return
        name = self.profile_combo.itemText(index)
        if not name or name == self.profile.name:
            return
        try:
            loaded = load_profile(name)
            self.profile = loaded
            self.settings.active_profile = loaded.name
            save_settings(self.settings)
            self.controller.set_profile(loaded)
            self._refresh_bindings_table()
        except Exception as exc:
            QMessageBox.warning(self, "Profile Load Error", str(exc))

    def _new_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "New Profile", "Profile name:")
        if not ok or not name.strip():
            return
        prof = Profile(name=name.strip(), bindings=[])
        save_profile(prof)
        self.profile = prof
        self.settings.active_profile = prof.name
        save_settings(self.settings)
        self.controller.set_profile(prof)
        self._refresh_profile_combo()
        self._refresh_bindings_table()

    def _duplicate_profile(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Duplicate Profile", "New profile name:", text=f"{self.profile.name} Copy"
        )
        if not ok or not name.strip():
            return
        data = self.profile.to_dict()
        data["name"] = name.strip()
        prof = Profile.from_dict(data)
        save_profile(prof)
        self.profile = prof
        self.settings.active_profile = prof.name
        save_settings(self.settings)
        self.controller.set_profile(prof)
        self._refresh_profile_combo()
        self._refresh_bindings_table()

    def _import_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Profile", "", "JSON Files (*.json)")
        if not path:
            return
        try:
            prof = import_profile(Path(path))
            self.profile = prof
            self.settings.active_profile = prof.name
            save_settings(self.settings)
            self.controller.set_profile(prof)
            self._refresh_profile_combo()
            self._refresh_bindings_table()
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))

    def _export_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Profile", f"{self.profile.name}.json", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            export_profile(self.profile, Path(path))
            self.statusBar().showMessage(f"Exported profile to {path}", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))

    def _reset_default_profile(self) -> None:
        prof = build_default_dual_evo_profile()
        save_profile(prof)
        self.profile = prof
        self.settings.active_profile = prof.name
        save_settings(self.settings)
        self.controller.set_profile(prof)
        self._refresh_profile_combo()
        self._refresh_bindings_table()

    def _delete_profile(self) -> None:
        names = list_profiles()
        if len(names) <= 1:
            QMessageBox.information(self, "Cannot Delete", "Keep at least one profile.")
            return
        ans = QMessageBox.question(
            self, "Delete Profile", f"Delete profile '{self.profile.name}'?"
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        delete_profile(self.profile.name)
        next_name = next((n for n in list_profiles() if n != self.profile.name), None)
        if next_name:
            self.profile = load_profile(next_name)
            self.settings.active_profile = self.profile.name
            save_settings(self.settings)
            self.controller.set_profile(self.profile)
        self._refresh_profile_combo()
        self._refresh_bindings_table()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            old_hw_sim = self.settings.simulate_hardware
            self.settings = dlg.updated_settings()
            self.controller.settings = self.settings
            save_settings(self.settings)
            self._update_sim_mode_button()
            if old_hw_sim != self.settings.simulate_hardware:
                self.controller.set_hardware_simulation(self.settings.simulate_hardware)
            self.controller.restart_telemetry()

    def _persist_and_apply(self) -> None:
        save_profile(self.profile)
        self.controller.force_reevaluate()

    # ------------------------------------------------------------ Window lifecycle

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self.settings.minimize_to_tray and self._tray.isVisible():
            self.hide()
            self._tray.showMessage(
                "LumenCitizen",
                "Still running in the system tray.",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            event.ignore()
            return
        self._perform_shutdown()
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()
