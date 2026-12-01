"""
Modelo matemático: intensidade ótima (μ) do laser em QKD BB84 com estados-isca (decoy).

Referência do modelo (assintótico, GLLP + decoy infinito):
    X. Ma, B. Qi, Y. Zhao, H.-K. Lo, "Practical decoy state for quantum key
    distribution", Phys. Rev. A 72, 012326 (2005).
    H.-K. Lo, X. Ma, K. Chen, "Decoy State Quantum Key Distribution",
    Phys. Rev. Lett. 94, 230504 (2005).

Variável de decisão: μ  (número médio de fótons por pulso), domínio (0, μ_max].
Função objetivo:     R(μ) = q · [ -Q_μ · f · H2(E_μ) + Q_1 · (1 - H2(e_1)) ]

Toda a diferenciação é feita simbolicamente com SymPy; as expressões são
convertidas para funções numéricas (lambdify) apenas para avaliação rápida.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict, field

import numpy as np
import sympy as sp

# ---------------------------------------------------------------------------
# 1. Símbolos
# ---------------------------------------------------------------------------
mu = sp.Symbol("mu", positive=True)          # variável de decisão
L = sp.Symbol("L", nonnegative=True)         # distância da fibra (km)
eta_bob, alpha, Y0, e_d, f, q = sp.symbols("eta_Bob alpha Y_0 e_d f q", positive=True)
e0 = sp.Rational(1, 2)                       # erro de uma contagem escura (aleatória)

PARAMS = (L, eta_bob, alpha, Y0, e_d, f, q)  # ordem dos argumentos numéricos


def H2(x):
    """Entropia binária de Shannon (em bits)."""
    return -x * sp.log(x, 2) - (1 - x) * sp.log(1 - x, 2)


# ---------------------------------------------------------------------------
# 2. Modelo físico (fórmulas do artigo)
# ---------------------------------------------------------------------------
eta = eta_bob * 10 ** (-alpha * L / 10)                  # transmitância total
Q_mu = Y0 + 1 - sp.exp(-eta * mu)                         # ganho do sinal
E_mu = (e0 * Y0 + e_d * (1 - sp.exp(-eta * mu))) / Q_mu   # QBER do sinal
Y1 = Y0 + eta                                             # rendimento de 1 fóton
e1 = (e0 * Y0 + e_d * eta) / Y1                           # erro de 1 fóton
Q1 = Y1 * mu * sp.exp(-mu)                                # ganho de 1 fóton (Poisson)

R = q * (-Q_mu * f * H2(E_mu) + Q1 * (1 - H2(e1)))        # função objetivo

# Derivadas simbólicas
dR = sp.diff(R, mu)
d2R = sp.diff(R, mu, 2)
d2R_dmu_dL = sp.diff(dR, L)        # para sensibilidade dμ*/dL (derivação implícita)
d2R_dmu_ded = sp.diff(dR, e_d)     # para sensibilidade dμ*/de_d
dR_dL = sp.diff(R, L)              # teorema do envelope: dR*/dL = ∂R/∂L

_args = (mu, *PARAMS)
_R = sp.lambdify(_args, R, "numpy")
_dR = sp.lambdify(_args, dR, "numpy")
_d2R = sp.lambdify(_args, d2R, "numpy")
_d2R_mu_L = sp.lambdify(_args, d2R_dmu_dL, "numpy")
_d2R_mu_ed = sp.lambdify(_args, d2R_dmu_ded, "numpy")
_dR_L = sp.lambdify(_args, dR_dL, "numpy")

# ---------------------------------------------------------------------------
# 3. Modelo simplificado (Cálculo 1 "puro"): curtas distâncias, Y0 ≈ 0
#    R_s(μ) = q·η·μ·[A·e^{-μ} - B],  A = 1 - H2(e1),  B = f·H2(e_d)
#    R_s'(μ) = 0  ⇔  A·e^{-μ}(1-μ) = B  ⇔  μ* = 1 - W(e·B/A)   (W de Lambert)
# ---------------------------------------------------------------------------
A_s, B_s, eta_s = sp.symbols("A B eta", positive=True)
R_simp = q * eta_s * mu * (A_s * sp.exp(-mu) - B_s)
dR_simp = sp.simplify(sp.diff(R_simp, mu))
d2R_simp = sp.simplify(sp.diff(R_simp, mu, 2))
mu_star_simp = 1 - sp.LambertW(sp.E * B_s / A_s)


# ---------------------------------------------------------------------------
# 4. Parâmetros de entrada
# ---------------------------------------------------------------------------
MU_MAX = 2.0   # limite superior do domínio (R'' < 0 garantido em (0,2) no modelo simplificado)
MU_MIN = 1e-6


@dataclass
class Params:
    L: float = 50.0          # km
    eta_bob: float = 0.045   # eficiência do lado de Bob (detector + óptica)
    alpha: float = 0.21      # perda da fibra em dB/km
    Y0: float = 1.7e-6       # probabilidade de contagem escura por pulso
    e_d: float = 0.033       # probabilidade de erro óptico/detector
    f: float = 1.22          # ineficiência da correção de erros
    q: float = 0.5           # fração de bases compatíveis (BB84)

    def tup(self):
        return (self.L, self.eta_bob, self.alpha, self.Y0, self.e_d, self.f, self.q)

    def validate(self):
        errs = []
        if not (0 <= self.L <= 500):
            errs.append("Distância da fibra (L) deve estar entre 0 e 500 km.")
        if not (0 < self.eta_bob <= 1):
            errs.append("Eficiência do detector (η_Bob) deve ser maior que 0 e no máximo 1, pois é uma probabilidade.")
        if not (0 <= self.alpha <= 1):
            errs.append("Perda da fibra (α) deve estar entre 0 e 1 dB/km.")
        if not (0 < self.Y0 < 0.01):
            errs.append("Contagem escura (Y₀) deve ser maior que 0 e menor que 0,01.")
        if not (0 < self.e_d < 0.5):
            errs.append("Erro óptico (e_d) deve ser maior que 0 e menor que 0,5: com 50% ou mais de erro não há informação.")
        if not (1 <= self.f <= 2):
            errs.append("Ineficiência da correção de erros (f) deve estar entre 1 e 2.")
        if not (0 < self.q <= 1):
            errs.append("Fração de bases compatíveis (q) deve ser maior que 0 e no máximo 1.")
        if errs:
            raise ValueError(" ".join(errs))


# Conjuntos de dados experimentais reais usados por Ma et al. (2005), Tabela I.
PRESETS = {
    "GYS": {
        "label": "GYS — Gobby, Yuan & Shields (2004), 1550 nm",
        "ref": "C. Gobby, Z. L. Yuan, A. J. Shields, Appl. Phys. Lett. 84, 3762 (2004) — via Ma et al. (2005), Tab. 1",
        "params": dict(eta_bob=0.045, alpha=0.21, Y0=1.7e-6, e_d=0.033, f=1.22, q=0.5),
        "rep_rate_mhz": 2.0,
        # valores publicados em Ma et al. (2005): Sec. 3.1 e Fig. 2
        "literatura": {"mu_star": 0.48, "mu_star_f1": 0.54, "L_max_km": 142.05},
    },
    "KTH": {
        "label": "KTH — Bourennane et al. (1999), 1550 nm",
        "ref": "M. Bourennane et al., Opt. Express 4, 383 (1999) — via Ma et al. (2005), Tab. 1",
        "params": dict(eta_bob=0.143, alpha=0.2, Y0=4e-4, e_d=0.01, f=1.22, q=0.5),
        "rep_rate_mhz": 0.1,
        "literatura": {},
    },
}


# ---------------------------------------------------------------------------
# 5. Funções numéricas
# ---------------------------------------------------------------------------
def R_num(m, p: Params):
    return float(_R(m, *p.tup()))


def dR_num(m, p: Params):
    return float(_dR(m, *p.tup()))


def d2R_num(m, p: Params):
    return float(_d2R(m, *p.tup()))


def R_vec(ms, p: Params):
    return np.asarray(_R(np.asarray(ms, dtype=float), *p.tup()), dtype=float)


def h2(x: float) -> float:
    return 0.0 if x <= 0 or x >= 1 else -x * math.log2(x) - (1 - x) * math.log2(1 - x)


@dataclass
class Optimum:
    mu_star: float
    R_star: float
    d2R_star: float
    feasible: bool
    method: str
    newton_iters: list = field(default_factory=list)
    bracket: tuple | None = None
    boundary: dict = field(default_factory=dict)
    message: str = ""


def find_optimum(p: Params, tol: float = 1e-12, max_iter: int = 50) -> Optimum:
    """
    Localiza o ponto crítico R'(μ)=0 em (0, MU_MAX]:
      1) varredura de sinal de R' para isolar um intervalo [a,b] com troca de sinal
         (Teorema do Valor Intermediário);
      2) método de Newton  μ_{k+1} = μ_k - R'(μ_k)/R''(μ_k), protegido por bissecção;
      3) teste da 2ª derivada e comparação com as fronteiras do domínio.
    """
    p.validate()
    grid = np.linspace(MU_MIN, MU_MAX, 400)
    d = np.asarray(_dR(grid, *p.tup()), dtype=float)
    boundary = {"mu_min": MU_MIN, "R_mu_min": R_num(MU_MIN, p),
                "mu_max": MU_MAX, "R_mu_max": R_num(MU_MAX, p)}

    idx = np.where((d[:-1] > 0) & (d[1:] <= 0))[0]
    if len(idx) == 0:
        # sem ponto crítico de máximo no interior: máximo está na fronteira
        best = MU_MIN if boundary["R_mu_min"] >= boundary["R_mu_max"] else MU_MAX
        Rb = R_num(best, p)
        return Optimum(best, Rb, d2R_num(best, p), Rb > 0, "fronteira", [], None, boundary,
                       "R'(μ) não troca de sinal no domínio: não existe máximo interior. "
                       "Nenhuma chave segura é gerada nesta configuração." if Rb <= 0 else
                       "Máximo atingido na fronteira do domínio.")

    a, b = float(grid[idx[0]]), float(grid[idx[0] + 1])
    x = 0.5 * (a + b)
    iters = []
    for k in range(max_iter):
        g, h = dR_num(x, p), d2R_num(x, p)
        step_newton = x - g / h if h != 0 else None
        if step_newton is None or not (a <= step_newton <= b):
            x_new, kind = 0.5 * (a + b), "bissecção"
        else:
            x_new, kind = step_newton, "Newton"
        # atualiza intervalo mantendo a troca de sinal
        if dR_num(x_new, p) > 0:
            a = x_new
        else:
            b = x_new
        iters.append({"k": k + 1, "mu": x_new, "dR": dR_num(x_new, p), "passo": kind})
        if abs(x_new - x) < tol:
            x = x_new
            break
        x = x_new

    Rstar, d2 = R_num(x, p), d2R_num(x, p)
    feasible = Rstar > 0 and d2 < 0
    msg = ("Máximo local confirmado (R'(μ*)=0 e R''(μ*)<0) e maior que os valores nas fronteiras."
           if feasible else
           "Ponto crítico encontrado, mas R(μ*) ≤ 0: a distância excede o limite de segurança.")
    return Optimum(x, Rstar, d2, feasible, "Newton + bissecção", iters, (float(grid[idx[0]]), float(grid[idx[0] + 1])), boundary, msg)


def grid_search(p: Params, n: int = 200_001):
    """Solução de referência por força bruta (independente das derivadas)."""
    g = np.linspace(MU_MIN, MU_MAX, n)
    v = R_vec(g, p)
    i = int(np.argmax(v))
    return float(g[i]), float(v[i])


def simplified(p: Params):
    """Modelo de Cálculo 1 com solução fechada via função W de Lambert."""
    et = p.eta_bob * 10 ** (-p.alpha * p.L / 10)
    y1 = p.Y0 + et
    E1 = (0.5 * p.Y0 + p.e_d * et) / y1
    A = 1 - h2(E1)
    B = p.f * h2(p.e_d)
    out = {"A": A, "B": B, "eta": et, "condicao_existencia": "B < A", "existe": B < A}
    if B < A:
        ms = float(sp.N(mu_star_simp.subs({A_s: A, B_s: B})))
        out["mu_star"] = ms
        out["R_star"] = p.q * et * ms * (A * math.exp(-ms) - B)
        out["d2R_star"] = p.q * et * A * math.exp(-ms) * (ms - 2)
    return out


def optimal_rate_at(Lkm: float, base: Params) -> tuple[float, float]:
    pp = Params(**{**asdict(base), "L": Lkm})
    o = find_optimum(pp)
    return o.mu_star, (o.R_star if o.feasible else 0.0)


def max_distance(base: Params, hi: float = 400.0, tol: float = 0.01) -> float:
    """Maior L com R*(L) > 0 (bissecção em L)."""
    lo = 0.0
    if optimal_rate_at(lo, base)[1] <= 0:
        return 0.0
    if optimal_rate_at(hi, base)[1] > 0:
        return hi
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        if optimal_rate_at(mid, base)[1] > 0:
            lo = mid
        else:
            hi = mid
    return lo


def sensitivity(p: Params, mu_star: float) -> dict:
    """
    Derivação implícita de G(μ, θ) = ∂R/∂μ = 0:
        dμ*/dθ = - (∂²R/∂μ∂θ) / (∂²R/∂μ²)
    e teorema do envelope: dR*/dL = ∂R/∂L em μ = μ*.
    """
    args = (mu_star, *p.tup())
    d2 = float(_d2R(*args))
    dmu_dL = -float(_d2R_mu_L(*args)) / d2
    dmu_ded = -float(_d2R_mu_ed(*args)) / d2
    dRstar_dL = float(_dR_L(*args))
    Rstar = float(_R(*args))
    return {
        "dmu_dL": dmu_dL,
        "dmu_ded": dmu_ded,
        "dRstar_dL": dRstar_dL,
        "dRstar_dL_relativo_pct": 100 * dRstar_dL / Rstar if Rstar else None,
        # erro relativo de R ao usar μ 10% fora do ótimo (aprox. de Taylor 2ª ordem)
        "perda_pct_mu_10pct": 100 * (-0.5 * d2 * (0.1 * mu_star) ** 2) / Rstar if Rstar else None,
    }


def latex_formulas() -> dict:
    return {
        "R": r"R(\mu) = q\left[-Q_\mu\, f\, H_2(E_\mu) + Y_1\,\mu e^{-\mu}\,\big(1 - H_2(e_1)\big)\right]",
        "eta": r"\eta = \eta_{Bob}\,10^{-\alpha L/10}",
        "Q_mu": r"Q_\mu = Y_0 + 1 - e^{-\eta\mu}",
        "E_mu": r"E_\mu = \dfrac{e_0 Y_0 + e_d\,(1-e^{-\eta\mu})}{Q_\mu}",
        "Y1e1": r"Y_1 = Y_0 + \eta,\quad e_1 = \dfrac{e_0 Y_0 + e_d\,\eta}{Y_1}",
        "H2": r"H_2(x) = -x\log_2 x-(1-x)\log_2(1-x)",
        "R_simp": sp.latex(sp.Eq(sp.Function("R_s")(mu), R_simp)),
        "dR_simp": sp.latex(sp.Eq(sp.Derivative(sp.Function("R_s")(mu), mu), dR_simp)),
        "d2R_simp": sp.latex(sp.Eq(sp.Derivative(sp.Function("R_s")(mu), (mu, 2)), d2R_simp)),
        "mu_star_simp": sp.latex(sp.Eq(sp.Symbol(r"\mu^*"), mu_star_simp)),
        "newton": r"\mu_{k+1} = \mu_k - \dfrac{R'(\mu_k)}{R''(\mu_k)}",
        "implicit": r"\dfrac{d\mu^*}{dL} = -\dfrac{\partial^2 R/\partial\mu\,\partial L}{\partial^2 R/\partial\mu^2}",
    }
