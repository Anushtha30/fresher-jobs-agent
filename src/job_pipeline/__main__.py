from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from .pipeline import export_records, run_pipeline
from .sources import PoliteHttpClient, load_sources


def main() -> None:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    root = Path(__file__).resolve().parents[2]
    config = Path(os.getenv("SOURCES_CONFIG", str(root / "sources.json")))
    destination = Path(os.getenv("OUTPUT_PATH", str(root / "data" / "verified_jobs.json")))
    if not config.is_file():
        raise FileNotFoundError(f"Source configuration not found: {config}")
    client = PoliteHttpClient()
    try:
        records = run_pipeline(load_sources(config), client)
        export_records(records, destination)
    finally:
        client.close()
    logging.getLogger(__name__).info("Exported %d verified jobs to %s", len(records), destination)


if __name__ == "__main__":
    main()
