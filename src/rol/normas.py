"""RNs que instituem ou alteram o Rol, no catálogo do mapa_acervo."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROL = 465


class ErroAcervo(Exception):
    """Falta algo no projeto mapa_acervo."""


@dataclass(frozen=True)
class Norma:
    numero: int
    ano: int
    data: str
    vigencia: str
    situacao: str
    ementa: str
    url: str
    md: str

    @property
    def rotulo(self) -> str:
        return f"{self.numero}/{self.ano}"


def ler(acervo: Path) -> list[Norma]:
    catalogo = acervo / "catalogo" / "atos.jsonl"
    if not catalogo.exists():
        raise ErroAcervo(f"Não achei {catalogo}")
    normas = {}
    for linha in catalogo.read_text(encoding="utf-8").splitlines():
        ato = json.loads(linha)
        numero = str(ato["numero"])
        if ato["tipo"] != "Resolução Normativa" or not numero.isdigit():
            continue
        altera = int(numero) > ROL and "465, de 24 de fevereiro" in ato["ementa"]
        if not (altera or (int(numero) == ROL and ato["ano"] == 2021)):
            continue
        if int(numero) == 999:  # páginas de consolidação, não são normas
            continue
        pasta = acervo / "normas" / "resolucao-normativa" / str(ato["ano"])
        textos = sorted(pasta.glob(f"*-{ato['id']}.md"))
        normas[int(numero)] = Norma(
            numero=int(numero),
            ano=ato["ano"],
            data=ato["data"],
            vigencia=ato["data_vigencia"],
            situacao=ato["situacao"],
            ementa=ato["ementa"],
            url=ato["url"],
            md=textos[0].relative_to(acervo).as_posix() if textos else "",
        )
    if ROL not in normas:
        raise ErroAcervo("A RN 465/2021 não está no catálogo")
    return [normas[n] for n in sorted(normas)]


def texto_das_diretrizes(acervo: Path) -> tuple[str, str]:
    """Markdown do Anexo II vigente e o caminho dele dentro do acervo."""
    pasta = acervo / "normas" / "resolucao-normativa" / "2021"
    achados = sorted(pasta.glob("resolucao-normativa-ans-465-*--anexo-ii-*.md"))
    if len(achados) != 1:
        raise ErroAcervo(f"Esperava um Anexo II da RN 465 em {pasta}")
    caminho = achados[0]
    return caminho.read_text(encoding="utf-8"), caminho.relative_to(acervo).as_posix()
