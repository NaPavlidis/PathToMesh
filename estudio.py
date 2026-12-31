"""Estúdio automático dos renders (roda dentro do Blender, chamado pelo blender_engine).

Monta por script, sem arquivo externo, o fundo infinito, as luzes e o reflexo do mundo em volta do
troféu já montado, escalado e com as câmeras criadas. Tudo é proporcional à altura do troféu e fica
preso num Empty (NOME_GIRO) no centro dele: girar o Empty e o nó de rotação do mundo pelo ângulo da
câmera deixa todas as câmeras com a mesma luz e, no vídeo, o troféu parece girar num estúdio fixo.

As luzes e malhas da cena base só são ocultadas; as peças do troféu e a resina nunca são tocadas
(o que é da cena base vem de objetos_da_cena(), chamada antes de importar o SVG, e não do nome).
Recurso que faltar na versão do Blender só gera aviso no log (_definir).
"""
import contextlib
import math
import operator
import os
import shutil
import tempfile
import time
import warnings

import bpy
import mathutils  # type: ignore[reportMissingImports]

NOME_GIRO = "Estudio_Giro"
NOME_FUNDO = "Estudio_Fundo"
NOME_MUNDO = "Estudio_Mundo"
NOME_NO_GIRO = "Estudio_Giro_Reflexo"
ALTURA_BASE = 0.285    # altura (m) para a qual as potências abaixo foram ajustadas

# fundo: cor da parede; halo/chao: luz do fundo; principal/frente/contra: luz do troféu (W na ALTURA_BASE);
# reflexo: força das janelas de luz que só os reflexos veem
ESTUDIOS = {
    "escuro": {"fundo": (.036, .039, .046), "halo": 3.9, "chao": 2.4, "cor_halo": (.88, .94, 1),
               "principal": 6.5, "frente": 4.5, "contra": (3.5, 2.0), "cor_contra": (.80, .89, 1), "reflexo": .806},
    "escuro_quente": {"fundo": (.034, .031, .028), "halo": 4.4, "chao": 2.2, "cor_halo": (1, .80, .58),
                      "principal": 6.5, "frente": 4.5, "contra": (3.5, 3.0), "cor_contra": (1, .82, .58), "reflexo": .858},
}

# Prévia rápida (EEVEE): o EEVEE não aplica o 'spread' das luzes de área, que chegam mais fracas.
# Multiplicadores de partida por luz; calibrar_previa() ainda os ajusta contra a foto do Cycles.
MULT_PREVIA = {"Estudio_Chao": 1.0, "Estudio_Halo": 1.8, "Estudio_Principal": 2.7, "Estudio_Frente": 2.7,
               "Estudio_Contra_E": 9.3, "Estudio_Contra_D": 9.3}
LUZES_DO_FUNDO = ("Estudio_Chao", "Estudio_Halo")
MEDIDA_RESOLUCAO = (136, 170)
MEDIDA_SAMPLES_CYCLES = 48
MEDIDA_PASSOS = 5
MEDIDA_TOLERANCIA = .05
GANHO_MINIMO, GANHO_MAXIMO = .15, 8.0
CONFERENCIA_TOLERANCIA = .10
CAMERA_REFERENCIA = "Camera_Principal"
# O que transforma a luz em cor na imagem gravada, na ordem de repor (um limita as opções do seguinte)
CORES = ("render.image_settings.color_management", "display_settings.display_device", "display_settings.emulation",
         "view_settings.view_transform", "view_settings.look", "view_settings.exposure", "view_settings.gamma",
         "view_settings.use_curve_mapping", "view_settings.use_white_balance",
         "view_settings.white_balance_temperature", "view_settings.white_balance_tint")

# O estúdio montado nesta execução (None = 'cena' ou falha: nada gira e nada muda)
_ativo = None
# Das fotos desta execução: cores, foto (ou pixels), camera, quadro e, depois de medida, alvo
_referencia = None


def _aviso(texto):
    print(f"⚠️ Estúdio automático: {texto}", flush=True)


def _nome(obj):
    """Nome da peça do estúdio sem o '.001' que o Blender acrescenta quando a cena base já traz um estúdio
    salvo com os mesmos nomes."""
    return obj.name.partition(".")[0]


def _definir(alvo, atributo, valor):
    """alvo.atributo = valor; se esta versão do Blender não tiver o recurso, só avisa. True se deu certo."""
    try:
        if not hasattr(alvo, atributo):
            raise AttributeError("não existe nesta versão do Blender")
        setattr(alvo, atributo, valor)
        return True
    except Exception as e:
        _aviso(f"{atributo} não aplicado ({e})")
        return False


def _arvore_de_nos(dado):
    """node_tree de um Material/World novo. No Blender 5 os nós já vêm ligados e use_nodes é obsoleto."""
    if tuple(bpy.app.version) < (5, 0, 0) or dado.node_tree is None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dado.use_nodes = True
    return dado.node_tree


