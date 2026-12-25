from pathlib import Path

import pytest

from rol import cli, diretrizes, normas
from rol.normas import Norma

CABECALHO = "numero;ano;data;vigencia;ementa;url\n"
RN_465 = "465;2021;2021-02-25;2021-04-01;Atualiza o Rol;https://x\n"


def gravar(pasta: Path, texto: str) -> Path:
    caminho = pasta / "normas.csv"
    caminho.write_text(texto, encoding="utf-8-sig")
    return caminho


def test_lista_de_normas_aceita_data_do_excel(tmp_path: Path) -> None:
    lidas = normas.ler(
        gravar(tmp_path, CABECALHO + "684;2026;24/11/2026;2026-12-01;X;\n" + RN_465)
    )
    assert [n.rotulo for n in lidas] == ["465/2021", "684/2026"]
    assert (lidas[1].data, lidas[1].vigencia) == ("2026-11-24", "2026-12-01")


@pytest.mark.parametrize(
    "texto", [CABECALHO, CABECALHO + "x;2021;;;;\n", "numero,ano\n465,2021\n"]
)
def test_lista_de_normas_invalida(tmp_path: Path, texto: str) -> None:
    with pytest.raises(normas.ErroNormas):
        normas.ler(gravar(tmp_path, texto))


def test_rn_nova_entra_mesmo_fora_da_lista() -> None:
    antiga = Norma(684, 2026, "2026-11-24", "2026-12-01", "X", "")
    datas = {"453/2020": "2020-03-12", "684/2026": "", "685/2026": "2026-12-15"}
    todas, novas = normas.completar([antiga], datas, {"685/2026": "2027-03-01"})
    assert todas == [antiga, *novas]
    assert novas == [Norma(685, 2026, "2026-12-15", "2027-03-01", "", "")]


def test_alteracoes_do_apendice() -> None:
    texto = """RN nº 1, de 01/01/2020

**APÊNDICE DE NORMATIVOS**

RN nº 546. de 30/09/2022 RN nº 684, de 24/11/2026
"""
    assert diretrizes.alteracoes(texto) == {
        "546/2022": "2022-09-30",
        "684/2026": "2026-11-24",
    }


def test_nomes_que_a_ans_da_aos_arquivos(tmp_path: Path) -> None:
    for nome in (
        "Anexo_I_Rol_2021RN_465.2021_RN684.2026.xlsx",
        "ANEXO II - Diretrizes de Utilização DUT - Alterado pela RN 684.pdf",
        "CorrelaoTUSS.202409Rol.2021_TUSS202611_RN681_682_683_684.2026.xlsx",
    ):
        (tmp_path / nome).touch()
    fontes = cli.localizar(tmp_path)
    assert fontes.dut.suffix == ".pdf"
    assert cli.rn_no_nome(fontes.tuss.name) == 684
    assert cli.rn_no_nome("Correlacao_TUSS.xlsx") == 0


def test_aviso_de_arquivos_de_atualizacoes_diferentes() -> None:
    assert not cli.desencontro({"Anexo I": 684, "Anexo II": 684, "TUSS": 0})
    aviso = cli.desencontro({"Anexo I": 685, "Anexo II": 684, "TUSS": 684})
    assert "Anexo I até a RN 685, Anexo II até a RN 684" in aviso
