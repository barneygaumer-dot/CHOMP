<div align="center">
  <img src="assets/chomp-logo.png" alt="CHOMP — Compact Ham Optimization Mobile Programmer" width="900">

  **Configure. Verify. Program. Prove.**

  ![Status](https://img.shields.io/badge/status-developer%20alpha-orange)
  ![Platform](https://img.shields.io/badge/platform-Linux-blue)
  ![Python](https://img.shields.io/badge/Python-3.12-blue)
  ![GUI](https://img.shields.io/badge/GUI-PySide6-green)
  ![Radio](https://img.shields.io/badge/radio-RT--860G-brightgreen)

  **WolfPack Radio Engineering**
</div>

## 📻 Supported Radio Hardware

> [!IMPORTANT]
> **CHOMP currently supports ONLY the Radtel RT-860G.**
>
> Do not attempt to program other radio models with this release.
> Compatibility with other models or firmware revisions is not guaranteed.

| Manufacturer | Model | Support Status |
|---|---|---|
| Radtel | **RT-860G** | 🟢 Supported — Developer Alpha |
| Baofeng | UV-5R | 🟡 Future development target |
| Other manufacturers | TBD | ⚪ Under consideration |

### Future Radio Support

WolfPack Radio Engineering intends to explore support for additional
radio manufacturers and models, including the popular Baofeng UV-5R.

Additional radio support will depend on protocol research, hardware
availability, independent verification and successful physical
readback testing.

No additional radio compatibility is currently claimed.

---

## Radio programming with evidence, not guesswork

CHOMP is a native Linux desktop application for reading, editing, validating and programming the Radtel RT-860G. Its design prioritizes preservation of unknown configuration bytes, independent verification of intended changes and physical readback after programming.

> **Developer alpha:** The private development baseline has undergone hardware testing on one RT-860G. The public distribution is still undergoing clean-install, portability and licensing review. Do not use it as your only means of recovering a radio.

## Capabilities

| Capability | Current scope |
|---|---|
| USB discovery | Adapter enumeration and visible discovery feedback; not a radio handshake |
| Backup vault | Configuration snapshots and SHA-256 integrity records |
| Channels | Inventory; editing existing channel names, frequencies and tones |
| Zones | Names and membership editing |
| General settings | Selected mapped audio, display and squelch settings |
| Broadcast | Broadcast memory editing; advanced fields have limited hardware validation |
| Candidate generation | Unified edits across supported regions |
| Verification | Independent candidate checks and protected-byte comparisons |
| Programming | Gated write, transaction journal and automatic readback |
| Diagnostics | Hex inspection, operation logs and serial discovery |

## Compatibility

Development target: Ubuntu 24.04, Python 3.12, PySide6 and pySerial. The tested cable uses an FTDI FT232R USB UART (VID:PID `0403:6001`). Other cables, firmware revisions, radio models and operating systems are not qualified. Dynamic multi-adapter selection is planned, not yet delivered.

## Installation

After the public repository is published:

```bash
git clone https://github.com/barneygaumer-dot/CHOMP.git
cd CHOMP
sudo apt install python3-venv
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p backups candidates configurations transactions recon simulations
chmod 700 backups candidates configurations transactions recon simulations
.venv/bin/python -m chomp
```

If serial access is denied on Ubuntu, check your group membership and device permissions. Where the device is owned by `dialout`, use `sudo usermod -aG dialout "$USER"`, then log out and back in. Do not run the GUI as root or make serial devices world-writable.

```bash
.venv/bin/python -m serial.tools.list_ports -v
```

The current baseline normally uses `/dev/ttyUSB0`. Discovery does not select a different programming port. Verify that the intended radio cable is the device at that path before any physical operation; disconnect unrelated serial adapters if necessary.

## Operational workflow

```mermaid
flowchart TD
    A[Discover USB and confirm device] --> B[Read radio and preserve baseline]
    B --> C[Edit supported fields]
    C --> D[Build candidate]
    D --> E[Independent verification]
    E --> F{Verification and preflight pass?}
    F -->|No| G[Stop and investigate]
    F -->|Yes| H[Operator-authorized programming]
    H --> I[Physical readback]
    I --> J{Exact candidate match?}
    J -->|Yes| K[Verified transaction]
    J -->|No| L[Stop and reconcile]
```

Start with read-only extraction. Keep an independent backup and confirm that the vendor recovery workflow is available before attempting a write. Never disconnect power or the programming cable during programming. If verification fails or a transaction is unresolved, investigate before attempting another write.

## Configuration architecture

| Region | Bytes | Structure |
|---|---:|---|
| General configuration | 4,096 | Mapped settings and preserved data |
| Channels | 49,152 | 1,024 × 48-byte records |
| Zones | 131,072 | 256 × 512-byte records |
| Broadcast | 4,096 | 128 × 32-byte records |
| **Total** | **188,416** | Configuration regions, not full firmware |

The architecture separates GUI intent, binary encoding, independent verification and physical transport. Unknown fields should remain unchanged. A successful transport acknowledgement alone is not proof of a correct programmed image.

## Development and roadmap

- Dynamic serial port selection and stable device identity (CHOMP-018).
- Remove historical private snapshot dependencies and add synthetic fixtures.
- Expand clean-install, offline regression and hardware compatibility testing.
- Publish sanitized screenshots and additional operator documentation.
- Expand editable fields only after evidence and verification are available.

Some existing tests depend on private development fixtures; the public test suite is not yet self-contained. Do not run live hardware tests as a general test suite.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and [CHANGELOG.md](CHANGELOG.md). Never upload private radio snapshots, serial identifiers, credentials or vendor binaries to issues or pull requests.

## License and independence

Apache-2.0 is the proposed license for original CHOMP code, subject to completion of the publication and rights review. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Third-party dependencies retain their own licenses. CHOMP is an independent project, not endorsed by Radtel or CHIRP.

See [DISCLAIMER.md](DISCLAIMER.md) for hardware and regulatory limitations.
