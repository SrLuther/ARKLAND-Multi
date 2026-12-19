"""sitecustomize copiado para o sandbox: reinstala a guarda em subprocessos Python."""
import os
import sys

if os.environ.get("ARKLAND_TEST_SANDBOX") and os.environ.get("ARKLAND_TEST_GUARD_CFG"):
    try:
        import _ark_guard

        _ark_guard.install_from_file(os.environ["ARKLAND_TEST_GUARD_CFG"])
    except BaseException as exc:  # fail-closed: filho sem guarda nao pode rodar
        sys.stderr.write(f"ARKLAND-ISOLAMENTO: falha ao instalar guarda no filho: {type(exc).__name__}\n")
        sys.stderr.flush()
        os._exit(97)
