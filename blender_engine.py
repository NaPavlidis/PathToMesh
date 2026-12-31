import bpy
import xml.etree.ElementTree as ET
import re
import os
import mathutils  # type: ignore[reportMissingImports]
import math 
import sys
import shutil
import tempfile
import time

# O Blender roda este arquivo com --python: a pasta do projeto não entra sozinha no sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import estudio  # noqa: E402
import malha_logica  # noqa: E402

# ==============================================================================
# 1. CONFIGURAÇÕES E REGRAS GERAIS
# ==============================================================================

REGRAS_MATERIAIS = {    
    # ACRÍLICOS
    '#ed3237': { 'tipo': 'ACRILICO', 'nome_material': 'acrilico_padrão', 'extrusao': 0.001, 'roughness': 0.003, 'transmission': 0.8, 'ior': 1.8 },
    '#fff212': { 'tipo': 'ACRILICO', 'nome_material': 'Acrilico_transparente', 'extrusao': 0.001, 'roughness': 0.02, 'transmission': 1.0, 'ior': 1.49, 'cristal': True },
    '#d2ae6d': { 'tipo': 'ACRILICO', 'nome_material': 'Acrilico_Dourado', 'extrusao': 0.001, 'roughness': 0.003, 'transmission': 0.8, 'ior': 1.8 },
        
    # MDFs
    '#fefefe': { 'tipo': 'MDF', 'nome_material': 'MDF_3mm', 'extrusao': 0.003, 'roughness': 0.55, 'transmission': 0.03, 'ior': 1.2},
    '#e6e7e8': { 'tipo': 'MDF', 'nome_material': 'MDF_6mm', 'extrusao': 0.006, 'roughness': 0.55, 'transmission': 0.03, 'ior': 1.2},
    '#d2d3d5': { 'tipo': 'MDF', 'nome_material': 'MDF_9mm', 'extrusao': 0.009, 'roughness': 0.55, 'transmission': 0.03, 'ior': 1.2},
    '#373435': { 'tipo': 'PLOTTER', 'nome_material': 'PLOTTER', 'extrusao': 0.0001, 'roughness': 0.05, 'transmission': 0.03, 'ior': 1.2},

    # MDF COSTAS (permanece plano/deitado)
    '#00afef': { 'tipo': 'MDF_COSTAS', 'nome_material': 'MDF_Costas_3mm', 'extrusao': 0.003, 'roughness': 0.55, 'transmission': 0.2, 'ior': 1.4 },

    # RESINA (Área guia sem extrusão)
    '#00a859': { 'tipo': 'RESINA_AREA', 'nome_material': 'Area_Resina', 'extrusao': 0.0, 'roughness': 0.2 , 'transmission': 0.5, 'ior': 1.10 },

    # BASES
    "#f58634": { 'tipo': 'BASE', 'nome_material': 'Base_3MM', 'extrusao': 0.003, 'roughness': 0.55, 'transmission': 0.02, 'ior': 1.2},
    "#3e4095": { 'tipo': 'BASE', 'nome_material': 'Base_6MM', 'extrusao': 0.012, 'roughness': 0.55, 'transmission': 0.02, 'ior': 1.2},
    "#f7adaf": { 'tipo': 'BASE', 'nome_material': 'Base_9MM', 'extrusao': 0.020, 'roughness': 0.55, 'transmission': 0.02, 'ior': 1.2},
    "#84716b": { 'tipo': 'BASE', 'nome_material': 'Base_12MM', 'extrusao': 0.030, 'roughness': 0.55, 'transmission': 0.02, 'ior': 1.2},    

    # ... outros materiais ...
    '#9d98ca': { 'tipo': 'ACRILICO_GRAVADO', 'nome_material': 'Acrilico_Gravado', 'extrusao': 0.0001, 'roughness': 0.65, 'transmission': 0.15,'ior': 1.49 },

    
    # ADESIVOS
    '#ec268f': { 'tipo': 'ADESIVO', 'nome_material': 'Adesivo_Padrao', 'extrusao': 0.0005, 'roughness': 0.035, 'transmission': 0.02, 'ior': 1.08 }
    
}

NOME_CAMERA_ANIMACAO = "Camera_Animacao"
FATOR_ESCURECIMENTO_ADESIVO = 0.25

# Cor padrão para MDF quando não houver preenchimento especificado no SVG (MDF Cru / Madeira)
COR_PADRAO_MDF_HEX = '#5c4033'

# ==============================================================================
# 2. FUNÇÕES AUXILIARES
# ==============================================================================

# Marcadores de progresso lidos pelo app (nucleo.ProgressoRender). Uma linha por evento, sempre
# no começo da linha e com flush, para chegar na hora:
#   PTM_ETAPA <id> <i>/<n> <descrição>      começo de uma etapa (estudio, svg, materiais, montagem,
#                                           cameras, render, final)
#   PTM_PLANO <samples> <n> <câmeras,...>   o que vai ser renderizado
#   PTM_CAMERA <i>/<n> <nome>               começo do render de uma câmera
#   PTM_CAMERA_FIM <i>/<n> <nome>           imagem da câmera renderizada e gravada
#   PTM_FIM                                 o script terminou (o Blender vai fechar)
#   PTM_PASSADAS principal[,freestyle]      passadas de cada câmera (o Freestyle renderiza de novo)
#   PTM_RENDER_INICIO / _POS / _FIM         handlers render_init / render_post / render_complete (log)
#   PTM_PASSADA freestyle                   o Cycles passou para a passada do Freestyle
#   PTM_SAMPLES <s> <m> <passada> [<seg>]   samples atuais e totais (handler render_stats) e o
#                                           "Remaining" do Cycles em segundos, se veio
#   PTM_STATS <texto do Cycles>             o texto do render_stats como chegou (diagnóstico)
# Os logs reais (Blender 5.3) mostram que o render_stats só chega com as samples 0, 1 e a última
# de cada passada; o app estima o meio pelo tempo (nucleo.ProgressoRender).
ETAPAS_MOTOR = ["estudio", "svg", "materiais", "montagem", "cameras", "render", "final"]


def marcar_etapa(id_etapa, descricao):
    i = ETAPAS_MOTOR.index(id_etapa) + 1
    print(f"PTM_ETAPA {id_etapa} {i}/{len(ETAPAS_MOTOR)} {descricao}", flush=True)

def _nodes_sempre_ligado():
    """No Blender 5.0+ Material.use_nodes e World.use_nodes são obsoletos (os nós estão sempre ligados e
    acessar a propriedade gera DeprecationWarning). Nas versões anteriores ela ainda é necessária."""
    versao = getattr(bpy.app, "version", None)
    return bool(versao) and tuple(versao) >= (5, 0, 0)

def ativar_nodes(dado):
    """Liga os nós de um Material/World só onde a propriedade ainda existe e é necessária."""
    if not _nodes_sempre_ligado() and hasattr(dado, "use_nodes"):
        dado.use_nodes = True

def tem_nodes(dado):
    """True se o Material/World usa nós (sem tocar em use_nodes no Blender 5.0+)."""
    if _nodes_sempre_ligado():
        return getattr(dado, "node_tree", None) is not None
    return bool(getattr(dado, "use_nodes", False))

def hex_para_rgba(hex_color, alpha=1.0):
    if not hex_color or not hex_color.startswith('#'): 
        return (0.36, 0.25, 0.20, alpha) # Fallback seguro tom MDF cru
    hex_color = hex_color.lstrip('#').lower()
    if len(hex_color) == 3:
        hex_color = f"{hex_color[0]*2}{hex_color[1]*2}{hex_color[2]*2}"
    
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    
    fator_cmyk = 0.65
    r, g, b = r * fator_cmyk, g * fator_cmyk, b * fator_cmyk
    
    def srgb_para_linear(c): 
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        
    return (srgb_para_linear(r), srgb_para_linear(g), srgb_para_linear(b), alpha)

def obter_caixa_de_colisao(obj):
    bpy.context.view_layer.update()
    cantos = [obj.matrix_world @ mathutils.Vector(v) for v in obj.bound_box]
    xs = [v.x for v in cantos]
    ys = [v.y for v in cantos]
    return min(xs), max(xs), min(ys), max(ys)

def criar_uv_perfeito(obj):
    if not obj.data.uv_layers: obj.data.uv_layers.new(name="UVMap")
    uv_layer = obj.data.uv_layers.active.data
    xs = [v.co.x for v in obj.data.vertices]
    ys = [v.co.y for v in obj.data.vertices]
    if not xs or not ys: return
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    largura = max_x - min_x if max_x > min_x else 0.001
    altura = max_y - min_y if max_y > min_y else 0.001
    for loop in obj.data.loops:
        v = obj.data.vertices[loop.vertex_index]
        u = (v.co.x - min_x) / largura
        v_uv = (v.co.y - min_y) / altura
        uv_layer[loop.index].uv = (u, v_uv)

def aplicar_textura_mdf_procedural(mat, cor_preenchimento_rgba):
    """
    Aplica a textura procedural de MDF cru com fibras visíveis e relevo tátil,
    sem clarear excessivamente e sem alterar a matiz da cor base.
    """
    ativar_nodes(mat)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    # 1. Output e BSDF Principal
    output_node = nodes.new('ShaderNodeOutputMaterial')
    output_node.location = (500, 0)

    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (200, 0)
    links.new(bsdf.outputs['BSDF'], output_node.inputs['Surface'])

    # O MDF cru possui superfície fosca e rugosa
    #bsdf.inputs['Roughness'].default_value = 0.75

    # 2. Coordenadas de Textura 3D (Object Space)
    tex_coord = nodes.new('ShaderNodeTexCoord')
    tex_coord.location = (-1200, 0)

    mapping = nodes.new('ShaderNodeMapping')
    mapping.location = (-1000, 0)
    # ESCALA CORRIGIDA: 150.0 faz os veios da madeira ficarem do tamanho real do troféu
    mapping.inputs['Scale'].default_value = (150.0, 150.0, 150.0)
    links.new(tex_coord.outputs['Object'], mapping.inputs['Vector'])

    # 3. Ruído Procedural (Granulação de Fibra)
    noise_node = nodes.new('ShaderNodeTexNoise')
    noise_node.location = (-750, 100)
    noise_node.inputs['Scale'].default_value = 8.0
    noise_node.inputs['Detail'].default_value = 1.1
    noise_node.inputs['Roughness'].default_value = 1.0
    noise_node.inputs['Lacunarity'].default_value = 3.5
    noise_node.inputs['Distortion'].default_value = 0.4
    links.new(mapping.outputs['Vector'], noise_node.inputs['Vector'])

    # 4. ColorRamp em Escala de Cinza Escura (Controle estrito de luminosidade)
    color_ramp = nodes.new('ShaderNodeValToRGB')
    color_ramp.location = (-500, 100)
    
    # Define o escurecimento das fibras sem estourar no branco
    color_ramp.color_ramp.elements[0].position = 0.20
    color_ramp.color_ramp.elements[0].color = (0.60, 0.60, 0.60, 1.0) # Variação mais escura (20% cinza)
    
    color_ramp.color_ramp.elements[1].position = 0.80
    color_ramp.color_ramp.elements[1].color = (0.90, 0.90, 0.90, 1.0) # Variação máxima controlada (75% cinza)
    
    links.new(noise_node.outputs['Fac'], color_ramp.inputs['Fac'])

    # 5. Mix Multiply (Multiplica a variação de cinza pela cor original lida)
    mix_node = nodes.new('ShaderNodeMix')
    mix_node.data_type = 'RGBA'
    mix_node.blend_type = 'MULTIPLY'
    mix_node.location = (-200, 100)
    
    input_fac = mix_node.inputs.get('Factor', mix_node.inputs[0])
    input_a = mix_node.inputs.get('A', mix_node.inputs[6])
    input_b = mix_node.inputs.get('B', mix_node.inputs[7])
    saida_mix = mix_node.outputs.get('Result', mix_node.outputs[2])

    input_fac.default_value = 1.0
    links.new(color_ramp.outputs['Color'], input_a)
    input_b.default_value = cor_preenchimento_rgba
    links.new(saida_mix, bsdf.inputs['Base Color'])

    # 6. Relevo Tátil (Bump de Fibras)
    bump_node = nodes.new('ShaderNodeBump')
    bump_node.location = (-200, -200)
    bump_node.inputs['Strength'].default_value = 0.45 # Intensifica as micro-sombras táticas
    bump_node.inputs['Distance'].default_value = 0.0005
    links.new(noise_node.outputs['Fac'], bump_node.inputs['Height'])
    links.new(bump_node.outputs['Normal'], bsdf.inputs['Normal'])

