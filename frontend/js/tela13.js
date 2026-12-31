// Tela D — Cadastro Comercial: texto + foto unificados por categoria (Painéis, Portas, Válvulas
// de Expansão, Rack Paralelo, Expositor, Supervisório e outras que surgirem), sem importação.
// Extraída de dentro de Configurações pra tela própria (usuário quer padronizar sua proposta
// aqui, fora da tela de administração do banco).

function initTela13() {
  window.telaShowHandlers[13] = () => {
    t13_carregarCatalogoComercial();
    t13_carregarFatores();
    t13_carregarItensDefault();
    t13_carregarVendedores();
    t13_carregarEmpresas();
  };
  document.getElementById('t13_btnAddFator').addEventListener('click', t13_addFator);
  document.getElementById('t13_btnAddItemDefault').addEventListener('click', t13_addItemDefault);
  document.getElementById('t13_btnAddVendedor').addEventListener('click', t13_addVendedorMestre);
  document.getElementById('t13_btnAddEmpresa').addEventListener('click', t13_addEmpresa);
  // SE-317: backup e importação do cadastro comercial do usuário
  document.getElementById('t13_btnBackup').addEventListener('click', t13_backup);
  document.getElementById('t13_btnImportarBackup').addEventListener('click', t13_importarBackup);
}

// SE-317: exporta cadastros do usuário (default=0) em JSON na pasta escolhida.
// Permite restaurar dados após atualização ou em outra máquina.
async function t13_backup() {
  let pasta = null;
  if (window.vektorium?.escolherPasta) {
    pasta = await window.vektorium.escolherPasta({ titulo: 'Escolher pasta para backup do cadastro comercial' });
  }
  if (!pasta) return;
  try {
    const res = await api.post('/api/catalogo-comercial/backup', { pasta });
    if (res && res.ok !== false) {
      avisoToast('Backup salvo em: ' + (res.salvo_em || pasta));
    } else {
      avisoToast('Erro ao salvar backup: ' + (res.erro || 'Falha desconhecida'));
    }
  } catch (e) {
    avisoToast('Erro ao salvar backup: ' + (e.message || e));
  }
}

// SE-317: importa cadastros do usuário a partir de JSON de backup.
// Adiciona registros como default=0, sem deletar dados existentes.
async function t13_importarBackup() {
  let caminho = null;
  if (window.vektorium?.escolherArquivoPainel) {
    caminho = await window.vektorium.escolherArquivoPainel({
      titulo: 'Selecionar arquivo de backup (.json)',
      extensao: 'json',
      nomeFilter: 'Backup Cadastro Comercial',
    });
  }
  if (!caminho) return;
  if (!await vkConfirm('Importar backup?\n\nOs registros serão ADICIONADOS ao cadastro atual, sem apagar os dados existentes.')) return;
  try {
    const res = await api.post('/api/catalogo-comercial/importar-backup', { caminho });
    if (res && res.ok) {
      const total = Object.values(res.importados || {}).reduce((s, n) => s + n, 0);
      avisoToast('Backup importado: ' + total + ' registro(s) adicionados.');
      t13_carregarCatalogoComercial();
      t13_carregarFatores();
      t13_carregarItensDefault();
      t13_carregarVendedores();
      t13_carregarEmpresas();
    } else {
      avisoToast('Erro ao importar: ' + (res.erro || 'Falha desconhecida'));
    }
  } catch (e) {
    avisoToast('Erro ao importar backup: ' + (e.message || e));
  }
}

// Monta as <option> do seletor de Id Comercial: uma linha por nó da árvore (categoria OU item
// final), indentada pela profundidade do código (nº de pontos) — assim o usuário navega
// Categoria > Subcategoria > Item em vez de digitar/decorar o código na mão (ver id_comercial.py).
function t13_htmlOpcoesArvoreId(arvore, selecionado) {
  return arvore.map(n => {
    const prof = (n.codigo.match(/\./g) || []).length;
    const indent = '    '.repeat(prof);
    return `<option value="${n.codigo}" ${n.codigo === selecionado ? 'selected' : ''}>${indent}${n.codigo} — ${n.nome}</option>`;
  }).join('');
}

