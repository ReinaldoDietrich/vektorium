"""Popula o banco com:
  (A) dados REAIS já fechados no projeto (Faixas de Trocas de Ar e Classes de Produto, fonte
      Resfriando/Heatcraft; calor específico de embalagem, fonte ASHRAE citada no escopo;
      4 produtos consultados na planilha real Banco_Produtos_Camaras_v1.xlsx; 19 setores de
      expositor já definidos no script);
  (B) um pequeno conjunto de EXEMPLO/TESTE (3-5 linhas) nos catálogos que ainda aguardam a
      tabela de origem real do usuário (Fase 6) — todos marcados "(exemplo/teste)" para não
      serem confundidos com dado validado de mercado.
Idempotente: não duplica se já houver dados.
"""
import json
import logging
import os
from pathlib import Path
from .database import SessionLocal, engine, Base, DB_PATH, BASE_DIR
from . import models as m

_log = logging.getLogger(__name__)

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def _migrar_colunas_faltantes():
    """Adiciona colunas que existem no modelo ORM mas ainda não existem na tabela SQLite.
    create_all só cria tabelas novas — não altera tabelas existentes. Sem isso, usuários
    que instalaram uma versão anterior ficam com HTTP 500 porque o SELECT pede colunas
    que a tabela deles não tem."""
    if "sqlite" not in str(engine.url):
        return
    from sqlalchemy import text, inspect as sa_inspect
    with engine.connect() as conn:
        inspector = sa_inspect(engine)
        for table in Base.metadata.sorted_tables:
            if table.name not in inspector.get_table_names():
                continue
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                col_type = col.type.compile(dialect=engine.dialect)
                default = ""
                if col.default is not None and col.default.arg is not None:
                    v = col.default.arg
                    if isinstance(v, bool):
                        default = f" DEFAULT {1 if v else 0}"
                    elif isinstance(v, (int, float)):
                        default = f" DEFAULT {v}"
                    elif isinstance(v, str):
                        default = f" DEFAULT '{v}'"
                conn.execute(text(
                    f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}{default}'
                ))
        conn.commit()


def _proteger_produtos_usuario():
    """Garante que registros existentes em cat_produtos com default=NULL recebam default=0,
    protegendo-os contra deleção pelo atualizar_catalogos_master()."""
    if "sqlite" not in str(engine.url):
        return
    from sqlalchemy import text
    with engine.connect() as conn:
        cols = {r[1] for r in conn.execute(text('PRAGMA table_info("cat_produtos")')).fetchall()}
        if "default" in cols:
            conn.execute(text('UPDATE "cat_produtos" SET "default" = 0 WHERE "default" IS NULL'))
            conn.commit()


