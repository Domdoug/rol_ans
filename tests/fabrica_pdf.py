"""Cria PDFs pequenos para os testes de leitura."""

from collections.abc import Sequence
from pathlib import Path

import pymupdf

TAMANHO = 11


class Folha:
    """Página A4 com atalhos para texto, traços e tabelas."""

    def __init__(self) -> None:
        self.doc = pymupdf.open()
        self.pagina = self.doc.new_page()

    def nova(self) -> None:
        self.pagina = self.doc.new_page()

    def texto(self, x: float, y: float, texto: str, negrito: bool = False) -> float:
        """Escreve na linha de base `y` e devolve o fim do texto."""
        fonte = "hebo" if negrito else "helv"
        self.pagina.insert_text((x, y), texto, fontsize=TAMANHO, fontname=fonte)
        return x + float(pymupdf.Font(fonte).text_length(texto, TAMANHO))

    def linhas(self, y: float, *textos: str, passo: float = 14, x: float = 60) -> float:
        for texto in textos:
            self.texto(x, y, texto)
            y += passo
        return y

    def riscar(self, x0: float, x1: float, y: float, retangulo: bool = True) -> None:
        """Traço sobre o texto cuja linha de base é `y`."""
        meio = y - TAMANHO * 0.28
        if retangulo:
            self.pagina.draw_rect(
                (x0, meio - 0.4, x1, meio + 0.4), color=None, fill=(0, 0, 0)
            )
        else:
            self.pagina.draw_line((x0, meio), (x1, meio))

    def riscado(self, x: float, y: float, texto: str, retangulo: bool = True) -> float:
        fim = self.texto(x, y, texto)
        self.riscar(x, fim, y, retangulo)
        return fim

    def grade(
        self, x: float, y: float, linhas: Sequence[Sequence[str]], largura: float = 110
    ) -> None:
        altura = 20.0
        total_x, total_y = largura * len(linhas[0]), altura * len(linhas)
        for i in range(len(linhas) + 1):
            self.pagina.draw_line(
                (x, y + i * altura), (x + total_x, y + i * altura), width=0.7
            )
        for j in range(len(linhas[0]) + 1):
            self.pagina.draw_line(
                (x + j * largura, y), (x + j * largura, y + total_y), width=0.7
            )
        for i, linha in enumerate(linhas):
            for j, celula in enumerate(linha):
                self.texto(x + j * largura + 4, y + i * altura + 14, celula)

    def imagem(self) -> None:
        """Preenche a página com uma imagem, como em documento digitalizado."""
        mapa = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 60, 80))
        mapa.clear_with(200)
        self.pagina.insert_image(self.pagina.rect, pixmap=mapa)

    def salvar(self, caminho: Path) -> Path:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(caminho)
        return caminho

    def bytes(self) -> bytes:
        return bytes(self.doc.tobytes())
