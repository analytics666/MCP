import re
import shutil
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS = {".jpg", ".jpeg", ".png"}
MAX_UPLOAD = 10 * 1024 * 1024


def validate_id(request_id):
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ValueError("Invalid quotation request ID.")


def upload_path(request_id, extension):
    validate_id(request_id)
    if extension not in EXTENSIONS:
        raise ValueError("Upload a JPEG or PNG bill image.")
    return ROOT / "temp" / (request_id + extension)


def work_dir(request_id):
    validate_id(request_id)
    return ROOT / "work" / request_id


def save_upload(name, data):
    if not 0 < len(data) <= MAX_UPLOAD:
        raise ValueError("Upload a non-empty bill image under 10 MB.")
    request_id = uuid4().hex
    path = upload_path(request_id, Path(name).suffix.lower())
    path.parent.mkdir(exist_ok=True)
    with path.open("xb") as file:
        try:
            file.write(data)
        except OSError:
            file.close()
            path.unlink(missing_ok=True)
            raise
    return request_id, path


def cleanup(request_id):
    for extension in EXTENSIONS:
        upload_path(request_id, extension).unlink(missing_ok=True)
    shutil.rmtree(work_dir(request_id), ignore_errors=True)


def purge_old_files():
    cutoff = time.time() - 3600
    for folder in ("temp", "work"):
        for entry in (ROOT / folder).glob("*"):
            try:
                if not re.fullmatch(r"[0-9a-f]{32}", entry.stem) or entry.stat().st_mtime >= cutoff:
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except OSError:
                continue
