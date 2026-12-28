# -*- coding: utf-8 -*-
"""Importação de catálogo de Condensadores Remotos via planilha Excel — formato padrão de 3 abas
(Condensadores, Nomenclatura, BC) idêntico à planilha de referência R00 do usuário.
SE-290: reformulação completa do formato antigo de 3 abas genéricas (Modelos/Fatores/Campos)."""
import io
from datetime import datetime
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import func
from sqlalchemy.orm import Session
from .. import models as m
from .. import campo_catalogo as cc
from .. import id_comercial

ABA_CONDENSADORES = "Condensadores"
ABA_NOMENCLATURA = "Nomenclatura"
ABA_BC = "BC"

MAPA_MODELO = {
    "FPI": "fpi", "Qtd_Ventiladores": "qtd_ventiladores",
    "Diametro_Ventilador_mm": "diametro_ventilador_mm",
    "Vazao_Ar_m3h": "vazao_ar_m3h",
    "Polos_ou_RPM": "polos_ou_rpm", "Tipo_Motor": "tipo_motor", "Num_Fileiras": "num_fileiras",
    "Capacidade_kcal_h": "capacidade_kcal_h", "Potencia_kW": "potencia_kw",
    "Corrente_220V_1F": "corrente_220v_1f", "Corrente_220V_3F": "corrente_220v_3f",
    "Corrente_380V": "corrente_380v",
    "Ruido_dB": "ruido_db", "Carga_Refrigerante_kg": "carga_refrigerante_kg",
    "Coletor_Entrada_pol": "coletor_entrada_pol", "Coletor_Saida_pol": "coletor_saida_pol",
    "Peso_Liquido_kg": "peso_liquido_kg", "Peso_Bruto_kg": "peso_bruto_kg",
    "Comprimento_mm": "comprimento_mm", "Largura_mm": "largura_mm", "Altura_mm": "altura_mm",
    "Num_Fixacoes": "num_fixacoes",
}

COLUNAS_DADOS = [
    ("MODELO", "modelo"), ("Qtd. Vent.", "qtd_ventiladores"),
    ("Diâm. Vent. (mm)", "diametro_ventilador_mm"), ("FPI", "fpi"),
    ("Vazão Ar (m³/h)", "vazao_ar_m3h"), ("Polos/RPM", "polos_ou_rpm"),
    ("Motor", "tipo_motor"), ("Nº Fileiras", "num_fileiras"),
    ("Capacidade (kcal/h)", "capacidade_kcal_h"), ("Potência (kW)", "potencia_kw"),
    ("Corrente 220V/1F (A)", "corrente_220v_1f"), ("Corrente 220V/3F (A)", "corrente_220v_3f"),
    ("Corrente 380V/3F (A)", "corrente_380v"), ("Ruído 10m (dBa)", "ruido_db"),
    ("Carga Refrig. (kg)", "carga_refrigerante_kg"),
    ("Coletor Entrada (pol.)", "coletor_entrada_pol"), ("Coletor Saída (pol.)", "coletor_saida_pol"),
    ("Peso Líq. (kg)", "peso_liquido_kg"), ("Peso Bruto (kg)", "peso_bruto_kg"),
    ("Comprimento (mm)", "comprimento_mm"), ("Largura (mm)", "largura_mm"),
    ("Altura (mm)", "altura_mm"), ("Nº Fixações", "num_fixacoes"),
]

TIPOS_FATOR = ["gas", "aleta", "altitude", "temp_entrada_ar"]
FATORES_LAYOUT = [
    ("Gás Refrigerante", "gas", 1,
     ["R-134a", "R-22", "R-404A", "R-407A", "R-407C", "R-407F",
      "R-410A", "R-448A", "R-449A", "R-452A", "R-454C", "R-507A"]),
    ("Material de Aletas", "aleta", 4,
     ["Padrão", "Protegida"]),
    ("Altitude (Até)", "altitude", 7,
     ["50", "600", "800", "1000", "1200", "1500", "1800", "2000"]),
    ("Temp. Entrada Ar (Até)", "temp_entrada_ar", 10,
     ["15", "20", "25", "30", "35", "40", "45", "50"]),
]

