from __future__ import annotations

import argparse
import sys
from pathlib import Path

from go_go_gazette import client, config, db
from go_go_gazette.pipeline import calendar, discover, runner
from go_go_gazette.pipeline import download as download_stage


def _add_db_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", default=str(config.DEFAULT_DB_PATH), help="SQLite DB file path")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="대한민국 전자관보 전체 수집기")
    sub = parser.add_subparsers(dest="command", required=True)

    p_calendar = sub.add_parser("calendar", help="발행일 캘린더 확보 (e_num 팩셋)")
    _add_db_arg(p_calendar)
    p_calendar.add_argument("--end-date", default=None, help="YYYYMMDD, 기본값은 오늘")
    p_calendar.add_argument("--chunk-years", type=int, default=calendar.DEFAULT_CHUNK_YEARS)

    p_discover = sub.add_parser("discover", help="일자별 목차(메타데이터) 수집")
    _add_db_arg(p_discover)
    p_discover.add_argument("--limit", type=int, default=None, help="처리할 발행일 수 제한")
    p_discover.add_argument("--start-date", default=None, help="YYYYMMDD")
    p_discover.add_argument("--end-date", default=None, help="YYYYMMDD")
    p_discover.add_argument(
        "--force",
        action="store_true",
        help="이미 목차를 수집한 날짜도 다시 확인 (당일/최근 며칠 재확인용, --start-date/--end-date와 함께 사용)",
    )

    p_download = sub.add_parser("download", help="문서 PDF 다운로드")
    _add_db_arg(p_download)
    p_download.add_argument("--pdf-dir", default=str(config.DEFAULT_PDF_DIR))
    p_download.add_argument("--category", default=None, help="예: 고시, 공고")
    p_download.add_argument("--start-date", default=None, help="YYYYMMDD")
    p_download.add_argument("--end-date", default=None, help="YYYYMMDD")
    p_download.add_argument("--limit", type=int, default=None)
    p_download.add_argument("--retries", type=int, default=config.DEFAULT_RETRIES)
    p_download.add_argument("--retry-delay", type=float, default=config.DEFAULT_BACKOFF_FACTOR)

    p_pipeline = sub.add_parser("pipeline", help="calendar+discover(+download) 연속 실행")
    _add_db_arg(p_pipeline)
    p_pipeline.add_argument("--end-date", default=None, help="캘린더 확보 종료일, 기본값은 오늘")
    p_pipeline.add_argument("--discover-limit", type=int, default=None)
    p_pipeline.add_argument("--include-download", action="store_true")
    p_pipeline.add_argument("--pdf-dir", default=str(config.DEFAULT_PDF_DIR))
    p_pipeline.add_argument("--download-category", default=None)
    p_pipeline.add_argument("--download-start-date", default=None)
    p_pipeline.add_argument("--download-end-date", default=None)
    p_pipeline.add_argument("--download-limit", type=int, default=None)

    p_status = sub.add_parser("status", help="수집 현황 요약")
    _add_db_arg(p_status)

    return parser


def _print_status(conn) -> None:
    total_issues = conn.execute("SELECT COUNT(*) c FROM issues").fetchone()["c"]
    pending_issues = conn.execute("SELECT COUNT(*) c FROM issues WHERE documents_fetched = 0").fetchone()["c"]
    total_documents = conn.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"]
    by_status = conn.execute(
        "SELECT download_status, COUNT(*) c FROM documents GROUP BY download_status"
    ).fetchall()
    latest_date = db.get_latest_issue_date(conn)
    calendar_checkpoint = db.get_checkpoint(conn, "calendar")

    print(f"issues: {total_issues} (목차 미수집 {pending_issues})")
    print(f"documents: {total_documents}")
    for row in by_status:
        print(f"  - {row['download_status']}: {row['c']}")
    print(f"최신 확보 발행일: {latest_date}")
    print(f"calendar 체크포인트: {calendar_checkpoint}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    conn = db.connect(args.db)
    db.init_db(conn)

    try:
        if args.command == "status":
            _print_status(conn)
            return 0

        with client.new_client() as http_client:
            if args.command == "calendar":
                new_issues = calendar.sync(conn, http_client, end_date=args.end_date, chunk_years=args.chunk_years)
                print(f"새 발행일 {new_issues}건 확보", file=sys.stderr)
            elif args.command == "discover":
                new_documents = discover.sync(
                    conn,
                    http_client,
                    limit=args.limit,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    force=args.force,
                )
                print(f"문서 {new_documents}건 수집", file=sys.stderr)
            elif args.command == "download":
                result = download_stage.sync(
                    conn,
                    http_client,
                    Path(args.pdf_dir),
                    category_name=args.category,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    limit=args.limit,
                    retries=args.retries,
                    backoff_factor=args.retry_delay,
                )
                print(result, file=sys.stderr)
            elif args.command == "pipeline":
                result = runner.run(
                    conn,
                    http_client,
                    end_date=args.end_date,
                    discover_limit=args.discover_limit,
                    include_download=args.include_download,
                    pdf_dir=Path(args.pdf_dir),
                    download_category=args.download_category,
                    download_start_date=args.download_start_date,
                    download_end_date=args.download_end_date,
                    download_limit=args.download_limit,
                )
                print(result, file=sys.stderr)
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
