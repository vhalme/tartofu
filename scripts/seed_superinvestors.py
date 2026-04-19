"""Load config/superinvestors.yaml into the superinvestors table.

Verifies each CIK against EDGAR's submissions API and logs mismatches between
the YAML-provided name and EDGAR's canonical name. Upserts by CIK (idempotent).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import yaml

from app.config import settings
from app.db import SessionLocal
from app.ingest.edgar import EdgarClient
from app.models import Superinvestor

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger("seed")

YAML_PATH = Path("config/superinvestors.yaml")


def main() -> int:
    if not YAML_PATH.exists():
        logger.error("Missing %s", YAML_PATH)
        return 1

    data = yaml.safe_load(YAML_PATH.read_text())
    entries = data.get("superinvestors", [])
    if not entries:
        logger.error("No superinvestors in %s", YAML_PATH)
        return 1

    client = EdgarClient(user_agent=settings.edgar_user_agent)
    session = SessionLocal()
    added, updated, skipped = 0, 0, 0

    try:
        for entry in entries:
            cik = entry["cik"].zfill(10)
            yaml_name = entry.get("name", "").strip()
            notes = entry.get("notes")

            try:
                submissions = client.submissions(cik)
                canonical_name = submissions.get("name", yaml_name).strip()
            except Exception as e:
                logger.error("CIK %s failed EDGAR lookup: %s", cik, e)
                skipped += 1
                continue

            if yaml_name and canonical_name.lower() != yaml_name.lower():
                logger.warning(
                    "CIK %s: YAML name %r != EDGAR name %r (using EDGAR)",
                    cik,
                    yaml_name,
                    canonical_name,
                )

            existing = session.query(Superinvestor).filter_by(cik=cik).one_or_none()
            if existing is None:
                session.add(Superinvestor(cik=cik, name=canonical_name, notes=notes, active=True))
                added += 1
                logger.info("ADD  %s  %s", cik, canonical_name)
            else:
                changed = False
                if existing.name != canonical_name:
                    existing.name = canonical_name
                    changed = True
                if notes and existing.notes != notes:
                    existing.notes = notes
                    changed = True
                if changed:
                    updated += 1
                    logger.info("UPD  %s  %s", cik, canonical_name)

        session.commit()
    finally:
        session.close()
        client.close()

    logger.info("Done. added=%d updated=%d skipped=%d", added, updated, skipped)
    return 0


if __name__ == "__main__":
    sys.exit(main())
