"""CHOMP editable broadcast receiver workspace."""

import os
import json
import hashlib
import tempfile
import subprocess
import sys

from decimal import Decimal
from datetime import datetime, timezone

from PySide6.QtCore import Signal, QSettings
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QTableWidget, QTableWidgetItem,
    QPushButton, QLabel, QCheckBox,
    QDialog, QDialogButtonBox,
    QFormLayout, QComboBox, QLineEdit,
    QSpinBox, QMessageBox, QFileDialog,
    QPlainTextEdit, QAbstractItemView,
)

from chomp.core.backend import ROOT, verify_snapshot
from chomp.core.provenance import verify_provenance
from chomp.core.versioning import next_version

from chomp.core.broadcast_encoder import (
    BANDS, MODES, STEPS, BANDWIDTHS,
    ATTENUATION, EMPTY_RECORD,
    decode_database, patch_preset, binary_diff,
)


FIELDS = (
    "name", "band_index", "mode_index",
    "frequency_hz", "step_index",
    "bandwidth_index", "attenuation_index",
    "bfo",
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def display_name(name):
    name = name.strip()
    return {
        "未知电台": "Unknown Station",
        "未命名": "Unnamed",
    }.get(name, name)


class PresetDialog(QDialog):

    def __init__(self, record, parent=None):
        super().__init__(parent)

        self.record = record

        self.setWindowTitle(
            f"Broadcast Preset {record['preset']:03d}"
        )

        self.resize(520, 440)

        layout = QFormLayout(self)

        self.name = QLineEdit(record["name"].strip())

        self.band = QComboBox()
        self.band.addItems(
            [value[0] for value in BANDS.values()]
        )

        self.mode = QComboBox()
        self.mode.addItems(MODES)

        self.frequency = QLineEdit(
            str(
                Decimal(record["frequency_hz"])
                / 1000000
            )
        )

        self.step = QComboBox()
        self.step.addItems(STEPS)

        self.bandwidth = QComboBox()
        self.bandwidth.addItems(BANDWIDTHS)

        self.attenuation = QComboBox()
        self.attenuation.addItems(ATTENUATION)

        self.bfo = QSpinBox()
        self.bfo.setRange(-32767, 32767)

        self.band.setCurrentIndex(record["band_index"])
        self.mode.setCurrentIndex(record["mode_index"])
        self.step.setCurrentIndex(record["step_index"])

        self.bandwidth.setCurrentIndex(
            record["bandwidth_index"]
        )

        self.attenuation.setCurrentIndex(
            record["attenuation_index"]
        )

        self.bfo.setValue(record["bfo"])

        layout.addRow("Station Name", self.name)
        layout.addRow("Receiver Band", self.band)
        layout.addRow("Modulation", self.mode)
        layout.addRow("Frequency (MHz)", self.frequency)
        layout.addRow("Tuning Step", self.step)
        layout.addRow("Bandwidth", self.bandwidth)
        layout.addRow("Attenuation", self.attenuation)
        layout.addRow("BFO Offset", self.bfo)

        self.hint = QLabel()
        layout.addRow(self.hint)

        self.band.currentIndexChanged.connect(
            self.update_band
        )

        self.update_hint()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addRow(buttons)

    def update_hint(self):

        _, minimum, maximum, scale = BANDS[
            self.band.currentIndex()
        ]

        self.hint.setText(
            f"Range: {minimum / 1e6:g} - "
            f"{maximum / 1e6:g} MHz | "
            f"Resolution: {scale:,} Hz"
        )

    def update_band(self, index):

        self.mode.setCurrentIndex(
            0 if index == 0 else 1
        )

        self.update_hint()

    def values(self):

        hz = Decimal(
            self.frequency.text().strip()
        ) * 1000000

        if not hz.is_finite():
            raise ValueError("Invalid frequency")

        if hz != hz.to_integral_value():
            raise ValueError("Invalid frequency precision")

        name = self.name.text()

        # Preserve original station name padding
        # unless explicitly modified.
        if name == self.record["name"].strip():
            name = self.record["name"]

        return {
            "name": name,
            "band_index": self.band.currentIndex(),
            "mode_index": self.mode.currentIndex(),
            "frequency_hz": int(hz),
            "step_index": self.step.currentIndex(),
            "bandwidth_index": self.bandwidth.currentIndex(),
            "attenuation_index": self.attenuation.currentIndex(),
            "bfo": self.bfo.value(),
        }


class BroadcastEditor(QWidget):

    dirtyChanged = Signal(bool)
    programRequested = Signal(str)

    def __init__(self):

        super().__init__()

        self.snapshot = None
        self.original = None
        self.working = None
        self.saved = None
        self.filename = None

        layout = QVBoxLayout(self)

        toolbar = QHBoxLayout()

        actions = (
            ("Edit Preset", self.edit_selected),
            ("Add Preset", self.add_preset),
            ("Delete Preset", self.delete_selected),
            ("Open", self.open_workspace),
            ("Save", self.save),
            ("Save As", self.save_as),
            ("Revert", self.revert),
            ("Compare / Build", self.compare_build),
        )

        self.buttons = []

        for label, callback in actions:

            button = QPushButton(label)
            button.clicked.connect(callback)

            toolbar.addWidget(button)
            self.buttons.append(button)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        self.show_empty = QCheckBox(
            "Show unused memory slots"
        )

        self.show_empty.toggled.connect(self.render)
        layout.addWidget(self.show_empty)

        self.summary = QLabel(
            "No verified snapshot loaded"
        )

        layout.addWidget(self.summary)

        self.table = QTableWidget()

        self.table.setColumnCount(10)

        self.table.setHorizontalHeaderLabels([
            "Preset", "Station Name", "Band",
            "Frequency", "Mode", "Step",
            "Bandwidth", "Attenuation",
            "BFO", "Status",
        ])

        self.table.setAlternatingRowColors(True)

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.table.cellDoubleClicked.connect(
            lambda row, column: self.edit_selected()
        )

        layout.addWidget(self.table)

        self.render()

    @property
    def dirty(self):

        return (
            self.working is not None
            and self.working != self.saved
        )

    def reload(self, *, adopt_verified=False):

        valid, snapshot = verify_provenance()

        if not valid:
            self.summary.setText(
                "Snapshot provenance not verified"
            )
            return

        if snapshot == self.snapshot:
            self.render()
            return

        if not adopt_verified and not self.guard_unsaved():
            return

        path = ROOT / "backups" / snapshot

        results = verify_snapshot(path)

        if len(results) != 4 or not all(
            state == "VERIFIED"
            for _, _, state in results
        ):
            raise RuntimeError(
                "Snapshot verification failed"
            )

        data = (path / "fm.bin").read_bytes()

        decode_database(data)

        self.snapshot = snapshot
        self.original = data
        self.working = data
        self.saved = data
        self.filename = None

        if not adopt_verified:
            self.restore_workspace()
        self.render()

    def workspace_settings(self):
        return QSettings("CHOMP", "CHOMP")

    def workspace_key(self):
        return f"broadcast/last_workspace/{self.snapshot}"

    def remember_workspace(self):
        if self.filename is not None:
            settings = self.workspace_settings()
            settings.setValue(
                self.workspace_key(),
                str(self.filename.resolve())
            )
            settings.sync()

    def restore_workspace(self):
        from pathlib import Path

        name = self.workspace_settings().value(
            self.workspace_key(), "", type=str
        )

        if not name:
            return

        try:
            path = Path(name)
            payload = json.loads(path.read_text())

            if payload.get("type") != "CHOMP-BROADCAST":
                raise ValueError("Incorrect workspace type")

            if payload.get("radio") != "RT-860G":
                raise ValueError("Incorrect radio model")

            if payload["source_snapshot"] != self.snapshot:
                raise ValueError("Snapshot mismatch")

            if payload["source_sha256"] != digest(self.original):
                raise ValueError("Source checksum mismatch")

            data = bytes.fromhex(payload["broadcast_hex"])

            if len(data) != len(self.original):
                raise ValueError("Workspace size mismatch")

            if digest(data) != payload["broadcast_sha256"]:
                raise ValueError("Workspace checksum mismatch")

            decode_database(data)

            self.filename = path
            self.working = data
            self.saved = data

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Workspace Restoration Failed",
                str(exc) + "\\nOriginal snapshot retained."
            )

    def render(self, *args):

        for button in self.buttons:
            button.setEnabled(
                self.working is not None
            )

        if self.working is None:
            self.table.setRowCount(0)
            return

        records = decode_database(self.working)

        self.table.setRowCount(0)

        active = sum(
            record["active"] for record in records
        )

        for record in records:

            if (
                not record["active"]
                and not self.show_empty.isChecked()
            ):
                continue

            row = self.table.rowCount()
            self.table.insertRow(row)

            if record["active"]:

                hz = record["frequency_hz"]

                frequency = (
                    f"{hz / 1000:g} kHz"
                    if hz < 2000000
                    else f"{hz / 1000000:g} MHz"
                )

                values = [
                    record["preset"],
                    display_name(record["name"]),
                    BANDS[record["band_index"]][0],
                    frequency,
                    MODES[record["mode_index"]],
                    STEPS[record["step_index"]],
                    BANDWIDTHS[record["bandwidth_index"]],
                    ATTENUATION[
                        record["attenuation_index"]
                    ],
                    record["bfo"],
                    "ACTIVE",
                ]

            else:

                values = [
                    record["preset"],
                    "", "", "", "", "",
                    "", "", "",
                    "EMPTY" if record["raw_hex"]
                    == EMPTY_RECORD.hex()
                    else "PROTECTED",
                ]

            for column, value in enumerate(values):

                self.table.setItem(
                    row, column,
                    QTableWidgetItem(str(value))
                )

        self.table.resizeColumnsToContents()

        self.summary.setText(
            f"Snapshot: {self.snapshot} | "
            f"Active: {active}/128 | "
            f"State: {'MODIFIED' if self.dirty else 'CLEAN'}"
        )

        self.dirtyChanged.emit(self.dirty)

    def selected_preset(self):

        row = self.table.currentRow()

        if row < 0:
            return None

        return int(self.table.item(row, 0).text())

    def edit_selected(self):

        preset = self.selected_preset()

        if preset is not None:
            self.edit_preset(preset)

    def edit_preset(self, preset):

        original = decode_database(
            self.working
        )[preset - 1]

        if not original["active"]:

            if original["raw_hex"] != EMPTY_RECORD.hex():

                QMessageBox.warning(
                    self, "Protected Preset",
                    "Undocumented record cannot be edited."
                )

                return

            record = {
                "preset": preset,
                "name": "",
                "band_index": 0,
                "mode_index": 0,
                "frequency_hz": 101100000,
                "step_index": 4,
                "bandwidth_index": 5,
                "attenuation_index": 0,
                "bfo": 0,
            }

        else:
            record = original

        dialog = PresetDialog(record, self)

        while dialog.exec():

            try:

                values = dialog.values()

                if original["active"]:

                    changes = {
                        field: value
                        for field, value in values.items()
                        if value != original[field]
                    }

                    if not changes:
                        return

                else:
                    changes = dict(values, active=True)

                self.working = patch_preset(
                    self.working, preset, changes
                )

            except Exception as exc:

                QMessageBox.warning(
                    dialog, "Invalid Preset", str(exc)
                )

                continue

            self.render()
            return

    def add_preset(self):

        for record in decode_database(self.working):

            if record["raw_hex"] == EMPTY_RECORD.hex():

                self.edit_preset(record["preset"])
                return

        QMessageBox.information(
            self, "Memory Full",
            "No unused memory slots available."
        )

    def delete_selected(self):

        preset = self.selected_preset()

        if preset is None:
            return

        answer = QMessageBox.question(
            self,
            "Delete Preset",
            f"Delete broadcast preset {preset:03d}?"
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:

            record = decode_database(
                self.working
            )[preset - 1]

            if not record["active"]:
                return

            self.working = patch_preset(
                self.working,
                preset,
                {"active": False}
            )

            self.render()

        except Exception as exc:

            QMessageBox.warning(
                self, "Delete Blocked", str(exc)
            )

    def save(self):

        if self.filename is None:
            return self.save_as()

        if not self.dirty:
            return True

        return self.write_workspace(self.filename)

    def save_as(self):

        directory = ROOT / "configurations"
        directory.mkdir(exist_ok=True)

        name, _ = QFileDialog.getSaveFileName(
            self,
            "Save Broadcast Configuration",
            str(directory / "broadcast.chomp.json"),
            "CHOMP Configuration (*.chomp.json)"
        )

        if not name:
            return False

        return self.write_workspace(name)

    def write_workspace(self, path):

        temporary = None

        try:

            path, revision = next_version(path)

            payload = {
                "type": "CHOMP-BROADCAST",
                "radio": "RT-860G",
                "revision": revision,
                "source_snapshot": self.snapshot,
                "source_sha256": digest(self.original),
                "parent_revision": (
                    self.filename.name
                    if self.filename else None
                ),
                "broadcast_sha256": digest(self.working),
                "broadcast_hex": self.working.hex(),
            }

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                delete=False
            ) as handle:

                from pathlib import Path
                temporary = Path(handle.name)

                json.dump(payload, handle, indent=2)

                handle.flush()
                os.fsync(handle.fileno())

            os.link(temporary, path)

            self.filename = path
            self.saved = self.working

            self.remember_workspace()
            self.render()
            return True

        except Exception as exc:

            QMessageBox.warning(
                self, "Save Failed", str(exc)
            )

            return False

        finally:

            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def open_workspace(self):

        if not self.guard_unsaved():
            return

        name, _ = QFileDialog.getOpenFileName(
            self,
            "Open Broadcast Configuration",
            str(ROOT / "configurations"),
            "CHOMP Configuration (*.chomp.json)"
        )

        if not name:
            return

        try:

            from pathlib import Path

            path = Path(name)
            payload = json.loads(path.read_text())

            if payload.get("type") != "CHOMP-BROADCAST":
                raise ValueError(
                    "Not a broadcast configuration"
                )

            if (
                payload["source_snapshot"] != self.snapshot
                or payload["source_sha256"]
                != digest(self.original)
            ):
                raise ValueError(
                    "Load the matching source snapshot first"
                )

            data = bytes.fromhex(
                payload["broadcast_hex"]
            )

            if digest(data) != payload["broadcast_sha256"]:
                raise ValueError("Workspace checksum mismatch")

            decode_database(data)

            self.working = data
            self.saved = data
            self.filename = path

            self.remember_workspace()
            self.render()

        except Exception as exc:

            QMessageBox.warning(
                self, "Open Failed", str(exc)
            )

    def revert(self):

        if self.dirty:

            answer = QMessageBox.question(
                self, "Revert Changes",
                "Restore last saved broadcast configuration?"
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        self.working = self.saved
        self.render()

    def guard_unsaved(self):

        if not self.dirty:
            return True

        answer = QMessageBox.warning(
            self,
            "Unsaved Broadcast Changes",
            "Save changes to the broadcast configuration?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )

        if answer == QMessageBox.StandardButton.Save:
            return self.save()

        if answer == QMessageBox.StandardButton.Discard:

            self.working = self.saved
            self.render()
            return True

        return False

    def compare_build(self):
        self.programRequested.emit("")
