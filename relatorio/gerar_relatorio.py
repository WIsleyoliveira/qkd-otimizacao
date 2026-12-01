"""
Gera o relatório em PDF do projeto (relatorio/relatorio_qkd.pdf).

    .venv/bin/python -m relatorio.gerar_relatorio

Todos os números, tabelas e gráficos são recalculados a partir de backend/model.py,
então o relatório é reprodutível. Edite o bloco CAPA abaixo com os dados da turma.
"""
from __future__ import annotations

import math
import os
import tempfile

os.environ.setdefault("QKD_DB_PATH", os.path.join(tempfile.mkdtemp(), "relatorio.db"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from backend import db, selftest
from backend.model import (PRESETS, Params, R_num, d2R_num, dR, find_optimum, grid_search, max_distance,
                           optimal_rate_at, sensitivity, simplified)
import sympy as sp

# ----------------------------------------------------------------------------- CAPA (edite aqui)
CAPA = {
    "titulo": "Intensidade ótima do laser em distribuição quântica de chaves",
    "subtitulo": "Otimização com Cálculo 1 do protocolo BB84 com estados-isca, validada com dados experimentais",
    "autores": "Wisley Oliveira",
    "disciplina": "Cálculo I — Projeto de Otimização (PBL)",
    "instituicao": "CESUPA",
    "professor": "Pedro Giroto",
    "data": "Novembro de 2026",
    "repositorio": "https://github.com/WIsleyoliveira/qkd-otimizacao",
}

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figuras")
BUILD = os.path.join(HERE, "build")
OUT = os.path.join(HERE, "relatorio_qkd.pdf")
os.makedirs(FIG, exist_ok=True)
os.makedirs(BUILD, exist_ok=True)

# ----------------------------------------------------------------------------- estilo
ACC = "#4b32d6"
ACC2 = "#0f9a9a"
GRAY = "#5d6479"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "mathtext.fontset": "dejavuserif", "font.size": 9,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25,
    "axes.edgecolor": "#888", "axes.titlesize": 9.5, "axes.titleweight": "bold", "legend.frameon": False,
    "savefig.dpi": 300, "figure.dpi": 100,
})

ttf = os.path.join(os.path.dirname(font_manager.findfont("DejaVu Sans")))
for name, file in [("Serif", "DejaVuSerif.ttf"), ("Serif-B", "DejaVuSerif-Bold.ttf"),
                   ("Serif-I", "DejaVuSerif-Italic.ttf"), ("Serif-BI", "DejaVuSerif-BoldItalic.ttf"),
                   ("Sans", "DejaVuSans.ttf"), ("Sans-B", "DejaVuSans-Bold.ttf"), ("Mono", "DejaVuSansMono.ttf")]:
    pdfmetrics.registerFont(TTFont(name, os.path.join(ttf, file)))
from reportlab.pdfbase.pdfmetrics import registerFontFamily
registerFontFamily("Serif", normal="Serif", bold="Serif-B", italic="Serif-I", boldItalic="Serif-BI")

S = {
    "body": ParagraphStyle("body", fontName="Serif", fontSize=9.6, leading=13.6, alignment=TA_JUSTIFY, spaceAfter=5),
    "h1": ParagraphStyle("h1", keepWithNext=1, fontName="Sans-B", fontSize=12.5, leading=16, spaceBefore=10, spaceAfter=5,
                         textColor=colors.HexColor(ACC)),
    "h2": ParagraphStyle("h2", keepWithNext=1, fontName="Sans-B", fontSize=10.3, leading=13, spaceBefore=7, spaceAfter=3),
    "cap": ParagraphStyle("cap", fontName="Serif-I", fontSize=8.3, leading=10.5, alignment=TA_CENTER,
                          textColor=colors.HexColor(GRAY), spaceBefore=2, spaceAfter=8),
    "cell": ParagraphStyle("cell", fontName="Serif", fontSize=8.2, leading=10),
    "cellb": ParagraphStyle("cellb", fontName="Sans-B", fontSize=7.9, leading=10),
    "bullet": ParagraphStyle("bullet", fontName="Serif", fontSize=9.6, leading=13.4, leftIndent=14,
                             bulletIndent=4, alignment=TA_JUSTIFY, spaceAfter=2),
    "ref": ParagraphStyle("ref", fontName="Serif", fontSize=8.6, leading=11.4, leftIndent=16, firstLineIndent=-16,
                          spaceAfter=3),
    "title": ParagraphStyle("title", fontName="Sans-B", fontSize=18, leading=23, alignment=TA_CENTER,
                            textColor=colors.HexColor("#161a2b")),
    "sub": ParagraphStyle("sub", fontName="Serif-I", fontSize=10.5, leading=14, alignment=TA_CENTER,
                          textColor=colors.HexColor(GRAY)),
    "meta": ParagraphStyle("meta", fontName="Sans", fontSize=8.8, leading=12.5, alignment=TA_CENTER),
    "abs": ParagraphStyle("abs", fontName="Serif", fontSize=9, leading=12.6, alignment=TA_JUSTIFY,
                          leftIndent=18, rightIndent=18),
}
WIDTH = A4[0] - 4.2 * cm

story = []
P = lambda t, s="body": story.append(Paragraph(t, S[s]))
H1 = lambda t: story.append(Paragraph(t, S["h1"]))
H2 = lambda t: story.append(Paragraph(t, S["h2"]))


def bullets(items):
    for it in items:
        story.append(Paragraph(it, S["bullet"], bulletText="•"))


def br(n=4):
    story.append(Spacer(1, n))


_eq_n = [0]


