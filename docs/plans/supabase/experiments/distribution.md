# Distribution verification and manual release

Updated December 23, 2026. This is packaging infrastructure, not evidence that a
published package or hosted profile is qualified. The Edge profile remains
`qualified: false`; strict disconnect cancellation is still an open gate.

## Local artifact verification

From the checkout, after the release manifest and dependency exports have been
refreshed and reviewed:

```sh
uv sync --locked --extra supabase --extra installer
uv run --locked python -m scripts.verify_candidate \
  --build --dist .oshepherd/local/distribution-candidate \
  --report .oshepherd/local/distribution-candidate-verification.json
```

The output directory must be absent or empty. `uv build` builds the sdist and then
the wheel from that sdist. Verification checks:

- Exactly one wheel and one sdist, matching project/package versions and console
  entry point.
- Packaged Python, SQL and Edge assets match the current source manifest
  and source bytes; omitted or unexpected package files fail validation.
- Archives contain no tests, `.oshepherd`, environment files, worker sessions,
  known provider/connection files, unsafe paths or archive links.
- The exact wheel installs through uv in an isolated environment outside the
  checkout. The installed release hashes and `oshepherd`, `share`, `join`,
  `invite`, `service` and `supabase` help entry points work without provider
  credentials, Docker, Redis, Ollama or a database server.
- A JSON report records package version, artifact SHA256 values, manifest SHA256,
  source Git commit and the unchanged profile qualification flags.

The CLI smoke checks are not real inference acceptance. The separate
[onboarding acceptance](cli-onboarding.md) and
[independent acceptance](independent-acceptance.md) reports describe lifecycle
coverage. Packaging checks do not waive any inference, cancellation or hosted
validation requirement.

To verify previously built artifacts against their earlier report:

```sh
uv run --locked python -m scripts.verify_candidate \
  --dist .oshepherd/local/distribution-candidate \
  --expected-report .oshepherd/local/distribution-candidate-verification.json
```

A changed source commit, source manifest or distribution hash fails the comparison.
Verification accepts stable, prerelease and local version labels. Add
`--require-prerelease` to reject anything but a non-local prerelease or
development version.

## Manual release

The GitHub release workflows, `bump-and-release.yaml` and
`candidate-release.yaml`, were removed on December 23, 2026. Until an automated
release workflow is defined, a maintainer releases from their own machine:

- Bump the version in a reviewed branch: `pyproject.toml`, `setup.py`,
  `_config.yml` and `uv.lock`. Regenerate the release manifest after the final
  source changes. Do not reuse an already published version.
- From the merged commit, build and verify the distributions with the
  `verify_candidate` command above, using a new output directory.
- Publish only those two verified files, naming them explicitly:
  `uv publish OUTPUT_DIR/*.whl OUTPUT_DIR/*.tar.gz`.
- After publication, validate the pinned `uvx --from 'oshepherd[supabase]==VERSION'
  oshepherd share` and `join` journeys from clean machines, including the selected
  cloud targets and one-time invitations. Never claim this acceptance based on
  `--help` alone.

## October 31 verification evidence

The actual `0.0.25a1` sdist and wheel passed archive/source/manifest verification
and installed CLI help checks in an isolated uv environment outside the checkout.
The private report is `.oshepherd/local/candidate-verification-20261031.json`.
The initial build run correctly exposed a verifier incompatibility with uv's
one-byte `dist/.gitignore` marker; the verifier now permits only that regular-file
marker and a regression rejects other hidden content. Seventeen artifact contract
tests pass. The final repository suite and live lifecycle results belong in the
[progress ledger](../progress.md); package help checks do not establish inference.

The pinned CI uv 0.9.18 successfully read lockfile revision 5 and generated matching
full/runtime exports with `--locked --offline`; the existing CI pin is retained.

The October 31 candidate was r3, which supersedes earlier evidence after service fixes:
wheel SHA256 `f62659a957c4bc987867f630e780ed8b5f69770929df27e246fc273bd9ef45dc`,
sdist SHA256 `0bdb12c14cf60c678bb875d1983224b6c6190fce5aad9623aacaa66d4939576d`,
manifest SHA256 `5f61f66a0c7057f6cbdd1ef4c0729f7f22fb9ea22616c5ca375d0ec7a3161339`.
The Edge profile stays `qualified: false`. The artifacts are in
`.oshepherd/local/candidate-20261031-r3/`.

## Sources

The build and publish behavior follows the official
[uv package guide](https://docs.astral.sh/uv/guides/package/).
