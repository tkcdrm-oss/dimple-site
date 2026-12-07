"""Dimple塾サイトのビルド。

note の新着記事と YouTube の新着動画を取り込んで、site/ のひな形から dist/ を書き出す。
毎朝 GitHub Actions が動かす（.github/workflows/deploy.yml）。手元では:

    python3 build.py            # 取り込んで dist/ を作る
    python3 build.py --offline  # 取り込まず、前回の data/feeds.json で作る

config.json の "release" が false の間は「公開前の確認版」（検索に出さない・※要確認を表示）。
true にすると、※要確認が1つでも残っていればビルドを止める。
"""
import html
import json
import re
import shutil
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE, DIST, CACHE = ROOT / "site", ROOT / "dist", ROOT / "data" / "feeds.json"
cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
offline = "--offline" in sys.argv
release = cfg["release"]
esc = html.escape
UA = {"User-Agent": "Mozilla/5.0 (dimple-site build)"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def fetch_note():
    url = f"https://note.com/api/v2/creators/{cfg['note_user']}/contents?kind=note&page=1"
    items = json.loads(get(url))["data"]["contents"]
    out = []
    for c in items:
        if not c.get("eyecatch"):
            continue
        out.append({"title": c["name"], "date": c["publishAt"][:10], "url": c["noteUrl"], "img": c["eyecatch"]})
    return out


def fetch_youtube():
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    root = ET.fromstring(get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cfg['youtube_channel']}"))
    out = []
    for e in root.findall("a:entry", ns):
        link = e.find("a:link", ns).get("href")
        out.append({
            "id": e.find("yt:videoId", ns).text,
            "title": e.find("a:title", ns).text,
            "date": e.find("a:published", ns).text[:10],
            "short": "/shorts/" in link,
        })
    return out


def load_feeds():
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    if offline:
        return cache
    feeds = dict(cache)
    for key, fn in (("note", fetch_note), ("youtube", fetch_youtube)):
        try:
            got = fn()
            if got:
                feeds[key] = got
                print(f"{key}: {len(got)}件を取得")
        except Exception as ex:  # 取れなかった日は前回の分で作る
            print(f"{key}: 取得に失敗、前回の分を使う（{ex}）")
    if not feeds.get("note") or not feeds.get("youtube"):
        sys.exit("note か YouTube の中身がなく、前回の分もない")
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(feeds, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return feeds


def short_title(t, limit=40):
    t = re.sub(r"\*+", "", t).strip()
    if len(t) > limit:
        t = re.split(r"(?<=[！!♡])\s*|\s{2,}", t)[0]
    return t


def ymd(d):
    y, m, dd = d.split("-")
    return f"{y}.{int(m)}.{int(dd)}"


def note_cards(notes):
    cards = []
    for n in notes[: cfg["note_count"]]:
        img = n["img"].split("?")[0] + "?fit=bounds&quality=85&width=480"
        cards.append(
            f'<a class="card" href="{esc(n["url"])}" target="_blank" rel="noopener">'
            f'<img src="{esc(img)}" alt="" loading="lazy">'
            f'<div><time>{ymd(n["date"])}</time><h3>{esc(short_title(n["title"]))}</h3></div></a>'
        )
    return "\n    ".join(cards)


def yt_main(videos):
    v = videos[0]
    title = re.sub(r"\s*#\S+", "", v["title"]).strip()
    if v["short"]:
        url = f"https://www.youtube.com/shorts/{v['id']}"
        pic = (f'<span class="frame"><img src="https://i.ytimg.com/vi/{v["id"]}/oardefault.jpg" alt="" loading="lazy"></span>')
    else:
        url = f"https://www.youtube.com/watch?v={v['id']}"
        pic = (f'<img src="https://i.ytimg.com/vi/{v["id"]}/hq720.jpg" alt="" loading="lazy" '
               f'onerror="this.onerror=null;this.src=\'https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg\'">')
    return (f'<a class="yt-main{" short" if v["short"] else ""}" href="{url}" target="_blank" rel="noopener">\n'
            f'        {pic}<span class="play"></span>\n'
            f'        <span class="cap"><span class="tag">新着</span>{esc(title)}</span>\n'
            f'      </a>')


def yt_list():
    rows = []
    for v in cfg["yt_pinned"]:
        rows.append(
            f'<a href="https://www.youtube.com/watch?v={v["id"]}" target="_blank" rel="noopener">'
            f'<img src="https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg" alt="" loading="lazy">'
            f'<span><b>{esc(v["title"])}</b><small>{esc(v["dur"])}</small></span></a>'
        )
    return "\n        ".join(rows)


def contact_ways():
    check = "" if release else '<span class="check"></span>'
    ways = []
    if cfg["line_url"] or not release:
        ways.append(f'<a class="main" href="{esc(cfg["line_url"] or "#contact")}" target="_blank" rel="noopener">'
                    f'<b>LINEで相談する</b><small>いちばん早くお返事できます{"" if cfg["line_url"] else check}</small></a>')
    if cfg["form_url"] or not release:
        ways.append(f'<a href="{esc(cfg["form_url"] or "#contact")}" target="_blank" rel="noopener">'
                    f'<b>フォームから申し込む</b><small>希望日と作りたいものを入力{"" if cfg["form_url"] else check}</small></a>')
    ways.append(f'<a href="mailto:{esc(cfg["email"])}"><b>メールで問い合わせる</b><small>{esc(cfg["email"])}</small></a>')
    return "\n      ".join(ways)


def sns():
    return "\n    ".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(k)}</a>'
                         for k, u in cfg["sns"].items() if u)


def main():
    feeds = load_feeds()
    page = (SITE / "index.html").read_text(encoding="utf-8")
    site_url = cfg["site_url"] or ""
    head = ('<meta name="robots" content="noindex">' if not release else
            (f'<link rel="canonical" href="{esc(site_url)}">' if site_url else ""))
    bar = "" if release else ('<div class="preview-bar">公開前の確認版です。写真は仮のもの、'
                              '<span style="color:#a8741a">※要確認</span>はこれから確かめる所です。</div>')
    for mark, val in {
        "<!--HEAD_EXTRA-->": head,
        "<!--PREVIEW_BAR-->": bar,
        "<!--NOTE_CARDS-->": note_cards(feeds["note"]),
        "<!--YT_MAIN-->": yt_main(feeds["youtube"]),
        "<!--YT_LIST-->": yt_list(),
        "<!--CONTACT_WAYS-->": contact_ways(),
        "<!--SNS-->": sns(),
        "{{SITE_URL}}": site_url,
    }.items():
        assert mark in page, f"ひな形に {mark} がない"
        page = page.replace(mark, val)

    checks = page.count('class="check"')
    if release and checks:
        sys.exit(f"※要確認が {checks} か所残っているので公開版は作れない")

    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(SITE, DIST)
    (DIST / "index.html").write_text(page, encoding="utf-8")
    (DIST / "robots.txt").write_text("User-agent: *\n" + ("Allow: /\n" if release else "Disallow: /\n"), encoding="utf-8")
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    print(f"dist/ を作成（{'公開版' if release else '確認版'}・※要確認 {checks} か所）")


if __name__ == "__main__":
    main()