def eq(tex, number=True, size=11.5):
    """Renderiza uma equação com o mathtext do matplotlib e insere centralizada, numerada."""
    _eq_n[0] += 1
    path = os.path.join(BUILD, f"eq{_eq_n[0]:02d}.png")
    fig = plt.figure(figsize=(0.01, 0.01))
    fig.text(0, 0, f"${tex}$", fontsize=size)
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.03, transparent=True)
    plt.close(fig)
    from PIL import Image as PILImage
    w, h = PILImage.open(path).size
    img = Image(path, width=w / 300 * 72, height=h / 300 * 72)
    num = Paragraph(f"({_eq_n[0]})", S["cell"]) if number else ""
    t = Table([["", img, num]], colWidths=[1.2 * cm, WIDTH - 2.4 * cm, 1.2 * cm])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("ALIGN", (2, 0), (2, 0), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story.append(t)
    return _eq_n[0]


_fig_n = [0]


def figure(path, caption, width=WIDTH, aspect=None):
    _fig_n[0] += 1
    from PIL import Image as PILImage
    w, h = PILImage.open(path).size
    height = width * (h / w if aspect is None else aspect)
    story.append(KeepTogether([Image(path, width=width, height=height),
                               Paragraph(f"<b>Figura {_fig_n[0]}.</b> {caption}", S["cap"])]))
    return _fig_n[0]


_tab_n = [0]


def table(rows, caption, col_widths=None, header=True, align_right_from=1, heading=None):
    _tab_n[0] += 1
    data = [[Paragraph(str(c), S["cellb" if (header and i == 0) else "cell"]) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=col_widths, hAlign="CENTER", repeatRows=1 if header else 0)
    st = [("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.HexColor("#161a2b")),
          ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.HexColor("#161a2b")),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
    if header:
        st += [("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#161a2b")),
               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeaff"))]
    for i in range(1 + header, len(rows), 2):
        st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f6f7fb")))
    t.setStyle(TableStyle(st))
    head = [Paragraph(heading, S["h2"])] if heading else []
    story.append(KeepTogether(head + [Paragraph(f"<b>Tabela {_tab_n[0]}.</b> {caption}", S["cap"]), t, Spacer(1, 8)]))
    return _tab_n[0]


def br_num(x, d=4):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def sci(x, d=2):
    if x == 0:
        return "0"
    e = int(math.floor(math.log10(abs(x))))
    m = x / 10 ** e
    return f"{br_num(m, d)}×10<super>{e}</super>"


# ============================================================================= CÁLCULOS
GYSp = PRESETS["GYS"]["params"]
KTHp = PRESETS["KTH"]["params"]
LIT = PRESETS["GYS"]["literatura"]
gys = Params(**GYSp)
kth = Params(**KTHp)
Lmax_g, Lmax_k = max_distance(gys), max_distance(kth)
o50 = find_optimum(Params(**{**GYSp, "L": 50}))
p50 = Params(**{**GYSp, "L": 50})
sens50 = sensitivity(p50, o50.mu_star)
simp0 = simplified(Params(**{**GYSp, "L": 0}))
simp_f1 = simplified(Params(**{**GYSp, "f": 1.0}))
A0, B0 = simp0["A"], simp0["B"]
mu0_zero = math.log(A0 / B0)
g50, _ = grid_search(p50)
rep_g = PRESETS["GYS"]["rep_rate_mhz"] * 1e6
alpha_pct = GYSp["alpha"] * math.log(10) / 10 * 100

# distância máxima com ≥1 kbps a 2 MHz e a 1 GHz
def L_meta(rate_hz, meta_bps=1000.0):
    lo, hi = 0.0, Lmax_g
    for _ in range(60):
        mid = (lo + hi) / 2
        if optimal_rate_at(mid, gys)[1] * rate_hz >= meta_bps:
            lo = mid
        else:
            hi = mid
    return lo

L_meta_2M = L_meta(rep_g)
L_meta_1G = L_meta(1e9)

tests = selftest.run_all() if (db.init() or True) else []

# ============================================================================= FIGURAS
def fig_curvas():
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.7))
    mus = np.linspace(0.001, 2, 600)
    cols = [ACC, "#7a63f0", ACC2, "#d27a00"]
    for c, Lk in zip(cols, (0, 25, 50, 100)):
        p = Params(**{**GYSp, "L": Lk})
        o = find_optimum(p)
        r = np.array([R_num(m, p) for m in mus]) / o.R_star
        axs[0].plot(mus, r, color=c, lw=1.6, label=f"L = {Lk} km")
        axs[0].plot(o.mu_star, 1, "o", color=c, ms=4.5, mec="white", mew=.8)
    axs[0].axhline(0, color="#444", lw=.7)
    axs[0].set_ylim(-2.2, 1.25)
    axs[0].set_xlabel("μ (fótons por pulso)")
    axs[0].set_ylabel("R(μ) / R(μ*)")
    axs[0].set_title("(a) Taxa normalizada — GYS")
    axs[0].legend(fontsize=7.5, loc="lower left")
    # (b) modelo simplificado: interseção gráfica
    g = (1 - mus) * np.exp(-mus)
    axs[1].plot(mus, g, color=ACC, lw=1.6, label="g(μ) = (1−μ)e$^{-μ}$")
    axs[1].axhline(B0 / A0, color=ACC2, lw=1.4, ls="--", label=f"B/A = {B0 / A0:.3f}")
    axs[1].plot(simp0["mu_star"], B0 / A0, "o", color="#d27a00", ms=6, mec="white", zorder=5,
                label=f"μ* = 1 − W(eB/A) = {simp0['mu_star']:.3f}")
    axs[1].set_xlabel("μ")
    axs[1].set_title("(b) Ponto crítico do modelo simplificado")
    axs[1].legend(fontsize=7.5)
    fig.tight_layout()
    p = os.path.join(FIG, "fig_curvas.png")
    fig.savefig(p)
    plt.close(fig)
    return p


def fig_distancia():
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.8))
    for name, base, c, Lm in (("GYS", gys, ACC, Lmax_g), ("KTH", kth, ACC2, Lmax_k)):
        Ls = np.linspace(0, Lm * 0.999, 160)
        res = [optimal_rate_at(x, base) for x in Ls]
        axs[0].semilogy(Ls, [r[1] for r in res], color=c, lw=1.7, label=f"{name} (L$_{{max}}$ = {Lm:.1f} km)")
        axs[1].plot(Ls, [r[0] for r in res], color=c, lw=1.7, label=f"{name} — modelo completo")
        simp = [simplified(Params(**{**base.__dict__, "L": x})).get("mu_star", np.nan) for x in Ls]
        axs[1].plot(Ls, simp, color=c, lw=1.1, ls=":", label=f"{name} — Lambert W")
    axs[0].axvline(LIT["L_max_km"], color="#d27a00", lw=1, ls="--")
    axs[0].text(LIT["L_max_km"] - 2, 2e-3, "Ma et al.:\n142,05 km", fontsize=7, ha="right", color="#d27a00")
    axs[0].set_xlabel("Distância L (km)")
    axs[0].set_ylabel("R*(L) (bits por pulso)")
    axs[0].set_title("(a) Taxa ótima versus distância")
    axs[0].legend(fontsize=7.2, loc="lower left")
    axs[1].axhline(LIT["mu_star"], color="#d27a00", lw=1, ls="--")
    axs[1].text(2, LIT["mu_star"] + .015, "Ma et al.: μ* ≈ 0,48 (GYS)", fontsize=7, color="#d27a00")
    axs[1].set_ylim(0.3, 0.95)
    axs[1].set_xlabel("Distância L (km)")
    axs[1].set_ylabel("μ*")
    axs[1].set_title("(b) Intensidade ótima versus distância")
    axs[1].legend(fontsize=6.6, loc="upper right")
    fig.tight_layout()
    p = os.path.join(FIG, "fig_distancia.png")
    fig.savefig(p)
    plt.close(fig)
    return p


