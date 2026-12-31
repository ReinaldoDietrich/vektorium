# -*- coding: utf-8 -*-
"""SE-258 — Router do Painel Comercial."""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional

from ..database import get_db
from ..painel_comercial_manager import painel_manager, STATUS_VALIDOS

router = APIRouter(prefix="/api/painel-comercial", tags=["painel-comercial"])


class ConfigurarPastaBody(BaseModel):
    pasta: str


class AtualizarStatusBody(BaseModel):
    status: str
    motivo_perda: Optional[str] = None
    # SE-316: identificar qual revisão foi aceita pelo cliente ao fechar a proposta
    versao_id: Optional[int] = None


class AtualizarRegistroBody(BaseModel):
    observacoes: Optional[str] = None
    desconto_pct: Optional[float] = None
    vendedor_principal: Optional[str] = None


class ComentarioBody(BaseModel):
    comentario: str


@router.get("/status")
def get_status():
    return painel_manager.status()


@router.post("/configurar-pasta")
def configurar_pasta(body: ConfigurarPastaBody):
    try:
        painel_manager.configurar_pasta(body.pasta)
        return {"ok": True, **painel_manager.status()}
    except Exception as e:
        return {"ok": False, "erro": str(e)}


@router.post("/abrir")
def abrir_painel():
    ok = painel_manager.abrir()
    return {"ok": ok, **painel_manager.status()}


@router.get("/registros")
def listar_registros(
    status: Optional[str] = Query(None),
    vendedor: Optional[str] = Query(None),
    dias: Optional[int] = Query(None),
):
    return painel_manager.listar_registros(status=status, vendedor=vendedor, dias=dias)


@router.get("/registro/{reg_id}")
def obter_registro(reg_id: int):
    reg = painel_manager.obter_registro(reg_id)
    if not reg:
        return {"ok": False, "erro": "Registro não encontrado."}
    return reg


@router.put("/registro/{reg_id}/status")
def atualizar_status(reg_id: int, body: AtualizarStatusBody):
    if body.status not in STATUS_VALIDOS:
        return {"ok": False, "erro": f"Status inválido. Válidos: {STATUS_VALIDOS}"}
    reg = painel_manager.atualizar_status(reg_id, body.status, body.motivo_perda, body.versao_id)
    if not reg:
        return {"ok": False, "erro": "Registro não encontrado."}
    return reg


@router.put("/registro/{reg_id}")
def atualizar_registro(reg_id: int, body: AtualizarRegistroBody):
    campos = {}
    if body.observacoes is not None:
        campos["observacoes"] = body.observacoes
    if body.desconto_pct is not None:
        campos["desconto_pct"] = body.desconto_pct
    if body.vendedor_principal is not None:
        campos["vendedor_principal"] = body.vendedor_principal
    reg = painel_manager.atualizar_registro(reg_id, campos)
    if not reg:
        return {"ok": False, "erro": "Registro não encontrado."}
    return reg


@router.delete("/registro/{reg_id}")
def excluir_registro(reg_id: int):
    ok = painel_manager.excluir_registro(reg_id)
    if not ok:
        return {"ok": False, "erro": "Registro não encontrado."}
    return {"ok": True}


@router.get("/dashboard")
def dashboard():
    return painel_manager.dados_dashboard()


@router.get("/status-validos")
def status_validos():
    return STATUS_VALIDOS


@router.post("/versao/{versao_id}/comentario")
def adicionar_comentario(versao_id: int, body: ComentarioBody):
    painel_manager.adicionar_comentario(versao_id, body.comentario)
    return {"ok": True}


# SE-316E: atualizar valores da última versão do registro com dados atuais do projeto
@router.post("/registro/{reg_id}/atualizar-valores")
def atualizar_valores(reg_id: int, db: Session = Depends(get_db)):
    result = painel_manager.atualizar_valores_registro(db, reg_id)
    if not result:
        return {"ok": False, "erro": "Registro não encontrado."}
    return result


# SE-316E: excluir versão individual — permite remover revisões duplicadas
@router.delete("/versao/{versao_id}")
def excluir_versao(versao_id: int):
    return painel_manager.excluir_versao(versao_id)
