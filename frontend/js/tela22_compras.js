// SE-267 — Painel de Compras (Fases 1-4)
(function () {
  'use strict';

  let _projetos = [];
  let _dashboard = {};
  let _chartLoaded = false;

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

  function _loadChartJs(cb) {
    if (_chartLoaded || window.Chart) { _chartLoaded = true; cb(); return; }
    var sc = document.createElement('script');
    sc.src = 'https://cdn.jsdelivr.net/npm/chart.js@4/dist/chart.umd.min.js';
    sc.onload = function () { _chartLoaded = true; cb(); };
    sc.onerror = function () { cb(); };
    document.head.appendChild(sc);
  }

  async function _carregar() {
    try {
      var st = await api.get('/api/painel-compras/status');
      // SE-317: toast se arquivo configurado mas não encontrado (sem bloquear tela)
      if (st.erro) avisoToast(st.erro, 6000);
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
    // SE-317: extensão renomeada de .vkpcompras para .vkpo
    html += '<p style="font-size:14px;color:var(--muted);margin-bottom:20px">O Painel de Compras armazena dados em um arquivo compartilhado (.vkpo).</p>';
    if (st.pasta) {
      html += '<p style="font-size:13px;margin-bottom:8px">Arquivo atual: <strong>' + _esc(st.pasta) + '</strong></p>';
    }
    html += '<button class="btn-text" style="margin-top:8px" onclick="window._t22_configurar()">' + (st.pasta ? 'Alterar Arquivo' : 'Selecionar Arquivo') + '</button>';
    html += '</div>';
    corpo.innerHTML = html;
  }

  window._t22_configurar = async function () {
    var arquivo = null;
    if (window.vektorium && window.vektorium.escolherArquivoPainel) {
      // SE-317: aceita .vkpo (novo) e .vkpcompras (legado) para conversão
      arquivo = await window.vektorium.escolherArquivoPainel({ titulo: 'Arquivo do Painel de Compras (.vkpo)', extensao: ['vkpo', 'vkpcompras'], nomeFilter: 'Painel de Compras' });
    } else {
      arquivo = await vkPromptAsync('Caminho do arquivo do Painel de Compras (.vkpo):');
    }
    if (!arquivo) return;
    try {
      var res = await api.post('/api/painel-compras/configurar-pasta', { pasta: arquivo });
      if (res && res.ok === false) { avisoToast('Erro: ' + (res.erro || 'Não foi possível acessar o arquivo.')); return; }
      _carregar();
    } catch (e) {
      avisoToast('Erro ao configurar arquivo: ' + (e.message || e));
    }
  };

  function _render() {
    var corpo = document.getElementById('t22_corpo');
    if (!corpo) return;
    var html = '';
    var d = _dashboard || {};

    // SE-317: botão "Alterar Arquivo" disponível quando painel está aberto
    html += '<div style="text-align:right;margin-bottom:4px"><button class="btn-text" onclick="window._t22_configurar()" style="font-size:11px;color:var(--muted)">Alterar Arquivo</button></div>';

    // Cards totalizadores
    html += '<div class="t21-cards">';
    html += _card('Projetos', d.n_projetos || 0, 'Propostas fechadas importadas');
    html += _card('Total Orçado', _fmt(d.total_orcado), 'Custo previsto');
    html += _card('Total Realizado', _fmt(d.total_realizado), 'Compras registradas');
    var desvioClass = (d.desvio || 0) > 0 ? 'color:#ef4444' : 'color:#10b981';
    html += '<div class="t21-card"><div class="t21-card-titulo">Desvio</div><div class="t21-card-valor" style="' + desvioClass + '">' + _fmt(d.desvio) + '</div><div class="t21-card-sub">' + _fmtPct(d.desvio_pct) + '</div></div>';
    html += '</div>';

    // Dashboard Chart.js (Fase 4)
    html += '<div style="display:flex;gap:16px;margin:12px 0;flex-wrap:wrap">';
    html += '<div style="flex:1;min-width:300px;max-width:600px"><canvas id="t22_chartBar" height="200"></canvas></div>';
    html += '<div style="flex:1;min-width:200px;max-width:300px"><canvas id="t22_chartPie" height="200"></canvas></div>';
    html += '</div>';

    // Botão relatório consolidado
    html += '<div style="margin:8px 0;display:flex;gap:8px;align-items:center">';
    html += '<button class="btn-text" onclick="window._t22_exportarConsolidado()" style="font-size:11px">Exportar Consolidado (Excel)</button>';
    html += '</div>';

    // Tabela de projetos
    html += '<div style="overflow-x:auto;margin-top:8px">';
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
      html += '<td>';
      html += '<button class="btn-text" onclick="window._t22_verDetalhe(' + p.id + ')" style="font-size:11px">Ver</button> ';
      html += '<button class="btn-text" onclick="window._t22_importarNFe(' + p.id + ')" style="font-size:11px">NF-e</button>';
      html += '</td>';
      html += '</tr>';
    });

    html += '</tbody></table></div>';
    corpo.innerHTML = html;

    _loadChartJs(function () { _renderCharts(); });
  }

  function _card(titulo, valor, sub) {
    return '<div class="t21-card"><div class="t21-card-titulo">' + titulo + '</div><div class="t21-card-valor">' + valor + '</div><div class="t21-card-sub">' + sub + '</div></div>';
  }

  // Fase 4: Dashboard Charts
  function _renderCharts() {
    if (!window.Chart || !_projetos.length) return;
    var labels = [];
    var orcados = [];
    var realizados = [];
    _projetos.forEach(function (p) {
      labels.push(p.codigo_projeto || p.codigo_base || '?');
      orcados.push(p.custo_total || 0);
      realizados.push(p._realizado_total || 0);
    });

    var barEl = document.getElementById('t22_chartBar');
    if (barEl) {
      new Chart(barEl, {
        type: 'bar',
        data: {
          labels: labels,
          datasets: [
            { label: 'Orçado', data: orcados, backgroundColor: '#3b82f6' },
            { label: 'Realizado', data: realizados, backgroundColor: '#10b981' }
          ]
        },
        options: {
          responsive: true,
          plugins: { title: { display: true, text: 'Orçado vs Realizado por Projeto' } },
          scales: { y: { beginAtZero: true } }
        }
      });
    }

    var pieEl = document.getElementById('t22_chartPie');
    if (pieEl) {
      var d = _dashboard || {};
      var orc = d.total_orcado || 0;
      var real = d.total_realizado || 0;
      var restante = Math.max(0, orc - real);
      new Chart(pieEl, {
        type: 'doughnut',
        data: {
          labels: ['Realizado', 'Restante'],
          datasets: [{ data: [real, restante], backgroundColor: ['#10b981', '#e5e7eb'] }]
        },
        options: {
          responsive: true,
          plugins: { title: { display: true, text: 'Execução do Orçamento' } }
        }
      });
    }
  }

  // Fase 2: NF-e XML Import
  window._t22_importarNFe = async function (projId) {
    var files = null;
    if (window.vektorium && window.vektorium.escolherArquivoXML) {
      files = await window.vektorium.escolherArquivoXML();
    }
    if (!files || !files.length) {
      var input = document.createElement('input');
      input.type = 'file';
      input.accept = '.xml';
      input.multiple = true;
      input.onchange = async function () {
        for (var i = 0; i < input.files.length; i++) {
          await _uploadNFe(projId, input.files[i]);
        }
        _carregar();
      };
      input.click();
      return;
    }
    for (var i = 0; i < files.length; i++) {
      try {
        var resp = await fetch(files[i]);
        var blob = await resp.blob();
        var file = new File([blob], files[i].split(/[\\/]/).pop(), { type: 'text/xml' });
        await _uploadNFe(projId, file);
      } catch (e) {
        avisoToast('Erro ao ler arquivo: ' + files[i]);
      }
    }
    _carregar();
  };

  async function _uploadNFe(projId, file) {
    try {
      var res = await api.upload('/api/painel-compras/projeto/' + projId + '/importar-nfe', file);
      if (res && res.ok === false) {
        avisoToast('Erro NF-e: ' + (res.erro || 'Falha'));
      }
    } catch (e) {
      avisoToast('Erro ao importar NF-e: ' + (e.message || e));
    }
  }

  // Fase 3: Relatórios
  window._t22_verDetalhe = async function (id) {
    try {
      var proj = await api.get('/api/painel-compras/projeto/' + id);
      if (!proj || proj.ok === false) { avisoToast(proj.erro || 'Não encontrado'); return; }

      var html = '<div class="t21-modal-overlay" onclick="this.remove()">';
      html += '<div class="t21-modal t21-modal-lg" onclick="event.stopPropagation()" style="max-height:90vh;overflow-y:auto">';
      html += '<h3 style="margin:0 0 4px">' + _esc(proj.codigo_projeto || proj.codigo_base) + '</h3>';
      html += '<p style="font-size:12px;color:var(--muted);margin:0 0 12px">' + _esc(proj.cliente) + (proj.cidade ? ' — ' + _esc(proj.cidade) : '') + '</p>';

      var orcado = proj.custo_total || 0;
      var realizado = proj._realizado_total || 0;
      var desvio = realizado - orcado;

      html += '<div class="t21-cards" style="margin-bottom:12px">';
      html += _card('Orçado', _fmt(orcado), '');
      html += _card('Realizado', _fmt(realizado), '');
      var devCls = desvio > 0 ? 'color:#ef4444' : 'color:#10b981';
      html += '<div class="t21-card"><div class="t21-card-titulo">Desvio</div><div class="t21-card-valor" style="' + devCls + '">' + _fmt(desvio) + '</div><div class="t21-card-sub">' + (orcado ? _fmtPct(desvio / orcado * 100) : '—') + '</div></div>';
      html += '</div>';

      // Botões de ação
      html += '<div style="margin-bottom:12px;display:flex;gap:6px;flex-wrap:wrap">';
      html += '<button class="btn-text" onclick="window._t22_importarNFe(' + id + ')" style="font-size:11px">Importar NF-e XML</button>';
      html += '<button class="btn-text" onclick="window._t22_exportar(' + id + ',\'orcamento\')" style="font-size:11px">Excel Orçamento</button>';
      html += '<button class="btn-text" onclick="window._t22_exportar(' + id + ',\'compras\')" style="font-size:11px">Excel Compras</button>';
      html += '<button class="btn-text" onclick="window._t22_exportar(' + id + ',\'comparativo\')" style="font-size:11px">Excel Comparativo</button>';
      html += '<button class="btn-text" onclick="window._t22_exportar(' + id + ',\'nfe\')" style="font-size:11px">Excel NF-e</button>';
      html += '<button class="btn-text" onclick="window._t22_exportar(' + id + ',\'blocos\')" style="font-size:11px">Excel Blocos</button>';
      html += '<button class="btn-text" onclick="window._t22_imprimirPDF(' + id + ',\'orcamento\')" style="font-size:11px">PDF Orçamento</button>';
      html += '<button class="btn-text" onclick="window._t22_imprimirPDF(' + id + ',\'compras\')" style="font-size:11px">PDF Compras</button>';
      html += '<button class="btn-text" onclick="window._t22_imprimirPDF(' + id + ',\'comparativo\')" style="font-size:11px">PDF Comparativo</button>';
      html += '</div>';

      // Tabela orçamento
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

      // Tabela compras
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
      avisoToast('Erro: ' + (e.message || e));
    }
  };

  // Fase 3: Excel export
  window._t22_exportar = function (projId, tipo) {
    api.baixarOuSalvar('/api/painel-compras/projeto/' + projId + '/relatorio/' + tipo);
  };

  window._t22_exportarConsolidado = function () {
    api.baixarOuSalvar('/api/painel-compras/relatorio/consolidado');
  };

  // Fase 3: PDF via impressão
  window._t22_imprimirPDF = async function (projId, tipo) {
    try {
      var dados = await api.get('/api/painel-compras/projeto/' + projId + '/relatorio-html/' + tipo);
      if (!dados || !dados.html) { avisoToast('Erro ao gerar relatório.'); return; }
      if (window.vektorium && window.vektorium.abrirImpressao) {
        window.vektorium.abrirImpressao(dados.html);
      } else {
        var win = window.open('', '_blank');
        win.document.write('<html><head><title>Relatório</title></head><body>' + dados.html + '</body></html>');
        win.document.close();
        win.print();
      }
    } catch (e) {
      avisoToast('Erro: ' + (e.message || e));
    }
  };

  window.telaShowHandlers[22] = function () {
    _carregar();
  };

})();