def fig_sensibilidade():
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.6))
    d = np.linspace(-0.5, 0.5, 300)
    real = np.array([R_num(o50.mu_star * (1 + x), p50) for x in d]) / o50.R_star
    taylor = 1 + 0.5 * o50.d2R_star * (o50.mu_star * d) ** 2 / o50.R_star
    axs[0].plot(100 * d, 100 * real, color=ACC, lw=1.7, label="R exato")
    axs[0].plot(100 * d, 100 * taylor, color=ACC2, lw=1.3, ls="--", label="Taylor 2ª ordem")
    axs[0].axvspan(-10, 10, color=ACC, alpha=.07)
    axs[0].set_xlabel("erro em μ em relação a μ* (%)")
    axs[0].set_ylabel("R / R* (%)")
    axs[0].set_title("(a) Planura do máximo (L = 50 km)")
    axs[0].legend(fontsize=7.5)
    # convergência de Newton
    it = o50.newton_iters
    axs[1].semilogy([i["k"] for i in it], [max(abs(i["dR"]), 1e-22) for i in it], "o-", color=ACC, lw=1.5)
    axs[1].set_xticks([i["k"] for i in it])
    axs[1].set_xlabel("iteração k")
    axs[1].set_ylabel("|R′(μ$_k$)|")
    axs[1].set_title("(b) Convergência do método de Newton")
    fig.tight_layout()
    p = os.path.join(FIG, "fig_sensibilidade.png")
    fig.savefig(p)
    plt.close(fig)
    return p


def fig_arquitetura():
    fig, ax = plt.subplots(figsize=(7.4, 2.0))
    ax.axis("off")
    ax.set_xlim(0, 104)
    ax.set_ylim(0, 26)
    boxes = [
        (0, "Front-end", "HTML + JS\nChart.js · KaTeX\nformulário, gráficos,\njustificativa"),
        (27, "API FastAPI", "/api/otimizar\n/api/selftest\nexportar · importar\nPydantic · logs"),
        (54, "Modelo SymPy", "R, R′, R″ simbólicas\nNewton + bissecção\nLambert W\nsensibilidade, L$_{max}$"),
        (81, "Persistência", "SQLite\ndata/qkd.db\ntabela simulacoes\nCSV / JSON"),
    ]
    for x, t, sub in boxes:
        ax.add_patch(plt.Rectangle((x, 1), 23, 24, fc="#f1eeff", ec=ACC, lw=1.1))
        ax.text(x + 11.5, 21.5, t, ha="center", va="center", fontsize=8.4, fontweight="bold", color="#161a2b")
        ax.text(x + 11.5, 10.5, sub, ha="center", va="center", fontsize=6.9, color="#333", linespacing=1.45)
    for x in (23, 50, 77):
        ax.annotate("", xy=(x + 4, 13), xytext=(x, 13), arrowprops=dict(arrowstyle="<->", color=GRAY, lw=1.2))
    p = os.path.join(FIG, "fig_arquitetura.png")
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    return p


F_CURVAS, F_DIST, F_SENS, F_ARQ = fig_curvas(), fig_distancia(), fig_sensibilidade(), fig_arquitetura()

# ============================================================================= DOCUMENTO
# ---- Capa + resumo
br(10)
P(CAPA["titulo"], "title")
br(6)
P(CAPA["subtitulo"], "sub")
br(12)
P(f"<b>{CAPA['autores']}</b><br/>{CAPA['disciplina']} · {CAPA['instituicao']}<br/>"
  f"Docente: {CAPA['professor']} · {CAPA['data']}<br/>"
  f"Repositório: <font color='{ACC}'>{CAPA['repositorio']}</font>", "meta")
br(14)
P(f"<b>Resumo.</b> A distribuição quântica de chaves (QKD) permite que duas partes compartilhem uma chave "
  f"criptográfica cuja segurança decorre das leis da física, e não da dificuldade computacional de um problema. "
  f"Na prática, os sistemas usam pulsos de laser atenuados cujo número de fótons segue uma distribuição de Poisson "
  f"de média μ, o que cria um compromisso: μ pequeno gera poucos bits e μ grande aumenta os pulsos com vários fótons, "
  f"vulneráveis a espionagem. Este trabalho modela a taxa de chave segura R(μ) do protocolo BB84 com estados-isca "
  f"(Ma et al., 2005), determina a intensidade ótima com o critério da primeira derivada, confirma o máximo pelo teste "
  f"da segunda derivada e pela análise de fronteira, obtém uma solução fechada via função W de Lambert para o modelo "
  f"simplificado e estuda a sensibilidade por derivação implícita. Com os parâmetros experimentais do enlace GYS, "
  f"obtemos μ* = {br_num(simp0['mu_star'], 3)} e alcance máximo de {br_num(Lmax_g, 2)} km, contra 0,48 e 142,05 km "
  f"publicados (erro de {br_num(100 * abs(Lmax_g - LIT['L_max_km']) / LIT['L_max_km'], 2)}%). Um sistema full stack "
  f"(FastAPI, SymPy, SQLite) recebe os dados do cliente e recomenda a intensidade ótima com justificativa matemática.",
  "abs")
