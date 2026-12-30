function avisoToast(msg, duracaoMs) {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const el = document.createElement('div');
  el.className = 'toast-item';
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => {
    el.classList.add('toast-out');
    el.addEventListener('animationend', () => el.remove());
  }, duracaoMs || 5000);
}

const state = {
  projetoId: null,
  projetoGen: 0,
  sistemas: [],
  // Gancho de PERFIL (espelha backend/perfil.py). HOJE local/mono-usuário → sempre master, tudo
  // liberado. TODO(online): preencher a partir da autenticação real. Pontos que serão restritos a
  // master no futuro devem checar state.isMaster.
  isMaster: true,
};

window.telaShowHandlers = {};

function fmtDataBR(s) {
  if (!s) return '';
  const m = String(s).match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : s;
}
window.fmtDataBR = fmtDataBR;

// Nunca permitir que o scroll do mouse altere um campo numérico focado sem o usuário perceber
// (mesmo sem as setinhas visíveis, o navegador ainda incrementa/decrementa no wheel por padrão).
document.addEventListener('wheel', () => {
  if (document.activeElement && document.activeElement.type === 'number') document.activeElement.blur();
}, { passive: true });

// parseFloat não entende vírgula decimal ("0,9" vira 0) — usuários brasileiros digitam vírgula.
// Usar sempre esta função em vez de parseFloat direto em valor vindo de input do usuário.
function parseNumBR(v) {
  if (v === null || v === undefined) return null;
  const s = String(v).trim();
  if (s === '') return null;
  const n = parseFloat(s.replace(',', '.'));
  return isNaN(n) ? null : n;
}

// Para campos exibidos com separador de milhar (ex.: "1.234,56") — remove os pontos de milhar
// antes de interpretar a vírgula decimal.
function parseNumBRMilhar(v) {
  if (v === null || v === undefined) return null;
  const s = String(v).trim();
  if (s === '') return null;
  return parseNumBR(s.replace(/\./g, ''));
}

async function escolherPastaEExportar(url) {
  let pasta = null;
  if (window.vektorium?.escolherPasta) {
    pasta = await window.vektorium.escolherPasta({ titulo: 'Escolher pasta para exportação' });
  } else {
    try {
      const r = await api.post('/api/projetos/escolher-pasta', {});
      pasta = r.pasta || null;
    } catch (_) {}
  }
  if (!pasta) return;
  const sep = url.includes('?') ? '&' : '?';
  api.baixarOuSalvar(url + sep + 'pasta=' + encodeURIComponent(pasta));
}

// Aplica formatação "1.234,56" (milhar + 2 decimais) num campo ao perder o foco.
function formatarCampoMilhar(id) {
  const el = document.getElementById(id);
  el.addEventListener('blur', () => {
    const n = parseNumBRMilhar(el.value);
    el.value = n != null ? n.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '';
  });
}

async function showTab(n, skipHandler) {
  document.querySelectorAll('.screen').forEach(el => el.classList.toggle('active', el.id === 'tela' + n));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', Number(b.dataset.tab) === n));
  if (!skipHandler && window.telaShowHandlers[n]) {
    mostrarLoading('Carregando...');
    try { await window.telaShowHandlers[n](); } catch (_) {}
    finally { esconderLoading(); }
  }
  if (window.onShowTab) window.onShowTab(n);
}

