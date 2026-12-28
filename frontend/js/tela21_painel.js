// SE-258 — Painel Comercial (Fase 1)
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

  function _fmt(v) {
    if (v == null) return '—';
    return 'R$ ' + Number(v).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _fmtPct(v) {
    if (v == null) return '—';
    return Number(v).toFixed(1) + '%';
  }

  function _diasDesde(iso) {
    if (!iso) return 999;
    const d = new Date(iso);
    return Math.floor((Date.now() - d.getTime()) / 86400000);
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

  async function _carregar() {
    try {
      const st = await api.get('/api/painel-comercial/status');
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
      arquivo = prompt('Caminho do arquivo do Painel Comercial (.vkpc):');
    }
    if (!arquivo) return;
    try {
      var res = await api.post('/api/painel-comercial/configurar-pasta', { pasta: arquivo });
      if (res && res.ok === false) { alert('Erro: ' + (res.erro || 'Não foi possível acessar o arquivo.')); return; }
      _carregar();
    } catch (e) {
      alert('Erro ao configurar arquivo: ' + (e.message || e));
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

    // Totalizadores
    const t = (_dashboard && _dashboard.totais) || {};
    const ps = (_dashboard && _dashboard.por_status) || {};
    var _ps = function (st) { return ps[st] || {count: 0, valor: 0}; };
    html += '<div class="t21-cards">';
    html += _card('Em Aberto', (t.n_ativas || 0) + ' proposta(s)', _fmt(t.pipeline));
    html += _card('Previsão', _fmt(t.forecast), 'Ponderado por probabilidade');
    html += _card('Fechadas', (t.n_fechadas || 0) + ' proposta(s)', _fmt(t.fechadas));
    html += _card('Perdidas', (t.n_perdidas || 0) + ' proposta(s)', _fmt(_ps('Perdida').valor));
    html += '</div>';
    html += '<div class="t21-cards">';
    html += _card('Emitidas', _ps('Emitida').count + ' proposta(s)', _fmt(_ps('Emitida').valor));
    html += _card('Em Negociação', _ps('Em Negociação').count + ' proposta(s)', _fmt(_ps('Em Negociação').valor));
    html += _card('Proposta Final', _ps('Proposta Final').count + ' proposta(s)', _fmt(_ps('Proposta Final').valor));
    html += _card('Taxa de Conversão', _fmtPct(t.win_rate), (t.n_fechadas || 0) + 'F / ' + (t.n_perdidas || 0) + 'P');
    html += '</div>';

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
  }

  function _card(titulo, valor, sub) {
    return '<div class="t21-card"><div class="t21-card-titulo">' + titulo + '</div><div class="t21-card-valor">' + valor + '</div><div class="t21-card-sub">' + sub + '</div></div>';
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
    html += '<th>Criação</th><th>Atualização</th><th>Aging</th><th>Ações</th>';
    html += '</tr></thead><tbody>';

    _registros.forEach(function (r) {
      var dias = _diasDesde(r.data_atualizacao);
      var agCls = (r.status !== 'Fechada' && r.status !== 'Perdida' && r.status !== 'Cancelada') ? _agingClass(dias) : '';
      var cor = STATUS_CORES[r.status] || '#6b7280';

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
      html += '<td>';
      html += '<button class="btn-text" onclick="window._t21_mudarStatus(' + r.id + ',\'' + _esc(r.status) + '\')" style="font-size:11px">Status</button> ';
      html += '<button class="btn-text" onclick="window._t21_verDetalhe(' + r.id + ')" style="font-size:11px">Ver</button>';
      html += '</td>';
      html += '</tr>';
    });

    html += '</tbody></table></div>';
    return html;
  }

  // Enriquecer registros com valor/margem da última versão
  function _enriquecer() {
    _registros.forEach(function (r) {
      r._valor_ultimo = 0;
      r._margem_ultimo = 0;
    });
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

  window._t21_confirmarStatus = function (id, novoStatus) {
    if (novoStatus === 'Perdida') {
      var div = document.getElementById('t21_motivoPerda');
      if (div) div.style.display = 'block';
      window._t21_enviarPerda = function (regId) {
        var mot = document.getElementById('t21_motivoInput');
        _doMudarStatus(regId, 'Perdida', mot ? mot.value : '');
      };
      return;
    }
    _doMudarStatus(id, novoStatus, null);
  };

  async function _doMudarStatus(id, status, motivo) {
    try {
      await api.put('/api/painel-comercial/registro/' + id + '/status', { status: status, motivo_perda: motivo });
      var modal = document.querySelector('.t21-modal-overlay');
      if (modal) modal.remove();
      _carregar();
    } catch (e) {
      alert('Erro: ' + (e.message || e));
    }
  }

  window._t21_verDetalhe = async function (id) {
    try {
      var reg = await api.get('/api/painel-comercial/registro/' + id);
      if (!reg || reg.ok === false) { alert(reg.erro || 'Não encontrado'); return; }

      var html = '<div class="t21-modal-overlay" onclick="this.remove()">';
      html += '<div class="t21-modal t21-modal-lg" onclick="event.stopPropagation()">';
      html += '<h3 style="margin:0 0 4px">' + _esc(reg.codigo_projeto || reg.codigo_base) + '</h3>';
      html += '<p style="font-size:12px;color:var(--muted);margin:0 0 16px">' + _esc(reg.cliente) + (reg.cidade ? ' — ' + _esc(reg.cidade) : '') + '</p>';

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
        html += '<thead><tr><th>Revisão</th><th>Data</th><th>Valor</th><th>Custo</th><th>Margem</th><th>Comissão</th><th>Observação</th></tr></thead><tbody>';
        reg.versoes.forEach(function (v) {
          html += '<tr>';
          html += '<td>' + _esc(v.codigo_revisao) + '</td>';
          html += '<td>' + (v.data_geracao || '—').substring(0, 10) + '</td>';
          html += '<td>' + _fmt(v.valor_total) + '</td>';
          html += '<td>' + _fmt(v.custo_total) + '</td>';
          html += '<td>' + _fmtPct(v.margem_pct) + '</td>';
          html += '<td>' + _fmt(v.comissao_total) + '</td>';
          html += '<td style="max-width:180px;word-break:break-word">' + (v.comentario ? _esc(v.comentario) : '<span style="color:var(--muted)">—</span>') + ' <a href="#" style="font-size:10px;margin-left:4px" onclick="event.preventDefault();window._t21_editarComentario(' + v.id + ',' + JSON.stringify(_esc(v.comentario || '')) + ',' + reg.id + ')">editar</a></td>';
          html += '</tr>';
        });
        html += '</tbody></table>';
      } else {
        html += '<p style="font-size:12px;color:var(--muted)">Nenhuma versão registrada.</p>';
      }

      html += '<div style="margin-top:16px;text-align:right">';
      html += '<button class="btn-text" onclick="window._t21_mudarStatus(' + reg.id + ',\'' + _esc(reg.status) + '\')">Alterar Status</button> ';
      html += '<button class="btn-text" style="color:var(--muted)" onclick="this.closest(\'.t21-modal-overlay\').remove()">Fechar</button>';
      html += '</div>';
      html += '</div></div>';
      document.body.insertAdjacentHTML('beforeend', html);
    } catch (e) {
      alert('Erro: ' + (e.message || e));
    }
  };

  window._t21_editarComentario = async function (versaoId, atual, regId) {
    var texto = prompt('Observação da versão:', atual || '');
    if (texto === null) return;
    try {
      await api.post('/api/painel-comercial/versao/' + versaoId + '/comentario', { comentario: texto });
      var modal = document.querySelector('.t21-modal-overlay');
      if (modal) modal.remove();
      window._t21_verDetalhe(regId);
    } catch (e) {
      alert('Erro ao salvar: ' + (e.message || e));
    }
  };

  // --- Handler de tela ---
  window.telaShowHandlers[21] = function () {
    _carregar();
  };

})();