br(4)
P("<b>Palavras-chave:</b> otimização; derivada; método de Newton; função W de Lambert; criptografia quântica; BB84.",
  "abs")

# ---- 1. Introdução
H1("1. Contexto e problema")
P("Os algoritmos de chave pública usados hoje (RSA, curvas elípticas) dependem de problemas que um computador quântico "
  "de grande porte resolveria em tempo polinomial pelo algoritmo de Shor. A QKD contorna esse risco: no protocolo BB84 "
  "(Bennett e Brassard, 1984), Alice envia bits codificados na polarização ou fase de fótons individuais em bases "
  "escolhidas ao acaso, e qualquer medição de um espião (Eva) perturba o estado e aparece como erro. A fração q de "
  "eventos em que as bases de Alice e Bob coincidem forma a chave bruta, que depois passa por correção de erros e "
  "amplificação de privacidade.")
P("Fontes de fóton único ideais ainda são caras e lentas; os sistemas comerciais usam um <b>laser fortemente atenuado</b>. "
  "Com fase aleatória, o número n de fótons em cada pulso segue a distribuição de Poisson:")
eq(r"P_\mu(n)=\dfrac{\mu^n e^{-\mu}}{n!},\qquad n=0,1,2,\ldots")
P("Pulsos com dois ou mais fótons permitem o <b>ataque de divisão do número de fótons</b> (PNS): Eva retira um fóton, "
  "guarda-o e o mede depois que as bases são anunciadas, sem introduzir erros. A técnica dos <b>estados-isca</b> "
  "(Hwang, 2003; Lo, Ma e Chen, 2005) intercala pulsos de intensidades diferentes para estimar quanto da detecção vem de "
  "pulsos de um único fóton, e só esses contam para a chave segura. Surge então a pergunta de otimização deste trabalho:")
P("<i>Dados o comprimento da fibra e as características do equipamento, qual intensidade média μ do laser maximiza a "
  "taxa de chave segura?</i>")
P("<b>Prospecção (PBL) e recorte.</b> A busca bibliográfica partiu dos artigos fundadores do BB84 e da prova de segurança "
  "com dispositivos imperfeitos (GLLP, 2004) e chegou a Ma, Qi, Zhao e Lo (2005), que formulam explicitamente a taxa "
  "R(μ) e reportam o ótimo para dados experimentais reais. O recorte adotado é: protocolo BB84 com estados-isca no "
  "limite assintótico (infinitos estados-isca e chave infinitamente longa), fibra óptica padrão a 1550 nm e uma única "
  "variável de decisão, μ. Os demais parâmetros vêm de dois experimentos publicados (Tabela 1).")

# ---- 2. Persona
H1("2. Persona, dor e métricas de sucesso")
P("<b>Carla Menezes</b> (persona fictícia) é coordenadora de Segurança da Informação do Banco Horizonte. O banco "
  "precisa interligar dois data centers por fibra óptica e quer proteger o tráfego interbancário contra o cenário "
  "“capture agora, decifre depois”, em que dados cifrados hoje são guardados para serem quebrados por computadores "
  "quânticos no futuro.")
bullets([
    "<b>Dor:</b> o fornecedor entrega o equipamento de QKD, mas não diz qual intensidade usar. Uma escolha empírica "
    "(por exemplo μ = 0,1, comum em sistemas sem estados-isca) desperdiça taxa; μ alto demais compromete a segurança.",
    "<b>Métricas de sucesso:</b> taxa de chave segura de pelo menos 1 kbps (suficiente para renovar chaves AES-256 "
    "várias vezes por segundo) e conhecimento prévio da distância máxima viável antes de contratar a fibra.",
    "<b>Impacto esperado:</b> escolher μ com base matemática e saber, em segundos, se a distância entre os prédios "
    "atende à meta ou se é preciso um equipamento mais rápido ou um nó intermediário.",
])

# ---- 3. Modelagem
H1("3. Modelagem matemática")
H2("3.1 Variável de decisão, parâmetros e hipóteses")
P("A variável de decisão é <b>μ</b>, o número médio de fótons por pulso. Os parâmetros, fixados pelo equipamento e pelo "
  "enlace, estão na Tabela 1; usamos os valores medidos nos experimentos GYS e KTH conforme compilados por Ma et al. (2005, Tab. 1).")
table([
    ["Símbolo", "Significado", "GYS", "KTH"],
    ["L", "comprimento da fibra (km)", "entrada", "entrada"],
    ["α", "atenuação da fibra (dB/km)", "0,21", "0,20"],
    ["η<sub>Bob</sub>", "eficiência do lado de Bob (óptica × detector)", "0,045", "0,143"],
    ["Y<sub>0</sub>", "probabilidade de contagem escura por pulso", "1,7×10<super>−6</super>", "4×10<super>−4</super>"],
    ["e<sub>d</sub>", "probabilidade de erro óptico do detector", "3,3%", "1%"],
    ["f", "ineficiência da correção de erros", "1,22", "1,22"],
    ["q", "fração de bases compatíveis (BB84 padrão)", "1/2", "1/2"],
    ["—", "taxa de repetição do laser", "2 MHz", "0,1 MHz"],
], "Parâmetros do modelo e dados experimentais reais (Gobby et al., 2004; Bourennane et al., 1999).",
    col_widths=[2.0 * cm, 8.4 * cm, 2.6 * cm, 2.6 * cm])
