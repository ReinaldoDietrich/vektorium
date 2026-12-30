# -*- coding: utf-8 -*-
"""Lista de Equipamentos — exportação Excel e PDF. Todos os equipamentos do projeto (forçadores,
UCs, condensadores) com filtro por fabricante e tipo. Mesmo padrão visual da Lista de Materiais
(composicao_preco_export.py) sem Centro de Custo e sem nome do cliente."""
import io
from openpyxl import Workbook
from ._estilo import (celula, cabecalho_tabela, autosize,
                      CENTRO, ESQUERDA, ESQUERDA_LONGO, COR_MUTED)

_COLUNAS = ["Nº", "Descrição (Nomenclatura Comercial)", "Modelo de Pesquisa",
            "Fabricante", "Unid.", "Quantidade"]
_NCOLS = len(_COLUNAS)


def gerar_excel_equipamentos(items: list[dict], projeto) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Equipamentos"
    ln = 1

    celula(ws, ln, 1, f"LISTA DE EQUIPAMENTOS — {projeto.codigo_projeto or ''}",
           negrito=True, tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    ln += 1
    cidade = getattr(projeto, 'cidade_instalacao', '') or ''
    estado = getattr(projeto, 'estado_uf', '') or ''
    if cidade or estado:
        celula(ws, ln, 1, f"Cidade/Estado: {cidade}/{estado}",
               alinhamento=ESQUERDA_LONGO, borda=False)
        ws.merge_cells(start_row=ln, start_column=1, end_row=ln, end_column=_NCOLS)
        ln += 1
    ln += 1

    cabecalho_tabela(ws, ln, _COLUNAS)
    ln += 1
    if not items:
        celula(ws, ln, 1, "Nenhum equipamento.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
        ws.merge_cells(start_row=ln, start_column=1, end_row=ln, end_column=_NCOLS)
        ln += 1
    for it in items:
        valores = [it["n"], it.get("descricao") or "—", it.get("modelo_pesquisa") or "—",
                   it.get("fabricante") or "—", it.get("unidade") or "pç", it.get("quantidade") or 0]
        for c, v in enumerate(valores, start=1):
            celula(ws, ln, c, v, alinhamento=ESQUERDA if c in (2, 3) else CENTRO)
        ln += 1

    ws.freeze_panes = "A1"
    autosize(ws, _NCOLS)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def gerar_pdf_equipamentos(items: list[dict], projeto) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=15*mm, rightMargin=15*mm,
                            topMargin=15*mm, bottomMargin=15*mm)
    styles = getSampleStyleSheet()
    elems = []

    titulo = f"LISTA DE EQUIPAMENTOS — {projeto.codigo_projeto or ''}"
    elems.append(Paragraph(titulo, styles['Title']))
    cidade = getattr(projeto, 'cidade_instalacao', '') or ''
    estado = getattr(projeto, 'estado_uf', '') or ''
    if cidade or estado:
        elems.append(Paragraph(f"Cidade/Estado: {cidade}/{estado}", styles['Normal']))
    elems.append(Spacer(1, 6*mm))

    header = _COLUNAS
    data = [header]
    for it in items:
        data.append([
            str(it["n"]),
            it.get("descricao") or "—",
            it.get("modelo_pesquisa") or "—",
            it.get("fabricante") or "—",
            it.get("unidade") or "pç",
            str(it.get("quantidade") or 0),
        ])

    col_widths = [25*mm, 90*mm, 60*mm, 45*mm, 20*mm, 25*mm]
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#374151')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 8),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (4, 0), (5, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#D1D5DB')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F9FAFB')]),
    ]))
    elems.append(tbl)
    doc.build(elems)
    return buf.getvalue()
