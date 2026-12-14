"""Bersihkan profil tamu yang tidak aktif melampaui masa retensi (default 30 hari)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND_SRC = str(_ROOT / "backend" / "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from beasiswa.config import GUEST_DB_FILE, guest_retention_days  # noqa: E402
from beasiswa.profile.repository import GuestProfileStore  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hapus profil tamu ScholarSearch yang kedaluwarsa.")
    parser.add_argument("--db", type=Path, default=GUEST_DB_FILE, help="Lokasi file SQLite profil tamu.")
    parser.add_argument(
        "--days",
        type=int,
        default=guest_retention_days(),
        help="Batas hari tidak aktif sebelum dihapus (default 30).",
    )
    args = parser.parse_args(argv)
    store = GuestProfileStore(args.db, retention_days=args.days)
    deleted = store.purge_expired(retention_days=args.days)
    print(f"Profil tamu kedaluwarsa dihapus: {deleted} (tersisa: {store.count()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
