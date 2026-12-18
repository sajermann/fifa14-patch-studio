"""A team's crowd chants (f14mod.chants): list them with the team, play one (decoded to WAV), convert a sound the user
uploads (any of chant_preview.SOUND_TYPES) into a recording, add one, pick the groups it plays in and remove one.
Registered by main (imported before the interface's catch-all route)."""
import base64
import binascii
from typing import Optional

from fastapi import Response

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


class SoundBody(BaseModel):
    data: str  # base64 file
    name: str  # the file's name (its extension says what it is)


@app.post('/api/chants/convert')
def chant_convert(body: SoundBody):
    """The recording (SPS bytes) of an uploaded sound: an SPS file as it is, any other sound converted
    (f14mod.chants.from_pcm). 400 invalid_chant (not a sound the app reads), 422 chant_convert_failed."""
    try:
        data = base64.b64decode(body.data, validate=True)
    except binascii.Error:
        raise ApiError(400, 'invalid_chant')
    if len(data) > 4 * chants.MAX_SIZE:
        raise ApiError(400, 'invalid_chant')
    kind = body.name.rsplit('.', 1)[-1].lower() if '.' in body.name else ''
    if kind == 'sps' or chants.is_sps(data):
        return Response(_audio(body.data), media_type='application/octet-stream')
    if kind not in chant_preview.SOUND_TYPES:
        raise ApiError(400, 'invalid_chant')
    exe = chant_preview.decoder()
    if exe is None:
        raise ApiError(503, 'chant_decoder_missing')
    try:
        samples, rate = chant_preview.decode_sound(exe, data, kind)
        sps = chants.from_pcm(samples, rate)
    except chant_preview.PreviewError as error:
        raise ApiError(422, 'chant_convert_failed', str(error))
    except chants.ChantError as error:
        raise ApiError(422, 'chant_too_long' if str(error) == 'too_long' else 'chant_convert_failed', str(error))
    return Response(sps, media_type='application/octet-stream')


class ChantBody(BaseModel):
    data: str  # base64 SPS recording
    name: Optional[str] = None
    groups: Optional[list[str]] = None  # f14mod.chants.GROUPS; None = the default ones (all)


@app.post('/api/teams/{tid}/chants')
def add_team_chant(tid: int, body: ChantBody):
    data = _audio(body.data)
    with db() as con:
        _team(con, tid)
    groups = chants.clean_groups(body.groups) if body.groups is not None else list(chants.DEFAULT_GROUPS)
    project().add_team_chant(tid, chants.new_id(data), data, chants.clean_name(body.name), meta={'groups': groups})
    with db() as con:
        return _team(con, tid)


class ChantGroupsBody(BaseModel):
    groups: list[str]


@app.put('/api/teams/{tid}/chants/{chant_id}/groups')
def set_team_chant_groups(tid: int, chant_id: str, body: ChantGroupsBody):
    with db() as con:
        _team(con, tid)
    if not any(c['id'] == chant_id for c in project().team_chants(tid)):
        raise ApiError(404, 'not_found')
    project().set_team_chant_groups(tid, chant_id, body.groups)
    with db() as con:
        return _team(con, tid)


@app.delete('/api/teams/{tid}/chants/{chant_id}')
def remove_team_chant(tid: int, chant_id: str):
    with db() as con:
        _team(con, tid)
    project().remove_team_chant(tid, chant_id)
    with db() as con:
        return _team(con, tid)
