import json
import re
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload
from .. import models as m
from ..database import get_db
from ..utils import model_to_dict, chave_ordem_camara
from ..calc_service import calcular_camara_simples_seguro as calcular_camara_simples, _modelo_para_calculo, _tensao_incompativel
from ..calculos import forcador as fc
from .. import id_comercial as idc
from . import _bloqueio_projeto as bp
from . import _bloqueio_fechada as bf

router = APIRouter(prefix="/api/camaras-simples", tags=["camaras-simples"])

CAMPOS_BASICOS = {"sistema_id", "nome", "linha_succao", "linha_eletrica", "tabela02_id", "area",
                   "largura", "comprimento",
                   "pedireito", "temp_interna", "fator_seguranca", "tempo_func_compressores",
                   "num_portas", "porta_largura", "porta_altura",
                   "utilizar_valv_reg_pressao", "dt_evaporacao_desejado",
                   "qtd_luminarias", "tipo_ambiente_lumino_id", "modelo_luminaria_id",
                   "horas_iluminacao_carga", "potencia_luminaria_texto", "modelo_luminaria_texto"}


def _autocalcular_area(obj):
    """Área vira automática (Largura x Comprimento) sempre que os 2 estiverem preenchidos —
    aprovado 2026-08-08 (Estudo Luminotécnico). Câmara antiga só com area manual (sem
    largura/comprimento) mantém o valor como está."""
    if obj.largura and obj.comprimento:
        obj.area = round(obj.largura * obj.comprimento, 2)


def _codigo(camara: m.CamaraSimples) -> str:
    prefixo = (camara.sistema.nome[:3].upper() if camara.sistema and camara.sistema.nome else "???")
    return f"{prefixo}{camara.linha_succao or '?'}{camara.linha_eletrica or '?'}"


@router.get("")
def listar(sistema_id: int = None, projeto_id: int = None, db: Session = Depends(get_db)):
    q = db.query(m.CamaraSimples).options(
        selectinload(m.CamaraSimples.sistema),
        selectinload(m.CamaraSimples.forcadores))
    if sistema_id:
        q = q.filter_by(sistema_id=sistema_id)
    if projeto_id:
        q = q.join(m.SistemaRefrigeracao).filter(m.SistemaRefrigeracao.projeto_id == projeto_id)
    camaras = sorted(q.all(), key=lambda c: chave_ordem_camara(
        c.sistema.nome if c.sistema else "", c.linha_succao, c.linha_eletrica))
    return [{**model_to_dict(c), "codigo": _codigo(c), "calculo": calcular_camara_simples(db, c)} for c in camaras]


@router.post("")
def criar(payload: dict = Body(...), db: Session = Depends(get_db)):
    dados = {k: v for k, v in payload.items() if k in CAMPOS_BASICOS}
    if dados.get("sistema_id"):
        bp.verificar_projeto_da(db.get(m.SistemaRefrigeracao, dados["sistema_id"]))
    obj = m.CamaraSimples(**dados)
    _autocalcular_area(obj)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return model_to_dict(obj)


@router.get("/{camara_id}")
def obter(camara_id: int, db: Session = Depends(get_db)):
    obj = db.get(m.CamaraSimples, camara_id)
    if not obj:
        raise HTTPException(404, "Câmara não encontrada")
    return {**model_to_dict(obj), "codigo": _codigo(obj), "calculo": calcular_camara_simples(db, obj)}


