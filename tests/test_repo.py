import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CLI = os.environ.get("DATABRICKS_CLI", "databricks")
CRON_LINE = '        quartz_cron_expression: "0 0 6 * * ?"'
SCRIPT_COMMANDS = [
    "databricks --version",
    "cd databricks-bundle-demo",
    "code .",
    "databricks bundle validate",
    "databricks bundle validate --strict",
    "git switch -c earlier-start",
    "databricks bundle validate --strict -t dev",
    "databricks bundle plan -t dev",
    "databricks bundle deploy -t dev",
    "databricks bundle run daily_orders -t dev",
    'git commit -am "Start daily_orders one hour earlier"',
    "git push -u origin earlier-start",
    "databricks bundle validate --strict -t prod",
    "databricks bundle plan -t prod -o json > plan.json",
    "databricks bundle deploy -t prod --plan plan.json",
    "terraform -chdir=platform/warehouse plan",
]


def read(path):
    return (ROOT / path).read_text()


def readme_commands():
    blocks = re.findall(r"```bash\n(.*?)```", read("README.md"), re.DOTALL)
    return [line.strip() for block in blocks for line in block.splitlines() if line.strip()]


def bundle_commands():
    return [c for c in readme_commands() if c.startswith("databricks bundle ")]


def test_line_six_is_the_cron_line():
    lines = read("resources/daily_orders.job.yml").splitlines()
    assert lines[5] == CRON_LINE


@pytest.mark.parametrize("command", SCRIPT_COMMANDS)
def test_script_command_is_in_readme(command):
    assert command in readme_commands()


@pytest.mark.parametrize("command", bundle_commands())
def test_bundle_command_exists(command):
    words = shlex.split(command.split(" > ")[0])
    sub = words[2]
    result = subprocess.run(
        [CLI, "bundle", sub, "--help"], check=False, capture_output=True, text=True
    )
    assert result.returncode == 0
    assert f"databricks bundle {sub}" in result.stdout
    for flag in (w for w in words[3:] if w.startswith("-")):
        assert re.search(rf"(^|\s){re.escape(flag)}\b", result.stdout)
    if "-t" in words:
        target = words[words.index("-t") + 1]
        assert re.search(rf"^  {target}:$", read("databricks.yml"), re.MULTILINE)
    if sub == "run":
        assert re.search(
            rf"^    {words[3]}:$", read("resources/daily_orders.job.yml"), re.MULTILINE
        )


def test_terraform_folders_exist():
    folders = re.findall(r"-chdir=(\S+)", "\n".join(readme_commands()))
    assert folders
    for folder in folders:
        assert (ROOT / folder / "main.tf").is_file()


@pytest.mark.parametrize("name", ["dev", "prod"])
def test_workflow_is_pinned_and_without_secrets(name):
    text = read(f".github/workflows/{name}.yml")
    uses = re.findall(r"uses: (.*)", text)
    assert uses
    for use in uses:
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40} # v[\d.]+", use)
    assert re.findall(r"secrets\.(\w+)", text) == ["DATABRICKS_HOST"]
    assert "vars.DATABRICKS_HOST" not in text
    assert f"environment: {name}" in text


@pytest.mark.parametrize("name", ["dev", "prod"])
def test_workflow_runs_one_at_a_time(name):
    assert f"\nconcurrency: {name}\n" in read(f".github/workflows/{name}.yml")


def test_forks_do_not_reach_databricks():
    text = read(".github/workflows/dev.yml")
    assert "github.event.pull_request.head.repo.full_name == github.repository" in text