// Nó-PAI de um código da árvore ("8.1"->"8"; "1.2.1.4"->"1.2.1"; código de 1 nível -> ele mesmo).
// Organiza os itens do Cadastro Comercial pelo pai do Id Comercial que cada um já tem (aprovado 2026-08-14).
function t13_grupoPorIdPai(idComercial, arvoreIds) {
  if (!idComercial) return null;
  const raizCodigo = String(idComercial).split('.')[0];   // ID pai = nó raiz (gera todos os demais, nada acima)
  const no = arvoreIds.find(n => n.codigo === raizCodigo);
  return { codigo: raizCodigo, nome: no ? no.nome : raizCodigo };
}

// Ids recem-criados nesta sessao da tela que ainda nao foram confirmados com "Salvar" -- ficam
// destacados no topo (fora dos grupos por categoria) pra nao se perder no meio dos demais
// enquanto o usuario ainda vai preencher Descricao Comercial + Foto. Some da lista quando o
// usuario clica "Salvar" nesse item (nao precisa ter todos os campos preenchidos pra sair daqui,
// só precisa da confirmação explícita de Salvar).
const t13_catalogoComercialPendentes = new Set();

// Categorias com o card-list expandido — vazio por padrão, ou seja, tudo retraído toda vez que o
// aplicativo é aberto (recarregado). Fica no módulo (não é salvo no banco nem em localStorage) —
// alternar entre telas dentro da mesma sessão mantém o estado; só um reload zera pra tudo fechado.
const t13_categoriasAbertas = new Set();

function t13_htmlCardCatalogoComercial(c, arvoreIds) {
  const _master = typeof state !== 'undefined' && state.isMaster === true;
  const _protegido = !_master && !!c.default;
  const _dis = _protegido ? ' disabled' : '';
  return `<div style="border:1px solid var(--line);border-radius:6px;padding:8px;margin-bottom:8px;">
    <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start;">
      <div style="min-width:150px;">
        <label class="lbl">Fabricante</label><input type="text" id="cc_fab_${c.id}" value="${c.fabricante ?? ''}"${_dis}>
        <label class="lbl" style="margin-top:4px;">Modelo</label><input type="text" id="cc_modelo_${c.id}" value="${c.modelo ?? ''}"${_dis}>
        <label class="lbl" style="margin-top:4px;">Nome</label><input type="text" id="cc_nome_${c.id}" value="${c.nome}"${_dis}>
      </div>
      <div style="flex:1;min-width:220px;align-self:stretch;display:flex;flex-direction:column;">
        <label class="lbl">Descrição Comercial</label>
        <textarea id="cc_desc_${c.id}" rows="2" style="width:100%;flex:1;min-height:44px;resize:vertical;"${_dis}>${c.descricao_comercial ?? ''}</textarea>
      </div>
      <div style="min-width:190px;">
        <label class="lbl">Id Comercial</label>
        <select id="cc_id_${c.id}" style="width:100%;"${_dis}><option value="">— nenhum —</option>${t13_htmlOpcoesArvoreId(arvoreIds, c.id_comercial)}</select>
        <label class="lbl" style="margin-top:4px;">Id Cadastro</label>
        <input type="text" value="${c.id_cadastro ?? '— salve pra gerar —'}" disabled style="width:100%;">
      </div>
      <div>
        <div id="cc_foto_${c.id}">${c.imagem_path ? `<img src="${c.imagem_path}" style="max-width:110px;max-height:70px;border:1px solid var(--line);border-radius:4px;">` : '<span class="small" style="color:#9ca3af;">Sem foto.</span>'}</div>
        ${_protegido ? '' : `<label class="lbl" style="margin-top:4px;">Foto</label>
        <input type="file" id="cc_fotoInput_${c.id}" accept="image/*">`}
      </div>
    </div>
    ${_protegido ? '' : `<p style="margin-top:6px;margin-bottom:0;"><span class="btn-text" data-cc-salvar="${c.id}">Salvar</span>
      <span class="btn-text danger" data-cc-excluir="${c.id}" style="margin-left:8px;">Excluir</span></p>`}
    ${_master ? `<label style="margin-top:4px;font-size:12px;display:inline-flex;align-items:center;gap:4px;"><input type="checkbox" data-cc-default="${c.id}" ${c.default ? 'checked' : ''}> Default</label>` : ''}
  </div>`;
}

