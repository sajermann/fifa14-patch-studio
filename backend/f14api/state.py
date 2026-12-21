"""What the backend keeps while it runs: the chosen game (its check and the originals cache, built in a thread),
the user's project and the one long job at a time (build, install, uninstall)."""
import logging
import os
import threading
import time
import uuid

from f14mod import catalog, install_check
from f14mod.gamefs import GameFiles
from f14mod.project import Project

from . import settings

log = logging.getLogger('f14api')

READY_STATES = ('clean', 'patched')


class GameState:
    """The installation in the config: its check, the originals cache (built once per game) and its files."""

    def __init__(self):
        self.lock = threading.Lock()
        self.game_dir: str | None = None
        self.check: dict | None = None
        self.catalog_path: str | None = None
        self.state = 'empty'  # empty | invalid | building | ready | error
        self.progress: dict = {'step': '', 'done': 0.0}
        self.error: str | None = None
        self.token = ''  # changes when the cache changes (image URLs carry it)
        self._files: GameFiles | None = None

    def open(self, game_dir: str | None) -> None:
        """Checks the game; when it can be patched, opens (or builds) its originals cache."""
        with self.lock:
            if self.state == 'building':
                raise RuntimeError('busy')
            self.game_dir, self.check, self.catalog_path, self._files, self.error = game_dir, None, None, None, None
            if not game_dir:
                self.state = 'empty'
                return
            self.check = install_check.check(game_dir)
            if self.check['state'] not in READY_STATES:
                self.state = 'invalid'
                return
            self.state, self.progress = 'building', {'step': 'start', 'done': 0.0}
        threading.Thread(target=self._prepare, daemon=True).start()

    def recheck(self) -> None:
        if self.game_dir:
            self.check = install_check.check(self.game_dir)

    def _prepare(self) -> None:
        started = time.time()
        try:
            files = catalog.open_game(self.game_dir)
            key = catalog.fingerprint(files)
            path = os.path.join(settings.CACHE_DIR, 'originals', f'{key}.sqlite')
            if catalog.read_meta(path).get('fingerprint') != key:
                catalog.build(self.game_dir, path, self._step)
                log.info('originals cache built in %.1f s', time.time() - started)
        except Exception as e:  # noqa: BLE001 - shown on screen; the cause goes to the log
            log.exception('preparing %s failed', self.game_dir)
            with self.lock:
                self.state, self.error = 'error', f'{type(e).__name__}: {e}'
            return
        with self.lock:
            self.catalog_path, self._files, self.state = path, files, 'ready'
            self.token = key[:8]

    def _step(self, message: str, done: float) -> None:
        self.progress = {'step': message, 'done': round(done, 3)}

    def files(self) -> GameFiles:
        """The clean game's files (rebuilt after an install changed the folder)."""
        with self.lock:
            if self._files is None:
                self._files = catalog.open_game(self.game_dir)
            return self._files

    def forget_files(self) -> None:
        with self.lock:
            self._files = None

    def status(self) -> dict:
        return {'state': self.state, 'game_dir': self.game_dir, 'check': self.check, 'progress': self.progress,
                'error': self.error, 'token': self.token}


class Jobs:
    """One long task at a time (build, install, uninstall), run in a thread; the interface polls its state."""

    def __init__(self):
        self.lock = threading.Lock()
        self.current: dict | None = None

    def start(self, kind: str, work) -> dict:
        with self.lock:
            if self.current and self.current['state'] == 'running':
                raise RuntimeError('busy')
            job = {'id': uuid.uuid4().hex[:8], 'kind': kind, 'state': 'running', 'step': '', 'done': 0.0,
                   'result': None, 'error': None, 'started_at': time.time()}
            self.current = job

        def progress(step: str, done: float):
            job['step'], job['done'] = step, round(done, 3)

        def run():
            try:
                job['result'] = work(progress)
                job['state'], job['done'] = 'done', 1.0
            except Exception as e:  # noqa: BLE001
                if getattr(e, 'code', None) == 'build_cancelled':
                    log.info('%s stopped by the user', kind)
                else:
                    log.exception('%s failed', kind)
                job['state'], job['error'] = 'error', f'{type(e).__name__}: {e}'
                # a limit of the game (builder.BuildError): the interface shows its own message
                job['code'], job['detail'] = getattr(e, 'code', None), getattr(e, 'detail', None)
        threading.Thread(target=run, daemon=True).start()
        return dict(job)

    def view(self) -> dict | None:
        return dict(self.current) if self.current else None


_opened: dict[str, tuple[tuple, Project]] = {}  # path: (the file it was opened on, the project)


def _file_mark(path: str) -> tuple | None:
    """What tells a database file from another one put in its place: its identity and SQLite's schema cookie (the header
    bytes 40-43, changed by every CREATE/ALTER/DROP). None without the file."""
    try:
        with open(path, 'rb') as f:
            header = f.read(44)
            st = os.fstat(f.fileno())
    except OSError:
        return None
    return (st.st_dev, st.st_ino, header[40:44]) if len(header) == 44 else None


game = GameState()
_opening = threading.Lock()


def refresh_tournaments(found: Project) -> None:
    """What the tournaments are today, stored again if a save changed it (tournament_data.store). A failure only leaves
    the list to work it out each time it is read."""
    from . import tournament_data  # noqa: PLC0415 - it reads the project, only needed here
    if game.state != 'ready' or not game.catalog_path:
        return
    try:
        tournament_data.store(found, game.catalog_path, game.files())
    except Exception:  # noqa: BLE001 - what the user saved is saved
        log.exception('the tournaments could not be worked out')


def _with_game(found: Project) -> Project:
    """The project over the game that is open (its players' overalls come from the game's rows)."""
    path = game.catalog_path
    if game.state == 'ready' and path and found.catalog_path != path:
        with _opening:
            if found.catalog_path != path:
                found.use_game(path)
                refresh_tournaments(found)
    return found


def project() -> Project:
    """The user's project. Opening one checks and converts its tables, so that is done once per file, not on every use
    (it keeps no connection open nor any data)."""
    folder = settings.load().project_folder()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, 'project.sqlite')
    mark, kept = _file_mark(path), _opened.get(path)
    if mark is not None and kept is not None and kept[0] == mark:
        return _with_game(kept[1])
    found = Project(path)
    mark = _file_mark(path)
    if mark is not None:
        _opened[path] = (mark, found)
    return _with_game(found)
