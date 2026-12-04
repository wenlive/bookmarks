#!/usr/bin/env python3
"""步骤2: 解析 Chrome 书签 HTML 文件。"""
from __future__ import annotations

import json
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from common import (
    build_parser,
    configure_logging,
    ensure_parent,
    load_config_from_args,
    normalize_bookmark_url,
    normalize_fetch_url,
)


IGNORED_FOLDERS = {"书签栏", "Bookmarks Bar", "Bookmarks bar", "其他书签", "Other Bookmarks"}


class BookmarkExportParser(HTMLParser):
    """Read folder boundaries from DL tags, including exports with unclosed DT tags."""

    def __init__(self):
        super().__init__()
        self.folders: list[str] = []
        self.pending_folder = ""
        self.all_folders: set[tuple[str, ...]] = set()
        self.anchors: list[tuple[dict[str, str], str, list[str]]] = []
        self.active_tag = ""
        self.attributes: dict[str, str] = {}
        self.fragments: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"a", "h3", "dt", "dl"} and self.active_tag:
            self.handle_endtag(self.active_tag)
        if tag == "dl":
            self.folders.append(self.pending_folder)
            self.pending_folder = ""
            path = tuple(name for name in self.folders if name)
            if path:
                self.all_folders.add(path)
        elif tag in {"a", "h3", "dt"}:
            self.pending_folder = ""
            if tag != "dt":
                self.active_tag = tag
                self.attributes = {key: value or "" for key, value in attrs}
                self.fragments = []

    def handle_data(self, data):
        if self.active_tag:
            self.fragments.append(data.strip())

    def handle_endtag(self, tag):
        if self.active_tag and (tag == self.active_tag or tag == "dl"):
            title = "".join(self.fragments)
            if self.active_tag == "h3":
                toolbar = self.attributes.get("personal_toolbar_folder", "").lower() == "true"
                root = len(self.folders) <= 1
                if not (root and (toolbar or title in IGNORED_FOLDERS)):
                    self.pending_folder = title
            else:
                self.anchors.append((self.attributes, title, [name for name in self.folders if name]))
            self.active_tag = ""
        if tag == "dl" and self.folders:
            self.folders.pop()
            self.pending_folder = ""


def parse_bookmarks(html_file: Path) -> dict:
    parser = BookmarkExportParser()
    parser.feed(html_file.read_text(encoding="utf-8-sig"))
    parser.close()
    if parser.active_tag:
        parser.handle_endtag(parser.active_tag)

    bookmarks = []
    seen_urls = set()
    bookmark_id = 0
    duplicates = []

    for attributes, title, folder_path in parser.anchors:
        url = attributes.get("href", "")
        if not url or url.lstrip().lower().startswith("javascript:"):
            continue

        bookmark_url_key = normalize_bookmark_url(url)
        fetch_url_key = normalize_fetch_url(url)
        if bookmark_url_key in seen_urls:
            duplicates.append({"url": url, "name": title})
            continue
        seen_urls.add(bookmark_url_key)

        try:
            domain = urlparse(fetch_url_key or url).netloc
        except ValueError:
            domain = ""

        bookmarks.append(
            {
                "id": f"bookmark_{bookmark_id}",
                "name": title,
                "url": url,
                "domain": domain,
                "fetch_normalized_url": fetch_url_key,
                "original_folder_path": folder_path,
                "add_date": attributes.get("add_date", ""),
                "icon": attributes.get("icon", ""),
                "description": attributes.get("description", "") or attributes.get("desc", ""),
                "notes": attributes.get("notes", ""),
                "metadata": {},
            }
        )
        bookmark_id += 1

    domain_stats = defaultdict(int)
    folder_stats = defaultdict(int)
    for bookmark in bookmarks:
        if bookmark["domain"]:
            domain_stats[bookmark["domain"]] += 1
        folder_path = "/".join(bookmark["original_folder_path"])
        if folder_path:
            folder_stats[folder_path] += 1

    return {
        "bookmarks": bookmarks,
        "stats": {
            "total_bookmarks": len(bookmarks),
            "duplicate_count": len(duplicates),
            "duplicates": duplicates[:100],
            "total_folders": len(parser.all_folders),
            "unique_domains": len(domain_stats),
            "top_domains": dict(sorted(domain_stats.items(), key=lambda item: item[1], reverse=True)[:20]),
            "top_folders": dict(sorted(folder_stats.items(), key=lambda item: item[1], reverse=True)[:20]),
            "all_folders": sorted("/".join(path) for path in parser.all_folders),
        },
    }


def export_duplicate_report(result: dict, report_file: Path) -> None:
    ensure_parent(report_file)
    report = {
        "count": result["stats"]["duplicate_count"],
        "duplicates": result["stats"]["duplicates"],
    }
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = build_parser("解析 Chrome 书签 HTML")
    parser.add_argument("--input", type=Path, default=None, help="输入 HTML 文件")
    parser.add_argument("--output", type=Path, default=None, help="输出解析 JSON 文件")
    parser.add_argument("--duplicate-report", type=Path, default=None, help="重复 URL 报告输出路径")
    args = parser.parse_args()

    config = load_config_from_args(args)
    logger = configure_logging(config, args.log_level)

    input_file = args.input or config.paths.copied_bookmark_file
    output_file = args.output or config.paths.parsed_file
    duplicate_report_file = args.duplicate_report or config.paths.duplicate_report_file

    if not input_file.exists():
        logger.error("输入文件不存在: %s", input_file)
        print(f"错误: 输入文件不存在: {input_file}")
        return 1

    result = parse_bookmarks(input_file)
    ensure_parent(output_file)
    output_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    export_duplicate_report(result, duplicate_report_file)

    logger.info("步骤2完成: %s -> %s", input_file, output_file)
    print(f"✓ 解析完成: {output_file}")
    print(f"  总书签数: {result['stats']['total_bookmarks']}")
    print(f"  重复 URL 数: {result['stats']['duplicate_count']}")
    print(f"  重复 URL 报告: {duplicate_report_file}")
    print(f"  唯一域名数: {result['stats']['unique_domains']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
