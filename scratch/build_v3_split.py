"""Split server/ros_server.py into the V3 modules. One-shot structural move.

Session globals stay in sessions.state. Module-level helpers stay in lobby.runtime.
GateUDP's socket methods stay in network.udp.gateway. Athlete methods move to
protocol.athlete.handlers.requests and are reached through GateUDP.__getattr__.
"""

from __future__ import annotations

import ast
import io
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = ROOT / "server" / "ros_server.py"
SERVER = ROOT / "server"

SESSION_NAMES = {
    "CURRENT_BF_KEY",
    "CURRENT_SESSION_U32",
    "LOGIN_STATE",
    "_ACTIVE",
    "_SESSIONS",
    "_stash",
    "_activate",
    "_new_session",
}
SESSION_ASSIGN = {
    "CURRENT_BF_KEY",
    "CURRENT_SESSION_U32",
    "LOGIN_STATE",
    "_ACTIVE",
    "_SESSIONS",
}
KEEP_METHODS = {
    "__init__",
    "connection_made",
    "_drop_stale_channel",
    "_drop_dead_peer",
    "_abandon_match",
    "datagram_received",
    "_bind_session",
    "_select_session",
    "_enter_addr",
    "_keepalive",
    "_send_bundle",
}
SKIP_FUNCS = {
    "main",
    "start_tcp_gate",
    "handle_gate_client",
    "_stash",
    "_activate",
    "_new_session",
}


def read_src() -> str:
    return SRC_PATH.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")


def span(node: ast.AST) -> tuple[int, int]:
    start = node.lineno
    decos = getattr(node, "decorator_list", None) or []
    if decos:
        start = min(start, *(item.lineno for item in decos))
    return start, node.end_lineno


def slice_lines(lines: list[str], start: int, end: int) -> str:
    return "".join(lines[start - 1 : end])


def assigned_names(node: ast.AST) -> list[str]:
    names = []
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                names.append(target.id)
    elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        names.append(node.target.id)
    return names


def strip_session_globals(src: str) -> str:
    out = []
    for line in src.splitlines(keepends=True):
        raw = line.lstrip()
        indent = line[: len(line) - len(raw)]
        code = raw.split("#", 1)[0].strip()
        if code.startswith("global "):
            parts = [part.strip() for part in code[len("global ") :].split(",")]
            keep = [part for part in parts if part and part not in SESSION_ASSIGN]
            if not keep:
                out.append("\n")
                continue
            nl = "\n" if line.endswith("\n") else ""
            out.append(f"{indent}global {', '.join(keep)}{nl}")
            continue
        out.append(line)
    return "".join(out)


def _significant(tokens, index: int, step: int):
    index += step
    skip = {tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER}
    while 0 <= index < len(tokens) and tokens[index].type in skip:
        index += step
    if 0 <= index < len(tokens):
        return tokens[index]
    return None


def qualify(src: str, mapping: dict[str, str]) -> str:
    """Insert qualifier dots in front of names. mapping values are module identifiers."""
    if not mapping:
        return src
    lines = src.splitlines(keepends=True)
    tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))

    def position(row: int, col: int) -> int:
        return sum(len(lines[i]) for i in range(row - 1)) + col

    depth = 0
    inserts: list[tuple[int, str]] = []
    for index, tok in enumerate(tokens):
        if tok.type == tokenize.OP and tok.string in {"(", "[", "{"}:
            depth += 1
        elif tok.type == tokenize.OP and tok.string in {")", "]", "}"}:
            depth -= 1
        if tok.type != tokenize.NAME or tok.string not in mapping:
            continue
        prev = _significant(tokens, index, -1)
        nxt = _significant(tokens, index, 1)
        if prev and prev.type == tokenize.OP and prev.string == ".":
            continue
        if prev and prev.type == tokenize.NAME and prev.string in {
            "def",
            "class",
            "global",
            "as",
            "import",
            "from",
            "lambda",
        }:
            continue
        # Keyword argument or parameter default: the name before "=" is not a value.
        if depth > 0 and nxt and nxt.type == tokenize.OP and nxt.string == "=":
            continue
        inserts.append((position(tok.start[0], tok.start[1]), mapping[tok.string] + "."))
    for at, text in sorted(inserts, reverse=True):
        src = src[:at] + text + src[at:]
    return src