def aplicar_material_acrilico_gravado(mat, cor_base_rgba=(0.95, 0.95, 0.95, 1.0)):
    """
    Cria um material difuso/esbranquiçado e fosco com relevo tátil 
    que simula a fresta e o desgaste do laser no acrílico.
    """
    ativar_nodes(mat)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    output_node = nodes.new('ShaderNodeOutputMaterial')
    output_node.location = (400, 0)

    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (100, 0)
    links.new(bsdf.outputs['BSDF'], output_node.inputs['Surface'])

    # Propriedades físicas da gravação fosca
    bsdf.inputs['Base Color'].default_value = cor_base_rgba # Tom claro/esbranquiçado
    bsdf.inputs['Roughness'].default_value = 0.70          # Fosco
    if 'Transmission Weight' in bsdf.inputs:
        bsdf.inputs['Transmission Weight'].default_value = 0.10 # Leve translucidez
    elif 'Transmission' in bsdf.inputs:
        bsdf.inputs['Transmission'].default_value = 0.10

    # Ruído de relevo (Simula o atrito do laser)
    tex_coord = nodes.new('ShaderNodeTexCoord')
    tex_coord.location = (-800, 0)

    mapping = nodes.new('ShaderNodeMapping')
    mapping.location = (-600, 0)
    mapping.inputs['Scale'].default_value = (300.0, 300.0, 300.0) # Ruído bem micro
    links.new(tex_coord.outputs['Object'], mapping.inputs['Vector'])

    noise_node = nodes.new('ShaderNodeTexNoise')
    noise_node.location = (-400, 0)
    noise_node.inputs['Scale'].default_value = 100.0
    noise_node.inputs['Detail'].default_value = 10.0
    links.new(mapping.outputs['Vector'], noise_node.inputs['Vector'])

    bump_node = nodes.new('ShaderNodeBump')
    bump_node.location = (-150, -150)
    bump_node.inputs['Strength'].default_value = 0.25 # Relevo raso
    bump_node.inputs['Distance'].default_value = 0.0005
    links.new(noise_node.outputs['Fac'], bump_node.inputs['Height'])
    links.new(bump_node.outputs['Normal'], bsdf.inputs['Normal'])   

# ==============================================================================
# 3. MÓDULOS DE PROCESSAMENTO
# ==============================================================================

def carregar_estudio_e_hdri(caminho_blend):
    if caminho_blend and os.path.exists(caminho_blend):
        print(f">>> Carregando estúdio base: {caminho_blend}", flush=True)
        bpy.ops.wm.open_mainfile(filepath=caminho_blend)
        
        if bpy.context.scene.world and tem_nodes(bpy.context.scene.world):
            world_node_tree = bpy.context.scene.world.node_tree
            nodes = world_node_tree.nodes
            
            tex_coord = next((n for n in nodes if n.type == 'TEX_COORD'), None)
            mapping = next((n for n in nodes if n.type == 'MAPPING'), None)
            
            if tex_coord and mapping:
                for link in list(world_node_tree.links):
                    if link.to_node == mapping and link.to_socket.name == 'Vector':
                        world_node_tree.links.remove(link)
                world_node_tree.links.new(tex_coord.outputs['Generated'], mapping.inputs['Vector'])

            for node in nodes:
                if node.type in ['TEX_ENVIRONMENT', 'MAPPING', 'TEX_COORD', 'EMISSION', 'MIX_SHADER', 'LIGHT_PATH', 'RGB']:
                    for inp in node.inputs:
                        if hasattr(inp, 'default_value'):
                            try: inp.default_value = inp.default_value
                            except Exception: pass
            
            world_node_tree.update_tag()
            bpy.context.evaluated_depsgraph_get().update()

def analisar_e_preparar_svg(caminho_svg, info=None):
    """`info` (dict), se dado, recebe 'imagens_da_pasta' quando vale a reserva pela pasta."""
    print(f">>> Analisando e importando o arquivo SVG...", flush=True)
    ET.register_namespace('', "http://www.w3.org/2000/svg")
    try:
        tree = ET.parse(caminho_svg)
        root = tree.getroot()
    except Exception as e:
        print(f"Erro ao ler SVG: {e}")
        return None, {}, []
    
    imagens_no_svg = []
    elementos_para_remover = []
    dados_extraidos = {}
    contador = 1
    pais = {filho: pai for pai in root.iter() for filho in pai}   # p/ somar os transforms dos grupos

    for pai in root.iter():
        for filho in list(pai):
            tag_filho = filho.tag.split('}')[-1]
            if tag_filho == 'image':
                # "href" (SVG 2) vale mais que "xlink:href"; arquivo e embutida entram na mesma lista
                href = filho.get('href') or next((v for a, v in filho.attrib.items() if a.endswith('href')), '')
                if href:
                    imagens_no_svg.append(href.strip())
                elementos_para_remover.append((pai, filho))
                continue
            elif tag_filho in ['clipPath', 'mask']:
                elementos_para_remover.append((pai, filho))
                continue
                
            if tag_filho in ['path', 'rect', 'circle', 'ellipse', 'polygon', 'polyline', 'line']:
                style = filho.get('style', '')
                stroke = filho.get('stroke', None)
                fill = filho.get('fill', None)
                
                if style:
                    stroke_match = re.search(r'stroke:\s*([^;]+)', style)
                    if stroke_match and stroke_match.group(1) != 'none': stroke = stroke_match.group(1).strip()
                    fill_match = re.search(r'fill:\s*([^;]+)', style)
                    if fill_match and fill_match.group(1) != 'none': fill = fill_match.group(1).strip()
                
                cor_contorno = ''
                if stroke and stroke != 'none':
                    cor_limpa = stroke.replace('"', '').replace("'", "").replace('\n', '').replace(' ', '').lower()
                    if len(cor_limpa) == 4 and cor_limpa.startswith('#'):
                        cor_limpa = f"#{cor_limpa[1]*2}{cor_limpa[2]*2}{cor_limpa[3]*2}"
                    cor_contorno = malha_logica.canonizar_cor_contorno(cor_limpa)

                if cor_contorno and cor_contorno not in REGRAS_MATERIAIS:
                    elementos_para_remover.append((pai, filho))
                elif not cor_contorno:
                    elementos_para_remover.append((pai, filho))
                else:
                    id_obj = f"trofeu_shape_{contador}"
                    filho.set('id', id_obj)
                    contador += 1
                    
                    cor_fill_real = fill.strip() if fill and fill.strip() not in ['none', ''] else 'Nenhum'
                    opacidade, invalidos = malha_logica.ler_opacidade(filho, pais)
                    for texto in invalidos:
                        print(f">>> Aviso: {id_obj}: opacidade inválida ignorada ({texto})", flush=True)
                    if opacidade <= 0 and REGRAS_MATERIAIS[cor_contorno]['tipo'] in malha_logica.TIPOS_COM_OPACIDADE:
                        print(f">>> Aviso: {id_obj}: opacidade 0 no SVG; a peça continua no troféu, como "
                              "acrílico totalmente transparente", flush=True)
                    dados_extraidos[id_obj] = {
                        'contorno': cor_contorno,
                        'preenchimento': cor_fill_real,
                        'opacidade': opacidade
                    }
                    if REGRAS_MATERIAIS[cor_contorno]['tipo'] == 'RESINA_AREA':
                        transforms, no = [], filho
                        while no is not None:
                            transforms.insert(0, no.get('transform', ''))
                            no = pais.get(no)
                        dados_extraidos[id_obj]['rotacao_svg'] = malha_logica.rotacao_svg(transforms)

                    filho.set('fill', '#ffffff') 
                    if 'stroke' in filho.attrib: del filho.attrib['stroke']
                    if 'stroke-width' in filho.attrib: del filho.attrib['stroke-width']
                    if style: 
                        style_limpo = re.sub(r'stroke-[^;]+;?|stroke:[^;]+;?', '', style)
                        style_limpo = re.sub(r'fill:[^;]+;?', '', style_limpo)
                        filho.set('style', style_limpo)

    for pai, filho in elementos_para_remover:
        try: pai.remove(filho)
        except: pass

    pasta_svg = os.path.dirname(caminho_svg)
    nome_arquivo_svg = os.path.splitext(os.path.basename(caminho_svg))[0]
    pasta_imagens = os.path.join(pasta_svg, f"{nome_arquivo_svg}__Images")
    if not os.path.exists(pasta_imagens):
        pasta_imagens = os.path.join(pasta_svg, f"{nome_arquivo_svg}_Images")
        
    imagens_disponiveis = []
    pasta_embutidas = None
    # Uma imagem que falta continua na lista (avisada ao aplicar): tirá-la deslocaria as seguintes.
    # Sem a pasta e sem embutida não há o que carregar: lista vazia (adesivo na cor do preenchimento).
    tem_origem = os.path.isdir(pasta_imagens) or any(h.lower().startswith('data:') for h in imagens_no_svg)
    for posicao, href in enumerate(imagens_no_svg if tem_origem else [], 1):
        if href.lower().startswith('data:'):
            if pasta_embutidas is None:   # temporária e própria: nada é gravado na pasta do usuário
                pasta_embutidas = tempfile.mkdtemp(prefix=malha_logica.PREFIXO_PASTA_EMBUTIDAS)
            caminho_img, erro = malha_logica.extrair_imagem_embutida(href, pasta_embutidas)
            if erro:
                print(f">>> Aviso: imagem embutida {posicao} do SVG ignorada: {erro}", flush=True)
        else:
            caminho_img = malha_logica.caminho_imagem_svg(pasta_imagens, href)
        if caminho_img not in imagens_disponiveis:
            imagens_disponiveis.append(caminho_img)

    # A pasta em ordem de nome só vale quando o SVG não cita imagem nenhuma.
    if not imagens_no_svg and os.path.isdir(pasta_imagens):
        for arquivo in sorted(os.listdir(pasta_imagens), key=malha_logica.ordem_natural):
            if arquivo.lower().endswith(('.png', '.jpg', '.jpeg')):
                imagens_disponiveis.append(os.path.join(pasta_imagens, arquivo))
        if imagens_disponiveis:
            print(f">>> Aviso: o SVG não cita imagem; usando as de {os.path.basename(pasta_imagens)} "
                  "em ordem de nome. Confira os adesivos.", flush=True)
            if info is not None:
                info['imagens_da_pasta'] = True

    caminho_temp = os.path.join(pasta_svg, "temp_import.svg")
    tree.write(caminho_temp)
    
    return caminho_temp, dados_extraidos, imagens_disponiveis

def avisar_quantidade_adesivos(elementos_mapeados, imagens):
    """Na reserva pela pasta, avisa se há mais ou menos imagens do que peças de adesivo."""
    pecas = sum(e['tipo_material'] == 'ADESIVO' for e in elementos_mapeados)
    if pecas != len(imagens):
        print(f">>> Aviso: a pasta tem {len(imagens)} imagem(ns) para {pecas} peça(s) de adesivo.", flush=True)

def apagar_imagens_extraidas(imagens):
    """Remove a pasta temporária das imagens embutidas (as já carregadas ficam guardadas na cena)."""
    for pasta in {os.path.dirname(c) for c in imagens if malha_logica.eh_imagem_extraida(c)}:
        shutil.rmtree(pasta, ignore_errors=True)

def desselecionar_tudo():
    # bpy.ops.object.select_all falha ("context is incorrect") em --background no Blender 5.x,
    # sem janela/área 3D. Via API direta a seleção é a mesma e não depende do contexto.
    for ob in bpy.context.view_layer.objects:
        ob.select_set(False)

