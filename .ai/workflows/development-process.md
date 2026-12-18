# Development process

How a change gets from an issue to a pull request in this repository. The
[repository contract](../../AGENTS.md) comes first wherever the two differ.

## 1. Understand the issue

- Read the issue, its comments and any reviewed plan on it.
- Check whether the work is already done on main.
- Find the code in the [system overview](../system-overview/README.md) and look for
  an existing module to extend.
- Larger work can use the [issue workflow](implementation/README.md).

## 2. Write the test first

- Add a failing test under `tests/` that shows the intended behaviour.
- Replace network access with fixtures or mocks.
- Cover the error cases. Missing data should raise or be reported, not become zero.

The [test collection guide](../../docs/development/test-collection.md) explains which
tests are collected and how packages are imported.

## 3. Make the change

- Keep it within the scope of the issue.
- Add no dependency outside `uv.lock` unless the issue asks for one.
- Update the documentation the change makes wrong.

## 4. Check it

```bash
uv run --extra dev black src/ tests/
uv run --extra dev isort src/ tests/
uv run --extra dev flake8 src/
uv run python -m pytest tests/path/to/affected_tests
```

The [hook configuration](../../.pre-commit-config.yaml) lists every local check,
including the security, secret and file checks. Tool settings are in the
[package configuration](../../pyproject.toml).

## 5. Open a pull request

- Use a title with a semantic prefix, such as `fix(eia): ...`.
- Open the description with the result, then link the issue and list the checks run.
- State anything left undone.

Pull requests run the tests of the touched modules. The full suite runs every night
on main. Both are defined in the [workflow folder](../../.github/workflows/).

## Releases

The [release workflow](../../.github/workflows/release.yml) validates, tests and
builds a release. It starts from a `v*.*.*` tag or by hand. A release is the
maintainer's decision, not a step in an ordinary change.
