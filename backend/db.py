"""MySQL connection helper with a lazily created connection pool."""
import os
import threading

import mysql.connector
from dotenv import load_dotenv
from mysql.connector import pooling
from mysql.connector.errors import PoolError

load_dotenv()

_pool = None
_lock = threading.Lock()


def _config():
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "3306")),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "database": os.getenv("DB_NAME"),
        "connection_timeout": 5,
    }


def get_db_connection():
    """Return a database connection. Calling .close() releases it.

    Connections come from a pool built on first use (not at import), so the app
    can start while MySQL is still booting. mysql-connector's pool raises
    instead of waiting when every connection is busy, so under a burst we fall
    back to a one-off connection rather than failing the request.
    """
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                _pool = pooling.MySQLConnectionPool(
                    pool_name="inquira",
                    pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
                    **_config(),
                )
    try:
        return _pool.get_connection()
    except PoolError:
        return mysql.connector.connect(**_config())