def importar_e_converter_svg(caminho_temp, opcoes_malha=None):
    opcoes_malha = malha_logica.normalizar(opcoes_malha)
    objetos_antes = set(bpy.context.scene.objects)
    desselecionar_tudo()
    bpy.ops.import_curve.svg(filepath=caminho_temp)
    objetos_importados = list(set(bpy.context.scene.objects) - objetos_antes)
    
    colecao_ativa = bpy.context.scene.collection
    for obj in objetos_importados:
        obj.hide_set(False)
        obj.hide_viewport = False
        for col in obj.users_collection:
            try: col.objects.unlink(obj)
            except: pass
        if obj.name not in colecao_ativa.objects:
            colecao_ativa.objects.link(obj)

    malhas_convertidas = []
    for obj in objetos_importados:
        if obj.type in ['Curve', 'CURVE']:
            # Poucos pontos no SVG = trechos Bézier longos; com a resolução do importador a curva vira
            # um polígono facetado. Só aumenta, nunca reduz.
            if opcoes_malha["tratar"]:
                try:
                    obj.data.resolution_u = max(obj.data.resolution_u, opcoes_malha["resolucao_curva"])
                    for spline in obj.data.splines:
                        spline.resolution_u = max(spline.resolution_u, opcoes_malha["resolucao_curva"])
                except Exception as e:
                    print(f">>> Aviso: resolução da curva não ajustada ({e})", flush=True)
            mesh_data = bpy.data.meshes.new_from_object(obj)
            novo_mesh_obj = bpy.data.objects.new(obj.name.replace(".00", "_mesh"), mesh_data)
            novo_mesh_obj.matrix_world = obj.matrix_world.copy()
            
            colecao_ativa.objects.link(novo_mesh_obj)
            bpy.data.objects.remove(obj, do_unlink=True)
            malhas_convertidas.append(novo_mesh_obj)
        elif obj.type == 'MESH':
            malhas_convertidas.append(obj)

    bpy.context.view_layer.update()
    if os.path.exists(caminho_temp): os.remove(caminho_temp)
    return malhas_convertidas

# ------------------------------------------------------------------------------
# Tratamento da malha (depois da conversão e da extrusão): limpeza -> dissolve limitado ->
# bevel -> tampas sem triângulos finos -> normais. As decisões (limites, quais arestas) ficam em
# malha_logica.py; aqui só o que depende de bpy/bmesh.
# ------------------------------------------------------------------------------
def _aplicar_modificador(obj, mod):
    """Aplica o modificador no objeto, igual com janela e em --background. O bpy.ops.object.modifier_apply
    depende do contexto (objeto ativo/selecionado): por isso roda dentro de temp_override e o resultado é
    conferido. Se o operador falhar ou o modificador continuar na pilha, loga o erro e usa a malha
    avaliada (depsgraph), sem engolir o problema."""
    nome_obj, nome_mod = obj.name, mod.name
    desselecionar_tudo()
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    erro = None
    try:
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj],
                                       selected_editable_objects=[obj]):
            bpy.ops.object.modifier_apply(modifier=nome_mod)
    except Exception as e:
        erro = e
    if nome_mod not in [m.name for m in obj.modifiers]:
        return True
    print(f">>> Aviso: modifier_apply não aplicou '{nome_mod}' em {nome_obj} ({erro or 'continuou na pilha'}); "
          f"usando a malha avaliada", flush=True)
    try:
        depsgraph_eval = bpy.context.evaluated_depsgraph_get()
        mesh_eval = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph_eval))
        for m in list(obj.modifiers):
            obj.modifiers.remove(m)
        obj.data = mesh_eval
        bpy.context.view_layer.update()
        return True
    except Exception as e:
        print(f">>> ERRO: não foi possível aplicar '{nome_mod}' em {nome_obj}: {e}", flush=True)
        return False


def _limpar_bm(bm, dist_m, orientar):
    import bmesh
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=dist_m)
    bmesh.ops.dissolve_degenerate(bm, dist=dist_m, edges=bm.edges[:])
    ruins = [f for f in bm.faces if f.calc_area() < 1e-12]
    if ruins:
        bmesh.ops.delete(bm, geom=ruins, context='FACES')
    soltas = [e for e in bm.edges if not e.link_faces]
    if soltas:
        bmesh.ops.delete(bm, geom=soltas, context='EDGES')
    sobras = [v for v in bm.verts if not v.link_edges]
    if sobras:
        bmesh.ops.delete(bm, geom=sobras, context='VERTS')
    if orientar and bm.faces:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        # malha fechada com volume negativo = normais para dentro
        if all(e.is_manifold for e in bm.edges) and bm.calc_volume(signed=True) < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces[:])


def _marcar_arestas_bevel(bm, bordas, espessura_m):
    """Peso de bevel 1.0 só nas arestas tampa plana x parede no topo/base. Retorna quantas."""
    camada = bm.edges.layers.float.get("bevel_weight_edge") or bm.edges.layers.float.new("bevel_weight_edge")
    for e in bm.edges:
        e[camada] = 0.0
    if not bm.verts:
        return 0
    bm.normal_update()
    zs = [v.co.z for v in bm.verts]
    z_min, z_max = min(zs), max(zs)
    tol = max(espessura_m * 0.05, 1e-9)
    candidatas = [e for e in bm.edges if len(e.link_faces) == 2]
    dados = [(e.link_faces[0].normal.z, e.link_faces[1].normal.z, e.verts[0].co.z, e.verts[1].co.z)
             for e in candidatas]
    marcadas = 0
    for e, vale in zip(candidatas, malha_logica.selecionar_arestas_bevel(dados, bordas, z_min, z_max, tol)):
        if vale:
            e[camada] = 1.0
            marcadas += 1
    return marcadas


def _suavizar_so_curvas(bm, graus):
    """Faces suaves e arestas acima do ângulo viram 'sharp': as faces planas continuam retas."""
    limite = math.radians(graus)
    for f in bm.faces:
        f.smooth = True
    for e in bm.edges:
        if len(e.link_faces) != 2:
            e.smooth = False
        else:
            e.smooth = e.calc_face_angle(0.0) <= limite


def tratar_malha_objeto(obj, regra, tipo_material, opcoes_malha):
    """Limpeza, dissolve limitado, bevel das bordas e normais. Nunca derruba a montagem: se uma etapa
    falhar, avisa no log e segue com a malha que tem."""
    op = malha_logica.normalizar(opcoes_malha)
    # "Tratar a malha" e "Arredondar bordas da base" são independentes: com só o bevel ligado, a malha
    # não passa por limpeza, dissolve nem normais (fica igual à de hoje, só com as bordas arredondadas).
    tratar = op["tratar"]
    if not (tratar or op["arredondar"]) or obj.type != 'MESH' or len(obj.data.polygons) == 0:
        return
    import bmesh
    espessura = float(regra.get('extrusao', 0.0))
    nome = obj.name
    v0, f0 = len(obj.data.vertices), len(obj.data.polygons)
    v1, f1 = v0, f0
    marcadas, largura, largura_mm = 0, 0.0, 0.0
    try:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        if tratar:
            _limpar_bm(bm, malha_logica.limitar_merge_m(op["merge_mm"], espessura), espessura > 0)
        v1, f1 = len(bm.verts), len(bm.faces)
        if tratar and op["dissolve"] and op["dissolve_graus"] > 0:
            bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(op["dissolve_graus"]),
                                     use_dissolve_boundaries=False, verts=bm.verts[:], edges=bm.edges[:],
                                     delimit={'MATERIAL'})
        v2, f2 = len(bm.verts), len(bm.faces)
        largura = 0.0
        recebe = malha_logica.peca_recebe_bevel(tipo_material, op["bevel_pecas"])
        espessura_real = espessura
        if bm.verts:
            zs = [v.co.z for v in bm.verts]
            espessura_real = malha_logica.espessura_efetiva(min(zs), max(zs), espessura)
        if op["arredondar"] and espessura > 0 and recebe:
            largura = malha_logica.largura_bevel_m(op["bevel_mm"], espessura_real, op["bevel_bordas"])
            if largura > 0:
                marcadas = _marcar_arestas_bevel(bm, op["bevel_bordas"], espessura_real)
        print(f">>> Bevel {nome}: arredondar={'ligado' if op['arredondar'] else 'desligado'} | tipo {tipo_material} "
              f"(peça recebe: {recebe}) | bordas {op['bevel_bordas']} | largura pedida {op['bevel_mm']} mm | "
              f"espessura nominal {espessura*1000:.4f} mm, real {espessura_real*1000:.4f} mm, "
              f"escala do objeto {tuple(round(s, 6) for s in obj.scale)} | "
              f"largura efetiva {largura:.7f} (unid. Blender) = {largura*1000:.4f} mm | "
              f"arestas selecionadas {marcadas} | vértices antes {v1}", flush=True)
        bm.to_mesh(obj.data)
        bm.free()
    except Exception as e:
        print(f">>> Aviso: tratamento de malha (limpeza/dissolve) falhou em {nome}: {e}", flush=True)
        return
    v2, f2 = len(obj.data.vertices), len(obj.data.polygons)

    if largura > 0 and marcadas > 0:
        try:
            mod = obj.modifiers.new(name="bordas", type='BEVEL')
            mod.width = largura
            mod.segments = op["bevel_segmentos"]
            mod.limit_method = 'WEIGHT'
            mod.affect = 'EDGES'
            mod.profile = 0.5
            mod.use_clamp_overlap = True
            mod.loop_slide = True
            mod.harden_normals = True
            _aplicar_modificador(obj, mod)
            largura_mm = largura * 1000.0
        except Exception as e:
            print(f">>> Aviso: bevel falhou em {nome}: {e}", flush=True)
    elif op["arredondar"] and recebe:
        print(f">>> Bevel {nome}: nada a fazer (largura {largura:.7f}, arestas {marcadas}): "
              f"peça sem espessura, fina demais ou sem arestas de topo/base", flush=True)
    v3, f3 = len(obj.data.vertices), len(obj.data.polygons)
    if op["arredondar"] and recebe:
        print(f">>> Bevel {nome}: vértices depois {v3} (antes {v2}) | faces {f3} (antes {f2}) | "
              f"aplicado: {'sim' if largura_mm > 0 else 'NÃO'}", flush=True)

    if not tratar:
        print(f">>> Malha {nome}: só bevel | vértices/faces antes {v0}/{f0} | depois {v3}/{f3} "
              f"({marcadas} arestas, {largura_mm:.2f} mm)", flush=True)
        return
    try:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        # tampas: n-gons viram triângulos pelo método beauty (sem faces finas e longas)
        ngons = [f for f in bm.faces if len(f.verts) > 4]
        pequenos = [f for f in ngons if len(f.verts) <= malha_logica.LIMITE_NGON_BEAUTY]
        grandes = [f for f in ngons if len(f.verts) > malha_logica.LIMITE_NGON_BEAUTY]
        if pequenos:
            bmesh.ops.triangulate(bm, faces=pequenos, quad_method='BEAUTY', ngon_method='BEAUTY')
        if grandes:
            bmesh.ops.triangulate(bm, faces=grandes, quad_method='BEAUTY', ngon_method='EAR_CLIP')
        if espessura > 0 and bm.faces:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        if op["suavizar"]:
            _suavizar_so_curvas(bm, op["suavizar_graus"])
        bm.to_mesh(obj.data)
        bm.free()
        if op["suavizar"] and espessura > 0:
            mod = obj.modifiers.new(name="normais", type='WEIGHTED_NORMAL')
            mod.keep_sharp = True
            mod.weight = 50
            mod.mode = 'FACE_AREA'
            mod.thresh = 0.01
            _aplicar_modificador(obj, mod)
    except Exception as e:
        print(f">>> Aviso: triangulação/normais falharam em {nome}: {e}", flush=True)
    v4, f4 = len(obj.data.vertices), len(obj.data.polygons)
    print(f">>> Malha {nome}: vértices/faces antes {v0}/{f0} | limpeza {v1}/{f1} | dissolve {v2}/{f2} | "
          f"bevel {v3}/{f3} ({marcadas} arestas, {largura_mm:.2f} mm) | final {v4}/{f4}", flush=True)


