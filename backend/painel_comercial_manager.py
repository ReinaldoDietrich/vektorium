# -*- coding: utf-8 -*-
"""SE-258 — Gerenciador do Painel Comercial (.vkpc).

O banco .vkpc é um SQLite dedicado em pasta de rede configurável.
Mantém o histórico de propostas geradas, status, versões e snapshots financeiros.
Independente do banco local (carga_termica.db) — dados NÃO viajam com .vek."""

import json
import os
import sqlite3
import logging
from datetime import datetime
from pathlib import Path

_log = logging.getLogger(__name__)

_APPDATA = os.environ.get("VEKTORIUM_APPDATA")
_CONFIG_FILE = "painel_comercial_path"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

CREATE TABLE IF NOT EXISTS proposta_registro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo_base TEXT NOT NULL,
    codigo_projeto TEXT,
    cliente TEXT,
    cidade TEXT,
    vendedor_principal TEXT,
    status TEXT DEFAULT 'Emitida',
    probabilidade REAL DEFAULT 20,
    data_criacao TEXT,
    data_atualizacao TEXT,
    data_fechamento TEXT,
    motivo_perda TEXT,
    desconto_pct REAL DEFAULT 0,
    observacoes TEXT
);

CREATE TABLE IF NOT EXISTS proposta_versao (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    registro_id INTEGER NOT NULL REFERENCES proposta_registro(id),
    codigo_revisao TEXT NOT NULL,
    revisao INTEGER DEFAULT 0,
    data_geracao TEXT,
    valor_total REAL DEFAULT 0,
    custo_total REAL DEFAULT 0,
    margem_pct REAL DEFAULT 0,
    impostos_total REAL DEFAULT 0,
    comissao_total REAL DEFAULT 0,
    soma_comissao_pct REAL DEFAULT 0,
    receita_liquida REAL DEFAULT 0,
    resultado REAL DEFAULT 0,
    vendedores_json TEXT,
    blocos_json TEXT,
    comentario TEXT
);

