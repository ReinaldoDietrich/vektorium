"""Importação de catálogo de forçadores via planilha Excel — formato padrão de 4 abas
(Forçador, Nomenclatura, Fator Correção, BC) idêntico à planilha de referência do usuário.
SE-276: reformulação completa do formato antigo de 7 abas normalizadas."""
import io
from datetime import datetime
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName
from sqlalchemy import func
from sqlalchemy.orm import Session
from .. import models as m
from .matriz import modelos_para_matriz
from .. import campo_catalogo as cc
from .. import id_comercial

ABA_FORCADOR = "Forçador"
ABA_NOMENCLATURA = "Nomenclatura"
ABA_FATOR_CORRECAO = "Fator Correção"
ABA_BC = "BC"

TEMPS_PADRAO = [15, 10, 5, 0, -5, -10, -15, -20, -25, -30, -35, -40, -45]
TENSOES_PADRAO = ["220V/1F", "220V/3F", "380V/3F"]
TENSAO_ROTULOS = {"220V/1F": "Tensão: 220V - 1F", "220V/3F": "Tensão: 220V - 3F",
                  "380V/3F": "Tensão: 380V - 3F"}

LINHA_DADOS_INICIO = 15

BC_PERFIL = ["Baixo", "Médio", "Alto", "Túnel", "Duplo Fluxo"]
BC_OPERACAO = ["Sistema Alta", "Sistema Média", "Sistema Baixa", "Sistema Cong. Rápido",
               "Sistema Alta + Sistema Média", "Sistema Média + Sistema Baixa",
               "Sistema Baixa + Sistema Cong. Rápido", "Todos (Exceção Túnel)"]
BC_TIPO_DEGELO = ["Ar Forçado", "Elétrico", "Gás Quente Total", "Gás Quente Parcial",
                  "Ar Forçado + Elétrico", "Ar Forçado + Elétrico + Gás Quente Total",
                  "Ar Forçado + Elétrico + Gás Quente Parcial",
                  "Elétrico + Gás Quente Total + Gás Quente Parcial", "Todos"]
BC_NOME_CARD = ["Modelo Pesquisa", "Acabamento", "Acessórios", "Conexões", "Degelo",
                "Embalagem", "Espaçamento aletas", "Glicó", "Orifício", "Qtd. Ventiladores",
                "Tensão Elétrica", "Tipo Motor", "Tubos", "Versão", "Circuitos",
                "Válvula de Expansão"]
BC_MODO = ["Automático", "Fixo", "Manual", "Ignorar Campo", "Modelo Pesquisa"]
BC_MODO_AUTO = ["Tipo Degelo", "Tensão Comando", "Tensão Equipamento", "Gás Refrigerante",
                "Qtd. Ventiladores (catálogo)", "Diâmetro Ventilador (catálogo)",
                "FPI / Aletas por Polegada (catálogo)", "-"]
BC_TIPO_MOTOR = ["AC", "EC"]

GASES_PADRAO = ["R-134a", "R-22", "R-404A", "R-407A", "R-407C", "R-410A",
                "R-417A", "R-448A", "R-449A", "R-452A", "R-454C", "R-507A"]

_HDR_FILL = PatternFill("solid", fgColor="1F2937")
_HDR_FONT = Font(name="Arial Narrow", size=10, bold=True, color="FFFFFF")
_HDR_FONT_11 = Font(name="Arial Narrow", size=11, bold=True, color="FFFFFF")
_HDR_ALIGN_C = Alignment(horizontal="center", vertical="center", wrap_text=True)
_HDR_ALIGN_L = Alignment(horizontal="left", vertical="center")
_THIN_BORDER = Border(left=Side("thin", color="4B5563"), right=Side("thin", color="4B5563"),
                      top=Side("thin", color="4B5563"), bottom=Side("thin", color="4B5563"))

CAMPOS_COMPARAVEIS_MODELO = ["fpi", "num_ventiladores", "diametro_ventilador_mm", "tipo_degelo",
                              "carga_gas_kg", "pot_resistencia_degelo_w", "degelo_nucleo_qty",
                              "degelo_bandeja_qty", "motores_total_w", "vazao_ar_m3h",
                              "dt_referencia_c", "pdl_referencia_m", "flecha_ar_m", "coletores_por_forcador"]


def _cel_hdr(ws, row, col, valor, font=None, align=None):
    c = ws.cell(row=row, column=col, value=valor)
    c.fill = _HDR_FILL
    c.font = font or _HDR_FONT
    c.alignment = align or _HDR_ALIGN_C
    c.border = _THIN_BORDER
    return c


