#!/usr/bin/env python3
import argparse
import json
import random
import re
import sqlite3
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import primp


DEFAULT_PROMPT = (
    "Write a coherent neutral excerpt of about 100 words on any general topic. "
    "Use natural language only, with no title, bullets, numbering, or markdown."
)


def ollama_request(host, path, payload=None, timeout=120):
    url = urllib.parse.urljoin(host.rstrip("/") + "/", path.lstrip("/"))
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {} if payload is None else {"Content-Type": "application/json"}
    request = urllib.request.Request(url, data=data, headers=headers)

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        message = body
        try:
            message = json.loads(body).get("error", body)
        except json.JSONDecodeError:
            pass
        raise RuntimeError(f"Ollama HTTP {exc.code} at {url}: {message}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach Ollama at {host}: {exc}") from exc


def resolve_ollama_model(model, host):
    if ":" in model:
        return model

    try:
        tags = ollama_request(host, "api/tags", timeout=10).get("models", [])
    except RuntimeError:
        return model

    names = [item.get("name", "") for item in tags]
    if model in names:
        return model

    matches = [name for name in names if name.startswith(f"{model}:")]
    return matches[0] if len(matches) == 1 else model


def get_ollama_excerpt(model, prompt, host, word_count):
    model = resolve_ollama_model(model, host)
    url = urllib.parse.urljoin(host.rstrip("/") + "/", "api/generate")
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.9,
            "num_predict": max(140, word_count * 2),
        },
    }

    try:
        data = ollama_request(host, "api/generate", payload=payload)
    except RuntimeError as exc:
        message = str(exc)
        hint = ""
        if "http 404" in message.lower() and "model" in message.lower():
            hint = f" Try `ollama pull {model}` or pass an installed model with `--model`."
        raise RuntimeError(f"{message}.{hint}") from exc

    text = data.get("response", "").strip()
    if not text:
        raise RuntimeError("Ollama returned an empty response.")

    words = re.findall(r"[A-Za-z][A-Za-z'-]*", text)
    return " ".join(words[:word_count])


def random_three_word_query(text):
    stopwords = {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "has", "in", "is", "it", "its", "of", "on", "or", "that", "the",
        "their", "this", "to", "was", "were", "with",
    }
    words = [
        word.lower().strip("'")
        for word in re.findall(r"[A-Za-z][A-Za-z'-]*", text)
        if len(word.strip("'")) > 2 and word.lower().strip("'") not in stopwords
    ]
    unique_words = list(dict.fromkeys(words))

    if len(unique_words) < 3:
        raise RuntimeError("Not enough usable words in the excerpt to build a 3-word query.")

    return " ".join(random.sample(unique_words, 3))


def clean_website_url(raw_url):
    parsed = urllib.parse.urlparse(raw_url)
    if not parsed.netloc:
        return None

    scheme = parsed.scheme if parsed.scheme in {"http", "https"} else "https"
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]

    return f"{scheme}://{host}/"


BLOCKED_INDICATORS = (
    "captcha", "cloudflare", "access denied", "bot detected",
    "rate limit", "please verify", "human verification",
    "enable javascript", "checking your browser",
)


def init_db(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS urls (
            url         TEXT PRIMARY KEY,
            first_seen  TEXT NOT NULL,
            last_seen   TEXT NOT NULL,
            hit_count   INTEGER NOT NULL DEFAULT 1,
            robots_txt  TEXT,
            blocked     INTEGER NOT NULL DEFAULT 0,
            status_code INTEGER,
            content_md  TEXT
        )
    """)
    conn.commit()
    return conn


def record_url(conn, url, scrape_data=None):
    now = datetime.now(timezone.utc).isoformat()
    existing = conn.execute("SELECT 1 FROM urls WHERE url = ?", (url,)).fetchone()
    if existing:
        conn.execute(
            "UPDATE urls SET last_seen = ?, hit_count = hit_count + 1 WHERE url = ?",
            (now, url),
        )
    else:
        conn.execute(
            """INSERT INTO urls (url, first_seen, last_seen, robots_txt, blocked, status_code, content_md)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                url,
                now,
                now,
                scrape_data.get("robots_txt") if scrape_data else None,
                scrape_data.get("blocked", 0) if scrape_data else 0,
                scrape_data.get("status_code") if scrape_data else None,
                scrape_data.get("content_md") if scrape_data else None,
            ),
        )
    conn.commit()


