"""Synthetic application launches. Never contact an external service."""

from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import pickle
import secrets
import socket
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import nl_sgtk
from nl_sgtk import nl_sgtk as api
from nl_sgtk import session_env
from nl_sgtk.provider import NlSgtkProvider


def binding(user_id=41, app="editor", path="/run/example/owner.sock"):
    return {
        "NL_SGTK_SESSION_KEY": secrets.token_urlsafe(32),
        "NL_SGTK_USER_ID": str(user_id),
        "NL_SGTK_APPLICATION": app,
        "NL_SGTK_SESSION_SOCKET": path,
    }


@pytest.fixture
def local(monkeypatch):
    state = SimpleNamespace(env=binding(), requests=[], error=None,
                            response=None, calls=0)

    class Channel:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def settimeout(self, value):
            assert 0 < value <= 40

        def connect(self, endpoint):
            assert endpoint == state.env["NL_SGTK_SESSION_SOCKET"]

        def sendall(self, packet):
            assert packet.endswith(b"\n")
            self.packet = json.loads(packet)
            state.calls += 1

        def makefile(self, mode):
            assert mode == "rb"
            request = self.packet.pop("request")
            if self.packet != {
                "key": state.env["NL_SGTK_SESSION_KEY"],
                "user_id": 41, "application": "editor",
            }:
                return io.BytesIO(b'{"error":"denied"}')
            state.requests.append(request)
            if state.response is not None:
                return io.BytesIO(state.response)
            if state.error:
                return io.BytesIO(json.dumps({"error": state.error}).encode())
            item = {"type": "Task", "id": 18}
            data = {
                "context": {"context": {
                    "user": {"id": 41, "name": "Alpha", "login": "alpha"}
                }},
                "task": {"task": item},
                "tasks": {"tasks": [item]},
            }[request["op"]]
            return io.BytesIO(json.dumps(dict(data, user_id=41)).encode())

    def forbid(*args, **kwargs):
        pytest.fail("A delegated login cannot use fallback authentication")

    for name in ("_sgtk_login_cached", "_script_credentials",
                 "_personal_session", "update_user_cache"):
        monkeypatch.setattr(api, name, Mock(side_effect=forbid))
    monkeypatch.setattr(session_env, "socket", SimpleNamespace(
        AF_UNIX=object(), socket=lambda family: Channel(),
    ))
    for name, value in state.env.items():
        monkeypatch.setenv(name, value)
    return state


def test_automatic_personal_login_and_no_saved_identity(local):
    secret = local.env["NL_SGTK_SESSION_KEY"]
    params = nl_sgtk.read_session_environment()
    assert params.key == secret
    assert (params.user_id, params.application) == (41, "editor")
    client, user = nl_sgtk.sgtk_login(raise_on_error=True)
    assert user == {
        "id": 41, "name": "Alpha", "_login": "alpha", "type": "HumanUser",
    }
    assert nl_sgtk.get_user() == user == client.get_user()
    assert client.task(18)["id"] == 18
    assert client.find_tasks("  example  ") == [{"id": 18, "type": "Task"}]
    assert local.requests[-1] == {"op": "tasks", "search": "example"}
    assert len(local.requests) == 5
    for private in (params, client):
        assert secret not in repr(private)
        with pytest.raises(TypeError):
            pickle.dumps(private)
    client.close()
    with pytest.raises(api.TrackerAuthenticationError):
        client.context()
    assert nl_sgtk.get_user() == user


@pytest.mark.parametrize("name,bad", [
    ("NL_SGTK_SESSION_KEY", ""),
    ("NL_SGTK_SESSION_KEY", "bad\n"),
    ("NL_SGTK_USER_ID", "0"),
    ("NL_SGTK_USER_ID", "01"),
    ("NL_SGTK_USER_ID", "2147483648"),
    ("NL_SGTK_USER_ID", "4\n1"),
    ("NL_SGTK_APPLICATION", "invalid:label"),
    ("NL_SGTK_SESSION_SOCKET", "not/absolute"),
    ("NL_SGTK_SESSION_SOCKET", "/path/../other"),
    ("NL_SGTK_SESSION_SOCKET", "//server/remote.sock"),
])
def test_bad_launch_cannot_fall_back(local, monkeypatch, name, bad):
    monkeypatch.setenv(name, bad)
    assert nl_sgtk.sgtk_login() == (None, None)
    with pytest.raises(api.TrackerAuthenticationError):
        nl_sgtk.sgtk_login(raise_on_error=True)
    with pytest.raises(api.TrackerAuthenticationError):
        api.ensure_sgtk_user()
    with pytest.raises(api.TrackerAuthenticationError):
        api.renew_session(force=True)
    assert local.calls == 0


