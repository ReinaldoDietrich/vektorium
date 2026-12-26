# -*- coding: utf-8 -*-
"""Exportação do banco de dados de catálogos (Forçadores e Unidades Condensadoras) em Excel, no
MESMO formato visual das planilhas-modelo do usuário (cabeçalhos agrupados/mesclados):
  - Forçadores: formato padrão de 4 abas (Forçador, Nomenclatura, Fator Correção, BC).
  - Unidades: 2 abas — "Mecânica" (capacidade Q/P por temp.amb × evaporação) e
    "Elétrica+Físico+Dimensional" (uma linha por modelo, com cabeçalhos agrupados)."""
import io
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from .. import models as m
from .. import campo_catalogo as cc
from ..importacao.excel_import import (
    ABA_FORCADOR, ABA_NOMENCLATURA, ABA_FATOR_CORRECAO, ABA_BC,
    TEMPS_PADRAO, TENSOES_PADRAO, TENSAO_ROTULOS, LINHA_DADOS_INICIO,
    BC_MODO, BC_MODO_AUTO,
    _HDR_FILL, _HDR_FONT, _HDR_FONT_11, _HDR_ALIGN_C, _HDR_ALIGN_L, _THIN_BORDER,
    _cel_hdr, _preencher_bc, _cabecalho_forcador, _colunas_dados_forcador, _validacoes_forcador,
)
from ._estilo import autosize

_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
_BOLD = Font(bold=True)


# ============================ FORÇADORES ============================

def _norm_tensao(t):
    if not t:
        return None
    s = t.upper().replace(" ", "").replace("-", "").replace("/", "").replace("HZ", "")
    if "220" in s and "1F" in s:
        return "220V/1F"
    if "220" in s and "3F" in s:
        return "220V/3F"
    if "380" in s and "3F" in s:
        return "380V/3F"
    return None


def _preencher_cabecalho_forcador(ws, lin, modelos):
    """Preenche o cabeçalho do Forçador (linhas 1-10) com dados do banco."""
    fpi_lin = getattr(lin, "fpi", None) or (modelos[0].fpi if modelos else None)
    pdl_lin = getattr(lin, "pdl_referencia_m", None) or (modelos[0].pdl_referencia_m if modelos else None)
    dt_lin = modelos[0].dt_referencia_c if modelos else None
    ws.cell(row=1, column=2, value=lin.versao_catalogo or "")
    ws.cell(row=2, column=2, value=lin.fabricante.nome if lin.fabricante else "")
    ws.cell(row=3, column=2, value=lin.nome)
    ws.cell(row=4, column=2, value=fpi_lin)
    ws.cell(row=5, column=2, value=pdl_lin)
    ws.cell(row=6, column=2, value=dt_lin)
    ws.cell(row=7, column=2, value=getattr(lin, "tipo_motor_ventilador", None))
    ws.cell(row=8, column=2, value=getattr(lin, "tipo_perfil", None))
    ws.cell(row=9, column=2, value=getattr(lin, "operacao_sugerida", None))
    ws.cell(row=10, column=2, value=getattr(lin, "tipo_degelo_linha", None))
    ws.cell(row=2, column=9, value=lin.descricao_comercial or "")


def _preencher_dados_forcador(ws, modelos):
    """Preenche as linhas de dados (a partir da linha 15) com os modelos do banco."""
    for ri, md in enumerate(modelos, start=LINHA_DADOS_INICIO):
        ws.cell(ri, 1, md.modelo)
        caps = {c.temp_evaporacao_c: c.capacidade_kcal_h for c in md.capacidades}
        for ti, temp in enumerate(TEMPS_PADRAO):
            ws.cell(ri, 2 + ti, caps.get(temp))
        ws.cell(ri, 15, md.num_ventiladores)
        ws.cell(ri, 16, md.diametro_ventilador_mm)
        ws.cell(ri, 17, md.vazao_ar_m3h)
        ws.cell(ri, 18, md.degelo_nucleo_qty)
        ws.cell(ri, 19, md.degelo_bandeja_qty)
        ws.cell(ri, 20, md.pot_resistencia_degelo_w)
        ws.cell(ri, 21, md.motores_total_w)
        elet = {_norm_tensao(e.tensao): e for e in md.eletricas}
        col_e = 22
        for tensao in TENSOES_PADRAO:
            e = elet.get(tensao)
            if e:
                ws.cell(ri, col_e, e.degelo_a)
                ws.cell(ri, col_e + 1, e.motores_a)
            col_e += 2
        dim = md.dimensionais
        ws.cell(ri, 28, dim.num_fixacoes if dim else None)
        ws.cell(ri, 29, dim.comprimento_mm if dim else None)
        ws.cell(ri, 30, dim.largura_mm if dim else None)
        ws.cell(ri, 31, dim.altura_mm if dim else None)
        fis = md.fisicos
        ws.cell(ri, 32, fis.linha_liquido if fis else None)
        ws.cell(ri, 33, fis.linha_succao if fis else None)
        ws.cell(ri, 34, getattr(fis, "linha_gas_quente", None) if fis else None)
        ws.cell(ri, 35, fis.equalizador if fis else None)
        ws.cell(ri, 36, fis.dreno if fis else None)
        ws.cell(ri, 37, fis.peso_liquido_kg if fis else None)
        ws.cell(ri, 38, md.coletores_por_forcador)
        ws.cell(ri, 39, md.carga_gas_kg)
        ws.cell(ri, 40, md.flecha_ar_m)


