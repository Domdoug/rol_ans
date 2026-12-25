from pathlib import Path

import pytest

from fabrica_pdf import Folha
from rol.pdf import Linha, Pagina, corrigir_ligadura, ler_pdf, traduzir


def _ler(folha: Folha, pasta: Path) -> tuple[Pagina, ...]:
    return ler_pdf(folha.salvar(pasta / "x.pdf"))


def _texto(linha: Linha, riscado: bool | None = None) -> str:
    partes = [t.texto for t in linha.trechos if riscado in (None, t.riscado)]
    return "".join(partes).strip()


def _celulas(linha: Linha) -> list[list[str]]:
    return [["".join(t.texto for t in c).strip() for c in f] for f in linha.tabela]


def test_risco_por_retangulo_e_por_linha(tmp_path: Path) -> None:
    folha = Folha()
    for y, retangulo in ((100, True), (130, False)):
        fim = folha.texto(60, y, "Vale ate ")
        fim = folha.riscado(fim, y, "30 de junho", retangulo)
        folha.texto(fim, y, " 31 de agosto")
    (pagina,) = _ler(folha, tmp_path)
    assert len(pagina.linhas) == 2
    for linha in pagina.linhas:
        assert _texto(linha, riscado=True) == "30 de junho"
        assert "31 de agosto" in _texto(linha, riscado=False)


def test_sublinhado_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Texto sublinhado")
    folha.pagina.draw_line((60, 101.5), (fim, 101.5))
    folha.pagina.draw_line((60, 89), (fim, 89))
    (pagina,) = _ler(folha, tmp_path)
    assert _texto(pagina.linhas[0], riscado=True) == ""


def test_palavras_soltas_na_mesma_altura_formam_uma_linha(tmp_path: Path) -> None:
    folha = Folha()
    for x, palavra in ((60, "Previdencia"), (150, "bem"), (200, "como")):
        folha.texto(x, 100, palavra)
    folha.texto(60, 114, "normas")
    (pagina,) = _ler(folha, tmp_path)
    assert [_texto(x) for x in pagina.linhas] == ["Previdencia bem como", "normas"]


def test_negrito(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 100, "TITULO", negrito=True)
    folha.texto(60, 130, "corpo")
    (pagina,) = _ler(folha, tmp_path)
    assert [x.negrito for x in pagina.linhas] == [True, False]


def test_tabela_com_risco_na_celula(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 80, "Antes")
    folha.grade(60, 100, [["Prazo", "Taxa"], ["1", "6,58"], ["2", ""]])
    folha.riscado(210, 154, "6,23")
    folha.texto(60, 200, "Depois")
    (pagina,) = _ler(folha, tmp_path)
    antes, tabela, depois = pagina.linhas
    assert (_texto(antes), _texto(depois)) == ("Antes", "Depois")
    celulas = [["".join(t.texto for t in c) for c in r] for r in tabela.tabela]
    assert celulas == [["Prazo", "Taxa"], ["1", "6,58"], ["2", "6,23"]]
    assert [t.riscado for t in tabela.tabela[2][1]] == [True]
    assert not any(t.riscado for t in tabela.tabela[1][1])


