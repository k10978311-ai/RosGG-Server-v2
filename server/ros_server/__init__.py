"""Compatibility name for the split gateway.

The process starts at ``core.bootstrap``. This package only forwards names.
It does not rebind other modules. Tests that drop entries from ``sys.modules``
call ``ros_server.bind.bind_for_tests`` themselves.
"""

from __future__ import annotations

import sys
import types

_STATE_NAMES = frozenset({
    "LOGIN_STATE",
    "_ACTIVE",
    "_SESSIONS",
    "CURRENT_BF_KEY",
    "CURRENT_SESSION_U32",
})

_runtime = None
_state = None
_udp = None
_http = None


def __getattr__(name):
    if _state is not None and (name in _STATE_NAMES or hasattr(_state, name)):
        return getattr(_state, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _RosServer(types.ModuleType):
    def __setattr__(self, name, value):
        if name.startswith("__"):
            super().__setattr__(name, value)
            return
        if _state is not None and name in _STATE_NAMES:
            setattr(_state, name, value)
            return
        if _runtime is not None and hasattr(_runtime, name):
            setattr(_runtime, name, value)
            if name == "ACCOUNTS_FILE":
                import infrastructure.persistence.accounts as accounts
                accounts.PATH = value
        super().__setattr__(name, value)


def _copy_public(module, source) -> None:
    for name, value in vars(source).items():
        if name.startswith("__") or name in _STATE_NAMES:
            continue
        if name not in module.__dict__:
            module.__dict__[name] = value


def _install() -> None:
    global _runtime, _state, _udp, _http
    module = _RosServer(__name__)
    module.__file__ = __file__
    module.__package__ = __package__
    module.__loader__ = __loader__
    module.__spec__ = __spec__
    module.__path__ = __path__
    module.__dict__["__getattr__"] = __getattr__
    sys.modules[__name__] = module

    import lobby.runtime as runtime
    import network.http.server as http
    import network.udp.gateway as udp
    import sessions.state as state

    _runtime = runtime
    _state = state
    _udp = udp
    _http = http
    _copy_public(module, runtime)
    _copy_public(module, state)
    _copy_public(module, udp)
    _copy_public(module, http)


_install()
