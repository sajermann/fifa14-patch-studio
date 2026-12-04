"""The notification center's routes (notifications.py): the same API as the Street Studio's. Registered by main (imported
before the interface's catch-all route)."""
import os

from fastapi import Query

from . import settings
from .main import ApiError, app
from .notifications import Kind, NewNotification, NotificationStore, ReadState, Selection

store = NotificationStore(os.path.join(os.path.dirname(os.path.abspath(settings.CONFIG_PATH)), 'notifications.json'))


@app.get('/api/notifications')
def list_notifications(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500),
                       kind: Kind | None = None, state: ReadState = 'all'):
    """One page of the notifications, newest first: {total (matching the filters), unread (all), items}."""
    return store.page(offset, limit, kind, state)


@app.get('/api/notifications/{nid}')
def get_notification(nid: int):
    found = store.get(nid)
    if found is None:
        raise ApiError(404, 'not_found')
    return found


@app.post('/api/notifications')
def add_notification(req: NewNotification):
    return store.add(req, settings.load().language)


@app.post('/api/notifications/read')
def read_notifications(sel: Selection, read: bool = True):
    """Marks the selection read (?read=false: unread again)."""
    return {'changed': store.mark(sel, read), 'unread': store.unread_count()}


@app.post('/api/notifications/delete')
def delete_notifications(sel: Selection):
    return {'deleted': store.delete(sel), 'unread': store.unread_count()}
