"""jev-radar CLI.

  collect [sources...]   fetch from every source (or the named ones)
  classify [--limit N]   run Jev over items that have no verdict yet
  orgs ...               show or edit the organization roster
  authors                judge prolific posters once: automated repost or not
  cluster                recompute cross-source clusters
  run [--days N]         collect + classify + cluster
  digest [--send]        build one prompt per company; --send posts them to ChatGPT or Gemini
  site [--out DIR] [--days N]  build a company index and static article pages
  translate [--limit N]  Japanese renderings of the site's Chinese titles (Workers AI)
  deliver-to [SITE]      show or set where --send delivers (chatgpt | gemini)
  login <site>           open a headed browser to sign a site in
  status                 last run per source
  field-news --out DIR [--now ISO]  makers' headphones and earphones, as a month-by-month page
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import dedup, store
from .paths import OUT, load_env


def _aware(text: str):
    """An ISO 8601 time with its offset."""
    from datetime import datetime
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise argparse.ArgumentTypeError("an offset is needed, as in 2026-12-14T11:20:00+09:00")
    return value


def _sent_cmd(args) -> int:
    """What went out, read back from the record rather than from the output folder.

    `out/digest/` holds one pass and is cleared before each one, so it answers
    "what is about to go" and not "what went". This reads `sent_digests`, which
    is written before the composer is typed into.
    """
    from datetime import datetime, timedelta, timezone

    cutoff = (datetime.now(timezone.utc) - timedelta(days=args.days)).isoformat(
        timespec="seconds")
    with store.connect() as conn:
        rows = list(conn.execute(
            "SELECT attempted_at, org, slug, n_items, state, url, prompt"
            " FROM sent_digests WHERE attempted_at >= ? ORDER BY attempted_at",
            (cutoff,)))
    if args.slug:
        hit = [r for r in rows if r["slug"] == args.slug]
        if not hit:
            print(f"sent: {args.slug} は直近 {args.days} 日に無い")
            return 2
        for r in hit:
            print(f"── {r['attempted_at'][:16]} {r['slug']} ({r['state']}) {r['url'] or ''}")
            print(r["prompt"] or "（本文は記録していない。この列より前に送ったもの）")
        return 0
    if args.dump:
        from pathlib import Path
        out = Path(args.dump)
        out.mkdir(parents=True, exist_ok=True)
        n = 0
        for r in rows:
            if not r["prompt"]:
                continue
            day = out / r["attempted_at"][:10]
            day.mkdir(exist_ok=True)
            (day / f"{r['slug']}.txt").write_text(r["prompt"], encoding="utf-8")
            n += 1
        print(f"sent: {n}/{len(rows)} 会話を {out} に書き出した")
        return 0
    print(f"送った会話（直近 {args.days} 日 / {len(rows)} 本）")
    kept = 0
    for r in rows:
        has = "本文あり" if r["prompt"] else "本文なし"
        kept += 1 if r["prompt"] else 0
        print(f"  {r['attempted_at'][:16]} {r['slug']:28s} {r['n_items']:3} 件 "
              f"{r['state']:9s} {has}  {r['url'] or ''}")
    print(f"本文が残っているもの {kept}/{len(rows)}。"
          f"1本読むなら --slug、全部書き出すなら --dump DIR。")
    return 0


def _orgs_cmd(args) -> int:
    from . import orgs as orgs_mod

    roster = orgs_mod.load()
    if args.orgs_cmd == "list":
        print(f"roster ({len(roster)} 社)")
        for o in roster:
            models = ", ".join(o.get("models", [])[:6])
            print(f"  {o['key']:16s} {o['label']:26s} {models}")
        return 0

    if args.orgs_cmd == "add":
        if any(o["key"] == args.key for o in roster):
            print(f"already on the roster: {args.key}")
            return 2
        roster.append({"key": args.key, "label": args.label,
                       "criteria": args.criteria or args.label,
                       "aliases": args.alias or [args.label],
                       "models": args.model})
        orgs_mod.save(roster)
        print(f"added {args.key}.")
        return 0

    if args.orgs_cmd == "remove":
        kept = [o for o in roster if o["key"] != args.key]
        if len(kept) == len(roster):
            print(f"not on the roster: {args.key}")
            return 2
        orgs_mod.save(kept)
        print(f"removed {args.key}.")
        return 0

    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="radar", description="jev-radar")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_collect = sub.add_parser("collect")
    p_collect.add_argument("sources", nargs="*")
    p_collect.add_argument("--cadence", choices=["fast", "slow", "all"], default="all")

    p_class = sub.add_parser("classify")
    p_class.add_argument("--limit", type=int, default=None)

    sub.add_parser("reprioritize",
                   help="taxonomy.priority() を変えたとき、判定し直さずに順位だけ計算し直す")

    p_orgs = sub.add_parser("orgs")
    orgs_sub = p_orgs.add_subparsers(dest="orgs_cmd", required=True)
    orgs_sub.add_parser("list")
    o_add = orgs_sub.add_parser("add")
    o_add.add_argument("key")
    o_add.add_argument("--label", required=True)
    o_add.add_argument("--criteria", default="")
    o_add.add_argument("--alias", action="append", default=[])
    o_add.add_argument("--model", action="append", default=[])
    o_rm = orgs_sub.add_parser("remove")
    o_rm.add_argument("key")

    p_cluster = sub.add_parser("cluster")

    p_run = sub.add_parser("run")
    p_run.add_argument("--days", type=int, default=3)
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("sources", nargs="*")
    p_run.add_argument("--cadence", choices=["fast", "slow", "all"], default="all")
    p_run.add_argument("--no-authors", action="store_true",
                       help="互換性のため受理（投稿者の判定は常に停止）")
    p_run.add_argument("--no-bodies", action="store_true",
                       help="本文の取得をしない")

    p_bodies = sub.add_parser(
        "bodies", help="題名しか無い投稿の本文を取りに行く（linux.do のトピック）")
    p_bodies.add_argument("--limit", type=int, default=None,
                          help="1回に取りに行く件数の上限（ソースごと。既定 80）")

    p_cov = sub.add_parser(
        "coverage", help="どのソースが読者まで届いていないかを数える（API を使わない）")
    p_cov.add_argument("--hours", type=int, default=24,
                       help="数える窓（既定 24。digest の窓と揃える）")

    p_sent = sub.add_parser(
        "sent", help="過去に送った会話の本文を読む（out/digest は毎回書き換わるので、こちらが記録）")
    p_sent.add_argument("--days", type=int, default=7, help="何日ぶん見るか（既定 7）")
    p_sent.add_argument("--slug", help="この会話の本文をそのまま出す")
    p_sent.add_argument("--dump", metavar="DIR",
                        help="この日数ぶんを1会話1ファイルで書き出す")

    p_send = sub.add_parser(
        "sendcheck", help="会話が本当にサーバに渡ったか数える（違反があれば終了コード 1）")
    p_send.add_argument("--days", type=int, default=7, help="何日ぶん見るか（既定 7）")

    p_dup = sub.add_parser(
        "dupcheck", help="送った本文の中に同じ行が無いか数える（違反があれば終了コード 1）")
    p_dup.add_argument("--days", type=int, default=7, help="何日ぶん見るか（既定 7）")

    p_digest = sub.add_parser("digest", help="分野ごとの日次まとめを作り、ChatGPT に送る")
    p_digest.add_argument("--hours", type=int, default=24)
    p_digest.add_argument("--min-items", type=int, default=1,
                          help="この件数に満たない分野は送らない")
    p_digest.add_argument("--resend", action="store_true",
                          help="一度送ったものも含める（既定は送信済みを除く）")
    p_digest.add_argument("--per-conversation", type=int, default=None,
                          help="1会話に入れる件数。超えた分は次の会話に回す（既定 40）")
    p_digest.add_argument("--max", type=int, default=None,
                          help="1回に開く会話数の上限（既定なし。"
                               "溢れた分は送信済みにせず次の回に回るが、"
                               "その間に窓が動いて期限切れになる）")
    p_digest.add_argument("--source-cap", type=int, default=None,
                          help="1回に1ソースから送る件数の上限（既定なし）")
    p_digest.add_argument("--cases", choices=("auto", "on", "off"), default="auto",
                          help="AI 活用事例の領域別の会話を含めるか。auto は日曜の午前の回だけ")
    p_digest.add_argument("--org", action="append",
                          help="この分野キーだけ（複数指定可）")
    p_digest.add_argument("--send", action="store_true",
                          help="ChatGPT か Gemini に実際に投稿する。既定は下書きを書くだけ")
    p_digest.add_argument("--to", choices=("chatgpt", "gemini"), default=None,
                          help="この回だけの送信先。既定は radar deliver-to で決めたもの")
    p_digest.add_argument("--show", action="store_true", help="ブラウザを表示して送る")
    p_digest.add_argument("--retries", type=int, default=4,
                          help="確認画面で止められたとき、待って再試行する回数")
    p_digest.add_argument("--retry-wait", type=int, default=900,
                          help="再試行までの待ち秒数")
    p_digest.add_argument("--cdp", nargs="?", const="http://127.0.0.1:9222",
                          default=None, metavar="URL",
                          help="Chrome に接続して送る（既定 http://127.0.0.1:9222）。"
                               "開いていなければ収集用プロファイルで自分で起動し、"
                               "送信後に自分で閉じる。radar 自身の Chromium からは"
                               "chatgpt.com の通信が全部 Cloudflare の確認画面で返る")

    p_site = sub.add_parser("site", help="企業別の静的サイトを生成する")
    p_site.add_argument("--out", type=Path, default=OUT / "site", metavar="DIR",
                        help="出力先（既定 out/site）")
    p_site.add_argument("--days", type=int, default=30, metavar="N",
                        help="掲載する日数（既定 30）")

    p_tr = sub.add_parser("translate", help="サイトに載る中国語の題名を日本語に訳す")
    p_tr.add_argument("--limit", type=int, default=200, metavar="N", help="今回訳す上限（既定 200）")
    p_tr.add_argument("--dry-run", action="store_true", help="対象を数えるだけで訳さない")

    p_to = sub.add_parser("deliver-to", help="--send の送信先を見る・変える")
    p_to.add_argument("site", nargs="?", choices=("chatgpt", "gemini"))

    p_login = sub.add_parser("login")
    p_login.add_argument("site")

    p_auth = sub.add_parser(
        "authors", help="投稿の多い投稿者が自動再投稿かを1人1回だけ判定する")
    p_auth.add_argument("--min-items", type=int, default=None,
                        help="この件数以上通っている投稿者に聞く（既定 10）")
    p_auth.add_argument("--recheck", action="store_true",
                        help="判定済みの投稿者にも聞き直す")

    sub.add_parser("status")

    p_cost = sub.add_parser("cost", help="Jev の料金の内訳（記録を読むだけで Jev は呼ばない）")
    p_cost.add_argument("--since", help="JST の日付 YYYY-MM-DD から")
    p_cost.add_argument("--until", help="JST の日付 YYYY-MM-DD まで")
    p_cost.add_argument("--split", help="この日付の前後で1日あたりを比べる")
    p_cost.add_argument("--top", type=int, default=20)
    p_cost.add_argument("--archive", action="store_true",
                        help="1時間ごとの集計を state/jev-cost-hourly.json に残すだけ")
    p_cost.add_argument("--waste", action="store_true",
                        help="払った分が読者に届いたか、届かなかったならなぜかを分ける（既定は直近2日）")

    p_disc = sub.add_parser("discover", help="順位表・ChatGPT・収集データでの言及回数から未追跡の組織を探し、公式フィードを足す（Jev は呼ばない）")
    p_disc.add_argument("--dry-run", action="store_true", help="探して報告するだけで名簿を書き換えない")
    p_disc.add_argument("--force", action="store_true", help="前回から6日経っていなくても走らせる")
    p_disc.add_argument("--no-gpt", action="store_true", help="ChatGPT に聞かない")
    p_disc.add_argument("--send", action="store_true", help="追加したものを ChatGPT の会話で報告する")
    p_disc.add_argument("--remove", nargs="+", metavar="NAME",
                        help="自動で足したソースを外し、今後も候補にしない")
    p_disc.add_argument("--replay", help="保存済みの ChatGPT の返答（out/discover/*-gpt.txt）を聞き直さずに使う")
    p_disc.add_argument("--max", type=int, help="今回足す上限（既定 10）")

    p_fn = sub.add_parser("field-news", help="メーカーのサイトからヘッドホン・イヤホンを読み、月ごとのページにする")
    p_fn.add_argument("--out", type=Path, default=OUT / "field-news", metavar="DIR",
                      help="出力先（既定 out/field-news）")
    p_fn.add_argument("--now", type=_aware, metavar="ISO",
                      help="時計の代わりに使う時刻（ISO 8601、オフセット付き）")
    p_fn.add_argument("--guide", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "site":
        import os
        from . import engineering, site
        if os.environ.get("GITHUB_ACTIONS") == "true":
            try:
                engineering.refresh()
            except (OSError, ValueError) as error:
                print(f"技術レーダーの更新を見送り、前回結果で公開: {type(error).__name__}", file=sys.stderr)
        try:
            stats = site.build(args.out, args.days)
        except (OverflowError, ValueError) as exc:
            p_site.error(str(exc))
        print(f"サイトを生成しました（{stats['companies']}社、{stats['items']}件、"
              f"その他 {stats['other']}件） {args.out}")
        return 0

    load_env()
    store.init()

    if args.cmd == "collect":
        from .collect import collect
        collect(args.sources or None, args.cadence)
        return 0

    if args.cmd == "authors":
        print("投稿者の自動判定は停止中です（API 呼び出しなし）")
        return 0

    if args.cmd == "bodies":
        from . import bodies as bodies_mod
        from .lock import profile_busy
        # linux.do is read with the browser profile, which the scheduled
        # collection also uses.
        with profile_busy() as got:
            if not got:
                print("  収集が長く続いているので待たずに始める")
            bodies_mod.fill(args.limit or bodies_mod.MAX_PER_RUN)
        return 0

    if args.cmd == "sent":
        return _sent_cmd(args)

    if args.cmd == "sendcheck":
        from . import sendcheck
        return 1 if sendcheck.check(args.days) else 0

    if args.cmd == "dupcheck":
        from . import duplicates
        # Nonzero on a violation, so this can gate anything that wants gating.
        return 1 if duplicates.check(args.days) else 0

    if args.cmd == "coverage":
        from . import coverage
        return 0 if not coverage.report(args.hours) else 0

    if args.cmd == "classify":
        from .classify import classify
        classify(args.limit)
        return 0

    if args.cmd == "reprioritize":
        from .classify import reprioritize
        reprioritize()
        return 0

    if args.cmd == "orgs":
        return _orgs_cmd(args)

    if args.cmd == "cluster":
        print(dedup.recluster())
        return 0

    if args.cmd == "digest":
        from . import digest as digest_mod
        if args.send and not args.resend:
            wide = digest_mod.catch_up_hours(args.hours)
            if wide > args.hours:
                print(f"digest: 前回の配信から時間が空いたので、窓を {args.hours} → {wide} 時間に広げる")
                args.hours = wide
        items = digest_mod.build(
            args.hours, resend=args.resend,
            per_conversation=(args.per_conversation or digest_mod.PER_ORG_CAP),
            source_cap=(digest_mod.SOURCE_CAP if args.source_cap is None
                        else (args.source_cap or None)),
            cases={"auto": None, "on": True, "off": False}[args.cases])
        if args.org:
            items = [d for d in items if d["org"] in set(args.org)]
        items = [d for d in items if d["n"] >= args.min_items]
        # Last, so the cap counts what is actually about to be sent rather than
        # what the build produced before --org and --min-items took their cut.
        items = digest_mod.cap(
            items, digest_mod.MAX_CONVERSATIONS if args.max is None
            else (args.max or None))
        if not items:
            print(f"digest: 直近 {args.hours} 時間に送る更新なし")
            return 0
        out_dir = OUT / "digest"
        out_dir.mkdir(parents=True, exist_ok=True)
        # Cleared first. The file name is the slug, and the slug changes with the
        # number of parts and with which companies appear, so a pass that writes
        # `alibaba-1.txt` leaves last pass's `alibaba.txt` sitting beside it -
        # and the two hold the same items. 124 title collisions across the
        # folder, every one of them a stale file rather than a repeat send. The
        # folder is what a person reads to check what went out, so it has to
        # hold one pass and nothing else.
        for stale in out_dir.glob("*.txt"):
            stale.unlink()
        for d in items:
            (out_dir / f"{d['slug']}.txt").write_text(d["prompt"], encoding="utf-8")
        total = sum(d["n"] for d in items)
        print(f"digest: {len(items)} 会話 / {total} 件 -> {out_dir}")
        for d in items:
            print(f"  {d['label']:24} {d['n']:3} 件  top={d['top']}")
        if not args.send:
            print("送るときは --send。")
            return 0
        from . import chatgpt
        to = args.to or chatgpt.target()
        print(f"== send == {len(items)} 会話を1分野1会話で {to} に投稿する")
        # Recorded the moment a conversation is accepted, not when the batch
        # ends. An item is written only if the conversation carrying it went
        # through, so a refused one comes back next time - and a send that dies
        # at conversation 20 of 25 keeps the 20. The batch runs one to five
        # minutes apart, so it is hours long and it will be interrupted.
        by_slug = {d.get("slug", d["org"]): d for d in items}
        marked = 0

        def say(kind: str, r: dict) -> None:
            nonlocal marked
            mark = {"sent": "送信", "failed": "失敗", "waiting": "待機"}[kind]
            # Taken by the server, but the reply had not appeared inside the
            # wait. Said out loud because it used to be reported as a failure
            # and then sent again on the next pass.
            if kind == "sent" and r.get("reply") == "no_reply":
                mark = "送信(返答待ち)"
            print(f"  {r['label']:24} {mark} "
                  f"{r.get('url') or r.get('error', '')} ({r['seconds']}s)", flush=True)
            if kind != "sent":
                return
            d = by_slug.get(r.get("slug", r["org"]))
            if d:
                marked += store.mark_delivered(
                    [i for s_ in d["stories"] for i in s_["member_ids"]],
                    d["org"], r.get("url"))

        # Delivery opens Chrome on the collecting profile, so it takes the same
        # lock the scheduled runs take. Without it the hourly task cannot see
        # the send and starts anyway; nine hourly runs reported `auth_required`
        # during one 7.5-hour delivery.
        from .lock import profile_busy
        with profile_busy() as got:
            if not got:
                print("  収集が長く続いているので待たずに送る"
                      "（プロファイルの取り合いになる可能性あり）")
            rows = chatgpt.deliver(items, on_event=say, headless=not args.show,
                                   retries=args.retries, retry_wait_s=args.retry_wait,
                                   cdp=args.cdp, resend=args.resend, to=to)
        # Same write again for anything the callback did not see; the table
        # ignores a second insert of the same item.
        for r in rows:
            if not r["ok"]:
                continue
            d = by_slug.get(r.get("slug", r["org"]))
            if d:
                marked += store.mark_delivered(
                    [i for s_ in d["stories"] for i in s_["member_ids"]],
                    d["org"], r.get("url"))
        ok = sum(1 for r in rows if r["ok"])
        if marked:
            print(f"送信済みに記録 {marked} 件（次回は送らない）")
        print(f"送信 {ok}/{len(items)} 社")
        # Recorded like any collection, so an unattended run that failed to
        # deliver says so where the dashboard can show it. A log nobody opens is
        # not a report.
        bad = next((r.get("error", "") for r in rows if not r["ok"]), None)
        store.record_run(to, "ok" if ok == len(items) else
                         ("empty" if ok else "error"),
                         fetched=len(items), new_items=ok, detail=bad)
        # Right after the send, on the text that was just recorded. A duplicate
        # is cheapest to see the moment it goes out, and the check costs nothing
        # - it reads the database. It reports; it does not change the exit code,
        # because the send itself either worked or did not and that is what the
        # scheduler reads. `radar dupcheck` is the gate.
        # Before the duplicate check, because it asks the prior question: a
        # conversation that never reached the server cannot have arrived twice,
        # and its record would make the duplicate check report on nothing.
        print("== sendcheck ==")
        from . import sendcheck
        sendcheck.check()
        print("== dupcheck ==")
        from . import duplicates
        duplicates.check()
        return 0 if ok == len(items) else 1

    if args.cmd == "run":
        from .classify import classify
        from .collect import collect
        from .lock import profile_busy
        print("== collect ==")
        # Collecting is the one step that opens the browser, and until now it
        # was the one step with no lock of its own: it relied on `run-radar.ps1`
        # holding the mutex around the whole script. That made the lock mean two
        # things at once, and a child process could not tell its own parent from
        # a stranger. So the profile is locked here, by the process that opens
        # it, and the PowerShell guard is left to mean only "one run at a time".
        # A lock we could not get means a browser really is on the profile - a
        # delivery, most likely, which runs half an hour. Opening a second one
        # would hand back blank pages that answer 200, so collecting is skipped
        # and the rest of the pass goes on: classifying, rendering and the digest
        # need no browser, and the next hour collects what this one did not. The
        # alternative, failing the whole run, is what cost the delivery on the
        # night of 2026-09-27.
        # Since 2026-09-30 run-radar.ps1 releases the run lock before the
        # digest, so an hourly pass can start while a delivery holds the
        # profile for hours. It then collects everything that needs no browser
        # (the APIs, the feeds) instead of nothing: on 2026-09-30
        # nine hourly passes collected nothing behind one nine-hour delivery.
        # A minute's wait is enough to tell a delivery from a short overlap.
        with profile_busy(wait_ms=60_000) as got:
            if not got:
                print("  プロファイルが空かないので、ブラウザを使わないソースだけ集める")
            collect(args.sources or None, args.cadence, browser=got)
        print("== classify ==")
        # linux.do is judged on the morning pass only (owner,
        # 2026-09-30). On 9/29 linux.do alone was $0.30 of the day's $0.77.
        # The hourly passes collect them and leave them unjudged.
        from .store import DAILY_JUDGE
        defer = DAILY_JUDGE if args.cadence == "fast" else ()
        if defer:
            print(f"  {', '.join(defer)} は朝の回でまとめて判定する")
        classify(args.limit, defer)
        if not args.no_bodies:
            # After the first pass, not before: which pages are worth loading is
            # decided by the verdict the item already has. Filling a body drops
            # that verdict, so the second call re-judges exactly the items that
            # just gained one.
            print("== bodies ==")
            from . import bodies as bodies_mod
            with profile_busy(wait_ms=60_000) as got:
                filled = bodies_mod.fill(browser=got).values()
            if any(v["filled"] for v in filled):
                classify(args.limit, defer)
        print("== cluster ==")
        print(dedup.recluster())
        # The Jev same-story link ran here until 2026-09-29, when the owner
        # took it out. It had become the largest single cost: 35% of that
        # day's Jev tokens, $0.041 in the 19:00 run alone. What it bought was
        # about 13 pairs a week where both halves reached a digest. Exact-key
        # clustering above (arXiv id, URL, post id, title) is free and stays.
        # The dashboard render stood here until 2026-09-29. It was removed at
        # the owner's word ("ダッシュボードを私は全く見てない"): what arrives is
        # the digest. `radar coverage` still counts what reaches it.
        # Last and free, next to coverage: coverage asks whether every source
        # reaches the reader, this asks whether any of it reaches them twice.
        print("== sendcheck ==")
        from . import sendcheck
        sendcheck.check()
        print("== dupcheck ==")
        from . import duplicates
        duplicates.check()
        return 0

    if args.cmd == "field-news":
        from . import field_news
        if args.guide:
            print(field_news.guide())
            return 0
        return field_news.run(args.out, args.now)

    if args.cmd == "translate":
        from . import translate
        translate.run(limit=args.limit, dry_run=args.dry_run)
        return 0

    if args.cmd == "deliver-to":
        from . import chatgpt
        if args.site:
            chatgpt.set_target(args.site)
        print(f"送信先: {chatgpt.target()}")
        return 0

    if args.cmd == "login":
        from .sources.browser import EXTRA_LOGINS, SITES, login
        known = list(SITES) + list(EXTRA_LOGINS)
        if args.site not in known:
            print(f"unknown site: {args.site}. known: {', '.join(known)}")
            return 2
        login(args.site)
        return 0

    if args.cmd == "status":
        runs = store.latest_run_per_source()
        from .collect import ALL_SOURCES
        for s in ALL_SOURCES:
            r = runs.get(s.name)
            if not r:
                print(f"{s.name:15s} never run")
                continue
            detail = f"  {r['detail'][:90]}" if r["detail"] else ""
            print(f"{s.name:15s} {r['status']:14s} fetched={r['fetched']:4d} "
                  f"new={r['new_items']:4d}  {r['started_at']}{detail}")
        return 0

    if args.cmd == "cost":
        from . import jev_cost
        if args.archive:
            days = jev_cost.archive(jev_cost.load_events())
            print(f"jev cost archive: {days} hour(s) saved")
        elif args.waste:
            from . import jev_waste
            jev_waste.report(args.since, args.until, args.top)
        else:
            jev_cost.report(args.since, args.until, args.split, args.top)
        return 0

    if args.cmd == "discover":
        from . import discover
        if args.remove:
            gone = discover.remove(args.remove)
            print("discover: 外した: " + (", ".join(f"{g['org']} ({g['url']})" for g in gone) or "なし"))
            return 0
        discover.run(dry_run=args.dry_run, force=args.force, use_gpt=not args.no_gpt,
                     send=args.send, replay=args.replay, max_add=args.max or discover.MAX_ADD)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
