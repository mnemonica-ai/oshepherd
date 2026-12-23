"""Guided creation or selection of Supabase projects without external SQL tools."""

from pathlib import Path

import click

from . import supabase_cli
from .management import SupabaseManagement
from .operator import OperatorConfig
from .private_files import read_private_json, write_private_json
from .provider_setup import (
    check_new_edge_namespace,
    discover_projects,
    ensure_owner,
    prepare_existing_project,
)
from .provisioning import (
    available_regions,
    creation_record,
    execute_creation,
    organizations,
    plan_creation,
    valid_name,
    wait_project,
)
from .releases import OperatorError
from .terminal import symbols


def _label(value):
    return symbols("".join(char for char in str(value) if char.isprintable())[:160])


def _name(value):
    if not valid_name(value):
        raise click.BadParameter(
            "use only English letters, numbers, spaces and hyphens, starting with "
            "a letter or number (220 characters at most)."
        )
    return value


def _token(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 8192
        or any(char.isspace() for char in value)
    ):
        raise OperatorError("invalid_provider_access_token")
    return value


def _remember_token(directory, provider):
    write_private_json(
        directory / "supabase-setup-token.json", supabase_cli.credential(provider)
    )


def _authorize():
    """Ask how oshepherd manages the Supabase account; return its client."""
    found = supabase_cli.access_token()
    version = supabase_cli.cli_version()
    disabled = {}
    if found is None:
        disabled[2] = supabase_cli.login_unavailable_reason()
    if version is None or version < 3:
        disabled[3] = "no Supabase CLI 3 `supabase` command on PATH"
    options = {
        1: "Paste a Supabase personal access token",
        2: "Reuse the Supabase CLI's saved login token"
        + (f" (found in {found[1]})" if found else ""),
        3: "Run Supabase CLI commands (the CLI keeps its own login and access)",
    }
    click.echo("How should oshepherd manage your Supabase account?")
    for number, label in options.items():
        reason = f" (disabled: {disabled[number]})" if number in disabled else ""
        click.echo(f"{number}. {label}{reason}")
    choices = [number for number in options if number not in disabled]
    if len(choices) == 1:
        choice = 1
    else:
        choice = int(
            click.prompt(
                "Authorization",
                type=click.Choice([str(number) for number in choices]),
                default=str(max(choices)),
            )
        )
    if choice == 3:
        return supabase_cli.CliManagement()
    if choice == 2:
        # Read again: the operator may have run `supabase login` meanwhile.
        return _management(supabase_cli.cli_token(), supabase_cli.CLI_TOKEN)
    token = click.prompt("Supabase personal access token", hide_input=True).strip()
    return _management(token, None)


def _management(token, source):
    provider = SupabaseManagement(_token(token))
    provider.token_source = source
    return provider


def _saved(values):
    selected = supabase_cli.mode(values)
    if selected == supabase_cli.CLI_COMMANDS:
        return supabase_cli.CliManagement()
    if selected == supabase_cli.CLI_TOKEN:
        return _management(supabase_cli.cli_token(), selected)
    return _management(values["access_token"], None)


async def _create_project(provider, directory):
    project_plan = creation_record(directory, "project")
    if project_plan is None:
        organization_plan = creation_record(directory, "organization")
        if organization_plan is None:
            choices = await organizations(provider)
            click.echo("0. Create a new organization")
            for index, item in enumerate(choices, 1):
                click.echo(f"{index}. {_label(item['name'])} ({item['slug']})")
            choice = click.prompt(
                "Organization number", type=click.IntRange(0, len(choices))
            )
            if choice:
                organization = choices[choice - 1]
            else:
                name = click.prompt(
                    "New organization name", default="oshepherd", value_proc=_name
                )
                organization_plan = await plan_creation(
                    provider, directory, "organization", name
                )
        if organization_plan is not None:
            _field(
                "Organization",
                _label(organization_plan["name"]),
                "Create/resume this organization.",
            )
            click.confirm(
                "? Authorize this organization creation",
                default=False,
                abort=True,
            )
            _remember_token(directory, provider)
            organization = await execute_creation(provider, directory, "organization")
        _field(
            "Organization", f"{_label(organization['name'])} ({organization['slug']})"
        )
        regions = await available_regions(provider, organization)
        for index, region in enumerate(regions, 1):
            click.echo(f"{index}. {_label(region['name'])} ({region['code']})")
        choice = click.prompt("Region number", type=click.IntRange(1, len(regions)))
        name = click.prompt(
            "New project name", default="oshepherd", value_proc=_name
        )
        project_plan = await plan_creation(
            provider,
            directory,
            "project",
            name,
            organization=organization,
            region=regions[choice - 1]["code"],
        )
    else:
        organization = project_plan["organization"]
        _field(
            "Organization",
            f"{_label(organization['name'])} ({organization['slug']})",
            "Resumed from the saved selection.",
        )
    _field(
        "Project",
        f"{_label(project_plan['name'])} · {project_plan['region']}",
        "Create/resume this project. The unique suffix lets retries find this exact "
        "operation; the database password is generated and saved privately. "
        "Provider project limits may prevent creation.",
    )
    click.confirm(
        "? Authorize this project creation",
        default=False,
        abort=True,
    )
    _remember_token(directory, provider)
    project = await execute_creation(provider, directory, "project")
    click.secho(
        symbols(
            "… Waiting for the selected Supabase project to become healthy "
            "(up to five minutes)."
        ),
        dim=True,
    )
    return await wait_project(provider, project["id"], organization["id"])


