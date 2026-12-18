"""A team's crowd chants: recordings in the game's SPS format (EA's sample stream, the one the Harmony sound banks of
audiodata/chants/ hold), kept by the project per team (table team_chants) as a package brought them or the user
uploaded them.

An SPS recording is a chain of blocks, each one a kind byte and a 24-bit big-endian size that counts its 4-byte header:
one header block (0x48), data blocks (0x44) and one end block (0x45). A recording cut out of a bank may still carry the
bank's 0x30-byte 'slot' prefix before its header block.

The project only keeps and plays them: putting them into the game's banks is not part of the patch yet.
"""
from .filestore import digest

MAX_SIZE = 64 * 1024 * 1024  # the longest club chant of the game is a few MB
SLOT_PREFIX = 0x30
HEADER, DATA, END = 0x48, 0x44, 0x45
NAME_MAX = 80


class ChantError(ValueError):
    pass


def check(data: bytes) -> bytes:
    """The recording as the project keeps it (without a bank's 'slot' prefix); ChantError when it is not an SPS
    recording."""
    if not data or len(data) > MAX_SIZE:
        raise ChantError('invalid_chant')
    if data[:4] == b'slot':
        data = data[SLOT_PREFIX:]
    pos = 0
    while pos + 4 <= len(data):
        kind = data[pos]
        length = int.from_bytes(data[pos + 1:pos + 4], 'big')
        if kind not in ((HEADER,) if pos == 0 else (DATA, END)) or length < 4 or pos + length > len(data):
            raise ChantError('invalid_chant')
        pos += length
        if kind == END:
            return data[:pos]
    raise ChantError('invalid_chant')


def new_id(data: bytes) -> str:
    """The id of a recording the user uploads: the same bytes, the same id."""
    return f'own-{digest(data)[:12]}'


def clean_name(name) -> str | None:
    if not isinstance(name, str):
        return None
    name = ' '.join(name.split())[:NAME_MAX]
    return name or None
