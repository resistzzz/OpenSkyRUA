# Releasing checklist

This repository is currently prepared locally. Use this checklist when you
create the public GitHub repository and make the first release.

## 1. Choose names and URLs

- Repository name proposed here: `rua-lite` (package `rua-lite`, import
  `rua_lite`, CLI `rualite` / `rua-lite`).
- Check that the GitHub name, PyPI project name `rua-lite`, and CLI name are
  available before publishing.
- Add `[project.urls]` to `pyproject.toml` (Homepage, Repository, Issues) with
  the real URLs. They are intentionally not filled in yet.
- Replace or add CI badges in `README.md` / `README_cn.md` once the repository
  URL is known. The current badges are static and need no repository URL.
- For GitHub private vulnerability reporting, enable it in the repository
  settings so `SECURITY.md` has a working channel.

## 2. Check the tree

- Confirm there are no API keys, robot addresses, personal paths, or run
  directories in the commit.
- Confirm `LICENSE` is present.
- Confirm both READMEs and docs links resolve.
- Run locally:

  ```bash
  python -m pip install -e ".[dev]"
  python -m ruff check src tests examples benchmarks/libero
  python -m unittest discover -s tests -t . -v
  rualite demo --no-render
  ```

- Optional but recommended: check the MCP server with a real client such as
  Claude Code or the official Python MCP SDK. The project's own stdio tests are
  in `tests/test_mcp.py`; a manual SDK check can use SDK 2.x's `ClientSession`
  and `stdio_client`.

## 3. Create the GitHub repository

```bash
git init -b main
git add .
git commit -m "Initial OpenSkyRUA implementation"
# create the empty remote repository first, then:
git remote add origin git@github.com:<account>/rua-lite.git
git push -u origin main
```

Do not force-push or rewrite history after publishing.

## 4. First release

- Update the version in `src/rua_lite/version.py`, and in `CHANGELOG.md` move
  entries from Unreleased to a dated version.
- Build artifacts:

  ```bash
  python -m pip install build twine
  python -m build
  python -m twine check dist/*
  ```

- Publish via PyPI Trusted Publishing (preferred) or a scoped API token.
- Tag the release and create GitHub release notes from `CHANGELOG.md`.
- Verify installation from PyPI in a fresh venv:

  ```bash
  python -m venv /tmp/rua-lite-check
  /tmp/rua-lite-check/bin/pip install rua-lite
  /tmp/rua-lite-check/bin/rualite demo --no-render
  ```

## 5. After publishing

- Add the CI badge with the real `<account>/rua-lite` path.
- Enable Dependabot or equivalent dependency updates if desired.
- Keep the ROS 2 and hardware examples clearly marked as examples until they
  have been exercised on real hardware.
