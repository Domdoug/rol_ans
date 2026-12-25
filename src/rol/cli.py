"""Comando `rol`: lê os arquivos da ANS e gera a página de pesquisa."""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from rol import cruzamento, diretrizes, normas, pagina, planilhas

DADOS = Path("dados")


@dataclass(frozen=True)
class Fontes:
    """Os três arquivos que a ANS revisa."""

    anexo: Path
    dut: Path
    tuss: Path


def localizar(pasta: Path) -> Fontes:
    return Fontes(
        anexo=planilhas.localizar(pasta, "Anexo_I_Rol*.xlsx"),
        dut=planilhas.localizar(pasta, "Anexo*II*DUT*.pdf"),
        tuss=planilhas.localizar(pasta, "Correla*TUSS*.xlsx"),
    )


def rn_no_nome(arquivo: str) -> int:
    """A RN mais nova no nome da correlação: "RN681_682_683_684.2026"."""
    _, _, rns = arquivo.rpartition("RN")
    return max(map(int, re.findall(r"(?<!\d)\d{3}(?!\d)", rns)), default=0)


def desencontro(versoes: Mapping[str, int]) -> str:
    """Aviso quando os arquivos param em RNs diferentes; 0 é versão desconhecida."""
    conhecidas = {nome: rn for nome, rn in versoes.items() if rn}
    if len(set(conhecidas.values())) < 2:
        return ""
    partes = ", ".join(f"{nome} até a RN {rn}" for nome, rn in conhecidas.items())
    return f"Atenção: os arquivos podem ser de atualizações diferentes: {partes}"


def main() -> int:
    analisador = argparse.ArgumentParser(prog="rol", description=__doc__)
    analisador.add_argument("--raiz", type=Path, default=Path())
    raiz = analisador.parse_args().raiz.resolve()
    pasta = raiz / DADOS
    try:
        fontes = localizar(pasta)
        lista = normas.ler(pasta / "normas.csv")
        print("Lendo os arquivos da ANS; leva alguns segundos...", flush=True)
        sumario = planilhas.ler_sumario(fontes.anexo)
        texto_dut = diretrizes.converter(fontes.dut)
        alteracoes = diretrizes.alteracoes(texto_dut)
        lista, novas = normas.completar(lista, alteracoes, sumario)
        rol = cruzamento.cruzar(
            planilhas.ler_anexo(fontes.anexo),
            planilhas.ler_tuss(fontes.tuss),
            diretrizes.ler(texto_dut),
            lista,
            sumario,
        )
        mes = re.search(r"TUSS(\d{4})(\d{2})", fontes.tuss.name)
        versao = f"{mes[2]}/{mes[1]}" if mes else ""
        dut_pdf = f"../{DADOS.as_posix()}/{fontes.dut.name}"
        dados = pagina.dados_da_pagina(rol, sumario, versao, dut_pdf)
        destino = pagina.gravar(raiz, dados)
    except (
        planilhas.ErroPlanilha,
        diretrizes.ErroDiretrizes,
        normas.ErroNormas,
    ) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    base = int(dados["base"])
    situacoes = Counter(c.situacao for c in rol.codigos)
    print(f"{len(rol.procedimentos)} procedimentos, até a RN {base}")
    print(
        f"{len(rol.codigos)} códigos TUSS: {situacoes['rol']} ligados a procedimento, "
        f"{situacoes['regra']} por regra geral, {situacoes['sem']} sem correlação"
    )
    print(f"{len(rol.diretrizes)} diretrizes, {len(rol.normas)} normas")
    for tipo, quantas in Counter(d.tipo for d in rol.divergencias).items():
        print(f"  {quantas:4} {tipo}")
    versoes = {
        "Anexo I": base,
        "Anexo II": max((int(rn[:3]) for rn in alteracoes), default=0),
        "correlação TUSS": rn_no_nome(fontes.tuss.name),
    }
    if aviso := desencontro(versoes):
        print(aviso)
    for norma in rol.normas:
        if norma.numero > base:
            print(f"Atenção: a RN {norma.rotulo} é posterior às planilhas")
    if novas:
        rotulos = ", ".join(n.rotulo for n in novas)
        print(f"Falta ementa e link em {DADOS}/normas.csv: RN {rotulos}")
    print(f"Página: {destino}")
    print("\nA página vale para estes arquivos, que a ANS revisa a cada nova RN:")
    for caminho in (fontes.anexo, fontes.dut, fontes.tuss):
        print(f"  {DADOS.as_posix()}/{caminho.name}")
    print(
        f"Veja se há versões novas, troque os três e rode de novo:\n  {pagina.ATUALIZACAO}"
    )
    return 0
