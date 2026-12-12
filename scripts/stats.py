"""Renders assets/stats-{dark,light}.svg from live GitHub data.

Runs daily in .github/workflows/stats.yml. Locally:

    GITHUB_TOKEN=... python scripts/stats.py
"""
import datetime as dt
import json
import os
import urllib.parse
import urllib.request

from kit import F1, eyebrow, esc, measure, svg, tile, write

USER = os.environ.get("GH_USER", "ishan-one8")
W = 1200

QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } }
      }
    }
    contributionsCollection {
      contributionCalendar { totalContributions weeks { contributionDays { contributionCount date weekday } } }
    }
  }
}"""


def fetch():
    token = os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if "errors" in res:
        raise SystemExit(f"GitHub API error: {res['errors']}")
    u = res["data"]["user"]
    repos = u["repositories"]["nodes"]
    langs = {}
    for repo in repos:
        for e in repo["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    weeks = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in cal["weeks"]][-52:]
    calendar = [[(d["date"], d["weekday"], d["contributionCount"]) for d in w["contributionDays"]] for w in cal["weeks"]]
    return dict(
        repos=u["repositories"]["totalCount"],
        stars=sum(r["stargazerCount"] for r in repos),
        followers=u["followers"]["totalCount"],
        contributions=cal["totalContributions"],
        langs=sorted(langs.items(), key=lambda kv: -kv[1]),
        weeks=weeks,
        calendar=calendar,
        active_days=sum(1 for w in calendar for d in w if d[2]),
    )


# Open-source pull requests: everything authored in other people's repositories,
# grouped by project. Practice repositories (first-PR walls) are left out.
PRACTICE = {"firstcontributions", "NST-DEVFORGE", "ssagar1999"}
PROJECT = {"sympy": "SymPy", "openfoodfacts": "Open Food Facts", "zulip": "Zulip", "pandas-dev": "pandas",
           "OWASP": "OWASP Nest", "django": "Django", "github-linguist": "GitHub Linguist",
           "RocketChat": "Rocket.Chat", "openSUSE": "Open Build Service", "vyncint": "reconverge",
           "mkoskim": "mawe", "python": "CPython", "webpack": "webpack", "mdn": "MDN Web Docs"}


def fetch_prs():
    token = os.environ["GITHUB_TOKEN"]
    out, recent = {}, []
    for state, q in (("merged", "is:merged"), ("open", "is:open")):
        page, items = 1, []
        while True:
            url = (f"https://api.github.com/search/issues?per_page=100&page={page}&q="
                   + urllib.parse.quote(f"is:pr author:{USER} -user:{USER} {q}"))
            req = urllib.request.Request(url, headers={"Authorization": f"token {token}",
                                                       "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                res = json.load(r)
            items += res["items"]
            if len(items) >= res["total_count"] or not res["items"]:
                break
            page += 1
        for it in items:
            owner, repo = it["repository_url"].split("/")[-2:]
            if owner in PRACTICE:
                continue
            name = PROJECT.get(owner, repo)
            row = out.setdefault(name, {"merged": 0, "open": 0})
            row[state] += 1
            if state == "merged" and owner in PROJECT:   # the feed shows open-source projects only
                recent.append(dict(project=name, number=it["number"], title=it["title"], when=it["closed_at"]))
    recent.sort(key=lambda r: r["when"], reverse=True)
    return sorted(out.items(), key=lambda kv: (-kv[1]["merged"], -kv[1]["open"], kv[0])), recent[:5]


def ago(iso):
    d = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))).days
    return "TODAY" if d < 1 else "1 DAY AGO" if d == 1 else f"{d} DAYS AGO" if d < 60 else f"{d // 30} MONTHS AGO"


def clip(text, size, width, font="sans"):
    if measure(text, size, font) <= width:
        return text
    while text and measure(text + "…", size, font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def control(recent, now):
    """Race control: what I'm on right now (scripts/now.json) and the latest merged pull requests."""
    from f1 import race
    def f(t):
        g, lw = 16, 384
        rx, rw = lw + g, W - lw - g
        H = 92 + 52 * len(recent) + 20
        parts = [tile(t, 0, 0, lw, H, glow=(lw, 0, t["green"])),
                 f'<circle class="ping" cx="34" cy="40" r="5" fill="{t["green"]}"/><circle cx="34" cy="40" r="5" fill="{t["green"]}"/>',
                 eyebrow(t, 50, 44, "NOW RACING"),
                 race(28, 92, "ON TRACK", 34, 900, "#FFFFFF")]
        for i, item in enumerate(now["now"]):
            y = 136 + i * 34
            parts.append(f'<g class="rise" style="animation-delay:{.12 * i:.2f}s">'
                         f'<path d="M30 {y - 13}H38L34 {y + 1}H26Z" fill="{t["red"]}"/>'
                         f'<text class="f-race" x="48" y="{y}" font-size="17" font-weight="600" fill="{t["text"]}">{esc(clip(item, 17, lw - 76, "race"))}</text></g>')
        yn = H - 56
        parts.append(f'<path d="M28 {yn - 30}H{lw - 28}" stroke="#FFFFFF" stroke-opacity=".08"/>'
                     + eyebrow(t, 30, yn - 6, "NEXT ON THE CALENDAR")
                     + f'<text class="f-race" x="30" y="{yn + 22}" font-size="16" fill="{t["yellow"]}">{esc(clip(now["next"], 16, lw - 60, "race"))}</text>')
        parts += [tile(t, rx, 0, rw, H, glow=(W, H, t["red"])),
                  eyebrow(t, rx + 30, 44, "RACE CONTROL  ·  LATEST MERGED PULL REQUESTS")]
        tag_w = max([measure(r["project"], 12.5, "race", weight=700) + 22 for r in recent] or [0])
        num_w = max([measure(f'#{r["number"]}', 12.5, "mono") for r in recent] or [0])
        tx_ = rx + 62 + tag_w + 14 + num_w + 18                     # one column for every title
        for i, r in enumerate(recent):
            y = 96 + i * 52
            tag = r["project"]
            tw_ = measure(tag, 12.5, "race", weight=700) + 22
            flag = "".join(f'<rect x="{rx + 30 + (k % 3) * 6}" y="{y - 18 + (k // 3) * 6}" width="6" height="6" fill="{"#FFFFFF" if (k % 3 + k // 3) % 2 else "#0A0D16"}"/>'
                           for k in range(9))
            parts.append(f'<g class="rise" style="animation-delay:{.1 * i:.2f}s">{flag}'
                         f'<rect x="{rx + 62}" y="{y - 19}" width="{tw_:.1f}" height="24" rx="5" fill="{t["red"]}" fill-opacity=".16" stroke="{t["red"]}" stroke-opacity=".5"/>'
                         f'<text class="f-race" x="{rx + 73}" y="{y - 2}" font-size="12.5" font-weight="700" fill="#FFFFFF">{esc(tag)}</text>'
                         f'<text class="f-mono" x="{rx + 62 + tag_w + 14:.1f}" y="{y - 2}" font-size="12.5" fill="{t["yellow"]}">#{r["number"]}</text>'
                         f'<text class="f-sans" x="{tx_:.1f}" y="{y - 2}" font-size="14.5" fill="{t["text"]}">'
                         f'{esc(clip(r["title"], 14.5, W - 30 - 120 - tx_))}</text>'
                         f'<text class="f-mono" x="{W - 30}" y="{y - 2}" text-anchor="end" font-size="11" letter-spacing="1.2" fill="{t["text3"]}">{ago(r["when"])}</text>'
                         f'<path d="M{rx + 30} {y + 16}H{W - 30}" stroke="#FFFFFF" stroke-opacity=".06"/></g>')
        css = """
    .rise{animation:rise .8s cubic-bezier(.2,.7,.2,1) both;}
    @keyframes rise{from{opacity:0;transform:translateX(-12px);}to{opacity:1;transform:none;}}
    .ping{transform-box:fill-box;transform-origin:center;animation:ping 2s cubic-bezier(0,0,.2,1) infinite;}
    @keyframes ping{75%,100%{transform:scale(2.6);opacity:0;}}"""
        feed = "; ".join(f'{r["project"]} #{r["number"]}: {r["title"]}' for r in recent)
        return svg(t, W, H, "".join(parts), "Race control",
                   f"Now racing: {', '.join(now['now'])}. Next: {now['next']}. Latest merged pull requests: {feed}.", css)
    return f


