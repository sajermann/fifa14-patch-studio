"""The Patches screen: optional changes to the game itself, switched on per project (Project.game_patches) and written
by the build (f14mod.builder.write_game_patches). Saved as one screen (Save / Discard / all off). Registered by main
(imported before the interface's catch-all route)."""
from pydantic import BaseModel

from f14mod.project import ProjectError

from .main import ApiError, app, project


def detail() -> dict:
    patches = project().game_patches()
    return {'patches': patches, 'edited': any(patches.values())}


@app.get('/api/patches')
def get_patches():
    return detail()


class PatchesBody(BaseModel):
    patches: dict[str, bool] = {}  # patch -> on


@app.put('/api/patches')
def save_patches(body: PatchesBody):
    try:
        project().save_game_patches(body.patches)
    except ProjectError as e:
        raise ApiError(400, 'bad_patch', str(e))
    return detail()


@app.delete('/api/patches')
def reset_patches():
    """Every game patch off again."""
    project().save_game_patches({name: False for name in project().game_patches()})
    return detail()
