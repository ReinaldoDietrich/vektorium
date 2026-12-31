# -*- coding: utf-8 -*-
"""Motor de cálculo da Composição de Preço (ver "Documentos de Criação/Tabela Composição
Preço.xlsx" — planilha-exemplo — e o escopo aprovado na conversa).

Fórmula de preço de venda = MARKUP DIVISOR (literatura de formação de preço de venda, não o
markup multiplicador ingênuo): Preço = Custo / (1 - %despesas_variaveis - %margem_desejada).
Aqui: %despesas_variaveis = Impostos% + Comissão%, %margem_desejada = Margem de Contribuição%.

Por item (linha da Composição de Preço):
    G (Custo Total)              = D (Quantidade) x F (Custo Unitário)
    TOTAL% do fator               = pct_impostos + pct_comissao + pct_margem
    H (Fator de Venda)            = 1 / (1 - TOTAL%)
    I (Margem Contribuição R$)    = G x pct_margem
    J (Impostos R$)               = G x pct_impostos
    K (Comissões R$)              = G x pct_comissao
    L (Valor unit. venda)         = F x H
    M (Valor total venda)         = G x H
    N (Valor c/ Margem Negociação)= M x (1 + margem_negociacao_projeto)

Resumo: agrupado por bloco (fixo, ver BLOCOS_COMPOSICAO) e, dentro de cada bloco, por Centro de
Custo — subtotal por bloco + Total Geral.

Comissão REAL do vendedor (distinta da "Comissões R$" por item, que é só previsão embutida no
preço): Comissao_vendedor = percentual_do_vendedor_no_projeto x N_total_geral.

DRE do projeto (estrutura padrão de DRE simplificada, nível de projeto):
    Receita Bruta de Vendas          = N_total_geral
    (-) Impostos sobre Vendas        = J_total_geral
    (=) Receita Líquida
    (-) Custo dos Materiais/Serviços = G_total_geral
    (=) Lucro Bruto
    (-) Comissões (reais, por vendedor)
    (=) Resultado do Projeto
"""
import datetime
import json
import re
from sqlalchemy.orm import Session
from . import models as m

BLOCOS_COMPOSICAO = [
    "Equipamentos",
    "Materiais Mecânicos",
    "Materiais Elétricos",
    "Painéis Térmicos",
    "Mão de Obra",
    "Outros Serviços/ Materiais",
    "Fretes e Transporte Vertical",
    "Comissões por Indicação de Negócio",
]

# Bloco especial, gerado 100% automático (ver sincronizar_comissoes_indicacao) — nunca recebe
# item do mestre (ItemComposicaoMestre) nem entra na Lista de Materiais e Equipamentos (não é
# material/equipamento, é receita de comissão).
BLOCO_COMISSOES_INDICACAO = "Comissões por Indicação de Negócio"


def _eh_fator_comissao(fator) -> bool:
    """Verifica se o tipo do fator é "Comissão" (case-insensitive)."""
    return bool(fator) and (fator.tipo or "").strip().lower() == "comissão"


def _resolver_impostos_pct(fator, empresa: "m.EmpresaFaturamento | None") -> float:
    """SE-202: impostos derivados da empresa pelo tipo do fator."""
    if not fator or not empresa:
        return 0.0
    tipo = (fator.tipo or "").strip().upper()
    if tipo in ("VENDAS", "PEÇAS", "REVENDA"):
        return empresa.pct_imposto_vendas or 0
    if tipo in ("SERVIÇOS",):
        return empresa.pct_imposto_servicos or 0
    return 0.0


class _EmpresaSnap:
    """Objeto leve com os campos de imposto necessários para calcular_item,
    alimentado pelo snapshot do projeto (SE-239)."""
    __slots__ = ("pct_imposto_vendas", "pct_imposto_servicos")
    def __init__(self, vendas: float, servicos: float):
        self.pct_imposto_vendas = vendas
        self.pct_imposto_servicos = servicos


def _empresa_ou_snap(db, projeto: "m.Projeto") -> "_EmpresaSnap | None":
    """Retorna impostos do snapshot do projeto se já preenchido; senão lê da empresa
    vinculada, preenche o snapshot e retorna. Se sem empresa, retorna None."""
    if projeto.pct_imposto_vendas_snap is not None:
        return _EmpresaSnap(projeto.pct_imposto_vendas_snap,
                            projeto.pct_imposto_servicos_snap or 0)
    empresa = db.get(m.EmpresaFaturamento, projeto.empresa_id) if projeto.empresa_id else None
    if not empresa:
        return None
    projeto.pct_imposto_vendas_snap = empresa.pct_imposto_vendas or 0
    projeto.pct_imposto_servicos_snap = empresa.pct_imposto_servicos or 0
    db.commit()
    return _EmpresaSnap(projeto.pct_imposto_vendas_snap,
                        projeto.pct_imposto_servicos_snap)


def _fator_percentuais(fator, empresa: "m.EmpresaFaturamento | None" = None,
                        soma_comissao: float = 0.0):
    """Retorna (impostos_pct, comissao_pct, margem_pct, fator_venda).
    SE-202: impostos vêm da empresa (por tipo do fator), comissão vem da soma dos vendedores."""
    if not fator:
        return 0.0, 0.0, 0.0, 1.0
    impostos = _resolver_impostos_pct(fator, empresa)
    comissao = soma_comissao if getattr(fator, 'aplica_comissao', True) is not False else 0.0
    margem = fator.pct_margem or 0
    total = impostos + comissao + margem
    fator_venda = 1 / (1 - total) if total < 1 else None
    return impostos, comissao, margem, fator_venda


def _mapear_fator_global_para_projeto(db: Session, projeto_id: int, fator_global_id: int) -> int | None:
    """Mapeia um fator_id da tabela global para o equivalente na tabela do projeto (por código).
    Se não existir, cria uma cópia."""
    if not fator_global_id:
        return None
    fg = db.get(m.FatorVenda, fator_global_id)
    if not fg:
        return None
    fp = (db.query(m.FatorVendaProjeto)
          .filter_by(projeto_id=projeto_id, codigo=fg.codigo).first())
    if fp:
        return fp.id
    fp = m.FatorVendaProjeto(
        projeto_id=projeto_id, codigo=fg.codigo, tipo=fg.tipo,
        descricao=fg.descricao, pct_margem=fg.pct_margem,
        tipo_faturamento=fg.tipo_faturamento, ordem=fg.ordem,
        aplica_comissao=fg.aplica_comissao if fg.aplica_comissao is not None else True)
    db.add(fp)
    db.flush()
    return fp.id


