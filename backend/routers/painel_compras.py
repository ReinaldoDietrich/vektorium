# -*- coding: utf-8 -*-
"""SE-267 — Router do Painel de Compras."""

import io
import logging
from fastapi import APIRouter, Depends, Query, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

from ..painel_compras_manager import compras_manager

_log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/painel-compras", tags=["painel-compras"])


class ConfigurarPastaBody(BaseModel):
    pasta: str


@router.get("/status")
def get_status():
    return compras_manager.status()


@router.post("/configurar-pasta")
def configurar_pasta(body: ConfigurarPastaBody):
    try:
        compras_manager.configurar_pasta(body.pasta)
        _importar_fechadas_existentes()
        return {"ok": True, **compras_manager.status()}
    except Exception as e:
        return {"ok": False, "erro": str(e)}


@router.post("/abrir")
def abrir_painel():
    ok = compras_manager.abrir()
    return {"ok": ok, **compras_manager.status()}


@router.get("/projetos")
def listar_projetos():
    return compras_manager.listar_projetos()


@router.get("/projeto/{proj_id}")
def obter_projeto(proj_id: int):
    proj = compras_manager.obter_projeto(proj_id)
    if not proj:
        return {"ok": False, "erro": "Projeto não encontrado."}
    return proj


@router.get("/dashboard")
def dashboard():
    return compras_manager.dashboard()


def _importar_fechadas_existentes():
    from ..painel_comercial_manager import painel_manager
    if not painel_manager.configurado:
        if not painel_manager.abrir():
            return
    regs = painel_manager.listar_registros(status="Fechada")
    for reg in regs:
        _importar_registro_para_compras(reg)


def _importar_registro_para_compras(reg):
    from ..painel_comercial_manager import painel_manager
    if not compras_manager.configurado:
        if not compras_manager.abrir():
            return
    codigo_base = reg.get("codigo_base", "")
    if not codigo_base:
        return
    det = painel_manager.obter_registro(reg["id"])
    if not det:
        return
    versoes = det.get("versoes", [])
    valor_total = 0
    custo_total = 0
    if versoes:
        # SE-316: usar revisão fechada quando disponível, senão última revisão.
        # Garante que o painel de compras receba o valor aceito pelo cliente.
        vfid = det.get("versao_fechada_id")
        v = None
        if vfid:
            v = next((x for x in versoes if x.get("id") == vfid), None)
        if not v:
            v = versoes[0]
        valor_total = v.get("valor_total", 0)
        custo_total = v.get("custo_total", 0)
    itens = _extrair_itens_orcamento(codigo_base)
    compras_manager.importar_projeto(
        codigo_base=codigo_base,
        codigo_projeto=reg.get("codigo_projeto", ""),
        cliente=reg.get("cliente", ""),
        cidade=reg.get("cidade", ""),
        vendedor_principal=reg.get("vendedor_principal", ""),
        valor_total=valor_total,
        custo_total=custo_total,
        data_fechamento=reg.get("data_fechamento", ""),
        itens_orcamento=itens,
    )


def _extrair_itens_orcamento(codigo_base):
    try:
        from ..database import SessionLocal
        from .. import models as m
        from .. import composicao_preco as cp
        db = SessionLocal()
        try:
            proj = db.query(m.Projeto).filter(m.Projeto.codigo_base == codigo_base).first()
            if not proj:
                return []
            dados = cp.montar_composicao(db, proj.id, sincronizar=False)
            blocos = dados.get("blocos", {})
            itens = []
            for bloco_nome, lista in blocos.items():
                for item in lista:
                    if not item.get("incluir_orcamento", True):
                        continue
                    itens.append({
                        "bloco": bloco_nome,
                        "descricao": item.get("descricao", ""),
                        "fabricante": item.get("fabricante", ""),
                        "centro_custo_codigo": item.get("centro_custo_codigo", ""),
                        "centro_custo_descricao": item.get("centro_custo_descricao", ""),
                        "unidade": item.get("unidade", ""),
                        "quantidade": item.get("quantidade", 0),
                        "custo_unitario": item.get("custo_unitario", 0),
                        "custo_total": item.get("custo_total", 0),
                        "tipo_faturamento": item.get("tipo_faturamento", ""),
                        "incluir_orcamento": True,
                    })
            return itens
        finally:
            db.close()
    except Exception:
        return []


