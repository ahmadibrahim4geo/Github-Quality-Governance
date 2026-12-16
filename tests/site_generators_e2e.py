"""Exercise actual generator builds from a temporary documentation source tree."""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gqg_docs


def verify_generator(generator: str) -> dict:
    executable = shutil.which(generator)
    if executable:
        command = [executable]
    elif generator == "mkdocs" and importlib.util.find_spec("mkdocs") is not None:
        command = [sys.executable, "-m", "mkdocs"]
    else:
        return {"generator": generator, "status": "BLOCKED", "reason": "Native generator executable unavailable"}
    with tempfile.TemporaryDirectory(prefix=f"gqg-{generator}-") as temp:
        root = Path(temp)
        (root / "README.md").write_text("# Generator demo\n", encoding="utf-8")
        (root / "VERSION").write_text("2.0.0\n", encoding="utf-8")
        if generator == "mkdocs":
            (root / "mkdocs.yml").write_text("site_name: Generator demo\n", encoding="utf-8")
            source, suffix = root / "docs/index.md", ""
        elif generator == "hugo":
            (root / "hugo.toml").write_text('baseURL = "https://example.com/demo/"\n', encoding="utf-8")
            layout = root / "layouts/home.html"
            layout.parent.mkdir()
            layout.write_text('<html lang="en" dir="ltr"><title>Demo</title><body>{{ .Content }}</body></html>', encoding="utf-8")
            source, suffix = root / "content/_index.md", ""
        else:
            (root / "_config.yml").write_text("title: Generator demo\n", encoding="utf-8")
            layout = root / "_layouts/default.html"
            layout.parent.mkdir()
            layout.write_text('<html lang="en" dir="ltr"><title>Demo</title><body>{{ content }}</body></html>', encoding="utf-8")
            source, suffix = root / "index.md", "---\nlayout: default\n---\n"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(suffix + "# Manual introduction\n\n<!-- GQG:AUTO:START -->\nOld version\n<!-- GQG:AUTO:END -->\n", encoding="utf-8")
        discovery = gqg_docs.discover_docs(root)
        landing = root / discovery["landing_page"]
        version = subprocess.run([*command, "version" if generator == "hugo" else "--version"],
                                 capture_output=True, text=True, check=True, timeout=30)
        first = gqg_docs.sync_docs(root)
        if not first.get("verification", {}).get("ok"):
            return {"generator": generator, "status": "FAIL", "reason": first.get("error"),
                    "errors": first.get("verification", {}).get("errors", [])}
        for file in (source, landing):
            contents = file.read_text(encoding="utf-8")
            assert "Manual introduction" in contents and "2.0.0" in contents and "Old version" not in contents, file.name
        output = landing.read_bytes()
        second = gqg_docs.sync_docs(root)
        assert second.get("verification", {}).get("ok") and not second["changed"] and output == landing.read_bytes(), second
        return {"generator": generator, "status": "PASS", "version": (version.stdout or version.stderr).strip(),
                "source": str(source.relative_to(root)), "landing": discovery["landing_page"], "idempotent": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generators", choices=["mkdocs", "hugo", "jekyll"], nargs="+")
    results = [verify_generator(name) for name in parser.parse_args().generators]
    print(json.dumps(results, indent=2))
    sys.exit(any(result["status"] != "PASS" for result in results))
