"""Split battle/wire.py into battle/wire/ without changing encoded bytes."""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "server" / "battle" / "wire.py"
PKG = ROOT / "server" / "battle" / "wire"

ADOPT = '''def _adopt(match):
    """Move a match object created before a hot reload of this module onto the current Match class,
    so methods added or changed since then are found (self.zone_start etc.)."""
    if match is not None and type(match) is not Match and type(match).__name__ == "Match":
        match.__class__ = Match
    return match
'''

ADOPT_NEW = '''def _adopt(match):
    """Move a match object created before a hot reload onto the current Match class."""
    if match is not None and type(match).__name__ == "Match":
        from battle.wire.match import Match
        if type(match) is not Match:
            match.__class__ = Match
    return match
'''


def main() -> None:
    src = SRC.read_text(encoding="utf-8").replace("\r\n", "\n")
    if ADOPT not in src:
        raise SystemExit("adopt function text not found")
    src = src.replace(ADOPT, ADOPT_NEW, 1)
    lines = src.splitlines(keepends=True)
    tree = ast.parse(src)
    class_node = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Match")
    start, end = class_node.lineno, class_node.end_lineno
    class_src = "".join(lines[start - 1 : end])
    codec_lines = lines[: start - 1] + lines[end:]
    codec = "".join(codec_lines)
    codec_tree = ast.parse(codec)
    names = []
    for node in codec_tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.append(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
    # Stable, unique, keep definition order.
    seen = set()
    ordered = []
    for name in names:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    all_list = ",\n    ".join(repr(name) for name in ordered)
    import_list = ",\n    ".join(ordered)
    codec = codec.rstrip() + f"\n\n__all__ = [\n    {all_list},\n]\n"
    match = (
        '"""Match state for one battle. Encoding helpers live in battle.wire.codec."""\n'
        "\n"
        "import json\n"
        "import math\n"
        "import os\n"
        "import pickle\n"
        "import struct\n"
        "\n"
        "import protocol.codecs.bwdefs as bwdefs\n"
        "from core.paths import EXTRACT_DIR, SERVER_ROOT\n"
        "\n"
        "from battle.wire.codec import (\n"
        f"    {import_list},\n"
        ")\n"
        "\n"
        + class_src.rstrip()
        + "\n"
    )
    init = (
        '"""Battle wire encoding.\n'
        "\n"
        "``codec`` builds ClientInterface messages. ``match`` holds one match.\n"
        "Importing this package does not open a socket.\n"
        '"""\n'
        "\n"
        "from battle.wire.codec import (\n"
        f"    {import_list},\n"
        ")\n"
        "from battle.wire.match import Match\n"
        "\n"
        "__all__ = [\n"
        f"    {all_list},\n"
        '    "Match",\n'
        "]\n"
        "\n"
        "\n"
        "def wire_mtime() -> float:\n"
        '    """Newest source mtime across the wire package (hot reload)."""\n'
        "    import os\n"
        "\n"
        "    from battle.wire import codec as codec_mod\n"
        "    from battle.wire import match as match_mod\n"
        "\n"
        "    return max(os.path.getmtime(path) for path in (__file__, codec_mod.__file__, match_mod.__file__))\n"
        "\n"
        "\n"
        "def reload_all():\n"
        '    """Reload codec and match, then rebind this package\'s public names."""\n'
        "    import importlib\n"
        "\n"
        "    from battle.wire import codec as codec_mod\n"
        "    from battle.wire import match as match_mod\n"
        "\n"
        "    importlib.reload(codec_mod)\n"
        "    importlib.reload(match_mod)\n"
        "    exported = globals()\n"
        "    for name in codec_mod.__all__:\n"
        "        exported[name] = getattr(codec_mod, name)\n"
        "    exported[\"Match\"] = match_mod.Match\n"
        "    return match_mod.Match\n"
    )
    if PKG.exists():
        shutil.rmtree(PKG)
    SRC.unlink()
    PKG.mkdir()
    (PKG / "codec.py").write_text(codec, encoding="utf-8", newline="\n")
    (PKG / "match.py").write_text(match, encoding="utf-8", newline="\n")
    (PKG / "__init__.py").write_text(init, encoding="utf-8", newline="\n")
    print(f"codec names {len(ordered)} class lines {class_src.count(chr(10))}")


if __name__ == "__main__":
    main()
