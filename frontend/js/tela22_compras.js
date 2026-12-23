// SE-267 — Painel de Compras (Fase 1)
(function () {
  'use strict';

  let _projetos = [];
  let _dashboard = {};

  function _fmt(v) {
    if (v == null) return '—';
    return 'R$ ' + Number(v).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _fmtPct(v) {
    if (v == null) return '—';
    return Number(v).toFixed(1) + '%';
  }

  function _esc(s) {
    if (!s) return '';
    var d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
  }

  async function _carregar() {
    try {
      var st = await api.get('/api/painel-compras/status');
      if (!st.configurado || !st.aberto) {
        _renderConfig(st);
        return;
      }
      var results = await Promise.all([
        api.get('/api/painel-compras/projetos'),
        api.get('/api/painel-compras/dashboard')
      ]);
      _projetos = results[0];
      _dashboard = results[1];
      _render();
    } catch (e) {
      var corpo = document.getElementById('t22_corpo');
      if (corpo) corpo.innerHTML = '<p style="color:#ef4444">Erro ao carregar painel: ' + (e.message || e) + '</p>';
    }
  }

  function _renderConfig(st) {
    var corpo = document.getElementById('t22_corpo');
    if (!corpo) return;
    var html = '<div style="max-width:500px;margin:40px auto;text-align:center">';
    html += '<p style="font-size:14px;color:var(--muted);margin-bottom:20px">O Painel de Compras armazena dados em um arquivo compartilhado (.vkpcompras).</p>';
    if (st.pasta) {
      html += '<p style="font-size:13px;margin-bottom:8px">Pasta atual: <strong>' + _esc(st.pasta) + '</strong></p>';
    }
    html += '<button class="btn-text" style="margin-top:8px" onclick="window._t22_configurar()">' + (st.pasta ? 'Alterar Pasta' : 'Escolher Pasta') + '</button>';
    html += '</div>';
    corpo.innerHTML = html;
  }

  window._t22_configurar = async function () {
    var pasta = null;
    if (window.vektorium && window.vektorium.escolherPasta) {
      pasta = await window.vektorium.escolherPasta({ titulo: 'Pasta do Painel de Compras' });
    } else {
      pasta = prompt('Caminho da pasta do Painel de Compras:');
    }
    if (!pasta) return;
    try {
      var res = await api.post('/api/painel-compras/configurar-pasta', { pasta: pasta });
      if (res && res.ok === false) { alert('Erro: ' + (res.erro || 'Não foi possível acessar a pasta.')); return; }
      _carregar();
    } catch (e) {
      alert('Erro ao configurar pasta: ' + (e.message || e));
    }
  };

  function _render() {
    var corpo = document.getElementById('t22_corpo');
    if (!corpo) return;
    var html = '';
    var d = _dashboard || {};

    html += '<div class="t21-cards">';
    html += _card('Projetos', d.n_projetos || 0, 'Propostas fechadas importadas');
    html += _card('Total Orçado', _fmt(d.total_orcado), 'Custo previsto');
    html += _card('Total Realizado', _fmt(d.total_realizado), 'Compras registradas');
    var desvioClass = (d.desvio || 0) > 0 ? 'color:#ef4444' : 'color:#10b981';
    html += '<div class="t21-card"><div class="t21-card-titulo">Desvio</div><div class="t21-card-valor" style="' + desvioClass + '">' + _fmt(d.desvio) + '</div><div class="t21-card-sub">' + _fmtPct(d.desvio_pct) + '</div></div>';
    html += '</div>';

    html += '<div style="overflow-x:auto;margin-top:12px">';
    html += '<table class="list" style="width:100%">';
    html += '<thead><tr>';
    html += '<th>Código</th><th>Cliente</th><th>Cidade</th><th>Vendedor</th>';
    html += '<th>Orçado</th><th>Realizado</th><th>Desvio</th><th>Importado em</th><th>Ações</th>';
    html += '</tr></thead><tbody>';

    _projetos.forEach(function (p) {
      var orcado = p.custo_total || 0;
      var realizado = p._realizado_total || 0;
      var desvio = realizado - orcado;
      var desvCls = desvio > 0 ? ' style="color:#ef4444;font-weight:600"' : ' style="color:#10b981;font-weight:600"';

      html += '<tr>';
      html += '<td><strong>' + _esc(p.codigo_projeto || p.codigo_base) + '</strong></td>';
      html += '<td>' + _esc(p.cliente || '—') + '</td>';
      html += '<td>' + _esc(p.cidade || '—') + '</td>';
      html += '<td>' + _esc(p.vendedor_principal || '—') + '</td>';
      html += '<td>' + _fmt(orcado) + '</td>';
      html += '<td>' + _fmt(realizado) + '</td>';
      html += '<td' + desvCls + '>' + _fmt(desvio) + '</td>';
      html += '<td style="font-size:11px">' + (p.data_importacao || '—').substring(0, 10) + '</td>';
      html += '<td><button class="btn-text" onclick="window._t22_verDetalhe(' + p.id + ')" style="font-size:11px">Ver</button></td>';
      html += '</tr>';
    });

    html += '</tbody></table></div>';
    corpo.innerHTML = html;
  }

  function _card(titulo, valor, sub) {
    return '<div class="t21-card"><div class="t21-card-titulo">' + titulo + '</div><div class="t21-card-valor">' + valor + '</div><div class="t21-card-sub">' + sub + '</div></div>';
  }

  window._t22_verDetalhe = async function (id) {
    try {
      var proj = await api.get('/api/painel-compras/projeto/' + id);
      if (!proj || proj.ok === false) { alert(proj.erro || 'Não encontrado'); return; }

      var html = '<div class="t21-modal-overlay" onclick="this.remove()">';
      html += '<div class="t21-modal t21-modal-lg" onclick="event.stopPropagation()">';
      html += '<h3 style="margin:0 0 4px">' + _esc(proj.codigo_projeto || proj.codigo_base) + '</h3>';
      html += '<p style="font-size:12px;color:var(--muted);margin:0 0 16px">' + _esc(proj.cliente) + (proj.cidade ? ' — ' + _esc(proj.cidade) : '') + '</p>';

      var orcado = proj.custo_total || 0;
      var realizado = proj._realizado_total || 0;
      var desvio = realizado - orcado;

      html += '<div class="t21-cards" style="margin-bottom:12px">';
      html += _card('Orçado', _fmt(orcado), '');
      html += _card('Realizado', _fmt(realizado), '');
      var devCls = desvio > 0 ? 'color:#ef4444' : 'color:#10b981';
      html += '<div class="t21-card"><div class="t21-card-titulo">Desvio</div><div class="t21-card-valor" style="' + devCls + '">' + _fmt(desvio) + '</div><div class="t21-card-sub">' + (orcado ? _fmtPct(desvio / orcado * 100) : '—') + '</div></div>';
      html += '</div>';

      html += '<div class="sec-title">Orçamento (Itens previstos)</div>';
      if (proj.orcamento && proj.orcamento.length) {
        html += '<table class="list" style="width:100%;font-size:12px">';
        html += '<thead><tr><th>Bloco</th><th>Descrição</th><th>Fabricante</th><th>Qtd</th><th>Custo Unit.</th><th>Custo Total</th></tr></thead><tbody>';
        proj.orcamento.forEach(function (o) {
          html += '<tr>';
          html += '<td>' + _esc(o.bloco) + '</td>';
          html += '<td>' + _esc(o.descricao) + '</td>';
          html += '<td>' + _esc(o.fabricante) + '</td>';
          html += '<td>' + (o.quantidade || 0) + '</td>';
          html += '<td>' + _fmt(o.custo_unitario) + '</td>';
          html += '<td>' + _fmt(o.custo_total) + '</td>';
          html += '</tr>';
        });
        html += '</tbody></table>';
      } else {
        html += '<p style="font-size:12px;color:var(--muted)">Nenhum item de orçamento importado.</p>';
      }

      html += '<div class="sec-title" style="margin-top:16px">Compras Registradas</div>';
      if (proj.compras && proj.compras.length) {
        html += '<table class="list" style="width:100%;font-size:12px">';
        html += '<thead><tr><th>NF-e</th><th>Emitente</th><th>Descrição</th><th>Qtd</th><th>Valor Unit.</th><th>Valor Total</th><th>Data</th></tr></thead><tbody>';
        proj.compras.forEach(function (c) {
          html += '<tr>';
          html += '<td>' + _esc(c.nfe_numero || '—') + '</td>';
          html += '<td>' + _esc(c.nfe_emitente || '—') + '</td>';
          html += '<td>' + _esc(c.descricao || '—') + '</td>';
          html += '<td>' + (c.quantidade || 0) + '</td>';
          html += '<td>' + _fmt(c.valor_unitario) + '</td>';
          html += '<td>' + _fmt(c.valor_total) + '</td>';
          html += '<td style="font-size:11px">' + (c.nfe_data_emissao || c.data_registro || '—').substring(0, 10) + '</td>';
          html += '</tr>';
        });
        html += '</tbody></table>';
      } else {
        html += '<p style="font-size:12px;color:var(--muted)">Nenhuma compra registrada ainda.</p>';
      }

      html += '<div style="margin-top:16px;text-align:right">';
      html += '<button class="btn-text" style="color:var(--muted)" onclick="this.closest(\'.t21-modal-overlay\').remove()">Fechar</button>';
      html += '</div>';
      html += '</div></div>';
      document.body.insertAdjacentHTML('beforeend', html);
    } catch (e) {
      alert('Erro: ' + (e.message || e));
    }
  };

  window.telaShowHandlers[22] = function () {
    _carregar();
  };

})();
