"""Gera o "Documento de Importação" (.docx) — um arquivo autoexplicativo que o usuário preenche
(cabeçalho + cola prints das tabelas do catálogo) e leva para uma conversa com o Claude (esta ou
qualquer outra, sem precisar de contexto prévio) para gerar o Excel de importação. As instruções
embutidas no próprio arquivo são o que garante isso — não dependem de memória de conversa."""
import io
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

CABECALHO_CAMPOS = [
    "Fabricante", "Linha", "Versão/Ano do Catálogo", "Espaçamento Aletas (FPI)",
    "Pé Direito Sugerido (m)", "Delta de Catálogo (°C)",
    "Tipo de Motor (AC/EC)", "Tipo de Perfil (Baixo/Médio/Alto/Túnel/Duplo Fluxo)",
    "Operação Sugerida (Salas de Preparo/Resfriados/Congelados/Congelamento Rápido)",
    "Tipo Degelo (Ar Forçado/Elétrico/Gás Quente/Ar Forçado + Elétrico)",
    "Descrição Comercial (texto livre)",
    "Coluna Dimensional = Comprimento", "Coluna Dimensional = Largura", "Coluna Dimensional = Altura",
]

# Cada fabricante publica seu próprio fator de correção de capacidade por gás refrigerante —
# preenchido manualmente pelo usuário (consultando o catálogo do fabricante), um valor por gás.
GASES_FATOR_CORRECAO = ["R-404A", "R-134a", "R-452A", "R-448A", "R-449A", "R-407C", "R-22", "R-410A"]

SECOES_TABELAS = [
    ("1. Tabela Completa de Modelos",
     "Cole abaixo o print da tabela principal do catálogo contendo: modelo, capacidades por "
     "temperatura de evaporação (kcal/h), nº e diâmetro de ventiladores, vazão de ar, dados "
     "elétricos por tensão (degelo e motores em Watts/A), dimensões, conexões (líquido, sucção, "
     "gás quente, equalização, dreno), peso, coletores, carga de gás e flecha de ar. "
     "Pode ser um ou mais prints (a tabela costuma ser larga)."),
    ("2. Dados Dimensionais (se separados)",
     "Se a tabela de dimensões NÃO estiver na tabela principal da seção 1, cole-a aqui. "
     "As colunas costumam vir com letras genéricas (A, B, C...) em vez de "
     "\"comprimento/largura/altura\" — preencha no cabeçalho acima qual letra corresponde a cada "
     "uma. Se alguma medida for FIXA para todos os modelos, digite o valor numérico direto no "
     "cabeçalho em vez de uma letra. Se já veio na seção 1, deixe em branco."),
    ("3. Nomenclatura do Código de Compra",
     "Cole abaixo o print da tabela que decompõe o código de compra do fabricante em campos "
     "(ex.: modelo \"FLA-B-4-017\" onde B = tensão, 4 = aletas, etc.). Usada para montar o código "
     "comercial automaticamente na tela do sistema. Se o catálogo não tiver essa tabela, deixe "
     "em branco."),
]

