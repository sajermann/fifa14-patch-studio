"""A team's crowd chants (f14mod.chants): list them with the team, play one (decoded to WAV), add one the user uploads
(an SPS recording) and remove one. Registered by main (imported before the interface's catch-all route)."""
import base64
import binascii
from typing import Optional

from fastapi.responses import FileResponse
from pydantic import BaseModel

from f14mod import chants

from . import chant_preview
from .main import ApiError, _team, app, db, project


def _audio(data: str) -> bytes:
    try:
        return chants.check(base64.b64decode(data, validate=True))
    except (binascii.Error, ValueError):
        raise ApiError(400, 'invalid_chant')


def _wav(sps: bytes) -> FileResponse:
    exe = chant_preview.decoder()
    if exe is None:
        raise ApiError(503, 'chant_decoder_missing')
    try:
        wav = chant_preview.wav_file(exe, sps)
    except chant_preview.PreviewError as error:
        raise ApiError(422, 'chant_preview_failed', str(error))
    return FileResponse(wav, media_type='audio/wav', headers={'Cache-Control': 'no-store'})


@app.get('/api/teams/{tid}/chants/{chant_id}/audio')
def team_chant_audio(tid: int, chant_id: str):
    data = project().team_chant_file(tid, chant_id)
    if data is None:
        raise ApiError(404, 'not_found')
    return _wav(data)


class ChantAudioBody(BaseModel):
    data: str  # base64 SPS recording


@app.post('/api/chants/preview')
def chant_preview_audio(body: ChantAudioBody):
    """A recording not saved yet, decoded to WAV (400 invalid_chant when it is not an SPS recording)."""
    return _wav(_audio(body.data))


class ChantBody(BaseModel):
    data: str  # base64 SPS recording
    name: Optional[str] = None


@app.post('/api/teams/{tid}/chants')
def add_team_chant(tid: int, body: ChantBody):
    data = _audio(body.data)
    with db() as con:
        _team(con, tid)
    project().add_team_chant(tid, chants.new_id(data), data, chants.clean_name(body.name))
    with db() as con:
        return _team(con, tid)


@app.delete('/api/teams/{tid}/chants/{chant_id}')
def remove_team_chant(tid: int, chant_id: str):
    with db() as con:
        _team(con, tid)
    project().remove_team_chant(tid, chant_id)
    with db() as con:
        return _team(con, tid)
