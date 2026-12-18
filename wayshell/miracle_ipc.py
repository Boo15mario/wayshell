"""Minimal i3-IPC client for MiracleWM.

MiracleWM exposes an i3/sway-compatible IPC unix socket in
$XDG_RUNTIME_DIR named miracle-wm-ipc.<uid>.<pid>.sock and ships the
`miraclemsg` tool that speaks to it. This module implements the wire
protocol directly (magic "i3-ipc", uint32 LE payload length, uint32 LE
message type) so the panel does not need to shell out for every query,
and so it can subscribe to workspace events.

Message types (i3-ipc):
  0 RUN_COMMAND   1 GET_WORKSPACES   2 SUBSCRIBE   3 GET_OUTPUTS
  4 GET_TREE      7 GET_VERSION
Event messages have the top bit set: (1 << 31) | event_id, where
event_id 0 = workspace, 1 = output, 2 = mode, 3 = window, ...
"""
import glob
import json
import os
import re
import socket
import struct

MAGIC = b"i3-ipc"
RUN_COMMAND = 0
GET_WORKSPACES = 1
SUBSCRIBE = 2
GET_OUTPUTS = 3
GET_TREE = 4
GET_VERSION = 7
EVENT_WORKSPACE = (1 << 31) | 0

# Hermes finding #15 (accepted scope): every IPC socket operation is
# bounded by a timeout so a compositor endpoint that accepts a
# connection but never answers fails the call instead of freezing
# the caller (the panel's GTK thread) forever. Moving IPC fully off
# the GTK thread would be a redesign and is deliberately NOT done
# here; bounded timeouts plus the panel's existing catch-and-log
# handling at every call site is the pragmatic fix.
CONNECT_TIMEOUT = 2.0
READ_TIMEOUT = 3.0
# Subscription sockets wait for events; a longer timeout lets the
# reader loop notice a dead endpoint without busy-polling.
EVENT_TIMEOUT = 10.0
# Sanity bound on a single IPC payload.
MAX_PAYLOAD = 16 * 1024 * 1024

# Hermes finding #16: workspace names are interpolated into an IPC
# command string, so they must never carry command syntax. The safe
# set is a single token of letters, digits, dot, underscore or dash,
# not starting with a dash (which a parser could read as a flag).
_SAFE_WORKSPACE_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$")


def build_workspace_command(name):
    """Return the IPC command that switches to workspace `name`.

    Why not "workspace number <n>": MiracleWM does NOT implement
    i3's numeric form — verified in the Access OS prototype VM
    (2026-12-17, recorded in panel.py and the wayshell README):
    sending "workspace number 2" created a workspace literally
    named "number". Names are the only working selector in
    MiracleWM, so the name is strictly validated instead: anything
    outside the safe single-token set above (whitespace, ';', ',',
    quotes, ...) raises IPCError and no command is sent. A crafted
    name such as "work; exec example-command" can therefore never
    reach the compositor's command parser.
    """
    if not isinstance(name, str) or not _SAFE_WORKSPACE_NAME.match(name):
        raise IPCError("unsafe workspace name: %r" % (name,))
    return "workspace %s" % name


def find_socket(runtime_dir=None):
    """Locate the MiracleWM IPC socket. Returns a path or None."""
    rd = runtime_dir or os.environ.get("XDG_RUNTIME_DIR") or ""
    cands = sorted(glob.glob(os.path.join(rd, "miracle-wm-ipc.*.sock")))
    if cands:
        return cands[-1]
    for env in ("MIRACLE_WM_IPC", "MIRACLE_IPC_SOCKET", "SWAYSOCK", "I3SOCK"):
        val = os.environ.get(env)
        if val and os.path.exists(val):
            return val
    return None


class IPCError(Exception):
    pass


class IPC:
    def __init__(self, path):
        self.path = path

    # -- low level -----------------------------------------------------
    @staticmethod
    def _read_exact(sock, n):
        data = b""
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                raise IPCError("ipc socket closed early")
            data += chunk
        return data

    @classmethod
    def _read_msg(cls, sock):
        header = cls._read_exact(sock, 14)
        if header[:6] != MAGIC:
            raise IPCError("bad ipc magic: %r" % header[:6])
        length, mtype = struct.unpack("<II", header[6:14])
        if length > MAX_PAYLOAD:
            raise IPCError("ipc payload too large: %d" % length)
        payload = cls._read_exact(sock, length) if length else b""
        return mtype, payload

    @staticmethod
    def _encode(msg_type, payload):
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        return MAGIC + struct.pack("<II", len(payload), msg_type) + payload

    def _request(self, msg_type, payload=b""):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(CONNECT_TIMEOUT)
            sock.connect(self.path)
            sock.settimeout(READ_TIMEOUT)
            sock.sendall(self._encode(msg_type, payload))
            _mtype, resp = self._read_msg(sock)
            return resp
        except socket.timeout as exc:
            raise IPCError("ipc request timed out: %s" % exc)
        except OSError as exc:
            raise IPCError("ipc request failed: %s" % exc)
        finally:
            sock.close()

    # -- public API ----------------------------------------------------
    def get_workspaces(self):
        return json.loads(self._request(GET_WORKSPACES).decode("utf-8"))

    def get_version(self):
        return json.loads(self._request(GET_VERSION).decode("utf-8"))

    def command(self, cmd):
        """Run an i3-style command string, e.g. 'workspace 2'. Returns the
        parsed reply list ([{"success": true}, ...])."""
        return json.loads(self._request(RUN_COMMAND, cmd).decode("utf-8"))

    def switch_workspace(self, name):
        """Switch to a workspace by name, with the name strictly
        validated first (see build_workspace_command). Raises
        IPCError without sending anything for an unsafe name."""
        return self.command(build_workspace_command(name))

    def subscribe_workspace_events(self):
        """Open a subscription socket for workspace events. Returns the
        socket; call read_event(sock) on it (blocking)."""
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(CONNECT_TIMEOUT)
            sock.connect(self.path)
            sock.settimeout(READ_TIMEOUT)
            sock.sendall(self._encode(SUBSCRIBE, json.dumps(["workspace"])))
            _mtype, resp = self._read_msg(sock)  # subscription reply
        except socket.timeout as exc:
            sock.close()
            raise IPCError("ipc subscribe timed out: %s" % exc)
        except OSError as exc:
            sock.close()
            raise IPCError("ipc subscribe failed: %s" % exc)
        result = json.loads(resp.decode("utf-8"))
        if not result.get("success", False):
            sock.close()
            raise IPCError("subscribe failed: %r" % result)
        # Event reads get a bounded wait; read_event callers treat a
        # timeout as "no event yet" and keep listening (panel does).
        sock.settimeout(EVENT_TIMEOUT)
        return sock

    @classmethod
    def read_event(cls, sock):
        mtype, payload = cls._read_msg(sock)
        return mtype, json.loads(payload.decode("utf-8")) if payload else {}
