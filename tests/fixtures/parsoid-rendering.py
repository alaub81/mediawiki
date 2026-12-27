"""Exercise extension output through real Parsoid article requests on the disposable E2E stack."""

import html.parser
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path


class Page(html.parser.HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.meta = {}
        self.ids = {}
        self.stack = []
        self.scripts = []
        self.script = False
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            self.meta[attrs.get("name", attrs.get("property", ""))] = attrs.get("content", "")
        if tag == "script":
            self.script = True
        if tag == "span":
            self.stack.append(attrs.get("id"))

    def handle_endtag(self, tag):
        if tag == "script":
            self.script = False
        if tag == "span" and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.script:
            self.scripts.append(data)
        for key in self.stack:
            if key:
                self.ids[key] = self.ids.get(key, "") + data


def run(*args, **kw):
    result = subprocess.run(["docker", "compose", *args], text=True, capture_output=True, **kw)
    if result.returncode:
        print(result.stdout, result.stderr, flush=True)
        result.check_returncode()
    return result.stdout


# The E2E runner owns the entire config volume; exercise optional parser functions too.
run(
    "exec",
    "-T",
    "mediawiki",
    "sh",
    "-c",
    "cat >> \"$MW_CONFIG_FILE\" <<'PHP'\n\n$wgEnableMetaDescriptionFunctions = true;\nPHP\n",
)
run("restart", "mediawiki")
for attempt in range(30):
    try:
        urllib.request.urlopen(
            "http://127.0.0.1:"
            + os.environ["MW_HTTP_PORT"]
            + "/api.php?action=query&meta=siteinfo&format=json",
            timeout=5,
        ).close()
        break
    except OSError:
        time.sleep(1)
run(
    "exec",
    "-T",
    "-u",
    "www-data",
    "mediawiki",
    "php",
    "maintenance/run.php",
    "edit",
    "--summary",
    "Parsoid Lua fixture",
    "--no-rc",
    "Module:E2EParsoid",
    input="return { main = function () return 'LuaMarker92741' end }\n",
)
run(
    "exec",
    "-T",
    "-u",
    "www-data",
    "mediawiki",
    "php",
    "maintenance/run.php",
    "edit",
    "--summary",
    "Parsoid CSS fixture",
    "--no-rc",
    "Template:E2EParsoid/styles.css",
    input=".parsoid-audit { color: red; }\n",
)
cases = {
    "DescriptionAuto": (
        "An automatic description with the marker AutoDescription92741.",
        lambda p, s: "AutoDescription92741" in p.meta.get("description", ""),
    ),
    "DescriptionExplicit": (
        "{{#description2:ManualDescription92741}}\nOrdinary paragraph.",
        lambda p, s: p.meta.get("description") == "ManualDescription92741",
    ),
    "WikiSEOFunction": (
        "{{#seo:description=SeoDescription92741|keywords=SeoKeywords92741}}\nSEO body.",
        lambda p, s: (
            p.meta.get("description") == "SeoDescription92741"
            and "SeoKeywords92741" in p.meta.get("keywords", "")
        ),
    ),
    "WikiSEOTag": (
        '<seo description="SeoTag92741" keywords="SeoTagKeywords92741" />\nSEO body.',
        lambda p, s: (
            p.meta.get("description") == "SeoTag92741"
            and "SeoTagKeywords92741" in p.meta.get("keywords", "")
        ),
    ),
    "RelatedArticles": (
        "{{#related:RelatedOne92741}}{{#related:RelatedTwo92741}}\nRelated body.",
        lambda p, s: all(
            x in "".join(p.scripts)
            for x in ["wgRelatedArticles", "RelatedOne92741", "RelatedTwo92741"]
        ),
    ),
    "HitCounters": (
        '<span id="views">{{NUMBEROFVIEWS}}</span>\n<span id="pageviews">{{#numberofpageviews:E2E-Parser-Member}}</span>',
        lambda p, s: all(
            re.fullmatch(r"[\d\s.,]+", p.ids.get(k, "")) for k in ["views", "pageviews"]
        ),
    ),
    "TopTenPages": (
        "<TopTenPages>5</TopTenPages>",
        lambda p, s: "<ol" in s and "E2E-Parsoid-" in s,
    ),
    "SecureLinkFixer": (
        "[http://github.com LinkMarker92741]",
        lambda p, s: 'href="https://github.com"' in s or 'href="https://github.com/"' in s,
    ),
    "Cite": (
        "Text<ref>ReferenceMarker92741</ref><references />",
        lambda p, s: "mw-references" in s and "ReferenceMarker92741" in s,
    ),
    "Poem": (
        "<poem>PoemOne92741\nPoemTwo92741</poem>",
        lambda p, s: 'class="poem"' in s and "PoemTwo92741" in s and "<br" in s,
    ),
    "SyntaxHighlight": (
        '<syntaxhighlight lang="python">print("HighlightMarker92741")</syntaxhighlight>',
        lambda p, s: "mw-highlight" in s and "HighlightMarker92741" in s,
    ),
    "Math": ("<math>x^2+y^2</math>", lambda p, s: "mwe-math-element" in s and "<math" in s),
    "ParserFunctions": (
        '<span id="function">{{#if:yes|ParserFunction92741|wrong}}</span>',
        lambda p, s: p.ids.get("function") == "ParserFunction92741",
    ),
    "Scribunto": (
        '<span id="lua">{{#invoke:E2EParsoid|main}}</span>',
        lambda p, s: p.ids.get("lua") == "LuaMarker92741",
    ),
    "TemplateStyles": (
        '<templatestyles src="Template:E2EParsoid/styles.css"/><span class="parsoid-audit">CSSMarker92741</span>',
        lambda p, s: (
            "mw:Extension/templatestyles" in s and ".parsoid-audit" in s and "color:red" in s
        ),
    ),
    "TemplateData": (
        '<templatedata>{"description":"TemplateDataMarker92741","params":{}}</templatedata>',
        lambda p, s: "mw-templatedata-doc" in s and "TemplateDataMarker92741" in s,
    ),
    "CategoryTree": (
        "<categorytree>E2E-Parser-Category</categorytree>",
        lambda p, s: "CategoryTree" in s and "E2E-Parser-Member" in s,
    ),
    "InputBox": (
        "<inputbox>\ntype=search\nbuttonlabel=InputMarker92741\n</inputbox>",
        lambda p, s: "mw-inputbox" in s and "InputMarker92741" in s,
    ),
    "ExternalDataCSVHeader": (
        '<span id="external">{{#external_value:a|text=value\nCSVHeader92741|format=csv with header|data=a=value}}</span>',
        lambda p, s: p.ids.get("external", "").strip() == "CSVHeader92741",
    ),
    "ExternalDataText": (
        '<span id="external">{{#external_value:a|text=ExternalText92741|format=text|data=a=__text}}</span>',
        lambda p, s: p.ids.get("external", "").strip() == "ExternalText92741",
    ),
    "ExternalDataJSON": (
        '<span id="external">{{#external_value:a|text={"value":"ExternalJSON92741"}|format=json|data=a=value}}</span>',
        lambda p, s: p.ids.get("external", "").strip() == "ExternalJSON92741",
    ),
    "RottenLinksFunction": (
        '<span id="rotten">{{#rl_status:http://does-not-exist.invalid/e2e-broken}}</span>',
        lambda p, s: re.fullmatch(r"-?\d+", p.ids.get("rotten", "").strip()) is not None,
    ),
}
run(
    "exec",
    "-T",
    "-u",
    "www-data",
    "mediawiki",
    "php",
    "maintenance/run.php",
    "edit",
    "--summary",
    "Category fixture",
    "--no-rc",
    "Category:E2E-Parser-Category",
    input="E2E category description\n",
)
cases["CategoryTree"] = (
    '<categorytree mode="pages">E2E-Parser-Category</categorytree>',
    lambda p, s: "CategoryTree" in s and "E2E-Parser-Member" in s,
)
failures = []
for name, (wt, check) in cases.items():
    title = "E2E-Parsoid-" + name
    try:
        run(
            "exec",
            "-T",
            "-u",
            "www-data",
            "mediawiki",
            "php",
            "maintenance/run.php",
            "edit",
            "--summary",
            "Parsoid regression",
            "--no-rc",
            title,
            input=wt + "\n",
        )
        with urllib.request.urlopen(
            "http://127.0.0.1:" + os.environ["MW_HTTP_PORT"] + "/wiki/" + title, timeout=60
        ) as response:
            source = response.read().decode()
        p = Page(source)
        assert "data-mw-parsoid-version=" in source
        assert not any(
            x in source for x in ["Fatal error", "Original exception", "MediaWiki internal error"]
        )
        assert check(p, source), str(p.meta) + " " + str(p.ids)
        print("PASS", name, flush=True)
    except Exception as error:
        failures.append(name)
        print("FAIL", name, str(error), flush=True)
        legacy = run(
            "exec",
            "-T",
            "-u",
            "www-data",
            "mediawiki",
            "php",
            "maintenance/run.php",
            "parse",
            input=wt,
        )
        print("LEGACY CONTROL", name, legacy, flush=True)
        if "source" in locals():
            (Path(os.environ["TMPDIR"]) / (name + ".html")).write_text(source)

if failures:
    raise SystemExit("Failed: " + ", ".join(failures))