def calcular_item(item: "m.ComposicaoPrecoItem", margem_negociacao_pct: float,
                   empresa: "m.EmpresaFaturamento | None" = None,
                   soma_comissao: float = 0.0) -> dict:
    """Calcula as colunas F-N de UM item. SE-202: impostos derivados da empresa, comissão da
    soma dos vendedores do projeto."""
    qtd = item.quantidade or 0
    custo_unit = item.custo_unitario or 0
    custo_total = qtd * custo_unit
    repasse = item.bloco != BLOCO_COMISSOES_INDICACAO and _eh_fator_comissao(item.fator)
    faturamento_direto = bool(item.fator) and (item.fator.tipo_faturamento or "") == "Direto"
    if repasse or faturamento_direto:
        fator_venda = 1.0
        margem_r = impostos_r = comissao_r = 0.0
        valor_unit_venda = custo_unit
        valor_total_venda = custo_total
        valor_c_negociacao = custo_total
    elif item.bloco == BLOCO_COMISSOES_INDICACAO:
        _snap = {}
        if item.calculo_snapshot_json:
            try:
                _snap = json.loads(item.calculo_snapshot_json)
            except Exception:
                pass
        ft1_margem_pct = _snap.get("ft1_pct_margem", 0)
        ft1_comissao_pct = _snap.get("ft1_pct_comissao", 0)
        impostos_pct = _resolver_impostos_pct(item.fator, empresa) if item.fator else 0
        equip_total = custo_total
        margem_r = equip_total * ft1_margem_pct
        comissao_r = equip_total * ft1_comissao_pct
        net = margem_r + comissao_r
        denom_c = 1 - impostos_pct
        vlr = net / denom_c if denom_c > 0 else net
        impostos_r = vlr * impostos_pct
        fator_venda = 1.0
        custo_unit = 0
        custo_total = 0
        valor_unit_venda = vlr
        valor_total_venda = vlr
        valor_c_negociacao = vlr
    else:
        impostos_pct, comissao_pct, margem_pct, _ = _fator_percentuais(
            item.fator, empresa, soma_comissao)
        denom = 1 - impostos_pct - comissao_pct
        if denom <= 0:
            fator_venda = None
            margem_r = impostos_r = comissao_r = valor_unit_venda = valor_total_venda = valor_c_negociacao = None
        else:
            margem_r = custo_total * margem_pct
            valor_total_venda = (custo_total + margem_r) / denom
            valor_unit_venda = valor_total_venda / qtd if qtd else 0.0
            impostos_r = valor_total_venda * impostos_pct
            comissao_r = valor_total_venda * comissao_pct
            valor_c_negociacao = valor_total_venda * (1 + (margem_negociacao_pct or 0))
            fator_venda = valor_total_venda / custo_total if custo_total else (1 + margem_pct) / denom
    return {
        "id": item.id, "bloco": item.bloco, "descricao": item.descricao,
        "fabricante": item.fabricante, "observacao": item.observacao,
        "centro_custo_id": item.centro_custo_id,
        "centro_custo_codigo": item.centro_custo.codigo if item.centro_custo else None,
        "centro_custo_descricao": item.centro_custo.descricao if item.centro_custo else None,
        "unidade": item.unidade,
        "fator_id": item.fator_id, "fator_codigo": item.fator.codigo if item.fator else None,
        "quantidade": qtd, "custo_unitario": custo_unit, "custo_total": custo_total,
        "fator_venda": fator_venda,
        "margem_contribuicao": margem_r, "impostos": impostos_r, "comissoes": comissao_r,
        "valor_unit_venda": valor_unit_venda, "valor_total_venda": valor_total_venda,
        "valor_venda_negociacao": valor_c_negociacao,
        "origem": item.origem, "ordem": item.ordem,
        # Checkbox "considerar no orçamento" (Tela 10, aprovado 2026-08-12): item continua
        # calculado e visível no bloco normalmente; só é excluído do Resumo por Bloco/Tabela de
        # Orçamento/DRE/Comissionamento quando False (ver resumo_por_bloco, dre_projeto,
        # comissionamento, valor_total_proposta — todos filtram por esse campo).
        "incluir_orcamento": item.incluir_orcamento,
        "tipo_faturamento": (item.fator.tipo_faturamento if item.fator else None) or "Próprio",
        "fator_tipo": (item.fator.tipo if item.fator else None) or "",
        "repasse": repasse,
        "faturamento_direto": faturamento_direto,
        "fechada": item.fechada,
    }


def _margem_negociacao(db: Session, projeto_id: int) -> float:
    reg = db.get(m.MargemNegociacaoProjeto, projeto_id)
    return reg.percentual if reg else 0.05


def _cc_fator_de_idc(db, id_comercial_code):
    """Retorna (centro_custo_id, fator_id) configurados no nó IdComercial para o código dado."""
    if not id_comercial_code:
        return None, None
    no = db.query(m.IdComercial).filter_by(codigo=id_comercial_code).first()
    if not no:
        return None, None
    cc_id = None
    if no.centro_custo_padrao_codigo:
        cc = db.query(m.CentroCusto).filter_by(codigo=no.centro_custo_padrao_codigo).first()
        cc_id = cc.id if cc else None
    return cc_id, no.fator_venda_padrao_id


def sincronizar_equipamentos(db: Session, projeto_id: int):
    """Sincroniza o bloco "Equipamentos" com a lista gerada pela Tela 10 (mesma fonte —
    _gerar_equipamentos, que já reusa a Compilação Geral) — cria os itens que faltam (custo
    zerado, usuário preenche), atualiza quantidade/descrição dos que já existem (chave =
    identidade estável do item, ver `chave` em tela10.py — não mais a descrição completa, que pro
    Rack Paralelo muda a cada recálculo). Item cujo equipamento sumiu do projeto é apagado
    automaticamente — SÓ se ainda estiver com custo_unitario zerado (nunca precificado, lixo
    puro); um órfão com preço já digitado pelo usuário nunca é apagado sozinho, pra não destruir
    precificação real (mesmo padrão de sincronizar_paineis_portas/sincronizar_luminarias —
    aprovado 2026-08-10, antes esse bloco nunca apagava órfão nenhum).
    Gás Refrigerante é sincronizado separadamente em sincronizar_gas (bloco Materiais Mecânicos)."""
    from .routers.tela10 import _gerar_equipamentos
    _, equipamentos = _gerar_equipamentos(db, projeto_id)
    equipamentos_sem_gas = [eq for eq in equipamentos if not eq.get("is_gas") and not eq.get("is_valvula")]
    existentes = {i.chave_sistema: i for i in
                  db.query(m.ComposicaoPrecoItem)
                  .filter_by(projeto_id=projeto_id, bloco="Equipamentos", origem="sistema").all()}
    desc_excluidas = {i.descricao for i in existentes.values() if i.incluir_orcamento is False}
    ordem_max = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id, bloco="Equipamentos").count()
    chaves_atuais = set()
    for eq in equipamentos_sem_gas:
        chave = eq.get("chave") or eq["descricao"]
        chaves_atuais.add(chave)
        if chave in existentes:
            existentes[chave].quantidade = eq["quantidade"]
            existentes[chave].fabricante = eq.get("fabricante")
            existentes[chave].descricao = eq["descricao"]
            if not eq["quantidade"] and existentes[chave].custo_unitario:
                existentes[chave].incluir_orcamento = False
            if not existentes[chave].unidade:
                existentes[chave].unidade = "un"
            if existentes[chave].centro_custo_id is None or existentes[chave].fator_id is None:
                cc_id, fator_id_global = _cc_fator_de_idc(db, eq.get("id_comercial"))
                if existentes[chave].centro_custo_id is None and cc_id:
                    existentes[chave].centro_custo_id = cc_id
                if existentes[chave].fator_id is None and fator_id_global:
                    existentes[chave].fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
        else:
            cc_id, fator_id_global = _cc_fator_de_idc(db, eq.get("id_comercial"))
            fid = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global) if fator_id_global else None
            herdar_excluido = eq["descricao"] in desc_excluidas
            db.add(m.ComposicaoPrecoItem(
                projeto_id=projeto_id, bloco="Equipamentos", descricao=eq["descricao"],
                fabricante=eq.get("fabricante"), unidade="un",
                quantidade=eq["quantidade"], custo_unitario=0, origem="sistema",
                chave_sistema=chave, ordem=ordem_max,
                centro_custo_id=cc_id, fator_id=fid,
                incluir_orcamento=not herdar_excluido))
            ordem_max += 1
    for chave, item in existentes.items():
        if chave not in chaves_atuais:
            item.quantidade = 0
            if not item.custo_unitario:
                db.delete(item)
            else:
                item.incluir_orcamento = False
    db.commit()


def _nunca_reduzir(atual, calculado):
    """Retorna True se deve sobrescrever: atual é 0/None OU calculado > atual."""
    if not atual:
        return True
    if calculado is not None and calculado > atual:
        return True
    return False


def _avaliar_formula(formula: str, totais_por_cc: dict):
    """Avalia fórmula SUM(cc1,cc2,...) OP valor. Um único operador."""
    if not formula or not formula.strip():
        return None
    formula = formula.strip()
    m_full = re.match(r'SUM\(([^)]+)\)\s*([+\-*/])\s*([0-9.,]+)$', formula, re.I)
    if m_full:
        ccs = [c.strip() for c in m_full.group(1).split(',')]
        operador = m_full.group(2)
        valor = float(m_full.group(3).replace(',', '.'))
        soma = sum(totais_por_cc.get(cc, 0) for cc in ccs)
        if operador == '+': return soma + valor
        if operador == '-': return soma - valor
        if operador == '*': return soma * valor
        if operador == '/': return soma / valor if valor != 0 else None
        return None
    m_sum = re.match(r'SUM\(([^)]+)\)$', formula.strip(), re.I)
    if m_sum:
        ccs = [c.strip() for c in m_sum.group(1).split(',')]
        return sum(totais_por_cc.get(cc, 0) for cc in ccs)
    return None