function fmtNum(n, dec = 0) {
  if (n === null || n === undefined || n === '') return '—';
  return Number(n).toLocaleString('pt-BR', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

function fmtKcal(n) {
  if (n === null || n === undefined) return '—';
  return fmtNum(n, 0) + ' kcal/h';
}

// Resumo do forçador considerado + temperaturas do sistema, ao lado das dimensões nos cards de
// lista das Telas 2 e 3. Formato: " · 1x <modelo comercial> · Cap. unit. N kcal/h · Evap. X°C ·
// Cond. Y°C · ΔEvap. Z°C". Sem forçador considerado: retorna '' (mostra só carga + dimensões).
function _resumoForcadorCamara(calculo) {
  if (!calculo) return '';
  const f = (calculo.forcadores || []).find(x => x.considerado && x.modelo_resultante);
  const partes = [];
  if (f) {
    const modelo = f.modelo_comercial || f.modelo_resultante;
    partes.push(`${f.quantidade || 1}x ${modelo}`);
    if (f.capacidade_corrigida_unitaria != null) partes.push(`Cap. unit. ${fmtKcal(f.capacidade_corrigida_unitaria)}`);
  }
  if (calculo.temp_evaporacao_sistema != null) partes.push(`Evap. ${fmtNum(calculo.temp_evaporacao_sistema, 0)}°C`);
  if (calculo.temp_condensacao != null) partes.push(`Cond. ${fmtNum(calculo.temp_condensacao, 1)}°C`);
  if (calculo.dt_camara != null) partes.push(`ΔEvap. ${fmtNum(calculo.dt_camara, 0)}°C`);
  return partes.length ? ' · ' + partes.join(' · ') : '';
}

function populateSelect(select, items, valueKey, labelKey, placeholder) {
  const atual = select.value;
  select.innerHTML = (placeholder ? `<option value="">${placeholder}</option>` : '') +
    items.map(it => `<option value="${it[valueKey]}">${it[labelKey]}</option>`).join('');
  if (atual) select.value = atual;
}

async function carregarSistemasDoProjeto() {
  if (!state.projetoId) { state.sistemas = []; return; }
  const pid = state.projetoId;
  const gen = state.projetoGen;
  const sistemas = await api.get(`/api/projetos/${pid}/sistemas`);
  if (gen !== state.projetoGen) return;
  state.sistemas = sistemas;
}

function popularSelectsSistema(selects) {
  selects.forEach(sel => populateSelect(sel, state.sistemas, 'id', 'nome', '—'));
}

async function definirProjetoAtivo(projetoId) {
  aplicarModoProjetoFechado(false);
  state.projetoId = projetoId;
  state.projetoGen++;
  await carregarSistemasDoProjeto();
  document.dispatchEvent(new CustomEvent('projeto-changed', { detail: { projetoId } }));
}

// Fecha o projeto ativo — nenhuma tela (2 em diante) mostra dados até o usuário escolher
// explicitamente um projeto de novo. Nunca reabre sozinho ao abrir o app (sem localStorage).
async function fecharProjetoAtivo() {
  await definirProjetoAtivo(null);
  const form = document.getElementById('formProjetoWrap');
  if (form) form.style.display = 'none';
}

// Projeto fechado (Tela 1) = as telas DESSE projeto ficam só para visualização. Esta função liga/
// desliga a classe .projeto-bloqueado no <body>; o congelamento visual em si (quais telas, quais
// campos) está no CSS (ver style.css). Só o projeto ativo, quando fechado, congela — catálogos
// globais, a lista de projetos e os demais projetos nunca bloqueiam (aprovado 2026-08-12).
function aplicarModoProjetoFechado(fechado) {
  document.body.classList.toggle('projeto-bloqueado', !!fechado);
}

// Verificação de licença ativa — consulta /api/licenca/status (backend local, que cacheia do Fly.io).
// Se licença inativa, congela a UI com a classe .licenca-inativa (mesma mecânica do projeto-bloqueado).
let _licencaAtiva = true;
let _licencaTimer = null;

async function verificarLicenca() {
  if (!AUTH.logado()) { _aplicarLicenca(true); return; }
  try {
    await AUTH.garantirToken();
    if (!AUTH.token()) { _aplicarLicenca(true); return; }
    const r = await fetch('/api/licenca/status', { headers: { 'Authorization': 'Bearer ' + AUTH.token() } });
    if (r.ok) {
      const d = await r.json();
      _aplicarLicenca(!!d.ativa);
    }
  } catch (e) { _aplicarLicenca(true); }
}

function pararVerificacaoLicenca() {
  if (_licencaTimer) { clearInterval(_licencaTimer); _licencaTimer = null; }
  _aplicarLicenca(true);
}

function _aplicarLicenca(ativa) {
  _licencaAtiva = ativa;
  document.body.classList.toggle('licenca-inativa', !ativa);
  const aviso = document.getElementById('avisoLicencaInativa');
  if (aviso) aviso.style.display = ativa ? 'none' : 'flex';
}

function iniciarVerificacaoPeriodicaLicenca() {
  if (_licencaTimer) clearInterval(_licencaTimer);
  verificarLicenca();
  _licencaTimer = setInterval(verificarLicenca, 30 * 60 * 1000);
}

window.verificarLicenca = verificarLicenca;
window.iniciarVerificacaoPeriodicaLicenca = iniciarVerificacaoPeriodicaLicenca;
window.pararVerificacaoLicenca = pararVerificacaoLicenca;

function _mostrarPopupUsuario() {
  return new Promise(resolve => {
    const email = (typeof AUTH !== 'undefined' && AUTH.email()) ? AUTH.email() : '';
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9999;display:flex;align-items:center;justify-content:center;';
    const box = document.createElement('div');
    box.style.cssText = 'background:#fff;border-radius:8px;padding:24px;min-width:360px;max-width:480px;box-shadow:0 8px 32px rgba(0,0,0,.25);';
    box.innerHTML = `
      <h3 style="margin:0 0 16px;font-size:15px;">${email}</h3>
      <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:20px;">
        <button class="vk-usr-cancelar" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;">Cancelar</button>
        <button class="vk-usr-logout" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;color:#b91c1c;">Fazer Logout</button>
        <button class="vk-usr-sair" style="padding:8px 16px;border:none;border-radius:4px;background:#1668c7;color:#fff;cursor:pointer;font-weight:bold;">Sair</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    function fechar(r) { overlay.remove(); resolve(r); }
    box.querySelector('.vk-usr-cancelar').addEventListener('click', () => fechar('cancelar'));
    box.querySelector('.vk-usr-logout').addEventListener('click', () => fechar('logout'));
    box.querySelector('.vk-usr-sair').addEventListener('click', () => fechar('sair'));
    box.addEventListener('keydown', (e) => { if (e.key === 'Escape') fechar('cancelar'); });
  });
}

function _mostrarPopupSair() {
  return new Promise(resolve => {
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9999;display:flex;align-items:center;justify-content:center;';
    const box = document.createElement('div');
    box.style.cssText = 'background:#fff;border-radius:8px;padding:24px;min-width:360px;max-width:480px;box-shadow:0 8px 32px rgba(0,0,0,.25);';
    box.innerHTML = `
      <h3 style="margin:0 0 16px;font-size:15px;">Deseja salvar as alterações antes de sair?</h3>
      <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:20px;">
        <button class="vk-sair-cancelar" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;">Cancelar</button>
        <button class="vk-sair-sem" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;color:#b91c1c;">Sair sem Salvar</button>
        <button class="vk-sair-salvar" style="padding:8px 16px;border:none;border-radius:4px;background:#1668c7;color:#fff;cursor:pointer;font-weight:bold;">Salvar e Sair</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    function fechar(r) { overlay.remove(); resolve(r); }
    box.querySelector('.vk-sair-cancelar').addEventListener('click', () => fechar('cancelar'));
    box.querySelector('.vk-sair-sem').addEventListener('click', () => fechar('sem-salvar'));
    box.querySelector('.vk-sair-salvar').addEventListener('click', () => fechar('salvar'));
    box.addEventListener('keydown', (e) => { if (e.key === 'Escape') fechar('cancelar'); });
    box.querySelector('.vk-sair-salvar').focus();
  });
}

function mostrarPopupDescarregar(nomeArquivo) {
  return new Promise(resolve => {
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9999;display:flex;align-items:center;justify-content:center;';
    const box = document.createElement('div');
    box.style.cssText = 'background:#fff;border-radius:8px;padding:24px;min-width:360px;max-width:480px;box-shadow:0 8px 32px rgba(0,0,0,.25);';
    box.innerHTML = `
      <h3 style="margin:0 0 16px;font-size:15px;">Descarregar "${nomeArquivo}"?</h3>
      <p style="margin:0 0 20px;font-size:13px;color:#555;">Deseja salvar as alterações antes de fechar?</p>
      <div style="display:flex;gap:8px;justify-content:flex-end;">
        <button class="vk-desc-cancelar" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;">Cancelar</button>
        <button class="vk-desc-sem" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;color:#b91c1c;">Fechar sem Salvar</button>
        <button class="vk-desc-salvar" style="padding:8px 16px;border:none;border-radius:4px;background:#1668c7;color:#fff;cursor:pointer;font-weight:bold;">Salvar e Fechar</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    function fechar(r) { overlay.remove(); resolve(r); }
    box.querySelector('.vk-desc-cancelar').addEventListener('click', () => fechar('cancelar'));
    box.querySelector('.vk-desc-sem').addEventListener('click', () => fechar('sem-salvar'));
    box.querySelector('.vk-desc-salvar').addEventListener('click', () => fechar('salvar'));
    overlay.addEventListener('click', (e) => { if (e.target === overlay) fechar('cancelar'); });
    box.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') fechar('cancelar');
      if (e.key === 'Enter') { e.preventDefault(); fechar('salvar'); }
    });
    box.querySelector('.vk-desc-salvar').focus();
  });
}

function mostrarPopupTrocarProjeto() {
  return new Promise(resolve => {
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9999;display:flex;align-items:center;justify-content:center;';
    const box = document.createElement('div');
    box.style.cssText = 'background:#fff;border-radius:8px;padding:24px;min-width:360px;max-width:480px;box-shadow:0 8px 32px rgba(0,0,0,.25);';
    box.innerHTML = `
      <h3 style="margin:0 0 16px;font-size:15px;">Trocar de projeto</h3>
      <p style="margin:0 0 20px;font-size:13px;color:#555;">Deseja salvar as alterações do projeto atual antes de trocar?</p>
      <div style="display:flex;gap:8px;justify-content:flex-end;">
        <button class="vk-troca-cancelar" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;">Cancelar</button>
        <button class="vk-troca-sem" style="padding:8px 16px;border:1px solid #d1d5db;border-radius:4px;background:#fff;cursor:pointer;color:#b91c1c;">Trocar sem Salvar</button>
        <button class="vk-troca-salvar" style="padding:8px 16px;border:none;border-radius:4px;background:#1668c7;color:#fff;cursor:pointer;font-weight:bold;">Salvar e Trocar</button>
      </div>`;
    overlay.appendChild(box);
    document.body.appendChild(overlay);
    function fechar(r) { overlay.remove(); resolve(r); }
    box.querySelector('.vk-troca-cancelar').onclick = () => fechar('cancelar');
    box.querySelector('.vk-troca-sem').onclick = () => fechar('sem-salvar');
    box.querySelector('.vk-troca-salvar').onclick = () => fechar('salvar');
    overlay.addEventListener('click', e => { if (e.target === overlay) fechar('cancelar'); });
    box.addEventListener('keydown', e => {
      if (e.key === 'Escape') fechar('cancelar');
      if (e.key === 'Enter') { e.preventDefault(); fechar('salvar'); }
    });
    box.querySelector('.vk-troca-salvar').focus();
  });
}

// SE-305: Flush exclusivo do auto-save — apenas PUTs, sem renders/reloads/definirProjetoAtivo.
// _flushTodasAsTelas (abaixo) continua sendo usada por sairDoApp, logoutDoApp e sidebar.
// Payload da Tela 1 replica tela1.js:748-773 — ao alterar campos lá, alterar aqui também.
async function _autoSaveFlush() {
  if (!state.projetoId) return true;
  const tarefas = [
    { nome: 'Dados Gerais (Tela 1)', fn: async () => {
        if (!t1_editandoProjetoId || !document.getElementById('p_pasta_salvamento').value) return;
        const payload = {
          codigo_projeto: document.getElementById('p_codigo_projeto').value,
          data: document.getElementById('p_data').value || null,
          cliente: document.getElementById('p_cliente').value,
          cidade_instalacao: document.getElementById('p_cidade_instalacao').value,
          razao_social_faturamento: document.getElementById('p_razao_social_faturamento').value || null,
          cnpj_faturamento: document.getElementById('p_cnpj_faturamento').value || null,
          cep_faturamento: document.getElementById('p_cep_faturamento').value || null,
          endereco_faturamento: document.getElementById('p_endereco_faturamento').value || null,
          endereco_obra: document.getElementById('p_endereco_obra').value || null,
          cep_obra: document.getElementById('p_cep_obra').value || null,
          altitude_m: parseNumBR(document.getElementById('p_altitude_m').value),
          estado_uf: document.getElementById('p_estado_uf').value || null,
          estacao_inmet_id: t1_estacaoSelecionadaId,
          temp_ambiente: parseNumBR(document.getElementById('p_temp_ambiente').value) || null,
          ur_externa: parseNumBR(document.getElementById('p_ur_externa').value),
          contato: document.getElementById('p_contato').value,
          telefone: document.getElementById('p_telefone').value,
          tipo_comando: document.getElementById('p_tipo_comando').value,
          tensao_equipamentos: document.getElementById('p_tensao_equipamentos').value,
          tensao_comando: document.getElementById('p_tensao_comando').value,
          custo_energia: parseNumBR(document.getElementById('p_custo_energia').value) || null,
          pasta_salvamento: document.getElementById('p_pasta_salvamento').value || null,
          condicao_salao: document.getElementById('p_condicao_salao').value,
          considerar_iluminacao_ambiente: document.getElementById('p_considerar_iluminacao_ambiente').value === '1',
          observacoes_revisao: document.getElementById('p_observacoes_revisao').value || null,
        };
        await api.put(`/api/projetos/${t1_editandoProjetoId}`, payload);
      }},
    { nome: 'Câmara Completo (Tela 2)', fn: async () => {
        if (!t2_editandoId || t2_fechada) return;
        const payload = t2_coletarPayload();
        if (!payload.sistema_id) return;
        if (payload.utilizar_valv_reg_pressao === 'Sim') {
          const dt = payload.dt_evaporacao_desejado;
          if (dt == null || !(dt > 4 && dt < 10)) return;
        }
        await api.put(`/api/camaras-completo/${t2_editandoId}`, payload);
      }},
    { nome: 'Câmara Simples (Tela 3)', fn: async () => {
        if (!t3_editandoId || t3_fechada) return;
        const payload = t3_coletarPayload();
        if (!payload.sistema_id) return;
        if (payload.utilizar_valv_reg_pressao === 'Sim') {
          const dt = payload.dt_evaporacao_desejado;
          if (dt == null || !(dt > 4 && dt < 10)) return;
        }
        await api.put(`/api/camaras-simples/${t3_editandoId}`, payload);
      }},
    { nome: 'Expositor (Tela 4)', fn: async () => {
        if (!t4_editandoId || t4_fechada) return;
        const payload = {};
        T4_CAMPOS.forEach(c => { const el = document.getElementById('c4_' + c); payload[c] = el.value ? Number(el.value) : null; });
        if (!payload.sistema_id) return;
        await api.put(`/api/expositores/${t4_editandoId}`, payload);
      }},
    { nome: 'Observação Compilação (Tela 5)', fn: async () => {
        if (!state.projetoId) return;
        await api.put(`/api/compilacao/observacao?projeto_id=${state.projetoId}`, { texto: document.getElementById('t5_observacao').value });
      }},
    { nome: 'Tensão Quadro Linhas (Tela 5)', fn: async () => {
        if (!state.projetoId) return;
        await api.put(`/api/projetos/${state.projetoId}`, { quadro_linhas_tensao_fonte: document.getElementById('t5_quadroTensaoFonte').value });
      }},
    { nome: 'Observação Consumo (Tela D)', fn: async () => {
        if (!state.projetoId) return;
        await api.put(`/api/consumo/observacao?projeto_id=${state.projetoId}`, { texto: document.getElementById('t9_observacao').value });
      }},
    { nome: 'Placas e Dimensões (Tela E)', fn: async () => {
        if (!state.projetoId || _t10_salvandoPlacas) return;
        await api.put(`/api/projetos/${state.projetoId}`, {
          largura_placa_painel_m: parseNumBR(document.getElementById('t10_largPlaca').value),
          piso_placa_largura_m: parseNumBR(document.getElementById('t10_pisoLarg').value),
          piso_placa_comprimento_m: parseNumBR(document.getElementById('t10_pisoComp').value),
          largura_min_aproveitamento_placa_m: parseNumBR(document.getElementById('t10_larguraMinAprov').value),
        });
      }},
    { nome: 'Rack Paralelo (Tela F)', fn: async () => {
        if (!t11_rackAtual || t11_fechada) return;
        const payload = {};
        T11_CAMPOS_TEXTO.forEach(c => { payload[c] = document.getElementById('t11_' + c).value || null; });
        T11_CAMPOS_NUM.forEach(c => { payload[c] = parseNumBR(document.getElementById('t11_' + c).value); });
        const filtroMotorSalvar = document.getElementById('t11_filtro_motor_compressor').value;
        payload.filtro_motor_compressor = filtroMotorSalvar ? Number(filtroMotorSalvar) : null;
        if (payload.fabricante_compressor === 'Outros') {
          payload.linha_compressor = document.getElementById('t11_outros_linha_compressor').value || null;
        }
        await api.put(`/api/rack-paralelo/${t11_rackAtual.id}`, payload);
      }},
    { nome: 'Margem Negociação (Tela G)', fn: async () => {
        if (!state.projetoId || !document.getElementById('t17_margemNegociacao')) return;
        const v = parseNumBR(document.getElementById('t17_margemNegociacao').value) / 100;
        await api.put(`/api/composicao-preco/margem-negociacao?projeto_id=${state.projetoId}`, { percentual: v });
      }},
    { nome: 'Impostos Projeto (Tela G)', fn: async () => {
        if (!state.projetoId || !document.getElementById('t17_snapVendas')) return;
        const v = parseNumBR(document.getElementById('t17_snapVendas').value) / 100;
        const s = parseNumBR(document.getElementById('t17_snapServicos').value) / 100;
        await api.put(`/api/composicao-preco/impostos-projeto?projeto_id=${state.projetoId}`,
          { pct_imposto_vendas: v, pct_imposto_servicos: s });
      }},
    { nome: 'Itens Composição pendentes (Tela G)', fn: () => {
        if (typeof t17_waitForSaves === 'function') return t17_waitForSaves();
      }},
  ];
  for (const t of tarefas) {
    for (let tentativa = 1; tentativa <= 10; tentativa++) {
      try {
        await t.fn();
        break;
      } catch (err) {
        if (tentativa === 10) {
          avisoToast('ERRO: Não foi possível salvar ' + t.nome + '. Seus dados NÃO foram salvos. Salve manualmente.', 10000);
          return false;
        }
        await new Promise(r => setTimeout(r, 500));
      }
    }
  }
  return true;
}

async function _flushTodasAsTelas() {
  if (!state.projetoId) return true;
  const tarefas = [
    { nome: 'Dados Gerais (Tela 1)', fn: () => {
        if (typeof t1_salvarProjeto === 'function' && t1_editandoProjetoId
            && document.getElementById('p_pasta_salvamento').value)
          return t1_salvarProjeto();
      }},
    { nome: 'Câmara Completo (Tela 2)', fn: () => {
        if (typeof t2_salvarCamara === 'function' && t2_editandoId && !t2_fechada)
          return t2_salvarCamara();
      }},
    { nome: 'Câmara Simples (Tela 3)', fn: () => {
        if (typeof t3_salvarCamara === 'function' && t3_editandoId && !t3_fechada)
          return t3_salvarCamara();
      }},
    { nome: 'Expositor (Tela 4)', fn: () => {
        if (typeof t4_salvarExpositor === 'function' && t4_editandoId && !t4_fechada)
          return t4_salvarExpositor();
      }},
    { nome: 'Observação Compilação (Tela 5)', fn: () => {
        if (typeof t5_salvarObservacao === 'function' && state.projetoId)
          return t5_salvarObservacao();
      }},
    { nome: 'Tensão Quadro Linhas (Tela 5)', fn: () => {
        if (typeof t5_salvarQuadroTensaoFonte === 'function' && state.projetoId)
          return t5_salvarQuadroTensaoFonte();
      }},
    { nome: 'Observação Consumo (Tela D)', fn: () => {
        if (typeof t9_salvarObservacao === 'function' && state.projetoId)
          return t9_salvarObservacao();
      }},
    { nome: 'Placas e Dimensões (Tela E)', fn: () => {
        if (typeof t10_salvarPlacas === 'function' && state.projetoId)
          return t10_salvarPlacas();
      }},
    { nome: 'Rack Paralelo (Tela F)', fn: () => {
        if (typeof t11_salvar === 'function' && t11_rackAtual && !t11_fechada)
          return t11_salvar();
      }},
    { nome: 'Margem Negociação (Tela G)', fn: () => {
        if (typeof t17_salvarMargemNegociacao === 'function' && state.projetoId)
          return t17_salvarMargemNegociacao();
      }},
    { nome: 'Impostos Projeto (Tela G)', fn: () => {
        if (typeof t17_salvarImpostosProjeto === 'function' && state.projetoId)
          return t17_salvarImpostosProjeto();
      }},
    { nome: 'Itens Composição pendentes (Tela G)', fn: () => {
        if (typeof t17_waitForSaves === 'function')
          return t17_waitForSaves();
      }},
  ];
  for (const t of tarefas) {
    for (let tentativa = 1; tentativa <= 10; tentativa++) {
      try {
        await t.fn();
        break;
      } catch (err) {
        if (tentativa === 10) {
          avisoToast('ERRO: Não foi possível salvar ' + t.nome + '. Seus dados NÃO foram salvos. Salve manualmente antes de tentar sair novamente.', 10000);
          return false;
        }
        await new Promise(r => setTimeout(r, 500));
      }
    }
  }
  return true;
}

async function sairDoApp() {
  let querSalvar = true;
  try {
    const escolha = await _mostrarPopupSair();
    if (escolha === 'cancelar') return false;
    querSalvar = (escolha === 'salvar');
  } catch (_) {
    querSalvar = true;
  }

  if (typeof window._pararHeartbeat === 'function') window._pararHeartbeat();
  if (window.vektorium && window.vektorium.pararVerificacaoSessao) {
    try { await window.vektorium.pararVerificacaoSessao(); } catch (_) {}
  }

  if (typeof state !== 'undefined' && state.isMaster === true) {
    mostrarLoading('Realizando backup pré-logout...');
    try {
      const ctrl = new AbortController();
      setTimeout(() => ctrl.abort(), 30000);
      await fetch('/api/sistema/backup-pre-logout', { method: 'POST', signal: ctrl.signal });
    } catch (_) {
      console.warn('[sairDoApp] backup pré-logout falhou (best-effort)');
    }
  }

  let deveSair = true;
  try {
    if (querSalvar) {
      mostrarLoading('Salvando todos os dados...');
      const flushOk = await _flushTodasAsTelas();
      if (!flushOk) { esconderLoading(); deveSair = false; return false; }
      for (let t = 0; t < 3; t++) {
        try {
          const r = await api.post('/api/workspace/salvar-todos');
          if (r.ok) break;
        } catch (_) {}
      }
    }
    if (typeof AUTH !== 'undefined') {
      try { await AUTH.garantirToken(); } catch (_) {}
      const _uid = AUTH._sessao && AUTH._sessao.user ? AUTH._sessao.user.id : null;
      const _jwt = AUTH.token();
      if (_uid && _jwt) {
        mostrarLoading('Removendo sessão do servidor...');
        for (let tentativa = 0; tentativa < 10; tentativa++) {
          try {
            const r = await api.post('/api/cloud/delete-lock', { user_id: _uid, token: _jwt });
            if (r && r.ok) break;
          } catch (_) {}
          await new Promise(ok => setTimeout(ok, 1500));
        }
      }
      try { await AUTH.logout(); } catch (_) {}
    }

    try { await api.post('/api/workspace/fechar-todos'); } catch (_) {}

  } finally {
    esconderLoading();
    if (deveSair) {
      const overlay = document.getElementById('overlaySaida');
      if (overlay) overlay.style.display = 'flex';

      if (window.vektorium && typeof window.vektorium.sair === 'function') {
        await window.vektorium.sair();
      } else {
        location.reload();
      }
    }
  }
  return true;
}

async function logoutDoApp() {
  let querSalvar = true;
  try {
    const escolha = await _mostrarPopupSair();
    if (escolha === 'cancelar') return false;
    querSalvar = (escolha === 'salvar');
  } catch (_) {
    querSalvar = true;
  }

  if (typeof window._pararHeartbeat === 'function') window._pararHeartbeat();
  if (window.vektorium && window.vektorium.pararVerificacaoSessao) {
    try { await window.vektorium.pararVerificacaoSessao(); } catch (_) {}
  }

  if (typeof state !== 'undefined' && state.isMaster === true) {
    mostrarLoading('Realizando backup pré-logout...');
    try {
      const ctrl = new AbortController();
      setTimeout(() => ctrl.abort(), 30000);
      await fetch('/api/sistema/backup-pre-logout', { method: 'POST', signal: ctrl.signal });
    } catch (_) {
      console.warn('[logoutDoApp] backup pré-logout falhou (best-effort)');
    }
  }

  try {
    if (querSalvar) {
      mostrarLoading('Salvando todos os dados...');
      const flushOk = await _flushTodasAsTelas();
      if (!flushOk) { esconderLoading(); return false; }
      for (let t = 0; t < 3; t++) {
        try {
          const r = await api.post('/api/workspace/salvar-todos');
          if (r.ok) break;
        } catch (_) {}
      }
    }
    if (typeof AUTH !== 'undefined') {
      try { await AUTH.garantirToken(); } catch (_) {}
      const _uid = AUTH._sessao && AUTH._sessao.user ? AUTH._sessao.user.id : null;
      const _jwt = AUTH.token();
      if (_uid && _jwt) {
        mostrarLoading('Removendo sessão do servidor...');
        for (let tentativa = 0; tentativa < 10; tentativa++) {
          try {
            const r = await api.post('/api/cloud/delete-lock', { user_id: _uid, token: _jwt });
            if (r && r.ok) break;
          } catch (_) {}
          await new Promise(ok => setTimeout(ok, 1500));
        }
      }
      try { await AUTH.logout(); } catch (_) {}
    }

    try { await api.post('/api/workspace/fechar-todos'); } catch (_) {}

  } finally {
    esconderLoading();
    location.reload();
  }
  return true;
}


// SE-074: auto-save configurável via Configurações Globais (default 5 min)
(async function _iniciarAutoSave() {
  let minutos = 5;
  try {
    const cfgs = await api.get('/api/catalogos/configuracao-global');
    const cfg = cfgs.find(c => c.chave === 'intervalo_auto_salvamento_min');
    if (cfg && cfg.valor > 0) minutos = cfg.valor;
  } catch (_) {}
  // SE-305: auto-save usa _autoSaveFlush (apenas PUTs) em vez de _flushTodasAsTelas
  // (que dispara definirProjetoAtivo/renders/reloads). sairDoApp/logoutDoApp/sidebar
  // continuam usando _flushTodasAsTelas.
  setInterval(async () => {
    mostrarLoading('Salvando todos os dados...');
    try {
      await _autoSaveFlush();
      await api.post('/api/workspace/salvar-todos');
    } catch (_) {}
    esconderLoading();
  }, minutos * 60 * 1000);
})();

async function _carregarPerfilRemoto() {
  // SE-074: chamada remota desativada — perfil sempre master (mono-usuário local)
}

async function atualizarCamposPorArvore() {
  const arvore = await api.get('/api/catalogos/ids-comerciais');
  const porCampo = {};
  for (const no of arvore) {
    if (!no.campo_id) continue;
    if (!porCampo[no.campo_id]) porCampo[no.campo_id] = [];
    porCampo[no.campo_id].push(no);
  }
  let atualizados = 0;
  for (const [campoId, nodes] of Object.entries(porCampo)) {
    const sel = document.querySelector(`select[data-id-campo="${campoId}"]`);
    if (!sel) continue;
    const valorAtual = sel.value;
    const primeiraOpcao = sel.options.length ? sel.options[0].outerHTML : '<option value="">—</option>';
    nodes.sort((a, b) => a.codigo.localeCompare(b.codigo, undefined, { numeric: true }));
    sel.innerHTML = primeiraOpcao + nodes.map(n => `<option value="${n.codigo}">${n.nome}</option>`).join('');
    sel.value = valorAtual;
    atualizados++;
  }
  return atualizados;
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.tab-btn').forEach(btn => btn.addEventListener('click', () => showTab(Number(btn.dataset.tab))));
  document.getElementById('btnSair').addEventListener('click', sairDoApp);
  if (window.initTela1) window.initTela1();
  _carregarPerfilRemoto();
  const m = location.hash.match(/^#tela(\d)$/);
  if (m) showTab(Number(m[1]));

  if (window.vektorium && window.vektorium.onSessaoTomada) {
    window.vektorium.onSessaoTomada(async (dados) => {
      const host = dados && dados.hostname ? dados.hostname : 'outro dispositivo';
      if (document.getElementById('overlaySessaoTomada')) return;
      const ov = document.createElement('div');
      ov.id = 'overlaySessaoTomada';
      ov.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.85);z-index:999999;display:flex;align-items:center;justify-content:center';
      ov.innerHTML = '<div style="background:#fff;border-radius:12px;padding:32px 40px;max-width:440px;text-align:center;box-shadow:0 8px 32px rgba(0,0,0,.3)">'
        + '<h2 style="margin:0 0 12px;color:#c0392b;font-size:20px">Sessão encerrada</h2>'
        + '<p style="margin:0 0 20px;color:#333;font-size:14px;line-height:1.5">Outro login foi detectado em: <strong>' + host + '</strong>.<br>Esta sessão foi bloqueada.</p>'
        + '<div style="display:flex;gap:12px;justify-content:center">'
        + '<button id="btnForcarReconexao" style="padding:10px 20px;background:#2e86de;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:14px">Forçar Reconexão</button>'
        + '<button id="btnSairSessao" style="padding:10px 20px;background:#c0392b;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:14px">Sair</button>'
        + '</div></div>';
      document.body.appendChild(ov);
      document.getElementById('btnForcarReconexao').addEventListener('click', async () => {
        ov.remove();
        try {
          const _uid = AUTH._sessao && AUTH._sessao.user ? AUTH._sessao.user.id : null;
          const _jwt = AUTH.token();
          if (_uid && _jwt) {
            try { await api.post('/api/cloud/delete-lock', { user_id: _uid, token: _jwt }); } catch (_) {}
            try { await AUTH.logoutOutros(); } catch (_) {}
            try { await api.post('/api/cloud/create-lock', { user_id: _uid, token: _jwt }); } catch (_) {}
          }
        } catch (_) {}
      });
      document.getElementById('btnSairSessao').addEventListener('click', () => { sairDoApp(); });
    });
  }
});
