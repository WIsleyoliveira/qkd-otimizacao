"""
Bateria de verificação do modelo, usada tanto pela interface (/api/selftest)
quanto pelo pytest (tests/test_model.py).
Cada teste devolve (passou: bool, detalhe: str).
"""
from __future__ import annotations

import time
from dataclasses import asdict

import numpy as np

from . import db
from .model import (PRESETS, Params, R_num, dR_num, d2R_num, find_optimum, grid_search,
                    max_distance, optimal_rate_at, simplified)

GYS = PRESETS["GYS"]["params"]


def t_derivada_simbolica():
    """R'(μ) do SymPy confere com diferença finita central."""
    p = Params(L=40, **GYS)
    worst = 0.0
    for m in np.linspace(0.05, 1.5, 15):
        h = 1e-5
        fd = (R_num(m + h, p) - R_num(m - h, p)) / (2 * h)
        an = dR_num(m, p)
        worst = max(worst, abs(fd - an) / max(abs(an), 1e-12))
    return worst < 1e-4, f"maior erro relativo R' simbólica × numérica = {worst:.2e}"


def t_segunda_derivada():
    """R''(μ) do SymPy confere com diferença finita de R'."""
    p = Params(L=40, **GYS)
    worst = 0.0
    for m in np.linspace(0.05, 1.5, 15):
        h = 1e-5
        fd = (dR_num(m + h, p) - dR_num(m - h, p)) / (2 * h)
        an = d2R_num(m, p)
        worst = max(worst, abs(fd - an) / max(abs(an), 1e-12))
    return worst < 1e-4, f"maior erro relativo R'' simbólica × numérica = {worst:.2e}"


def t_newton_vs_forca_bruta():
    """μ* por Newton coincide com busca exaustiva (200 001 pontos) em vários cenários."""
    worst = 0.0
    for name, pr in PRESETS.items():
        for Lk in (0, 30, 60, 90):
            p = Params(L=Lk, **pr["params"])
            o = find_optimum(p)
            g, _ = grid_search(p)
            worst = max(worst, abs(o.mu_star - g))
    return worst < 2e-5, f"maior |μ*_Newton − μ*_grade| = {worst:.2e}"


def t_criterio_segunda_derivada():
    """R'(μ*)≈0 e R''(μ*)<0 (máximo local) — e supera as fronteiras do domínio."""
    p = Params(L=50, **GYS)
    o = find_optimum(p)
    ok = abs(dR_num(o.mu_star, p)) < 1e-12 and o.d2R_star < 0 \
        and o.R_star > o.boundary["R_mu_min"] and o.R_star > o.boundary["R_mu_max"]
    return ok, (f"μ*={o.mu_star:.5f}, R'(μ*)={dR_num(o.mu_star, p):.1e}, R''(μ*)={o.d2R_star:.3e}, "
                f"R(μ*)={o.R_star:.3e} > R(fronteiras)")


def t_lambert_w():
    """Modelo simplificado: solução fechada μ*=1−W(eB/A) satisfaz A·e^{−μ}(1−μ)=B."""
    s = simplified(Params(L=0, **GYS))
    import math
    m = s["mu_star"]
    resid = s["A"] * math.exp(-m) * (1 - m) - s["B"]
    return abs(resid) < 1e-12 and s["d2R_star"] < 0, f"μ*_simpl={m:.5f}, resíduo={resid:.1e}"


def t_simplificado_vs_completo():
    """Modelo de Cálculo 1 aproxima o completo em curtas distâncias (erro < 3%)."""
    p = Params(L=10, **GYS)
    full = find_optimum(p).mu_star
    simp = simplified(p)["mu_star"]
    err = abs(full - simp) / full
    return err < 0.03, f"μ*_completo={full:.4f}, μ*_simplificado={simp:.4f}, diferença={100*err:.2f}%"


