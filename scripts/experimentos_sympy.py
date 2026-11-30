"""
Reproduz os experimentos do relatório sem precisar da interface:
    python -m scripts.experimentos_sympy
Gera a tabela μ*(L), R*(L) e L_max para cada conjunto de dados reais
e salva em data/experimentos.csv.
"""
import csv
import os

import sympy as sp

from backend.model import (PRESETS, Params, R, dR, d2R, mu, find_optimum, grid_search,
                           max_distance, simplified, R_simp, dR_simp, d2R_simp, mu_star_simp)

print("Função objetivo simplificada  R_s(μ) =", R_simp)
print("Derivada                      R_s'(μ) =", dR_simp)
print("Segunda derivada              R_s''(μ) =", d2R_simp)
print("Ponto crítico (W de Lambert)  μ* =", mu_star_simp)
print("Nº de operações em R'(μ) do modelo completo:", sp.count_ops(dR))
print()

out = os.path.join(os.path.dirname(__file__), "..", "data", "experimentos.csv")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["dados", "L_km", "mu_newton", "mu_grade", "mu_lambertW", "R_star", "d2R_star", "L_max_km"])
    for nome, pr in PRESETS.items():
        Lmax = max_distance(Params(**pr["params"]))
        print(f"{nome}: L_max = {Lmax:.1f} km")
        for L in range(0, int(Lmax) + 1, 10):
            p = Params(L=L, **pr["params"])
            o = find_optimum(p)
            g, _ = grid_search(p, 20_001)
            s = simplified(p).get("mu_star")
            w.writerow([nome, L, f"{o.mu_star:.6f}", f"{g:.6f}", f"{s:.6f}" if s else "", f"{o.R_star:.6e}", f"{o.d2R_star:.6e}", f"{Lmax:.2f}"])
            print(f"  L={L:3d} km  μ*={o.mu_star:.4f}  (grade {g:.4f}, Lambert {s:.4f})  R*={o.R_star:.3e}  R''={o.d2R_star:.2e}")
print("\nTabela salva em", os.path.abspath(out))