def _avaliar_formulas_composicao(db: Session, projeto_id: int):
    """Avalia fórmulas dos itens default e aplica com regra nunca reduzir.
    formula_quantidade: SUM soma QUANTIDADES dos itens por CC.
    formula_custo: SUM soma CUSTO TOTAL (qtd × custo) dos itens por CC."""
    itens = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id).all()
    # SE-316E: identificar defaults com fórmula ANTES da agregação — excluí-los
    # da base de cálculo evita referência circular (valor do item alimentava
    # a própria fórmula, combinado com _nunca_reduzir causava crescimento infinito)
    defaults = [it for it in itens if it.origem == "default"]
    ids_com_formula = set()
    for it in defaults:
        mestre = db.query(m.ItemComposicaoMestre).filter_by(
            descricao=it.descricao, bloco=it.bloco).first()
        if mestre and (mestre.formula_quantidade or mestre.formula_custo):
            ids_com_formula.add(it.id)
    qtd_por_cc = {}
    custo_por_cc = {}
    for it in itens:
        if it.id in ids_com_formula:
            continue  # SE-316E: não incluir na base de cálculo da própria fórmula
        if it.centro_custo_id and it.incluir_orcamento:
            cc = db.get(m.CentroCusto, it.centro_custo_id)
            if cc:
                qtd_por_cc[cc.codigo] = qtd_por_cc.get(cc.codigo, 0) + (it.quantidade or 0)
                custo_por_cc[cc.codigo] = custo_por_cc.get(cc.codigo, 0) + (it.quantidade or 0) * (it.custo_unitario or 0)
    for it in defaults:
        mestre = db.query(m.ItemComposicaoMestre).filter_by(descricao=it.descricao, bloco=it.bloco).first()
        if not mestre:
            continue
        if mestre.formula_quantidade:
            calc = _avaliar_formula(mestre.formula_quantidade, qtd_por_cc)
            if calc is not None and _nunca_reduzir(it.quantidade, calc):
                it.quantidade = round(calc, 4)
        if mestre.formula_custo:
            calc = _avaliar_formula(mestre.formula_custo, custo_por_cc)
            if calc is not None and _nunca_reduzir(it.custo_unitario, calc):
                it.custo_unitario = round(calc, 2)
    db.commit()


def sincronizar_gas(db: Session, projeto_id: int):
    """Sincroniza Gás Refrigerante no bloco "Materiais Mecânicos" com origem "default"
    (quantidade editável pelo usuário). Agrupado por tipo de gás, não por sistema."""
    from .routers.tela10 import _gerar_equipamentos
    _, equipamentos = _gerar_equipamentos(db, projeto_id)
    itens_gas = [eq for eq in equipamentos if eq.get("is_gas")]
    existentes = {i.chave_sistema: i for i in
                  db.query(m.ComposicaoPrecoItem)
                  .filter_by(projeto_id=projeto_id, bloco="Materiais Mecânicos", origem="default")
                  .filter(m.ComposicaoPrecoItem.chave_sistema.like("Gás Refrigerante%")).all()}
    ordem_max = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id, bloco="Materiais Mecânicos").count()
    chaves_atuais = set()
    for eq in itens_gas:
        chave = eq.get("chave") or eq["descricao"]
        chaves_atuais.add(chave)
        if chave in existentes:
            if _nunca_reduzir(existentes[chave].quantidade, eq["quantidade"]):
                existentes[chave].quantidade = eq["quantidade"]
            existentes[chave].descricao = eq["descricao"]
            if not eq["quantidade"] and existentes[chave].custo_unitario:
                existentes[chave].incluir_orcamento = False
            if not existentes[chave].unidade:
                existentes[chave].unidade = eq.get("unidade", "kg")
            # SE-319: atribui CC e CF da árvore quando ainda não preenchidos
            # (mesmo padrão de sincronizar_equipamentos)
            if existentes[chave].centro_custo_id is None or existentes[chave].fator_id is None:
                cc_id, fator_id_global = _cc_fator_de_idc(db, eq.get("id_comercial"))
                if existentes[chave].centro_custo_id is None and cc_id:
                    existentes[chave].centro_custo_id = cc_id
                if existentes[chave].fator_id is None and fator_id_global:
                    existentes[chave].fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
        else:
            # SE-319: atribui CC e CF da árvore ao criar item novo
            cc_id, fator_id_global = _cc_fator_de_idc(db, eq.get("id_comercial"))
            fid = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global) if fator_id_global else None
            db.add(m.ComposicaoPrecoItem(
                projeto_id=projeto_id, bloco="Materiais Mecânicos", descricao=eq["descricao"],
                fabricante=eq.get("fabricante"), unidade=eq.get("unidade", "kg"),
                quantidade=eq["quantidade"], custo_unitario=0, origem="default",
                chave_sistema=chave, ordem=ordem_max,
                centro_custo_id=cc_id, fator_id=fid))
            ordem_max += 1
    for chave, item in existentes.items():
        if chave not in chaves_atuais:
            if not item.custo_unitario:
                db.delete(item)
            else:
                item.quantidade = 0
                item.incluir_orcamento = False
    db.commit()


def sincronizar_valvulas(db: Session, projeto_id: int):
    """Sincroniza Válvulas de Expansão no bloco "Materiais Mecânicos" (antes ficavam em
    "Equipamentos" — migração automática preserva custo já digitado)."""
    from .routers.tela10 import _gerar_equipamentos
    _, equipamentos = _gerar_equipamentos(db, projeto_id)
    itens_valv = [eq for eq in equipamentos if eq.get("is_valvula")]
    chaves_valv = {eq.get("chave") or eq["descricao"] for eq in itens_valv}
    for item in (db.query(m.ComposicaoPrecoItem)
                 .filter_by(projeto_id=projeto_id, bloco="Equipamentos", origem="sistema")
                 .all()):
        if item.chave_sistema in chaves_valv or (item.descricao or "").startswith("Válvula de Expansão"):
            item.bloco = "Materiais Mecânicos"
    db.flush()
    existentes = {i.chave_sistema: i for i in
                  db.query(m.ComposicaoPrecoItem)
                  .filter_by(projeto_id=projeto_id, bloco="Materiais Mecânicos", origem="sistema")
                  .filter(m.ComposicaoPrecoItem.chave_sistema.isnot(None)).all()
                  if (i.descricao or "").startswith("Válvula de Expansão")}
    desc_excluidas = {i.descricao for i in existentes.values() if i.incluir_orcamento is False}
    ordem_max = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id, bloco="Materiais Mecânicos").count()
    chaves_atuais = set()
    for eq in itens_valv:
        chave = eq.get("chave") or eq["descricao"]
        chaves_atuais.add(chave)
        if chave in existentes:
            existentes[chave].quantidade = eq["quantidade"]
            existentes[chave].fabricante = eq.get("fabricante")
            existentes[chave].descricao = eq["descricao"]
            if not eq["quantidade"] and existentes[chave].custo_unitario:
                existentes[chave].incluir_orcamento = False
            if not existentes[chave].unidade:
                existentes[chave].unidade = "un"
            if existentes[chave].centro_custo_id is None or existentes[chave].fator_id is None:
                cc_id, fator_id_global = _cc_fator_de_idc(db, eq.get("id_comercial"))
                if existentes[chave].centro_custo_id is None and cc_id:
                    existentes[chave].centro_custo_id = cc_id
                if existentes[chave].fator_id is None and fator_id_global:
                    existentes[chave].fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
        else:
            cc_id, fator_id_global = _cc_fator_de_idc(db, eq.get("id_comercial"))
            fid = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global) if fator_id_global else None
            herdar_excluido = eq["descricao"] in desc_excluidas
            db.add(m.ComposicaoPrecoItem(
                projeto_id=projeto_id, bloco="Materiais Mecânicos", descricao=eq["descricao"],
                fabricante=eq.get("fabricante"), unidade="un",
                quantidade=eq["quantidade"], custo_unitario=0, origem="sistema",
                chave_sistema=chave, ordem=ordem_max,
                centro_custo_id=cc_id, fator_id=fid,
                incluir_orcamento=not herdar_excluido))
            ordem_max += 1
    for chave, item in existentes.items():
        if chave not in chaves_atuais:
            item.quantidade = 0
            if not item.custo_unitario:
                db.delete(item)
            else:
                item.incluir_orcamento = False
    db.commit()


def _cc_fator_painel_porta(db, linha):
    """Retorna (centro_custo_id, fator_id) para uma linha do resumo de painéis/portas.
    Portas: linha["id_porta"] == LookupPainelPorta.prefixo_id (Modelo Porta).
    Painéis: LookupPainelPorta.valor (Tipo Painel) como substring de linha["item"]."""
    if "id_porta" in linha:
        lk = (db.query(m.LookupPainelPorta)
              .filter_by(categoria="Modelo Porta", prefixo_id=linha["id_porta"])
              .filter(m.LookupPainelPorta.id_comercial.isnot(None))
              .first())
    else:
        item_str = linha.get("item", "")
        lk = None
        for lkp in (db.query(m.LookupPainelPorta)
                    .filter_by(categoria="Tipo Painel")
                    .filter(m.LookupPainelPorta.id_comercial.isnot(None)).all()):
            if lkp.valor and lkp.valor in item_str:
                lk = lkp
                break
    return _cc_fator_de_idc(db, lk.id_comercial if lk else None)


