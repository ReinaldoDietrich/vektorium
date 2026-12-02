# -*- coding: utf-8 -*-
"""Composição de Preço — exportação Excel COMPLETA (Tela 10). Inclui todas as seções visíveis:
Composição por bloco, Resumo por Bloco, Tabela de Orçamento, Comissionamento, DRE e Condições
de Pagamento. Duas modalidades: valores fixos (todos os usuários) e com fórmulas (master)."""
import io
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from ._estilo import (celula, barra, cabecalho_tabela, autosize, fmt_br,
                      CENTRO, ESQUERDA, ESQUERDA_LONGO, COR_MUTED, COR_TOTAL, COR_PRETO,
                      COR_TITULO, COR_CABECALHO)

# ---------- Colunas da aba Composição (mesmo layout de composicao_preco_export.py) ----------
COLUNAS = ["Item", "Descrição", "Fabricante", "Centro de Custo", "Fator de Venda",
           "Quantidade", "Custo Unit. (R$)", "Custo Total (R$)",
           "Margem Contribuição (R$)", "Impostos (R$)", "Comissões (R$)",
           "Valor Unit. Venda S/ Contribuição (R$)",
           "Valor Total Venda S/ Contribuição (R$)",
           "Valor Venda C/ Margem Contribuição e Negociação (R$)"]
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
    celula(ws_p, linha, 2, (empresa.pct_imposto_vendas if empresa else 0) or 0)
    linha_icms = linha
    linha += 1
    celula(ws_p, linha, 1, "ISS (Serviços) %", negrito=True, alinhamento=ESQUERDA)
    celula(ws_p, linha, 2, (empresa.pct_imposto_servicos if empresa else 0) or 0)
    linha_iss = linha
    linha += 1

    celula(ws_p, linha, 1, "Soma Comissão Vendedores %", negrito=True, alinhamento=ESQUERDA)
    celula(ws_p, linha, 2, soma_comissao or 0)
    linha_soma_comissao = linha
    linha += 1

    celula(ws_p, linha, 1, "Margem de Negociação %", negrito=True, alinhamento=ESQUERDA)
    celula(ws_p, linha, 2, margem_negociacao_pct or 0)
    linha_margem_neg = linha
    linha += 2

    barra(ws_p, linha, "FATORES DE VENDA DO PROJETO", 5)
    linha += 1
    cabecalho_tabela(ws_p, linha, ["Código", "Tipo", "Margem %", "Tipo Faturamento", "Descrição"])
    linha += 1
    fator_linhas = {}
    for f in fatores:
        fator_linhas[f.get("codigo") if isinstance(f, dict) else f.codigo] = linha
        cod = f.get("codigo") if isinstance(f, dict) else f.codigo
        tipo = f.get("tipo") if isinstance(f, dict) else f.tipo
        margem = f.get("pct_margem") if isinstance(f, dict) else f.pct_margem
        tfat = f.get("tipo_faturamento") if isinstance(f, dict) else f.tipo_faturamento
        desc = f.get("descricao") if isinstance(f, dict) else f.descricao
        celula(ws_p, linha, 1, cod or "—")
        celula(ws_p, linha, 2, tipo or "—")
        celula(ws_p, linha, 3, margem or 0)
        celula(ws_p, linha, 4, tfat or "Próprio")
        celula(ws_p, linha, 5, desc or "—", alinhamento=ESQUERDA)
        linha += 1

    autosize(ws_p, 5)

    ref_icms = f"'Parâmetros'!$B${linha_icms}"
    ref_iss = f"'Parâmetros'!$B${linha_iss}"
    ref_soma_comissao = f"'Parâmetros'!$B${linha_soma_comissao}"
    ref_margem_neg = f"'Parâmetros'!$B${linha_margem_neg}"

    # --- Aba Composição com Fórmulas ---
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
            r = linha
            repasse = item.get("repasse", False)
            fat_direto = item.get("faturamento_direto", False)
            eh_comissao_bloco = (bloco == "Comissões por Indicação de Negócio")

            celula(ws, r, 1, i)
            celula(ws, r, 2, item.get("descricao") or "—", alinhamento=ESQUERDA)
            celula(ws, r, 3, item.get("fabricante") or "—")
            celula(ws, r, 4, item.get("centro_custo_codigo") or "—")
            celula(ws, r, 5, item.get("fator_codigo") or "—")
            celula(ws, r, 6, item.get("quantidade") or 0)
            celula(ws, r, 7, item.get("custo_unitario") or 0)

            col_qtd = get_column_letter(6)
            col_cu = get_column_letter(7)
            col_ct = get_column_letter(8)
            col_margem = get_column_letter(9)
            col_impostos = get_column_letter(10)
            col_comissao = get_column_letter(11)
            col_venda = get_column_letter(12)
            col_neg = get_column_letter(13)

            if repasse or fat_direto or eh_comissao_bloco:
                celula(ws, r, 8, fmt_br(item.get("custo_total"), 2))
                celula(ws, r, 9, fmt_br(item.get("margem_contribuicao"), 2))
                celula(ws, r, 10, fmt_br(item.get("impostos"), 2))
                celula(ws, r, 11, fmt_br(item.get("comissoes"), 2))
                celula(ws, r, 12, fmt_br(item.get("valor_total_venda"), 2))
                celula(ws, r, 13, fmt_br(item.get("valor_venda_negociacao"), 2))
            else:
                fator_codigo = item.get("fator_codigo")
                f_linha = fator_linhas.get(fator_codigo)
                if f_linha:
                    ref_margem_pct = f"'Parâmetros'!$C${f_linha}"
                    ref_tipo = f"'Parâmetros'!$B${f_linha}"
                    ref_imp = f'IF(OR({ref_tipo}="VENDAS",{ref_tipo}="PEÇAS",{ref_tipo}="REVENDA"),{ref_icms},IF({ref_tipo}="SERVIÇOS",{ref_iss},0))'
                else:
                    ref_margem_pct = "0"
                    ref_imp = "0"

                # H = Custo Total = Qtd * Custo Unit
                ws.cell(row=r, column=8).value = f"={col_qtd}{r}*{col_cu}{r}"
                # I = Margem = Custo Total * margem_pct
                ws.cell(row=r, column=9).value = f"={col_ct}{r}*{ref_margem_pct}"
                # L = Vlr Venda = (Custo Total + Margem) / (1 - impostos - comissao)
                ws.cell(row=r, column=12).value = f"=({col_ct}{r}+{col_margem}{r})/(1-({ref_imp})-{ref_soma_comissao})"
                # J = Impostos = Vlr Venda * impostos_pct
                ws.cell(row=r, column=10).value = f"={col_venda}{r}*({ref_imp})"
                # K = Comissão = Vlr Venda * soma_comissao
                ws.cell(row=r, column=11).value = f"={col_venda}{r}*{ref_soma_comissao}"
                # M = C/ Negociação = Vlr Venda * (1 + margem_neg)
                ws.cell(row=r, column=13).value = f"={col_venda}{r}*(1+{ref_margem_neg})"

                for col in (8, 9, 10, 11, 12, 13):
                    c = ws.cell(row=r, column=col)
                    from openpyxl.styles import Font, Alignment, Border, Side
                    _THIN = Side(style="thin", color="D1D5DB")
                    c.border = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
                    c.alignment = CENTRO
                    c.number_format = '#.##0,00'

            celula(ws, r, 14, item.get("observacao") or "", alinhamento=ESQUERDA)
            linha += 1
        linha += 1

    ws.freeze_panes = "A1"
    autosize(ws, _NCOLS)

    # --- Demais abas: valores fixos (mesmo layout da versão sem fórmulas) ---
    _aba_resumo(wb, projeto, resumo)
    _aba_orcamento(wb, projeto, orcamento)
    _aba_comissionamento(wb, projeto, com)
    _aba_dre(wb, projeto, dre)
    _aba_condicoes_pagamento(wb, projeto, agenda)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