async function t13_carregarCatalogoComercial() {
  const [itens, arvoreIds] = await Promise.all([
    api.get('/api/catalogo-comercial'),
    api.get('/api/catalogo-comercial/arvore-ids'),
  ]);
  const el = document.getElementById('t13_catalogoComercial');

  const pendentes = itens.filter(c => t13_catalogoComercialPendentes.has(c.id));
  const restantes = itens.filter(c => !t13_catalogoComercialPendentes.has(c.id));

  // Organização pelo nó-PAI do Id Comercial que cada item já tem — reorganiza automaticamente os
  // cadastros existentes, sem tocar no banco. Chave = código do pai; valor = { nome, itens }.
  const grupos = {};
  restantes.forEach(c => {
    const g = t13_grupoPorIdPai(c.id_comercial, arvoreIds);
    const chave = g ? g.codigo : '—';
    (grupos[chave] = grupos[chave] || { nome: g ? g.nome : '—', itens: [] }).itens.push(c);
  });

  // Categoria é lista FECHADA de propósito — as mesmas strings que o app grava nos campos reais
  // de seleção do sistema (Automação Linhas/Equipamentos) ou o nome do equipamento/insumo. Isso é
  // o que vai permitir a futura Tela de Memorial linkar a ficha certa automaticamente.
  // Id Comercial é OUTRA ligação, mais precisa (ver id_comercial.py) — escolhida por navegação na
  // árvore, não digitada, pra não decorar código.
  let html = `<div class="add-row" style="grid-template-columns:0.9fr 0.9fr 1.3fr 1.5fr 56px;margin-bottom:14px;">
      <div><label class="lbl">Fabricante</label><input type="text" id="cc_novoFabricante"></div>
      <div><label class="lbl">Modelo</label><input type="text" id="cc_novoModelo"></div>
      <div><label class="lbl">Nome</label><input type="text" id="cc_novoNome"></div>
      <div><label class="lbl">Id Comercial</label><select id="cc_novoIdComercial"><option value="">— nenhum —</option>${t13_htmlOpcoesArvoreId(arvoreIds)}</select></div>
      <div><label class="lbl">&nbsp;</label><button class="btn" id="cc_btnAdd">+</button></div>
    </div>`;

  if (pendentes.length) {
    html += `<div class="group-head">Novo cadastro (ainda não salvo) — complete e clique Salvar</div>`;
    pendentes.forEach(c => { html += t13_htmlCardCatalogoComercial(c, arvoreIds); });
  }

  Object.keys(grupos).sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).forEach(chave => {
    const g = grupos[chave];
    g.itens.sort((x, y) => String(x.id_comercial || '').localeCompare(String(y.id_comercial || ''), undefined, { numeric: true }));
    const aberto = t13_categoriasAbertas.has(chave);
    html += `<div class="group-head" data-cc-cat-toggle="${chave}" style="cursor:pointer;user-select:none;">
      ${aberto ? '▾' : '▸'} ${chave} — ${g.nome} <span class="small" style="color:#9ca3af;font-weight:normal;">(${g.itens.length})</span></div>`;
    if (aberto) g.itens.forEach(c => { html += t13_htmlCardCatalogoComercial(c, arvoreIds); });
  });
  el.innerHTML = html;

  el.querySelectorAll('[data-cc-cat-toggle]').forEach(h => h.addEventListener('click', () => {
    const cat = h.dataset.ccCatToggle;
    if (t13_categoriasAbertas.has(cat)) t13_categoriasAbertas.delete(cat); else t13_categoriasAbertas.add(cat);
    t13_carregarCatalogoComercial();
  }));

  document.getElementById('cc_btnAdd').addEventListener('click', async () => {
    const nome = document.getElementById('cc_novoNome').value.trim();
    const idComercial = document.getElementById('cc_novoIdComercial').value || null;
    if (!nome) { avisoToast('Preencha ao menos o Nome.'); return; }
    if (!idComercial) { avisoToast('Escolha o Id Comercial — ele define a categoria do cadastro.'); return; }
    const criado = await api.post('/api/catalogo-comercial', {
      nome, fabricante: document.getElementById('cc_novoFabricante').value || null,
      modelo: document.getElementById('cc_novoModelo').value || null,
      id_comercial: idComercial,
    });
    t13_catalogoComercialPendentes.add(criado.id);
    await t13_carregarCatalogoComercial();
  });

  // Só os itens realmente renderizados (pendentes + categorias abertas) têm card no DOM — os
  // demais (categoria retraída) não têm elemento pra ligar listener nenhum.
  const itensRenderizados = pendentes.concat(restantes.filter(c => {
    const g = t13_grupoPorIdPai(c.id_comercial, arvoreIds);
    return t13_categoriasAbertas.has(g ? g.codigo : '—');
  }));
  itensRenderizados.forEach(c => {
    document.querySelector(`[data-cc-salvar="${c.id}"]`).addEventListener('click', async () => {
      await api.put(`/api/catalogo-comercial/${c.id}`, {
        fabricante: document.getElementById(`cc_fab_${c.id}`).value || null,
        modelo: document.getElementById(`cc_modelo_${c.id}`).value || null,
        nome: document.getElementById(`cc_nome_${c.id}`).value,
        descricao_comercial: document.getElementById(`cc_desc_${c.id}`).value || null,
        id_comercial: document.getElementById(`cc_id_${c.id}`).value || null,
      });
      t13_catalogoComercialPendentes.delete(c.id);
      avisoToast('Cadastro salvo.');
      await t13_carregarCatalogoComercial();
    });
    document.querySelector(`[data-cc-excluir="${c.id}"]`).addEventListener('click', async () => {
      if (!await vkConfirm(`Excluir "${c.nome}"?`)) return;
      await api.del(`/api/catalogo-comercial/${c.id}`);
      await t13_carregarCatalogoComercial();
    });
    document.getElementById(`cc_fotoInput_${c.id}`).addEventListener('change', async (ev) => {
      const file = ev.target.files[0];
      if (!file) return;
      const r = await api.upload(`/api/catalogo-comercial/${c.id}/foto`, file);
      document.getElementById(`cc_foto_${c.id}`).innerHTML = `<img src="${r.imagem_path}" style="max-width:140px;max-height:100px;border:1px solid var(--line);border-radius:4px;">`;
    });
    const _chkDef = document.querySelector(`[data-cc-default="${c.id}"]`);
    if (_chkDef) _chkDef.addEventListener('change', async () => {
      try { await api.put(`/api/catalogo-comercial/${c.id}`, { default: _chkDef.checked }); }
      catch (e) { avisoToast('Erro ao salvar default: ' + e.message); _chkDef.checked = !_chkDef.checked; }
    });
  });
}

