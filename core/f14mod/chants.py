"""A team's crowd chants: recordings in the game's SPS format (EA's sample stream, the one the Harmony sound banks of
audiodata/chants/ hold), kept by the project per team (table team_chants) as a package brought them or the user
uploaded them, each one with the sample groups it plays in (GROUPS); the patch puts them into banks of its own
(f14mod.chantbank, builder.write_chants).

An SPS recording is a chain of blocks, each one a kind byte and a 24-bit big-endian size that counts its 4-byte header:
one header block (0x48), data blocks (0x44) and one end block (0x45). A recording cut out of a bank may still carry the
bank's 0x30-byte 'slot' prefix before its header block.

Any other sound (decoded to PCM by the caller) becomes an SPS recording laid out like the game's chants (from_pcm):
EA-Layer3 v2 (codec 6), 48 kHz stereo, streamed. The sound is encoded to MPEG-1 Layer III and each MP3 frame is
repacked into two EA frames, one per granule: a 2-byte header (bit 15 extended, bit 14 stereo, 12-bit size), one byte
with the MPEG version, sample rate, channel mode and mode extension, the granule bit, the scfsi bits (granule 1 only),
the 59 side information bits of each channel and that granule's main data, padded to a byte (no bit reservoir: each
granule's data stands alone). The first two EA frames are extended and also carry 576 PCM samples each, which the
decoder plays instead of its warm-up granules (silence here: it is the encoder's delay). Blocks: one per extended frame,
then 17 EA frames each, every one with its sample count; then the end block.
"""
from .filestore import digest

MAX_SIZE = 64 * 1024 * 1024  # the longest club chant of the game is a few MB
SLOT_PREFIX = 0x30
HEADER, DATA, END = 0x48, 0x44, 0x45
NAME_MAX = 80
# the sample groups a team's chant can play in (chants_events.xml: banks selected by sfx_team_id)
GROUPS = ('CLUB_ANTHEM', 'EXPECTING_WIN', 'MOTIVATIONAL_HIGH', 'MOTIVATIONAL_LOW', 'TEAM_HIGH', 'TEAM_LOW', 'TEAM_GOAL')
# an uploaded recording starts in every group: one group alone may seldom or never play in a match, and the patch keeps
# one copy of a recording per team, which the game never plays twice at once
DEFAULT_GROUPS = GROUPS

SAMPLE_RATE = 48000
SR_INDEX = 1  # MPEG-1: 0 = 44100, 1 = 48000, 2 = 32000
GRANULE = 576
FRAMES_PER_BLOCK = 17
BITRATE = 256
MAX_SECONDS = 600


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


def is_sps(data: bytes) -> bool:
    try:
        check(data)
        return True
    except ChantError:
        return False


def new_id(data: bytes) -> str:
    """The id of a recording the user uploads: the same bytes, the same id."""
    return f'own-{digest(data)[:12]}'


def clean_name(name) -> str | None:
    if not isinstance(name, str):
        return None
    name = ' '.join(name.split())[:NAME_MAX]
    return name or None


def clean_groups(groups) -> list[str]:
    """The known groups of a list, once each, in GROUPS order."""
    chosen = set(groups) if isinstance(groups, (list, tuple, set)) else set()
    return [g for g in GROUPS if g in chosen]


def groups_of(meta: dict) -> list[str]:
    """The groups a kept recording plays in: the user's choice (meta 'groups'), else the groups its source used it in
    (meta 'uses', from a package)."""
    if isinstance(meta.get('groups'), list):
        return clean_groups(meta['groups'])
    return clean_groups([u.get('group') for u in meta.get('uses') or [] if isinstance(u, dict)])


# ---- any sound -> SPS ----------------------------------------------------------------------------------------------