def _preencher_bc(wb):
    ws = wb.create_sheet(ABA_BC)
    cabecalhos = ["Perfil", "Operação Sugerida", "Tipo Degelo", "Nome Card", "Modo",
                  "Modo Automático Card", "Tipo de Motor"]
    listas = [BC_PERFIL, BC_OPERACAO, BC_TIPO_DEGELO, BC_NOME_CARD, BC_MODO, BC_MODO_AUTO, BC_TIPO_MOTOR]
    for ci, titulo in enumerate(cabecalhos, 1):
        _cel_hdr(ws, 1, ci, titulo)
        ws.column_dimensions[get_column_letter(ci)].width = 28
    for ci, lista in enumerate(listas, 1):
        for ri, val in enumerate(lista, 2):
            ws.cell(row=ri, column=ci, value=val)
    dn_auto = DefinedName("Automático",
                          attr_text="'{}'!$F$2:$F${}".format(ABA_BC, 1 + len(BC_MODO_AUTO) - 1))
    dn_outro = DefinedName("Outro",
                           attr_text="'{}'!$F${}".format(ABA_BC, 1 + len(BC_MODO_AUTO)))
    wb.defined_names.add(dn_auto)
    wb.defined_names.add(dn_outro)
    return ws


def _cabecalho_forcador(ws):
    rotulos = ["Versão Catálogo:", "Fabricante:", "Linha:", "Espaçamento Aletas:",
               "Pé Direito Sugerido:", "Delta de Catálogo:", "Tipo de Motor:",
               "Tipo de Perfil:", "Operação Sugerida:", "Tipo Degelo:"]
    for ri, rotulo in enumerate(rotulos, 1):
        _cel_hdr(ws, ri, 1, rotulo, font=_HDR_FONT_11, align=_HDR_ALIGN_L)
        ws.merge_cells(start_row=ri, start_column=2, end_row=ri, end_column=6)
        for ci in range(2, 7):
            c = ws.cell(row=ri, column=ci)
            c.border = _THIN_BORDER
    _cel_hdr(ws, 1, 9, "Descrição Comercial:", font=_HDR_FONT_11, align=_HDR_ALIGN_L)
    ws.merge_cells(start_row=1, start_column=9, end_row=1, end_column=11)
    ws.merge_cells(start_row=2, start_column=9, end_row=10, end_column=26)
    for ri in range(2, 11):
        for ci in range(9, 29):
            c = ws.cell(row=ri, column=ci)
            c.border = _THIN_BORDER


def _colunas_dados_forcador(ws):
    r12, r13, r14 = 12, 13, 14
    ws.merge_cells(start_row=r12, start_column=1, end_row=r14, end_column=1)
    _cel_hdr(ws, r12, 1, "MODELO PESQUISA", font=_HDR_FONT_11)
    ws.merge_cells(start_row=r12, start_column=2, end_row=r12, end_column=14)
    _cel_hdr(ws, r12, 2, "Temperaturas de Evaporação")
    ws.merge_cells(start_row=r13, start_column=2, end_row=r13, end_column=14)
    _cel_hdr(ws, r13, 2, "(kcal/h)")
    for ti, temp in enumerate(TEMPS_PADRAO):
        _cel_hdr(ws, r14, 2 + ti, temp)
    ws.merge_cells(start_row=r12, start_column=15, end_row=r12, end_column=16)
    _cel_hdr(ws, r12, 15, "Ventiladores")
    ws.merge_cells(start_row=r13, start_column=15, end_row=r14, end_column=15)
    _cel_hdr(ws, r13, 15, "Nº Ventiladores")
    ws.merge_cells(start_row=r13, start_column=16, end_row=r14, end_column=16)
    _cel_hdr(ws, r13, 16, "Diam. Ventilador (mm)")
    ws.merge_cells(start_row=r12, start_column=17, end_row=r13, end_column=17)
    _cel_hdr(ws, r12, 17, "VAZÃO DE AR")
    _cel_hdr(ws, r14, 17, "m³/h")
    ws.merge_cells(start_row=r12, start_column=18, end_row=r12, end_column=21)
    _cel_hdr(ws, r12, 18, "Pot. Elétrica")
    ws.merge_cells(start_row=r13, start_column=18, end_row=r13, end_column=20)
    _cel_hdr(ws, r13, 18, "DEGELO")
    _cel_hdr(ws, r13, 21, "MOTORES")
    _cel_hdr(ws, r14, 18, "Núcleo")
    _cel_hdr(ws, r14, 19, "Bandeja")
    _cel_hdr(ws, r14, 20, "(Watts)")
    _cel_hdr(ws, r14, 21, "(Watts)")
    col_t = 22
    for tensao in TENSOES_PADRAO:
        ws.merge_cells(start_row=r12, start_column=col_t, end_row=r12, end_column=col_t + 1)
        _cel_hdr(ws, r12, col_t, TENSAO_ROTULOS[tensao])
        _cel_hdr(ws, r13, col_t, "DEGELO")
        _cel_hdr(ws, r13, col_t + 1, "MOTORES")
        _cel_hdr(ws, r14, col_t, "(A)")
        _cel_hdr(ws, r14, col_t + 1, "(A)")
        col_t += 2
    ws.merge_cells(start_row=r12, start_column=28, end_row=r12, end_column=40)
    _cel_hdr(ws, r12, 28, "DIMENSÕES em mm")
    dim_labels = [("Nº Fixações", 28), ("Comp. (mm)", 29), ("Larg. (mm)", 30), ("Alt. (mm)", 31),
                  ("Linha Líq. (pol.)", 32), ("Linha Sucção  (pol.)", 33),
                  ("Linha Gás Quente  (pol.)", 34), ("Válv. Equalização (pol.)", 35),
                  ("Dreno (po.)", 36), ("Peso Líq. (Kg)", 37), ("Nº de Coletores", 38),
                  ("Carga de Gás (Kg)", 39), ("Flecha de ar (m)", 40)]
    for label, col in dim_labels:
        ws.merge_cells(start_row=r13, start_column=col, end_row=r14, end_column=col)
        _cel_hdr(ws, r13, col, label)
    for ri in range(r12, r15 := r14 + 1):
        for ci in range(1, 41):
            ws.cell(row=ri, column=ci).border = _THIN_BORDER
    ws.column_dimensions["A"].width = 20
    for ci in range(2, 15):
        ws.column_dimensions[get_column_letter(ci)].width = 8
    for ci in range(15, 17):
        ws.column_dimensions[get_column_letter(ci)].width = 14
    ws.column_dimensions[get_column_letter(17)].width = 10
    for ci in range(18, 28):
        ws.column_dimensions[get_column_letter(ci)].width = 10
    for ci in range(28, 41):
        ws.column_dimensions[get_column_letter(ci)].width = 14