def sincronizar_paineis_portas(db: Session, projeto_id: int):
    """Sincroniza o bloco "Painéis Térmicos" com o resumo calculado na Tela 7 (Painéis/Portas —
    ver calc_paineis_portas.montar_resumo, modo "total"): painéis/isolamento agrupados por
    ESPESSURA (produto real que se compra — produtos iguais somam numa linha só, produtos
    diferentes ficam em linhas separadas), portas agrupadas por padrão (modelo+dimensão, ver
    _portas_por_padrao — igual em qualquer modo). Antes usava modo "painel_portas_geral", que
    agrupava painéis por Id.Painel (código de instância tipo P01/T01) — gerava uma linha quase-
    duplicada por posição de placa em vez de uma por produto, deixando a Composição de Preço e a
    Tabela de Orçamento enormes (bug real reportado 2026-08-06, corrigido pra bater com o mesmo
    resumo agrupado que a Tela 7 já mostra).

    Mesmo padrão de sincronizar_equipamentos: cria os itens que faltam (custo zerado), atualiza
    quantidade dos que já existem (chave = descrição/item do resumo). A troca de modo muda a
    chave das linhas de painel/isolamento (de código de instância pra espessura) — as linhas
    antigas viram órfãs; são apagadas automaticamente SÓ se ainda estiverem com custo_unitario
    zerado (nunca precificadas, lixo puro); uma órfã com preço já digitado pelo usuário nunca é
    apagada sozinha (evita destruir preço real — mesma cautela de sempre)."""
    from .routers.paineis_portas import montar_resumo
    projeto = db.get(m.Projeto, projeto_id)
    resumo = montar_resumo(db, projeto, "total")
    # "item" (painéis/piso, ver calc_paineis_portas._linha) ou "descricao" (portas, ver
    # _portas_por_padrao) — formatos de linha diferentes conforme a origem.
    # Ordem sempre igual à da Tela 7 (painéis parede/teto → isolamento de piso → portas) —
    # reatribuída em TODA sincronização (não só nos itens novos), senão um item novo entra no fim
    # da lista com ordem sequencial enquanto os já existentes mantêm a ordem antiga, embaralhando
    # a exibição (bug real reportado 2026-08-06).
    linhas = resumo["paineis_parede_teto"] + resumo["isolamento_piso"] + resumo["portas"]
    existentes = {i.chave_sistema: i for i in
                  db.query(m.ComposicaoPrecoItem)
                  .filter_by(projeto_id=projeto_id, bloco="Painéis Térmicos", origem="sistema").all()}
    desc_excluidas = {i.descricao for i in existentes.values() if i.incluir_orcamento is False}
    item_chaves = {l["item"] for l in linhas if "item" in l}
    _VALV = {
        "Válvula Equalização de Pressão sem Aquecimento": resumo.get("_sem_aquec", 0),
        "Válvula Equalização de Pressão com Aquecimento": resumo.get("_com_aquec", 0),
    }
    for nome_valv, qtd_valv in _VALV.items():
        if nome_valv not in item_chaves and qtd_valv:
            linhas.append({"item": nome_valv, "unidade": "un", "quantidade": qtd_valv})
    chaves_atuais = set()
    for idx, linha in enumerate(linhas):
        if "item" in linha:
            chave = linha["item"]
        else:
            partes = [linha["id_porta"], linha["descricao"]]
            if linha.get("tensao"):
                partes.append(linha["tensao"])
            if linha.get("observacoes"):
                partes.append(f"({linha['observacoes']})")
            chave = " - ".join(partes)
        chaves_atuais.add(chave)
        if chave in existentes:
            existentes[chave].quantidade = linha["quantidade"]
            existentes[chave].unidade = linha["unidade"]
            existentes[chave].ordem = idx
            if not linha["quantidade"] and existentes[chave].custo_unitario:
                existentes[chave].incluir_orcamento = False
            if existentes[chave].centro_custo_id is None or existentes[chave].fator_id is None:
                cc_id, fator_id_global = _cc_fator_painel_porta(db, linha)
                if existentes[chave].centro_custo_id is None and cc_id:
                    existentes[chave].centro_custo_id = cc_id
                if existentes[chave].fator_id is None and fator_id_global:
                    existentes[chave].fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
        else:
            cc_id, fator_id_global = _cc_fator_painel_porta(db, linha)
            fid = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global) if fator_id_global else None
            herdar_excluido = chave in desc_excluidas
            db.add(m.ComposicaoPrecoItem(
                projeto_id=projeto_id, bloco="Painéis Térmicos", descricao=chave,
                unidade=linha["unidade"], quantidade=linha["quantidade"],
                custo_unitario=0, origem="sistema", chave_sistema=chave, ordem=idx,
                centro_custo_id=cc_id, fator_id=fid,
                incluir_orcamento=not herdar_excluido))
    for chave, item in existentes.items():
        if chave not in chaves_atuais:
            item.quantidade = 0
            if not item.custo_unitario:
                db.delete(item)
            else:
                item.incluir_orcamento = False
    db.commit()


def sincronizar_luminarias(db: Session, projeto_id: int):
    """Sincroniza o bloco "Outros Serviços/ Materiais" com o resumo somatório de luminárias da
    Tela 11 (ver luminotecnico.montar_estudo, "resumo_por_modelo") -- agrupado por MODELO (o que
    se compra de fato, não por potência -- aprovado 2026-08-10). Fabricante vem de
    LookupLampada.fabricante (Configurações — Tela 11 Cadastro Lâmpadas); se não preenchido lá,
    fica em branco aqui pro usuário completar manual. Mesmo padrão de cria/atualiza/apaga órfã sem
    preço de sincronizar_paineis_portas."""
    from .routers.luminotecnico import montar_estudo
    projeto = db.get(m.Projeto, projeto_id)
    considerar = (projeto.considerar_iluminacao_ambiente if projeto and projeto.considerar_iluminacao_ambiente is not None else True)
    existentes = {i.chave_sistema: i for i in
                  db.query(m.ComposicaoPrecoItem)
                  .filter_by(projeto_id=projeto_id, bloco="Outros Serviços/ Materiais", origem="sistema").all()}
    desc_excluidas = {i.descricao for i in existentes.values() if i.incluir_orcamento is False}
    if not considerar:
        for item in existentes.values():
            if not item.custo_unitario:
                db.delete(item)
            else:
                item.incluir_orcamento = False
        db.commit()
        return
    estudo = montar_estudo(db, projeto_id)
    linhas = estudo["resumo_por_modelo"]
    chaves_atuais = set()
    for idx, linha in enumerate(linhas):
        chave = linha["modelo_luminaria"]
        chaves_atuais.add(chave)
        if chave in existentes:
            existentes[chave].quantidade = linha["qtd_total"]
            existentes[chave].fabricante = linha["fabricante"]
            existentes[chave].ordem = idx
            if not linha["qtd_total"] and existentes[chave].custo_unitario:
                existentes[chave].incluir_orcamento = False
            if existentes[chave].centro_custo_id is None or existentes[chave].fator_id is None:
                lampada = db.query(m.LookupLampada).filter_by(modelo=chave).first()
                if lampada and lampada.id_comercial:
                    cc_id, fator_id_global = _cc_fator_de_idc(db, lampada.id_comercial)
                    if existentes[chave].centro_custo_id is None and cc_id:
                        existentes[chave].centro_custo_id = cc_id
                    if existentes[chave].fator_id is None and fator_id_global:
                        existentes[chave].fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
        else:
            lampada = db.query(m.LookupLampada).filter_by(modelo=chave).first()
            cc_id, fator_id_global = (None, None)
            if lampada and lampada.id_comercial:
                cc_id, fator_id_global = _cc_fator_de_idc(db, lampada.id_comercial)
            fid = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global) if fator_id_global else None
            herdar_excluido = chave in desc_excluidas
            db.add(m.ComposicaoPrecoItem(
                projeto_id=projeto_id, bloco="Outros Serviços/ Materiais", descricao=chave,
                fabricante=linha["fabricante"], unidade="un", quantidade=linha["qtd_total"],
                custo_unitario=0, origem="sistema", chave_sistema=chave, ordem=idx,
                centro_custo_id=cc_id, fator_id=fid,
                incluir_orcamento=not herdar_excluido))
    for chave, item in existentes.items():
        if chave not in chaves_atuais:
            item.quantidade = 0
            if not item.custo_unitario:
                db.delete(item)
            else:
                item.incluir_orcamento = False
    db.commit()


