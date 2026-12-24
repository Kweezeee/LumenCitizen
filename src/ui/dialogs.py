"""Dialogs for editing LED bindings, app settings, custom LEDs, and virtual VKB devices."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..bindings import new_binding_id
from ..models import (
    AppSettings,
    BindingRule,
    DeviceInfo,
    LedBinding,
    LedColorMode,
    LedHardwareType,
    LedMode,
    LedSpec,
    LedState,
    Operator,
)
from ..sc_telemetry import detect_compiled_proto_modules
from ..telemetry_signals import SIGNAL_BY_ID, SIGNAL_CATALOG, SignalType
from ..vkb_catalog import MODEL_PRESETS, quantize_color_for_hardware

MODE_LABELS: dict[LedMode, str] = {
    LedMode.OFF: "Off",
    LedMode.SOLID: "Solid On",
    LedMode.BLINK_SLOW: "Blink (Slow)",
    LedMode.BLINK_FAST: "Blink (Fast)",
    LedMode.BLINK_VERY_FAST: "Blink (Alert)",
    LedMode.PULSE: "Pulse",
}

OPERATOR_LABELS: dict[Operator, str] = {
    Operator.EQ: "equals (==)",
    Operator.NEQ: "not equals (!=)",
    Operator.IS_TRUE: "is ON / True",
    Operator.IS_FALSE: "is OFF / False",
    Operator.GT: "greater than (>)",
    Operator.GTE: "at least (>=)",
    Operator.LT: "less than (<)",
    Operator.LTE: "at most (<=)",
    Operator.DEFAULT: "otherwise (default)",
}


def _color_button_style(hex_color: str) -> str:
    c = QColor(hex_color)
    text_color = "#0B0F17" if (c.red() * 0.299 + c.green() * 0.587 + c.blue() * 0.114) > 150 else "#F8FAFC"
    return (
        f"background-color: {hex_color}; color: {text_color}; "
        f"border: 1px solid #475569; border-radius: 5px; padding: 3px 8px; font-weight: 600;"
    )


class BindingEditorDialog(QDialog):
    """Full visual menu for binding a Star Citizen telemetry signal to a VKB LED."""

    def __init__(
        self,
        devices: list[DeviceInfo],
        binding: LedBinding | None = None,
        default_device_key: str = "",
        on_flash_led: Callable[[str, int], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit LED Binding" if binding else "New LED Binding")
        self.resize(960, 720)
        self.setMinimumSize(820, 580)
        self._devices = devices
        self._device_by_key = {d.device_key: d for d in devices}
        self._binding_id = binding.binding_id if binding else new_binding_id()
        self._on_flash_led = on_flash_led

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # --- Basic binding header ---
        form_box = QGroupBox("Target Device, LED & Telemetry Signal")
        form = QFormLayout(form_box)
        form.setSpacing(8)

        self.name_edit = QLineEdit(binding.name if binding else "")
        self.name_edit.setPlaceholderText("e.g. Landing Gear Status")
        form.addRow("Binding Name:", self.name_edit)

        self.device_combo = QComboBox()
        for dev in devices:
            tag = " [SIM]" if dev.simulated else ""
            self.device_combo.addItem(f"{dev.display_name}{tag}", dev.device_key)
        if binding and binding.device_key not in self._device_by_key:
            label = binding.device_label or binding.device_key
            self.device_combo.addItem(f"{label} [Offline]", binding.device_key)
        target_dev = binding.device_key if binding else default_device_key
        if target_dev:
            idx = self.device_combo.findData(target_dev)
            if idx >= 0:
                self.device_combo.setCurrentIndex(idx)
        self.device_combo.currentIndexChanged.connect(self._refresh_leds)

        led_row = QHBoxLayout()
        self.led_combo = QComboBox()
        self.led_combo.setMinimumWidth(260)
        self.led_combo.currentIndexChanged.connect(self._update_led_hint)
        self.flash_btn = QPushButton("Identify / Flash LED")
        self.flash_btn.clicked.connect(self._flash_selected_led)
        led_row.addWidget(self.led_combo, 1)
        led_row.addWidget(self.flash_btn)

        form.addRow("VKB Device:", self.device_combo)
        form.addRow("LED Light:", led_row)

        self.led_hint = QLabel("")
        self.led_hint.setObjectName("Subtitle")
        form.addRow("", self.led_hint)

        self.signal_combo = QComboBox()
        for sig in SIGNAL_CATALOG:
            self.signal_combo.addItem(f"[{sig.category}]  {sig.label}", sig.signal_id)
        if binding:
            s_idx = self.signal_combo.findData(binding.signal_id)
            if s_idx >= 0:
                self.signal_combo.setCurrentIndex(s_idx)
        self.signal_combo.currentIndexChanged.connect(self._on_signal_changed)
        form.addRow("Telemetry Signal:", self.signal_combo)

        self.signal_desc = QLabel("")
        self.signal_desc.setObjectName("Subtitle")
        self.signal_desc.setWordWrap(True)
        form.addRow("", self.signal_desc)

        opts_row = QHBoxLayout()
        self.priority_spin = QSpinBox()
        self.priority_spin.setRange(1, 100)
        self.priority_spin.setValue(binding.priority if binding else 10)
        self.priority_spin.setToolTip(
            "If multiple bindings target the same LED, the highest priority number wins."
        )
        self.enabled_check = QCheckBox("Enabled")
        self.enabled_check.setChecked(binding.enabled if binding else True)
        opts_row.addWidget(QLabel("Priority:"))
        opts_row.addWidget(self.priority_spin)
        opts_row.addSpacing(20)
        opts_row.addWidget(self.enabled_check)
        opts_row.addStretch()
        form.addRow("Options:", opts_row)

        root.addWidget(form_box)

        # --- Rules table ---
        rules_box = QGroupBox("State Rules (evaluated top to bottom — first matching rule wins)")
        rules_layout = QVBoxLayout(rules_box)

        self.rules_table = QTableWidget(0, 6)
        self.rules_table.setHorizontalHeaderLabels(
            ["Condition", "Value", "Light On?", "Mode / Blink", "Color", "Label"]
        )
        header = self.rules_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.rules_table.verticalHeader().setDefaultSectionSize(40)
        self.rules_table.setMinimumHeight(280)
        rules_layout.addWidget(self.rules_table, 1)

        btn_row = QHBoxLayout()
        self.add_rule_btn = QPushButton("+ Add Rule")
        self.add_rule_btn.clicked.connect(lambda: self._append_rule_row())
        self.remove_rule_btn = QPushButton("Remove Selected Rule")
        self.remove_rule_btn.clicked.connect(self._remove_selected_rule)
        self.auto_fill_btn = QPushButton("Auto-fill Rules for Signal")
        self.auto_fill_btn.clicked.connect(self._autofill_rules_for_signal)
        btn_row.addWidget(self.add_rule_btn)
        btn_row.addWidget(self.remove_rule_btn)
        btn_row.addWidget(self.auto_fill_btn)
        btn_row.addStretch()
        rules_layout.addLayout(btn_row)

        root.addWidget(rules_box, 2)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_validated)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        # Populate initial state
        self._refresh_leds(initial_led_id=binding.led_id if binding else None)
        self._update_signal_desc()
        if binding and binding.rules:
            for rule in binding.rules:
                self._append_rule_row(rule)
        else:
            self._autofill_rules_for_signal()

    def _current_hw_type(self) -> LedHardwareType:
        dev_key = self.device_combo.currentData()
        led_id = self.led_combo.currentData()
        dev = self._device_by_key.get(dev_key)
        if dev is not None and led_id is not None:
            spec = dev.get_led(int(led_id))
            if spec is not None:
                return spec.hw_type
        return LedHardwareType.RGB

    def _refresh_leds(self, _index: int = 0, initial_led_id: int | None = None) -> None:
        self.led_combo.clear()
        dev_key = self.device_combo.currentData()
        dev = self._device_by_key.get(dev_key)
        if dev and dev.leds:
            for spec in dev.leds:
                hw = spec.hw_type.value.replace("_", " ").upper()
                self.led_combo.addItem(f"#{spec.led_id} — {spec.name} ({hw})", spec.led_id)
        else:
            for i in range(16):
                self.led_combo.addItem(f"LED #{i}", i)

        if initial_led_id is not None:
            idx = self.led_combo.findData(initial_led_id)
            if idx >= 0:
                self.led_combo.setCurrentIndex(idx)
        self._update_led_hint()

    def _update_led_hint(self) -> None:
        dev_key = self.device_combo.currentData()
        led_id = self.led_combo.currentData()
        dev = self._device_by_key.get(dev_key)
        if dev is None or led_id is None:
            self.led_hint.setText("")
            return
        spec = dev.get_led(int(led_id))
        if spec is None:
            self.led_hint.setText("")
            return
        extra = ""
        if spec.hw_type == LedHardwareType.BICOLOR_RB:
            extra = " (Hardware displays Red / Blue — other colors auto-map to nearest)"
        elif spec.hw_type == LedHardwareType.BICOLOR_RG:
            extra = " (Hardware displays Red / Green / Amber — other colors auto-map to nearest)"
        elif spec.hw_type == LedHardwareType.MONO_RED:
            extra = " (Hardware is single-color Red)"
        self.led_hint.setText(f"{spec.description}{extra}")

    def _on_signal_changed(self) -> None:
        self._update_signal_desc()

    def _update_signal_desc(self) -> None:
        sig = SIGNAL_BY_ID.get(self.signal_combo.currentData())
        self.signal_desc.setText(sig.description if sig else "")

    def _flash_selected_led(self) -> None:
        if not self._on_flash_led:
            return
        dev_key = self.device_combo.currentData()
        led_id = self.led_combo.currentData()
        if dev_key is not None and led_id is not None:
            self._on_flash_led(str(dev_key), int(led_id))

    def _autofill_rules_for_signal(self) -> None:
        self.rules_table.setRowCount(0)
        sig = SIGNAL_BY_ID.get(self.signal_combo.currentData())
        if sig is None:
            return
        if not self.name_edit.text().strip():
            self.name_edit.setText(sig.label)

        if sig.signal_type == SignalType.BOOL:
            self._append_rule_row(
                BindingRule(
                    operator=Operator.IS_TRUE,
                    label="ON -> Solid Green",
                    state=LedState(enabled=True, mode=LedMode.SOLID, color1="#00E65A"),
                )
            )
            self._append_rule_row(
                BindingRule(
                    operator=Operator.IS_FALSE,
                    label="OFF -> Light Off",
                    state=LedState.off(),
                )
            )
        elif sig.signal_type == SignalType.ENUM:
            palette = ["#00E65A", "#FFAA00", "#FF2A2A", "#2A8CFF", "#00E5FF"]
            for i, val in enumerate(sig.enum_values):
                if val == "RETRACTED":
                    st = LedState.off()
                    lbl = f"{val} -> Off"
                elif val in ("DEPLOYING", "RETRACTING"):
                    st = LedState(enabled=True, mode=LedMode.BLINK_SLOW, color1="#FFAA00")
                    lbl = f"{val} -> Blink Amber"
                else:
                    col = palette[i % len(palette)]
                    st = LedState(enabled=True, mode=LedMode.SOLID, color1=col)
                    lbl = f"{val} -> Solid"
                self._append_rule_row(
                    BindingRule(operator=Operator.EQ, value=val, label=lbl, state=st)
                )
        else:
            self._append_rule_row(
                BindingRule(
                    operator=Operator.LT,
                    value=0.35,
                    label="Low -> Blink Red",
                    state=LedState(enabled=True, mode=LedMode.BLINK_FAST, color1="#FF2A2A"),
                )
            )
            self._append_rule_row(
                BindingRule(
                    operator=Operator.DEFAULT,
                    label="Normal -> Solid Green",
                    state=LedState(enabled=True, mode=LedMode.SOLID, color1="#00E65A"),
                )
            )

    def _build_value_editor(self, signal_id: str, value: Any) -> QWidget:
        sig = SIGNAL_BY_ID.get(signal_id)
        if sig and sig.signal_type == SignalType.ENUM:
            combo = QComboBox()
            for opt in sig.enum_values:
                combo.addItem(opt, opt)
            if value is not None:
                idx = combo.findData(str(value))
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            return combo
        if sig and sig.signal_type == SignalType.FLOAT:
            spin = QDoubleSpinBox()
            spin.setRange(sig.min_value, sig.max_value)
            spin.setSingleStep(0.05)
            spin.setDecimals(2)
            try:
                spin.setValue(float(value) if value is not None else 0.5)
            except (TypeError, ValueError):
                spin.setValue(0.5)
            return spin
        edit = QLineEdit("" if value is None else str(value))
        edit.setPlaceholderText("(value)")
        return edit

    def _append_rule_row(self, rule: BindingRule | None = None) -> None:
        r = rule or BindingRule(
            operator=Operator.EQ,
            value="",
            state=LedState(enabled=True, mode=LedMode.SOLID, color1="#00E65A"),
        )
        row = self.rules_table.rowCount()
        self.rules_table.insertRow(row)

        op_combo = QComboBox()
        for op, text in OPERATOR_LABELS.items():
            op_combo.addItem(text, op)
        op_idx = op_combo.findData(r.operator)
        if op_idx >= 0:
            op_combo.setCurrentIndex(op_idx)
        self.rules_table.setCellWidget(row, 0, op_combo)

        sig_id = str(self.signal_combo.currentData())
        val_widget = self._build_value_editor(sig_id, r.value)
        val_widget.setEnabled(r.operator not in (Operator.IS_TRUE, Operator.IS_FALSE, Operator.DEFAULT))
        op_combo.currentIndexChanged.connect(
            lambda _i, oc=op_combo, vw=val_widget: vw.setEnabled(
                oc.currentData() not in (Operator.IS_TRUE, Operator.IS_FALSE, Operator.DEFAULT)
            )
        )
        self.rules_table.setCellWidget(row, 1, val_widget)

        on_check = QCheckBox("On")
        on_check.setChecked(r.state.enabled)
        on_holder = QWidget()
        on_layout = QHBoxLayout(on_holder)
        on_layout.setContentsMargins(10, 0, 0, 0)
        on_layout.addWidget(on_check)
        self.rules_table.setCellWidget(row, 2, on_holder)

        mode_combo = QComboBox()
        for mode, text in MODE_LABELS.items():
            mode_combo.addItem(text, mode)
        m_idx = mode_combo.findData(r.state.mode if r.state.enabled else LedMode.OFF)
        if m_idx >= 0:
            mode_combo.setCurrentIndex(m_idx)
        mode_combo.setEnabled(r.state.enabled)
        self.rules_table.setCellWidget(row, 3, mode_combo)

        hex_col = r.state.color1 if r.state.enabled else "#000000"
        color_btn = QPushButton(hex_col)
        color_btn.setProperty("hex_color", hex_col)
        color_btn.setStyleSheet(_color_button_style(hex_col))
        color_btn.setEnabled(r.state.enabled)
        color_btn.clicked.connect(lambda _checked=False, b=color_btn: self._pick_color(b))
        self.rules_table.setCellWidget(row, 4, color_btn)

        def _toggle_on(checked: bool, mc=mode_combo, cb=color_btn) -> None:
            mc.setEnabled(checked)
            cb.setEnabled(checked)
            if checked and mc.currentData() == LedMode.OFF:
                idx = mc.findData(LedMode.SOLID)
                if idx >= 0:
                    mc.setCurrentIndex(idx)
            if checked and cb.property("hex_color") == "#000000":
                cb.setProperty("hex_color", "#00E65A")
                cb.setText("#00E65A")
                cb.setStyleSheet(_color_button_style("#00E65A"))

        on_check.toggled.connect(_toggle_on)

        label_item = QTableWidgetItem(r.label)
        self.rules_table.setItem(row, 5, label_item)

    def _pick_color(self, button: QPushButton) -> None:
        current = QColor(str(button.property("hex_color") or "#00E65A"))
        chosen = QColorDialog.getColor(current, self, "Choose LED Color")
        if not chosen.isValid():
            return
        hex_val = chosen.name().upper()
        # Show a soft notice if the selected LED is bi-color or monochrome
        hw_type = self._current_hw_type()
        mapped = quantize_color_for_hardware(hex_val, hw_type)
        button.setProperty("hex_color", hex_val)
        button.setText(hex_val if mapped == hex_val else f"{hex_val} → {mapped}")
        button.setStyleSheet(_color_button_style(mapped))

    def _remove_selected_rule(self) -> None:
        row = self.rules_table.currentRow()
        if row >= 0:
            self.rules_table.removeRow(row)

    def _accept_validated(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Name", "Please enter a name for this binding.")
            return
        if self.rules_table.rowCount() == 0:
            QMessageBox.warning(self, "No Rules", "Add at least one rule for this binding.")
            return
        self.accept()

    def build_binding(self) -> LedBinding:
        dev_key = str(self.device_combo.currentData())
        dev = self._device_by_key.get(dev_key)
        led_id = int(self.led_combo.currentData())
        signal_id = str(self.signal_combo.currentData())

        rules: list[BindingRule] = []
        for row in range(self.rules_table.rowCount()):
            op_combo = self.rules_table.cellWidget(row, 0)
            val_widget = self.rules_table.cellWidget(row, 1)
            on_holder = self.rules_table.cellWidget(row, 2)
            mode_combo = self.rules_table.cellWidget(row, 3)
            color_btn = self.rules_table.cellWidget(row, 4)
            label_item = self.rules_table.item(row, 5)

            assert isinstance(op_combo, QComboBox)
            assert isinstance(mode_combo, QComboBox)
            assert isinstance(color_btn, QPushButton)
            on_check = on_holder.findChild(QCheckBox)
            enabled = bool(on_check.isChecked()) if on_check else False

            op = Operator(op_combo.currentData())
            value: Any = None
            if op not in (Operator.IS_TRUE, Operator.IS_FALSE, Operator.DEFAULT):
                if isinstance(val_widget, QComboBox):
                    value = val_widget.currentData()
                elif isinstance(val_widget, QDoubleSpinBox):
                    value = float(val_widget.value())
                elif isinstance(val_widget, QLineEdit):
                    value = val_widget.text().strip()

            mode = LedMode(mode_combo.currentData()) if enabled else LedMode.OFF
            color_hex = str(color_btn.property("hex_color") or "#00E65A")
            state = LedState(
                enabled=enabled,
                mode=mode,
                color1=color_hex if enabled else "#000000",
                color_mode=LedColorMode.COLOR1,
            )
            rules.append(
                BindingRule(
                    operator=op,
                    value=value,
                    state=state,
                    label=label_item.text().strip() if label_item else "",
                )
            )

        return LedBinding(
            binding_id=self._binding_id,
            name=self.name_edit.text().strip(),
            device_key=dev_key,
            led_id=led_id,
            signal_id=signal_id,
            enabled=self.enabled_check.isChecked(),
            priority=int(self.priority_spin.value()),
            device_label=dev.display_name if dev else dev_key,
            rules=rules,
        )


class SettingsDialog(QDialog):
    """Configure Star Citizen Telemetry connection, hardware mode, and update options."""

    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(520, 420)
        self._settings = settings

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # Star Citizen Telemetry group
        sc_box = QGroupBox("Star Citizen Telemetry API (gRPC)")
        sc_form = QFormLayout(sc_box)

        self.sim_telemetry_check = QCheckBox("Use Built-in Telemetry Simulator (no game needed)")
        self.sim_telemetry_check.setChecked(settings.simulate_telemetry)
        self.sim_telemetry_check.toggled.connect(self._toggle_sc_fields)
        sc_form.addRow(self.sim_telemetry_check)

        self.host_edit = QLineEdit(settings.sc_host)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(settings.sc_port)
        self.passphrase_edit = QLineEdit(settings.sc_passphrase)
        self.passphrase_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.passphrase_edit.setPlaceholderText("Copy from SC Options -> Comms / Telemetry")

        sc_form.addRow("Host:", self.host_edit)
        sc_form.addRow("Port:", self.port_spin)
        sc_form.addRow("Passphrase:", self.passphrase_edit)

        _pb2, _grpc, proto_status = detect_compiled_proto_modules()
        proto_label = QLabel(f"Protobuf stubs: {proto_status}")
        proto_label.setObjectName("Subtitle")
        proto_label.setWordWrap(True)
        sc_form.addRow("", proto_label)
        root.addWidget(sc_box)

        # Hardware & behavior group
        hw_box = QGroupBox("VKB Hardware & App Behavior")
        hw_form = QFormLayout(hw_box)

        self.sim_hw_check = QCheckBox("Simulate VKB Hardware (preview LEDs in app only)")
        self.sim_hw_check.setChecked(settings.simulate_hardware)
        hw_form.addRow(self.sim_hw_check)

        self.rate_spin = QSpinBox()
        self.rate_spin.setRange(1, 30)
        self.rate_spin.setSuffix(" Hz")
        self.rate_spin.setValue(settings.update_rate_hz)
        hw_form.addRow("Max LED Update Rate:", self.rate_spin)

        self.restore_check = QCheckBox("Restore original VKB LED config on exit")
        self.restore_check.setChecked(settings.restore_leds_on_exit)
        hw_form.addRow(self.restore_check)

        self.tray_check = QCheckBox("Minimize to system tray when closing window")
        self.tray_check.setChecked(settings.minimize_to_tray)
        hw_form.addRow(self.tray_check)

        root.addWidget(hw_box)

        self._toggle_sc_fields(settings.simulate_telemetry)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _toggle_sc_fields(self, simulating: bool) -> None:
        self.host_edit.setEnabled(not simulating)
        self.port_spin.setEnabled(not simulating)
        self.passphrase_edit.setEnabled(not simulating)

    def updated_settings(self) -> AppSettings:
        return AppSettings(
            sc_host=self.host_edit.text().strip() or "127.0.0.1",
            sc_port=int(self.port_spin.value()),
            sc_passphrase=self.passphrase_edit.text().strip(),
            simulate_telemetry=self.sim_telemetry_check.isChecked(),
            simulate_hardware=self.sim_hw_check.isChecked(),
            update_rate_hz=int(self.rate_spin.value()),
            restore_leds_on_exit=self.restore_check.isChecked(),
            active_profile=self._settings.active_profile,
            minimize_to_tray=self.tray_check.isChecked(),
            home_assistant=self._settings.home_assistant,
        )


class AddCustomLedDialog(QDialog):
    """Add or override an LED index on any VKB controller (e.g. chained GNX modules)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Custom LED")
        self.resize(400, 240)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.id_spin = QSpinBox()
        self.id_spin.setRange(0, 63)
        self.id_spin.setValue(12)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. SEM Gear LED 1")

        self.type_combo = QComboBox()
        for hw in LedHardwareType:
            self.type_combo.addItem(hw.value.replace("_", " ").upper(), hw)
        self.type_combo.setCurrentIndex(self.type_combo.findData(LedHardwareType.BICOLOR_RG))

        self.group_edit = QLineEdit("Custom")

        form.addRow("LED ID (0–63):", self.id_spin)
        form.addRow("Label:", self.name_edit)
        form.addRow("Hardware Type:", self.type_combo)
        form.addRow("Group / Module:", self.group_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Label", "Enter a friendly name for the LED.")
            return
        self.accept()

    def build_spec(self) -> LedSpec:
        return LedSpec(
            led_id=int(self.id_spin.value()),
            name=self.name_edit.text().strip(),
            hw_type=LedHardwareType(self.type_combo.currentData()),
            group=self.group_edit.text().strip() or "Custom",
            description="User-defined LED mapping.",
        )


class AddVirtualDeviceDialog(QDialog):
    """Pick any VKB device preset to add virtually for offline preview & config."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Virtual VKB Device")
        self.resize(440, 200)

        layout = QVBoxLayout(self)
        note = QLabel(
            "Add any VKB device preset to configure bindings before plugging it in "
            "(supports Gladiator EVO, legacy NXT, Gunfighter, STECS, and GNX modules)."
        )
        note.setWordWrap(True)
        note.setObjectName("Subtitle")
        layout.addWidget(note)

        self.preset_combo = QComboBox()
        for preset in MODEL_PRESETS:
            self.preset_combo.addItem(f"[{preset.category}]  {preset.display_name}", preset.model_id)
        layout.addWidget(self.preset_combo)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_model_id(self) -> str:
        return str(self.preset_combo.currentData())
