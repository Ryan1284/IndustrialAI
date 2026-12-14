"""Container watcher. Read-only Windows export mount; transactional append-only import."""
import hashlib
import program_portal as portal
import tempfile
import time
from pathlib import Path
from datetime import datetime, timezone
from plc_auto_import import MAX_BYTES, load_export, connect, save_revision

SOURCE = Path('/exports/TestBed.L5X')
SECRET = Path('/run/secrets/plc_program_importer')

def log(message):
    print(datetime.now(timezone.utc).isoformat(), message, flush=True)

def signature(stat):
    return (stat.st_size, stat.st_mtime_ns, stat.st_ino)

def stable_snapshot(source):
    before = source.stat()
    if not 0 < before.st_size <= MAX_BYTES:
        raise ValueError('Export is empty or oversized')
    if time.time() - before.st_mtime < 10:
        return None
    with source.open('rb') as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) != before.st_size or signature(source.stat()) != signature(before):
        return None
    return raw

def process(raw, password, last):
    digest = hashlib.sha256(raw).hexdigest()
    if digest == last:
        return last
    with tempfile.TemporaryDirectory() as folder:
        snapshot = Path(folder) / 'TestBed.L5X'
        snapshot.write_bytes(raw)
        rev, entries = load_export(snapshot)
        if rev['revision_id'] != digest:
            raise RuntimeError('Snapshot hash mismatch')
        with connect(password) as conn:
            status = save_revision(conn, rev, entries)
    log(f'status={status} revision={digest[:12]} entries={len(entries)}')
    return digest

def main():
    password = SECRET.read_text(encoding='utf-8').strip()
    if not password:
        raise RuntimeError('Importer password file is empty')
    portal.serve(password)
    last = None
    log('Watching /exports/TestBed.L5X every 60 seconds')
    while True:
        try:
            if SOURCE.is_file():
                raw = stable_snapshot(SOURCE)
                if raw is not None:
                    last = process(raw, password, last)
                    portal.watched('checked')
            else:
                portal.watched('missing')
        except Exception as exc:
            portal.watched('failed')
            log(f'Import failed ({type(exc).__name__}): {str(exc)[:350]}; retrying next cycle')
        time.sleep(60)

if __name__ == '__main__':
    main()
