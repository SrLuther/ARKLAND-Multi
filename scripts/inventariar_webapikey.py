"""Inventário SOMENTE LEITURA da WebApiKey em arquivos de configuração (nunca imprime valores).

Uso: python scripts/inventariar_webapikey.py --root <pasta> [--root <pasta2>] [--json]

Para cada ``config.json``/``catalog*.json``/``catalogo*.json`` sob as raízes que contenha o campo ``WebApiKey``
(em qualquer nível), informa apenas o estado: ``presente`` | ``vazia`` | ``invalida``. Serve para saber, antes de
sincronizar o catálogo versionado (agora com chave vazia), quais mapas ainda dependem da chave vinda do catálogo
compartilhado antigo e perderiam a autenticação.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Iterator

_NAMES = ("config.json", "catalog.json", "catalogo.json")
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "obj"}


def _find(node: object) -> Iterator[object]:
    """Gera cada valor associado a uma chave ``WebApiKey`` na árvore JSON."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "WebApiKey":
                yield value
            else:
                yield from _find(value)
    elif isinstance(node, list):
        for item in node:
            yield from _find(item)


def classify(path: Path) -> str | None:
    """Retorna o estado da WebApiKey no arquivo, ou ``None`` se o campo não existe."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    states = []
    for value in _find(data):
        if isinstance(value, str):
            states.append("presente" if value.strip() else "vazia")
        else:
            states.append("invalida")
    if not states:
        return None
    return "presente" if "presente" in states else states[0]


def scan(roots: list[Path]) -> list[dict[str, str]]:
    """Varre as raízes e devolve ``[{"arquivo", "estado"}]`` (sem valores)."""
    out: list[dict[str, str]] = []
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
            for name in filenames:
                if name.lower() in _NAMES or name.lower().startswith(("catalog", "catalogo")) and name.endswith(".json"):
                    state = classify(Path(dirpath) / name)
                    if state:
                        out.append({"arquivo": str(Path(dirpath) / name), "estado": state})
    return out


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada de linha de comando."""
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--root", action="append", required=True, type=Path)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rows = scan(args.root)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for row in rows:
            print(f"{row['estado']:9s} {row['arquivo']}")
        print(f"-- {len(rows)} arquivo(s); valores nunca exibidos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
