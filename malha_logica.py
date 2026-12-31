"""Lógica pura (sem bpy) do tratamento de malha: opções, limites e decisões.

O blender_engine.py usa estas funções com bmesh; aqui fica o que dá para testar fora do Blender:
valores padrão, limites (clamp), texto passado ao Blender, quanto de bevel/merge cada peça aguenta
e quais arestas recebem bevel.
"""
import base64
import colorsys
import hashlib
import math
import os
import re
from urllib.parse import unquote

def caminho_imagem_svg(pasta_imagens, href):
    """Arquivo da pasta _Images citado no href. O SVG usa "\\" (Windows), que o basename do Linux não separa.
    O nome literal tem prioridade; %20 e afins só são decodificados se ele não existir."""
    def na_pasta(texto):
        return os.path.join(pasta_imagens, texto.replace("\\", "/").rsplit("/", 1)[-1])

    literal = na_pasta(href)
    if not os.path.exists(literal):
        decodificado = na_pasta(unquote(href))
        if os.path.exists(decodificado):
            return decodificado
    return literal


PREFIXO_PASTA_EMBUTIDAS = "ptm_adesivos_"   # pasta temporária das imagens embutidas no SVG
MAX_BYTES_EMBUTIDA = 64 * 1024 * 1024
_ASSINATURAS = {"png": (b"\x89PNG\r\n\x1a\n", ".png"), "jpeg": (b"\xff\xd8\xff", ".jpg"),
                "jpg": (b"\xff\xd8\xff", ".jpg")}


def extrair_imagem_embutida(href, pasta):
    """Grava em `pasta` a imagem de um href "data:image/...;base64,". Devolve (caminho, erro).
    Só PNG/JPEG de verdade (assinatura conferida) e até MAX_BYTES_EMBUTIDA. Com erro, o caminho não
    existe, mas continua ocupando a posição da imagem na lista. O nome vem só do conteúdo (imagens
    iguais dão o mesmo caminho), nunca do SVG."""
    nome = "embutida_" + hashlib.sha1(href.encode("utf-8")).hexdigest()[:16]
    invalida = os.path.join(pasta, nome + "_invalida.png")
    cabecalho, _, texto = href.partition(",")
    partes = cabecalho.strip().lower().split(";")
    formato = partes[0].removeprefix("data:image/")
    if formato not in _ASSINATURAS or "base64" not in partes[1:]:
        return invalida, "só PNG ou JPEG em base64"
    limite = f"maior que {MAX_BYTES_EMBUTIDA // (1024 * 1024)} MB"
    if len(texto) > MAX_BYTES_EMBUTIDA * 3 // 2:   # folga para quebras de linha
        return invalida, limite
    try:
        dados = base64.b64decode("".join(unquote(texto).split()), validate=True)
    except ValueError:
        return invalida, "base64 inválido"
    if len(dados) > MAX_BYTES_EMBUTIDA:
        return invalida, limite
    assinatura, extensao = _ASSINATURAS[formato]
    if not dados.startswith(assinatura):
        return invalida, "o conteúdo não é PNG/JPEG"
    caminho = os.path.join(pasta, nome + extensao)
    with open(caminho, "wb") as arquivo:
        arquivo.write(dados)
    return caminho, ""


def eh_imagem_extraida(caminho):
    return os.path.basename(os.path.dirname(caminho)).startswith(PREFIXO_PASTA_EMBUTIDAS)


def ordem_natural(nome):
    """Chave de ordenação: ImgID2 antes de ImgID10; o nome inteiro desempata."""
    partes = re.split(r"(\d+)", nome)
    return [int(p) if i % 2 else p.lower() for i, p in enumerate(partes)], nome