P("<b>Hipóteses.</b>")
bullets([
    "H1. A fonte é um laser atenuado com fase aleatória: o número de fótons segue Poisson com média μ (Eq. 1).",
    "H2. A fibra tem perda exponencial: a transmitância total é η = η<sub>Bob</sub>·10<super>−αL/10</super>, independente de μ.",
    "H3. O detector é de limiar e os fótons são detectados de forma independente, logo o rendimento de n fótons é "
    "Y<sub>n</sub> = 1 − (1 − Y<sub>0</sub>)(1 − η)<super>n</super> ≈ Y<sub>0</sub> + nη.",
    "H4. Uma contagem escura gera erro com probabilidade e<sub>0</sub> = 1/2; e<sub>d</sub> não depende da distância.",
    "H5. Limite assintótico: infinitos estados-isca estimam Y<sub>1</sub> e e<sub>1</sub> com exatidão e a chave é longa o bastante para desprezar flutuações estatísticas.",
    "H6. Segurança GLLP: só pulsos de um fóton contribuem para a chave; os demais são tratados como conhecidos por Eva.",
])
H2("3.2 Função objetivo e domínio")
P("Sob essas hipóteses, a taxa de chave segura por pulso enviado (Ma et al., 2005, Eq. 1) é")
eq(r"R(\mu)=q\left[-Q_\mu\,f\,H_2(E_\mu)+Q_1\left(1-H_2(e_1)\right)\right]")
P("em que o primeiro termo é o custo da correção de erros e o segundo é a informação segura vinda de pulsos de um fóton, com")
eq(r"\eta=\eta_{Bob}\,10^{-\alpha L/10},\qquad Q_\mu=Y_0+1-e^{-\eta\mu},\qquad E_\mu=\dfrac{e_0Y_0+e_d\,(1-e^{-\eta\mu})}{Q_\mu}")
eq(r"Q_1=Y_1\,\mu e^{-\mu},\qquad Y_1=Y_0+\eta,\qquad e_1=\dfrac{e_0Y_0+e_d\,\eta}{Y_1}")
eq(r"H_2(x)=-x\log_2x-(1-x)\log_2(1-x)")
P("Note que Y<sub>1</sub> e e<sub>1</sub> não dependem de μ: toda a dependência está em Q<sub>μ</sub>, E<sub>μ</sub> e no fator "
  "μe<sup>−μ</sup>, a probabilidade de Poisson de exatamente um fóton. O <b>domínio</b> é μ ∈ (0, 2]: μ > 0 por definição "
  "física e, acima de 2, a fração de pulsos multifóton domina, R é negativa e a concavidade muda de sinal (Seção 4.1). "
  "Também exigimos R(μ) > 0, ou não há chave segura.")

# ---- 4. Derivadas
H1("4. Análise com derivadas")
H2("4.1 Modelo simplificado: solução analítica")
P("Em enlaces reais Y<sub>0</sub> é muito menor que η, e η é muito menor que 1. Usando 1 − e<sup>−ημ</sup> ≈ ημ e E<sub>μ</sub> ≈ e<sub>d</sub> (Ma et al., 2005, Seç. 3.1), "
  "a função objetivo vira uma função de uma variável típica de Cálculo 1:")
n_rs = eq(r"R_s(\mu)=q\eta\,\mu\left(Ae^{-\mu}-B\right),\qquad A=1-H_2(e_1)>0,\quad B=f\,H_2(e_d)>0")
P("<b>Primeira derivada</b> (regra do produto):")
eq(r"R_s'(\mu)=q\eta\left[Ae^{-\mu}+\mu\cdot(-Ae^{-\mu})-B\right]=q\eta\left[A(1-\mu)e^{-\mu}-B\right]")
P("<b>Ponto crítico.</b> R<sub>s</sub>′(μ) = 0 ⇔ g(μ) = (1 − μ)e<sup>−μ</sup> = B/A. Como g(0) = 1, g(1) = 0 e "
  "g′(μ) = (μ − 2)e<sup>−μ</sup> < 0 em (0, 2), g é estritamente decrescente; pelo Teorema do Valor Intermediário existe "
  "um único μ* ∈ (0, 1) se, e somente se, B < A. Com a substituição u = 1 − μ a equação vira u·e<sup>u</sup> = e·B/A, "
  "cuja solução é a função W de Lambert:")
eq(r"\mu^*=1-W\!\left(\dfrac{e\,B}{A}\right)")
P("<b>Segunda derivada:</b>")
eq(r"R_s''(\mu)=q\eta A\,e^{-\mu}(\mu-2)<0\quad\mathrm{para}\quad 0<\mu<2")
P("Logo R<sub>s</sub> é côncava em todo o domínio e o ponto crítico é <b>máximo global</b>. <b>Fronteiras e limites:</b> "
  "R<sub>s</sub>(0) = 0, lim<sub>μ→∞</sub> R<sub>s</sub>(μ) = −∞ e R<sub>s</sub>(μ) > 0 ⇔ μ < ln(A/B). "
  f"Para GYS em L = 0: A = {br_num(A0)}, B = {br_num(B0)}, B/A = {br_num(B0 / A0)}, o que dá "
  f"<b>μ* = {br_num(simp0['mu_star'])}</b> e intervalo de taxa positiva (0; {br_num(mu0_zero, 3)}). Com f = 1 obtemos "
  f"μ* = {br_num(simp_f1['mu_star'], 3)}; os dois valores coincidem com os publicados (0,48 e 0,54). A Figura 1(b) mostra a "
  f"interpretação gráfica: μ* é a abscissa onde g(μ) cruza a reta B/A.")
figure(F_CURVAS, "(a) R(μ) do modelo completo, normalizada pelo máximo, para quatro distâncias (dados GYS). O máximo "
       "fica perto de 0,48 em todas e a curva é côncava no domínio. (b) Interseção de g(μ) = (1−μ)e<super>−μ</super> com "
       "B/A, que define o ponto crítico do modelo simplificado.")

