"""Собирает версию без сервера: папку demo для сайта и один файл «Прототип.html»."""
import base64
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

ROOT = Path(__file__).parent
DEMO = ROOT / "demo"

shutil.copytree(ROOT / "app" / "static", DEMO, dirs_exist_ok=True)
shutil.copy(ROOT / "demo_src" / "demo.js", DEMO)

page = (DEMO / "index.html").read_text(encoding="utf-8")
app_script = '<script type="module" src="app.js"></script>'
assert app_script in page
page = page.replace(app_script, f'<script type="module" src="demo.js"></script>\n{app_script}')
(DEMO / "index.html").write_text(page, encoding="utf-8", newline="\n")

with tempfile.TemporaryDirectory() as folder, TestClient(create_app(Path(folder) / "demo.db")) as client:
    bounds = client.get("/api/catalog").json()["bounds"]
    query = f"?date_from={bounds['date_from']}&date_to={bounds['date_to']}"
    urls = ["/api/catalog", f"/api/report{query}", f"/api/journal{query}"]
    snapshot = {url: client.get(url).json() for url in urls}
(DEMO / "snapshot.json").write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")

with zipfile.ZipFile(DEMO / "app.zip", "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted((ROOT / "app").rglob("*")):
        if path.suffix in {".py", ".sql", ".json"} or path.name == "index.html":
            archive.write(path, path.relative_to(ROOT))


def data_url(name, kind):
    return f"data:{kind};base64," + base64.b64encode((DEMO / name).read_bytes()).decode()


demo_js = (DEMO / "demo.js").read_text(encoding="utf-8")
demo_js = demo_js.replace("snapshot.json", data_url("snapshot.json", "application/json"))
demo_js = demo_js.replace("app.zip", data_url("app.zip", "application/zip"))
app_js = (DEMO / "app.js").read_text(encoding="utf-8")
style = (DEMO / "style.css").read_text(encoding="utf-8")
for tag, content in [
    ('<link rel="stylesheet" href="style.css">', f"<style>\n{style}</style>"),
    ('<script type="module" src="demo.js"></script>', f'<script type="module">\n{demo_js}</script>'),
    (app_script, f'<script type="module">\n{app_js}</script>'),
]:
    assert tag in page
    page = page.replace(tag, content)
(ROOT / "Прототип.html").write_text(page, encoding="utf-8", newline="\n")
print("Готово: demo/ и один файл с прототипом")