// ---------------- Fatores de Venda ----------------

const T13_BLOCOS_COMPOSICAO = ['Equipamentos', 'Materiais Mecânicos', 'Materiais Elétricos',
  'Painéis Térmicos', 'Mão de Obra', 'Outros Serviços', 'Fretes e Transporte Vertical',
  'Comissões por Indicação de Negócio'];

async function t13_carregarFatores() {
  const fatores = await api.get('/api/composicao-preco/fatores');
  const _master = typeof state !== 'undefined' && state.isMaster === true;
  const tbody = document.getElementById('t13_fatores');
  tbody.innerHTML = fatores.map(f => {
    const _prot = !_master && !!f.default;
    const _dis = _prot ? ' disabled' : '';
    return `<tr data-fator-id="${f.id}">
      <td><input data-campo="codigo" value="${f.codigo}" style="width:70px;"${_dis}></td>
      <td><select data-campo="tipo" style="width:110px;"${_dis}>
        <option value="" ${!f.tipo ? 'selected' : ''}>—</option>
        <option value="Comissão" ${f.tipo === 'Comissão' ? 'selected' : ''}>Comissão</option>
        <option value="Vendas" ${f.tipo === 'Vendas' ? 'selected' : ''}>Vendas</option>
        <option value="Serviços" ${f.tipo === 'Serviços' ? 'selected' : ''}>Serviços</option>
        <option value="Repasse" ${f.tipo === 'Repasse' ? 'selected' : ''}>Repasse</option>
      </select></td>
      <td><input data-campo="descricao" value="${f.descricao}" style="width:100%;"${_dis}></td>
      <td><select data-campo="tipo_faturamento" style="width:100px;"${_dis}>
        <option value="Próprio" ${(f.tipo_faturamento || 'Próprio') === 'Próprio' ? 'selected' : ''}>Próprio</option>
        <option value="Direto" ${f.tipo_faturamento === 'Direto' ? 'selected' : ''}>Direto</option>
      </select></td>
      <td><input data-campo="pct_margem" value="${((f.pct_margem || 0) * 100).toFixed(1)}" style="width:70px;"${_dis}></td>
      <td style="text-align:center;"><input type="checkbox" data-campo="aplica_comissao" ${f.aplica_comissao !== false ? 'checked' : ''}${_dis}></td>
      <td style="text-align:center;">${_master ? `<input type="checkbox" data-campo="default" ${f.default ? 'checked' : ''}>` : ''}</td>
      <td>${_prot ? '' : '<span class="btn-text danger" data-del-fator>x</span>'}</td>
    </tr>`;
  }).join('');
  tbody.querySelectorAll('[data-campo]').forEach(inp => inp.addEventListener('change', async (e) => {
    const tr = e.target.closest('tr');
    const campo = inp.dataset.campo;
    let valor = inp.type === 'checkbox' ? inp.checked : inp.value;
    if (campo === 'pct_margem') valor = parseNumBR(valor) / 100;
    await api.put(`/api/composicao-preco/fatores/${tr.dataset.fatorId}`, { [campo]: valor });
  }));
  tbody.querySelectorAll('[data-del-fator]').forEach(b => b.addEventListener('click', async (e) => {
    if (!await vkConfirm('Excluir este fator?')) return;
    const tr = e.target.closest('tr');
    try { await api.del(`/api/composicao-preco/fatores/${tr.dataset.fatorId}`); t13_carregarFatores(); }
    catch (err) { avisoToast('Erro ao excluir: ' + err.message); }
  }));
}