def importar_projeto_fechado(reg):
    _importar_registro_para_compras(reg)


# ---- Fase 2: NF-e XML Import ----

def _parse_nfe_xml(conteudo_bytes):
    from defusedxml import ElementTree as ET
    ns = {"nfe": "http://www.portalfiscal.inf.br/nfe"}
    root = ET.fromstring(conteudo_bytes)
    inf = root.find(".//nfe:infNFe", ns)
    if inf is None:
        inf = root.find(".//{http://www.portalfiscal.inf.br/nfe}infNFe")
    if inf is None:
        raise ValueError("XML não contém infNFe válido.")
    ide = inf.find("nfe:ide", ns) or inf.find("{http://www.portalfiscal.inf.br/nfe}ide")
    emit = inf.find("nfe:emit", ns) or inf.find("{http://www.portalfiscal.inf.br/nfe}emit")

    def _t(el, tag):
        if el is None:
            return ""
        child = el.find(f"nfe:{tag}", ns)
        if child is None:
            child = el.find(f"{{http://www.portalfiscal.inf.br/nfe}}{tag}")
        return child.text.strip() if child is not None and child.text else ""

    chave = (inf.attrib.get("Id", "").replace("NFe", "") or "")
    nfe_numero = _t(ide, "nNF")
    nfe_serie = _t(ide, "serie")
    data_emissao = _t(ide, "dhEmi")[:10] if _t(ide, "dhEmi") else ""
    emitente = _t(emit, "xNome") if emit else ""
    cnpj = _t(emit, "CNPJ") if emit else ""

    det_list = inf.findall("nfe:det", ns)
    if not det_list:
        det_list = inf.findall("{http://www.portalfiscal.inf.br/nfe}det")

    itens = []
    for det in det_list:
        prod = det.find("nfe:prod", ns)
        if prod is None:
            prod = det.find("{http://www.portalfiscal.inf.br/nfe}prod")
        if prod is None:
            continue
        itens.append({
            "descricao": _t(prod, "xProd"),
            "unidade": _t(prod, "uCom"),
            "quantidade": float(_t(prod, "qCom") or 0),
            "valor_unitario": float(_t(prod, "vUnCom") or 0),
            "valor_total": float(_t(prod, "vProd") or 0),
        })
    return {
        "nfe_numero": nfe_numero,
        "nfe_serie": nfe_serie,
        "nfe_chave": chave,
        "nfe_emitente": emitente,
        "nfe_cnpj": cnpj,
        "nfe_data_emissao": data_emissao,
        "itens": itens,
    }


@router.post("/projeto/{proj_id}/importar-nfe")
async def importar_nfe(proj_id: int, arquivo: UploadFile = File(...)):
    conteudo = await arquivo.read()
    try:
        dados = _parse_nfe_xml(conteudo)
    except Exception as e:
        return {"ok": False, "erro": f"Erro ao ler XML: {e}"}
    n = 0
    for item in dados["itens"]:
        compras_manager.registrar_compra(
            proj_id=proj_id,
            orcamento_item_id=None,
            nfe_numero=dados["nfe_numero"],
            nfe_serie=dados["nfe_serie"],
            nfe_chave=dados["nfe_chave"],
            nfe_emitente=dados["nfe_emitente"],
            nfe_cnpj=dados["nfe_cnpj"],
            nfe_data_emissao=dados["nfe_data_emissao"],
            descricao=item["descricao"],
            unidade=item["unidade"],
            quantidade=item["quantidade"],
            valor_unitario=item["valor_unitario"],
            valor_total=item["valor_total"],
        )
        n += 1
    return {"ok": True, "itens_importados": n, "nfe_numero": dados["nfe_numero"]}