INSTRUCOES_IA = """Instruções para quem for processar este documento (IA ou humano, sem precisar de contexto prévio):

Objetivo: ler o cabeçalho preenchido (incluindo a tabela de Fator de Correção por Gás) e as
imagens/textos das seções abaixo, e gerar um arquivo .xlsx com exatamente 4 abas:

=== ABA "Forçador" ===
Estrutura: cabeçalho (linhas 1-10) + linha vazia (11) + 3 níveis de cabeçalho de colunas (12-14) + dados (15+).

Cabeçalho (coluna A = rótulo, coluna B:F mesclada = valor, I1:K1 = "Descrição Comercial:", I2:AB10 mesclado = texto):
  Linha 1: "Versão Catálogo:" + valor do cabeçalho (Versão/Ano)
  Linha 2: "Fabricante:" + valor do cabeçalho
  Linha 3: "Linha:" + valor do cabeçalho
  Linha 4: "Espaçamento Aletas:" + FPI do cabeçalho
  Linha 5: "Pé Direito Sugerido:" + PDL do cabeçalho
  Linha 6: "Delta de Catálogo:" + DT do cabeçalho
  Linha 7: "Tipo de Motor:" + AC ou EC (do cabeçalho)
  Linha 8: "Tipo de Perfil:" + Baixo/Médio/Alto/Túnel/Duplo Fluxo (do cabeçalho)
  Linha 9: "Operação Sugerida:" + Salas de Preparo/Resfriados/Congelados/Congelamento Rápido (do cabeçalho)
  Linha 10: "Tipo Degelo:" + Ar Forçado/Elétrico/Gás Quente/Ar Forçado + Elétrico (do cabeçalho)
  Célula I2 (mesclada até AB10): Descrição Comercial (do cabeçalho)

42 colunas de dados (uma linha por modelo, a partir da linha 15):
  Col A: MODELO (nome exato do catálogo)
  Col B-N: Capacidades (kcal/h) nas 13 temperaturas de evaporação: 15, 10, 5, 0, -5, -10, -15, -20, -25, -30, -35, -40, -45
  Col O: Nº Ventiladores
  Col P: Diâmetro Ventilador (mm)
  Col Q: Vazão de Ar (m³/h)
  Col R-U: 220V-1F — Degelo (Watts), Degelo (A), Motores (Watts), Motores (A)
  Col V-Y: 220V-3F — Degelo (Watts), Degelo (A), Motores (Watts), Motores (A)
  Col Z-AC: 380V-3F — Degelo (Watts), Degelo (A), Motores (Watts), Motores (A)
  Col AD: Nº Fixações
  Col AE: Comprimento (mm)
  Col AF: Largura (mm)
  Col AG: Altura (mm)
  Col AH: Linha Líquido (pol.)
  Col AI: Linha Sucção (pol.)
  Col AJ: Linha Gás Quente (pol.)
  Col AK: Válvula Equalização (pol.)
  Col AL: Dreno (pol.)
  Col AM: Peso Líquido (Kg)
  Col AN: Nº de Coletores
  Col AO: Carga de Gás (Kg)
  Col AP: Flecha de ar (m)

=== ABA "Nomenclatura" ===
6 colunas: Nome Card, Modo, Fonte Automática, Seleção (Busca do Sistema), Código Nomenclatura, Substitui "*".
Uma linha POR OPÇÃO de cada campo (Nome Card repete para cada opção do mesmo campo).
REGRA OBRIGATÓRIA: todo campo deve ter Modo = "Manual" — a IA NUNCA decide sozinha se um campo
é "Automático", "Fixo" ou "Ignorar Campo". Só use outro Modo se o usuário pedir explicitamente.
CARD OBRIGATÓRIO: incluir "Modelo Pesquisa" com Modo = "Modelo Pesquisa" (sem opções).
Fonte Automática: deixar em branco (só se aplica quando Modo = "Automático", decisão do usuário).
Substitui "*": preencher com "*" se o campo substitui o caractere coringa "*" no nome do modelo (ex.: "FM*108"). Deixar em branco caso contrário.

=== ABA "Fator Correção" ===
2 colunas: Gás Refrigerante, Fator Correção Catálogo.
Uma linha por gás da tabela de fator de correção do cabeçalho. Se o gás não tem fator, não incluir.

=== ABA "BC" ===
Aba de referência com listas de validação (auto-gerada pelo sistema — NÃO gerar manualmente).

SEM AUTONOMIA: quem processa este documento não tem autonomia para tomar decisões de mapeamento,
valor ou estrutura além do que está literalmente escrito no cabeçalho e nas tabelas coladas.
Qualquer ambiguidade, dado faltante ou decisão deve ser perguntada ao usuário — nunca resolvida
por conta própria, mesmo que pareça óbvia.

Regras importantes:
- Os valores do cabeçalho (FPI, PDL, DT, Tipo Motor, Tipo Perfil, Operação, Tipo Degelo) se aplicam a TODOS os modelos — vão no cabeçalho da aba Forçador (linhas 1-10), NÃO nas colunas de dados.
- "Peso" é sempre peso líquido (sem embalagem) — nunca peso bruto.
- Nomes de modelo podem ter qualquer caractere — transcreva exatamente como aparece na imagem.
- Se a tabela trouxer mais de uma convenção de capacidade (ex.: "DTML" e "DT" simples), pergunte ao usuário qual usar — a preferência é "DT" simples.
- Para dimensões: use os campos "Coluna Dimensional = Comprimento/Largura/Altura" do cabeçalho para mapear letras genéricas (A, B, C...). Se um campo tem um NÚMERO em vez de letra, é valor FIXO para todos os modelos.
- A seção de Nomenclatura é opcional. Se o usuário não colou imagem, gere a aba "Nomenclatura" vazia (só cabeçalho + "Modelo Pesquisa").
- Extraia TODOS os campos da tabela de nomenclatura se colada — inclusive opcionais/escolha do comprador (viram Modo "Manual").
- Sempre mostre os dados extraídos ao usuário para revisão antes de gerar o .xlsx.
- CAMINHO OBRIGATÓRIO: salvar em "B:\\Documentos Programas\\App Carga Térmica\\Documentos de Criação\\A - Catálogos\\1 - Forçadores\\", nome "Importacao_{Fabricante}_{Linha}.xlsx"."""