def objetos_da_cena():
    """Objetos da cena base. Chamar ANTES de importar o SVG: o que vier depois é do troféu."""
    return set(bpy.context.scene.objects)


def angulo_da_camera(posicao, centro):
    """Giro (rad, em Z) que põe o estúdio de frente para a câmera; 0 = câmera na frente (-Y)."""
    return math.atan2(posicao[0] - centro[0], centro[1] - posicao[1])


def sem_saltos(angulos):
    """Soma/subtrai voltas inteiras para ângulos vizinhos nunca saltarem de 180° para -180°."""
    saida = []
    for a in angulos:
        if saida:
            a -= 2 * math.pi * round((a - saida[-1]) / (2 * math.pi))
        saida.append(a)
    return saida


def perfil_do_fundo(u):
    """Perfil (y, z) do fundo infinito: chão, curva e parede, para um troféu de altura u."""
    y0, y1, r = -6 * u, 3.4 * u, 1.6 * u
    curva = [(y1 - r + r * math.sin(t * math.pi / 40), r - r * math.cos(t * math.pi / 40)) for t in range(1, 21)]
    return [(y0, 0.0), (y1 - r, 0.0)] + curva + [(y1, 12 * u)]


def _caixa(malhas):
    pontos = [o.matrix_world @ mathutils.Vector(c) for o in malhas for c in o.bound_box]
    minimo = [min(p[i] for p in pontos) for i in range(3)]
    maximo = [max(p[i] for p in pontos) for i in range(3)]
    return minimo, maximo


def _criar_fundo(op, giro, u, z_chao):
    vertices = [(x, y, z_chao + z - .0002) for y, z in perfil_do_fundo(u) for x in (-14 * u, 14 * u)]
    faces = [(i, i + 1, i + 3, i + 2) for i in range(0, len(vertices) - 2, 2)]
    malha = bpy.data.meshes.new(NOME_FUNDO)
    malha.from_pydata(vertices, [], faces)
    for face in malha.polygons:
        face.use_smooth = True
    material = bpy.data.materials.new(NOME_FUNDO)
    nos = _arvore_de_nos(material).nodes
    bsdf = next(n for n in nos if n.type == 'BSDF_PRINCIPLED')
    for entrada, valor in (("Base Color", (*op["fundo"], 1)), ("Roughness", .75), ("Specular IOR Level", .25)):
        if entrada in bsdf.inputs:
            bsdf.inputs[entrada].default_value = valor
    malha.materials.append(material)
    fundo = bpy.data.objects.new(NOME_FUNDO, malha)
    bpy.context.scene.collection.objects.link(fundo)
    fundo.parent = giro
    _definir(fundo, "visible_glossy", False)    # o acrílico reflete as janelas de luz, não a parede
    return fundo


def _criar_luz(nome, giro, u, posicao, alvo, tamanho, potencia, cor, recebe, reflete=True, abertura=100):
    """Luz de área em coordenadas do estúdio (unidade = altura do troféu, origem no centro dele)."""
    dados = bpy.data.lights.new(nome, 'AREA')
    dados.shape = 'RECTANGLE'
    dados.size, dados.size_y = tamanho[0] * u, tamanho[1] * u
    dados.energy = potencia * (u / ALTURA_BASE) ** 2
    dados.color = cor
    _definir(dados, "spread", math.radians(abertura))
    luz = bpy.data.objects.new(nome, dados)
    luz.location = [v * u for v in posicao]
    direcao = mathutils.Vector([a - p for a, p in zip(alvo, posicao)])
    luz.rotation_euler = direcao.to_track_quat('-Z', 'Y').to_euler()
    bpy.context.scene.collection.objects.link(luz)
    luz.parent = giro
    _definir(luz, "visible_camera", False)
    _definir(luz, "visible_glossy", reflete)
    _definir(getattr(luz, "light_linking", None), "receiver_collection", recebe)
    return luz


