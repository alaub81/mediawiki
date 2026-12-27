# Installation and configuration

Run commands from the repository root. The [README](../README.md#quick-start)
explains the public environment template, independent passwords, profiles and
compatibility requirements. Preserve existing credentials, volumes and project
names during updates; the fresh installer below is only for an empty wiki.

## New wiki with published images

Start from the README clone and `.env` preparation. Set the public URL and strong,
separate `MARIADB_ROOT_PASSWORD`, `MARIADB_PASSWORD` and `MEMCACHEPHP_ADMIN_PASS`.
The following procedure is for an **empty wiki database**. Keep the existing
Compose project, database and uploads when changing modes; never use `down -v`
on a real installation.

Select the tracked setup overlay in your private `.env`, replacing the active
`COMPOSE_FILE` assignment. Do not select `compose.config.yml` during installation:

```dotenv
COMPOSE_FILE=compose.yml:compose.setup.yml
MW_AUTO_UPDATE=false
COMPOSE_PROFILES=
CLAMAV_ENABLED=false
MW_WANDA_ENABLED=false
```

Prepare the private setup file once and enter a strong independent administrator
password, for example generated with `openssl rand -hex 32`:

```bash
cp -n .env.mwsetup.example .env.mwsetup
chmod 600 .env .env.mwsetup
```

Edit `.env.mwsetup`: review `MW_LANG`, `MW_ADMIN_USER`, `MW_ADMIN_PASS` and
`MW_ACTIVE_EXTENSIONS`. The installer requires the password or Docker secret
`mw_admin_pass`; there is no fallback administrator password. The tracked
`.env.mwsetup.example` contains placeholders only. `.env.mwsetup` is ignored and
loaded only in setup mode. An existing `.env.setup` must be merged into this file,
or select it explicitly through `MW_SETUP_ENV_FILE=.env.setup` in `.env`.

For password-file deployments, copy `.env.secrets.example` to the ignored
`.env.secrets`, prepare the secret files from the README and put the administrator
password in `secrets/mw_admin_pass`. Use the same setup file for language, username
and extension selection. Replace `compose.config.yml` with `compose.setup.yml`
in `.env.secrets` and use `docker compose --env-file .env.secrets ...` consistently.
Alternatively, use `.env` and append `:compose.secrets.yml` to its selection.
The secret files take precedence; known password environment values are cleared.
The MariaDB root secret is granted only to the database; the wiki installer uses
the application database account.

Prepare just the writable setup directory and give the container's PHP user access
to it. This changes neither the tracked parent directory nor an existing normal
configuration file:

```bash
mkdir -p data/mediawiki/conf/mw_local_settings
docker compose pull
docker compose run --rm --no-deps --user root --entrypoint sh mediawiki \
  -c 'chown www-data:www-data /var/www/html/conf && chmod 750 /var/www/html/conf'
docker compose up -d
```

The setup overlay changes only MediaWiki's setup environment and the writable
configuration-directory mount. Services, images, networks, uploads and search
volumes all come from `compose.yml`. Automatic schema updates and scheduled/startup
maintenance are disabled in setup mode, even if enabled in `.env`. The uninstalled
wiki is not healthy yet; use `--wait` only after installation.

Run the installer explicitly; the entrypoint and VS Code Compose Up do not run it:

```bash
docker compose exec -T -u www-data mediawiki /usr/local/bin/mw-default-setup.sh
docker compose up -d --wait --wait-timeout 180
```

The MariaDB application user is created by the database service on its first
initialization. The installer writes its generated settings into the mounted
`data/mediawiki/conf/mw_local_settings/LocalSettings.php`, updates the extension
schema and creates the initial CirrusSearch indexes. The same custom path is used
by the setup web process and CLI commands. Do not reuse the fresh installer for
an existing populated wiki.

### Older published images

Older published images may still write `$wgAntivirus = false` when ClamAV is off
and fail validation after installing the database. Only for that exact error,
correct the generated file and finish the update:

```bash
docker compose exec -T -u www-data mediawiki sed -i \
  's/^[[:space:]]*\$wgAntivirus = false;$/\$wgAntivirus = null;/' /var/www/html/conf/LocalSettings.php
docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php update --conf /var/www/html/conf/LocalSettings.php --quick
```

Current source builds write the required `null` value. Investigate other installer
errors instead of bypassing validation.

### Switch to normal operation

Keep `data/mediawiki/conf/mw_local_settings/LocalSettings.php` in place. Preserve
an existing ignored `compose.local.yml`; otherwise copy the example:

```bash
cp -n compose.local.yml.example compose.local.yml
docker compose stop mediawiki
```

Enable its commented configuration environment and directory mount:

```yaml
services:
  mediawiki:
    environment:
      MW_CONFIG_FILE: ${MW_CONFIG_FILE}
    volumes:
      - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw
```

Set the selected file and replace the active setup selection in `.env`:

```dotenv
MW_CONFIG_FILE=/var/www/html/conf/LocalSettings.php
COMPOSE_FILE=compose.yml:compose.local.yml
```

Omit `compose.config.yml` on this route: the directory mount plus `MW_CONFIG_FILE`
select the generated file directly. Neither host settings file is copied or
overwritten. Keep existing labels and personal entries in the local overlay.
The directory is intentionally writable; retain the container PHP user's access
on Linux.

Keep the same project, optional profiles and required secrets overlay. Store
`.env.mwsetup` securely or remove it after installation. Normal operation no longer
loads that file or passes setup administrator credentials to MediaWiki.

```bash
docker compose up -d --wait --wait-timeout 180
docker compose ps
curl -fsS 'http://localhost:8080/api.php?action=query&meta=siteinfo&format=json'
```

Use your actual URL/port for the API check. Expect healthy services and a JSON
response containing `query`. Check login, edits, uploads and full-text search.
Normal mode uses the selected `/var/www/html/conf/LocalSettings.php` and restores
the job/update choices in `.env`.
Do not leave `MW_AUTO_UPDATE=true` after a controlled upgrade.

## Local setup variant

For a first installation with locally built images, select:

```dotenv
COMPOSE_FILE=compose.yml:compose.setup.yml:compose.dev.yml
```

Use the same preparation, installer and local-overlay steps above, replacing
`docker compose pull` with `docker compose build --pull`. Afterwards select:

```dotenv
COMPOSE_FILE=compose.yml:compose.dev.yml:compose.local.yml
```

Append personal overlays and `compose.secrets.yml` consistently when required.
Explicit `-f` options override `COMPOSE_FILE` and must include the root base first.
`compose.setup.yml` and `compose.dev.yml` are overlays and no longer work alone.
Do not load `compose.config.yml` together with the setup overlay: it requires the
existing normal settings file and would defeat an empty first installation.

The local VS Code Compose Up/Down configuration can use this `.env` selection when
right-clicking `compose.yml`. Compose Up builds/starts services; run the installer
explicitly in the terminal after startup. See [Compose modes](compose-modes.md).

## Preconfigured example and browser installer alternatives

Both older installation alternatives remain available:

- **Preconfigured file:** copy `data/mediawiki/conf/LocalSettings.php.example`,
  replace its passwords/keys and review all enabled extensions. Mount it at the
  standard path. For an empty database, run the command printed by the entrypoint:
  `php maintenance/run.php installPreConfigured --conf /var/www/html/LocalSettings.php`
  inside the MediaWiki container. Do not point a new schema installation at an
  existing populated wiki database.
- **Browser setup:** initially start without an existing `LocalSettings.php`
  mount, visit the configured public URL and complete the setup wizard using the
  exact database settings from `.env`. Save its generated file to the host, then
  switch to the read-only mount. Retain the extensions/search/security settings
  required by this stack; the bare browser wizard does not configure them all.

Compose maps database credentials from the `MARIADB_*` values in `.env` or the
selected password-file overlay. Setup-specific values come from the ignored
`.env.mwsetup` file. The setup overlay uses that small file instead of passing all
application/database variables into MediaWiki as an additional service env file.

## Configuration keys

The public example contains deliberately unusable placeholders for `$wgSecretKey`
and `$wgUpgradeKey`. If using that file, replace them with two independent values:

```bash
# Unique per-wiki secret key: 32 random bytes, encoded as 64 hex characters.
openssl rand -hex 32
# A separate upgrade key, used as the web-updater password.
openssl rand -hex 16
```

The normal MediaWiki installer generates keys itself. Keep existing private keys
for routine updates. If the old public example values were deployed, rotate them
as a separate security action and review sessions/integrations; do not assume
changing the example file changes an installed wiki. See MediaWiki's official
[secret-key](https://www.mediawiki.org/wiki/Manual:$wgSecretKey) and
[upgrade-key](https://www.mediawiki.org/wiki/Manual:$wgUpgradeKey) documentation.

## Access policy

The generated settings retain MediaWiki's standard access policy, including
anonymous reading and editing. Loading Lockdown alone does not configure namespace
restrictions. Decide the intended access policy before public deployment and
apply explicit changes to the private `LocalSettings.php` if needed. The
[MediaWiki access-control guide](https://www.mediawiki.org/wiki/Manual:Preventing_access)
also covers separate protection for uploaded files. The stack does not silently
turn a new wiki into a private wiki.
