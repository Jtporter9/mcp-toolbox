# mcp-toolbox

A small self-hosted MCP server that gives Claude research tools: YouTube transcripts, Hacker News and Reddit. It runs in Docker. Use it from Claude Code, or from claude.ai on the web and your phone once it's behind an HTTPS address with a login in front.

![The six built-in tools, as listed by a running server](docs/screenshots/tools.png)

*The built-in tools with their parameters, as returned by a running server.*

## Tools

| Tools | Source | Needs |
|---|---|---|
| `youtube_transcript`, `youtube_search` | yt-dlp (updated on every container start) | nothing |
| `hackernews_search`, `hackernews_thread` | HN Algolia API | nothing |
| `reddit_search`, `reddit_thread` | [ScrapeCreators](https://scrapecreators.com) (Reddit's own API now needs approval) | `SCRAPECREATORS_API_KEY` |
| any private backend MCP | proxied through the gateway; list it in `backends.json` | its own secret |

Long transcripts come back in pages, and `timestamps=true` adds `[m:ss]` to each line. Without a ScrapeCreators key, the Reddit tools return a message saying they aren't set up; the rest still work.

`backends.json` ships with an example Zepp backend (see `deploy/zepp/`). A backend whose secret isn't set is skipped at startup, so you can leave it there or empty the file to `{}`.

## Run it

Needs Docker with Compose. Run it on a home server if you can. YouTube blocks most datacenter IPs, and a home connection isn't one of them.

```bash
git clone https://github.com/Jtporter9/mcp-toolbox.git /opt/mcp-toolbox
```
```bash
cd /opt/mcp-toolbox && cp .env.example .env && chmod 600 .env
```

Edit `.env`: set `ALLOWED_HOSTS` to the hostname(s) clients will use, and add any keys you have. Then:

```bash
docker compose up -d --build
```

### Settings

| Variable | Needed? | What it does |
|---|---|---|
| `ALLOWED_HOSTS` | for any remote client | Comma-separated hostnames clients use, with the port if it isn't 443 |
| `SCRAPECREATORS_API_KEY` | for Reddit | Turns on `reddit_search` and `reddit_thread` |
| `ZEPP_MCP_SECRET` | for the Zepp backend | Key the gateway sends to that backend |
| `YOUTUBE_PROXY` | no | Proxy URL for YouTube requests, if your IP is blocked |

### Connect a client

The server listens on `127.0.0.1:8010/mcp` and is never published beyond loopback. Reach it in one of two ways:

- **Claude Code only:** put it on your tailnet with `tailscale serve --bg --https=8443 http://127.0.0.1:8010`, then run `claude mcp add -s user --transport http toolbox https://<host>.<tailnet>.ts.net:8443/mcp`.
- **claude.ai (web and phone):** add a Cloudflare Tunnel route to `http://localhost:8010` and protect it with a Cloudflare Access app that has Managed OAuth turned on. Add `https://claude.ai/api/mcp/auth_callback` and `https://claude.com/api/mcp/auth_callback` to its allowed redirect URIs. Then add `https://<your-host>/mcp` as a custom connector in claude.ai.

The server has no login of its own. **Never expose port 8010 without Access or Tailscale in front.**

### Run it without Docker

For Claude Code on the same machine, with [uv](https://docs.astral.sh/uv/) installed, run this in the checkout:

```bash
claude mcp add -s user toolbox -- uv run --script "$PWD/server.py"
```

## Add a tool

Add an `@mcp.tool()` function to `server.py`, then run `./deploy.sh` on the server. The tool shows up in every connected client without changing anything there.

## Secrets

Keys go only in `.env` on the server, and `.env` is gitignored. `homelab/set-env-key` sets one without it ever appearing on screen:

```bash
printf '%s\n' "$VALUE" | ssh <server> /usr/local/sbin/set-env-key NAME
```

## Gotchas

- **421 errors:** the DNS-rebinding guard rejects Host headers that aren't listed in `ALLOWED_HOSTS`.
- **Zepp:** it shares the toolbox's network namespace, so recreate it after every toolbox recreate. `deploy.sh` and `set-env-key` both do this.

## Files

| Path | What it is |
|---|---|
| `server.py` | The tools and the gateway |
| `backends.json` | Private MCP servers to proxy |
| `compose.yaml`, `Dockerfile`, `entrypoint.sh` | The container; updates yt-dlp on each start |
| `deploy.sh` | Pulls `main` and rebuilds on the server |
| `homelab/set-env-key` | Sets a key in `.env` without showing it |
| `deploy/zepp/` | Files for the optional Zepp backend |

## License

MIT. See [LICENSE](LICENSE). The optional Zepp backend is a separate project ([aryarfani/zepp-cloud-mcp](https://github.com/aryarfani/zepp-cloud-mcp)) under its own AGPL-3.0 license and isn't included here.
