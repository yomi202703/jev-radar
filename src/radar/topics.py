"""Which subject an item is delivered under. Replaced the company axis on 2026-09-28.

The company split was too coarse to read: a conversation headed "Anthropic"
held a model release, a Claude Code workflow post, a coding-agent incident and
a paper that merely used Claude, and everything no rostered company stood
behind - 392 of 815 gate-passing items in one measured day, universities and
individuals - was not sent at all.

The list is `src/radar/tables/taxonomy_topics.json`, the instruction
`src/radar/tables/taxonomy_topics_instructions.txt`. Both came out of five rounds of the
same loop on 2026-09-28: Jev judged two days (9/25, 9/26), ChatGPT graded a
fresh random 80 of them against the list, and its critique became the next
list. Graded accuracy of the final one-pass form was 70/80 in round 4 and 70/80
again on a different sample in round 5. Two alternatives lost on the same
samples and are not used:

- parent group first, then a leaf (53/80): once a parent is picked, "this is
  not frontier AI at all" is no longer an option, so specialist papers were
  filed confidently under whatever parent their vocabulary suggested.
- a separate in/out gate first (43/80, then 62/80 after a rewrite): it threw
  away medical AI and robotics papers and first-hand posts the list exists for.

`interaction_design` was added afterwards for UI/UX and was not in the graded
rounds. On 9/25 it took 17 items, mostly human-AI interaction papers.

`other_research` and `drop` are judged like any other topic and never sent.

UI/UX has a second way in. The reading gate asks whether an item is about AI
research or engineering, and the owner wants UI/UX whether or not AI is in it
("ui/uxはaiなしのものでも拾ってok", 2026-09-28). Changing that question would
re-judge the whole corpus, so the gate stays and the items it turned away get a
narrower look instead (`judge_ux`): the ones from a design source, or whose text
names a design subject (`UX_WORDS`), are asked one yes/no, and a yes files them
under `interaction_design` directly. Measured on 9/24-9/27, 22-54 a day of the
~2,500 gate-failing non-noise items matched the words.

Only items that passed the reading gate and are recent enough to be sent are
asked. The backlog is not: it would never be delivered, so its answer buys
nothing.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from . import events, store, taxonomy
from .collect import ITEM_SOURCES
from .paths import CONFIG, load_env

CONCURRENCY = 16
# Posts whose subject is agents are not sent, on every route. First only
# harnesses (Claude Code, Codex and the like: "ハーネス系が価値がないソース",
# 2026-10-07), then the same day agents as a whole ("Agent関連の話題もいらない
# ... ちょっと弱い"). Cut by what the item is about, not by the subject
# taxonomy: its six agent topics missed the agent posts that arrive as a
# company's own post or as a case. Asked alongside each route's own question,
# so it adds a few hundred tokens to a call, not a call.
#
# The harness question is kept beside the wider one. Asked alone, the wider
# question scored harness usage below the line: of 66 items the harness
# question caught on 2026-10-07, 17 fell under 0.5 on it ("Getting started with
# Claude Code mods" 0.69 -> 0.46), and about ten of those were plainly harness
# talk. Either answer at the floor keeps an item out.
HARNESS_TOPIC = "harness"
HARNESS_INSTRUCTIONS = (
    "この項目の主題は、エージェントのハーネスそのものである。ハーネスとは、モデルの周りで"
    "プロンプト・ツール・文脈・ループを組み立てて動かす層のことで、Claude Code、Codex、Cursor、"
    "OpenCode、pi、DeepSeek Harness のようなコーディングエージェントやエージェント実行基盤が当たる。"
    "その発表・リリースノート・使い方や設定・比較や乗り換えの相談・自作のハーネスやプラグインの紹介・"
    "ハーネスの設計や工夫や最適化の話がこれに当たる。"
    "ハーネスという語やエージェント製品の名前が出てくるだけで、主題がモデルの発表、ベンチマークの結果、"
    "エージェントの事故やセキュリティ、ほかの分野の話であるものは当たらない。")
AGENT_TOPIC = "agent"
AGENT_INSTRUCTIONS = (
    "この項目の主題は AI エージェントそのものである。エージェントとは、モデルにツールを持たせ、"
    "何手順もの仕事を自分で進めさせる仕組みのことである。"
    "エージェントの製品・実行基盤・フレームワークの発表やリリースノート"
    "（Claude Code、Codex、Cursor のようなコーディングエージェントやそのハーネスを含む）、"
    "エージェントの作り方や設計（ハーネス、記憶、計画、マルチエージェント、MCP やツール接続、画面操作）、"
    "エージェントを作った・導入した事例、エージェントの評価方法やベンチマーク、"
    "エージェントに買い物や取引をさせる話がこれに当たる。"
    "エージェントという語や製品名が出てくるだけで、主題がモデルの発表、エージェントの事故やセキュリティ、"
    "ほかの分野の研究であるものは当たらない。")
AGENT_FLOOR = 0.5

# "I tried X with AI" posts are not sent either ("AI使って～～やってみた！系の
# やつはいらない", 2026-10-07). Asked on the subject, UI/UX and company routes
# in the same call as the agent question; not on the case route, which exists
# to carry organisations putting AI to work and the owner kept it.
TRYOUT_TOPIC = "tryout"
TRYOUT_INSTRUCTIONS = (
    "この項目は、個人やチームが AI を使って何かを作ってみた・試してみた・やらせてみたという"
    "体験記や作品紹介である。「AI で〇〇を作った」「〇〇を AI にやらせてみた」"
    "「AI で作ったツールを公開した」のように、作ったものや試した感想が中心のものが当たる。"
    "新しい手法・研究成果・技術的な設計の詳細や実測による検証が中心のもの、"
    "組織が業務に AI を本番導入した事例、製品やモデルの発表は当たらない。")
TRYOUT_FLOOR = 0.5
# Filed ahead of every route's own topic, and not sent even as a company's own
# post (digest._key_for).
#
# Both lifted on 2026-10-31 (owner: "１，２については除外やめようと思う"). The
# agent, harness and try-it questions are still asked and their scores stored -
# dropping them would change `version()` and send every item back to Jev - but
# they no longer decide the topic: an item goes where its route's own question
# puts it. The UI/UX and model-release subjects, and other_research, are sent
# like any other. `drop` stays: on the subject route it is where usage tips go
# (owner, 2026-09-28), and on the company and case routes it is the "no" of
# their own question.
NEVER_SENT: tuple[str, ...] = ()
# UI/UX and model releases are not sent either (owner, 2026-10-07): UI/UX was
# dropped as more than could be read, and "新しいモデルがでたかどうか…どうせ
# Twitterで見える". Still filed, so the subject route keeps them out of the
# subjects they would otherwise be mistaken for.
DROPPED_SUBJECTS: tuple[str, ...] = ()
NOT_SENT = ("drop", *NEVER_SENT, *DROPPED_SUBJECTS)
# Sources the reading gate does not bind, and that skip the subject question
# too: what a company publishes about its own work is not noise, and it is sent
# as that company's own conversation rather than spread over subjects. Measured
# 2026-09-29 on 199 org_blogs items: of the 42 the gate failed, 6 were real AI
# posts - xAI's Grok 4.7 launch among them, at noise 0.72 - and most of the rest
# were index pages (staff, topics, careers). So the one thing asked of them is
# whether the page is a post at all (`judge_org`). One conversation per company
# because its posts relate to each other; ten unrelated ones in one conversation
# weaken what ChatGPT writes back (owner, 2026-09-29). The gate verdict is still
# asked: linking and ordering use it.
GATE_EXEMPT = ("org_blogs",)
ORG_TOPIC = "company"
ORG_INSTRUCTIONS = (
    "この項目は、その組織が出した個別の記事・発表・論文紹介・リリースノートそのものである。"
    "記事の一覧、カテゴリやタグのページ、人物や研究者の紹介、採用情報、会社概要、"
    "製品の固定の紹介ページのような、サイト内を案内するためのページは当たらない。"
    "役員や幹部の就任・任命、受賞やランキング入り、イベント・展示ブース・ライブ配信・カンファレンスの"
    "告知や参加報告、地域への投資や寄付・社会貢献活動、ユーザー作品やおすすめ作品の紹介も当たらない。"
    "内容が AI に関係するかどうか、重要かどうかは問わない。")
ORG_FLOOR = 0.5
# Not part of version(): changing it re-asks company posts only (judge_org),
# through the tag stored with each answer. People, awards, events and community
# posts were added on 2026-10-07 at the owner's word, after a 72-hour inventory
# showed Agility's CEO pick, d-Matrix's award, Mila's appointments, DeNA's
# conference booth and Amazon's Connecticut investment going out.


def org_version() -> str:
    return "o1." + hashlib.sha1(ORG_INSTRUCTIONS.encode("utf-8")).hexdigest()[:8]

# Software companies whose posts are mostly not about AI, or are marketing:
# product updates unrelated to AI, visions for executives, report and event
# promotion, repos. Their AI posts are rarely new either - the owner on
# Salesforce: "たいてい他企業の二番煎じ…過去あるものの再発名" (2026-10-07). Their
# posts are also asked whether they carry something new and technical, and
# only a yes is sent. Systems work counts as well as AI: the owner follows
# inference engines and GPUs closely and wanted Datadog's distributed
# DataFusion post (2026-10-07), which an AI-only question dropped at 0.37.
# Cloudflare and Palantir are left out: the owner follows them.
SAAS_ORGS = ("Salesforce", "Databricks", "Datadog", "Elastic", "MongoDB", "Snowflake",
             "Oracle", "Workday", "ServiceNow", "Atlassian", "Adobe", "GitLab", "Writer")
SAAS_INSTRUCTIONS = (
    "この記事は、他社の技術者や研究者にとって新しく参考になる技術的な中身を持つ。"
    "AI、または推論エンジン・GPU やアクセラレータ・分散処理・データベースやクエリエンジン・"
    "データ基盤・性能最適化のようなシステム技術について、新しい研究成果、作り方や設計の詳細、"
    "実測した数字、失敗や障害の分析が書かれているものが当たる。"
    "自社の製品や機能の宣伝・発表、顧客向けの案内や設定手順、経営者向けのビジョンや提言、"
    "イベントや調査レポートの宣伝、すでに他社が出したものや既知の手法を名前を変えて出し直したもの、"
    "技術的な中身のない機能更新、AI を使って何かを作ってみた・試してみたという体験記は当たらない。")
# 0.4, not 0.5: at 0.5 systems posts the owner wants were dropped -
# Databricks NEAREST BY 0.47, Snowflake Adaptive Warehouses 0.44 (2026-10-07).
SAAS_FLOOR = 0.4


def saas_version() -> str:
    """Asked of SAAS_ORGS posts only, so it is versioned on its own: a change
    here re-asks those posts, not every recent item."""
    blob = SAAS_INSTRUCTIONS + "|" + ",".join(sorted(SAAS_ORGS))
    return "s1." + hashlib.sha1(blob.encode("utf-8")).hexdigest()[:8]

# Sources that exist to carry case studies of AI put to work (feeds.fetch_cases).
# Like the company blogs they skip the reading gate and the subject question; they
# are asked which domain the case is in, and a feed that mixes cases with other
# posts is first asked whether this one is a case. Sent weekly, one conversation
# per domain (digest.CASE_WEEKDAY), because at 5-7 a day spread over a dozen
# domains a daily pass would open conversations of one item each.
CASE_SOURCES = ("cases",)
# Venues that are case collections by construction and skip the case question.
CASE_PURE_VENUES = ("ZenML LLMOps Database",)
CASE_PREFIX = "case:"
CASE_INSTRUCTIONS = (
    "この項目は、具体的な組織（企業・病院・行政機関・学校など）が AI を自分たちの業務や製品に"
    "実際に使った事例を、その組織の側から伝えている。何のために、どう作り・運用し、"
    "何が変わったかの少なくとも一部が書かれているものが当たる。"
    "製品やサービスの発表、機能の紹介、一般的な手引きやチュートリアル、"
    "業界動向や意見、AI と関係しない技術の話は当たらない。")
CASE_FLOOR = 0.5
CASE_DOMAINS = {
    "legal": "法務・契約・知財",
    "finance": "金融・保険・会計",
    "healthcare": "医療・介護・創薬・生命科学",
    "manufacturing": "製造・工場・設備・自動車",
    "logistics_retail": "物流・小売・EC",
    "internet": "旅行・移動・SNS・マーケットプレイスなどネットサービスの自社運営",
    "media": "メディア・映像・音楽・ゲーム・出版",
    "education": "教育・学習",
    "government": "行政・公共・防衛",
    "support": "カスタマーサポート・コールセンター",
    "sales_marketing": "営業・マーケティング・広告",
    "backoffice": "人事・経理・社内業務・社内の知識検索",
    "software": "ソフトウェア開発・IT運用・データ基盤そのもの",
    "physical": "農業・建設・不動産・エネルギー・通信",
    "science": "科学研究の現場",
}
# Wide enough for the longest digest window (DAILY_HOURS is 36) plus a pass that
# runs late. Older items are not asked about.
RECENT_HOURS = 72

UX_TOPIC = "interaction_design"
# Sources that are about design whatever the item says; the words below are for
# everything else. Deliberately loose: a false hit costs one short question.
UX_SOURCES = ("ux_blogs",)
UX_WORDS = re.compile(
    r"(?i)(\bUI\b|\bUX\b|user experience|user interface|interaction design|usability|"
    r"design system|figma|framer|prototyp|wirefram|accessibility|a11y|typograph|"
    r"\bHCI\b|human-computer|cs\.HC|デザイン|ユーザビリティ|ユーザー体験|アクセシビリティ|"
    r"设计|交互|用户体验)")
UX_INSTRUCTIONS = (
    "この項目は UI/UX デザインの実務か研究についての具体的な中身を持つ。"
    "画面やインタラクションの設計、ユーザー調査、ユーザビリティ、アクセシビリティ、"
    "デザインシステム、デザインツールの使い方や比較、HCI 研究がこれに当たる。AI が関係するかどうかは問わない。"
    "「デザイン」という語が建築・服飾・ゲームの企画・芸能など画面の設計と無関係な意味で使われているもの、"
    "UI という語が出てくるだけで設計の話をしていないものは当たらない。")
UX_FLOOR = 0.5

LABELS_JA = {
    "unclassified": "AIニュース（分野分類なし）",
    "case:general": "事例：全般",
    "agent_control": "エージェントの制御・信頼性",
    "agent_memory": "エージェントの記憶・文脈",
    "agent_orchestration": "エージェントの構成・連携",
    "tool_connect": "MCP・ツール接続",
    "computer_use": "画面操作エージェント",
    "software_dev": "AIとソフトウェア開発",
    "agent_economy": "エージェントと経済活動",
    "model_news": "モデルの発表・更新",
    "model_comparison": "モデルの比較・実測",
    "decision_models": "判定モデル（Jev・System 1）",
    "inference_systems": "推論基盤・ローカル実行",
    "model_efficiency": "モデルの軽量化",
    "training_methods": "学習手法",
    "reasoning": "推論・思考",
    "architecture": "モデル構造",
    "benchmarks": "ベンチマーク",
    "evaluation_methods": "評価方法",
    "interpretability": "解釈可能性",
    "multimodal_understanding": "マルチモーダル理解",
    "media_generation": "画像・動画・音声の生成",
    "robotics": "ロボティクス",
    "spatial_world_models": "空間理解・世界モデル",
    "safety_security": "安全性・セキュリティ",
    "policy": "政策・規制",
    "industry": "業界・企業動向",
    "society": "社会への影響",
    "interaction_design": "UI/UX・人とAIのインタラクション",
    "health_bio": "医療・生命科学",
    "science_math": "科学・数学",
    "made_with_ai": "AIで作ったもの",
    "company": "企業・組織の発表",
    **{CASE_PREFIX + k: f"事例：{v}" for k, v in CASE_DOMAINS.items()},
    "other_research": "対象外の研究",
    "drop": "対象外",
    HARNESS_TOPIC: "エージェントのハーネス（送らない）",
    AGENT_TOPIC: "AI エージェント（送らない）",
    TRYOUT_TOPIC: "AI でやってみた（送らない）",
}


def load() -> tuple[dict[str, str], str]:
    with open(CONFIG / "taxonomy_topics.json", encoding="utf-8") as f:
        topics = json.load(f)
    instruction = (CONFIG / "taxonomy_topics_instructions.txt").read_text(encoding="utf-8")
    return topics, instruction


def _agent_questions() -> dict:
    from typesafe_sdk import Noul

    return {"agent": Noul(instructions=AGENT_INSTRUCTIONS),
            "harness": Noul(instructions=HARNESS_INSTRUCTIONS)}


def _agent(resp) -> tuple[float, float]:
    """The higher of the agent and harness answers, and the harness answer."""
    a = round(float(resp.answers["agent"].noul), 3)
    h = round(float(resp.answers["harness"].noul), 3)
    return max(a, h), h


def _tryout(resp) -> float:
    return round(float(resp.answers["tryout"].noul), 3)


def version() -> str:
    topics, instruction = load()
    blob = json.dumps([topics, instruction], ensure_ascii=False, sort_keys=True)
    # Not part of the hash before 2026-10-07; folding it in re-asks every
    # recent item once, which is how the agent question reaches them.
    blob += (AGENT_INSTRUCTIONS + HARNESS_INSTRUCTIONS
             + TRYOUT_INSTRUCTIONS)
    return "t1." + hashlib.sha1(blob.encode("utf-8")).hexdigest()[:10]


def _unjudged(ver: str, limit: int | None) -> list[sqlite3.Row]:
    since = (datetime.now(timezone.utc) - timedelta(hours=RECENT_HOURS)).isoformat(
        timespec="seconds")
    q = f"""SELECT i.* FROM items i
           JOIN verdicts v ON v.item_id = i.id AND v.taxonomy = ?
           LEFT JOIN topic_verdicts t ON t.item_id = i.id
           WHERE v.relevance >= ? AND v.noise <= ?
             AND i.source IN ({','.join('?' * len(ITEM_SOURCES))})
             AND i.source NOT IN ({','.join('?' * len(GATE_EXEMPT + CASE_SOURCES))})
             AND (i.fetched_at >= ? OR i.posted_at >= ?)
             AND (t.item_id IS NULL OR t.version != ?)
             AND NOT EXISTS (SELECT 1 FROM author_verdicts a
                              WHERE a.author = i.author AND a.source = i.source
                                AND a.automated >= ?)
           ORDER BY v.priority DESC"""
    args: list = [taxonomy.VERSION, 0.30, 0.70, *ITEM_SOURCES, *GATE_EXEMPT, *CASE_SOURCES,
                  since, since, ver, store.AUTOMATED_FLOOR]
    if limit:
        q += " LIMIT ?"
        args.append(limit)
    with store.connect() as conn:
        return list(conn.execute(q, args))


def _ux_candidates(ver: str) -> list[sqlite3.Row]:
    """Recent items the reading gate turned away that may still be UI/UX."""
    since = (datetime.now(timezone.utc) - timedelta(hours=RECENT_HOURS)).isoformat(
        timespec="seconds")
    q = f"""SELECT i.* FROM items i
           JOIN verdicts v ON v.item_id = i.id AND v.taxonomy = ?
           LEFT JOIN topic_verdicts t ON t.item_id = i.id
           WHERE v.relevance < ? AND v.noise <= ?
             AND i.source IN ({','.join('?' * len(ITEM_SOURCES))})
             AND i.source NOT IN ({','.join('?' * len(GATE_EXEMPT + CASE_SOURCES))})
             AND (i.fetched_at >= ? OR i.posted_at >= ?)
             AND (t.item_id IS NULL OR t.version != ?)
             AND NOT EXISTS (SELECT 1 FROM author_verdicts a
                              WHERE a.author = i.author AND a.source = i.source
                                AND a.automated >= ?)"""
    with store.connect() as conn:
        rows = list(conn.execute(q, [taxonomy.VERSION, 0.30, 0.70, *ITEM_SOURCES,
                                     *GATE_EXEMPT, *CASE_SOURCES, since, since, ver,
                                     store.AUTOMATED_FLOOR]))
    out = []
    for r in rows:
        text = f"{r['title'] or ''} {(r['body'] or '')[:1600]}"
        if r["source"] in UX_SOURCES or UX_WORDS.search(text):
            out.append(r)
    return out


def judge_ux() -> dict:
    """One yes/no for the UI/UX items the reading gate did not let through.

    A no is stored too, as `drop` at this version, so it is not asked again.
    """
    from typesafe_sdk import AsyncTypeSafeClient, Noul, TypeSafeError
    from .classify import _row_to_item

    load_env()
    store.init()
    ver = version()
    stats = {"judged": 0, "failed": 0, "yes": 0, "input_tokens": 0}
    rows = _ux_candidates(ver)
    if not rows:
        print("topics/ux: nothing to judge")
        return stats
    print(f"topics/ux: {len(rows)} item(s) outside the reading gate look like UI/UX")
    question = {"ux": Noul(instructions=UX_INSTRUCTIONS), **_agent_questions(),
                "tryout": Noul(instructions=TRYOUT_INSTRUCTIONS)}

    async def one(client, sem, row: sqlite3.Row) -> None:
        item = _row_to_item(row)
        async with sem:
            try:
                resp = await client.system_one(state=item.state_text(),
                                               questions=question, model=taxonomy.MODEL)
            except TypeSafeError as exc:
                stats["failed"] += 1
                events.emit("error", phase="topic_ux", source=item.source, item_id=item.id,
                            title=item.title[:160], error=f"{type(exc).__name__}: {exc}")
                return
        v = float(resp.answers["ux"].noul)
        h, hh = _agent(resp)
        yes = v >= UX_FLOOR
        tr = _tryout(resp)
        topic = (AGENT_TOPIC if h >= AGENT_FLOOR else TRYOUT_TOPIC if tr >= TRYOUT_FLOOR
                 else UX_TOPIC if yes else "drop")
        answers = {"ux": round(v, 3), "agent": h, "harness": hh, "tryout": tr}
        store.save_topic_verdict(row["id"], resp.model, ver, topic, v, {"route": "ux", **answers})
        events.emit("verdict", phase="topic_ux", model=resp.model, source=item.source, item_id=item.id,
                    title=item.title[:160], input_tokens=resp.usage.input_tokens,
                    answers=answers)
        stats["judged"] += 1
        stats["yes"] += yes
        stats["input_tokens"] += resp.usage.input_tokens

    async def go():
        sem = asyncio.Semaphore(CONCURRENCY)
        async with AsyncTypeSafeClient() as client:
            await asyncio.gather(*(one(client, sem, r) for r in rows))

    asyncio.run(go())
    cost = stats["input_tokens"] / 1_000_000 * 0.042
    print(f"  ux yes={stats['yes']}/{stats['judged']} failed={stats['failed']} "
          f"input_tokens={stats['input_tokens']} (~${cost:.4f})")
    return stats


def _org_candidates(ver: str) -> list[sqlite3.Row]:
    """Recent GATE_EXEMPT items not yet asked the company question at this version.

    An item the subject judge filed before this route existed has a verdict at
    the current version, so the route recorded in `answers` is what is checked.
    """
    since = (datetime.now(timezone.utc) - timedelta(hours=RECENT_HOURS)).isoformat(
        timespec="seconds")
    q = """SELECT i.* FROM items i
           LEFT JOIN topic_verdicts t ON t.item_id = i.id
           WHERE i.source IN (""" + ",".join("?" * len(GATE_EXEMPT)) + """)
             AND (i.fetched_at >= ? OR i.posted_at >= ?)
             AND (t.item_id IS NULL OR t.version != ?
                  OR COALESCE(json_extract(t.answers, '$.route'), '') != 'org'
                  OR COALESCE(json_extract(t.answers, '$.orgq'), '') != ?
                  OR (json_extract(i.metrics, '$.org') IN (""" + ",".join("?" * len(SAAS_ORGS)) + """)
                      AND COALESCE(json_extract(t.answers, '$.saas'), '') != ?))"""
    with store.connect() as conn:
        return list(conn.execute(q, [*GATE_EXEMPT, since, since, ver, org_version(),
                                     *SAAS_ORGS, saas_version()]))


def judge_org() -> dict:
    """One yes/no per company post: is it a post, or a page of the site's navigation.

    A yes files it under `company` and the digest sends it in that company's
    conversation; a no is stored as `drop`, so it is not asked again.
    """
    from typesafe_sdk import AsyncTypeSafeClient, Noul, TypeSafeError
    from .classify import _row_to_item

    load_env()
    store.init()
    ver = version()
    stats = {"judged": 0, "failed": 0, "yes": 0, "input_tokens": 0}
    rows = _org_candidates(ver)
    if not rows:
        print("topics/org: nothing to judge")
        return stats
    print(f"topics/org: {len(rows)} company item(s) to check")
    question = {"post": Noul(instructions=ORG_INSTRUCTIONS), **_agent_questions(),
                "tryout": Noul(instructions=TRYOUT_INSTRUCTIONS)}
    substance = Noul(instructions=SAAS_INSTRUCTIONS)
    sver = saas_version()
    oqv = org_version()
    stats["saas_no"] = 0

    async def one(client, sem, row: sqlite3.Row) -> None:
        item = _row_to_item(row)
        saas = (item.metrics or {}).get("org") in SAAS_ORGS
        questions = {**question, "substance": substance} if saas else question
        async with sem:
            try:
                resp = await client.system_one(state=item.state_text(),
                                               questions=questions, model=taxonomy.MODEL)
            except TypeSafeError as exc:
                stats["failed"] += 1
                events.emit("error", phase="topic_org", source=item.source, item_id=item.id,
                            title=item.title[:160], error=f"{type(exc).__name__}: {exc}")
                return
        v = float(resp.answers["post"].noul)
        h, hh = _agent(resp)
        yes = v >= ORG_FLOOR
        tr = _tryout(resp)
        answers = {"post": round(v, 3), "agent": h, "harness": hh, "tryout": tr}
        if saas:
            sub = round(float(resp.answers["substance"].noul), 3)
            answers["substance"] = sub
            if yes and sub < SAAS_FLOOR:
                yes = False
                stats["saas_no"] += 1
        topic = ORG_TOPIC if yes else "drop"
        stored = {"route": "org", "orgq": oqv, **answers}
        if saas:
            stored["saas"] = sver
        store.save_topic_verdict(row["id"], resp.model, ver, topic, v, stored)
        events.emit("verdict", phase="topic_org", model=resp.model, source=item.source, item_id=item.id,
                    title=item.title[:160], input_tokens=resp.usage.input_tokens,
                    answers=answers)
        stats["judged"] += 1
        stats["yes"] += yes
        stats["input_tokens"] += resp.usage.input_tokens

    async def go():
        sem = asyncio.Semaphore(CONCURRENCY)
        async with AsyncTypeSafeClient() as client:
            await asyncio.gather(*(one(client, sem, r) for r in rows))

    asyncio.run(go())
    cost = stats["input_tokens"] / 1_000_000 * 0.042
    print(f"  org post={stats['yes']}/{stats['judged']} saas_no={stats['saas_no']} "
          f"failed={stats['failed']} "
          f"input_tokens={stats['input_tokens']} (~${cost:.4f})")
    return stats


def _case_candidates(ver: str) -> list[sqlite3.Row]:
    """Case-source items not yet asked at this version.

    Reaches back as far as the weekly case window, not RECENT_HOURS: a case
    collected on Monday is sent on Sunday.
    """
    from .digest import CASE_HOURS
    since = (datetime.now(timezone.utc) - timedelta(hours=CASE_HOURS)).isoformat(
        timespec="seconds")
    q = """SELECT i.* FROM items i
           LEFT JOIN topic_verdicts t ON t.item_id = i.id
           WHERE i.source IN (""" + ",".join("?" * len(CASE_SOURCES)) + """)
             AND i.fetched_at >= ?
             AND (t.item_id IS NULL OR t.version != ?
                  OR COALESCE(json_extract(t.answers, '$.route'), '') != 'case')"""
    with store.connect() as conn:
        return list(conn.execute(q, [*CASE_SOURCES, since, ver]))


def judge_cases() -> dict:
    """File each case under a domain, after asking a mixed feed whether it is one.

    One call per item: the case question and the domain question share the
    state, so asking both costs little more than asking one. A no is stored as
    `drop`, so it is not asked again.
    """
    from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul, TypeSafeError
    from .classify import _row_to_item

    load_env()
    store.init()
    ver = version()
    stats = {"judged": 0, "failed": 0, "cases": 0, "input_tokens": 0}
    rows = _case_candidates(ver)
    if not rows:
        print("topics/cases: nothing to judge")
        return stats
    print(f"topics/cases: {len(rows)} item(s) to file")

    domain_question = Choice(
        instructions="この事例で AI が使われたのはどの領域の仕事か。AI を使った組織の本業ではなく、AI が担った仕事で選ぶ。",
        criteria=CASE_DOMAINS)
    case_question = Noul(instructions=CASE_INSTRUCTIONS)
    question = {"domain": domain_question, **_agent_questions()}

    async def one(client, sem, row: sqlite3.Row) -> None:
        item = _row_to_item(row)
        pure = (item.metrics or {}).get("venue") in CASE_PURE_VENUES
        questions = question if pure else {**question, "case": case_question}
        async with sem:
            try:
                resp = await client.system_one(state=item.state_text(),
                                               questions=questions, model=taxonomy.MODEL)
            except TypeSafeError as exc:
                stats["failed"] += 1
                events.emit("error", phase="topic_case", source=item.source, item_id=item.id,
                            title=item.title[:160], error=f"{type(exc).__name__}: {exc}")
                return
        d = resp.answers["domain"]
        case = 1.0 if pure else float(resp.answers["case"].noul)
        h, hh = _agent(resp)
        yes = case >= CASE_FLOOR
        answers = {"route": "case", "case": round(case, 3), "domain": d.choice,
                   "domain_conf": round(float(d.confidence), 3), "agent": h, "harness": hh}
        topic = CASE_PREFIX + d.choice if yes else "drop"
        store.save_topic_verdict(row["id"], resp.model, ver, topic,
                                 float(d.confidence) if yes else case, answers)
        events.emit("verdict", phase="topic_case", model=resp.model, source=item.source, item_id=item.id,
                    title=item.title[:160], input_tokens=resp.usage.input_tokens,
                    answers={"case": round(case, 3), "domain": d.choice, "agent": h, "harness": hh})
        stats["judged"] += 1
        stats["cases"] += yes
        stats["input_tokens"] += resp.usage.input_tokens

    async def go():
        sem = asyncio.Semaphore(CONCURRENCY)
        async with AsyncTypeSafeClient() as client:
            await asyncio.gather(*(one(client, sem, r) for r in rows))

    asyncio.run(go())
    cost = stats["input_tokens"] / 1_000_000 * 0.042
    print(f"  cases={stats['cases']}/{stats['judged']} failed={stats['failed']} "
          f"input_tokens={stats['input_tokens']} (~${cost:.4f})")
    return stats


def judge(limit: int | None = None) -> dict:
    from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul, TypeSafeError
    from .classify import _row_to_item

    load_env()
    store.init()
    topics, instruction = load()
    ver = version()
    stats = {"judged": 0, "failed": 0, "input_tokens": 0}
    missing = set(topics) - set(LABELS_JA)
    if missing:
        raise RuntimeError(f"topics: no Japanese label for {sorted(missing)}")
    rows = _unjudged(ver, limit)
    if not rows:
        print("topics: nothing to judge")
        return stats
    question = {"topic": Choice(instructions=instruction, criteria=topics),
                **_agent_questions(), "tryout": Noul(instructions=TRYOUT_INSTRUCTIONS)}
    print(f"topics: judging {len(rows)} item(s) over {len(topics)} topics / {ver}")
    events.emit("phase_start", phase="topic", total=len(rows), model=taxonomy.MODEL,
                version=ver)

    async def one(client, sem, row: sqlite3.Row) -> None:
        item = _row_to_item(row)
        async with sem:
            started = time.perf_counter()
            try:
                # The full default state, as in the graded rounds.
                resp = await client.system_one(state=item.state_text(),
                                               questions=question, model=taxonomy.MODEL)
            except TypeSafeError as exc:
                stats["failed"] += 1
                events.emit("error", phase="topic_subject", source=item.source, item_id=item.id,
                            title=item.title[:160], error=f"{type(exc).__name__}: {exc}",
                            ms=round((time.perf_counter() - started) * 1000))
                return
        a = resp.answers["topic"]
        h, hh = _agent(resp)
        tr = _tryout(resp)
        topic = a.choice
        store.save_topic_verdict(row["id"], resp.model, ver, topic, float(a.confidence),
                                 {"probabilities": dict(a.probabilities), "subject": a.choice,
                                  "agent": h, "harness": hh, "tryout": tr})
        # Logged like every other phase. Until 2026-09-29 this call emitted
        # nothing, so the cost analysis of 9/28 could not see it at all.
        events.emit("verdict", phase="topic_subject", model=resp.model, source=item.source, item_id=item.id,
                    title=item.title[:160], input_tokens=resp.usage.input_tokens,
                    ms=round((time.perf_counter() - started) * 1000),
                    answers={"subject": a.choice, "agent": h, "harness": hh, "tryout": tr})
        stats["judged"] += 1
        stats["input_tokens"] += resp.usage.input_tokens

    async def go():
        sem = asyncio.Semaphore(CONCURRENCY)
        async with AsyncTypeSafeClient() as client:
            await asyncio.gather(*(one(client, sem, r) for r in rows))

    asyncio.run(go())
    events.emit("phase_end", phase="topic", **stats)
    cost = stats["input_tokens"] / 1_000_000 * 0.042
    print(f"  judged={stats['judged']} failed={stats['failed']} "
          f"input_tokens={stats['input_tokens']} (~${cost:.4f})")
    return stats
