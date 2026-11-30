"""API FastAPI — Otimizador de intensidade para QKD (BB84 + decoy)."""
from __future__ import annotations

import csv
import io
import logging
import math
import os
import time
from logging.handlers import RotatingFileHandler

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db, selftest
from .model import (MU_MAX, PRESETS, Params, R_vec, find_optimum, grid_search, latex_formulas,
                    max_distance, optimal_rate_at, sensitivity, simplified)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONT = os.path.join(ROOT, "frontend")

# ---------------------------------------------------------------- logs
os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
log = logging.getLogger("qkd")
log.setLevel(logging.INFO)
if not log.handlers:
    fh = RotatingFileHandler(os.path.join(ROOT, "logs", "app.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(fh)
    log.addHandler(logging.StreamHandler())

app = FastAPI(title="QKD μ-Otimizador", version="1.0.0")
db.init()


# ---------------------------------------------------------------- erros
@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError):
    log.warning("entrada inválida: %s", exc)
    return JSONResponse(status_code=422, content={"erro": str(exc)})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        campo = ".".join(str(x) for x in e.get("loc", [])[1:]) or "corpo"
        msgs.append(f"{campo}: {e.get('msg')}")
    log.warning("validação falhou: %s", msgs)
    return JSONResponse(status_code=422, content={"erro": "Dados inválidos — " + "; ".join(msgs)})


@app.exception_handler(Exception)
async def generic_handler(_: Request, exc: Exception):
    log.exception("erro inesperado")
    return JSONResponse(status_code=500, content={"erro": "Erro interno ao calcular. Veja logs/app.log."})


@app.middleware("http")
async def access_log(request: Request, call_next):
    t0 = time.perf_counter()
    resp = await call_next(request)
    if request.url.path.startswith("/api"):
        log.info("%s %s → %s (%.0f ms)", request.method, request.url.path, resp.status_code,
                 1000 * (time.perf_counter() - t0))
    return resp


# ---------------------------------------------------------------- schemas
class OtimizarIn(BaseModel):
    nome: str = Field("Simulação", max_length=120)
    preset: str | None = None
    L: float = Field(50, ge=0, le=500, description="distância em km")
    eta_bob: float = Field(0.045, gt=0, le=1)
    alpha: float = Field(0.21, ge=0, le=1)
    Y0: float = Field(1.7e-6, gt=0, lt=0.01)
    e_d: float = Field(0.033, gt=0, lt=0.5)
    f: float = Field(1.22, ge=1, le=2)
    q: float = Field(0.5, gt=0, le=1)
    rep_rate_mhz: float = Field(10, gt=0, le=10_000, description="taxa de repetição do laser")
    salvar: bool = True


def _clean(x):
    """Converte NaN/inf para None (JSON válido)."""
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return x


# ---------------------------------------------------------------- rotas
@app.get("/api/presets")
def presets():
    return PRESETS


@app.get("/api/formulas")
def formulas():
    return latex_formulas()


@app.post("/api/otimizar")
def otimizar(inp: OtimizarIn):
    p = Params(L=inp.L, eta_bob=inp.eta_bob, alpha=inp.alpha, Y0=inp.Y0, e_d=inp.e_d, f=inp.f, q=inp.q)
    p.validate()
    t0 = time.perf_counter()

    opt = find_optimum(p)
    g_mu, g_R = grid_search(p)
    simp = simplified(p)
    sens = sensitivity(p, opt.mu_star) if opt.feasible else None
    Lmax = max_distance(p)

    # curvas para os gráficos
    mus = np.linspace(0.005, MU_MAX, 240)
    Rmu = R_vec(mus, p)
    L_end = max(10.0, min(500.0, math.ceil((Lmax if Lmax > 0 else inp.L) * 1.08 / 5) * 5))
    Ls = np.linspace(0, L_end, 70)
    dist = [optimal_rate_at(float(x), p) for x in Ls]

    taxa_bps = opt.R_star * inp.rep_rate_mhz * 1e6 if opt.feasible else 0.0
    res = {
        "entrada": inp.model_dump(),
        "otimo": {
            "mu_star": opt.mu_star, "R_star": opt.R_star, "d2R_star": opt.d2R_star, "viavel": opt.feasible,
            "metodo": opt.method, "mensagem": opt.message, "intervalo_inicial": opt.bracket,
            "iteracoes": opt.newton_iters, "fronteiras": opt.boundary,
            "taxa_bps": taxa_bps, "taxa_kbps": taxa_bps / 1e3,
        },
        "referencia_grade": {"mu_star": g_mu, "R_star": g_R, "diferenca_mu": abs(g_mu - opt.mu_star)},
        "simplificado": simp,
        "sensibilidade": sens,
        "L_max_km": Lmax,
        "curva_mu": {"mu": mus.tolist(), "R": [_clean(float(v)) for v in Rmu]},
        "curva_L": {"L": Ls.tolist(), "mu_star": [d[0] for d in dist], "R_star": [d[1] for d in dist]},
        "tempo_ms": round(1000 * (time.perf_counter() - t0), 1),
    }

    if inp.salvar:
        res["id"] = db.insert(dict(
            nome=inp.nome, preset=inp.preset, L_km=inp.L, eta_bob=inp.eta_bob, alpha=inp.alpha, Y0=inp.Y0,
            e_d=inp.e_d, f=inp.f, q=inp.q, rep_rate_mhz=inp.rep_rate_mhz, mu_otimo=opt.mu_star,
            R_otimo=opt.R_star, taxa_kbps=taxa_bps / 1e3, viavel=int(opt.feasible), L_max_km=Lmax,
            detalhes={"otimo": res["otimo"], "simplificado": simp, "sensibilidade": sens},
        ))
    log.info("otimização L=%.1f km → μ*=%.4f R*=%.3e viável=%s", inp.L, opt.mu_star, opt.R_star, opt.feasible)
    return res


@app.get("/api/simulacoes")
def listar():
    return db.list_all()


@app.get("/api/simulacoes/{sid}")
def obter(sid: int):
    rec = db.get(sid)
    if not rec:
        raise HTTPException(404, detail="Simulação não encontrada")
    return rec


@app.delete("/api/simulacoes/{sid}")
def apagar(sid: int):
    if not db.delete(sid):
        raise HTTPException(404, detail="Simulação não encontrada")
    return {"ok": True}


@app.get("/api/exportar")
def exportar(formato: str = "csv"):
    rows = db.list_all(limit=100_000)
    if formato == "json":
        return JSONResponse(rows, headers={"Content-Disposition": "attachment; filename=simulacoes.json"})
    if formato != "csv":
        raise HTTPException(400, detail="formato deve ser csv ou json")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=db.COLUMNS)
    w.writeheader()
    w.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=simulacoes.csv"})