def _preencher_nomenclatura(ws, db, lin):
    """Preenche a aba Nomenclatura com os Campos do catálogo."""
    campos_orm = cc.listar_campos(db, "Forcador", lin.id)
    if not campos_orm:
        return
    modo_map_inv = {"automatico": "Automático", "fixo": "Fixo", "manual": "Manual",
                    "ignorar": "Ignorar Campo", "modelo_pesquisa": "Modelo Pesquisa"}
    fonte_map_inv = {"tipo_degelo": "Tipo Degelo", "tensao_comando": "Tensão Comando",
                     "tensao_equipamento": "Tensão Equipamento",
                     "gas_refrigerante": "Gás Refrigerante",
                     "qtd_ventiladores": "Qtd. Ventiladores (catálogo)",
                     "diametro_ventilador": "Diâmetro Ventilador (catálogo)",
                     "fpi": "FPI / Aletas por Polegada (catálogo)"}
    ri = 2
    for campo in campos_orm:
        modo_display = modo_map_inv.get(campo.modo, campo.modo or "Manual")
        fonte_display = fonte_map_inv.get(campo.campo_busca_sistema, "") if campo.modo == "automatico" else ""
        opcoes = campo.opcoes or []
        subst_display = "*" if campo.substitui_coringa_modelo else None
        if not opcoes:
            ws.cell(ri, 1, campo.nome_campo)
            ws.cell(ri, 2, modo_display)
            ws.cell(ri, 3, fonte_display)
            if campo.modo == "fixo" and campo.codigo_fixo:
                ws.cell(ri, 5, campo.codigo_fixo)
            ws.cell(ri, 6, subst_display)
            ri += 1
        else:
            for opcao in opcoes:
                ws.cell(ri, 1, campo.nome_campo)
                ws.cell(ri, 2, modo_display)
                ws.cell(ri, 3, fonte_display)
                ws.cell(ri, 4, opcao.valor)
                ws.cell(ri, 5, opcao.codigo)
                ws.cell(ri, 6, subst_display)
                ri += 1


def _preencher_fator_correcao(ws, db, lin):
    """Preenche a aba Fator Correção com os fatores do banco."""
    fatores = db.query(m.FatorCorrecaoGasForcador).filter_by(linha_id=lin.id).all()
    for ri, f in enumerate(fatores, start=2):
        ws.cell(ri, 1, f.gas)
        ws.cell(ri, 2, f.fator)