def mapear_e_ordenar_elementos(objetos_importados, dados_extraidos):
    def obter_id_numerico(obj):
        match = re.search(r'trofeu_shape_(\d+)', obj.name)
        return int(match.group(1)) if match else 9999

    elementos_mapeados = []
    for idx, obj in enumerate(objetos_importados):
        num_id = obter_id_numerico(obj)
        nome_base = f"trofeu_shape_{num_id}" if num_id != 9999 else f"trofeu_shape_{idx+1}"
        
        dados = dados_extraidos.get(nome_base, {'contorno': '#fefefe', 'preenchimento': 'Nenhum'})
        cor_contorno = dados.get('contorno', '#fefefe').lower().strip()
        
        if cor_contorno not in REGRAS_MATERIAIS:
            cor_contorno = '#fefefe'
            
        regra = REGRAS_MATERIAIS[cor_contorno]
        tipo_material = regra['tipo']
        eh_base = tipo_material in ['BASE', 'BASE_FINA']
            
        elementos_mapeados.append({
            'obj': obj,
            'nome_base': nome_base,
            'dados': dados,
            'regra': regra,
            'tipo_material': tipo_material,
            'indice_svg': num_id if num_id != 9999 else idx,
            'eh_base': eh_base
        })

    elementos_mapeados.sort(key=lambda x: (0 if x['eh_base'] else 1, x['indice_svg']))
    return elementos_mapeados

def aplicar_material_cristal(mat, parametros, roughness, ior):
    """Acrílico transparente (chapa fina, sem refração): o que está atrás aparece direto, mais o reflexo
    de Fresnel na superfície e a borda de corte clara. Só transparência e brilho: vale igual no Cycles e
    no EEVEE (sem raytracing) e a sombra sai clara, não preta. Com opacidade no SVG, uma camada na cor do
    preenchimento cobre essa fração."""
    ativar_nodes(mat)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = 'DITHERED'   # a prévia do vídeo troca por BLENDED (estudio.acrilico_sem_grao)
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = True

    def conta(operacao, a, b=None):
        no = nodes.new('ShaderNodeMath')
        no.operation = operacao
        for entrada, valor in zip(no.inputs, (a, b)):
            if isinstance(valor, (int, float)):
                entrada.default_value = valor
            elif valor is not None:
                links.new(valor, entrada)
        return no.outputs[0]

    def mistura(fator, shader_a, shader_b):
        no = nodes.new('ShaderNodeMixShader')
        if isinstance(fator, (int, float)):
            no.inputs[0].default_value = fator
        else:
            links.new(fator, no.inputs[0])
        links.new(shader_a, no.inputs[1])
        links.new(shader_b, no.inputs[2])
        return no.outputs[0]

    geometria = nodes.new('ShaderNodeNewGeometry')
    produto = nodes.new('ShaderNodeVectorMath')
    produto.operation = 'DOT_PRODUCT'
    links.new(geometria.outputs['Normal'], produto.inputs[0])
    links.new(geometria.outputs['Incoming'], produto.inputs[1])
    # Schlick: F = F0 + (1-F0)(1-cos)^5, só na face voltada para a câmera (o nó Fresnel, sem refração,
    # viraria espelho por dentro da chapa)
    f0 = ((ior - 1.0) / (ior + 1.0)) ** 2
    rasante = conta('POWER', conta('SUBTRACT', 1.0, conta('ABSOLUTE', produto.outputs['Value'])), 5.0)
    fresnel = conta('ADD', f0, conta('MULTIPLY', rasante, 1.0 - f0))
    fresnel = conta('MULTIPLY', fresnel, conta('SUBTRACT', 1.0, geometria.outputs['Backfacing']))

    filtro = nodes.new('ShaderNodeBsdfTransparent')
    filtro.inputs['Color'].default_value = parametros['filtro']
    reflexo = nodes.new('ShaderNodeBsdfGlossy')
    reflexo.inputs['Color'].default_value = (1.0, 1.0, 1.0, 1.0)
    reflexo.inputs['Roughness'].default_value = roughness
    vidro = mistura(fresnel, filtro.outputs['BSDF'], reflexo.outputs['BSDF'])

    if parametros['camada'] > 0:
        cor = nodes.new('ShaderNodeBsdfDiffuse')   # o Principled encarece cada passagem pela chapa
        cor.inputs['Color'].default_value = parametros['cor_camada']
        vidro = mistura(parametros['camada'], vidro, cor.outputs['BSDF'])

    # Borda de corte (faces laterais da extrusão, no Z local): clara, como no acrílico de verdade
    normal = nodes.new('ShaderNodeVectorTransform')
    normal.vector_type = 'NORMAL'
    normal.convert_from, normal.convert_to = 'WORLD', 'OBJECT'
    links.new(geometria.outputs['True Normal'], normal.inputs['Vector'])
    eixos = nodes.new('ShaderNodeSeparateXYZ')
    links.new(normal.outputs['Vector'], eixos.inputs['Vector'])
    lateral = conta('LESS_THAN', conta('ABSOLUTE', eixos.outputs['Z']), 0.5)
    borda = nodes.new('ShaderNodeBsdfDiffuse')
    borda.inputs['Color'].default_value = parametros['cor_borda']
    final = mistura(conta('MULTIPLY', lateral, 0.4), vidro, borda.outputs['BSDF'])

    saida = nodes.new('ShaderNodeOutputMaterial')
    links.new(final, saida.inputs['Surface'])

def carregar_imagem_do_adesivo(caminho_imagem):
    """Lê sempre o arquivo do troféu (da pasta, ou o extraído do SVG). Nunca procura pelo nome: a cena
    .blend pode guardar uma imagem antiga com o mesmo nome. Devolve None (com aviso no log) se não der
    para abrir."""
    if not os.path.exists(caminho_imagem):
        print(f">>> Aviso: imagem do adesivo não encontrada: {caminho_imagem}", flush=True)
        return None
    try:
        imagem = bpy.data.images.load(filepath=caminho_imagem, check_existing=False)
        if imagem.size[0]:   # arquivo corrompido "carrega" com tamanho 0
            if malha_logica.eh_imagem_extraida(caminho_imagem):
                imagem.pack()   # o arquivo temporário é apagado depois
            return imagem
        bpy.data.images.remove(imagem)
        motivo = "arquivo inválido"
    except RuntimeError as e:
        motivo = str(e)
    print(f">>> Aviso: imagem do adesivo não abriu: {caminho_imagem} ({motivo})", flush=True)
    return None

def aplicar_materiais_e_empilhar(elementos_mapeados, imagens_disponiveis,usar_verniz,usar_textura, opcoes_malha=None):
    print(f">>> Aplicando materiais, texturas e extrusões...", flush=True)
    idx_imagem_global = 0
    suporte_dos_objetos = {}
    materiais_adesivo = {}   # só os criados agora: os guardados na cena têm a arte antiga
    materiais_cristal = {}   # idem: um salvo na cena pode ter outra aparência
    transparentes = {'contorno': 0, 'opacidade': 0}

    for item in elementos_mapeados:
        obj = item['obj']
        nome_base = item['nome_base']
        dados = item['dados']
        regra = item['regra']
        tipo_material = item['tipo_material']

        # --- CÁLCULO DE EMPILHAMENTO E COLISÃO ---
        if tipo_material != 'MDF_COSTAS':
            min_x, max_x, min_y, max_y = obter_caixa_de_colisao(obj)
            pontos_de_teste = []
            matriz, matriz_inv = obj.matrix_world, obj.matrix_world.inverted()
            for v in obj.data.vertices:
                pontos_de_teste.append(( (matriz @ v.co).x, (matriz @ v.co).y ))
            
            passo_x = (max_x - min_x)/10.0 if max_x > min_x else 0.001
            passo_y = (max_y - min_y)/10.0 if max_y > min_y else 0.001
            for i in range(11):
                for j in range(11):
                    px, py = min_x + (i*passo_x), min_y + (j*passo_y)
                    or_loc = matriz_inv @ mathutils.Vector((px, py, 1.0))
                    tg_loc = matriz_inv @ mathutils.Vector((px, py, 0.0))
                    if obj.ray_cast(or_loc, (tg_loc - or_loc).normalized())[0]:
                        pontos_de_teste.append((px, py))

            depsgraph = bpy.context.evaluated_depsgraph_get()
            obj.hide_set(True)
            bpy.context.view_layer.update()
            altura_alvo_z = 0.0
            objeto_abaixo = None 
            
            for px, py in pontos_de_teste:
                ray_scene = bpy.context.scene.ray_cast(depsgraph, mathutils.Vector((px, py, 10.0)), mathutils.Vector((0, 0, -1)))
                if ray_scene[0] and ray_scene[1].z >= altura_alvo_z:
                    altura_alvo_z = ray_scene[1].z
                    objeto_abaixo = ray_scene[4] 
                        
            obj.hide_set(False)
            obj.location.z = altura_alvo_z
            suporte_dos_objetos[obj.name] = objeto_abaixo.name if objeto_abaixo else None
        
        desselecionar_tudo()
        obj.select_set(True)
        bpy.context.view_layer.update()

        if tipo_material == 'ADESIVO': criar_uv_perfeito(obj)
        
        # --- EXTRUSÃO ---
        if regra['extrusao'] > 0:
            mod_solidify = obj.modifiers.new(name="extrusao", type='SOLIDIFY')
            mod_solidify.thickness = regra['extrusao']
            mod_solidify.offset = 1.0 
            mod_solidify.use_even_offset = True    
            mod_solidify.use_quality_normals = True 
            mod_solidify.solidify_mode = 'NON_MANIFOLD' 
            _aplicar_modificador(obj, mod_solidify)

            # Garante que as coordenadas procedurais leiam a escala 1:1 real
            desselecionar_tudo()
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

        # --- TRATAMENTO DA MALHA (escala já aplicada: as medidas em mm valem) ---
        tratar_malha_objeto(obj, regra, tipo_material, opcoes_malha)

        # --- OBTENÇÃO DA COR DE PREENCHIMENTO ---
        preenchimento_val = dados.get('preenchimento', 'Nenhum')
        if not preenchimento_val or preenchimento_val == 'Nenhum' or preenchimento_val.lower() == '#ffffff':
            if tipo_material in ['MDF', 'MDF_COSTAS','BASE']:
                cor_preenchimento_hex = COR_PADRAO_MDF_HEX
            else:
                cor_preenchimento_hex = '#000000'
        else:
            cor_preenchimento_hex = preenchimento_val

        cor_svg_rgba = hex_para_rgba(cor_preenchimento_hex)

        obj.data.materials.clear()
        nome_mat_unico = f"Mat_{regra['nome_material']}_{cor_preenchimento_hex.replace('#', '')}"
        if tipo_material == 'ADESIVO': 
            nome_mat_unico = f"Mat_Adesivo_{nome_base}"

        if tipo_material == 'ADESIVO':
            mat = materiais_adesivo.get(nome_mat_unico)
        else:
            mat = bpy.data.materials.get(nome_mat_unico)

        # --- ACRÍLICO TRANSPARENTE (contorno cristal ou opacidade no SVG): só muda a aparência ---
        opacidade = dados.get('opacidade', 1.0)
        motivo = malha_logica.motivo_transparencia(regra, opacidade)
        if motivo:
            tem_cor = preenchimento_val.startswith('#') and preenchimento_val.lower() not in ['#fff', '#ffffff']
            cor_hex = preenchimento_val.replace('#', '').lower() if tem_cor else 'incolor'
            opacidade_mat = opacidade if motivo == 'opacidade' else 1.0
            nome_mat_unico = f"Mat_Cristal_{regra['nome_material']}_{cor_hex}_o{round(opacidade_mat * 1000)}"
            mat = materiais_cristal.get(nome_mat_unico)
            if not mat:
                mat = materiais_cristal[nome_mat_unico] = bpy.data.materials.new(name=nome_mat_unico)
                cristal = regra.get('cristal')   # por opacidade sobre MDF/outro: números do acrílico
                aplicar_material_cristal(mat, malha_logica.parametros_cristal(cor_svg_rgba if tem_cor else None, opacidade_mat),
                                         regra['roughness'] if cristal else 0.02, regra['ior'] if cristal else 1.49)
            transparentes[motivo] += 1
            obj.data.materials.append(mat)
            bpy.context.view_layer.update()
            continue

        # --- CRIAÇÃO OU ATUALIZAÇÃO DO MATERIAL ---
        if tipo_material in ['MDF', 'MDF_COSTAS', 'BASE'] and usar_textura:
            if not mat:
                mat = bpy.data.materials.new(name=nome_mat_unico)
            aplicar_textura_mdf_procedural(mat, cor_svg_rgba)

        elif tipo_material == 'ACRILICO_GRAVADO':
            if not mat:
                mat = bpy.data.materials.new(name=nome_mat_unico)
            # Chama a função passando a cor lida do preenchimento SVG (ou esbranquiçada)
            aplicar_material_acrilico_gravado(mat, cor_svg_rgba)
            
        else:
            if not mat:
                mat = bpy.data.materials.new(name=nome_mat_unico)
                ativar_nodes(mat)
                nodes, links = mat.node_tree.nodes, mat.node_tree.links

                if tipo_material == 'ACRILICO':
                    node_principled = nodes.get("Principled BSDF")
                    if node_principled: nodes.remove(node_principled)
                    bsdf = nodes.new('ShaderNodeBsdfGlossy')
                    bsdf.location = (10, 300)
                    node_output = nodes.get("Material Output")
                    links.new(bsdf.outputs['BSDF'], node_output.inputs['Surface'])
                    pino_cor = 'Color'
                    # HSV com Value = 1 (sem escurecimento e sem preto): cor mais viva e reflexo melhor.
                    # Não dá para fazer com o nó Hue/Saturation/Value (ele multiplica: preto continua preto),
                    # então o Value 1 é aplicado direto na cor (preto/nenhum -> branco).
                    bsdf.inputs[pino_cor].default_value = malha_logica.cor_valor_maximo(*cor_svg_rgba)
                else:
                    bsdf = nodes.get("Principled BSDF")
                    pino_cor = 'Base Color' 

                if tipo_material == 'ADESIVO' and imagens_disponiveis:
                    caminho_imagem = imagens_disponiveis[idx_imagem_global % len(imagens_disponiveis)]
                    idx_imagem_global += 1 
                    img_blender = carregar_imagem_do_adesivo(caminho_imagem)
                    
                    tex_node = nodes.new('ShaderNodeTexImage')
                    if img_blender: tex_node.image = img_blender
                    tex_node.location = (-600, 300)

                    # Escurecimento do adesivo (padrão de sempre); adesivo opaco, com ou sem acrílico.
                    hsv_node = nodes.new(type="ShaderNodeHueSaturation")
                    hsv_node.location = (-300, 300)
                    hsv_node.inputs['Value'].default_value = FATOR_ESCURECIMENTO_ADESIVO
                    links.new(tex_node.outputs['Color'], hsv_node.inputs['Color'])
                    links.new(hsv_node.outputs['Color'], bsdf.inputs[pino_cor])
                else:
                    if preenchimento_val != 'Nenhum':
                        if tipo_material == 'ADESIVO':
                            cor_escurecida = (cor_svg_rgba[0]*FATOR_ESCURECIMENTO_ADESIVO, cor_svg_rgba[1]*FATOR_ESCURECIMENTO_ADESIVO, cor_svg_rgba[2]*FATOR_ESCURECIMENTO_ADESIVO, cor_svg_rgba[3])
                            bsdf.inputs[pino_cor].default_value = cor_escurecida
                        elif tipo_material != 'ACRILICO':  # acrílico: cor já definida acima (Value = 1)
                            bsdf.inputs[pino_cor].default_value = cor_svg_rgba

        # --- APLICAÇÃO FORÇADA DE PROPRIEDADES FÍSICAS (ROUGHNESS, TRANSMISSION E IOR) ---
        # Executado SEMPRE fora do "if not mat", garantindo que materiais existentes recebam as regras ativas
        if mat and tem_nodes(mat):
            nodes = mat.node_tree.nodes
            bsdf = nodes.get("Principled BSDF") or next((n for n in nodes if n.type == 'BSDF_GLOSSY'), None)

            if bsdf:
                # 1. Ajuste de Roughness (com suporte a Verniz no MDF/Base)
                roughness_final = 0.01 if (usar_verniz and tipo_material in ['MDF', 'MDF_COSTAS', 'BASE']) else regra.get('roughness', 0.5)
                if 'Roughness' in bsdf.inputs: 
                    bsdf.inputs['Roughness'].default_value = roughness_final

                # 2. Ajuste de Transmission (apenas no Principled BSDF)
                if tipo_material != 'ACRILICO':
                    if 'Transmission Weight' in bsdf.inputs: 
                        bsdf.inputs['Transmission Weight'].default_value = regra.get('transmission', 0.0)
                    elif 'Transmission' in bsdf.inputs: 
                        bsdf.inputs['Transmission'].default_value = regra.get('transmission', 0.0)

                # 3. Ajuste de IOR (Índice de Refração)
                if 'IOR' in bsdf.inputs and 'ior' in regra: 
                    bsdf.inputs['IOR'].default_value = regra['ior']

        if tipo_material == 'ADESIVO':
            materiais_adesivo[nome_mat_unico] = mat
        obj.data.materials.append(mat)
        bpy.context.view_layer.update()

    total = sum(transparentes.values())
    if total:
        print(f">>> Transparência: {total} peça(s) transparente(s) ({transparentes['contorno']} pelo contorno, "
              f"{transparentes['opacidade']} pela opacidade do SVG)", flush=True)

    return suporte_dos_objetos

