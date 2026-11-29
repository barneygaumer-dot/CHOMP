"""CHOMP offline configuration editor."""

import os
import tempfile
import csv
import json
import hashlib
import re

from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSettings
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QComboBox,
    QPushButton,
    QLabel,
    QMessageBox,
    QFileDialog,
    QCheckBox,
    QHeaderView,
    QAbstractItemView,
)

from chomp.core.backend import ROOT
from chomp.core.versioning import (
    next_version,
    configuration_base,
)
from chomp.core.provenance import verify_provenance

FIELDS = (
    ("channel", "CH"),
    ("name", "Name"),
    ("rx_mhz", "RX MHz"),
    ("tx_mhz", "TX MHz"),
    ("rx_tone", "RX Tone"),
    ("tx_tone", "TX Tone"),
    ("power", "Power"),
    ("bandwidth", "Bandwidth"),
    ("scan", "Scan"),
)

OPTIONS = {
    "power": ["Low", "High"],
    "bandwidth": ["Wide", "Narrow"],
    "scan": ["Add", "Remove"],
}

CTCSS = (
    67.0, 69.3, 71.9, 74.4, 77.0,
    79.7, 82.5, 85.4, 88.5, 91.5,
    94.8, 97.4, 100.0, 103.5, 107.2,
    110.9, 114.8, 118.8, 123.0, 127.3,
    131.8, 136.5, 141.3, 146.2, 151.4,
    156.7, 159.8, 162.2, 165.5, 167.9,
    171.3, 173.8, 177.3, 179.9, 183.5,
    186.2, 189.9, 192.8, 196.6, 199.5,
    203.5, 206.5, 210.7, 218.1, 225.7,
    229.1, 233.6, 241.8, 250.3, 254.1,
)

DCS = """
023 025 026 031 032 036 043 047
051 053 054 065 071 072 073 074
114 115 116 122 125 131 132 134
143 145 152 155 156 162 165 172
174 205 212 223 225 226 243 244
245 246 251 252 255 261 263 265
266 271 274 306 311 315 325 331
332 343 346 351 356 364 365 371
411 412 413 423 431 432 445 446
452 454 455 462 464 465 466 503
506 516 523 526 532 546 565 606
612 624 627 631 632 645 654 662
664 703 712 723 731 732 734 743
754
""".split()

TONES = (
    ["Off"]
    + [f"{tone:.1f} Hz" for tone in CTCSS]
    + [f"D{code}{p}" for code in DCS
       for p in ("N", "I")]
)

OPTIONS["rx_tone"] = TONES
OPTIONS["tx_tone"] = TONES


def canonical(rows):
    return json.dumps(
        rows,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )


def validate_frequency(value):

    try:
        mhz = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Invalid frequency")

    if not mhz.is_finite():
        raise ValueError("Frequency must be finite")

    hz = mhz * Decimal(1000000)

    if hz <= 0 or hz > 42949672950:
        raise ValueError("Frequency outside storage range")

    if hz % 10 != 0:
        raise ValueError("Frequency requires 10 Hz resolution")

    return f"{mhz:.6f}"


def validate_name(value):

    try:
        encoded = value.encode("gbk")
    except UnicodeEncodeError:
        raise ValueError("Name is not GBK compatible")

    if len(encoded) > 16:
        raise ValueError("Maximum name size is 16 bytes")

    if any(ord(char) < 32 for char in value):
        raise ValueError("Control characters are not allowed")

    return value


