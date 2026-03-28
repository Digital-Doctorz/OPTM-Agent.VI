# http_utils.py - REPLACE ENTIRE FILE WITH THIS
import aiohttp
import ssl
import certifi
from contextlib import asynccontextmanager
import logging
import asyncio

logger = logging.getLogger("http_utils")

# Singleton session
_global_session: aiohttp.ClientSession | None = None
_session_lock = asyncio.Lock()


async def get_session() -> aiohttp.ClientSession:
    """Get or create a global singleton aiohttp session."""
    global _global_session
    if _global_session is None or _global_session.closed:
        async with _session_lock:
            if _global_session is None or _global_session.closed:
                timeout = aiohttp.ClientTimeout(total=10, connect=2, sock_read=5)
                ssl_context = ssl.create_default_context(cafile=certifi.where())
                connector = aiohttp.TCPConnector(
                    limit=50, ttl_dns_cache=300, ssl=ssl_context
                )
                _global_session = aiohttp.ClientSession(
                    timeout=timeout, connector=connector
                )
                logger.info("🚀 Global HTTP session initialized")
    return _global_session


@asynccontextmanager
async def get_http_session(**kwargs):
    """
    Reuse the singleton aiohttp session.
    Usage: async with get_http_session() as session: ...
    """
    session = await get_session()
    yield session
    # We DON'T close the session here as it's a shared singleton


async def close_all_sessions():
    """Properly close the global singleton session and its connector on shutdown."""
    global _global_session
    if _global_session is not None:
        logger.info("🔌 Closing global HTTP session...")
        try:
            # First close the session
            if not _global_session.closed:
                await _global_session.close()
            
            # Then explicitly close the connector if it exists and hasn't been closed
            if _global_session.connector is not None:
                await _global_session.connector.close()
            
            # aiohttp recommendation: wait a bit for underlying connections to close
            await asyncio.sleep(0.2)
            logger.info("✅ Global HTTP session and connector closed")
        except Exception as e:
            logger.debug(f"Error closing global session: {e}")
        finally:
            _global_session = None
