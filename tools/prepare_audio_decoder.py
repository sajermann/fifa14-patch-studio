"""Prepare the pinned Windows audio preview decoder for development or a desktop build."""
import hashlib
import io
import os
import shutil
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4
from zipfile import ZipFile

RELEASE = 'r2168'
URL = f'https://github.com/vgmstream/vgmstream/releases/download/{RELEASE}/vgmstream-win64.zip'
SHA256 = '692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229'
TARGET = Path(__file__).resolve().parent / 'audio_decoder'


def prepare() -> None:
    marker = TARGET / f'{RELEASE}.sha256'
    if marker.is_file() and (TARGET / 'vgmstream-cli.exe').is_file():
        return
    with urlopen(URL, timeout=30) as response:
        payload = response.read(12 * 1024 * 1024)
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError('vgmstream release checksum mismatch')
    TARGET.mkdir(exist_ok=True)
    with ZipFile(io.BytesIO(payload)) as archive:
        for name in archive.namelist():
            # Create the file here so Windows applies the destination directory's inherited permissions.
            staged = TARGET / f'.{uuid4().hex}.tmp'
            try:
                with archive.open(name) as source, staged.open('xb') as output:
                    shutil.copyfileobj(source, output)
                os.replace(staged, TARGET / name)
            finally:
                staged.unlink(missing_ok=True)
    marker.write_text(SHA256, encoding='ascii')
    print(f'Audio preview decoder ready ({RELEASE}).')


if __name__ == '__main__':
    try:
        prepare()
    except (OSError, ValueError) as error:
        raise SystemExit(f'Audio preview decoder setup failed: {error}') from error