function t13_addFator() {
  vkPrompt('Adicionar Fator', [
    {label: 'Código (ex.: FT1)', name: 'codigo'},
    {label: 'Descrição', name: 'descricao'}
  ], async (v) => {
    if (!v.codigo || !v.codigo.trim()) return;
    const descricao = (v.descricao && v.descricao.trim()) || v.codigo.trim();
    try {
      await api.post('/api/composicao-preco/fatores', { codigo: v.codigo.trim(), descricao, tipo: '', pct_margem: 0 });
      t13_carregarFatores();
    } catch (err) { avisoToast('Erro ao adicionar: ' + err.message); }
  });
}

// ---------------- Itens Default ----------------

async function t13_carregarItensDefault() {
  const [itens, fatores, centros] = await Promise.all([
    api.get('/api/composicao-preco/itens-mestre'),
    api.get('/api/composicao-preco/fatores'),
    api.get('/api/tela10/centro-custo'),
  ]);
  const _master = typeof state !== 'undefined' && state.isMaster === true;
  const opcoesBloco = b => T13_BLOCOS_COMPOSICAO.map(x => `<option value="${x}" ${x === b ? 'selected' : ''}>${x}</option>`).join('');
  const opcoesFator = fid => '<option value="">—</option>' + fatores.map(f =>
    `<option value="${f.id}" ${f.id === fid ? 'selected' : ''}>${f.codigo}</option>`).join('');
  const opcoesCC = ccId => '<option value="">—</option>' + centros.map(c =>
    `<option value="${c.id}" ${c.id === ccId ? 'selected' : ''}>${c.codigo} — ${c.descricao || ''}</option>`).join('');
  const tbody = document.getElementById('t13_itensDefault');
  tbody.innerHTML = itens.map(it => {
    const _prot = !_master && !!it.default;
    const _dis = _prot ? ' disabled' : '';
    return `<tr data-item-id="${it.id}">
      <td><select data-campo="bloco"${_dis}>${opcoesBloco(it.bloco)}</select></td>
      <td><input data-campo="descricao" value="${it.descricao}" style="width:100%;"${_dis}></td>
      <td><select data-campo="centro_custo_id"${_dis}>${opcoesCC(it.centro_custo_id)}</select></td>
      <td><select data-campo="fator_id"${_dis}>${opcoesFator(it.fator_id)}</select></td>
      <td><input data-campo="unidade" value="${it.unidade || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="quantidade_padrao" type="number" step="0.01" value="${it.quantidade_padrao ?? 1}" style="width:100%;text-align:right;"${_dis}></td>
      <td><input data-campo="custo_unitario_padrao" type="number" step="0.01" value="${it.custo_unitario_padrao || 0}" style="width:100%;text-align:right;"${_dis}></td>
      <td><input data-campo="formula_quantidade" value="${it.formula_quantidade || ''}" style="width:100%;"${_dis} placeholder="SUM(cc) * val"></td>
      <td><input data-campo="formula_custo" value="${it.formula_custo || ''}" style="width:100%;"${_dis} placeholder="SUM(cc) * val"></td>
      <td style="text-align:center;">${_master ? `<input type="checkbox" data-campo="default" ${it.default ? 'checked' : ''}>` : ''}</td>
      <td>${_prot ? '' : '<span class="btn-text danger" data-del-item>x</span>'}</td>
    </tr>`;
  }).join('');
  tbody.querySelectorAll('[data-campo]').forEach(inp => inp.addEventListener('change', async (e) => {
    const tr = e.target.closest('tr');
    const campo = inp.dataset.campo;
    let valor;
    if (campo === 'fator_id' || campo === 'centro_custo_id') valor = inp.value ? Number(inp.value) : null;
    else if (campo === 'custo_unitario_padrao') valor = parseFloat(inp.value) || 0;
    else if (campo === 'quantidade_padrao') valor = parseFloat(inp.value) || 1;
    else if (campo === 'formula_quantidade' || campo === 'formula_custo') valor = inp.value.trim() || null;
    else if (inp.type === 'checkbox') valor = inp.checked;
    else valor = inp.value;
    await api.put(`/api/composicao-preco/itens-mestre/${tr.dataset.itemId}`, { [campo]: valor });
  }));
  tbody.querySelectorAll('[data-del-item]').forEach(b => b.addEventListener('click', async (e) => {
    if (!await vkConfirm('Excluir este item?')) return;
    const tr = e.target.closest('tr');
    try { await api.del(`/api/composicao-preco/itens-mestre/${tr.dataset.itemId}`); t13_carregarItensDefault(); }
    catch (err) { avisoToast('Erro ao excluir: ' + err.message); }
  }));
}

