# -*- coding: utf-8 -*-
"""SE-267 — Gerenciador do Painel de Compras (.vkpo).

Banco SQLite dedicado em pasta de rede configurável.
Recebe projetos automaticamente quando status muda para "Fechada" no Painel Comercial.
Armazena orçamento (Orçado) e itens comprados (Realizado) com NF-e.
SE-317: extensão renomeada de .vkpcompras para .vkpo — retrocompatível (abre ambas)."""

import json
import os
import sqlite3
import logging
from datetime import datetime
from pathlib import Path

_log = logging.getLogger(__name__)

_APPDATA = os.environ.get("VEKTORIUM_APPDATA")
_CONFIG_FILE = "painel_compras_path"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

CREATE TABLE IF NOT EXISTS projeto_compras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo_base TEXT NOT NULL UNIQUE,
    codigo_projeto TEXT,
    cliente TEXT,
    cidade TEXT,
    vendedor_principal TEXT,
    valor_total REAL DEFAULT 0,
    custo_total REAL DEFAULT 0,
    data_fechamento TEXT,
    data_importacao TEXT,
    observacoes TEXT
);

CREATE TABLE IF NOT EXISTS orcamento_item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    projeto_id INTEGER NOT NULL REFERENCES projeto_compras(id),
    bloco TEXT,
    descricao TEXT,
    fabricante TEXT,
    centro_custo_codigo TEXT,
    centro_custo_descricao TEXT,
    unidade TEXT,
    quantidade REAL DEFAULT 0,
    custo_unitario REAL DEFAULT 0,
    custo_total REAL DEFAULT 0,
    tipo_faturamento TEXT,
    incluir_orcamento INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS compra_item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    projeto_id INTEGER NOT NULL REFERENCES projeto_compras(id),
    orcamento_item_id INTEGER REFERENCES orcamento_item(id),
    nfe_numero TEXT,
    nfe_serie TEXT,
    nfe_chave TEXT,
    nfe_emitente TEXT,
    nfe_cnpj TEXT,
    nfe_data_emissao TEXT,
    descricao TEXT,
    unidade TEXT,
    quantidade REAL DEFAULT 0,
    valor_unitario REAL DEFAULT 0,
    valor_total REAL DEFAULT 0,
    data_registro TEXT
);

