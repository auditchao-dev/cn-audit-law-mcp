"""CLI integration tests for cn-audit-law."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "cn_audit_law.cli", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_cli_status_and_domains_and_updates():
    r_status = _run_cli("status", "--json")
    assert r_status.returncode == 0
    data = json.loads(r_status.stdout)
    assert data["titles"] >= 900
    assert data["articles"] >= 50000

    r_dom = _run_cli("domains", "--json")
    assert r_dom.returncode == 0
    assert len(json.loads(r_dom.stdout)["domains"]) == 8

    r_upd = _run_cli("updates", "--json")
    assert r_upd.returncode == 0
    assert "items" in json.loads(r_upd.stdout)


def test_cli_show_verify_check_search_diff_obsidian():
    assert _run_cli("show", "81号令", "第二十九条").returncode == 0
    assert _run_cli("verify", "113号令", "第六十六条", "--quote", "本规则自2023年3月1日起施行").returncode == 0
    assert _run_cli("verify", "基本建设财务规则", "第二十九条", "--quote", "5%预留工程质量保证金").returncode == 1

    r_chk = _run_cli("check", "--text", "根据《中华人民共和国审计法》第一条。", "--json")
    assert r_chk.returncode == 0
    assert json.loads(r_chk.stdout)["summary"]["pass"] == 1

    r_src = _run_cli("search", "质量保证金", "--domain", "public_investment", "--json")
    assert r_src.returncode == 0
    assert json.loads(r_src.stdout)["returned"] >= 1

    r_diff = _run_cli("diff", "中华人民共和国审计法实施条例", "--limit", "3", "--json")
    assert r_diff.returncode == 0
    assert json.loads(r_diff.stdout)["comparable"] is True

    r_obs = _run_cli("obsidian", "必须招标的工程项目规定")
    assert r_obs.returncode == 0
    assert "tags: [audit-law, national-statute]" in r_obs.stdout


def test_cli_qa():
    r_qa = _run_cli("qa")
    assert r_qa.returncode == 0, r_qa.stdout + r_qa.stderr
