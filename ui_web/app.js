/* PathToMesh — interface web.
   Os botões chamam a classe Api do app_web.py (window.pywebview.api.<método>) sempre pela
   função chamar('<método>', ...). As etapas e o progresso do Blender chegam do Python por
   window.ptm.evento({...}) (evaluate_js). Os avisos aparecem num modal desta página. */
(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var inicio = null;              // dados do estado_inicial()
  var fila = [];                  // avisos esperando a vez (um modal por vez)
  var aoFecharAviso = null;
  var configBlendAtual = '';
  var svgEscolhido = '';          // nome do SVG escolhido nesta sessão ('' = nenhum)

  // ------------------------------------------------------------------ ponte com o Python
  function api() {
    return window.pywebview && window.pywebview.api;
  }

  function chamar(metodo) {
    var args = Array.prototype.slice.call(arguments, 1);
    var ponte = api();
    if (!ponte || typeof ponte[metodo] !== 'function') {
      return Promise.reject(new Error('a ponte com o Python não tem o método ' + metodo));
    }
    return ponte[metodo].apply(ponte, args).catch(function (erro) {
      registrarErro('erro ao chamar ' + metodo, erro);
      mostrarAviso('Erro', 'Não deu para concluir a ação (' + metodo + '):\n' + textoErro(erro) +
        '\n\nO que fazer: tente de novo. Se repetir, feche e abra o PathToMesh pelo launcher; o erro já foi gravado no log.', 'erro');
      return new Promise(function () {});    // já avisado: o resto da ação não roda
    });
  }

  function textoErro(erro) {
    if (!erro) return '';
    if (typeof erro === 'string') return erro;
    return erro.message || String(erro);
  }

  function registrarErro(resumo, erro) {
    try {
      var ponte = api();
      if (ponte && ponte.registrar_erro) {
        var p = ponte.registrar_erro(resumo + ': ' + textoErro(erro), (erro && erro.stack) || '');
        if (p && p.catch) p.catch(function () {});   // se nem o log funcionar, não insiste
      }
    } catch (e) { /* sem ponte: nada a fazer */ }
  }

  window.addEventListener('error', function (ev) {
    registrarErro('erro de JavaScript', ev.error || ev.message);
  });
  window.addEventListener('unhandledrejection', function (ev) {
    registrarErro('promessa sem tratamento', ev.reason);
  });

  // ------------------------------------------------------------------ modais de aviso
  function mostrarAviso(titulo, mensagem, tipo, depois) {
    fila.push({ titulo: titulo, mensagem: mensagem, tipo: tipo || 'aviso', depois: depois || null });
    if (fila.length === 1) abrirProximoAviso();
  }

  function abrirProximoAviso() {
    var a = fila[0];
    if (!a) return;
    var modal = document.querySelector('.modal-aviso');
    modal.classList.remove('tipo-aviso', 'tipo-erro', 'tipo-info');
    modal.classList.add('tipo-' + a.tipo);
    var icone = $('aviso-icone');
    var simbolo = { aviso: '#i-aviso', erro: '#i-erro', info: '#i-ok' }[a.tipo] || '#i-aviso';
    icone.querySelector('use').setAttribute('href', simbolo);
    icone.setAttribute('class', 'ic ic-titulo ' + ({ aviso: 'aviso', erro: 'erro', info: 'sucesso' }[a.tipo] || 'aviso'));
    $('aviso-titulo').textContent = a.titulo;
    $('aviso-mensagem').textContent = a.mensagem;
    aoFecharAviso = a.depois;
    $('janela-aviso').hidden = false;
    $('btn-aviso-ok').focus();
  }

  function fecharAviso() {
    $('janela-aviso').hidden = true;
    var depois = aoFecharAviso;
    aoFecharAviso = null;
    fila.shift();
    if (depois) depois();
    if (fila.length) abrirProximoAviso();
  }

  // ------------------------------------------------------------------ telas
  var ETAPAS = [['1', 'ARQUIVO'], ['2', 'PROCESSAMENTO'], ['3', 'IMAGENS']];

  function montarEtapas() {
    document.querySelectorAll('.tela[data-etapa]').forEach(function (tela) {
      var ativa = parseInt(tela.getAttribute('data-etapa'), 10);
      var nav = tela.querySelector('.etapas');
      nav.textContent = '';
      ETAPAS.forEach(function (etapa, i) {
        var idx = i + 1;
        if (idx > 1) {
          var linha = document.createElement('div');
          linha.className = 'etapa-linha' + (idx <= ativa ? ' acesa' : '');
          linha.setAttribute('aria-hidden', 'true');
          nav.appendChild(linha);
        }
        var item = document.createElement('div');
        item.className = 'etapa' + (idx <= ativa ? ' feita' : '') + (idx === ativa ? ' atual' : '');
        var num = document.createElement('span');
        num.className = 'etapa-num';
        if (idx < ativa) {
          num.innerHTML = '<svg class="ic"><use href="#i-check"/></svg>';
        } else {
          num.textContent = etapa[0];
        }
        var nome = document.createElement('span');
        nome.className = 'etapa-nome';
        nome.textContent = etapa[1];
        item.appendChild(num);
        item.appendChild(nome);
        if (idx === ativa) item.setAttribute('aria-current', 'step');
        nav.appendChild(item);
      });
    });
  }

  // Transição entre telas: a anterior some na hora e a nova entra com fade + leve deslize
  // (classe "entrando", ~220 ms, só CSS com opacity/transform; com movimento reduzido, só fade).
  // Como a anterior não fica por baixo, nada pisca nem se sobrepõe; a classe sai no fim.
  var telaAtual = null;

  function animarEntrada(tela) {
    tela.classList.remove('entrando');
    void tela.offsetWidth;                          // reinicia a animação se a classe já estava
    tela.classList.add('entrando');
  }

  function mostrarTela(chave) {
    document.querySelectorAll('.nav-item').forEach(function (item) {
      var ativo = item.getAttribute('data-tela') === chave;
      item.classList.toggle('ativo', ativo);
      if (ativo) item.setAttribute('aria-current', 'page'); else item.removeAttribute('aria-current');
    });
    if (chave === 'catalogo') atualizarCatalogo();
    var mudou = chave !== telaAtual;
    telaAtual = chave;
    document.querySelectorAll('.tela').forEach(function (tela) {
      var ativa = tela.id === 'tela-' + chave;
      tela.hidden = !ativa;
      if (!ativa) tela.classList.remove('entrando');
      else if (mudou) animarEntrada(tela);
    });
    document.querySelector('.area').scrollTop = 0;
    // a galeria só existe no Download: lista rápida; miniaturas só das novas
    if (chave === 'download' && inicio) atualizarGaleria();
  }

  // ------------------------------------------------------------------ logo do cabeçalho (1; 2 com a janela larga)
  function ajustarLogo() {
    if (!inicio) return;
    var img = $('logo-cabecalho');
    var largo = window.innerWidth >= inicio.limite_logo;
    var fonte = largo ? (inicio.logos.largo || inicio.logos.normal) : (inicio.logos.normal || inicio.logos.largo);
    if (!fonte) {
      img.hidden = true;
      $('nome-app').hidden = false;
      return;
    }
    if (img.getAttribute('src') !== fonte) img.setAttribute('src', fonte);
    img.classList.toggle('largo', largo && !!inicio.logos.largo);
    img.hidden = false;
    $('nome-app').hidden = true;
  }

  // ------------------------------------------------------------------ Upload
  function preencherSelect(select, opcoes, selecionado) {
    select.textContent = '';
    opcoes.forEach(function (o) {
      var op = document.createElement('option');
      op.value = typeof o === 'string' ? o : o.valor;
      op.textContent = typeof o === 'string' ? o : o.rotulo;
      select.appendChild(op);
    });
    select.value = selecionado;
  }

  function mostrarResinas(dados) {
    preencherSelect($('sel-resina'), dados.opcoes, dados.selecionado);
  }

  var CLASSES_TIPO = { BASE: 't-base', MDF: 't-mdf', MDF_COSTAS: 't-mdf', ACRILICO: 't-acrilico',
                       ACRILICO_GRAVADO: 't-acrilico', ACRILICO_ESPELHADO: 't-acrilico' };

  function mostrarAnalise(resultado) {
    var dados = resultado.dados;
    $('analise-vazia').hidden = true;
    $('analise-erro').hidden = !!dados;
    $('analise-dados').hidden = !dados;
    if (!dados) {
      $('analise-erro').textContent = resultado.texto + '\n\nO que fazer: confira se o arquivo é o SVG do troféu ' +
        '(exportado do CorelDRAW, com as cores da tabela de materiais) e escolha de novo no passo 1.';
      return;
    }
    $('analise-arquivo').textContent = dados.nome_arquivo;
    var lista = $('analise-materiais');
    lista.textContent = '';
    dados.materiais.forEach(function (m) {
      var li = document.createElement('li');
      li.className = 'material';
      var esquerda = document.createElement('div');
      var chip = document.createElement('span');
      chip.className = 'chip-tipo ' + (CLASSES_TIPO[m.tipo] || '');
      chip.textContent = m.tipo;
      var nome = document.createElement('span');
      nome.className = 'mono-md material-nome';
      nome.textContent = m.nome;
      esquerda.appendChild(chip);
      esquerda.appendChild(nome);
      var qtd = document.createElement('span');
      qtd.className = 'mono-md material-qtd';
      qtd.textContent = m.qtd;
      li.appendChild(esquerda);
      li.appendChild(qtd);
      lista.appendChild(li);
    });
    if (!dados.materiais.length) {
      var vazio = document.createElement('li');
      vazio.className = 'mono-sm lista-vazia';
      vazio.textContent = 'Nenhuma peça com cor da tabela de materiais.';
      lista.appendChild(vazio);
    }
    $('medida-fundo').textContent = dados.nome_fundo;
    $('medida-largura').textContent = dados.largura_mm + ' mm';
    $('medida-largura-cm').textContent = '(' + dados.largura_cm + ' cm)';
    $('medida-altura').textContent = dados.altura_mm + ' mm';
    $('medida-altura-cm').textContent = '(' + dados.altura_cm + ' cm)';
    $('analise-descartadas').hidden = !dados.descartadas;
    $('analise-descartadas-qtd').textContent = dados.descartadas;
  }

  function selecionarSvg() {
    chamar('selecionar_svg').then(function (r) {
      if (!r || !r.ok) return;
      var nome = $('svg-nome');
      nome.textContent = r.nome;
      nome.classList.remove('suave');
      nome.classList.add('sucesso');
      $('svg-dica').hidden = false;
      svgEscolhido = r.nome;
      $('guia').hidden = true;                       // primeiro uso: o passo a passo some com o SVG escolhido
      atualizarResumos();
      mostrarAnalise(r);
      atualizarGaleria();                            // a galeria passa a ser a da pasta deste SVG
      // peças que não serão convertidas: o aviso fica só no painel de análise (sem modal)
    });
  }

  function opcoesUpload() {
    return {
      render_auto: $('chk-render-auto').checked,
      cam_principal: $('chk-cam-principal').checked,
      cam_esquerda: $('chk-cam-esquerda').checked,
      cam_direita: $('chk-cam-direita').checked,
      usar_textura: $('chk-textura').checked,
      usar_verniz: $('chk-verniz').checked,
      resina: $('sel-resina').value
    };
  }

  // Antes de mandar ao Blender: o que falta, dizendo onde resolver (o Python confere de novo)
  function conferirAntes(op) {
    if (!svgEscolhido) {
      return { secao: 'arquivo', titulo: 'Falta o arquivo SVG',
               mensagem: 'Nenhum SVG escolhido ainda.\n\nO que fazer: no passo 1 da barra, clique em "Selecionar Arquivo SVG", escolha o SVG do troféu e clique em "Gerar no Blender" de novo.' };
    }
    if (op.render_auto && !(op.cam_principal || op.cam_esquerda || op.cam_direita)) {
      return { secao: 'cameras', titulo: 'Nenhuma câmera marcada',
               mensagem: 'Com "Renderizar automaticamente" ligado, pelo menos uma câmera precisa estar marcada.\n\nO que fazer: marque Principal, Esquerda ou Direita no passo 4 (ou desligue a renderização automática no passo 5 para só abrir o Blender).' };
    }
    return null;
  }

  function avancar() {
    var op = opcoesUpload();
    var falta = conferirAntes(op);
    if (falta) {
      abrirSecao(falta.secao, true);
      mostrarAviso(falta.titulo, falta.mensagem, 'aviso');
      return;
    }
    // as opções da barra vão para o config antes (o comando do Blender é montado com elas)
    salvarOpcoes().then(function () { return chamar('avancar', op); }).then(function (r) {
      if (!r.ok) {
        mostrarAviso(r.aviso.titulo, r.aviso.mensagem + '\n\nO que fazer: confira os passos da barra ao lado e clique em "Gerar no Blender" de novo.', 'aviso');
        return;
      }
      $('proc-status').textContent = r.status;
      $('proc-samples').textContent = r.samples;
      iniciarProgresso();
      gal.camsProntas = 0;
      mostrarContagem(0, 0);
      estadoBlender('trabalhando');
      mostrarTela('processing');
    });
  }

  // ------------------------------------------------------------------ Processing (eventos do Blender)
  // A barra mostra o progresso calculado no Python (nucleo.ProgressoRender): nunca volta, só
  // chega a 100% quando o Blender termina com sucesso; nas samples, entre as que o Cycles
  // confirma, anda pelo tempo estimado da passada (o Python manda o estado a cada 0,25 s) e,
  // sem estimativa nem informação do Blender, fica no modo "trabalhando" (faixa que vai e volta).
  // avanco: hora em que a porcentagem subiu pela última vez; ocupado: o Blender trabalha sem
  // progresso medido (preparação, shaders/BVH, denoise, gravação); fim: concluiu ou deu erro
  var prog = { real: false, base: null, recebido: 0, relogio: null, inicio: 0, pct: 0, avanco: 0, ocupado: true, fim: false };
  var ROTULO_ESTADO = { concluida: 'concluída', andamento: 'em andamento', pendente: 'pendente', pulada: 'pulada', erro: 'erro' };
  var MARCA_ESTADO = { concluida: '✓', erro: '!' };

  // ---- animações da barra e do logo (o visual fica no estilo.css)
  // Estados da barra: uma destas classes por vez no #proc-trilho.
  //   rodando = samples chegando; trabalhando = ocupado sem progresso medido (faixa vai e volta);
  //   concluido = terminou bem (efeito curto); erro = cor de erro, sem animação.
  var ESTADOS_BARRA = ['rodando', 'trabalhando', 'concluido', 'erro'];
  var DEMORA_MS = 4000;                 // sem avanço por mais que isto: mostra o logo animado
  var ESPERA_CONCLUSAO_MS = 900;        // tempo do efeito de conclusão antes de ir para o Download

  function movimentoReduzido() {
    return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function estadoBarra(nome) {
    var trilho = $('proc-trilho');
    ESTADOS_BARRA.forEach(function (e) { trilho.classList.toggle(e, e === nome); });
  }

  // estado da barra a partir de um evento 'progresso' (nucleo.ProgressoRender.estado())
  function estadoDoProgresso(d) {
    if (d.concluido) return d.sucesso === false ? 'erro' : 'concluido';
    if ((d.etapas || []).some(function (e) { return e.estado === 'erro'; })) return 'erro';
    return d.trabalhando ? 'trabalhando' : 'rodando';
  }

  // logo animado: enquanto o Blender está ocupado sem progresso medido ou a barra está parada há
  // mais de DEMORA_MS; some quando o progresso volta a andar ou o render termina
  function estaDemorando() {
    if (prog.fim) return false;
    return prog.ocupado || Date.now() - prog.avanco > DEMORA_MS;
  }

  function textoDaEtapa() {
    var etapas = (prog.base && prog.base.etapas) || [];
    for (var i = 0; i < etapas.length; i++) {
      if (etapas[i].estado === 'andamento') return etapas[i].titulo;
    }
    return $('proc-status').textContent;
  }

  function atualizarDemora() {
    var demorando = estaDemorando();
    $('proc-cartao').classList.toggle('demorando', demorando);
    if (demorando) {
      var txt = textoDaEtapa();
      if ($('proc-logo-texto').textContent !== txt) $('proc-logo-texto').textContent = txt;
    }
  }

  function terminarAnimacoes(estado) {
    if (prog.fim && $('proc-trilho').classList.contains('erro')) estado = 'erro';   // erro não vira sucesso
    prog.fim = true;
    estadoBarra(estado);
    atualizarDemora();
  }

  function porcentagem(valor) {
    valor = Math.max(prog.pct, Math.max(0, Math.min(100, valor)));
    if (valor > prog.pct) prog.avanco = Date.now();
    prog.pct = valor;
    $('proc-barra').style.width = valor + '%';
    $('proc-porcentagem').textContent = Math.floor(valor) + '%';
    $('proc-trilho').setAttribute('aria-valuenow', String(Math.floor(valor)));
  }

  function duracao(segundos) {
    var s = Math.max(0, Math.round(segundos));
    function dois(n) { return (n < 10 ? '0' : '') + n; }
    if (s < 60) return s + ' s';
    if (s < 3600) return Math.floor(s / 60) + ' min ' + dois(s % 60) + ' s';
    return Math.floor(s / 3600) + ' h ' + dois(Math.floor((s % 3600) / 60)) + ' min';
  }

  function mostrarTempos() {
    var passou = (Date.now() - prog.recebido) / 1000;
    var decorrido = prog.base ? prog.base.decorrido + passou : (Date.now() - prog.inicio) / 1000;
    var txt = 'Decorrido: ' + duracao(decorrido);
    if (prog.base && prog.base.restante !== null && prog.base.restante !== undefined) {
      var falta = prog.base.restante - passou;
      txt += '  ·  Restante: ' + (falta >= 1 ? '~' + duracao(falta) : 'quase lá');
    }
    $('proc-samples').textContent = txt;
  }

  function pararRelogio() {
    if (prog.relogio) clearInterval(prog.relogio);
    prog.relogio = null;
  }

  function iniciarProgresso() {
    pararRelogio();
    prog = { real: false, base: null, recebido: Date.now(), relogio: null, inicio: Date.now(), pct: 0,
             avanco: Date.now(), ocupado: true, fim: false };
    $('proc-barra').style.width = '0%';
    $('proc-porcentagem').textContent = '0%';
    $('proc-trilho').setAttribute('aria-valuenow', '0');
    estadoBarra('trabalhando');          // sem dados do Blender ainda: faixa indeterminada
    $('proc-etapas').textContent = '';
    etapasMostradas = null;
    atualizarDemora();
    prog.relogio = setInterval(function () {
      if (prog.real) mostrarTempos();
      atualizarDemora();
    }, 1000);
  }

  var etapasMostradas = null;

  function mostrarEtapas(etapas) {
    // o progresso chega várias vezes por segundo: a lista só é refeita quando uma etapa muda
    var assinatura = etapas.map(function (e) { return e.id + ':' + e.estado + ':' + e.titulo; }).join('|');
    if (assinatura === etapasMostradas) return;
    etapasMostradas = assinatura;
    var lista = $('proc-etapas');
    lista.textContent = '';
    etapas.forEach(function (e) {
      var li = document.createElement('li');
      li.className = 'body-md';
      li.setAttribute('data-estado', e.estado);
      var marca = document.createElement('span');
      marca.className = 'marca';
      marca.textContent = MARCA_ESTADO[e.estado] || '';
      var titulo = document.createElement('span');
      titulo.textContent = e.titulo;
      var situacao = document.createElement('span');
      situacao.className = 'situacao label-md suave';
      situacao.textContent = ROTULO_ESTADO[e.estado] || e.estado;
      li.appendChild(marca);
      li.appendChild(titulo);
      li.appendChild(situacao);
      lista.appendChild(li);
    });
  }

  function mostrarProgresso(d) {
    prog.real = true;
    prog.base = d;
    prog.recebido = Date.now();
    porcentagem(d.porcentagem);
    if (prog.ocupado && !d.trabalhando) prog.avanco = Date.now();   // as samples começaram: conta a demora daqui
    prog.ocupado = !!d.trabalhando;
    $('proc-status').textContent = d.atual;
    mostrarEtapas(d.etapas || []);
    mostrarTempos();
    var estado = estadoDoProgresso(d);
    if (estado === 'concluido' || estado === 'erro') terminarAnimacoes(estado);
    else if (!prog.fim) { estadoBarra(estado); atualizarDemora(); }
    if (d.concluido) pararRelogio();
    // na Processing só a contagem de imagens prontas (a galeria aparece no Download, no fim)
    gal.camsProntas = camerasProntas(d.etapas);
    mostrarContagem(gal.camsProntas, totalCameras(d.etapas));   // só mexe no DOM se o texto mudar
  }

  function mostrarContagem(prontas, total) {
    var el = $('proc-imagens');
    var txt = total ? 'Imagens prontas: ' + prontas + ' de ' + total : '';
    if (el.textContent !== txt) el.textContent = txt;
    el.hidden = !total;
  }

  window.ptm = {
    evento: function (d) {
      try {
        // com o progresso real chegando, os textos antigos (status/passo/amostras) não
        // sobrescrevem a etapa atual
        if (d.tipo === 'status') {
          if (!prog.real) $('proc-status').textContent = d.status;
        } else if (d.tipo === 'passo') {
          if (!prog.real) $('proc-status').textContent = d.status;
        } else if (d.tipo === 'amostras') {
          if (!prog.real) $('proc-status').textContent = d.status;
        } else if (d.tipo === 'progresso') {
          mostrarProgresso(d);
        } else if (d.tipo === 'concluido') {
          pararRelogio();
          var falhou = d.sucesso === false || prog.base && prog.base.sucesso === false;
          terminarAnimacoes(falhou ? 'erro' : 'concluido');
          $('proc-status').textContent = d.status;
          if (d.porcentagem !== null && d.porcentagem !== undefined) porcentagem(d.porcentagem);
          $('proc-samples').textContent = d.samples;
          estadoBlender(falhou ? 'falhou' : null);
          if (falhou || movimentoReduzido()) {
            mostrarTela('download');                 // atualiza a galeria com as imagens novas
          } else {
            // deixa a barra chegar a 100% e mostrar o efeito de conclusão antes de trocar de tela
            setTimeout(function () { mostrarTela('download'); }, ESPERA_CONCLUSAO_MS);
          }
        } else if (d.tipo === 'erro') {
          pararRelogio();
          terminarAnimacoes('erro');
          estadoBlender('falhou');
          mostrarAviso(d.titulo, d.mensagem + '\n\nO que fazer: confira o caminho do blender.exe na engrenagem ' +
            '(Configurações, no pé da barra), salve e clique em "Gerar no Blender" de novo.', 'erro');
        }
      } catch (e) {
        registrarErro('erro ao mostrar evento do Blender', e);
      }
      return true;
    }
  };

  // ------------------------------------------------------------------ Galeria (imagens geradas)
  // A lista vem rápida do Python (sem ler as imagens); as miniaturas vêm depois, uma por vez, e
  // só com a galeria na tela. A galeria fica SÓ na tela de conclusão (Download); a Processing
  // mostra apenas a contagem de imagens prontas. A imagem ampliada abre num modal (anterior/próxima).
  // pedindo/listando: hora do pedido em andamento (0 = nenhum; depois de 30 s, libera de novo)
  var gal = { itens: [], assinatura: null, mini: {}, falhou: {}, pedindo: 0, imgs: {},
              camsProntas: 0, lista: [], atual: -1, pedidoGrande: 0, listando: 0, denovo: false };

  function galeriaVisivel() {
    return !$('tela-download').hidden;
  }

  function atualizarGaleria() {
    if (gal.listando && Date.now() - gal.listando < 30000) { gal.denovo = true; return; }
    gal.listando = Date.now();
    chamar('listar_galeria').then(function (r) {
      gal.listando = false;
      gal.itens = r.itens || [];
      desenharGalerias();
      pedirMiniaturas();
      if (gal.denovo) { gal.denovo = false; atualizarGaleria(); }
    });
  }

  function desenharGalerias() {
    var assinatura = gal.itens.map(function (i) { return i.chave; }).join('\n');
    if (assinatura === gal.assinatura) return;      // nada mudou: o DOM fica como está
    gal.assinatura = assinatura;
    gal.imgs = {};
    document.querySelectorAll('[data-galeria]').forEach(function (cartao) {
      var itens = gal.itens;
      var grade = cartao.querySelector('.galeria-grade');
      grade.textContent = '';
      itens.forEach(function (item, i) { grade.appendChild(montarItem(item, i, itens)); });
      var vazia = cartao.querySelector('.galeria-vazia');
      if (vazia) vazia.hidden = itens.length > 0;
    });
    $('tela-download').classList.toggle('com-imagens', gal.itens.length > 0);
  }

  function montarItem(item, indice, lista) {
    var li = document.createElement('li');
    li.className = 'galeria-celula';
    var botao = document.createElement('button');
    botao.type = 'button';
    botao.className = 'galeria-item';
    botao.title = 'Ampliar ' + item.arquivo + ' (ou arraste para outro programa)';
    botao.draggable = true;
    botao.addEventListener('dragstart', function (ev) { aoArrastar(ev, item); });
    var quadro = document.createElement('div');
    quadro.className = 'galeria-miniatura';
    var img = document.createElement('img');
    img.alt = item.camera;
    img.decoding = 'async';
    if (gal.mini[item.chave]) {
      img.src = gal.mini[item.chave];
    } else {
      img.hidden = true;
      quadro.innerHTML = '<svg class="ic"><use href="#i-imagem"/></svg>';
    }
    quadro.appendChild(img);
    (gal.imgs[item.chave] = gal.imgs[item.chave] || []).push(img);
    var nome = document.createElement('span');
    nome.className = 'galeria-nome';
    nome.textContent = item.camera;
    var dados = document.createElement('span');
    dados.className = 'galeria-dados';
    dados.textContent = [item.dimensoes, item.tamanho, item.data].filter(Boolean).join('  ·  ');
    botao.appendChild(quadro);
    botao.appendChild(nome);
    botao.appendChild(dados);
    botao.addEventListener('click', function () { abrirImagem(lista, indice); });
    li.appendChild(botao);
    var copiar = document.createElement('button');
    copiar.type = 'button';
    copiar.className = 'botao-icone galeria-copiar';
    copiar.title = 'Copiar imagem (cole com Ctrl+V)';
    copiar.setAttribute('aria-label', 'Copiar imagem ' + item.camera);
    copiar.innerHTML = '<svg class="ic"><use href="#i-copiar"/></svg>';
    copiar.addEventListener('click', function (ev) { ev.stopPropagation(); copiarImagem(item); });
    li.appendChild(copiar);
    return li;
  }

  // ---- levar a imagem para outros programas (WhatsApp, Explorer, e-mail)
  // Arrastar: o arrasto do HTML (imagem data:) não sai da janela como arquivo; por isso ele é
  // cancelado e o Python começa o arrastar de arquivo nativo do Windows (DoDragDrop com o arquivo
  // real). Sem suporte neste PC, a tela orienta a usar Copiar imagem.
  var DICA_SEM_ARRASTO = 'Arrastar para fora não está disponível neste PC: use Copiar imagem e cole com Ctrl+V.';

  function aoArrastar(ev, item) {
    ev.preventDefault();
    if (!item) return;
    if (!inicio || !inicio.arrastar) { avisoRapido(DICA_SEM_ARRASTO, 'aviso'); return; }
    chamar('arrastar_imagem', item.chave).then(function (r) {
      if (!r || !r.ok) avisoRapido((r && r.mensagem) || DICA_SEM_ARRASTO, 'aviso');
    });
  }

  function copiarImagem(item) {
    if (!item) return;
    chamar('copiar_imagem', item.chave).then(function (r) { avisoRapido(r.mensagem, r.ok ? 'ok' : 'erro'); });
  }

  function copiarTodas() {
    chamar('copiar_todas').then(function (r) { avisoRapido(r.mensagem, r.ok ? 'ok' : 'erro'); });
  }

  var avisoRapidoRelogio = null;

  function avisoRapido(texto, tipo) {
    var el = $('aviso-rapido');
    if (!el || !texto) return;
    el.textContent = texto;
    el.className = 'aviso-rapido tipo-' + (tipo || 'ok');
    el.hidden = false;
    if (avisoRapidoRelogio) clearTimeout(avisoRapidoRelogio);
    avisoRapidoRelogio = setTimeout(function () { el.hidden = true; avisoRapidoRelogio = null; }, 3500);
  }

  function mostrarMiniatura(chave, src) {
    (gal.imgs[chave] || []).forEach(function (img) {
      img.src = src;
      img.hidden = false;
      var icone = img.parentNode && img.parentNode.querySelector('.ic');
      if (icone) icone.parentNode.removeChild(icone);
    });
  }

  function pedirMiniaturas() {
    if ((gal.pedindo && Date.now() - gal.pedindo < 30000) || !galeriaVisivel()) return;
    var falta = gal.itens.filter(function (i) { return !gal.mini[i.chave] && !gal.falhou[i.chave]; })[0];
    if (!falta) return;
    gal.pedindo = Date.now();
    chamar('miniatura', falta.chave).then(function (r) {
      gal.pedindo = false;
      if (r && r.ok) {
        gal.mini[falta.chave] = r.src;
        mostrarMiniatura(falta.chave, r.src);
      } else {
        gal.falhou[falta.chave] = true;
      }
      setTimeout(pedirMiniaturas, 0);              // a próxima, sem segurar a tela
    });
  }

  function abrirImagem(lista, indice) {
    gal.lista = lista;
    $('janela-imagem').hidden = false;
    mostrarImagem(indice);
    $('btn-imagem-fechar').focus();
  }

  function mostrarImagem(indice) {
    var item = gal.lista[indice];
    if (!item) return;
    gal.atual = indice;
    $('imagem-titulo').textContent = item.camera;
    $('imagem-info').textContent = [item.arquivo, item.dimensoes, item.tamanho, item.data].filter(Boolean).join('  ·  ');
    $('imagem-posicao').textContent = (indice + 1) + ' / ' + gal.lista.length;
    $('btn-imagem-anterior').disabled = indice <= 0;
    $('btn-imagem-proxima').disabled = indice >= gal.lista.length - 1;
    var img = $('imagem-grande');
    img.alt = item.camera;
    if (gal.mini[item.chave]) img.src = gal.mini[item.chave]; else img.removeAttribute('src');
    $('imagem-carregando').hidden = false;
    var pedido = ++gal.pedidoGrande;
    chamar('imagem', item.chave).then(function (r) {
      if (pedido !== gal.pedidoGrande) return;      // já foi para outra imagem
      $('imagem-carregando').hidden = true;
      if (r && r.ok) {
        img.src = r.src;
      } else {
        $('imagem-carregando').textContent = (r && r.erro) || 'Não deu para abrir a imagem.';
        $('imagem-carregando').hidden = false;
      }
    });
  }

  function navegarImagem(passo) {
    var novo = gal.atual + passo;
    if (novo >= 0 && novo < gal.lista.length) {
      $('imagem-carregando').textContent = 'Carregando...';
      mostrarImagem(novo);
    }
  }

  function fecharImagem() {
    gal.pedidoGrande++;
    $('janela-imagem').hidden = true;
    $('imagem-grande').removeAttribute('src');      // solta a memória da imagem grande
    $('imagem-carregando').textContent = 'Carregando...';
  }

  function camerasProntas(etapas) {
    return (etapas || []).filter(function (e) { return String(e.id).indexOf('camera:') === 0 && e.estado === 'concluida'; }).length;
  }

  function totalCameras(etapas) {
    return (etapas || []).filter(function (e) { return String(e.id).indexOf('camera:') === 0 && e.estado !== 'pulada'; }).length;
  }

  // ------------------------------------------------------------------ Catálogo
  var REALCES = [
    ['─', 'l-divisor'],
    ['📁', 'l-titulo'], ['📦', 'l-titulo'], ['📐', 'l-titulo'], ['📈', 'l-titulo'], ['📝', 'l-titulo'],
    ['⚠', 'l-aviso'], ['❌', 'l-erro'],
    ['Modalidade:', 'l-destaque'], ['Status: ✓', 'l-ok'], ['Status: ✗', 'l-apagado']
  ];

  function pintarRelatorio(pre, texto) {
    pre.textContent = '';
    texto.split('\n').forEach(function (linha, i, todas) {
      var span = document.createElement('span');
      var inicioLinha = linha.replace(/^\s+/, '');
      for (var j = 0; j < REALCES.length; j++) {
        if (inicioLinha.indexOf(REALCES[j][0]) === 0) { span.className = REALCES[j][1]; break; }
      }
      span.textContent = linha;
      pre.appendChild(span);
      if (i < todas.length - 1) pre.appendChild(document.createTextNode('\n'));
    });
  }

  var catalogo = { texto: null, pedindo: 0 };

  function atualizarCatalogo() {
    // a tela troca na hora (o relatório anterior continua lá); o novo chega quando o Python
    // terminar de mapear (às vezes numa unidade de rede) e só é repintado se mudou
    if (catalogo.pedindo && Date.now() - catalogo.pedindo < 30000) return;   // já tem um pedido andando
    catalogo.pedindo = Date.now();
    chamar('relatorio_catalogo').then(function (r) {
      catalogo.pedindo = false;
      if (r.texto === catalogo.texto) return;
      catalogo.texto = r.texto;
      pintarRelatorio($('catalogo-texto'), r.texto);
    });
  }

  // ------------------------------------------------------------------ Configurações
  // As opções do troféu (samples, estúdio, malha, desfoque, escala, animação) ficam na barra e
  // são carregadas ao abrir; os caminhos ficam na janela de Configurações. cfgSalva guarda os
  // caminhos JÁ SALVOS: o salvamento automático da barra manda estes, não o que está digitado
  // (sem salvar) na janela.
  var cfgSalva = null;
  var salvando = { timer: null, pendente: false };

  function carregarConfiguracoes() {
    return chamar('configuracoes').then(function (c) {
      cfgSalva = { blender_path: c.blender_path, catalogo_dir: c.catalogo_dir, resina_dir: c.resina_dir, blend_dir: c.blend_dir };
      $('cfg-samples').value = c.cycles_samples;
      preencherMalha(c.malha || {});
      configBlendAtual = c.blends.selecionado;
      preencherSelect($('cfg-blend'), c.blends.opcoes, c.blends.selecionado);
      mostrarBlender(c.blender_ok);
      atualizarDependentes();
    });
  }

  function abrirConfiguracoes() {
    if (!cfgSalva) { carregarConfiguracoes().then(abrirConfiguracoes); return; }
    $('cfg-blender').value = cfgSalva.blender_path;
    $('cfg-catalogo').value = cfgSalva.catalogo_dir;
    $('cfg-resina').value = cfgSalva.resina_dir;
    $('cfg-blend-dir').value = cfgSalva.blend_dir;
    // seções recolhíveis: só a primeira começa aberta
    document.querySelectorAll('#janela-config .secao-config').forEach(function (s, i) { s.open = (i === 0); });
    fecharPainel();
    $('janela-config').hidden = false;
    $('cfg-blender').focus();
  }

  // ------------------------------------------------------------------ faixa de status (pé da barra)
  var blenderOk = null;

  function mostrarBlender(ok) {
    blenderOk = ok;
    estadoBlender(null);
  }

  // estado: null (parado: pronto ou não encontrado), 'trabalhando' ou 'falhou'
  function estadoBlender(estado) {
    var luz = $('luz-blender');
    var texto;
    var classe;
    if (estado === 'trabalhando') {
      classe = 'procurando'; texto = 'Blender trabalhando…';
    } else if (estado === 'falhou') {
      classe = 'erro'; texto = 'O último render falhou: veja o aviso e tente de novo';
    } else if (blenderOk === false) {
      classe = 'aviso'; texto = 'Blender não encontrado: clique na engrenagem';
    } else if (blenderOk) {
      classe = 'ok'; texto = 'Blender pronto';
    } else {
      classe = 'procurando'; texto = 'Conferindo o Blender…';
    }
    luz.className = 'luz ' + classe;
    $('st-blender').textContent = texto;
    $('st-blender').title = texto + (cfgSalva ? ' (' + cfgSalva.blender_path + ')' : '');
  }

  // ------------------------------------------------------------------ passos da barra (sanfona)
  var CHAVE_SECOES = 'ptm.secoes';

  function lerEstadoSecoes() {
    try { return JSON.parse(window.localStorage.getItem(CHAVE_SECOES) || 'null') || {}; } catch (e) { return {}; }
  }

  function gravarEstadoSecoes() {
    var estado = {};
    document.querySelectorAll('.barra-lateral .secao').forEach(function (s) {
      estado[s.getAttribute('data-secao')] = !s.classList.contains('fechada');
    });
    try { window.localStorage.setItem(CHAVE_SECOES, JSON.stringify(estado)); } catch (e) { /* sem armazenamento: não lembra */ }
  }

  function abrirSecao(nome, abrir) {
    var s = document.querySelector('.barra-lateral .secao[data-secao="' + nome + '"]');
    if (!s) return;
    s.classList.toggle('fechada', !abrir);
    s.querySelector('.secao-alternar').setAttribute('aria-expanded', abrir ? 'true' : 'false');
    s.querySelector('.secao-corpo').hidden = !abrir;
    if (abrir) abrirPainelSeEstreito();
  }

  function montarSecoes() {
    var salvo = lerEstadoSecoes();
    document.querySelectorAll('.barra-lateral .secao').forEach(function (s) {
      var nome = s.getAttribute('data-secao');
      // primeira vez: só o passo 1 aberto; os outros mostram o resumo ao lado do título
      var aberta = salvo.hasOwnProperty(nome) ? !!salvo[nome] : nome === 'arquivo';
      s.classList.toggle('fechada', !aberta);
      s.querySelector('.secao-alternar').setAttribute('aria-expanded', aberta ? 'true' : 'false');
      s.querySelector('.secao-corpo').hidden = !aberta;
      s.querySelector('.secao-alternar').addEventListener('click', function () {
        var abrir = s.classList.contains('fechada');
        s.classList.toggle('fechada', !abrir);
        this.setAttribute('aria-expanded', abrir ? 'true' : 'false');
        s.querySelector('.secao-corpo').hidden = !abrir;
        gravarEstadoSecoes();
      });
    });
  }

  // ------------------------------------------------------------------ barra recolhível / painel (janela estreita)
  function estreito() {
    return !!(window.matchMedia && window.matchMedia('(max-width: 699px)').matches);
  }

  function alternarBarra() {
    var corpo = $('corpo-app');
    if (estreito()) {
      var abrir = !corpo.classList.contains('painel-aberto');
      corpo.classList.toggle('painel-aberto', abrir);
      $('fundo-barra').hidden = !abrir;
      $('btn-barra').setAttribute('aria-expanded', abrir ? 'true' : 'false');
    } else {
      var recolher = !corpo.classList.contains('recolhida');
      corpo.classList.toggle('recolhida', recolher);
      $('btn-barra').setAttribute('aria-expanded', recolher ? 'false' : 'true');
    }
  }

  function fecharPainel() {
    $('corpo-app').classList.remove('painel-aberto');
    $('fundo-barra').hidden = true;
    if (estreito()) $('btn-barra').setAttribute('aria-expanded', 'false');
  }

  function abrirPainelSeEstreito() {
    if (estreito() && !$('corpo-app').classList.contains('painel-aberto')) alternarBarra();
    if (!estreito()) { $('corpo-app').classList.remove('recolhida'); $('btn-barra').setAttribute('aria-expanded', 'true'); }
  }

  function ajustarBarraAoTamanho() {
    // ao sair do modo estreito, o painel volta a ser a barra; ao entrar, começa fechado
    if (!estreito()) { $('fundo-barra').hidden = true; $('corpo-app').classList.remove('painel-aberto'); }
    $('btn-barra').setAttribute('aria-expanded', estreito() ? ($('corpo-app').classList.contains('painel-aberto') ? 'true' : 'false')
      : ($('corpo-app').classList.contains('recolhida') ? 'false' : 'true'));
  }

  // Opções de malha: campo da tela -> chave salva em config.local.json ("malha"); o Python normaliza e limita os valores
  var CAMPOS_MALHA = {
    tratar: ['cfg-malha-tratar', 'bool'], arredondar: ['cfg-malha-arredondar', 'bool'],
    dissolve: ['cfg-malha-dissolve', 'bool'], suavizar: ['cfg-malha-suavizar', 'bool'],
    bevel_bordas: ['cfg-malha-bordas', 'txt'], bevel_pecas: ['cfg-malha-pecas', 'txt'],
    bevel_mm: ['cfg-malha-bevel-mm', 'txt'], merge_mm: ['cfg-malha-merge', 'txt'],
    resolucao_curva: ['cfg-malha-resolucao', 'txt'], dissolve_graus: ['cfg-malha-dissolve-graus', 'txt'],
    desfoque: ['cfg-malha-desfoque', 'bool'], abertura_fstop: ['cfg-malha-fstop', 'txt'],
    escala_referencia: ['cfg-malha-escala', 'bool'], altura_referencia_cm: ['cfg-malha-altura', 'txt'],
    bevel_segmentos: ['cfg-malha-segmentos', 'txt'], suavizar_graus: ['cfg-malha-suavizar-graus', 'txt'],
    animacao: ['cfg-malha-animacao', 'bool'], animacao_duracao_s: ['cfg-malha-anim-duracao', 'txt'],
    animacao_fps: ['cfg-malha-anim-fps', 'txt'], animacao_previa: ['cfg-malha-anim-previa', 'bool']
  };

  // Estado dependente: o bloco fica cinza e desabilitado, e o motivo aparece logo abaixo
  function dependente(bloco, motivo, ligado) {
    var b = $(bloco);
    b.classList.toggle('desligado', !ligado);
    b.querySelectorAll('input, select').forEach(function (el) { el.disabled = !ligado; });
    $(motivo).hidden = ligado;
  }

  // Duração, FPS e prévia só valem com a animação de câmera ligada (e com a renderização automática)
  function atualizarAnimacao() {
    var render = $('chk-render-auto').checked;
    dependente('bloco-render', 'st-motivo-render', render);
    dependente('grupo-cameras', 'st-motivo-cameras', render);
    if (render) dependente('bloco-animacao', 'st-motivo-anim', $('cfg-malha-animacao').checked);
    else $('st-motivo-anim').hidden = true;
  }

  function preencherMalha(m) {
    Object.keys(CAMPOS_MALHA).forEach(function (k) {
      var el = $(CAMPOS_MALHA[k][0]);
      if (CAMPOS_MALHA[k][1] === 'bool') el.checked = !!m[k]; else el.value = m[k] === undefined ? '' : m[k];
    });
    atualizarDependentes();
  }

  // A altura de referência só vale com "Renderizar em escala de referência" ligado (fica cinza, com o motivo)
  function atualizarAltura() {
    dependente('cfg-malha-altura-bloco', 'st-motivo-altura', $('cfg-malha-escala').checked);
  }

  // A abertura só vale com "Desfoque de fundo" ligado (fica cinza, com o motivo)
  function atualizarFstop() {
    dependente('cfg-malha-fstop-bloco', 'st-motivo-fstop', $('cfg-malha-desfoque').checked);
  }

  // Bevel (bordas, largura, segmentos, peças) só com "Arredondar"; merge, resolução, dissolve e
  // sombreamento só com "Tratar a malha"; cada ângulo só com a sua opção
  function atualizarMalha() {
    var arredondar = $('cfg-malha-arredondar').checked;
    var tratar = $('cfg-malha-tratar').checked;
    dependente('bloco-bevel', 'st-motivo-bevel', arredondar);
    dependente('bloco-bevel-av', 'st-motivo-bevel-av', arredondar);
    dependente('bloco-tratar', 'st-motivo-tratar', tratar);
    if (tratar) {
      $('cfg-malha-dissolve-graus').disabled = !$('cfg-malha-dissolve').checked;
      $('cfg-malha-suavizar-graus').disabled = !$('cfg-malha-suavizar').checked;
    }
  }

  function atualizarDependentes() {
    atualizarMalha();
    atualizarAltura();
    atualizarFstop();
    atualizarAnimacao();
    atualizarResumos();
  }

  // ------------------------------------------------------------------ resumo ao lado do título (passo fechado)
  function textoSelecionado(sel) {
    var op = sel.options[sel.selectedIndex];
    return op ? op.textContent : '';
  }

  function resumo(id, texto) {
    var el = $(id);
    if (el.textContent !== texto) el.textContent = texto;
    el.title = texto;
  }

  function atualizarResumos() {
    resumo('txt-resumo-arquivo', svgEscolhido || 'nenhum arquivo');
    var mat = [$('chk-textura').checked ? 'madeira' : 'cor lisa'];
    if ($('chk-verniz').checked) mat.push('verniz');
    if ($('cfg-malha-tratar').checked) mat.push('malha tratada');
    if ($('cfg-malha-arredondar').checked) mat.push('bevel ' + $('cfg-malha-bevel-mm').value + ' mm');
    resumo('txt-resumo-materiais', mat.join(' · '));
    var res = [textoSelecionado($('sel-resina')) || 'sem resina'];
    res.push($('cfg-malha-escala').checked ? $('cfg-malha-altura').value + ' cm' : 'tamanho real');
    resumo('txt-resumo-resina', res.join(' · '));
    var cams = [];
    if ($('chk-cam-principal').checked) cams.push('P');
    if ($('chk-cam-esquerda').checked) cams.push('E');
    if ($('chk-cam-direita').checked) cams.push('D');
    resumo('txt-resumo-cameras', [cams.join(' ') || 'sem câmera',
      $('cfg-malha-desfoque').checked ? 'f/' + $('cfg-malha-fstop').value : 'sem desfoque',
      textoSelecionado($('cfg-blend'))].join(' · '));
    var ren = $('chk-render-auto').checked ? [$('cfg-samples').value + ' samples'] : ['só abrir o Blender'];
    if ($('chk-render-auto').checked && $('cfg-malha-animacao').checked) {
      ren.push('vídeo ' + $('cfg-malha-anim-duracao').value + ' s' + ($('cfg-malha-anim-previa').checked ? ' (prévia)' : ''));
    }
    resumo('txt-resumo-render', ren.join(' · '));
  }

  function lerMalha() {
    var m = {};
    Object.keys(CAMPOS_MALHA).forEach(function (k) {
      var el = $(CAMPOS_MALHA[k][0]);
      m[k] = CAMPOS_MALHA[k][1] === 'bool' ? el.checked : el.value;
    });
    return m;
  }

  function fecharConfiguracoes() {
    $('janela-config').hidden = true;
  }

  function buscarPasta(campo, depois) {
    chamar('buscar_pasta').then(function (pasta) {
      if (!pasta) return;
      $(campo).value = pasta;
      if (depois) depois(pasta);
    });
  }

  // A lista de estúdios (passo 4) acompanha a pasta SALVA; se o escolhido mudou, salva de novo
  function atualizarBlends(pasta) {
    return chamar('listar_blends', pasta, $('cfg-blend').value || configBlendAtual).then(function (b) {
      var antes = $('cfg-blend').value;
      preencherSelect($('cfg-blend'), b.opcoes, b.selecionado);
      configBlendAtual = b.selecionado;
      atualizarResumos();
      if (antes !== b.selecionado) agendarSalvar();
    });
  }

  function dadosConfig(caminhos) {
    return {
      blender_path: caminhos.blender_path,
      catalogo_dir: caminhos.catalogo_dir,
      resina_dir: caminhos.resina_dir,
      blend_dir: caminhos.blend_dir,
      selected_blend: $('cfg-blend').value,
      cycles_samples: $('cfg-samples').value,
      malha: lerMalha()
    };
  }

  // Salvamento automático das opções da barra (um pouco depois da última mudança, e sempre
  // antes de gerar). Só depois de carregar o config: senão gravaria caminhos vazios.
  function agendarSalvar() {
    if (!cfgSalva) return;
    salvando.pendente = true;
    clearTimeout(salvando.timer);
    salvando.timer = setTimeout(salvarOpcoes, 700);
  }

  function salvarOpcoes() {
    clearTimeout(salvando.timer);
    if (!cfgSalva || !salvando.pendente) return Promise.resolve(null);
    salvando.pendente = false;
    return chamar('salvar_configuracoes', dadosConfig(cfgSalva)).then(function (r) {
      mostrarBlender(r.blender_ok);
      return r;
    });
  }

  // Botão "Salvar Configurações" (janela): grava os caminhos digitados e as opções da barra
  function salvarConfiguracoes() {
    var caminhos = {
      blender_path: $('cfg-blender').value, catalogo_dir: $('cfg-catalogo').value,
      resina_dir: $('cfg-resina').value, blend_dir: $('cfg-blend-dir').value
    };
    var resinaAntes = $('sel-resina').value;
    var pastaBlendsMudou = !cfgSalva || caminhos.blend_dir !== cfgSalva.blend_dir;
    clearTimeout(salvando.timer);
    salvando.pendente = false;
    chamar('salvar_configuracoes', dadosConfig(caminhos)).then(function (r) {
      cfgSalva = caminhos;
      mostrarResinas(r.resina);
      // a resina escolhida no passo 3 continua, se ainda existir na pasta
      if (resinaAntes && Array.prototype.some.call($('sel-resina').options, function (o) { return o.value === resinaAntes; })) {
        $('sel-resina').value = resinaAntes;
      }
      mostrarBlender(r.blender_ok);
      if (pastaBlendsMudou) atualizarBlends(caminhos.blend_dir);
      atualizarResumos();
      fecharConfiguracoes();
      mostrarAviso(r.titulo, r.mensagem, 'info');
    });
  }

  // ------------------------------------------------------------------ começo
  function ligar(id, funcao) {
    $(id).addEventListener('click', function (ev) { ev.preventDefault(); funcao(); });
  }

  function ligarFundoTranslucido() {
    var ponte = api();
    if (!ponte || typeof ponte.ativar_fundo_translucido !== 'function') return;
    // sem chamar(): se falhar, só fica a cor sólida (sem aviso)
    ponte.ativar_fundo_translucido().then(function (r) {
      document.documentElement.classList.toggle('translucido', !!(r && r.ok));
    }).catch(function () { document.documentElement.classList.remove('translucido'); });
  }

  function iniciar() {
    if (inicio) return;
    chamar('estado_inicial').then(function (e) {
      inicio = e;
      document.title = e.nome_app;
      $('nome-app').textContent = e.nome_app;
      $('logo-cabecalho').alt = e.nome_app;
      var icone = e.icone || (e.logos && e.logos.normal);   // logo animado do cartão de progresso
      if (icone) { $('proc-logo-img').setAttribute('src', icone); $('proc-logo-img').hidden = false; }
      $('rodape-texto').textContent = '© 2026 ' + e.nome_app + '. All rights reserved.';
      $('analise-vazia').textContent = e.aguardando;
      $('proc-status').textContent = e.status_inicial;
      $('proc-samples').textContent = e.samples_inicial;
      mostrarResinas(e.resina);
      ajustarLogo();
      carregarConfiguracoes();                     // opções do troféu na barra + status do Blender
      // galeria do último render: só a lista (rápida), depois que a tela já apareceu
      setTimeout(atualizarGaleria, 400);
      // fundo translúcido (Acrylic do Windows 11): só se o Python conseguiu ligar o efeito; senão a
      // cor sólida continua (Windows 10, transparência desligada, erro)
      setTimeout(ligarFundoTranslucido, 600);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    montarEtapas();
    montarSecoes();
    $('cfg-malha-desfoque').addEventListener('change', atualizarFstop);
    $('cfg-malha-escala').addEventListener('change', atualizarAltura);
    $('cfg-malha-animacao').addEventListener('change', atualizarAnimacao);
    // toda mudança na barra: estados dependentes e resumos; as opções salvas no config, também gravadas
    var SALVAM = ['cfg-samples', 'cfg-blend'].concat(Object.keys(CAMPOS_MALHA).map(function (k) { return CAMPOS_MALHA[k][0]; }));
    document.querySelectorAll('.barra-lateral input, .barra-lateral select').forEach(function (el) {
      ['change', 'input'].forEach(function (tipo) {
        el.addEventListener(tipo, function () {
          atualizarDependentes();
          if (SALVAM.indexOf(el.id) >= 0) agendarSalvar();
        });
      });
    });
    ligar('btn-barra', alternarBarra);
    $('fundo-barra').addEventListener('click', fecharPainel);
    window.addEventListener('resize', ajustarBarraAoTamanho);
    ajustarBarraAoTamanho();
    atualizarDependentes();
    document.querySelectorAll('.tela').forEach(function (tela) {
      tela.addEventListener('animationend', function (ev) {
        // só a animação da própria tela (as da barra e do logo também disparam animationend aqui)
        if (ev.target === tela && /^tela-/.test(ev.animationName)) tela.classList.remove('entrando');
      });
    });
    document.querySelectorAll('.nav-item').forEach(function (item) {
      item.addEventListener('click', function (ev) {
        ev.preventDefault();
        mostrarTela(item.getAttribute('data-tela'));
      });
    });
    ligar('btn-selecionar-svg', selecionarSvg);
    ligar('btn-avancar', avancar);
    ligar('btn-abrir-pasta', function () { chamar('abrir_pasta_saida'); });
    ligar('btn-galeria-pasta', function () { chamar('abrir_pasta_saida'); });
    ligar('btn-galeria-copiar-todas', copiarTodas);
    ligar('btn-imagem-copiar', function () { copiarImagem(gal.lista[gal.atual]); });
    $('imagem-grande').addEventListener('dragstart', function (ev) { aoArrastar(ev, gal.lista[gal.atual]); });
    ligar('btn-imagem-fechar', fecharImagem);
    ligar('btn-imagem-anterior', function () { navegarImagem(-1); });
    ligar('btn-imagem-proxima', function () { navegarImagem(1); });
    $('janela-imagem').addEventListener('click', function (ev) { if (ev.target === $('janela-imagem')) fecharImagem(); });
    ligar('btn-atualizar-catalogo', atualizarCatalogo);
    ligar('btn-configuracoes', abrirConfiguracoes);
    ligar('btn-config-fechar', fecharConfiguracoes);
    ligar('btn-config-salvar', salvarConfiguracoes);
    ligar('btn-buscar-blender', function () {
      chamar('buscar_blender').then(function (f) { if (f) $('cfg-blender').value = f; });
    });
    ligar('btn-buscar-catalogo', function () { buscarPasta('cfg-catalogo'); });
    ligar('btn-buscar-resina', function () { buscarPasta('cfg-resina'); });
    // a lista de estúdios (passo 4) muda ao salvar a pasta nova
    ligar('btn-buscar-blend-dir', function () { buscarPasta('cfg-blend-dir'); });
    ligar('btn-aviso-ok', fecharAviso);
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') {
        if (!$('janela-aviso').hidden) fecharAviso();
        else if (!$('janela-imagem').hidden) fecharImagem();
        else if (!$('janela-config').hidden) fecharConfiguracoes();
        else if ($('corpo-app').classList.contains('painel-aberto')) fecharPainel();
      } else if (!$('janela-imagem').hidden && $('janela-aviso').hidden && (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight')) {
        ev.preventDefault();
        navegarImagem(ev.key === 'ArrowLeft' ? -1 : 1);
      } else if (ev.key === 'Enter' && !$('janela-aviso').hidden) {
        ev.preventDefault();
        fecharAviso();
      }
    });
    window.addEventListener('resize', ajustarLogo);
    mostrarTela('upload');
    var ponte = api();
    if (ponte && typeof ponte.estado_inicial === 'function') iniciar();   // a ponte chegou antes
  });

  window.addEventListener('pywebviewready', iniciar);
})();
