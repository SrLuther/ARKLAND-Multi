from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Segunda barreira (fail-closed): o plugin ark_test_isolation.plugin deve ter sido carregado
# via pytest.ini ANTES deste conftest. Se alguem sobrescrever addopts, a sessao aborta aqui.
from ark_test_isolation import require_active  # noqa: E402

require_active()
