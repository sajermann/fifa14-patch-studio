"""Stadium dressing: the picture of a stadium's "tournament" part (banners on the stands, rings between the tiers).

The stadium script (data/fifarna/lua/assets/stadium.lua) gives that part the competition's file,
tournament_<dressingAssetID>_0.rx3, with no fallback: in a match whose competition has no such file (a quick match)
the part shows the game's checkered "missing texture". Stadiums made for other patches use that part where the game's
own stadiums do not, so they come out checkered.

The patch adds two fallbacks after the competition's file (the game loads the first file of a ';' list that exists):
  - studiodressing_<stadium>.rx3: the stadium's dressing, a picture the user gave it;
  - studiodressing_none.rx3: a transparent picture, so the part shows nothing.
Each file is the game's tournament_999_0.rx3 with the picture written into its texture (the transparent one shrunk to
16x16: DXT1 with transparent pixels).
"""
import io

from PIL import Image

from . import rx3, teamkits

SCRIPT = 'data/fifarna/lua/assets/stadium.lua'
FOLDER = 'data/sceneassets/tournament/'
FILE = FOLDER + 'studiodressing_{}.rx3'  # the stadium's dressing (its id)
NONE_FILE = FOLDER + 'studiodressing_none.rx3'  # the transparent one
MODEL = FOLDER + 'tournament_999_0.rx3'  # the game's file the dressings are written into
SLOT = 'dressing'  # picture slot of a stadium
SIZE = (1024, 512)  # the game's dressing picture
NONE_SIDE = 16
# the end of the dressing path in the game's script (also in the patches' copies that put their own files in front)
TEXTURE_PATH = 'data/sceneassets/tournament/tournament_${db.stadium[?].dressingAssetID}_0.rx3"'
FALLBACKS = ';data/sceneassets/tournament/studiodressing_${db.stadium[?].stadiumID}.rx3;' + NONE_FILE + '"'


class DressingError(ValueError):
    """The stadium script has no dressing path this app knows."""


def script(text_script: bytes) -> bytes:
    """The stadium script with the fallbacks after the competition's dressing file."""
    text = text_script.decode('latin-1')
    if FALLBACKS in text:
        return text_script
    if text.count(TEXTURE_PATH) != 1:
        raise DressingError('the stadium script has no dressing path this app knows')
    return text.replace(TEXTURE_PATH, TEXTURE_PATH[:-1] + FALLBACKS).encode('latin-1')


def picture(png: bytes) -> Image.Image:
    """The dressing as it goes to the game: the user's picture stretched to the game's size."""
    img = Image.open(io.BytesIO(png)).convert('RGBA')
    return img if img.size == SIZE else img.resize(SIZE, Image.LANCZOS)


def model_file(files) -> bytes:
    data = files.read(MODEL)
    if data is None:
        raise FileNotFoundError(MODEL)
    return rx3.unpack(data)


def dressing_file(model: bytes, png: bytes) -> bytes:
    """The game's dressing file with the user's picture in every mip of its texture."""
    out = bytearray(model)
    teamkits.write_texture(out, rx3.textures(model)[0], picture(png))
    return bytes(out)


def none_file(model: bytes) -> bytes:
    """The game's dressing file shrunk to NONE_SIDE, every pixel transparent."""
    out = teamkits._resized(model, rx3.textures(model)[0], NONE_SIDE)  # noqa: SLF001 - same RX3 rewrite
    teamkits.write_texture(out, rx3.textures(bytes(out))[0], Image.new('RGBA', (NONE_SIDE, NONE_SIDE), (0, 0, 0, 0)))
    return bytes(out)