def crew(projects):
    """The open-source card: merged pull requests per project, one kerb block per PR."""
    from f1 import race
    def f(t):
        g, lw = 16, 384
        rx, rw = lw + g, W - lw - g
        rows = projects[:8]
        more = len(projects) - len(rows)
        merged = sum(p["merged"] for _, p in projects)
        review = sum(p["open"] for _, p in projects)
        n_proj = sum(1 for _, p in projects if p["merged"])
        H = 96 + 44 * len(rows) + (34 if more else 8)
        parts = [tile(t, 0, 0, lw, H, glow=(0, H, t["red"])),
                 eyebrow(t, 28, 44, "PIT CREW  ·  MERGED UPSTREAM"),
                 f'<g class="rise">{race(26, 190, str(merged), 120, 900, "#FFFFFF")}</g>',
                 race(30, 236, "PULL REQUESTS MERGED", 22, 700, t["yellow"], skew=False),
                 f'<text class="f-race" x="30" y="266" font-size="17" fill="{t["text2"]}">into {n_proj} open-source projects,</text>',
                 f'<text class="f-race" x="30" y="288" font-size="17" fill="{t["text2"]}">with {review} more in review.</text>',
                 tile(t, rx, 0, rw, H, glow=(W, 0, t["blue"])),
                 eyebrow(t, rx + 30, 44, "BY PROJECT  ·  ONE BLOCK PER MERGED PR")]
        bx0, blk = rx + 250, 26
        for i, (name, p) in enumerate(rows):
            y = 92 + i * 44
            blocks = "".join(
                f'<path class="pop" style="animation-delay:{.05 * (i + k):.2f}s" d="M{bx0 + k * (blk + 4) + 6} {y - 16}H{bx0 + k * (blk + 4) + blk}'
                f'L{bx0 + k * (blk + 4) + blk - 6} {y + 2}H{bx0 + k * (blk + 4)}Z" fill="{t["red"] if k % 2 == 0 else "#FFFFFF"}"/>'
                for k in range(min(p["merged"], 12)))
            review_blocks = "".join(
                f'<path d="M{bx0 + (p["merged"] + k) * (blk + 4) + 6} {y - 16}H{bx0 + (p["merged"] + k) * (blk + 4) + blk}'
                f'L{bx0 + (p["merged"] + k) * (blk + 4) + blk - 6} {y + 2}H{bx0 + (p["merged"] + k) * (blk + 4)}Z" '
                f'fill="none" stroke="{t["yellow"]}" stroke-opacity=".8" stroke-dasharray="3 3"/>'
                for k in range(min(p["open"], max(0, 12 - p["merged"]))))
            label = f'{p["merged"]} merged' + (f'  ·  {p["open"]} in review' if p["open"] else "")
            parts.append(f'<text class="f-race" x="{rx + 30}" y="{y}" font-size="20" font-weight="600" fill="#FFFFFF">{esc(name)}</text>'
                         f'{blocks}{review_blocks}'
                         f'<text class="f-mono" x="{W - 30}" y="{y - 2}" text-anchor="end" font-size="12" fill="{t["text3"]}">{label}</text>'
                         f'<path d="M{rx + 30} {y + 14}H{W - 30}" stroke="#FFFFFF" stroke-opacity=".06"/>')
        if more:
            parts.append(f'<text class="f-mono" x="{rx + 30}" y="{H - 20}" font-size="11.5" letter-spacing="1.5" fill="{t["text3"]}">'
                         f'+ {more} MORE PROJECTS  ·  DASHED = IN REVIEW  ·  UPDATES DAILY</text>')
        css = """
    .rise{animation:rise .9s cubic-bezier(.2,.7,.2,1) both;}
    @keyframes rise{from{opacity:0;transform:translateY(10px);}to{opacity:1;transform:none;}}
    .pop{transform-box:fill-box;transform-origin:left;animation:pop .5s cubic-bezier(.2,.7,.2,1) both;}
    @keyframes pop{from{transform:scaleX(0);opacity:0;}}"""
        listing = "; ".join(f'{n}: {p["merged"]} merged' + (f', {p["open"]} in review' if p["open"] else "") for n, p in projects)
        return svg(t, W, H, "".join(parts), "Open source",
                   f"{merged} pull requests merged into {n_proj} open-source projects, with {review} more in review. {listing}.", css)
    return f


