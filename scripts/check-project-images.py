#!/usr/bin/env python3
"""Verify homepage project card responsive thumbnails and AVIF byte-size guard.

Usage:
    python3 scripts/check-project-images.py [public_dir]

Exits non-zero if any raster project card in public/index.html lacks a 160w
breakpoint in its srcset, emits a partial AVIF srcset, references a missing
asset, or emits an AVIF file whose byte size is not strictly smaller than its
WebP sibling at the same width.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

SRCSET_ENTRY_RE = re.compile(r"^\s*(\S+)\s+(\d+)w\s*$")


@dataclass
class PictureBlock:
    sources: dict[str, str] = field(default_factory=dict)
    img_attrs: dict[str, str] = field(default_factory=dict)


class ProjectsImageInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._projects_depth = 0
        self._in_picture = False
        self._current_picture: PictureBlock | None = None
        self.pictures: list[PictureBlock] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        tag_lower = tag.lower()

        if tag_lower == "section":
            classes = attr_map.get("class", "").split()
            if self._projects_depth > 0 or attr_map.get("id") == "projects" or "projects" in classes:
                self._projects_depth += 1

        if self._projects_depth == 0:
            return

        if tag_lower == "picture":
            self._in_picture = True
            self._current_picture = PictureBlock()
        elif self._in_picture and self._current_picture is not None:
            if tag_lower == "source":
                media_type = attr_map.get("type", "").lower()
                if media_type:
                    self._current_picture.sources[media_type] = attr_map.get("srcset", "")
            elif tag_lower == "img":
                self._current_picture.img_attrs = attr_map

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if self._in_picture and tag_lower == "picture":
            if self._current_picture is not None:
                self.pictures.append(self._current_picture)
            self._current_picture = None
            self._in_picture = False
        if tag_lower == "section" and self._projects_depth > 0:
            self._projects_depth -= 1


def parse_srcset(srcset: str) -> dict[int, str]:
    entries: dict[int, str] = {}
    for part in srcset.split(","):
        part = part.strip()
        if not part:
            continue
        match = SRCSET_ENTRY_RE.match(part)
        if not match:
            raise ValueError(f"Unparseable srcset entry: {part!r}")
        url, width_str = match.group(1), match.group(2)
        entries[int(width_str)] = url
    return entries


def resolve_asset(public_dir: Path, url: str) -> Path:
    return public_dir / url.lstrip("/")


def main() -> int:
    public_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "public").resolve()
    index_html = public_dir / "index.html"
    if not index_html.is_file():
        print(f"ERROR: built homepage not found: {index_html}", file=sys.stderr)
        return 1

    inspector = ProjectsImageInspector()
    inspector.feed(index_html.read_text(encoding="utf-8"))

    if not inspector.pictures:
        print(
            f"ERROR: no <picture> elements found inside #projects in {index_html}",
            file=sys.stderr,
        )
        return 1

    errors: list[str] = []
    print(f"Checked {len(inspector.pictures)} project card <picture> element(s) in {index_html}:")

    for idx, pic in enumerate(inspector.pictures, start=1):
        img_src = pic.img_attrs.get("src", "")
        label = Path(img_src).name if img_src else f"picture#{idx}"

        if not img_src:
            errors.append(f"{label}: missing <img> src attribute")
        else:
            fallback_path = resolve_asset(public_dir, img_src)
            if not fallback_path.is_file():
                errors.append(f"{label}: fallback <img> asset does not exist: {img_src}")

        for required_attr in ("width", "height"):
            if not pic.img_attrs.get(required_attr):
                errors.append(f"{label}: <img> missing {required_attr} attribute")
        if pic.img_attrs.get("loading") != "lazy":
            errors.append(f"{label}: expected loading='lazy', got {pic.img_attrs.get('loading')!r}")
        if pic.img_attrs.get("decoding") != "async":
            errors.append(f"{label}: expected decoding='async', got {pic.img_attrs.get('decoding')!r}")

        webp_srcset_raw = pic.sources.get("image/webp", "")
        if not webp_srcset_raw:
            errors.append(f"{label}: missing <source type='image/webp'> srcset")
            continue

        try:
            webp_entries = parse_srcset(webp_srcset_raw)
        except ValueError as exc:
            errors.append(f"{label}: invalid WebP srcset: {exc}")
            continue

        img_width = int(pic.img_attrs.get("width", "0") or "0")
        if img_width >= 160 and 160 not in webp_entries:
            errors.append(
                f"{label}: WebP srcset missing 160w breakpoint (found: {sorted(webp_entries)})"
            )

        webp_sizes: dict[int, int] = {}
        for width, url in sorted(webp_entries.items()):
            path = resolve_asset(public_dir, url)
            if not path.is_file():
                errors.append(f"{label}: WebP {width}w asset does not exist: {url}")
            else:
                webp_sizes[width] = path.stat().st_size

        avif_srcset_raw = pic.sources.get("image/avif")
        avif_sizes: dict[int, int] = {}
        if avif_srcset_raw is not None:
            try:
                avif_entries = parse_srcset(avif_srcset_raw)
            except ValueError as exc:
                errors.append(f"{label}: invalid AVIF srcset: {exc}")
                avif_entries = {}

            if set(avif_entries) != set(webp_entries):
                errors.append(
                    f"{label}: AVIF srcset widths {sorted(avif_entries)} do not match "
                    f"WebP srcset widths {sorted(webp_entries)}"
                )

            for width, url in sorted(avif_entries.items()):
                path = resolve_asset(public_dir, url)
                if not path.is_file():
                    errors.append(f"{label}: AVIF {width}w asset does not exist: {url}")
                    continue
                avif_bytes = path.stat().st_size
                avif_sizes[width] = avif_bytes
                webp_bytes = webp_sizes.get(width)
                if webp_bytes is not None and avif_bytes >= webp_bytes:
                    errors.append(
                        f"{label}: AVIF {width}w ({avif_bytes} B) is not smaller than "
                        f"WebP {width}w ({webp_bytes} B)"
                    )

        print(f"  {label}:")
        for width in sorted(webp_entries):
            webp_b = webp_sizes.get(width, -1)
            if width in avif_sizes:
                avif_b = avif_sizes[width]
                delta = avif_b - webp_b
                print(f"    {width:3d}w: webp {webp_b:6d} B | avif {avif_b:6d} B ({delta:+d} B)")
            else:
                print(f"    {width:3d}w: webp {webp_b:6d} B | avif omitted")

    if errors:
        print("\nProject image check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nProject image check PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