@pytest.mark.parametrize("name", list(binding()))
def test_missing_single_field_disables_fallback(local, monkeypatch, name):
    monkeypatch.delenv(name)
    assert nl_sgtk.get_user() is None
    assert local.calls == 0


@pytest.mark.parametrize("name,bad", [
    pytest.param("NL_SGTK_SESSION_KEY", secrets.token_urlsafe(32),
                 id="foreign-key"),
    ("NL_SGTK_USER_ID", "42"),
    ("NL_SGTK_APPLICATION", "other"),
])
def test_swapped_credentials_not_cached(local, monkeypatch, name, bad):
    provider = NlSgtkProvider()
    assert provider._connection()[1]["id"] == 41
    monkeypatch.setenv(name, bad)
    assert not nl_sgtk.get_user()
    with pytest.raises(api.TrackerAuthenticationError):
        provider._connection()


@pytest.mark.parametrize("payload", [
    b"", b"[1]", b"{}", b"not-json",
    pytest.param(b"x" * 49153, id="oversized-reply"),
    b'{"user_id":41,"context":{"user":{"id":42,"name":"Other"}}}',
    b'{"user_id":42,"context":{"user":{"id":41,"name":"Other"}}}',
    b'{"user_id":41,"context":{"user":{"id":41,"name":""}}}',
    b'{"user_id":41,"context":{"user":{"id":41,"name":"A","type":"ApiUser"}}}',
    b'{"error":"denied","user_id":41,"context":{"user":{"id":41,"name":"A"}}}',
])
def test_malformed_or_wrong_identity_fails_closed(local, payload):
    local.response = payload
    assert nl_sgtk.get_user() is None


def test_expiry_no_leak_and_restore(local, caplog):
    client, _ = nl_sgtk.login_from_environment(local.env)
    local.error = "reauthorize"
    with pytest.raises(api.TrackerSessionExpiredError):
        client.task(18)
    assert nl_sgtk.sgtk_login() == (None, None)
    local.error = local.env["NL_SGTK_SESSION_KEY"]
    with pytest.raises(api.TrackerAuthenticationError) as err:
        nl_sgtk.sgtk_login(raise_on_error=True)
    assert local.error not in str(err.value) + caplog.text
    local.error = None
    assert client.get_user()["id"] == 41
    with pytest.raises(ValueError):
        client.task(True)
    with pytest.raises(ValueError):
        client.find_tasks(" ")
    assert not hasattr(client, "update")


def test_no_binding():
    assert nl_sgtk.read_session_environment({}) is None
    with pytest.raises(api.TrackerAuthenticationError):
        nl_sgtk.login_from_environment({})


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="Unix sockets")
def test_two_fresh_interpreters_with_private_brokers(tmp_path):
    """Real process environments, owner checks and no site configuration."""
    src = Path(__file__).resolve().parents[1] / "src"
    code = """
import os, sys
sys.path.insert(0, sys.argv[1])
import nl_sgtk
client, user = nl_sgtk.sgtk_login(raise_on_error=True)
assert user['id'] == int(sys.argv[2]) and user['type'] == 'HumanUser'
assert client.get_user() == user == nl_sgtk.get_user()
for name in list(os.environ):
    if name.startswith('NL_SGTK_'):
        del os.environ[name]
assert nl_sgtk.sgtk_login() == (None, None)
print('OK')
"""
    barrier = threading.Barrier(2)

    def serve(ident):
        path = str(tmp_path / ("c%d" % ident))
        if len(path.encode()) > 103:
            raise RuntimeError("Test path exceeds portable socket limit")
        env = binding(ident, "editor", path)
        child = dict(os.environ)
        child.pop("STUDIO_SHOTGUN_LINK", None)
        child.update(env)
        with socket.socket(socket.AF_UNIX) as server:
            server.settimeout(12)
            server.bind(path)
            server.listen()
            barrier.wait(timeout=10)
            proc = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", code, str(src), str(ident)],
                env=child, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            try:
                for _ in range(3):
                    stream, _ = server.accept()
                    with stream:
                        stream.settimeout(4)
                        with stream.makefile("rb") as reader:
                            request = json.loads(reader.readline(50000))
                        assert request["application"] == "editor"
                        assert request["user_id"] == ident
                        assert request["request"] == {"op": "context"}
                        assert secrets.compare_digest(
                            request["key"], env["NL_SGTK_SESSION_KEY"])
                        reply = dict(user_id=ident, context={
                            "user": {"name": "Test", "id": ident}})
                        stream.sendall(json.dumps(reply).encode())
                out, err = proc.communicate(timeout=10)
                assert proc.returncode == 0 and out.strip() == b"OK"
                assert env["NL_SGTK_SESSION_KEY"].encode() not in out + err
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(serve, (31, 32)))
