# /// script
# requires-python = ">=3.11"
# dependencies = ["fastmcp==4.2.5", "yt-dlp", "httpx"]
# ///
"""Toolbox MCP server: YouTube transcripts/search, Hacker News, Reddit. Add new tools here.

Run locally (stdio, for Claude Code):   uv run --script server.py
Run as a remote server (for claude.ai): uv run --script server.py --http --port 8010

Reddit tools need SCRAPECREATORS_API_KEY (Reddit's own API requires approval).

Gateway: every private backend MCP listed in backends.json is mounted here with its name as the
tool prefix (zepp -> zepp_get_sleep ...). Each backend gets its own static key from the env var
named in "secret_env"; the caller's headers are never forwarded to backends.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone

import httpx
import yt_dlp
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.client.transports.base import TransportOptions
from fastmcp.server import create_proxy

mcp = FastMCP("toolbox")
HTTP = httpx.Client(timeout=30, headers={"User-Agent": "mcp-toolbox/0.1"})
SC_BASE = "https://api.scrapecreators.com/v1/reddit"


# ---------------- YouTube ----------------

def _ydl(**extra) -> yt_dlp.YoutubeDL:
    opts = {"skip_download": True, "quiet": True, "no_warnings": True, **extra}
    if os.getenv("YOUTUBE_PROXY"):
        opts["proxy"] = os.environ["YOUTUBE_PROXY"]
    return yt_dlp.YoutubeDL(opts)


def _pick_track(info: dict, language: str) -> tuple[str, str, list] | None:
    """Return (kind, lang, formats). Prefers manual subs, then original-language auto captions."""
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    orig = (info.get("language") or "").split("-")[0]
    wanted = [language, f"{language}-orig"]
    for lang in wanted:
        for k in manual:
            if k == lang or k.startswith(lang + "-"):
                return "manual", k, manual[k]
    for lang in [f"{language}-orig", language]:
        if lang in auto:
            return "auto", lang, auto[lang]
    # Fall back to the video's own language.
    for k in list(manual) + [f"{orig}-orig", orig]:
        if k in manual:
            return "manual", k, manual[k]
        if k in auto:
            return "auto", k, auto[k]
    return None


def _ts(ms: int) -> str:
    s = ms // 1000
    h, m, s = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@mcp.tool()
def youtube_transcript(
    video: str,
    language: str = "en",
    timestamps: bool = False,
    offset: int = 0,
    max_chars: int = 80000,
) -> str:
    """Get the transcript of a YouTube video (URL or 11-char video ID), plus title and channel.

    Uses uploaded captions when available, otherwise YouTube's auto-generated ones.
    Long transcripts are paged: if the result says more text remains, call again with the
    given offset. Set timestamps=true to prefix lines with [m:ss].
    """
    url = video if video.startswith("http") else f"https://www.youtube.com/watch?v={video}"
    with _ydl() as ydl:
        info = ydl.extract_info(url, download=False)
        track = _pick_track(info, language)
        if not track:
            return f"No captions are available for '{info.get('title')}' ({url})."
        kind, lang, formats = track
        fmt = next((f for f in formats if f.get("ext") == "json3"), None)
        if not fmt:
            return f"Captions exist ({lang}) but not in a readable format."
        data = json.loads(ydl.urlopen(fmt["url"]).read().decode())

    lines, last = [], ""
    for ev in data.get("events", []):
        text = "".join(s.get("utf8", "") for s in ev.get("segs") or []).replace("\n", " ").strip()
        if not text or text == last:
            continue
        last = text
        lines.append(f"[{_ts(ev.get('tStartMs', 0))}] {text}" if timestamps else text)
    body = "\n".join(lines) if timestamps else re.sub(r"\s+", " ", " ".join(lines))

    header = (
        f"Title: {info.get('title')}\nChannel: {info.get('channel') or info.get('uploader')}\n"
        f"Published: {info.get('upload_date')}  Duration: {_ts((info.get('duration') or 0) * 1000)}  "
        f"Views: {info.get('view_count')}\nURL: {info.get('webpage_url', url)}\n"
        f"Captions: {kind} ({lang})  Total length: {len(body)} chars\n\n"
    )
    chunk = body[offset : offset + max_chars]
    tail = ""
    if offset + max_chars < len(body):
        tail = f"\n\n[More text remains. Call again with offset={offset + max_chars}.]"
    return header + chunk + tail


@mcp.tool()
def youtube_search(query: str, limit: int = 10) -> str:
    """Search YouTube and return videos with title, channel, views, duration and URL."""
    limit = max(1, min(limit, 30))
    with _ydl(extract_flat=True) as ydl:
        res = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    out = []
    for e in res.get("entries") or []:
        out.append({
            "title": e.get("title"),
            "channel": e.get("channel") or e.get("uploader"),
            "views": e.get("view_count"),
            "duration": _ts(int((e.get("duration") or 0) * 1000)),
            "url": e.get("url") or f"https://www.youtube.com/watch?v={e.get('id')}",
        })
    return json.dumps(out, indent=1)


# ---------------- Hacker News ----------------

@mcp.tool()
def hackernews_search(query: str, limit: int = 15, recent: bool = False, include_comments: bool = False) -> str:
    """Search Hacker News stories (or comments too). recent=true sorts by date instead of relevance."""
    endpoint = "search_by_date" if recent else "search"
    tags = "(story,comment)" if include_comments else "story"
    r = HTTP.get(f"https://hn.algolia.com/api/v1/{endpoint}",
                 params={"query": query, "tags": tags, "hitsPerPage": max(1, min(limit, 50))})
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        out.append({
            "title": h.get("title") or h.get("story_title"),
            "points": h.get("points"),
            "comments": h.get("num_comments"),
            "date": h.get("created_at", "")[:10],
            "text": (h.get("comment_text") or h.get("story_text") or "")[:500] or None,
            "link": h.get("url"),
            "discussion": f"https://news.ycombinator.com/item?id={h.get('objectID')}",
        })
    return json.dumps(out, indent=1)


@mcp.tool()
def hackernews_thread(item_id: str, max_comments: int = 60) -> str:
    """Read a Hacker News story and its comment tree (item ID or news.ycombinator.com URL)."""
    m = re.search(r"(\d+)$", item_id.strip())
    r = HTTP.get(f"https://hn.algolia.com/api/v1/items/{m.group(1) if m else item_id}")
    r.raise_for_status()
    item, lines = r.json(), []

    def walk(node, depth):
        if len(lines) >= max_comments:
            return
        for c in node.get("children") or []:
            if c.get("text"):
                text = re.sub(r"<[^>]+>", " ", c["text"])
                lines.append(f"{'  ' * depth}- {c.get('author')}: {re.sub(r'\s+', ' ', text).strip()}")
            walk(c, depth + 1)

    walk(item, 0)
    return f"{item.get('title')} ({item.get('points')} points)\n{item.get('url') or ''}\n\n" + "\n".join(lines)


# ---------------- Reddit (ScrapeCreators) ----------------

def _sc(path: str, **params) -> dict:
    key = os.getenv("SCRAPECREATORS_API_KEY")
    if not key:
        raise RuntimeError(
            "Reddit isn't set up: set SCRAPECREATORS_API_KEY for this server. "
            "Meanwhile, use web search with site:reddit.com."
        )
    r = HTTP.get(f"{SC_BASE}{path}", params={k: v for k, v in params.items() if v}, headers={"x-api-key": key})
    r.raise_for_status()
    return r.json()


def _post(p: dict) -> dict:
    created = p.get("created_utc")
    return {
        "title": p.get("title"),
        "subreddit": p.get("subreddit"),
        "score": p.get("score") or p.get("ups"),
        "comments": p.get("num_comments"),
        "date": datetime.fromtimestamp(created, timezone.utc).strftime("%Y-%m-%d") if created else None,
        "text": (p.get("selftext") or "")[:600] or None,
        "url": "https://www.reddit.com" + p["permalink"] if p.get("permalink") else p.get("url"),
    }


@mcp.tool()
def reddit_search(query: str, subreddit: str = "", sort: str = "relevance", timeframe: str = "year", limit: int = 15) -> str:
    """Search Reddit posts, optionally within one subreddit.

    sort: relevance | top | new | hot | comments. timeframe: hour | day | week | month | year | all.
    """
    if subreddit:
        data = _sc("/subreddit/search", subreddit=subreddit.removeprefix("r/"), query=query, sort=sort, timeframe=timeframe)
    else:
        data = _sc("/search", query=query, sort=sort, timeframe=timeframe)
    posts = data.get("posts") or data.get("data") or []
    return json.dumps([_post(p) for p in posts[:limit]], indent=1)


@mcp.tool()
def reddit_thread(url: str, max_comments: int = 60) -> str:
    """Read a Reddit post and its top comments from the post URL."""
    data = _sc("/post/comments", url=url)
    post = data.get("post") or {}
    lines = []

    def walk(comments, depth):
        for c in comments or []:
            if len(lines) >= max_comments:
                return
            if c.get("body"):
                body = re.sub(r"\s+", " ", c["body"]).strip()
                lines.append(f"{'  ' * depth}- [{c.get('score') or c.get('ups')}] {c.get('author')}: {body}")
            replies = c.get("replies")
            walk(replies.get("items") if isinstance(replies, dict) else replies, depth + 1)

    walk(data.get("comments") or [], 0)
    head = json.dumps(_post(post), indent=1) if post else url
    return head + "\n\nComments:\n" + "\n".join(lines)


# ---------------- Gateway: private backend MCP servers ----------------

def _backend_client(url: str, secret: str) -> Client:
    transport = StreamableHttpTransport(url, headers={"Authorization": f"Bearer {secret}"})
    client = Client(transport, timeout=180)  # year-long Zepp ranges can take a while
    # Never pass the caller's headers (Access JWT, cf-* etc.) on to a backend.
    client._transport_options = TransportOptions(forward_incoming_headers=False)
    return client


def mount_backends(path: str = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backends.json")) -> list[str]:
    if not os.path.exists(path):
        return []
    with open(path) as f:
        backends = json.load(f)
    mounted = []
    for name, b in backends.items():
        secret = os.getenv(b["secret_env"], "")
        if not secret:
            print(f"[toolbox] backend '{name}' skipped: {b['secret_env']} is not set", flush=True)
            continue
        mcp.mount(create_proxy(_backend_client(b["url"], secret), name=name), namespace=name)
        mounted.append(name)
    print(f"[toolbox] backends mounted: {', '.join(mounted) or 'none'}", flush=True)
    return mounted


mount_backends()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP at /mcp instead of stdio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8010)
    a = ap.parse_args()
    if a.http:
        import uvicorn
        # Keep DNS-rebinding protection on, but accept the public/tailnet hostnames we serve under.
        hosts = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()]
        hosts += ["127.0.0.1:*", "localhost:*"]
        app = mcp.http_app(
            path="/mcp",
            stateless_http=True,  # no sticky sessions needed behind the tunnel
            host_origin_protection=True,  # off by default in fastmcp 4.x; reject unknown Host/Origin
            allowed_hosts=hosts,
            allowed_origins=["https://claude.ai", "https://claude.com"] + [f"https://{h}" for h in hosts],
        )
        uvicorn.run(app, host=a.host, port=a.port)
    else:
        mcp.run()
