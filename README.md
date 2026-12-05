# adblock2mikrotik

Convert ad-blocking filter lists to MikroTik RouterOS DNS adlist format.

> [!TIP]
> Ready-to-use URL for RouterOS:

```text
https://eugenescodes.github.io/adblock2mikrotik/hosts.txt
```

## Overview

Transforms popular ad-blocking filter lists (Hagezi) into a compact format
compatible with the MikroTik RouterOS 7.15+ DNS adlist feature. Optimized for
memory-constrained low-resource devices like the
[RB951Ui-2nD hAP](https://mikrotik.com/product/RB951Ui-2nD) (which has 16 MB
storage).

### Sources

| List | Description |
| --- | --- |
| [Hagezi Multi PRO mini](https://github.com/hagezi/dns-blocklists?tab=readme-ov-file#promini) | General ad/tracker blocking |
| [Hagezi TIF mini](https://github.com/hagezi/dns-blocklists?tab=readme-ov-file#tifmini) | Threat intelligence feeds |
<!--
| [Hagezi Gambling mini](https://github.com/hagezi/dns-blocklists?tab=readme-ov-file#gamblingmini) | Gambling sites |
-->

## Features

- Converts `||example.com^` rules to MikroTik DNS adlist format
  (`0.0.0.0 example.com`)
- Deduplicates entries across all sources, in the order the sources are
  configured
- Validates ASCII domain names and label lengths; rejects malformed labels
  and IDN/punycode TLDs
- Extracts and validates domains from each rule while streaming the download —
  raw rule text is never held in memory
- Writes `hosts.txt` atomically — a failed or interrupted run never leaves a
  partial file in place
- Exits non-zero, writing nothing, if any configured source can't be fetched or
  if the result would be empty — a narrow or stale list is never published
- Command-line interface with `--config`, `--output`, and
  `--dry-run` (validate sources without writing anything)
- Runs anywhere: `uv run`, `uvx` straight from GitHub (no cloning), or Docker
- Compatible with RouterOS 7.15+

### How the published list is updated

The `Update hosts` workflow regenerates `hosts.txt`, combines it with
[pages/index.html](pages/index.html), and deploys both to GitHub Pages every
four hours. Editing the page template on `main` also runs the workflow and
regenerates the list. Deployments happen even if the list has not changed. The
generated file is not committed to `main`; if generation or publication fails,
the previous Pages deployment stays in place. GitHub Pages must be enabled with
**Settings → Pages → Build and deployment → Source: GitHub Actions**. To trigger
a deployment manually, run **Update hosts** from the Actions tab.

## Usage

### Option 1 — uv (recommended)

```bash
# Install uv if not already installed (macOS / Linux)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Clone and run
git clone https://github.com/eugenescodes/adblock2mikrotik
cd adblock2mikrotik
uv run adblock2mikrotik
```

`uv run` automatically creates a virtual environment, installs the project with
its dependencies, and runs the `adblock2mikrotik` command — no manual setup
required.

### Option 2 — uvx (no cloning)

Run the latest version straight from GitHub, without cloning the repository:

```bash
uvx --from git+https://github.com/eugenescodes/adblock2mikrotik adblock2mikrotik
```

`hosts.txt` is written to the current directory. The default sources are bundled
with the package; to use your own, put a `config.toml` in the current directory
(see [Configuration](#configuration)).

### Option 3 — Docker

```bash
docker build -t adblock2mikrotik .

# Linux / macOS
docker run --rm --user $(id -u):$(id -g) -v "$(pwd)":/output adblock2mikrotik

# Windows (PowerShell)
docker run --rm -v "${PWD}:/output" adblock2mikrotik
```

> [!NOTE]
> The `-v` flag mounts your current directory into the container at `/output`.
> The converter writes `hosts.txt` to `/output`, so the file appears directly
> in your current directory on the host — no manual copying needed.
>
> On Linux, the image runs as the non-root user `appuser` (UID/GID `999`).
> This user may not be able to write to your bind-mounted directory. Use
> `--user $(id -u):$(id -g)` to run the converter as *you*, so `hosts.txt` is
> writable and owned by your current user. Not required on macOS or Windows
> (Docker Desktop handles this automatically).
>
> On SELinux systems (Fedora, RHEL, CentOS), add the `:Z` suffix to the volume
> so the bind mount is relabeled for the container: `-v "$(pwd)":/output:Z`.

With any of these options, `hosts.txt` is created in the current directory
(unless you pass `--output`).

### Command-line options

```text
adblock2mikrotik [-h] [-V] [-c FILE] [-o FILE] [-n] [-q]
```

| Option | Description |
| --- | --- |
| `-h`, `--help` | Show help and exit |
| `-V`, `--version` | Show the version and exit |
| `-c FILE`, `--config FILE` | Read sources from this TOML file. The file must exist — unlike `./config.toml`, a missing `--config` file is an error, not a reason to use the defaults |
| `-o FILE`, `--output FILE` | Write the hosts file here (the directory must exist) |
| `-n`, `--dry-run` | Do everything — fetch, validate, deduplicate, report the counts — but don't write the hosts file. The exit status is the same as for a real run |
| `-q`, `--quiet` | Only log warnings and errors |

Defaults without options: sources from `./config.toml` if it exists, otherwise
the [bundled default sources](#configuration); output to `$OUTPUT_DIR/hosts.txt`
if `OUTPUT_DIR` is set (as in the Docker image), otherwise `./hosts.txt`.
Command-line options take precedence over both.

Examples:

```bash
uv run adblock2mikrotik --config my-lists.toml --output /tmp/blocklist.txt
uv run adblock2mikrotik --dry-run -c new.toml       # check a new config
uv run adblock2mikrotik -q                          # quiet, e.g. for cron
docker run --rm adblock2mikrotik --help             # options work with Docker too
```

The exit status is `0` on success, `1` if the configuration is unusable or any
source could not be fetched (nothing is written in that case), and `2` for
invalid command-line arguments. This makes it easy to use in scripts, for
example to switch to a new config only if it works:

```bash
uv run adblock2mikrotik --dry-run -c new.toml && mv new.toml config.toml
```

## MikroTik RouterOS Integration

### Add adlist via URL

```routeros
/ip/dns/adlist add \
    url=https://eugenescodes.github.io/adblock2mikrotik/hosts.txt \
    ssl-verify=no
```

### Optional: enable SSL verification

If you want to use `ssl-verify=yes`, you can download and import
[CA certificates](https://curl.se/docs/caextract.html) using the following
commands:

```routeros
/tool fetch url=https://curl.se/ca/cacert.pem

/certificate import file-name=cacert.pem passphrase=""

/ip/dns/adlist add \
    url=https://eugenescodes.github.io/adblock2mikrotik/hosts.txt \
    ssl-verify=yes
```

See also the official MikroTik documentation:

- [DNS Adlist - MikroTik Documentation](https://help.mikrotik.com/docs/spaces/ROS/pages/37748767/DNS#DNS-Adlist)
- [Certificates - MikroTik Documentation](https://help.mikrotik.com/docs/spaces/ROS/pages/2555969/Certificates)

## Configuration

By default, the converter uses a few pre-configured Hagezi filter lists (see
[Sources](#sources) above). These defaults live in
[`src/adblock2mikrotik/config.toml.example`](src/adblock2mikrotik/config.toml.example)
— the same file you copy to customize your own sources, so there's a single
place to look. You can override them by creating a `config.toml` file:

### Customize sources

- Copy the example configuration:

```bash
cp src/adblock2mikrotik/config.toml.example config.toml
```

- Edit `config.toml` to add or remove sources:

```toml
[sources]
urls = [
    "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/adblock/pro.mini.txt",
    "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/adblock/tif.mini.txt",
]
```

- Check it without touching your current `hosts.txt`, then run the converter:

```bash
uv run adblock2mikrotik --dry-run
uv run adblock2mikrotik
```

Instead of `./config.toml`, you can keep the file anywhere and pass it with
`--config path/to/file.toml` (see
[Command-line options](#command-line-options)).

The converter loads sources from `config.toml` in the current working directory.
If that file does not exist, it falls back to `config.toml.example`, which is
bundled inside the installed package. If `config.toml` exists but has no usable
`[sources] urls` — malformed TOML, a value that isn't a list of URL strings, or
an empty list — the converter reports an error and exits with a non-zero status
without writing `hosts.txt`: a typo in your own config is never silently
replaced by the defaults. The same applies if the bundled fallback is itself
unusable.

> [!NOTE]
> `config.toml.example` must stay inside the package directory
> (`src/adblock2mikrotik/`) — it's the built-in fallback, not just
> documentation. It is shipped as package data and read via
> `importlib.resources`, so it is found wherever the package is installed
> (virtual environment, Docker image, `uvx`). A test checks that it is present
> and valid.

#### Using a custom `config.toml` with Docker

The image only bundles `config.toml.example`; your own `config.toml` isn't baked
in (it's excluded via `.dockerignore`, same as it's gitignored). To use one,
mount it into the container's working directory, `/app`:

```bash
docker run --rm --user $(id -u):$(id -g) \
  -v "$(pwd)":/output \
  -v "$(pwd)/config.toml":/app/config.toml:ro \
  adblock2mikrotik
```

Or mount it anywhere and point `--config` at it:
`-v "$(pwd)/my.toml":/config/my.toml:ro ... adblock2mikrotik --config /config/my.toml`.

### Finding additional filter lists

You can use any blocklist in AdBlock format (`||domain.com^` syntax). Only these
domain rules are converted; everything else in a list — comments, cosmetic
filters (`##`), exception rules (`@@||…`), regular expressions and wildcards —
is skipped. A source that contains no supported rules at all fails the run.

For more Hagezi lists, visit the
[Hagezi DNS blocklists repository](https://github.com/hagezi/dns-blocklists).

## Development

This project uses [uv](https://docs.astral.sh/uv/) for dependency management,
[Ruff](https://docs.astral.sh/ruff/) for linting/formatting,
[ty](https://docs.astral.sh/ty/) for static type checking,
[zizmor](https://docs.zizmor.sh/) for GitHub Actions security checks,
[pytest](https://docs.pytest.org/) for testing, and
[pre-commit](https://pre-commit.com/) to run all of these automatically as git
hooks.

### Project structure

The project uses the
[`src` layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)
and is built with `uv_build`:

```text
src/adblock2mikrotik/
├── __init__.py            # package version (__version__, read from pyproject.toml)
├── __main__.py            # allows `python -m adblock2mikrotik`
├── converter.py           # command-line interface, fetching,
│                          # parsing, deduplication, writing hosts.txt
└── config.toml.example    # default sources (package data, built-in fallback)
tests/
└── test_converter.py
```

The `adblock2mikrotik` command is defined in `[project.scripts]` in
`pyproject.toml` and calls `adblock2mikrotik.converter:main`. `uv sync` installs
the project into `.venv` in editable mode, so code changes take effect
immediately — no reinstall needed. The version is set once, in
`[project] version` in `pyproject.toml`; `adblock2mikrotik --version` reads it
from there.

### Prerequisites

Install `uv` (replaces `pip` and `venv`)
[more info about uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### One-time setup (after cloning)

```bash
uv sync                        # install all dependencies, including dev tools
uv run pre-commit install      # enable the git hooks for this clone
```

That's it — from now on the checks run by themselves: on every `git commit` and
on every `git push`. There is nothing to remember or run by hand.

> [!NOTE]
> `pre-commit install` installs **both** hooks (`.git/hooks/pre-commit` and
> `.git/hooks/pre-push`), as configured by `default_install_hook_types` in
> `.pre-commit-config.yaml`. It only affects your local clone, so every
> contributor runs it once in their own clone. The first time a hook runs,
> pre-commit may take longer while it creates the hook environments and
> downloads the required tools; it caches them for later runs.

### How the checks are organized

Checks run at three points. Formatting and lint hooks can fix files on commit;
`ty`, `zizmor`, and `pytest` report problems on push. CI runs the checks across
the repository and builds the Docker image.

| When | What runs | Fixes automatically? |
| --- | --- | --- |
| `git commit` | Formatting, linting, file hygiene, workflow schemas | Yes, where possible |
| `git push` | ty, zizmor, pytest | No — you fix the reported problem |
| CI (push to `main`, Pull Request to `main`, or manual) | Repository checks and Docker build | Fix-capable hooks may modify the runner checkout; CI does not commit changes |

### On every commit

File-specific hooks run on staged files. Workflow and file hygiene checks run
against the repository on commit.

| Check | What it does |
| --- | --- |
| `ruff check --fix` | Lints Python and auto-fixes what it can (import order, outdated syntax, unused imports, …) |
| `ruff format` | Formats Python code |
| `rumdl --fix` | Lints and auto-fixes Markdown files |
| `trailing-whitespace`, `end-of-file-fixer` | Remove trailing spaces, ensure a final newline |
| `mixed-line-ending` | Converts Windows line endings (CRLF) to LF |
| `fix-byte-order-marker` | Removes the invisible UTF-8 BOM some Windows editors add at the start of a file |
| `check-case-conflict` | Blocks file names that differ only in case (`README.md` vs `Readme.md`), which break on macOS/Windows |
| `check-yaml`, `check-toml`, `check-merge-conflict` | Catch broken config files and leftover merge markers |
| `check-added-large-files`, `detect-private-key` | Block accidentally committed large files and private keys |
| `check-symlinks`, `debug-statements` | Catch broken symlinks and leftover Python debugger statements |
| `uv lock --check` | Fails if `pyproject.toml` changed but `uv.lock` wasn't updated — run `uv lock` |
| `check-github-workflows`, `check-dependabot` | Validate `.github/` files against their official schemas |

What happens next:

- **All checks pass** → the commit is created as usual.

- **A hook fixed something** → the commit is stopped so you can see what
  changed. The fixes are already in your files — just stage them and commit
  again:

  ```bash
  git add -u
  git commit
  ```

  (In VS Code: review the changes, then press **Commit** again.)

- **An error can't be fixed automatically** → the commit is stopped and the
  output shows the file, line and rule. Fix it by hand, then commit again.

### On every push

Before anything is sent to GitHub, the `pre-push` hook runs:

| Check | What it does |
| --- | --- |
| `ty` | Static type checking of the whole project |
| `zizmor` | Security analysis of GitHub Actions workflows and repository configuration |
| `pytest` | Runs the full test suite |

These checks cannot fix problems. They are configured for `pre-push`, so a
failing check blocks the push. Fix the reported issue, then commit and push
again.

### GitHub Actions workflows

The repository uses these workflows:

| Workflow | Runs on | What it does |
| --- | --- | --- |
| [`ci.yml`](.github/workflows/ci.yml) | push to `main`, Pull Request to `main`, manual | Runs pre-commit hooks, ty, zizmor, pytest, and a Docker build |
| [`update-hosts.yml`](.github/workflows/update-hosts.yml) | every four hours, manual, or when `pages/index.html` changes on `main` | Generates `hosts.txt`, prepares the site, deploys it, and verifies both published files |

The CI workflow does not commit changes. Auto-fixing hooks may modify files in
the runner checkout; if that happens, the job fails and shows the diff. To fix
it, run
`uv run pre-commit run --all-files` locally, commit the changes and push again.

### Line endings and encoding

The repository stores every text file with LF line endings, on every OS. This is
enforced in two layers:

- **`.gitattributes`** (`* text=auto eol=lf`) — git itself normalizes
  line endings on commit and checkout. This works for everyone, even without
  the hooks installed.
- **pre-commit hooks** — `mixed-line-ending` and
  `fix-byte-order-marker` fix files before they are committed.

Save text files as UTF-8. The hooks remove a UTF-8 byte-order mark, but there is
no repository-wide check that validates the encoding of every file.

> [!TIP]
> **Windows:** no special git setup is needed — `.gitattributes` takes
> precedence over your `core.autocrlf` setting. Just make sure your editor saves
> files as UTF-8 (without BOM); if it doesn't, the hook fixes it.

### Running checks manually

The hooks cover all of this, but you can run any check yourself:

```bash
uv run pre-commit run --all-files  # all pre-commit-stage checks
uv run pre-commit run --all-files --hook-stage pre-push  # push checks

uv run ruff check . --fix   # lint + autofix
uv run ruff format .        # format
uv run ty check             # type checking
uv run zizmor .             # GitHub Actions security analysis
uv run pytest -v            # tests
```

### Skipping the hooks

In an emergency, skip them for a single command:

```bash
git commit --no-verify   # skip the commit hooks
git push --no-verify     # skip the push hooks
```

CI still runs every check, so skipped problems will show up there.

### Updating hook versions

The Ruff, ty, zizmor and pytest hooks run through `uv run`, so they always use
the versions pinned in `uv.lock` (updated by Dependabot). The other hooks are
pinned by `rev:` in `.pre-commit-config.yaml`, which Dependabot does not update
— refresh them from time to time:

```bash
uv run pre-commit autoupdate
uv run pre-commit run --all-files   # make sure everything still passes
```

> [!NOTE]
> Development dependencies (ruff, ty, zizmor, pytest, and pre-commit) are
> **not** included in the Docker image, which contains only production
> dependencies.

## Contributing

1. Open a
   [GitHub issue](https://github.com/eugenescodes/adblock2mikrotik/issues) to
   discuss major changes before starting work.
2. Fork the repo and create a feature branch:
   `git checkout -b feature/your-feature`
3. Do the [one-time setup](#one-time-setup-after-cloning) — `uv sync` and
   `uv run pre-commit install`. Formatting is fixed on commit, while `ty`,
   `zizmor`, and the tests run on push.
4. Make your changes and commit with a clear message.
5. Push to your fork and open a Pull Request targeting `main` with a
   description of what and why.
6. CI runs all checks on the Pull Request. If it fails, the job log
   explains what to fix.

## License

[GNU GPL v3.0](LICENSE)

## Acknowledgments

- [Hagezi](https://github.com/hagezi/dns-blocklists) for maintaining
  comprehensive filter lists
- MikroTik for the DNS adlist feature in RouterOS 7.15+

---

> This tool is not affiliated with MikroTik.