class _Bits:
    def __init__(self, data: bytes, pos: int = 0):
        self.data, self.pos = data, pos

    def read(self, n: int) -> int:
        value = 0
        for _ in range(n):
            value = (value << 1) | ((self.data[self.pos >> 3] >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return value


class _Out:
    def __init__(self):
        self.value, self.count = 0, 0

    def put(self, n: int, value: int):
        self.value = (self.value << n) | value
        self.count += n

    def copy(self, bits: _Bits, n: int):
        while n:
            k = min(n, 32)
            self.put(k, bits.read(k))
            n -= k

    def bytes(self) -> bytes:
        pad = -self.count % 8
        return (self.value << pad).to_bytes((self.count + pad) // 8, 'big')


def _resample(pcm, rate: int):
    """(n, 2) float samples at SAMPLE_RATE (whole-signal FFT resampling: an ideal low-pass)."""
    import numpy as np
    if rate == SAMPLE_RATE:
        return pcm
    n = len(pcm)
    m = max(1, round(n * SAMPLE_RATE / rate))
    spectrum = np.fft.rfft(pcm, axis=0)
    out = np.zeros((m // 2 + 1, pcm.shape[1]), dtype=complex)
    k = min(len(spectrum), len(out))
    out[:k] = spectrum[:k]
    return np.fft.irfft(out, n=m, axis=0) * (m / n)


def _mp3(pcm16: bytes) -> bytes:
    import lameenc
    enc = lameenc.Encoder()
    enc.set_bit_rate(BITRATE)
    enc.set_in_sample_rate(SAMPLE_RATE)
    enc.set_channels(2)
    enc.set_quality(2)
    return bytes(enc.encode(pcm16)) + bytes(enc.flush())


def _frames(mp3: bytes):
    """(channel mode, mode extension, scfsi, side info [granule][channel] = (main data bits, other 47 bits), main data
    bits reader) of each MPEG-1 Layer III 48 kHz stereo frame, the bit reservoir resolved."""
    bitrates = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
    pos, reservoir = 0, b''
    if mp3[:3] == b'ID3':
        pos = 10 + (mp3[6] << 21 | mp3[7] << 14 | mp3[8] << 7 | mp3[9])
    while pos + 4 <= len(mp3):
        h = int.from_bytes(mp3[pos:pos + 4], 'big')
        if h >> 21 != 0x7FF:
            raise ChantError('invalid_mp3')
        version, layer, no_crc = (h >> 19) & 3, (h >> 17) & 3, (h >> 16) & 1
        rate, sr, pad, mode, ext = (h >> 12) & 15, (h >> 10) & 3, (h >> 9) & 1, (h >> 6) & 3, (h >> 4) & 3
        if version != 3 or layer != 1 or sr != SR_INDEX or mode == 3 or not 0 < rate < 15:
            raise ChantError('invalid_mp3')
        size = 144 * bitrates[rate] * 1000 // SAMPLE_RATE + pad
        body = mp3[pos + 4 + (0 if no_crc else 2):pos + size]
        pos += size
        if body[32:36] in (b'Xing', b'Info') or body[36:40] in (b'Xing', b'Info'):
            continue  # the encoder's tag frame, no sound
        side = _Bits(body)
        begin = side.read(9)
        side.read(3)
        scfsi = [side.read(4) for _ in range(2)]
        info = [[(side.read(12), side.read(47)) for _ in range(2)] for _ in range(2)]
        if begin > len(reservoir):
            raise ChantError('invalid_mp3')
        main = reservoir[len(reservoir) - begin:] + body[32:]
        reservoir = (reservoir + body[32:])[-511:]
        yield mode, ext, scfsi, info, _Bits(main)


def _ea_frames(mp3: bytes) -> list[bytes]:
    out = []
    for mode, ext, scfsi, info, main in _frames(mp3):
        for granule in range(2):
            w = _Out()
            w.put(2, 3)  # MPEG-1
            w.put(2, SR_INDEX)
            w.put(2, mode)
            w.put(2, ext)
            w.put(1, granule)
            if granule:
                for ch in range(2):
                    w.put(4, scfsi[ch])
            for ch in range(2):
                w.put(12, info[granule][ch][0])
                w.put(47, info[granule][ch][1])
            for ch in range(2):
                w.copy(main, info[granule][ch][0])
            common = w.bytes()
            if len(out) < 2:  # extended: 576 PCM samples (silence)
                pcm = bytes(GRANULE * 2 * 2)
                total = 6 + len(common) + len(pcm)
                frame = ((1 << 15 | 1 << 14 | total).to_bytes(2, 'big')
                         + (GRANULE << 10 | len(common)).to_bytes(4, 'big') + common + pcm)
            else:
                total = 2 + len(common)
                frame = (1 << 14 | total).to_bytes(2, 'big') + common
            if total >= 1 << 12:
                raise ChantError('invalid_mp3')
            out.append(frame)
    if len(out) < 2:
        raise ChantError('too_short')
    return out


def _sps(frames: list[bytes]) -> bytes:
    out = bytearray((HEADER << 24 | 12).to_bytes(4, 'big'))
    out += (1 << 28 | 6 << 24 | 1 << 18 | SAMPLE_RATE).to_bytes(4, 'big')  # version 1, EA-Layer3 v2, stereo
    out += (1 << 30 | len(frames) * GRANULE).to_bytes(4, 'big')  # streamed, sample count
    for group in [frames[:1], frames[1:2]] + [frames[i:i + FRAMES_PER_BLOCK]
                                              for i in range(2, len(frames), FRAMES_PER_BLOCK)]:
        payload = b''.join(group)
        out += (DATA << 24 | (8 + len(payload))).to_bytes(4, 'big')
        out += (len(group) * GRANULE).to_bytes(4, 'big')
        out += payload
    out += (END << 24 | 4).to_bytes(4, 'big')
    return bytes(out)


def from_pcm(samples, rate: int) -> bytes:
    """An SPS recording of a sound: samples = int16 or float array (n,) or (n, channels), at `rate` Hz. ChantError
    too_long / too_short."""
    import numpy as np
    pcm = np.asarray(samples)
    if pcm.ndim == 1:
        pcm = pcm[:, None]
    if not len(pcm) or rate <= 0:
        raise ChantError('too_short')
    if len(pcm) / rate > MAX_SECONDS:
        raise ChantError('too_long')
    scale = 32768.0 if pcm.dtype.kind in 'iu' else 1.0
    pcm = pcm.astype(np.float64) / scale
    pcm = np.repeat(pcm, 2, axis=1) if pcm.shape[1] == 1 else pcm[:, :2]
    pcm = _resample(pcm, rate)
    pcm16 = (np.clip(pcm, -1, 32767 / 32768) * 32768).round().astype('<i2')
    data = _sps(_ea_frames(_mp3(pcm16.tobytes())))
    if len(data) > MAX_SIZE:
        raise ChantError('too_long')
    return data
