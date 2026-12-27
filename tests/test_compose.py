"""Resolve public examples and verify profiles, runtime parity and secret boundaries."""

import copy
import json
import os
from pathlib import Path
import subprocess
import re
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ((), ("clamav",))
STACKS = {
    "production": ("compose.yml", "compose.config.yml"),
    "development": ("compose.yml", "compose.config.yml", "compose.dev.yml"),
    "setup": ("compose.yml", "compose.setup.yml"),
    "setup-development": ("compose.yml", "compose.setup.yml", "compose.dev.yml"),
}


def resolve(
    files=(),
    profiles=(),
    env_file=".env.example",
    directory=ROOT,
    project="mw-config-test",
    setup_env_file=None,
):
    # Personal .env values and exported application variables must not affect tests.
    environment = {
        key: value for key, value in os.environ.items() if key in ("PATH", "HOME", "TMPDIR")
    }
    environment["COMPOSE_PROFILES"] = ",".join(profiles)
    environment["MW_SETUP_ENV_FILE"] = str(setup_env_file or ROOT / ".env.mwsetup.example")
    args = ["docker", "compose"]
    if project:
        args.extend(("--project-name", project))
    if env_file:
        args.extend(("--env-file", str(env_file)))
    for file in files:
        args.extend(("-f", file))
    result = subprocess.run(
        [*args, "config", "--format", "json"],
        cwd=directory,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode:
        # Avoid printing resolved environment values, including example passwords.
        raise AssertionError(f"Compose configuration failed for {files}: {result.stderr}")
    return json.loads(result.stdout)


class ComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.configurations = {
            (variant, profiles): resolve(files, profiles)
            for variant, files in STACKS.items()
            for profiles in PROFILES
        }

    def test_profiles_select_services_and_keep_search_internal(self):
        core = {"mediawiki", "database", "memcached", "memcachephp", "opensearch"}
        for (file, profiles), config in self.configurations.items():
            with self.subTest(file=file, profiles=profiles):
                self.assertEqual(set(config["services"]), core | set(profiles))
                search = config["services"]["opensearch"]
                self.assertFalse(search.get("ports"), "OpenSearch must not expose host ports")
                self.assertTrue(config["networks"]["backend-nw"]["internal"])

    def test_production_development_runtime_parity(self):
        for profiles in PROFILES:
            with self.subTest(profiles=profiles):
                production = copy.deepcopy(self.configurations[("production", profiles)])
                development = copy.deepcopy(self.configurations[("development", profiles)])
                volumes = development["services"]["mediawiki"]["volumes"]
                # Both normal-operation modes mount the same existing read-only settings.
                local = [
                    volume
                    for volume in volumes
                    if volume["target"] == "/var/www/html/LocalSettings.php"
                ]
                self.assertEqual(len(local), 1)
                self.assertEqual(local[0]["type"], "bind")
                self.assertTrue(local[0]["read_only"])
                for config in (production, development):
                    for image in ("mediawiki", "memcachephp"):
                        config["services"][image].pop("build", None)
                        config["services"][image].pop("image", None)
                self.assertEqual(production, development)

    def test_setup_keeps_writable_configuration_and_uploads(self):
        for variant in ("setup", "setup-development"):
            config = self.configurations[(variant, ())]
            wiki = config["services"]["mediawiki"]
            mounts = {mount["target"]: mount for mount in wiki["volumes"]}
            self.assertEqual(mounts["/var/www/html/conf"]["type"], "bind")
            self.assertFalse(mounts["/var/www/html/conf"].get("read_only", False))
            self.assertEqual(mounts["/var/www/html/images"]["type"], "volume")
            self.assertNotIn("/var/www/html/LocalSettings.php", mounts)
            self.assertEqual(
                wiki["environment"]["MW_CONFIG_FILE"], "/var/www/html/conf/LocalSettings.php"
            )
            self.assertEqual(wiki["environment"]["MW_AUTO_UPDATE"], "false")
            self.assertEqual(wiki["environment"]["MW_JOBS_CRON"], "false")

    def test_setup_inherits_shared_services_and_builds_only_with_dev_overlay(self):
        for profiles in PROFILES:
            base = resolve(("compose.yml",), profiles)
            for variant in ("setup", "setup-development"):
                setup = self.configurations[(variant, profiles)]
                self.assertEqual(setup["volumes"], base["volumes"])
                self.assertEqual(setup["networks"], base["networks"])
                for name, service in base["services"].items():
                    if name not in ("mediawiki", "memcachephp"):
                        self.assertEqual(setup["services"][name], service)
                for name in ("mediawiki", "memcachephp"):
                    self.assertEqual(
                        "build" in setup["services"][name], variant.endswith("development")
                    )
                    if variant == "setup":
                        self.assertEqual(
                            setup["services"][name]["image"], base["services"][name]["image"]
                        )

    def test_setup_uses_env_credentials_and_pauses_background_writers(self):
        with tempfile.TemporaryDirectory() as temporary:
            env = Path(temporary) / "setup.env"
            credentials = Path(temporary) / "credentials.env"
            credentials.write_text(
                "MW_LANG=en\nMW_ADMIN_USER=SetupAdmin\nMW_ADMIN_PASS=fixture-password\n"
                "MW_ACTIVE_EXTENSIONS=Cite ParserFunctions\n"
            )
            env.write_text(
                (ROOT / ".env.example").read_text()
                + "\nMW_AUTO_UPDATE=true\nMW_JOBS_CRON=true\n"
                + "MW_CS_INDEX_UPDATE=true\nMW_CS_INDEX_RUN_ON_START=true\n"
            )
            setup = resolve(STACKS["setup"], env_file=env, setup_env_file=credentials)["services"][
                "mediawiki"
            ]
        environment = setup["environment"]
        self.assertEqual(environment["MW_LANG"], "en")
        self.assertEqual(environment["MW_ADMIN_USER"], "SetupAdmin")
        self.assertEqual(environment["MW_ADMIN_PASS"], "fixture-password")
        self.assertEqual(environment["MW_ACTIVE_EXTENSIONS"], "Cite ParserFunctions")
        self.assertNotIn("env_file", setup)
        for name in (
            "MW_AUTO_UPDATE",
            "MW_JOBS_CRON",
            "MW_CS_INDEX_UPDATE",
            "MW_CS_INDEX_RUN_ON_START",
            "MW_SITEMAP_GENERATION",
            "MW_SITEMAP_RUN_ON_START",
            "MW_ROTTENLINKS_GENERATION",
            "MW_ROTTENLINKS_RUN_ON_START",
        ):
            self.assertEqual(environment[name], "false")

    def test_ci_override_resolves_build_contexts_from_root_base(self):
        config = resolve(["compose.yml", "tests/compose.test.yml"], env_file=".env.ci-test")
        for service in ("mediawiki", "memcachephp"):
            self.assertEqual(
                Path(config["services"][service]["build"]["context"]), ROOT / "resources" / service
            )
            self.assertEqual(config["services"][service]["pull_policy"], "never")
        self.assertEqual(
            config["services"]["mediawiki"]["environment"]["MW_CONFIG_FILE"],
            "/var/www/html/conf/LocalSettings.php",
        )

    def test_secrets_overlay_removes_password_values_and_exposes_only_required_files(self):
        config = resolve(env_file=".env.secrets.example")
        services = config["services"]
        for service, variables in {
            "mediawiki": ("MW_DB_PASS", "MW_WANDA_OPENAI_API_KEY"),
            "database": ("MARIADB_PASSWORD", "MARIADB_ROOT_PASSWORD"),
            "memcachephp": ("MEMCACHEPHP_ADMIN_PASS",),
        }.items():
            for variable in variables:
                self.assertFalse(services[service]["environment"].get(variable))
        expected = {
            "mediawiki": {
                "mw_db_pass",
                "mw_admin_pass",
                "mw_wanda_openai_api_key",
            },
            "database": {"mariadb_root_password", "mw_db_pass"},
            "memcachephp": {"memcachephp_admin_pass"},
        }
        for service, secrets in expected.items():
            self.assertEqual({item["source"] for item in services[service]["secrets"]}, secrets)
        self.assertEqual(
            services["database"]["environment"]["MARIADB_PASSWORD_FILE"], "/run/secrets/mw_db_pass"
        )
        self.assertEqual(
            services["memcachephp"]["environment"]["MEMCACHEPHP_ADMIN_PASS_FILE"],
            "/run/secrets/memcachephp_admin_pass",
        )

    def test_opensearch3_preserves_the_existing_volume_identity(self):
        for variant in STACKS:
            with self.subTest(variant=variant):
                current = self.configurations[(variant, ())]
                search = current["services"]["opensearch"]
                self.assertTrue(search["image"].endswith(":v3.8.0-6"))
                self.assertEqual(len(search["volumes"]), 1)
                self.assertEqual(search["volumes"][0]["source"], "data_osdata")
                self.assertEqual(search["volumes"][0]["target"], "/usr/share/opensearch/data")
                self.assertEqual(
                    current["volumes"]["data_osdata"]["name"], "mw-config-test_data_osdata"
                )
                self.assertNotIn("data_osdata_v3", current["volumes"])
                self.assertFalse(search.get("ports"))

    def test_environment_selection_matches_explicit_files(self):
        implicit = resolve()
        self.assertEqual(implicit, self.configurations[("production", ())])
        self.assertNotIn("build", implicit["services"]["mediawiki"])
        self.assertNotIn("build", implicit["services"]["memcachephp"])

    def test_custom_directory_local_overlay_selects_generated_settings(self):
        template = (ROOT / "compose.local.yml.example").read_text()
        self.assertIn(
            "    # volumes:\n"
            "    #   - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw\n",
            template,
        )
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            overlay = directory / "compose.local.yml"
            for line in (
                "environment:",
                "  MW_CONFIG_FILE: ${MW_CONFIG_FILE}",
                "volumes:",
                "  - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw",
            ):
                template = template.replace(f"    # {line}\n", f"    {line}\n", 1)
            overlay.write_text(template)
            environment = directory / "fixture.env"
            environment.write_text(
                (ROOT / ".env.example").read_text()
                + "\nMW_CONFIG_FILE=/var/www/html/conf/LocalSettings.php\n"
            )
            for profiles in PROFILES:
                config = resolve(
                    ("compose.yml", "compose.dev.yml", str(overlay)),
                    profiles,
                    env_file=environment,
                )
                wiki = config["services"]["mediawiki"]
                mounts = {mount["target"]: mount for mount in wiki["volumes"]}
                self.assertNotIn("/var/www/html/LocalSettings.php", mounts)
                self.assertEqual(
                    mounts["/var/www/html/conf"]["source"],
                    str(ROOT / "data/mediawiki/conf/mw_local_settings"),
                )
                self.assertFalse(mounts["/var/www/html/conf"].get("read_only", False))
                self.assertEqual(
                    wiki["environment"]["MW_CONFIG_FILE"], "/var/www/html/conf/LocalSettings.php"
                )
                self.assertNotIn("MW_ADMIN_PASS", wiki["environment"])
                self.assertEqual(
                    config["volumes"], self.configurations[("development", profiles)]["volumes"]
                )

    def test_example_image_versions_are_optional_compose_overrides(self):
        files = STACKS["production"]
        profiles = ("clamav",)
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "compose.env"
            fixture.write_text("")
            defaults = resolve(files, profiles, env_file=fixture)["services"]
            example = self.configurations[("production", profiles)]["services"]
            self.assertEqual(
                {name: service["image"] for name, service in example.items()},
                {name: service["image"] for name, service in defaults.items()},
            )
            fixture.write_text(
                re.sub(
                    r"^# OPENSEARCH_VERSION=\S+$",
                    "OPENSEARCH_VERSION=v1.3.20-11",
                    (ROOT / ".env.example").read_text(),
                    flags=re.MULTILINE,
                )
            )
            overridden = resolve(files, profiles, env_file=fixture)["services"]["opensearch"]
        self.assertEqual(
            overridden["image"],
            "docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image:v1.3.20-11",
        )

    def test_default_env_discovery_switches_builds_and_keeps_project_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for name in (
                "compose.yml",
                "compose.config.yml",
                "compose.dev.yml",
                "compose.setup.yml",
            ):
                shutil.copyfile(ROOT / name, directory / name)
            template = (ROOT / ".env.example").read_text()
            results = {}
            for variant in STACKS:
                selection = ":".join(STACKS[variant])
                content = re.sub(
                    r"^COMPOSE_FILE=.*$", f"COMPOSE_FILE={selection}", template, flags=re.MULTILINE
                )
                (directory / ".env").write_text(content + "\nCOMPOSE_PROJECT_NAME=existing-wiki\n")
                config = resolve(env_file=None, directory=directory, project=None)
                self.assertEqual(config["name"], "existing-wiki")
                self.assertEqual(config["volumes"]["data_db"]["name"], "existing-wiki_data_db")
                self.assertEqual(
                    config["volumes"]["data_mw_images"]["name"], "existing-wiki_data_mw_images"
                )
                self.assertEqual(len(config["services"]["mediawiki"]["ports"]), 1)
                results[variant] = config
                self.assertEqual(
                    config["volumes"]["data_osdata"]["name"], "existing-wiki_data_osdata"
                )
            for service in ("mediawiki", "memcachephp"):
                self.assertNotIn("build", results["production"]["services"][service])
                self.assertIn("build", results["development"]["services"][service])
                self.assertEqual(
                    Path(results["development"]["services"][service]["build"]["context"]),
                    directory.resolve() / "resources" / service,
                )

    def test_setup_secrets_keep_admin_password_out_of_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            credentials = Path(temporary) / "setup.env"
            credentials.write_text(
                "MW_LANG=fr\nMW_ADMIN_USER=SetupAdmin\nMW_ADMIN_PASS=fixture-password\n"
            )
            for variant in ("setup", "setup-development"):
                config = resolve(
                    (*STACKS[variant], "compose.secrets.yml"),
                    env_file=".env.secrets.example",
                    setup_env_file=credentials,
                )
                wiki = config["services"]["mediawiki"]
                self.assertFalse(wiki["environment"].get("MW_ADMIN_PASS"))
                self.assertFalse(wiki["environment"].get("MW_DB_PASS"))
                self.assertIn("mw_admin_pass", {secret["source"] for secret in wiki["secrets"]})
                self.assertEqual(wiki["environment"]["MW_LANG"], "fr")
                self.assertEqual(wiki["environment"]["MW_ADMIN_USER"], "SetupAdmin")
                self.assertEqual(
                    wiki["environment"]["MW_CONFIG_FILE"], "/var/www/html/conf/LocalSettings.php"
                )

    def test_explicit_files_override_environment_selection_for_setup_and_ci(self):
        self.assertEqual(resolve(STACKS["setup"]), self.configurations[("setup", ())])
        with tempfile.TemporaryDirectory() as temporary:
            template = Path(temporary) / "ci.env"
            template.write_text(
                (ROOT / ".env.example").read_text() + "\nMW_CI_ENV_FILE=.env.ci-test\n"
            )
            ci = resolve(("compose.yml", "tests/compose.test.yml"), env_file=template)
        self.assertFalse(
            any(mount["type"] == "bind" for mount in ci["services"]["mediawiki"]["volumes"])
        )

    def test_local_overlay_loads_last_and_secrets_work_with_dev_profiles(self):
        for profiles in PROFILES:
            with self.subTest(profiles=profiles):
                config = resolve(
                    (*STACKS["development"], "compose.secrets.yml"),
                    profiles,
                    ".env.secrets.example",
                )
                self.assertIn("build", config["services"]["mediawiki"])
                self.assertFalse(config["services"]["mediawiki"]["environment"].get("MW_DB_PASS"))
                self.assertEqual(
                    config["services"]["mediawiki"]["secrets"][0]["source"], "mw_db_pass"
                )
        with tempfile.TemporaryDirectory() as temporary:
            overlay = Path(temporary) / "compose.local.yml"
            overlay.write_text(
                'services:\n  mediawiki:\n    environment:\n      MW_SITENAME: "Local wiki"\n'
            )
            config = resolve((*STACKS["development"], str(overlay)))
            self.assertEqual(
                config["services"]["mediawiki"]["environment"]["MW_SITENAME"], "Local wiki"
            )
            self.assertIn("build", config["services"]["mediawiki"])


if __name__ == "__main__":
    unittest.main()
