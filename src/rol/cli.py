"""Comando `rol`: lê as planilhas e gera a página de pesquisa."""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

from rol import cruzamento, diretrizes, normas, pagina, planilhas


def montar(raiz: Path, acervo: Path) -> tuple[cruzamento.Rol, dict[str, str], str]:
    anexo = planilhas.localizar(raiz, "Anexo_I_Rol*.xlsx")
    tuss = planilhas.localizar(raiz, "Correla*TUSS*.xlsx")
    sumario = planilhas.ler_sumario(anexo)
    texto_dut, _ = normas.texto_das_diretrizes(acervo)
    rol = cruzamento.cruzar(
        planilhas.ler_anexo(anexo),
        planilhas.ler_tuss(tuss),
        diretrizes.ler(texto_dut),
        normas.ler(acervo),
        sumario,
    )
    versao = re.search(r"TUSS(\d{4})(\d{2})", tuss.name)
    return rol, sumario, f"{versao[2]}/{versao[1]}" if versao else ""


def main() -> int:
    analisador = argparse.ArgumentParser(prog="rol", description=__doc__)
    analisador.add_argument("--raiz", type=Path, default=Path())
    analisador.add_argument(
        "--acervo",
        type=Path,
        help="projeto mapa_acervo, com as normas e as DUT (padrão: ../mapa_acervo)",
    )
    opcoes = analisador.parse_args()
    raiz = opcoes.raiz.resolve()
    acervo = (opcoes.acervo or raiz.parent / "mapa_acervo").resolve()
    try:
        rol, sumario, versao = montar(raiz, acervo)
        _, dut_md = normas.texto_das_diretrizes(acervo)
        relativo = acervo.relative_to(raiz / "docs", walk_up=True).as_posix()
        dados = pagina.dados_da_pagina(rol, sumario, versao, relativo, dut_md)
        destino = pagina.gravar(raiz, dados)
    except (
        planilhas.ErroPlanilha,
        diretrizes.ErroDiretrizes,
        normas.ErroAcervo,
    ) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    situacoes = Counter(c.situacao for c in rol.codigos)
    print(f"{len(rol.procedimentos)} procedimentos, até a RN {dados['base']}")
    print(
        f"{len(rol.codigos)} códigos TUSS: {situacoes['rol']} ligados a procedimento, "
        f"{situacoes['regra']} por regra geral, {situacoes['sem']} sem correlação"
    )
    print(f"{len(rol.diretrizes)} diretrizes, {len(rol.normas)} normas")
    for tipo, quantas in Counter(d.tipo for d in rol.divergencias).items():
        print(f"  {quantas:4} {tipo}")
    for norma in rol.normas:
        if norma.numero > dados["base"]:
            print(f"Atenção: a RN {norma.rotulo} é posterior às planilhas")
    print(f"Página: {destino}")
    return 0
