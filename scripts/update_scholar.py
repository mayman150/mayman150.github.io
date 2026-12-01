#!/usr/bin/env python3
"""Pull citation counts from the public Google Scholar profile into the site.

Updates, in place:
  index.html          total citations and h-index in the About facts
  assets/js/data.js   `cites:` of every paper whose `scholar:` link names a
                      Scholar article id (the `cites:` line must follow it)
  assets/cv/cv.tex    "\\textbf{N} citations, h-index \\textbf{H}"

Fetches only https://scholar.google.com/citations?user=<id>, a path Scholar's
robots.txt allows. Standard library only. Exits non-zero, writing nothing,
if the page cannot be fetched or parsed (e.g. Scholar served a CAPTCHA).
When run inside GitHub Actions it sets the step output cv_changed=true|false.
"""
import os
import re
import sys
import time
import urllib.request

USER = "5OnlOKMAAAAJ"
URL = f"https://scholar.google.com/citations?user={USER}&hl=en"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fetch():
    last = None
    for wait in (0, 30, 90):
        time.sleep(wait)
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": UA, "Accept-Language": "en"})
            with urllib.request.urlopen(req, timeout=30) as r:
                page = r.read().decode("utf-8", "replace")
            if "gsc_rsb_std" in page:
                return page
            last = "profile stats missing (CAPTCHA or layout change)"
        except Exception as e:  # network errors, 429s
            last = repr(e)
        print(f"fetch attempt failed: {last}", file=sys.stderr)
    sys.exit(f"could not read Scholar profile: {last}")


def parse(page):
    # Stats table cells: citations (all, since), h-index (all, since), i10 (all, since).
    stats = [int(x) for x in re.findall(r'class="gsc_rsb_std">(\d+)<', page)]
    if len(stats) < 4:
        sys.exit(f"unexpected stats table: {stats}")
    total, h_index = stats[0], stats[2]
    papers = {}
    for row in re.findall(r'<tr class="gsc_a_tr">(.*?)</tr>', page, re.S):
        pid = re.search(rf"citation_for_view={USER}:([\w-]+)", row)
        cell = re.search(r'class="gsc_a_ac gs_ibl"[^>]*>(\d*)<', row)
        if pid:
            papers[pid.group(1)] = int(cell.group(1)) if cell and cell.group(1) else 0
    if not papers:
        sys.exit("no papers parsed from profile")
    return total, h_index, papers


def sub_once(pattern, repl, text, what):
    new, n = re.subn(pattern, repl, text)
    if n != 1:
        sys.exit(f"{what}: expected 1 match, found {n}")
    return new


def main():
    total, h_index, papers = parse(fetch())
    print(f"Scholar: {total} citations, h-index {h_index}, papers {papers}")

    paths = {k: os.path.join(ROOT, v) for k, v in
             {"html": "index.html", "data": "assets/js/data.js", "cv": "assets/cv/cv.tex"}.items()}
    old = {k: open(p, encoding="utf-8").read() for k, p in paths.items()}

    prev = int(re.search(r"<dt>Citations</dt><dd><a [^>]*>(\d+)<", old["html"]).group(1))
    if total < 0.8 * prev:
        sys.exit(f"total dropped from {prev} to {total}; refusing (likely a bad page)")

    new = dict(old)
    new["html"] = sub_once(r"(<dt>Citations</dt><dd><a [^>]*>)\d+(<)", rf"\g<1>{total}\g<2>",
                           new["html"], "index.html citations")
    new["html"] = sub_once(r"(<dt>h-index</dt><dd><a [^>]*>)\d+(<)", rf"\g<1>{h_index}\g<2>",
                           new["html"], "index.html h-index")

    def paper(m):
        pid = m.group(1)
        if pid not in papers:
            print(f"warning: {pid} not on profile page; keeping {m.group(3)}", file=sys.stderr)
            return m.group(0)
        return f"{m.group(1)}{m.group(2)}{papers[pid]}"
    new["data"], n = re.subn(rf'(?<=citation_for_view={USER}:)([\w-]+)(",\s*cites:\s*)(\d+)',
                             paper, new["data"])
    if n == 0:
        sys.exit("data.js: no `scholar:` + `cites:` pairs found")

    new["cv"] = sub_once(r"\\textbf\{\d+\} citations, h-index \\textbf\{\d+\}",
                         rf"\\textbf{{{total}}} citations, h-index \\textbf{{{h_index}}}",
                         new["cv"], "cv.tex")

    for k, p in paths.items():
        if new[k] != old[k]:
            with open(p, "w", encoding="utf-8") as f:
                f.write(new[k])
            print(f"updated {os.path.relpath(p, ROOT)}")
    cv_changed = new["cv"] != old["cv"]
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"cv_changed={'true' if cv_changed else 'false'}\n")


if __name__ == "__main__":
    main()