def _criar_mundo(op):
    """Mundo com Light Path: só os raios de reflexo veem as janelas de luz; o resto vê uma luz fraca.
    Retorna (mundo, entrada do ângulo de giro)."""
    mundo = bpy.data.worlds.new(NOME_MUNDO)
    arvore = _arvore_de_nos(mundo)
    arvore.nodes.clear()
    novo, ligar = arvore.nodes.new, arvore.links.new

    def conta(operacao, *valores):
        no = novo('ShaderNodeMath')
        no.operation = operacao
        for i, v in enumerate(valores):
            if isinstance(v, (int, float)):
                no.inputs[i].default_value = v
            else:
                ligar(v, no.inputs[i])
        return no.outputs[0]

    def degrau(valor, inicio, fim):
        no = novo('ShaderNodeMapRange')
        no.interpolation_type = 'SMOOTHSTEP'
        no.inputs['From Min'].default_value = inicio
        no.inputs['From Max'].default_value = fim
        ligar(valor, no.inputs[0])
        return no.outputs[0]

    coordenada = novo('ShaderNodeTexCoord')
    rotacao = novo('ShaderNodeVectorRotate')
    rotacao.name = NOME_NO_GIRO
    rotacao.rotation_type = 'Z_AXIS'
    ligar(coordenada.outputs['Generated'], rotacao.inputs[0])
    eixos = novo('ShaderNodeSeparateXYZ')
    ligar(rotacao.outputs[0], eixos.inputs[0])

    # faixas diagonais: painel (degradê do meio-tom ao claro, corte nítido), faixa escura e filete brilhante
    diagonal = conta('MULTIPLY_ADD', eixos.outputs[0], .70, eixos.outputs[2])
    f = conta('FRACT', conta('MULTIPLY_ADD', diagonal, 4.6, .62))
    painel = conta('MULTIPLY', degrau(f, .30, .325), conta('SUBTRACT', 1, degrau(f, .955, .98)))
    tom = conta('MULTIPLY_ADD', degrau(f, .30, 1.0), .74, .13)
    filete = conta('MULTIPLY', degrau(f, .13, .14), conta('SUBTRACT', 1, degrau(f, .175, .185)))
    escuro = conta('MULTIPLY_ADD', degrau(f, 0, .30), .08, .045)
    total = conta('ADD', conta('ADD', conta('MULTIPLY', painel, tom), escuro), conta('MULTIPLY', filete, .8))
    cinza = novo('ShaderNodeCombineColor')
    for i in range(3):
        ligar(total, cinza.inputs[i])

    reflexo = novo('ShaderNodeBackground')
    ligar(cinza.outputs[0], reflexo.inputs[0])
    reflexo.inputs[1].default_value = op["reflexo"]
    ambiente = novo('ShaderNodeBackground')
    ambiente.inputs[0].default_value = (*op["cor_halo"], 1)
    ambiente.inputs[1].default_value = .06
    caminho = novo('ShaderNodeLightPath')
    mistura = novo('ShaderNodeMixShader')
    ligar(caminho.outputs['Is Glossy Ray'], mistura.inputs[0])
    ligar(ambiente.outputs[0], mistura.inputs[1])
    ligar(reflexo.outputs[0], mistura.inputs[2])
    saida = novo('ShaderNodeOutputWorld')
    ligar(mistura.outputs[0], saida.inputs[0])
    return mundo, rotacao.inputs['Angle']


def _ocultar_cena_base(objetos):
    """Oculta (não apaga) o que veio da cena base, menos câmeras e Empties simples."""
    ocultos = 0
    for obj in objetos:
        try:
            if obj.type == 'CAMERA' or (obj.type == 'EMPTY' and not getattr(obj, "instance_collection", None)):
                continue
            obj.hide_render = True
            obj.hide_viewport = True
            ocultos += 1
        except Exception as e:
            _aviso(f"um objeto da cena base não foi ocultado ({e})")
    return ocultos


def _ajustar_render(scene):
    _definir(scene.render, "use_freestyle", False)
    _definir(scene.view_settings, "view_transform", 'AgX')
    _definir(scene.view_settings, "look", 'AgX - Medium High Contrast')
    _definir(scene.view_settings, "exposure", 0)
    cycles = getattr(scene, "cycles", None)
    _definir(cycles, "use_adaptive_sampling", True)
    _definir(cycles, "adaptive_threshold", .03)
    _definir(cycles, "sample_clamp_indirect", 4)


def _desfazer(criados, mundo_antes):
    """Montagem que falhou no meio: tira o que já foi criado e a cena fica como estava."""
    for obj in criados:
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass
    bpy.context.scene.world = mundo_antes