def prepare(src: str, mapping: dict[str, str]) -> str:
    return qualify(strip_session_globals(src), mapping)


def main() -> None:
    src = read_src()
    lines = src.splitlines(keepends=True)
    tree = ast.parse(src)
    imports = []
    runtime_nodes = []
    runtime_assigned = []
    runtime_funcs = []
    gate_class = None
    start_tcp = None
    handle_gate = None
    session_funcs = {}

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = getattr(node, "module", "") or ""
            if module == "network.http.server":
                continue
            imports.append(slice_lines(lines, *span(node)))
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in {"_stash", "_activate", "_new_session"}:
                session_funcs[node.name] = slice_lines(lines, *span(node))
                continue
            if node.name == "start_tcp_gate":
                start_tcp = slice_lines(lines, *span(node))
                continue
            if node.name == "handle_gate_client":
                handle_gate = slice_lines(lines, *span(node))
                continue
            if node.name == "main":
                continue
            runtime_nodes.append(slice_lines(lines, *span(node)))
            runtime_funcs.append(node.name)
            continue
        if isinstance(node, ast.ClassDef) and node.name == "GateUDP":
            gate_class = node
            continue
        names = assigned_names(node)
        if names and all(name in SESSION_ASSIGN for name in names):
            continue
        runtime_nodes.append(slice_lines(lines, *span(node)))
        runtime_assigned.extend(name for name in names if name not in SESSION_ASSIGN)

    if gate_class is None or start_tcp is None or handle_gate is None:
        raise SystemExit("missing GateUDP, start_tcp_gate, or handle_gate_client")
    for name in ("_stash", "_activate", "_new_session"):
        if name not in session_funcs:
            raise SystemExit(f"missing {name}")

    import_block = "\n".join(chunk.rstrip() for chunk in imports) + "\n"
    session_map = {name: "session_state" for name in SESSION_NAMES}
    runtime_map = {name: "runtime" for name in runtime_funcs}
    runtime_map.update({name: "runtime" for name in runtime_assigned})
    runtime_map["asyncio"] = "runtime"
    runtime_map["load_accounts"] = "runtime"
    runtime_map["save_account"] = "runtime"
    runtime_map["handle_gate_client"] = "tcp_gate"

    runtime_body = prepare("\n".join(chunk.rstrip() for chunk in runtime_nodes) + "\n", session_map)
    kept = []
    moved = []
    for item in gate_class.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        text = prepare(slice_lines(lines, *span(item)), {**session_map, **runtime_map})
        if item.name == "__init__":
            if not text.endswith("\n"):
                text += "\n"
            text += "        self._athlete_handlers = AthleteHandlers(self)\n"
        if item.name in KEEP_METHODS:
            kept.append(text)
        else:
            moved.append(text)

    start_tcp_text = prepare(start_tcp, {**session_map, **runtime_map})

    def join_chunks(chunks: list[str]) -> str:
        parts = []
        for chunk in chunks:
            parts.append(chunk if chunk.endswith("\n") else chunk + "\n")
        return "".join(parts)

    state_py = (
        '"""Active login swapped into module globals.\n'
        "\n"
        "The Mercury socket and the BaseApp socket of one client use different UDP\n"
        "ports. Packet handlers still read the current login from these names.\n"
        '``GateUDP`` calls ``_activate`` before it handles that client\'s packet or timer.\n'
        '"""\n'
        "\n"
        "import time\n"
        "\n"
        "import infrastructure.api.account_link as account_link\n"
        "\n"
        "CURRENT_BF_KEY = None\n"
        "CURRENT_SESSION_U32 = None\n"
        "LOGIN_STATE = None\n"
        "_ACTIVE = None\n"
        "_SESSIONS = []\n"
        "\n\n"
        + session_funcs["_stash"].rstrip()
        + "\n\n\n"
        + session_funcs["_activate"].rstrip()
        + "\n\n\n"
        + session_funcs["_new_session"].rstrip()
        + "\n"
    )

    runtime_py = (
        '"""Lobby and account helpers used by the UDP gate.\n'
        "\n"
        "Importing this module warms the Supply catalogue and does not bind a socket.\n"
        '"""\n'
        "\n"
        + import_block
        + "import sessions.state as session_state\n"
        "\n"
        + runtime_body.rstrip()
        + "\n"
    )

    gate_tcp = (
        '"""TCP gate connection log. Sockets are opened by ``start_tcp_gate``."""\n'
        "\n"
        "import os\n"
        "import struct\n"
        "\n"
        "from core.paths import TCP_CAPTURE_FILE\n"
        "\n\n"
        + handle_gate.rstrip()
        + "\n"
    )

    gateway_py = (
        '"""UDP gate controller.\n'
        "\n"
        "Datagram parsing, session selection, keepalive, and packet sending stay here.\n"
        "Athlete request bodies live on ``AthleteHandlers`` and are looked up through\n"
        "``__getattr__`` so ``datagram_received`` still calls ``self._dispatch_athlete``.\n"
        '"""\n'
        "\n"
        + import_block
        + "import lobby.runtime as runtime\n"
        "import network.tcp.gate as tcp_gate\n"
        "import sessions.state as session_state\n"
        "from protocol.athlete.handlers.requests import AthleteHandlers\n"
        "\n"
        "account_link = runtime.account_link\n"
        "server_registry = runtime.server_registry\n"
        "HOST_IP = runtime.HOST_IP\n"
        "HTTP_PORT = runtime.HTTP_PORT\n"
        "HTTPS_PORT = runtime.HTTPS_PORT\n"
        "GATE_TCP_PORT = runtime.GATE_TCP_PORT\n"
        "CERT_DIR = runtime.CERT_DIR\n"
        "LOCAL_SERVER_IP = runtime.LOCAL_SERVER_IP\n"
        "\n\n"
        "class GateUDP(asyncio.DatagramProtocol):\n"
        + join_chunks(kept)
        + "    def __getattr__(self, name):\n"
        '        handlers = self.__dict__.get("_athlete_handlers")\n'
        '        if handlers is None or name in {"__init__", "__getattr__"}:\n'
        "            raise AttributeError(name)\n"
        "        if name in type(handlers).__dict__:\n"
        "            return getattr(handlers, name)\n"
        "        raise AttributeError(name)\n"
        "\n\n"
        + start_tcp_text.rstrip()
        + "\n\n\n"
        "from network.http.server import (  # noqa: E402\n"
        "    LoggingTLSServer,\n"
        "    RoSHTTPHandler,\n"
        "    Stub8080Handler,\n"
        "    start_http_server,\n"
        "    start_https_server,\n"
        "    start_stub_8080,\n"
        ")\n"
    )

    handlers_py = (
        '"""Athlete request families.\n'
        "\n"
        "Methods keep the ``GateUDP`` attribute names. Names that are not defined here\n"
        "fall through to the UDP controller (session caches, keepalive, ``_send_bundle``).\n"
        '"""\n'
        "\n"
        + import_block
        + "import lobby.runtime as runtime\n"
        "import sessions.state as session_state\n"
        "\n\n"
        "class AthleteHandlers:\n"
        "    def __init__(self, gate):\n"
        '        self.__dict__["_gate"] = gate\n'
        "\n"
        "    def __getattr__(self, name):\n"
        '        gate = self.__dict__["_gate"]\n'
        "        for cls in type(gate).__mro__:\n"
        "            if name in cls.__dict__:\n"
        "                return getattr(gate, name)\n"
        "        if name in gate.__dict__:\n"
        "            return gate.__dict__[name]\n"
        "        raise AttributeError(name)\n"
        "\n"
        + join_chunks(moved)
    )

    files = {
        SERVER / "sessions" / "state.py": state_py,
        SERVER / "lobby" / "runtime.py": runtime_py,
        SERVER / "network" / "tcp" / "gate.py": gate_tcp,
        SERVER / "network" / "udp" / "gateway.py": gateway_py,
        SERVER / "protocol" / "athlete" / "handlers" / "__init__.py": (
            '"""Athlete request handlers. Importing this package does not open a socket."""\n'
        ),
        SERVER / "protocol" / "athlete" / "handlers" / "requests.py": handlers_py,
    }
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)} ({text.count(chr(10))} lines)")
    print(f"kept methods: {len(kept)} moved methods: {len(moved)} runtime funcs: {len(runtime_funcs)}")


if __name__ == "__main__":
    main()
