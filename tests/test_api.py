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


def test_mensagens_de_erro_em_portugues():
    casos = {
        "L": (-10, "Distância da fibra (L) deve ser maior ou igual a 0 km"),
        "e_d": (0.7, "Erro óptico (e_d) deve ser menor que 0,5"),
        "rep_rate_mhz": (0, "Taxa de repetição do laser deve ser maior que 0 MHz"),
    }
    for campo, (valor, esperado) in casos.items():
        r = c.post("/api/otimizar", json={**GYS, "L": 50, campo: valor, "salvar": False})
        j = r.json()
        assert r.status_code == 422 and esperado in j["erro"], j
        assert j["campos"] == [campo]
        assert "Input should" not in j["erro"]
    j = c.post("/api/otimizar", json={**GYS, "L": "abc"}).json()
    assert "precisa ser um número" in j["erro"] and "abc" in j["erro"]


def test_404_em_portugues():
    assert c.get("/api/simulacoes/999999").json()["erro"] == "Simulação não encontrada"


def test_importar_csv_exportado():
    c.post("/api/otimizar", json={**GYS, "L": 30, "nome": "csv, com vírgula"})
    antes = len(c.get("/api/simulacoes").json())
    csv_txt = c.get("/api/exportar?formato=csv").text
    r = c.post("/api/importar-csv", content=csv_txt.encode(), headers={"Content-Type": "text/csv"}).json()
    assert r["importados"] == antes and r["erros"] == []
    nomes = [s["nome"] for s in c.get("/api/simulacoes").json()]
    assert nomes.count("csv, com vírgula") == 2


def test_importar_rejeita_dados_impossiveis():
    reg = {"nome": "ruim", "L_km": 10, "eta_bob": 0.045, "alpha": 0.21, "Y0": 1.7e-6, "e_d": 0.9, "f": 1.22,
           "q": 0.5, "mu_otimo": 0.48, "R_otimo": 1e-3}
    r = c.post("/api/importar", json=[reg, {**reg, "nome": "texto", "L_km": "dez"}]).json()
    assert r["importados"] == 0 and len(r["erros"]) == 2
    assert "Erro óptico" in r["erros"][0] and "não é número" in r["erros"][1]
    r = c.post("/api/importar-csv", content=b"", headers={"Content-Type": "text/csv"})
    assert r.status_code == 400 and "vazio" in r.json()["erro"]
