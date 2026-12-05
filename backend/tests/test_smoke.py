from fastapi.testclient import TestClient

from app.main import app
from app import seed


def setup_module(_mod=None):
    seed.初始化库()


client = TestClient(app)


def test_0_1_链核通过():
    assert client.post("/api/链面清匣").json()["ok"] is True
    r = client.post("/api/纳入目标件", json={"件名": "boot.o"}).json()
    assert r["ok"] is True
    r = client.post("/api/归并符号").json()
    assert r["ok"] is True and r["归并数"] >= 1
    while True:
        x = client.post("/api/写重定位").json()
        if not x.get("ok"):
            break
    r = client.post("/api/落盘映像").json()
    assert r["ok"] is True
    核 = client.get("/api/链核位").json()
    assert 核["核对位"] == "通过"


def test_半截脏未齐():
    client.post("/api/链面清匣")
    client.post("/api/纳入目标件", json={"件名": "boot.o"})
    client.post("/api/归并符号")
    while client.post("/api/写重定位").json().get("ok"):
        pass
    client.post("/api/落盘映像")
    client.post("/api/打半截链票")
    assert client.get("/api/链核位").json()["核对位"] == "未齐"


def test_列表目标匣():
    client.post("/api/链面清匣")
    client.post("/api/纳入目标件", json={"件名": "boot.o"})
    rows = client.get("/api/列表/目标匣").json()
    assert len(rows) == 1
