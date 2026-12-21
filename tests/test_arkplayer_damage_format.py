"""Formato do texto de dano do ArkPlayer: 9000 → 9k, 27000 → 27k."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "plugin/ArkPlayer/src/DamageFormat.h"
DAMAGE = ROOT / "plugin/ArkPlayer/src/PlayerDamage.cpp"

CASES = {
    2563000: "2.6kk",
    999: "999",
    1000000: "1kk",
    999500: "999.5k",
    95863: "95.9k",
    9000: "9k",
    27000: "27k",
    36000: "36k",
    100000000: "100kk",
    1000: "1k",
    1500: "1.5k",
}


def format_damage(amount: int) -> str:
    """Espelho de ArkPlayer::FormatDamageAmount."""
    if amount <= 0:
        return "0"
    ks = 0
    n = amount
    while n >= 1000 and ks < 8:
        nxt = n // 1000
        rem = n % 1000
        if nxt >= 1000:
            n = nxt
            ks += 1
            continue
        ks += 1
        tenth = (rem + 50) // 100
        n = nxt
        if tenth >= 10:
            n += 1
            tenth = 0
        if n >= 1000:
            continue
        out = str(n)
        if tenth:
            out += "." + str(tenth)
        out += "k" * ks
        return out
    return str(n)


def test_format_damage_examples():
    for amount, expected in CASES.items():
        got = format_damage(amount)
        assert got == expected
        assert "," not in got
        assert " " not in got


def test_plugin_sends_screen_text_and_keeps_damage():
    src = DAMAGE.read_text(encoding="utf-8")
    assert "FormatDamageAmount" in src
    assert "ClientServerSOTFNotificationCustom" not in src
    assert "ClientServerChatDirectMessage" not in src
    assert "SendChatMessage" not in src
    assert "pc->ClientAddFloatingText" in src
    assert "bShowFloatingDamageTextField()" in src
    assert "flag = true" in src
    assert re.search(r"(?<![\w])flag = false", src) is None
    assert "return applied" in src
    assert "damage =" not in src
    # O inteiro nativo (9,000) não é encaminhado.
    assert "Hook_AShooterPlayerController_ClientAddFloatingDamageText" in src
    assert "void Hook_AShooterPlayerController_ClientAddFloatingDamageText(AShooterPlayerController*, FVector_NetQuantize, int, int) {}" in src


def _transpile_header_to_python(header_text: str):
    """Traduz, linha a linha, o corpo REAL de ``FormatDamageAmount`` (DamageFormat.h) para Python e o executa.

    O teste nao compila C++ (nenhum subprocesso/vswhere/cl: o ambiente isolado os bloqueia). Em vez disso valida
    o proprio texto do cabecalho: o subconjunto de C++ usado pela funcao e traduzido mecanicamente e qualquer
    linha fora do subconjunto conhecido faz o teste FALHAR (fail-closed), em vez de ser ignorada.
    """
    m = re.search(r"inline std::string FormatDamageAmount\(long long amount\) \{(.*?)\n\}\n", header_text, re.S)
    assert m, "FormatDamageAmount nao encontrada em DamageFormat.h"
    out = ["def FormatDamageAmount(amount):"]
    depth = 1
    decl = re.compile(r"^(?:const\s+)?(?:long long|int|std::string)\s+(\w+)\s*=\s*(.+);$")
    for raw in m.group(1).splitlines():
        line = raw.split("//")[0].strip()
        if not line:
            continue
        if line == "}":
            depth -= 1
            assert depth >= 1, "chaves desbalanceadas"
            continue
        opener = line.endswith("{")
        if opener:
            line = line[:-1].strip()
        line = re.sub(r"static_cast<size_t>\((\w+)\)", r"\1", line)
        line = re.sub(r"static_cast<int>\(", "int(", line)
        line = re.sub(r"static_cast<char>\(", "_ch(", line)
        line = re.sub(r"'(.)'\s*\+", r"ord('\1') +", line)
        line = line.replace("std::to_string(", "str(").replace("&&", " and ").replace("||", " or ")
        line = re.sub(r"(?<=[\w)\s])/(?=[\s\w(])", "//", line)
        if (md := decl.match(line)):
            stmt = f"{md.group(1)} = {md.group(2)}"
        elif (mi := re.match(r"^(if|while) \((.+)\)$", line)):
            stmt = f"{mi.group(1)} {mi.group(2)}:"
            assert opener
        elif (mi := re.match(r"^(\w+) = ([^;=]+);$", line)):
            stmt = f"{mi.group(1)} = {mi.group(2)}"
        elif (mi := re.match(r"^if \((.+)\) (return .+|continue);$", line)):
            stmt = f"if {mi.group(1)}: {mi.group(2)}"
        elif (mi := re.match(r"^\+\+(\w+);$", line)):
            stmt = f"{mi.group(1)} += 1"
        elif (mi := re.match(r"^(\w+)\.push_back\((.+)\);$", line)):
            stmt = f"{mi.group(1)} += _ch({mi.group(2)})"
        elif (mi := re.match(r"^(\w+)\.append\((\w+), '(.)'\);$", line)):
            stmt = f"{mi.group(1)} += '{mi.group(3)}' * {mi.group(2)}"
        elif re.match(r"^(return [^;]+|continue);$", line):
            stmt = line.rstrip(";")
        else:
            raise AssertionError(f"linha C++ fora do subconjunto traduzivel: {raw.strip()!r}")
        out.append("    " * depth + stmt)
        if opener:
            depth += 1
    assert depth == 1, "chaves desbalanceadas"
    ns: dict = {"_ch": lambda v: v if isinstance(v, str) else chr(v), "ord": ord, "str": str, "int": int}
    exec(compile("\n".join(out), "DamageFormat.h(transpiled)", "exec"), ns)  # noqa: S102 - codigo do proprio repo
    return ns["FormatDamageAmount"]


def test_cpp_format_matches_header():
    header = HEADER.read_text(encoding="utf-8")
    assert "namespace ArkPlayer" in header and "inline std::string FormatDamageAmount(long long amount)" in header
    cpp_format = _transpile_header_to_python(header)
    for amount, expected in CASES.items():
        assert cpp_format(amount) == expected, (amount, expected)
    # O cabecalho C++ e o espelho Python devem concordar em toda a faixa relevante (inclui fronteiras de arredondamento).
    probes = set(range(-3, 3000)) | {10**k + d for k in range(3, 15) for d in (-501, -500, -51, -50, -1, 0, 1, 49, 50, 51, 499, 500, 501)}
    probes |= {999499, 999500, 999949, 999950, 999999, 1000000, 1049999, 1050000, 2563000, 99999999, 100000000}
    for amount in sorted(probes):
        assert cpp_format(amount) == format_damage(amount), amount
