"""Gera as cores do painel a partir de divulgacao/marca/tokens.json.

Na raiz do projeto, rode python ferramentas/marca/gerar_tokens.py.
A maquete e o Rhino servem só a pasta web, por isso ela recebe a mesma folha.
"""
import json
from pathlib import Path


def gerar_css(tokens):
    linhas = [
        "/* Gerado de divulgacao/marca/tokens.json por ferramentas/marca/gerar_tokens.py. */",
        ":root {",
    ]
    for grupo, cores in tokens["cor"].items():
        for cor in cores.values():
            arara = cor["$extensions"]["arara"]
            nome = arara["css"]
            modos = arara.get("modos", {})
            # Só a paleta da marca e as séries de gráficos não têm versão do painel.
            if grupo in ("base", "modulo") and "painel_legado" not in modos:
                raise ValueError(f"Falta painel_legado em {nome}")
            valor = modos.get("painel_legado", cor["$value"])
            linhas.append(f"  {nome}: {valor};")

    trilho = tokens["espaco"]["4xl"]
    linhas.append(f'  {trilho["$extensions"]["arara"]["css"]}: {trilho["$value"]};')
    linhas.append("}")
    return "\n".join(linhas) + "\n"


if __name__ == "__main__":
    raiz = Path(__file__).resolve().parents[2]
    marca = raiz / "divulgacao/marca"
    tokens = json.loads((marca / "tokens.json").read_text(encoding="utf-8"))
    css = gerar_css(tokens)
    for pasta in (marca, raiz / "plugin/web"):
        (pasta / "tokens.css").write_text(css, encoding="utf-8", newline="\n")
