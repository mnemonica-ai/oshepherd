"""Three ways to authorize Supabase setup and administration.

* token: a pasted personal access token; Management API over HTTPS.
* supabase-cli-token: the token `supabase login` saved; Management API over HTTPS.
  Lookup follows the CLI: SUPABASE_ACCESS_TOKEN, then the OS keyring, then
  <SUPABASE_HOME or ~/.supabase>/access-token.
* supabase-cli-commands: oshepherd runs `supabase` commands. The CLI keeps its
  own login and access controls; oshepherd never sees a token.

The two CLI modes save only the mode, so `supabase logout` ends oshepherd's access.
"""

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from . import management_database as transport
from .management import SupabaseManagement
from .management_database import ManagementDatabase, known_database_error
from .releases import OperatorError

CLI_TOKEN = "supabase-cli-token"
CLI_COMMANDS = "supabase-cli-commands"
SERVICE = "Supabase CLI"
TOKEN = re.compile(r"sbp_(oauth_)?[a-f0-9]{40}")
# shortcut: the CLI offers no region listing command; this is `projects create
# --region`'s choice list in CLI 3.6. Update it when the CLI adds regions.
REGIONS = (
    "ap-east-1 ap-northeast-1 ap-northeast-2 ap-south-1 ap-southeast-1 "
    "ap-southeast-2 ca-central-1 eu-central-1 eu-central-2 eu-north-1 eu-west-1 "
    "eu-west-2 eu-west-3 sa-east-1 us-east-1 us-east-2 us-west-1 us-west-2"
).split()


def _keyring(account):
    # shortcut: macOS Keychain and Linux Secret Service only; on Windows use
    # SUPABASE_ACCESS_TOKEN or the access-token file, add wincred if requested.
    if sys.platform == "darwin":
        command = ["security", "find-generic-password", "-s", SERVICE, "-a", account]
        command.append("-w")
    elif sys.platform.startswith("linux"):
        command = ["secret-tool", "lookup", "service", SERVICE, "username", account]
    else:
        return ""
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    value = result.stdout.strip() if result.returncode == 0 else ""
    # The CLI stores through go-keyring, which may wrap the token on macOS.
    try:
        if value.startswith("go-keyring-base64:"):
            value = base64.b64decode(value.split(":", 1)[1]).decode()
        elif value.startswith("go-keyring-encoded:"):
            value = bytes.fromhex(value.split(":", 1)[1]).decode()
    except (ValueError, UnicodeDecodeError):
        return ""
    return value


