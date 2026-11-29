"""CHOMP configuration comparison and binary candidate inspector."""

import csv
import json
import hashlib

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QPlainTextEdit,
    QMessageBox,
    QTabWidget,
)

from chomp.core.backend import ROOT, verify_snapshot

from chomp.core.provenance import verify_provenance

from chomp.core.serializer import (
    create_candidate,
    serialize_database,
    byte_diff,
    ALL_FIELDS,
)


class CandidateDialog(QDialog):

    def __init__(self, editor):

        super().__init__(editor)

        self.editor = editor
        self.output = None

        self.setWindowTitle(
            "CHOMP | Configuration Comparison"
        )

        self.resize(1050, 700)

        layout = QVBoxLayout(self)

        self.status = QLabel(
            "OFFLINE CANDIDATE | RADIO WRITES LOCKED"
        )

        layout.addWidget(self.status)

        self.tabs = QTabWidget()

        self.summary = QPlainTextEdit()
        self.changes = QPlainTextEdit()
        self.binary = QPlainTextEdit()

        for widget in (
            self.summary,
            self.changes,
            self.binary,
        ):
            widget.setReadOnly(True)
            widget.setStyleSheet("font-family: monospace;")

        self.tabs.addTab(self.summary, "Summary")
        self.tabs.addTab(self.changes, "Field Changes")
        self.tabs.addTab(self.binary, "Binary Diff")

        layout.addWidget(self.tabs)

        toolbar = QHBoxLayout()

        self.build_btn = QPushButton("Build Candidate")
        self.build_btn.clicked.connect(self.build)

        self.verify_btn = QPushButton("Independent Verification")
        self.verify_btn.clicked.connect(self.verify)
        self.verify_btn.setEnabled(False)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)

        toolbar.addWidget(self.build_btn)
        toolbar.addWidget(self.verify_btn)
        self.live_btn = QPushButton("Build & Verify Channel Candidate")
        self.live_btn.clicked.connect(self.build_live)
        toolbar.addWidget(self.live_btn)
        toolbar.addStretch()
        toolbar.addWidget(close_btn)

        layout.addLayout(toolbar)

        try:
            self.preview()
        except Exception as exc:
            self.status.setText("CANDIDATE BLOCKED")
            self.summary.setPlainText(str(exc))
            self.build_btn.setEnabled(False)
            self.live_btn.setEnabled(False)

    def source_data(self):

        valid, snapshot = verify_provenance()

        if not valid:
            raise RuntimeError(str(snapshot))

        if snapshot != self.editor.snapshot:
            raise RuntimeError("Workspace provenance mismatch")

        path = ROOT / "backups" / snapshot

        results = verify_snapshot(path)

        if not all(
            state == "VERIFIED"
            for _, _, state in results
        ):
            raise RuntimeError("Source integrity failure")

        csv_path = (
            ROOT / "recon" / "decoded_channels_v032.csv"
        )

        with csv_path.open(
            newline="", encoding="utf-8"
        ) as handle:

            original = [
                {key: row[key] for key in ALL_FIELDS}
                for row in csv.DictReader(handle)
            ]

        if original != self.editor.original:
            raise RuntimeError("Original workspace mismatch")

        return (
            path,
            original,
            [dict(row) for row in self.editor.working]
        )

    def preview(self):

        path, original, edited = self.source_data()

        data = (path / "channels.bin").read_bytes()

        candidate, changes = serialize_database(
            data,
            original,
            edited,
        )

        diff = byte_diff(data, candidate)

        self.summary.setPlainText(
            "\n".join([
                "CHOMP CANDIDATE PREVIEW",
                "=" * 65,
                "",
                f"Snapshot:          {path.name}",
                f"Channels:          {len(edited)}",
                f"Binary size:       {len(candidate):,} bytes",
                f"Changed fields:    {len(changes)}",
                f"Changed bytes:     {len(diff)}",
                f"Preserved bytes:   {len(data)-len(diff):,}",
                "",
                "SOURCE SHA256",
                hashlib.sha256(data).hexdigest(),
                "",
                "CANDIDATE SHA256",
                hashlib.sha256(candidate).hexdigest(),
                "",
                "Radio communication: NONE",
                "Radio write authorization: LOCKED",
            ])
        )

        lines = [
            f"{'CH':>4}  {'FIELD':<16} "
            f"{'ORIGINAL':<20} {'MODIFIED'}",
            "-" * 75,
        ]

        for change in changes:

            lines.append(
                f"{change['channel']:>4}  "
                f"{change['field']:<16} "
                f"{change['old_value']:<20} "
                f"{change['new_value']}"
            )

        if not changes:
            lines.append("No configuration changes")

        self.changes.setPlainText("\n".join(lines))

        lines = [
            "ABS OFFSET   CH    FIELD OFFSET    BEFORE    AFTER",
            "-" * 65,
        ]

        for item in diff:

            lines.append(
                f"0x{item['offset']:06X}   "
                f"{item['channel']:>4}    "
                f"0x{item['record_offset']:02X}             "
                f"{item['before']}        "
                f"{item['after']}"
            )

        if not diff:
            lines.append("No binary differences")

        self.binary.setPlainText("\n".join(lines))

        self.status.setText(
            f"PREVIEW READY | {len(diff)} MODIFIED BYTES"
        )

    def build_live(self):
        try:
            import subprocess, sys
            from chomp.core.next_image import publish
            path, original, edited = self.source_data()
            data = (path / "channels.bin").read_bytes()
            expected, changes = serialize_database(data, original, edited)
            intent = {}
            for c in changes:
                intent.setdefault(str(c["channel"]), {})[c["field"]] = c["new_value"]
            target, report = publish(ROOT, path.name, {"channels": intent})
            if (target / "radio_config.bin").read_bytes()[4096:53248] != expected:
                raise ValueError("Regional candidate mismatch")
            result = subprocess.run([sys.executable, str(ROOT / "src/verify_next.py"), str(target)], capture_output=True, text=True, timeout=30, check=True)
            verified = json.loads(result.stdout)
            if verified.get("verified") is not True or verified.get("candidate_sha256") != report["candidate_sha256"]:
                raise ValueError("Independent verification failed")
            self.summary.appendPlainText(result.stdout)
            if QMessageBox.question(self, "Verified candidate", json.dumps(intent, indent=2)+"\nContinue to physical programming authorization?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                self.accept()
                self.editor.programRequested.emit(str(target))
        except Exception as exc:
            QMessageBox.warning(self, "Channel candidate blocked", str(exc))

    def build(self):

        try:

            path, original, edited = self.source_data()

            self.output, report = create_candidate(
                path,
                original,
                edited,
            )

            self.summary.appendPlainText(
                "\nCANDIDATE SAVED\n"
                + str(self.output)
            )

            self.status.setText(
                "CANDIDATE BUILT | RADIO WRITES LOCKED"
            )

            self.verify_btn.setEnabled(True)
            self.build_btn.setEnabled(False)

        except Exception as exc:

            QMessageBox.warning(
                self, "Build Blocked", str(exc)
            )

    def verify(self):

        try:

            from chomp.core.verifier import verify_candidate

            path, original, edited = self.source_data()

            old = {row["channel"]: row for row in original}

            expected = {
                (int(row["channel"]), field): value
                for row in edited
                for field, value in row.items()
                if field != "channel"
                and value != old[row["channel"]][field]
            }

            results = verify_candidate(
                self.output,
                expected_changes=expected
            )

            self.summary.appendPlainText(
                "\nINDEPENDENT VERIFICATION\n"
                + "=" * 60
                + "\n"
                + "\n".join(results)
            )

            self.status.setText(
                "CANDIDATE VALIDATED | RADIO WRITES LOCKED"
            )

            self.tabs.setCurrentWidget(self.summary)

        except Exception as exc:

            self.status.setText("VERIFICATION FAILED")

            QMessageBox.warning(
                self, "Verification Failed", str(exc)
            )
