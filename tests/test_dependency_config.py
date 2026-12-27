"""Check custom-manager coverage against the actual dependency declarations."""

from collections import Counter
import json
from pathlib import Path
import re
import unittest

import yaml

from change_plan import IMAGES, ci_plan
from stack import resolve as resolve_stack

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "renovate.json").read_text())


def compile_regex(expression):
    """Use Python's named-group spelling for Renovate's RE2-compatible patterns."""
    return re.compile(re.sub(r"\(\?<([A-Za-z][A-Za-z0-9_]*)>", r"(?P<\1>", expression))


def extract(manager, content):
    matches = [({}, content)]
    for expression in manager["matchStrings"]:
        next_matches = []
        for previous, text in matches:
            for match in compile_regex(expression).finditer(text):
                next_matches.append((previous | match.groupdict(), match.group(0)))
        matches = next_matches
    return [captures for captures, _ in matches]


def manager_for(path, datasource=None):
    matches = [
        manager
        for manager in CONFIG["customManagers"]
        if (datasource is None or manager.get("datasourceTemplate") == datasource)
        and any(re.search(pattern[1:-1], path) for pattern in manager["managerFilePatterns"])
    ]
    if len(matches) != 1:
        raise AssertionError(f"Expected one custom manager for {path}, got {len(matches)}")
    return matches[0]


