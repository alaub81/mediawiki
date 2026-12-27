"""Compare RelatedArticles API credentials on the isolated private test wiki."""

import http.cookiejar
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

base = f"http://localhost:{os.environ['MW_HTTP_PORT']}/api.php"
authenticated = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
anonymous = urllib.request.build_opener()


def request(client, **parameters):
    data = urllib.parse.urlencode({"format": "json", "formatversion": "2", **parameters}).encode()
    try:
        response = client.open(base, data, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return json.load(response)


for attempt in range(60):
    try:
        if "query" in request(anonymous, action="query", meta="siteinfo"):
            break
    except (OSError, ValueError):
        pass
    time.sleep(1)
else:
    raise RuntimeError("Private-wiki probe: public API did not become ready")

token = request(authenticated, action="query", meta="tokens", type="login")["query"]["tokens"][
    "logintoken"
]
login = request(
    authenticated,
    action="login",
    lgname=os.environ["MW_ADMIN_USER"],
    lgpassword=os.environ["MW_ADMIN_PASS"],
    lgtoken=token,
)
if login.get("login", {}).get("result") != "Success":
    raise RuntimeError("Private-wiki probe: administrator login failed")

try:
    subprocess.run(
        ["docker", "compose", "exec", "-T", "mediawiki", "touch", "/tmp/e2e-private-read"],
        check=True,
    )
    parameters = {
        "action": "query",
        "titles": "E2E-Tagcloud-Test",
        "prop": "pageimages",
        "piprop": "thumbnail",
        "pithumbsize": "160",
    }
    if "error" not in request(anonymous, **parameters):
        raise RuntimeError("Private-wiki probe: anonymous request was not denied")
    result = request(authenticated, **parameters)
    if "error" in result or not result.get("query", {}).get("pages"):
        raise RuntimeError("Private-wiki probe: authenticated thumbnail query failed")
    if "error" not in request(authenticated, origin="*", **parameters):
        raise RuntimeError(
            "Private-wiki probe: upstream wildcard unexpectedly kept authentication; review the patch"
        )
    print(
        "PASS RelatedArticles private wiki: credentialed thumbnail query works; upstream origin=* loses read access"
    )
finally:
    subprocess.run(
        ["docker", "compose", "exec", "-T", "mediawiki", "rm", "-f", "/tmp/e2e-private-read"],
        check=True,
    )