def erguer_corpo_principal_do_trofeu(elementos_mapeados, suporte_dos_objetos):
    def esta_apoiado_na_base(obj_name):
        atual = obj_name
        visitados = set() 
        while atual and atual not in visitados:
            visitados.add(atual)
            for item in elementos_mapeados:
                try:
                    if item['obj'] and item['obj'].name == atual:
                        if item['tipo_material'] in ['BASE', 'BASE_FINA']: return True 
                        elif item['tipo_material'] in ['MDF', 'MDF_COSTAS']: return False 
                except (ReferenceError, AttributeError): continue
            atual = suporte_dos_objetos.get(atual)
        return False

    pecas_corpo = []
    status_rotacao = {}

    for item in elementos_mapeados:
        try:
            obj = item['obj']
            if not obj or obj.name not in bpy.data.objects: continue

            t_mat = item['tipo_material']
            nome_obj = obj.name
            deve_rotacionar = True 
            abaixo = suporte_dos_objetos.get(nome_obj)
            
            apoiado_direto_na_base = False
            if abaixo:
                for i in elementos_mapeados:
                    try:
                        if i['obj'] and i['obj'].name == abaixo and i['tipo_material'] in ['BASE', 'BASE_FINA']:
                            apoiado_direto_na_base = True
                            break
                    except ReferenceError: continue

            if t_mat in ['BASE', 'BASE_FINA', 'MDF_COSTAS']: deve_rotacionar = False  
            elif t_mat in ['ACRILICO', 'ADESIVO', 'RESINA_AREA']:
                if apoiado_direto_na_base or esta_apoiado_na_base(nome_obj): deve_rotacionar = False
                elif abaixo and abaixo in status_rotacao and not status_rotacao[abaixo]: deve_rotacionar = False
                else: deve_rotacionar = True
            else:
                if abaixo and abaixo in status_rotacao and not status_rotacao[abaixo]: deve_rotacionar = True

            status_rotacao[nome_obj] = deve_rotacionar
            if deve_rotacionar: pecas_corpo.append(obj)
        except (ReferenceError, AttributeError): pass

    if pecas_corpo:
        bpy.context.view_layer.update() 
        min_y = min_z = float('inf')
        for obj in pecas_corpo:
            for v in obj.bound_box:
                coord = obj.matrix_world @ mathutils.Vector(v)
                if coord.y < min_y: min_y = coord.y
                if coord.z < min_z: min_z = coord.z
        pivo = mathutils.Vector((0.0, min_y, min_z))
        mat_ida = mathutils.Matrix.Translation(pivo)
        mat_rotacao = mathutils.Matrix.Rotation(math.radians(90), 4, 'X')
        mat_volta = mathutils.Matrix.Translation(-pivo)
        matriz_final = mat_ida @ mat_rotacao @ mat_volta
        for obj in pecas_corpo:
            obj.matrix_world = matriz_final @ obj.matrix_world

    print("Troféu base montado e alinhado com sucesso!", flush=True)
    return pecas_corpo

def processar_mdf_costas(elementos_mapeados, pecas_corpo, suporte_dos_objetos):
    for item in elementos_mapeados:
        if item['tipo_material'] == 'MDF_COSTAS':
            obj_costas = item['obj']
            if not obj_costas or obj_costas.name not in bpy.data.objects: continue
                
            bpy.context.view_layer.update()
            obj_costas.hide_set(False)
            obj_costas.hide_viewport = False
            
            desselecionar_tudo()
            obj_costas.select_set(True)
            bpy.context.view_layer.objects.active = obj_costas
            bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
            bpy.context.view_layer.update()

            pecas_rotacionadas = [p for p in pecas_corpo if p and p.name in bpy.data.objects]
            
            if pecas_rotacionadas:
                max_y_traseiro = float('-inf')
                for p_obj in pecas_rotacionadas:
                    cantos_p = [p_obj.matrix_world @ mathutils.Vector(v) for v in p_obj.bound_box]
                    max_y_traseiro = max(max_y_traseiro, max(v.y for v in cantos_p))
                
                cantos_costas = [obj_costas.matrix_world @ mathutils.Vector(v) for v in obj_costas.bound_box]
                min_y_costas = min(v.y for v in cantos_costas)
                
                min_y_global_svg = min(min(v.y for v in [p.matrix_world @ mathutils.Vector(v_b) for v_b in p.bound_box]) for p in pecas_rotacionadas)
                altura_z = abs(min_y_costas - min_y_global_svg)
                
                old_y = obj_costas.location.y
                old_z = obj_costas.location.z
                
                obj_costas.location.y += (max_y_traseiro - min_y_costas) + 0.001
                obj_costas.location.z = altura_z
                bpy.context.view_layer.update()
                
                delta_y = obj_costas.location.y - old_y
                delta_z = obj_costas.location.z - old_z
                
                for item_dep in elementos_mapeados:
                    if item_dep['obj'] and suporte_dos_objetos.get(item_dep['obj'].name) == obj_costas.name:
                        obj_filho = item_dep['obj']
                        obj_filho.location.y += delta_y
                        obj_filho.location.z += delta_z
                        bpy.context.view_layer.update()

