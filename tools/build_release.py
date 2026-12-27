"""Build a source-only release from a reviewed manifest, without using the Git index."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def build():
    names = (ROOT / "tools/release-files.txt").read_text(encoding="utf-8").splitlines()
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name in sorted(names):
            path = ROOT / name
            if (not name or path.resolve(strict=True) != path or not path.is_relative_to(ROOT)
                    or path.relative_to(ROOT).as_posix() != name or ".." in path.parts
                    or ".git" in path.parts or "__pycache__" in path.parts
                    or path.name.startswith(".env") and path.name != ".env.example"
                    or path.suffix.lower() in {".pyc", ".dpapi", ".bak", ".db"}
                    or ".sqlite" in name.lower()):
                raise ValueError(f"Unsafe release entry {name!r}")
            archive.writestr(ZipInfo(name), path.read_bytes(), compress_type=ZIP_DEFLATED)

    data = buffer.getvalue()
    digest = sha256(data).hexdigest()
    folder = ROOT / "dist"
    folder.mkdir(exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError("Use a local dist directory.")
    target = folder / f"mahayahay-{digest[:12]}.zip"
    with target.open("xb") as output:
        output.write(data)
    print(target.name, len(names), "files", "SHA256", digest)


if __name__ == "__main__":
    build()