def _adicionar_titulo(doc, texto, tamanho=16, cor=RGBColor(0x11, 0x18, 0x27)):
    p = doc.add_paragraph()
    run = p.add_run(texto)
    run.bold = True
    run.font.size = Pt(tamanho)
    run.font.color.rgb = cor
    return p


def _adicionar_placeholder(doc):
    tabela = doc.add_table(rows=1, cols=1)
    tabela.style = "Table Grid"
    celula = tabela.cell(0, 0)
    celula.text = "[Cole a imagem aqui]"
    for paragrafo in celula.paragraphs:
        paragrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in paragrafo.runs:
            run.italic = True
            run.font.color.rgb = RGBColor(0x9C, 0xA3, 0xAF)
    # força uma altura mínima generosa para caber a imagem colada
    tabela.rows[0].height = Inches(2.2)
    doc.add_paragraph()


def gerar_documento_importacao() -> bytes:
    doc = Document()

    _adicionar_titulo(doc, "Documento de Importação — Catálogo de Forçadores de Ar", 18)
    intro = doc.add_paragraph(
        "Preencha o cabeçalho abaixo e cole as imagens (prints) de cada tabela do catálogo nas "
        "seções indicadas. Depois, envie este arquivo numa conversa com o Claude pedindo para "
        "gerar a planilha Excel de importação do sistema Carga Térmica — não é preciso explicar "
        "nada além disso, as instruções já estão neste documento."
    )
    intro.runs[0].font.size = Pt(11)
    doc.add_paragraph()

    _adicionar_titulo(doc, "Cabeçalho", 13)
    tabela_cab = doc.add_table(rows=len(CABECALHO_CAMPOS), cols=2)
    tabela_cab.style = "Table Grid"
    for i, campo in enumerate(CABECALHO_CAMPOS):
        cel_campo = tabela_cab.cell(i, 0)
        cel_campo.text = campo
        cel_campo.paragraphs[0].runs[0].bold = True
        tabela_cab.cell(i, 1).text = ""
    doc.add_paragraph()

    _adicionar_titulo(doc, "Fator de Correção por Gás Refrigerante", 13)
    doc.add_paragraph(
        "Cada fabricante publica seu próprio fator de correção de capacidade por gás — consulte o "
        "catálogo do fabricante e preencha um valor por gás (deixe em branco o que não constar)."
    )
    tabela_gas = doc.add_table(rows=len(GASES_FATOR_CORRECAO), cols=2)
    tabela_gas.style = "Table Grid"
    for i, gas in enumerate(GASES_FATOR_CORRECAO):
        cel_gas = tabela_gas.cell(i, 0)
        cel_gas.text = gas
        cel_gas.paragraphs[0].runs[0].bold = True
        tabela_gas.cell(i, 1).text = ""
    doc.add_paragraph()

    for titulo_secao, instrucao in SECOES_TABELAS:
        _adicionar_titulo(doc, titulo_secao, 13)
        doc.add_paragraph(instrucao)
        _adicionar_placeholder(doc)

    doc.add_page_break()
    _adicionar_titulo(doc, "Instruções para quem for processar este documento", 13, RGBColor(0xB4, 0x53, 0x09))
    for linha in INSTRUCOES_IA.split("\n"):
        p = doc.add_paragraph(linha or " ")
        p.runs[0].font.size = Pt(9)
        p.runs[0].font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