def exportar_forcadores(db, fabricante=None, linha_nome=None, fpi=None, pdl=None) -> bytes:
    """Exporta forçadores no formato padrão de 4 abas (Forçador, Nomenclatura, Fator Correção, BC).
    Se múltiplas linhas forem encontradas, cria um conjunto de abas por linha."""
    linhas = db.query(m.LinhaForcador).all()
    if fabricante:
        linhas = [l for l in linhas if l.fabricante and l.fabricante.nome == fabricante]
    if linha_nome:
        linhas = [l for l in linhas if l.nome == linha_nome]
    if fpi is not None:
        linhas = [l for l in linhas if (getattr(l, 'fpi', None) or (l.modelos[0].fpi if l.modelos else None)) == fpi]
    if pdl is not None:
        linhas = [l for l in linhas if (getattr(l, 'pdl_referencia_m', None) or (l.modelos[0].pdl_referencia_m if l.modelos else None)) == pdl]
    linhas = [l for l in linhas if l.modelos]

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    _preencher_bc(wb)
    multi = len(linhas) > 1

    for idx, lin in enumerate(linhas):
        sufixo = f" - {lin.nome}" if multi else ""
        ws = wb.create_sheet(f"{ABA_FORCADOR}{sufixo}", idx * 3)
        _cabecalho_forcador(ws)
        _colunas_dados_forcador(ws)
        _validacoes_forcador(ws)
        _preencher_cabecalho_forcador(ws, lin, lin.modelos)
        _preencher_dados_forcador(ws, lin.modelos)
        ws_nom = wb.create_sheet(f"{ABA_NOMENCLATURA}{sufixo}", idx * 3 + 1)
        for ci, titulo in enumerate(["Nome Card", "Modo", "Fonte Automática",
                                      "Seleção (Busca do Sistema)", "Código Nomenclatura"], 1):
            _cel_hdr(ws_nom, 1, ci, titulo)
            ws_nom.column_dimensions[get_column_letter(ci)].width = 25
        _preencher_nomenclatura(ws_nom, db, lin)
        ws_fat = wb.create_sheet(f"{ABA_FATOR_CORRECAO}{sufixo}", idx * 3 + 2)
        _cel_hdr(ws_fat, 1, 1, "Gás Refrigerante")
        _cel_hdr(ws_fat, 1, 2, "Fator Correção Catálogo")
        ws_fat.column_dimensions["A"].width = 20
        ws_fat.column_dimensions["B"].width = 22
        _preencher_fator_correcao(ws_fat, db, lin)

    if not linhas:
        ws = wb.create_sheet(ABA_FORCADOR)
        _cabecalho_forcador(ws)
        _colunas_dados_forcador(ws)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ============================ UNIDADES CONDENSADORAS ============================

