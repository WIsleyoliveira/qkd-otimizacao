import os, tempfile
# banco isolado para os testes
os.environ["QKD_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
