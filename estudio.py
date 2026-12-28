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
import os
import shutil
import tempfile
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
# Multiplicadores de partida por luz; calibrar_previa() ainda os ajusta contra 1 quadro do Cycles.
MULT_PREVIA = {"Estudio_Chao": 1.0, "Estudio_Halo": 1.8, "Estudio_Principal": 2.7, "Estudio_Frente": 2.7,
               "Estudio_Contra_E": 9.3, "Estudio_Contra_D": 9.3}
LUZES_DO_FUNDO = ("Estudio_Chao", "Estudio_Halo")
MEDIDA_RESOLUCAO = (136, 170)
MEDIDA_SAMPLES_CYCLES = 48
MEDIDA_PASSOS = 5
MEDIDA_TOLERANCIA = .05
GANHO_MINIMO, GANHO_MAXIMO = .15, 8.0

# O estúdio montado nesta execução (None = 'cena' ou falha: nada gira e nada muda)
_ativo = None


def _aviso(texto):
    print(f"⚠️ Estúdio automático: {texto}", flush=True)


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
    global _ativo
    _ativo = None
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
    for quadro, angulo in enumerate(angulos, start=1):
        _aplicar_giro(angulo)
        _ativo["giro"].keyframe_insert(data_path="rotation_euler", index=2, frame=quadro)
        _ativo["angulo"].keyframe_insert(data_path="default_value", frame=quadro)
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


def _ler_exr(caminho):
    """Pixels lineares (altura, largura, RGBA) do EXR."""
    import numpy
    imagem = bpy.data.images.load(caminho)
    try:
        largura, altura = imagem.size
        return numpy.array(imagem.pixels[:]).reshape(altura, largura, 4)
    finally:
        bpy.data.images.remove(imagem)


def _mascaras(recorte):
    """Do quadro sem o fundo e com filme transparente: onde é troféu e onde é fundo."""
    alfa = recorte[..., 3]
    mascaras = {"fundo": alfa < .02, "trofeu": alfa > .98}
    if not all(m.sum() >= 20 for m in mascaras.values()):
        raise ValueError("o troféu ou o fundo não aparece no quadro medido")
    return mascaras


def _luminancias(rgba, mascaras):
    """Luminância linear média de cada região."""
    lum = rgba[..., :3] @ (.2126, .7152, .0722)
    return {nome: float(lum[m].clip(0, 1).mean()) for nome, m in mascaras.items()}