def sincronizar_comissoes_indicacao(db: Session, projeto_id: int):
    """Agrega, por Fabricante, a comissão de indicação de negócio de todo item com Fator tipo
    "Comissão" (repasse). SE-202: ft1_comissao vem da soma dos vendedores do projeto."""
    soma_comissao = sum(
        (v.percentual or 0) for v in
        db.query(m.ComissaoVendedorProjeto).filter_by(projeto_id=projeto_id).all())
    itens = (db.query(m.ComposicaoPrecoItem)
             .filter_by(projeto_id=projeto_id)
             .filter(m.ComposicaoPrecoItem.bloco != BLOCO_COMISSOES_INDICACAO)
             .filter(m.ComposicaoPrecoItem.fator_id.isnot(None)).all())
    grupos = {}
    for it in itens:
        if not _eh_fator_comissao(it.fator):
            continue
        fab = it.fabricante or "—"
        custo_total_it = (it.quantidade or 0) * (it.custo_unitario or 0)
        g = grupos.setdefault(fab, {"soma": 0.0, "fator_id": it.fator_id, "ft1_margem": 0.0, "ft1_comissao": 0.0})
        g["soma"] += custo_total_it
        g["fator_id"] = it.fator_id
        g["ft1_margem"] = it.fator.pct_margem or 0
        g["ft1_comissao"] = soma_comissao

    existentes = {i.chave_sistema: i for i in
                  db.query(m.ComposicaoPrecoItem)
                  .filter_by(projeto_id=projeto_id, bloco=BLOCO_COMISSOES_INDICACAO, origem="sistema").all()}
    ordem_max = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id, bloco=BLOCO_COMISSOES_INDICACAO).count()
    for fab, g in grupos.items():
        chave = f"comissao-indicacao::{fab}"
        if chave in existentes:
            item = existentes[chave]
            item.custo_unitario = g["soma"]
            item.fabricante = fab
            item.quantidade = 1
            item.calculo_snapshot_json = json.dumps({"ft1_pct_margem": g["ft1_margem"], "ft1_pct_comissao": g["ft1_comissao"]})
        else:
            ft6 = db.query(m.FatorVendaProjeto).filter_by(
                projeto_id=projeto_id, codigo="FT6").first()
            fator_id = ft6.id if ft6 else g["fator_id"]
            db.add(m.ComposicaoPrecoItem(
                projeto_id=projeto_id, bloco=BLOCO_COMISSOES_INDICACAO,
                descricao=f"Comissão indicação de negócio - {fab}", fabricante=fab,
                quantidade=1, custo_unitario=g["soma"], fator_id=fator_id,
                calculo_snapshot_json=json.dumps({"ft1_pct_margem": g["ft1_margem"], "ft1_pct_comissao": g["ft1_comissao"]}),
                origem="sistema", chave_sistema=chave, ordem=ordem_max))
            ordem_max += 1

    chaves_atuais = {f"comissao-indicacao::{fab}" for fab in grupos}
    # SE-308: remover itens órfãos do bloco de comissões — custo é 100% automático
    # (custoTravado no frontend, nunca editado manualmente), não há razão para preservá-los
    for chave, item in existentes.items():
        if chave not in chaves_atuais:
            db.delete(item)
    db.commit()


def restaurar_padroes(db: Session, projeto_id: int, bloco: str | None = None):
    """Recopia do mestre (ItemComposicaoMestre) os itens "default" que estiverem faltando no
    projeto — nunca duplica os que já existem (chave = descrição), nunca mexe no mestre."""
    q = db.query(m.ItemComposicaoMestre)
    if bloco:
        q = q.filter_by(bloco=bloco)
    mestre = q.order_by(m.ItemComposicaoMestre.ordem).all()
    existentes_desc = {i.descricao for i in
                        db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id).all()}
    ordem_por_bloco = {}
    criados = 0
    for it in mestre:
        if it.descricao in existentes_desc:
            continue
        cc_id = it.centro_custo_id
        if not cc_id and it.centro_custo_codigo:
            centro = (db.query(m.CentroCusto)
                      .filter_by(codigo=it.centro_custo_codigo).first())
            cc_id = centro.id if centro else None
        ordem = ordem_por_bloco.get(it.bloco)
        if ordem is None:
            ordem = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id, bloco=it.bloco).count()
        fid = _mapear_fator_global_para_projeto(db, projeto_id, it.fator_id) if it.fator_id else None
        db.add(m.ComposicaoPrecoItem(
            projeto_id=projeto_id, bloco=it.bloco, descricao=it.descricao,
            quantidade=it.quantidade_padrao if it.quantidade_padrao else 1,
            custo_unitario=it.custo_unitario_padrao or 0,
            unidade=it.unidade,
            fator_id=fid, centro_custo_id=cc_id,
            origem="default", chave_sistema=None, ordem=ordem))
        ordem_por_bloco[it.bloco] = ordem + 1
        criados += 1
    db.commit()
    return criados


def atualizar_cc_fv_arvore(db: Session, projeto_id: int) -> dict:
    """Force-update CC/FV de todos os itens sistema+default do projeto, re-derivando da árvore
    (equipamentos, painéis/portas, luminárias) ou do mestre (itens default). Ação explícita do
    usuário via botão na Tela 17 — sobrescreve CC/FV atuais."""
    contadores = {"equipamentos": 0, "paineis_portas": 0, "luminarias": 0, "itens_default": 0}

    # --- 1. EQUIPAMENTOS ---
    from .routers.tela10 import _gerar_equipamentos
    projeto, equips = _gerar_equipamentos(db, projeto_id)
    mapa_eq = {}
    for eq in equips:
        chave = eq.get("chave")
        idc = eq.get("id_comercial")
        if chave and idc:
            mapa_eq[chave] = idc
    items_eq = (db.query(m.ComposicaoPrecoItem)
                .filter_by(projeto_id=projeto_id, origem="sistema")
                .filter(m.ComposicaoPrecoItem.bloco != "Outros Serviços/ Materiais")
                .filter(m.ComposicaoPrecoItem.bloco != BLOCO_COMISSOES_INDICACAO)
                .all())
    for item in items_eq:
        idc_code = mapa_eq.get(item.chave_sistema)
        if idc_code:
            cc_id, fator_id_global = _cc_fator_de_idc(db, idc_code)
            alterou = False
            if cc_id is not None:
                item.centro_custo_id = cc_id
                alterou = True
            if fator_id_global is not None:
                item.fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
                alterou = True
            if alterou:
                contadores["equipamentos"] += 1

    # --- 2. PAINÉIS / PORTAS ---
    from .routers.paineis_portas import montar_resumo
    resumo_pp = montar_resumo(db, projeto, "total")
    linhas_pp = resumo_pp["paineis_parede_teto"] + resumo_pp["isolamento_piso"] + resumo_pp["portas"]
    mapa_pp = {}
    for linha in linhas_pp:
        if "item" in linha:
            chave = linha["item"]
        else:
            partes = [linha["id_porta"], linha["descricao"]]
            if linha.get("tensao"):
                partes.append(linha["tensao"])
            if linha.get("observacoes"):
                partes.append(f"({linha['observacoes']})")
            chave = " - ".join(partes)
        cc_id, fator_id_global = _cc_fator_painel_porta(db, linha)
        mapa_pp[chave] = (cc_id, fator_id_global)
    items_pp = (db.query(m.ComposicaoPrecoItem)
                .filter_by(projeto_id=projeto_id, bloco="Painéis Térmicos", origem="sistema")
                .all())
    for item in items_pp:
        par = mapa_pp.get(item.chave_sistema)
        if par:
            cc_id, fator_id_global = par
            alterou = False
            if cc_id is not None:
                item.centro_custo_id = cc_id
                alterou = True
            if fator_id_global is not None:
                item.fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
                alterou = True
            if alterou:
                contadores["paineis_portas"] += 1

    # --- 3. LUMINÁRIAS ---
    items_lum = (db.query(m.ComposicaoPrecoItem)
                 .filter_by(projeto_id=projeto_id, bloco="Outros Serviços/ Materiais",
                            origem="sistema")
                 .all())
    for item in items_lum:
        lampada = db.query(m.LookupLampada).filter_by(modelo=item.chave_sistema).first()
        if lampada and lampada.id_comercial:
            cc_id, fator_id_global = _cc_fator_de_idc(db, lampada.id_comercial)
            alterou = False
            if cc_id is not None:
                item.centro_custo_id = cc_id
                alterou = True
            if fator_id_global is not None:
                item.fator_id = _mapear_fator_global_para_projeto(db, projeto_id, fator_id_global)
                alterou = True
            if alterou:
                contadores["luminarias"] += 1

    # --- 4. ITENS DEFAULT ---
    items_def = (db.query(m.ComposicaoPrecoItem)
                 .filter_by(projeto_id=projeto_id, origem="default")
                 .all())
    for item in items_def:
        mestre = (db.query(m.ItemComposicaoMestre)
                  .filter_by(descricao=item.descricao, bloco=item.bloco)
                  .first())
        if mestre:
            cc_id = mestre.centro_custo_id
            if not cc_id and mestre.centro_custo_codigo:
                cc = db.query(m.CentroCusto).filter_by(codigo=mestre.centro_custo_codigo).first()
                cc_id = cc.id if cc else None
            alterou = False
            if cc_id is not None:
                item.centro_custo_id = cc_id
                alterou = True
            if mestre.fator_id is not None:
                item.fator_id = _mapear_fator_global_para_projeto(db, projeto_id, mestre.fator_id)
                alterou = True
            if mestre.unidade and not item.unidade:
                item.unidade = mestre.unidade
                alterou = True
            if alterou:
                contadores["itens_default"] += 1

    db.commit()
    return contadores


