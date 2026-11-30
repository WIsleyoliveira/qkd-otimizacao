"""Executa a mesma bateria da interface (aba Validação & Testes) via pytest."""
import pytest
from backend import db, selftest

db.init()


@pytest.mark.parametrize("nome,fn", selftest.TESTS, ids=[n for n, _ in selftest.TESTS])
def test_bateria(nome, fn):
    ok, detalhe = fn()
    assert ok, detalhe
