// SE-258 — Painel Comercial (Fase 1)
// SE-300 — Gráficos, Equipe de Vendas, Sazonalidade, Maturação, Edição Vendedor, Exclusão
(function () {
  'use strict';

  const STATUS_COLS = ['Emitida', 'Em Negociação', 'Proposta Final', 'Fechada', 'Perdida'];
  const STATUS_CORES = {
    'Emitida': '#3b82f6',
    'Em Negociação': '#f59e0b',
    'Proposta Final': '#8b5cf6',
    'Fechada': '#10b981',
    'Perdida': '#ef4444',
    'Cancelada': '#6b7280'
  };
  const PROB = { 'Emitida': 20, 'Em Negociação': 40, 'Proposta Final': 70, 'Fechada': 100, 'Perdida': 0, 'Cancelada': 0 };

  let _registros = [];
  let _dashboard = {};
  let _vistaAtual = 'kanban';
  let _filtroStatus = '';
  let _filtroVendedor = '';
  let _filtroDias = '';
  let _chartLoaded = false;
  let _chartInstances = [];

  function _fmt(v) {
    if (v == null) return '—';
    return 'R$ ' + Number(v).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _fmtPct(v) {
    if (v == null) return '—';
    return Number(v).toFixed(1) + '%';
  }

  function _fmtCompacto(v) {
    if (v == null) return '—';
    if (v >= 1000000) return 'R$ ' + (v / 1000000).toFixed(1) + 'M';
    if (v >= 1000) return 'R$ ' + (v / 1000).toFixed(1) + 'k';
    return _fmt(v);
  }

  function _diasDesde(iso) {
    if (!iso) return 999;
    const d = new Date(iso);
    return Math.floor((Date.now() - d.getTime()) / 86400000);
  }

  function _diasEntre(iso1, iso2) {
    if (!iso1 || !iso2) return null;
    var d1 = new Date(iso1);
    var d2 = new Date(iso2);
    return Math.floor((d2.getTime() - d1.getTime()) / 86400000);
  }

  function _agingClass(dias) {
    if (dias <= 15) return 't21-aging-ok';
    if (dias <= 30) return 't21-aging-warn';
    return 't21-aging-crit';
  }

  function _agingLabel(dias) {
    if (dias <= 0) return 'hoje';
    return dias + 'd';
  }

  function _loadChartJs(cb) {
    if (_chartLoaded || window.Chart) { _chartLoaded = true; cb(); return; }
    var sc = document.createElement('script');
    sc.src = 'https://cdn.jsdelivr.net/npm/chart.js@4/dist/chart.umd.min.js';
    sc.onload = function () { _chartLoaded = true; cb(); };
    sc.onerror = function () { cb(); };
    document.head.appendChild(sc);
  }

  function _destroyCharts() {
    _chartInstances.forEach(function (c) { try { c.destroy(); } catch (e) {} });
    _chartInstances = [];
  }

  async function _carregar() {
    try {
      const st = await api.get('/api/painel-comercial/status');
      // SE-317: toast se arquivo configurado mas não encontrado (sem bloquear tela)
      if (st.erro) avisoToast(st.erro, 6000);
      if (!st.configurado || !st.aberto) {
        _renderConfig(st);
        return;
      }
      const qs = [];
      if (_filtroStatus) qs.push('status=' + encodeURIComponent(_filtroStatus));
      if (_filtroVendedor) qs.push('vendedor=' + encodeURIComponent(_filtroVendedor));
      if (_filtroDias) qs.push('dias=' + _filtroDias);
      const q = qs.length ? '?' + qs.join('&') : '';

      const [regs, dash] = await Promise.all([
        api.get('/api/painel-comercial/registros' + q),
        api.get('/api/painel-comercial/dashboard')
      ]);
      _registros = regs;
      _dashboard = dash;
      _destroyCharts();
      _render();
    } catch (e) {
      const corpo = document.getElementById('t21_corpo');
      if (corpo) corpo.innerHTML = '<p style="color:#ef4444">Erro ao carregar painel: ' + (e.message || e) + '</p>';
    }
  }

  function _renderConfig(st) {
    const corpo = document.getElementById('t21_corpo');
    if (!corpo) return;
    let html = '<div style="max-width:500px;margin:40px auto;text-align:center">';
    html += '<p style="font-size:14px;color:var(--muted);margin-bottom:20px">O Painel Comercial armazena dados em um arquivo compartilhado (.vkpc).</p>';
    if (st.pasta) {
      html += '<p style="font-size:13px;margin-bottom:8px">Arquivo atual: <strong>' + _esc(st.pasta) + '</strong></p>';
    }
    html += '<button class="btn-text" style="margin-top:8px" onclick="window._t21_configurar()">' + (st.pasta ? 'Alterar Arquivo' : 'Selecionar Arquivo') + '</button>';
    html += '</div>';
    corpo.innerHTML = html;
  }

  window._t21_configurar = async function () {
    var arquivo = null;
    if (window.vektorium && window.vektorium.escolherArquivoPainel) {
      arquivo = await window.vektorium.escolherArquivoPainel({ titulo: 'Arquivo do Painel Comercial (.vkpc)', extensao: 'vkpc', nomeFilter: 'Painel Comercial' });
    } else {
      arquivo = await vkPromptAsync('Caminho do arquivo do Painel Comercial (.vkpc):');
    }
    if (!arquivo) return;
    try {
      var res = await api.post('/api/painel-comercial/configurar-pasta', { pasta: arquivo });
      if (res && res.ok === false) { avisoToast('Erro: ' + (res.erro || 'Não foi possível acessar o arquivo.')); return; }
      _carregar();
    } catch (e) {
      avisoToast('Erro ao configurar arquivo: ' + (e.message || e));
    }
  };

  function _esc(s) {
    if (!s) return '';
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
  }

  function _render() {
    const corpo = document.getElementById('t21_corpo');
    if (!corpo) return;

    let html = '';

    // SE-317: botão "Alterar Arquivo" disponível quando painel está aberto
    html += '<div style="text-align:right;margin-bottom:4px"><button class="btn-text" onclick="window._t21_configurar()" style="font-size:11px;color:var(--muted)">Alterar Arquivo</button></div>';

    // Totalizadores - linha 1
    const t = (_dashboard && _dashboard.totais) || {};
    const ps = (_dashboard && _dashboard.por_status) || {};
    var _ps = function (st) { return ps[st] || {count: 0, valor: 0}; };
    html += '<div class="t21-cards">';
    html += _card('Em Aberto', (t.n_ativas || 0) + ' proposta(s)', _fmt(t.pipeline));
    html += _card('Previsão', _fmt(t.forecast), 'Ponderado por probabilidade');
    html += _card('Fechadas', (t.n_fechadas || 0) + ' proposta(s)', _fmt(t.fechadas));
    html += _card('Perdidas', (t.n_perdidas || 0) + ' proposta(s)', _fmt(_ps('Perdida').valor));
    html += '</div>';
    // Totalizadores - linha 2
    html += '<div class="t21-cards">';
    html += _card('Emitidas', _ps('Emitida').count + ' proposta(s)', _fmt(_ps('Emitida').valor));
    html += _card('Em Negociação', _ps('Em Negociação').count + ' proposta(s)', _fmt(_ps('Em Negociação').valor));
    html += _card('Proposta Final', _ps('Proposta Final').count + ' proposta(s)', _fmt(_ps('Proposta Final').valor));
    html += _card('Taxa de Conversão', _fmtPct(t.win_rate), (t.n_fechadas || 0) + 'F / ' + (t.n_perdidas || 0) + 'P');
    html += '</div>';
    // Totalizadores - linha 3 (novos)
    html += '<div class="t21-cards">';
    html += _card('Ticket Médio', _fmtCompacto(t.ticket_medio), 'Valor médio por proposta');
    html += _card('Ciclo Médio', (t.ciclo_medio || 0).toFixed(0) + ' dias', 'Da criação ao fechamento');
    html += _card('Velocity', _fmtCompacto(t.velocity) + '/dia', 'Valor previsto por dia');
    html += '</div>';

    // Gráficos
    html += '<div class="t21-sec-title">Gráficos de Análise</div>';
    html += '<div class="t21-charts">';
    html += '<div><canvas id="t21_chartFunil" height="220"></canvas></div>';
    html += '<div><canvas id="t21_chartVendedor" height="220"></canvas></div>';
    html += '</div>';
    html += '<div class="t21-charts">';
    html += '<div><canvas id="t21_chartDistrib" height="220"></canvas></div>';
    html += '<div><canvas id="t21_chartSazonalidade" height="220"></canvas></div>';
    html += '</div>';
    html += '<div class="t21-charts">';
    html += '<div><canvas id="t21_chartMaturacao" height="220"></canvas></div>';
    html += '<div></div>';
    html += '</div>';

    // Equipe de Vendas
    html += _renderEquipe();

    // Filtros
    html += '<div class="t21-filtros">';
    html += '<select id="t21_fStatus" onchange="window._t21_filtrar()">';
    html += '<option value="">Todos os status</option>';
    STATUS_COLS.concat(['Cancelada']).forEach(function (s) {
      html += '<option value="' + s + '"' + (s === _filtroStatus ? ' selected' : '') + '>' + s + '</option>';
    });
    html += '</select>';
    html += '<input type="text" id="t21_fVendedor" placeholder="Vendedor..." value="' + _esc(_filtroVendedor) + '" onchange="window._t21_filtrar()" style="width:140px;padding:4px 8px;border:1px solid var(--line);border-radius:4px;font-size:12px">';
    html += '<select id="t21_fDias" onchange="window._t21_filtrar()">';
    html += '<option value="">Todo período</option>';
    ['30', '60', '90', '180', '365'].forEach(function (d) {
      html += '<option value="' + d + '"' + (d === _filtroDias ? ' selected' : '') + '>Últimos ' + d + ' dias</option>';
    });
    html += '</select>';

    // Vista tabs
    html += '<div class="t21-vistas">';
    html += '<button class="t21-vista-btn' + (_vistaAtual === 'kanban' ? ' t21-vista-ativa' : '') + '" onclick="window._t21_mudarVista(\'kanban\')">Kanban</button>';
    html += '<button class="t21-vista-btn' + (_vistaAtual === 'tabela' ? ' t21-vista-ativa' : '') + '" onclick="window._t21_mudarVista(\'tabela\')">Tabela</button>';
    html += '</div>';
    html += '</div>';

    // Conteúdo
    if (_vistaAtual === 'kanban') {
      html += _renderKanban();
    } else {
      html += _renderTabela();
    }

    corpo.innerHTML = html;

    if (_vistaAtual === 'kanban') _initDragDrop();

    _loadChartJs(function () { _renderCharts(); });
  }

  function _card(titulo, valor, sub) {
    return '<div class="t21-card"><div class="t21-card-titulo">' + titulo + '</div><div class="t21-card-valor">' + valor + '</div><div class="t21-card-sub">' + sub + '</div></div>';
  }

  // --- Gráficos Chart.js ---
  function _renderCharts() {
    if (!window.Chart) return;
    var ps = (_dashboard && _dashboard.por_status) || {};
    var pv = (_dashboard && _dashboard.por_vendedor) || {};
    var saz = (_dashboard && _dashboard.sazonalidade) || [];
    var mat = (_dashboard && _dashboard.maturacao) || [];

    // 1. Funil de vendas (bar horizontal)
    var funilEl = document.getElementById('t21_chartFunil');
    if (funilEl) {
      var funilLabels = STATUS_COLS;
      var funilValores = funilLabels.map(function (s) { return (ps[s] || {}).valor || 0; });
      var funilCores = funilLabels.map(function (s) { return STATUS_CORES[s] || '#6b7280'; });
      _chartInstances.push(new Chart(funilEl, {
        type: 'bar',
        data: {
          labels: funilLabels,
          datasets: [{ label: 'Valor (R$)', data: funilValores, backgroundColor: funilCores }]
        },
        options: {
          indexAxis: 'y',
          responsive: true,
          maintainAspectRatio: false,
          plugins: { title: { display: true, text: 'Funil de Vendas — Valor por Status' }, legend: { display: false } },
          scales: { x: { beginAtZero: true, ticks: { callback: function (v) { return _fmtCompacto(v); } } } }
        }
      }));
    }

    // 2. Valor por vendedor (bar vertical)
    var vendEl = document.getElementById('t21_chartVendedor');
    if (vendEl) {
      var vendNomes = Object.keys(pv).filter(function (n) { return n; });
      var vendValores = vendNomes.map(function (n) { return pv[n].valor_total || 0; });
      var vendFechados = vendNomes.map(function (n) { return pv[n].valor_fechado || 0; });
      _chartInstances.push(new Chart(vendEl, {
        type: 'bar',
        data: {
          labels: vendNomes.map(function (n) { return n || '(sem nome)'; }),
          datasets: [
            { label: 'Valor Orçado', data: vendValores, backgroundColor: '#3b82f6' },
            { label: 'Valor Fechado', data: vendFechados, backgroundColor: '#10b981' }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { title: { display: true, text: 'Valor por Vendedor' } },
          scales: { y: { beginAtZero: true, ticks: { callback: function (v) { return _fmtCompacto(v); } } } }
        }
      }));
    }

    // 3. Distribuição pipeline (doughnut)
    var distEl = document.getElementById('t21_chartDistrib');
    if (distEl) {
      var distNomes = Object.keys(pv).filter(function (n) { return n && (pv[n].n_ativas || 0) > 0; });
      var distValores = distNomes.map(function (n) {
        var stats = pv[n].por_status || {};
        var total = 0;
        for (var st in stats) { if (st !== 'Fechada' && st !== 'Perdida' && st !== 'Cancelada') total += stats[st].valor || 0; }
        return total;
      });
      var distCores = ['#3b82f6', '#f59e0b', '#8b5cf6', '#10b981', '#ef4444', '#06b6d4', '#f97316', '#84cc16'];
      if (distNomes.length) {
        _chartInstances.push(new Chart(distEl, {
          type: 'doughnut',
          data: {
            labels: distNomes,
            datasets: [{ data: distValores, backgroundColor: distCores.slice(0, distNomes.length) }]
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { title: { display: true, text: 'Distribuição do Pipeline por Vendedor' } }
          }
        }));
      }
    }

    // 4. Sazonalidade (line)
    var sazEl = document.getElementById('t21_chartSazonalidade');
    if (sazEl && saz.length) {
      _chartInstances.push(new Chart(sazEl, {
        type: 'line',
        data: {
          labels: saz.map(function (s) { return s.mes; }),
          datasets: [
            { label: 'Emitidas', data: saz.map(function (s) { return s.emitidas; }), borderColor: '#3b82f6', backgroundColor: 'rgba(59,130,246,0.1)', fill: true, tension: 0.3 },
            { label: 'Fechadas', data: saz.map(function (s) { return s.fechadas; }), borderColor: '#10b981', backgroundColor: 'rgba(16,185,129,0.1)', fill: true, tension: 0.3 }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { title: { display: true, text: 'Sazonalidade — Propostas por Mês' } },
          scales: { y: { beginAtZero: true, ticks: { stepSize: 1 } } }
        }
      }));
    }

    // 5. Maturação (bar)
    var matEl = document.getElementById('t21_chartMaturacao');
    if (matEl && mat.length) {
      _chartInstances.push(new Chart(matEl, {
        type: 'bar',
        data: {
          labels: mat.map(function (m) { return m.codigo; }),
          datasets: [{ label: 'Dias até fechamento', data: mat.map(function (m) { return m.dias; }), backgroundColor: '#8b5cf6' }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { title: { display: true, text: 'Tempo de Maturação — Propostas Fechadas' } },
          scales: { y: { beginAtZero: true } }
        }
      }));
    }
  }

  // --- Equipe de Vendas ---
  function _renderEquipe() {
    var pv = (_dashboard && _dashboard.por_vendedor) || {};
    var nomes = Object.keys(pv).filter(function (n) { return n; });
    if (!nomes.length) return '';

    var totalGeral = nomes.reduce(function (s, n) { return s + (pv[n].valor_total || 0); }, 0);

    var html = '<div class="t21-sec-title">Equipe de Vendas</div>';
    html += '<div class="t21-equipe"><table class="list">';
    html += '<thead><tr>';
    html += '<th>Vendedor</th><th>Ativas</th><th>Fechadas</th><th>Perdidas</th>';
    html += '<th>Valor Orçado</th><th>Valor Fechado</th><th>% do Total</th>';
    html += '<th>Win Rate</th><th>Ticket Médio</th>';
    html += '</tr></thead><tbody>';

    nomes.sort(function (a, b) { return (pv[b].valor_total || 0) - (pv[a].valor_total || 0); });

    nomes.forEach(function (nome) {
      var v = pv[nome];
      var pct = totalGeral > 0 ? (v.valor_total / totalGeral * 100) : 0;
      html += '<tr>';
      html += '<td><strong>' + _esc(nome) + '</strong></td>';
      html += '<td style="text-align:center">' + (v.n_ativas || 0) + '</td>';
      html += '<td style="text-align:center;color:#10b981;font-weight:600">' + (v.n_fechadas || 0) + '</td>';
      html += '<td style="text-align:center;color:#ef4444;font-weight:600">' + (v.n_perdidas || 0) + '</td>';
      html += '<td>' + _fmt(v.valor_total) + '</td>';
      html += '<td>' + _fmt(v.valor_fechado) + '</td>';
      html += '<td style="text-align:center">' + pct.toFixed(1) + '%</td>';
      html += '<td style="text-align:center;font-weight:600">' + _fmtPct(v.win_rate) + '</td>';
      html += '<td>' + _fmtCompacto(v.ticket_medio) + '</td>';
      html += '</tr>';
    });

    html += '</tbody></table></div>';
    return html;
  }

  function _renderKanban() {
    let html = '<div class="t21-kanban">';
    STATUS_COLS.forEach(function (st) {
      const regs = _registros.filter(function (r) { return r.status === st; });
      const total = regs.reduce(function (s, r) { return s + (r._valor_ultimo || 0); }, 0);
      const cor = STATUS_CORES[st] || '#6b7280';

      html += '<div class="t21-kanban-col" data-status="' + st + '">';
      html += '<div class="t21-kanban-header" style="border-top:3px solid ' + cor + '">';
      html += '<span class="t21-kanban-titulo">' + st + '</span>';
      html += '<span class="t21-kanban-count">' + regs.length + '</span>';
      html += '</div>';
      html += '<div class="t21-kanban-total">' + _fmt(total) + '</div>';
      html += '<div class="t21-kanban-cards" data-status="' + st + '">';

      regs.forEach(function (r) {
        var dias = _diasDesde(r.data_atualizacao);
        var agCls = (st !== 'Fechada' && st !== 'Perdida') ? _agingClass(dias) : '';
        html += '<div class="t21-deal' + (agCls ? ' ' + agCls : '') + '" draggable="true" data-id="' + r.id + '">';
        html += '<div class="t21-deal-top">';
        html += '<span class="t21-deal-code">' + _esc(r.codigo_projeto || r.codigo_base) + '</span>';
        if (agCls && st !== 'Fechada' && st !== 'Perdida') {
          html += '<span class="t21-deal-aging">' + _agingLabel(dias) + '</span>';
        }
        html += '</div>';
        html += '<div class="t21-deal-cliente">' + _esc(r.cliente || '—') + '</div>';
        if (r.cidade) html += '<div class="t21-deal-cidade">' + _esc(r.cidade) + '</div>';
        html += '<div class="t21-deal-bottom">';
        html += '<span class="t21-deal-valor">' + _fmt(r._valor_ultimo) + '</span>';
        if (r.vendedor_principal) html += '<span class="t21-deal-vendedor">' + _esc(r.vendedor_principal) + '</span>';
        html += '</div>';
        html += '</div>';
      });

      html += '</div></div>';
    });
    html += '</div>';
    return html;
  }

  function _renderTabela() {
    let html = '<div style="overflow-x:auto;margin-top:8px">';
    html += '<table class="list" style="width:100%">';
    html += '<thead><tr>';
    html += '<th>Código</th><th>Cliente</th><th>Cidade</th><th>Vendedor</th>';
    html += '<th>Status</th><th>Prob.</th><th>Valor</th><th>Margem</th>';
    html += '<th>Criação</th><th>Atualização</th><th>Aging</th><th>Ciclo</th><th>Ações</th>';
    html += '</tr></thead><tbody>';

    _registros.forEach(function (r) {
      var dias = _diasDesde(r.data_atualizacao);
      var agCls = (r.status !== 'Fechada' && r.status !== 'Perdida' && r.status !== 'Cancelada') ? _agingClass(dias) : '';
      var cor = STATUS_CORES[r.status] || '#6b7280';
      var ciclo = _diasEntre(r.data_criacao, r.data_fechamento);
      var cicloCriacao = _diasDesde(r.data_criacao);

      html += '<tr>';
      html += '<td><strong>' + _esc(r.codigo_projeto || r.codigo_base) + '</strong></td>';
      html += '<td>' + _esc(r.cliente || '—') + '</td>';
      html += '<td>' + _esc(r.cidade || '—') + '</td>';
      html += '<td>' + _esc(r.vendedor_principal || '—') + '</td>';
      html += '<td><span style="display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;color:#fff;background:' + cor + '">' + r.status + '</span></td>';
      html += '<td>' + _fmtPct(r.probabilidade) + '</td>';
      html += '<td>' + _fmt(r._valor_ultimo) + '</td>';
      html += '<td>' + _fmtPct(r._margem_ultimo) + '</td>';
      html += '<td style="font-size:11px">' + (r.data_criacao || '—').substring(0, 10) + '</td>';
      html += '<td style="font-size:11px">' + (r.data_atualizacao || '—').substring(0, 10) + '</td>';
      html += '<td class="' + agCls + '" style="text-align:center;font-weight:600">' + (agCls ? _agingLabel(dias) : '—') + '</td>';
      html += '<td style="text-align:center;font-size:11px">' + (ciclo != null ? ciclo + 'd' : (cicloCriacao < 999 ? cicloCriacao + 'd*' : '—')) + '</td>';
      html += '<td style="white-space:nowrap">';
      html += '<button class="btn-text" onclick="window._t21_mudarStatus(' + r.id + ',\'' + _esc(r.status) + '\')" style="font-size:11px">Status</button> ';
      // SE-314: botão Vendedor removido da tabela — duplicidade com "Editar Vendedor" na janela VER
      html += '<button class="btn-text" onclick="window._t21_verDetalhe(' + r.id + ')" style="font-size:11px">Ver</button> ';
      html += '<button class="btn-text" onclick="window._t21_excluirRegistro(' + r.id + ',\'' + _esc(r.codigo_projeto || r.codigo_base || '').replace(/'/g, '&#39;') + '\')" style="font-size:11px;color:#ef4444">Excluir</button>';
      html += '</td>';
      html += '</tr>';
    });

    html += '</tbody></table></div>';
    return html;
  }

  function _initDragDrop() {
    var deals = document.querySelectorAll('.t21-deal[draggable]');
    deals.forEach(function (el) {
      el.addEventListener('dragstart', function (e) {
        e.dataTransfer.setData('text/plain', el.dataset.id);
        el.classList.add('t21-dragging');
      });
      el.addEventListener('dragend', function () {
        el.classList.remove('t21-dragging');
      });
    });
    var cols = document.querySelectorAll('.t21-kanban-cards');
    cols.forEach(function (col) {
      col.addEventListener('dragover', function (e) {
        e.preventDefault();
        col.classList.add('t21-drop-target');
      });
      col.addEventListener('dragleave', function () {
        col.classList.remove('t21-drop-target');
      });
      col.addEventListener('drop', function (e) {
        e.preventDefault();
        col.classList.remove('t21-drop-target');
        var id = parseInt(e.dataTransfer.getData('text/plain'), 10);
        var newStatus = col.dataset.status;
        if (!id || !newStatus) return;
        var reg = _registros.find(function (r) { return r.id === id; });
        if (reg && reg.status !== newStatus) {
          if (newStatus === 'Perdida') {
            window._t21_mudarStatus(id, reg.status);
          } else {
            _doMudarStatus(id, newStatus, null);
          }
        }
      });
    });
  }

  window._t21_mudarVista = function (v) {
    _vistaAtual = v;
    _destroyCharts();
    _render();
  };

  window._t21_filtrar = function () {
    var selSt = document.getElementById('t21_fStatus');
    var inpV = document.getElementById('t21_fVendedor');
    var selD = document.getElementById('t21_fDias');
    _filtroStatus = selSt ? selSt.value : '';
    _filtroVendedor = inpV ? inpV.value : '';
    _filtroDias = selD ? selD.value : '';
    _carregar();
  };

  window._t21_mudarStatus = function (id, statusAtual) {
    var options = STATUS_COLS.concat(['Cancelada']).filter(function (s) { return s !== statusAtual; });
    var html = '<div class="t21-modal-overlay" onclick="this.remove()">';
    html += '<div class="t21-modal" onclick="event.stopPropagation()">';
    html += '<h3 style="margin:0 0 12px">Alterar Status</h3>';
    html += '<p style="font-size:12px;color:var(--muted);margin:0 0 12px">Status atual: <strong>' + statusAtual + '</strong></p>';
    html += '<div style="display:flex;flex-direction:column;gap:6px">';
    options.forEach(function (s) {
      var cor = STATUS_CORES[s] || '#6b7280';
      html += '<button style="padding:8px 12px;border:1px solid ' + cor + ';border-radius:6px;background:transparent;color:' + cor + ';cursor:pointer;font-size:13px;text-align:left" ';
      html += 'onclick="window._t21_confirmarStatus(' + id + ',\'' + s + '\')">' + s + ' (' + PROB[s] + '%)</button>';
    });
    html += '</div>';
    html += '<div id="t21_motivoPerda" style="display:none;margin-top:12px">';
    html += '<label style="font-size:12px;color:var(--muted)">Motivo da perda:</label>';
    html += '<textarea id="t21_motivoInput" style="width:100%;height:60px;margin-top:4px;padding:6px;border:1px solid var(--line);border-radius:4px;font-size:12px;resize:vertical"></textarea>';
    html += '<button class="btn-text" style="margin-top:6px" onclick="window._t21_enviarPerda(' + id + ')">Confirmar</button>';
    html += '</div>';
    html += '<button class="btn-text" style="margin-top:12px;color:var(--muted)" onclick="this.closest(\'.t21-modal-overlay\').remove()">Cancelar</button>';
    html += '</div></div>';
    document.body.insertAdjacentHTML('beforeend', html);
  };

  // SE-316: ao fechar proposta, perguntar qual revisão o cliente aceitou
  // para rastrear o valor correto nas estatísticas do painel comercial
  window._t21_confirmarStatus = async function (id, novoStatus) {
    if (novoStatus === 'Perdida') {
      var div = document.getElementById('t21_motivoPerda');
      if (div) div.style.display = 'block';
      window._t21_enviarPerda = function (regId) {
        var mot = document.getElementById('t21_motivoInput');
        _doMudarStatus(regId, 'Perdida', mot ? mot.value : '');
      };
      return;
    }
    if (novoStatus === 'Fechada') {
      try {
        var reg = await api.get('/api/painel-comercial/registro/' + id);
        if (reg && reg.versoes && reg.versoes.length > 0) {
          var html2 = '<div class="t21-modal-overlay" onclick="this.remove()">';
          html2 += '<div class="t21-modal" onclick="event.stopPropagation()">';
          html2 += '<h3 style="margin:0 0 12px">Qual revisão foi fechada?</h3>';
          html2 += '<p style="font-size:12px;color:var(--muted);margin:0 0 12px">Selecione a revisão aceita pelo cliente:</p>';
          html2 += '<div style="display:flex;flex-direction:column;gap:6px">';
          reg.versoes.forEach(function (v) {
            html2 += '<button style="padding:8px 12px;border:1px solid var(--line);border-radius:6px;background:transparent;cursor:pointer;font-size:12px;text-align:left" ';
            html2 += 'onclick="window._t21_fecharComVersao(' + id + ',' + v.id + ')">';
            html2 += '<strong>' + _esc(v.codigo_revisao) + '</strong>';
            html2 += ' — ' + _fmt(v.valor_total);
            html2 += ' <span style="color:var(--muted)">(' + (v.data_geracao || '').substring(0, 10) + ')</span>';
            html2 += '</button>';
          });
          html2 += '</div>';
          html2 += '<button class="btn-text" style="margin-top:12px;color:var(--muted)" onclick="this.closest(\'.t21-modal-overlay\').remove()">Cancelar</button>';
          html2 += '</div></div>';
          document.body.insertAdjacentHTML('beforeend', html2);
          return;
        }
      } catch (e) { /* sem versões — fechar sem versao_id */ }
      _doMudarStatus(id, 'Fechada', null);
      return;
    }
    _doMudarStatus(id, novoStatus, null);
  };

  // SE-316: fechar proposta com a revisão selecionada pelo usuário
  window._t21_fecharComVersao = function (regId, versaoId) {
    _doMudarStatus(regId, 'Fechada', null, versaoId);
  };

  // SE-316: versao_id identifica qual revisão foi aceita ao fechar (confiabilidade do painel)
  async function _doMudarStatus(id, status, motivo, versaoId) {
    try {
      var body = { status: status, motivo_perda: motivo };
      if (versaoId) body.versao_id = versaoId;
      await api.put('/api/painel-comercial/registro/' + id + '/status', body);
      // SE-314: fechar TODOS os overlays empilhados (VER + Status)
      document.querySelectorAll('.t21-modal-overlay').forEach(function(m) { m.remove(); });
      _carregar();
    } catch (e) {
      avisoToast('Erro: ' + (e.message || e));
    }
  }

  window._t21_verDetalhe = async function (id) {
    try {
      // SE-316E: auto-update valores do registro antes de exibir detalhe
      // (pula Fechada/Perdida/Cancelada e projeto fechado — backend decide)
      try { await api.post('/api/painel-comercial/registro/' + id + '/atualizar-valores'); } catch (_) {}
      var reg = await api.get('/api/painel-comercial/registro/' + id);
      if (!reg || reg.ok === false) { avisoToast(reg.erro || 'Não encontrado'); return; }

      var html = '<div class="t21-modal-overlay" onclick="this.remove()">';
      html += '<div class="t21-modal t21-modal-lg" onclick="event.stopPropagation()">';
      html += '<h3 style="margin:0 0 4px">' + _esc(reg.codigo_projeto || reg.codigo_base) + '</h3>';
      html += '<p style="font-size:12px;color:var(--muted);margin:0 0 8px">' + _esc(reg.cliente) + (reg.cidade ? ' — ' + _esc(reg.cidade) : '') + '</p>';
      html += '<p style="font-size:12px;margin:0 0 16px">Vendedor: <strong>' + _esc(reg.vendedor_principal || '—') + '</strong></p>';

      var cor = STATUS_CORES[reg.status] || '#6b7280';
      html += '<div style="margin-bottom:12px">';
      html += '<span style="padding:3px 10px;border-radius:10px;font-size:12px;color:#fff;background:' + cor + '">' + reg.status + '</span>';
      html += ' <span style="font-size:12px;color:var(--muted)">(' + _fmtPct(reg.probabilidade) + ')</span>';
      html += '</div>';

      if (reg.observacoes) {
        html += '<div style="font-size:12px;margin-bottom:12px;padding:8px;background:#f9fafb;border-radius:4px">' + _esc(reg.observacoes) + '</div>';
      }

      html += '<div class="sec-title" style="margin-top:8px">Versões / Revisões</div>';
      if (reg.versoes && reg.versoes.length) {
        html += '<table class="list" style="width:100%;font-size:12px">';
        html += '<thead><tr><th>Revisão</th><th>Data</th><th>Valor</th><th>Custo</th><th>Margem</th><th>Comissão</th><th>Observação</th><th></th></tr></thead><tbody>';
        reg.versoes.forEach(function (v) {
          html += '<tr>';
          html += '<td>' + _esc(v.codigo_revisao) + '</td>';
          html += '<td>' + (v.data_geracao || '—').substring(0, 10) + '</td>';
          html += '<td>' + _fmt(v.valor_total) + '</td>';
          html += '<td>' + _fmt(v.custo_total) + '</td>';
          html += '<td>' + _fmtPct(v.margem_pct) + '</td>';
          html += '<td>' + _fmt(v.comissao_total) + '</td>';
          html += '<td style="max-width:180px;word-break:break-word">' + (v.comentario ? _esc(v.comentario) : '<span style="color:var(--muted)">—</span>') + ' <a href="#" style="font-size:10px;margin-left:4px" onclick="event.preventDefault();window._t21_editarComentario(' + v.id + ',\'' + _esc(v.comentario || '').replace(/'/g, '&#39;') + '\',' + reg.id + ')">editar</a></td>';
          // SE-316E: botão excluir versão individual
          html += '<td><span class="btn-text danger" style="cursor:pointer;font-size:11px" onclick="window._t21_excluirVersao(' + v.id + ',' + reg.id + ')">×</span></td>';
          html += '</tr>';
        });
        html += '</tbody></table>';
      } else {
        html += '<p style="font-size:12px;color:var(--muted)">Nenhuma versão registrada.</p>';
      }

      html += '<div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap">';
      html += '<button class="btn-text" onclick="window._t21_mudarStatus(' + reg.id + ',\'' + _esc(reg.status) + '\')">Alterar Status</button>';
      html += '<button class="btn-text" onclick="window._t21_editarVendedor(' + reg.id + ',\'' + _esc(reg.vendedor_principal || '').replace(/'/g, '&#39;') + '\')">Editar Vendedor</button>';
      html += '<button class="btn-text" style="color:#ef4444" onclick="window._t21_excluirRegistro(' + reg.id + ',\'' + _esc(reg.codigo_projeto || reg.codigo_base || '').replace(/'/g, '&#39;') + '\')">Excluir</button>';
      html += '<button class="btn-text" style="color:var(--muted)" onclick="this.closest(\'.t21-modal-overlay\').remove()">Fechar</button>';
      html += '</div>';
      html += '</div></div>';
      document.body.insertAdjacentHTML('beforeend', html);
    } catch (e) {
      avisoToast('Erro: ' + (e.message || e));
    }
  };

  window._t21_editarComentario = async function (versaoId, atual, regId) {
    var texto = await vkPromptAsync('Observação da versão:', atual || '');
    if (texto === null) return;
    try {
      await api.post('/api/painel-comercial/versao/' + versaoId + '/comentario', { comentario: texto });
      // SE-314: fechar TODOS os overlays empilhados
      document.querySelectorAll('.t21-modal-overlay').forEach(function(m) { m.remove(); });
      window._t21_verDetalhe(regId);
    } catch (e) {
      avisoToast('Erro ao salvar: ' + (e.message || e));
    }
  };

  // SE-316: editar vendedor com SELECT de vendedores cadastrados no sistema,
  // em vez de texto livre (vkPromptAsync) que permitia qualquer nome digitado
  window._t21_editarVendedor = async function (id, atual) {
    try {
      var vendedores = await api.get('/api/composicao-preco/vendedores');
      var html = '<div class="t21-modal-overlay" onclick="this.remove()">';
      html += '<div class="t21-modal" onclick="event.stopPropagation()">';
      html += '<h3 style="margin:0 0 12px">Editar Vendedor</h3>';
      html += '<select id="t21_selVendedor" style="width:100%;padding:8px;border:1px solid var(--line);border-radius:4px;font-size:13px;margin-bottom:12px">';
      html += '<option value="">— Selecionar —</option>';
      vendedores.forEach(function (v) {
        var sel = (v.nome === atual) ? ' selected' : '';
        html += '<option value="' + _esc(v.nome) + '"' + sel + '>' + _esc(v.nome) + '</option>';
      });
      html += '</select>';
      html += '<div style="display:flex;gap:8px;justify-content:flex-end">';
      html += '<button class="btn-text" style="color:var(--muted)" onclick="this.closest(\'.t21-modal-overlay\').remove()">Cancelar</button>';
      html += '<button class="btn-text" onclick="window._t21_salvarVendedor(' + id + ')">Salvar</button>';
      html += '</div>';
      html += '</div></div>';
      document.body.insertAdjacentHTML('beforeend', html);
    } catch (e) {
      avisoToast('Erro ao carregar vendedores: ' + (e.message || e));
    }
  };

  window._t21_salvarVendedor = async function (id) {
    var sel = document.getElementById('t21_selVendedor');
    if (!sel || !sel.value) { avisoToast('Selecione um vendedor.'); return; }
    try {
      await api.put('/api/painel-comercial/registro/' + id, { vendedor_principal: sel.value });
      document.querySelectorAll('.t21-modal-overlay').forEach(function(m) { m.remove(); });
      _carregar();
    } catch (e) {
      avisoToast('Erro ao atualizar vendedor: ' + (e.message || e));
    }
  };

  window._t21_excluirRegistro = async function (id, codigo) {
    if (!await vkConfirm('Excluir a proposta "' + codigo + '" e todas as suas versões?\n\nEsta ação é irreversível.')) return;
    try {
      await api.del('/api/painel-comercial/registro/' + id);
      // SE-314: fechar TODOS os overlays empilhados
      document.querySelectorAll('.t21-modal-overlay').forEach(function(m) { m.remove(); });
      _carregar();
    } catch (e) {
      avisoToast('Erro ao excluir: ' + (e.message || e));
    }
  };

  // SE-316E: excluir versão individual — permite remover revisões duplicadas
  // sem apagar todo o registro + todas as versões
  window._t21_excluirVersao = async function (versaoId, regId) {
    if (!await vkConfirm('Excluir esta versão?\n\nEsta ação é irreversível.')) return;
    try {
      var resp = await api.del('/api/painel-comercial/versao/' + versaoId);
      if (resp && resp.ok === false) { avisoToast(resp.erro || 'Erro ao excluir versão'); return; }
      document.querySelectorAll('.t21-modal-overlay').forEach(function(m) { m.remove(); });
      if (resp && resp.registro_removido) {
        _carregar();
      } else {
        window._t21_verDetalhe(regId);
      }
    } catch (e) {
      avisoToast('Erro ao excluir versão: ' + (e.message || e));
    }
  };

  // --- Handler de tela ---
  window.telaShowHandlers[21] = function () {
    _carregar();
  };

})();