def _file(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def access_token():
    """Return (token, where it was found) for the CLI login, or None."""
    profile = os.environ.get("SUPABASE_PROFILE") or "supabase"
    home = Path(os.environ.get("SUPABASE_HOME") or Path.home() / ".supabase")
    sources = (
        ("SUPABASE_ACCESS_TOKEN", lambda: os.environ.get("SUPABASE_ACCESS_TOKEN")),
        # Older CLI releases used the "access-token" account name.
        ("the OS keyring", lambda: _keyring(profile) or _keyring("access-token")),
        (str(home / "access-token"), lambda: _file(home / "access-token")),
    )
    for label, read in sources:
        value = (read() or "").strip()
        if TOKEN.fullmatch(value):
            return value, label
    return None


def login_unavailable_reason():
    """Say briefly why access_token() found no CLI login on this machine."""
    if sys.platform.startswith("linux") and shutil.which("secret-tool") is None:
        return "no secret-tool available"
    if sys.platform != "darwin" and not sys.platform.startswith("linux"):
        return "no keychain access here; set SUPABASE_ACCESS_TOKEN"
    return "no Supabase CLI login found; run supabase login"


def cli_version():
    """Return the installed CLI's major version, or None when it is missing."""
    if shutil.which("supabase") is None:
        return None
    try:
        result = subprocess.run(
            ["supabase", "--version"], capture_output=True, text=True, timeout=30
        )
        return int(result.stdout.strip().split(".")[0])
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def run_cli(args, *, timeout=120):
    """Run one `supabase` command with JSON output; returns (exit code, JSON)."""
    try:
        result = subprocess.run(
            ["supabase", *args, "--output-format", "json", "--agent", "no"],
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    try:
        return result.returncode, json.loads(result.stdout)
    except ValueError:
        return result.returncode, None


def _error(value):
    error = value.get("error") if isinstance(value, dict) else None
    return error if isinstance(error, dict) else {}


class CliManagement(SupabaseManagement):
    """The Management API calls setup makes, answered by `supabase` commands."""

    token_source = CLI_COMMANDS
    bundles = False  # no command bundles a function without deploying it

    def __init__(self, *, runner=None):
        self.access_token = None
        self.run = runner or run_cli
        self.owns_client = False

    async def close(self):
        pass

    async def request(self, method, path, **kwargs):
        return await asyncio.to_thread(self.call, method, path, **kwargs)

    def cli(self, *args, mutate=False, timeout=120, key=None):
        # Hosted changes need --yes without a terminal; oshepherd asked first.
        code, value = self.run([*args, *(["--yes"] if mutate else [])], timeout=timeout)
        if code == 0 and isinstance(value, dict):
            return value[key] if key else value
        message = str(_error(value).get("message", ""))
        if re.search(r"\b(401|403)\b|access token|not logged in|login", message, re.I):
            raise OperatorError("supabase_cli_login_required_run_supabase_login")
        if code is not None and value is not None and code != 0:
            raise OperatorError("provider_request_failed")
        raise OperatorError(
            "provider_outcome_ambiguous" if mutate else "provider_unavailable"
        )

    def call(self, method, path, *, params=None, json=None, data=None, files=None):
        parts = path.removeprefix("/v1/").split("/")
        try:
            if path == "/v1/organizations" and method == "GET":
                return self.cli("orgs", "list", key="organizations")
            if path == "/v1/organizations" and method == "POST":
                return self.cli("orgs", "create", json["name"], mutate=True)
            if path == "/v1/projects" and method == "GET":
                return self.cli("projects", "list", key="projects")
            if path == "/v1/projects/available-regions":
                return {
                    "all": {
                        "specific": [
                            {"type": "specific", "name": code, "code": code}
                            for code in REGIONS
                        ]
                    }
                }
            if path == "/v1/projects" and method == "POST":
                # shortcut: the CLI takes the generated database password only
                # as an argument, so local `ps` can see it while creating.
                return self.cli(
                    "projects",
                    "create",
                    json["name"],
                    "--org-id",
                    json["organization_slug"],
                    "--db-password",
                    json["db_pass"],
                    "--region",
                    json["region_selection"]["code"],
                    mutate=True,
                    timeout=300,
                )
            ref, rest = parts[1], "/".join(parts[2:])
            if parts[0] != "projects" or not re.fullmatch(r"[a-z]{20}", ref):
                raise OperatorError("supabase_cli_unsupported_operation")
            remote = "--remote=" + ref
            if rest == "api-keys":
                return self.cli("projects", "api-keys", remote, "--reveal", key="keys")
            if rest == "functions" and method == "GET":
                return self.cli("functions", "list", remote, key="functions")
            if rest == "functions/ollama" and method == "DELETE":
                return self.cli("functions", "delete", "ollama", remote, mutate=True)
            if rest == "secrets" and method == "GET":
                return self.cli("secrets", "list", remote, key="secrets")
            with tempfile.TemporaryDirectory(prefix="oshepherd-cli-") as work:
                work = Path(work)
                if rest == "postgrest":
                    return {"db_schema": ",".join(self.schemas(work, remote))}
                if rest == "secrets" and method == "POST":
                    env = work / "secrets.env"
                    env.touch(mode=0o600)
                    env.write_text(
                        "".join(f"{i['name']}={i['value']}\n" for i in json)
                    )
                    return self.cli(
                        "secrets", "set", "--env-file", str(env), remote, mutate=True
                    )
                if rest == "functions/deploy" and method == "POST":
                    for _, (name, content, _type) in files:
                        target = work / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(content)
                    return self.cli(
                        "functions",
                        "deploy",
                        "ollama",
                        "--use-api",
                        "--no-verify-jwt",
                        "--workdir",
                        str(work),
                        remote,
                        mutate=True,
                        timeout=300,
                    )
            raise OperatorError("supabase_cli_unsupported_operation")
        except (KeyError, TypeError, ValueError, AttributeError):
            raise OperatorError("invalid_provider_response") from None

    def schemas(self, work, remote):
        """Read the hosted API's exposed schemas through `config pull`."""
        (work / "supabase").mkdir()
        (work / "supabase" / "config.toml").write_text('project_id = "oshepherd"\n')
        self.cli("config", "pull", "--workdir", str(work), remote, mutate=True)
        names = list(work.joinpath("supabase").glob("config.*"))
        config = tomllib.loads(names[0].read_text()) if names else {}
        api = config.get("api", {})
        for block in config.get("remotes", {}).values():
            api = {**api, **block.get("api", {})}
        # config pull writes only settings that differ from the CLI's defaults.
        schemas = api.get("schemas", ["public", "graphql_public"])
        if not isinstance(schemas, list) or not all(
            isinstance(name, str) for name in schemas
        ):
            raise OperatorError("provider_configuration_unavailable_use_cli")
        return schemas


class CliManagementDatabase(ManagementDatabase):
    """Migration SQL through `supabase db query`, keeping the engine's checks."""

    def __init__(self, config, organization_id, *, runner=None):
        if not re.fullmatch(r"[a-z]{20}", config.project_ref):
            raise OperatorError("invalid_management_database_target")
        if not config.exposed_schemas:
            raise OperatorError("existing_exposed_schemas_required")
        self.project_ref = config.project_ref
        self.organization_id = organization_id
        self.exposed_schemas = config.exposed_schemas
        self.local_role_upgrade = False
        self._authorized = False
        self.provider = CliManagement(runner=runner)
        self.owns_client = False

    def _request(self, method, path, **kwargs):
        if path == "/v1/projects":
            return self.provider.call(method, path)
        with tempfile.TemporaryDirectory(prefix="oshepherd-sql-") as work:
            query = Path(work) / "query.sql"
            query.touch(mode=0o600)
            query.write_text(kwargs["json"]["query"])
            code, value = self.provider.run(
                ["db", "query", "--remote=" + self.project_ref, "--file", str(query)]
                + ([] if kwargs["json"].get("read_only") else ["--yes"]),
                timeout=65,
            )
        if code == 0 and isinstance(value, dict) and isinstance(value.get("rows"), list):
            return value["rows"]
        if code == 0 and isinstance(value, list):
            return value
        message = str(_error(value).get("message", ""))
        known = known_database_error(message)
        if known:
            raise OperatorError(known)
        if re.search(r"\b(401|403)\b|access token|login", message, re.I):
            raise OperatorError("supabase_cli_login_required_run_supabase_login")
        if code is not None and value is not None and "ERROR" in message:
            raise OperatorError("migration_failed")
        raise OperatorError("database_outcome_ambiguous_resume_installation")


def credential(provider):
    """The private record to save for this provider's authorization."""
    source = getattr(provider, "token_source", None)
    if source in (CLI_TOKEN, CLI_COMMANDS):
        return {"authorization": source}
    return {"access_token": provider.access_token}


def mode(values):
    if not isinstance(values, dict) or not all(
        isinstance(value, str) and value for value in values.values()
    ):
        raise OperatorError("invalid_provider_configuration")
    keys = set(values) - {"organization_id"}
    if keys == {"access_token"}:
        return "token"
    if keys == {"authorization"} and values["authorization"] in (
        CLI_TOKEN,
        CLI_COMMANDS,
    ):
        return values["authorization"]
    raise OperatorError("invalid_provider_configuration")


def cli_token():
    found = access_token()
    if found is None:
        raise OperatorError("supabase_cli_login_required_run_supabase_login")
    return found[0]


def management(values):
    """Return the Management client for a saved provider record of any mode."""
    selected = mode(values)
    if selected == CLI_COMMANDS:
        return CliManagement()
    provider = SupabaseManagement(
        values["access_token"] if selected == "token" else cli_token()
    )
    if selected == CLI_TOKEN:
        provider.token_source = CLI_TOKEN
    return provider


def database(config, values):
    """Return the Management SQL transport for a saved provider record."""
    selected = mode(values)
    if selected == CLI_COMMANDS:
        return CliManagementDatabase(config, values["organization_id"])
    token = values["access_token"] if selected == "token" else cli_token()
    return transport.ManagementDatabase(config, token, values["organization_id"])