BC_TIPO_FLUXO = ["Plano (Fluxo Vertical)", "Plano Onboard", "V (Fluxo Horizontal)"]
BC_NOME_CARD = ["Modelo Pesquisa", "Acabamento", "Acessórios", "Circuitos", "Coletor",
                "Dados/ Versão", "Diâmetro Ventiladores", "Embalagem",
                "Espaçamento Aletas", "Marca", "Nº Pólos / RPM",
                "Qtd. Ventiladores", "Tensão Elétrica", "Tipo Motor"]
BC_MODO = ["Automático", "Fixo", "Manual", "Ignorar Campo", "Modelo Pesquisa"]
BC_MODO_AUTO = ["Gás Refrigerante", "Tensão Comando", "Tensão Equipamento",
                "FPI / Aletas por Polegada (catálogo)", "Tipo Motor (catálogo)",
                "Nº Fileiras (catálogo)", "Nº de Ventiladores (catálogo)",
                "Nº de Pólos / RPM (catálogo)", "-"]

CAMPOS_COMPARAVEIS = list(MAPA_MODELO.values())

ROW_CABECALHO_DADOS = 19
ROW_DADOS_INICIO = 20

_HDR_FILL = PatternFill("solid", fgColor="1F2937")
_HDR_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_HDR_FONT_11 = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_HDR_ALIGN_C = Alignment(horizontal="center", vertical="center", wrap_text=True)
_HDR_ALIGN_L = Alignment(horizontal="left", vertical="center")
_THIN_BORDER = Border(left=Side("thin", color="4B5563"), right=Side("thin", color="4B5563"),
                      top=Side("thin", color="4B5563"), bottom=Side("thin", color="4B5563"))


def _cel_hdr(ws, row, col, valor, font=None, align=None):
    c = ws.cell(row=row, column=col, value=valor)
    c.fill = _HDR_FILL
    c.font = font or _HDR_FONT
    c.alignment = align or _HDR_ALIGN_C
    c.border = _THIN_BORDER
    return c


def _preencher_bc(wb):
    ws = wb.create_sheet(ABA_BC)
    cabecalhos = ["Tipo Fluxo", "Nome Card", "Modo", "Modo Automático Card"]
    listas = [BC_TIPO_FLUXO, BC_NOME_CARD, BC_MODO, BC_MODO_AUTO]
    for ci, titulo in enumerate(cabecalhos, 1):
        _cel_hdr(ws, 1, ci, titulo)
        ws.column_dimensions[get_column_letter(ci)].width = 28
    for ci, lista in enumerate(listas, 1):
        for ri, val in enumerate(lista, 2):
            ws.cell(row=ri, column=ci, value=val)
    return ws


def _cabecalho_condensador(ws):
    _cel_hdr(ws, 1, 1, "Fabricante:", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=1, start_column=2, end_row=1, end_column=3)
    _cel_hdr(ws, 1, 4, "Linha:", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=1, start_column=5, end_row=1, end_column=6)
    _cel_hdr(ws, 1, 7, "Versão Catálogo:", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=1, start_column=8, end_row=1, end_column=12)
    _cel_hdr(ws, 1, 13, "Descrição Comercial:", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=1, start_column=13, end_row=1, end_column=15)
    ws.merge_cells(start_row=2, start_column=13, end_row=17, end_column=23)
    for ri in range(1, 18):
        for ci in range(1, 24):
            ws.cell(row=ri, column=ci).border = _THIN_BORDER

    _cel_hdr(ws, 2, 1, "Tipo Estrutura:", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=2, start_column=2, end_row=2, end_column=3)
    _cel_hdr(ws, 2, 4, "DT de Catálogo (°C):", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=2, start_column=5, end_row=2, end_column=6)

    for rotulo, _tipo, col_ini, chaves in FATORES_LAYOUT:
        ws.merge_cells(start_row=4, start_column=col_ini, end_row=4, end_column=col_ini + 1)
        _cel_hdr(ws, 4, col_ini, rotulo)
        _cel_hdr(ws, 5, col_ini, "Chave")
        _cel_hdr(ws, 5, col_ini + 1, "Fator")
        for i, chave in enumerate(chaves):
            ws.cell(row=6 + i, column=col_ini, value=chave)
            ws.cell(row=6 + i, column=col_ini).border = _THIN_BORDER
            ws.cell(row=6 + i, column=col_ini + 1).border = _THIN_BORDER