@router.put("/{camara_id}")
def atualizar(camara_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    obj = db.get(m.CamaraSimples, camara_id)
    if not obj:
        raise HTTPException(404, "Câmara não encontrada")
    bp.verificar_projeto_da(obj)
    bf.verificar_entidade_aberta(obj)
    for k, v in payload.items():
        if k in CAMPOS_BASICOS:
            setattr(obj, k, v)
    _autocalcular_area(obj)
    # Salvar uma câmara vinculada é o sinal de que o usuário revisou os lançamentos dessa câmara
    # à luz da configuração atual do sistema — limpa o alerta "revisar lançamentos" (Tela 1).
    if obj.sistema and obj.sistema.precisa_revisar:
        obj.sistema.precisa_revisar = False
    db.commit()
    db.refresh(obj)
    return {**model_to_dict(obj), "codigo": _codigo(obj), "calculo": calcular_camara_simples(db, obj)}


@router.delete("/{camara_id}")
def excluir(camara_id: int, db: Session = Depends(get_db)):
    obj = db.get(m.CamaraSimples, camara_id)
    if not obj:
        raise HTTPException(404, "Câmara não encontrada")
    bp.verificar_projeto_da(obj)
    bf.verificar_entidade_aberta(obj)
    db.delete(obj)
    db.commit()
    return {"ok": True}


@router.post("/{camara_id}/editar")
def abrir_edicao(camara_id: int, db: Session = Depends(get_db)):
    obj = db.get(m.CamaraSimples, camara_id)
    if not obj:
        raise HTTPException(404, "Câmara não encontrada")
    bp.verificar_projeto_da(obj)
    bf.editar_entidade(db, obj)
    return {**model_to_dict(obj), "codigo": _codigo(obj), "calculo": calcular_camara_simples(db, obj)}


@router.post("/{camara_id}/salvar")
def fechar_entidade(camara_id: int, db: Session = Depends(get_db)):
    obj = db.get(m.CamaraSimples, camara_id)
    if not obj:
        raise HTTPException(404, "Câmara não encontrada")
    bp.verificar_projeto_da(obj)
    calculo = calcular_camara_simples(db, obj)
    bf.salvar_entidade(db, obj, snapshot=calculo, nome_model="CamaraSimples")
    return {**model_to_dict(obj), "codigo": _codigo(obj), "calculo": calculo}


@router.post("/{camara_id}/duplicar")
def duplicar(camara_id: int, db: Session = Depends(get_db)):
    """Copia dados de dimensionamento (campos básicos + forçadores + válvulas)."""
    orig = db.get(m.CamaraSimples, camara_id)
    if not orig:
        raise HTTPException(404, "Câmara não encontrada")
    bp.verificar_projeto_da(orig)
    dados = {campo: getattr(orig, campo) for campo in CAMPOS_BASICOS}
    dados["nome"] = f"{orig.nome} (cópia)" if orig.nome else "(cópia)"
    nova = m.CamaraSimples(**dados)
    db.add(nova)
    db.flush()
    for f in orig.forcadores:
        nf = m.ForcadorSelecaoSimples(
            camara_id=nova.id, fabricante_id=f.fabricante_id, linha_id=f.linha_id,
            folga_desejada=f.folga_desejada, considerado=f.considerado,
            quantidade=f.quantidade, tipo_degelo=f.tipo_degelo,
            nomenclatura_selecionada=f.nomenclatura_selecionada,
            codigo_curto=f.codigo_curto)
        db.add(nf)
        db.flush()
        for v in f.valvulas:
            db.add(m.ValvulaSelecaoSimples(
                forcador_selecao_id=nf.id, fabricante=v.fabricante,
                tipo_expansao=v.tipo_expansao, modelo_selecao=v.modelo_selecao,
                carga_abertura_pct=v.carga_abertura_pct,
                conexao_entrada=v.conexao_entrada, conexao_saida=v.conexao_saida,
                folga_desejada=v.folga_desejada, considerado=v.considerado,
                capacidade_unit_kcal_h=v.capacidade_unit_kcal_h,
                orificio=v.orificio, tensao=v.tensao,
                tipo_motor=v.tipo_motor, controlador=v.controlador))
    db.commit()
    db.refresh(nova)
    return {**model_to_dict(nova), "codigo": _codigo(nova)}


def _provisionar_valvula(db: Session, camara: m.CamaraSimples, forcador: m.ForcadorSelecaoSimples):
    """Toda linha de forçador ganha 1 válvula própria — Fabricante e Tipo de Expansão vêm do
    Sistema (Tela 1: Fabricante Válvula / Válvula de Expansão), não são perguntados de novo aqui.
    Os campos de resultado (Modelo/Carga%/Conexões) ficam em branco até importação ou edição manual."""
    sistema = camara.sistema
    tipo_expansao_nome = (idc.nome_por_codigo(db, sistema.tipo_expansao) if sistema and sistema.tipo_expansao else None)
    db.add(m.ValvulaSelecaoSimples(
        forcador_selecao_id=forcador.id, considerado=True,
        fabricante=(idc.nome_por_codigo(db, sistema.fabricante_valvula_expansao) if sistema and sistema.fabricante_valvula_expansao else sistema.fabricante_valvula if sistema else None) or "—",
        tipo_expansao=tipo_expansao_nome or "Eletrônica",
    ))


@router.post("/{camara_id}/forcadores")
def add_forcador(camara_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    camara = db.get(m.CamaraSimples, camara_id)
    bp.verificar_projeto_da(camara)
    bf.verificar_entidade_aberta(camara)
    existentes = db.query(m.ForcadorSelecaoSimples).filter_by(camara_id=camara_id).count()
    if existentes >= 5:
        raise HTTPException(400, "Máximo de 5 linhas de comparação")
    obj = m.ForcadorSelecaoSimples(camara_id=camara_id, fabricante_id=payload["fabricante_id"],
                                    linha_id=payload["linha_id"], folga_desejada=payload.get("folga_desejada", 10),
                                    quantidade=payload.get("quantidade", 1), tipo_degelo=payload.get("tipo_degelo"),
                                    considerado=existentes == 0, codigo_curto=f"F{existentes + 1}")
    db.add(obj)
    db.flush()
    camara = db.get(m.CamaraSimples, camara_id)
    _provisionar_valvula(db, camara, obj)
    db.commit()
    db.refresh(obj)
    return model_to_dict(obj)


def _operacao_compativel(op_sugerida, classificacao):
    if not op_sugerida:
        return False
    if op_sugerida.startswith("Todos"):
        return classificacao != "Cong. Rápido"
    return f"Sistema {classificacao}" in op_sugerida


def _degelo_compativel(tipo_degelo_linha, tipo_selecionado):
    if not tipo_degelo_linha or not tipo_selecionado:
        return False
    if tipo_degelo_linha == "Todos":
        return True
    return tipo_selecionado in tipo_degelo_linha


def _classificacao_por_temp(db, temp_evap):
    cls_rows = db.query(m.ClassificacaoSistemaCompressor).all()
    for c in cls_rows:
        if (c.temp_evap_sistema_min is not None and c.temp_evap_sistema_max is not None
                and temp_evap >= c.temp_evap_sistema_min and temp_evap <= c.temp_evap_sistema_max):
            return re.sub(r'^Sistema (de )?', '', c.tipo)
    return None


@router.post("/{camara_id}/forcadores/auto-selecao")
def add_forcador_auto(camara_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    camara = db.get(m.CamaraSimples, camara_id)
    bp.verificar_projeto_da(camara)
    bf.verificar_entidade_aberta(camara)
    existentes = db.query(m.ForcadorSelecaoSimples).filter_by(camara_id=camara_id).count()
    if existentes >= 5:
        raise HTTPException(400, "Máximo de 5 linhas de comparação")
    if not camara.calculo_snapshot_json:
        raise HTTPException(400, "Atualize o cálculo da câmara antes da seleção automática.")
    snapshot = json.loads(camara.calculo_snapshot_json)
    sistema = db.get(m.SistemaRefrigeracao, camara.sistema_id)
    if not sistema:
        raise HTTPException(400, "Sistema não encontrado.")
    fabricante_id = payload["fabricante_id"]
    tipo_degelo = payload["tipo_degelo"]
    quantidade = payload.get("quantidade", 1)
    folga_desejada = payload.get("folga_desejada", 10)
    if camara.utilizar_valv_reg_pressao == "Sim" and camara.dt_evaporacao_desejado:
        temp_evap = (camara.temp_interna or 0) - camara.dt_evaporacao_desejado
        dt_camara = camara.dt_evaporacao_desejado
        classificacao = _classificacao_por_temp(db, temp_evap) or sistema.classificacao
    else:
        temp_evap = sistema.temp_evaporacao
        dt_camara = snapshot.get("dt_camara") or ((camara.temp_interna or 0) - (sistema.temp_evaporacao or 0))
        classificacao = sistema.classificacao
    if not classificacao:
        raise HTTPException(400, "Classificação do sistema não definida.")
    cap_req = snapshot.get("capacidade_requerida", 0)
    cap_req_unitaria = cap_req / quantidade if quantidade > 0 else cap_req
    gas_nome = idc.gas_nome(db, sistema.gas_refrigerante) if sistema.gas_refrigerante else None
    projeto = db.get(m.Projeto, sistema.projeto_id)
    tensao_comando = projeto.tensao_comando if projeto else None
    linhas = (db.query(m.LinhaForcador)
              .filter_by(fabricante_id=fabricante_id, ativo_comercial=True)
              .all())
    por_operacao = [l for l in linhas if _operacao_compativel(l.operacao_sugerida, classificacao)]
    por_degelo = [l for l in por_operacao if _degelo_compativel(l.tipo_degelo_linha, tipo_degelo)]
    linhas = [l for l in por_degelo
              if not l.pdl_referencia_m or not camara.pedireito or camara.pedireito <= l.pdl_referencia_m]
    if not linhas:
        motivos = []
        if not por_operacao:
            motivos.append(f"nenhuma linha atende a classificação '{classificacao}'")
        elif not por_degelo:
            motivos.append(f"nenhuma linha compatível com degelo '{tipo_degelo}' para classificação '{classificacao}'")
        else:
            pdl = camara.pedireito or 0
            nomes = ", ".join(l.nome for l in por_degelo)
            motivos.append(f"linha(s) compatível(eis) ({nomes}) possuem PDL máximo inferior ao pé-direito da câmara ({pdl}m)")
        raise HTTPException(404, "Nenhuma linha compatível: " + "; ".join(motivos))
    candidatos = []
    for linha in linhas:
        modelos_calc = [_modelo_para_calculo(md) for md in linha.modelos
                        if not _tensao_incompativel(md, tensao_comando)]
        if not modelos_calc:
            continue
        fator_gas_obj = None
        if gas_nome:
            fator_gas_obj = (db.query(m.FatorCorrecaoGasForcador)
                              .filter_by(linha_id=linha.id, gas=gas_nome).first())
        fatores = [fator_gas_obj.fator] if fator_gas_obj and fator_gas_obj.fator else None
        escolhido = fc.selecionar_modelo(modelos_calc, temp_evap, dt_camara, cap_req_unitaria,
                                          folga_desejada, fatores_correcao=fatores)
        if escolhido:
            candidatos.append({"linha": linha, "modelo": escolhido})
    if not candidatos:
        raise HTTPException(404, "Nenhum modelo encontrado nas linhas compatíveis.")
    atendem = [c for c in candidatos if c["modelo"]["folga_real"] >= folga_desejada]
    if atendem:
        vencedor = min(atendem, key=lambda c: c["modelo"].get("diametro_ventilador_mm") or 99999)
    else:
        vencedor = max(candidatos, key=lambda c: c["modelo"]["capacidade_corrigida"])
    obj = m.ForcadorSelecaoSimples(
        camara_id=camara_id, fabricante_id=fabricante_id,
        linha_id=vencedor["linha"].id, folga_desejada=folga_desejada,
        quantidade=quantidade, tipo_degelo=tipo_degelo,
        considerado=existentes == 0, codigo_curto=f"F{existentes + 1}")
    db.add(obj)
    db.flush()
    camara = db.get(m.CamaraSimples, camara_id)
    _provisionar_valvula(db, camara, obj)
    db.commit()
    db.refresh(obj)
    return model_to_dict(obj)


@router.put("/{camara_id}/forcadores/{item_id}")
def upd_forcador(camara_id: int, item_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    obj = db.get(m.ForcadorSelecaoSimples, item_id)
    if not obj:
        raise HTTPException(404, "Não encontrado")
    camara = db.get(m.CamaraSimples, camara_id)
    bp.verificar_projeto_da(camara)
    bf.verificar_entidade_aberta(camara)
    if "folga_desejada" in payload:
        obj.folga_desejada = payload["folga_desejada"]
    if "quantidade" in payload:
        obj.quantidade = payload["quantidade"] or 1
    if "tipo_degelo" in payload:
        obj.tipo_degelo = payload["tipo_degelo"]
    if "nomenclatura_selecionada" in payload:
        obj.nomenclatura_selecionada = json.dumps(payload["nomenclatura_selecionada"] or {})
    if payload.get("considerado"):
        for row in db.query(m.ForcadorSelecaoSimples).filter_by(camara_id=camara_id).all():
            row.considerado = (row.id == item_id)
    db.commit()
    return {"ok": True}


@router.delete("/{camara_id}/forcadores/{item_id}")
def remove_forcador(camara_id: int, item_id: int, db: Session = Depends(get_db)):
    obj = db.get(m.ForcadorSelecaoSimples, item_id)
    if obj:
        camara = db.get(m.CamaraSimples, camara_id)
        bp.verificar_projeto_da(camara)
        bf.verificar_entidade_aberta(camara)
        era_considerado = obj.considerado
        db.delete(obj)
        db.commit()
        if era_considerado:
            sobrou = db.query(m.ForcadorSelecaoSimples).filter_by(camara_id=camara_id).first()
            if sobrou:
                sobrou.considerado = True
                db.commit()
    return {"ok": True}


@router.post("/{camara_id}/forcadores/{forcador_id}/valvulas")
def add_valvula(camara_id: int, forcador_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    camara = db.get(m.CamaraSimples, camara_id)
    bp.verificar_projeto_da(camara)
    bf.verificar_entidade_aberta(camara)
    if db.query(m.ValvulaSelecaoSimples).filter_by(forcador_selecao_id=forcador_id).count() >= 5:
        raise HTTPException(400, "Máximo de 5 linhas de comparação")
    primeira = db.query(m.ValvulaSelecaoSimples).filter_by(forcador_selecao_id=forcador_id).count() == 0
    obj = m.ValvulaSelecaoSimples(forcador_selecao_id=forcador_id, fabricante=payload["fabricante"],
                                   tipo_expansao=payload["tipo_expansao"],
                                   modelo_selecao=payload.get("modelo_selecao"),
                                   carga_abertura_pct=payload.get("carga_abertura_pct"),
                                   conexao_entrada=payload.get("conexao_entrada"),
                                   conexao_saida=payload.get("conexao_saida"),
                                   folga_desejada=payload.get("folga_desejada", 10), considerado=primeira)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return model_to_dict(obj)


@router.put("/valvulas/{item_id}")
def upd_valvula(item_id: int, payload: dict = Body(...), db: Session = Depends(get_db)):
    obj = db.get(m.ValvulaSelecaoSimples, item_id)
    if not obj:
        raise HTTPException(404, "Não encontrado")
    forcador = db.get(m.ForcadorSelecaoSimples, obj.forcador_selecao_id)
    camara = db.get(m.CamaraSimples, forcador.camara_id) if forcador else None
    bp.verificar_projeto_da(camara)
    if camara:
        bf.verificar_entidade_aberta(camara)
    for campo in ("folga_desejada", "modelo_selecao", "carga_abertura_pct", "conexao_entrada", "conexao_saida",
                  "capacidade_unit_kcal_h", "orificio", "tensao", "tipo_motor", "controlador"):
        if campo in payload:
            setattr(obj, campo, payload[campo])
    if payload.get("considerado"):
        for row in db.query(m.ValvulaSelecaoSimples).filter_by(forcador_selecao_id=obj.forcador_selecao_id).all():
            row.considerado = (row.id == item_id)
    db.commit()
    return {"ok": True}


@router.delete("/valvulas/{item_id}")
def remove_valvula(item_id: int, db: Session = Depends(get_db)):
    obj = db.get(m.ValvulaSelecaoSimples, item_id)
    if obj:
        forcador = db.get(m.ForcadorSelecaoSimples, obj.forcador_selecao_id)
        camara = db.get(m.CamaraSimples, forcador.camara_id) if forcador else None
        bp.verificar_projeto_da(camara)
        if camara:
            bf.verificar_entidade_aberta(camara)
        era_considerado = obj.considerado
        forcador_id = obj.forcador_selecao_id
        db.delete(obj)
        db.commit()
        if era_considerado:
            sobrou = db.query(m.ValvulaSelecaoSimples).filter_by(forcador_selecao_id=forcador_id).first()
            if sobrou:
                sobrou.considerado = True
                db.commit()
    return {"ok": True}