@app.post("/api/importar")
def importar(registros: list[dict]):
    obrig = {"nome", "L_km", "eta_bob", "alpha", "Y0", "e_d", "f", "q", "mu_otimo", "R_otimo"}
    ok, erros = 0, []
    for i, r in enumerate(registros):
        falta = obrig - set(r)
        if falta:
            erros.append(f"registro {i}: faltam campos {sorted(falta)}")
            continue
        r.setdefault("rep_rate_mhz", 10)
        r.setdefault("taxa_kbps", r["R_otimo"] * r["rep_rate_mhz"] * 1e3)
        r.setdefault("viavel", int(r["R_otimo"] > 0))
        db.insert(r)
        ok += 1
    log.info("importação: %d ok, %d erros", ok, len(erros))
    return {"importados": ok, "erros": erros}


@app.get("/api/selftest")
def run_selftest():
    t0 = time.perf_counter()
    res = selftest.run_all()
    passed = sum(r["passou"] for r in res)
    log.info("selftest: %d/%d passaram", passed, len(res))
    return {"total": len(res), "passaram": passed, "ms": round(1000 * (time.perf_counter() - t0), 1), "testes": res}


@app.get("/api/saude")
def saude():
    return {"status": "ok"}


# ---------------------------------------------------------------- front
app.mount("/static", StaticFiles(directory=FRONT), name="static")


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONT, "index.html"))