function t13_addItemDefault() {
  vkPrompt('Adicionar Item', [{label: 'Descrição (ex.: Mão de Obra de Instalação)', name: 'descricao'}], async (v) => {
    if (!v.descricao || !v.descricao.trim()) return;
    try {
      await api.post('/api/composicao-preco/itens-mestre', { bloco: T13_BLOCOS_COMPOSICAO[0], descricao: v.descricao.trim() });
      t13_carregarItensDefault();
    } catch (err) { avisoToast('Erro ao adicionar: ' + err.message); }
  });
}

// ---------------- Vendedores (mestre) ----------------

async function t13_carregarVendedores() {
  const vendedores = await api.get('/api/composicao-preco/vendedores');
  const _master = typeof state !== 'undefined' && state.isMaster === true;
  const tbody = document.getElementById('t13_vendedores');
  tbody.innerHTML = vendedores.map(v => {
    const _prot = !_master && !!v.default;
    const _dis = _prot ? ' disabled' : '';
    return `<tr data-vendedor-id="${v.id}">
      <td><input data-campo="nome" value="${v.nome}" style="width:100%;"${_dis}></td>
      <td><input data-campo="cargo" value="${v.cargo || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="telefone" value="${v.telefone || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="email" value="${v.email || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="pct_comissao_padrao" value="${(v.pct_comissao_padrao * 100).toFixed(1)}" style="width:70px;"${_dis}></td>
      <td style="text-align:center;">${_master ? `<input type="checkbox" data-campo="default" ${v.default ? 'checked' : ''}>` : ''}</td>
      <td>${_prot ? '' : '<span class="btn-text danger" data-del-vendedor>x</span>'}</td>
    </tr>`;
  }).join('');
  tbody.querySelectorAll('[data-campo]').forEach(inp => inp.addEventListener('change', async (e) => {
    const tr = e.target.closest('tr');
    const campo = inp.dataset.campo;
    let valor = inp.type === 'checkbox' ? inp.checked : inp.value;
    if (campo === 'pct_comissao_padrao') valor = parseNumBR(valor) / 100;
    await api.put(`/api/composicao-preco/vendedores/${tr.dataset.vendedorId}`, { [campo]: valor });
  }));
  tbody.querySelectorAll('[data-del-vendedor]').forEach(b => b.addEventListener('click', async (e) => {
    const tr = e.target.closest('tr');
    try { await api.del(`/api/composicao-preco/vendedores/${tr.dataset.vendedorId}`); t13_carregarVendedores(); }
    catch (err) { avisoToast(JSON.parse(await err.message).detail || 'Erro ao excluir.'); }
  }));
}

