"""Pure helpers of the on-prem push agent (scripts/onprem/s3_push/push_to_s3.py)."""
import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[2] / "scripts" / "onprem" / "s3_push" / "push_to_s3.py"


@pytest.fixture(scope="module")
def agent():
    spec = importlib.util.spec_from_file_location("push_to_s3", AGENT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_object_key_matches_ingest_trigger(agent):
    now = datetime(2026, 12, 20, 13, 5, 9)
    key = agent.object_key(now, "minute", "fujitsu")
    assert key == "incoming/Monitors_info2/20261220-130509-minute-fujitsu.csv.gz"
    assert key.startswith("incoming/") and key.endswith(".csv.gz")      # the S3 event filter
    assert key.count("/") == 2        # directly in the folder: the IAM policy denies incoming/Monitors_info2/*/*
    assert agent.object_key(now, "backfill", "fujitsu", datetime(2026, 12, 2)).endswith("-backfill-20261202-fujitsu.csv.gz")


def test_deep_check_due(agent):
    now = datetime(2026, 12, 20, 12, 0)
    assert agent.deep_check_due(None, now, 6)
    assert agent.deep_check_due("not a date", now, 6)
    assert not agent.deep_check_due("2026-12-20T07:00:00", now, 6)
    assert agent.deep_check_due("2026-12-20T06:00:00", now, 6)


def test_day_windows_split_at_midnight(agent):
    w = agent.day_windows(datetime(2026, 12, 2, 20, 6), datetime(2026, 12, 4, 9, 30))
    assert w == [
        (datetime(2026, 12, 2, 20, 6), datetime(2026, 12, 3)),
        (datetime(2026, 12, 3), datetime(2026, 12, 4)),
        (datetime(2026, 12, 4), datetime(2026, 12, 4, 9, 30)),
    ]
    assert agent.day_windows(datetime(2026, 12, 4), datetime(2026, 12, 4)) == []


def test_targets_reads_enabled_sections(agent):
    import configparser
    cfg = configparser.ConfigParser()
    cfg.read_string("""
[postgresql]
dbname = x
[target dev]
bucket = b-dev
[target stg]
enabled = false
bucket = b-stg
""")
    assert [n for n, _ in agent.targets(cfg)] == ["dev"]