H2("4.2 Modelo completo: SymPy e método de Newton")
P(f"No modelo completo (Eq. 2), R′(μ) tem {sp.count_ops(dR)} operações elementares quando expandida pelo SymPy, e a "
  "equação R′(μ) = 0 não tem solução por radicais. A derivada pode ser organizada como")
eq(r"R'(\mu)=q\left[-f\,\dfrac{d}{d\mu}\left(Q_\mu H_2(E_\mu)\right)+Y_1\left(1-H_2(e_1)\right)(1-\mu)e^{-\mu}\right],\qquad \dfrac{dQ_\mu}{d\mu}=\eta e^{-\eta\mu}")
P("O sistema resolve R′(μ) = 0 em três etapas: (i) avalia o sinal de R′ em 400 pontos de (0, 2] e isola um intervalo "
  "[a, b] onde R′ passa de positiva para negativa (Teorema do Valor Intermediário); (ii) aplica o método de Newton à "
  "função R′, protegido por bissecção para nunca sair de [a, b]; (iii) confirma R″(μ*) < 0 e compara R(μ*) com os valores "
  "nas fronteiras. Para GYS a 50 km:")
eq(r"\mu_{k+1}=\mu_k-\dfrac{R'(\mu_k)}{R''(\mu_k)}")
it = o50.newton_iters
table([["k", "μ<sub>k</sub>", "R′(μ<sub>k</sub>)", "passo"]] +
      [[i["k"], f"{i['mu']:.12f}".replace(".", ","), sci(i["dR"]), i["passo"]] for i in it],
      f"Iterações a partir do ponto médio de [{br_num(o50.bracket[0])}; {br_num(o50.bracket[1])}] (GYS, L = 50 km). "
      "A convergência é quadrática: o número de casas corretas praticamente dobra a cada passo.",
      col_widths=[1.2 * cm, 4.4 * cm, 3.4 * cm, 2.6 * cm])
P(f"<b>Teste da segunda derivada:</b> R″(μ*) = {sci(o50.d2R_star)} < 0, logo μ* = {br_num(o50.mu_star, 5)} é máximo local. "
  f"<b>Fronteiras:</b> R(10<super>−6</super>) = {sci(o50.boundary['R_mu_min'])} e R(2) = {sci(o50.boundary['R_mu_max'])}, "
  f"ambos menores que R(μ*) = {sci(o50.R_star)}; portanto μ* é o <b>máximo global</b> no domínio. Uma busca exaustiva "
  f"em 200 001 pontos, que não usa derivadas, encontra μ = {br_num(g50, 5)} (diferença de "
  f"{sci(abs(g50 - o50.mu_star))}).")

H2("4.3 Sensibilidade")
P("Como μ* é definido implicitamente por G(μ, θ) = ∂R/∂μ = 0, derivando em relação a um parâmetro θ obtemos "
  "(derivação implícita) e, pelo teorema do envelope, a variação da taxa ótima:")
eq(r"\dfrac{d\mu^*}{d\theta}=-\dfrac{\partial^2R/\partial\mu\,\partial\theta}{\partial^2R/\partial\mu^2},\qquad\dfrac{dR^*}{dL}=\dfrac{\partial R}{\partial L}(\mu^*)")
bullets([
    f"dμ*/dL = {sci(sens50['dmu_dL'])} por km: a intensidade ótima é praticamente independente da distância "
    "(de 0,486 a 0 km para 0,475 a 100 km). O operador pode fixar μ* uma vez.",
    f"dμ*/de<sub>d</sub> = {br_num(sens50['dmu_ded'], 2)}: um ponto percentual a mais de erro óptico reduz μ* em "
    f"{br_num(abs(sens50['dmu_ded']) * 0.01, 3)}. Detectores piores pedem pulsos mais fracos.",
    f"(dR*/dL)/R* = {br_num(sens50['dRstar_dL_relativo_pct'], 2)}% por km. O valor teórico, se só a perda da fibra "
    f"importasse, é α·ln10/10 = {br_num(alpha_pct, 2)}% por km; o modelo reproduz essa assinatura física.",
    f"Planura do máximo (Taylor de 2ª ordem, R ≈ R* + ½R″Δ²): errar μ em ±10% custa só "
    f"{br_num(sens50['perda_pct_mu_10pct'], 2)}% da taxa (Figura 2a), o que dá robustez à recomendação.",
])
figure(F_SENS, "(a) Taxa relativa em função do erro na escolha de μ e a aproximação de Taylor de 2ª ordem; a faixa "
       "sombreada é ±10%. (b) Resíduo |R′(μ<sub>k</sub>)| nas iterações de Newton (escala log).")

# ---- 5. Sistema
H1("5. Sistema full stack")
P("O protótipo implementa o fluxo pedido: a persona informa os dados do enlace, o back-end calcula a solução ótima e o "
  "front-end mostra a recomendação e a justificativa. A arquitetura está na Figura 3.")
figure(F_ARQ, "Arquitetura do sistema.")
bullets([
    "<b>Back-end (Python, FastAPI):</b> rota POST /api/otimizar devolve μ*, R(μ*), taxa em bits/s, L<sub>max</sub>, "
    "iterações de Newton, fronteiras, modelo simplificado, sensibilidade e curvas para os gráficos. Outras rotas: "
    "histórico (listar, detalhar, apagar), exportação CSV/JSON, importação JSON e /api/selftest.",
    "<b>SymPy:</b> as derivadas R′, R″, ∂²R/∂μ∂L, ∂²R/∂μ∂e<sub>d</sub> e ∂R/∂L são obtidas simbolicamente e convertidas em "
    "funções numéricas (lambdify); a solução fechada usa sympy.LambertW.",
    "<b>Persistência:</b> SQLite (data/qkd.db), tabela simulacoes com entradas, resultados e um campo JSON com os detalhes; o último cenário é restaurado ao atualizar a página, e o histórico é exportado e reimportado em CSV ou JSON.",
    "<b>Tratamento de erros e logs:</b> validação de faixas físicas (Pydantic e Params.validate) com mensagens em português "
    "e HTTP 422, destacando o campo errado; distâncias além do limite retornam “sem chave segura”; exceções e requisições vão para logs/app.log.",
    "<b>Front-end:</b> HTML/JS com Chart.js e KaTeX; abas Simulador, “Como a solução foi escolhida”, Validação &amp; "
    "Testes e Histórico.",
    "<b>Testes:</b> 21 testes pytest (modelo e API) e uma bateria de 11 verificações executável pela própria interface.",
])
ui = os.path.join(FIG, "ui_simulador.jpg")
if os.path.exists(ui):
    figure(ui, "Tela do Simulador com a persona, os dados do enlace GYS a 50 km (2 MHz), os indicadores e a "
           "recomendação. As abas “Como a solução foi escolhida”, “Validação &amp; Testes” e “Histórico” completam o sistema.",
           width=WIDTH * 0.92)

