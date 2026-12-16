"""실행 진입점.

python -m news.main build [--date 2026-11-02]   뉴스 만들기 + 웹페이지 생성
python -m news.main wait-pages                  GitHub Pages 반영 기다리기
python -m news.main send [--no-wait]            카톡 발송 (08:00 전이면 기다렸다가)
python -m news.main notify-failure              실패 알림 카톡
python -m news.main kakao-setup --code CODE     카카오 최초 연결
python -m news.main delete --targets 2026-11-01#2   지난 뉴스를 휴지통으로 (날짜 전체 또는 #번호)
python -m news.main restore --targets <휴지통 번호>  휴지통에서 복구
python -m news.main purge --targets <휴지통 번호>    휴지통에서 바로 영구 삭제
python -m news.main rebuild                     저장된 기록으로 모든 페이지 다시 만들기
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

import requests

from . import claude, config, kakao, pipeline, render
from .timewin import KST, label, today_issue_date, window_for

STATE = Path(".state")


def cmd_build(args) -> None:
    issue_date = date.fromisoformat(args.date) if args.date else today_issue_date()
    win = window_for(issue_date)
    try:
        articles, excluded = pipeline.run(win)
    except claude.ClaudeError as e:
        reason = claude.friendly(str(e).split(" — ", 1)[-1])
        STATE.mkdir(exist_ok=True)
        (STATE / "error.txt").write_text(reason, encoding="utf-8")
        kakao.summary(f"## {label(issue_date)} 뉴스 만들기 실패\n\n원인: {reason}\n\n```\n{str(e)[:1500]}\n```")
        raise
    path = render.render_day(win, articles, excluded, rebuild=False)
    render.rebuild_all()   # 월 목록·휴지통 정리, 예전 구조 옮기기까지 함께
    url = render.page_url(issue_date)
    text = kakao.compose(label(issue_date), articles)

    STATE.mkdir(exist_ok=True)
    (STATE / "today.json").write_text(json.dumps(
        {"date": issue_date.isoformat(), "url": url, "text": text}, ensure_ascii=False, indent=1), encoding="utf-8")
    (STATE / "usage.json").write_text(json.dumps(
        {"calls": claude.USAGE.calls, "totals": claude.USAGE.totals()}, ensure_ascii=False, indent=1), encoding="utf-8")

    t = claude.USAGE.totals()
    print(f"\n[완료] {path} · 기사 {len(articles)}개, 제외 {len(excluded)}개")
    print(f"[카톡 미리보기]\n{text}\n({len(text)}자)")
    print(f"[사용량] 토큰 {t['input'] + t['cache_read'] + t['cache_write']:,} 입력 / {t['output']:,} 출력, "
          f"검색 {t['searches']}회, 예상 비용 ${t['cost']:.4f}")
    kakao.summary(f"## {label(issue_date)} 오늘의 경제 3\n\n페이지: {url}\n\n"
                  f"```\n{text}\n```\n\n### 토큰 사용량\n\n{claude.USAGE.markdown()}")


def already_done(dt: date) -> str:
    """오늘 호가 이미 만들어졌으면 그 이유를, 아니면 ""를 돌려줘요 (예비 실행이 중복으로 보내지 않게)."""
    if render.data_path(dt).exists():
        return f"{dt.isoformat()} 뉴스가 이미 만들어져 있어요"
    if any(e.get("date") == dt.isoformat() for e in render.load_trash()):
        return f"{dt.isoformat()} 뉴스는 만든 뒤 휴지통으로 옮겨져 있어요"
    return ""


def auto_skip_reason(now: datetime | None = None) -> str:
    """자동 실행(예약·외부 요청)을 건너뛸 이유. 없으면 "".

    1) 허용 시간(07:00~11:59)이 아니면 건너뛰어요. GitHub 예약이 몇 시간 늦게 시작되면
       새벽 1시에 '오늘 호'를 반쪽짜리로 만들어 보내고, 정작 8시 실행은 '이미 있음'으로 건너뛰는 일이 생겨서예요.
    2) 오늘 뉴스가 이미 있으면 건너뛰어요.
    """
    now = (now or datetime.now(KST)).astimezone(KST)
    start, end = config.AUTO_RUN_HOURS
    if not (start <= now.hour < end):
        return (f"지금 {now:%H:%M}은 자동 실행 시간({start:02d}:00~{end:02d}:00)이 아니에요 "
                "(GitHub 예약이 늦게 시작된 경우)")
    return already_done(now.date())


def cmd_check_done(args) -> None:
    """예약·자동 실행 시작 전에 확인: 건너뛸 이유가 있으면 done=true (이후 단계는 건너뛰어요)."""
    import os
    reason = auto_skip_reason()
    print(f"  · {reason} → 이번 실행은 건너뛰어요" if reason else "  · 오늘 뉴스가 아직 없어요 → 만들어요")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"done={'true' if reason else 'false'}\n")


def cmd_wait_pages(args) -> None:
    state = json.loads((STATE / "today.json").read_text(encoding="utf-8"))
    url = state["url"]
    deadline = time.time() + 6 * 60
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=15, headers={"Cache-Control": "no-cache"})
            if r.status_code == 200:
                print(f"  · 페이지 반영 확인: {url}")
                return
        except requests.RequestException:
            pass
        time.sleep(15)
    print(f"  · 경고: 6분 안에 페이지가 확인되지 않았어요. 그래도 발송해요: {url}")


def cmd_send(args) -> None:
    state = json.loads((STATE / "today.json").read_text(encoding="utf-8"))
    token = kakao.access_token()
    if not args.no_wait:
        wait_until_send_time()
    kakao.send_text(token, state["text"], state["url"])
    print("  · 카톡 발송 완료")


def wait_until_send_time() -> None:
    now = datetime.now(KST)
    target = now.replace(hour=config.SEND_HOUR, minute=config.SEND_MINUTE, second=0, microsecond=0)
    wait = (target - now).total_seconds()
    if 0 < wait <= config.MAX_WAIT_MINUTES * 60:
        print(f"  · {target:%H:%M}까지 {int(wait // 60)}분 {int(wait % 60)}초 기다려요")
        time.sleep(wait)


def failure_text(day: str, reason: str = "") -> str:
    """실패 카톡 문구 (200자 이내). reason: 알아낸 원인이 있으면 넣어요."""
    head = f"[{day} 오늘의 경제 3]\n오늘 뉴스를 만들지 못했어요."
    tail = "\nGitHub Actions 탭에서 자세한 기록을 확인해 주세요."
    if reason:
        room = config.KAKAO_TEXT_LIMIT - len(head) - len(tail) - len("\n원인: ")
        head += "\n원인: " + (reason if len(reason) <= room else reason[:room - 1] + "…")
    return head + tail


def cmd_notify_failure(args) -> None:
    err = STATE / "error.txt"
    reason = err.read_text(encoding="utf-8").strip() if err.exists() else ""
    token = kakao.access_token()
    kakao.send_text(token, failure_text(label(today_issue_date()), reason), render.pages_base_url(), "페이지 열기")


def cmd_rebuild(args) -> None:
    print(f"  · 페이지 {render.rebuild_all()}개를 다시 만들었어요")


def cmd_delete(args) -> None:
    render.migrate_legacy()
    for line in render.delete_items(render.parse_targets(args.targets)):
        print(f"  · {line}")


def cmd_purge(args) -> None:
    for line in render.purge_items(render.parse_ids(args.targets)):
        print(f"  · {line}")


def cmd_restore(args) -> None:
    render.migrate_legacy()
    for line in render.restore_items(render.parse_ids(args.targets)):
        print(f"  · {line}")


def cmd_kakao_setup(args) -> None:
    kakao.setup(args.code, render.pages_base_url())


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="news")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--date", default="")
    sub.add_parser("wait-pages")
    sub.add_parser("check-done")
    s = sub.add_parser("send")
    s.add_argument("--no-wait", action="store_true")
    sub.add_parser("notify-failure")
    sub.add_parser("rebuild")
    dl = sub.add_parser("delete")
    dl.add_argument("--targets", required=True)
    rs = sub.add_parser("restore")
    rs.add_argument("--targets", required=True)
    pg = sub.add_parser("purge")
    pg.add_argument("--targets", required=True)
    k = sub.add_parser("kakao-setup")
    k.add_argument("--code", required=True)
    args = p.parse_args(argv)
    {
        "build": cmd_build, "check-done": cmd_check_done, "wait-pages": cmd_wait_pages, "send": cmd_send,
        "notify-failure": cmd_notify_failure, "kakao-setup": cmd_kakao_setup, "delete": cmd_delete, "restore": cmd_restore,
        "purge": cmd_purge,
        "rebuild": cmd_rebuild,
    }[args.cmd](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
