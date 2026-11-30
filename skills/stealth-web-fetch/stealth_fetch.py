#!/usr/bin/env python3
"""Unified stealth fetcher for shielded sites (Cloudflare etc.).

Ladder levels 4 and 5 of the stealth-web-fetch skill:
  - scrapling: Scrapling StealthyFetcher + solve_cloudflare (production route)
  - cloak:     CloakBrowser (fast fallback, free license, 1 session)

Usage:
  python3 stealth_fetch.py <url> [--engine auto|scrapling|cloak]
                                 [--proxy ur|none] [--out file]
                                 [--timeout 240]

auto tries scrapling first, then cloak. With --proxy ur the fetch rides
the local UR residential relay at http://127.0.0.1:18081 and the exit
IP/ASN is read back and printed before fetching. Only the local,
unauthenticated relay address is used here. No UR upstream credential
and no CloakBrowser license key value ever appears in this file or its
output: the cloak child receives the key through its environment, read
from ~/workspace/cloakbrowser-test/license.local.txt (fallback
~/.cloakbrowser/license.key).

Stdout carries one JSON summary. Progress notes go to stderr.
The fetched body is saved to --out, or to ./fetch-<timestamp>.html.
Exit code is 0 when a real page was fetched, 1 otherwise.
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse

HOME = os.path.expanduser("~")
UR_PROXY = "http://127.0.0.1:18081"
RELAY_HOST, RELAY_PORT = "127.0.0.1", 18081
RELAY_START = os.path.join(HOME, "workspace", "urnetwork", "start-relay.sh")
SCRAPLING_PY = os.path.join(HOME, "workspace", "scrapling-test", "venv", "bin", "python")
CLOAK_PY = os.path.join(HOME, "workspace", "cloakbrowser-test", "venv", "bin", "python")
CLOAK_KEY_FILES = [
    os.path.join(HOME, "workspace", "cloakbrowser-test", "license.local.txt"),
    os.path.join(HOME, ".cloakbrowser", "license.key"),
]

SCRAPLING_CHILD = r"""
import json, sys, time
url, proxy, body_path, timeout_ms = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
t0 = time.time()
out = {"engine": "scrapling", "url": url}
try:
    from scrapling.fetchers import StealthyFetcher
    kw = {"headless": True, "solve_cloudflare": True, "network_idle": True,
          "timeout": timeout_ms}
    if proxy:
        kw["proxy"] = proxy
    page = StealthyFetcher.fetch(url, **kw)
    html = ""
    try:
        html = str(page.html_content or "")
    except Exception:
        pass
    if not html:
        try:
            b = getattr(page, "body", b"")
            html = b.decode("utf-8", "replace") if isinstance(b, (bytes, bytearray)) else str(b or "")
        except Exception:
            pass
    with open(body_path, "w", encoding="utf-8") as f:
        f.write(html)
    title = ""
    try:
        title = (page.css("title::text").get() or "").strip()
    except Exception:
        pass
    out.update({"status": getattr(page, "status", None), "title": title[:200],
                "bytes": len(html.encode("utf-8", "replace"))})
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:600]
out["elapsed_s"] = round(time.time() - t0, 2)
print("RESULT_JSON:" + json.dumps(out, ensure_ascii=False))
"""

CLOAK_CHILD = r"""
import json, re, sys, time
url, proxy, body_path, timeout_ms = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
t0 = time.time()
out = {"engine": "cloak", "url": url}
try:
    from cloakbrowser import launch
    kw = {"headless": True}
    if proxy:
        kw["proxy"] = proxy
    browser = launch(**kw)
    try:
        page = browser.new_page()
        resp = page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
        for _ in range(6):
            t = (page.title() or "").lower()
            if "just a moment" not in t:
                break
            page.wait_for_timeout(5000)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        html = page.content()
        raw = ""
        if resp is not None:
            try:
                raw = resp.text()
            except Exception:
                pass
        # RSS/XML keeps the raw body (rendered DOM would mangle it).
        # HTML pages keep the rendered DOM, whose links match the markers.
        if raw and (raw.lstrip().startswith("<?xml") or "<item>" in raw):
            body = raw
        else:
            body = html if html else raw
        with open(body_path, "w", encoding="utf-8") as f:
            f.write(body)
        out.update({"status": resp.status if resp is not None else None,
                    "title": (page.title() or "")[:200],
                    "bytes": len(body.encode("utf-8", "replace"))})
    finally:
        browser.close()
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:600]
out["elapsed_s"] = round(time.time() - t0, 2)
print("RESULT_JSON:" + json.dumps(out, ensure_ascii=False))
"""


def note(msg):
    print(f"[stealth_fetch] {msg}", file=sys.stderr, flush=True)


def relay_up():
    try:
        with socket.create_connection((RELAY_HOST, RELAY_PORT), timeout=2):
            return True
    except OSError:
        return False


def ensure_relay():
    if relay_up():
        return True
    note("UR relay not listening, starting it via start-relay.sh")
    try:
        subprocess.run(["bash", RELAY_START], capture_output=True, text=True, timeout=90)
    except Exception as e:
        note(f"start-relay.sh failed: {e}")
    for _ in range(15):
        if relay_up():
            return True
        time.sleep(2)
    return relay_up()


def verify_exit():
    """Read the UR exit back through the relay. Returns a dict or None.

    Only the exit IP and ASN facts are returned. Nothing about the
    upstream route or its credentials is touched or printed.
    """
    try:
        ip = ""
        for echo in ("https://api.ipify.org", "https://icanhazip.com", "https://ifconfig.me/ip"):
            p = subprocess.run(
                ["curl", "-s", "--max-time", "25", "-x", UR_PROXY, echo],
                capture_output=True, text=True, timeout=35)
            cand = p.stdout.strip()
            if re.fullmatch(r"[0-9a-fA-F.:]+", cand or ""):
                ip = cand
                break
            note(f"exit echo {echo} unusable: {cand[:80]}")
        if not ip:
            note("exit readback failed on all echo services")
            return None
        q = urllib.parse.quote(ip, safe="")
        p2 = subprocess.run(
            ["curl", "-s", "--max-time", "25", "-x", UR_PROXY,
             f"http://ip-api.com/json/{q}?fields=status,country,city,isp,as,proxy,hosting"],
            capture_output=True, text=True, timeout=35)
        info = json.loads(p2.stdout)
        exit_info = {
            "ip": ip,
            "asn": info.get("as"),
            "org": info.get("isp"),
            "country": info.get("country"),
            "city": info.get("city"),
            "proxy_flag": info.get("proxy"),
            "hosting_flag": info.get("hosting"),
        }
        note(f"UR exit verified: ip={ip} asn={exit_info['asn']} org={exit_info['org']} "
             f"proxy={exit_info['proxy_flag']} hosting={exit_info['hosting_flag']}")
        return exit_info
    except Exception as e:
        note(f"exit readback error: {e}")
        return None


def markers(body):
    return {
        "rss_items": body.count("<item>"),
        "topic_links": len(set(re.findall(r'href="(?:https?://[^"/]+)?(/t/[^"]+)"', body))),
        "topic_rows": len(re.findall(r'class="[^"]*topic-list-item', body)),
    }


def is_challenge(body, title, m):
    if "just a moment" in (title or "").lower():
        return True
    head = body[:2000].lower()
    return "just a moment" in head and m["rss_items"] == 0 and m["topic_links"] == 0


def scrapling_env():
    env = dict(os.environ)
    for k in list(env):
        if k.lower() in ("http_proxy", "https_proxy", "all_proxy"):
            env.pop(k, None)
    return env


def cloak_env():
    env = dict(os.environ)
    env["NO_PROXY"] = "localhost,127.0.0.1"
    env["no_proxy"] = "localhost,127.0.0.1"
    for path in CLOAK_KEY_FILES:
        try:
            with open(path) as f:
                key = f.read().strip()
            if key:
                env["CLOAKBROWSER_LICENSE_KEY"] = key
                return env
        except OSError:
            continue
    return None


def run_attempt(engine, url, proxy_url, timeout_s):
    """Run one engine in its own venv subprocess. Returns (attempt, body)."""
    if engine == "scrapling":
        py, code, env = SCRAPLING_PY, SCRAPLING_CHILD, scrapling_env()
    else:
        py, code = CLOAK_PY, CLOAK_CHILD
        env = cloak_env()
        if env is None:
            return {"engine": engine, "ok": False,
                    "error": "cloak license key file not found"}, ""
    if not os.path.exists(py):
        return {"engine": engine, "ok": False, "error": f"venv python missing: {py}"}, ""
    page_ms = max(30000, int((timeout_s - 10) * 1000))
    if engine == "cloak":
        page_ms = min(page_ms, 180000)
    fd, body_path = tempfile.mkstemp(prefix="stealth-body-", suffix=".html")
    os.close(fd)
    t0 = time.time()
    attempt = {"engine": engine}
    body = ""
    try:
        p = subprocess.run(
            [py, "-c", code, url, proxy_url or "", body_path, str(page_ms)],
            capture_output=True, text=True, timeout=timeout_s,
            stdin=subprocess.DEVNULL, env=env)
        lines = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT_JSON:")]
        if lines:
            attempt.update(json.loads(lines[-1][len("RESULT_JSON:"):]))
        else:
            attempt["error"] = "no result json from child"
            tail = (p.stderr or "").strip().splitlines()[-3:]
            if tail:
                attempt["stderr_tail"] = tail
        try:
            with open(body_path, encoding="utf-8", errors="replace") as f:
                body = f.read()
        except OSError:
            body = ""
    except subprocess.TimeoutExpired:
        attempt["error"] = f"attempt timeout {timeout_s}s"
    finally:
        try:
            os.unlink(body_path)
        except OSError:
            pass
    attempt["elapsed_s"] = round(time.time() - t0, 2)
    m = markers(body)
    attempt["markers"] = m
    attempt["bytes"] = len(body.encode("utf-8", "replace"))
    attempt["challenge"] = is_challenge(body, attempt.get("title", ""), m)
    attempt["ok"] = bool(attempt.get("status") == 200 and not attempt["challenge"] and body)
    return attempt, body


def main():
    ap = argparse.ArgumentParser(description="Stealth fetch for shielded sites (levels 4 and 5).")
    ap.add_argument("url")
    ap.add_argument("--engine", choices=["auto", "scrapling", "cloak"], default="auto")
    ap.add_argument("--proxy", choices=["ur", "none"], default="ur")
    ap.add_argument("--out", default=None, help="where to save the fetched body")
    ap.add_argument("--timeout", type=int, default=240, help="per-attempt timeout in seconds")
    args = ap.parse_args()

    t_start = time.time()
    proxy_url = UR_PROXY if args.proxy == "ur" else None
    exit_info = None
    if args.proxy == "ur":
        if not ensure_relay():
            summary = {"ok": False, "url": args.url, "proxy": args.proxy,
                       "error": "UR relay unavailable on 127.0.0.1:18081"}
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 1
        exit_info = verify_exit()

    engines = ["scrapling", "cloak"] if args.engine == "auto" else [args.engine]
    attempts = []
    win_attempt, win_body = None, ""
    for engine in engines:
        note(f"trying engine={engine} proxy={args.proxy} url={args.url}")
        attempt, body = run_attempt(engine, args.url, proxy_url, args.timeout)
        attempts.append({k: v for k, v in attempt.items() if k != "title" or True})
        note(f"engine={engine} ok={attempt['ok']} status={attempt.get('status')} "
             f"elapsed={attempt['elapsed_s']}s err={str(attempt.get('error'))[:160]}")
        if attempt["ok"]:
            win_attempt, win_body = attempt, body
            break
        if body and not win_body:
            win_body = body

    out_path = args.out
    if out_path is None:
        out_path = os.path.join(os.getcwd(), f"fetch-{time.strftime('%Y%m%d-%H%M%S')}.html")
    saved = None
    if win_body:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(win_body)
        saved = out_path

    win = win_attempt or attempts[-1]
    summary = {
        "ok": win_attempt is not None,
        "engine": win.get("engine"),
        "url": args.url,
        "proxy": args.proxy,
        "status": win.get("status"),
        "bytes": len(win_body.encode("utf-8", "replace")),
        "elapsed_s": round(time.time() - t_start, 2),
        "markers": win.get("markers"),
        "challenge": win.get("challenge"),
        "out": saved,
        "exit": exit_info,
        "attempts": [
            {"engine": a.get("engine"), "ok": a.get("ok"), "status": a.get("status"),
             "elapsed_s": a.get("elapsed_s"), "error": a.get("error")}
            for a in attempts
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
