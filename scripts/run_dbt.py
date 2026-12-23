"""Run dbt with this project's profile and local environment settings."""

import os
import sys
from pathlib import Path

from dbt.cli.main import cli
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "dbt_project"

if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    os.chdir(PROJECT)
    os.environ["DBT_PROFILES_DIR"] = str(PROJECT)
    cli(args=sys.argv[1:])
