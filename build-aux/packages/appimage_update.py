# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later

"""appimage_update.py RUNTIME INFORMATION: writes where updates come from into the part that an
AppImage's runtime keeps free for it (its .upd_info section), for AppImageUpdate, AppManager
and the like. They read it from the file, without starting it."""

import struct
import sys
from pathlib import Path


def section(elf: bytes, name: bytes) -> tuple[int, int]:
    """Where a section of a 64-bit program is in its file, and how big it is."""
    if elf[:6] != b"\x7fELF\x02\x01":
        raise SystemExit("not a 64-bit program")
    (table,) = struct.unpack_from("<Q", elf, 0x28)
    size, count, names = struct.unpack_from("<HHH", elf, 0x3A)
    parts = [struct.unpack_from("<IIQQQQ", elf, table + i * size) for i in range(count)]
    texts = parts[names][4]
    for at, _type, _flags, _address, offset, length in parts:
        if elf[texts + at :].split(b"\0", 1)[0] == name:
            return offset, length
    raise SystemExit(f"no {name.decode()} in it")


if __name__ == "__main__":
    file, text = Path(sys.argv[1]), sys.argv[2].encode()
    data = bytearray(file.read_bytes())
    start, room = section(bytes(data), b".upd_info")
    if len(text) >= room or any(data[start : start + room]):
        raise SystemExit("no room for it, or there is something already")
    data[start : start + len(text)] = text
    file.write_bytes(data)
