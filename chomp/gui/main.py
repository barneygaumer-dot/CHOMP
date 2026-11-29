"""CHOMP desktop application."""

import sys
import platform
import time
import re

from PySide6.QtCore import Qt, QProcess, QTimer
from PySide6.QtWidgets import (
    QApplication, QFileDialog,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTabWidget,
    QLabel,
    QPushButton,
    QLineEdit,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QPlainTextEdit,
    QHeaderView,
    QMessageBox,
    QProgressBar,
    QAbstractItemView,
)

from chomp.core.backend import (
    ROOT,
    VERSION,
    REGIONS,
    snapshots,
    verify_snapshot,
    load_csv,
    serial_adapters,
    hexdump,
)

from chomp.core.provenance import verify_provenance
from chomp.core.gui_integrity import inventory_sort_key, verify_adoption

from chomp.gui.views.editor import ConfigEditor
from chomp.gui.views.broadcast import BroadcastEditor
from chomp.gui.views.zones import ZoneEditor
from chomp.gui.views.settings import SettingsEditor
from chomp.gui.views.programming import ProgrammingCenter
from chomp.gui.views.setup import Setup

STYLE = """
QWidget {
    background: #141a20;
    color: #dce4eb;
    font-size: 13px;
}
QMainWindow {
    background: #10161b;
}
QPushButton {
    background: #29382e;
    border: 1px solid #526b57;
    padding: 9px 16px;
    border-radius: 4px;
    color: #dce8dd;
}
QPushButton:hover {
    background: #405a43;
}
QPushButton:disabled {
    background: #24282d;
    color: #637078;
    border-color: #343b40;
}
QLineEdit, QComboBox, QPlainTextEdit {
    background: #0e1419;
    border: 1px solid #39474f;
    padding: 6px;
    selection-background-color: #45634b;
}
QTableWidget {
    background: #10161b;
    alternate-background-color: #1b242b;
    gridline-color: #2c363e;
    selection-background-color: #38553e;
}
QHeaderView::section {
    background: #29352e;
    color: #b5d9b7;
    padding: 7px;
    border: 1px solid #3b4940;
}
QTabWidget::pane {
    border: 1px solid #39474f;
}
QTabBar::tab {
    background: #202b31;
    padding: 10px 18px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background: #344a38;
    color: #a8e6a3;
}
QProgressBar {
    border: 1px solid #39474f;
    background: #10161b;
    text-align: center;
}
QProgressBar::chunk {
    background: #416b46;
}
"""


def button(text, callback):

    widget = QPushButton(text)
    widget.clicked.connect(callback)
    return widget


def text_panel():

    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    widget.setStyleSheet(
        "font-family: monospace;"
    )
    return widget


class InventoryItem(QTableWidgetItem):
    def __init__(self, value, field):
        super().__init__(str(value))
        self.sort_key = inventory_sort_key(field, value)

    def __lt__(self, other):
        if isinstance(other, InventoryItem):
            return self.sort_key < other.sort_key
        return super().__lt__(other)


class DataBrowser(QWidget):

    def __init__(self, category):

        super().__init__()

        self.category = category

        layout = QVBoxLayout(self)

        self.search = QLineEdit()
        self.search.setPlaceholderText(
            f"Search {category.lower()}..."
        )
        self.search.textChanged.connect(
            self.filter_rows
        )

        self.summary = QLabel()

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)

        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )

        layout.addWidget(self.search)
        layout.addWidget(self.summary)
        layout.addWidget(self.table)

    def reload(self):

        headers, rows = load_csv(self.category)

        headers = [
            field for field in headers
            if field != "raw_hex"
        ]

        self.table.setSortingEnabled(False)
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setRowCount(len(rows))

        self.table.setHorizontalHeaderLabels(
            [field.replace("_", " ").title()
             for field in headers]
        )

        for row_index, row in enumerate(rows):

            for col_index, field in enumerate(headers):

                value = row.get(field, "")

                item = InventoryItem(value, field)

                self.table.setItem(
                    row_index, col_index, item
                )

        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(True)
        self.filter_rows(self.search.text())

    def filter_rows(self, query):

        query = query.casefold().strip()
        visible = 0

        for row in range(self.table.rowCount()):

            match = not query or any(
                query in self.table.item(
                    row, col
                ).text().casefold()

                for col in range(
                    self.table.columnCount()
                )

                if self.table.item(row, col)
            )

            self.table.setRowHidden(row, not match)
            visible += int(match)

        self.summary.setText(
            f"Displaying {visible} of "
            f"{self.table.rowCount()} records"
        )


