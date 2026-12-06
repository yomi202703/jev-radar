# jev-radar

毎日の AI 関連情報を各ソースから集め、Jev（TypeSafe AI の System One モデル）で判定し、
分野ごと・企業ごとのまとめを ChatGPT の会話に届ける。

Jev は文章を生成しない。`choice` / `score` / `noul` という型付きの判定だけを返す。
記事の判定だけでなく、ブラウザ側の「どの要素が1件か」「どのボタンを押すか」も同じ判定で決める。

## 構成

| 層 | 担当 | 実装 |
|---|---|---|
| 収集 | 各ソースから項目を取る | `radar/sources/`（公開フィードは HTTP、ログインが要るものは Playwright） |
| 判定 | 読む価値があるか、どの分野か | `radar/taxonomy.py` + `radar/classify.py`、`radar/topics.py` |
| 配信 | 分野・企業ごとに束ねて ChatGPT に送る | `radar/dedup.py` + `radar/digest.py` + `radar/chatgpt.py` |

## 使い方

| コマンド | 内容 |
|---|---|
| `run [--cadence fast\|slow]` | 収集・判定・本文取得・分野判定・クラスタを順に実行 |
| `collect [source...]` | 収集のみ |
| `classify [--limit N]` | 未判定の項目に Jev をかける |
| `bodies [--limit N]` | 題名しか無い投稿の本文を取りに行く（linux.do のスレッド） |
| `digest [--hours N] [--send --cdp]` | まとめを作る。`--send --cdp` で ChatGPT に送る |
| `cost` | Jev の料金の内訳（Jev は呼ばない） |
| `cost --waste` | 払った分が読者に届いたか、届かなかったならなぜかを分ける |
| `coverage` | どのソースが読者まで届いていないかを数える |
| `sent` / `sendcheck` / `dupcheck` | 送った本文の読み返し・到達の確認・重複の検査 |
| `discover` | 未追跡の組織を探し、公式フィードを足す（週1回、Jev は呼ばない） |
| `orgs list\|add\|remove` | discover が既知とみなす組織の名簿（`config/orgs.json`） |
| `login <site>` | ログインのためにブラウザを開く |
| `status` | ソースごとの最終実行結果 |

## サイト

`radar site [--out DIR] [--days N]` で、既定では直近30日分を `out/site` に出力する。
配信の選別を通った記事を、配信済みも含めて企業別に掲載する。各記事は、見出しや公式発表の情報から
主題を特定できる1社だけに掲載する。本文に社名が出るだけでは分類せず、主題が不明な記事や、主役を
1社に絞れない比較・共同発表は「その他」に載る。記事の題名、日時、出典、トピック、元のリンクを表示する。
`index.html` から企業別一覧と全記事タイムラインを開ける。HTTP で配信すると、企業別ダッシュボードでは企業名・記事タイトル、JST の掲載日、未閲覧で絞り込み、件数・最新更新・名前で並べ替えられる。記事を開くと同じブラウザ内でだけ閲覧済みになり、サイトの再生成ではリセットされない。タイムラインでは重複をまとめた記事を期間・出典・トピック・企業・タイトルで絞り込み、新しい順または注目度順に並べ替えられる。検索・絞り込み・並び順は URL で共有でき、JavaScript が無効でもタイムラインの最新100件を読める。

中国語の題名は `radar translate` が Cloudflare Workers AI で日本語に訳し（既定 `@cf/google/gemma-4-26b-a4b-it`、`RADAR_TRANSLATE_MODEL` で変更）、`translations` 表に一度だけ保存する。サイトは訳を既定で出し、各ページ上部の「表示」で原文に切り替えられる（選択はブラウザに残る）。訳すのは題名だけ。

### GitHub Actions で動かす

`.github/workflows/radar.yml` が毎時（速いソース）と毎朝 7:30（全ソースと日次の判定）に収集・判定し、サイトを Cloudflare Pages の `jev-radar` に出す。DB は Actions のキャッシュで次の回へ渡す。リポジトリは公開なので、DB は `STATE_KEY` で暗号化した `state.enc` としてだけ外に置く。

1. secrets に `TYPESAFE_API_KEY`、`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID` を入れる。四つ揃うまで実行は何もせず終わる。
2. Git Bash で `./seed.sh` を一度走らせる。この PC の DB を暗号化して `seed` リリースに置き、鍵を `STATE_KEY` に入れる。鍵は表示も保存もしない。

