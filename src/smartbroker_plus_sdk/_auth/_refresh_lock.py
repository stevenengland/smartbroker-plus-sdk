"""The per-client lock that serialises the automatic bearer refresh.

Named once per flavour so that ``tools/unasync.py`` can map the async
source's lock onto the thread lock its generated sync twin needs; the
generator deliberately rewrites no ``asyncio`` name besides ``sleep``.
"""

import asyncio
import threading

AsyncRefreshLock = asyncio.Lock
RefreshLock = threading.Lock