def montar_composicao(db: Session, projeto_id: int, sincronizar: bool = True) -> dict:
    # SE-316E: projeto fechado (Tela 1, Projeto.fechado=True) = dados estáticos,
    # nenhuma sincronização/recálculo. Ao reabrir (fechado=False), volta ao normal.
    if sincronizar:
        _proj = db.get(m.Projeto, projeto_id)
        if _proj and _proj.fechado:
            sincronizar = False
    if sincronizar:
        sincronizar_equipamentos(db, projeto_id)
        sincronizar_valvulas(db, projeto_id)
        sincronizar_gas(db, projeto_id)
        sincronizar_paineis_portas(db, projeto_id)
        sincronizar_luminarias(db, projeto_id)
        sincronizar_comissoes_indicacao(db, projeto_id)
        _avaliar_formulas_composicao(db, projeto_id)
    for item in (db.query(m.ComposicaoPrecoItem)
                 .filter_by(projeto_id=projeto_id, origem="default")
                 .filter(m.ComposicaoPrecoItem.unidade.is_(None)).all()):
        mestre = db.query(m.ItemComposicaoMestre).filter_by(descricao=item.descricao, bloco=item.bloco).first()
        if mestre and mestre.unidade:
            item.unidade = mestre.unidade
    db.commit()
    margem_neg = _margem_negociacao(db, projeto_id)
    projeto = db.get(m.Projeto, projeto_id)
    empresa = _empresa_ou_snap(db, projeto) if projeto else None
    soma_comissao = sum(
        (v.percentual or 0) for v in
        db.query(m.ComissaoVendedorProjeto).filter_by(projeto_id=projeto_id).all())
    itens = (db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id)
             .order_by(m.ComposicaoPrecoItem.bloco, m.ComposicaoPrecoItem.ordem, m.ComposicaoPrecoItem.id).all())
    calculados = [calcular_item(i, margem_neg, empresa=empresa, soma_comissao=soma_comissao) for i in itens]
    blocos = {b: [] for b in BLOCOS_COMPOSICAO}
    for c in calculados:
        blocos.setdefault(c["bloco"], []).append(c)
    return {"blocos": blocos, "margem_negociacao_pct": margem_neg}


def _totais_liquidos(dados: dict) -> dict:
    """Totais REAIS da empresa — exclui repasse e bloco Comissões. SE-202: separa ICMS/ISS por fator_tipo."""
    receita_vendas = custo = impostos_vendas = 0.0
    icms = iss = 0.0
    for bloco, itens in dados["blocos"].items():
        if bloco == BLOCO_COMISSOES_INDICACAO:
            continue
        for it in itens:
            if it.get("repasse") or it.get("faturamento_direto") or not it.get("incluir_orcamento", True):
                continue
            receita_vendas += it["valor_venda_negociacao"] or 0
            custo += it["custo_total"] or 0
            imp = it["impostos"] or 0
            impostos_vendas += imp
            ft = (it.get("fator_tipo") or "").strip().upper()
            if ft in ("VENDAS", "PEÇAS", "REVENDA"):
                icms += imp
            elif ft in ("SERVIÇOS",):
                iss += imp
    return {"receita_vendas": receita_vendas, "custo": custo,
            "impostos_vendas": impostos_vendas, "icms": icms, "iss": iss}


def lista_materiais(db: Session, projeto_id: int, bloco: str | None = None,
                     centro_custo_id: int | None = None, fabricante: str | None = None) -> list[dict]:
    """"Lista de Materiais e Equipamentos" — versão simples (sem valores financeiros) da
    Composição de Preço, pra pedido de orçamento a fornecedores (Imprimir/Exportar Excel da
    Tela 10): Nº, Descrição, Fabricante, Centro de Custo, Unid., Quantidade. Filtra pelos mesmos
    3 filtros já usados na tela (Bloco/Centro de Custo/Fabricante)."""
    montar_composicao(db, projeto_id)  # garante Equipamentos/Painéis Térmicos sincronizados
    q = (db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=projeto_id)
         .filter(m.ComposicaoPrecoItem.bloco != BLOCO_COMISSOES_INDICACAO)
         .filter(m.ComposicaoPrecoItem.incluir_orcamento != False)
         .order_by(m.ComposicaoPrecoItem.bloco, m.ComposicaoPrecoItem.ordem, m.ComposicaoPrecoItem.id))
    if bloco:
        q = q.filter_by(bloco=bloco)
    if centro_custo_id:
        q = q.filter_by(centro_custo_id=centro_custo_id)
    if fabricante:
        q = q.filter_by(fabricante=fabricante)
    itens = q.all()
    return [{"numero": i, "descricao": it.descricao, "fabricante": it.fabricante,
             "centro_custo": it.centro_custo.codigo if it.centro_custo else None,
             "unidade": it.unidade, "quantidade": it.quantidade}
            for i, it in enumerate(itens, start=1)]


_CAMPOS_SOMA = ("custo_total", "impostos", "comissoes", "margem_contribuicao",
                "valor_total_venda", "valor_venda_negociacao")


def resumo_por_bloco(db: Session, projeto_id: int, dados: dict | None = None) -> dict:
    """Uma linha por Centro de Custo CADASTRADO no bloco (código + descrição do próprio Centro de
    Custo — não do item), sempre presente mesmo com R$ 0,00 se ainda não tem item lançado. Itens
    sem Centro de Custo atribuído entram numa linha agrupada "Sem Centro de Custo" (só aparece se
    houver pelo menos 1 item nessa situação).

    `dados` opcional = resultado já pronto de montar_composicao — evita rodar as sincronizações
    (Equipamentos/Painéis/Comissões, todas pesadas) de novo quando quem chama já tem os dados na
    mão (ver obter_tudo — consolidado, senão cada tela virava 3-4 recomputações completas por
    edição de campo, bug real de lentidão reportado 2026-08-05)."""
    if dados is None:
        dados = montar_composicao(db, projeto_id)
    centros = (db.query(m.CentroCusto)
               .order_by(m.CentroCusto.ordem, m.CentroCusto.id).all())
    resultado = []
    total_geral = {c: 0 for c in _CAMPOS_SOMA}
    for bloco in BLOCOS_COMPOSICAO:
        # Checkbox "considerar no orçamento" (aprovado 2026-08-12): item desmarcado nunca entra
        # no Resumo por Bloco (nem no Total Geral, nem no subtotal usado por DRE/Comissionamento
        # — ver _totais_liquidos e comissionamento, que leem esse mesmo total_geral). Continua no
        # bloco em si (dados["blocos"]), só sai daqui.
        itens = [it for it in dados["blocos"].get(bloco, []) if it.get("incluir_orcamento", True)]
        por_cc_id = {}
        sem_cc = {"centro_custo": None, "descricao": "Sem Centro de Custo",
                   **{c: 0 for c in _CAMPOS_SOMA}}
        tem_item_sem_cc = False
        for it in itens:
            if it["centro_custo_id"] is None:
                tem_item_sem_cc = True
                for campo in _CAMPOS_SOMA:
                    sem_cc[campo] += (it[campo] or 0)
            else:
                acc = por_cc_id.setdefault(it["centro_custo_id"], {c: 0 for c in _CAMPOS_SOMA})
                for campo in _CAMPOS_SOMA:
                    acc[campo] += (it[campo] or 0)
        linhas = []
        for cc in centros:
            # O Resumo por Bloco sempre mostra todo item lançado, sem esconder nada — inclusive
            # comissão com Centro de Custo escolhido em "Agrupar valor em" continua aparecendo
            # normalmente aqui, dentro do bloco Comissões (aprovado 2026-08-10). Esconder a
            # comissão como linha própria e somar por dentro de outro Centro de Custo só acontece
            # na Tabela de Orçamento (ver t17_calcularTabelaOrcamento) e no Total da Proposta (ver
            # valor_total_proposta) — nunca aqui.
            acc = por_cc_id.get(cc.id, {c: 0 for c in _CAMPOS_SOMA})
            if not any(acc.values()):
                continue  # sem uso nesse bloco — não cria linha zerada repetida em todo bloco
            linhas.append({"centro_custo": cc.codigo, "descricao": cc.descricao, **acc})
        if tem_item_sem_cc:
            linhas.append(sem_cc)
        subtotal = {c: 0 for c in _CAMPOS_SOMA}
        for linha in linhas:
            for campo in _CAMPOS_SOMA:
                subtotal[campo] += linha[campo]
        for campo in total_geral:
            total_geral[campo] += subtotal[campo]
        resultado.append({"bloco": bloco, "centros_custo": linhas, "subtotal": subtotal})
    return {"blocos": resultado, "total_geral": total_geral}