class MainWindow(QMainWindow):

    def __init__(self):

        super().__init__()

        self.setWindowTitle(
            f"CHOMP v{VERSION} | WolfPack Radio Engineering"
        )

        self.resize(1500, 900)

        self.process = None
        self.current_stage = None
        self.pending_snapshot = None

        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)

        title = QLabel(
            "CHOMP  /  WOLFPACK RADIO ENGINEERING"
        )

        title.setStyleSheet(
            "font-size: 25px;"
            "font-weight: bold;"
            "color: #a8d5a2;"
            "padding: 12px;"
        )

        root.addWidget(title)

        subtitle = QLabel(
            f"v{VERSION}  |  RADTEL RT-860G  |  "
            "NATIVE LINUX  |  VERIFIED SETTINGS + BROADCAST + CHANNELS + ZONES"
        )

        root.addWidget(subtitle)

        toolbar = QHBoxLayout()

        self.read_btn = button(
            "Read Radio", self.read_radio
        )

        self.refresh_btn = button(
            "Refresh Data", self.refresh_all
        )

        self.write_btn = QPushButton(
            "Write Radio [Verified Candidate]"
        )

        self.write_btn.clicked.connect(self.write_trial)
        toolbar.addWidget(self.read_btn)
        toolbar.addWidget(self.refresh_btn)

        toolbar.addWidget(
            button(
                "Discover USB",
                self.discover_usb,
            )
        )

        toolbar.addWidget(self.write_btn)
        toolbar.addStretch()

        root.addLayout(toolbar)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        root.addWidget(self.progress)
        self.write_phase = QLabel("")
        root.addWidget(self.write_phase)
        self.write_phase.hide()
        self.write_started = None
        self.write_timer = QTimer(self)
        self.write_timer.timeout.connect(self.update_write_clock)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        self.dashboard = text_panel()

        self.tabs.addTab(
            self.dashboard, "Dashboard"
        )

        self.browsers = {}

        for category in (
            "Channels", "Zones", "Broadcast"
        ):

            browser = (
                BroadcastEditor()
                if category == "Broadcast"
                else ZoneEditor() if category == "Zones"
                else DataBrowser(category)
            )

            self.browsers[category] = browser
            self.tabs.addTab(browser, category)

        self.build_backup_tab()
        self.build_hex_tab()

        self.diagnostics = text_panel()
        self.tabs.addTab(
            self.diagnostics, "Diagnostics"
        )

        self.console = text_panel()
        self.console.setMaximumBlockCount(10000)

        self.tabs.addTab(
            self.console, "Operations Log"
        )

        self.statusBar().showMessage(
            "CHOMP INITIALIZED | VERIFIED CANDIDATES"
        )

        self.broadcast = self.browsers["Broadcast"]
        self.zones = self.browsers["Zones"]
        self.zones.dirtyChanged.connect(self.configuration_changed)

        self.editor = ConfigEditor()
        self.general = SettingsEditor()
        self.general.dirtyChanged.connect(self.configuration_changed)
        self.general.programRequested.connect(lambda _folder: self.write_candidate())
        self.broadcast.programRequested.connect(lambda _folder: self.write_candidate())
        self.editor.programRequested.connect(lambda _folder: self.write_candidate())
        self.zones.programRequested.connect(lambda _folder: self.write_candidate())
        self.tabs.insertTab(3, self.general, "General Settings")

        self.broadcast.dirtyChanged.connect(
            self.configuration_changed
        )

        self.tabs.insertTab(
            2, self.editor, "Configuration Editor"
        )

        self.editor.dirtyChanged.connect(
            self.configuration_changed
        )

        self.programming = ProgrammingCenter(self)
        self.browsers["Channels"].table.cellDoubleClicked.connect(self.edit_inventory_channel)
        self.tabs.addTab(self.programming, "Programming Center")
        self.tabs.addTab(Setup(self), "Setup")
        self.refresh_all()
        self.update_interlock()

    def edit_inventory_channel(self, row, column):
        if self.process is not None or not self.editor.ready:
            return
        table = self.browsers["Channels"].table
        item = table.item(row, 0)
        if item is None:
            return
        try:
            channel = int(item.text())
            index = next(i for i, record in enumerate(self.editor.working)
                         if int(record["channel"]) == channel)
        except (ValueError, StopIteration):
            return
        self.tabs.setCurrentWidget(self.editor)
        target = self.editor.table.item(index, 1)
        if target is not None:
            self.editor.table.setCurrentItem(target)
            self.editor.table.scrollToItem(target)
            self.editor.table.editItem(target)

    def update_interlock(self):
        import subprocess
        valid, name = verify_provenance()
        available = snapshots()
        if not valid or not available or name != available[0].name:
            self.write_btn.setEnabled(False)
            self.write_phase.setText("WRITE LOCKED — Read Radio to establish a verified baseline")
            self.write_phase.show()
            return
        try:
            result = subprocess.run([sys.executable, str(ROOT / "src/write_next.py"), "--check-gate"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            self.write_btn.setEnabled(False)
            self.write_phase.setText("WRITE LOCKED — transaction gate unavailable")
            self.write_phase.show()
            return
        self.write_btn.setEnabled(result.returncode == 0)
        if result.returncode:
            self.write_phase.setText("WRITE LOCKED — readback or transaction review required")
            self.write_phase.show()

    def configuration_changed(self, dirty):

        title = (
            f"CHOMP v{VERSION} | "
            "WolfPack Radio Engineering"
        )

        self.setWindowTitle(
            title + (
                " *" if (
                    self.editor.dirty
                    or self.broadcast.dirty
                    or self.zones.dirty
                    or self.general.dirty
                ) else ""
            )
        )

    def log(self, message):

        self.console.appendPlainText(message)

    def build_backup_tab(self):

        widget = QWidget()
        layout = QVBoxLayout(widget)

        self.backup_select = QComboBox()

        layout.addWidget(
            QLabel("Select configuration snapshot")
        )

        layout.addWidget(self.backup_select)

        self.load_snapshot_btn = button(
            "Load Snapshot",
            self.load_snapshot
        )

        layout.addWidget(self.load_snapshot_btn)

        layout.addWidget(
            button(
                "Verify SHA-256",
                self.verify_selected,
            )
        )

        self.backup_output = text_panel()

        layout.addWidget(self.backup_output)

        self.tabs.addTab(widget, "Backup Vault")

    def build_hex_tab(self):

        widget = QWidget()
        layout = QVBoxLayout(widget)

        self.hex_region = QComboBox()
        self.hex_region.addItems(REGIONS.keys())

        layout.addWidget(
            QLabel("Inspect selected backup region")
        )

        layout.addWidget(self.hex_region)

        layout.addWidget(
            button(
                "Load Binary",
                self.inspect_hex,
            )
        )

        self.hex_output = text_panel()
        self.hex_output.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.NoWrap
        )

        layout.addWidget(self.hex_output)

        self.tabs.addTab(widget, "Hex Inspector")

    def selected_backup(self):

        path = self.backup_select.currentData()

        if path is None:
            raise RuntimeError(
                "No backup snapshot available"
            )

        return path

    def refresh_all(self, *, adopt_verified=False):

        errors = []

        valid, provenance = verify_provenance()

        for category, browser in self.browsers.items():

            try:
                if valid:
                    if browser in (self.zones, self.broadcast):
                        browser.reload(adopt_verified=adopt_verified)
                    else:
                        browser.reload()
                else:
                    browser.table.setRowCount(0)
                    browser.summary.setText(
                        "Configuration not verified"
                    )
            except Exception as exc:
                errors.append(
                    f"{category}: {exc}"
                )

        try:
            if valid:
                self.general.reload(adopt_verified=adopt_verified)
                self.general.setEnabled(True)
            else:
                self.general.setEnabled(False)
        except Exception as exc:
            self.general.setEnabled(False)
            errors.append(f"General Settings: {exc}")

        self.backup_select.clear()

        for path in snapshots():

            self.backup_select.addItem(
                path.name, path
            )

        self.editor.setEnabled(valid)
        self.zones.setEnabled(valid)
        self.broadcast.setEnabled(valid)
        self.programming.setEnabled(valid)
        if not valid:
            self.write_btn.setEnabled(False)
        self.refresh_dashboard()
        self.refresh_diagnostics()

        if errors:
            self.log("\n".join(errors))

    def refresh_dashboard(self):

        lines = [
            "CHOMP SYSTEM OVERVIEW",
            "=" * 65,
            "",
            f"Application:     {VERSION}",
            "Radio model:     Radtel RT-860G",
            f"Platform:        {platform.system()}",
            f"Python:          {platform.python_version()}",
            "",
            "DECODED CSV CACHE",
            "-" * 65,
        ]

        for category, browser in self.browsers.items():

            lines.append(
                f"{category:<20}"
                f"{browser.table.rowCount():>8,}"
                " records"
            )

        lines.extend([
            "",
            "BACKUP INVENTORY",
            "-" * 65,
            f"Snapshots available: {len(snapshots())}",
            "",
            "Binary integrity: Verify in Backup Vault",
            (
                "Loaded snapshot: "
                + str(verify_provenance()[1])
                if verify_provenance()[0]
                else "Loaded snapshot: UNVERIFIED"
            ),
            "Radio connection: Not established",
            "Radio writes: VERIFIED SETTINGS + BROADCAST + CHANNELS + ZONES",
            "",

        ])

        from chomp.core.bootstrap import fresh_install
        if fresh_install(ROOT):
            lines.extend(["", "FIRST RUN — no radio configuration loaded.",
                          "Connect and power on your RT-860G.",
                          "Select Discover USB, then Read Radio.",
                          "Programming remains locked until a verified baseline exists."])
        self.dashboard.setPlainText(
            "\n".join(lines)
        )

    def discover_usb(self):
        import os
        from PySide6.QtWidgets import QMessageBox

        self.statusBar().showMessage("Scanning USB adapters...")

        try:
            adapters = [
                adapter for adapter in serial_adapters()
                if "USB VID:PID=" in adapter["hardware"].upper()
                or adapter["device"].startswith(
                    ("/dev/ttyUSB", "/dev/ttyACM")
                )
            ]

            self.refresh_diagnostics()

            if not adapters:
                self.statusBar().showMessage(
                    "USB DISCOVERY | No adapters detected"
                )
                QMessageBox.warning(
                    self,
                    "USB Discovery",
                    "No USB serial adapters detected.\n\n"
                    "Check the programming cable and USB connection."
                )
                return

            lines = [
                f"USB adapters detected: {len(adapters)}",
                ""
            ]

            for adapter in adapters:
                device = adapter["device"]
                accessible = os.access(
                    device, os.R_OK | os.W_OK
                )

                lines.extend([
                    f"Device: {device}",
                    f"Description: {adapter['description']}",
                    f"Hardware: {adapter['hardware']}",
                    "Permissions: " + (
                        "Read/Write available"
                        if accessible else "ACCESS DENIED"
                    ),
                    ""
                ])

            lines.extend([
                "Radio handshake: NOT TESTED",
                "",
                "Discovery does not open the serial port."
            ])

            if len(adapters) == 1:
                device = adapters[0]["device"]
                lines.append(
                    "Configured programming port: "
                    + os.environ.get("CHOMP_PORT", "/dev/ttyUSB0")
                )

            self.statusBar().showMessage(
                f"USB DISCOVERY | {len(adapters)} adapter(s) detected"
            )

            QMessageBox.information(
                self,
                "USB Discovery Complete",
                "\n".join(lines)
            )

        except Exception as exc:
            self.statusBar().showMessage(
                "USB DISCOVERY | FAILED"
            )
            QMessageBox.critical(
                self, "USB Discovery Failed", str(exc)
            )

    def refresh_diagnostics(self):

        lines = [
            "SERIAL ADAPTER DISCOVERY",
            "=" * 65,
        ]

        for adapter in serial_adapters():

            lines.extend([
                "",
                f"Device:      {adapter['device']}",
                f"Description: {adapter['description']}",
                f"Hardware:    {adapter['hardware']}",
                f"Serial:      {adapter['serial']}",
            ])

        lines.extend([
            "",
            "Discovery does not open a serial port.",
        ])

        self.diagnostics.setPlainText(
            "\n".join(lines)
        )

    def verify_selected(self):

        try:

            results = verify_snapshot(
                self.selected_backup()
            )

            lines = [
                "BACKUP INTEGRITY REPORT",
                "=" * 65,
            ]

            for region, size, state in results:

                lines.append(
                    f"{region:<18}"
                    f"{size:>10,} bytes  {state}"
                )

            passed = all(
                state == "VERIFIED"
                for _, _, state in results
            )

            lines.extend([
                "",
                "RESULT: "
                + ("PASS" if passed else "FAIL"),
            ])

            self.backup_output.setPlainText(
                "\n".join(lines)
            )

        except Exception as exc:

            QMessageBox.warning(
                self, "Backup Error", str(exc)
            )

    def inspect_hex(self):

        try:

            path = (
                self.selected_backup()
                / f"{self.hex_region.currentText()}.bin"
            )

            data = path.read_bytes()

            self.hex_output.setPlainText(
                f"FILE: {path.name}\n"
                f"SIZE: {len(data):,} bytes\n\n"
                + hexdump(data)
            )

        except Exception as exc:

            QMessageBox.warning(
                self, "Binary Error", str(exc)
            )

    def write_trial(self):
        self.write_candidate(None)

    def write_candidate(self, folder=None):
        if self.process is not None:
            return
        import json
        from pathlib import Path
        if folder is None:
            self.tabs.setCurrentWidget(self.programming)
            self.programming.build()
            return
        if not folder:
            return
        try:
            report = json.loads((Path(folder) / "verification.json").read_text())
            import subprocess
            result = subprocess.run([sys.executable, str(ROOT / "src/verify_next.py"), folder], capture_output=True, text=True, timeout=30, check=True)
            verified = json.loads(result.stdout)
            digest = report["candidate_sha256"]
            if verified.get("verified") is not True or verified.get("candidate_sha256") != digest:
                raise ValueError("Independent verification failed")
            valid, loaded = verify_provenance()
            available = snapshots()
            if not valid or not available or report["source_snapshot"] != loaded or loaded != available[0].name:
                raise ValueError("Stale candidate — Read Radio and rebuild from the latest snapshot")
            gate_result = subprocess.run([sys.executable, str(ROOT / "src/write_next.py"), "--check-gate"], capture_output=True, text=True, timeout=30)
            if gate_result.returncode:
                raise ValueError(gate_result.stdout.strip() or "Transaction review required")
            captured = self.programming.capture()
            if captured != (loaded, {k:v for k,v in report["intent"].items() if v}, (Path(folder) / "radio_config.bin").read_bytes()):
                raise ValueError("Candidate does not include all live changes — use Programming Center Build & Verify")
            details = "Source snapshot: " + loaded + "\n" + json.dumps(report["intent"], indent=2)
        except Exception as exc:
            QMessageBox.warning(self, "Candidate unavailable", str(exc))
            return
        if QMessageBox.question(self, "Authorize physical programming", "All 184 blocks will be transmitted. Only independently verified settings, broadcast presets, existing channel fields and zone edits are supported. All live editor changes must match the displayed candidate. Keep radio powered and connected.\n" + details + "\nSHA256: " + digest + "\nProceed?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            if self.programming.capture() != captured:
                raise ValueError("Workspace changed after review — rebuild required")
        except Exception as exc:
            QMessageBox.warning(self, "Candidate unavailable", str(exc))
            return
        self.authorized_capture = captured
        self.authorized_working = self.working_state()
        self.console.clear()
        self.progress.setRange(0,0)
        self.write_started = time.monotonic()
        self.write_phase_text = "Starting candidate validation"
        self.write_phase.show()
        self.update_write_clock()
        self.write_timer.start(250)
        self.tabs.setCurrentWidget(self.console)
        self.read_btn.setEnabled(False)
        self.write_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.write_btn.setEnabled(False)
        self.tabs.setEnabled(False)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.consume_output)
        self.process.finished.connect(lambda code, status: self.trial_finished(code if status == QProcess.ExitStatus.NormalExit else -1))
        self.process.errorOccurred.connect(lambda error: self.trial_finished(-1) if error == QProcess.ProcessError.FailedToStart else None)
        self.process.start(sys.executable, ["-u", str(ROOT / "src/write_next.py"), folder, "--approve-sha256", digest])
        self.statusBar().showMessage("PHYSICAL PROGRAMMING IN PROGRESS")

    def working_state(self):
        from copy import deepcopy
        return deepcopy(tuple((e.snapshot, e.working) for e in
                              (self.general, self.editor, self.zones, self.broadcast)))

    def update_write_clock(self):
        if self.write_started is not None:
            elapsed = int(time.monotonic() - self.write_started)
            self.write_phase.setText(f"{self.write_phase_text}  |  Elapsed {elapsed//60:02d}:{elapsed%60:02d}")

    def trial_finished(self, code):
        if self.process is None:
            return
        self.consume_output()
        self.process.deleteLater()
        self.process = None
        self.tabs.setEnabled(True)
        self.read_btn.setEnabled(True)
        self.refresh_btn.setEnabled(True)
        self.write_btn.setText("Write Radio [Verified Candidate]")
        self.update_interlock()
        self.write_timer.stop()
        message = ("184/184 acknowledged; END sent. Allow automatic reboot, then Read Radio for verification." if code == 2 else "Programming incomplete or uncertain. Inspect journal; do not retry.")
        self.write_phase_text = "Transmission complete — readback pending" if code == 2 else "Stopped — inspect Operations Log"
        if code == 3:
            message = "Programming aborted before any programming blocks were sent. Read Radio and rebuild candidate."
            self.write_phase_text = "Safe prewrite abort — no programming blocks sent"
        self.update_write_clock()
        self.write_started = None
        self.progress.setRange(0,184)
        self.progress.setValue(184 if code == 2 else 0)
        self.progress.setFormat("Transmission complete — not verified" if code == 2 else "Stopped")
        if code == 0:
            message = "PHYSICAL READBACK VERIFIED — transaction reconciled"
            self.write_phase_text = message
            self.write_phase.setText(message)
            self.progress.setRange(0,184)
            self.progress.setValue(184)
            self.progress.setFormat("Programming verified")
            match = re.findall(r'"snapshot": "(20\d{6}T\d{6}_\d{6}Z)"', self.console.toPlainText())
            if match:
                try:
                    from chomp.core.next_image import snapshot
                    captured = self.authorized_capture
                    verify_adoption(self.authorized_working, self.working_state(),
                                    captured[2], snapshot(ROOT, match[-1]))
                    self.pending_adoption = (match[-1], captured)
                    self.tabs.setEnabled(False)
                    self.start_decode(ROOT / "backups" / match[-1])
                except Exception as exc:
                    self.pending_adoption = None
                    self.tabs.setEnabled(True)
                    message += " — editor refresh blocked: " + str(exc)
            else:
                message += " — snapshot missing; manual refresh required"
        self.statusBar().showMessage(message)
        QMessageBox.information(self, "Programming result", message)

    def read_radio(self):

        if self.process is not None:
            return

        if not (
            self.editor.guard_unsaved()
            and self.broadcast.guard_unsaved()
            and self.zones.guard_unsaved()
            and self.general.guard_unsaved()
        ):
            return

        self.write_phase.hide()
        self.progress.setFormat("%p%")
        script = ROOT / "src" / "extraction.py"

        if not script.is_file():

            QMessageBox.warning(
                self,
                "Extraction unavailable",
                f"Missing extraction script:\n{script}",
            )
            return

        confirmation = QMessageBox.question(
            self,
            "Read Radio",
            "Connect the RT-860G programming cable "
            "and ensure the radio is ready.\n\n"
            "Run the existing read-only extraction "
            "engine?",
        )

        if confirmation != QMessageBox.StandardButton.Yes:
            return

        self.editor.setEnabled(False)
        self.broadcast.setEnabled(False)
        self.zones.setEnabled(False)
        self.general.setEnabled(False)
        self.before_read = set(snapshots())
        self.current_stage = "extract"
        self.load_snapshot_btn.setEnabled(False)

        self.console.clear()
        self.tabs.setCurrentWidget(self.console)

        self.read_btn.setEnabled(False)
        self.write_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)

        self.progress.setRange(0, 0)

        self.log(
            "[CHOMP] Starting radio extraction..."
        )

        self.process = QProcess(self)

        self.process.setWorkingDirectory(
            str(ROOT)
        )

        self.process.setProcessChannelMode(
            QProcess.ProcessChannelMode.MergedChannels
        )

        self.process.readyReadStandardOutput.connect(
            self.consume_output
        )

        self.process.finished.connect(
            self.read_finished
        )

        self.process.errorOccurred.connect(
            self.process_error
        )

        self.process.start(
            sys.executable,
            ["-u", str(script)],
        )

        self.statusBar().showMessage(
            "RADIO EXTRACTION IN PROGRESS"
        )

    def consume_output(self):

        if self.process is None:
            return

        output = bytes(
            self.process.readAllStandardOutput()
        ).decode("utf-8", errors="replace")

        self.console.moveCursor(
            self.console.textCursor().MoveOperation.End
        )

        self.console.insertPlainText(output)

        self.console.ensureCursorVisible()
        if self.write_started is not None:
            log_text = re.sub(r"^\[PASS\] Block .*? \| (\d+/184) .*?$", r"[READBACK] \1", self.console.toPlainText(), flags=re.M)
            events = re.findall(r"^\[(PHASE|PRECHECK|ACK|READBACK)\] ([^\n]+)\n", log_text, re.M)
            if events:
                kind, value = events[-1]
                if kind == "PHASE":
                    self.write_phase_text = value
                    self.progress.setRange(0,0)
                else:
                    count = int(value.split('/')[0])
                    phase = {"PRECHECK": "Preflight read", "ACK": "Programming ACK", "READBACK": "Physical readback"}[kind]
                    self.write_phase_text = f"{phase}: {count}/184"
                    self.progress.setRange(0,184)
                    self.progress.setValue(count)
                    self.progress.setFormat(f"{phase}: %v/184 (%p%)")
                self.update_write_clock()

    def process_error(self, error):

        if self.process is None:
            return

        self.log(
            "[ERROR] " + self.process.errorString()
        )

        if error == QProcess.ProcessError.FailedToStart:
            if self.current_stage == "decode":
                self.decode_finished(False)
            else:
                self.complete_process(False)

    def read_finished(self, code, exit_status):

        self.consume_output()

        success = (
            code == 0
            and exit_status
            == QProcess.ExitStatus.NormalExit
        )

        if self.current_stage == "decode":
            self.decode_finished(success)
        else:
            self.complete_process(success)

    def complete_process(self, success):

        if self.process is not None:

            self.process.deleteLater()
            self.process = None

        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        self.editor.setEnabled(True)
        self.broadcast.setEnabled(True)
        self.zones.setEnabled(True)
        self.general.setEnabled(True)
        self.read_btn.setEnabled(True)
        self.refresh_btn.setEnabled(True)

        new_paths = set(snapshots()) - self.before_read

        verified = False

        if success and len(new_paths) == 1:

            try:

                path = new_paths.pop()

                results = verify_snapshot(path)

                verified = all(
                    state == "VERIFIED"
                    for _, _, state in results
                )

                if verified:

                    self.log(
                        f"[PASS] Verified new snapshot: "
                        f"{path.name}"
                    )

            except Exception as exc:

                self.log(
                    f"[ERROR] Snapshot validation: {exc}"
                )

        if verified:

            self.start_decode(path)
            return

        self.load_snapshot_btn.setEnabled(True)
        self.refresh_all()
        self.update_interlock()

        if verified:

            self.progress.setValue(100)

            self.statusBar().showMessage(
                "EXTRACTION COMPLETE | BACKUP VERIFIED"
            )

            self.log(
                "[INFO] Channel tables still display "
                "existing decoded CSV cache."
            )

            self.log(
                "[INFO] New snapshot available "
                "in Backup Vault."
            )

        else:

            self.statusBar().showMessage(
                "EXTRACTION NOT VERIFIED"
            )

            self.log(
                "[FAIL] No uniquely verified new backup."
            )

    def load_snapshot(self):

        if self.process is not None:
            return

        if not (
            self.editor.guard_unsaved()
            and self.broadcast.guard_unsaved()
            and self.zones.guard_unsaved()
            and self.general.guard_unsaved()
        ):
            return

        try:
            path = self.selected_backup()

            self.console.clear()
            self.start_decode(path)

        except Exception as exc:
            QMessageBox.warning(
                self,
                "Snapshot Error",
                str(exc)
            )

    def start_decode(self, path):

        self.editor.setEnabled(False)
        self.broadcast.setEnabled(False)
        self.zones.setEnabled(False)
        self.general.setEnabled(False)
        self.current_stage = "decode"
        self.pending_snapshot = path

        self.read_btn.setEnabled(False)
        self.write_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.load_snapshot_btn.setEnabled(False)

        self.progress.setRange(0, 0)
        self.tabs.setCurrentWidget(self.console)

        self.log(
            f"[CHOMP] Decoding snapshot: {path.name}"
        )

        self.process = QProcess(self)

        self.process.setWorkingDirectory(
            str(ROOT)
        )

        self.process.setProcessChannelMode(
            QProcess.ProcessChannelMode.MergedChannels
        )

        self.process.readyReadStandardOutput.connect(
            self.consume_output
        )

        self.process.finished.connect(
            self.read_finished
        )

        self.process.errorOccurred.connect(
            self.process_error
        )

        self.process.start(
            sys.executable,
            [
                "-u",
                "-m",
                "chomp.core.pipeline",
                "--backup",
                str(path),
            ],
        )

        self.statusBar().showMessage(
            "DECODING CONFIGURATION"
        )

    def decode_finished(self, success):

        if self.process is not None:
            self.process.deleteLater()
            self.process = None

        valid, provenance = verify_provenance()

        verified = (
            success
            and valid
            and self.pending_snapshot is not None
            and provenance == self.pending_snapshot.name
        )

        self.progress.setRange(0, 100)
        self.progress.setValue(
            100 if verified else 0
        )

        self.read_btn.setEnabled(True)
        self.refresh_btn.setEnabled(True)
        self.load_snapshot_btn.setEnabled(True)

        adoption = getattr(self, "pending_adoption", None)
        self.pending_adoption = None
        adopt_verified = False
        if adoption is not None and verified:
            try:
                from chomp.core.next_image import snapshot
                name, captured = adoption
                if name != provenance:
                    raise ValueError("Unexpected decoded snapshot")
                verify_adoption(self.authorized_working, self.working_state(),
                                captured[2], snapshot(ROOT, name))
                adopt_verified = True
            except Exception as exc:
                verified = False
                self.log("[FAIL] Verified adoption blocked: " + str(exc))
        self.tabs.setEnabled(True)
        self.current_stage = None
        self.pending_snapshot = None

        self.editor.setEnabled(True)
        self.broadcast.setEnabled(True)
        self.zones.setEnabled(True)
        self.general.setEnabled(True)
        if adoption is None or adopt_verified:
            self.refresh_all(adopt_verified=adopt_verified)
        self.update_interlock()

        if verified:

            self.log(
                "[PASS] Configuration loaded: "
                + provenance
            )

            self.statusBar().showMessage(
                "CONFIGURATION LOADED | VERIFIED"
            )

            if self.editor.load_snapshot(adopt_verified=adopt_verified):
                self.tabs.setCurrentWidget(self.editor)
            else:
                self.log(
                    "[WARN] Editor retained prior workspace"
                )
                self.tabs.setCurrentIndex(1)

        else:

            for browser in self.browsers.values():
                browser.table.setRowCount(0)
                browser.summary.setText(
                    "Configuration load failed"
                )

            self.log(
                "[FAIL] Configuration decode failed"
            )

            self.statusBar().showMessage(
                "CONFIGURATION LOAD FAILED"
            )

    def closeEvent(self, event):

        if self.process is not None:

            QMessageBox.information(
                self,
                "Operation in progress",
                "Wait for radio extraction to finish "
                "before closing CHOMP.",
            )

            event.ignore()
            return

        if not (
            self.editor.guard_unsaved()
            and self.broadcast.guard_unsaved()
            and self.zones.guard_unsaved()
            and self.general.guard_unsaved()
        ):
            event.ignore()
            return

        event.accept()


def main():

    app = QApplication(sys.argv)
    app.setApplicationName("CHOMP")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)

    from chomp.core.bootstrap import initialize_runtime
    initialize_runtime(ROOT)
    window = MainWindow()
    window.show()

    return app.exec()