def processar_resina_3d(elementos_mapeados, suporte_dos_objetos, caminho_modelo_resina, objetos_importados):
    dados_resina_pendente = next((i for i in elementos_mapeados if i['tipo_material'] == 'RESINA_AREA'), None)

    if not dados_resina_pendente or not caminho_modelo_resina or not os.path.exists(caminho_modelo_resina):
        return

    obj_marcado_svg = dados_resina_pendente['obj']
    if not obj_marcado_svg or obj_marcado_svg.name not in bpy.data.objects: return
        
    bpy.context.view_layer.update()
    sup_nome = suporte_dos_objetos.get(obj_marcado_svg.name)
    obj_sup = bpy.data.objects.get(sup_nome) if sup_nome else None

    # Rotação do desenho: vem do transform do SVG (o importador a embute nos pontos; o objeto fica em 0°)
    rot_svg = dados_resina_pendente['dados'].get('rotacao_svg', 0.0)

    cantos_guia = [obj_marcado_svg.matrix_world @ mathutils.Vector(v) for v in obj_marcado_svg.bound_box]
    dx = max(v.x for v in cantos_guia) - min(v.x for v in cantos_guia)
    dy = max(v.y for v in cantos_guia) - min(v.y for v in cantos_guia)
    dz = max(v.z for v in cantos_guia) - min(v.z for v in cantos_guia)
    
    dimensoes = sorted([dx, dy, dz], reverse=True)
    largura_svg = dimensoes[0]
    altura_svg = dimensoes[1]
    
    centro_x_guia = sum(v.x for v in cantos_guia) / 8.0
    centro_y_guia = sum(v.y for v in cantos_guia) / 8.0
    centro_z_guia = sum(v.z for v in cantos_guia) / 8.0

    eh_na_base = False
    sup_atual = obj_marcado_svg.name
    visitados = set()
    while sup_atual and sup_atual not in visitados:
        visitados.add(sup_atual)
        pai_nome = suporte_dos_objetos.get(sup_atual)
        if pai_nome:
            item_pai = next((i for i in elementos_mapeados if i['obj'] and i['obj'].name == pai_nome), None)
            if item_pai and 'BASE' in item_pai['tipo_material'].upper():
                eh_na_base = True
                break
            sup_atual = pai_nome
        else: break

    # Guia girada: a caixa alinhada aos eixos é maior que o desenho; mede no referencial da própria guia
    if rot_svg:
        vertices = [obj_marcado_svg.matrix_world @ v.co for v in obj_marcado_svg.data.vertices]
        plano = [(v.x, v.y if eh_na_base else v.z) for v in vertices]
        comp_u, comp_v, centro_u, centro_v = malha_logica.caixa_orientada(plano, rot_svg)
        largura_svg, altura_svg = max(comp_u, comp_v), min(comp_u, comp_v)
        centro_x_guia = centro_u
        if eh_na_base: centro_y_guia = centro_v
        else: centro_z_guia = centro_v
        print(f">>> Resina: rotação do SVG {rot_svg:.2f}° (sentido horário no desenho)", flush=True)

    extensao = os.path.splitext(caminho_modelo_resina)[1].lower()
    objs_antes_import = set(bpy.context.scene.objects)
    
    try:
        if extensao in ['.obj', '.wavefront']:
            try: bpy.ops.import_scene.obj(filepath=caminho_modelo_resina)
            except AttributeError:
                janelas = bpy.context.window_manager.windows
                if janelas:
                    window = janelas[0]
                    area_3d = next((a for a in window.screen.areas if a.type == 'VIEW_3D'), window.screen.areas[0])
                    with bpy.context.temp_override(window=window, area=area_3d):
                        bpy.ops.wm.obj_import(filepath=caminho_modelo_resina)
                else:
                    bpy.ops.wm.obj_import(filepath=caminho_modelo_resina)
        elif extensao == '.fbx': bpy.ops.import_scene.fbx(filepath=caminho_modelo_resina, use_custom_props=False)
        elif extensao == '.stl': bpy.ops.wm.stl_import(filepath=caminho_modelo_resina)
        elif extensao == '.blend':
            with bpy.data.libraries.load(caminho_modelo_resina, link=False) as (data_from, data_to):
                data_to.objects = data_from.objects
            for obj_carregado in data_to.objects:
                if obj_carregado: bpy.context.scene.collection.objects.link(obj_carregado)
    except Exception as e_import:
        print(f"❌ Erro ao importar resina: {e_import}", flush=True)

    novos_objs = list(set(bpy.context.scene.objects) - objs_antes_import)
    malhas_resina = [o for o in novos_objs if o.type == 'MESH']
    
    if malhas_resina:
        resina_3d_obj = malhas_resina[0]
        
        preenchimento_val = dados_resina_pendente['dados'].get('preenchimento', 'Nenhum')
        regra_resina = dados_resina_pendente['regra']
        resina_3d_obj.data.materials.clear()
        nome_mat_resina = f"Mat_Resina_{dados_resina_pendente['nome_base']}"
        mat_resina = bpy.data.materials.new(name=nome_mat_resina)
        ativar_nodes(mat_resina)
        nodes = mat_resina.node_tree.nodes
        bsdf = nodes.get("Principled BSDF")
        if bsdf:
            if preenchimento_val != 'Nenhum': bsdf.inputs['Base Color'].default_value = hex_para_rgba(preenchimento_val)
            if 'Roughness' in bsdf.inputs: bsdf.inputs['Roughness'].default_value = regra_resina.get('roughness', 0.05)
            if 'Transmission Weight' in bsdf.inputs: bsdf.inputs['Transmission Weight'].default_value = regra_resina.get('transmission', 0.9)
            elif 'Transmission' in bsdf.inputs: bsdf.inputs['Transmission'].default_value = regra_resina.get('transmission', 0.9)
            if 'IOR' in bsdf.inputs and 'ior' in regra_resina: bsdf.inputs['IOR'].default_value = regra_resina['ior']
        
        resina_3d_obj.data.materials.append(mat_resina)
        resina_3d_obj.hide_set(False)
        resina_3d_obj.hide_viewport = False
        desselecionar_tudo()
        resina_3d_obj.select_set(True)
        bpy.context.view_layer.objects.active = resina_3d_obj
        bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
        bpy.context.view_layer.update()

        correcao_frente = 0.0

        if eh_na_base:
            resina_3d_obj.rotation_euler = (math.radians(90), 0.0, correcao_frente)   # 90° em X: o kart fica em pé na base
            bpy.context.view_layer.update()

            cantos_kart = [resina_3d_obj.matrix_world @ mathutils.Vector(v) for v in resina_3d_obj.bound_box]
            larg_kart = max(v.x for v in cantos_kart) - min(v.x for v in cantos_kart)
            prof_kart = max(v.y for v in cantos_kart) - min(v.y for v in cantos_kart)

            if larg_kart > 0.0001 and prof_kart > 0.0001:
                escala = min(largura_svg / larg_kart, altura_svg / prof_kart)
                resina_3d_obj.scale = (resina_3d_obj.scale.x * escala, resina_3d_obj.scale.y * escala, resina_3d_obj.scale.z * escala)
                bpy.context.view_layer.update()

            # Gira só depois de escalar (a medida acima é com o kart alinhado aos eixos)
            resina_3d_obj.rotation_euler = malha_logica.rotacao_resina(True, rot_svg, correcao_frente)
            bpy.context.view_layer.update()

            cantos_finais = [resina_3d_obj.matrix_world @ mathutils.Vector(v) for v in resina_3d_obj.bound_box]
            cx = sum(v.x for v in cantos_finais) / 8.0
            cy = sum(v.y for v in cantos_finais) / 8.0
            min_z_res = min(v.z for v in cantos_finais)
            max_z_sup = max((obj_sup.matrix_world @ mathutils.Vector(v)).z for v in obj_sup.bound_box) if obj_sup else centro_z_guia

            resina_3d_obj.location.x += (centro_x_guia - cx)
            resina_3d_obj.location.y += (centro_y_guia - cy)
            resina_3d_obj.location.z += (max_z_sup - min_z_res) + 0.001

        else:
            resina_3d_obj.rotation_euler = (math.radians(90), 0.0, correcao_frente)
            bpy.context.view_layer.update()

            cantos_kart = [resina_3d_obj.matrix_world @ mathutils.Vector(v) for v in resina_3d_obj.bound_box]
            larg_kart = max(v.x for v in cantos_kart) - min(v.x for v in cantos_kart)
            alt_kart = max(v.z for v in cantos_kart) - min(v.z for v in cantos_kart)

            if larg_kart > 0.0001 and alt_kart > 0.0001:
                escala = min(largura_svg / larg_kart, altura_svg / alt_kart)
                resina_3d_obj.scale = (resina_3d_obj.scale.x * escala, resina_3d_obj.scale.y * escala, resina_3d_obj.scale.z * escala)
                bpy.context.view_layer.update()

            resina_3d_obj.rotation_euler = malha_logica.rotacao_resina(False, rot_svg, correcao_frente)
            bpy.context.view_layer.update()

            cantos_finais = [resina_3d_obj.matrix_world @ mathutils.Vector(v) for v in resina_3d_obj.bound_box]
            cx = sum(v.x for v in cantos_finais) / 8.0
            cz = sum(v.z for v in cantos_finais) / 8.0
            max_y_res = max(v.y for v in cantos_finais)
            min_y_sup = min((obj_sup.matrix_world @ mathutils.Vector(v)).y for v in obj_sup.bound_box) if obj_sup else centro_y_guia

            resina_3d_obj.location.x += (centro_x_guia - cx)
            resina_3d_obj.location.z += (centro_z_guia - cz)
            resina_3d_obj.location.y += (min_y_sup - max_y_res) - 0.001

        bpy.context.view_layer.update()
        objetos_importados.append(resina_3d_obj)

    try:
        if obj_marcado_svg and obj_marcado_svg.name in bpy.data.objects:
            bpy.data.objects.remove(obj_marcado_svg, do_unlink=True)
    except (ReferenceError, KeyError): pass

def escalar_para_altura_de_referencia(objetos_importados, opcoes_malha=None):
    """Escala UNIFORME de todo o conjunto do troféu (malhas, adesivos, resina e o Empty de foco, se existir)
    para a altura de referência (padrão 20 cm), em torno da origem do mundo. Roda ANTES de câmeras/foco/DOF:
    câmeras, luzes, HDRI, chão e DOF ficam como no caso de 20 cm. Só o render muda (o SVG/medidas reais não).
    Retorna o fator aplicado (1.0 = nada feito)."""
    op = malha_logica.normalizar(opcoes_malha)
    if not op["escala_referencia"]:
        return 1.0
    ignorar = ["estudio", "chao", "ground", "studio", "wall", "fundo", "cenario"]
    conjunto = []
    for obj in objetos_importados:
        try:
            if obj and obj.name in bpy.data.objects and obj.type in ('MESH', 'CURVE', 'EMPTY') \
                    and not any(ign in obj.name.lower() for ign in ignorar) and obj not in conjunto:
                conjunto.append(obj)
        except (ReferenceError, RuntimeError): continue
    foco = bpy.data.objects.get("Foco_Camera")
    if foco and foco not in conjunto: conjunto.append(foco)
    malhas = [o for o in conjunto if o.type == 'MESH']
    if not malhas: return 1.0

    bpy.context.view_layer.update()
    zs = []
    for obj in malhas:
        try: zs += [(obj.matrix_world @ mathutils.Vector(v)).z for v in obj.bound_box]
        except (ReferenceError, RuntimeError): continue
    if not zs: return 1.0
    altura = max(zs) - min(zs)
    fator = malha_logica.fator_escala_referencia(altura, op)
    if abs(fator - 1.0) < 1e-6:
        print(f">>> Escala de referência: já está com {altura * 100:.1f} cm", flush=True)
        return 1.0
    for obj in conjunto:
        try:
            obj.location = obj.location * fator
            obj.scale = (obj.scale.x * fator, obj.scale.y * fator, obj.scale.z * fator)
        except (ReferenceError, RuntimeError): continue
    bpy.context.view_layer.update()
    print(f">>> Escala de referência: {altura * 100:.1f} cm -> {op['altura_referencia_cm']:g} cm (fator {fator:.4f}, só no render)", flush=True)
    return fator