function t13_addVendedorMestre() {
  vkPrompt('Adicionar Vendedor', [{label: 'Nome do vendedor', name: 'nome'}], async (v) => {
    if (!v.nome || !v.nome.trim()) return;
    try {
      await api.post('/api/composicao-preco/vendedores', { nome: v.nome.trim(), pct_comissao_padrao: 0, default: false });
      t13_carregarVendedores();
    } catch (err) { avisoToast('Erro ao adicionar: ' + err.message); }
  });
}

// ---------------- Empresas de Faturamento ----------------

async function t13_carregarEmpresas() {
  const empresas = await api.get('/api/composicao-preco/empresas');
  const _master = typeof state !== 'undefined' && state.isMaster === true;
  const tbody = document.getElementById('t13_empresas');
  tbody.innerHTML = empresas.map(e => {
    const _prot = !_master && !!e.default;
    const _dis = _prot ? ' disabled' : '';
    return `<tr data-empresa-id="${e.id}">
      <td><input data-campo="razao_social" value="${e.razao_social || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="cnpj" value="${e.cnpj || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="insc_municipal" value="${e.insc_municipal || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="insc_estadual" value="${e.insc_estadual || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="endereco" value="${e.endereco || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="cidade_uf" value="${e.cidade_uf || ''}" style="width:90px;"${_dis}></td>
      <td><input data-campo="banco" value="${e.banco || ''}" style="width:80px;"${_dis}></td>
      <td><input data-campo="agencia" value="${e.agencia || ''}" style="width:70px;"${_dis}></td>
      <td><input data-campo="conta" value="${e.conta || ''}" style="width:90px;"${_dis}></td>
      <td><input data-campo="pix" value="${e.pix || ''}" style="width:100%;"${_dis}></td>
      <td><input data-campo="pct_imposto_vendas" value="${((e.pct_imposto_vendas || 0) * 100).toFixed(1)}" style="width:70px;"${_dis}></td>
      <td><input data-campo="pct_imposto_servicos" value="${((e.pct_imposto_servicos || 0) * 100).toFixed(1)}" style="width:70px;"${_dis}></td>
      <td style="text-align:center;">${_master ? `<input type="checkbox" data-campo="default" ${e.default ? 'checked' : ''}>` : ''}</td>
      <td>${_prot ? '' : '<span class="btn-text danger" data-del-empresa>x</span>'}</td>
    </tr>`;
  }).join('');
  tbody.querySelectorAll('[data-campo]').forEach(inp => inp.addEventListener('change', async (ev) => {
    const tr = ev.target.closest('tr');
    const campo = inp.dataset.campo;
    let valor = inp.type === 'checkbox' ? inp.checked : inp.value;
    if (campo.startsWith('pct_imposto_')) valor = parseNumBR(valor) / 100;
    await api.put(`/api/composicao-preco/empresas/${tr.dataset.empresaId}`, { [campo]: valor });
  }));
  tbody.querySelectorAll('[data-del-empresa]').forEach(b => b.addEventListener('click', async (ev) => {
    const tr = ev.target.closest('tr');
    if (!await vkConfirm('Excluir esta empresa?')) return;
    try { await api.del(`/api/composicao-preco/empresas/${tr.dataset.empresaId}`); t13_carregarEmpresas(); }
    catch (err) { avisoToast('Erro ao excluir: ' + err.message); }
  }));
}

function t13_addEmpresa() {
  vkPrompt('Adicionar Empresa de Faturamento', [
    {label: 'Razão Social', name: 'razao_social'},
    {label: 'CNPJ', name: 'cnpj'},
  ], async (v) => {
    if (!v.razao_social || !v.razao_social.trim()) return;
    try {
      await api.post('/api/composicao-preco/empresas', {
        razao_social: v.razao_social.trim(), cnpj: (v.cnpj || '').trim(),
      });
      t13_carregarEmpresas();
    } catch (err) { avisoToast('Erro ao adicionar: ' + err.message); }
  });
}

window.initTela13 = initTela13;
document.addEventListener('DOMContentLoaded', initTela13);