# ---- Fase 3: Relatórios Excel ----

def _gerar_excel_orcamento(proj):
    from openpyxl import Workbook
    from ..exportacao._estilo import celula, barra, cabecalho_tabela, autosize, fmt_br, COR_TITULO, CENTRO
    wb = Workbook()
    ws = wb.active
    ws.title = "Orçamento"
    cols = ["Bloco", "Descrição", "Fabricante", "Unidade", "Qtd", "Custo Unit.", "Custo Total"]
    ncols = len(cols)
    barra(ws, 1, f"Orçamento — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}", ncols)
    cabecalho_tabela(ws, 2, cols)
    r = 3
    total = 0
    for o in proj.get("orcamento", []):
        celula(ws, r, 1, o.get("bloco", ""))
        celula(ws, r, 2, o.get("descricao", ""))
        celula(ws, r, 3, o.get("fabricante", ""))
        celula(ws, r, 4, o.get("unidade", ""))
        celula(ws, r, 5, o.get("quantidade", 0))
        celula(ws, r, 6, o.get("custo_unitario", 0))
        celula(ws, r, 7, o.get("custo_total", 0))
        total += o.get("custo_total", 0)
        r += 1
    barra(ws, r, f"Total Orçado: R$ {fmt_br(total, 2)}", ncols)
    autosize(ws, ncols)
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _gerar_excel_compras(proj):
    from openpyxl import Workbook
    from ..exportacao._estilo import celula, barra, cabecalho_tabela, autosize, fmt_br, COR_TITULO, CENTRO
    wb = Workbook()
    ws = wb.active
    ws.title = "Compras"
    cols = ["NF-e", "Emitente", "Descrição", "Unidade", "Qtd", "Valor Unit.", "Valor Total", "Data"]
    ncols = len(cols)
    barra(ws, 1, f"Compras — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}", ncols)
    cabecalho_tabela(ws, 2, cols)
    r = 3
    total = 0
    for c in proj.get("compras", []):
        celula(ws, r, 1, c.get("nfe_numero", ""))
        celula(ws, r, 2, c.get("nfe_emitente", ""))
        celula(ws, r, 3, c.get("descricao", ""))
        celula(ws, r, 4, c.get("unidade", ""))
        celula(ws, r, 5, c.get("quantidade", 0))
        celula(ws, r, 6, c.get("valor_unitario", 0))
        celula(ws, r, 7, c.get("valor_total", 0))
        celula(ws, r, 8, (c.get("nfe_data_emissao") or c.get("data_registro") or "")[:10])
        total += c.get("valor_total", 0)
        r += 1
    barra(ws, r, f"Total Realizado: R$ {fmt_br(total, 2)}", ncols)
    autosize(ws, ncols)
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _gerar_excel_comparativo(proj):
    from openpyxl import Workbook
    from ..exportacao._estilo import celula, barra, cabecalho_tabela, autosize, fmt_br, COR_TITULO, CENTRO
    wb = Workbook()
    ws = wb.active
    ws.title = "Orçado vs Realizado"
    cols = ["Bloco", "Descrição", "Orçado", "Realizado", "Desvio", "Desvio %"]
    ncols = len(cols)
    barra(ws, 1, f"Comparativo — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}", ncols)
    cabecalho_tabela(ws, 2, cols)
    r = 3
    compras_por_orc = {}
    for c in proj.get("compras", []):
        oid = c.get("orcamento_item_id")
        if oid:
            compras_por_orc[oid] = compras_por_orc.get(oid, 0) + (c.get("valor_total", 0))
    total_orc = 0
    total_real = 0
    for o in proj.get("orcamento", []):
        orc = o.get("custo_total", 0)
        real = compras_por_orc.get(o.get("id"), 0)
        desvio = real - orc
        desvio_pct = (desvio / orc * 100) if orc else 0
        celula(ws, r, 1, o.get("bloco", ""))
        celula(ws, r, 2, o.get("descricao", ""))
        celula(ws, r, 3, orc)
        celula(ws, r, 4, real)
        celula(ws, r, 5, desvio)
        celula(ws, r, 6, f"{desvio_pct:.1f}%")
        total_orc += orc
        total_real += real
        r += 1
    sem_vinculo = sum(c.get("valor_total", 0) for c in proj.get("compras", []) if not c.get("orcamento_item_id"))
    if sem_vinculo:
        celula(ws, r, 1, "")
        celula(ws, r, 2, "(Compras sem vínculo)")
        celula(ws, r, 3, 0)
        celula(ws, r, 4, sem_vinculo)
        celula(ws, r, 5, sem_vinculo)
        celula(ws, r, 6, "—")
        total_real += sem_vinculo
        r += 1
    desvio_total = total_real - total_orc
    barra(ws, r, f"Total Orçado: R$ {fmt_br(total_orc, 2)} | Realizado: R$ {fmt_br(total_real, 2)} | Desvio: R$ {fmt_br(desvio_total, 2)}", ncols)
    autosize(ws, ncols)
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _gerar_excel_nfe(proj):
    from openpyxl import Workbook
    from ..exportacao._estilo import celula, barra, cabecalho_tabela, autosize, fmt_br, COR_TITULO, CENTRO
    wb = Workbook()
    ws = wb.active
    ws.title = "NF-e"
    cols = ["NF-e", "Série", "Chave", "Emitente", "CNPJ", "Data", "Descrição", "Valor"]
    ncols = len(cols)
    barra(ws, 1, f"Notas Fiscais — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}", ncols)
    cabecalho_tabela(ws, 2, cols)
    r = 3
    total = 0
    for c in proj.get("compras", []):
        celula(ws, r, 1, c.get("nfe_numero", ""))
        celula(ws, r, 2, c.get("nfe_serie", ""))
        celula(ws, r, 3, c.get("nfe_chave", ""))
        celula(ws, r, 4, c.get("nfe_emitente", ""))
        celula(ws, r, 5, c.get("nfe_cnpj", ""))
        celula(ws, r, 6, (c.get("nfe_data_emissao") or "")[:10])
        celula(ws, r, 7, c.get("descricao", ""))
        celula(ws, r, 8, c.get("valor_total", 0))
        total += c.get("valor_total", 0)
        r += 1
    barra(ws, r, f"Total NF-e: R$ {fmt_br(total, 2)}", ncols)
    autosize(ws, ncols)
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _gerar_excel_blocos(proj):
    from openpyxl import Workbook
    from ..exportacao._estilo import celula, barra, cabecalho_tabela, autosize, fmt_br, COR_TITULO, COR_TOTAL, CENTRO
    wb = Workbook()
    ws = wb.active
    ws.title = "Por Bloco"
    cols = ["Bloco", "Orçado", "Realizado", "Desvio", "Desvio %"]
    ncols = len(cols)
    barra(ws, 1, f"Resumo por Bloco — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}", ncols)
    cabecalho_tabela(ws, 2, cols)
    blocos = {}
    for o in proj.get("orcamento", []):
        b = o.get("bloco", "Outros")
        blocos.setdefault(b, {"orcado": 0, "realizado": 0})
        blocos[b]["orcado"] += o.get("custo_total", 0)
    compras_por_orc = {}
    for c in proj.get("compras", []):
        oid = c.get("orcamento_item_id")
        if oid:
            compras_por_orc[oid] = compras_por_orc.get(oid, 0) + c.get("valor_total", 0)
    for o in proj.get("orcamento", []):
        b = o.get("bloco", "Outros")
        blocos[b]["realizado"] += compras_por_orc.get(o.get("id"), 0)
    sem_vinculo = sum(c.get("valor_total", 0) for c in proj.get("compras", []) if not c.get("orcamento_item_id"))
    if sem_vinculo:
        blocos.setdefault("Sem Vínculo", {"orcado": 0, "realizado": 0})
        blocos["Sem Vínculo"]["realizado"] += sem_vinculo
    r = 3
    t_orc = t_real = 0
    for bloco, vals in sorted(blocos.items()):
        orc = vals["orcado"]
        real = vals["realizado"]
        desvio = real - orc
        pct = (desvio / orc * 100) if orc else 0
        celula(ws, r, 1, bloco)
        celula(ws, r, 2, orc)
        celula(ws, r, 3, real)
        celula(ws, r, 4, desvio)
        celula(ws, r, 5, f"{pct:.1f}%")
        t_orc += orc
        t_real += real
        r += 1
    desvio_t = t_real - t_orc
    barra(ws, r, f"Total: Orçado R$ {fmt_br(t_orc, 2)} | Realizado R$ {fmt_br(t_real, 2)} | Desvio R$ {fmt_br(desvio_t, 2)}", ncols)
    autosize(ws, ncols)
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _gerar_excel_consolidado():
    from openpyxl import Workbook
    from ..exportacao._estilo import celula, barra, cabecalho_tabela, autosize, fmt_br, COR_TITULO, CENTRO
    wb = Workbook()
    ws = wb.active
    ws.title = "Consolidado"
    cols = ["Código", "Cliente", "Cidade", "Orçado", "Realizado", "Desvio", "Desvio %"]
    ncols = len(cols)
    barra(ws, 1, "Consolidado — Todos os Projetos", ncols)
    cabecalho_tabela(ws, 2, cols)
    projetos = compras_manager.listar_projetos()
    r = 3
    t_orc = t_real = 0
    for p in projetos:
        orc = p.get("custo_total", 0)
        real = p.get("_realizado_total", 0)
        desvio = real - orc
        pct = (desvio / orc * 100) if orc else 0
        celula(ws, r, 1, p.get("codigo_projeto", ""))
        celula(ws, r, 2, p.get("cliente", ""))
        celula(ws, r, 3, p.get("cidade", ""))
        celula(ws, r, 4, orc)
        celula(ws, r, 5, real)
        celula(ws, r, 6, desvio)
        celula(ws, r, 7, f"{pct:.1f}%")
        t_orc += orc
        t_real += real
        r += 1
    desvio_t = t_real - t_orc
    barra(ws, r, f"Total: Orçado R$ {fmt_br(t_orc, 2)} | Realizado R$ {fmt_br(t_real, 2)} | Desvio R$ {fmt_br(desvio_t, 2)}", ncols)
    autosize(ws, ncols)
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