def scrape_url(client, url):
    result = {"robots_txt": None, "blocked": 0, "status_code": None, "content_md": None}

    # Fetch robots.txt
    try:
        r = client.get(f"{url}robots.txt", timeout=15)
        if r.status_code == 200:
            ct = (r.headers.get("content-type") or "").lower()
            if "text" in ct or "plain" in ct or r.text.strip().startswith("User-agent") or r.text.strip().startswith("#"):
                result["robots_txt"] = r.text
    except Exception:
        pass

    # Fetch the page
    try:
        r = client.get(url, timeout=20)
        result["status_code"] = r.status_code

        if r.status_code in (403, 429, 503):
            result["blocked"] = 1
        elif r.status_code == 200:
            body_lower = r.text[:10000].lower()
            if any(ind in body_lower for ind in BLOCKED_INDICATORS):
                result["blocked"] = 1
            else:
                result["content_md"] = r.text_markdown
    except Exception:
        result["blocked"] = 1

    return result


def ddgs_urls(query, max_results):
    try:
        from ddgs import DDGS
    except ImportError as exc:
        raise RuntimeError("Missing dependency: install it with `pip install ddgs`.") from exc

    urls = []
    seen = set()
    with DDGS() as ddgs:
        for result in ddgs.text(query, max_results=max_results):
            url = clean_website_url(result.get("href") or result.get("url") or "")
            if url and url not in seen:
                seen.add(url)
                urls.append(url)

    return urls


def parse_args():
    parser = argparse.ArgumentParser(
        description="Generate ~100 words with local Ollama, search DDGS with 3 random words, and print clean website URLs."
    )
    parser.add_argument("--model", default="llama3.2", help="Local Ollama model name.")
    parser.add_argument("--host", default="http://localhost:11434", help="Ollama host URL.")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="Prompt sent to Ollama.")
    parser.add_argument("--words", type=int, default=100, help="Number of excerpt words to keep.")
    parser.add_argument("--max-results", type=int, default=10, help="DDGS first-page result count.")
    parser.add_argument("--show-query", action="store_true", help="Print the random 3-word query on stdout before URLs.")
    parser.add_argument("--quiet-query", action="store_true", help="Do not display the random DDGS search words on stderr.")
    parser.add_argument("--show-excerpt", action="store_true", help="Print the generated excerpt before URLs.")
    parser.add_argument("--db", default="urls.db", help="SQLite database path (default: urls.db).")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        excerpt = get_ollama_excerpt(args.model, args.prompt, args.host, args.words)
        query = random_three_word_query(excerpt)
        urls = ddgs_urls(query, args.max_results)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.show_excerpt:
        print(excerpt)
        print()
    if not args.quiet_query:
        print(f"DDGS search words: {query}", file=sys.stderr)

    if args.show_query:
        print(query)
        print()

    conn = init_db(args.db)
    client = primp.Client(impersonate="firefox")

    for url in urls:
        existing = conn.execute("SELECT 1 FROM urls WHERE url = ?", (url,)).fetchone()
        if existing:
            record_url(conn, url)
        else:
            scrape_data = scrape_url(client, url)
            record_url(conn, url, scrape_data)
            blocked_tag = " [BLOCKED]" if scrape_data["blocked"] else ""
            status = scrape_data.get("status_code") or "?"
            print(f"  scraped {status}{blocked_tag}", file=sys.stderr)
        print(url)

    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
