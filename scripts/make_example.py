"""Make the finished review that every visitor of the online version can open at once (reporound/example.json).

    python scripts/make_example.py                          (reviews elijaharasavilli/chaosllm, without AI notes)

It is a normal review of a real public repo, saved with its date. Nothing in it is edited afterwards.
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reporound.config import Settings  # noqa: E402
from reporound.service import App  # noqa: E402
from reporound.store import Store  # noqa: E402

if __name__ == "__main__":
    ref = sys.argv[1] if len(sys.argv) > 1 else "elijaharasavilli/chaosllm"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = App(Settings(data_dir=Path(tmp)), store=Store(Path(tmp) / "x.db"))
        row = app.store.review(app.review_repo(ref, use_ai=False)["id"])
        app.store.db.close()
    row["id"] = "example"
    (ROOT / "reporound" / "example.json").write_text(json.dumps(row, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(row["repo"], row["score"])
