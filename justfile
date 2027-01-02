set positional-arguments

# List the recipes
default:
    @just --list

# Install the dependencies (dev tools included)
install:
    uv sync --extra dev

# Run the offline tests
test *ARGS:
    uv run --extra dev pytest -q "$@"

# Run chine (just run fetch sciencevie item 1913-1920/0001), with the non-empty variables of .env (DISCOGS_TOKEN...)
run *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    # Not `set dotenv-load`: it would also export empty values to `docker compose`, which
    # prefers the environment to .env. A variable already set in the shell wins.
    if [ -f .env ]; then
      while IFS='=' read -r key value; do
        [[ "$key" =~ ^[A-Z_][A-Z0-9_]*$ && -n "$value" && -z "${!key:-}" ]] && export "$key=$value"
      done < .env
    fi
    exec uv run chine "$@"

# Create .env from .env.example with random secrets for the test instances (keeps an existing .env)
compose-env:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v openssl >/dev/null || { echo "error: openssl not found, run it in the devshell (nix develop)" >&2; exit 1; }
    mkdir -p exports
    changed=false
    [ -f .env ] || { cp .env.example .env; changed=true; }
    chmod 600 .env
    for key in DVINYL_PASSJWT DVINYL_SESSION_SECRET DVINYL_SETUP_TOKEN; do
      if ! grep -q "^$key=.\+" .env; then
        value="$(openssl rand -hex 24)"
        [ ${#value} -eq 48 ] || { echo "error: could not generate $key" >&2; exit 1; }
        sed -i "s|^$key=.*|$key=$value|" .env
        changed=true
      fi
    done
    # compose.yaml needs these secrets even to run chine alone: compose reads the whole file
    if $changed; then echo ".env ready (DISCOGS_TOKEN is yours to fill)"; fi

# Run chine in its container (just docker fetch discogs item 972537)
docker *ARGS: compose-env
    # --build: the image follows the Dockerfile and src/ (layer cache: seconds when nothing changed)
    docker compose run --rm --build chine "$@"

# Install the git pre-commit hook
[group('precommit')]
@precommit-install:
    pre-commit install

# Update the pinned versions of the pre-commit hooks
[group('precommit')]
@precommit-update:
    pre-commit autoupdate

# Run every pre-commit hook on the whole repo (current shell)
[group('precommit')]
@precommit-check:
    pre-commit run --all-files

# Reproduce the CI locally in its light shell (devShells.ci): one group or all
[group('precommit')]
@precommit-ci GROUP="":
    nix develop .#ci --command just ci {{GROUP}}

# Hooks of the CI in the current shell, run by GitHub: one group (lint, security, format, test) or all
[group('precommit')]
ci GROUP="":
    #!/usr/bin/env bash
    set -euo pipefail
    # Every hook needs an alias (its CI group), or the CI would never run it
    missing=$(awk '/^ *- id:/ { if (id) print id; id = $3 } /^ *alias:/ { id = "" } END { if (id) print id }' .pre-commit-config.yaml)
    if [ -n "$missing" ]; then
      echo "hooks without alias (CI group) in .pre-commit-config.yaml:" $missing >&2
      exit 1
    fi
    case "{{GROUP}}" in
      "") SKIP=no-commit-to-branch pre-commit run --all-files --show-diff-on-failure ;;
      lint|security|format|test) pre-commit run "{{GROUP}}" --all-files --show-diff-on-failure ;;
      *) echo "unknown group {{GROUP}} (lint, security, format, test)" >&2; exit 1 ;;
    esac
