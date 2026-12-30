"""The database the copies write to. At jobhw.org this is the queue of the job agent."""
import threading

_lock = threading.RLock()


def _con():
    from .. import store
    return store.con()