def _validacoes_forcador(ws):
    for rng, formula in [("B7:F7", "'{}'!$G$2:$G${}".format(ABA_BC, 1 + len(BC_TIPO_MOTOR))),
                         ("B8:F8", "'{}'!$A$2:$A${}".format(ABA_BC, 1 + len(BC_PERFIL))),
                         ("B9:F9", "'{}'!$B$2:$B${}".format(ABA_BC, 1 + len(BC_OPERACAO))),
                         ("B10:F10", "'{}'!$C$2:$C${}".format(ABA_BC, 1 + len(BC_TIPO_DEGELO)))]:
        dv = DataValidation(type="list", formula1=formula, allow_blank=True)
        dv.sqref = rng
        ws.add_data_validation(dv)


def gerar_template() -> bytes:
    """Gera o .xlsx modelo no formato padrão de 4 abas (Forçador, Nomenclatura, Fator Correção, BC)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws_bc = _preencher_bc(wb)
    ws = wb.create_sheet(ABA_FORCADOR, 0)
    _cabecalho_forcador(ws)
    _colunas_dados_forcador(ws)
    _validacoes_forcador(ws)
    ws_nom = wb.create_sheet(ABA_NOMENCLATURA, 1)
    for ci, titulo in enumerate(["Nome Card", "Modo", "Fonte Automática",
                                  "Seleção (Busca do Sistema)", "Código Nomenclatura",
                                  'Substitui "*"'], 1):
        _cel_hdr(ws_nom, 1, ci, titulo)
        ws_nom.column_dimensions[get_column_letter(ci)].width = 25
    dv_card = DataValidation(type="list",
                             formula1="'{}'!$D$2:$D${}".format(ABA_BC, 1 + len(BC_NOME_CARD)),
                             allow_blank=True)
    dv_card.sqref = "A2:A101"
    ws_nom.add_data_validation(dv_card)
    dv_modo = DataValidation(type="list",
                             formula1="'{}'!$E$2:$E${}".format(ABA_BC, 1 + len(BC_MODO)),
                             allow_blank=True)
    dv_modo.sqref = "B2:B101"
    ws_nom.add_data_validation(dv_modo)
    dv_fonte = DataValidation(type="list",
                              formula1='IF(B2="Automático",Automático,Outro)',
                              allow_blank=True)
    dv_fonte.sqref = "C2:C101"
    ws_nom.add_data_validation(dv_fonte)
    ws_bc.sheet_state = "hidden"
    ws_fat = wb.create_sheet(ABA_FATOR_CORRECAO, 2)
    _cel_hdr(ws_fat, 1, 1, "Gás Refrigerante")
    _cel_hdr(ws_fat, 1, 2, "Fator Correção Catálogo")
    ws_fat.column_dimensions["A"].width = 20
    ws_fat.column_dimensions["B"].width = 22
    for ri, gas in enumerate(GASES_PADRAO, 2):
        ws_fat.cell(row=ri, column=1, value=gas)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _ler_aba(wb, nome_aba, colunas_esperadas):
    if nome_aba not in wb.sheetnames:
        return []
    ws = wb[nome_aba]
    linhas = list(ws.iter_rows(values_only=True))
    if not linhas:
        return []
    cabecalho = [str(c).strip() if c else "" for c in linhas[0]]
    indices = {col: cabecalho.index(col) for col in colunas_esperadas if col in cabecalho}
    registros = []
    for linha in linhas[1:]:
        if not linha or all(v is None for v in linha):
            continue
        reg = {}
        for col in colunas_esperadas:
            if col in indices and indices[col] < len(linha):
                reg[col] = linha[indices[col]]
            else:
                reg[col] = None
        registros.append(reg)
    return registros


def _valores_iguais(a, b, tolerancia=0.1):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) < tolerancia
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _modelo_completo_identico(existente: m.ModeloForcador, novo: dict) -> bool:
    # campo em branco na planilha reimportada = "não informado", não "mudou para vazio" — não
    # conta como alteração (evita falso positivo de nova versão por causa de default de coluna).
    for campo in CAMPOS_COMPARAVEIS_MODELO:
        valor_novo = novo.get(campo)
        if valor_novo is not None and not _valores_iguais(getattr(existente, campo), valor_novo):
            return False
    caps_existentes = {c.temp_evaporacao_c: c.capacidade_kcal_h for c in existente.capacidades}
    caps_novas = {c["temp_evaporacao_c"]: c["capacidade_kcal_h"] for c in novo.get("capacidades", [])}
    if set(caps_existentes) != set(caps_novas):
        return False
    if not all(_valores_iguais(caps_existentes[t], caps_novas[t]) for t in caps_existentes):
        return False
    elet_existentes = {e.tensao: e for e in existente.eletricas}
    elet_novas = {e["tensao"]: e for e in novo.get("eletricas", [])}
    if set(elet_existentes) != set(elet_novas):
        return False
    for tensao, e_novo in elet_novas.items():
        e_velho = elet_existentes[tensao]
        for campo in ["degelo_a", "motores_a"]:
            valor_novo = e_novo.get(campo)
            if valor_novo is not None and not _valores_iguais(getattr(e_velho, campo), valor_novo):
                return False
    fis_novo = novo.get("fisicos")
    if fis_novo:
        fis_velho = existente.fisicos
        if not fis_velho:
            return False
        for campo in ["linha_liquido", "linha_succao", "linha_gas_quente", "equalizador", "dreno", "peso_liquido_kg", "carga_refrigerante_kg"]:
            valor_novo = fis_novo.get(campo)
            if valor_novo is not None and not _valores_iguais(getattr(fis_velho, campo), valor_novo):
                return False
    dim_novo = novo.get("dimensionais")
    if dim_novo:
        dim_velho = existente.dimensionais
        if not dim_velho:
            return False
        for campo in ["comprimento_mm", "largura_mm", "altura_mm", "num_fixacoes"]:
            valor_novo = dim_novo.get(campo)
            if valor_novo is not None and not _valores_iguais(getattr(dim_velho, campo), valor_novo):
                return False
    return True


def _ler_cabecalho_forcador(ws):
    """Lê os campos de cabeçalho (linhas 1-10) da aba Forçador."""
    def val(row, col):
        v = ws.cell(row=row, column=col).value
        return str(v).strip() if v is not None else None
    return {
        "versao_catalogo": val(1, 2),
        "fabricante": val(2, 2),
        "linha": val(3, 2),
        "fpi": ws.cell(row=4, column=2).value,
        "pdl_referencia_m": ws.cell(row=5, column=2).value,
        "dt_referencia_c": ws.cell(row=6, column=2).value,
        "tipo_motor_ventilador": val(7, 2),
        "tipo_perfil": val(8, 2),
        "operacao_sugerida": val(9, 2),
        "tipo_degelo_linha": val(10, 2),
        "descricao_comercial": val(2, 9),
    }


def _ler_dados_forcador(ws, cabecalho):
    """Lê as linhas de dados (a partir da linha 15) da aba Forçador."""
    modelos = []
    for row in ws.iter_rows(min_row=LINHA_DADOS_INICIO, values_only=False):
        vals = [c.value for c in row]
        if not vals or vals[0] is None:
            continue
        nome_modelo = str(vals[0]).strip() if vals[0] else None
        if not nome_modelo:
            continue
        def v(col_idx):
            return vals[col_idx - 1] if col_idx - 1 < len(vals) else None
        caps = []
        for ti, temp in enumerate(TEMPS_PADRAO):
            cap_val = v(2 + ti)
            if cap_val is not None:
                caps.append({"temp_evaporacao_c": temp, "capacidade_kcal_h": cap_val})
        degelo_nucleo_qty = v(18)
        degelo_bandeja_qty = v(19)
        pot_resistencia_degelo_w_planilha = v(20)
        motores_total_w_planilha = v(21)
        eletricas = []
        col_e = 22
        for tensao in TENSOES_PADRAO:
            da, ma = v(col_e), v(col_e + 1)
            if any(x is not None for x in [da, ma]):
                eletricas.append({"tensao": tensao, "degelo_a": da, "motores_a": ma})
            col_e += 2
        fisicos = {
            "linha_liquido": v(32), "linha_succao": v(33), "linha_gas_quente": v(34),
            "equalizador": v(35), "dreno": v(36), "peso_liquido_kg": v(37),
            "carga_refrigerante_kg": None,
        }
        dimensionais = {
            "comprimento_mm": v(29), "largura_mm": v(30), "altura_mm": v(31),
            "num_fixacoes": v(28),
        }
        item = {
            "modelo": nome_modelo,
            "fpi": cabecalho["fpi"],
            "num_ventiladores": v(15),
            "diametro_ventilador_mm": v(16),
            "tipo_degelo": None,
            "carga_gas_kg": v(39),
            "pot_resistencia_degelo_w": pot_resistencia_degelo_w_planilha,
            "degelo_nucleo_qty": degelo_nucleo_qty,
            "degelo_bandeja_qty": degelo_bandeja_qty,
            "motores_total_w": motores_total_w_planilha,
            "vazao_ar_m3h": v(17),
            "dt_referencia_c": cabecalho["dt_referencia_c"],
            "pdl_referencia_m": cabecalho["pdl_referencia_m"],
            "flecha_ar_m": v(40),
            "coletores_por_forcador": v(38),
            "descricao_comercial": cabecalho["descricao_comercial"],
            "tipo_motor_ventilador": cabecalho["tipo_motor_ventilador"],
            "tipo_perfil": cabecalho["tipo_perfil"],
            "operacao_sugerida": cabecalho["operacao_sugerida"],
            "tipo_degelo_linha": cabecalho["tipo_degelo_linha"],
            "capacidades": caps,
            "eletricas": eletricas,
            "fisicos": fisicos if any(fisicos.values()) else None,
            "dimensionais": dimensionais if any(dimensionais.values()) else None,
        }
        modelos.append(item)
    return modelos


def _ler_nomenclatura(wb):
    """Lê a aba Nomenclatura e converte para o formato interno de Campos."""
    if ABA_NOMENCLATURA not in wb.sheetnames:
        return []
    ws = wb[ABA_NOMENCLATURA]
    linhas_raw = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or all(v is None for v in row):
            continue
        nome_card = row[0] if len(row) > 0 else None
        if not nome_card:
            continue
        modo_plan = str(row[1]).strip() if len(row) > 1 and row[1] else None
        fonte_auto = str(row[2]).strip() if len(row) > 2 and row[2] else None
        selecao = str(row[3]).strip() if len(row) > 3 and row[3] else None
        codigo = str(row[4]).strip() if len(row) > 4 and row[4] else None
        subst_coringa_raw = str(row[5]).strip() if len(row) > 5 and row[5] else None
        subst_coringa = subst_coringa_raw == "*"
        modo_map = {"Automático": "automatico", "Fixo": "fixo", "Manual": "manual",
                    "Ignorar Campo": "ignorar", "Modelo Pesquisa": "modelo_pesquisa"}
        modo_interno = modo_map.get(modo_plan, "manual") if modo_plan else "manual"
        campo_busca = None
        if modo_interno == "automatico" and fonte_auto:
            fonte_map = {"Tipo Degelo": "tipo_degelo", "Tensão Comando": "tensao_comando",
                         "Tensão Equipamento": "tensao_equipamento",
                         "Gás Refrigerante": "gas_refrigerante",
                         "Qtd. Ventiladores (catálogo)": "qtd_ventiladores",
                         "Diâmetro Ventilador (catálogo)": "diametro_ventilador",
                         "FPI / Aletas por Polegada (catálogo)": "fpi"}
            campo_busca = fonte_map.get(fonte_auto)
        codigo_fixo = None
        if modo_interno == "fixo" and codigo:
            codigo_fixo = codigo
        linhas_raw.append({
            "Nome_Campo": str(nome_card).strip(),
            "Modo": modo_interno,
            "Campo_Busca_Sistema": campo_busca,
            "Substitui_Coringa": subst_coringa,
            "Codigo_Fixo": codigo_fixo,
            "Valor": selecao,
            "Codigo": codigo,
        })
    if not linhas_raw:
        return []
    por_campo = {}
    ordem_campos = []
    for lr in linhas_raw:
        nome = lr["Nome_Campo"]
        if nome not in por_campo:
            ordem_campos.append(nome)
            por_campo[nome] = {
                "nome_campo": nome,
                "modo": lr["Modo"],
                "campo_busca_sistema": lr["Campo_Busca_Sistema"],
                "codigo_fixo": lr["Codigo_Fixo"],
                "substitui_coringa_modelo": bool(lr.get("Substitui_Coringa")),
                "opcoes": [],
            }
        valor = lr.get("Valor")
        if valor is not None and str(valor).strip() != "":
            por_campo[nome]["opcoes"].append({
                "valor": str(valor).strip(),
                "codigo": str(lr.get("Codigo") or "").strip()})
    return [por_campo[n] for n in ordem_campos]


def ler_grupos(conteudo: bytes) -> tuple:
    """Lê o .xlsx no formato de 4 abas e devolve (grupos, fatores_gas_por_linha, campos_por_linha).
    grupos: {(fabricante, linha, versao): [item, ...]}
    campos_por_linha: {(fabricante, linha): [Campo, ...]}"""
    wb = openpyxl.load_workbook(io.BytesIO(conteudo), data_only=True)
    if ABA_FORCADOR not in wb.sheetnames:
        return {}, {}, {}
    ws = wb[ABA_FORCADOR]
    cabecalho = _ler_cabecalho_forcador(ws)
    if not cabecalho["fabricante"] or not cabecalho["linha"]:
        return {}, {}, {}
    modelos = _ler_dados_forcador(ws, cabecalho)
    if not modelos:
        return {}, {}, {}
    chave = (cabecalho["fabricante"], cabecalho["linha"],
             str(cabecalho["versao_catalogo"]) if cabecalho["versao_catalogo"] else None)
    grupos = {chave: modelos}
    fatores_gas_por_linha = {}
    if ABA_FATOR_CORRECAO in wb.sheetnames:
        ws_fat = wb[ABA_FATOR_CORRECAO]
        chave_gas = (cabecalho["fabricante"], cabecalho["linha"])
        for row in ws_fat.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]:
                continue
            gas = str(row[0]).strip()
            fator = row[1] if len(row) > 1 else None
            if gas and fator is not None:
                fatores_gas_por_linha.setdefault(chave_gas, []).append({"gas": gas, "fator": fator})
    campos_por_linha = {}
    campos = _ler_nomenclatura(wb)
    if campos:
        campos_por_linha[(cabecalho["fabricante"], cabecalho["linha"])] = campos
    return grupos, fatores_gas_por_linha, campos_por_linha


def montar_preview(db: Session, conteudo: bytes) -> dict:
    """Lê o Excel e devolve, para cada linha detectada, a matriz pronta para revisão no front-end
    (sem gravar nada no banco). Cada grupo já vem com o status de versionamento calculado."""
    grupos, fatores_gas_por_linha, campos_por_linha = ler_grupos(conteudo)
    if not grupos:
        return {"erro": f"Aba '{ABA_FORCADOR}' não encontrada ou vazia. Use o template para gerar a planilha."}

    resultado = {"linhas": []}
    for (nome_fabricante, nome_linha, versao_catalogo), modelos in grupos.items():
        if not nome_fabricante or not nome_linha:
            resultado["linhas"].append({"linha": nome_linha, "erro": "Fabricante ou Linha em branco — pulado."})
            continue
        versao_catalogo = versao_catalogo or datetime.now().strftime("%Y-%m-%d")

        fabricante = db.query(m.Fabricante).filter(func.lower(m.Fabricante.nome) == nome_fabricante.strip().lower()).first()
        linha_anterior = None
        status, observacao = "nova_linha", None
        if fabricante:
            linha_anterior = (db.query(m.LinhaForcador)
                              .filter_by(fabricante_id=fabricante.id, nome=nome_linha)
                              .filter(m.LinhaForcador.versao_catalogo != versao_catalogo)
                              .order_by(m.LinhaForcador.id.desc()).first())
            linha_mesma_versao = (db.query(m.LinhaForcador)
                                  .filter_by(fabricante_id=fabricante.id, nome=nome_linha,
                                             versao_catalogo=versao_catalogo).first())
            if linha_mesma_versao:
                status = "atualizar_versao_existente"
            elif linha_anterior:
                todos_identicos = all(
                    (existente := next((md for md in linha_anterior.modelos if md.modelo == mp["modelo"]), None))
                    and _modelo_completo_identico(existente, mp)
                    for mp in modelos
                )
                if todos_identicos:
                    status = "sem_alteracoes"
                    observacao = (f"Dados idênticos à versão {linha_anterior.versao_catalogo} — "
                                   f"nenhuma alteração de catálogo.")
                else:
                    status = "nova_versao"
                    observacao = f"Substitui a versão anterior: {linha_anterior.versao_catalogo}."

        campos_linha = {}
        for cl in ["tipo_motor_ventilador", "tipo_perfil", "operacao_sugerida", "tipo_degelo_linha", "fpi", "pdl_referencia_m"]:
            valor = next((mp.get(cl) for mp in modelos if mp.get(cl) is not None), None)
            if valor is not None:
                campos_linha[cl] = valor
        matriz = modelos_para_matriz(nome_fabricante, nome_linha, versao_catalogo, modelos, campos_linha=campos_linha)
        fatores_gas = fatores_gas_por_linha.get((nome_fabricante, nome_linha), [])
        campos = campos_por_linha.get((nome_fabricante, nome_linha), [])
        resultado["linhas"].append({"status": status, "observacao": observacao, "matriz": matriz,
                                     "fatores_gas": fatores_gas, "campos": campos,
                                     "linha_anterior_id": linha_anterior.id if linha_anterior else None})
    return resultado


def salvar_grupo(db: Session, fabricante: str, linha_nome: str, versao_catalogo: str, modelos: list,
                  nome_arquivo: str = None, fatores_gas: list = None,
                  payload_completo: bool = False, campos: list = None,
                  id_pai: str | None = None, campos_linha: dict = None) -> dict:
    """Grava (cria ou atualiza) uma linha inteira com seus modelos/capacidades/elétrica/físicos/
    dimensionais. Usado tanto pela confirmação de importação Excel quanto pela edição manual da
    matriz de uma linha já existente.

    payload_completo=True (só na edição manual da matriz, onde a tela envia TODOS os campos de
    TODOS os modelos) permite limpar um campo pra None — sem isso, None era sempre ignorado, então
    apagar um texto (ex.: Descrição Comercial) e salvar nunca realmente limpava o banco.
    payload_completo=False (importação por Excel, que traz só um subconjunto de campos por vez)
    mantém o comportamento antigo: nunca sobrescreve com None, pra não apagar Descrição Comercial
    já anexada por uma importação anterior."""
    if not fabricante or not linha_nome:
        return {"erro": "Fabricante ou Linha em branco."}
    versao_catalogo = versao_catalogo or datetime.now().strftime("%Y-%m-%d")

    fabricante_obj = db.query(m.Fabricante).filter(func.lower(m.Fabricante.nome) == fabricante.strip().lower()).first()
    if not fabricante_obj:
        fabricante_obj = m.Fabricante(nome=fabricante.strip())
        db.add(fabricante_obj)
        db.commit()
        db.refresh(fabricante_obj)

    linha_anterior = (db.query(m.LinhaForcador)
                      .filter_by(fabricante_id=fabricante_obj.id, nome=linha_nome)
                      .filter(m.LinhaForcador.versao_catalogo != versao_catalogo)
                      .order_by(m.LinhaForcador.id.desc()).first())

    linha = (db.query(m.LinhaForcador)
            .filter_by(fabricante_id=fabricante_obj.id, nome=linha_nome, versao_catalogo=versao_catalogo).first())
    if not linha:
        linha = m.LinhaForcador(fabricante_id=fabricante_obj.id, nome=linha_nome, versao_catalogo=versao_catalogo,
                                 linha_anterior_id=linha_anterior.id if linha_anterior else None)
        db.add(linha)
        db.commit()
        db.refresh(linha)
        # Id comercial (4.2 = Forçadores de Ar) — auto-gerado uma vez na criação, fixo depois (ver
        # id_comercial.py). Marca já cadastrada na árvore reaproveita seu código; marca nova entra
        # num galho numerado na ordem de cadastro.
        if id_pai:
            linha.id_comercial = id_comercial.proximo_sequencial_sob(
                db, m.LinhaForcador, id_pai, nome_item=linha_nome)
        else:
            linha.id_comercial = id_comercial.gerar_proximo_id_catalogo(
                db, m.LinhaForcador, "fabricante_id", fabricante_obj.id, fabricante_obj.nome,
                id_comercial.ANCORA_FORCADOR, nome_item=linha_nome)
        db.commit()

    modelos_mantidos_ids = set()
    for mp in modelos:
        modelo_obj = None
        if mp.get("id"):
            modelo_obj = db.get(m.ModeloForcador, mp["id"])
        if not modelo_obj:
            modelo_obj = db.query(m.ModeloForcador).filter_by(linha_id=linha.id, modelo=mp["modelo"]).first()
        # descricao_comercial é campo da LINHA (catálogo inteiro), nunca por modelo — não entra em
        # campos_possiveis pra não ser resetado a cada salvamento da Matriz (a grade de edição não
        # coleta esse campo por modelo desde que virou campo de linha) -- aprovado 2026-08-11.
        campos_possiveis = CAMPOS_COMPARAVEIS_MODELO + ["nomenclatura_compra", "altura_max_instalacao_m"]
        if not modelo_obj:
            # criação nova: só usa os campos que vieram preenchidos (None vira default da coluna)
            campos_escalares = {k: v for k, v in mp.items() if k in campos_possiveis and v is not None}
            modelo_obj = m.ModeloForcador(linha_id=linha.id, modelo=mp["modelo"], **campos_escalares)
            db.add(modelo_obj)
        else:
            modelo_obj.modelo = mp["modelo"]
            if payload_completo:
                # edição manual da matriz: aplica TODOS os campos, inclusive None — permite limpar
                # um valor que o usuário apagou na tela.
                for k in campos_possiveis:
                    setattr(modelo_obj, k, mp.get(k))
            else:
                for k, v in mp.items():
                    if k in campos_possiveis and v is not None:
                        setattr(modelo_obj, k, v)
        db.commit()
        db.refresh(modelo_obj)
        modelos_mantidos_ids.add(modelo_obj.id)

        db.query(m.CapacidadeForcador).filter_by(modelo_id=modelo_obj.id).delete()
        for c in mp.get("capacidades", []):
            if c["temp_evaporacao_c"] is not None and c["capacidade_kcal_h"] is not None:
                db.add(m.CapacidadeForcador(modelo_id=modelo_obj.id, temp_evaporacao_c=c["temp_evaporacao_c"],
                                             capacidade_kcal_h=c["capacidade_kcal_h"]))
        db.query(m.DadosEletricosForcador).filter_by(modelo_id=modelo_obj.id).delete()
        for e in mp.get("eletricas", []):
            if e["tensao"]:
                db.add(m.DadosEletricosForcador(modelo_id=modelo_obj.id, tensao=e["tensao"],
                                                  degelo_w=e.get("degelo_w"), degelo_a=e.get("degelo_a"),
                                                  motores_w=e.get("motores_w"), motores_a=e.get("motores_a")))
        db.query(m.DadosFisicosForcador).filter_by(modelo_id=modelo_obj.id).delete()
        if mp.get("fisicos"):
            f = mp["fisicos"]
            db.add(m.DadosFisicosForcador(modelo_id=modelo_obj.id, linha_liquido=f.get("linha_liquido"),
                                           linha_succao=f.get("linha_succao"), linha_gas_quente=f.get("linha_gas_quente"),
                                           equalizador=f.get("equalizador"),
                                           dreno=f.get("dreno"), peso_liquido_kg=f.get("peso_liquido_kg"),
                                           carga_refrigerante_kg=f.get("carga_refrigerante_kg")))
        db.query(m.DadosDimensionaisForcador).filter_by(modelo_id=modelo_obj.id).delete()
        if mp.get("dimensionais"):
            d = mp["dimensionais"]
            db.add(m.DadosDimensionaisForcador(modelo_id=modelo_obj.id, comprimento_mm=d.get("comprimento_mm"),
                                                largura_mm=d.get("largura_mm"), altura_mm=d.get("altura_mm"),
                                                num_fixacoes=d.get("num_fixacoes")))
        db.commit()

    # remove da linha os modelos que não vieram mais na matriz editada (edição é da linha inteira)
    for modelo_obj in list(linha.modelos):
        if modelo_obj.id not in modelos_mantidos_ids:
            db.delete(modelo_obj)

    # Descrição comercial é da LINHA (catálogo inteiro), não por modelo — a Excel traz uma coluna
    # por modelo só por praticidade de preenchimento, mas o texto é o mesmo pro catálogo todo; usa
    # a primeira não vazia encontrada. Nunca apaga uma descrição já cadastrada (mesma regra de não
    # sobrescrever com None que vale pro resto da importação por Excel).
    descricao_linha = next((mp.get("descricao_comercial") for mp in modelos if mp.get("descricao_comercial")), None)
    if descricao_linha:
        linha.descricao_comercial = descricao_linha
    all_campos_linha = campos_linha or {}
    for campo_txt in ["tipo_motor_ventilador", "tipo_perfil", "operacao_sugerida", "tipo_degelo_linha"]:
        valor = all_campos_linha.get(campo_txt) or next((mp.get(campo_txt) for mp in modelos if mp.get(campo_txt)), None)
        if valor is not None:
            setattr(linha, campo_txt, valor)
    for campo_num in ["fpi", "pdl_referencia_m"]:
        valor = all_campos_linha.get(campo_num)
        if valor is None:
            valor = next((mp.get(campo_num) for mp in modelos if mp.get(campo_num) is not None), None)
        if valor is not None:
            setattr(linha, campo_num, valor)
            for md_obj in linha.modelos:
                setattr(md_obj, campo_num, valor)
    db.commit()

    if campos:
        cc.salvar_campos(db, "Forcador", linha.id, campos)

    if fatores_gas:
        for item_gas in fatores_gas:
            if item_gas.get("fator") is None:
                continue
            existente = db.query(m.FatorCorrecaoGasForcador).filter_by(linha_id=linha.id, gas=item_gas["gas"]).first()
            if existente:
                existente.fator = item_gas["fator"]
            else:
                db.add(m.FatorCorrecaoGasForcador(linha_id=linha.id, gas=item_gas["gas"], fator=item_gas["fator"]))
        db.commit()

    db.add(m.ImportacaoCatalogo(linha_id=linha.id, nome_arquivo=nome_arquivo, tipo_arquivo="excel" if nome_arquivo else "edicao_manual",
                                 confirmado_pelo_usuario=True,
                                 observacao=f"{'Importação' if nome_arquivo else 'Edição'} — {len(modelos)} modelo(s)."))
    db.commit()
    return {"linha": linha_nome, "fabricante": fabricante, "acao": "importado", "linha_id": linha.id,
            "qtd_modelos": len(modelos)}


def anexar_complementares(db: Session, linha_id: int, modelos: list,
                           nome_arquivo: str = None, fatores_gas: list = None, campos: list = None) -> dict:
    """Usado quando a reimportação é 'sem alterações' nos dados técnicos (capacidade/elétrica/
    físicos/dimensionais) mas traz Campos e/ou Descrição_Comercial novas — anexa só isso à
    linha já existente, sem criar uma versão nova nem tocar nos dados técnicos."""
    linha = db.get(m.LinhaForcador, linha_id)
    if not linha:
        return {"erro": "Linha de referência não encontrada."}

    # Descrição comercial é da LINHA (catálogo inteiro), não por modelo — ver mesma nota em salvar_grupo.
    descricao_linha = next((mp.get("descricao_comercial") for mp in modelos if mp.get("descricao_comercial")), None)
    qtd_atualizados = 1 if descricao_linha else 0
    if descricao_linha:
        linha.descricao_comercial = descricao_linha
    db.commit()

    if campos:
        cc.salvar_campos(db, "Forcador", linha.id, campos)

    if fatores_gas:
        for item_gas in fatores_gas:
            if item_gas.get("fator") is None:
                continue
            existente = db.query(m.FatorCorrecaoGasForcador).filter_by(linha_id=linha.id, gas=item_gas["gas"]).first()
            if existente:
                existente.fator = item_gas["fator"]
            else:
                db.add(m.FatorCorrecaoGasForcador(linha_id=linha.id, gas=item_gas["gas"], fator=item_gas["fator"]))
        db.commit()

    db.add(m.ImportacaoCatalogo(linha_id=linha.id, nome_arquivo=nome_arquivo, tipo_arquivo="excel",
                                 confirmado_pelo_usuario=True,
                                 observacao=f"Sem alteração técnica — anexados: "
                                            f"{'nomenclatura (campos)' if campos else ''}"
                                            f"{' e ' if campos and qtd_atualizados else ''}"
                                            f"{f'descrição comercial ({qtd_atualizados} modelo(s))' if qtd_atualizados else ''}"
                                            f"{' e fatores de gás' if fatores_gas else ''}."))
    db.commit()
    return {"linha": linha.nome, "fabricante": linha.fabricante.nome, "acao": "complementos_anexados",
            "linha_id": linha.id, "qtd_descricoes": qtd_atualizados, "qtd_campos": len(campos or [])}


