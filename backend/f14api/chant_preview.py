"""Decode a crowd chant (an SPS recording, f14mod.chants) to WAV on demand, for the browser's audio controls, and decode
any other sound the user uploads (SOUND_TYPES) to PCM, which f14mod.chants.from_pcm turns into a recording. The decoder
is vgmstream-cli, prepared in tools/audio_decoder by tools/prepare_audio_decoder.py (bundled with the desktop app)."""
import hashlib
import logging
import os
import shutil
import subprocess
import sys
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from wave import Error as WaveError, open as open_wave

from . import settings

log = logging.getLogger(__name__)
SOUND_TYPES = ('mp3', 'wav', 'ogg', 'flac', 'm4a', 'opus')  # what the bundled decoder reads (besides SPS)
_decode_lock = Lock()


class PreviewError(Exception):
    """The preview could not be prepared."""


def decoder() -> str | None:
    folder = Path(sys._MEIPASS, 'audio_decoder') if settings.FROZEN else Path(settings.APP_DIR, 'tools', 'audio_decoder')
    bundled = folder / 'vgmstream-cli.exe'
    return str(bundled) if bundled.is_file() else shutil.which('vgmstream-cli')


@cache
def _session_files() -> TemporaryDirectory:
    return TemporaryDirectory(prefix='f14-chants-')


def wav_file(exe: str, sps: bytes) -> Path:
    """The decoded recording, kept for this session (the same bytes are decoded once)."""
    key = hashlib.sha256(sps).hexdigest()
    with _decode_lock:  # several range requests of one sound share a complete file
        folder = Path(_session_files().name)
        target = folder / f'{key}.wav'
        if target.is_file():
            return target
        with TemporaryDirectory(dir=folder) as temp:
            source = Path(temp, 'chant.sps')
            decoded = Path(temp, 'chant.wav')
            try:
                source.write_bytes(sps)
                result = subprocess.run([exe, '-i', '-o', str(decoded), str(source)], stdin=subprocess.DEVNULL,
                                        capture_output=True, timeout=30,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if result.returncode:
                    diagnostics = (result.stderr or result.stdout).decode(errors='replace').strip()
                    log.warning('Audio decoder failed (%#x): %s', result.returncode, diagnostics)
                    raise PreviewError(f'vgmstream {result.returncode:#x}')
                with open_wave(str(decoded), 'rb') as wav:
                    if not wav.getnframes():
                        raise PreviewError('empty audio preview')
                os.replace(decoded, target)
            except (OSError, ValueError, EOFError, WaveError, subprocess.TimeoutExpired) as error:
                log.warning('Cannot preview chant: %s', error)
                code = getattr(error, 'winerror', None) or getattr(error, 'errno', None)
                raise PreviewError(f'{type(error).__name__} {code}' if code else type(error).__name__) from error
    return target


def decode_sound(exe: str, data: bytes, kind: str):
    """(int16 samples (frames, channels), sample rate) of a sound file of one of SOUND_TYPES."""
    import numpy as np
    if kind not in SOUND_TYPES:
        raise PreviewError('unsupported sound')
    with TemporaryDirectory(dir=_session_files().name) as temp:
        source = Path(temp, f'sound.{kind}')
        decoded = Path(temp, 'decoded.wav')
        try:
            source.write_bytes(data)
            result = subprocess.run([exe, '-i', '-o', str(decoded), str(source)], stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=120,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode:
                diagnostics = (result.stderr or result.stdout).decode(errors='replace').strip()
                log.warning('Audio decoder failed (%#x): %s', result.returncode, diagnostics)
                raise PreviewError(f'vgmstream {result.returncode:#x}')
            with open_wave(str(decoded), 'rb') as wav:
                if wav.getsampwidth() != 2 or not wav.getnframes():
                    raise PreviewError('unexpected decoded audio')
                rate, channels = wav.getframerate(), wav.getnchannels()
                frames = wav.readframes(wav.getnframes())
        except (OSError, ValueError, EOFError, WaveError, subprocess.TimeoutExpired) as error:
            log.warning('Cannot decode sound: %s', error)
            raise PreviewError(type(error).__name__) from error
    return np.frombuffer(frames, '<i2').reshape(-1, channels), rate
