import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
import websockets

logger = logging.getLogger(__name__)


class WebSocketClient:
    """
    Resilient WebSocket client for exchange streams.
    Handles automatic reconnection, heartbeats, and message dispatch.
    """

    def __init__(
        self,
        url: str,
        on_message: Callable[[Dict[str, Any]], Any],
        subscribe_payload: Optional[Dict[str, Any]] = None,
        heartbeat_interval_sec: float = 20.0
    ):
        self.url = url
        self.on_message = on_message
        self.subscribe_payload = subscribe_payload
        self.heartbeat_interval_sec = heartbeat_interval_sec
        self._running = False
        self._ws: Optional[websockets.WebSocketClientProtocol] = None
        self._reconnect_delay = 1.0
        self._max_reconnect_delay = 30.0

    async def start(self):
        """Starts WebSocket loop in background."""
        self._running = True
        while self._running:
            try:
                logger.info(f"[WebSocketClient] Connecting to {self.url}...")
                async with websockets.connect(self.url, ping_interval=self.heartbeat_interval_sec) as ws:
                    self._ws = ws
                    self._reconnect_delay = 1.0 # Reset backoff upon successful connection
                    logger.info(f"[WebSocketClient] Connected to {self.url}")

                    if self.subscribe_payload:
                        await ws.send(json.dumps(self.subscribe_payload))
                        logger.info(f"[WebSocketClient] Sent subscription: {self.subscribe_payload}")

                    async for message in ws:
                        if not self._running:
                            break
                        try:
                            data = json.loads(message)
                            await self.on_message(data)
                        except json.JSONDecodeError:
                            logger.warning(f"Could not decode JSON: {message[:100]}")
                        except Exception as e:
                            logger.error(f"Error handling message: {e}", exc_info=True)

            except (websockets.ConnectionClosed, OSError) as e:
                logger.warning(f"[WebSocketClient] Connection lost: {e}. Reconnecting in {self._reconnect_delay}s...")
                await asyncio.sleep(self._reconnect_delay)
                self._reconnect_delay = min(self._max_reconnect_delay, self._reconnect_delay * 2.0)
            except Exception as e:
                logger.error(f"[WebSocketClient] Unexpected error: {e}", exc_info=True)
                await asyncio.sleep(self._reconnect_delay)

    async def stop(self):
        """Stops the client and closes connection."""
        self._running = False
        if self._ws:
            await self._ws.close()
            self._ws = None
        logger.info("[WebSocketClient] Stopped.")
