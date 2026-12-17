#!/usr/bin/env python3
"""Verify per-route CSS splitting, SRI hashes, cascade order, and byte budgets.

Usage:
    python3 scripts/check-css-budget.py [public_dir]

Exits non-zero if any generated HTML page loads an unrelated section stylesheet,
violates cascade order, lacks valid SHA-512 SRI attributes, includes inline
<style> tags, or exceeds its route render-blocking CSS byte budget.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

# Maximum raw render-blocking CSS bytes (core + route) per route group.
# Tight bounds derived from the audited targets (+small Sass version tolerance).
ROUTE_BUDGETS: dict[str, int] = {
    "home": 17_850,
    "posts-list": 11_900,
    "post-single": 15_800,
    "papers": 13_350,
    "photos": 11_360,
    "404": 11_040,
}

CORE_RE = re.compile(r"^/scss/core\.[0-9a-f]+\.css$")
ROUTE_RE_TEMPLATE = r"^/scss/{route}\.[0-9a-f]+\.css$"


class HeadInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stylesheets: list[tuple[str, str]] = []
        self.has_inline_style = False
        self.is_meta_refresh = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        tag_lower = tag.lower()
        if tag_lower == "link":
            rel_tokens = attr_map.get("rel", "").lower().split()
            if "stylesheet" in rel_tokens:
                self.stylesheets.append(
                    (attr_map.get("href", ""), attr_map.get("integrity", ""))
                )
        elif tag_lower == "style":
            self.has_inline_style = True
        elif tag_lower == "meta":
            if attr_map.get("http-equiv", "").lower() == "refresh":
                self.is_meta_refresh = True


def expected_route_for(rel_path: str) -> str | None:
    if rel_path == "index.html":
        return "home"
    if rel_path == "404.html":
        return "404"
    if rel_path == "posts/index.html":
        return "posts-list"
    if rel_path == "papers/index.html":
        return "papers"
    if rel_path == "photos/index.html":
        return "photos"
    if rel_path == "gpg/index.html":
        return "post-single"
    if re.fullmatch(r"posts/[^/]+/index\.html", rel_path):
        return "post-single"
    return None


def sha512_sri(data: bytes) -> str:
    digest = hashlib.sha512(data).digest()
    return "sha512-" + base64.b64encode(digest).decode("ascii")


def main() -> int:
    public_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "public").resolve()
    if not public_dir.is_dir():
        print(f"ERROR: build directory not found: {public_dir}", file=sys.stderr)
        return 1

    errors: list[str] = []
    scss_dir = public_dir / "scss"
    if not scss_dir.is_dir():
        print(f"ERROR: missing compiled stylesheet directory: {scss_dir}", file=sys.stderr)
        return 1

    for asset in sorted(scss_dir.iterdir()):
        if asset.name.startswith("main."):
            errors.append(f"Unexpected monolithic stylesheet emitted: /scss/{asset.name}")
        if asset.suffix == ".map":
            errors.append(f"Unexpected production source map emitted: /scss/{asset.name}")

    html_files = sorted(public_dir.rglob("*.html"))
    if not html_files:
        print(f"ERROR: no HTML files found in {public_dir}", file=sys.stderr)
        return 1

    route_stats: dict[str, tuple[int, int, int]] = {}
    checked_pages = 0
    checked_aliases = 0

    for html_path in html_files:
        rel_path = html_path.relative_to(public_dir).as_posix()
        inspector = HeadInspector()
        inspector.feed(html_path.read_text(encoding="utf-8"))

        if inspector.is_meta_refresh:
            checked_aliases += 1
            if inspector.stylesheets:
                errors.append(f"{rel_path}: alias redirect should not load stylesheets")
            if inspector.has_inline_style:
                errors.append(f"{rel_path}: unexpected inline <style> tag")
            continue

        checked_pages += 1
        if inspector.has_inline_style:
            errors.append(f"{rel_path}: unexpected inline <style> tag")

        expected_route = expected_route_for(rel_path)
        if expected_route is None:
            errors.append(f"{rel_path}: unmapped HTML route; add it to check-css-budget.py")
            continue

        if len(inspector.stylesheets) != 2:
            errors.append(
                f"{rel_path}: expected 2 stylesheets (core + {expected_route}), "
                f"found {len(inspector.stylesheets)}: {[h for h, _ in inspector.stylesheets]}"
            )
            continue

        (core_href, core_sri), (route_href, route_sri) = inspector.stylesheets

        if not CORE_RE.match(core_href):
            errors.append(
                f"{rel_path}: first stylesheet must be /scss/core.<hash>.css, got {core_href!r}"
            )

        route_re = re.compile(ROUTE_RE_TEMPLATE.format(route=re.escape(expected_route)))
        if not route_re.match(route_href):
            errors.append(
                f"{rel_path}: second stylesheet must be /scss/{expected_route}.<hash>.css, "
                f"got {route_href!r}"
            )

        total_raw = 0
        total_gzip = 0
        for href, integrity in inspector.stylesheets:
            if not href.startswith("/scss/"):
                errors.append(f"{rel_path}: stylesheet outside /scss/ prefix: {href!r}")
                continue
            css_file = public_dir / href.lstrip("/")
            if not css_file.is_file():
                errors.append(f"{rel_path}: referenced stylesheet does not exist: {href}")
                continue
            data = css_file.read_bytes()
            expected_sri = sha512_sri(data)
            if integrity != expected_sri:
                errors.append(
                    f"{rel_path}: SRI mismatch for {href}: got {integrity!r}, expected {expected_sri!r}"
                )
            total_raw += len(data)
            total_gzip += len(gzip.compress(data, compresslevel=9))

        budget = ROUTE_BUDGETS[expected_route]
        if total_raw > budget:
            errors.append(
                f"{rel_path}: render-blocking CSS {total_raw} B exceeds {expected_route} budget {budget} B"
            )

        route_stats[expected_route] = (total_raw, total_gzip, budget)

    missing_routes = sorted(set(ROUTE_BUDGETS) - set(route_stats))
    for route in missing_routes:
        errors.append(f"Expected route group {route!r} was not observed in {public_dir}")

    print(
        f"Checked {checked_pages} content page(s) and {checked_aliases} alias redirect(s) in {public_dir}:"
    )
    for route in ROUTE_BUDGETS:
        if route in route_stats:
            raw_b, gz_b, budget = route_stats[route]
            print(f"  {route:12s}: {raw_b:6d} B raw / {gz_b:5d} B gzip (budget <= {budget} B)")

    if errors:
        print("\nCSS budget check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nCSS budget check PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
