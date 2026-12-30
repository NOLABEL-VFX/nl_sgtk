"""Application-local session reads. Uses only the Python standard library.

The private local broker authenticates the parent session on every call.
No browser cookie, upstream API credential or default identity is accepted.
"""

from __future__ import annotations

import json
import os
import re
import socket
from typing import Any, Dict, List, Mapping, Optional, Tuple


_KEYS = (
    "NL_SGTK_SESSION_KEY", "NL_SGTK_USER_ID",
    "NL_SGTK_APPLICATION", "NL_SGTK_SESSION_SOCKET",
)
_LIMIT = 48 * 1024


class TrackerAuthenticationError(ConnectionError):
    """Authentication is unavailable, rejected or already being renewed."""


class TrackerSessionExpiredError(TrackerAuthenticationError):
    """The owner must renew the personal session."""


def configured(environment: Optional[Mapping[str, str]] = None) -> bool:
    """Any marker, including an empty value, precludes other login methods."""
    env = os.environ if environment is None else environment
    return any(key in env for key in _KEYS)


class SessionEnvironment:
    """Unverified launch parameters. The key is private to one application."""

    __slots__ = ("key", "user_id", "application", "endpoint")

    def __init__(
        self, key: str, user_id: int, application: str, endpoint: str,
    ) -> None:
        self.key = key
        self.user_id = user_id
        self.application = application
        self.endpoint = endpoint

    def __reduce__(self) -> Any:
        raise TypeError("Application credentials cannot be serialized")


def read_session_environment(
    environment: Optional[Mapping[str, str]] = None,
) -> Optional[SessionEnvironment]:
    """Read one complete binding or return None for an ordinary process."""
    env = os.environ if environment is None else environment
    if not configured(env):
        return None
    key, owner, app, path = (env.get(name, "") for name in _KEYS)
    if (not all(isinstance(s, str) for s in (key, owner, app, path))
            or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", key)
            or not re.fullmatch(r"[1-9][0-9]{0,9}", owner)
            or int(owner) > 2147483647
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", app)
            or not re.fullmatch(r"/[A-Za-z0-9_./-]{1,103}", path)
            or any(part in ("", ".", "..") for part in path.split("/")[1:])):
        raise TrackerAuthenticationError("Invalid application session")
    return SessionEnvironment(key, int(owner), app, path)


def _identity(data: Any, owner: int) -> Dict[str, Any]:
    user = data.get("user") if isinstance(data, dict) else None
    if (not isinstance(user, dict) or type(user.get("id")) is not int
            or user["id"] != owner
            or user.get("type", "HumanUser") != "HumanUser"
            or not isinstance(user.get("name"), str)
            or not user["name"].strip()):
        raise TrackerAuthenticationError("Application identity mismatch")
    result = {"type": "HumanUser", "id": owner, "name": user["name"]}
    login = user.get("login")
    if isinstance(login, str) and login:
        result["_login"] = login.split("@")[0]
    return result


class ApplicationClient:
    """An owner-bound read client. No generic remote method dispatch."""

    __slots__ = ("_binding",)

    def __init__(self, binding: SessionEnvironment) -> None:
        self._binding = binding

    def __reduce__(self) -> Any:
        raise TypeError("Application clients cannot be serialized")

    def close(self) -> None:
        """Drop this client without revoking another client or process."""
        self._binding = None

    def _read(self, query: dict, field: str) -> Any:
        binding = self._binding
        if binding is None:
            raise TrackerAuthenticationError("Application client closed")
        packet = json.dumps({
            "key": binding.key, "user_id": binding.user_id,
            "application": binding.application, "request": query,
        }, separators=(",", ":")).encode("ascii") + b"\n"
        if len(packet) > _LIMIT or not hasattr(socket, "AF_UNIX"):
            raise TrackerAuthenticationError("Invalid application transport")
        try:
            with socket.socket(socket.AF_UNIX) as channel:
                channel.settimeout(40)
                channel.connect(binding.endpoint)
                channel.sendall(packet)
                with channel.makefile("rb") as stream:
                    raw = stream.read(_LIMIT + 1)
            if not raw or len(raw) > _LIMIT:
                raise ValueError()
            reply = json.loads(raw)
        except (OSError, ValueError, RecursionError):
            raise TrackerAuthenticationError(
                "Application session unavailable") from None
        if isinstance(reply, dict) and reply.get("error") == "reauthorize":
            raise TrackerSessionExpiredError("Renew the application session")
        if (not isinstance(reply, dict) or set(reply) != {field, "user_id"}
                or type(reply["user_id"]) is not int
                or reply["user_id"] != binding.user_id):
            raise TrackerAuthenticationError("Application request rejected")
        return reply[field]

    def context(self) -> Dict[str, Any]:
        """Read the current authenticated user and optional task context."""
        data = self._read({"op": "context"}, "context")
        _identity(data, self._binding.user_id)
        return data

    def get_user(self) -> Dict[str, Any]:
        """Ask the broker for the owner again, including after renewal."""
        return _identity(self.context(), self._binding.user_id)

    def find_tasks(self, search: str) -> List[Dict[str, Any]]:
        """Search the owner's visible tasks."""
        if not isinstance(search, str) or not 1 <= len(search.strip()) <= 80:
            raise ValueError("Invalid task search")
        rows = self._read({"op": "tasks", "search": search.strip()}, "tasks")
        if not isinstance(rows, list) or not all(
                isinstance(row, dict) and row.get("type") == "Task"
                for row in rows):
            raise TrackerAuthenticationError("Invalid task list")
        return rows

    def task(self, task_id: int) -> Dict[str, Any]:
        """Read one permitted task by its numeric ID."""
        if type(task_id) is not int or not 1 <= task_id <= 2147483647:
            raise ValueError("Invalid task ID")
        row = self._read({"op": "task", "task_id": task_id}, "task")
        if (not isinstance(row, dict) or row.get("type") != "Task"
                or type(row.get("id")) is not int or row["id"] != task_id):
            raise TrackerAuthenticationError("Invalid task")
        return row


def login_from_environment(
    environment: Optional[Mapping[str, str]] = None,
) -> Tuple[ApplicationClient, Dict[str, Any]]:
    """Authenticate with a private application broker, never a saved login."""
    binding = read_session_environment(environment)
    if binding is None:
        raise TrackerAuthenticationError("Application session required")
    client = ApplicationClient(binding)
    return client, client.get_user()


def sgtk_login(
    base_url: Optional[str] = None, product: Optional[str] = None, *,
    allow_interactive: Optional[bool] = None, raise_on_error: bool = False,
) -> Tuple[Optional[ApplicationClient], Optional[Dict[str, Any]]]:
    """Compatible entry point for embedded interpreters without Toolkit."""
    try:
        return login_from_environment()
    except TrackerAuthenticationError:
        if raise_on_error:
            raise
        return None, None


def get_user() -> Optional[Dict[str, Any]]:
    """Return a freshly verified user or None."""
    return sgtk_login()[1]
