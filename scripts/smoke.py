#!/usr/bin/env python3
"""Verify a fresh demo stack, then remove only that stack and its volume."""

import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import (
    HTTPBasicAuthHandler,
    HTTPDigestAuthHandler,
    HTTPPasswordMgrWithDefaultRealm,
    build_opener,
    ProxyHandler,
    Request,
)
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SITE = "http://sample-site/"
HIT_TERM = "orchidlamp"
HIT_URL = SITE + "desk-lamp.html"
MISS_TERM = "volcanocanoe"
EXPECTED_URLS = sorted([SITE, HIT_URL, SITE + "tool-tray.html"])
DATA = "/opt/yacy_search_server/DATA"
PRIVATE_SETTINGS = {
    "network.unit.definition": "defaults/yacy.network.intranet.unit",
    "network.unit.name": "intranet",
    "network.unit.domain": "local",
    "network.unit.dht": "false",
    "allowDistributeIndex": "false",
    "allowReceiveIndex": "false",
    "allowReceiveIndex.search": "false",
}
# These are the public defaults of the pinned demo image.
PASSWORDS = HTTPPasswordMgrWithDefaultRealm()
PASSWORD_ORIGINS = set()
HTTP = build_opener(
    ProxyHandler({}),
    HTTPBasicAuthHandler(PASSWORDS),
    HTTPDigestAuthHandler(PASSWORDS),
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(args, *, capture=False, timeout=120, **kwargs):
    return subprocess.run(
        args,
        check=True,
        text=True,
        capture_output=capture,
        cwd=ROOT,
        timeout=timeout,
        **kwargs,
    ).stdout


def fetch(base, path, params=None, *, post=False):
    data = urlencode(params).encode() if params is not None else None
    if data is not None and not post:
        path += "?" + data.decode("ascii")
        data = None
    if base not in PASSWORD_ORIGINS:
        PASSWORDS.add_password(None, base + "/", "admin", "yacy")
        PASSWORD_ORIGINS.add(base)
    headers = {"Referer": base + "/CrawlStartExpert.html"} if post else {}
    with HTTP.open(Request(base + path, data=data, headers=headers), timeout=12) as response:
        return response.read()


def wait_for(label, check, *, seconds=120):
    expires = time.monotonic() + seconds
    last = None
    while time.monotonic() < expires:
        try:
            last = check()
            if last:
                return last
        except (URLError, http.client.HTTPException, ConnectionResetError, TimeoutError, json.JSONDecodeError) as error:
            last = error
        time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {label}. Last observation: {last!r}")


def search(base, query):
    response = json.loads(fetch(base, "/yacysearch.json", {
        "query": query,
        "resource": "local",
        "verify": "cacheonly",
    }))
    channel, = response["channels"]
    return {
        "query": query,
        "total_results": int(channel["totalResults"]),
        "urls": [item["link"] for item in channel["items"]],
    }


def inspect_index(base):
    response = json.loads(fetch(base, "/solr/select", {
        "core": "collection1",
        "q": "*:*",
        "fq": "httpstatus_i:200",
        "fl": "sku",
        "rows": 20,
        "wt": "json",
    }))["response"]
    return response["numFound"], sorted(doc["sku"] for doc in response["docs"])


def assert_private(compose):
    config = compose("exec", "-T", "yacy", "cat", DATA + "/SETTINGS/yacy.conf", capture=True)
    properties = {}
    for line in config.splitlines():
        if not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            properties[key.strip()] = value.strip()
    observed = {key: properties.get(key) for key in PRIVATE_SETTINGS}
    require(observed == PRIVATE_SETTINGS, f"Unexpected effective network settings: {observed}")
    return observed


def inspect_container(compose):
    container_id = compose("ps", "-q", "yacy", capture=True).strip()
    container, = json.loads(run(["docker", "inspect", container_id], capture=True))
    image, = json.loads(run(["docker", "image", "inspect", container["Image"]], capture=True))
    mount, = [mount for mount in container["Mounts"] if mount["Destination"] == DATA]
    require(mount["Type"] == "volume" and mount["RW"], f"Expected a writable named volume at {DATA}")
    require(container["Config"]["Image"] in image["RepoDigests"], "Running image digest does not match the Compose pin")
    return {
        "image": container["Config"]["Image"],
        "image_id": image["Id"],
        "platform": f'{image["Os"]}/{image["Architecture"]}',
        "started_at": container["State"]["StartedAt"],
        "volume": mount["Name"],
    }


def capture_search(base, chrome, directory):
    url = base + "/yacysearch.html?" + urlencode({
        "query": HIT_TERM, "resource": "local", "verify": "cacheonly"
    })
    target = directory / "search.png"
    with tempfile.TemporaryDirectory(prefix="yacy-chrome-") as profile:
        browser = [
            chrome, "--headless", "--disable-gpu", "--no-first-run",
            f"--user-data-dir={profile}", "--window-size=1280,800",
            "--virtual-time-budget=3500",
        ]
        dom = run([*browser, "--dump-dom", url], capture=True, timeout=35)
        require(f'href="{HIT_URL}"' in dom, "Search UI did not display the expected result link")
        run([*browser, f"--screenshot={target}", url], capture=True, timeout=35)
    payload = target.read_bytes()
    require(payload.startswith(b"\x89PNG\r\n\x1a\n") and len(payload) > 1000, "Missing browser screenshot")


def published_address(compose):
    address = compose("port", "yacy", "8090", capture=True).strip()
    require(address.startswith("127.0.0.1:"), f"Unexpected host bind: {address}")
    return address


def verify(compose, directory, chrome, expected_platform):
    compose("up", "-d", "--wait", "--wait-timeout", "90", timeout=300)
    address = published_address(compose)
    base = "http://" + address
    wait_for("YaCy status", lambda: fetch(base, "/Status.html"))
    settings = assert_private(compose)
    before = inspect_container(compose)
    require(not expected_platform or before["platform"] == expected_platform,
            f"Expected {expected_platform}, observed {before['platform']}")
    require(inspect_index(base) == (0, []), "The demo must start with an empty index")

    fetch(base, "/Crawler_p.html", {
        "crawlingstart": "Start New Crawl",
        "crawlingMode": "url",
        "crawlingURL": SITE,
        "crawlingDepth": 1,
        "mustmatch": r"^http://sample-site/.*$",
        "crawlingDomMaxCheck": "on",
        "crawlingDomMaxPages": 3,
        "indexText": "on",
        "storeHTCache": "on",
    }, post=True)
    print("Started one crawl of the fixture host at depth 1.", flush=True)

    def all_urls():
        count, urls = inspect_index(base)
        require(count <= len(EXPECTED_URLS) and set(urls) <= set(EXPECTED_URLS),
                f"Index contains unexpected URLs or duplicate documents: {urls}")
        return urls if count == len(EXPECTED_URLS) and urls == EXPECTED_URLS else None

    indexed = wait_for("three indexed fixture URLs", all_urls, seconds=150)
    expected_hit = {"query": HIT_TERM, "total_results": 1, "urls": [HIT_URL]}

    def exact_hit():
        found = search(base, HIT_TERM)
        require(found["total_results"] <= 1 and set(found["urls"]) <= {HIT_URL},
                f"Unexpected search hit: {found}")
        return found if found == expected_hit else None

    hit = wait_for("one local hit", exact_hit)
    miss = search(base, MISS_TERM)
    require(miss == {"query": MISS_TERM, "total_results": 0, "urls": []},
            f"Miss query returned results: {miss}")

    # Keep the source offline during the persistence test.
    compose("stop", "sample-site")
    compose("restart", "yacy")
    def restarted_status():
        restarted_base = "http://" + published_address(compose)
        fetch(restarted_base, "/Status.html")
        return restarted_base

    base = wait_for("YaCy after restart", restarted_status, seconds=300)
    print(f"YaCy host binding before restart: {address}; after: {base[7:]}", flush=True)
    after = inspect_container(compose)
    require(after["started_at"] != before["started_at"], "No YaCy restart was observed")
    require(after["volume"] == before["volume"], "YaCy changed DATA volumes")
    require(after["image_id"] == before["image_id"], "YaCy changed images across the restart")
    require(assert_private(compose) == settings, "Private settings changed across the restart")
    persisted = wait_for("local hit after restart", exact_hit)
    require(inspect_index(base) == (len(indexed), indexed), "Indexed URLs changed across the restart")

    if chrome:
        capture_search(base, chrome, directory)

    result = {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "platform": before["platform"],
        "image": before["image"],
        "image_id": before["image_id"],
        "network": settings,
        "crawl": {"start_url": SITE, "depth": 1, "max_pages": 3},
        "expected_indexed_urls": EXPECTED_URLS,
        "observed_indexed_urls": indexed,
        "hit": hit,
        "miss": miss,
        "restart": {
            "same_data_volume": True,
            "fixture_stopped": True,
            "recrawled": False,
            "hit": persisted,
        },
    }
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    if os.environ.get("GITHUB_ACTIONS") == "true" and run_id.isdecimal():
        result["ci"] = {
            "url": f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run_id}",
            "commit": os.environ["GITHUB_SHA"],
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "proof" / "observed")
    parser.add_argument("--chrome", help="Chrome or Chromium executable for the screenshot check")
    parser.add_argument("--expected-platform", choices=["linux/amd64", "linux/arm64"])
    args = parser.parse_args()

    chrome = shutil.which(args.chrome) if args.chrome else None
    require(not args.chrome or chrome, f"Browser executable not found: {args.chrome}")
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    require(not any((directory / filename).exists() for filename in ("verification.json", "search.png")),
            "Use a fresh output directory so prior evidence cannot be confused with this run.")
    project = "yacy-smoke-" + uuid4().hex[:12]

    def compose(*command, **kwargs):
        return run(
            ["docker", "compose", "--project-name", project, *command],
            env={**os.environ, "YACY_HOST_PORT": ""},
            **kwargs,
        )

    compose("config", "--quiet")
    run(["docker", "info", "--format", "{{.ServerVersion}}"])
    try:
        result = verify(compose, directory, chrome, args.expected_platform)
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr, file=sys.stderr)
        compose("logs", "--no-color", "--tail", "60")
        raise
    finally:
        compose("down", "--volumes", "--timeout", "60", timeout=150)

    receipt = json.dumps(result, indent=2) + "\n"
    (directory / "verification.json").write_text(receipt, encoding="utf-8")
    print(receipt, end="")


if __name__ == "__main__":
    main()
