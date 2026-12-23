# YaCy Index Demo

**Can a local search index still answer a query after a restart?**

Run YaCy against three sample pages, search for `orchidlamp`, and repeat the query after restarting. Docker Compose sets up the demo. No API key or external dataset is needed.

[Successful Linux amd64 + arm64 smoke run](https://github.com/j-zulick/yacy-index-demo/actions/runs/46740104305)

![Observed YaCy search result for orchidlamp](proof/search.png)

| Observed check | Result |
| --- | --- |
| Indexed fixture URLs | `http://sample-site/`, `http://sample-site/desk-lamp.html`, `http://sample-site/tool-tray.html` |
| `orchidlamp` | One result: `http://sample-site/desk-lamp.html` |
| `volcanocanoe` | Zero results |
| After restart | The same one `orchidlamp` result with `sample-site` stopped and the same named `yacy-data` volume |

Receipts: [Linux amd64 JSON](proof/verification-linux-amd64.json) · [Linux arm64 JSON](proof/verification-linux-arm64.json).

## Quickstart

With Docker and Docker Compose running, start from the repository checkout. The first run may take longer while Docker pulls the images.

```sh
docker compose up -d
```

The [Workshop Field Notes](sample-site/) fixture has three pages. When you start the crawl, YaCy stores its index in the named `yacy-data` volume at `/opt/yacy_search_server/DATA`.

### Crawl, search, and restart

1. Open [Basic Configuration](http://127.0.0.1:8090/ConfigBasic.html) and confirm **Intranet Indexing** is selected. In [Index Share](http://127.0.0.1:8090/IndexShare_p.html), confirm index distribution and receipt are off. If prompted, use the upstream image's demo login `admin` / `yacy`. The demo binds YaCy to loopback.
2. Open [Advanced Crawler](http://127.0.0.1:8090/CrawlStartExpert.html). Choose the start URL `http://sample-site/`, set **Crawling Depth** to **1**, and restrict the crawl to the start domain. Keep **Index Text** enabled and **Crawl Order** disabled. Start the crawl and wait for [Crawler Monitor](http://127.0.0.1:8090/Crawler_p.html) to finish. The Compose service name `sample-site` resolves inside the Docker network.
3. Open [the local search for orchidlamp](http://127.0.0.1:8090/yacysearch.html?query=orchidlamp&resource=local&verify=cacheonly). It should return **A Shade for the Drawing Lamp**. Search for `volcanocanoe` to check that the absent term returns zero results.
4. Run `docker compose stop sample-site`, then `docker compose restart yacy`. Once the [status page](http://127.0.0.1:8090/Status.html) opens, repeat the hit query while the fixture server is still stopped. Expect the same article from the saved index.

## Expected URLs and search results

| Check | Expected result |
| --- | --- |
| Indexed URLs | `http://sample-site/`, `http://sample-site/desk-lamp.html`, `http://sample-site/tool-tray.html` |
| `orchidlamp` | One result, `http://sample-site/desk-lamp.html` |
| `volcanocanoe` | Zero results |
| `orchidlamp` after restart | One result, `http://sample-site/desk-lamp.html` |

## Export the search results

```sh
curl --fail --silent --show-error --get \
  'http://127.0.0.1:8090/yacysearch.json' \
  --data-urlencode 'query=orchidlamp' \
  --data-urlencode 'resource=local' \
  --data-urlencode 'verify=cacheonly' \
  --output yacy-hit.json
```

For the miss, change the query to `volcanocanoe` and the output filename to `yacy-miss.json`. Read `channels[0].totalResults` for the count and `channels[0].items` for the returned links. The `sample-site` URLs identify the source pages inside Compose.

## Run the smoke check

```sh
python3 scripts/smoke.py
```

The smoke check starts its own Compose project and empty volume, checks Intranet settings, and starts one crawl at depth 1 limited to three fixture pages. It compares the indexed URL set from YaCy's Solr API with the fixture list and checks both local queries. It stops the fixture service before restarting YaCy and repeats the hit with the same volume. A successful run writes `proof/observed/verification.json` before exiting. If that path already contains evidence, use `--output` with a fresh directory. Add `--chrome google-chrome` to validate the result in Chrome and save a PNG. CI defines Docker smoke runs for Linux amd64 and arm64 and captures the screenshot on amd64.

If a page is missing, inspect [Crawler Monitor](http://127.0.0.1:8090/Crawler_p.html) for failed loads and run `docker compose ps` to confirm the fixture service is healthy. Keep the depth at 1 for this dataset. If the hit disappears after restart, use `docker compose config` to confirm the named volume is mounted at `/opt/yacy_search_server/DATA` and that you restarted from the same project directory. `docker compose down` stops and removes the demo containers while preserving the index.

## Use your own site

Replace the contents of the mounted `sample-site/` directory with a small static site you own or have permission to crawl. Keep its internal links relative. Use a separate Compose project and port to start with an empty index. For example, `YACY_HOST_PORT=8091 docker compose -p yacy-own-site up -d` keeps the custom index in a separate volume. Start with depth 1 and scope the crawl to the fixture host. Check for one known term and one absent term before testing restart persistence. Use the included three-page fixture for the repository's automated smoke check.

## References

[YaCy image and Docker setup](https://yacy.net/download_installation/) · [Pinned image manifest](https://hub.docker.com/layers/yacy/yacy_search_server/latest/images/sha256-00b3d9c11891f3b01361568a13da471466a855f97e837352f2f0fb1d88d642a9) · [Crawler API](https://yacy.net/api/crawler/) · [Solr index schema](https://yacy.net/dev/solr-schema/)

## License

The files in this repository are released under the [MIT License](LICENSE). The YaCy and nginx containers are upstream software and keep their own licenses (see [YaCy](https://github.com/yacy/yacy_search_server#license) and [nginx](https://github.com/nginx/nginx/blob/master/LICENSE)).
