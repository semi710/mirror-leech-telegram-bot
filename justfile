set shell := ["bash", "-cu"]

@default:
    just --list

# --- nix ---

# Build the nix package
@build:
    nix build .#mltb

# Check flake + module evaluate
@check:
    nix flake check

# Re-lock python dependencies after editing pyproject.toml
@lock:
    uv lock

# --- docker (legacy deployment) ---

deploy:
    docker compose up -d --build

logs:
    docker compose logs -f

shell:
    docker exec -it mirror-leech-telegram-bot-app-1 bash

status:
    docker compose ps

update:
    git fetch upstream
    git merge upstream/master
    docker compose up -d --build
