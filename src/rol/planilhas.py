"""Leitura das planilhas da ANS. Só este módulo conhece o formato delas."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from openpyxl import load_workbook

from rol.texto import SEGMENTOS, celula, chave, data_iso

_ANEXO = (
    "PROCEDIMENTO",
    "RN (atualização)",
    "VIGÊNCIA",
    "DUT",
    *SEGMENTOS,
    "SUBGRUPO",
    "GRUPO",
    "CAPÍTULO",
)
_TUSS = (
    "Código",
    "Terminologia de Procedimentos e Eventos em Saúde (Tab. 22",
    "Correlação (Sim/Não)",
    "PROCEDIMENTO",
    "Resolução Normativa (alteração)",
    "VIGÊNCIA",
    "OD",
    "AMB",
    "HCO",
    "HSO",
    "PAC",
    "DUT",
    "SUBGRUPO",
    "GRUPO",
    "CAPÍTULO",
)
_SEGMENTOS_TUSS = ("OD", "AMB", "HCO", "HSO", "PAC")


class ErroPlanilha(Exception):
    """A planilha não tem o formato esperado."""


@dataclass(frozen=True)
class LinhaAnexo:
    linha: int
    nome: str
    rn: str
    vigencia: str
    dut: str
    segmentos: tuple[str, ...]
    subgrupo: str
    grupo: str
    capitulo: str
    trocas: str = ""


@dataclass(frozen=True)
class LinhaTuss:
    linha: int
    codigo: str
    termo: str
    correlacao: bool
    procedimento: str
    rn: str
    vigencia: str
    segmentos: tuple[str, ...]
    dut: str
    subgrupo: str
    grupo: str
    capitulo: str
    trocas: str = ""


def localizar(pasta: Path, padrao: str) -> Path:
    """O único arquivo com esse nome; os temporários do Excel não contam."""
    achadas = [
        p
        for p in sorted(pasta.glob(padrao, case_sensitive=False))
        if not p.name.startswith("~$")
    ]
    if len(achadas) != 1:
        nomes = ", ".join(p.name for p in achadas) or "nenhum"
        raise ErroPlanilha(f"Esperava um arquivo {padrao} em {pasta}: {nomes}")
    return achadas[0]


def _linhas(
    caminho: Path, aba: str, cabecalho: Sequence[str]
) -> Iterator[tuple[int, list[str]]]:
    livro = load_workbook(caminho, read_only=True)
    try:
        if aba not in livro.sheetnames:
            raise ErroPlanilha(f"{caminho.name}: falta a aba {aba!r}")
        achou = False
        for numero, valores in enumerate(
            livro[aba].iter_rows(max_col=len(cabecalho), values_only=True), 1
        ):
            linha = [celula(v) for v in valores]
            linha += [""] * (len(cabecalho) - len(linha))
            if achou:
                if any(linha):
                    yield numero, linha
            elif linha and chave(linha[0]) == chave(cabecalho[0]):
                for esperado, lido in zip(cabecalho, linha, strict=True):
                    if not chave(lido).startswith(chave(esperado)):
                        raise ErroPlanilha(
                            f"{caminho.name}: coluna {esperado!r} veio como {lido!r}"
                        )
                achou = True
        if not achou:
            raise ErroPlanilha(f"{caminho.name}: cabeçalho não encontrado")
    finally:
        livro.close()


def _marcados(nomes: Sequence[str], valores: Sequence[str]) -> tuple[str, ...]:
    # Há "PAC" escrito na coluna REF, e vice-versa: vale a coluna, não o texto.
    return tuple(
        n for n, v in zip(nomes, valores, strict=True) if v and not v.startswith("--")
    )


def _trocas(nomes: Sequence[str], valores: Sequence[str]) -> str:
    """Células com a sigla de outra coluna: "REF traz PAC"."""
    pares = zip(nomes, valores, strict=True)
    return "; ".join(f"{n} traz {v}" for n, v in pares if v and v != n)


def ler_anexo(caminho: Path) -> list[LinhaAnexo]:
    return [
        LinhaAnexo(
            linha=n,
            nome=" ".join(v[0].split()),
            rn=v[1],
            vigencia=v[2],
            dut=v[3],
            segmentos=_marcados(SEGMENTOS, v[4:10]),
            trocas=_trocas(SEGMENTOS, v[4:10]),
            subgrupo=v[10],
            grupo=v[11],
            capitulo=v[12],
        )
        for n, v in _linhas(caminho, "Anexo I_Rol de Procedimentos", _ANEXO)
    ]


def ler_tuss(caminho: Path) -> list[LinhaTuss]:
    linhas = []
    for n, bruto in _linhas(caminho, "TUSS - ROL", _TUSS):
        v = ["" if re.fullmatch(r"-{2,}", x) else x for x in bruto]
        if not re.fullmatch(r"\d{8}", v[0]) or v[2] not in ("SIM", "NÃO"):
            raise ErroPlanilha(f"{caminho.name}, linha {n}: {v[:3]}")
        linhas.append(
            LinhaTuss(
                linha=n,
                codigo=v[0],
                termo=" ".join(v[1].split()),
                correlacao=v[2] == "SIM",
                procedimento=" ".join(v[3].split()),
                rn=v[4],
                vigencia=v[5],
                segmentos=_marcados(_SEGMENTOS_TUSS, v[6:11]),
                trocas=_trocas(_SEGMENTOS_TUSS, v[6:11]),
                dut=v[11],
                subgrupo=v[12],
                grupo=v[13],
                capitulo=v[14],
            )
        )
    return linhas


def ler_sumario(caminho: Path) -> dict[str, str]:
    """RN e vigência do "Sumário de Normas", que fica em caixas de texto."""
    normas: dict[str, str] = {}
    paragrafo = "{http://schemas.openxmlformats.org/drawingml/2006/main}p"
    with zipfile.ZipFile(caminho) as pacote:
        for nome in pacote.namelist():
            if not re.fullmatch(r"xl/drawings/drawing\d+\.xml", nome):
                continue
            for p in ElementTree.fromstring(pacote.read(nome)).iter(paragrafo):
                texto = "".join(p.itertext())
                for rn, vigencia in re.findall(
                    r"RN\s*nº\s*(\d{3}\s*/\s*\d{4})\D{0,40}?(\d{2}/\d{2}/\d{4})", texto
                ):
                    normas[re.sub(r"\s", "", rn)] = data_iso(vigencia)
    return normas