ログインの要るソース（`linuxdo`、`theinformation` のトップページ）は Actions では読めない。

## ソース

| ソース | 方式 | 収集 |
|---|---|---|
| `linuxdo` | `/latest` の一覧を Jev が読み、スレッドは Discourse の JSON で返信ごと読む。判定は朝の回だけ、いいね10未満は判定しない | 毎時 |
| `theinformation` | トップページと出版社の Atom フィード | 毎時・日次 |
| `hf_trending` | HF のトレンド上位30モデルのうち作成30日以内（量子化版・アダプタは除く） | 日次 |
| `org_blogs` | 公式ブログ（`config/org_feeds.json`）。RSS、一覧ページ、JS 描画、HF のモデル公開、1ページに見出しごとに並ぶ変更履歴（`sections`）、見出しで区切れない変更履歴をパターンで区切る `blocks`（年の省略された日付は上の「October, 2026」見出しか並び順から年を補う）のいずれかで読む。加えて `config/github_orgs.json` の GitHub アカウントで期間内に作られた新規リポジトリ（`gh` のログインで GraphQL、既読は `state/github_seen.json`）。名簿で `ai_only` の付いた会社（AI が本業でない大手のエンタープライズ・半導体企業）は、他のソースと同じ AI 関連度の判定を通った記事だけ届く | 日次 |
| `cases` | AI を実務に使った組織の事例（ZenML LLMOps Database、AWS ML ブログ、Google Cloud、InfoQ、各社の技術ブログ） | 日次 |
| `news` | Bloomberg Technology の RSS（見出しと要約のみ） | 毎時 |
| `nodeseek` | NodeSeek の RSS（最新20件） | 毎時 |
| ~~`ux_blogs`~~ | UI/UX の記事フィード。2026-10-07 に廃止（名簿は `config/feeds.json` に残る） | — |

arXiv・HF Papers・学術誌の収集は 2026-10-26 に廃止。YouTube は 2026-11-30 に廃止。

収集の重複は `UNIQUE(source, source_id)` が弾き、Jev は未判定の項目にしか走らない。

### ブラウザで読むソース

`radar/sources/browser.py` が持っているのは「どの URL を、何のために開くか」だけで、
ページの読み方は実行時に Jev が決める（`radar/ui_read.py`）。

1. 同じ形で繰り返されている要素を Jev に見せ、「1件の投稿にあたるのはどれか」を選ばせる
2. その中の本文・パーマリンク・日時を選ばせる
3. 選んだ結果は `state/ui_plans.json` に残し、取れなくなったらその場で聞き直す

押す場所も同じで（`radar/ui_pick.py`）、ChatGPT の入力欄や送信ボタンを決め打ちしない。

確認画面（Cloudflare など）は解かない。例外は、自分が持っている期限切れの `cf_clearance` を
捨てて1回だけ開き直すことだけ。

### 日付

日付の取れない項目は載せずに捨てる。「日付不明」を新着として扱わないため。
記事ページから日付を取る順は、メタタグ → `<time datetime>` → ページの JSON → 本文の署名行。
保存時に `store.iso_or_none` で UTC の ISO に揃え、未来の日付と2000年より前は弾く。

### 公式ブログ

一覧ページからは日付を持つリンクだけを取り、日付が無ければ記事ページを開いて読む
（1本の一覧につき1回25件まで、結果は `link_dates` に残す）。
題名と要約は記事ページの `og:title` / `og:description` を使う。
語で落とす規則は置かない。日付の無いページを落とす規則が同じ仕事をする。

### 追うソースを増やす（`radar discover`）

朝の回の最後に呼ばれ、前回から6日経っていなければ何もしない。
順位表（Design Arena、Artificial Analysis、arena.ai、OpenRouter）と ChatGPT への質問から
名簿に無い組織を探す。もう一つの入口は、集めた記事に名前が繰り返し出てくる組織
（ChatGPT が今週の見出しから組織名を拾い、28日間のタイトルと本文で4件以上・2ソース以上に出てくるかを
現行ソースの記事で数える）。どの入口でも、その組織自身のサイトで180日以内の RSS か日付付きの記事一覧が読めたものだけを
`config/org_feeds.json` に足す（週10件まで）。外すときは `radar discover --remove <名前>`。

## 判定

### 読む価値（`radar/taxonomy.py`）