def comissionamento(db: Session, projeto_id: int, dados: dict | None = None,
                     resumo: dict | None = None) -> dict:
    """`dados`/`resumo` opcionais — evita recalcular tudo de novo quando quem chama já tem (ver
    obter_tudo).

    O comissionamento NÃO calcula um valor próprio — ele DISTRIBUI o total já orçado na
    composição (soma da coluna "Comissões (R$)" de todo item, calculada item a item pelo Fator de
    cada um) entre os vendedores vinculados, proporcional ao percentual de cada um. Antes disso,
    "Comissionamento" calculava seu PRÓPRIO valor (% sobre Receita Líquida) — número
    desconectado do que a composição já previa, podendo pagar mais do que o orçado (bug real
    reportado 2026-08-06: orçamento previa R$89,40 de comissão e o sistema calculava R$406,77 pra
    pagar)."""
    if dados is None:
        dados = montar_composicao(db, projeto_id)
    if resumo is None:
        resumo = resumo_por_bloco(db, projeto_id, dados=dados)
    total_orcado = resumo["total_geral"]["comissoes"]
    vinculos = (db.query(m.ComissaoVendedorProjeto).filter_by(projeto_id=projeto_id).all())
    soma_percentuais = sum((v.percentual or 0) for v in vinculos)
    itens = []
    for v in vinculos:
        pct = v.percentual or 0
        fatia = (pct / soma_percentuais) if soma_percentuais else 0.0
        itens.append({"id": v.id, "vendedor_id": v.vendedor_id,
                      "vendedor_nome": v.vendedor.nome if v.vendedor else None,
                      "percentual": pct, "comissao_r": total_orcado * fatia,
                      "fechada": v.fechada})
    return {"itens": itens, "total_venda": total_orcado,
            "total_comissoes": sum(i["comissao_r"] for i in itens)}


def dre_projeto(db: Session, projeto_id: int, dados: dict | None = None,
                 resumo: dict | None = None, com: dict | None = None) -> dict:
    """DRE do projeto — Receita Bruta Total é a soma de 2 receitas de natureza (e regime
    tributário) diferentes, por isso vêm decompostas: Receita de Vendas (produtos, ICMS) e
    Receita de Comissões de Indicação de Negócio (serviço/intermediação, ISS — ver
    BLOCO_COMISSOES_INDICACAO), cada uma com seu próprio Imposto. Daí em diante o DRE segue único
    (Receita Líquida/Lucro Bruto/Resultado), conforme confirmado com o usuário 2026-08-05.

    Item de repasse (empresa age como agente — ver calcular_item/_totais_liquidos, CPC 47 B34-B38)
    NÃO entra em Receita de Vendas nem em Custo — só a comissão líquida recebida é receita real da
    empresa. Sem isso, um repasse de R$149.000 (venda direta fábrica, sem markup) inflava Receita
    Bruta E Custo com dinheiro que nunca foi da empresa (corrigido 2026-08-06).

    `dados`/`resumo`/`com` opcionais — evita recalcular tudo de novo (ver obter_tudo)."""
    if dados is None:
        dados = montar_composicao(db, projeto_id)
    if resumo is None:
        resumo = resumo_por_bloco(db, projeto_id, dados=dados)
    if com is None:
        com = comissionamento(db, projeto_id, dados=dados, resumo=resumo)
    totais = _totais_liquidos(dados)
    bloco_comissao = next((b for b in resumo["blocos"] if b["bloco"] == BLOCO_COMISSOES_INDICACAO), None)
    sub_comissao = bloco_comissao["subtotal"] if bloco_comissao else {c: 0 for c in _CAMPOS_SOMA}

    receita_vendas = totais["receita_vendas"]
    receita_comissoes = sub_comissao["valor_venda_negociacao"]
    receita_bruta = receita_vendas + receita_comissoes
    impostos_vendas = totais["impostos_vendas"]
    impostos_comissoes = sub_comissao["impostos"]
    impostos = impostos_vendas + impostos_comissoes
    receita_liquida = receita_bruta - impostos
    custo = totais["custo"]
    lucro_bruto = receita_liquida - custo
    comissoes_reais = com["total_comissoes"]
    resultado = lucro_bruto - comissoes_reais
    margem_liquida_pct = (resultado / receita_bruta) if receita_bruta else None
    icms = totais.get("icms", 0)
    iss = totais.get("iss", 0) + impostos_comissoes
    return {
        "receita_vendas": receita_vendas, "receita_comissoes": receita_comissoes,
        "receita_bruta": receita_bruta,
        "impostos_vendas": impostos_vendas, "impostos_comissoes": impostos_comissoes,
        "icms": icms, "iss": iss,
        "impostos": impostos, "receita_liquida": receita_liquida,
        "custo": custo, "lucro_bruto": lucro_bruto, "comissoes": comissoes_reais,
        "resultado": resultado, "margem_liquida_pct": margem_liquida_pct,
    }


def obter_tudo(db: Session, projeto_id: int, sincronizar: bool = True) -> dict:
    """Composição + Resumo + Comissionamento + DRE numa passada só — a Tela 10 batia 4 endpoints
    separados a cada campo editado (composição, resumo, comissionamento, dre), cada um rodando
    as 3 sincronizações (Equipamentos/Painéis/Comissões, todas pesadas) e o resumo por bloco de
    novo do zero — travava a tela por segundos a cada campo (bug real reportado 2026-08-05).
    Agora tudo reaproveita o mesmo cálculo já feito. Com sincronizar=False pula as 4 sincronizações
    pesadas (para edições de campos que não alteram equipamentos nem comissões)."""
    dados = montar_composicao(db, projeto_id, sincronizar=sincronizar)
    resumo = resumo_por_bloco(db, projeto_id, dados=dados)
    com = comissionamento(db, projeto_id, dados=dados, resumo=resumo)
    dre = dre_projeto(db, projeto_id, dados=dados, resumo=resumo, com=com)
    return {"composicao": dados, "resumo": resumo, "comissionamento": com, "dre": dre}


# ---------------- Condições de Pagamento ----------------

def _chave_natural_cc(codigo: str):
    # ordenação natural ("2" antes de "10"); tipos consistentes p/ comparação (dígito -> (0,int), texto -> (1,str))
    return [(0, int(p)) if p.isdigit() else (1, p.lower()) for p in re.split(r'(\d+)', codigo or "")]


def _ordenar_itens_orcamento(itens: list, bloco: str) -> list:
    """Mesma ordenação da Tela 10 (t17_ordenarItens / t17_ordenarPorOrdemDoBackend): por código de
    Centro de Custo (menor acima; itens sem CC ao fim; depois descrição). "Painéis Térmicos" mantém
    a ordem própria do backend (aprovado 2026-08-13)."""
    if bloco == "Painéis Térmicos":
        return sorted(itens, key=lambda it: (it.get("ordem") or 0))
    return sorted(itens, key=lambda it: (
        it.get("centro_custo_codigo") in (None, ""),
        _chave_natural_cc(it.get("centro_custo_codigo") or ""),
        (it.get("descricao") or "").lower()))


