# -*- coding: utf-8 -*-
"""Composição de Preço — exportação Excel COMPLETA (Tela 10). Inclui todas as seções visíveis:
Composição por bloco, Resumo por Bloco, Tabela de Orçamento, Comissionamento, DRE e Condições
de Pagamento. Duas modalidades: valores fixos (todos os usuários) e com fórmulas (master)."""
import io
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from ._estilo import (celula, barra, cabecalho_tabela, autosize, fmt_br,
                      CENTRO, ESQUERDA, ESQUERDA_LONGO, COR_MUTED, COR_TOTAL, COR_PRETO,
                      COR_TITULO, COR_CABECALHO, COR_EDITAVEL)

# ---------- Colunas da aba Composição (mesmo layout de composicao_preco_export.py) ----------
COLUNAS = ["Item", "Descrição", "Fabricante", "Centro de Custo", "Fator de Venda",
           "Quantidade", "Custo Unit. (R$)", "Custo Total (R$)",
           "Margem Contribuição (R$)", "Impostos (R$)", "Comissões (R$)",
           "Valor Total Venda (R$)",
           "Valor Venda C/ Negociação (R$)",
           "Observação"]
_NCOLS = len(COLUNAS)

_COLUNAS_RESUMO_BLOCO = ["Centro de Custo", "Custo Total", "Impostos", "Comissões",
                          "Margem Contribuição", "Vlr. Venda", "C/ Negociação"]
_CAMPOS_RESUMO_BLOCO = ("custo_total", "impostos", "comissoes", "margem_contribuicao",
                         "valor_total_venda", "valor_venda_negociacao")


def _linha_item(item, i):
    return [i, item.get("descricao") or "—", item.get("fabricante") or "—",
            item.get("centro_custo_codigo") or "—", item.get("fator_codigo") or "—",
            item.get("quantidade") or 0,
            fmt_br(item.get("custo_unitario"), 2), fmt_br(item.get("custo_total"), 2),
            fmt_br(item.get("margem_contribuicao"), 2), fmt_br(item.get("impostos"), 2),
            fmt_br(item.get("comissoes"), 2), fmt_br(item.get("valor_total_venda"), 2),
            fmt_br(item.get("valor_venda_negociacao"), 2), item.get("observacao") or ""]


# ==================== ABA 1: COMPOSIÇÃO DE PREÇO ====================