def _colunas_dados_condensador(ws):
    ws.row_dimensions[ROW_CABECALHO_DADOS].height = 45
    for ci, (rotulo, _attr) in enumerate(COLUNAS_DADOS, 1):
        _cel_hdr(ws, ROW_CABECALHO_DADOS, ci, rotulo)

    larguras = {
        1: 15.71, 2: 12.71, 3: 15.71, 4: 8.71, 5: 15.71, 6: 12.71,
        7: 12.71, 8: 12.71, 9: 15.71, 10: 12.71, 11: 15.71, 12: 15.71,
        13: 15.71, 14: 12.71, 15: 15.71, 16: 15.71, 17: 15.71,
        18: 12.71, 19: 12.71, 20: 18, 21: 14, 22: 13, 23: 12.71,
    }
    for ci, w in larguras.items():
        ws.column_dimensions[get_column_letter(ci)].width = w


def _preencher_nomenclatura_cabecalhos(ws):
    cabecalhos = ["Nome Card", "Modo", "Fonte Automática",
                  "Seleção (Busca do Sistema)", "Código Nomenclatura", "Substitui \"*\""]
    for ci, titulo in enumerate(cabecalhos, 1):
        _cel_hdr(ws, 1, ci, titulo)
        ws.column_dimensions[get_column_letter(ci)].width = 25


