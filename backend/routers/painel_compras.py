# -*- coding: utf-8 -*-
"""SE-267 — Router do Painel de Compras."""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from typing import Optional

from ..painel_compras_manager import compras_manager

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
