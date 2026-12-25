"""Página única de pesquisa: preenche `pagina_modelo.html` com os dados."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from rol.cruzamento import Rol

PAGINA = Path("docs/rol_procedimentos.html")
ATUALIZACAO = (
    "https://www.gov.br/ans/pt-br/acesso-a-informacao/"
    "participacao-da-sociedade/atualizacao-do-rol-de-procedimentos"
)
_MODELO = Path(__file__).with_name("pagina_modelo.html")


def base_das_planilhas(rol: Rol, sumario: dict[str, str]) -> int:
    """Número da RN mais recente que as planilhas consideram."""
    citadas = [rn for p in rol.procedimentos for rn in p.rns] + list(sumario)
    return max(int(rn[:3]) for rn in citadas)


def dados_da_pagina(
    rol: Rol, sumario: dict[str, str], tuss_versao: str, dut_pdf: str
) -> dict[str, Any]:
    """Conteúdo da página, com caminhos relativos à pasta `docs`."""
    return {
        "base": base_das_planilhas(rol, sumario),
        "tuss_versao": tuss_versao,
        "dut_pdf": dut_pdf,
        "atualizacao": ATUALIZACAO,
        "procedimentos": [
            {
                "id": p.id,
                "nome": p.nome,
                "seg": p.segmentos,
                "sub": p.subgrupo,
                "grupo": p.grupo,
                "cap": p.capitulo,
                "dut": p.dut,
                "nota": p.dut_nota,
                "rns": p.rns,
                "vig": p.vigencias,
            }
            for p in rol.procedimentos
        ],
        "codigos": [
            [c.codigo, c.termo, c.situacao, c.base, c.ligacoes] for c in rol.codigos
        ],
        "diretrizes": [
            {"n": d.numero, "titulo": d.titulo, "md": d.texto, "excluida": d.excluida}
            for d in rol.diretrizes
        ],
        "normas": [
            {
                "n": n.numero,
                "rn": n.rotulo,
                "data": n.data,
                "vig": n.vigencia,
                "ementa": n.ementa,
                "url": n.url,
                "dut": sorted(
                    d.numero
                    for d in rol.diretrizes
                    if re.search(rf"\b{n.numero}/{n.ano}\b", d.texto)
                ),
            }
            for n in rol.normas
        ],
        "divergencias": [
            [d.tipo, d.item, d.detalhe, d.procedimento] for d in rol.divergencias
        ],
    }


def gravar(raiz: Path, dados: dict[str, Any]) -> Path:
    texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
    # Impede que um texto encerre o bloco de dados.
    texto = texto.replace("<", "\\u003c")
    destino = raiz / PAGINA
    destino.parent.mkdir(exist_ok=True)
    modelo = _MODELO.read_text(encoding="utf-8")
    destino.write_text(
        modelo.replace("/*DADOS*/", texto), encoding="utf-8", newline="\n"
    )
    return destino