def tabela_orcamento(dados: dict, filtro: dict | None = None) -> dict:
    """Versão Python (Excel — "Exportar Tudo", Tela 1, aprovado 2026-08-12) da mesma "Tabela de
    Orçamento" que a Tela 17 monta em JS (ver tela17.js t17_calcularTabelaOrcamento) — MESMO
    algoritmo, pra nunca divergir do que a tela mostra: bloco Comissões nunca aparece como seção
    própria; item de Comissão com Centro de Custo escolhido em "Agrupar valor em" soma seu valor,
    por dentro, no bloco onde esse Centro de Custo já tem uso real (primeiro bloco encontrado, na
    ordem de BLOCOS_COMPOSICAO); item com o checkbox "considerar no orçamento" desmarcado nunca
    entra aqui.
    filtro opcional: {bloco, fabricante, centro_custo_id} — filtra itens pelos mesmos critérios
    dos filtros da página principal da Tela 10."""
    filtro = filtro or {}
    f_bloco = filtro.get("bloco") or None
    f_fab = filtro.get("fabricante") or None
    f_cc = str(filtro.get("centro_custo_id") or "") or None

    def _passa_filtro(it):
        if f_fab and it.get("fabricante") != f_fab:
            return False
        if f_cc and str(it.get("centro_custo_id") or "") != f_cc:
            return False
        return True

    resultado = {}
    ordem = []
    for bloco in BLOCOS_COMPOSICAO:
        if bloco == BLOCO_COMISSOES_INDICACAO:
            continue
        if f_bloco and bloco != f_bloco:
            continue
        itens_brutos = [it for it in dados["blocos"].get(bloco, []) if it.get("incluir_orcamento", True)]
        itens = _ordenar_itens_orcamento([it for it in itens_brutos if _passa_filtro(it)], bloco)
        linhas = [{"descricao": it["descricao"], "unidade": it.get("unidade") or "-",
                    "quantidade": it["quantidade"], "cc": it.get("centro_custo_descricao"),
                    "valor": it["valor_venda_negociacao"] or 0,
                    "tipo_faturamento": it.get("tipo_faturamento") or "Próprio"} for it in itens]
        resultado[bloco] = {"itens": linhas, "total": sum(i["valor"] for i in linhas), "extra_por_cc": {}}
        ordem.append(bloco)

    bloco_por_cc = {}
    for bloco in ordem:
        for it in dados["blocos"].get(bloco, []):
            cc_id = it.get("centro_custo_id")
            if cc_id and it.get("incluir_orcamento", True) and _passa_filtro(it) and cc_id not in bloco_por_cc:
                bloco_por_cc[cc_id] = bloco

    for it in dados["blocos"].get(BLOCO_COMISSOES_INDICACAO, []):
        cc_id = it.get("centro_custo_id")
        if not cc_id or not it.get("incluir_orcamento", True):
            continue
        if f_fab:
            continue
        if f_cc and str(cc_id) != f_cc:
            continue
        bloco_alvo_nome = bloco_por_cc.get(cc_id)
        if not bloco_alvo_nome:
            continue
        bloco_alvo = resultado[bloco_alvo_nome]
        valor = it["valor_venda_negociacao"] or 0
        bloco_alvo["total"] += valor
        chave = it.get("centro_custo_descricao") or "Sem Centro de Custo"
        bloco_alvo["extra_por_cc"][chave] = bloco_alvo["extra_por_cc"].get(chave, 0) + valor

    total_geral = sum(b["total"] for b in resultado.values())
    return {"ordem": ordem, "blocos": resultado, "total_geral": total_geral}


def valor_total_proposta(db: Session, dados: dict) -> float:
    """Mesmo total da "Tabela de Orçamento" (ver tabela_orcamento acima / tela17.js
    t17_calcularTabelaOrcamento)."""
    return tabela_orcamento(dados)["total_geral"]


def _ajustar_dia_util(data: datetime.date) -> datetime.date:
    """Sábado antecipa pra sexta, domingo posterga pra segunda (regra explícita do usuário,
    2026-08-06)."""
    if data.weekday() == 5:
        return data - datetime.timedelta(days=1)
    if data.weekday() == 6:
        return data + datetime.timedelta(days=1)
    return data


def listar_agenda_pagamento(db: Session, projeto_id: int) -> dict:
    config = db.query(m.CondicaoPagamentoProjeto).filter_by(projeto_id=projeto_id).first()
    parcelas = (db.query(m.CondicaoPagamentoParcela).filter_by(projeto_id=projeto_id)
                .order_by(m.CondicaoPagamentoParcela.ordem).all())
    return {
        "config": {
            "percentual_sinal": config.percentual_sinal,
            "percentual_retencao": config.percentual_retencao or 0,  # SE-306
            "data_sinal": config.data_sinal,
            "quantidade_parcelas": config.quantidade_parcelas,
            "periodicidade_dias": config.periodicidade_dias,
        } if config else None,
        "fechada": config.fechada if config else False,
        "parcelas": [{"id": p.id, "ordem": p.ordem, "descricao": p.descricao,
                       "data": p.data, "valor": p.valor} for p in parcelas],
        "total": sum(p.valor for p in parcelas),
    }


def gerar_agenda_pagamento(db: Session, projeto_id: int, percentual_sinal: float,
                            data_sinal_str: str, quantidade_parcelas: int,
                            periodicidade_dias: int,
                            percentual_retencao: float = 0) -> dict:
    """SE-306: Gera Sinal + N parcelas iguais + Retenção (opcional) sobre o Valor Total da Proposta.
    Retenção = % do total retido para a última linha, com data na mesma periodicidade após a última
    parcela. Parcelas = (Total - Sinal - Retenção) / N. Última parcela absorve arredondamento.
    As linhas geradas ficam editáveis depois (ver PUT /condicao-pagamento/parcela/{id}) — regerar
    substitui qualquer edição manual feita na agenda anterior."""
    dados = montar_composicao(db, projeto_id)
    total = valor_total_proposta(db, dados)
    data_sinal = datetime.date.fromisoformat(data_sinal_str)

    valor_sinal = round(total * (percentual_sinal or 0), 2)
    valor_retencao = round(total * (percentual_retencao or 0), 2)
    saldo_parcelas = total - valor_sinal - valor_retencao
    qtd = quantidade_parcelas or 0
    valor_parcela = round(saldo_parcelas / qtd, 2) if qtd else 0.0

    db.query(m.CondicaoPagamentoParcela).filter_by(projeto_id=projeto_id).delete()

    db.add(m.CondicaoPagamentoParcela(
        projeto_id=projeto_id, ordem=0, descricao="Sinal de Negócio",
        data=_ajustar_dia_util(data_sinal).isoformat(), valor=valor_sinal))

    soma_parcelas = 0.0
    for i in range(1, qtd + 1):
        data_i = _ajustar_dia_util(data_sinal + datetime.timedelta(days=periodicidade_dias * i))
        valor_i = valor_parcela if i < qtd else round(saldo_parcelas - soma_parcelas, 2)
        soma_parcelas += valor_i
        db.add(m.CondicaoPagamentoParcela(
            projeto_id=projeto_id, ordem=i, descricao=f"Parc. {i:02d}",
            data=data_i.isoformat(), valor=valor_i))

    # SE-306: linha de Retenção após a última parcela (mesma periodicidade)
    if valor_retencao:
        data_ret = _ajustar_dia_util(data_sinal + datetime.timedelta(days=periodicidade_dias * (qtd + 1)))
        db.add(m.CondicaoPagamentoParcela(
            projeto_id=projeto_id, ordem=qtd + 1, descricao="Retenção",
            data=data_ret.isoformat(), valor=valor_retencao))

    config = db.query(m.CondicaoPagamentoProjeto).filter_by(projeto_id=projeto_id).first()
    if not config:
        config = m.CondicaoPagamentoProjeto(projeto_id=projeto_id)
        db.add(config)
    config.percentual_sinal = percentual_sinal
    config.percentual_retencao = percentual_retencao
    config.data_sinal = data_sinal_str
    config.quantidade_parcelas = quantidade_parcelas
    config.periodicidade_dias = periodicidade_dias

    db.commit()
    return listar_agenda_pagamento(db, projeto_id)
