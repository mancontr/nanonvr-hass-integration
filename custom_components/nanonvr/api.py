"""Client for the NanoNVR integration API (v1).

It only depends on aiohttp, so it can be used outside Home Assistant.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
import json
from typing import Any, Literal
from urllib.parse import quote

import aiohttp
from yarl import URL

API_VERSION = 1
RTSP_USER = "nanonvr"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
# The server sends a keepalive every 30s, so a longer silence means it is gone
STREAM_TIMEOUT = aiohttp.ClientTimeout(total=None, connect=10, sock_read=75)


class NanoNVRError(Exception):
    """Base error for NanoNVR."""


class NanoNVRConnectionError(NanoNVRError):
    """The server could not be reached, or answered with an error."""


class NanoNVRAuthError(NanoNVRError):
    """The token was rejected."""


class NanoNVRNotFoundError(NanoNVRError):
    """The requested item does not exist."""


@dataclass(frozen=True, slots=True)
class ServerInfo:
    """A NanoNVR server."""

    id: str
    name: str
    version: str
    api_version: int
    rtsp_port: int

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ServerInfo:
        return cls(
            id=data["id"],
            name=data.get("name", "NanoNVR"),
            version=data.get("version", ""),
            api_version=data.get("api_version", 1),
            rtsp_port=data["rtsp"]["port"],
        )


@dataclass(frozen=True, slots=True)
class Event:
    """An event of a camera: a file it sent (on motion), or a capture."""

    id: str
    camera: str
    time: datetime
    type: Literal["image", "video"]
    source: Literal["camera", "capture"] | None = None  # Only on new events

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Event:
        return cls(
            id=data["id"],
            camera=data["camera"],
            time=datetime.fromisoformat(data["time"]),
            type=data["type"],
            source=data.get("source"),
        )


RecordingStatus = Literal["IDLE", "ACTIVE", "RESTARTING"]


@dataclass(frozen=True, slots=True)
class Camera:
    """A camera, with its current state."""

    id: str
    name: str
    recording_status: RecordingStatus
    last_event: Event | None  # Last image event

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Camera:
        last_event = data.get("last_event")
        return cls(
            id=data["id"],
            name=data["name"],
            recording_status=data["recording"]["status"],
            last_event=Event.from_json(last_event) if last_event else None,
        )


# Messages of the event stream
@dataclass(frozen=True, slots=True)
class CamerasMessage:
    """Every camera. Always the first message of a stream."""

    cameras: list[Camera]


@dataclass(frozen=True, slots=True)
class CameraMessage:
    """A camera that was added, or whose state changed."""

    camera: Camera


@dataclass(frozen=True, slots=True)
class CameraRemovedMessage:
    """A camera that was removed."""

    camera_id: str


@dataclass(frozen=True, slots=True)
class EventMessage:
    """A new event."""

    event: Event


StreamMessage = CamerasMessage | CameraMessage | CameraRemovedMessage | EventMessage


def _parse_message(name: str, data: Any) -> StreamMessage | None:
    if name == "cameras":
        return CamerasMessage([Camera.from_json(c) for c in data])
    if name == "camera":
        return CameraMessage(Camera.from_json(data))
    if name == "camera_removed":
        return CameraRemovedMessage(data["id"])
    if name == "event":
        return EventMessage(Event.from_json(data))
    return None  # Unknown to this version: ignored


class NanoNVRClient:
    """Talks to a NanoNVR server."""

    def __init__(self, session: aiohttp.ClientSession, url: str, token: str) -> None:
        self._session = session
        self.url = url.rstrip("/")
        self._token = token

    @property
    def host(self) -> str:
        """Host of the server, which also serves the RTSP streams."""
        return URL(self.url).host or ""

    def rtsp_url(self, camera_id: str, rtsp_port: int) -> str:
        """URL of the live stream of a camera."""
        host = self.host
        if ":" in host:  # IPv6
            host = f"[{host}]"
        return (
            f"rtsp://{RTSP_USER}:{quote(self._token, safe='')}@{host}:{rtsp_port}"
            f"/{quote(camera_id, safe='')}"
        )

    def _endpoint(self, *parts: str) -> str:
        return "/".join([f"{self.url}/api/v{API_VERSION}", *(quote(p, safe="") for p in parts)])

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _request(
        self, method: str, *parts: str, json_body: Any = None, params: dict | None = None
    ) -> aiohttp.ClientResponse:
        try:
            response = await self._session.request(
                method,
                self._endpoint(*parts),
                headers=self._headers,
                json=json_body,
                params=params,
                timeout=REQUEST_TIMEOUT,
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NanoNVRConnectionError(f"Cannot reach NanoNVR: {err}") from err
        if response.status == 401:
            response.release()
            raise NanoNVRAuthError("Invalid token")
        if response.status == 404:
            response.release()
            raise NanoNVRNotFoundError("/".join(parts))
        if response.status >= 400:
            text = await response.text()
            raise NanoNVRConnectionError(f"NanoNVR error {response.status}: {text}")
        return response

    async def _json(self, method: str, *parts: str, **kwargs: Any) -> Any:
        response = await self._request(method, *parts, **kwargs)
        try:
            return await response.json()
        except (aiohttp.ClientError, ValueError) as err:
            raise NanoNVRConnectionError(f"Bad response from NanoNVR: {err}") from err

    async def _bytes(self, method: str, *parts: str, **kwargs: Any) -> bytes:
        response = await self._request(method, *parts, **kwargs)
        try:
            return await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NanoNVRConnectionError(f"Cannot read from NanoNVR: {err}") from err

    async def get_info(self) -> ServerInfo:
        """Server info. Also a good way to check the URL and token."""
        return ServerInfo.from_json(await self._json("GET", "info"))

    async def get_cameras(self) -> list[Camera]:
        """Every camera, with its state."""
        return [Camera.from_json(c) for c in await self._json("GET", "cameras")]

    async def get_snapshot(self, camera_id: str) -> bytes:
        """A JPEG frame from the live stream of a camera."""
        return await self._bytes("GET", "cameras", camera_id, "snapshot")

    async def capture(self, camera_id: str) -> Event:
        """Saves a frame from the live stream as an event."""
        return Event.from_json(await self._json("POST", "cameras", camera_id, "capture"))

    async def get_events(self, camera_id: str, limit: int = 20) -> list[Event]:
        """Latest events of a camera, newest first."""
        data = await self._json("GET", "cameras", camera_id, "events", params={"limit": limit})
        return [Event.from_json(e) for e in data]

    async def get_event_file(self, camera_id: str, event_id: str) -> bytes:
        """The file of an event (JPEG or MP4)."""
        return await self._bytes("GET", "cameras", camera_id, "events", event_id)

    async def stream(self) -> AsyncIterator[StreamMessage]:
        """Messages from the server, as they happen. Ends if the connection drops."""
        try:
            response = await self._session.get(
                self._endpoint("stream"),
                headers={**self._headers, "Accept": "text/event-stream"},
                timeout=STREAM_TIMEOUT,
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NanoNVRConnectionError(f"Cannot reach NanoNVR: {err}") from err

        async with response:
            if response.status == 401:
                raise NanoNVRAuthError("Invalid token")
            if response.status != 200:
                raise NanoNVRConnectionError(f"NanoNVR error {response.status}")

            name, data = "message", []
            try:
                async for raw in response.content:
                    line = raw.decode("utf-8").rstrip("\r\n")
                    if not line:  # End of a message
                        if data:
                            message = _parse_message(name, json.loads("\n".join(data)))
                            if message is not None:
                                yield message
                        name, data = "message", []
                    elif line.startswith(":"):
                        continue  # Keepalive
                    else:
                        field, _, value = line.partition(":")
                        value = value.removeprefix(" ")
                        if field == "event":
                            name = value
                        elif field == "data":
                            data.append(value)
            except (aiohttp.ClientError, TimeoutError) as err:
                raise NanoNVRConnectionError(f"Lost connection to NanoNVR: {err}") from err
            except (ValueError, KeyError) as err:
                raise NanoNVRConnectionError(f"Bad message from NanoNVR: {err}") from err
