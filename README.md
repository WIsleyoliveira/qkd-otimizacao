# QKD μ-Otimizador

Sistema full stack que calcula a **intensidade ótima do laser (μ\*)** em um enlace de
distribuição quântica de chaves (QKD, protocolo BB84 com estados-isca) usando
**Cálculo 1**: derivada, ponto crítico, teste da 2ª derivada, análise de fronteira,
método de Newton e derivação implícita. As derivadas são feitas com **SymPy**.

## 1. Problema

No BB84 com laser atenuado, o número de fótons por pulso segue Poisson com média μ:

- se μ for **pequeno**, a maioria dos pulsos chega vazia e a chave sai lenta;
- se μ for **grande**, aparecem pulsos com 2 ou mais fótons e um espião pode roubar um deles (ataque PNS), o que reduz a parte segura da chave.

Existe portanto um μ\* que **maximiza a taxa de chave segura** R(μ).

**Persona:** Carla Menezes, coordenadora de Segurança da Informação do Banco Horizonte
(fictício). Ela precisa ligar dois data centers por fibra e não sabe que μ configurar.
A meta dela é uma taxa ≥ 1 kbps com margem de distância conhecida.

## 2. Modelo matemático

Variável de decisão: μ ∈ (0, 2]. Parâmetros: distância L, η_Bob, α, Y₀, e_d, f, q.

```
η    = η_Bob · 10^(−αL/10)
Q_μ  = Y₀ + 1 − e^(−ημ)
E_μ  = [e₀Y₀ + e_d(1 − e^(−ημ))] / Q_μ        (e₀ = 1/2)
Y₁   = Y₀ + η ,   e₁ = (e₀Y₀ + e_d η)/Y₁
R(μ) = q · [ −Q_μ · f · H₂(E_μ) + Y₁ μ e^(−μ) (1 − H₂(e₁)) ]
```

O sistema faz os seguintes passos:

1. O SymPy calcula `R'(μ)` e `R''(μ)` simbolicamente.
2. Uma varredura do sinal de R' isola o intervalo com a raiz (Teorema do Valor Intermediário).
3. O **método de Newton**, protegido por bissecção, resolve R'(μ) = 0.
4. Verifica **R''(μ\*) < 0** e compara R(μ\*) com as fronteiras do domínio.
5. Compara o resultado com a **busca exaustiva** (200 001 pontos) como solução de referência.
6. Calcula a **sensibilidade** por derivação implícita: dμ\*/dL = −R_μL / R_μμ. Pelo teorema do envelope, dR\*/dL = ∂R/∂L.
7. Calcula a **distância máxima** L_max (bissecção em R\*(L) = 0).

**Modelo simplificado (Cálculo 1 puro):** para distâncias curtas,
`R_s(μ) = qημ(A e^(−μ) − B)`. Então `R_s'(μ) = 0 ⇔ A e^(−μ)(1 − μ) = B`, e a solução fechada é
`μ* = 1 − W(e·B/A)` (função W de Lambert), com `R_s'' = qηA e^(−μ)(μ − 2) < 0`.

## 3. Validação com dados reais

Os parâmetros vêm de experimentos publicados e foram conferidos na Tabela 1 de Ma et al. (2005):

| Dados | η_Bob | α (dB/km) | Y₀ | e_d | Repetição | μ\* (50 km) | L_max |
|---|---|---|---|---|---|---|---|
| GYS (Gobby et al., 2004) | 0,045 | 0,21 | 1,7×10⁻⁶ | 3,3% | 2 MHz | 0,479 | 142,2 km |
| KTH (Bourennane et al., 1999) | 0,143 | 0,20 | 4×10⁻⁴ | 1% | 0,1 MHz | 0,732 | 69,1 km |

Comparação com os valores publicados no artigo para GYS:

| Grandeza | Este trabalho | Ma et al. (2005) |
|---|---|---|
| μ\* (f = 1,22) | 0,479 | ≈ 0,48 |
| μ\* (f = 1) | 0,544 | ≈ 0,54 |
| L_max (decoy assintótico) | 142,21 km | 142,05 km (erro de 0,11%) |

## 4. Requisitos

- Python 3.10+
- Dependências listadas em `requirements.txt`: FastAPI, Uvicorn, SymPy, NumPy, pytest e httpx; para gerar o relatório, também matplotlib, reportlab, pypdf e Pillow

## 5. Instalação e execução

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.main:app --port 8765
```

Depois abra **http://localhost:8765**.

## 6. Exemplos de uso

**Pela interface**

1. Escolha o conjunto de dados (GYS), ajuste a distância e clique em **Calcular μ ótimo**.
2. Na aba **Como a solução foi escolhida** aparecem a função, a tabela de iterações de Newton, o teste da 2ª derivada, as fronteiras, a solução por W de Lambert e a sensibilidade.
3. Na aba **Validação & Testes**, o botão **Rodar todos os testes** executa as 11 verificações do modelo.

**Pela API**

```bash
curl -X POST localhost:8765/api/otimizar -H "Content-Type: application/json" \
  -d '{"L":50,"eta_bob":0.045,"alpha":0.21,"Y0":1.7e-6,"e_d":0.033,"f":1.22,"q":0.5,"rep_rate_mhz":10}'