CREATE INDEX IF NOT EXISTS idx_registro_codigo ON proposta_registro(codigo_base);
CREATE INDEX IF NOT EXISTS idx_versao_registro ON proposta_versao(registro_id);
"""

_PROBABILIDADE_STATUS = {
    "Emitida": 20,
    "Em Negociação": 40,
    "Proposta Final": 70,
    "Fechada": 100,
    "Perdida": 0,
    "Cancelada": 0,
}

STATUS_VALIDOS = list(_PROBABILIDADE_STATUS.keys())


def _agora():
    return datetime.now().isoformat(timespec="seconds")


def _caminho_config():
    if _APPDATA:
        return Path(_APPDATA) / _CONFIG_FILE
    from .database import BASE_DIR
    return BASE_DIR / _CONFIG_FILE


class PainelComercialManager:
    def __init__(self):
        self._conn = None
        self._pasta = None

    @property
    def configurado(self):
        return self._conn is not None

    def _ler_pasta_config(self):
        p = _caminho_config()
        if p.exists():
            txt = p.read_text(encoding="utf-8").strip()
            if txt:
                return txt
        return None

    def _salvar_pasta_config(self, pasta: str):
        p = _caminho_config()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(pasta, encoding="utf-8")

    def configurar_pasta(self, pasta: str):
        pasta = pasta.strip()
        if not pasta:
            raise ValueError("Caminho não pode ser vazio.")
        self._salvar_pasta_config(pasta)
        self.fechar()
        if not self.abrir():
            raise RuntimeError(f"Não foi possível acessar ou criar o arquivo: {pasta}")

    def abrir(self):
        if self._conn:
            return True
        pasta = self._ler_pasta_config()
        if not pasta:
            return False
        cfg_path = Path(pasta)
        if cfg_path.suffix.lower() == ".vkpc":
            db_path = cfg_path
        else:
            db_path = cfg_path / "painel_comercial.vkpc"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = sqlite3.connect(str(db_path), timeout=10, check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._conn.execute("UPDATE proposta_registro SET status='Fechada' WHERE status='Ganha'")
            # SE-316: migração — coluna versao_fechada_id para rastrear qual revisão
            # foi aceita pelo cliente ao fechar a proposta (confiabilidade do painel)
            cols = [r[1] for r in self._conn.execute("PRAGMA table_info(proposta_registro)").fetchall()]
            if "versao_fechada_id" not in cols:
                self._conn.execute(
                    "ALTER TABLE proposta_registro ADD COLUMN versao_fechada_id INTEGER "
                    "REFERENCES proposta_versao(id)"
                )
            self._conn.commit()
            self._pasta = pasta
            return True
        except Exception as e:
            _log.warning("Painel comercial: erro ao abrir %s: %s", db_path, e)
            self._conn = None
            return False

    def fechar(self):
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
            self._pasta = None

    def status(self):
        pasta = self._ler_pasta_config()
        # SE-317: informar se o arquivo configurado não foi encontrado,
        # para que o frontend exiba toast sem bloquear a tela
        erro = None
        if pasta and self._conn is None:
            erro = f"Arquivo não encontrado: {pasta}"
        return {
            "configurado": self._conn is not None,
            "pasta": pasta or None,
            "aberto": self._conn is not None,
            "erro": erro,
        }

    def registrar_proposta(self, db_local, projeto_id: int, vendedor_id: int = None):
        """SE-314: vendedor_id recebido da proposta para registrar o vendedor correto."""
        if not self._conn:
            if not self.abrir():
                return None
        from . import models as m
        from . import composicao_preco as cp

        proj = db_local.get(m.Projeto, projeto_id)
        if not proj:
            return None

        codigo_base = proj.codigo_base or proj.codigo_projeto or ""
        agora = _agora()

        # SE-316: determinar vendedor ANTES do if/else para usar no UPDATE de registros
        # existentes também (antes só era usado no INSERT de registros novos)
        # SE-314: usar vendedor selecionado na proposta quando fornecido,
        # em vez de pegar o primeiro da lista de comissão (que era sempre o primeiro cadastrado)
        vendedor_principal = ""
        if vendedor_id:
            v_obj = db_local.get(m.Vendedor, vendedor_id)
            if v_obj:
                vendedor_principal = v_obj.nome or ""
        if not vendedor_principal:
            vendedores = (
                db_local.query(m.ComissaoVendedorProjeto)
                .filter_by(projeto_id=projeto_id)
                .all()
            )
            if vendedores:
                v = vendedores[0]
                if v.vendedor:
                    vendedor_principal = v.vendedor.nome or ""

        cur = self._conn.cursor()
        cur.execute("SELECT id, status FROM proposta_registro WHERE codigo_base = ?", (codigo_base,))
        row = cur.fetchone()

        if row:
            reg_id, status_atual = row
            # SE-316: ao re-registrar proposta, atualizar vendedor/cliente/cidade/codigo_projeto
            # para manter dados do painel sincronizados com o projeto atual
            if status_atual in ("Fechada", "Perdida"):
                cur.execute(
                    "UPDATE proposta_registro SET status = 'Em Negociação', "
                    "probabilidade = 40, data_atualizacao = ?, data_fechamento = NULL, "
                    "motivo_perda = NULL, vendedor_principal = ?, cliente = ?, "
                    "cidade = ?, codigo_projeto = ? WHERE id = ?",
                    (agora, vendedor_principal, proj.cliente or "",
                     proj.cidade_instalacao or "", proj.codigo_projeto or "", reg_id),
                )
            else:
                cur.execute(
                    "UPDATE proposta_registro SET data_atualizacao = ?, "
                    "vendedor_principal = ?, cliente = ?, cidade = ?, "
                    "codigo_projeto = ? WHERE id = ?",
                    (agora, vendedor_principal, proj.cliente or "",
                     proj.cidade_instalacao or "", proj.codigo_projeto or "", reg_id),
                )
        else:
            cur.execute(
                "INSERT INTO proposta_registro "
                "(codigo_base, codigo_projeto, cliente, cidade, vendedor_principal, "
                "status, probabilidade, data_criacao, data_atualizacao) "
                "VALUES (?, ?, ?, ?, ?, 'Emitida', 20, ?, ?)",
                (
                    codigo_base,
                    proj.codigo_projeto or "",
                    proj.cliente or "",
                    proj.cidade_instalacao or "",
                    vendedor_principal,
                    agora,
                    agora,
                ),
            )
            reg_id = cur.lastrowid

        try:
            # SE-316D: sincronizar=True para que os valores gravados no painel sejam
            # idênticos aos da Tela 17 (antes era False e os valores divergiam)
            dados_tudo = cp.obter_tudo(db_local, projeto_id, sincronizar=True)
            dre = dados_tudo["dre"]
            com = dados_tudo["comissionamento"]
            resumo = dados_tudo["resumo"]
        except Exception:
            dre = {}
            com = {"itens": [], "total_comissoes": 0}
            resumo = {"total_geral": {}}

        vendedores_list = []
        for item in com.get("itens", []):
            vendedores_list.append({
                "nome": item.get("vendedor_nome", ""),
                "percentual": item.get("percentual", 0),
                "valor": item.get("comissao_r", 0),
            })

        blocos_dict = {}
        for b in resumo.get("blocos", []):
            nome = b.get("bloco", "")
            sub = b.get("subtotal", {})
            blocos_dict[nome] = sub.get("valor_venda_negociacao", 0)

        receita_bruta = dre.get("receita_bruta", 0)
        custo = dre.get("custo", 0)
        margem_pct = dre.get("margem_liquida_pct", 0) or 0

        soma_pct = sum(v.get("percentual", 0) for v in vendedores_list)

        rev = proj.revisao or 0
        codigo_rev = f"{proj.codigo_projeto or ''}-R{rev:02d}"
        vendedores_j = json.dumps(vendedores_list, ensure_ascii=False)
        blocos_j = json.dumps(blocos_dict, ensure_ascii=False)

        # SE-316D: se já existe versão com mesma revisão, ATUALIZAR em vez de duplicar.
        # Antes sempre fazia INSERT, criando versões duplicadas com valores divergentes.
        cur.execute(
            "SELECT id FROM proposta_versao WHERE registro_id = ? AND revisao = ?",
            (reg_id, rev),
        )
        versao_existente = cur.fetchone()
        if versao_existente:
            cur.execute(
                "UPDATE proposta_versao SET "
                "codigo_revisao = ?, data_geracao = ?, "
                "valor_total = ?, custo_total = ?, margem_pct = ?, impostos_total = ?, "
                "comissao_total = ?, soma_comissao_pct = ?, receita_liquida = ?, resultado = ?, "
                "vendedores_json = ?, blocos_json = ? "
                "WHERE id = ?",
                (
                    codigo_rev, agora,
                    receita_bruta, custo, margem_pct * 100,
                    dre.get("impostos", 0),
                    com.get("total_comissoes", 0), soma_pct,
                    dre.get("receita_liquida", 0), dre.get("resultado", 0),
                    vendedores_j, blocos_j,
                    versao_existente[0],
                ),
            )
        else:
            cur.execute(
                "INSERT INTO proposta_versao "
                "(registro_id, codigo_revisao, revisao, data_geracao, "
                "valor_total, custo_total, margem_pct, impostos_total, "
                "comissao_total, soma_comissao_pct, receita_liquida, resultado, "
                "vendedores_json, blocos_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    reg_id, codigo_rev, rev, agora,
                    receita_bruta, custo, margem_pct * 100,
                    dre.get("impostos", 0),
                    com.get("total_comissoes", 0), soma_pct,
                    dre.get("receita_liquida", 0), dre.get("resultado", 0),
                    vendedores_j, blocos_j,
                ),
            )

        self._conn.commit()
        return reg_id

    def listar_registros(self, status=None, vendedor=None, dias=None):
        if not self._conn:
            if not self.abrir():
                return []
        sql = "SELECT * FROM proposta_registro WHERE 1=1"
        params = []
        if status:
            sql += " AND status = ?"
            params.append(status)
        if vendedor:
            sql += " AND vendedor_principal LIKE ?"
            params.append(f"%{vendedor}%")
        if dias:
            from datetime import timedelta
            corte = (datetime.now() - timedelta(days=int(dias))).isoformat(timespec="seconds")
            sql += " AND data_criacao >= ?"
            params.append(corte)
        sql += " ORDER BY data_atualizacao DESC"
        cur = self._conn.cursor()
        cur.execute(sql, params)
        cols = [d[0] for d in cur.description]
        registros = [dict(zip(cols, row)) for row in cur.fetchall()]
        for reg in registros:
            # SE-316: usar valor da revisão fechada (versao_fechada_id) quando disponível,
            # senão fallback para última revisão — confiabilidade do painel comercial
            vfid = reg.get("versao_fechada_id")
            if vfid:
                cur.execute(
                    "SELECT valor_total, margem_pct FROM proposta_versao WHERE id = ?",
                    (vfid,),
                )
                vrow = cur.fetchone()
            else:
                vrow = None
            if not vrow:
                cur.execute(
                    "SELECT valor_total, margem_pct FROM proposta_versao "
                    "WHERE registro_id = ? ORDER BY revisao DESC, id DESC LIMIT 1",
                    (reg["id"],),
                )
                vrow = cur.fetchone()
            reg["_valor_ultimo"] = vrow[0] if vrow else 0
            reg["_margem_ultimo"] = vrow[1] if vrow else 0
        return registros

    def obter_registro(self, reg_id: int):
        if not self._conn:
            if not self.abrir():
                return None
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM proposta_registro WHERE id = ?", (reg_id,))
        cols = [d[0] for d in cur.description]
        row = cur.fetchone()
        if not row:
            return None
        registro = dict(zip(cols, row))
        cur.execute(
            "SELECT * FROM proposta_versao WHERE registro_id = ? ORDER BY revisao DESC, id DESC",
            (reg_id,),
        )
        vcols = [d[0] for d in cur.description]
        registro["versoes"] = [dict(zip(vcols, r)) for r in cur.fetchall()]
        return registro

    def atualizar_status(self, reg_id: int, novo_status: str, motivo_perda: str = None,
                         versao_id: int = None):
        """SE-316: versao_id identifica qual revisão o cliente aceitou ao fechar."""
        if not self._conn:
            if not self.abrir():
                return None
        if novo_status not in STATUS_VALIDOS:
            raise ValueError(f"Status inválido: {novo_status}")
        agora = _agora()
        prob = _PROBABILIDADE_STATUS.get(novo_status, 0)
        data_fech = agora if novo_status in ("Fechada", "Perdida", "Cancelada") else None

        # SE-316: gravar versao_fechada_id quando status é "Fechada" para rastrear
        # qual revisão foi aceita pelo cliente (confiabilidade do painel comercial)
        vfech = versao_id if novo_status == "Fechada" and versao_id else None

        cur = self._conn.cursor()
        cur.execute(
            "UPDATE proposta_registro SET status = ?, probabilidade = ?, "
            "data_atualizacao = ?, data_fechamento = ?, motivo_perda = ?, "
            "versao_fechada_id = ? WHERE id = ?",
            (novo_status, prob, agora, data_fech, motivo_perda, vfech, reg_id),
        )
        self._conn.commit()
        if novo_status == "Fechada":
            try:
                from .routers.painel_compras import importar_projeto_fechado
                reg = self.obter_registro(reg_id)
                if reg:
                    importar_projeto_fechado(reg)
            except Exception:
                pass
        return self.obter_registro(reg_id)

    def atualizar_registro(self, reg_id: int, campos: dict):
        if not self._conn:
            if not self.abrir():
                return None
        permitidos = {"observacoes", "desconto_pct", "vendedor_principal"}
        updates = []
        params = []
        for k, v in campos.items():
            if k in permitidos:
                updates.append(f"{k} = ?")
                params.append(v)
        if not updates:
            return self.obter_registro(reg_id)
        updates.append("data_atualizacao = ?")
        params.append(_agora())
        params.append(reg_id)
        self._conn.cursor().execute(
            f"UPDATE proposta_registro SET {', '.join(updates)} WHERE id = ?", params
        )
        self._conn.commit()
        return self.obter_registro(reg_id)

    def dados_dashboard(self):
        if not self._conn:
            if not self.abrir():
                return {}
        cur = self._conn.cursor()

        # SE-316: subquery COALESCE — usa valor da revisão fechada (versao_fechada_id)
        # quando disponível, senão fallback para última revisão. Garante confiabilidade
        # das estatísticas comerciais.
        _VQ = (
            "COALESCE("
            "(SELECT v.valor_total FROM proposta_versao v "
            "WHERE v.id = proposta_registro.versao_fechada_id), "
            "(SELECT v.valor_total FROM proposta_versao v "
            "WHERE v.registro_id = proposta_registro.id "
            "ORDER BY v.revisao DESC, v.id DESC LIMIT 1))"
        )

        cur.execute(
            "SELECT status, COUNT(*), SUM(COALESCE(" + _VQ + ", 0)) "
            "FROM proposta_registro GROUP BY status"
        )
        por_status = {}
        total_pipeline = 0
        total_forecast = 0
        total_fechadas = 0
        total_perdidas = 0
        n_fechadas = 0
        n_perdidas = 0
        for status, count, valor in cur.fetchall():
            prob = _PROBABILIDADE_STATUS.get(status, 0)
            por_status[status] = {"count": count, "valor": valor or 0, "forecast": (valor or 0) * prob / 100}
            if status not in ("Fechada", "Perdida", "Cancelada"):
                total_pipeline += valor or 0
                total_forecast += (valor or 0) * prob / 100
            if status == "Fechada":
                total_fechadas += valor or 0
                n_fechadas += count
            elif status == "Perdida":
                n_perdidas += count

        win_rate = (n_fechadas / (n_fechadas + n_perdidas) * 100) if (n_fechadas + n_perdidas) > 0 else 0

        cur.execute(
            "SELECT vendedor_principal, status, COUNT(*), "
            "SUM(COALESCE(" + _VQ + ", 0)) "
            "FROM proposta_registro GROUP BY vendedor_principal, status"
        )
        por_vendedor_raw = {}
        for vendedor, status, count, valor in cur.fetchall():
            if vendedor not in por_vendedor_raw:
                por_vendedor_raw[vendedor] = {}
            por_vendedor_raw[vendedor][status] = {"count": count, "valor": valor or 0}

        por_vendedor = {}
        for vend, stats in por_vendedor_raw.items():
            n_f = stats.get("Fechada", {}).get("count", 0)
            n_p = stats.get("Perdida", {}).get("count", 0)
            v_total = sum(s["valor"] for s in stats.values())
            v_fechado = stats.get("Fechada", {}).get("valor", 0)
            n_total = sum(s["count"] for s in stats.values())
            n_at = sum(s["count"] for st, s in stats.items() if st not in ("Fechada", "Perdida", "Cancelada"))
            wr = (n_f / (n_f + n_p) * 100) if (n_f + n_p) > 0 else 0
            tm = v_total / n_total if n_total > 0 else 0
            por_vendedor[vend] = {
                "por_status": stats,
                "n_ativas": n_at,
                "n_fechadas": n_f,
                "n_perdidas": n_p,
                "valor_total": round(v_total, 2),
                "valor_fechado": round(v_fechado, 2),
                "win_rate": round(wr, 1),
                "ticket_medio": round(tm, 2),
            }

        cur.execute("SELECT COUNT(*) FROM proposta_registro WHERE status NOT IN ('Fechada','Perdida','Cancelada')")
        n_ativas = cur.fetchone()[0]

        cur.execute(
            "SELECT AVG(COALESCE(" + _VQ + ", 0)) "
            "FROM proposta_registro WHERE status NOT IN ('Cancelada')"
        )
        ticket_medio = cur.fetchone()[0] or 0

        cur.execute(
            "SELECT AVG(CAST(julianday(data_fechamento) - julianday(data_criacao) AS REAL)) "
            "FROM proposta_registro WHERE data_fechamento IS NOT NULL AND data_criacao IS NOT NULL"
        )
        ciclo_medio = cur.fetchone()[0] or 45

        velocity = (n_ativas * ticket_medio * win_rate / 100 / ciclo_medio) if ciclo_medio > 0 else 0

        cur.execute(
            "SELECT strftime('%%Y-%%m', data_criacao) AS mes, "
            "COUNT(*) AS emitidas, "
            "SUM(CASE WHEN status = 'Fechada' THEN 1 ELSE 0 END) AS fechadas, "
            "SUM(COALESCE(" + _VQ + ", 0)) AS valor_emitido, "
            "SUM(CASE WHEN status = 'Fechada' THEN COALESCE(" + _VQ + ", 0) ELSE 0 END) AS valor_fechado "
            "FROM proposta_registro "
            "WHERE data_criacao IS NOT NULL "
            "GROUP BY mes ORDER BY mes"
        )
        sazonalidade = []
        for row in cur.fetchall():
            sazonalidade.append({
                "mes": row[0], "emitidas": row[1], "fechadas": row[2],
                "valor_emitido": round(row[3] or 0, 2),
                "valor_fechado": round(row[4] or 0, 2),
            })

        cur.execute(
            "SELECT codigo_projeto, codigo_base, "
            "CAST(julianday(data_fechamento) - julianday(data_criacao) AS INTEGER) AS dias, "
            "COALESCE(" + _VQ + ", 0) AS valor "
            "FROM proposta_registro "
            "WHERE status = 'Fechada' AND data_fechamento IS NOT NULL AND data_criacao IS NOT NULL "
            "ORDER BY data_fechamento DESC"
        )
        maturacao = []
        for row in cur.fetchall():
            maturacao.append({
                "codigo": row[0] or row[1] or "?",
                "dias": row[2] or 0,
                "valor": round(row[3] or 0, 2),
            })

        return {
            "por_status": por_status,
            "por_vendedor": por_vendedor,
            "sazonalidade": sazonalidade,
            "maturacao": maturacao,
            "totais": {
                "pipeline": total_pipeline,
                "forecast": total_forecast,
                "fechadas": total_fechadas,
                "n_ativas": n_ativas,
                "n_fechadas": n_fechadas,
                "n_perdidas": n_perdidas,
                "win_rate": round(win_rate, 1),
                "ticket_medio": round(ticket_medio, 2),
                "ciclo_medio": round(ciclo_medio, 1),
                "velocity": round(velocity, 2),
            },
        }

    def adicionar_comentario(self, versao_id: int, comentario: str):
        if not self._conn:
            if not self.abrir():
                return None
        self._conn.cursor().execute(
            "UPDATE proposta_versao SET comentario = ? WHERE id = ?",
            (comentario, versao_id),
        )
        self._conn.commit()

    def excluir_registro(self, reg_id: int):
        if not self._conn:
            if not self.abrir():
                return False
        cur = self._conn.cursor()
        cur.execute("DELETE FROM proposta_versao WHERE registro_id = ?", (reg_id,))
        cur.execute("DELETE FROM proposta_registro WHERE id = ?", (reg_id,))
        self._conn.commit()
        return cur.rowcount > 0

    # SE-316E: atualizar valores do registro com dados atuais do projeto (DRE)
    # Chamado ao abrir detalhe no painel — mantém valores sincronizados sem
    # precisar emitir nova proposta DOCX
    def atualizar_valores_registro(self, db_sqlalchemy, reg_id: int):
        """Atualiza valor_total/custo/margem/comissão da última versão do registro
        com dados atuais do projeto. Pula registros Fechada/Perdida/Cancelada e
        projetos com Projeto.fechado=True (dados estáticos)."""
        if not self._conn:
            if not self.abrir():
                return None
        from . import models as m_local
        from . import composicao_preco as cp_local

        cur = self._conn.cursor()
        cur.execute("SELECT codigo_base, status FROM proposta_registro WHERE id = ?",
                    (reg_id,))
        row = cur.fetchone()
        if not row:
            return None
        codigo_base, status_atual = row
        if status_atual in ("Fechada", "Perdida", "Cancelada"):
            return {"atualizado": False, "motivo": "status_estatico"}

        proj = (db_sqlalchemy.query(m_local.Projeto)
                .filter_by(codigo_base=codigo_base)
                .order_by(m_local.Projeto.id.desc()).first())
        if not proj:
            return {"atualizado": False, "motivo": "projeto_nao_encontrado"}
        if proj.fechado:
            return {"atualizado": False, "motivo": "projeto_fechado"}

        try:
            dados = cp_local.obter_tudo(db_sqlalchemy, proj.id, sincronizar=True)
            dre = dados.get("dre", {})
            com = dados.get("comissionamento", {})
        except Exception:
            return {"atualizado": False, "motivo": "erro_calculo"}

        receita_bruta = dre.get("receita_bruta", 0)
        custo = dre.get("custo", 0)
        margem_pct = (dre.get("margem_liquida_pct", 0) or 0) * 100
        impostos = dre.get("impostos", 0)
        comissao_total = com.get("total_comissoes", 0)
        receita_liquida = dre.get("receita_liquida", 0)
        resultado = dre.get("resultado", 0)

        vendedores_list = []
        for item in com.get("itens", []):
            vendedores_list.append({
                "nome": item.get("vendedor_nome", ""),
                "percentual": item.get("percentual", 0),
                "valor": item.get("comissao_r", 0),
            })
        soma_pct = sum(v.get("percentual", 0) for v in vendedores_list)
        vendedores_j = json.dumps(vendedores_list, ensure_ascii=False)

        cur.execute(
            "SELECT id FROM proposta_versao WHERE registro_id = ? "
            "ORDER BY revisao DESC, id DESC LIMIT 1", (reg_id,))
        ultima = cur.fetchone()
        if not ultima:
            return {"atualizado": False, "motivo": "sem_versao"}

        cur.execute(
            "UPDATE proposta_versao SET "
            "valor_total = ?, custo_total = ?, margem_pct = ?, impostos_total = ?, "
            "comissao_total = ?, soma_comissao_pct = ?, receita_liquida = ?, resultado = ?, "
            "vendedores_json = ? WHERE id = ?",
            (receita_bruta, custo, margem_pct, impostos,
             comissao_total, soma_pct, receita_liquida, resultado,
             vendedores_j, ultima[0]))
        self._conn.commit()
        return {"atualizado": True, "valor_total": receita_bruta}

    # SE-316E: excluir versão individual — permite remover revisões duplicadas
    # sem apagar todo o registro + todas as versões
    def excluir_versao(self, versao_id: int):
        """Exclui uma versão individual. Recusa excluir versao_fechada_id.
        Se o registro ficar sem versões, apaga o registro também."""
        if not self._conn:
            if not self.abrir():
                return {"ok": False, "erro": "Banco do painel não disponível."}
        cur = self._conn.cursor()
        cur.execute("SELECT registro_id FROM proposta_versao WHERE id = ?",
                    (versao_id,))
        row = cur.fetchone()
        if not row:
            return {"ok": False, "erro": "Versão não encontrada."}
        registro_id = row[0]

        cur.execute("SELECT versao_fechada_id FROM proposta_registro WHERE id = ?",
                    (registro_id,))
        reg_row = cur.fetchone()
        if reg_row and reg_row[0] == versao_id:
            return {"ok": False,
                    "erro": "Não é possível excluir a versão fechada (aceita pelo cliente)."}

        cur.execute("DELETE FROM proposta_versao WHERE id = ?", (versao_id,))
        cur.execute("SELECT COUNT(*) FROM proposta_versao WHERE registro_id = ?",
                    (registro_id,))
        restantes = cur.fetchone()[0]
        registro_removido = False
        if restantes == 0:
            cur.execute("DELETE FROM proposta_registro WHERE id = ?", (registro_id,))
            registro_removido = True
        self._conn.commit()
        return {"ok": True, "registro_removido": registro_removido}


painel_manager = PainelComercialManager()