def _aba_composicao(wb, projeto, composicao):
    ws = wb.active
    ws.title = "Composição de Preço"
    linha = 1
    celula(ws, linha, 1,
           f"RESUMO DE EQUIPAMENTOS, MATERIAIS E COMPOSIÇÃO DE PREÇO — {projeto.codigo_projeto or ''}",
           negrito=True, tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    barra(ws, linha, "DADOS DO PROJETO", _NCOLS)
    linha += 1
    cidade = getattr(projeto, 'cidade_instalacao', '') or ''
    estado = getattr(projeto, 'estado_uf', '') or ''
    campos = [("Código Projeto", projeto.codigo_projeto),
              ("Cidade/Estado da Instalação", f"{cidade}/{estado}" if (cidade or estado) else "—"),
              ("Tensão Elétrica de Comando", projeto.tensao_comando),
              ("Tensão Elétrica da Instalação", projeto.tensao_equipamentos)]
    for rotulo, valor in campos:
        celula(ws, linha, 1, rotulo, negrito=True, alinhamento=ESQUERDA)
        celula(ws, linha, 2, valor or "—", alinhamento=ESQUERDA)
        ws.merge_cells(start_row=linha, start_column=2, end_row=linha, end_column=_NCOLS)
        linha += 1
    linha += 1

    for bloco, itens in composicao["blocos"].items():
        total = sum((it.get("valor_venda_negociacao") or 0) for it in itens)
        barra(ws, linha, f"{bloco.upper()}" + (f" — C/ Negociação: R$ {fmt_br(total, 2)}" if total else ""), _NCOLS)
        linha += 1
        cabecalho_tabela(ws, linha, COLUNAS)
        linha += 1
        if not itens:
            celula(ws, linha, 1, "Nenhum item.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=_NCOLS)
            linha += 1
        for i, item in enumerate(itens, start=1):
            for c, v in enumerate(_linha_item(item, i), start=1):
                celula(ws, linha, c, v, alinhamento=ESQUERDA if c in (2, 14) else CENTRO)
            linha += 1
        linha += 1

    ws.freeze_panes = "A1"
    autosize(ws, _NCOLS)


# ==================== ABA 2: RESUMO POR BLOCO ====================

def _aba_resumo(wb, projeto, resumo):
    ws = wb.create_sheet("Resumo por Bloco")
    ncols = len(_COLUNAS_RESUMO_BLOCO)
    linha = 1
    celula(ws, linha, 1, f"RESUMO POR BLOCO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2
    for bloco in resumo["blocos"]:
        barra(ws, linha, bloco["bloco"].upper(), ncols)
        linha += 1
        cabecalho_tabela(ws, linha, _COLUNAS_RESUMO_BLOCO)
        linha += 1
        if not bloco["centros_custo"]:
            celula(ws, linha, 1, "Nenhum lançamento.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols)
            linha += 1
        for cc in bloco["centros_custo"]:
            rotulo = cc["descricao"] or cc.get("centro_custo") or "Sem Centro de Custo"
            valores = [rotulo] + [fmt_br(cc.get(c), 2) for c in _CAMPOS_RESUMO_BLOCO]
            for c, v in enumerate(valores, start=1):
                celula(ws, linha, c, v, alinhamento=ESQUERDA if c == 1 else CENTRO)
            linha += 1
        sub = [f"Subtotal {bloco['bloco']}"] + [fmt_br(bloco["subtotal"].get(c), 2) for c in _CAMPOS_RESUMO_BLOCO]
        for c, v in enumerate(sub, start=1):
            celula(ws, linha, c, v, negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA if c == 1 else CENTRO)
        linha += 2
    tg = ["TOTAL GERAL"] + [fmt_br(resumo["total_geral"].get(c), 2) for c in _CAMPOS_RESUMO_BLOCO]
    for c, v in enumerate(tg, start=1):
        celula(ws, linha, c, v, negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO,
               alinhamento=ESQUERDA if c == 1 else CENTRO)
    ws.freeze_panes = "A1"
    autosize(ws, ncols)


# ==================== ABA 3: TABELA DE ORÇAMENTO ====================

def _aba_orcamento(wb, projeto, orcamento):
    ws = wb.create_sheet("Tabela de Orçamento")
    colunas_orc = ["Descrição", "Centro de Custo", "Unid.", "Quantidade", "Valor (R$)"]
    ncols = len(colunas_orc)
    linha = 1
    celula(ws, linha, 1, f"TABELA DE ORÇAMENTO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2
    for bloco in orcamento["ordem"]:
        dados_bloco = orcamento["blocos"][bloco]
        barra(ws, linha, f"{bloco.upper()} — R$ {fmt_br(dados_bloco['total'], 2)}", ncols)
        linha += 1
        cabecalho_tabela(ws, linha, colunas_orc)
        linha += 1
        if not dados_bloco["itens"] and not dados_bloco["extra_por_cc"]:
            celula(ws, linha, 1, "Nenhum item.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols)
            linha += 1
        for it in dados_bloco["itens"]:
            valores = [it["descricao"], it.get("cc") or "—", it["unidade"], it["quantidade"], fmt_br(it["valor"], 2)]
            for c, v in enumerate(valores, start=1):
                celula(ws, linha, c, v, alinhamento=ESQUERDA if c == 1 else CENTRO)
            linha += 1
        for chave_cc, valor in dados_bloco["extra_por_cc"].items():
            valores = [f"(Comissão agrupada) {chave_cc}", chave_cc, "-", "-", fmt_br(valor, 2)]
            for c, v in enumerate(valores, start=1):
                celula(ws, linha, c, v, cor_fonte=COR_MUTED, alinhamento=ESQUERDA if c == 1 else CENTRO)
            linha += 1
        linha += 1
    celula(ws, linha, 1, "VALOR TOTAL DA PROPOSTA", negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO,
           alinhamento=ESQUERDA_LONGO, borda=False)
    ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols - 1)
    celula(ws, linha, ncols, fmt_br(orcamento["total_geral"], 2), negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO)
    ws.freeze_panes = "A1"
    autosize(ws, ncols)


# ==================== ABA 4: COMISSIONAMENTO ====================

def _aba_comissionamento(wb, projeto, com):
    ws = wb.create_sheet("Comissionamento")
    colunas = ["Vendedor", "Comissão (%)", "Comissão (R$)"]
    ncols = len(colunas)
    linha = 1
    celula(ws, linha, 1, f"COMISSIONAMENTO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2
    cabecalho_tabela(ws, linha, colunas)
    linha += 1
    vendedores = com.get("itens") or []
    if not vendedores:
        celula(ws, linha, 1, "Nenhum vendedor vinculado.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
        ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols)
        linha += 1
    for v in vendedores:
        celula(ws, linha, 1, v.get("vendedor_nome") or "—", alinhamento=ESQUERDA)
        celula(ws, linha, 2, f"{(v.get('percentual') or 0) * 100:.1f}%".replace(".", ","))
        celula(ws, linha, 3, fmt_br(v.get("comissao_r"), 2))
        linha += 1
    soma_pct = sum((v.get("percentual") or 0) for v in vendedores)
    celula(ws, linha, 1, "TOTAL", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
    celula(ws, linha, 2, f"{soma_pct * 100:.1f}%".replace(".", ","),
           negrito=True, cor_fundo=COR_TOTAL)
    celula(ws, linha, 3, fmt_br(com.get("total_comissoes"), 2), negrito=True, cor_fundo=COR_TOTAL)
    ws.freeze_panes = "A1"
    autosize(ws, ncols)


# ==================== ABA 5: DRE ====================

def _aba_dre(wb, projeto, dre):
    ws = wb.create_sheet("DRE")
    linha = 1
    celula(ws, linha, 1, f"DRE DO PROJETO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2
    linhas_dre = [
        ("Receita de Vendas", dre["receita_vendas"], False),
        ("Receita de Comissões de Indicação de Negócio", dre["receita_comissoes"], False),
        ("Receita Bruta Total", dre["receita_bruta"], True),
        ("(-) Impostos sobre Vendas", -dre["impostos_vendas"], False),
        ("(-) Impostos sobre Comissões", -dre["impostos_comissoes"], False),
        ("(-) Impostos", -dre["impostos"], True),
        ("(=) Receita Líquida", dre["receita_liquida"], True),
        ("(-) Custo dos Materiais/Serviços", -dre["custo"], False),
        ("(=) Lucro Bruto", dre["lucro_bruto"], True),
        ("(-) Comissões (reais, por vendedor)", -dre["comissoes"], False),
        ("(=) Resultado do Projeto", dre["resultado"], True),
    ]
    for rotulo, valor, negrito in linhas_dre:
        celula(ws, linha, 1, rotulo, negrito=negrito, alinhamento=ESQUERDA,
               cor_fundo=COR_TOTAL if negrito else None)
        celula(ws, linha, 2, f"R$ {fmt_br(valor, 2)}", negrito=negrito, cor_fundo=COR_TOTAL if negrito else None)
        linha += 1
    if dre.get("margem_liquida_pct") is not None:
        celula(ws, linha, 1, "Margem líquida", alinhamento=ESQUERDA, cor_fonte=COR_MUTED, borda=False)
        celula(ws, linha, 2, f"{dre['margem_liquida_pct'] * 100:.1f}%".replace(".", ","), cor_fonte=COR_MUTED, borda=False)
    ws.freeze_panes = "A1"
    autosize(ws, 2)


# ==================== ABA 6: CONDIÇÕES DE PAGAMENTO ====================

def _aba_condicoes_pagamento(wb, projeto, agenda):
    if not agenda or not agenda.get("parcelas"):
        return
    ws = wb.create_sheet("Condições de Pagamento")
    colunas = ["Descrição", "Data", "Valor (R$)"]
    ncols = len(colunas)
    linha = 1
    celula(ws, linha, 1, f"CONDIÇÕES DE PAGAMENTO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2
    cabecalho_tabela(ws, linha, colunas)
    linha += 1
    for p in agenda["parcelas"]:
        celula(ws, linha, 1, p.get("descricao") or "—", alinhamento=ESQUERDA)
        celula(ws, linha, 2, p.get("data") or "—")
        celula(ws, linha, 3, fmt_br(p.get("valor"), 2))
        linha += 1
    celula(ws, linha, 1, "TOTAL", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
    celula(ws, linha, 2, "", cor_fundo=COR_TOTAL)
    celula(ws, linha, 3, fmt_br(agenda.get("total"), 2), negrito=True, cor_fundo=COR_TOTAL)
    ws.freeze_panes = "A1"
    autosize(ws, ncols)


# ==================== FUNÇÃO PÚBLICA: VALORES FIXOS ====================

def gerar_excel_composicao_completa(projeto, composicao, resumo, orcamento, com, dre, agenda) -> bytes:
    wb = Workbook()
    _aba_composicao(wb, projeto, composicao)
    _aba_resumo(wb, projeto, resumo)
    _aba_orcamento(wb, projeto, orcamento)
    _aba_comissionamento(wb, projeto, com)
    _aba_dre(wb, projeto, dre)
    _aba_condicoes_pagamento(wb, projeto, agenda)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ==================== FUNÇÃO PÚBLICA: COM FÓRMULAS ====================

_BLOCO_COMISSOES = "Comissões por Indicação de Negócio"
_FMT_NUM = '#,##0.00'


def _celula_formula(ws, r, col, formula):
    c = ws.cell(row=r, column=col, value=formula)
    from openpyxl.styles import Border, Side
    _THIN = Side(style="thin", color="D1D5DB")
    c.border = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
    c.alignment = CENTRO
    c.number_format = _FMT_NUM
    return c


def _celula_editavel(ws, r, col, valor, *, alinhamento=None):
    c = celula(ws, r, col, valor, cor_fundo=COR_EDITAVEL, alinhamento=alinhamento or CENTRO)
    return c


def gerar_excel_composicao_completa_formulas(projeto, composicao, resumo, orcamento, com, dre,
                                              agenda, fatores, empresa, soma_comissao,
                                              margem_negociacao_pct) -> bytes:
    wb = Workbook()

    # --- Aba Parâmetros ---
    ws_p = wb.active
    ws_p.title = "Parâmetros"
    linha = 1
    celula(ws_p, linha, 1, "PARÂMETROS DA COMPOSIÇÃO DE PREÇO", negrito=True, tamanho=14,
           alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    barra(ws_p, linha, "EMPRESA", 4)
    linha += 1
    celula(ws_p, linha, 1, "Razão Social", negrito=True, alinhamento=ESQUERDA)
    celula(ws_p, linha, 2, (empresa.razao_social if empresa else "—") or "—", alinhamento=ESQUERDA)
    linha += 1
    celula(ws_p, linha, 1, "ICMS (Vendas/Peças/Revenda) %", negrito=True, alinhamento=ESQUERDA)
    _celula_editavel(ws_p, linha, 2, (empresa.pct_imposto_vendas if empresa else 0) or 0)
    ws_p.cell(row=linha, column=2).number_format = '0.0%'
    linha_icms = linha
    linha += 1
    celula(ws_p, linha, 1, "ISS (Serviços) %", negrito=True, alinhamento=ESQUERDA)
    _celula_editavel(ws_p, linha, 2, (empresa.pct_imposto_servicos if empresa else 0) or 0)
    ws_p.cell(row=linha, column=2).number_format = '0.0%'
    linha_iss = linha
    linha += 1

    celula(ws_p, linha, 1, "Soma Comissão Vendedores %", negrito=True, alinhamento=ESQUERDA)
    _celula_editavel(ws_p, linha, 2, soma_comissao or 0)
    ws_p.cell(row=linha, column=2).number_format = '0.0%'
    linha_soma_comissao = linha
    linha += 1

    celula(ws_p, linha, 1, "Margem de Negociação %", negrito=True, alinhamento=ESQUERDA)
    _celula_editavel(ws_p, linha, 2, margem_negociacao_pct or 0)
    ws_p.cell(row=linha, column=2).number_format = '0.0%'
    linha_margem_neg = linha
    linha += 2

    barra(ws_p, linha, "FATORES DE VENDA DO PROJETO", 6)
    linha += 1
    cabecalho_tabela(ws_p, linha, ["Código", "Tipo", "Margem %", "Tipo Faturamento", "Descrição", "Aplica Comissão"])
    linha += 1
    fator_linhas = {}
    for f in fatores:
        cod = f.get("codigo") if isinstance(f, dict) else f.codigo
        fator_linhas[cod] = linha
        tipo = f.get("tipo") if isinstance(f, dict) else f.tipo
        margem = f.get("pct_margem") if isinstance(f, dict) else f.pct_margem
        tfat = f.get("tipo_faturamento") if isinstance(f, dict) else f.tipo_faturamento
        desc = f.get("descricao") if isinstance(f, dict) else f.descricao
        ac = f.get("aplica_comissao") if isinstance(f, dict) else f.aplica_comissao
        _celula_editavel(ws_p, linha, 1, cod or "—")
        _celula_editavel(ws_p, linha, 2, tipo or "—")
        _celula_editavel(ws_p, linha, 3, margem or 0)
        ws_p.cell(row=linha, column=3).number_format = '0.0%'
        _celula_editavel(ws_p, linha, 4, tfat or "Próprio")
        _celula_editavel(ws_p, linha, 5, desc or "—", alinhamento=ESQUERDA)
        _celula_editavel(ws_p, linha, 6, 1 if ac is not False else 0)
        linha += 1

    autosize(ws_p, 6)

    ref_icms = f"'Parâmetros'!$B${linha_icms}"
    ref_iss = f"'Parâmetros'!$B${linha_iss}"
    ref_soma_comissao = f"'Parâmetros'!$B${linha_soma_comissao}"
    ref_margem_neg = f"'Parâmetros'!$B${linha_margem_neg}"

    # --- Aba Composição com Fórmulas ---
    _NCOLS_F = _NCOLS + 2
    COLUNAS_F = COLUNAS + ["Bloco", "CC Código"]
    ws = wb.create_sheet("Composição de Preço")
    linha = 1
    celula(ws, linha, 1,
           f"RESUMO DE EQUIPAMENTOS, MATERIAIS E COMPOSIÇÃO DE PREÇO — {projeto.codigo_projeto or ''}",
           negrito=True, tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    barra(ws, linha, "DADOS DO PROJETO", _NCOLS)
    linha += 1
    cidade = getattr(projeto, 'cidade_instalacao', '') or ''
    estado = getattr(projeto, 'estado_uf', '') or ''
    campos_proj = [("Código Projeto", projeto.codigo_projeto),
                   ("Cidade/Estado da Instalação", f"{cidade}/{estado}" if (cidade or estado) else "—"),
                   ("Tensão Elétrica de Comando", projeto.tensao_comando),
                   ("Tensão Elétrica da Instalação", projeto.tensao_equipamentos)]
    for rotulo, valor in campos_proj:
        celula(ws, linha, 1, rotulo, negrito=True, alinhamento=ESQUERDA)
        celula(ws, linha, 2, valor or "—", alinhamento=ESQUERDA)
        ws.merge_cells(start_row=linha, start_column=2, end_row=linha, end_column=_NCOLS)
        linha += 1
    linha += 1

    item_linhas = []
    col_qtd = get_column_letter(6)
    col_cu = get_column_letter(7)
    col_ct = get_column_letter(8)
    col_margem = get_column_letter(9)
    col_impostos = get_column_letter(10)
    col_comissao = get_column_letter(11)
    col_venda = get_column_letter(12)
    col_neg = get_column_letter(13)
    col_bloco = get_column_letter(15)
    col_cc = get_column_letter(16)
    col_incl = get_column_letter(17)

    COLUNAS_EXT = COLUNAS + ["Bloco", "CC Código", "Incl. Orçam."]

    for bloco, itens in composicao["blocos"].items():
        total = sum((it.get("valor_venda_negociacao") or 0) for it in itens)
        barra(ws, linha, f"{bloco.upper()}" + (f" — C/ Negociação: R$ {fmt_br(total, 2)}" if total else ""), _NCOLS)
        linha += 1
        cabecalho_tabela(ws, linha, COLUNAS)
        for extra_col, titulo in [(15, "Bloco"), (16, "CC Código"), (17, "Incl. Orçam.")]:
            celula(ws, linha, extra_col, titulo, negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_CABECALHO)
        linha += 1
        if not itens:
            celula(ws, linha, 1, "Nenhum item.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=_NCOLS)
            linha += 1
        for i, item in enumerate(itens, start=1):
            r = linha
            repasse = item.get("repasse", False)
            fat_direto = item.get("faturamento_direto", False)
            eh_comissao_bloco = (bloco == _BLOCO_COMISSOES)
            incluir = item.get("incluir_orcamento", True)

            celula(ws, r, 1, i)
            celula(ws, r, 2, item.get("descricao") or "—", alinhamento=ESQUERDA)
            celula(ws, r, 3, item.get("fabricante") or "—")
            celula(ws, r, 4, item.get("centro_custo_codigo") or "—")
            celula(ws, r, 5, item.get("fator_codigo") or "—")
            _celula_editavel(ws, r, 6, item.get("quantidade") or 0)
            if eh_comissao_bloco:
                celula(ws, r, 7, item.get("custo_unitario") or 0)
            else:
                _celula_editavel(ws, r, 7, item.get("custo_unitario") or 0)

            celula(ws, r, 15, bloco, borda=False)
            celula(ws, r, 16, item.get("centro_custo_codigo") or "", borda=False)
            celula(ws, r, 17, 1 if incluir else 0, borda=False)

            if repasse or fat_direto:
                _celula_formula(ws, r, 8, f"={col_qtd}{r}*{col_cu}{r}")
                celula(ws, r, 9, 0)
                celula(ws, r, 10, 0)
                celula(ws, r, 11, 0)
                _celula_formula(ws, r, 12, f"={col_ct}{r}")
                _celula_formula(ws, r, 13, f"={col_venda}{r}*(1+{ref_margem_neg})")
            elif eh_comissao_bloco:
                _celula_formula(ws, r, 8, f"={col_qtd}{r}*{col_cu}{r}")
                fator_codigo = item.get("fator_codigo")
                f_linha = fator_linhas.get(fator_codigo)
                if f_linha:
                    ref_margem_pct = f"'Parâmetros'!$C${f_linha}"
                    ref_ac = f"'Parâmetros'!$F${f_linha}"
                    ref_com = f"IF({ref_ac}=1,{ref_soma_comissao},0)"
                else:
                    ref_margem_pct = "0"
                    ref_com = "0"
                _celula_formula(ws, r, 9, f"={col_ct}{r}*{ref_margem_pct}")
                _celula_formula(ws, r, 10, f"={col_venda}{r}*{ref_iss}")
                _celula_formula(ws, r, 11, f"={col_venda}{r}*{ref_com}")
                _celula_formula(ws, r, 12, f"=({col_ct}{r}+{col_margem}{r})/(1-{ref_iss}-{ref_com})")
                _celula_formula(ws, r, 13, f"={col_venda}{r}*(1+{ref_margem_neg})")
            else:
                fator_codigo = item.get("fator_codigo")
                f_linha = fator_linhas.get(fator_codigo)
                if f_linha:
                    ref_margem_pct = f"'Parâmetros'!$C${f_linha}"
                    ref_tipo = f"'Parâmetros'!$B${f_linha}"
                    ref_imp = f'IF(OR(UPPER({ref_tipo})="VENDAS",UPPER({ref_tipo})="PEÇAS",UPPER({ref_tipo})="REVENDA"),{ref_icms},IF(UPPER({ref_tipo})="SERVIÇOS",{ref_iss},0))'
                    ref_ac = f"'Parâmetros'!$F${f_linha}"
                    ref_com = f"IF({ref_ac}=1,{ref_soma_comissao},0)"
                else:
                    ref_margem_pct = "0"
                    ref_imp = "0"
                    ref_com = "0"

                _celula_formula(ws, r, 8, f"={col_qtd}{r}*{col_cu}{r}")
                _celula_formula(ws, r, 9, f"={col_ct}{r}*{ref_margem_pct}")
                _celula_formula(ws, r, 12, f"=({col_ct}{r}+{col_margem}{r})/(1-({ref_imp})-{ref_com})")
                _celula_formula(ws, r, 10, f"={col_venda}{r}*({ref_imp})")
                _celula_formula(ws, r, 11, f"={col_venda}{r}*{ref_com}")
                _celula_formula(ws, r, 13, f"={col_venda}{r}*(1+{ref_margem_neg})")

            celula(ws, r, 14, item.get("observacao") or "", alinhamento=ESQUERDA)
            item_linhas.append({"row": r, "bloco": bloco, "item": item})
            linha += 1
        linha += 1

    ws.freeze_panes = "A1"
    ws.column_dimensions[get_column_letter(15)].hidden = True
    ws.column_dimensions[get_column_letter(16)].hidden = True
    ws.column_dimensions[get_column_letter(17)].hidden = True
    autosize(ws, _NCOLS)

    primeira_item = item_linhas[0]["row"] if item_linhas else 1
    ultima_item = item_linhas[-1]["row"] if item_linhas else 1
    comp_nome = "'Composição de Preço'"

    # --- Aba Resumo por Bloco com Fórmulas ---
    _aba_resumo_formulas(wb, projeto, resumo, comp_nome, item_linhas, primeira_item, ultima_item)

    # --- Aba Tabela de Orçamento com Fórmulas ---
    orc_total_row = _aba_orcamento_formulas(wb, projeto, orcamento, comp_nome, item_linhas, primeira_item, ultima_item)

    # --- Aba Comissionamento com Fórmulas ---
    _aba_comissionamento_formulas(wb, projeto, com, comp_nome, primeira_item, ultima_item)

    # --- Aba DRE com Fórmulas ---
    _aba_dre_formulas(wb, projeto, dre, comp_nome, item_linhas, primeira_item, ultima_item)

    # --- Aba Condições de Pagamento com Fórmulas ---
    _aba_condicoes_pagamento_formulas(wb, projeto, agenda, orc_total_row)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _aba_resumo_formulas(wb, projeto, resumo, comp_nome, item_linhas, pri, ult):
    ws = wb.create_sheet("Resumo por Bloco")
    ncols = len(_COLUNAS_RESUMO_BLOCO)
    linha = 1
    celula(ws, linha, 1, f"RESUMO POR BLOCO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    rng_bloco = f"{comp_nome}!$O${pri}:$O${ult}"
    rng_cc = f"{comp_nome}!$P${pri}:$P${ult}"
    rng_incl = f"{comp_nome}!$Q${pri}:$Q${ult}"
    campos_col = {"custo_total": "H", "impostos": "J", "comissoes": "K",
                  "margem_contribuicao": "I", "valor_total_venda": "L",
                  "valor_venda_negociacao": "M"}

    subtotal_linhas = []

    for bloco_data in resumo["blocos"]:
        bloco = bloco_data["bloco"]
        barra(ws, linha, bloco.upper(), ncols)
        linha += 1
        cabecalho_tabela(ws, linha, _COLUNAS_RESUMO_BLOCO)
        linha += 1

        linhas_cc = []
        if not bloco_data["centros_custo"]:
            celula(ws, linha, 1, "Nenhum lançamento.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols)
            linha += 1
        for cc in bloco_data["centros_custo"]:
            r = linha
            rotulo = cc["descricao"] or cc.get("centro_custo") or "Sem Centro de Custo"
            cc_code = cc.get("centro_custo") or ""
            celula(ws, r, 1, rotulo, alinhamento=ESQUERDA)
            for ci, campo in enumerate(_CAMPOS_RESUMO_BLOCO, start=2):
                col_letra = campos_col.get(campo, "M")
                rng_val = f"{comp_nome}!${col_letra}${pri}:${col_letra}${ult}"
                rng_val_safe = f"IF(ISNUMBER({rng_val}),{rng_val},0)"
                if cc_code:
                    formula = f'=SUMPRODUCT(({rng_bloco}="{bloco}")*({rng_cc}="{cc_code}")*({rng_incl}=1)*{rng_val_safe})'
                else:
                    formula = f'=SUMPRODUCT(({rng_bloco}="{bloco}")*({rng_cc}="")*({rng_incl}=1)*{rng_val_safe})'
                _celula_formula(ws, r, ci, formula)
            linhas_cc.append(r)
            linha += 1

        sub_r = linha
        celula(ws, sub_r, 1, f"Subtotal {bloco}", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
        for ci in range(2, ncols + 1):
            if linhas_cc:
                refs = "+".join(f"{get_column_letter(ci)}{lr}" for lr in linhas_cc)
                _celula_formula(ws, sub_r, ci, f"={refs}")
                ws.cell(row=sub_r, column=ci).font = ws.cell(row=sub_r, column=ci).font.copy(bold=True)
                from openpyxl.styles import PatternFill
                ws.cell(row=sub_r, column=ci).fill = PatternFill("solid", fgColor=COR_TOTAL)
            else:
                celula(ws, sub_r, ci, 0, negrito=True, cor_fundo=COR_TOTAL)
        subtotal_linhas.append(sub_r)
        linha += 2

    tg_r = linha
    celula(ws, tg_r, 1, "TOTAL GERAL", negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO,
           alinhamento=ESQUERDA)
    for ci in range(2, ncols + 1):
        if subtotal_linhas:
            refs = "+".join(f"{get_column_letter(ci)}{sr}" for sr in subtotal_linhas)
            _celula_formula(ws, tg_r, ci, f"={refs}")
            c = ws.cell(row=tg_r, column=ci)
            from openpyxl.styles import Font as _Font, PatternFill as _PF
            c.font = _Font(bold=True, color="FFFFFF")
            c.fill = _PF("solid", fgColor=COR_PRETO)
        else:
            celula(ws, tg_r, ci, 0, negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO)

    ws.freeze_panes = "A1"
    autosize(ws, ncols)


def _aba_orcamento_formulas(wb, projeto, orcamento, comp_nome, item_linhas, pri, ult):
    ws = wb.create_sheet("Tabela de Orçamento")
    colunas_orc = ["Descrição", "Centro de Custo", "Unid.", "Quantidade", "Valor (R$)"]
    ncols = len(colunas_orc)
    linha = 1
    celula(ws, linha, 1, f"TABELA DE ORÇAMENTO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    item_row_map = {}
    for il in item_linhas:
        item_row_map[id(il["item"])] = il["row"]

    bloco_total_linhas = []

    for bloco in orcamento["ordem"]:
        dados_bloco = orcamento["blocos"][bloco]
        barra(ws, linha, bloco.upper(), ncols)
        linha += 1
        cabecalho_tabela(ws, linha, colunas_orc)
        linha += 1

        item_valor_linhas = []

        if not dados_bloco["itens"] and not dados_bloco["extra_por_cc"]:
            celula(ws, linha, 1, "Nenhum item.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols)
            linha += 1
        for it in dados_bloco["itens"]:
            celula(ws, linha, 1, it["descricao"], alinhamento=ESQUERDA)
            celula(ws, linha, 2, it.get("cc") or "—")
            celula(ws, linha, 3, it["unidade"])
            celula(ws, linha, 4, it["quantidade"])
            comp_row = None
            for il in item_linhas:
                if (il["item"].get("descricao") == it["descricao"] and
                    il["bloco"] == bloco and
                    il["item"].get("incluir_orcamento", True)):
                    comp_row = il["row"]
                    break
            if comp_row:
                _celula_formula(ws, linha, 5, f"={comp_nome}!$M${comp_row}")
            else:
                celula(ws, linha, 5, fmt_br(it["valor"], 2))
            item_valor_linhas.append(linha)
            linha += 1

        for chave_cc, valor in dados_bloco["extra_por_cc"].items():
            celula(ws, linha, 1, f"(Comissão agrupada) {chave_cc}", cor_fonte=COR_MUTED, alinhamento=ESQUERDA)
            celula(ws, linha, 2, chave_cc, cor_fonte=COR_MUTED)
            celula(ws, linha, 3, "-", cor_fonte=COR_MUTED)
            celula(ws, linha, 4, "-", cor_fonte=COR_MUTED)
            celula(ws, linha, 5, fmt_br(valor, 2), cor_fonte=COR_MUTED)
            item_valor_linhas.append(linha)
            linha += 1

        if item_valor_linhas:
            total_r = linha
            celula(ws, total_r, 1, f"Total {bloco}", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
            for c in range(2, ncols):
                celula(ws, total_r, c, "", cor_fundo=COR_TOTAL)
            refs = "+".join(f"E{vl}" for vl in item_valor_linhas)
            _celula_formula(ws, total_r, 5, f"={refs}")
            ws.cell(row=total_r, column=5).font = ws.cell(row=total_r, column=5).font.copy(bold=True)
            from openpyxl.styles import PatternFill as _PF2
            ws.cell(row=total_r, column=5).fill = _PF2("solid", fgColor=COR_TOTAL)
            bloco_total_linhas.append(total_r)
            linha += 1

        linha += 1

    tg_r = linha
    celula(ws, tg_r, 1, "VALOR TOTAL DA PROPOSTA", negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO,
           alinhamento=ESQUERDA_LONGO, borda=False)
    ws.merge_cells(start_row=tg_r, start_column=1, end_row=tg_r, end_column=ncols - 1)
    if bloco_total_linhas:
        refs = "+".join(f"E{bt}" for bt in bloco_total_linhas)
        _celula_formula(ws, tg_r, ncols, f"={refs}")
        c = ws.cell(row=tg_r, column=ncols)
        from openpyxl.styles import Font as _F2, PatternFill as _PF3
        c.font = _F2(bold=True, color="FFFFFF")
        c.fill = _PF3("solid", fgColor=COR_PRETO)
    else:
        celula(ws, tg_r, ncols, 0, negrito=True, cor_fonte="FFFFFF", cor_fundo=COR_PRETO)

    ws.freeze_panes = "A1"
    autosize(ws, ncols)
    return tg_r


def _aba_comissionamento_formulas(wb, projeto, com, comp_nome, pri, ult):
    ws = wb.create_sheet("Comissionamento")
    colunas = ["Vendedor", "Comissão (%)", "Comissão (R$)"]
    ncols = len(colunas)
    linha = 1
    celula(ws, linha, 1, f"COMISSIONAMENTO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    rng_incl = f"{comp_nome}!$Q${pri}:$Q${ult}"
    rng_comissao = f"{comp_nome}!$K${pri}:$K${ult}"

    celula(ws, linha, 1, "Total Comissões Orçadas (da composição)", negrito=True, alinhamento=ESQUERDA)
    _celula_formula(ws, linha, 2, f"=SUMPRODUCT(IF(ISNUMBER({rng_incl}),{rng_incl},0)*IF(ISNUMBER({rng_comissao}),{rng_comissao},0))")
    linha_total_comissoes = linha
    ref_total_com = f"B{linha_total_comissoes}"
    linha += 2

    cabecalho_tabela(ws, linha, colunas)
    linha += 1
    vendedores = com.get("itens") or []
    if not vendedores:
        celula(ws, linha, 1, "Nenhum vendedor vinculado.", alinhamento=ESQUERDA_LONGO, borda=False, cor_fonte=COR_MUTED)
        ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=ncols)
        linha += 1

    pct_linhas = []
    com_linhas = []
    soma_pct_linha = None
    for v in vendedores:
        r = linha
        celula(ws, r, 1, v.get("vendedor_nome") or "—", alinhamento=ESQUERDA)
        _celula_editavel(ws, r, 2, (v.get("percentual") or 0))
        ws.cell(row=r, column=2).number_format = '0.0%'
        pct_linhas.append(r)
        com_linhas.append(r)
        linha += 1

    if pct_linhas:
        soma_pct_r = linha
        celula(ws, soma_pct_r, 1, "Soma %", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
        refs_pct = "+".join(f"B{pl}" for pl in pct_linhas)
        _celula_formula(ws, soma_pct_r, 2, f"={refs_pct}")
        ws.cell(row=soma_pct_r, column=2).number_format = '0.0%'
        ws.cell(row=soma_pct_r, column=2).font = ws.cell(row=soma_pct_r, column=2).font.copy(bold=True)
        from openpyxl.styles import PatternFill as _PF4
        ws.cell(row=soma_pct_r, column=2).fill = _PF4("solid", fgColor=COR_TOTAL)
        soma_pct_linha = soma_pct_r

        for r in com_linhas:
            if soma_pct_linha:
                _celula_formula(ws, r, 3,
                    f"=IF(B{soma_pct_linha}=0,0,{ref_total_com}*(B{r}/B{soma_pct_linha}))")
            else:
                celula(ws, r, 3, 0)

        total_com_r = linha + 1
        celula(ws, total_com_r, 1, "TOTAL", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
        celula(ws, total_com_r, 2, "", cor_fundo=COR_TOTAL)
        refs_com = "+".join(f"C{cl}" for cl in com_linhas)
        _celula_formula(ws, total_com_r, 3, f"={refs_com}")
        ws.cell(row=total_com_r, column=3).font = ws.cell(row=total_com_r, column=3).font.copy(bold=True)
        from openpyxl.styles import PatternFill as _PF5
        ws.cell(row=total_com_r, column=3).fill = _PF5("solid", fgColor=COR_TOTAL)

    ws.freeze_panes = "A1"
    autosize(ws, ncols)


def _aba_dre_formulas(wb, projeto, dre, comp_nome, item_linhas, pri, ult):
    ws = wb.create_sheet("DRE")
    linha = 1
    celula(ws, linha, 1, f"DRE DO PROJETO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    rng_bloco = f"{comp_nome}!$O${pri}:$O${ult}"
    rng_incl = f"{comp_nome}!$Q${pri}:$Q${ult}"
    rng_neg = f"{comp_nome}!$M${pri}:$M${ult}"
    rng_imp = f"{comp_nome}!$J${pri}:$J${ult}"
    rng_ct = f"{comp_nome}!$H${pri}:$H${ult}"
    rng_neg_safe = f"IF(ISNUMBER({rng_neg}),{rng_neg},0)"
    rng_imp_safe = f"IF(ISNUMBER({rng_imp}),{rng_imp},0)"
    rng_ct_safe = f"IF(ISNUMBER({rng_ct}),{rng_ct},0)"

    bloco_com = _BLOCO_COMISSOES

    r_receita_vendas = linha
    celula(ws, linha, 1, "Receita de Vendas", alinhamento=ESQUERDA)
    _celula_formula(ws, linha, 2,
        f'=SUMPRODUCT(({rng_bloco}<>"{bloco_com}")*({rng_incl}=1)*{rng_neg_safe})')
    linha += 1

    r_receita_comissoes = linha
    celula(ws, linha, 1, "Receita de Comissões de Indicação de Negócio", alinhamento=ESQUERDA)
    _celula_formula(ws, linha, 2,
        f'=SUMPRODUCT(({rng_bloco}="{bloco_com}")*({rng_incl}=1)*{rng_neg_safe})')
    linha += 1

    r_receita_bruta = linha
    celula(ws, linha, 1, "Receita Bruta Total", negrito=True, alinhamento=ESQUERDA, cor_fundo=COR_TOTAL)
    _celula_formula(ws, linha, 2, f"=B{r_receita_vendas}+B{r_receita_comissoes}")
    ws.cell(row=linha, column=2).font = ws.cell(row=linha, column=2).font.copy(bold=True)
    from openpyxl.styles import PatternFill as _PF6
    ws.cell(row=linha, column=2).fill = _PF6("solid", fgColor=COR_TOTAL)
    linha += 1

    r_imp_vendas = linha
    celula(ws, linha, 1, "(-) Impostos sobre Vendas", alinhamento=ESQUERDA)
    _celula_formula(ws, linha, 2,
        f'=-SUMPRODUCT(({rng_bloco}<>"{bloco_com}")*({rng_incl}=1)*{rng_imp_safe})')
    linha += 1

    r_imp_comissoes = linha
    celula(ws, linha, 1, "(-) Impostos sobre Comissões", alinhamento=ESQUERDA)
    _celula_formula(ws, linha, 2,
        f'=-SUMPRODUCT(({rng_bloco}="{bloco_com}")*({rng_incl}=1)*{rng_imp_safe})')
    linha += 1

    r_impostos = linha
    celula(ws, linha, 1, "(-) Impostos", negrito=True, alinhamento=ESQUERDA, cor_fundo=COR_TOTAL)
    _celula_formula(ws, linha, 2, f"=B{r_imp_vendas}+B{r_imp_comissoes}")
    ws.cell(row=linha, column=2).font = ws.cell(row=linha, column=2).font.copy(bold=True)
    ws.cell(row=linha, column=2).fill = _PF6("solid", fgColor=COR_TOTAL)
    linha += 1

    r_receita_liq = linha
    celula(ws, linha, 1, "(=) Receita Líquida", negrito=True, alinhamento=ESQUERDA, cor_fundo=COR_TOTAL)
    _celula_formula(ws, linha, 2, f"=B{r_receita_bruta}+B{r_impostos}")
    ws.cell(row=linha, column=2).font = ws.cell(row=linha, column=2).font.copy(bold=True)
    ws.cell(row=linha, column=2).fill = _PF6("solid", fgColor=COR_TOTAL)
    linha += 1

    r_custo = linha
    celula(ws, linha, 1, "(-) Custo dos Materiais/Serviços", alinhamento=ESQUERDA)
    _celula_formula(ws, linha, 2,
        f'=-SUMPRODUCT(({rng_bloco}<>"{bloco_com}")*({rng_incl}=1)*{rng_ct_safe})')
    linha += 1

    r_lucro_bruto = linha
    celula(ws, linha, 1, "(=) Lucro Bruto", negrito=True, alinhamento=ESQUERDA, cor_fundo=COR_TOTAL)
    _celula_formula(ws, linha, 2, f"=B{r_receita_liq}+B{r_custo}")
    ws.cell(row=linha, column=2).font = ws.cell(row=linha, column=2).font.copy(bold=True)
    ws.cell(row=linha, column=2).fill = _PF6("solid", fgColor=COR_TOTAL)
    linha += 1

    r_comissoes = linha
    celula(ws, linha, 1, "(-) Comissões (reais, por vendedor)", alinhamento=ESQUERDA)
    com_ws = wb["Comissionamento"]
    com_total_cell = None
    for row in com_ws.iter_rows():
        for cell in row:
            if cell.value == "TOTAL" and cell.column == 1:
                com_total_cell = f"'Comissionamento'!$C${cell.row}"
                break
    if com_total_cell:
        _celula_formula(ws, linha, 2, f"=-{com_total_cell}")
    else:
        celula(ws, linha, 2, fmt_br(-dre["comissoes"], 2))
    linha += 1

    r_resultado = linha
    celula(ws, linha, 1, "(=) Resultado do Projeto", negrito=True, alinhamento=ESQUERDA, cor_fundo=COR_TOTAL)
    _celula_formula(ws, linha, 2, f"=B{r_lucro_bruto}+B{r_comissoes}")
    ws.cell(row=linha, column=2).font = ws.cell(row=linha, column=2).font.copy(bold=True)
    ws.cell(row=linha, column=2).fill = _PF6("solid", fgColor=COR_TOTAL)
    linha += 1

    celula(ws, linha, 1, "Margem líquida", alinhamento=ESQUERDA, cor_fonte=COR_MUTED, borda=False)
    _celula_formula(ws, linha, 2, f"=IF(B{r_receita_bruta}=0,0,B{r_resultado}/B{r_receita_bruta})")
    ws.cell(row=linha, column=2).number_format = '0.0%'
    ws.cell(row=linha, column=2).font = ws.cell(row=linha, column=2).font.copy(color=COR_MUTED)
    ws.cell(row=linha, column=2).border = None

    ws.freeze_panes = "A1"
    autosize(ws, 2)


def _aba_condicoes_pagamento_formulas(wb, projeto, agenda, orc_total_row=None):
    if not agenda or not agenda.get("parcelas"):
        return
    ws = wb.create_sheet("Condições de Pagamento")
    colunas = ["Descrição", "Data", "Valor (R$)"]
    ncols = len(colunas)
    linha = 1
    celula(ws, linha, 1, f"CONDIÇÕES DE PAGAMENTO — {projeto.codigo_projeto or ''}", negrito=True,
           tamanho=14, alinhamento=ESQUERDA_LONGO, borda=False)
    linha += 2

    config = agenda.get("config")
    ref_total = None
    ref_pct_sinal = None
    ref_pct_retencao = None  # SE-306

    if config and orc_total_row:
        barra(ws, linha, "PARÂMETROS", ncols)
        linha += 1
        celula(ws, linha, 1, "Valor Total da Proposta", negrito=True, alinhamento=ESQUERDA)
        _celula_formula(ws, linha, 2, f"='Tabela de Orçamento'!$E${orc_total_row}")
        ws.cell(row=linha, column=2).number_format = _FMT_NUM
        ref_total = f"B{linha}"
        linha += 1
        celula(ws, linha, 1, "Percentual Sinal (%)", negrito=True, alinhamento=ESQUERDA)
        _celula_editavel(ws, linha, 2, config["percentual_sinal"] or 0)
        ws.cell(row=linha, column=2).number_format = '0.0%'
        ref_pct_sinal = f"B{linha}"
        linha += 1
        # SE-306: percentual de retenção
        celula(ws, linha, 1, "Percentual Retenção (%)", negrito=True, alinhamento=ESQUERDA)
        _celula_editavel(ws, linha, 2, config.get("percentual_retencao") or 0)
        ws.cell(row=linha, column=2).number_format = '0.0%'
        ref_pct_retencao = f"B{linha}"
        linha += 2

    cabecalho_tabela(ws, linha, colunas)
    linha += 1

    parcelas = agenda["parcelas"]
    # SE-306: parcelas normais excluem Sinal (ordem 0) e Retenção (descrição "Retenção")
    qtd_parcelas = len([p for p in parcelas if p.get("ordem", 0) > 0 and p.get("descricao") != "Retenção"])
    valor_linhas = []
    sinal_linha = None
    # SE-306: fórmula de desconto da retenção no saldo das parcelas
    desc_retencao = f"-ROUND({ref_total}*{ref_pct_retencao},2)" if ref_pct_retencao else ""

    for p in parcelas:
        celula(ws, linha, 1, p.get("descricao") or "—", alinhamento=ESQUERDA)
        _celula_editavel(ws, linha, 2, p.get("data") or "—")
        ordem = p.get("ordem", 0)
        eh_retencao = p.get("descricao") == "Retenção"

        if ref_total and ref_pct_sinal:
            if ordem == 0:
                _celula_formula(ws, linha, 3, f"=ROUND({ref_total}*{ref_pct_sinal},2)")
                sinal_linha = linha
            elif eh_retencao and ref_pct_retencao:
                # SE-306: linha de Retenção = Total * % Retenção
                _celula_formula(ws, linha, 3, f"=ROUND({ref_total}*{ref_pct_retencao},2)")
            elif sinal_linha and ordem == qtd_parcelas and qtd_parcelas > 1:
                anteriores = "+".join(f"C{vl}" for vl in valor_linhas if vl != sinal_linha)
                if anteriores:
                    _celula_formula(ws, linha, 3, f"={ref_total}-C{sinal_linha}{desc_retencao}-({anteriores})")
                else:
                    _celula_formula(ws, linha, 3, f"={ref_total}-C{sinal_linha}{desc_retencao}")
            elif sinal_linha and qtd_parcelas > 0:
                _celula_formula(ws, linha, 3, f"=ROUND(({ref_total}-C{sinal_linha}{desc_retencao})/{qtd_parcelas},2)")
            else:
                _celula_editavel(ws, linha, 3, p.get("valor") or 0)
        else:
            _celula_editavel(ws, linha, 3, p.get("valor") or 0)

        ws.cell(row=linha, column=3).number_format = _FMT_NUM
        valor_linhas.append(linha)
        linha += 1

    celula(ws, linha, 1, "TOTAL", negrito=True, cor_fundo=COR_TOTAL, alinhamento=ESQUERDA)
    celula(ws, linha, 2, "", cor_fundo=COR_TOTAL)
    if valor_linhas:
        refs = "+".join(f"C{vl}" for vl in valor_linhas)
        _celula_formula(ws, linha, 3, f"={refs}")
        ws.cell(row=linha, column=3).font = ws.cell(row=linha, column=3).font.copy(bold=True)
        from openpyxl.styles import PatternFill as _PF7
        ws.cell(row=linha, column=3).fill = _PF7("solid", fgColor=COR_TOTAL)
    else:
        celula(ws, linha, 3, 0, negrito=True, cor_fundo=COR_TOTAL)
    ws.freeze_panes = "A1"
    autosize(ws, ncols)