# Valores padrão e limites (mínimo, máximo). Larguras e distâncias em milímetros, ângulos em graus.
PADROES = {
    "tratar": False,           # DESLIGADO por padrão; liga o tratamento inteiro (limpeza, dissolve, bevel, normais)
    "merge_mm": 0.01,          # merge by distance
    "dissolve": True,          # dissolve limitado
    "dissolve_graus": 5.0,
    "arredondar": False,       # "Arredondar bordas da base" (bevel leve): DESLIGADO por padrão e INDEPENDENTE de "tratar"
    "bevel_mm": 0.5,
    "bevel_segmentos": 5,
    "bevel_bordas": "ambos",   # topo | base | ambos
    "bevel_pecas": "base",     # base (só a peça de base) | todas
    "suavizar": True,          # sombreamento suave só nas partes curvas + Weighted Normal
    "suavizar_graus": 30.0,
    "resolucao_curva": 24,     # resolução (pontos por trecho) das curvas do SVG; nunca abaixo da do importador
    "desfoque": True,          # desfoque de fundo (DOF) nas câmeras: LIGADO por padrão; desligado => dof.use_dof = False
    "abertura_fstop": 2.8,     # câmeras com desfoque de fundo (DOF): abertura f/N (menor = mais desfoque)
    "escala_referencia": True, # renderiza o troféu normalizado para a altura de referência (só o render; o modelo real não muda)
    "altura_referencia_cm": 20.0,  # altura de referência (cm) usada quando a escala de referência está ligada
    "animacao": False,         # vídeo MP4 com a câmera em arco (direita -> esquerda), depois das imagens
    "animacao_duracao_s": 4.0,
    "animacao_fps": 30,
    "animacao_previa": True,   # vídeo em prévia rápida (EEVEE, baixa resolução); só vale com "animacao" ligada
    "animacao_ida_volta": True,  # emenda a ida ao contrário no mesmo MP4 (a volta não é renderizada)
    "estudio": "escuro",       # estúdio automático (estudio.py): escuro | escuro_quente | cena (a cena .blend, como antes)
}
# Prévia rápida: 4:5 como as imagens e com lados pares (o H.264 não aceita 540x675)
PREVIA_RESOLUCAO = (544, 680)
PREVIA_SAMPLES = 16
LIMITES = {
    "altura_referencia_cm": (5.0, 200.0),
    "merge_mm": (0.0, 0.5),
    "dissolve_graus": (0.0, 20.0),
    "bevel_mm": (0.0, 2.0),
    "bevel_segmentos": (1, 12),
    "suavizar_graus": (5.0, 80.0),
    "resolucao_curva": (4, 64),
    "abertura_fstop": (0.1, 32.0),
    "animacao_duracao_s": (1.0, 30.0),
    "animacao_fps": (12, 60),
}
OPCOES_BORDAS = ("topo", "base", "ambos")
OPCOES_PECAS = ("base", "todas")
# valor salvo -> nome nas telas (a web repete os mesmos nomes no index.html)
ESTUDIOS = {"escuro": "Escuro (padrão)", "escuro_quente": "Escuro quente", "cena": "Cena do Blender (como antes)"}
BEVEL_MIN_MM = 0.05            # abaixo disso o bevel não vale a pena (peça muito fina): pula
FRACAO_ESPESSURA_MERGE = 0.1   # o merge nunca passa de 10% da espessura da peça
FRACAO_ESPESSURA_BEVEL = 0.4   # bevel de um lado: <= 40% da parede (ambos os lados: 2 x 40% < 100%)
LIMITE_NGON_BEAUTY = 64        # n-gons maiores usam ear clip (beauty é lento)

# Contorno do adesivo: o PathDraw grava CMYK 0,100,0,0 e o Corel exporta um hex que varia com o perfil
# (#ec008c, #e6007e, #ff00ff...). Essa família magenta vira o hex canônico '#ec268f' (Adesivo_Padrao).
COR_ADESIVO_HEX = '#ec268f'
ADESIVO_MATIZ = (295.0, 345.0)   # graus; #ff00ff=300, #e6007e=321, #ec008c=326, #ec268f=328
ADESIVO_SAT_MIN = 0.70           # fora: rosas claros como #f7adaf (0.29)
ADESIVO_VAL_MIN = 0.85           # fora: tons escuros
# Fora do matiz: #ed3237 (358), #f7adaf (359), #9d98ca (245), #3e4095 (238) não colidem.