def montar(nome, objetos_trofeu, objetos_base):
    """Monta o estúdio 'nome' em volta do troféu. objetos_trofeu = lista do motor; objetos_base =
    objetos_da_cena(). Com 'cena' (ou nome desconhecido) não faz nada. Uma falha não derruba o render."""
    global _ativo, _referencia
    _ativo = _referencia = None
    op = ESTUDIOS.get(nome)
    if not op:
        return None
    scene = bpy.context.scene
    mundo_antes = scene.world
    criados = []
    try:
        bpy.context.view_layer.update()
        existentes = set(scene.objects)
        malhas = [o for o in objetos_trofeu if o in existentes and o.type == 'MESH' and not o.hide_render]
        if not malhas:
            _aviso("nenhuma malha do troféu; a cena ficou como estava")
            return None
        minimo, maximo = _caixa(malhas)
        centro = tuple((a + b) / 2 for a, b in zip(minimo, maximo))
        u = maximo[2] - minimo[2]
        if u <= 1e-6:
            _aviso("troféu sem altura; a cena ficou como estava")
            return None

        giro = bpy.data.objects.new(NOME_GIRO, None)
        criados.append(giro)
        scene.collection.objects.link(giro)
        giro.location = centro
        fundo = _criar_fundo(op, giro, u, minimo[2] - centro[2])
        criados.append(fundo)

        # A luz do troféu não bate no fundo, nem a do fundo no troféu
        do_trofeu = bpy.data.collections.new("Estudio_Luz_Trofeu")
        for obj in existentes:
            if obj in malhas or (obj.type == 'MESH' and obj not in objetos_base):
                do_trofeu.objects.link(obj)
        do_fundo = bpy.data.collections.new("Estudio_Luz_Fundo")
        do_fundo.objects.link(fundo)

        branco = (1, 1, 1)
        contra_e, contra_d = op["contra"]
        for args in (
            ("Estudio_Chao", (.5, -.4, 3.2), (0, 0, -.5), (1.4, 1.4), op["chao"], op["cor_halo"], do_fundo, False),
            ("Estudio_Halo", (0, .9, 2.6), (0, 3.4, .35), (.8, .8), op["halo"], op["cor_halo"], do_fundo, False),
            ("Estudio_Principal", (1.7, -2.0, 2.4), (0, 0, 0), (1.6, 1.6), op["principal"], branco, do_trofeu),
            ("Estudio_Frente", (-1.6, -2.6, .8), (0, 0, 0), (2, 2), op["frente"], branco, do_trofeu, False),
            ("Estudio_Contra_E", (-1.7, 1.0, 1.0), (0, 0, .1), (.3, 1.5), contra_e, op["cor_contra"], do_trofeu, True, 55),
            ("Estudio_Contra_D", (1.7, 1.1, 1.1), (0, 0, .1), (.3, 1.5), contra_d, op["cor_contra"], do_trofeu, True, 55),
        ):
            nome_luz, *resto = args
            criados.append(_criar_luz(nome_luz, giro, u, *resto))

        mundo, entrada_angulo = _criar_mundo(op)
        scene.world = mundo
    except Exception as e:
        _aviso(f"não foi possível montar ({e}); a cena ficou como estava")
        _desfazer(criados, mundo_antes)
        return None

    ocultos = _ocultar_cena_base(objetos_base)
    _ajustar_render(scene)
    _ativo = {"nome": nome, "giro": giro, "angulo": entrada_angulo, "centro": centro, "criados": criados}
    if scene.camera:
        girar_para(scene.camera)
    print(f">>> Estúdio automático: {nome} (altura {u * 100:.1f} cm, {ocultos} objeto(s) da cena base ocultado(s))", flush=True)
    return _ativo


def _aplicar_giro(angulo):
    _ativo["giro"].rotation_euler = (0.0, 0.0, angulo)
    _ativo["angulo"].default_value = -angulo


def girar_para(camera):
    """Vira o estúdio (fundo, luzes e reflexo) para a câmera. Sem estúdio montado, não faz nada."""
    if _ativo is None:
        return
    bpy.context.view_layer.update()
    _aplicar_giro(angulo_da_camera(camera.matrix_world.translation, _ativo["centro"]))


def _gravar_giro(angulos):
    _ativo["angulos"] = angulos
    for quadro, angulo in enumerate(angulos, start=1):
        _aplicar_giro(angulo)
        _ativo["giro"].keyframe_insert(data_path="rotation_euler", index=2, frame=quadro)
        _ativo["angulo"].keyframe_insert(data_path="default_value", frame=quadro)


def animar(camera, quadros, previa=False):
    """Vídeo: um keyframe de giro por quadro, como na câmera (mesma interpolação), lido da posição
    dela em cada quadro. Chamar depois das imagens. Sem estúdio montado, não faz nada."""
    if _ativo is None or not camera or not quadros:
        return
    scene = bpy.context.scene
    quadro_antes = scene.frame_current
    posicoes = []
    for quadro in range(1, quadros + 1):
        scene.frame_set(quadro)
        posicoes.append(tuple(camera.matrix_world.translation))
    angulos = sem_saltos([angulo_da_camera(p, _ativo["centro"]) for p in posicoes])
    _gravar_giro(angulos)
    scene.frame_set(quadro_antes)
    if previa:
        _aproximar_eevee(scene)
    print(f">>> Estúdio automático: giro acompanha a câmera em {quadros} quadros "
          f"({math.degrees(angulos[0]):.1f}° a {math.degrees(angulos[-1]):.1f}°)", flush=True)


def proximo_ganho(historico, alvo):
    """Próximo ganho pela secante. historico = [(ganho, luminância), ...], o mais novo por último."""
    ganho, valor = historico[-1]
    if len(historico) > 1 and abs(ganho - historico[-2][0]) > 1e-3:
        inclinacao = (valor - historico[-2][1]) / (ganho - historico[-2][0])
        novo = ganho + (alvo - valor) / inclinacao if inclinacao > 1e-6 else ganho
    else:
        novo = ganho * alvo / max(valor, 1e-6)
    return min(GANHO_MAXIMO, max(GANHO_MINIMO, novo))