def _field(label, value, detail=None):
    click.echo(click.style(f"{label:<14}", bold=True) + symbols(value))
    if detail:
        click.secho(
            click.wrap_text(
                detail, initial_indent=" " * 14, subsequent_indent=" " * 14
            ),
            dim=True,
        )


async def guided_existing_setup(directory, *, profile="edge_free", gateway_url=None):
    """Create/select a project and return (config, owner UUID, Supabase PAT path).

    The historical name remains compatible with the original CLI integration.
    SQL bootstrap uses the Management transport; existing private DB URLs remain
    supported on resume but are never requested by this wizard.
    """
    if profile != "edge_free":
        raise OperatorError("invalid_provider_profile")
    directory = Path(directory).absolute()
    config_file = directory / "connection.json"
    provider_file = directory / "edge-provider.json"
    resuming = (directory / "provider-setup.json").exists()
    saved_token = (
        provider_file
        if provider_file.exists()
        else directory / "supabase-setup-token.json"
    )
    provider = (
        _saved(read_private_json(saved_token))
        if saved_token.exists()
        else _authorize()
    )
    try:
        try:
            await provider.projects()
        except OperatorError as error:
            if str(error) != "provider_access_denied_reauthorize":
                raise
            if provider.token_source == supabase_cli.CLI_TOKEN:
                click.echo(
                    "The Supabase CLI's saved login expired or was revoked. Run "
                    "`supabase login` in another terminal before choosing option 2, "
                    "or choose another option."
                )
            else:
                click.echo(
                    "Saved authorization expired or was revoked. Reauthorize your selected Supabase account."
                )
            await provider.close()
            provider = _authorize()
            try:
                await provider.projects()
            except OperatorError as error:
                if (
                    str(error) == "provider_access_denied_reauthorize"
                    and provider.token_source == supabase_cli.CLI_TOKEN
                ):
                    raise OperatorError(
                        "supabase_cli_login_required_run_supabase_login"
                    ) from None
                raise
        database_url = None
        if resuming:
            binding = read_private_json(directory / "provider-setup.json")
            if binding["profile"] != profile:
                raise OperatorError("provider_setup_target_mismatch")
            project = await wait_project(
                provider, binding["project_ref"], binding["organization_id"]
            )
            saved = OperatorConfig.load(config_file) if config_file.exists() else None
            database_url = (
                saved.database_url.get_secret_value()
                if saved and saved.database_url
                else None
            )
            if gateway_url is None and saved:
                gateway_url = saved.gateway_url
        elif creation_record(directory, "project") or creation_record(
            directory, "organization"
        ):
            project = await _create_project(provider, directory)
        else:
            projects = await discover_projects(provider)
            click.echo("0. Create a new Supabase project")
            for index, item in enumerate(projects, 1):
                click.echo(
                    f"{index}. {_label(item['organization_name'])} / {_label(item['name'])} "
                    f"({item['id']}, {_label(item['region'])}, {_label(item['status'])})"
                )
            choice = click.prompt(
                "Project number", type=click.IntRange(0, len(projects))
            )
            if choice:
                selected = projects[choice - 1]
                project = await wait_project(
                    provider, selected["id"], selected["organization_id"]
                )
            else:
                project = await _create_project(provider, directory)
        organization_id = project["organization_id"]
        click.echo()
        _field(
            "Setup target",
            f"project {project['id']} · {_label(project['region'])} · {profile}",
            f"Organization {_label(organization_id)}. Adds an Oshepherd Auth owner, "
            "schemas, private Storage, schedules, gateway and secrets; preserves "
            "unrelated resources and rejects collisions.",
        )
        selected_organizations = [
            item
            for item in await organizations(provider)
            if item["id"] == organization_id
        ]
        if len(selected_organizations) != 1:
            raise OperatorError("provider_target_mismatch")
        click.confirm(
            "? Authorize setup on this selected project", default=False, abort=True
        )
        config = await prepare_existing_project(
            provider,
            directory,
            project["id"],
            organization_id,
            database_url,
            profile=profile,
            gateway_url=gateway_url,
        )
        if profile == "edge_free":
            await check_new_edge_namespace(provider, config, directory)
        owner = await ensure_owner(config, directory)
        # The bound provider file now contains the credential; remove the temporary
        # recovery copy only after setup finishes successfully.
        temporary = directory / "supabase-setup-token.json"
        if temporary.exists():
            temporary.unlink()
        return config, owner, provider_file
    finally:
        await provider.close()
