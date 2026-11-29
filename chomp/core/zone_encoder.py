"""CHOMP RT-860G offline zone management engine."""

import struct

ZONE_COUNT = 256
RECORD_SIZE = 512
DATABASE_SIZE = ZONE_COUNT * RECORD_SIZE

MAX_MEMBERS = 200
MAX_CHANNEL = 1024

NAME_START = 4
NAME_END = 20

MEMBER_START = 20
MEMBER_END = 420

UNUSED = 0xFFFF



def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_database(database):

    require(
        len(database) == DATABASE_SIZE,
        "Invalid zone database size"
    )


def zone_offset(zone):

    require(
        type(zone) is int and 1 <= zone <= ZONE_COUNT,
        "Zone number must be 1-256"
    )

    return (zone - 1) * RECORD_SIZE


def encode_name(name):

    require(
        isinstance(name, str),
        "Zone name must be text"
    )

    require(
        name.strip() and "\x00" not in name,
        "Invalid or empty zone name"
    )

    encoded = name.encode("gbk")

    require(
        len(encoded) <= 16,
        "Zone name exceeds 16 GBK bytes"
    )

    return encoded.ljust(16, b"\xff")


def validate_members(members):

    members = list(members)

    require(
        len(members) <= MAX_MEMBERS,
        "Zone exceeds 200 channel assignments"
    )

    require(
        all(
            type(channel) is int
            and 1 <= channel <= MAX_CHANNEL
            for channel in members
        ),
        "Channel number outside 1-1024"
    )

    require(
        len(members) == len(set(members)),
        "Duplicate channel in zone"
    )

    return members


def decode_record(record, zone):

    require(
        len(record) == RECORD_SIZE,
        "Invalid zone record size"
    )

    count = record[0]

    require(
        count == record[1],
        f"Zone {zone}: duplicated count mismatch"
    )

    require(
        count <= MAX_MEMBERS,
        f"Zone {zone}: invalid member count"
    )

    name = (
        record[NAME_START:NAME_END]
        .rstrip(b"\xff")
        .decode("gbk")
        .replace("\x00", "")
    )

    references = struct.unpack(
        "<200H",
        record[MEMBER_START:MEMBER_END]
    )

    require(
        all(ref < MAX_CHANNEL for ref in references[:count]),
        f"Zone {zone}: invalid channel reference"
    )

    require(
        all(ref == UNUSED for ref in references[count:]),
        f"Zone {zone}: invalid unused reference"
    )

    members = validate_members(
        ref + 1 for ref in references[:count]
    )

    return {
        "zone": zone,
        "name": name,
        "count": count,
        "members": members,
        "populated": bool(members),
        "reserved_header": record[2:4].hex(),
        "reserved_trailer": record[420:].hex(),
    }


def decode_zone(database, zone):

    validate_database(database)

    start = zone_offset(zone)

    return decode_record(
        database[start:start + RECORD_SIZE],
        zone
    )


def decode_database(database):

    validate_database(database)

    return [
        decode_zone(database, zone)
        for zone in range(1, ZONE_COUNT + 1)
    ]


def patch_zone(
    database,
    zone,
    *,
    name=None,
    members=None,
    active_channels=None
):

    validate_database(database)

    start = zone_offset(zone)
    end = start + RECORD_SIZE

    original = bytes(database[start:end])

    decode_record(original, zone)

    record = bytearray(original)

    if name is not None:

        record[NAME_START:NAME_END] = encode_name(name)

    if members is not None:

        members = validate_members(members)

        if active_channels is not None:

            active_channels = set(active_channels)

            require(
                set(members).issubset(active_channels),
                "Zone references an inactive channel"
            )

        count = len(members)

        record[0] = count
        record[1] = count

        references = [
            channel - 1
            for channel in members
        ]

        references.extend(
            [UNUSED] * (MAX_MEMBERS - count)
        )

        record[MEMBER_START:MEMBER_END] = struct.pack(
            "<200H",
            *references
        )

    require(
        record[2:4] == original[2:4],
        "Protected header modified"
    )

    require(
        record[420:] == original[420:],
        "Protected trailer modified"
    )

    decode_record(record, zone)

    result = bytearray(database)
    result[start:end] = record

    return bytes(result)


def clear_zone(database, zone, reset_name=False):

    return patch_zone(
        database,
        zone,
        name=f"Zone-{zone:03d}" if reset_name else None,
        members=[]
    )


def duplicate_zone(
    database,
    source_zone,
    target_zone,
    *,
    name=None,
    active_channels=None
):

    require(
        source_zone != target_zone,
        "Source and target zones must differ"
    )

    source = decode_zone(database, source_zone)
    target = decode_zone(database, target_zone)

    require(
        source["populated"],
        "Source zone is empty"
    )

    require(
        not target["populated"],
        "Target zone is already populated"
    )

    require(
        target["name"] == f"Zone-{target_zone:03d}",
        "Target zone has a custom name"
    )

    return patch_zone(
        database,
        target_zone,
        name=name if name is not None else source["name"],
        members=source["members"],
        active_channels=active_channels
    )


def orphan_channels(database, active_channels):

    zones = decode_database(database)

    assigned = {
        channel
        for zone in zones
        for channel in zone["members"]
    }

    return sorted(set(active_channels) - assigned)


def binary_diff(original, candidate):

    validate_database(original)
    validate_database(candidate)

    return [
        {
            "offset": offset,
            "zone": offset // RECORD_SIZE + 1,
            "field_offset": offset % RECORD_SIZE,
            "before": f"{before:02X}",
            "after": f"{after:02X}",
        }
        for offset, (before, after) in enumerate(
            zip(original, candidate)
        )
        if before != after
    ]