```

| Método | Rota | Descrição |
|---|---|---|
| POST | `/api/otimizar` | calcula μ\*, R\*, L_max, sensibilidade e curvas; salva no histórico |
| GET | `/api/simulacoes` · `/api/simulacoes/{id}` | lista ou detalha simulações |
| DELETE | `/api/simulacoes/{id}` | remove uma simulação |
| GET | `/api/exportar?formato=csv\|json` | exporta o histórico |
| POST | `/api/importar` · `/api/importar-csv` | importa simulações em JSON ou CSV |
| GET | `/api/selftest` | roda a bateria de verificação |
| GET | `/api/presets` · `/api/formulas` | dados reais e fórmulas em LaTeX |

## 7. Reproduzir os experimentos com SymPy

```bash
python -m scripts.experimentos_sympy   # imprime derivadas e gera data/experimentos.csv
python -m pytest -q                    # 21 testes: modelo + API
```

O arquivo `backend/model.py` contém todo o modelo simbólico. Para explorar no terminal:

```python
from backend.model import R, dR, d2R, mu, R_simp, dR_simp, mu_star_simp
import sympy as sp
sp.pprint(dR_simp); sp.pprint(mu_star_simp)
```

## 8. Relatório em PDF

O relatório está em `relatorio/relatorio_qkd.pdf`. Ele é gerado por um script que recalcula todos os números e gráficos a partir do modelo:

```bash
python -m relatorio.gerar_relatorio
```

Para trocar os dados da capa (instituição, professor, autores), edite o dicionário `CAPA` no início de `relatorio/gerar_relatorio.py` e rode o comando de novo.

## 9. Estrutura de arquivos e banco

```
backend/  model.py (SymPy) · main.py (API) · db.py (SQLite) · selftest.py
frontend/ index.html · app.js · style.css   (Chart.js + KaTeX via CDN)
scripts/  experimentos_sympy.py
relatorio/ gerar_relatorio.py · relatorio_qkd.pdf · figuras/
tests/    test_model.py · test_api.py
data/     qkd.db (SQLite) · experimentos.csv
logs/     app.log
```

Tabela `simulacoes` (SQLite, `data/qkd.db`):

| coluna | tipo | descrição |
|---|---|---|
| id | INTEGER PK | identificador |
| criado_em | TEXT | data ISO-8601 UTC |
| nome, preset | TEXT | nome da simulação e conjunto de dados |
| L_km, eta_bob, alpha, Y0, e_d, f, q, rep_rate_mhz | REAL | entradas |
| mu_otimo, R_otimo, taxa_kbps, L_max_km | REAL | resultados |
| viavel | INTEGER | 1 se R\* > 0 |
| detalhes_json | TEXT | iterações de Newton, modelo simplificado, sensibilidade |

**Importar e exportar:** use os botões da aba Histórico (Exportar CSV, Exportar JSON, Importar CSV ou JSON) ou as rotas `/api/exportar`, `/api/importar` (JSON) e `/api/importar-csv` (texto CSV). Os dois formatos exportados podem ser reimportados diretamente. Linhas com valores fisicamente impossíveis são ignoradas, com uma explicação em português.

**Persistência após F5:** as simulações ficam no SQLite. Ao atualizar a página, o último cenário salvo é restaurado automaticamente no formulário.
O JSON exportado pode ser reimportado diretamente. Para importar, cada registro precisa de
`nome, L_km, eta_bob, alpha, Y0, e_d, f, q, mu_otimo, R_otimo`.

## 10. Tratamento de erros e logs

- As entradas são validadas pelo Pydantic e pelo `Params.validate()`. Uma entrada inválida devolve HTTP 422 com uma mensagem clara em português, que diz o campo, o limite, o valor digitado e o motivo físico. Exemplo: "Erro óptico (e_d) deve ser menor que 0,5 (você digitou 0,7): com 50% ou mais de erro o canal não carrega informação." A interface destaca o campo em vermelho.
- Quando a distância passa do limite, o sistema informa "sem chave segura" e mostra o alcance máximo.
- Qualquer exceção é registrada em `logs/app.log` e devolvida como erro 500 amigável. Todas as requisições também são registradas.

## 11. Limitações e trabalhos futuros

- O modelo é **assintótico** (chave infinita): não inclui efeitos de tamanho finito.
- Os estados-isca são tratados como infinitos e ideais. Na prática se usam 2 ou 3 intensidades.
- Trabalhos futuros: otimizar também a intensidade do decoy (duas variáveis, Cálculo 2) e incluir *afterpulsing* e janelas de detecção.

## Referências

- C. H. Bennett, G. Brassard, *Quantum cryptography: Public key distribution and coin tossing*, Proc. IEEE ICCSSP (1984).
- H.-K. Lo, X. Ma, K. Chen, *Decoy State Quantum Key Distribution*, Phys. Rev. Lett. **94**, 230504 (2005).
- X. Ma, B. Qi, Y. Zhao, H.-K. Lo, *Practical decoy state for quantum key distribution*, Phys. Rev. A **72**, 012326 (2005).
- D. Gottesman, H.-K. Lo, N. Lütkenhaus, J. Preskill, *Security of QKD with imperfect devices*, Quantum Inf. Comput. **4**, 325 (2004).
- C. Gobby, Z. L. Yuan, A. J. Shields, Appl. Phys. Lett. **84**, 3762 (2004).

## Licença

MIT. Veja o arquivo `LICENSE`.