def _medir_ganhos(scene, luzes, fundo, aplicar, pasta):
    """1 quadro do meio do vídeo no Cycles (alvo) e até MEDIDA_PASSOS no EEVEE. A cena volta como estava."""
    render, imagem, cycles = scene.render, scene.render.image_settings, scene.cycles
    motor = render.engine
    caminho = os.path.join(pasta, "medida.exr")
    itens = [(render, "engine"), (render, "resolution_x"), (render, "resolution_y"),
             (render, "resolution_percentage"), (render, "film_transparent"), (render, "use_persistent_data"),
             (render, "filepath"), (cycles, "samples"), (cycles, "use_denoising"), (fundo, "hide_render"),
             (imagem, "media_type"), (imagem, "file_format"), (imagem, "color_mode"), (imagem, "color_depth")]
    itens += [(o.data, "specular_factor") for o in luzes]
    especular = [(o.data, o.data.specular_factor) for o in luzes if hasattr(o.data, "specular_factor")]

    def renderizar():
        if os.path.exists(caminho):
            os.remove(caminho)    # render que não grave nada não pode reaproveitar a medida anterior
        bpy.ops.render.render(write_still=True)
        return _ler_exr(caminho)

    quadro_antes = scene.frame_current
    try:
        with _preservando(itens):
            scene.frame_set((scene.frame_start + scene.frame_end) // 2)
            render.resolution_x, render.resolution_y = MEDIDA_RESOLUCAO
            render.resolution_percentage = 100
            render.use_persistent_data = False    # as potências mudam entre um render e outro
            if hasattr(imagem, "media_type"):     # Blender 5: antes do formato (o vídeo deixa em VIDEO)
                imagem.media_type = 'IMAGE'
            imagem.file_format = 'OPEN_EXR'
            imagem.color_mode = 'RGBA'
            imagem.color_depth = '32'
            render.filepath = caminho

            escondido, transparente = fundo.hide_render, render.film_transparent
            fundo.hide_render, render.film_transparent = True, True
            mascaras = _mascaras(renderizar())
            fundo.hide_render, render.film_transparent = escondido, transparente

            # o alvo é como o vídeo final sai: Cycles, com o reflexo de todas as luzes
            render.engine = 'CYCLES'
            cycles.samples = MEDIDA_SAMPLES_CYCLES
            cycles.use_denoising = False
            for dados, _ in especular:
                dados.specular_factor = 1.0
            alvo = _luminancias(renderizar(), mascaras)
            for dados, valor in especular:
                dados.specular_factor = valor
            render.engine = motor

            def medir(ganhos):
                aplicar(ganhos)
                return _luminancias(renderizar(), mascaras)

            return ajustar_ganhos(medir, alvo)
    finally:
        scene.frame_set(quadro_antes)


def calibrar_previa(scene):
    """Prévia rápida: acerta a potência das luzes do EEVEE pelo brilho do Cycles. Chamar depois de
    escolher o motor e antes do vídeo. Sem estúdio montado, ou com a prévia no Cycles, não faz nada.
    Uma falha não derruba o vídeo: ficam os multiplicadores de partida."""
    if _ativo is None or scene.render.engine == 'CYCLES':
        return
    try:
        luzes = [o for o in _ativo["criados"] if o.type == 'LIGHT']
        potencias = [(o, o.data.energy) for o in luzes]

        def aplicar(ganhos):
            for o, potencia in potencias:
                grupo = "fundo" if o.name in LUZES_DO_FUNDO else "trofeu"
                o.data.energy = potencia * MULT_PREVIA.get(o.name, 1.0) * ganhos[grupo]

        ganhos = {"fundo": 1.0, "trofeu": 1.0}
        pasta = None
        try:
            fundo = next(o for o in _ativo["criados"] if o.name == NOME_FUNDO)
            pasta = tempfile.mkdtemp(prefix="ptm_previa_")
            ganhos, razoes = _medir_ganhos(scene, luzes, fundo, aplicar, pasta)
            longe = any(abs(r - 1) > MEDIDA_TOLERANCIA for r in razoes.values())
            print(f">>> Prévia rápida: ajustando o brilho: ganhos fundo {ganhos['fundo']:.2f}, troféu "
                  f"{ganhos['trofeu']:.2f}; razão EEVEE/Cycles fundo {razoes['fundo']:.2f}, troféu "
                  f"{razoes['trofeu']:.2f}{' (melhor passo, fora de 5%)' if longe else ''}", flush=True)
        except Exception as e:
            print(f">>> Prévia rápida: ajustando o brilho: não foi possível medir ({type(e).__name__}: {e}); "
                  "usando os multiplicadores de partida", flush=True)
        finally:
            if pasta:
                shutil.rmtree(pasta, ignore_errors=True)
            aplicar(ganhos)
    except Exception as e:
        _aviso(f"brilho da prévia não ajustado ({e})")


def _aproximar_eevee(scene):
    """Prévia: o EEVEE não usa visible_glossy. Sem raytracing de tela o reflexo vem só do mundo (e não
    da parede), e specular_factor 0 tira do reflexo as luzes que o Cycles também não reflete."""
    _definir(getattr(scene, "eevee", None), "use_raytracing", False)
    _definir(scene.world,"probe_resolution", '2048')
    for obj in _ativo["criados"]:
        if obj.type == 'LIGHT' and not getattr(obj, "visible_glossy", True):
            _definir(obj.data, "specular_factor", 0.0)
