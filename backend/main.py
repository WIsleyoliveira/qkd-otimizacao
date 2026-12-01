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


# Nome amigável, unidade e explicação física de cada campo (usados nas mensagens de erro)
CAMPOS = {
    "L": ("Distância da fibra (L)", "km", "a distância não pode ser negativa e o modelo vai até 500 km"),
    "eta_bob": ("Eficiência do detector (η_Bob)", "", "é uma probabilidade, entre 0 e 1"),
    "alpha": ("Perda da fibra (α)", "dB/km", "fibras ópticas reais ficam entre 0,15 e 0,35 dB/km"),
    "Y0": ("Contagem escura (Y₀)", "", "é uma probabilidade por pulso, tipicamente entre 10⁻⁷ e 10⁻³"),
    "e_d": ("Erro óptico (e_d)", "", "com 50% ou mais de erro o canal não carrega informação"),
    "f": ("Ineficiência da correção de erros (f)", "", "1 é o limite teórico; valores reais ficam entre 1,05 e 1,5"),
    "q": ("Fração de bases compatíveis (q)", "", "no BB84 padrão é 0,5"),
    "rep_rate_mhz": ("Taxa de repetição do laser", "MHz", "o laser precisa emitir pulsos (valor maior que zero)"),
    "nome": ("Nome da simulação", "", "use no máximo 120 caracteres"),
    "salvar": ("Opção salvar", "", "deve ser verdadeiro ou falso"),
}


def _num(x) -> str:
    return f"{x:g}".replace(".", ",") if isinstance(x, (int, float)) else str(x)


def mensagem_erro(e: dict) -> str:
    """Traduz um erro do Pydantic para uma frase clara em português."""
    loc = [str(x) for x in e.get("loc", []) if x != "body"]
    chave = loc[-1] if loc else ""
    nome, unidade, dica = CAMPOS.get(chave, (chave or "Dados enviados", "", ""))
    u = f" {unidade}" if unidade else ""
    ctx, tipo, valor = e.get("ctx") or {}, e.get("type", ""), e.get("input")
    if tipo == "missing":
        msg = f"{nome} não foi informado"
    elif tipo in ("float_parsing", "float_type", "int_parsing", "int_type"):
        msg = f"{nome} precisa ser um número (você digitou “{valor}”)"
    elif tipo == "finite_number":
        msg = f"{nome} precisa ser um número finito"
    elif tipo == "greater_than_equal":
        msg = f"{nome} deve ser maior ou igual a {_num(ctx.get('ge'))}{u} (você digitou {_num(valor)})"
    elif tipo == "greater_than":
        msg = f"{nome} deve ser maior que {_num(ctx.get('gt'))}{u} (você digitou {_num(valor)})"
    elif tipo == "less_than_equal":
        msg = f"{nome} deve ser no máximo {_num(ctx.get('le'))}{u} (você digitou {_num(valor)})"
    elif tipo == "less_than":
        msg = f"{nome} deve ser menor que {_num(ctx.get('lt'))}{u} (você digitou {_num(valor)})"
    elif tipo == "string_too_long":
        msg = f"{nome} é longo demais"
    elif tipo in ("bool_parsing", "bool_type"):
        msg = f"{nome} deve ser verdadeiro ou falso"
    elif tipo in ("list_type", "dict_type", "model_type", "json_invalid"):
        msg = "O formato dos dados enviados não é válido"
    else:
        msg = f"{nome} tem um valor inválido"
    return f"{msg}: {dica}." if dica and tipo not in ("list_type", "dict_type", "model_type", "json_invalid") else f"{msg}."


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    msgs = [mensagem_erro(e) for e in exc.errors()]
    campos = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc") and str(e["loc"][-1]) in CAMPOS})
    log.warning("validação falhou: %s", msgs)
    return JSONResponse(status_code=422, content={"erro": " ".join(msgs), "erros": msgs, "campos": campos})


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"erro": str(exc.detail)})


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


OBRIG = ["nome", "L_km", "eta_bob", "alpha", "Y0", "e_d", "f", "q", "mu_otimo", "R_otimo"]
NUMERICOS = ["L_km", "eta_bob", "alpha", "Y0", "e_d", "f", "q", "rep_rate_mhz", "mu_otimo", "R_otimo", "taxa_kbps",
             "L_max_km"]


def _importar(registros: list[dict]) -> dict:
    """Valida e grava registros vindos de JSON ou CSV. Linhas com problema são puladas com explicação."""
    ok, erros = 0, []
    for i, bruto in enumerate(registros, start=1):
        if not isinstance(bruto, dict):
            erros.append(f"Linha {i}: não é um registro de simulação.")
            continue
        r = {k: v for k, v in bruto.items() if k in db.COLUMNS and k != "id"}
        falta = [c for c in OBRIG if r.get(c) in (None, "")]
        if falta:
            erros.append(f"Linha {i}: faltam os campos {', '.join(falta)}.")
            continue
        try:
            for c in NUMERICOS:
                if r.get(c) in (None, ""):
                    r[c] = None
                else:
                    r[c] = float(str(r[c]).replace(",", "."))
            r["rep_rate_mhz"] = r["rep_rate_mhz"] or 10.0
            Params(L=r["L_km"], eta_bob=r["eta_bob"], alpha=r["alpha"], Y0=r["Y0"], e_d=r["e_d"], f=r["f"],
                   q=r["q"]).validate()
        except ValueError as e:
            msg = str(e) if "deve" in str(e) else "há um valor que não é número."
            erros.append(f"Linha {i} ({r.get('nome')}): {msg}")
            continue
        if r["taxa_kbps"] is None:
            r["taxa_kbps"] = max(r["R_otimo"], 0) * r["rep_rate_mhz"] * 1e3
        v = r.get("viavel")
        r["viavel"] = int(str(v).strip().lower() in ("1", "true", "sim")) if v not in (None, "") else int(r["R_otimo"] > 0)
        db.insert(r)
        ok += 1
    log.info("importação: %d ok, %d erros", ok, len(erros))
    return {"importados": ok, "erros": erros}


@app.post("/api/importar")
def importar(registros: list[dict]):
    return _importar(registros)


@app.post("/api/importar-csv")
async def importar_csv(request: Request):
    try:
        texto = (await request.body()).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, detail="O arquivo não está em texto UTF-8. Exporte o CSV pelo próprio sistema.")
    linhas = list(csv.DictReader(io.StringIO(texto)))
    if not linhas:
        raise HTTPException(400, detail="O arquivo CSV está vazio ou não tem a linha de cabeçalho.")
    return _importar(linhas)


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