@router.get("/projeto/{proj_id}/relatorio/{tipo}")
def relatorio_projeto(proj_id: int, tipo: str):
    proj = compras_manager.obter_projeto(proj_id)
    if not proj:
        return {"ok": False, "erro": "Projeto não encontrado."}
    geradores = {
        "orcamento": _gerar_excel_orcamento,
        "compras": _gerar_excel_compras,
        "comparativo": _gerar_excel_comparativo,
        "nfe": _gerar_excel_nfe,
        "blocos": _gerar_excel_blocos,
    }
    fn = geradores.get(tipo)
    if not fn:
        return {"ok": False, "erro": f"Tipo inválido. Válidos: {list(geradores.keys())}"}
    buf = fn(proj)
    nome = f"{proj.get('codigo_projeto', 'projeto')}_{tipo}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.get("/relatorio/consolidado")
def relatorio_consolidado():
    buf = _gerar_excel_consolidado()
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="consolidado_compras.xlsx"'},
    )


@router.get("/projeto/{proj_id}/relatorio-html/{tipo}")
def relatorio_html(proj_id: int, tipo: str):
    proj = compras_manager.obter_projeto(proj_id)
    if not proj:
        return {"ok": False, "erro": "Projeto não encontrado."}
    if tipo == "orcamento":
        return _html_orcamento(proj)
    elif tipo == "compras":
        return _html_compras(proj)
    elif tipo == "comparativo":
        return _html_comparativo(proj)
    return {"ok": False, "erro": "Tipo inválido."}