def test_moldura_de_uma_celula_continua_texto(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Texto em moldura"]], largura=300)
    (pagina,) = _ler(folha, tmp_path)
    assert pagina.linhas[0].tabela == ()
    assert _texto(pagina.linhas[0]) == "Texto em moldura"


def test_pagina_digitalizada_e_pagina_em_branco(tmp_path: Path) -> None:
    folha = Folha()
    folha.imagem()
    folha.nova()
    digitalizada, em_branco = _ler(folha, tmp_path)
    assert digitalizada.sem_texto
    assert not em_branco.sem_texto


def test_imagem_com_texto_suficiente_nao_pede_ocr(tmp_path: Path) -> None:
    folha = Folha()
    folha.imagem()
    folha.linhas(100, *["Texto que cobre a pagina digitalizada por inteiro"] * 10)
    (pagina,) = _ler(folha, tmp_path)
    assert not pagina.sem_texto


def test_ligadura_fi_gravada_como_outra_letra() -> None:
    assert corrigir_ligadura("R", "Calibri", 0.525) == "fi"
    assert corrigir_ligadura("#", "Calibri", 0.529) == "fi"
    assert corrigir_ligadura("R", "Calibri", 0.543) == "R"
    assert corrigir_ligadura("R", "Calibri-Bold", 0.558) == "R"
    assert corrigir_ligadura("#", "Calibri", 0.498) == "#"


def test_ligadura_ti_gravada_como_barra() -> None:
    # Em alguns PDFs do SEI, "ti" em Calibri vem como "/", porém mais largo.
    assert corrigir_ligadura("/", "Calibri", 0.55) == "ti"
    assert corrigir_ligadura("/", "ABCDEF+Calibri-Bold", 0.56) == "ti"
    assert corrigir_ligadura("/", "Calibri", 0.39) == "/"
    assert corrigir_ligadura("/", "Courier", 0.60) == "/"
    assert corrigir_ligadura("a", "Calibri", 0.55) == "a"


def test_ordinal_sublinhado_acompanha_o_texto_vizinho(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Art. 1")
    fim = folha.riscado(fim, 100, "º")
    folha.texto(fim, 100, " Regra")
    folha.riscado(60, 130, "Art. 2º Regra antiga")
    (pagina,) = _ler(folha, tmp_path)
    assert _texto(pagina.linhas[0], riscado=True) == ""
    assert _texto(pagina.linhas[1], riscado=True) == "Art. 2º Regra antiga"


def test_calibri_light_tem_r_mais_estreito() -> None:
    assert corrigir_ligadura("R", "Calibri-Light", 0.53) == "R"
    assert corrigir_ligadura("R", "ABCDEF+Calibri-LightItalic", 0.53) == "R"


def test_outras_ligaduras_trocadas_em_calibri() -> None:
    # "en#dades", "conRnuo": a largura distingue "ti" e "tí" da letra comum.
    assert corrigir_ligadura("#", "Calibri", 0.553) == "ti"
    assert corrigir_ligadura("R", "Calibri", 0.553) == "tí"
    assert corrigir_ligadura("R", "Calibri", 0.539) == "R"


def test_largura_desconhecida_nao_vira_ligadura() -> None:
    # Há PDFs em que toda letra informa largura 1.
    for letra in "/R#":
        assert corrigir_ligadura(letra, "Calibri", 1.0) == letra


def test_ligaduras_com_codigo_proprio() -> None:
    for original, certo in (("Ɵ", "ti"), ("ơ", "tí"), ("Ʃ", "tt")):
        assert corrigir_ligadura(original, "ABCDEF+Calibri", 0.5) == certo


def _tem_risco(folha: Folha, pasta: Path) -> bool:
    (pagina,) = _ler(folha, pasta)
    return any(t.riscado for linha in pagina.linhas for t in linha.trechos)


def test_traco_que_nao_aparece_na_pagina_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.riscado(60, 100, "Texto vigente")
    # Um fundo branco cobre o traço, e o texto é escrito de novo por cima.
    folha.pagina.draw_rect((50, 80, fim + 9, 110), color=None, fill=(1, 1, 1))
    folha.texto(60, 100, "Texto vigente")
    assert not _tem_risco(folha, tmp_path)


def test_borda_de_caixa_de_fundo_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    folha.pagina.draw_rect((0, 0, 600, 97), color=(0, 0, 1), fill=(0.7, 0.8, 1))
    folha.texto(60, 100, "Boletim de servico")
    assert not _tem_risco(folha, tmp_path)


def test_sublinhado_do_ordinal_que_invade_o_numero_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "ate o 15")
    folha.riscar(fim - 3.8, fim + 2, 100)
    assert not _tem_risco(folha, tmp_path)


def test_traco_no_alto_ou_no_pe_da_letra_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Texto vigente")
    fim = folha.texto(60, 200, "Texto vigente")
    folha.pagina.draw_line((60, 92.0), (fim, 92.0), width=0.5)
    folha.pagina.draw_line((60, 199.0), (fim, 199.0), width=0.5)
    assert not _tem_risco(folha, tmp_path)


def test_traco_sem_letra_desenhada_em_volta_nao_e_risco(tmp_path: Path) -> None:
    # Há PDFs cujo texto é informado longe do lugar em que aparece.
    folha = Folha()
    folha.pagina.insert_text((60, 100), "Texto vigente", fontsize=11, render_mode=3)
    folha.riscar(60, 125, 100)
    assert not _tem_risco(folha, tmp_path)


def test_sublinhado_de_texto_deslocado_nao_e_risco(tmp_path: Path) -> None:
    folha = Folha()
    folha.pagina.insert_text((60, 100), "Texto vigente", fontsize=11, render_mode=3)
    fim = folha.texto(60, 95.4, "pagina gov")
    folha.riscar(60, fim, 100)
    (pagina,) = _ler(folha, tmp_path)
    riscados = [t for x in pagina.linhas for t in x.trechos if t.riscado]
    assert not any("Texto" in t.texto for t in riscados)


def test_linha_pontilhada_riscada_e_risco(tmp_path: Path) -> None:
    # Os pontos ficam todos abaixo do traço.
    folha = Folha()
    folha.riscado(60, 100, "." * 60)
    assert _tem_risco(folha, tmp_path)


def test_fracao_vira_divisao_em_uma_linha(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 104, "DA = ")
    folha.texto(fim + 4, 97, "Despesa")
    folha.pagina.draw_line((fim, 100), (fim + 60, 100))
    folha.texto(fim + 4, 109, "Receita")
    folha.texto(fim + 66, 104, "X 360")
    (pagina,) = _ler(folha, tmp_path)
    (linha,) = pagina.linhas
    assert " ".join(_texto(linha).split()) == "DA = (Despesa) / (Receita) X 360"


def test_sublinhado_e_fundo_nao_partem_a_celula(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Uso", "Regra"], ["Mama", "Incluido"], ["Rim", "Outro"]])
    folha.pagina.draw_rect((212, 128, 250, 136), color=None, fill=(1, 1, 1))
    folha.pagina.draw_line((212, 139), (240, 139))
    (pagina,) = _ler(folha, tmp_path)
    (tabela,) = [x.tabela for x in pagina.linhas if x.tabela]
    assert [len(r) for r in tabela] == [2, 2, 2]


def test_pagina_deitada_e_lida_na_horizontal(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Codigo", "Termo"], ["10101012", "Consulta"]])
    folha.texto(60, 200, "Depois da tabela")
    folha.pagina.set_rotation(270)
    folha.pagina.remove_rotation()
    folha.pagina.set_rotation(90)
    (pagina,) = _ler(folha, tmp_path)
    tabela, depois = pagina.linhas
    assert _celulas(tabela) == [["Codigo", "Termo"], ["10101012", "Consulta"]]
    assert _texto(depois) == "Depois da tabela"


def test_cabecalho_em_pe_na_celula(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["", "", "Descricao"], ["1", "2", "Conta de teste"]])
    for x, palavra in ((75, "ABC"), (185, "DEF")):
        folha.pagina.insert_text((x, 118), palavra, fontsize=5, rotate=90)
    (pagina,) = _ler(folha, tmp_path)
    assert _celulas(pagina.linhas[0])[0] == ["ABC", "DEF", "Descricao"]


def test_hifen_entre_trechos_riscados_e_riscado(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.riscado(60, 100, "conta 170.500")
    fim = folha.texto(fim, 100, "-")
    folha.riscado(fim, 100, "8")
    fim = folha.riscado(60, 130, "antigo")
    folha.texto(fim, 130, " - novo")
    (pagina,) = _ler(folha, tmp_path)
    assert _texto(pagina.linhas[0], riscado=True) == "conta 170.500-8"
    assert _texto(pagina.linhas[1], riscado=False) == "- novo"


@pytest.mark.parametrize(
    ("codigo", "fonte", "esperado"),
    [
        ("\uf0b3", "SymbolMT", "≥"),
        ("\uf0a3", "ABCDEF+Symbol", "≤"),
        ("\uf03c", "SymbolMT", "<"),
        ("\uf061", "Symbol", "α"),  # noqa: RUF001
        ("\uf0b7", "SymbolMT", "•"),
        ("\uf0a7", "Wingdings-Regular", "•"),
        ("\uf023", "TimesNewRoman", "#"),
        ("\U0001d437", "CambriaMath", "D"),
        ("\u202f", "Calibri", " "),
        ("A", "Symbol", "A"),
    ],
)
def test_codigos_proprios_da_fonte(codigo: str, fonte: str, esperado: str) -> None:
    assert traduzir(codigo, fonte) == esperado
