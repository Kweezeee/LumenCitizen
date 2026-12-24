"""Dialogs for editing LED bindings, app settings, custom LEDs, and virtual VKB devices."""

from __future__ import annotations

import re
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
    HomeAssistantMapping,
    LedBinding,
    LedColorMode,
    LedHardwareType,
    LedMode,
    LedSpec,
    LedState,
    Operator,
)
from ..sc_discovery import detect_sc_telemetry_info, enable_telemetry_in_user_cfg
from ..sc_telemetry import detect_compiled_proto_modules
from ..telemetry_signals import SIGNAL_BY_ID, SIGNAL_CATALOG, SignalType
from ..vkb_catalog import (
    MODEL_PRESETS,
    allowed_colors_for_hardware,
    quantize_color_for_hardware,
)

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
        self._updating_leds = False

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
        self.led_combo.currentIndexChanged.connect(self._on_led_changed)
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

    def _default_color_for_current_led(self) -> str:
        hw_type = self._current_hw_type()
        allowed = allowed_colors_for_hardware(hw_type)
        if allowed:
            return allowed[0][1]
        return "#00E65A"

    def _refresh_leds(self, _index: int = 0, initial_led_id: int | None = None) -> None:
        self._updating_leds = True
        try:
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
        finally:
            self._updating_leds = False
        self._on_led_changed()

    def _on_led_changed(self) -> None:
        if self._updating_leds:
            return
        self._update_led_hint()
        self._refresh_rule_color_widgets()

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
            extra = " (Hardware supports Red or Blue only — color picker disabled)"
        elif spec.hw_type == LedHardwareType.BICOLOR_RG:
            extra = " (Hardware displays Red / Green / Amber — other colors auto-map to nearest)"
        elif spec.hw_type == LedHardwareType.MONO_RED:
            extra = " (Hardware supports Red or Off only — color picker disabled)"
        elif spec.hw_type == LedHardwareType.MONO_GREEN:
            extra = " (Hardware supports Green or Off only — color picker disabled)"
        elif spec.hw_type == LedHardwareType.MONO_BLUE:
            extra = " (Hardware supports Blue or Off only — color picker disabled)"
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

        hw_type = self._current_hw_type()
        default_col = self._default_color_for_current_led()

        if sig.signal_type == SignalType.BOOL:
            self._append_rule_row(
                BindingRule(
                    operator=Operator.IS_TRUE,
                    label="ON -> Solid",
                    state=LedState(enabled=True, mode=LedMode.SOLID, color1=default_col),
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
                    col = quantize_color_for_hardware("#FFAA00", hw_type)
                    st = LedState(enabled=True, mode=LedMode.BLINK_SLOW, color1=col)
                    lbl = f"{val} -> Blink"
                else:
                    col = quantize_color_for_hardware(palette[i % len(palette)], hw_type)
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
                    state=LedState(
                        enabled=True,
                        mode=LedMode.BLINK_FAST,
                        color1=quantize_color_for_hardware("#FF2A2A", hw_type),
                    ),
                )
            )
            self._append_rule_row(
                BindingRule(
                    operator=Operator.DEFAULT,
                    label="Normal -> Solid",
                    state=LedState(enabled=True, mode=LedMode.SOLID, color1=default_col),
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

    def _create_color_widget(self, hex_col: str, enabled: bool) -> QWidget:
        hw_type = self._current_hw_type()
        allowed = allowed_colors_for_hardware(hw_type)
        effective_hex = (
            quantize_color_for_hardware(hex_col, hw_type) if enabled else "#000000"
        )
        if effective_hex == "#000000" and allowed:
            effective_hex = allowed[0][1]

        if allowed is not None:
            combo = QComboBox()
            combo.setMinimumWidth(96)
            for label, opt_hex in allowed:
                combo.addItem(label, opt_hex)
            idx = combo.findData(effective_hex)
            if idx < 0:
                idx = 0
            combo.setCurrentIndex(idx)
            combo.setEnabled(enabled)
            # Keep color indicator style matched to the selected fixed hardware color
            combo.currentIndexChanged.connect(
                lambda _i, c=combo: c.setStyleSheet(
                    _color_button_style(str(c.currentData())) if c.isEnabled() else ""
                )
            )
            if enabled:
                combo.setStyleSheet(_color_button_style(str(combo.currentData())))
            return combo

        btn_hex = effective_hex if enabled else "#000000"
        color_btn = QPushButton(btn_hex)
        color_btn.setProperty("hex_color", btn_hex)
        color_btn.setStyleSheet(_color_button_style(btn_hex))
        color_btn.setEnabled(enabled)
        color_btn.clicked.connect(lambda _checked=False, b=color_btn: self._pick_color(b))
        return color_btn

    def _read_color_hex_from_widget(self, widget: QWidget | None) -> str:
        if isinstance(widget, QComboBox):
            return str(widget.currentData() or self._default_color_for_current_led())
        if isinstance(widget, QPushButton):
            return str(widget.property("hex_color") or self._default_color_for_current_led())
        return self._default_color_for_current_led()

    def _refresh_rule_color_widgets(self) -> None:
        for row in range(self.rules_table.rowCount()):
            on_holder = self.rules_table.cellWidget(row, 2)
            on_check = on_holder.findChild(QCheckBox) if on_holder else None
            mode_combo = self.rules_table.cellWidget(row, 3)
            old_widget = self.rules_table.cellWidget(row, 4)
            enabled = bool(on_check.isChecked()) if on_check else False
            current_hex = self._read_color_hex_from_widget(old_widget)
            new_widget = self._create_color_widget(current_hex, enabled)
            self.rules_table.setCellWidget(row, 4, new_widget)
            if on_check is not None and isinstance(mode_combo, QComboBox):
                self._connect_on_toggle(on_check, mode_combo, new_widget)

    def _connect_on_toggle(
        self,
        on_check: QCheckBox,
        mode_combo: QComboBox,
        color_widget: QWidget,
    ) -> None:
        old_slot = getattr(on_check, "_lumen_toggle_slot", None)
        if old_slot is not None:
            try:
                on_check.toggled.disconnect(old_slot)
            except (TypeError, RuntimeError):
                pass

        def _toggle_on(checked: bool, mc=mode_combo, cw=color_widget) -> None:
            mc.setEnabled(checked)
            cw.setEnabled(checked)
            if checked and mc.currentData() == LedMode.OFF:
                idx = mc.findData(LedMode.SOLID)
                if idx >= 0:
                    mc.setCurrentIndex(idx)
            if isinstance(cw, QComboBox):
                cw.setStyleSheet(
                    _color_button_style(str(cw.currentData())) if checked else ""
                )
            elif isinstance(cw, QPushButton):
                if checked and cw.property("hex_color") == "#000000":
                    default_col = self._default_color_for_current_led()
                    cw.setProperty("hex_color", default_col)
                    cw.setText(default_col)
                    cw.setStyleSheet(_color_button_style(default_col))

        setattr(on_check, "_lumen_toggle_slot", _toggle_on)
        on_check.toggled.connect(_toggle_on)

    def _append_rule_row(self, rule: BindingRule | None = None) -> None:
        default_col = self._default_color_for_current_led()
        r = rule or BindingRule(
            operator=Operator.EQ,
            value="",
            state=LedState(enabled=True, mode=LedMode.SOLID, color1=default_col),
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
        color_widget = self._create_color_widget(hex_col, r.state.enabled)
        self.rules_table.setCellWidget(row, 4, color_widget)

        self._connect_on_toggle(on_check, mode_combo, color_widget)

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

        hw_type = self._current_hw_type()
        rules: list[BindingRule] = []
        for row in range(self.rules_table.rowCount()):
            op_combo = self.rules_table.cellWidget(row, 0)
            val_widget = self.rules_table.cellWidget(row, 1)
            on_holder = self.rules_table.cellWidget(row, 2)
            mode_combo = self.rules_table.cellWidget(row, 3)
            color_widget = self.rules_table.cellWidget(row, 4)
            label_item = self.rules_table.item(row, 5)

            assert isinstance(op_combo, QComboBox)
            assert isinstance(mode_combo, QComboBox)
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
            raw_hex = self._read_color_hex_from_widget(color_widget)
            color_hex = quantize_color_for_hardware(raw_hex, hw_type) if enabled else "#000000"
            state = LedState(
                enabled=enabled,
                mode=mode,
                color1=color_hex,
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
        self.resize(560, 520)
        self._settings = settings

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # Auto-detected Star Citizen group
        auto_box = QGroupBox("Automatic Star Citizen Telemetry Setup")
        auto_layout = QVBoxLayout(auto_box)
        self._sc_auto_label = QLabel("")
        self._sc_auto_label.setWordWrap(True)
        self._sc_auto_label.setObjectName("Subtitle")
        auto_layout.addWidget(self._sc_auto_label)

        auto_btns = QHBoxLayout()
        self._auto_enable_btn = QPushButton("Enable Telemetry in Star Citizen (user.cfg)")
        self._auto_enable_btn.setObjectName("PrimaryButton")
        self._auto_enable_btn.clicked.connect(self._auto_enable_sc_telemetry)
        self._rescan_sc_btn = QPushButton("Rescan Install")
        self._rescan_sc_btn.clicked.connect(self._refresh_sc_detection)
        auto_btns.addWidget(self._auto_enable_btn)
        auto_btns.addWidget(self._rescan_sc_btn)
        auto_btns.addStretch()
        auto_layout.addLayout(auto_btns)
        root.addWidget(auto_box)

        # Star Citizen Telemetry group
        sc_box = QGroupBox("Star Citizen Telemetry Connection (optional overrides)")
        sc_form = QFormLayout(sc_box)

        self.sim_telemetry_check = QCheckBox("Use Built-in Telemetry Simulator (test without Star Citizen)")
        self.sim_telemetry_check.setChecked(settings.simulate_telemetry)
        self.sim_telemetry_check.toggled.connect(self._toggle_sc_fields)
        sc_form.addRow(self.sim_telemetry_check)

        self.host_edit = QLineEdit(settings.sc_host)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(settings.sc_port)
        self.passphrase_edit = QLineEdit(settings.sc_passphrase)
        self.passphrase_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.passphrase_edit.setPlaceholderText("Leave blank to auto-read from Star Citizen attributes.xml")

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

        self._refresh_sc_detection()
        self._toggle_sc_fields(settings.simulate_telemetry)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _refresh_sc_detection(self) -> None:
        info = detect_sc_telemetry_info()
        self._detected_sc_info = info
        if info is None:
            self._sc_auto_label.setText(
                "No local Star Citizen installation detected yet. "
                "LumenCitizen will still auto-connect on 127.0.0.1:2942 once the game runs."
            )
            self._auto_enable_btn.setEnabled(False)
            return

        cfg_state = (
            "Enabled" if info.telemetry_configured
            else "Not enabled yet (click button below to add server.game.telemetry.enabled = 1)"
        )
        auth_state = (
            f"Auto-detected from {info.passphrase_source}"
            if info.passphrase
            else "Generated automatically by Star Citizen on next launch with telemetry enabled"
        )
        self._sc_auto_label.setText(
            f"Detected: Star Citizen {info.channel_name} ({info.channel_dir})\n"
            f"Telemetry config: {cfg_state}\n"
            f"Passphrase: {auth_state}"
        )
        self._auto_enable_btn.setEnabled(not bool(info.telemetry_enabled_in_cfg))
        self._auto_enable_btn.setText(
            "Already Enabled in user.cfg"
            if info.telemetry_enabled_in_cfg
            else f"Enable Telemetry in {info.channel_name} user.cfg"
        )

    def _auto_enable_sc_telemetry(self) -> None:
        info = self._detected_sc_info
        if info is None:
            return
        try:
            cfg_path = enable_telemetry_in_user_cfg(info.channel_dir)
            QMessageBox.information(
                self,
                "Star Citizen Telemetry Enabled",
                f"Updated:\n{cfg_path}\n\n"
                "If Star Citizen is currently running, restart it once so telemetry starts automatically "
                "and generates your passphrase (LumenCitizen will read it automatically).",
            )
            self._refresh_sc_detection()
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Could Not Update user.cfg",
                f"Failed writing to {info.user_cfg_path}:\n{exc}",
            )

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


_FLOAT_MATCH_RE = re.compile(r"^(<=|>=|!=|==|<|>)\s*(-?\d+(?:\.\d+)?)$")

HA_SERVICES: tuple[tuple[str, str], ...] = (
    ("light.turn_on", "Turn Lights On (Color / Brightness)"),
    ("light.turn_off", "Turn Lights Off"),
    ("scene.turn_on", "Activate Scene (Labeled scene.*)"),
)

FLOAT_MATCH_OPS: tuple[tuple[str, str], ...] = (
    ("<", "less than (<)"),
    ("<=", "at most (<=)"),
    (">", "greater than (>)"),
    (">=", "at least (>=)"),
    ("==", "equals (==)"),
    ("!=", "not equals (!=)"),
    ("*", "any / default (*)"),
)


def parse_float_match(raw_match: Any) -> tuple[str, float]:
    """Parse a Home Assistant float threshold string (e.g. '<0.35') into (operator, value)."""
    if isinstance(raw_match, str):
        text = raw_match.strip()
        if text.lower() in ("*", "default", "any"):
            return ("*", 0.5)
        m = _FLOAT_MATCH_RE.match(text)
        if m:
            return (m.group(1), float(m.group(2)))
    if isinstance(raw_match, (int, float)) and not isinstance(raw_match, bool):
        return ("==", float(raw_match))
    return ("<", 0.35)


def format_ha_match_display(match_val: Any) -> str:
    """Format a Home Assistant mapping condition nicely for tables."""
    if match_val is None:
        return "Any / Default"
    if isinstance(match_val, bool):
        return "ON (True)" if match_val else "OFF (False)"
    text = str(match_val).strip()
    if text.lower() in ("*", "default", "any"):
        return "Any / Default"
    m = _FLOAT_MATCH_RE.match(text)
    if m:
        return f"{m.group(1)} {m.group(2)}"
    return text


class HomeAssistantMappingDialog(QDialog):
    """Visual editor for adding or editing a Telemetry → Home Assistant mapping."""

    def __init__(
        self,
        mapping: HomeAssistantMapping | None = None,
        available_scenes: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Home Assistant Mapping" if mapping else "New Home Assistant Mapping")
        self.resize(560, 500)
        self.setMinimumSize(480, 440)
        self._available_scenes = list(available_scenes or [])
        self._initial_match: Any = mapping.match if mapping else None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # --- Trigger group ---
        trigger_box = QGroupBox("Telemetry Trigger")
        trigger_form = QFormLayout(trigger_box)
        trigger_form.setSpacing(8)

        self.name_edit = QLineEdit(mapping.name if mapping else "")
        self.name_edit.setPlaceholderText("e.g. Landing Gear Down")
        trigger_form.addRow("Mapping Name:", self.name_edit)

        self.signal_combo = QComboBox()
        for sig in SIGNAL_CATALOG:
            self.signal_combo.addItem(f"[{sig.category}]  {sig.label}", sig.signal_id)
        if mapping and mapping.signal_id:
            s_idx = self.signal_combo.findData(mapping.signal_id)
            if s_idx >= 0:
                self.signal_combo.setCurrentIndex(s_idx)
        trigger_form.addRow("Telemetry Signal:", self.signal_combo)

        self.signal_desc = QLabel("")
        self.signal_desc.setObjectName("Subtitle")
        self.signal_desc.setWordWrap(True)
        trigger_form.addRow("", self.signal_desc)

        self.match_holder = QWidget()
        self.match_layout = QHBoxLayout(self.match_holder)
        self.match_layout.setContentsMargins(0, 0, 0, 0)
        self.match_layout.setSpacing(8)
        trigger_form.addRow("Condition / Value:", self.match_holder)

        opts_row = QHBoxLayout()
        self.priority_spin = QSpinBox()
        self.priority_spin.setRange(1, 100)
        self.priority_spin.setValue(mapping.priority if mapping else 10)
        self.priority_spin.setToolTip(
            "When multiple rules match the same signal, the highest priority number wins."
        )
        self.enabled_check = QCheckBox("Enabled")
        self.enabled_check.setChecked(mapping.enabled if mapping else True)
        opts_row.addWidget(QLabel("Priority:"))
        opts_row.addWidget(self.priority_spin)
        opts_row.addSpacing(20)
        opts_row.addWidget(self.enabled_check)
        opts_row.addStretch()
        trigger_form.addRow("Options:", opts_row)

        root.addWidget(trigger_box)

        # --- Action group ---
        action_box = QGroupBox("Home Assistant Light / Scene Action")
        action_form = QFormLayout(action_box)
        action_form.setSpacing(8)

        self.service_combo = QComboBox()
        for svc_id, svc_label in HA_SERVICES:
            self.service_combo.addItem(svc_label, svc_id)
        initial_svc = (mapping.service if mapping else "light.turn_on").strip().lower()
        svc_idx = self.service_combo.findData(initial_svc)
        if svc_idx >= 0:
            self.service_combo.setCurrentIndex(svc_idx)
        action_form.addRow("Action / Service:", self.service_combo)

        # Color row
        color_row = QHBoxLayout()
        self.use_color_check = QCheckBox("Set Color")
        has_color = bool(mapping and mapping.rgb_color is not None) if mapping else True
        self.use_color_check.setChecked(has_color)
        init_hex = "#00E65A"
        if mapping and mapping.rgb_color is not None and len(mapping.rgb_color) >= 3:
            r, g, b = mapping.rgb_color[:3]
            init_hex = f"#{r:02X}{g:02X}{b:02X}"
        self.color_btn = QPushButton(init_hex)
        self.color_btn.setProperty("hex_color", init_hex)
        self.color_btn.setStyleSheet(_color_button_style(init_hex))
        self.color_btn.setMinimumWidth(120)
        self.color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(self.use_color_check)
        color_row.addWidget(self.color_btn)
        color_row.addStretch()
        action_form.addRow("RGB Color:", color_row)

        # Brightness row
        bri_row = QHBoxLayout()
        self.use_bri_check = QCheckBox("Set Brightness")
        self.use_bri_check.setChecked(
            mapping.brightness_pct is not None if mapping else True
        )
        self.bri_spin = QSpinBox()
        self.bri_spin.setRange(0, 100)
        self.bri_spin.setSuffix(" %")
        self.bri_spin.setValue(
            mapping.brightness_pct if (mapping and mapping.brightness_pct is not None) else 70
        )
        bri_row.addWidget(self.use_bri_check)
        bri_row.addWidget(self.bri_spin)
        bri_row.addStretch()
        action_form.addRow("Brightness:", bri_row)

        # Transition row
        trans_row = QHBoxLayout()
        self.use_trans_check = QCheckBox("Set Transition")
        self.use_trans_check.setChecked(
            mapping.transition is not None if mapping else True
        )
        self.trans_spin = QDoubleSpinBox()
        self.trans_spin.setRange(0.0, 30.0)
        self.trans_spin.setSingleStep(0.1)
        self.trans_spin.setDecimals(1)
        self.trans_spin.setSuffix(" s")
        self.trans_spin.setValue(
            mapping.transition if (mapping and mapping.transition is not None) else 0.8
        )
        trans_row.addWidget(self.use_trans_check)
        trans_row.addWidget(self.trans_spin)
        trans_row.addStretch()
        action_form.addRow("Transition:", trans_row)

        # Scene row
        self.scene_combo = QComboBox()
        self.scene_combo.setEditable(True)
        for s_id in self._available_scenes:
            self.scene_combo.addItem(s_id, s_id)
        if mapping and mapping.scene:
            if self.scene_combo.findText(mapping.scene) < 0:
                self.scene_combo.addItem(mapping.scene, mapping.scene)
            self.scene_combo.setCurrentText(mapping.scene)
        else:
            self.scene_combo.lineEdit().setPlaceholderText("scene.your_labeled_scene")
        action_form.addRow("Scene Entity:", self.scene_combo)

        self.scene_hint = QLabel(
            "Only scenes tagged with your configured Home Assistant label can be activated."
        )
        self.scene_hint.setObjectName("Subtitle")
        self.scene_hint.setWordWrap(True)
        action_form.addRow("", self.scene_hint)

        root.addWidget(action_box)
        root.addStretch()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_validated)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        # Internal match widgets populated by _rebuild_match_editor
        self._match_combo: QComboBox | None = None
        self._float_op_combo: QComboBox | None = None
        self._float_val_spin: QDoubleSpinBox | None = None
        self._match_edit: QLineEdit | None = None

        self.signal_combo.currentIndexChanged.connect(self._on_signal_changed)
        self.service_combo.currentIndexChanged.connect(self._update_service_fields)
        self.use_color_check.toggled.connect(self._update_service_fields)
        self.use_bri_check.toggled.connect(self._update_service_fields)
        self.use_trans_check.toggled.connect(self._update_service_fields)

        self._rebuild_match_editor(use_initial=True)
        self._update_service_fields()

    def _on_signal_changed(self) -> None:
        self._rebuild_match_editor(use_initial=False)

    def _rebuild_match_editor(self, use_initial: bool = False) -> None:
        while self.match_layout.count():
            item = self.match_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._match_combo = None
        self._float_op_combo = None
        self._float_val_spin = None
        self._match_edit = None

        sig = SIGNAL_BY_ID.get(str(self.signal_combo.currentData()))
        self.signal_desc.setText(sig.description if sig else "")
        initial = self._initial_match if use_initial else None

        if sig and sig.signal_type == SignalType.BOOL:
            combo = QComboBox()
            combo.addItem("is ON / True", True)
            combo.addItem("is OFF / False", False)
            combo.addItem("any / default (*)", "*")
            if isinstance(initial, bool):
                idx = combo.findData(initial)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            elif isinstance(initial, str) and initial.strip().lower() in ("*", "default", "any"):
                combo.setCurrentIndex(2)
            elif isinstance(initial, str) and initial.strip().lower() in ("false", "off", "no", "0"):
                combo.setCurrentIndex(1)
            self._match_combo = combo
            self.match_layout.addWidget(combo, 1)
        elif sig and sig.signal_type == SignalType.ENUM:
            combo = QComboBox()
            for opt in sig.enum_values:
                combo.addItem(opt, opt)
            combo.addItem("any / default (*)", "*")
            if initial is not None:
                text = str(initial).strip()
                if text.lower() in ("*", "default", "any"):
                    idx = combo.findData("*")
                else:
                    idx = combo.findData(text.upper())
                    if idx < 0:
                        idx = combo.findData(text)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            self._match_combo = combo
            self.match_layout.addWidget(combo, 1)
        elif sig and sig.signal_type == SignalType.FLOAT:
            op_str, num_val = parse_float_match(initial) if use_initial and initial is not None else ("<", 0.35)
            op_combo = QComboBox()
            for op, label in FLOAT_MATCH_OPS:
                op_combo.addItem(label, op)
            op_idx = op_combo.findData(op_str)
            if op_idx >= 0:
                op_combo.setCurrentIndex(op_idx)
            spin = QDoubleSpinBox()
            spin.setRange(sig.min_value, sig.max_value)
            spin.setSingleStep(0.05)
            spin.setDecimals(2)
            spin.setValue(max(sig.min_value, min(sig.max_value, num_val)))
            spin.setEnabled(op_str != "*")
            op_combo.currentIndexChanged.connect(
                lambda _i, oc=op_combo, sp=spin: sp.setEnabled(oc.currentData() != "*")
            )
            self._float_op_combo = op_combo
            self._float_val_spin = spin
            self.match_layout.addWidget(op_combo)
            self.match_layout.addWidget(spin, 1)
        else:
            edit = QLineEdit("*" if initial is None else str(initial))
            edit.setPlaceholderText("Exact value, <0.35, or *")
            self._match_edit = edit
            self.match_layout.addWidget(edit, 1)

    def _update_service_fields(self) -> None:
        svc = str(self.service_combo.currentData())
        is_on = svc == "light.turn_on"
        is_scene = svc == "scene.turn_on"

        self.use_color_check.setEnabled(is_on)
        self.color_btn.setEnabled(is_on and self.use_color_check.isChecked())
        self.use_bri_check.setEnabled(is_on)
        self.bri_spin.setEnabled(is_on and self.use_bri_check.isChecked())
        self.use_trans_check.setEnabled(True)
        self.trans_spin.setEnabled(self.use_trans_check.isChecked())
        self.scene_combo.setEnabled(is_scene)
        self.scene_hint.setEnabled(is_scene)

    def _pick_color(self) -> None:
        current = QColor(str(self.color_btn.property("hex_color") or "#00E65A"))
        chosen = QColorDialog.getColor(current, self, "Choose Home Assistant Light Color")
        if not chosen.isValid():
            return
        hex_val = chosen.name().upper()
        self.color_btn.setProperty("hex_color", hex_val)
        self.color_btn.setText(hex_val)
        self.color_btn.setStyleSheet(_color_button_style(hex_val))

    def _current_match_value(self) -> Any:
        if self._match_combo is not None:
            return self._match_combo.currentData()
        if self._float_op_combo is not None and self._float_val_spin is not None:
            op = str(self._float_op_combo.currentData())
            if op == "*":
                return "*"
            return f"{op}{self._float_val_spin.value():.2f}"
        if self._match_edit is not None:
            raw = self._match_edit.text().strip()
            return raw if raw else "*"
        return "*"

    def _accept_validated(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Name", "Please enter a name for this mapping.")
            return
        svc = str(self.service_combo.currentData())
        if svc == "scene.turn_on" and not self.scene_combo.currentText().strip():
            QMessageBox.warning(
                self,
                "Missing Scene",
                "Enter or select a labeled Home Assistant scene (e.g. scene.star_citizen_nav).",
            )
            return
        self.accept()

    def build_mapping(self) -> HomeAssistantMapping:
        svc = str(self.service_combo.currentData())
        rgb_color: list[int] | None = None
        brightness_pct: int | None = None
        scene = ""

        if svc == "light.turn_on":
            if self.use_color_check.isChecked():
                col = QColor(str(self.color_btn.property("hex_color") or "#00E65A"))
                rgb_color = [col.red(), col.green(), col.blue()]
            if self.use_bri_check.isChecked():
                brightness_pct = int(self.bri_spin.value())
        elif svc == "scene.turn_on":
            scene = self.scene_combo.currentText().strip()

        transition = float(self.trans_spin.value()) if self.use_trans_check.isChecked() else None

        return HomeAssistantMapping(
            signal_id=str(self.signal_combo.currentData()),
            match=self._current_match_value(),
            name=self.name_edit.text().strip(),
            enabled=self.enabled_check.isChecked(),
            service=svc,
            rgb_color=rgb_color,
            brightness_pct=brightness_pct,
            transition=transition,
            scene=scene,
            priority=int(self.priority_spin.value()),
        )