CREATE INDEX IF NOT EXISTS idx_proj_codigo ON projeto_compras(codigo_base);
CREATE INDEX IF NOT EXISTS idx_orc_projeto ON orcamento_item(projeto_id);
CREATE INDEX IF NOT EXISTS idx_compra_projeto ON compra_item(projeto_id);
CREATE INDEX IF NOT EXISTS idx_compra_orc ON compra_item(orcamento_item_id);
"""


def _agora():
    return datetime.now().isoformat(timespec="seconds")


def _caminho_config():
    if _APPDATA:
        return Path(_APPDATA) / _CONFIG_FILE
    from .database import BASE_DIR
    return BASE_DIR / _CONFIG_FILE


class PainelComprasManager:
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
        # SE-317: aceita .vkpcompras (legado) e .vkpo (novo padrão)
        if cfg_path.suffix.lower() in (".vkpcompras", ".vkpo"):
            db_path = cfg_path
            # SE-317: se arquivo legado .vkpcompras existe, renomear para .vkpo
            if db_path.suffix.lower() == ".vkpcompras" and db_path.exists():
                novo = db_path.with_suffix(".vkpo")
                try:
                    db_path.rename(novo)
                    db_path = novo
                    self._salvar_pasta_config(str(novo))
                except OSError:
                    pass  # mantém o antigo se renomear falhar
            elif db_path.suffix.lower() == ".vkpcompras" and not db_path.exists():
                db_path = db_path.with_suffix(".vkpo")
        else:
            # SE-317: pasta informada — tenta .vkpo primeiro, depois .vkpcompras (legado)
            db_path = cfg_path / "painel_compras.vkpo"
            legado = cfg_path / "painel_compras.vkpcompras"
            if legado.exists() and not db_path.exists():
                try:
                    legado.rename(db_path)
                except OSError:
                    db_path = legado  # mantém legado se renomear falhar
        db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = sqlite3.connect(str(db_path), timeout=10, check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._conn.commit()
            self._pasta = pasta
            return True
        except Exception as e:
            _log.warning("Painel compras: erro ao abrir %s: %s", db_path, e)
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

    def importar_projeto(self, codigo_base, codigo_projeto, cliente, cidade,
                         vendedor_principal, valor_total, custo_total,
                         data_fechamento, itens_orcamento):
        if not self._conn:
            if not self.abrir():
                return None
        cur = self._conn.cursor()
        cur.execute("SELECT id FROM projeto_compras WHERE codigo_base = ?", (codigo_base,))
        existente = cur.fetchone()
        agora = _agora()
        if existente:
            # SE-316D: atualizar projeto existente com dados atuais (vendedor, valores,
            # cliente, cidade). Antes retornava None e os dados ficavam congelados.
            proj_id = existente[0]
            cur.execute(
                "UPDATE projeto_compras SET codigo_projeto = ?, cliente = ?, "
                "cidade = ?, vendedor_principal = ?, valor_total = ?, "
                "custo_total = ?, data_fechamento = ? WHERE id = ?",
                (codigo_projeto, cliente, cidade, vendedor_principal,
                 valor_total, custo_total, data_fechamento, proj_id),
            )
            self._conn.commit()
            return proj_id
        cur.execute(
            "INSERT INTO projeto_compras "
            "(codigo_base, codigo_projeto, cliente, cidade, vendedor_principal, "
            "valor_total, custo_total, data_fechamento, data_importacao) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (codigo_base, codigo_projeto, cliente, cidade, vendedor_principal,
             valor_total, custo_total, data_fechamento, agora),
        )
        proj_id = cur.lastrowid
        for item in itens_orcamento:
            cur.execute(
                "INSERT INTO orcamento_item "
                "(projeto_id, bloco, descricao, fabricante, centro_custo_codigo, "
                "centro_custo_descricao, unidade, quantidade, custo_unitario, "
                "custo_total, tipo_faturamento, incluir_orcamento) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    proj_id,
                    item.get("bloco", ""),
                    item.get("descricao", ""),
                    item.get("fabricante", ""),
                    item.get("centro_custo_codigo", ""),
                    item.get("centro_custo_descricao", ""),
                    item.get("unidade", ""),
                    item.get("quantidade", 0),
                    item.get("custo_unitario", 0),
                    item.get("custo_total", 0),
                    item.get("tipo_faturamento", ""),
                    1 if item.get("incluir_orcamento", True) else 0,
                ),
            )
        self._conn.commit()
        return proj_id

    def listar_projetos(self):
        if not self._conn:
            if not self.abrir():
                return []
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM projeto_compras ORDER BY data_importacao DESC")
        cols = [d[0] for d in cur.description]
        projetos = []
        for row in cur.fetchall():
            proj = dict(zip(cols, row))
            cur2 = self._conn.cursor()
            cur2.execute(
                "SELECT COALESCE(SUM(valor_total), 0) FROM compra_item WHERE projeto_id = ?",
                (proj["id"],),
            )
            proj["_realizado_total"] = cur2.fetchone()[0]
            projetos.append(proj)
        return projetos

    def obter_projeto(self, proj_id: int):
        if not self._conn:
            if not self.abrir():
                return None
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM projeto_compras WHERE id = ?", (proj_id,))
        cols = [d[0] for d in cur.description]
        row = cur.fetchone()
        if not row:
            return None
        proj = dict(zip(cols, row))
        cur.execute(
            "SELECT * FROM orcamento_item WHERE projeto_id = ? ORDER BY id",
            (proj_id,),
        )
        ocols = [d[0] for d in cur.description]
        proj["orcamento"] = [dict(zip(ocols, r)) for r in cur.fetchall()]
        cur.execute(
            "SELECT * FROM compra_item WHERE projeto_id = ? ORDER BY data_registro DESC",
            (proj_id,),
        )
        ccols = [d[0] for d in cur.description]
        proj["compras"] = [dict(zip(ccols, r)) for r in cur.fetchall()]
        cur.execute(
            "SELECT COALESCE(SUM(valor_total), 0) FROM compra_item WHERE projeto_id = ?",
            (proj_id,),
        )
        proj["_realizado_total"] = cur.fetchone()[0]
        return proj

    def registrar_compra(self, proj_id: int, orcamento_item_id, nfe_numero,
                         nfe_serie, nfe_chave, nfe_emitente, nfe_cnpj,
                         nfe_data_emissao, descricao, unidade, quantidade,
                         valor_unitario, valor_total):
        if not self._conn:
            if not self.abrir():
                return None
        agora = _agora()
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO compra_item "
            "(projeto_id, orcamento_item_id, nfe_numero, nfe_serie, nfe_chave, "
            "nfe_emitente, nfe_cnpj, nfe_data_emissao, descricao, unidade, "
            "quantidade, valor_unitario, valor_total, data_registro) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (proj_id, orcamento_item_id, nfe_numero, nfe_serie, nfe_chave,
             nfe_emitente, nfe_cnpj, nfe_data_emissao, descricao, unidade,
             quantidade, valor_unitario, valor_total, agora),
        )
        self._conn.commit()
        return cur.lastrowid

    def dashboard(self):
        if not self._conn:
            if not self.abrir():
                return {}
        cur = self._conn.cursor()
        cur.execute("SELECT COUNT(*) FROM projeto_compras")
        n_projetos = cur.fetchone()[0]
        cur.execute("SELECT COALESCE(SUM(custo_total), 0) FROM projeto_compras")
        total_orcado = cur.fetchone()[0]
        cur.execute("SELECT COALESCE(SUM(valor_total), 0) FROM compra_item")
        total_realizado = cur.fetchone()[0]
        desvio = total_realizado - total_orcado if total_orcado else 0
        desvio_pct = (desvio / total_orcado * 100) if total_orcado else 0
        return {
            "n_projetos": n_projetos,
            "total_orcado": round(total_orcado, 2),
            "total_realizado": round(total_realizado, 2),
            "desvio": round(desvio, 2),
            "desvio_pct": round(desvio_pct, 1),
        }


compras_manager = PainelComprasManager()