def configurar_cameras(objetos_importados, cameras_para_renderizar=None, opcoes_malha=None):
    objetos_validos_cena = []
    
    # Filtra estritamente apenas as malhas ativas do troféu
    for obj in objetos_importados:
        try:
            if obj and hasattr(obj, "name") and obj.name in bpy.data.objects and obj.type == 'MESH':
                nome_lc = obj.name.lower()
                if not any(ign in nome_lc for ign in ["estudio", "chao", "ground", "studio", "wall", "fundo", "cenario"]):
                    objetos_validos_cena.append(obj)
        except (ReferenceError, RuntimeError): continue

    if not objetos_validos_cena:
        for obj in bpy.context.scene.objects:
            try:
                if obj.type == 'MESH' and not obj.hide_get() and hasattr(obj, "bound_box"):
                    nome_lc = obj.name.lower()
                    if not any(ign in nome_lc for ign in ["estudio", "chao", "ground", "studio", "wall", "fundo", "cenario"]):
                        objetos_validos_cena.append(obj)
            except (ReferenceError, RuntimeError): continue

    if not objetos_validos_cena:
        print("⚠️ Nenhuma malha do troféu encontrada para enquadramento das câmeras.", flush=True)
        return []

    bpy.context.view_layer.update()
    render = bpy.context.scene.render
    render.resolution_x = 1080
    render.resolution_y = 1350
    aspect_ratio = render.resolution_x / render.resolution_y
    
    min_x = min_y = min_z = float('inf')
    max_x = max_y = max_z = float('-inf')

    for obj in objetos_validos_cena:
        try:
            for v in obj.bound_box:
                coord = obj.matrix_world @ mathutils.Vector(v)
                min_x = min(min_x, coord.x)
                max_x = max(max_x, coord.x)
                min_y = min(min_y, coord.y)
                max_y = max(max_y, coord.y)
                min_z = min(min_z, coord.z)
                max_z = max(max_z, coord.z)
        except (ReferenceError, RuntimeError): continue

    if min_x == float('inf') or max_z == float('-inf'):
        print("⚠️ Não foi possível calcular o centro dos objetos.", flush=True)
        return []

    alvo_centro = mathutils.Vector(((min_x + max_x) / 2.0, (min_y + max_y) / 2.0, (min_z + max_z) / 2.0))
    tamanho_x, tamanho_y, tamanho_z = max_x - min_x, max_y - min_y, max_z - min_z

    dummy_cam_data = bpy.data.cameras.new("temp_cam")
    fov = dummy_cam_data.angle
    bpy.data.cameras.remove(dummy_cam_data)

    tamanho_real = max(tamanho_z, tamanho_x / aspect_ratio) if aspect_ratio > 1 else max(tamanho_x, tamanho_z * aspect_ratio)
    
    MARGEM_ENQUADRAMENTO = 1.6
    distancia_base = (tamanho_real / 2.0) / math.tan(fov / 2.0) * MARGEM_ENQUADRAMENTO

    ponto_focal_alvo = alvo_centro.copy()   
    ponto_focal_alvo.z += tamanho_z * 0.00  
    altura_camera = alvo_centro.z + (tamanho_z * 0.15)  

    # Desfoque de fundo (DOF): foco na malha do troféu (se for uma só) ou num Empty no centro delas
    op_desfoque = malha_logica.normalizar(opcoes_malha)
    fstop = op_desfoque["abertura_fstop"]
    usar_dof = op_desfoque["desfoque"]
    if len(objetos_validos_cena) == 1:
        objeto_foco = objetos_validos_cena[0]
    else:
        objeto_foco = bpy.data.objects.get("Foco_Camera")
        if not objeto_foco:
            objeto_foco = bpy.data.objects.new("Foco_Camera", None)
            objeto_foco.empty_display_type = 'PLAIN_AXES'
            bpy.context.scene.collection.objects.link(objeto_foco)
        objeto_foco.location = alvo_centro

    def criar_e_apontar_camera(nome, local_vetor, focal_vetor):
        cam_obj = bpy.data.objects.get(nome)
        if not cam_obj:
            cam_data = bpy.data.cameras.new(name=nome)
            cam_obj = bpy.data.objects.new(nome, cam_data)
            bpy.context.scene.collection.objects.link(cam_obj)
        cam_obj.data.dof.use_dof = usar_dof
        if usar_dof:
            cam_obj.data.dof.focus_object = objeto_foco
            cam_obj.data.dof.aperture_fstop = fstop
        cam_obj.data.type = 'PERSP'
        cam_obj.location = local_vetor
        direcao = focal_vetor - cam_obj.location
        cam_obj.rotation_euler = direcao.to_track_quat('-Z', 'Y').to_euler()
        return cam_obj

    pos_cam_principal = mathutils.Vector((alvo_centro.x, min_y - distancia_base, altura_camera))
    cam_principal = criar_e_apontar_camera("Camera_Principal", pos_cam_principal, ponto_focal_alvo) 

    angulo_diag = math.radians(35)
    dist_lateral = distancia_base * 1.2

    criar_e_apontar_camera(
        "Camera_Esquerda",
        mathutils.Vector((alvo_centro.x - (dist_lateral * math.sin(angulo_diag)), alvo_centro.y - (dist_lateral * math.cos(angulo_diag)), altura_camera)),
        ponto_focal_alvo
    )
    
    criar_e_apontar_camera(
        "Camera_Direita",
        mathutils.Vector((alvo_centro.x + (dist_lateral * math.sin(angulo_diag)), alvo_centro.y - (dist_lateral * math.cos(angulo_diag)), altura_camera)),
        ponto_focal_alvo
    )

    # Animação (opcional): câmera própria que vai da posição da Direita à da Esquerda, em arco pela frente
    quadros = malha_logica.quadros_animacao(opcoes_malha)
    if quadros:
        angulos = malha_logica.angulos_arco(quadros, angulo_diag, -angulo_diag)
        for quadro, angulo in enumerate(angulos, start=1):
            posicao = mathutils.Vector((alvo_centro.x + (dist_lateral * math.sin(angulo)), alvo_centro.y - (dist_lateral * math.cos(angulo)), altura_camera))
            # a mesma função das câmeras fixas: mesmo DOF e sempre apontada para o troféu
            cam_anim = criar_e_apontar_camera(NOME_CAMERA_ANIMACAO, posicao, ponto_focal_alvo)
            cam_anim.keyframe_insert(data_path="location", frame=quadro)
            cam_anim.keyframe_insert(data_path="rotation_euler", frame=quadro)

    bpy.context.scene.camera = cam_principal
    todas_cameras_criadas = ["Camera_Principal", "Camera_Esquerda", "Camera_Direita"]

    if cameras_para_renderizar:
        if isinstance(cameras_para_renderizar, str):
            if cameras_para_renderizar.strip().lower() in ['todas', 'all', '']:
                return todas_cameras_criadas
            else:
                lista_desejada = [c.strip() for c in cameras_para_renderizar.split(',')]
                return [c for c in todas_cameras_criadas if c in lista_desejada]
        elif isinstance(cameras_para_renderizar, (list, tuple)):
            return [c for c in todas_cameras_criadas if c in cameras_para_renderizar]

    return todas_cameras_criadas

def renderizar_cena(cameras_nomes, pasta_saida_renders, cycles_samples):
    pasta_dest = pasta_saida_renders
    if not os.path.exists(pasta_dest): os.makedirs(pasta_dest)
    
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    
    try:
        cycles_prefs = bpy.context.preferences.addons['cycles'].preferences
        cycles_prefs.compute_device_type = 'NONE'
        scene.cycles.device = 'CPU'
    except Exception: pass
        
    total_samples = int(cycles_samples)
    scene.cycles.samples = total_samples
    scene.cycles.use_denoising = True

    cameras_validas = [(nome, bpy.data.objects.get(nome)) for nome in cameras_nomes if bpy.data.objects.get(nome)]
    n_cams = len(cameras_validas)
    print(f"PTM_PLANO {total_samples} {n_cams} {','.join(nome for nome, _ in cameras_validas)}", flush=True)
    print(f"PTM_PASSADAS {'principal,freestyle' if _freestyle_ligado(scene) else 'principal'}", flush=True)

    # O Blender 5.3 em --background não imprime mais as linhas "Fra:... | Sample N/M" (e o que ele
    # imprime pelo C chega atrasado, em bloco). Os handlers do render (render_init, render_stats,
    # render_complete) imprimem os marcadores PTM_* com flush, sem depender da saída do Cycles.
    registrados = []
    for nome_handler, funcao in _HANDLERS_RENDER:
        lista = getattr(bpy.app.handlers, nome_handler, None)
        if lista is not None and funcao not in lista:
            lista.append(funcao)
            registrados.append((lista, funcao))
    try:
        for idx_cam, (nome_cam, cam) in enumerate(cameras_validas):
            scene.camera = cam
            estudio.girar_para(cam)   # estúdio automático: a mesma luz em todos os ângulos
            scene.render.filepath = os.path.join(pasta_dest, f"{nome_cam}.png")
            _estado_render.update(passada="principal", ultimo=None)
            print(f"PTM_CAMERA {idx_cam + 1}/{n_cams} {nome_cam}", flush=True)
            print(f">>> Renderizando câmera: {nome_cam} via Cycles...", flush=True)
            # As samples são as que o próprio Cycles informa ao render_stats; nada é simulado aqui.
            antes = estudio.antes_da_foto(scene)
            bpy.ops.render.render(write_still=True)
            estudio.guardar_foto(scene, cam, scene.render.filepath, antes)   # referência do vídeo; só lê
            print(f"PTM_CAMERA_FIM {idx_cam + 1}/{n_cams} {nome_cam}", flush=True)
    finally:
        for lista, funcao in registrados:
            if funcao in lista:
                lista.remove(funcao)

    print(f"Renders salvos em: {pasta_dest}", flush=True)


def configurar_previa_rapida(scene):
    """Deixa a cena barata para o vídeo de prévia: EEVEE, baixa resolução, poucas samples, sem
    Freestyle nem motion blur. Sem EEVEE, fica no Cycles com as mesmas poucas samples."""
    render = scene.render
    render.resolution_x, render.resolution_y = malha_logica.PREVIA_RESOLUCAO
    render.resolution_percentage = 100
    render.use_motion_blur = False
    render.use_freestyle = False      # nas imagens é a parte mais demorada de cada render
    for motor in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT'):   # o nome muda conforme a versão do Blender
        try:
            render.engine = motor
        except TypeError:
            continue
        scene.eevee.taa_render_samples = malha_logica.PREVIA_SAMPLES
        return motor
    scene.cycles.samples = malha_logica.PREVIA_SAMPLES
    scene.cycles.use_denoising = False
    return render.engine


def renderizar_animacao(pasta_saida_renders, opcoes_malha=None):
    """Vídeo MP4 (H.264) da Camera_Animacao. Roda DEPOIS das imagens (muda o formato de saída da cena),
    com as mesmas samples e o mesmo dispositivo que renderizar_cena configurou; com a prévia rápida
    ligada, usa configurar_previa_rapida e grava Animacao_Camera_previa.mp4."""
    op = malha_logica.normalizar(opcoes_malha)
    quadros = malha_logica.quadros_animacao(op)
    cam = bpy.data.objects.get(NOME_CAMERA_ANIMACAO)
    if not quadros or not cam:
        return None
    scene = bpy.context.scene
    scene.camera = cam
    scene.frame_start, scene.frame_end = 1, quadros
    scene.render.fps = op["animacao_fps"]
    scene.render.fps_base = 1.0
    scene.render.use_persistent_data = True   # não remonta a cena a cada quadro

    imagem = scene.render.image_settings
    if hasattr(imagem, "media_type"):          # Blender 5: o formato de vídeo só existe com media_type VIDEO
        imagem.media_type = 'VIDEO'
    imagem.file_format = 'FFMPEG'
    imagem.color_mode = 'RGB'
    scene.render.ffmpeg.format = 'MPEG4'
    scene.render.ffmpeg.codec = 'H264'
    # com ida e volta o MP4 é recodificado na emenda: a ida sai quase sem perda para não perder duas vezes
    scene.render.ffmpeg.constant_rate_factor = 'PERC_LOSSLESS' if op["animacao_ida_volta"] else 'HIGH'
    scene.render.ffmpeg.audio_codec = 'NONE'
    previa = op["animacao_previa"]
    if previa:
        motor = configurar_previa_rapida(scene)
        print(f">>> Prévia rápida: {motor}, {scene.render.resolution_x}x{scene.render.resolution_y}, "
              f"{malha_logica.PREVIA_SAMPLES} samples", flush=True)
    caminho = os.path.join(pasta_saida_renders, "Animacao_Camera_previa.mp4" if previa else "Animacao_Camera.mp4")
    sem_grao = previa and motor.startswith('BLENDER_EEVEE')
    with estudio.acrilico_sem_grao(scene, sem_grao):
        with estudio.cores_das_fotos(scene):     # só com o estúdio montado
            scene.frame_set(1)                   # o que a cena base anima aparece aqui, antes de medir
            if previa:
                estudio.calibrar_previa(scene)   # só no EEVEE; antes do handler de progresso
            _gravar_video(scene, caminho, quadros, op["animacao_fps"])
            capa = salvar_capa_video(scene, caminho, quadros)
            if previa:
                estudio.conferir_previa(scene, capa)
    if op["animacao_ida_volta"]:
        emendar_ida_e_volta(scene, caminho, quadros, op["animacao_fps"])
    return caminho


