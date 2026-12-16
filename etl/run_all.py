import argparse
import logging

from etl.db import init_schema, log_etl_run
from etl.fetch_fred import run_fred_etl
from etl.fetch_treasury import run_treasury_etl
from etl.fetch_sec_capex import run_sec_capex_etl
from etl.fetch_market import run_market_etl

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("macro_etl")


def run_all(only: str = "all") -> None:
    logger.info("Initializing Neon PostgreSQL schema...")
    init_schema()

    jobs = {
        "fred": run_fred_etl,
        "treasury": run_treasury_etl,
        "sec_capex": run_sec_capex_etl,
        "market": run_market_etl,
    }
    selected = jobs.items() if only == "all" else [(only, jobs[only])]

    for name, fn in selected:
        logger.info("Starting ETL job: %s", name)
        try:
            res = fn()
            rows = int(res.get("rows_upserted", 0))
            err = res.get("errors", "")
            status = "partial" if err else "success"
            log_etl_run(name, status, rows, err)
            logger.info("Job %s finished (%s): %d rows upserted. %s", name, status, rows, err)
        except Exception as exc:
            log_etl_run(name, "failed", 0, str(exc))
            logger.exception("Job %s failed: %s", name, exc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Macro Dashboard ETL into Neon PostgreSQL")
    parser.add_argument("--only", choices=["all", "fred", "treasury", "sec_capex", "market"], default="all")
    args = parser.parse_args()
    run_all(only=args.only)
