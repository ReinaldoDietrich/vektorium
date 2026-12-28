# -*- coding: utf-8 -*-
"""Exportação do banco de Condensadores Remotos em Excel, no formato visual R00
(Condensadores + Nomenclatura + BC) — idêntico ao template de importação.
SE-290: reformulação completa do formato antigo multi-bloco."""
import io
import openpyxl
from .. import models as m
from .. import campo_catalogo as cc
from ..importacao.condensador_import import (
    ABA_CONDENSADORES, ABA_NOMENCLATURA,
    COLUNAS_DADOS, FATORES_LAYOUT, ROW_DADOS_INICIO,
    _preencher_bc, _cabecalho_condensador, _colunas_dados_condensador,
    _preencher_nomenclatura_cabecalhos,
)

def _preencher_cabecalho(ws, lin):
    ws.cell(row=1, column=2, value=lin.fabricante.nome if lin.fabricante else "")
    ws.cell(row=1, column=5, value=lin.nome)
    ws.cell(row=1, column=8, value=lin.versao_catalogo or "")
    ws.cell(row=2, column=2, value=lin.tipo_estrutura or "")
    ws.cell(row=2, column=5, value=lin.dt_catalogo_c)
    ws.cell(row=2, column=13, value=lin.descricao_comercial or "")


def _preencher_fatores(ws, lin):
    fatores_por_tipo = {}
    for f in lin.fatores:
        fatores_por_tipo.setdefault(f.tipo, []).append(f)
    for _rotulo, tipo, col_ini, _chaves in FATORES_LAYOUT:
        itens = sorted(fatores_por_tipo.get(tipo, []), key=lambda x: x.id)
        for i, f in enumerate(itens):
            ws.cell(row=6 + i, column=col_ini, value=f.chave)
            ws.cell(row=6 + i, column=col_ini + 1, value=f.fator)


def _preencher_modelos(ws, modelos):
    for ri, md in enumerate(modelos, start=ROW_DADOS_INICIO):
        for ci, (_rotulo, attr) in enumerate(COLUNAS_DADOS, 1):
            ws.cell(ri, ci, getattr(md, attr))


def _preencher_nomenclatura(ws, db, lin):
    campos_orm = cc.listar_campos(db, "CondensadorRemoto", lin.id)
    if not campos_orm:
        return
    modo_map_inv = {"automatico": "Automático", "fixo": "Fixo", "manual": "Manual",
                    "ignorar": "Ignorar Campo", "modelo_pesquisa": "Modelo Pesquisa"}
    fonte_map_inv = {"gas_refrigerante": "Gás Refrigerante",
                     "tensao_comando": "Tensão Comando",
                     "tensao_equipamento": "Tensão Equipamento",
                     "fpi": "FPI / Aletas por Polegada (catálogo)",
                     "tipo_motor": "Tipo Motor (catálogo)",
                     "num_fileiras": "Nº Fileiras (catálogo)",
                     "qtd_ventiladores": "Nº de Ventiladores (catálogo)",
                     "polos_ou_rpm": "Nº de Pólos / RPM (catálogo)"}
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


def exportar_condensadores(db, fabricante=None, linha_nome=None, fpi=None,
                           tipo_estrutura=None, tipo_motor=None) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    linhas = db.query(m.LinhaCondensadorRemoto).all()
    if fabricante:
        linhas = [l for l in linhas if l.fabricante and l.fabricante.nome == fabricante]
    if linha_nome:
        linhas = [l for l in linhas if l.nome == linha_nome]
    if tipo_estrutura:
        linhas = [l for l in linhas if l.tipo_estrutura == tipo_estrutura]
    if fpi is not None:
        linhas = [l for l in linhas if any(md.fpi == fpi for md in l.modelos)]
    if tipo_motor:
        linhas = [l for l in linhas if any(md.tipo_motor == tipo_motor for md in l.modelos)]
    linhas = [l for l in linhas if l.modelos]

    ws_bc = _preencher_bc(wb)
    multi = len(linhas) > 1

    for idx, lin in enumerate(linhas):
        sufixo = f" - {lin.nome}" if multi else ""
        ws = wb.create_sheet(f"{ABA_CONDENSADORES}{sufixo}", idx * 2)
        _cabecalho_condensador(ws)
        _colunas_dados_condensador(ws)
        _preencher_cabecalho(ws, lin)
        _preencher_fatores(ws, lin)
        _preencher_modelos(ws, lin.modelos)

        ws_nom = wb.create_sheet(f"{ABA_NOMENCLATURA}{sufixo}", idx * 2 + 1)
        _preencher_nomenclatura_cabecalhos(ws_nom)
        _preencher_nomenclatura(ws_nom, db, lin)

    ws_bc.sheet_state = "hidden"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