def gerar_template() -> bytes:
    """Gera o .xlsx modelo no formato padrão R00 de 3 abas (Condensadores, Nomenclatura, BC)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    ws_bc = _preencher_bc(wb)

    ws = wb.create_sheet(ABA_CONDENSADORES, 0)
    _cabecalho_condensador(ws)
    _colunas_dados_condensador(ws)

    ws_nom = wb.create_sheet(ABA_NOMENCLATURA, 1)
    _preencher_nomenclatura_cabecalhos(ws_nom)

    ws_bc.sheet_state = "hidden"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _valores_iguais(a, b, tolerancia=0.1):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) < tolerancia
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _modelo_identico(existente: m.ModeloCondensadorRemoto, novo: dict) -> bool:
    for campo in CAMPOS_COMPARAVEIS:
        valor_novo = novo.get(campo)
        if valor_novo is not None and not _valores_iguais(getattr(existente, campo), valor_novo):
            return False
    return True


def ler_grupos(conteudo: bytes) -> tuple:
    """Lê o .xlsx no formato R00 e devolve (grupos, fatores_por_linha, campos_por_linha).
    grupos: {(fabricante, linha, versao, tipo_estrutura): {"dt_catalogo_c":..., "modelos":[...]}}"""
    wb = openpyxl.load_workbook(io.BytesIO(conteudo), data_only=True)

    if ABA_CONDENSADORES not in wb.sheetnames:
        return {}, {}, {}
    ws = wb[ABA_CONDENSADORES]

    fabricante = ws.cell(row=1, column=2).value
    linha_nome = ws.cell(row=1, column=5).value
    versao = ws.cell(row=1, column=8).value
    tipo_estrutura = ws.cell(row=2, column=2).value
    dt_catalogo_c = ws.cell(row=2, column=5).value
    descricao_comercial = ws.cell(row=2, column=13).value

    if not fabricante and not linha_nome:
        return {}, {}, {}

    fabricante = str(fabricante).strip() if fabricante else None
    linha_nome = str(linha_nome).strip() if linha_nome else None
    versao = str(versao).strip() if versao else None
    tipo_estrutura = str(tipo_estrutura).strip() if tipo_estrutura else None

    fatores = []
    for _rotulo, tipo, col_ini, _chaves in FATORES_LAYOUT:
        r = 6
        while True:
            chave = ws.cell(row=r, column=col_ini).value
            fator = ws.cell(row=r, column=col_ini + 1).value
            if chave is None and fator is None:
                break
            if chave is not None and fator is not None:
                fatores.append({"tipo": tipo, "chave": str(chave), "fator": fator})
            r += 1
            if r > 30:
                break

    col_map = {}
    for ci, (rotulo, attr) in enumerate(COLUNAS_DADOS, 1):
        col_map[ci] = attr

    modelos = []
    r = ROW_DADOS_INICIO
    while True:
        modelo_val = ws.cell(row=r, column=1).value
        if modelo_val is None:
            break
        item = {"modelo": str(modelo_val).strip(), "descricao_comercial": descricao_comercial}
        for ci, attr in col_map.items():
            if attr == "modelo":
                continue
            item[attr] = ws.cell(row=r, column=ci).value
        modelos.append(item)
        r += 1
        if r > 5000:
            break

    if not modelos:
        return {}, {}, {}

    chave = (fabricante, linha_nome, versao, tipo_estrutura)
    grupos = {chave: {"dt_catalogo_c": dt_catalogo_c, "modelos": modelos}}
    fatores_por_linha = {(fabricante, linha_nome, tipo_estrutura): fatores} if fatores else {}

    campos_por_linha = {}
    if ABA_NOMENCLATURA in wb.sheetnames:
        ws_nom = wb[ABA_NOMENCLATURA]
        linhas_raw = list(ws_nom.iter_rows(values_only=True))
        if len(linhas_raw) > 1:
            campos_raw = []
            for row_data in linhas_raw[1:]:
                if not row_data or all(v is None for v in row_data):
                    continue
                nome_campo = row_data[0] if len(row_data) > 0 else None
                modo = row_data[1] if len(row_data) > 1 else None
                fonte = row_data[2] if len(row_data) > 2 else None
                valor = row_data[3] if len(row_data) > 3 else None
                codigo = row_data[4] if len(row_data) > 4 else None
                subst = row_data[5] if len(row_data) > 5 else None
                if not nome_campo:
                    continue
                modo_map = {"Automático": "automatico", "Fixo": "fixo", "Manual": "manual",
                            "Ignorar Campo": "ignorar", "Modelo Pesquisa": "modelo_pesquisa"}
                modo_val = modo_map.get(modo, "manual")
                fonte_map = {"Gás Refrigerante": "gas_refrigerante",
                             "Tensão Comando": "tensao_comando",
                             "Tensão Equipamento": "tensao_equipamento",
                             "FPI / Aletas por Polegada (catálogo)": "fpi",
                             "Tipo Motor (catálogo)": "tipo_motor",
                             "Nº Fileiras (catálogo)": "num_fileiras",
                             "Nº de Ventiladores (catálogo)": "qtd_ventiladores",
                             "Nº de Pólos / RPM (catálogo)": "polos_ou_rpm"}
                fonte_val = fonte_map.get(fonte) if modo_val == "automatico" else None
                codigo_fixo = None
                if modo_val == "fixo" and codigo:
                    codigo_fixo = codigo
                campos_raw.append({
                    "Fabricante": fabricante, "Linha": linha_nome,
                    "Tipo_Estrutura": tipo_estrutura,
                    "Nome_Campo": nome_campo, "Modo": modo_val,
                    "Campo_Busca_Sistema": fonte_val,
                    "Substitui_Coringa": 1 if subst == "*" else 0,
                    "Codigo_Fixo": codigo_fixo,
                    "Valor": valor, "Codigo": codigo,
                    "Ordem": 0,
                })
            if campos_raw:
                nomes_vistos = {}
                for cr in campos_raw:
                    n = cr["Nome_Campo"]
                    if n not in nomes_vistos:
                        nomes_vistos[n] = len(nomes_vistos)
                    cr["Ordem"] = nomes_vistos[n]
                campos_por_linha[(fabricante, linha_nome, tipo_estrutura)] = \
                    cc.campos_de_linhas_planilha(campos_raw)

    return grupos, fatores_por_linha, campos_por_linha


def montar_preview(db: Session, conteudo: bytes) -> dict:
    """Lê o Excel e devolve, para cada linha detectada, os modelos prontos para revisão no
    front-end (sem gravar nada), já com o status de versionamento calculado."""
    grupos, fatores_por_linha, campos_por_linha = ler_grupos(conteudo)
    if not grupos:
        return {"erro": f"Aba '{ABA_CONDENSADORES}' não encontrada ou vazia. Use o template para gerar a planilha."}

    resultado = {"linhas": []}
    for (nome_fab, nome_linha, versao, tipo_estrutura), grupo in grupos.items():
        if not nome_fab or not nome_linha:
            resultado["linhas"].append({"linha": nome_linha, "erro": "Fabricante ou Linha em branco — pulado."})
            continue
        versao = versao or datetime.now().strftime("%Y-%m-%d")
        modelos = grupo["modelos"]

        fabricante = db.query(m.Fabricante).filter(func.lower(m.Fabricante.nome) == nome_fab.strip().lower()).first()
        status, observacao, linha_anterior = "nova_linha", None, None
        if fabricante:
            linha_anterior = (db.query(m.LinhaCondensadorRemoto)
                              .filter_by(fabricante_id=fabricante.id, nome=nome_linha, tipo_estrutura=tipo_estrutura)
                              .filter(m.LinhaCondensadorRemoto.versao_catalogo != versao)
                              .order_by(m.LinhaCondensadorRemoto.id.desc()).first())
            mesma_versao = (db.query(m.LinhaCondensadorRemoto)
                            .filter_by(fabricante_id=fabricante.id, nome=nome_linha,
                                       versao_catalogo=versao, tipo_estrutura=tipo_estrutura).first())
            if mesma_versao:
                status = "atualizar_versao_existente"
            elif linha_anterior:
                todos_identicos = all(
                    (existente := next((md for md in linha_anterior.modelos if md.modelo == mp["modelo"]), None))
                    and _modelo_identico(existente, mp) for mp in modelos)
                if todos_identicos:
                    status = "sem_alteracoes"
                    observacao = f"Dados idênticos à versão {linha_anterior.versao_catalogo} — nenhuma alteração."
                else:
                    status = "nova_versao"
                    observacao = f"Substitui a versão anterior: {linha_anterior.versao_catalogo}."

        resultado["linhas"].append({
            "status": status, "observacao": observacao,
            "fabricante": nome_fab, "linha": nome_linha, "versao_catalogo": versao,
            "tipo_estrutura": tipo_estrutura, "dt_catalogo_c": grupo["dt_catalogo_c"],
            "modelos": modelos,
            "fatores": fatores_por_linha.get((nome_fab, nome_linha, tipo_estrutura), []),
            "campos": campos_por_linha.get((nome_fab, nome_linha, tipo_estrutura), []),
            "linha_anterior_id": linha_anterior.id if linha_anterior else None,
        })
    return resultado


def salvar_grupo(db: Session, fabricante: str, linha_nome: str, versao_catalogo: str, tipo_estrutura: str,
                  modelos: list, dt_catalogo_c=None, nome_arquivo: str = None, fatores: list = None,
                  payload_completo: bool = False, campos: list = None,
                  id_pai: str | None = None) -> dict:
    """Cria/atualiza uma linha de condensador (chaveada por fabricante+nome+versão+tipo_estrutura)
    com seus modelos achatados. payload_completo=True (edição manual da grade) aplica todos os
    campos inclusive None; False (importação Excel) nunca sobrescreve com None."""
    if not fabricante or not linha_nome:
        return {"erro": "Fabricante ou Linha em branco."}
    versao_catalogo = versao_catalogo or datetime.now().strftime("%Y-%m-%d")

    fabricante_obj = db.query(m.Fabricante).filter(func.lower(m.Fabricante.nome) == fabricante.strip().lower()).first()
    if not fabricante_obj:
        fabricante_obj = m.Fabricante(nome=fabricante.strip())
        db.add(fabricante_obj)
        db.commit()
        db.refresh(fabricante_obj)

    linha_anterior = (db.query(m.LinhaCondensadorRemoto)
                      .filter_by(fabricante_id=fabricante_obj.id, nome=linha_nome, tipo_estrutura=tipo_estrutura)
                      .filter(m.LinhaCondensadorRemoto.versao_catalogo != versao_catalogo)
                      .order_by(m.LinhaCondensadorRemoto.id.desc()).first())

    linha = (db.query(m.LinhaCondensadorRemoto)
             .filter_by(fabricante_id=fabricante_obj.id, nome=linha_nome,
                        versao_catalogo=versao_catalogo, tipo_estrutura=tipo_estrutura).first())
    if not linha:
        linha = m.LinhaCondensadorRemoto(fabricante_id=fabricante_obj.id, nome=linha_nome,
                                          versao_catalogo=versao_catalogo, tipo_estrutura=tipo_estrutura,
                                          dt_catalogo_c=dt_catalogo_c,
                                          linha_anterior_id=linha_anterior.id if linha_anterior else None)
        db.add(linha)
        db.commit()
        db.refresh(linha)
        if id_pai:
            linha.id_comercial = id_comercial.proximo_sequencial_sob(
                db, m.LinhaCondensadorRemoto, id_pai, nome_item=linha_nome)
        else:
            linha.id_comercial = id_comercial.gerar_proximo_id_catalogo(
                db, m.LinhaCondensadorRemoto, "fabricante_id", fabricante_obj.id, fabricante_obj.nome,
                id_comercial.ancora_condensador(tipo_estrutura), nome_item=linha_nome)
        db.commit()
    if dt_catalogo_c is not None:
        linha.dt_catalogo_c = dt_catalogo_c

    campos_escalares = list(MAPA_MODELO.values()) + ["nomenclatura_compra"]
    modelos_mantidos = set()
    for mp in modelos:
        obj = None
        if mp.get("id"):
            obj = db.get(m.ModeloCondensadorRemoto, mp["id"])
        if not obj:
            obj = db.query(m.ModeloCondensadorRemoto).filter_by(linha_id=linha.id, modelo=mp["modelo"]).first()
        if not obj:
            iniciais = {k: v for k, v in mp.items() if k in campos_escalares and v is not None}
            obj = m.ModeloCondensadorRemoto(linha_id=linha.id, modelo=mp["modelo"], **iniciais)
            db.add(obj)
        else:
            obj.modelo = mp["modelo"]
            if payload_completo:
                for k in campos_escalares:
                    setattr(obj, k, mp.get(k))
            else:
                for k, v in mp.items():
                    if k in campos_escalares and v is not None:
                        setattr(obj, k, v)
        db.commit()
        db.refresh(obj)
        modelos_mantidos.add(obj.id)

    for obj in list(linha.modelos):
        if obj.id not in modelos_mantidos:
            db.delete(obj)
    db.commit()

    descricao = next((mp.get("descricao_comercial") for mp in modelos if mp.get("descricao_comercial")), None)
    if descricao:
        linha.descricao_comercial = descricao
        db.commit()

    if campos:
        cc.salvar_campos(db, "CondensadorRemoto", linha.id, campos)

    if fatores:
        for f in fatores:
            if f.get("fator") is None or not f.get("tipo") or f.get("chave") in (None, ""):
                continue
            existente = db.query(m.FatorCorrecaoCondensador).filter_by(
                linha_id=linha.id, tipo=f["tipo"], chave=str(f["chave"])).first()
            if existente:
                existente.fator = f["fator"]
            else:
                db.add(m.FatorCorrecaoCondensador(linha_id=linha.id, tipo=f["tipo"],
                                                  chave=str(f["chave"]), fator=f["fator"]))
        db.commit()

    db.add(m.ImportacaoCondensador(linha_id=linha.id, nome_arquivo=nome_arquivo,
                                   tipo_arquivo="excel" if nome_arquivo else "edicao_manual",
                                   confirmado_pelo_usuario=True,
                                   observacao=f"{'Importação' if nome_arquivo else 'Edição'} — {len(modelos)} modelo(s)."))
    db.commit()
    return {"linha": linha_nome, "fabricante": fabricante, "tipo_estrutura": tipo_estrutura,
            "acao": "importado", "linha_id": linha.id, "qtd_modelos": len(modelos)}
