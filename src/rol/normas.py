"""RNs que instituem ou alteram o Rol, na lista `dados/normas.csv`."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from rol.texto import data_iso

ROL = 465


class ErroNormas(Exception):
    """A lista de normas não tem o formato esperado."""


@dataclass(frozen=True)
class Norma:
    numero: int
    ano: int
    data: str
    vigencia: str
    ementa: str
    url: str

    @property
    def rotulo(self) -> str:
        return f"{self.numero}/{self.ano}"


def _data(texto: str) -> str:
    # O Excel troca "2027-03-01" por "01/03/2027" ao salvar.
    return data_iso(texto) or texto.strip()


def ler(caminho: Path) -> list[Norma]:
    if not caminho.exists():
        raise ErroNormas(f"Não achei {caminho}")
    normas = {}
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        for linha in csv.DictReader(arquivo, delimiter=";"):
            try:
                norma = Norma(
                    numero=int(linha["numero"]),
                    ano=int(linha["ano"]),
                    data=_data(linha["data"]),
                    vigencia=_data(linha["vigencia"]),
                    ementa=linha["ementa"].strip(),
                    url=linha["url"].strip(),
                )
            except (KeyError, ValueError, AttributeError, TypeError) as erro:
                raise ErroNormas(f"{caminho.name}: linha inválida: {linha}") from erro
            normas[norma.numero] = norma
    if ROL not in normas:
        raise ErroNormas(f"{caminho.name}: falta a RN 465/2021")
    return [normas[n] for n in sorted(normas)]


def completar(
    normas: list[Norma], datas: Mapping[str, str], vigencias: Mapping[str, str]
) -> tuple[list[Norma], list[Norma]]:
    """Junta as RNs citadas nos anexos que faltam na lista, sem ementa nem link."""
    conhecidas = {n.numero for n in normas}
    novas = {}
    for rotulo in (*datas, *vigencias):
        numero, ano = map(int, rotulo.split("/"))
        if numero > ROL and numero not in conhecidas:
            novas[numero] = Norma(
                numero, ano, datas.get(rotulo, ""), vigencias.get(rotulo, ""), "", ""
            )
    faltam = [novas[n] for n in sorted(novas)]
    return sorted([*normas, *faltam], key=lambda n: n.numero), faltam
