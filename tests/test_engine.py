"""Unit tests for core engine, stdlib YAML parser, diffing, corpus compiler, and Obsidian export."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from cn_audit_law import (
    check_text,
    compile_corpus,
    diff_versions,
    export_obsidian_note,
    list_audit_domains,
    load_aliases,
    load_domains,
    load_patches,
    load_traps,
    open_db,
    search_statutes,
    show_law,
    verify_item,
)
from cn_audit_law.paths import aliases_path, corpus_dir, db_path, domains_path, patches_path, traps_path
from cn_audit_law.qa import run_qa
from cn_audit_law.store import _parse_yaml_stdlib


def test_stdlib_yaml_parity_with_pyyaml():
    yaml = pytest.importorskip("yaml")
    for path in (patches_path(), aliases_path(), traps_path(), domains_path()):
        raw = path.read_text(encoding="utf-8")
        assert _parse_yaml_stdlib(raw) == yaml.safe_load(raw), f"Parity mismatch on {path.name}"


def test_qa_gate_all_pass():
    ok, report = run_qa()
    assert ok, f"QA failures: {report['failures']}"
    assert report["regression_passed"] == report["regression_total"]
    assert report["empty_shells"] == 0
    assert report["noisy_articles"] == 0
    assert report["continuity_gaps"] == 0
    assert report["diff_check"] is True


def test_alias_and_asof_version_rollback():
    con = open_db(readonly=True)
    try:
        patches = load_patches()
        aliases = load_aliases()
        res_2025 = show_law(con, patches, aliases, "81号令", "第二十九条")
        assert res_2025["found"] is True
        assert res_2025["title"] == "基本建设财务规则"
        assert res_2025["article"]["patch_active"] is True
        assert "3%" in res_2025["article"]["effective_text"]

        old_reg = show_law(con, patches, aliases, "审计法实施条例", "第三十一条", asof="2025-10-01")
        assert old_reg["found"] is True
        assert old_reg["gbrq"] == "2010-02-11"

        new_reg = show_law(con, patches, aliases, "审计法实施条例", "第三十三条", asof="2026-12-01")
        assert new_reg["found"] is True
        assert new_reg["gbrq"] == "2026-09-19"
        assert "现行有效" in new_reg["status"]

        cur_reg = show_law(con, patches, aliases, "中华人民共和国审计法实施条例")
        assert cur_reg["gbrq"] == "2026-09-19"
        assert any("已修改" in v["status"] for v in cur_reg["other_versions"])
    finally:
        con.close()


def test_check_text_and_reverse_lookup():
    con = open_db(readonly=True)
    try:
        draft = (
            "一、根据《基本建设财务规则》第三十五条“建设单位应当严格按照合同约定和工程价款结算程序支付工程款”。\n"
            "二、根据《建设工程质量保证金管理办法》第七条“发包人应按照合同约定方式预留保证金，保证金总预留比例不得高于工程价款结算总额的3%”。\n"
            "三、依据《中华人民共和国招投标实施条例》第六条处理。"
        )
        rep = check_text(con, load_patches(), load_aliases(), load_traps(), draft)
        assert rep["summary"]["total"] == 3
        assert rep["summary"]["pass"] == 1
        assert rep["summary"]["fail"] == 2
        first = rep["results"][0]
        assert first["verdict"] == "fail"
        assert any("第二十八条" in c for c in first["candidates"])
    finally:
        con.close()


def test_search_statutes_and_domains():
    con = open_db(readonly=True)
    try:
        aliases = load_aliases()
        domains = load_domains()
        res = search_statutes(con, "质量保证金 3%", aliases=aliases, domains=domains, domain="public_investment", limit=10)
        assert res["returned"] >= 1
        assert any("建设工程质量保证金管理办法" == h["title"] for h in res["hits"])

        reg_hits = search_statutes(con, "会计凭证", aliases=aliases, law="中华人民共和国审计法实施条例", include_historical=False, limit=10)
        assert reg_hits["returned"] >= 1
        assert all(h["gbrq"] == "2026-09-19" for h in reg_hits["hits"])

        doms = list_audit_domains(con, domains)
        assert len(doms["domains"]) == 8
        assert all(d["in_db_laws"] == d["configured_laws"] for d in doms["domains"])

        detail = list_audit_domains(con, domains, "audit_core")
        assert detail["found"] is True
        assert all(it["in_db"] for it in detail["laws"])
    finally:
        con.close()


def test_diff_versions_audit_law_and_reg():
    con = open_db(readonly=True)
    try:
        aliases = load_aliases()
        reg_diff = diff_versions(con, aliases, "中华人民共和国审计法实施条例", limit=10)
        assert reg_diff["comparable"] is True
        assert reg_diff["old_version"]["articles"] == 58
        assert reg_diff["new_version"]["articles"] == 64
        assert reg_diff["summary"]["added"] == 6

        law_diff = diff_versions(con, aliases, "中华人民共和国审计法", limit=10)
        assert law_diff["comparable"] is True
        assert law_diff["old_version"]["articles"] == 54
        assert law_diff["new_version"]["articles"] == 60
    finally:
        con.close()


def test_export_obsidian_note():
    con = open_db(readonly=True)
    try:
        note = export_obsidian_note(con, load_patches(), load_aliases(), "基本建设财务规则")
        assert note["found"] is True
        assert note["articles"] == 63
        assert "tags: [audit-law, national-statute]" in note["markdown"]
        assert "> [!warning] 本条已有官方修正" in note["markdown"]
    finally:
        con.close()


def test_compile_corpus_roundtrip(tmp_path: Path):
    tmp_db = tmp_path / "test_laws.db"
    shutil.copy2(db_path(), tmp_db)
    con = open_db(tmp_db)
    try:
        before = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        cnt = compile_corpus(con, corpus_dir())
        after = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        assert cnt == 32
        assert after == before
        v = verify_item(
            con, load_patches(), load_aliases(), load_traps(),
            "基本建设财务规则", "第二十八条",
            "建设单位应当严格按照合同约定和工程价款结算程序支付工程款",
        )
        assert v["verdict"] == "pass"
    finally:
        con.close()