def ajustar_ganhos(medir, alvo):
    """Um ganho por grupo de luzes até medir(ganhos) ficar a MEDIDA_TOLERANCIA do alvo, em no máximo
    MEDIDA_PASSOS medições. medir e alvo são {grupo: luminância}. Devolve o MELHOR passo medido:
    (ganhos, {grupo: medido / alvo})."""
    if not all(math.isfinite(v) and v > 1e-5 for v in alvo.values()):
        raise ValueError(f"alvo sem luz para comparar {alvo}")
    ganhos, historico, melhor = dict.fromkeys(alvo, 1.0), [], None
    for _ in range(MEDIDA_PASSOS):
        medido = medir(dict(ganhos))
        razoes = {g: medido[g] / alvo[g] for g in alvo}
        if not all(math.isfinite(r) for r in razoes.values()):
            raise ValueError(f"medição inválida {medido}")
        erro = max(abs(r - 1) for r in razoes.values())
        if melhor is None or erro < melhor[0]:
            melhor = (erro, ganhos, razoes)
        if erro <= MEDIDA_TOLERANCIA:
            break
        historico.append((ganhos, medido))
        ganhos = {g: proximo_ganho([(k[g], v[g]) for k, v in historico], alvo[g]) for g in alvo}
    return melhor[1], melhor[2]


@contextlib.contextmanager
def _preservando(itens):
    """Devolve cada (objeto, atributo) ao valor de antes, na ordem dada, mesmo com erro no meio."""
    antes = [(alvo, nome, getattr(alvo, nome)) for alvo, nome in itens if hasattr(alvo, nome)]
    try:
        yield
    finally:
        for alvo, nome, valor in antes:
            try:
                setattr(alvo, nome, valor)
            except Exception as e:
                _aviso(f"{nome} não restaurado ({e})")


@contextlib.contextmanager
def acrilico_sem_grao(scene, ativo=True):
    """Só para a prévia EEVEE com peça transparente (ativo=False: nada muda). 'DITHERED' sorteia a transparência e, com poucas
    samples, o vídeo cintila; 'BLENDED' mistura sem sorteio. O desfoque sai junto porque borraria a peça
    'blended' (ela não entra na profundidade). Tudo volta ao que era na saída."""
    materiais = list({slot.material.name: slot.material for obj in (getattr(scene, "objects", ()) if ativo else ())
                      if getattr(obj, "type", "") == 'MESH' for slot in obj.material_slots
                      if slot.material and slot.material.name.startswith("Mat_Cristal_")}.values())
    itens = [(m, nome) for m in materiais for nome in ("surface_render_method", "use_transparency_overlap")]
    dof = getattr(getattr(scene.camera, "data", None), "dof", None) if materiais else None
    if dof is not None:
        itens.append((dof, "use_dof"))
    with _preservando(itens):
        for material in materiais:
            _definir(material, "surface_render_method", 'BLENDED')
            _definir(material, "use_transparency_overlap", True)   # frente e verso da chapa
        if dof is not None:
            dof.use_dof = False
        yield


# ------------------------------------------------------------------ cor: o vídeo sai com a cor das fotos
def _ler_cores(scene):
    """{caminho: valor} do que transforma a luz em cor na imagem gravada."""
    caminhos = list(CORES)
    if getattr(scene.render.image_settings, "color_management", "") == 'OVERRIDE':
        caminhos += ["render.image_settings." + c for c in CORES if not c.startswith("render.")]
    cores = {}
    for caminho in caminhos:
        try:
            cores[caminho] = operator.attrgetter(caminho)(scene)
        except AttributeError:
            pass    # não existe nesta versão do Blender
    return cores


def _mesmo_valor(a, b):
    return abs(a - b) < 1e-5 if isinstance(a, float) and isinstance(b, float) else a == b


def _repor_cores(scene, cores):
    """Põe de volta os valores de cor que mudaram. Devolve {caminho: valor encontrado}."""
    mudou = {}
    for caminho, valor in cores.items():
        dono, nome = caminho.rsplit(".", 1)
        try:
            alvo = operator.attrgetter(dono)(scene)
            atual = getattr(alvo, nome)
            if not _mesmo_valor(atual, valor):
                mudou[caminho] = atual
                setattr(alvo, nome, valor)
        except Exception as e:
            mudou.setdefault(caminho, f"não reposto: {e}")
    return mudou


def _texto_valor(valor):
    return f"{valor:.3g}" if isinstance(valor, float) else str(valor)


def _texto_cores(cores):
    return ", ".join(f"{c.replace('render.', '')} {_texto_valor(v)}" for c, v in cores.items())


