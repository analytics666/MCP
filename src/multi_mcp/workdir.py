"""
One private work folder per quotation request.

Every request gets its own id, and all its files (bill picture, charts, the PPTX) live in
<temp folder>/aviro_jobs/<id>/ . Two users working at the same time can never overwrite
each other's files, and one user can never download another user's quotation.

    job_id = new_job_id()      start a request (also deletes folders older than 2 hours)
    job_dir(job_id)            the folder of that request (created when missing)
    remove_job(job_id)         delete it when the request is finished
"""

import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path

WORK_ROOT = Path(tempfile.gettempdir()) / "aviro_jobs"
MAX_AGE_SECONDS = 2 * 60 * 60


def _checked(job_id):
    """The id comes from outside (tool arguments) -> allow only our own 32 hex characters."""
    if not re.fullmatch(r"[0-9a-f]{32}", str(job_id)):
        raise ValueError("Invalid job id.")
    return str(job_id)


def new_job_id():
    remove_old_jobs()
    return uuid.uuid4().hex


def job_dir(job_id):
    folder = WORK_ROOT / _checked(job_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def remove_job(job_id):
    shutil.rmtree(WORK_ROOT / _checked(job_id), ignore_errors=True)


def remove_old_jobs():
    if not WORK_ROOT.is_dir():
        return
    limit = time.time() - MAX_AGE_SECONDS
    for folder in WORK_ROOT.iterdir():
        try:
            if folder.stat().st_mtime < limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass          # already removed by another user's request
