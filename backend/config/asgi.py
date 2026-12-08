"""ASGI entry point (served by Daphne). SSE views are async Django views."""

import os
import sys
from pathlib import Path

_backend = Path(__file__).resolve().parent.parent
for _p in (str(_backend.parent), str(_backend)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from django.core.asgi import get_asgi_application  # noqa: E402

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_asgi_application()
