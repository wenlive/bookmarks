"""Run the bookmark organizer with the current Python interpreter."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

SCRIPTS = Path(__file__).resolve().parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

from common import PipelineConfig, build_parser


def main() -> int:
    parser = build_parser("整理 Chrome 书签")
    parser.add_argument("source", type=Path, nargs="?")
    parser.add_argument("config_file", type=Path, nargs="?", help="也可使用 --config 指定配置")
    parser.add_argument("--output", type=Path, default=os.environ.get("OUTPUT_HTML"))
    parser.add_argument("--offline", action="store_true", help="使用书签导出和已有抓取缓存，不联网")
    parser.add_argument("--clear-fetch-cache", action="store_true")
    parser.add_argument("--reset-all", action="store_true")
    parser.add_argument("--bootstrap-taxonomy", action="store_true", help="分类后生成 Agent 所需的两个文件")
    args, fetch_args = parser.parse_known_args()
    if args.offline and fetch_args:
        parser.error("--offline 无法与抓取参数同时使用")

    config_path = args.config_file or args.config
    config = PipelineConfig.load(config_path)
    source = args.source or config.paths.bookmark_file
    common_args = ["--config", str(config_path)]
    if args.log_level:
        common_args += ["--log-level", args.log_level]

    def run(script: str, *options: str) -> None:
        subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / script), *common_args, *options], check=True)

    try:
        if args.reset_all or args.clear_fetch_cache:
            mode = "--reset-all" if args.reset_all else "--clear-fetch-cache"
            run("reset_pipeline_state.py", mode, "--source", str(source))
        run("1_copy_bookmark.py", "--source", str(source))
        run("2_parse_bookmarks.py")

        if args.offline:
            with TemporaryDirectory(prefix="bookmarks-offline-") as directory:
                offline_input = Path(directory) / "offline.json"
                run("3_fetch_webpage_info.py", "--offline", "--output", str(offline_input))
                run("4_classify_bookmarks.py", "--input", str(offline_input))
        else:
            run("3_fetch_webpage_info.py", *fetch_args)
            run("4_classify_bookmarks.py")

        if args.bootstrap_taxonomy:
            run("generate_taxonomy_bootstrap.py")
        else:
            run("5_cluster_bookmarks.py")
            run("6_generate_html.py", *(["--output", str(args.output)] if args.output else []))
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