def smooth(pts):
    """Catmull-Rom through the points, as cubic Béziers that never dip below the baseline."""
    lo, hi = min(p[1] for p in pts), max(p[1] for p in pts)
    clamp = lambda c: (c[0], min(max(c[1], lo), hi))
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0, p1, p2 = pts[max(i - 1, 0)], pts[i], pts[i + 1]
        p3 = pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        c1, c2 = clamp(c1), clamp(c2)
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def fmt(n):
    return f"{n / 1000:.1f}k".replace(".0k", "k") if n >= 10000 else f"{n:,}"


def card(data):
    def f(t):
        g = 16
        kw = (W - 3 * g) / 4
        kh = 150
        y2 = kh + g
        bw = (W - g) / 2
        bh = 230
        H = y2 + bh
        parts = []
        second = (("STARS EARNED", data["stars"], "across all repos") if data["stars"] >= 10 else
                  ("ACTIVE DAYS", data["active_days"], "with commits this year"))
        kpis = [("PUBLIC REPOS", data["repos"], "projects shipped"),
                second,
                ("FOLLOWERS", data["followers"], "on GitHub"),
                ("CONTRIBUTIONS", data["contributions"], "in the last year")]
        for i, (label, val, sub) in enumerate(kpis):
            x = i * (kw + g)
            parts.append(tile(t, x, 0, kw, kh, glow=(x + kw, 0, [t["a1"], t["a2"], t["a3"], t["good"]][i])))
            parts.append(eyebrow(t, x + 26, 40, label))
            parts.append(f'<g class="rise" style="animation-delay:{i * .1:.1f}s">'
                         f'<text class="f-sans" x="{x + 24}" y="104" font-size="50" font-weight="600" letter-spacing="-2" fill="url(#headg)">{fmt(val)}</text></g>')
            parts.append(f'<text class="f-sans" x="{x + 26}" y="130" font-size="14" fill="{t["text3"]}">{sub}</text>')

        # languages
        parts.append(tile(t, 0, y2, bw, bh))
        parts.append(eyebrow(t, 26, y2 + 40, "TYRE STRATEGY  ·  TOP LANGUAGES"))
        top = data["langs"][:5]
        rest = sum(v for _, v in data["langs"][5:])
        if rest:
            top.append(("Other", rest))
        total = sum(v for _, v in top) or 1
        cols = [t["a1"], t["a2"], t["a3"], "#F472B6", "#F59E0B", t["text3"]]
        bx, bwid, by = 26, bw - 52, y2 + 62
        x = bx
        segs = []
        for i, (name, v) in enumerate(top):
            w = bwid * v / total
            segs.append(f'<rect class="grow" style="animation-delay:{i * .08:.2f}s" x="{x:.1f}" y="{by}" width="{max(w - 3, 1.5):.1f}" height="10" rx="3" fill="{cols[i]}"/>')
            x += w
        parts.append(f'<rect x="{bx}" y="{by}" width="{bwid:.1f}" height="10" rx="5" fill="{t["surface2"]}"/>' + "".join(segs))
        for i, (name, v) in enumerate(top):
            cx_ = bx + (i % 2) * (bwid / 2)
            cy_ = by + 52 + (i // 2) * 40
            pct = f"{v / total * 100:.1f}%"
            parts.append(f'<circle cx="{cx_ + 5}" cy="{cy_ - 5}" r="5" fill="{cols[i]}"/>'
                         f'<text class="f-sans" x="{cx_ + 20}" y="{cy_}" font-size="15" font-weight="500" fill="{t["text"]}">{esc(name)}</text>'
                         f'<text class="f-mono" x="{cx_ + bwid / 2 - 30}" y="{cy_}" text-anchor="end" font-size="13" fill="{t["text3"]}">{pct}</text>')
        if not top:
            parts.append(f'<text class="f-sans" x="26" y="{by + 50}" font-size="15" fill="{t["text3"]}">No public code yet.</text>')

        # activity
        ax0 = bw + g
        parts.append(tile(t, ax0, y2, bw, bh, glow=(ax0 + bw, y2 + bh, t["a2"])))
        parts.append(eyebrow(t, ax0 + 26, y2 + 40, "SPEED TRACE  ·  LAST 52 WEEKS"))
        weeks = data["weeks"] or [0]
        peak = max(weeks) or 1
        px0, px1, py0, py1 = ax0 + 26, ax0 + bw - 26, y2 + 76, y2 + bh - 34
        n = max(len(weeks) - 1, 1)
        pts = [(px0 + (px1 - px0) * i / n, py1 - (py1 - py0) * v / peak) for i, v in enumerate(weeks)]
        line = smooth(pts)
        area = line + f" L{px1:.1f},{py1:.1f} L{px0:.1f},{py1:.1f} Z"
        pk = max(range(len(weeks)), key=lambda i: weeks[i])
        parts.append(f"""
  <linearGradient id="areag" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{t['a1']}" stop-opacity=".40"/><stop offset="1" stop-color="{t['a1']}" stop-opacity="0"/></linearGradient>
  <path d="M{px0} {py1 + .5}H{px1}" stroke="{t['hair']}" stroke-opacity="{t['hair_op'] * 2:.2f}"/>
  <path d="{area}" fill="url(#areag)"/>
  <path class="draw" d="{line}" stroke="url(#aur)" stroke-width="2.5" stroke-linecap="round" pathLength="100"/>
  <circle cx="{pts[pk][0]:.1f}" cy="{pts[pk][1]:.1f}" r="4.5" fill="{t['text']}"/>
  <circle class="ping" cx="{pts[pk][0]:.1f}" cy="{pts[pk][1]:.1f}" r="4.5" fill="{t['text']}"/>
  <text class="f-mono" x="{px1}" y="{y2 + 40}" text-anchor="end" font-size="11.5" fill="{t['text2']}">PEAK  {peak}/WEEK</text>
  <text class="f-mono" x="{px0}" y="{y2 + bh - 12}" font-size="10.5" letter-spacing="1.5" fill="{t['text3']}">12 MONTHS AGO</text>
  <text class="f-mono" x="{px1}" y="{y2 + bh - 12}" text-anchor="end" font-size="10.5" letter-spacing="1.5" fill="{t['text3']}">THIS WEEK</text>""")

        stamp = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y").upper()
        css = """
    .rise{animation:rise .9s cubic-bezier(.2,.7,.2,1) both;}
    @keyframes rise{from{opacity:0;transform:translateY(10px);}to{opacity:1;transform:none;}}
    .grow{transform-box:fill-box;transform-origin:left;animation:grow 1s cubic-bezier(.2,.7,.2,1) both;}
    @keyframes grow{from{transform:scaleX(0);}}
    .draw{stroke-dasharray:100;animation:draw 2.4s cubic-bezier(.4,0,.2,1) both;}
    @keyframes draw{from{stroke-dashoffset:100;}to{stroke-dashoffset:0;}}
    .ping{transform-box:fill-box;transform-origin:center;animation:ping 2.4s cubic-bezier(0,0,.2,1) infinite;}
    @keyframes ping{75%,100%{transform:scale(2.6);opacity:0;}}"""
        parts.append(eyebrow(t, W - 4, H + 26, f"SYNCED {stamp}  ·  UPDATES DAILY", "end"))
        langs = ", ".join(f"{n} {v / total * 100:.0f}%" for n, v in top)
        return svg(t, W, H + 34, "".join(parts), "GitHub numbers",
                   f"{data['repos']} public repositories, {second[1]} {second[0].lower()}, {data['followers']} followers and "
                   f"{data['contributions']} contributions in the last year. Top languages: {langs}.", css)
    return f


def streaks(days):
    """Current streak (today may still be empty), longest streak and best day."""
    counts = [c for _, _, c in days]
    longest = run = 0
    for c in counts:
        run = run + 1 if c else 0
        longest = max(longest, run)
    cur, i = 0, len(counts) - 1
    if i >= 0 and counts[i] == 0:
        i -= 1
    while i >= 0 and counts[i]:
        cur, i = cur + 1, i - 1
    best = max(days, key=lambda d: d[2]) if days else ("", 0, 0)
    return cur, longest, best


def heatmap(data):
    def f(t):
        H = 340
        cal = data["calendar"][-53:]
        days = [d for w in cal for d in w]
        cur, longest, best = streaks(days)
        peak = max((c for _, _, c in days), default=0) or 1
        dark = t["bg"] == "#08080A"
        scale = (["#2F5FBF", "#8E2A9E", "#DB0A40", "#FFCC00"] if t.get("red") else
                 ["#1E1B4B", "#3730A3", "#6366F1", "#A5B4FC"] if dark else
                 ["#C7D2FE", "#A5B4FC", "#6366F1", "#4338CA"])

        def level(c):
            if c == 0:
                return None
            return scale[min(3, int(c / peak * 4 - 1e-9))]

        x0, y0 = 32, 122
        step = (W - 64) / 53
        cell = step - 4.2
        cells, months, last_m, last_wi = [], [], None, -9
        for wi, week in enumerate(cal):
            for date, wd, c in week:
                x, y = x0 + wi * step, y0 + wd * step
                col = level(c)
                fill = (f'fill="{col}"' if col else
                        f'fill="{t["surface2"]}" stroke="{t["hair"]}" stroke-opacity="{t["hair_op"]}"')
                cells.append(f'<rect class="pop" style="animation-delay:{wi * .018 + wd * .02:.3f}s" x="{x:.1f}" y="{y:.1f}" '
                             f'width="{cell:.1f}" height="{cell:.1f}" rx="4" {fill}/>')
            m = week[0][0][5:7]
            if m != last_m and wi < 51:
                if wi - last_wi < 3 and months:
                    months.pop()  # a sliver of the previous month: label the new one instead
                months.append(f'<text class="f-mono" x="{x0 + wi * step:.1f}" y="{y0 - 14}" font-size="11" fill="{t["text3"]}">'
                              f'{dt.date(2000, int(m), 1).strftime("%b").upper()}</text>')
                last_m, last_wi = m, wi
        bd = dt.date.fromisoformat(best[0]).strftime("%d %b").upper() if best[0] else "—"
        kpis = [("CURRENT STREAK", f"{cur} day{'s' * (cur != 1)}"), ("LONGEST STREAK", f"{longest} day{'s' * (longest != 1)}"),
                ("BEST DAY", f"{best[2]} · {bd}")]
        ks, kx = [], W - 32
        for label, val in reversed(kpis):
            w = max(measure(val, 22, weight=600, spacing=-.6), measure(label, 11.5, "mono", 2))
            ks.append(eyebrow(t, kx, 44, label, "end") +
                      f'<text class="f-sans" x="{kx}" y="76" text-anchor="end" font-size="22" font-weight="600" letter-spacing="-.6" fill="{t["text"]}">{esc(val)}</text>')
            kx -= w + 40
        legend_x = W - 32 - 5 * 18 - 40
        legend = [f'<text class="f-mono" x="{legend_x - 10}" y="{H - 30}" text-anchor="end" font-size="11" fill="{t["text3"]}">LESS</text>']
        for i, col in enumerate([None] + scale):
            fill = f'fill="{col}"' if col else f'fill="{t["surface2"]}" stroke="{t["hair"]}" stroke-opacity="{t["hair_op"]}"'
            legend.append(f'<rect x="{legend_x + i * 18}" y="{H - 42}" width="14" height="14" rx="3.5" {fill}/>')
        legend.append(f'<text class="f-mono" x="{legend_x + 5 * 18 + 4}" y="{H - 30}" font-size="11" fill="{t["text3"]}">MORE</text>')
        total = sum(c for _, _, c in days)
        body = f"""
  {tile(t, 0, 0, W, H, glow=(W, 0, t['a1']))}
  {eyebrow(t, 32, 44, "SEASON CALENDAR  ·  CONTRIBUTIONS")}
  <text class="f-sans" x="32" y="80" font-size="30" font-weight="600" letter-spacing="-1" fill="url(#headg)">{total:,}<tspan class="f-serif" font-size="30" font-weight="400" letter-spacing="0" fill="{t['text2']}"> in the last year</tspan></text>
  {''.join(ks)}
  {''.join(months)}
  {''.join(cells)}
  {''.join(legend)}
  <text class="f-mono" x="32" y="{H - 30}" font-size="11" letter-spacing="1.5" fill="{t['text3']}">ONE SQUARE = ONE DAY  ·  UPDATES DAILY</text>"""
        css = """
    .pop{transform-box:fill-box;transform-origin:center;animation:pop .5s cubic-bezier(.2,.7,.2,1) both;}
    @keyframes pop{from{transform:scale(.2);opacity:0;}}"""
        return svg(t, W, H, body, "Contribution activity",
                   f"{total} contributions in the last year. Current streak {cur} days, longest streak {longest} days, "
                   f"best day {best[2]} contributions.", css)
    return f


if __name__ == "__main__":
    data = fetch()
    print(json.dumps({k: v for k, v in data.items() if k not in ("weeks", "calendar")}, indent=1))
    write("stats.svg", card(data)(F1))
    write("activity.svg", heatmap(data)(F1))
    projects, recent = fetch_prs()
    print(projects)
    write("oss.svg", crew(projects)(F1))
    now = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "now.json")))
    write("control.svg", control(recent, now)(F1))
