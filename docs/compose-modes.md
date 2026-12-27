# Shared Compose base and local builds

Normal operation and local development share `compose.yml`. It contains service
configuration, published project images, dependencies, healthchecks, profiles,
networks and named volumes. `compose.config.yml` adds the existing private
`data/mediawiki/conf/LocalSettings.php` as a read-only mount. `compose.dev.yml`
adds only local build definitions and the local image names
`mediawiki-custom:local` and `memcachephp:local`.

## Select files in .env

Keep one active `COMPOSE_FILE` assignment in your private `.env`:

```dotenv
# Published images with an existing wiki configuration.
COMPOSE_FILE=compose.yml:compose.config.yml
# Alternative for local builds; replace the active assignment above.
# COMPOSE_FILE=compose.yml:compose.config.yml:compose.dev.yml
```

These examples use the Linux/macOS `:` separator. Windows uses `;` by default,
or you can explicitly configure `COMPOSE_PATH_SEPARATOR`.
Run commands from the repository root with the same environment selection:

```bash
docker compose config --quiet
docker compose up -d
docker compose ps
docker compose logs --tail 100 mediawiki
```

For local development, select the dev overlay and run
`docker compose up -d --build`. To return to published images, remove the dev
overlay from the selection and recreate the services. Do not change the project
name, database credentials or named volumes when changing build mode.
`COMPOSE_PROJECT_NAME`/`-p` identify the Compose project; `PROJECT_NAME` is also
used for this repository's network-interface names and is not a substitute.

The public environment template selects published images by default. Updating
an existing `.env` requires only adding or reviewing `COMPOSE_FILE`; never replace
private credentials with the template. A wiki must already have valid settings
and an initialized database for normal operation. Local building does not invoke
the fresh installer.

## Explicit files, local overrides and secrets

Explicit `-f` options replace `COMPOSE_FILE`. The equivalent local-build command is:

```bash
docker compose --env-file .env -f compose.yml -f compose.config.yml -f compose.dev.yml up -d --build
```

Keep the root base first: relative build and mount paths resolve from it. The
dev overlay no longer runs as a standalone stack. Container runtime settings
remain in the base, so changes apply consistently to published-image and local
build modes.

When using `COMPOSE_FILE`, Compose does not automatically append a pre-existing
`compose.override.yml`. Preserve such a file and explicitly append it last if it
contains personal mounts, settings or services. For example, after reviewing it:

```dotenv
COMPOSE_FILE=compose.yml:compose.config.yml:compose.dev.yml:compose.override.yml
```

An optional personal `compose.local.yml` can be selected the same way; it is
ignored by Git. Only name files that actually exist.

### Local overlay

After setup, if you do not already have a personal `compose.local.yml`, copy the
[example](../compose.local.yml.example):

```bash
cp -n compose.local.yml.example compose.local.yml
```

The example preserves Autoheal/Watchtower labels and keeps custom mounts
commented. After setup, enable the matching configuration environment and mount:

```yaml
services:
  mediawiki:
    environment:
      MW_CONFIG_FILE: ${MW_CONFIG_FILE}
    volumes:
      - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw
```

In `.env`, set `MW_CONFIG_FILE=/var/www/html/conf/LocalSettings.php`. For this
custom-directory route, use `COMPOSE_FILE=compose.yml:compose.local.yml`, or
`compose.yml:compose.dev.yml:compose.local.yml` for local builds. The standard-path
mount from `compose.config.yml` is unnecessary and is omitted. Keep an existing
personal local overlay; enable only the entries needed for your deployment.
Validate and apply with:

```bash
docker compose config --quiet
docker compose up -d
```

### Optional bind mounts

The template keeps mounts in commented short syntax:

```yaml
    # volumes:
    #   - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw
```

Uncomment `volumes:` and the required entries. Create the corresponding host
files/directories first. Other examples include read-only `robots.txt`, `.htaccess`,
`favicon/`, `ads.txt` and ClamAV's `clamd.conf`. If using the normal configuration
at `data/mediawiki/conf/LocalSettings.php` instead, keep `compose.config.yml` and
leave the custom configuration environment/directory mount disabled.
See the [installation handover](installation.md#switch-to-normal-operation).

### Autoheal and Watchtower labels

The example enables labels for every application service: `autoheal: "true"` and
`com.centurylinklabs.watchtower.enable: "true"`, including
ClamAV when its profile is enabled. Remove labels you do not intend to use. Autoheal integration relies on an
Autoheal service already running in another stack and configured to monitor
`autoheal=true` labels. That service restarts labelled containers when their
existing healthcheck reports `unhealthy`. See the
[Autoheal documentation](https://github.com/willfarrell/docker-autoheal).
The Watchtower label opts these services into an existing Watchtower instance
configured to select labelled containers. The shared `compose.yml` contains
neither label; both are selected through the local overlay.

The tracked `.env.secrets.example` template selects
`compose.yml:compose.config.yml:compose.secrets.yml`. For local builds, use
`compose.yml:compose.config.yml:compose.dev.yml:compose.secrets.yml`.
Copy it to the ignored `.env.secrets` (or merge its settings into `.env`).
Supply the required private secret files and permissions as described in the
[README](../README.md#use-password-files-with-docker-compose). Do not restore
password environment values through a personal override loaded afterwards.

## Setup is an overlay; CI stays isolated

`compose.setup.yml` now adds only the writable installer settings mount and
first-install environment to the shared base. Select one of these in `.env`:

```dotenv
# First installation with published images:
COMPOSE_FILE=compose.yml:compose.setup.yml
# Or first installation with local builds:
# COMPOSE_FILE=compose.yml:compose.setup.yml:compose.dev.yml
```

Omit `compose.config.yml` until the generated host settings file exists. Setup
values (`MW_LANG`, `MW_ADMIN_USER`, `MW_ADMIN_PASS`, `MW_ACTIVE_EXTENSIONS`) come
from the ignored `.env.mwsetup`, copied from `.env.mwsetup.example`. Select a
different private file with `MW_SETUP_ENV_FILE` in `.env` when necessary. The
administrator password can instead come from the existing Docker secret.
No extra install override is needed.

Setup disables automatic updates and background maintenance. Start the services,
run the installer explicitly, then follow the
[first-install procedure](installation.md#new-wiki-with-published-images) and replace
`compose.setup.yml` with `compose.config.yml`, appending `compose.local.yml` after
the optional dev overlay. The local overlay selects the generated file in place,
without copying it or enabling the writable setup directory. Keep the same Compose project and named volumes. For local
builds, keep `compose.dev.yml` in the selection. Append `compose.secrets.yml` when
using password files. Neither setup nor dev is a standalone stack anymore.

CI and release keep selecting the production base and their isolated test
override explicitly. They do not load the private `.env`, the normal settings
mount or local deployment overlays. Existing application healthchecks, optional
profiles, security tests and Trivy gates remain in force.

## Archived originals and verification

The former `archive/2026-11-19-compose-base-dev/` snapshot was removed from
the working tree. Its public Compose files, environment templates and README
remain available in Git history before commit `06fd34f`.

Offline Compose tests validate all four optional-profile combinations, runtime
parity, environment-based mode selection, project/volume identity, local overlay
precedence, secrets and explicit setup/CI selection. Run the
[pre-commit checks](development.md#before-every-commit), then the full E2E suite
for changes to the shared runtime.

Docker documents [file selection](https://docs.docker.com/compose/how-tos/environment-variables/envvars/#compose_file)
and [merge order and relative paths](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/).