# ---- 6. Resultados
H1("6. Resultados e validação com dados reais")
H2("6.1 Comparação com a literatura")
table([
    ["Grandeza (dados GYS)", "Este trabalho", "Ma et al. (2005)", "Diferença"],
    ["μ* (f = 1,22), Eq. 12 do artigo", br_num(simp0["mu_star"], 3), "≈ 0,48", f"{br_num(100 * abs(simp0['mu_star'] - .48) / .48, 1)}%"],
    ["μ* (f = 1)", br_num(simp_f1["mu_star"], 3), "≈ 0,54", f"{br_num(100 * abs(simp_f1['mu_star'] - .54) / .54, 1)}%"],
    ["μ* modelo completo, L = 50 km", br_num(o50.mu_star, 3), "0,48 (usado na Fig. 2)", f"{br_num(100 * abs(o50.mu_star - .48) / .48, 1)}%"],
    ["Distância máxima, decoy assintótico", f"{br_num(Lmax_g, 2)} km", "142,05 km", f"{br_num(100 * abs(Lmax_g - 142.05) / 142.05, 2)}%"],
], "Validação contra os valores publicados (Ma et al., 2005, Seç. 3.1 e Fig. 2).",
    col_widths=[6.2 * cm, 3.0 * cm, 3.8 * cm, 2.4 * cm])
P("A pequena diferença em L<sub>max</sub> (0,16 km) é compatível com a aproximação Y<sub>1</sub> ≈ Y<sub>0</sub> + η "
  "(hipótese H3) e com arredondamentos dos parâmetros publicados.")
rows = [["L (km)", "μ* Newton", "μ* força bruta", "μ* Lambert W", "R* (bits/pulso)", "R″(μ*)", "taxa a 2 MHz"]]
for Lk in (0, 25, 50, 75, 100, 125, 140):
    p = Params(**{**GYSp, "L": Lk})
    o = find_optimum(p)
    gm, _ = grid_search(p, 40_001)
    s = simplified(p).get("mu_star")
    bps = o.R_star * rep_g
    rows.append([Lk, br_num(o.mu_star), br_num(gm), br_num(s), sci(o.R_star), sci(o.d2R_star),
                 f"{br_num(bps / 1e3, 2)} kbps" if bps >= 1e3 else f"{br_num(bps, 1)} bits/s"])
table(rows, "Solução ótima para o enlace GYS em várias distâncias, comparando os três métodos.", heading="6.2 Cenários",
      col_widths=[1.3 * cm, 1.9 * cm, 2.2 * cm, 2.2 * cm, 2.7 * cm, 2.6 * cm, 2.6 * cm])
figure(F_DIST, "(a) Taxa ótima R*(L) para os dados GYS e KTH, com o alcance publicado para GYS. (b) μ*(L) pelo modelo "
       "completo (linha cheia) e pela solução fechada (pontilhada).")
H2("6.3 Comparação com escolhas de referência")
base_rows = [["Escolha de μ", "R(μ) a 50 km (bits/pulso)", "taxa a 2 MHz", "fração do ótimo"]]
for lab, m in (("μ = 0,1 (regra prática sem estados-isca)", 0.1), ("μ = 0,3", 0.3), ("μ* (este trabalho)", o50.mu_star),
               ("μ = 1 (maximiza a probabilidade de 1 fóton)", 1.0)):
    r = R_num(m, p50)
    base_rows.append([lab, sci(r), f"{br_num(r * rep_g, 1)} bits/s", f"{br_num(100 * r / o50.R_star, 1)}%"])
table(base_rows, "Ganho da otimização sobre escolhas empíricas (GYS, L = 50 km).",
      col_widths=[6.6 * cm, 3.6 * cm, 2.8 * cm, 2.6 * cm])
P(f"Usar μ = 0,1 entrega {br_num(100 * R_num(0.1, p50) / o50.R_star, 0)}% da taxa ótima; usar μ = 1, que maximiza "
  "a probabilidade de um fóton (exemplo didático da Introdução), entrega só "
  f"{br_num(100 * R_num(1.0, p50) / o50.R_star, 0)}%, porque ignora o custo dos pulsos multifóton. A otimização multiplica "
  f"a taxa por {br_num(o50.R_star / R_num(0.1, p50), 2)} em relação à regra prática.")
table([["Verificação", "Resultado", "Detalhe"]] +
      [[t["nome"], "passou" if t["passou"] else "FALHOU", t["detalhe"].replace("<", "&lt;").replace(">", "&gt;")] for t in tests],
      f"Bateria de verificação ({sum(t['passou'] for t in tests)}/{len(tests)} aprovadas), a mesma da aba Validação &amp; Testes.", heading="6.4 Verificação automática",
      col_widths=[4.8 * cm, 2.3 * cm, 8.5 * cm])