class ConfigEditor(QWidget):

    dirtyChanged = Signal(bool)
    programRequested = Signal(str)

    def __init__(self):

        super().__init__()

        self.original = []
        self.saved = []
        self.working = []
        self.raw_records = {}
        self.snapshot = None
        self.filename = None
        self.loading = False
        self.ready = False

        layout = QVBoxLayout(self)

        toolbar = QHBoxLayout()

        for text, callback in (
            ("Save", self.save),
            ("Save As", self.save_as),
            ("Open", self.open_config),
            ("Revert", self.revert),
            ("Compare / Build", self.compare_candidate),
            ("Load Verified Snapshot", self.load_snapshot),
        ):
            btn = QPushButton(text)
            btn.clicked.connect(callback)
            toolbar.addWidget(btn)

        toolbar.addStretch()

        layout.addLayout(toolbar)

        self.info = QLabel("No configuration loaded")
        layout.addWidget(self.info)

        self.advanced = QCheckBox(
            "Advanced Engineering View"
        )

        self.advanced.toggled.connect(
            self.populate
        )

        layout.addWidget(self.advanced)

        self.table = QTableWidget()

        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.table.itemChanged.connect(
            self.cell_changed
        )

        layout.addWidget(self.table)

        from chomp.core.bootstrap import fresh_install
        if fresh_install(ROOT):
            self.info.setText("First run — connect radio and select Read Radio")
        else:
            self.load_snapshot()

    @property
    def dirty(self):
        return canonical(self.working) != canonical(self.saved)

    def update_state(self):

        state = "MODIFIED" if self.dirty else "CLEAN"

        self.info.setText(
            f"Snapshot: {self.snapshot or 'NONE'}"
            f"  |  Channels: {len(self.working)}"
            f"  |  State: {state}"
            f"  |  File: "
            f"{self.filename.name if self.filename else 'UNSAVED'}"
            f"  |  VERIFIED EXISTING CHANNEL EDITS"
        )

        self.dirtyChanged.emit(self.dirty)

    def guard_unsaved(self):

        if not self.dirty:
            return True

        answer = QMessageBox.warning(
            self,
            "CHOMP — Unsaved Changes",
            "You have unsaved configuration changes.\n\n"
            "Would you like to save your changes?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )

        if answer == QMessageBox.StandardButton.Cancel:
            return False

        if answer == QMessageBox.StandardButton.Save:
            return self.save()

        return True

    def load_snapshot(self, *, adopt_verified=False):

        if not adopt_verified and not self.guard_unsaved():
            return False

        try:
            valid, snapshot = verify_provenance()

            if not valid:
                raise ValueError(str(snapshot))

            path = (
                ROOT / "recon"
                / "decoded_channels_v032.csv"
            )

            with path.open(
                newline="", encoding="utf-8"
            ) as handle:

                raw = list(csv.DictReader(handle))

            rows = [
                {
                    key: row.get(key, "")
                    for key, _ in FIELDS
                }
                for row in raw
            ]

            self.raw_records = {
                row["channel"]: row
                for row in raw
            }

            self.snapshot = snapshot
            self.filename = None

            self.original = [
                dict(row) for row in rows
            ]

            self.saved = [
                dict(row) for row in rows
            ]

            self.working = [
                dict(row) for row in rows
            ]

            self.ready = True
            remembered = QSettings("CHOMP", "CHOMP").value(
                f"channels/last_workspace/{self.snapshot}", "", type=str)
            if remembered and not adopt_verified:
                self.read_config(remembered)
            self.populate()

            return True

        except Exception as exc:

            QMessageBox.warning(
                self, "Load Error", str(exc)
            )

            return False

    def populate(self, *_):

        self.loading = True

        try:
            headers = [
                label for _, label in FIELDS
            ]

            if self.advanced.isChecked():
                headers += [
                    "Original RX Tone Raw",
                    "Original TX Tone Raw",
                    "Original Record Hex",
                ]

            self.table.clear()
            self.table.setColumnCount(len(headers))
            self.table.setRowCount(len(self.working))
            self.table.setHorizontalHeaderLabels(headers)

            for r, row in enumerate(self.working):

                for c, (key, _) in enumerate(FIELDS):

                    value = row.get(key, "")

                    if key in OPTIONS:

                        combo = QComboBox()
                        combo.addItems(OPTIONS[key])

                        if combo.findText(value) < 0:
                            combo.addItem(value)

                        combo.setCurrentText(value)

                        combo.currentTextChanged.connect(
                            lambda text, index=r, field=key:
                                self.dropdown_changed(
                                    index, field, text
                                )
                        )

                        self.table.setCellWidget(r, c, combo)
                        continue

                    item = QTableWidgetItem(value)

                    if key == "channel":

                        item.setFlags(
                            item.flags()
                            & ~Qt.ItemFlag.ItemIsEditable
                        )

                    self.table.setItem(r, c, item)

                if self.advanced.isChecked():

                    raw = self.raw_records.get(
                        row["channel"], {}
                    )

                    for c, key in enumerate(
                        (
                            "rx_tone_raw",
                            "tx_tone_raw",
                            "raw_hex",
                        ),
                        start=len(FIELDS),
                    ):

                        item = QTableWidgetItem(
                            raw.get(key, "")
                        )

                        item.setFlags(
                            item.flags()
                            & ~Qt.ItemFlag.ItemIsEditable
                        )

                        self.table.setItem(r, c, item)

            self.table.resizeColumnsToContents()

            if self.advanced.isChecked():

                self.table.setColumnWidth(
                    len(headers) - 1, 420
                )

        finally:
            self.loading = False

        self.update_state()

    def dropdown_changed(self, index, field, value):

        if self.loading:
            return

        self.working[index][field] = value
        self.update_state()

    def cell_changed(self, item):

        if self.loading:
            return

        r = item.row()
        c = item.column()

        if c >= len(FIELDS):
            return

        field = FIELDS[c][0]

        if field not in ("name", "rx_mhz", "tx_mhz"):
            return

        previous = self.working[r][field]

        try:
            value = item.text().strip()

            if field == "name":
                value = validate_name(value)
            else:
                value = validate_frequency(value)

            self.working[r][field] = value

        except ValueError as exc:

            QMessageBox.warning(
                self, "Invalid Configuration", str(exc)
            )

            value = previous

        self.loading = True

        try:
            item.setText(value)
        finally:
            self.loading = False

        self.update_state()

    def save(self):

        if not self.ready:
            return False

        if self.filename is None:
            return self.save_as()

        if not self.dirty:
            return True

        return self.write_file(self.filename)

    def save_as(self):

        if not self.ready:
            return False

        name, _ = QFileDialog.getSaveFileName(
            self,
            "Save CHOMP Configuration",
            str(
                ROOT / "configurations" /
                (
                    configuration_base(self.filename)
                    + ".chomp.json"
                    if self.filename
                    else "radio.chomp.json"
                )
            ),
            "CHOMP Configuration (*.json)",
        )

        if not name:
            return False

        return self.write_file(Path(name))

    def write_file(self, path):

        try:
            path = Path(path).resolve()

            backup_root = (
                ROOT / "backups"
            ).resolve()

            if path.is_relative_to(backup_root):
                raise ValueError(
                    "Golden backup directories are protected"
                )

            parent_revision = (
                self.filename.name
                if self.filename else None
            )

            path, revision = next_version(path)

            payload = {
                "format": "CHOMP-WORKSPACE-1",
                "radio": "RT-860G",
                "revision": revision,
                "configuration_name": configuration_base(path),
                "parent_revision": parent_revision,
                "source_snapshot": self.snapshot,
                "saved_at": datetime.now(
                    timezone.utc
                ).isoformat(),
                "channels": self.working,
                "channels_sha256": hashlib.sha256(
                    canonical(self.working).encode("utf-8")
                ).hexdigest(),
            }

            temporary = None

            try:

                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=path.parent,
                    prefix=".chomp-",
                    delete=False,
                ) as handle:

                    temporary = Path(handle.name)

                    json.dump(
                        payload,
                        handle,
                        indent=2,
                        ensure_ascii=False,
                    )

                    handle.flush()
                    os.fsync(handle.fileno())

                # Publish atomically without overwriting.
                os.link(temporary, path)

            finally:

                if temporary is not None:
                    temporary.unlink(missing_ok=True)

            self.filename = path

            self.saved = [
                dict(row) for row in self.working
            ]

            self.remember_config()
            self.update_state()

            return True

        except Exception as exc:

            QMessageBox.warning(
                self, "Save Error", str(exc)
            )

            return False

    def open_config(self):

        if not self.guard_unsaved():
            return False

        name, _ = QFileDialog.getOpenFileName(
            self,
            "Open CHOMP Configuration",
            str(ROOT / "configurations"),
            "CHOMP Configuration (*.json)",
        )

        if not name:
            return False

        return self.read_config(name)

    def remember_config(self):
        settings = QSettings("CHOMP", "CHOMP")
        settings.setValue(f"channels/last_workspace/{self.snapshot}", str(self.filename.resolve()))
        settings.sync()

    def read_config(self, name):
        try:

            payload = json.loads(
                Path(name).read_text(encoding="utf-8")
            )

            if payload["format"] != "CHOMP-WORKSPACE-1":
                raise ValueError("Unsupported file format")

            if payload["radio"] != "RT-860G":
                raise ValueError("Radio model mismatch")

            if payload["source_snapshot"] != self.snapshot:
                raise ValueError(
                    "Load the original source snapshot first"
                )

            rows = payload["channels"]

            digest = hashlib.sha256(
                canonical(rows).encode("utf-8")
            ).hexdigest()

            if digest != payload["channels_sha256"]:
                raise ValueError("Configuration checksum mismatch")

            if not isinstance(rows, list):
                raise ValueError("Invalid channel database")

            expected_ids = {
                row["channel"] for row in self.original
            }

            ids = [row["channel"] for row in rows]

            if (
                len(ids) != len(expected_ids)
                or set(ids) != expected_ids
            ):
                raise ValueError("Channel membership mismatch")

            validated = []

            for row in rows:

                record = {
                    key: row[key]
                    for key, _ in FIELDS
                }

                if not all(
                    isinstance(value, str)
                    for value in record.values()
                ):
                    raise ValueError("Invalid field type")

                record["name"] = validate_name(
                    record["name"]
                )

                for key in ("rx_mhz", "tx_mhz"):

                    record[key] = validate_frequency(
                        record[key]
                    )

                for key, options in OPTIONS.items():

                    original_value = self.raw_records[
                        record["channel"]
                    ][key]

                    if (
                        record[key] not in options
                        and record[key] != original_value
                    ):
                        raise ValueError(
                            f"Invalid {key} value"
                        )

                validated.append(record)

            self.working = validated

            self.saved = [
                dict(row) for row in validated
            ]

            self.filename = Path(name)
            self.remember_config()
            self.ready = True

            self.populate()

            return True

        except Exception as exc:

            QMessageBox.warning(
                self, "Open Error", str(exc)
            )

            return False

    def compare_candidate(self):
        self.programRequested.emit("")

    def revert(self):

        if not self.dirty:
            return

        answer = QMessageBox.question(
            self,
            "Revert Changes",
            "Discard all unsaved edits?",
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self.working = [
            dict(row) for row in self.saved
        ]

        self.populate()