def _migrar_fatores_para_projetos():
    """SE-202: para cada projeto que tenha itens de composição mas não tenha fatores-projeto,
    copia os fatores globais como fatores do projeto e remapeia fator_id dos itens."""
    if "sqlite" not in str(engine.url):
        return
    from sqlalchemy import text
    db = SessionLocal()
    try:
        projetos_com_itens = db.query(m.ComposicaoPrecoItem.projeto_id).distinct().all()
        for (pid,) in projetos_com_itens:
            existem = db.query(m.FatorVendaProjeto).filter_by(projeto_id=pid).count()
            if existem > 0:
                continue
            fatores_globais = db.query(m.FatorVenda).order_by(m.FatorVenda.ordem).all()
            mapa_ids = {}
            for fg in fatores_globais:
                fp = m.FatorVendaProjeto(
                    projeto_id=pid,
                    codigo=fg.codigo,
                    tipo=fg.tipo,
                    descricao=fg.descricao,
                    pct_margem=fg.pct_margem,
                    tipo_faturamento=fg.tipo_faturamento,
                    ordem=fg.ordem,
                    aplica_comissao=fg.aplica_comissao if fg.aplica_comissao is not None else True,
                )
                db.add(fp)
                db.flush()
                mapa_ids[fg.id] = fp.id
            itens = db.query(m.ComposicaoPrecoItem).filter_by(projeto_id=pid).all()
            for item in itens:
                if item.fator_id and item.fator_id in mapa_ids:
                    item.fator_id = mapa_ids[item.fator_id]
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def run():
    Base.metadata.create_all(bind=engine)
    _migrar_colunas_faltantes()
    _proteger_produtos_usuario()
    _migrar_fatores_para_projetos()
    db = SessionLocal()
    try:
        if db.query(m.FaixaTrocasAr).count() == 0:
            faixas = [
                ("Conservação de congelados", 40, 80),
                ("Conservação de resfriados", 40, 80),
                ("Câmaras de corte", 20, 30),
                ("Câmara de resfriamento de carne", 80, 120),
                ("Maturação de banana", 120, 200),
                ("Armazenagem de frutas/vegetais", 30, 60),
                ("Túneis de congelamento rápido", 150, 300),
                ("Salas de processo", 20, 30),
                ("Armazenagem de carne sem empacotar", 30, 60),
            ]
            for nome, mn, mx in faixas:
                db.add(m.FaixaTrocasAr(tipo_aplicacao=nome, minimo=mn, maximo=mx))

        if db.query(m.ClasseProduto).count() == 0:
            # Classe 1 (fonte Resfriando) + classes 2-5 conforme tabela "Recomendação para DT" do
            # fabricante (imagem fornecida pelo usuário) — usada também como UR interna de
            # infiltração (Q4) por câmara, no lugar de um valor global fixo.
            classes = [
                (1, 4, 5, 90, 90, "Vegetais, flores, gelo sem embalagem"),
                (2, 6, 7, 80, 85, "Armazenamentos de frigorificados em geral refrigeração, alimentos e vegetais embalados, frutas e similares"),
                (3, 7, 9, 65, 80, "Cerveja, vinho, produtos farmacêuticos, batatas, cebolas, frutas de casca dura e produtos embalados"),
                (4, 9, 10, 50, 65, "Sala de preparo, processo e cortes"),
                (5, 11, 14, 50, 65, "Armazém de cerveja, doces e armazenagem de filmes"),
            ]
            for classe, dtmin, dtmax, urmin, urmax, aplic in classes:
                db.add(m.ClasseProduto(classe=classe, dt_evap_min=dtmin, dt_evap_max=dtmax,
                                        ur_min=urmin, ur_max=urmax, aplicacao=aplic))

        if db.query(m.TipoEmbalagem).count() == 0:
            # calor específico convertido de kJ/kg.K para kcal/kg.K (÷4,1868), fonte: Script_Implementacao
            for nome, kcal in [("Nenhuma", 0.0), ("Madeira", 0.406), ("Papelão", 0.3344),
                                ("Plástico", 0.3822), ("Bins (PEAD)", 0.55)]:
                db.add(m.TipoEmbalagem(nome=nome, calor_especifico=kcal))

        if db.query(m.TipoProtecaoPorta).count() == 0:
            for nome, E, tp in [("Nenhuma", 0.0, 20), ("Cortina de tiras", 0.875, 20),
                                 ("Cortina de ar", 0.6, 20), ("Antecâmara", 0.9, 20),
                                 ("Porta Rápida", 0.0, 8), ("Porta Super Rápida", 0.0, 3),
                                 ("Dock Shelter", 0.96, 20)]:
                db.add(m.TipoProtecaoPorta(nome=nome, efetividade=E, tempo_passagem_s=tp))

        if db.query(m.SetorExpositor).count() == 0:
            setores = ["Açougue", "Bebidas", "Confeitaria", "Congelados", "Doces", "Fatiados",
                       "Fiambreria", "FLV", "Frios", "Laticínios", "Margarinas", "Massas",
                       "Padaria", "Peixaria", "Pizzas", "Queijos", "Rotisseria", "Salsicharia", "Sorvetes"]
            for s in setores:
                db.add(m.SetorExpositor(nome=s))

        if db.query(m.Produto).count() == 0:
            # 4 itens reais consultados em Banco_Produtos_Camaras_v1.xlsx (mesmos do mockup validado).
            # As demais 205 linhas da planilha NÃO foram importadas — aguardando sua confirmação
            # de que a revisão (linhas "tabela antiga"/"estimativa") já está fechada (Fase 6).
            produtos = [
                dict(nome="Carne de vaca", temp_conservacao="0 a -1", umidade_relativa="88-92",
                     tempo_conservacao="1-6 meses", pct_agua=67, ponto_congelamento=-1.95,
                     calor_esp_antes=0.77, calor_esp_depois=0.41, calor_latente=55,
                     calor_respiracao=None, classe=1, fonte_status="Resfriando"),
                dict(nome="Frango fresco", temp_conservacao="0", umidade_relativa="85-90",
                     tempo_conservacao="1 semana", pct_agua=74, ponto_congelamento=-2.8,
                     calor_esp_antes=0.79, calor_esp_depois=0.42, calor_latente=59,
                     calor_respiracao=None, classe=1, fonte_status="Resfriando"),
                dict(nome="Maçã", temp_conservacao="-1 a 4", umidade_relativa="90",
                     tempo_conservacao="3-8 meses", pct_agua=84.1, ponto_congelamento=-1.5,
                     calor_esp_antes=0.87, calor_esp_depois=0.45, calor_latente=59,
                     calor_respiracao=0.25, classe=1, fonte_status="Resfriando + Tabela antiga (respiração)"),
                dict(nome="Peixe magro", temp_conservacao=None, umidade_relativa=None,
                     tempo_conservacao=None, pct_agua=None, ponto_congelamento=-1.7,
                     calor_esp_antes=0.86, calor_esp_depois=0.45, calor_latente=68,
                     calor_respiracao=0, classe=None, fonte_status="Tabela antiga (validar contra literatura)"),
            ]
            # SE-183: Grãos e sementes — Cp via fórmula composicional ASHRAE Cap.9 + composição USDA;
            # calor_latente = pct_agua × 79.8 kcal/kg; calor_respiracao = 0 (grãos secos).
            graos_sementes = [
                dict(nome="Algodão (Semente)", temp_conservacao="5 a 15", umidade_relativa="40-60",
                     tempo_conservacao="6-12 meses", pct_agua=8.0, ponto_congelamento=-3.0,
                     calor_esp_antes=0.44, calor_esp_depois=0.38, calor_latente=6.4,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Amendoim (Cru c/ casca)", temp_conservacao="0 a 5", umidade_relativa="65",
                     tempo_conservacao="6-12 meses", pct_agua=6.5, ponto_congelamento=None,
                     calor_esp_antes=0.53, calor_esp_depois=0.45, calor_latente=5.2,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE Cap.8 Tab.3 (medido)"),
                dict(nome="Arroz (Grão c/ casca)", temp_conservacao="5 a 15", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=12.0, ponto_congelamento=-2.0,
                     calor_esp_antes=0.42, calor_esp_depois=0.36, calor_latente=9.6,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Arroz (Grão descascado)", temp_conservacao="5 a 15", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=12.0, ponto_congelamento=-2.0,
                     calor_esp_antes=0.42, calor_esp_depois=0.36, calor_latente=9.6,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Aveia (Grão)", temp_conservacao="0 a 5", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=11.0, ponto_congelamento=-2.5,
                     calor_esp_antes=0.43, calor_esp_depois=0.37, calor_latente=8.8,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Canola (Semente)", temp_conservacao="5 a 10", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=6.0, ponto_congelamento=-4.0,
                     calor_esp_antes=0.47, calor_esp_depois=0.41, calor_latente=4.8,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Cevada (Grão)", temp_conservacao="0 a 5", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=12.0, ponto_congelamento=-2.0,
                     calor_esp_antes=0.42, calor_esp_depois=0.36, calor_latente=9.6,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Gergelim (Semente)", temp_conservacao="5 a 10", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=5.0, ponto_congelamento=-5.0,
                     calor_esp_antes=0.47, calor_esp_depois=0.42, calor_latente=4.0,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Girassol (Semente)", temp_conservacao="5 a 10", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=5.0, ponto_congelamento=None,
                     calor_esp_antes=0.48, calor_esp_depois=0.42, calor_latente=4.0,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Grão-de-Bico (Seco)", temp_conservacao="5 a 10", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=11.5, ponto_congelamento=-2.5,
                     calor_esp_antes=0.42, calor_esp_depois=0.36, calor_latente=9.2,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Lentilha (Seca)", temp_conservacao="5 a 10", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=11.0, ponto_congelamento=-2.5,
                     calor_esp_antes=0.42, calor_esp_depois=0.36, calor_latente=8.8,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Linhaça (Semente)", temp_conservacao="5 a 10", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=7.0, ponto_congelamento=-4.0,
                     calor_esp_antes=0.47, calor_esp_depois=0.41, calor_latente=5.6,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Soja (Grão Seco)", temp_conservacao="5 a 15", umidade_relativa="40-65",
                     tempo_conservacao="6-12 meses", pct_agua=8.5, ponto_congelamento=-4.0,
                     calor_esp_antes=0.44, calor_esp_depois=0.37, calor_latente=6.8,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
                dict(nome="Sorgo (Grão)", temp_conservacao="0 a 5", umidade_relativa="40-60",
                     tempo_conservacao="12 meses", pct_agua=12.0, ponto_congelamento=-2.0,
                     calor_esp_antes=0.42, calor_esp_depois=0.35, calor_latente=9.6,
                     calor_respiracao=0, classe=5, fonte_status="ASHRAE/USDA composicional"),
            ]
            produtos.extend(graos_sementes)
            for p in produtos:
                p["default"] = True
                db.add(m.Produto(**p))

        # Produtos farmacêuticos/hemoderivados — adicionados mesmo em banco existente (por nome).
        # Fontes: ASHRAE Cap.9 (eq. Choi & Okos), IJHT vol.42 no.6 (2024), ASEE/ResearchGate,
        # WHO PQS E003, AABB Standards. Classe 3 = "produtos farmacêuticos" (já cadastrada).
        _farmaceuticos = [
            dict(nome="Medicamentos e Vacinas (solução aquosa)", temp_conservacao="2 a 8",
                 umidade_relativa=None, tempo_conservacao="conforme fabricante",
                 pct_agua=95, ponto_congelamento=-0.2,
                 calor_esp_antes=0.96, calor_esp_depois=0.49, calor_latente=75.8,
                 calor_respiracao=0, classe=3,
                 fonte_status="ASHRAE Cap.9 (Choi & Okos, xw=0.95) + WHO PQS E003"),
            dict(nome="Plasma Sanguíneo", temp_conservacao="≤ -18",
                 umidade_relativa=None, tempo_conservacao="12 meses",
                 pct_agua=92, ponto_congelamento=-0.59,
                 calor_esp_antes=0.94, calor_esp_depois=0.48, calor_latente=73.3,
                 calor_respiracao=0, classe=3,
                 fonte_status="IJHT vol.42 no.6 (2024) DOI 10.18280/ijht.420621"),
            dict(nome="Sangue Humano (Total)", temp_conservacao="1 a 6",
                 umidade_relativa=None, tempo_conservacao="21-42 dias",
                 pct_agua=80, ponto_congelamento=-0.53,
                 calor_esp_antes=0.88, calor_esp_depois=0.44, calor_latente=63.8,
                 calor_respiracao=0, classe=3,
                 fonte_status="ASEE/ResearchGate (Cp 3.62-3.89 kJ/kg·K) + AABB Standards"),
        ]
        _nomes_produto_existentes = {p.nome for p in db.query(m.Produto).all()}
        for p in _farmaceuticos:
            p["default"] = True
            if p["nome"] not in _nomes_produto_existentes:
                db.add(m.Produto(**p))

        # ---------- Painéis Isolantes (Kingspan, fornecedor padrão único — ver Escopo_Tela1_Tela2.docx) ----------
        if db.query(m.IsolamentoParedeTeto).count() == 0:
            for mat, esp, u in [("PIR 50mm", 50, 0.38), ("PIR 70mm", 70, 0.27), ("PIR 100mm", 100, 0.19),
                                 ("PIR 120mm", 120, 0.15), ("PIR 150mm", 150, 0.13), ("PIR 200mm", 200, 0.09),
                                 ("EPS 50mm", 50, 0.60), ("EPS 100mm", 100, 0.30), ("EPS 150mm", 150, 0.20),
                                 ("EPS 200mm", 200, 0.15), ("EPS 250mm", 250, 0.12),
                                 ("Tijolo Cerâmico Furado 15cm", 150, 2.13),
                                 ("Bloco de Concreto 15cm", 150, 2.58),
                                 ("Laje de Concreto 20cm", 200, 3.38),
                                 ("Forro de PVC (sem isolamento)", 10, 2.51)]:
                db.add(m.IsolamentoParedeTeto(material=mat, espessura_mm=esp, u_valor=u))
        else:
            _alvenaria = [
                ("Tijolo Cerâmico Furado 15cm", 150, 2.13),
                ("Bloco de Concreto 15cm", 150, 2.58),
                ("Laje de Concreto 20cm", 200, 3.38),
                ("Forro de PVC (sem isolamento)", 10, 2.51),
            ]
            for mat, esp, u in _alvenaria:
                if db.query(m.IsolamentoParedeTeto).filter_by(material=mat).count() == 0:
                    db.add(m.IsolamentoParedeTeto(material=mat, espessura_mm=esp, u_valor=u))

        if db.query(m.IsolamentoPiso).count() == 0:
            for mat, esp, u, so_acima_zero in [
                ("PIR 50mm (placa única)", 50, 0.38, False),
                ("PIR 100mm (50+50)", 100, 0.19, False),
                ("PIR 120mm (60+60)", 120, 0.15, False),
                ("PIR 150mm (75+75)", 150, 0.13, False),
                ("EPS 50mm (placa única)", 50, 0.60, False),
                ("EPS 150mm (75+75)", 150, 0.20, False),
                ("EPS 200mm (100+100)", 200, 0.15, False),
                ("Concreto (sem isolante)", None, 1.03, True),
            ]:
                db.add(m.IsolamentoPiso(material=mat, espessura_mm=esp, u_valor=u,
                                         valido_apenas_acima_zero=so_acima_zero))

        # TipoEquipamento — estimativas de mercado (não normativas, fonte não citável em norma
        # específica) para potência/fator de calor rejeitado/fator de simultaneidade por tipo de
        # equipamento comum em fundo de loja e logística. Editável em Configurações — ajustar
        # conforme dado real do fabricante sempre que disponível. Cenário 1 ASHRAE (motor e carga
        # no mesmo ambiente): calor = potência x fator_calor_rejeitado x fator_simultaneidade.
        if db.query(m.TipoEquipamento).count() == 0:
            equipamentos = [
                ("Moedor de Carne / Máquina de Moagem", 3100, 1.00, 0.50),
                ("Serra Fita", 1650, 1.00, 0.40),
                ("Fatiadora de Frios", 400, 1.00, 0.60),
                ("Amaciador de Bifes", 560, 1.00, 0.25),
                ("Embaladora/Seladora Manual", 1000, 0.85, 0.70),
                ("Seladora Automática (Termoencolhível)", 5000, 0.85, 0.60),
                ("Lavadora de Caixas/Louças", 4500, 0.60, 0.40),
                ("Compactador de Papelão/Plástico", 5600, 1.00, 0.15),
                ("Esteira Transportadora/Sorger", 3500, 1.00, 0.75),
                ("Carregador de Bateria (Empilhadeiras)", 8000, 0.15, 0.65),
                ("Terminal de Computador/Coletor (Fixo)", 200, 1.00, 1.00),
                ("Empilhadeira Elétrica (operação)", 10000, 1.00, 1.00),
                ("Transpaleteira Elétrica", 2000, 1.00, 1.00),
                ("Balança Industrial", 60, 1.00, 1.00),
                ("Paletizadora (Filme)", 3750, 1.00, 1.00),
                # Tanques pasteurizadores e quebradoras de ovos — potência considerada = Calor
                # Sensível dos Motores + Radiação Térmica do Equipamento (ponto médio da faixa).
                ("Tanque Pasteurizador 500L (Lote, Elétrico/Camisa Dupla)", 3450, 1.00, 1.00),
                ("Tanque Pasteurizador 1.000L (Lote, Elétrico/Camisa Dupla)", 5150, 1.00, 1.00),
                ("Tanque Pasteurizador 4.000L/h (Contínuo, SKID Placas/Caldeira Ext.)", 14850, 1.00, 1.00),
                ("Tanque Pasteurizador 10.000L/h (Contínuo, SKID Placas/Caldeira Ext.)", 29750, 1.00, 1.00),
                ("Quebradora de Ovos ~3.000-6.000 ovos/h", 600, 1.00, 1.00),
                ("Quebradora de Ovos ~12.000-20.000 ovos/h", 1850, 1.00, 1.00),
                ("Quebradora de Ovos ~30.000-45.000 ovos/h", 4750, 1.00, 1.00),
            ]
            for nome, pot, fu, fs in equipamentos:
                db.add(m.TipoEquipamento(nome=nome, potencia_tipica_w=pot,
                                          fator_calor_rejeitado=fu, fator_simultaneidade=fs))

        # Inversores, soft-starters e equipamento genérico por potência (SE-092).
        _CV_W = 735.5
        _potencias_cv = [0.5, 1, 1.5, 2, 3, 5, 7.5, 10, 15, 20, 25, 30, 40, 50, 60, 75,
                         100, 125, 150, 200, 250, 300, 350, 400, 500, 600, 700, 800,
                         1000, 1250, 1500, 2000]
        _nomes_existentes = {t.nome for t in db.query(m.TipoEquipamento).all()}
        for cv in _potencias_cv:
            kw = cv * 0.7355
            kw_s = f"{kw:g}" if kw == int(kw) else (f"{kw:.1f}" if kw >= 10 else f"{kw:.2f}").rstrip('0').rstrip('.')
            cv_s = f"{cv:g}"
            pot_w = cv * _CV_W
            for prefixo in ("Inversor de Frequência", "Soft-Starter"):
                nome = f"{prefixo} {cv_s}CV ({kw_s}kW)"
                if nome not in _nomes_existentes:
                    db.add(m.TipoEquipamento(nome=nome, potencia_tipica_w=pot_w,
                                              fator_calor_rejeitado=1.00, fator_simultaneidade=1.00))
                    _nomes_existentes.add(nome)
        nome_gen = "Equipamento Genérico 1kW (860 kcal/h)"
        if nome_gen not in _nomes_existentes:
            db.add(m.TipoEquipamento(nome=nome_gen, potencia_tipica_w=1000,
                                      fator_calor_rejeitado=1.00, fator_simultaneidade=1.00))

        # Condição Climática (INMET, Normal Climatológica 1991-2020) é populada por script próprio
        # (backend/scripts/importar_climatologia.py), não por seed — são ~190 estações reais.

        # Tabela 02 real do usuário ("Tabela Câmaras Simples.xlsx") — a carga não é um fator linear
        # por m², é consultada por faixa de área (ver FaixaAreaTabela02 logo abaixo). A ordem dos
        # 7 tipos aqui precisa bater com a ordem das colunas 1-7 de backend/data/tabela02_faixas.json.
        if db.query(m.TabelaTipo02).count() == 0:
            tipos = [
                ("C. Carnes, peixes ou frangos", -5),
                ("C. Laticínios, salgados, padaria, frios ou pizzas", 2),
                ("C. FLV/horti, lixo, ossos, prep. carnes aberto", 8),
                ("Prep. carnes fechado ou prep. diversos aberto", 10),
                ("Prep. div. fech., ante-câmara ou corredor refrig.", 12),
                ("C. Congelados com ante-câmara", -22),
                ("C. Congelados sem ante-câmara", -25),
            ]
            tabela02_ids = []
            for tipo, ti in tipos:
                obj = m.TabelaTipo02(tipo=tipo, temp_interna_default=ti)
                db.add(obj)
                db.flush()
                tabela02_ids.append(obj.id)

            if db.query(m.FaixaAreaTabela02).count() == 0:
                with open(os.path.join(_DATA_DIR, "tabela02_faixas.json"), encoding="utf-8") as f:
                    faixas_json = json.load(f)
                for faixa in faixas_json:
                    for tabela02_id, valor in zip(tabela02_ids, faixa["valores"]):
                        db.add(m.FaixaAreaTabela02(tabela02_id=tabela02_id, area_de=faixa["area_de"],
                                                    area_ate=faixa["area_ate"], carga_kcal_h=valor))

        if db.query(m.FatorAltura).count() == 0:
            for ate, fator in [(2.49, 0.70), (2.74, 0.80), (2.99, 0.90), (3.24, 1.00), (3.49, 1.05), (4.00, 1.12)]:
                db.add(m.FatorAltura(pe_direito_ate_m=ate, fator=fator))

        if db.query(m.FatorInsolacao).count() == 0:
            for orientacao, fator in [("Leste/Oeste (maior exposição)", 1.10), ("Norte/Sul (menor exposição)", 1.07),
                                       ("Teto/Telhado (maior exposição)", 1.18), ("Sombreado/interno", 1.0)]:
                db.add(m.FatorInsolacao(orientacao=orientacao, fator=fator))

        if db.query(m.ConfiguracaoGlobal).count() == 0:
            # pct_ajuste_simples removido: o cálculo simples é só carga tabelada (Tabela 02, por
            # faixa de área) x fator_altura x (1+fator_seguranca/100) — sem ajuste percentual
            # global extra.
            # fator_majoracao_insolacao removido: o cálculo agora usa a média da tabela
            # FatorInsolacao (por orientação), não um valor global único.
            # ur_interna_infiltracao removido: passa a vir da Classe do Produto da própria câmara.
            # ur_externa_infiltracao removido: passa a vir da estação climatológica do projeto (Tela 1).
            db.add(m.ConfiguracaoGlobal(chave="potencia_dreno_wm", valor=0,
                                         descricao="Potência da resistência de dreno (W/m) — aparece na Compilação (Res. Dreno)",
                                         pendente_confirmacao=True))
            db.add(m.ConfiguracaoGlobal(chave="potencia_portas_wm", valor=0,
                                         descricao="Potência da resistência de portas (W/m) — multiplicado pelo perímetro do vão "
                                                    "(2×altura + 2×largura) de cada câmara. Aparece na Compilação (Res. Portas)",
                                         pendente_confirmacao=True))
            db.add(m.ConfiguracaoGlobal(chave="comprimento_dreno_m", valor=0,
                                         descricao="Comprimento de resistência de dreno considerado por evaporador (m)",
                                         pendente_confirmacao=True))
            db.add(m.ConfiguracaoGlobal(chave="reducao_eev_pct", valor=15,
                                         descricao="Redução de consumo do compressor por Válvula de Expansão Eletrônica (%) — "
                                                    "global, único para todo o app (não varia por sistema)"))
            db.add(m.ConfiguracaoGlobal(chave="reducao_controle_capacidade_pct", valor=18,
                                         descricao="Redução MÁXIMA de consumo do compressor por Controle de Capacidade "
                                                    "(descarregamento mecânico de cilindros — Modo Operação), aplicada quando "
                                                    "o Sistema opera no piso de 35% de carga — decresce linearmente até 0% em "
                                                    "100% de carga. Faixa típica de literatura (descarregamento mecânico vs. "
                                                    "liga-desliga): 15%-20% — ver calculo_consumo.py"))
            db.add(m.ConfiguracaoGlobal(chave="reducao_inversor_pct", valor=40,
                                         descricao="Redução MÁXIMA de consumo do compressor por Inversor de Frequência (VFD — "
                                                    "Modo Operação), aplicada quando o Sistema opera no piso de 20% de carga — "
                                                    "decresce linearmente até 0% em 100% de carga. Faixa típica de literatura "
                                                    "(VFD vs. liga-desliga, ganho de IEER): 30%-50% — ver calculo_consumo.py"))
            db.add(m.ConfiguracaoGlobal(chave="intervalo_auto_salvamento_min", valor=5,
                                         descricao="Intervalo de auto-salvamento automático em minutos (default 5)"))
            db.add(m.ConfiguracaoGlobal(chave="intervalo_verificacao_sessao_min", valor=60,
                                         descricao="Intervalo de verificação de sessão ativa em minutos (default 60). "
                                                    "Verifica se o token JWT ainda é válido no Supabase — se revogado "
                                                    "(outro dispositivo forçou login), salva e exibe tela de login."))

        db.commit()

        for chave, valor, descricao in [
            ("fator_qtd_gas", 1.0,
             "Fator multiplicador da quantidade de gás refrigerante estimada (default 1.0)"),
            ("limite_colunas_tabelas", 7,
             "Número máximo de colunas nas tabelas da Proposta Comercial (default 7)"),
            ("material_evaporador", 1,
             "Material do evaporador: 1 = Alumínio (cp 0,22 kcal/kg·°C), 2 = Cobre (cp 0,09 kcal/kg·°C)"),
            ("temp_final_degelo", 10,
             "Temperatura final de degelo (°C) — legado, não mais usado no cálculo de degelo"),
            ("tempo_degelo_gas_quente_min", 5,
             "Tempo de degelo a gás quente por ciclo (minutos) — usado para calcular a potência (kcal/h) de dimensionamento de tubulação"),
            ("fator_cubico_serpentina_pct", 60,
             "Fator cúbico da serpentina (%) — percentual do volume do forçador considerado como gelo acumulado por ciclo de degelo"),
            ("densidade_gelo_kgm3", 300,
             "Densidade do gelo na serpentina (kg/m³) — gelo sólido industrial (default 300)"),
        ]:
            if not db.query(m.ConfiguracaoGlobal).filter_by(chave=chave).first():
                db.add(m.ConfiguracaoGlobal(chave=chave, valor=valor, descricao=descricao))
        db.commit()

        # Fabricantes/Forçadores/Válvulas de exemplo/teste foram removidos deste seed em 2026-06-30:
        # o usuário já importa catálogos reais (Excel/Word) e não quer nenhum dado fake reaparecendo
        # depois de limpar o banco — ver [[projeto-carga-termica]] na memória.

        # FatorCorrecaoForcador (global, por gás/fpi) foi substituído por FatorCorrecaoGasForcador
        # (por linha — cada fabricante publica o seu fator de correção de gás, não é um valor
        # único pro sistema inteiro).

        # BancoExpositor/ModeloExpositor (exemplo/teste) removido do seed em 2026-07-03 — usuário
        # cadastra os bancos/modelos reais manualmente na tela Configuração.

        if db.query(m.CatalogoVersao).count() == 0:
            _TABELAS_CATALOGO = [
                "cat_fabricantes", "id_comercial", "forcador_linhas", "forcador_modelos",
                "forcador_capacidades", "forcador_eletricos", "forcador_fisicos",
                "forcador_dimensionais", "forcador_fatores_gas", "forcador_importacoes",
                "uc_catalogos", "uc_unidades", "uc_eletricas", "uc_capacidades",
                "condensador_linhas", "condensador_modelos", "condensador_fatores",
                "condensador_importacoes", "polinomio_compressor",
                "valor_nominal_compressor", "faixa_operacao_compressor",
                "catalogo_comercial", "cat_modelos_valvula", "campo_catalogo",
                "campo_catalogo_opcao", "lookup_lampada",
            ]
            for tabela in _TABELAS_CATALOGO:
                db.add(m.CatalogoVersao(tabela=tabela, versao=1))

        db.commit()

        from .scripts.migrar_campos_sistema import SEED as _CAMPOS_SEED
        existentes = {c.campo_id for c in db.query(m.CampoSistema).all()}
        for campo_id, tela, rotulo, seletor_html, ordem in _CAMPOS_SEED:
            if campo_id in existentes:
                db.query(m.CampoSistema).filter_by(campo_id=campo_id).update(
                    {"tela": tela, "rotulo": rotulo, "seletor_html": seletor_html, "ordem": ordem})
            else:
                db.add(m.CampoSistema(campo_id=campo_id, tela=tela, rotulo=rotulo,
                                       seletor_html=seletor_html, ordem=ordem))
        db.commit()
    finally:
        db.close()


_TABELAS_MASTER = [
    "cat_produtos", "cat_tipos_embalagem", "cat_isolamento_parede_teto",
    "cat_isolamento_piso", "cat_tipos_equipamento", "cat_condicoes_climaticas",
    "estado_brasileiro", "dados_climatologicos_inmet",
    "cat_tabela_tipo02", "cat_faixa_area_tabela02",
    "cat_fator_altura", "cat_fator_insolacao",
    "configuracao_global", "cat_faixas_trocas_ar", "cat_classes_produto",
    "cat_setores_expositor", "cat_bancos_expositor", "cat_modelos_expositor",
    "cat_fabricantes",
    "forcador_linhas", "forcador_modelos", "forcador_capacidades",
    "forcador_eletricos", "forcador_fisicos", "forcador_dimensionais",
    "forcador_importacoes", "forcador_fatores_gas",
    "condensador_linhas", "condensador_modelos", "condensador_fatores",
    "condensador_importacoes",
    "cat_modelos_valvula", "tabela_valvula_expansao",
    "tabela_controlador_valvula", "tabela_compatibilidade_valvula",
    "uc_catalogos", "uc_unidades", "uc_eletricas", "uc_capacidades",
    "campo_catalogo", "campo_catalogo_opcao",
    "paineis_portas_lookup",
    "catalogo_comercial", "id_comercial", "campo_sistema",
    "polinomio_compressor", "valor_nominal_compressor", "faixa_operacao_compressor",
    "classificacao_sistema_compressor", "lubrificante_compressor",
    "dados_fisicos_compressor_bitzer",
    "tabela_disjuntor_termomagnetico", "tabela_disjuntor_ddr",
    "lookup_ambiente_luminotecnico", "lookup_lampada",
    "catalogo_versoes",
    "fator_venda", "item_composicao_mestre", "centro_custo",
    "vendedor", "empresa_faturamento",
]


def atualizar_catalogos_master():
    """Atualiza as tabelas de catálogo/configuração a partir do banco master empacotado no EXE.
    Usa PRAGMA user_version para só executar quando o master for mais novo que o banco do
    usuário. FK está OFF (database.py), então a ordem de DELETE/INSERT não causa violação."""
    appdata = os.environ.get("VEKTORIUM_APPDATA")
    if not appdata:
        return
    master_db = Path(appdata) / "database" / "master.db"
    if not master_db.exists():
        _log.info("[SEED] master.db não encontrado em %s, pulando", master_db)
        return
    if "sqlite" not in str(engine.url):
        return

    import sqlite3

    master_conn = sqlite3.connect(str(master_db))
    try:
        master_version = master_conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        master_conn.close()

    if master_version == 0:
        _log.info("[SEED] master.db sem user_version definido, pulando atualização")
        return

    user_conn = engine.raw_connection()
    try:
        user_version = user_conn.execute("PRAGMA user_version").fetchone()[0]
    except Exception:
        user_conn.close()
        raise

    if user_version >= master_version:
        _log.debug("[SEED] Catálogos já atualizados (user=%d, master=%d)", user_version, master_version)
        user_conn.close()
        return

    _log.info("[SEED] Atualizando catálogos: versão %d → %d", user_version, master_version)

    master_conn = sqlite3.connect(str(master_db))
    try:
        master_tables = {r[0] for r in master_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        try:
            _TABELAS_COM_DEFAULT = {
                "fator_venda", "item_composicao_mestre", "vendedor", "empresa_faturamento",
                "catalogo_comercial", "cat_produtos",
            }
            atualizadas = 0
            falhas = []
            for tabela in _TABELAS_MASTER:
                if tabela not in master_tables:
                    continue
                try:
                    info = master_conn.execute(f'PRAGMA table_info("{tabela}")').fetchall()
                    colunas = [col[1] for col in info]
                    nomes = ", ".join(f'"{c}"' for c in colunas)
                    placeholders = ", ".join(["?"] * len(colunas))
                    master_colunas = {col[1] for col in info}
                    if tabela in _TABELAS_COM_DEFAULT and "default" in master_colunas:
                        rows = master_conn.execute(f'SELECT {nomes} FROM "{tabela}" WHERE "default" = 1').fetchall()
                    else:
                        rows = master_conn.execute(f'SELECT {nomes} FROM "{tabela}"').fetchall()
                    if tabela in _TABELAS_COM_DEFAULT and "default" in {c[1] for c in user_conn.execute(f'PRAGMA table_info("{tabela}")').fetchall()}:
                        user_conn.execute(f'DELETE FROM "{tabela}" WHERE "default" = 1 OR "default" IS NULL')
                    else:
                        user_conn.execute(f'DELETE FROM "{tabela}"')
                    if rows:
                        user_conn.executemany(
                            f'INSERT OR REPLACE INTO "{tabela}" ({nomes}) VALUES ({placeholders})', rows
                        )
                    atualizadas += 1
                except Exception as e:
                    _log.error("[SEED] Falha ao atualizar tabela '%s': %s", tabela, e)
                    falhas.append(tabela)
            user_conn.execute(f"PRAGMA user_version = {master_version}")
            user_conn.commit()
            _log.info(
                "[SEED] %d tabelas atualizadas (v%d), %d falhas%s",
                atualizadas, master_version, len(falhas),
                f": {', '.join(falhas)}" if falhas else ""
            )
        except Exception as e:
            _log.error("[SEED] Erro fatal ao atualizar catálogos: %s", e)
            user_conn.rollback()
        finally:
            user_conn.close()
    finally:
        master_conn.close()


if __name__ == "__main__":
    run()