@contextlib.contextmanager
def cores_das_fotos(scene):
    """Durante o vídeo, mantém os valores de cor que as fotos usaram. Uma animação ou driver da cena base
    pode trocá-los a cada quadro e a cada render, por isso são repostos depois de cada troca de quadro e
    antes de cada render. Sem estúdio montado, não faz nada."""
    cores = (_referencia or {}).get("cores")
    if _ativo is None or not cores:
        yield
        return
    avisados = set()

    def repor(*args):
        mudou = {c: v for c, v in _repor_cores(scene, cores).items() if c not in avisados}
        avisados.update(mudou)
        for c, v in mudou.items():
            print(f"⚠️ Vídeo: {c} estava {_texto_valor(v)} e nas fotos era {_texto_valor(cores[c])}; "
                  "valor das fotos reposto", flush=True)

    listas = (bpy.app.handlers.frame_change_post, bpy.app.handlers.render_pre)
    repor()
    for lista in listas:
        lista.append(repor)
    try:
        yield
    finally:
        for lista in listas:
            if repor in lista:
                lista.remove(repor)


# ------------------------------------------------------------------ referência: a foto do Cycles
def antes_da_foto(scene):
    """(hora, valores de cor) de antes do render, para guardar_foto. A foto é gravada com estes valores;
    depois dela, uma animação da cena base já pode tê-los trocado."""
    try:
        return time.time(), _ler_cores(scene) if _ativo else {}
    except Exception as e:
        _aviso(f"valores de cor das fotos não lidos ({e})")
        return time.time(), {}


def guardar_foto(scene, camera, caminho, antes):
    """Depois de cada foto: guarda os valores de cor dela e o arquivo como referência de brilho
    (de preferência a Camera_Principal). antes = antes_da_foto()."""
    global _referencia
    if _ativo is None:
        return
    try:
        inicio, cores = antes
        if _referencia is None:
            _referencia = {"cores": cores}
        # 2 s de folga: há sistema de arquivos que arredonda a hora
        valida = os.path.isfile(caminho) and os.path.getmtime(caminho) >= inicio - 2
        if valida and ("foto" not in _referencia or camera.name == CAMERA_REFERENCIA):
            _referencia.update(cores=cores, foto=caminho, camera=camera, quadro=scene.frame_current)
    except Exception as e:
        _aviso(f"foto de referência não guardada ({e})")


def garantir_referencia(scene, previa):
    """Prévia sem a foto da Camera_Principal nesta execução: tira uma referência pequena dela no Cycles
    (a capa do vídeo é frontal; a foto de outro ângulo só serve se isto falhar). Chamar ANTES de animar o
    estúdio e de mudar o motor ou o formato."""
    global _referencia
    if _ativo is None or not previa:
        return
    if _referencia and "foto" in _referencia and _referencia["camera"].name == CAMERA_REFERENCIA:
        return
    camera = bpy.data.objects.get(CAMERA_REFERENCIA)
    if camera is None:
        return
    try:
        cores = (_referencia or {}).get("cores") or _ler_cores(scene)
        with cores_das_fotos(scene), _medindo(scene, camera, scene.frame_current) as renderizar:
            scene.render.engine = 'CYCLES'
            scene.cycles.samples = MEDIDA_SAMPLES_CYCLES
            scene.cycles.use_denoising = False
            _referencia = {"cores": cores, "pixels": renderizar(), "camera": camera, "quadro": scene.frame_current}
        print(">>> Prévia rápida: sem foto da Camera_Principal; referência de brilho pequena feita no Cycles", flush=True)
    except Exception as e:
        _aviso(f"referência de brilho não gerada ({e})")


# ------------------------------------------------------------------ medição na imagem final
def _ler_imagem(caminho):
    """Pixels (altura, largura, RGBA) da imagem gravada, com o RGB decodificado do sRGB."""
    import numpy
    imagem = bpy.data.images.load(caminho, check_existing=False)
    try:
        largura, altura = imagem.size
        pixels = numpy.empty(largura * altura * 4, dtype=numpy.float32)
        imagem.pixels.foreach_get(pixels)
        pixels = pixels.reshape(altura, largura, 4)
        if not imagem.is_float:    # 8 bits: o Blender entrega o valor do arquivo; 16 bits já vem linear
            rgb = pixels[..., :3]
            pixels[..., :3] = numpy.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
        return pixels
    finally:
        bpy.data.images.remove(imagem)


def _mascaras(recorte):
    """Do quadro sem o fundo e com filme transparente: onde é troféu e onde é fundo."""
    alfa = recorte[..., 3]
    mascaras = {"fundo": alfa < .02, "trofeu": alfa > .98}
    if not all(m.sum() >= 20 for m in mascaras.values()):
        raise ValueError("o troféu ou o fundo não aparece no quadro medido")
    return mascaras


