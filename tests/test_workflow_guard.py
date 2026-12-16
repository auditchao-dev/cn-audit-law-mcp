from pathlib import Path
import re

import pytest


WORKFLOW_PATH = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "auto-sync.yml"


def validate_auto_sync_workflow(yaml_text: str) -> None:
    """Validate that auto-sync.yml fails closed and surfaces sync_report.json."""
    for line in yaml_text.splitlines():
        if "cn_audit_law.cli sync" in line:
            assert not re.search(r"(\|\||;)\s*true\b", line), (
                f"Sync step must fail closed (remove '|| true' / '; true'): {line.strip()}"
            )

    assert "actions/upload-artifact" in yaml_text, "Workflow must upload sync_report.json as an artifact"
    assert "sync_report.json" in yaml_text, "Workflow must generate and reference sync_report.json"
    assert "steps.sync_summary.outputs.markdown" in yaml_text, (
        "PR body must include the rendered sync summary from sync_report.json"
    )


def test_auto_sync_workflow_is_fail_closed() -> None:
    yaml_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    validate_auto_sync_workflow(yaml_text)


def test_auto_sync_workflow_guard_catches_silent_failure() -> None:
    legacy_buggy_workflow = """
      - name: Run incremental national sync
        run: |
          DAYS="${{ github.event.inputs.days || '45' }}"
          python3 -m cn_audit_law.cli sync --scope updates --days "$DAYS" --sleep 1.2 --report-out sync_report.json || true
"""
    with pytest.raises(AssertionError, match="fail closed"):
        validate_auto_sync_workflow(legacy_buggy_workflow)
