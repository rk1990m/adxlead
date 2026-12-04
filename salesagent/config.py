"""Loads config.yaml and .env."""
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:  # optional
    pass


def env(name, default=""):
    return os.environ.get(name, default).strip()


def load_config(path=None):
    path = Path(path or env("SALESAGENT_CONFIG") or ROOT / "config.yaml")
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        path = ROOT / "config.example.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
