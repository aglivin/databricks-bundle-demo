import json
import os
import re
import shlex
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CLI = os.environ.get("DATABRICKS_CLI", "databricks")
CRON_LINE = '        quartz_cron_expression: "0 0 6 * * ?"'
CLICKS = [
    "Create Git folder",
    "Create Branch",
    "Deployments",
    "Bundle resources",
    "Commit & Push",
    "Compare & pull request",
    "Revert",
]
PARSE_IN_POWERSHELL = (
    "$errors = $null; "
    "[System.Management.Automation.Language.Parser]::ParseInput("
    "[Console]::In.ReadToEnd(), [ref]$null, [ref]$errors) | Out-Null; "
    "$errors | ForEach-Object { $_.Message }; exit $errors.Count"
)
SCRIPT_COMMANDS = [
    "databricks --version",
    "cd databricks-bundle-demo",
    "code .",
    "databricks bundle validate",
    "databricks bundle validate --strict",
    "git push -u origin main",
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


def readme_blocks(language):
    return re.findall(rf"```{language}\n(.*?)```", read("README.md"), re.DOTALL)


def readme_commands():
    blocks = readme_blocks("bash")
    return [line.strip() for block in blocks for line in block.splitlines() if line.strip()]


def bundle_commands():
    return [c for c in readme_commands() if c.startswith("databricks bundle ")]


def test_line_six_is_the_cron_line():
    lines = read("resources/daily_orders.job.yml").splitlines()
    assert lines[5] == CRON_LINE


def test_readme_starts_at_the_hour_of_the_job():
    text = read("README.md")
    assert "every day at 06:00" in text
    assert "change `6` to `5`" in text
    assert "tag `start`" not in text


def test_readme_says_the_cost_before_the_set_up():
    cost, set_up = read("README.md").split("## Cost")[1].split("## Set up")[:2]
    assert "runs every day until you delete it" in cost
    assert "[Delete everything](#delete-everything)" in cost
    assert "## Delete everything" in set_up


@pytest.mark.parametrize("click", CLICKS)
def test_readme_shows_the_way_with_clicks(click):
    assert click in read("README.md").split("### With clicks")[1].split("\n### ")[0]


def test_variables_are_set_in_both_shells():
    exported = re.findall(r"^export (\w+)=(.+)$", "".join(readme_blocks("bash")), re.MULTILINE)
    powershell = "".join(readme_blocks("powershell"))
    assert exported
    for name, value in exported:
        assert f'$env:{name} = "{value}"' in powershell


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell 7 is not installed")
def test_commands_can_be_read_by_powershell():
    shared = [block for block in readme_blocks("bash") if "export " not in block]
    script = re.sub(r"<[\w-]+>", "value", "\n".join(shared + readme_blocks("powershell")))
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", PARSE_IN_POWERSHELL],
        check=False,
        capture_output=True,
        text=True,
        input=script,
    )
    assert result.returncode == 0, result.stdout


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


def test_prod_schedule_can_be_paused_from_github():
    bundle = read("databricks.yml")
    variable = bundle.split("  prod_schedule:\n")[1].split("\ntargets:")[0]
    assert "default: UNPAUSED" in variable
    dev, prod = bundle.split("\n  dev:\n")[1].split("\n  prod:\n")
    assert "    presets:\n      trigger_pause_status: ${var.prod_schedule}\n" in prod
    assert "trigger_pause_status" not in dev
    workflow = read(".github/workflows/prod.yml")
    assert "BUNDLE_VAR_prod_schedule: ${{ vars.PROD_SCHEDULE || 'UNPAUSED' }}" in workflow
    assert "`PROD_SCHEDULE`" in read("README.md")


@pytest.mark.parametrize("name", ["dev", "prod"])
@pytest.mark.parametrize(
    "address",
    ["https://adb-1.2.example.com", "https://adb-1.2.example.com/", "adb-1.2.example.com/?o=1"],
)
def test_host_is_masked_before_the_first_command(name, address):
    text = read(f".github/workflows/{name}.yml")
    step = re.search(
        r"- name: Mask the workspace host\n        shell: bash\n        run: \|\n"
        r"((?:          .*\n)+)",
        text,
    )
    assert step.start() < text.index("run: databricks bundle ")
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", textwrap.dedent(step.group(1))],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "DATABRICKS_HOST": address},
    )
    assert result.stdout == "::add-mask::adb-1.2.example.com\n"


def mask_script():
    text = read(".github/workflows/dev.yml")
    step = re.search(
        r"- name: Mask the workspace number\n        shell: bash\n        run: \|\n"
        r"((?:          .*\n)+)",
        text,
    )
    assert step.start() < text.index("databricks bundle run ")
    return textwrap.dedent(step.group(1))


def run_mask_script(tmp_path, cli_body):
    fake = tmp_path / "databricks"
    fake.write_text(f"#!/bin/sh\n{cli_body}\n")
    fake.chmod(0o755)
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", mask_script()],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
    )


def test_dev_mask_step_stops_when_the_cli_fails(tmp_path):
    result = run_mask_script(tmp_path, "exit 3")
    assert result.returncode == 3
    assert "::" not in result.stdout


@pytest.mark.parametrize(
    ("url", "number"),
    [
        ("https://dbc-a.cloud.databricks.com/jobs/1?o=424242", "424242"),
        ("https://dbc-a.cloud.databricks.com/jobs/1?w=434343", "434343"),
        ("https://adb-454545.7.azuredatabricks.net/jobs/1", "454545"),
        ("https://workspace.example.com/jobs/1", None),
    ],
)
def test_dev_mask_step(tmp_path, url, number):
    sample = tmp_path / "summary.json"
    sample.write_text(json.dumps({"resources": {"jobs": {"daily_orders": {"url": url}}}}))
    result = run_mask_script(tmp_path, f"cat {shlex.quote(str(sample))}")
    assert result.returncode == 0
    if number:
        assert result.stdout == f"::add-mask::{number}\n"
    else:
        assert result.stdout.startswith("::warning::")
        assert "not masked" in result.stdout
        assert "http" not in result.stdout + result.stderr


def test_forks_do_not_reach_databricks():
    text = read(".github/workflows/dev.yml")
    assert "github.event.pull_request.head.repo.full_name == github.repository" in text