def exportar_unidades(db) -> bytes:
    """Um bloco por grupo (Fabricante/Versão/Sistema/Gás/Tipo Compressor/Fab. Compressor) em cada
    aba, no mesmo espírito do bloco-por-linha dos Forçadores — reproduz o padrão do catálogo de
    origem, que agrupa modelos sob um cabeçalho tipo 'Dorin Semi-Hermético - Média e Baixa'."""
    wb = openpyxl.Workbook()
    unidades = db.query(m.UnidadeCondensadora).all()

    def chave_grupo(u):
        return (u.catalogo.fabricante_uc, u.catalogo.versao_catalogo, u.sistema, u.gas, u.tipo_compressor, u.fabricante_compressor)

    grupos = {}
    for u in unidades:
        grupos.setdefault(chave_grupo(u), []).append(u)
    ordem_grupos = sorted(grupos.keys(), key=lambda k: tuple(v or "" for v in k))

    # ---- ABA 1: Mecânica (capacidade Q/P por temp.amb × evaporação) ----
    ws = wb.active
    ws.title = "Mecânica"
    evaps_geral = sorted({c.temp_evaporacao_c for u in unidades for c in u.capacidades
                          if c.temp_evaporacao_c is not None}, reverse=True)
    cab_mec = ["Modelo", "HP", "Temp. Amb.", "Unid."]

    linha_atual = 1
    for chave in ordem_grupos:
        fab, versao, sistema, gas, tipo_comp, fab_comp = chave
        lista = grupos[chave]
        evaps = [e for e in evaps_geral if any(c.temp_evaporacao_c == e for u in lista for c in u.capacidades)] or evaps_geral

        r0 = linha_atual
        ws.cell(r0, 1, "Gás"); ws.cell(r0, 2, gas or "")
        ws.cell(r0, 5, "Fabricante"); ws.cell(r0, 6, fab or "")
        ws.cell(r0, 9, "Tipo Compressor"); ws.cell(r0, 10, tipo_comp or "")
        ws.cell(r0 + 1, 1, "Aplicação"); ws.cell(r0 + 1, 2, sistema or "")
        ws.cell(r0 + 1, 5, "Fab. Compressor"); ws.cell(r0 + 1, 6, fab_comp or "")
        ws.cell(r0 + 1, 9, "Versão Catálogo"); ws.cell(r0 + 1, 10, versao or "")
        for rr in (r0, r0 + 1):
            for cc in (1, 5, 9):
                ws.cell(rr, cc).font = _BOLD

        hr = r0 + 3
        for c, txt in enumerate(cab_mec, start=1):
            ws.cell(hr, c, txt); _style_header(ws.cell(hr, c))
        for k, e in enumerate(evaps):
            ws.cell(hr, len(cab_mec) + 1 + k, e); _style_header(ws.cell(hr, len(cab_mec) + 1 + k))

        r = hr + 1
        for u in lista:
            ambientes = sorted({c.temp_ambiente_c for c in u.capacidades if c.temp_ambiente_c is not None})
            r_ini = r
            for amb in ambientes:
                for unid, campo in [("Q", "capacidade_kcal_h"), ("P", "potencia_kw")]:
                    ws.cell(r, 3, amb)
                    ws.cell(r, 4, unid)
                    caps = {c.temp_evaporacao_c: c for c in u.capacidades if c.temp_ambiente_c == amb}
                    for k, e in enumerate(evaps):
                        cap = caps.get(e)
                        ws.cell(r, len(cab_mec) + 1 + k, getattr(cap, campo) if cap else None)
                    r += 1
            if r > r_ini:
                for col, val in [(1, u.modelo), (2, u.hp)]:
                    ws.merge_cells(start_row=r_ini, start_column=col, end_row=r - 1, end_column=col)
                    ws.cell(r_ini, col, val)
                    ws.cell(r_ini, col).alignment = _CENTER
            else:
                ws.cell(r, 1, u.modelo); ws.cell(r, 2, u.hp)
                r += 1
        linha_atual = r + 1  # linha em branco de separação antes do próximo bloco

    # ---- ABA 2: Elétrica + Físico + Dimensional — uma linha por (Modelo × Tensão × Modelo de
    # Compressor), igual ao catálogo real (mesmo Modelo+Tensão pode ter mais de uma opção de
    # compressor). Físico/Dimensional é escalar da unidade — repete em cada linha de tensão,
    # reproduzindo o layout do catálogo de origem. Unidade sem nenhuma linha de Elétrica cadastrada
    # ainda aparece (uma linha, campos de elétrica em branco), pra não sumir do relatório. ----
    ws2 = wb.create_sheet("Elétrica+Físico+Dim")
    grupos_cab = [("Modelo", 1, 2), ("Compressor", 3, 10), ("Ventiladores", 11, 15),
                  ("Dados Físicos", 16, 21), ("Dimensões", 22, 24), ("Peso", 25, 26)]
    for nome, c0, c1 in grupos_cab:
        if c1 > c0:
            ws2.merge_cells(start_row=1, start_column=c0, end_row=1, end_column=c1)
        ws2.cell(1, c0, nome); _style_header(ws2.cell(1, c0))
    sub = ["Modelo", "Gás", "Nº Compressores", "Modelo Compressor", "Tensão (V)", "Fases", "Frequência (Hz)", "MCC (A)",
           "RLA (A)", "LRA (A)", "Tensão (V)", "Fases", "Frequência (Hz)", "Corr. (A)", "QTD",
           "Líquido", "Sucção", "Tanque de Líquido (L)", "Nível de Ruído 5m (dB)",
           "Diâmetro (mm)", "Quantidade", "Comp.", "Largura", "Altura", "Líquido (kg)", "Bruto (kg)"]
    for c, txt in enumerate(sub, start=1):
        ws2.cell(3, c, txt); _style_header(ws2.cell(3, c))
    r = 4
    for chave in ordem_grupos:
        for u in grupos[chave]:
            fisico = [u.conexao_liquido, u.conexao_succao, u.tanque_liquido_l, u.nivel_ruido_db,
                      u.ventilador_diametro_mm, u.vent_qtd, u.comprimento_mm, u.largura_mm,
                      u.altura_mm, u.peso_liquido_kg, u.peso_bruto_kg]
            linhas_eletricas = u.eletricas or [None]
            for e in linhas_eletricas:
                vals = [u.modelo, u.gas, u.numero_compressores,
                        e.modelo_compressor if e else None, e.tensao if e else None,
                        e.fases if e else None, e.frequencia if e else None,
                        e.mcc_a if e else None, e.rla_a if e else None, e.lra_a if e else None,
                        e.vent_tensao if e else None, e.vent_fases if e else None,
                        e.vent_frequencia if e else None, e.vent_corrente_a if e else None,
                        u.vent_qtd, *fisico]
                for c, v in enumerate(vals, start=1):
                    ws2.cell(r, c, v)
                r += 1

    autosize(ws, ws.max_column, minimo=8, maximo=30)
    autosize(ws2, ws2.max_column, minimo=8, maximo=30)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
