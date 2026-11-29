"""CHOMP v0.4.7 - Offline broadcast binary encoder."""

from pathlib import Path
from decimal import Decimal

RECORD_SIZE = 32
PRESET_COUNT = 128
DATABASE_SIZE = RECORD_SIZE * PRESET_COUNT

BANDS = {
    0: ("FM Broadcast", 64000000, 108000000, 10000),
    1: ("Shortwave", 2000000, 30000000, 1000),
    2: ("Mediumwave", 520000, 1710000, 1000),
    3: ("Longwave", 153000, 279000, 1000),
}

MODES = ("FM", "AM", "LSB", "USB", "CW")

STEPS = (
    "1K", "5K", "10", "50K",
    "100K", "500K", "1M", "9K",
)

BANDWIDTHS = (
    "0.5 K", "1.0 K", "1.2 K",
    "2.2 K", "3.0 K", "4.0 K",
)

ATTENUATION = ("AGC", "0") + tuple(
    str(-i) for i in range(1, 38)
)

EMPTY_RECORD = bytes([0xFF]) * RECORD_SIZE


def integer(value, field):
    number = Decimal(str(value))

    if not number.is_finite():
        raise ValueError(f"{field}: invalid number")

    if number != number.to_integral_value():
        raise ValueError(f"{field}: integer required")

    return int(number)


def read_database(path):
    data = Path(path).read_bytes()

    if len(data) != DATABASE_SIZE:
        raise ValueError("Invalid broadcast database size")

    return data


def decode_record(record, preset):
    if len(record) != RECORD_SIZE:
        raise ValueError("Invalid record size")

    if record[9] != 1:
        return {
            "preset": preset,
            "active": False,
            "raw_hex": record.hex(),
        }

    band = record[0]

    if band not in BANDS:
        raise ValueError(f"Preset {preset}: unknown band")

    frequency_raw = int.from_bytes(
        record[7:9], "little"
    )

    name = record[16:32].rstrip(b"\xff")

    return {
        "preset": preset,
        "active": True,
        "band_index": band,
        "mode_index": record[1],
        "step_index": record[2],
        "bandwidth_index": record[3],
        "attenuation_index": record[4],
        "bfo": int.from_bytes(
            record[5:7], "little"
        ) - 32768,
        "frequency_hz": frequency_raw * BANDS[band][3],
        "name": name.decode("gbk").replace("\x00", ""),
        "raw_hex": record.hex(),
    }


def decode_database(data):
    if len(data) != DATABASE_SIZE:
        raise ValueError("Invalid database size")

    return [
        decode_record(
            data[i:i + RECORD_SIZE],
            i // RECORD_SIZE + 1,
        )
        for i in range(0, DATABASE_SIZE, RECORD_SIZE)
    ]


def encode_record(original, changes):
    if len(original) != RECORD_SIZE:
        raise ValueError("Invalid original record")

    b = bytearray(original)

    allowed = {
        "active", "band_index", "mode_index",
        "step_index", "bandwidth_index",
        "attenuation_index", "bfo",
        "frequency_hz", "name",
    }

    unknown = set(changes) - allowed

    if unknown:
        raise ValueError(f"Unknown fields: {unknown}")

    if "active" in changes:
        if not isinstance(changes["active"], bool):
            raise ValueError("Active must be Boolean")

    if changes.get("active") is False:

        if original[9] != 1 and original != EMPTY_RECORD:
            raise ValueError(
                "Cannot delete undocumented inactive record"
            )

        if set(changes) != {"active"}:
            raise ValueError(
                "Delete cannot be combined with other edits"
            )

        return EMPTY_RECORD

    if original[9] != 1:
        if original != EMPTY_RECORD:
            raise ValueError("Unknown inactive record format")

        required = allowed - {"active"}

        if not required.issubset(changes):
            raise ValueError(
                "New presets require all configuration fields"
            )

    fields = {
        "band_index": (0, 3),
        "mode_index": (1, 4),
        "step_index": (2, 7),
        "bandwidth_index": (3, 5),
        "attenuation_index": (4, 38),
    }

    for field, (offset, maximum) in fields.items():
        if field in changes:
            value = integer(changes[field], field)

            if not 0 <= value <= maximum:
                raise ValueError(f"{field}: out of range")

            b[offset] = value

    band = b[0]

    if band not in BANDS:
        raise ValueError("Unsupported receiver band")

    if b[1] >= len(MODES):
        raise ValueError("Unsupported modulation")

    if band == 0 and b[1] != 0:
        raise ValueError("FM broadcast requires FM mode")

    if band != 0 and b[1] == 0:
        raise ValueError("Select AM, LSB, USB or CW")

    if "band_index" in changes:
        if b[0] != original[0]:
            if "frequency_hz" not in changes:
                raise ValueError(
                    "Band changes require explicit frequency"
                )

    if "frequency_hz" in changes:
        hz = integer(
            changes["frequency_hz"], "frequency_hz"
        )

        _, minimum, maximum, scale = BANDS[band]

        if not minimum <= hz <= maximum:
            raise ValueError("Frequency outside band limits")

        if hz % scale:
            raise ValueError(
                f"Frequency must align to {scale} Hz"
            )

        b[7:9] = (hz // scale).to_bytes(2, "little")

    if "bfo" in changes:
        value = integer(changes["bfo"], "bfo")

        if not -32767 <= value <= 32767:
            raise ValueError("BFO outside supported range")

        b[5:7] = (value + 32768).to_bytes(
            2, "little"
        )

    if "name" in changes:
        name = changes["name"]

        if not isinstance(name, str):
            raise ValueError("Station name must be text")

        if "\x00" in name:
            raise ValueError("Station name contains NUL")

        encoded = name.encode("gbk")

        if len(encoded) > 16:
            raise ValueError(
                "Station name exceeds 16 encoded bytes"
            )

        b[16:32] = encoded.ljust(16, b"\xff")

    b[9] = 1

    return bytes(b)


def patch_preset(database, preset, changes):
    if len(database) != DATABASE_SIZE:
        raise ValueError("Invalid database size")

    preset = integer(preset, "preset")

    if not 1 <= preset <= PRESET_COUNT:
        raise ValueError("Preset must be 1 through 128")

    start = (preset - 1) * RECORD_SIZE
    end = start + RECORD_SIZE

    original = database[start:end]

    candidate = encode_record(original, changes)

    return (
        database[:start]
        + candidate
        + database[end:]
    )


def binary_diff(original, candidate):
    if len(original) != len(candidate):
        raise ValueError("Database size changed")

    return [
        {
            "offset": i,
            "preset": i // RECORD_SIZE + 1,
            "field_offset": i % RECORD_SIZE,
            "before": f"{a:02X}",
            "after": f"{b:02X}",
        }
        for i, (a, b) in enumerate(
            zip(original, candidate)
        )
        if a != b
    ]
