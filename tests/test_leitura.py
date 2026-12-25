from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from rol import diretrizes, planilhas
from rol.texto import celula, chave, data_iso, rns

ANEXO = [
    "PROCEDIMENTO", "RN (atualização)", "VIGÊNCIA", "DUT", "OD", "AMB", "HCO", "HSO",
    "REF", "PAC", "SUBGRUPO", "GRUPO", "CAPÍTULO",
]  # fmt: skip


def gravar(caminho: Path, aba: str, linhas: list[list[object]]) -> Path:
    livro = Workbook()
    folha = livro.active
    assert folha is not None
    folha.title = aba
    for linha in linhas:
        folha.append(linha)
    livro.save(caminho)
    return caminho


def test_texto() -> None:
    assert chave("  Exérese de  CISTO (uni-lateral) ") == "exerese de cisto uni lateral"
    assert rns("465/2021\n541/2022") == ["465/2021", "541/2022"]
    assert rns("64\n(atualizada\nRN674/2026)") == ["674/2026"]
    assert data_iso("01/08/2022") == "2022-08-01"
    assert data_iso("12/072023") == ""
    assert data_iso("31/02/2023") == ""
    assert celula(datetime.fromisoformat("2027-02-01")) == "01/02/2027"
    assert celula(" a  b \n\n c ") == "a b\nc"


def test_ler_anexo(tmp_path: Path) -> None:
    caminho = gravar(
        tmp_path / "a.xlsx",
        "Anexo I_Rol de Procedimentos",
        [
            ["Rol"],
            list(ANEXO),
            ["X", "678/2026", datetime.fromisoformat("2026-09-01"), 64, None, None, "HCO", "HSO",
             "PAC", None, "S", "G", "C"],
            [None] * 13,
        ],
    )  # fmt: skip
    (linha,) = planilhas.ler_anexo(caminho)
    assert linha.linha == 3
    assert linha.segmentos == ("HCO", "HSO", "REF")
    assert linha.trocas == "REF traz PAC"
    assert (linha.vigencia, linha.dut) == ("01/09/2026", "64")


def test_coluna_trocada_interrompe(tmp_path: Path) -> None:
    cabecalho: list[object] = [*ANEXO[:4], "AMB", "OD", *ANEXO[6:]]
    caminho = gravar(tmp_path / "a.xlsx", "Anexo I_Rol de Procedimentos", [cabecalho])
    with pytest.raises(planilhas.ErroPlanilha, match="'OD' veio como 'AMB'"):
        planilhas.ler_anexo(caminho)


def test_localizar_exige_uma(tmp_path: Path) -> None:
    (tmp_path / "~$Anexo.xlsx").touch()
    with pytest.raises(planilhas.ErroPlanilha, match="nenhuma"):
        planilhas.localizar(tmp_path, "*Anexo*.xlsx")


DUT = r"""SUMÁRIO

**1\. BRAF 10 2. REDUÇÃO DE**

LUXAÇÃO … 11

~~3. MAMOGRAFIA~~ (EXCLUÍDA PELA RN Nº 679/2026) … 12

4. ~~NOME ANTIGO~~ NOME NOVO (INCLUÍDO PELA RN 1/2023) … 12

APÊNDICE DE NORMATIVOS … 20

## ANEXO II - DIRETRIZES DE UTILIZAÇÃO PARA COBERTURA DE

1\. BRAF 1. Cobertura obrigatória

2\. Cobertura obrigatória quando

**2\. REDUÇÃO DE LUXAÇÃO**

~~3. MAMOGRAFIA~~ (excluída)

**4\. NOME NOVO**

texto

**APÊNDICE DE NORMATIVOS**

RN nº 1
"""


def test_diretrizes() -> None:
    lidas = diretrizes.ler(DUT)
    assert [(d.numero, d.titulo, d.excluida) for d in lidas] == [
        (1, "BRAF", False),
        (2, "REDUÇÃO DE LUXAÇÃO", False),
        (3, "MAMOGRAFIA", True),
        (4, "NOME NOVO", False),
    ]
    assert "2\\. Cobertura obrigatória quando" in lidas[0].texto
    assert lidas[3].texto.endswith("texto")


def test_sumario_e_texto_precisam_combinar() -> None:
    with pytest.raises(diretrizes.ErroDiretrizes, match="sumário tem 4"):
        diretrizes.ler(DUT.replace("**4\\. NOME NOVO**", ""))