1項目につき1リクエストで2問。

- `relevance`：AI/ML の研究・エンジニアリングに実質的に関係するか
- `noise`：宣伝・転売・無料配布・中身のない煽りか

`relevance >= 0.30` かつ `noise <= 0.70` が配信の門。並び順は `priority = relevance × (1 - noise)`。
費用は質問の数で決まる（1回あたり固定 約1,485トークン＋本文1文字あたり0.22）ので、問いは2つに絞っている。
質問を変えたら `VERSION` を上げる。

自動で転載を繰り返す投稿者は、投稿ごとではなく投稿者ごとに1回だけ聞いて外す（`radar/authors.py`）。

### 分野（`radar/topics.py`）

門を通った直近72時間の項目に、Jev が分野を1つ付ける。一覧は `config/taxonomy_topics.json`、
指示は `config/taxonomy_topics_instructions.txt`。`drop`（使い方のコツなど）は送らない。`other_research` は 2026-10-31 から送る。
UI/UX（`interaction_design`）と新モデルの発表（`model_news`）は 2026-10-07 から送らなかったが、2026-10-31 に戻した（owner）。

分野を聞かない項目:

- 公式ブログ：「記事か、サイト案内のページか」だけ聞き、記事ならその企業の会話へ（`topics.judge_org`）
  - SaaS 系（`topics.SAAS_ORGS`：Salesforce・Databricks・Datadog など13社）は「AI か、推論エンジン・GPU・分散処理・DB などシステム技術について、他社にも新しく参考になる技術的な中身があるか」も聞き、無いもの（宣伝・提言・既知のものの出し直し・中身のない機能更新）は送らない。Cloudflare と Palantir は対象外
- 事例：「どの領域の仕事か」（ZenML 以外は「事例か」も）だけ聞く（`topics.judge_cases`）

どの経路でも同じ呼び出しで「主題が AI エージェントそのものか」「エージェントのハーネスそのものか」を聞き、
どちらかが 0.5 以上なら `agent` として送らない（企業自身の記事でも）。Claude Code・Codex 等のリリースノートも含む。
事例以外の経路では「AI を使って作ってみた・試してみた体験記か」も聞き、0.5 以上なら `tryout` として送らない。
**2026-10-31 からこの3つ（agent・harness・tryout）で外すのをやめた（owner）。** 問いは聞き続けて点数を残すが、行き先は各経路の本来の問いで決まる。

### 本文

題名しか無い投稿は本文を取りに行き、本文が入ってから判定する（`radar/bodies.py`）。

- linux.do：投稿から24時間以内の全スレッドを開く。一覧はいいね数を持たないので、
  いいね数はスレッドを開いたときに入る。その後でいいね10未満を判定から外す（`store.LINUXDO_MIN_LIKES`）。
  24時間より古いスレッドは配信の窓の外なので開かない（`bodies.NO_GATE_HOURS`）

### 重複

`radar/dedup.py` が論文 ID・正規化URL・正規化タイトルで同じ話を1つのクラスタに束ねる。Jev は使わない。
論文 ID は項目自身の URL からだけ読む（本文の引用から読むと、まとめ投稿が別々の論文を束ねてしまう）。

## 配信

### 会話の単位

- 分野ごとに1会話（`digest.build`）
- 公式ブログは、企業ごとに1会話。「何を発表したか、そこから何を狙っているか」を聞く
- 1会話は10件まで（`PER_ORG_CAP`）。超えたら（1/3）のように分ける。会話の本数には上限を掛けない
- 2件以下の分野・企業は「その他の分野」「その他の組織の発表」にまとめる
- 事例は週1回、日曜の朝の回に、直近2週間の分を領域ごとに送る（`CASE_WEEKDAY`）

### 窓

既定は直近24時間（`run-radar.ps1 -DigestHours`）。ただし前回の配信から間が空いたとき（PC が止まっていた朝など）は、前回の配信まで遡る（最大7日、`digest.catch_up_hours`）。日次のソース（公式ブログ・HF のトレンドなど）は
36時間（`DAILY_HOURS`）。公式ブログ・HF のトレンド・UI/UX・事例は投稿時刻ではなく取得時刻で測る
（`FETCH_WINDOWED`）。

一度送ったものは `deliveries` に記録し、同じ話（クラスタ）は二度送らない。
記録は会話がサーバに受理されたあとに、1会話ごとに書く。

### 送り方

