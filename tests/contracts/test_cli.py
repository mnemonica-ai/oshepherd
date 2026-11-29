from importlib.metadata import version

from click.testing import CliRunner

from oshepherd.cli import main


def test_version_prints_installed_release():
    result = CliRunner().invoke(main, ["--version"])

    assert result.exit_code == 0
    assert result.output == f"oshepherd version {version('oshepherd')}\n"


def test_help_places_version_directly_below_ascii_banner():
    result = CliRunner().invoke(main, ["--help"])

    assert result.exit_code == 0
    header, help_text = result.output.split("\n\n", 1)
    *banner, release = header.splitlines()
    assert len(banner) > 1
    assert all(line.strip() and line.isascii() for line in banner)
    assert release == f"oshepherd version {version('oshepherd')}"
    assert help_text.startswith("Usage:")
    assert "--version" in help_text
