# MAPA do PathToMesh

| Arquivo | O que tem | Onde mexer |
|---|---|---|
| `blender_engine.py` | Roda no Blender (`bpy`). `importar_e_converter_svg` (curva -> malha), `aplicar_materiais_e_empilhar` (extrusão, **`tratar_malha_objeto`**, materiais), montagem, câmeras, render | Regras de material: `REGRAS_MATERIAIS`. Tratamento da malha: `_limpar_bm`, `_marcar_arestas_bevel`, `_suavizar_so_curvas`, `tratar_malha_objeto` |
| `malha_logica.py` | Pura (sem bpy): `PADROES`, `LIMITES`, `normalizar`, `para_texto/de_texto`, `limitar_merge_m`, `largura_bevel_m`, `classificar_aresta`, `espessura_efetiva`, `selecionar_arestas_bevel` | Padrões e limites das opções de malha. `tratar` e `arredondar` vêm **desligados por padrão** (único ponto onde o padrão é definido: `PADROES`) |
| `nucleo.py` | `EstadoApp` (config; `opcoes_malha`, chave `malha` no config), `montar_comando_blender` (último argumento = opções da malha) | Argumentos do Blender, config |
| `app_ui.py` | Janela Tk; `SettingsWindow._build_ui`: opções de malha dentro do cartão "Renderização", abaixo das samples (Tratar, Arredondar, bordas, largura) + botão "Avançado" recolhível | Campos de opções |
| `app_web.py` | API da interface web (`configuracoes`/`salvar_configuracoes` levam `malha`) | — |
| `ui_web/index.html`, `app.js` | Mesmas opções no cartão "Renderização" (ids `cfg-malha-*`, `<details class="avancado">`); `CAMPOS_MALHA`, `preencherMalha`, `lerMalha` | Campos da malha na tela web |
| `launcher.py` / `launcher_web.py` | Launcher (web = `ApiLauncher`; Tk = reserva `Launcher`). **Autoatualização**: `_verificar_tudo` → `_autoatualizar` (só se `launcher.deve_autoatualizar(info, abrindo)`: disponível e sem clique em Abrir) → `_executar_atualizacao` (git/zip, versão, pip, reinício se o launcher mudou, exceto com clique pendente). `_trava` decide atualizar × clicar; `_fim_atualizacao` (Event) faz `abrir_app` esperar a atualização. Textos: `MSG_AUTO`, `MSG_AUTO_FALHOU`, `MSG_ESPERA_ATUALIZACAO` | Regra de quando atualiza; falha nunca bloqueia. Testes: `testar_autoatualizar.py`, `testar_launcher_web.py`, `testar_reinicio_launcher.py` |

**Transições da interface web:** tokens em `ui_web/tema.css` (`--t-dur` 280 ms entrada, `--t-sai` 180 ms, `--t-curva` cubic-bezier(.4,0,.2,1), `--t-desloca` 4 px, `--t-botao` 160 ms, `--anim-entrada`; reduced-motion desliga todas as animações e transições). Só opacity/translate: nada anima altura. Telas: `.tela.entrando` (estilo.css, ligado por `mostrarTela`); painéis, avisos e modais animam sozinhos ao sair do `hidden`; o Avançado usa só fade em `::details-content`. Responsivo: bloco no fim do `estilo.css` (≤760 px a lateral vira faixa no topo; ≤500 px de altura cabeçalho menor) e `launcher.css` (≤560 px). Teste: `/root/co/testes/pathtomesh/testar_animacoes_responsivas.py`.

**Desfoque de fundo (DOF):** `configurar_cameras(objetos, cameras, opcoes_malha)` liga `dof.use_dof` em todas as câmeras (Principal, Esquerda, Direita), com `focus_object` = a malha (se só há uma) ou o Empty `Foco_Camera` no centro delas, e `aperture_fstop` = opção `abertura_fstop` (padrão 2,8, limites 0,1–32; campo "Abertura da câmera" no Avançado da Tk e da web). Teste: `testar_desfoque_camera.py` (bpy falso).

`tratar` e `arredondar` (bevel) são independentes e ambos desligados por padrão; só-bevel não faz limpeza/dissolve/normais.

Testes (fora do repo): `python3 -I /root/co/testes/pathtomesh/rodar_todos.py`, `testar_malha.py` e `testar_opcoes_malha.py`. Só no Blender dá para conferir: contagens no log `>>> Malha ...`, bevel nas arestas certas, sombreamento, normais para fora.
