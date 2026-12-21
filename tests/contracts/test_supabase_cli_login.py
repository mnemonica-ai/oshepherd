import base64
import json
import stat
import subprocess
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

from oshepherd.backends.supabase import supabase_cli
from oshepherd.backends.supabase.operator import OperatorConfig
from oshepherd.backends.supabase.private_files import (
    read_private_json,
    write_private_json,
)
from oshepherd.backends.supabase.releases import OperatorError
from oshepherd.backends.supabase.supabase_cli import access_token as real_lookup
from tests.contracts.test_supabase_provisioning import REF, Cloud, wire_wizard

ENV_TOKEN = "sbp_" + "a" * 40
KEYRING_TOKEN = "sbp_" + "b" * 40
FILE_TOKEN = "sbp_oauth_" + "c" * 40
ORG_INPUT = "0\n0\nmy-org\ny\n{region}\nmy-project\ny\ny\n"


@pytest.fixture
def sources(monkeypatch, tmp_path):
    """Fake the three CLI token sources; tests fill in the ones they need."""
    stored = {}

    def run(command, **kwargs):
        assert command[0] == "security" and "Supabase CLI" in command
        value = stored.get(command[command.index("-a") + 1])
        return subprocess.CompletedProcess(command, 0 if value else 44, value or "", "")

    monkeypatch.setattr(supabase_cli.sys, "platform", "darwin")
    monkeypatch.setattr(supabase_cli.subprocess, "run", run)
    monkeypatch.setenv("SUPABASE_HOME", str(tmp_path))
    monkeypatch.delenv("SUPABASE_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("SUPABASE_PROFILE", raising=False)
    return stored


def test_lookup_follows_cli_order(sources, monkeypatch, tmp_path):
    assert real_lookup() is None
    (tmp_path / "access-token").write_text(FILE_TOKEN + "\n")
    assert real_lookup() == (FILE_TOKEN, str(tmp_path / "access-token"))
    sources["supabase"] = (
        "go-keyring-base64:" + base64.b64encode(KEYRING_TOKEN.encode()).decode()
    )
    assert real_lookup() == (KEYRING_TOKEN, "the OS keyring")
    monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", ENV_TOKEN)
    assert real_lookup() == (ENV_TOKEN, "SUPABASE_ACCESS_TOKEN")


def test_malformed_sources_fall_through(sources, monkeypatch):
    monkeypatch.setenv("SUPABASE_ACCESS_TOKEN", "not-a-token")
    sources["supabase"] = "go-keyring-base64:%%%"
    sources["access-token"] = KEYRING_TOKEN  # older CLI account name
    assert real_lookup() == (KEYRING_TOKEN, "the OS keyring")


def test_saved_records_of_every_mode(monkeypatch):
    token = {"organization_id": "o", "access_token": "t"}
    assert supabase_cli.management(token).access_token == "t"
    login = {"organization_id": "o", "authorization": "supabase-cli-token"}
    with pytest.raises(OperatorError, match="supabase_cli_login_required"):
        supabase_cli.management(login)
    monkeypatch.setattr(supabase_cli, "access_token", lambda: (ENV_TOKEN, "env"))
    provider = supabase_cli.management(login)
    assert (provider.access_token, provider.token_source) == (ENV_TOKEN, "supabase-cli-token")
    commands = {"organization_id": "o", "authorization": "supabase-cli-commands"}
    assert isinstance(supabase_cli.management(commands), supabase_cli.CliManagement)
    for invalid in (
        [],
        {"organization_id": "o"},
        {"organization_id": "o", "authorization": "other"},
        {"organization_id": "o", "access_token": "t", "authorization": "supabase-cli-token"},
        {"organization_id": "o", "access_token": ""},
    ):
        with pytest.raises(OperatorError, match="invalid_provider_configuration"):
            supabase_cli.mode(invalid)


def cli_for(cloud, calls=None):
    """A fake `supabase` binary that answers from the mocked Management API."""

    def api(method, path, payload=None, params=None):
        request = httpx.Request(
            method,
            "https://api.supabase.com" + path,
            params=params,
            headers={"Authorization": "Bearer private-token"},
            json=payload,
        )
        return cloud.handle(request).json()

    def run(args, timeout):
        if calls is not None:
            calls.append(args)
        args = [arg for arg in args if arg != "--yes"]
        flag = lambda name: args[args.index(name) + 1]
        ref = next((a.split("=", 1)[1] for a in args if a.startswith("--remote=")), "")
        try:
            match args[:2]:
                case ["orgs", "list"]:
                    return 0, {"organizations": api("GET", "/v1/organizations"), "message": ""}
                case ["orgs", "create"]:
                    created = api("POST", "/v1/organizations", {"name": args[2]})
                    return 0, {**created, "message": "Created organization"}
                case ["projects", "list"]:
                    return 0, {"projects": api("GET", "/v1/projects"), "message": ""}
                case ["projects", "create"]:
                    payload = {
                        "name": args[2],
                        "db_pass": flag("--db-password"),
                        "organization_slug": flag("--org-id"),
                        "region_selection": {"type": "specific", "code": flag("--region")},
                    }
                    created = api("POST", "/v1/projects", payload)
                    return 0, {**created, "message": "Created project"}
                case ["projects", "api-keys"]:
                    return 0, {"keys": api("GET", f"/v1/projects/{ref}/api-keys")}
                case ["functions", "list"]:
                    return 0, {"functions": api("GET", f"/v1/projects/{ref}/functions")}
                case ["secrets", "list"]:
                    return 0, {"secrets": api("GET", f"/v1/projects/{ref}/secrets")}
                case ["config", "pull"]:
                    config = Path(flag("--workdir")) / "supabase" / "config.toml"
                    # Like the real CLI: default API schemas are not written.
                    config.write_text(config.read_text() + "[auth]\nsite_url = 'x'\n")
                    return 0, {"message": "pulled"}
        except httpx.ReadTimeout:
            return None, None
        raise AssertionError(args)

    return run


def test_cli_errors_never_echo_output_and_ask_for_login():
    def run(result):
        return lambda args, timeout: result

    login = {"_tag": "Error", "error": {"code": "X", "message": 'status 401: {"message":"Invalid access token"}'}}
    with pytest.raises(OperatorError, match="supabase_cli_login_required"):
        supabase_cli.CliManagement(runner=run((1, login))).call("GET", "/v1/projects")
    other = {"_tag": "Error", "error": {"code": "X", "message": "private detail"}}
    with pytest.raises(OperatorError, match="^provider_request_failed$"):
        supabase_cli.CliManagement(runner=run((1, other))).call("GET", "/v1/projects")
    with pytest.raises(OperatorError, match="^provider_outcome_ambiguous$"):
        supabase_cli.CliManagement(runner=run((None, None))).call(
            "POST", "/v1/organizations", json={"name": "n"}
        )


def test_secrets_and_deploy_use_private_files_not_arguments():
    seen = {}

    def run(args, timeout):
        if args[:2] == ["secrets", "set"]:
            env = Path(args[args.index("--env-file") + 1])
            seen["mode"] = stat.S_IMODE(env.stat().st_mode)
            seen["env"] = env.read_text()
        if args[:2] == ["functions", "deploy"]:
            work = Path(args[args.index("--workdir") + 1])
            seen["source"] = (work / "supabase/functions/ollama/index.ts").read_text()
        seen.setdefault("args", []).append(args)
        return 0, {"message": "ok"}

    cli = supabase_cli.CliManagement(runner=run)
    base = f"/v1/projects/{REF}"
    cli.call("POST", base + "/secrets", json=[{"name": "OSHEPHERD_X", "value": "private"}])
    files = [("file", ("supabase/functions/ollama/index.ts", b"export {}", "application/typescript"))]
    cli.call("POST", base + "/functions/deploy", params={"slug": "ollama"}, files=files)
    assert seen["mode"] == 0o600 and seen["env"] == "OSHEPHERD_X=private\n"
    assert seen["source"] == "export {}"
    assert all("private" not in " ".join(args) for args in seen["args"])
    deploy = seen["args"][1]
    assert {"--use-api", "--no-verify-jwt", "--remote=" + REF, "--yes"} <= set(deploy)


def test_database_queries_go_through_a_private_file():
    config = OperatorConfig(
        project_ref=REF,
        supabase_url=f"https://{REF}.supabase.co",
        publishable_key="sb_publishable_" + "p" * 32,
        secret_key="sb_secret_" + "s" * 32,
        exposed_schemas=["public"],
    )
    calls = []

    def run(args, timeout):
        calls.append(args)
        sql = Path(args[args.index("--file") + 1]).read_text()
        if "fail" in sql:
            message = "ERROR:  P0001: oshepherd_schema_drift\nprivate context"
            return 1, {"_tag": "Error", "error": {"code": "Q", "message": message}}
        return 0, {"rows": [{"value": 1}]}

    database = supabase_cli.CliManagementDatabase(config, "org", runner=run)
    assert database._request("POST", "q", json={"query": "select 1", "read_only": False}) == [{"value": 1}]
    assert "--yes" in calls[0] and "select 1" not in " ".join(calls[0])
    with pytest.raises(OperatorError, match="^oshepherd_schema_drift$"):
        database._request("POST", "q", json={"query": "fail", "read_only": False})


def test_wizard_offers_three_modes_and_runs_cli_commands(monkeypatch, tmp_path):
    cloud = Cloud(tmp_path)
    calls = []
    monkeypatch.setattr(supabase_cli, "cli_version", lambda: 3)
    monkeypatch.setattr(supabase_cli, "access_token", lambda: (ENV_TOKEN, "the OS keyring"))
    monkeypatch.setattr(supabase_cli, "run_cli", cli_for(cloud, calls))
    command = wire_wizard(monkeypatch, cloud, tmp_path)
    region = supabase_cli.REGIONS.index("sa-east-1") + 1
    result = CliRunner().invoke(command, input="3\n" + ORG_INPUT.format(region=region))
    assert result.exit_code == 0, repr(result.exception) + result.output
    assert "1. Paste a Supabase personal access token" in result.output
    assert "2. Reuse the Supabase CLI's saved login token" in result.output
    assert "3. Run Supabase CLI commands" in result.output
    assert "disabled" not in result.output
    assert "on Free" not in result.output
    assert [kind for kind, _ in cloud.posts] == ["organization", "project"]
    assert read_private_json(tmp_path / "edge-provider.json") == {
        "organization_id": "created-org",
        "authorization": "supabase-cli-commands",
    }
    config = OperatorConfig.load(tmp_path / "connection.json")
    assert config.exposed_schemas == ["public", "graphql_public"]
    assert ["config", "pull"] == calls[[c[:2] for c in calls].index(["config", "pull"])][:2]
    assert not (tmp_path / "supabase-setup-token.json").exists()
    assert ENV_TOKEN not in json.dumps(calls)


def test_wizard_reuses_cli_token_without_saving_it(monkeypatch, tmp_path):
    monkeypatch.setattr(
        supabase_cli, "access_token", lambda: ("private-token", "the OS keyring")
    )
    command = wire_wizard(monkeypatch, Cloud(tmp_path), tmp_path)
    result = CliRunner().invoke(command, input="2\n" + ORG_INPUT.format(region=1))
    assert result.exit_code == 0, repr(result.exception)
    assert "personal access token:" not in result.output
    assert "private-token" not in result.output
    assert read_private_json(tmp_path / "edge-provider.json") == {
        "organization_id": "created-org",
        "authorization": "supabase-cli-token",
    }


def test_wizard_can_still_take_a_pasted_token(monkeypatch, tmp_path):
    monkeypatch.setattr(
        supabase_cli, "access_token", lambda: ("sbp_unused", "the OS keyring")
    )
    command = wire_wizard(monkeypatch, Cloud(tmp_path), tmp_path)
    result = CliRunner().invoke(
        command, input="1\nprivate-token\n" + ORG_INPUT.format(region=1)
    )
    assert result.exit_code == 0, repr(result.exception)
    assert read_private_json(tmp_path / "edge-provider.json")["access_token"] == (
        "private-token"
    )


def test_resume_in_cli_token_mode_needs_the_cli_login(monkeypatch, tmp_path):
    write_private_json(
        tmp_path / "supabase-setup-token.json", {"authorization": "supabase-cli-token"}
    )
    command = wire_wizard(monkeypatch, Cloud(tmp_path), tmp_path)
    result = CliRunner().invoke(command)
    assert isinstance(result.exception, OperatorError)
    assert "supabase_cli_login_required" in str(result.exception)


@pytest.mark.parametrize("logged_in_again", [True, False])
def test_expired_cli_login_asks_for_supabase_login(monkeypatch, tmp_path, logged_in_again):
    from oshepherd.backends.supabase import provider_cli
    from tests.contracts.test_supabase_provisioning import provider

    class Expired:
        async def projects(self):
            raise OperatorError("provider_access_denied_reauthorize")

        async def close(self):
            pass

    write_private_json(
        tmp_path / "supabase-setup-token.json", {"authorization": "supabase-cli-token"}
    )
    cloud = Cloud(tmp_path)
    command = wire_wizard(monkeypatch, cloud, tmp_path)
    monkeypatch.setattr(
        provider_cli,
        "SupabaseManagement",
        lambda token: provider(cloud) if token == "private-token" else Expired(),
    )
    # Saved-mode lookup, the menu's lookup, then option 2 reads the token again.
    tokens = iter(["sbp_expired", "sbp_expired", "private-token" if logged_in_again else "sbp_expired"])
    monkeypatch.setattr(supabase_cli, "access_token", lambda: (next(tokens), "the OS keyring"))
    result = CliRunner().invoke(command, input="2\n" + ORG_INPUT.format(region=1))
    assert "Run `supabase login` in another terminal" in result.output
    if logged_in_again:
        assert result.exit_code == 0, repr(result.exception) + result.output
    else:
        assert str(result.exception) == "supabase_cli_login_required_run_supabase_login"


@pytest.mark.parametrize(
    ("platform", "secret_tool", "reason"),
    [
        ("linux", None, "no secret-tool available"),
        ("linux", "/usr/bin/secret-tool", "no Supabase CLI login found"),
        ("darwin", None, "no Supabase CLI login found"),
        ("win32", None, "set SUPABASE_ACCESS_TOKEN"),
    ],
)
def test_menu_lists_disabled_options_with_their_reason(
    monkeypatch, tmp_path, platform, secret_tool, reason
):
    monkeypatch.setattr(supabase_cli.sys, "platform", platform)
    monkeypatch.setattr(supabase_cli.shutil, "which", lambda name: secret_tool)
    command = wire_wizard(monkeypatch, Cloud(tmp_path), tmp_path)
    # Only option 1 is enabled, so the wizard goes straight to the token prompt.
    result = CliRunner().invoke(command, input="private-token\n" + ORG_INPUT.format(region=1))
    assert result.exit_code == 0, repr(result.exception) + result.output
    lines = result.output.splitlines()
    assert "1. Paste a Supabase personal access token" in lines
    assert any(line.startswith("2. Reuse") and "(disabled: " in line and reason in line for line in lines)
    assert any(line.startswith("3. Run") and "(disabled: no Supabase CLI 3" in line for line in lines)
    assert "Authorization (" not in result.output
