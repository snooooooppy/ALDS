"""持久化适配器。"""

from alds.adapters.persistence.db import create_engine, get_engine, session_scope
from alds.adapters.persistence.models import Base

__all__ = ["Base", "create_engine", "get_engine", "session_scope"]