def eh_magenta_adesivo(cor):
    """True se o hex (#rrggbb, já normalizado) é o magenta do adesivo ou um CMYK 0,100,0,0 convertido."""
    if not isinstance(cor, str) or not re.fullmatch(r'#[0-9a-f]{6}', cor):
        return False
    r, g, b = (int(cor[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return ADESIVO_MATIZ[0] <= h * 360.0 <= ADESIVO_MATIZ[1] and s >= ADESIVO_SAT_MIN and v >= ADESIVO_VAL_MIN


def canonizar_cor_contorno(cor):
    """Cor de contorno já normalizada -> a chave da tabela de materiais. Só o magenta do adesivo muda."""
    return COR_ADESIVO_HEX if eh_magenta_adesivo(cor) else cor


_BOOLS = ("tratar", "dissolve", "arredondar", "suavizar", "desfoque", "escala_referencia", "animacao", "animacao_previa",
          "animacao_ida_volta")


def quadros_video(quadros):
    """Quadros do MP4 de ida e volta: o da virada não se repete (120 -> 239)."""
    return 2 * quadros - 1


def quadros_animacao(opcoes=None):
    """Quantidade de quadros RENDERIZADOS (a ida: duração x FPS); 0 com a animação desligada."""
    op = normalizar(opcoes)
    if not op["animacao"]:
        return 0
    return max(2, int(round(op["animacao_duracao_s"] * op["animacao_fps"])))


def angulos_arco(quadros, inicio, fim):
    """Ângulo de cada quadro, de 'inicio' a 'fim', com ease in/out (smoothstep).
    O primeiro e o último são exatamente 'inicio' e 'fim'."""
    n = max(2, int(quadros))
    angulos = []
    for i in range(n):
        t = i / (n - 1)
        angulos.append(inicio + (fim - inicio) * (t * t * (3.0 - 2.0 * t)))
    angulos[-1] = fim
    return angulos


def _num(valor, padrao, minimo, maximo, tipo=float):
    try:
        v = tipo(float(str(valor).replace(",", ".")))
    except (TypeError, ValueError):
        return padrao
    if v != v or v in (float("inf"), float("-inf")):
        return padrao
    return max(minimo, min(maximo, v))


def _bool(valor, padrao):
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return padrao
    t = str(valor).strip().lower()
    if t in ("1", "true", "sim", "yes", "on"):
        return True
    if t in ("0", "false", "nao", "não", "no", "off"):
        return False
    return padrao


def normalizar(dados=None):
    """Dicionário completo e válido (o que faltar ou vier errado volta ao padrão; números ficam nos limites)."""
    if not isinstance(dados, dict):
        dados = {}
    r = {}
    for k, padrao in PADROES.items():
        v = dados.get(k, padrao)
        if k in _BOOLS:
            r[k] = _bool(v, padrao)
        elif k == "bevel_bordas":
            r[k] = str(v).strip().lower() if str(v).strip().lower() in OPCOES_BORDAS else padrao
        elif k == "bevel_pecas":
            r[k] = str(v).strip().lower() if str(v).strip().lower() in OPCOES_PECAS else padrao
        elif k == "estudio":
            r[k] = str(v).strip().lower() if str(v).strip().lower() in ESTUDIOS else padrao
        else:
            mn, mx = LIMITES[k]
            tipo = int if isinstance(padrao, int) and not isinstance(padrao, bool) else float
            r[k] = _num(v, padrao, mn, mx, tipo)
    return r


def para_texto(dados=None):
    """Texto 'chave=valor;chave=valor' (um só argumento da linha de comando do Blender)."""
    n = normalizar(dados)
    return ";".join(f"{k}={int(v) if isinstance(v, bool) else v}" for k, v in n.items())


def de_texto(texto):
    dados = {}
    for parte in str(texto or "").split(";"):
        if "=" in parte:
            k, v = parte.split("=", 1)
            dados[k.strip()] = v.strip()
    return normalizar(dados)


def limitar_merge_m(merge_mm, espessura_m):
    """Distância do merge em metros, sem passar de 10% da espessura (senão uma peça de 0,1 mm colapsa)."""
    m = merge_mm / 1000.0
    if espessura_m and espessura_m > 0:
        m = min(m, espessura_m * FRACAO_ESPESSURA_MERGE)
    return max(0.0, m)


def bordas_ativas(bordas):
    """(topo, base) conforme a opção."""
    return bordas in ("topo", "ambos"), bordas in ("base", "ambos")


def largura_bevel_m(largura_mm, espessura_m, bordas="ambos"):
    """Largura do bevel em metros, limitada pela parede (0 = não fazer bevel).
    Com topo e base juntos, cada bevel pega no máximo 40% da parede (sobra reto no meio)."""
    if largura_mm <= 0 or espessura_m <= 0:
        return 0.0
    topo, base = bordas_ativas(bordas)
    if not (topo or base):
        return 0.0
    fracao = FRACAO_ESPESSURA_BEVEL if (topo and base) else FRACAO_ESPESSURA_BEVEL * 2
    w = min(largura_mm / 1000.0, espessura_m * fracao)
    return w if w * 1000.0 >= BEVEL_MIN_MM else 0.0


def peca_recebe_bevel(tipo_material, bordas_pecas):
    if bordas_pecas == "todas":
        return True
    return tipo_material in ("BASE", "BASE_FINA")


def classificar_aresta(nz1, nz2, z1, z2, z_min, z_max, tol_z, cos_tampa=0.98, max_nz_parede=0.2):
    """'topo', 'base' ou None para uma aresta entre duas faces (nz = componente Z da normal de cada uma,
    z1/z2 = Z dos extremos da aresta). Vale só a aresta entre uma tampa plana (|nz| ~ 1) e uma parede
    (|nz| ~ 0) que esteja no plano do topo ou da base. Não depende da orientação das normais."""
    a1, a2 = abs(nz1), abs(nz2)
    cap_parede = (a1 >= cos_tampa and a2 <= max_nz_parede) or (a2 >= cos_tampa and a1 <= max_nz_parede)
    if not cap_parede:
        return None
    if abs(z1 - z_min) <= tol_z and abs(z2 - z_min) <= tol_z:
        return "base"
    if abs(z1 - z_max) <= tol_z and abs(z2 - z_max) <= tol_z:
        return "topo"
    return None


def aresta_recebe_bevel(classe, bordas):
    topo, base = bordas_ativas(bordas)
    return (classe == "topo" and topo) or (classe == "base" and base)


def espessura_efetiva(z_min, z_max, nominal_m):
    """Espessura real da malha (extensão em Z). A nominal (regra do material) só vale se a malha for plana:
    se o objeto tinha escala diferente de 1 na extrusão, a real difere da nominal."""
    real = z_max - z_min
    return real if real > 1e-9 else nominal_m


def selecionar_arestas_bevel(arestas, bordas, z_min, z_max, tol_z):
    """arestas = lista de (nz1, nz2, z1, z2) de arestas com 2 faces. Retorna lista de bool (recebe bevel).
    1ª passada: critério estrito (tampa plana x parede). Se nenhuma servir, 2ª passada mais frouxa
    (inclinação até ~45°), para não deixar a peça sem bevel por causa de normais imprecisas."""
    def passada(cos_tampa, max_nz_parede):
        return [aresta_recebe_bevel(classificar_aresta(a, b, z1, z2, z_min, z_max, tol_z, cos_tampa, max_nz_parede),
                                    bordas) for (a, b, z1, z2) in arestas]
    res = passada(0.98, 0.2)
    if not any(res):
        res = passada(0.7, 0.7)
    return res


def angulo_minimo_triangulo(p1, p2, p3):
    """Menor ângulo interno (graus) de um triângulo 2D/3D; perto de 0 = triângulo fino e longo."""
    def d(a, b):
        return math.dist(a, b)
    a, b, c = d(p2, p3), d(p1, p3), d(p1, p2)
    if min(a, b, c) <= 0:
        return 0.0
    def ang(x, y, z):  # ângulo oposto ao lado x
        v = (y * y + z * z - x * x) / (2 * y * z)
        return math.degrees(math.acos(max(-1.0, min(1.0, v))))
    return min(ang(a, b, c), ang(b, a, c), ang(c, a, b))


def fator_escala_referencia(altura_atual_m, opcoes=None):
    """Fator uniforme para o troféu ficar com a altura de referência no render (1.0 = não escala).
    Só vale com 'escala_referencia' ligada e altura atual válida (> 0)."""
    op = normalizar(opcoes)
    if not op["escala_referencia"]:
        return 1.0
    try:
        h = float(altura_atual_m)
    except (TypeError, ValueError):
        return 1.0
    if not (h > 1e-9) or h == float("inf"):
        return 1.0
    return (op["altura_referencia_cm"] / 100.0) / h


def cor_valor_maximo(r, g, b, a=1.0):
    """Cor do ACRÍLICO com HSV Value = 1: mantém matiz e saturação e leva o brilho ao máximo.
    Preto/cinza (saturação 0) vira branco. Retorna (r, g, b, a)."""
    h, s, _v = colorsys.rgb_to_hsv(max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)))
    r2, g2, b2 = colorsys.hsv_to_rgb(h, s, 1.0)
    return (r2, g2, b2, a)


# --- Transparência: acrílico cristal (pelo contorno) e opacidade do SVG ---

# Tipos de corpo em que a opacidade do SVG muda a aparência (adesivo, resina, gravado e plotter não)
TIPOS_COM_OPACIDADE = ('ACRILICO', 'MDF', 'MDF_COSTAS', 'BASE', 'BASE_FINA')


def _estilo(elemento):
    pares = (p.partition(':') for p in elemento.get('style', '').split(';'))
    return {chave.strip().lower(): valor.replace('!important', '').strip() for chave, _, valor in pares if chave.strip()}


def _numero_opacidade(texto):
    """'0.25' ou '25%' -> 0.25 (limitado a 0..1); None se não for um número."""
    texto = texto.strip()
    try:
        valor = float(texto[:-1]) / 100 if texto.endswith('%') else float(texto)
    except ValueError:
        return None
    return max(0.0, min(1.0, valor)) if math.isfinite(valor) else None


def ler_opacidade(elemento, pais):
    """Opacidade do preenchimento como o SVG a desenha: 'opacity' do elemento e de cada grupo pai se
    multiplicam; 'fill-opacity' é herdada (vale a mais próxima). O style vale mais que o atributo.
    pais = {filho: pai}. Devolve (opacidade 0..1, [textos inválidos ignorados])."""
    total, do_fill, invalidos = 1.0, None, []
    no = elemento
    while no is not None:
        estilo = _estilo(no)
        for nome in ('opacity', 'fill-opacity'):
            texto = estilo.get(nome, no.get(nome))
            if texto is None or texto.strip().lower() in ('', 'inherit') or (nome == 'fill-opacity' and do_fill is not None):
                continue
            valor = _numero_opacidade(texto)
            if valor is None:
                invalidos.append(f'{nome}="{texto}"')
            elif nome == 'opacity':
                total *= valor
            else:
                do_fill = valor
        no = pais.get(no)
    return total * (1.0 if do_fill is None else do_fill), invalidos


def motivo_transparencia(regra, opacidade):
    """'opacidade', 'contorno' ou None (peça opaca/espelhada, como a regra manda)."""
    if opacidade < 0.999 and regra.get('tipo') in TIPOS_COM_OPACIDADE:
        return 'opacidade'
    return 'contorno' if regra.get('cristal') else None


def parametros_cristal(cor_linear, opacidade):
    """Números do material cristal. cor_linear = (r, g, b) do preenchimento ou None (incolor);
    opacidade = a do SVG (1 = só o contorno cristal, sem camada de cor). A peça tem duas faces (frente e
    verso), então tom e camada opaca vão divididos entre elas."""
    camada = 0.0 if opacidade >= 0.999 else max(0.0, opacidade)
    tom = (1.0, 1.0, 1.0)
    if cor_linear is not None:
        viva = cor_valor_maximo(*cor_linear[:3])
        tom = tuple(1.0 - 0.5 * (1.0 - c) for c in viva[:3])     # leve tom da cor
        if max(cor_linear[:3]) - min(cor_linear[:3]) > 0.02:     # colorido: a cor se lê também no fundo escuro
            camada = max(camada, 0.12)
    return {
        'filtro': tuple(math.sqrt(c) for c in tom) + (1.0,),
        'camada': 1.0 - math.sqrt(1.0 - camada),
        'cor_camada': tuple(cor_linear[:3] if cor_linear is not None else (0.6, 0.6, 0.6)) + (1.0,),
        'cor_borda': tuple(0.8 * c for c in tom) + (1.0,),
    }


# --- Rotação do modelo de resina: segue o transform do desenho no SVG ---
# Matriz SVG (a, b, c, d, e, f): x' = a*x + c*y + e, y' = b*x + d*y + f. No SVG o Y aponta para baixo,
# então ângulo positivo = sentido HORÁRIO na tela.
_IDENTIDADE = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _multiplicar(m, n):
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    return (a*g + c*h, b*g + d*h, a*i + c*j, b*i + d*j, a*k + c*l + e, b*k + d*l + f)


def matriz_transform(texto):
    """Matriz de um atributo transform (matrix, translate, scale, rotate, skewX, skewY, em sequência).
    Funções desconhecidas ou com argumentos errados são ignoradas."""
    total = _IDENTIDADE
    for nome, args in re.findall(r'([A-Za-z]+)\s*\(([^)]*)\)', texto or ''):
        v = [float(n) for n in re.findall(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', args)]
        if nome == 'matrix' and len(v) == 6:
            m = tuple(v)
        elif nome == 'translate' and len(v) in (1, 2):
            m = (1.0, 0.0, 0.0, 1.0, v[0], v[1] if len(v) == 2 else 0.0)
        elif nome == 'scale' and len(v) in (1, 2):
            m = (v[0], 0.0, 0.0, v[-1], 0.0, 0.0)
        elif nome == 'rotate' and len(v) in (1, 3):
            cos, sen = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            m = (cos, sen, -sen, cos, 0.0, 0.0)
            if len(v) == 3:   # em torno de (cx, cy)
                m = _multiplicar(_multiplicar((1.0, 0.0, 0.0, 1.0, v[1], v[2]), m), (1.0, 0.0, 0.0, 1.0, -v[1], -v[2]))
        elif nome == 'skewX' and len(v) == 1:
            m = (1.0, 0.0, math.tan(math.radians(v[0])), 1.0, 0.0, 0.0)
        elif nome == 'skewY' and len(v) == 1:
            m = (1.0, math.tan(math.radians(v[0])), 0.0, 1.0, 0.0, 0.0)
        else:
            continue
        total = _multiplicar(total, m)
    return total


def rotacao_svg(transforms):
    """Rotação (graus, horário, em (-180, 180]) de um elemento, dados os transforms da raiz até ele.
    Espelhamento (determinante negativo) não conta como giro de 180°."""
    total = _IDENTIDADE
    for texto in transforms:
        total = _multiplicar(total, matriz_transform(texto))
    a, b, c, d = total[:4]
    graus = math.degrees(math.atan2(b, a))
    if a*d - b*c < 0 and abs(graus) > 90:
        graus -= math.copysign(180.0, graus)
    if abs(graus) < 0.01:
        return 0.0
    return 180.0 if graus <= -179.99 else graus


def rotacao_resina(eh_na_base, graus_svg, correcao_frente=0.0):
    """rotation_euler (XYZ, radianos) do modelo de resina: 90° em X (em pé) mais o giro do desenho.
    Na base gira em torno do Z do mundo (horário visto de cima = negativo); na chapa vertical gira no
    plano da chapa, em torno do Y do mundo (horário visto de frente = positivo)."""
    giro = math.radians(graus_svg)
    if eh_na_base:
        return (math.radians(90), 0.0, correcao_frente - giro)
    return (math.radians(90), giro, correcao_frente)


def caixa_orientada(pontos, graus_svg):
    """Caixa de pontos 2D (plano do desenho, "para cima" positivo) alinhada à rotação do SVG.
    Retorna (comprimento_u, comprimento_v, centro_x, centro_y)."""
    ang = math.radians(-graus_svg)
    cos, sen = math.cos(ang), math.sin(ang)
    us = [x*cos + y*sen for x, y in pontos]
    vs = [y*cos - x*sen for x, y in pontos]
    cu, cv = (max(us) + min(us)) / 2.0, (max(vs) + min(vs)) / 2.0
    return (max(us) - min(us), max(vs) - min(vs), cu*cos - cv*sen, cu*sen + cv*cos)