def _html_tabela(titulo, colunas, linhas, rodape=""):
    html = f'<h2 style="font-family:Arial;margin:0 0 8px">{titulo}</h2>'
    html += '<table style="border-collapse:collapse;width:100%;font-family:Arial;font-size:11px">'
    html += '<thead><tr>'
    for c in colunas:
        html += f'<th style="background:#374151;color:#fff;padding:4px 8px;border:1px solid #d1d5db;text-align:center">{c}</th>'
    html += '</tr></thead><tbody>'
    for linha in linhas:
        html += '<tr>'
        for val in linha:
            html += f'<td style="padding:3px 6px;border:1px solid #d1d5db;text-align:center">{val}</td>'
        html += '</tr>'
    html += '</tbody></table>'
    if rodape:
        html += f'<p style="font-family:Arial;font-size:11px;margin-top:8px;font-weight:bold">{rodape}</p>'
    return {"html": html}


def _fmt_br(v):
    if v is None:
        return "—"
    return f"R$ {v:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")


def _html_orcamento(proj):
    linhas = []
    total = 0
    for o in proj.get("orcamento", []):
        ct = o.get("custo_total", 0)
        linhas.append([o.get("bloco", ""), o.get("descricao", ""), o.get("fabricante", ""),
                       o.get("quantidade", 0), _fmt_br(o.get("custo_unitario", 0)), _fmt_br(ct)])
        total += ct
    return _html_tabela(
        f"Orçamento — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}",
        ["Bloco", "Descrição", "Fabricante", "Qtd", "Custo Unit.", "Custo Total"],
        linhas, f"Total Orçado: {_fmt_br(total)}")