# ---- 7. Interpretação
H1("7. Interpretação para a persona")
P(f"Para Carla, a resposta principal é simples: <b>configurar o laser em μ ≈ 0,48</b>, valor que serve para qualquer "
  f"distância do enlace GYS (Seção 4.3). A segunda resposta é crítica: com a taxa de repetição original do experimento "
  f"(2 MHz), a meta de 1 kbps só é atingida até <b>{br_num(L_meta_2M, 1)} km</b>; a 50 km o sistema entrega "
  f"{br_num(o50.R_star * rep_g, 0)} bits/s e avisa que a meta não é atendida. Como a taxa é proporcional à frequência, um "
  f"equipamento atual de 1 GHz forneceria {br_num(o50.R_star * 1e9 / 1e3, 0)} kbps a 50 km e manteria 1 Mbps até "
  f"{br_num(L_meta_1G, 1)} km. A taxa cai cerca de {br_num(abs(sens50['dRstar_dL_relativo_pct']), 1)}% por km, e não há "
  f"chave segura além de {br_num(Lmax_g, 1)} km: a decisão de compra deve considerar a distância real entre os prédios "
  f"e a necessidade de um nó confiável intermediário para enlaces maiores.")
P(f"Os dados KTH mostram o papel de cada parâmetro: o erro óptico menor (1%) eleva μ* para cerca de 0,73–0,79 (sinal "
  f"negativo de dμ*/de<sub>d</sub>), mas a contagem escura 235 vezes maior (4×10<super>−4</super>) limita o alcance a "
  f"{br_num(Lmax_k, 1)} km. Ruído do detector, e não a fibra, passa a ser o gargalo.")

# ---- 8. Limitações
H1("8. Limitações e trabalhos futuros")
bullets([
    "<b>Limite assintótico:</b> o modelo supõe chave infinita e infinitos estados-isca. Com N finito de pulsos, a "
    "flutuação estatística reduz R e o alcance (Ma et al., 2005, Seç. 4); incluir esse efeito é o próximo passo natural.",
    "<b>Uma variável:</b> na prática também se escolhem as intensidades dos estados-isca (ν<sub>1</sub>, ν<sub>2</sub>) e as "
    "probabilidades de cada um. Otimizar R(μ, ν<sub>1</sub>, ν<sub>2</sub>) exige derivadas parciais e Hessiana (Cálculo 2).",
    "<b>Modelo de detector simplificado:</b> afterpulsing, tempo morto e dependência de e<sub>d</sub> com a distância foram ignorados.",
    "<b>Aproximações:</b> Y<sub>1</sub> ≈ Y<sub>0</sub> + η e f constante. Uma função f(E) dependente do erro tornaria o modelo mais fiel.",
    "<b>Sistema:</b> não há autenticação de usuários nem implantação em nuvem; uma versão futura poderia comparar "
    "fornecedores lado a lado e importar parâmetros diretamente de fichas técnicas.",
])
P("<b>Impactos.</b> O trabalho mostra que ferramentas de Cálculo 1 bastam para uma decisão de engenharia real em "
  "criptografia pós-quântica: a escolha fundamentada de μ aumenta a taxa em até 3 vezes sem nenhum custo de hardware e "
  "dá ao cliente uma estimativa objetiva de alcance antes do investimento.")

# ---- Referências
H1("Referências")
refs = [
    "BENNETT, C. H.; BRASSARD, G. Quantum cryptography: public key distribution and coin tossing. In: <i>Proc. IEEE "
    "International Conference on Computers, Systems and Signal Processing</i>, Bangalore, p. 175–179, 1984.",
    "BOURENNANE, M. et al. Experiments on long wavelength (1550 nm) “plug and play” quantum cryptography systems. "
    "<i>Optics Express</i>, v. 4, n. 10, p. 383–387, 1999.",
    "GOBBY, C.; YUAN, Z. L.; SHIELDS, A. J. Quantum key distribution over 122 km of standard telecom fiber. "
    "<i>Applied Physics Letters</i>, v. 84, p. 3762–3764, 2004.",
    "GOTTESMAN, D.; LO, H.-K.; LÜTKENHAUS, N.; PRESKILL, J. Security of quantum key distribution with imperfect devices. "
    "<i>Quantum Information and Computation</i>, v. 4, n. 5, p. 325–360, 2004.",
    "HWANG, W.-Y. Quantum key distribution with high loss: toward global secure communication. <i>Physical Review "
    "Letters</i>, v. 91, 057901, 2003.",
    "LO, H.-K.; MA, X.; CHEN, K. Decoy state quantum key distribution. <i>Physical Review Letters</i>, v. 94, 230504, 2005.",
    "MA, X.; QI, B.; ZHAO, Y.; LO, H.-K. Practical decoy state for quantum key distribution. <i>Physical Review A</i>, "
    "v. 72, 012326, 2005. arXiv:quant-ph/0503005.",
    "CORLESS, R. M. et al. On the Lambert W function. <i>Advances in Computational Mathematics</i>, v. 5, p. 329–359, 1996.",
    "MEURER, A. et al. SymPy: symbolic computing in Python. <i>PeerJ Computer Science</i>, v. 3, e103, 2017.",
    "STEWART, J. <i>Cálculo</i>, v. 1. 8. ed. São Paulo: Cengage Learning, 2016.",
]
for r in refs:
    P(r, "ref")


# ----------------------------------------------------------------------------- montagem
def on_page(c, doc):
    c.saveState()
    c.setFont("Sans", 7.5)
    c.setFillColor(colors.HexColor(GRAY))
    if doc.page > 1:
        c.drawString(2.1 * cm, A4[1] - 1.3 * cm, "Intensidade ótima em QKD — Projeto de Otimização, Cálculo I")
        c.line(2.1 * cm, A4[1] - 1.42 * cm, A4[0] - 2.1 * cm, A4[1] - 1.42 * cm)
    c.drawRightString(A4[0] - 2.1 * cm, 1.2 * cm, f"{doc.page}")
    c.restoreState()


doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=2.1 * cm, rightMargin=2.1 * cm, topMargin=2.0 * cm,
                        bottomMargin=1.9 * cm, title=CAPA["titulo"], author=CAPA["autores"],
                        subject="Relatório do projeto de otimização — Cálculo I")
doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
from pypdf import PdfReader
print(f"PDF gerado: {OUT} ({len(PdfReader(OUT).pages)} páginas)")