def t_dados_reais_gys():
    """Validação com dados reais (GYS) contra Ma et al. (2005): μ*≈0,48 (f=1,22), μ*≈0,54 (f=1), L_max=142,05 km."""
    lit = PRESETS["GYS"]["literatura"]
    base = Params(**GYS)
    m = simplified(base)["mu_star"]                       # Eq. (12) do artigo
    m_f1 = simplified(Params(**{**GYS, "f": 1.0}))["mu_star"]
    Lmax = max_distance(base)
    err_L = abs(Lmax - lit["L_max_km"]) / lit["L_max_km"]
    ok = round(m, 2) == lit["mu_star"] and round(m_f1, 2) == lit["mu_star_f1"] and err_L < 0.01
    return ok, (f"μ*={m:.3f} (artigo 0,48); μ*(f=1)={m_f1:.3f} (artigo 0,54); "
                f"L_max={Lmax:.2f} km (artigo 142,05; erro {100*err_L:.2f}%)")


def t_monotonia_distancia():
    """R*(L) decresce com a distância (mais perda → menos chave)."""
    base = Params(**GYS)
    vals = [optimal_rate_at(Lk, base)[1] for Lk in range(0, 141, 10)]
    ok = all(a > b for a, b in zip(vals, vals[1:]))
    return ok, f"R*(0)={vals[0]:.2e} … R*(140)={vals[-1]:.2e} (estritamente decrescente)"


def t_alem_do_limite():
    """Após L_max o sistema reporta corretamente 'sem chave segura'."""
    base = Params(**GYS)
    Lmax = max_distance(base)
    o = find_optimum(Params(**{**asdict(base), "L": Lmax + 5}))
    return not o.feasible, f"L={Lmax + 5:.1f} km → viável={o.feasible} ({o.message[:60]}…)"


def t_validacao_entrada():
    """Entradas fisicamente inválidas são rejeitadas com mensagem clara."""
    try:
        find_optimum(Params(L=50, **{**GYS, "e_d": 0.7}))
    except ValueError as e:
        return True, f"rejeitado: {e}"
    return False, "e_d=0,7 foi aceito indevidamente"


def t_persistencia():
    """Gravar → ler → apagar no SQLite."""
    sid = db.insert(dict(nome="__selftest__", preset="GYS", L_km=1, eta_bob=1, alpha=0, Y0=1e-6, e_d=0.01,
                         f=1.2, q=0.5, rep_rate_mhz=1, mu_otimo=0.5, R_otimo=1e-3, taxa_kbps=1.0, viavel=1,
                         L_max_km=None, detalhes={"teste": True}))
    rec = db.get(sid)
    ok = rec is not None and rec["nome"] == "__selftest__" and rec["detalhes"] == {"teste": True}
    ok = ok and db.delete(sid) and db.get(sid) is None
    return ok, f"registro id={sid} gravado, lido e removido"


TESTS = [
    ("Derivada 1ª simbólica (SymPy) × numérica", t_derivada_simbolica),
    ("Derivada 2ª simbólica (SymPy) × numérica", t_segunda_derivada),
    ("Newton × busca exaustiva (solução de referência)", t_newton_vs_forca_bruta),
    ("Teste da 2ª derivada e fronteiras", t_criterio_segunda_derivada),
    ("Solução fechada por W de Lambert", t_lambert_w),
    ("Modelo simplificado × completo", t_simplificado_vs_completo),
    ("Validação com dados reais (GYS)", t_dados_reais_gys),
    ("R* decrescente com a distância", t_monotonia_distancia),
    ("Detecção de inviabilidade além de L_max", t_alem_do_limite),
    ("Validação de entradas", t_validacao_entrada),
    ("Persistência SQLite", t_persistencia),
]


def run_all():
    out = []
    for name, fn in TESTS:
        t0 = time.perf_counter()
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001 — queremos reportar qualquer falha
            ok, detail = False, f"exceção: {type(e).__name__}: {e}"
        out.append({"nome": name, "descricao": fn.__doc__.strip(), "passou": bool(ok), "detalhe": detail,
                    "ms": round(1000 * (time.perf_counter() - t0), 1)})
    return out