def _html_compras(proj):
    linhas = []
    total = 0
    for c in proj.get("compras", []):
        vt = c.get("valor_total", 0)
        linhas.append([c.get("nfe_numero", ""), c.get("nfe_emitente", ""), c.get("descricao", ""),
                       c.get("quantidade", 0), _fmt_br(c.get("valor_unitario", 0)), _fmt_br(vt),
                       (c.get("nfe_data_emissao") or "")[:10]])
        total += vt
    return _html_tabela(
        f"Compras — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}",
        ["NF-e", "Emitente", "Descrição", "Qtd", "Valor Unit.", "Valor Total", "Data"],
        linhas, f"Total Realizado: {_fmt_br(total)}")


def _html_comparativo(proj):
    compras_por_orc = {}
    for c in proj.get("compras", []):
        oid = c.get("orcamento_item_id")
        if oid:
            compras_por_orc[oid] = compras_por_orc.get(oid, 0) + c.get("valor_total", 0)
    linhas = []
    t_orc = t_real = 0
    for o in proj.get("orcamento", []):
        orc = o.get("custo_total", 0)
        real = compras_por_orc.get(o.get("id"), 0)
        desvio = real - orc
        pct = f"{(desvio / orc * 100):.1f}%" if orc else "—"
        linhas.append([o.get("bloco", ""), o.get("descricao", ""), _fmt_br(orc), _fmt_br(real), _fmt_br(desvio), pct])
        t_orc += orc
        t_real += real
    return _html_tabela(
        f"Comparativo — {proj.get('codigo_projeto', '')} — {proj.get('cliente', '')}",
        ["Bloco", "Descrição", "Orçado", "Realizado", "Desvio", "Desvio %"],
        linhas, f"Total: Orçado {_fmt_br(t_orc)} | Realizado {_fmt_br(t_real)} | Desvio {_fmt_br(t_real - t_orc)}")