class DependencyConfigTests(unittest.TestCase):
    def test_environment_manager_tracks_public_examples_and_excludes_private_files(self):
        manager = manager_for(".env.secrets.example", "docker")
        patterns = [re.compile(pattern[1:-1]) for pattern in manager["managerFilePatterns"]]
        for path in (".env.example", ".env.secrets.example"):
            self.assertTrue(any(pattern.search(path) for pattern in patterns))
        for path in (".env", ".env.secrets", ".env.mwsetup", ".env.mwsetup.example"):
            self.assertFalse(any(pattern.search(path) for pattern in patterns))

    def test_native_assets_update_version_and_checksum_together(self):
        content = (ROOT / "lint-tools.json").read_text()
        manifest = json.loads(content)
        expected = Counter(
            (tool["repository"], asset["version"], asset["sha256"])
            for tool in manifest.values()
            for asset in tool["assets"].values()
        )
        extracted = Counter(
            (match["depName"], match["currentValue"], match["currentDigest"])
            for match in extract(manager_for("lint-tools.json"), content)
        )
        self.assertTrue(expected)
        self.assertEqual(extracted, expected)

    def test_supercronic_download_is_covered_for_both_target_architectures(self):
        path = "resources/mediawiki/Dockerfile"
        content = (ROOT / path).read_text()
        versions = re.findall(
            r"https://github\.com/aptible/supercronic/releases/download/([^/]+)/", content
        )
        manager = manager_for(path)
        self.assertEqual(manager["depNameTemplate"], "aptible/supercronic")
        self.assertTrue(versions)
        self.assertEqual([match["currentValue"] for match in extract(manager, content)], versions)
        self.assertIn("supercronic-linux-${TARGETARCH}", content)

    def test_extension_sources_cover_the_installed_set_and_compatibility_policy(self):
        rows = [
            line.split()
            for line in (ROOT / "resources/mediawiki/extensions.sources").read_text().splitlines()
            if line and not line.startswith("#")
        ]
        dockerfile = (ROOT / "resources/mediawiki/Dockerfile").read_text()
        declared = re.search(r'ENV MW_INSTALL_EXTENSIONS="([^"]+)"', dockerfile)[1]
        expected = declared.replace("\\\n", " ").split() + ["Wanda", "RottenLinks"]
        self.assertEqual(Counter(row[0] for row in rows), Counter(expected))
        self.assertEqual(Counter(row[2] for row in rows), {"branch": 10, "tag": 3, "commit": 3})
        releases = {"Description2", "CookieConsent", "ExternalData"}
        commits = {"Wanda": "master", "WandaScore": "master", "RottenLinks": "main"}
        for name, repository, strategy, ref, *digest in rows:
            with self.subTest(extension=name):
                if name in releases:
                    self.assertEqual(strategy, "tag")
                    self.assertRegex(ref, r"^v?\d+\.\d+\.\d+$")
                    self.assertFalse(digest)
                elif name in commits:
                    self.assertEqual((strategy, ref), ("commit", commits[name]))
                    self.assertEqual(len(digest), 1)
                    self.assertRegex(digest[0], r"^[a-f0-9]{40}$")
                else:
                    self.assertEqual((strategy, ref), ("branch", "REL1_47"))
                    self.assertFalse(digest)
                expected_repository = (
                    "https://github.com/miraheze/RottenLinks"
                    if name == "RottenLinks"
                    else f"https://github.com/wikimedia/mediawiki-extensions-{name}"
                )
                self.assertEqual(repository, expected_repository)

    def test_renovate_tracks_release_tags_and_only_explicit_commit_exceptions(self):
        path = "resources/mediawiki/extensions.sources"
        content = (ROOT / path).read_text()
        rows = [line.split() for line in content.splitlines() if line and not line.startswith("#")]
        for datasource, strategy in (("git-tags", "tag"), ("git-refs", "commit")):
            manager = manager_for(path, datasource)
            expected = [row for row in rows if row[2] == strategy]
            for source in (content, content.rstrip("\n"), content.replace("\n", "\r\n")):
                matches = extract(manager, source)
                actual = [
                    (
                        m["depName"],
                        m["packageName"],
                        strategy,
                        m["currentValue"],
                        *([m["currentDigest"]] if strategy == "commit" else []),
                    )
                    for m in matches
                ]
                self.assertEqual(actual, [tuple(row) for row in expected])
        policy = next(
            rule for rule in CONFIG["packageRules"] if rule.get("matchFileNames") == [path]
        )
        self.assertFalse(policy["automerge"])
        self.assertFalse(policy["ignoreTests"])
        wanda = next(
            rule for rule in CONFIG["packageRules"] if rule.get("groupName") == "Wanda extensions"
        )
        self.assertEqual(set(wanda["matchPackageNames"]), {"Wanda", "WandaScore"})

    def test_service_image_tags_match_in_templates_compose_and_ci(self):
        images = {
            "MARIADB_VERSION": ("mariadb", "database"),
            "CLAMAV_VERSION": ("clamav/clamav-debian", "clamav"),
            "MEMCACHED_VERSION": ("memcached", "memcached"),
            "OPENSEARCH_VERSION": (
                "docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image",
                "opensearch",
            ),
        }
        example = (ROOT / ".env.example").read_text()
        defaults = {
            variable: re.search(rf"^#[ \t]*{variable}=(\S+)$", example, re.MULTILINE)[1]
            for variable in images
        }
        for variable in (*images, "MW_VERSION", "MEMCACHEPHP_VERSION"):
            with self.subTest(variable=variable):
                self.assertRegex(example, rf"(?m)^#[ \t]+{variable}=")
                self.assertNotRegex(example, rf"(?m)^{variable}=")
        expected = Counter(
            (package, defaults[variable]) for variable, (package, _) in images.items()
        )
        compose_files = ("compose.yml",)
        for path in (".env.example", ".env.secrets.example", *compose_files):
            with self.subTest(path=path):
                content = (ROOT / path).read_text()
                extracted = extract(manager_for(path), content)
                self.assertEqual(
                    Counter((entry["depName"], entry["currentValue"]) for entry in extracted),
                    expected,
                )
        services = resolve_stack()["services"]
        for variable, (package, service) in images.items():
            with self.subTest(variable=variable):
                self.assertEqual(services[service]["image"], f"{package}:{defaults[variable]}")
        plan = ci_plan(list(compose_files))
        self.assertTrue(plan["tests"])
        self.assertTrue(plan["runtime"])
        self.assertEqual(plan["build"], list(IMAGES))

    def test_image_and_extension_updates_require_runtime_checks(self):
        for path in ("resources/mediawiki/Dockerfile", "resources/mediawiki/extensions.sources"):
            with self.subTest(path=path):
                plan = ci_plan([path])
                self.assertTrue(plan["runtime"])
                self.assertTrue(plan["tests"])
                self.assertEqual(plan["affected"], ["mediawiki"])
                self.assertEqual(plan["build"], list(IMAGES))

    def test_compatibility_ranges_reject_untested_versions(self):
        cases = {
            "ubuntu": (["24.04"], ["22.04", "26.04", "latest"]),
            "mediawiki": (
                ["1.47", "1.47.1", "1.47.2", "1.47.99"],
                ["1.46", "1.46.6", "1.48", "1.48.0", "1.47.2-rc.1", "2.0.0"],
            ),
            "clamav/clamav-debian": (["1.5.5"], ["1.5.5_base", "1.6.0-rc", "stable"]),
            "memcached": (["1.6.45-alpine"], ["1.6.45", "1.6.45-alpine3.24", "alpine"]),
            "docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image": (
                ["v1.3.20-12", "v2.19.5-4", "v3.8.0-6", "v4.0.0-1", "v10.12.3-45"],
                ["v4.0.0-rc.1", "v4.0.0-beta-1", "v4.0.0", "latest", "main"],
            ),
        }
        for package, (accepted, rejected) in cases.items():
            rule = next(
                rule
                for rule in CONFIG["packageRules"]
                if package in rule.get("matchPackageNames", []) and "allowedVersions" in rule
            )
            pattern = re.compile(rule["allowedVersions"][1:-1])
            for version in accepted:
                with self.subTest(package=package, version=version):
                    self.assertRegex(version, pattern)
            for version in rejected:
                with self.subTest(package=package, version=version):
                    self.assertNotRegex(version, pattern)

    def test_wikimedia_opensearch_major_updates_remain_separate_and_require_review(self):
        package = (
            "docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image"
        )
        rule = next(
            rule for rule in CONFIG["packageRules"] if rule.get("matchPackageNames") == [package]
        )
        self.assertTrue(rule["separateMultipleMajor"])
        self.assertFalse(CONFIG["automerge"])
        versioning = compile_regex(rule["versioning"].removeprefix("regex:"))
        # Wikimedia rebuild suffixes are numeric build components, not prereleases.
        for tag, parts in (
            ("v1.3.20-12", (1, 3, 20, 12)),
            ("v2.19.5-4", (2, 19, 5, 4)),
            ("v3.8.0-6", (3, 8, 0, 6)),
            ("v3.8.0-12", (3, 8, 0, 12)),
            ("v4.0.0-1", (4, 0, 0, 1)),
            ("v10.12.3-45", (10, 12, 3, 45)),
        ):
            match = versioning.fullmatch(tag)
            self.assertIsNotNone(match)
            self.assertEqual(
                tuple(int(match[key]) for key in ("major", "minor", "patch", "build")), parts
            )

    def test_dependabot_security_ownership_does_not_create_regular_prs(self):
        config = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
        self.assertFalse(CONFIG["vulnerabilityAlerts"]["enabled"])
        for ecosystem in config["updates"]:
            with self.subTest(ecosystem=ecosystem["package-ecosystem"]):
                self.assertEqual(ecosystem["open-pull-requests-limit"], 0)
                self.assertNotIn("target-branch", ecosystem)
                self.assertNotIn("ignore", ecosystem)
                self.assertNotIn("cooldown", ecosystem)