def _luminancias(rgba, mascaras, centro=1.0):
    """Luminância média de cada região. A imagem pode ter outra resolução (mesma proporção) que as
    máscaras; centro < 1 usa só essa fração do meio do quadro."""
    altura, largura = rgba.shape[:2]
    corte_y, corte_x = (round(n * (1 - centro) / 2) for n in (altura, largura))
    lum = (rgba[..., :3] @ (.2126, .7152, .0722))[corte_y:altura - corte_y, corte_x:largura - corte_x]
    medias = {}
    for nome, m in mascaras.items():
        linhas = [y * m.shape[0] // altura for y in range(corte_y, altura - corte_y)]
        colunas = [x * m.shape[1] // largura for x in range(corte_x, largura - corte_x)]
        medias[nome] = float(lum[m[linhas][:, colunas]].mean())
    return medias


@contextlib.contextmanager
def _giro_parado(camera):
    """Estúdio de frente para a câmera, sem os keyframes do vídeo (o render os reavaliaria)."""
    giro, entrada = _ativo["giro"], _ativo["angulo"]
    rotacao, angulo = tuple(giro.rotation_euler), entrada.default_value
    acoes = []
    for dono in (giro, entrada.id_data):
        dados = getattr(dono, "animation_data", None)
        if dados and dados.action:
            acoes.append((dados, dados.action, getattr(dados, "action_slot", None)))
    try:
        for dados, _, _ in acoes:
            dados.action = None
        girar_para(camera)
        yield
    finally:
        giro.rotation_euler, entrada.default_value = rotacao, angulo
        try:
            for dados, acao, slot in acoes:
                dados.action = acao
                if slot is not None:
                    dados.action_slot = slot
        except Exception as e:
            _aviso(f"animação do giro refeita ({e})")
            _gravar_giro(_ativo["angulos"])


@contextlib.contextmanager
def _medindo(scene, camera, quadro, parado=True):
    """Prepara um render pequeno da câmera, em PNG de 8 bits com a cor da cena, e entrega
    renderizar(so_trofeu=False) -> pixels. parado: o estúdio olha para a câmera; senão, vale a animação.
    Na saída, câmera, giro, quadro, resolução, motor e formato voltam ao que eram."""
    render, imagem, cycles = scene.render, scene.render.image_settings, scene.cycles
    fundo = next(o for o in _ativo["criados"] if _nome(o) == NOME_FUNDO)
    itens = [(scene, "camera"), (render, "engine"), (render, "resolution_x"), (render, "resolution_y"),
             (render, "resolution_percentage"), (render, "film_transparent"), (render, "use_persistent_data"),
             (render, "filepath"), (cycles, "samples"), (cycles, "use_denoising"), (fundo, "hide_render"),
             (imagem, "media_type"), (imagem, "file_format"), (imagem, "color_mode"), (imagem, "color_depth"),
             (imagem, "color_management")]
    cor = getattr(imagem, "color_management", None)
    quadro_antes = scene.frame_current
    pasta = tempfile.mkdtemp(prefix="ptm_previa_")
    caminho = os.path.join(pasta, "medida.png")

    def renderizar(so_trofeu=False):
        if os.path.exists(caminho):
            os.remove(caminho)    # render que não grave nada não pode reaproveitar a medida anterior
        with _preservando([(fundo, "hide_render"), (render, "film_transparent"), (imagem, "color_mode")]):
            if so_trofeu:
                fundo.hide_render, render.film_transparent, imagem.color_mode = True, True, 'RGBA'
            bpy.ops.render.render(write_still=True)
        return _ler_imagem(caminho)

    try:
        with _preservando(itens):
            if quadro != quadro_antes:
                scene.frame_set(quadro)
            scene.camera = camera
            render.resolution_x, render.resolution_y = MEDIDA_RESOLUCAO
            render.resolution_percentage = 100
            render.use_persistent_data = False    # as potências mudam entre um render e outro
            if hasattr(imagem, "media_type"):     # Blender 5: antes do formato (o vídeo deixa em VIDEO)
                imagem.media_type = 'IMAGE'
            imagem.file_format = 'PNG'
            imagem.color_mode = 'RGB'
            imagem.color_depth = '8'
            if cor is not None:
                imagem.color_management = cor
            render.filepath = caminho
            with _giro_parado(camera) if parado else contextlib.nullcontext():
                yield renderizar
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
        if scene.frame_current != quadro_antes or parado:
            scene.frame_set(quadro_antes)


def _medir_ganhos(scene, aplicar):
    """Alvo: a foto do Cycles. Mede o EEVEE da mesma câmera e com o mesmo giro, já na cor final."""
    if not _referencia or "camera" not in _referencia:
        raise ValueError("sem foto de referência")
    pixels = _referencia.get("pixels")
    if pixels is None:
        pixels = _ler_imagem(_referencia["foto"])
    with _medindo(scene, _referencia["camera"], _referencia["quadro"]) as renderizar:
        mascaras = _mascaras(renderizar(so_trofeu=True))
        alvo = _referencia["alvo"] = _luminancias(pixels, mascaras)

        def medir(ganhos):
            aplicar(ganhos)
            return _luminancias(renderizar(), mascaras)

        return ajustar_ganhos(medir, alvo)


def calibrar_previa(scene):
    """Prévia rápida: acerta a potência das luzes do EEVEE para a imagem final ter o brilho da foto.
    Chamar depois de escolher o motor e antes do vídeo. Sem estúdio montado, ou com a prévia no Cycles,
    não faz nada. Uma falha não derruba o vídeo: ficam os multiplicadores de partida."""
    if _ativo is None or scene.render.engine == 'CYCLES':
        return
    try:
        potencias = [(o, o.data.energy) for o in _ativo["criados"] if o.type == 'LIGHT']

        def aplicar(ganhos):
            for o, potencia in potencias:
                grupo = "fundo" if _nome(o) in LUZES_DO_FUNDO else "trofeu"
                o.data.energy = potencia * MULT_PREVIA.get(_nome(o), 1.0) * ganhos[grupo]

        ganhos = {"fundo": 1.0, "trofeu": 1.0}
        try:
            ganhos, razoes = _medir_ganhos(scene, aplicar)
            longe = any(abs(r - 1) > MEDIDA_TOLERANCIA for r in razoes.values())
            print(f">>> Prévia rápida: ajustando o brilho: ganhos fundo {ganhos['fundo']:.2f}, troféu "
                  f"{ganhos['trofeu']:.2f}; razão prévia/foto ({_referencia['camera'].name}) fundo "
                  f"{razoes['fundo']:.2f}, troféu {razoes['trofeu']:.2f}"
                  f"{' (melhor passo, fora de 5%)' if longe else ''}", flush=True)
        except Exception as e:
            print(f">>> Prévia rápida: ajustando o brilho: não foi possível medir ({type(e).__name__}: {e}); "
                  "usando os multiplicadores de partida", flush=True)
        finally:
            aplicar(ganhos)
            _ativo["ganhos"] = ganhos
    except Exception as e:
        _aviso(f"brilho da prévia não ajustado ({e})")


def conferir_previa(scene, capa):
    """Depois do vídeo: compara o brilho da capa pronta (quadro atual, Camera_Animacao) com o da foto e
    escreve no log. Só confere: o vídeo já está gravado."""
    if _ativo is None or scene.render.engine == 'CYCLES':
        return
    inicio = ">>> Prévia rápida: conferência final:"
    try:
        alvo = (_referencia or {}).get("alvo")
        if not capa or not alvo:
            raise ValueError("sem capa" if not capa else "sem foto de referência medida")
        antes, depois = _referencia["cores"], _ler_cores(scene)
        distancias = [math.dist(c.matrix_world.translation, _ativo["centro"])
                      for c in (_referencia["camera"], scene.camera)]
        with _medindo(scene, scene.camera, scene.frame_current, parado=False) as renderizar:
            mascaras = _mascaras(renderizar(so_trofeu=True))
        # a câmera do vídeo fica mais longe: só o meio da capa mostra o mesmo que a foto
        medido = _luminancias(_ler_imagem(capa), mascaras, min(1.0, distancias[0] / distancias[1]))
        razoes = {g: medido[g] / alvo[g] for g in alvo}
        ganhos = _ativo.get("ganhos") or {}
        mudou = {c: v for c, v in depois.items() if c in antes and not _mesmo_valor(v, antes[c])}
        print(f"{inicio} razão capa/foto fundo {razoes['fundo']:.2f}, troféu {razoes['trofeu']:.2f}; "
              f"{scene.render.engine}, Blender {bpy.app.version_string}; ganhos fundo {ganhos.get('fundo', 1):.2f}, "
              f"troféu {ganhos.get('trofeu', 1):.2f}; cor nas fotos: {_texto_cores(antes)}; cor no vídeo: "
              f"{_texto_cores(mudou) if mudou else 'igual'}", flush=True)
        if any(not abs(r - 1) <= CONFERENCIA_TOLERANCIA for r in razoes.values()):
            print("⚠️ Prévia rápida: o brilho do vídeo ficou a mais de 10% do das fotos "
                  f"(fundo {razoes['fundo']:.2f}, troféu {razoes['trofeu']:.2f})", flush=True)
    except Exception as e:
        print(f"{inicio} não foi possível medir ({type(e).__name__}: {e})", flush=True)


def _aproximar_eevee(scene):
    """Prévia: o EEVEE não usa visible_glossy. Sem raytracing de tela o reflexo vem só do mundo (e não
    da parede), e specular_factor 0 tira do reflexo as luzes que o Cycles também não reflete."""
    _definir(getattr(scene, "eevee", None), "use_raytracing", False)
    _definir(scene.world,"probe_resolution", '2048')
    for obj in _ativo["criados"]:
        if obj.type == 'LIGHT' and not getattr(obj, "visible_glossy", True):
            _definir(obj.data, "specular_factor", 0.0)