`--cdp` でインストール済みの Chrome に接続して送る。radar のプロファイル（`state/browser-profile`）を
そのまま使うので、サインインし直す必要はない。ポートが開いていなければ自分で Chrome を起動し、
送り終わったら閉じる。

- 会話の間隔は60〜300秒のランダム。制限（429、または画面のダイアログ）に当たったら待ち、
  間隔を倍にして続きから送る。3本続けて通るたびに間隔を半分に戻す
- 送信の成否は ChatGPT の返答が出たかどうかで判断する（URL は証拠にならない）
- 送った本文は `sent_digests.prompt` に残す。`radar sent` で読み返せる
- `radar dupcheck` が送った本文で重複を検査する（違反があれば終了コード1）
- 返答は読まない・設定に触らない・既存の会話を開かない

chatgpt.com への自動投稿は OpenAI の規約に触れうる。アカウントのリスクは持ち主が負う。

### 送信先（ChatGPT / Gemini）

送信先は切り替えられる（2026-11-17 追加）。既定は ChatGPT。

- `radar deliver-to gemini` / `radar deliver-to chatgpt` で切り替える（`state/deliver_to.txt` に残る。定時実行もこれに従う）
- `radar deliver-to` だけなら今の送信先を表示する
- `radar digest --send --to gemini` はその回だけ送信先を変える
- 違いは `chatgpt.SITES` にまとめてある（開く URL、発言の要素、サーバに受理されたかの見分け方）。Gemini は URL が `/app/<id>` に変わり、返答が出たら受理とみなす
- Gemini は会話ごとに、送る前にモデル Hydrogen・思考レベル High を選ぶ（`GEMINI_MODE` / `GEMINI_THINKING`。思考レベルは読み込み直すと Low に戻るため毎回）。選べなかったらログに出して既定のまま送る
- Gemini も同じプロファイルで Google にサインインしておく（`radar login gemini`）。自動操作は Google の規約にも触れうる
`--send` を付けなければ下書き（`out/digest/`）を書くだけで、サイトには触らない。

手で Chrome を開くときは `--user-data-dir` を必ず渡す（Chrome 136 以降、既定プロファイルでは
`--remote-debugging-port` が無視される）。

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" `
    --remote-debugging-port=9222 `
    --user-data-dir="$PWD\state\browser-profile"
```

## 費用

Jev は入力 $0.042/MTok（出力は無料）。ふだんの1日は $0.11〜0.17。

- `radar cost`：日別・段階別・ソース別・実行別の内訳
- `radar cost --waste`：払った分の行き先。届いた / 判定で落とした / 送らない分野だった /
  繰り返し / 窓が閉じてから判定した / 配信が走らなかった / 未解明 に分け、避けられた額を出す

記録は2つ。`state/jev-events.jsonl` は直近1日半ぶんだけ残る。`state/jev-ledger.jsonl` は消さない。
後者には SDK の呼び出しそのものを包んで書く「請求」の行（呼び出した関数名つき）と、
項目 id つきの判定の行が入る。請求と判定の差が、項目に結び付かない呼び出しの額になる
（`radar/jev_ledger.py`）。

手で Jev を呼ぶ作業は、見積りを出して持ち主の了承を得てから行う。

## 定時実行

入口は `run-radar.ps1`。

| タスク | 時刻 | 内容 |
|---|---|---|
| `jev-radar-hourly` | 毎時 :00 | `-Cadence fast`（収集・判定。linux.do は収集だけ） |
| `jev-radar-daily` | 07:30 | `-Cadence slow -Digest`（日次ソース・linux.do の判定・配信・discover） |
| `jev-radar-evening` | 停止中 | |

- 実行は1本ずつ（`Global\jev-radar-run`）。後から来た回は何もせずに終わる
- 実行のロックは配信の前に外す。配信中に始まった毎時の回は、ブラウザを使わないソースだけ集める
- 配信どうしは `Global\jev-radar-deliver` で重ならない
- ログは `state/fast.log` と `state/slow.log`

ブラウザ系のソースには `playwright install chromium` が要る。Playwright を上げたら入れ直す。

## APIキー

`radar/paths.py` が `.env`（このディレクトリ）と `../API.env` を読み、`JEV_API_KEY` を
SDK が見る `TYPESAFE_API_KEY` に写す。

## まだやっていないこと

- The Information の本文: 見出しだけなので深さが出ない
