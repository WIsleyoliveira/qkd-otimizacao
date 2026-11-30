from fastapi.testclient import TestClient
from backend.main import app

c = TestClient(app)
GYS = dict(eta_bob=0.045, alpha=0.21, Y0=1.7e-6, e_d=0.033, f=1.22, q=0.5)


def test_otimizar_e_persistir():
    r = c.post("/api/otimizar", json={**GYS, "L": 50, "nome": "teste", "rep_rate_mhz": 10})
    assert r.status_code == 200
    j = r.json()
    assert 0.45 < j["otimo"]["mu_star"] < 0.52 and j["otimo"]["viavel"]
    assert j["otimo"]["d2R_star"] < 0
    assert abs(j["referencia_grade"]["mu_star"] - j["otimo"]["mu_star"]) < 1e-4
    assert c.get(f"/api/simulacoes/{j['id']}").json()["nome"] == "teste"


def test_entrada_invalida_retorna_422_com_mensagem():
    r = c.post("/api/otimizar", json={**GYS, "L": 50, "e_d": 0.8})
    assert r.status_code == 422 and "e_d" in r.json()["erro"]
    r = c.post("/api/otimizar", json={**GYS, "L": "abc"})
    assert r.status_code == 422


def test_inviavel_alem_do_alcance():
    j = c.post("/api/otimizar", json={**GYS, "L": 200, "salvar": False}).json()
    assert j["otimo"]["viavel"] is False and j["otimo"]["taxa_kbps"] == 0


def test_exportar_importar():
    csv = c.get("/api/exportar?formato=csv")
    assert csv.status_code == 200 and csv.text.startswith("id,")
    dados = c.get("/api/exportar?formato=json").json()
    n = len(dados)
    r = c.post("/api/importar", json=[{k: v for k, v in dados[0].items() if k != "id"}, {"nome": "incompleto"}]).json()
    assert r["importados"] == 1 and len(r["erros"]) == 1
    assert len(c.get("/api/simulacoes").json()) == n + 1


def test_404():
    assert c.get("/api/simulacoes/999999").status_code == 404


def test_selftest_endpoint():
    j = c.get("/api/selftest").json()
    assert j["passaram"] == j["total"]