def emendar_ida_e_volta(scene, caminho, quadros, fps):
    """Acrescenta ao MP4 da ida os mesmos quadros ao contrário (sem renderizar de novo), pelo
    sequenciador do Blender, numa cena temporária com cor neutra (Standard, sem exposição nem look:
    os quadros já vêm com a cor final). Grava num arquivo temporário e troca no fim; se algo
    falhar, o vídeo de ida continua valendo. Devolve True se emendou."""
    inicio = time.monotonic()
    temporario = os.path.splitext(caminho)[0] + "_emenda_tmp.mp4"
    montagem = None
    try:
        montagem = bpy.data.scenes.new("PTM_Ida_e_Volta")
        r = montagem.render
        r.fps, r.fps_base = fps, 1.0
        r.use_sequencer, r.use_compositing = True, False
        r.dither_intensity = 0.0

        montagem.display_settings.display_device = 'sRGB'
        vista = montagem.view_settings
        vista.view_transform = 'Standard'
        vista.look = 'None'
        vista.exposure, vista.gamma = 0.0, 1.0
        montagem.sequencer_colorspace_settings.name = 'sRGB'

        editor = montagem.sequence_editor_create()
        faixas = editor.strips if hasattr(editor, "strips") else editor.sequences   # nome antigo: sequences
        ida = faixas.new_movie(name="ida", filepath=caminho, channel=1, frame_start=1)
        # a volta começa em cima do último quadro da ida (igual ao seu primeiro): a virada não se repete
        volta = faixas.new_movie(name="volta", filepath=caminho, channel=2, frame_start=quadros)
        volta.use_reverse_frames = True
        for faixa in (ida, volta):
            if faixa.frame_duration != quadros:
                raise RuntimeError(f"o vídeo de ida foi lido com {faixa.frame_duration} quadros, não {quadros}")
        montagem.frame_start, montagem.frame_end = 1, malha_logica.quadros_video(quadros)
        # o tamanho é o do próprio arquivo, não o da cena (a cena base pode recortar a borda do render)
        largura, altura = ida.elements[0].orig_width, ida.elements[0].orig_height
        if not (largura and altura):
            raise RuntimeError("não deu para ler o tamanho do vídeo de ida")
        r.resolution_x, r.resolution_y, r.resolution_percentage = largura, altura, 100

        imagem = r.image_settings
        if hasattr(imagem, "media_type"):
            imagem.media_type = 'VIDEO'
        imagem.file_format = 'FFMPEG'
        imagem.color_mode = 'RGB'
        r.ffmpeg.format = 'MPEG4'
        r.ffmpeg.codec = 'H264'
        r.ffmpeg.constant_rate_factor = 'HIGH'
        r.ffmpeg.audio_codec = 'NONE'
        r.use_file_extension = True
        r.filepath = temporario
        print(">>> Ida e volta: emendando o vídeo (sem renderizar de novo)", flush=True)
        bpy.ops.render.render(animation=True, scene=montagem.name)
        if not os.path.getsize(temporario):
            raise RuntimeError("o vídeo emendado saiu vazio")
        bpy.data.scenes.remove(montagem)   # solta o arquivo da ida antes da troca (Windows)
        montagem = None
        os.replace(temporario, caminho)
    except Exception as e:
        print(f"Aviso: não deu para emendar a volta; o vídeo ficou só com a ida: {e}", flush=True)
        return False
    finally:
        if montagem is not None:
            try:
                bpy.data.scenes.remove(montagem)
            except Exception:
                pass
        try:
            os.remove(temporario)   # só sobra quando falhou
        except OSError:
            pass
    total = malha_logica.quadros_video(quadros)
    print(f">>> Ida e volta: {total} quadros ({total / fps:.1f} s), emenda em {time.monotonic() - inicio:.1f} s", flush=True)
    return True


def _gravar_video(scene, caminho, quadros, fps):
    """Renderiza os quadros no MP4, com o progresso (PTM_QUADRO)."""
    scene.render.use_file_extension = True
    scene.render.filepath = caminho

    feitos, inicio = [0], time.monotonic()
    def quadro_gravado(*args):
        feitos[0] += 1
        print(f"PTM_QUADRO {feitos[0]} {quadros}", flush=True)

    lista = getattr(bpy.app.handlers, "render_write", None)
    if lista is not None:
        lista.append(quadro_gravado)
    print("PTM_ETAPA animacao", flush=True)
    print(f">>> Animação de câmera: {quadros} quadros a {fps} fps", flush=True)
    try:
        bpy.ops.render.render(animation=True)
    finally:
        if lista is not None and quadro_gravado in lista:
            lista.remove(quadro_gravado)
    total = time.monotonic() - inicio
    print(f">>> Vídeo: {total:.1f} s no total, {total / quadros:.2f} s por quadro", flush=True)
    print(f"Vídeo salvo em: {caminho}", flush=True)


def salvar_capa_video(scene, caminho_video, quadros):
    """Capa do vídeo para a galeria: o quadro do meio, renderizado com as mesmas configurações e
    gravado ao lado (<vídeo>_capa.jpg). Se falhar, o vídeo continua valendo (a galeria usa a
    primeira imagem do render)."""
    capa = os.path.splitext(caminho_video)[0] + "_capa.jpg"
    try:
        if os.path.exists(capa):
            os.remove(capa)
        imagem = scene.render.image_settings
        if hasattr(imagem, "media_type"):
            imagem.media_type = 'IMAGE'
        imagem.file_format = 'JPEG'
        imagem.color_mode = 'RGB'
        imagem.quality = 90
        scene.frame_set((quadros + 1) // 2)
        scene.render.filepath = capa
        bpy.ops.render.render(write_still=True)
    except Exception as e:
        print(f"Aviso: não deu para gravar a capa do vídeo: {e}", flush=True)
        return None
    return capa


def _freestyle_ligado(scene):
    """O Freestyle (contornos) faz o Cycles renderizar cada câmera numa 2ª passada."""
    try:
        if not getattr(scene.render, "use_freestyle", False):
            return False
        camadas = list(getattr(scene, "view_layers", []) or [])
        return not camadas or any(getattr(c, "use_freestyle", True) for c in camadas)
    except Exception:
        return False


# passada atual da câmera ('principal' ou 'freestyle') e o último texto do render_stats
_estado_render = {"passada": "principal", "ultimo": None}
_RE_SAMPLE_STATS = re.compile(r"\bSample (\d+)\s*/\s*(\d+)")
_RE_RESTANTE_STATS = re.compile(r"Remaining:\s*(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)")


def _ptm_render_init(*args):
    """Handler render_init: começo do render de uma câmera."""
    try:
        _estado_render.update(passada="principal", ultimo=None)
        print("PTM_RENDER_INICIO", flush=True)
    except Exception:
        pass


def _ptm_render_post(*args):
    """Handler render_post: fim do render do quadro (para o log)."""
    try:
        print("PTM_RENDER_POS", flush=True)
    except Exception:
        pass


def _ptm_render_complete(*args):
    """Handler render_complete: o render da câmera terminou (a imagem já foi gravada)."""
    try:
        print("PTM_RENDER_FIM", flush=True)
    except Exception:
        pass


def _ptm_render_stats(*args):
    """Handler render_stats: as samples do Cycles viram PTM_SAMPLES (atuais, totais, passada e o
    'Remaining' em segundos); o texto vai também como PTM_STATS (sem repetir o mesmo texto)."""
    try:
        texto = next((a for a in args if isinstance(a, str)), "")
        texto = " ".join(texto.split())
        if not texto or texto == _estado_render["ultimo"]:
            return
        _estado_render["ultimo"] = texto
        if "Freestyle" in texto and _estado_render["passada"] != "freestyle":
            _estado_render["passada"] = "freestyle"
            print("PTM_PASSADA freestyle", flush=True)
        m = _RE_SAMPLE_STATS.search(texto)
        if m:
            linha = f"PTM_SAMPLES {int(m.group(1))} {int(m.group(2))} {_estado_render['passada']}"
            r = _RE_RESTANTE_STATS.search(texto)
            if r:
                seg = int(r.group(1) or 0) * 3600 + int(r.group(2)) * 60 + float(r.group(3))
                linha += f" {seg:.2f}"
            print(linha, flush=True)
        print(f"PTM_STATS {texto}", flush=True)
    except Exception:
        pass


_HANDLERS_RENDER = [("render_init", _ptm_render_init), ("render_stats", _ptm_render_stats),
                    ("render_post", _ptm_render_post), ("render_complete", _ptm_render_complete)]

# ==============================================================================
# 4. FUNÇÃO PRINCIPAL (ORQUESTRADOR)
# ==============================================================================

def processar_svg_no_blender(
    caminho_svg, 
    pasta_saida_renders, 
    caminho_blend="", 
    renderizar=True, 
    usar_textura=True, 
    cycles_samples=128, 
    usar_verniz=False, 
    caminho_modelo_resina="",
    cameras_para_renderizar=None,
    opcoes_malha=None
):
    opcoes_malha = malha_logica.normalizar(opcoes_malha)
    marcar_etapa("estudio", "Abrindo o estúdio base")
    carregar_estudio_e_hdri(caminho_blend)
    objetos_base = estudio.objetos_da_cena()
    marcar_etapa("svg", "Lendo e importando o SVG")
    info_svg = {}
    caminho_temp, dados_extraidos, imagens_disponiveis = analisar_e_preparar_svg(caminho_svg, info_svg)
    if not caminho_temp: return

    try:
        objetos_importados = importar_e_converter_svg(caminho_temp, opcoes_malha)
        elementos_mapeados = mapear_e_ordenar_elementos(objetos_importados, dados_extraidos)
        if info_svg.get('imagens_da_pasta'):
            avisar_quantidade_adesivos(elementos_mapeados, imagens_disponiveis)
        marcar_etapa("materiais", "Aplicando materiais, texturas e extrusões")
        suporte_dos_objetos = aplicar_materiais_e_empilhar(elementos_mapeados, imagens_disponiveis, usar_verniz,usar_textura, opcoes_malha)
    finally:
        apagar_imagens_extraidas(imagens_disponiveis)
    marcar_etapa("montagem", "Montando o troféu (corpo, costas e resina)")
    pecas_corpo = erguer_corpo_principal_do_trofeu(elementos_mapeados, suporte_dos_objetos)
    processar_mdf_costas(elementos_mapeados, pecas_corpo, suporte_dos_objetos)
    processar_resina_3d(elementos_mapeados, suporte_dos_objetos, caminho_modelo_resina, objetos_importados)

    marcar_etapa("cameras", "Posicionando as câmeras")
    escalar_para_altura_de_referencia(objetos_importados, opcoes_malha)
    cameras_filtradas = configurar_cameras(objetos_importados, cameras_para_renderizar, opcoes_malha)
    estudio.montar(opcoes_malha["estudio"], objetos_importados, objetos_base)   # 'cena': não faz nada

    if renderizar and pasta_saida_renders and cameras_filtradas:
        marcar_etapa("render", "Renderizando as câmeras")
        renderizar_cena(cameras_filtradas, pasta_saida_renders, cycles_samples)
        if malha_logica.quadros_animacao(opcoes_malha):
            estudio.garantir_referencia(bpy.context.scene, opcoes_malha["animacao_previa"])
        estudio.animar(bpy.data.objects.get(NOME_CAMERA_ANIMACAO), malha_logica.quadros_animacao(opcoes_malha),
                       opcoes_malha["animacao_previa"])
        renderizar_animacao(pasta_saida_renders, opcoes_malha)   # não faz nada com a opção desligada
    else:
        print(">>> Modo interativo ativo ou nenhuma câmera válida foi selecionada.", flush=True)
    marcar_etapa("final", "Finalizando")
    print("PTM_FIM", flush=True)

if __name__ == "__main__":
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
        caminho_svg = argv[0] if len(argv) > 0 else ""
        pasta_saida = argv[1] if len(argv) > 1 else ""
        caminho_blend = argv[2] if len(argv) > 2 else ""
        
        renderizar_automaticamente = True
        if len(argv) > 3: renderizar_automaticamente = argv[3].strip().lower() in ['true', '1', 'yes']
            
        usar_textura = True
        if len(argv) > 4: usar_textura = argv[4].strip().lower() in ['true', '1', 'yes']
            
        cycles_samples = 128
        if len(argv) > 5:
            try: cycles_samples = int(argv[5])
            except: cycles_samples = 128
            
        usar_verniz = True
        if len(argv) > 6: usar_verniz = argv[6].strip().lower() in ['true', '1', 'yes']
            
        caminho_modelo_resina = ""
        if len(argv) > 7: caminho_modelo_resina = argv[7]

        cameras_para_renderizar = None
        if len(argv) > 8 and argv[8].strip():
            cameras_para_renderizar = argv[8]

        opcoes_malha = malha_logica.de_texto(argv[9]) if len(argv) > 9 else malha_logica.normalizar()

        processar_svg_no_blender(
            caminho_svg, 
            pasta_saida, 
            caminho_blend, 
            renderizar_automaticamente, 
            usar_textura, 
            cycles_samples, 
            usar_verniz, 
            caminho_modelo_resina,
            cameras_para_renderizar,
            opcoes_malha
        )