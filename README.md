# jev-radar

毎日の AI 関連情報を各ソースから集め、Jev（TypeSafe AI の System One モデル）で判定し、
企業別のサイトに載せる。読者はサイトを読む。収集から公開までは GitHub Actions で動く。

Jev は文章を生成しない。`choice` / `score` / `noul` という型付きの判定だけを返す。
記事の判定だけでなく、ブラウザで読むソースの「どの要素が1件か」も同じ判定で決める。

## 構成

| 層 | 担当 | 実装 |
|---|---|---|
| 収集 | 各ソースから項目を取る | `radar/sources/`（公開フィードは HTTP、ログインが要るものは Playwright） |
| 判定 | 読む価値（関連度）のみ | `radar/taxonomy.py` + `radar/classify.py` |
| 配信 | 選別を通った記事を企業別のサイトに載せる | `radar/dedup.py` + `radar/digest.py` + `radar/site.py` |

何も送らない（ChatGPT・Gemini に送るコードと、PC 用の `run-radar.ps1` はツリーに残っている）。

## 使い方

| コマンド | 内容 |
|---|---|
| `run [--cadence fast\|slow]` | 収集・判定・クラスタを順に実行 |
| `collect [source...]` | 収集のみ |
| `classify [--limit N]` | 未判定の項目に Jev をかける |
| `bodies [--limit N]` | 互換コマンド（取得対象なし） |
| `cost` | Jev の料金の内訳（Jev は呼ばない） |
| `cost --waste` | 払った分の行き先を分ける |
| `discover` | 未追跡の組織を探し、公式フィードを足す（Jev は呼ばない） |
| `orgs list\|add\|remove` | discover が既知とみなす組織の名簿（`config/orgs.json`） |
| `login <site>` | ログインのためにブラウザを開く |
| `status` | ソースごとの最終実行結果 |

## サイト

`radar site [--out DIR] [--days N]` で、既定では直近30日分を `out/site` に出力する。
選別を通った記事を企業別に掲載する。各記事は、見出しや公式発表の情報から
主題を特定できる1社だけに掲載する。本文に社名が出るだけでは分類せず、主題が不明な記事や、主役を
1社に絞れない比較・共同発表は「その他」に載る。記事の題名、日時、出典、トピック、元のリンクを表示する。
`index.html` から企業別一覧と全記事タイムラインを開ける。HTTP で配信すると、企業別ダッシュボードでは企業名・記事タイトル、JST の掲載日、未閲覧で絞り込み、件数・最新更新・名前で並べ替えられる。記事を開くと同じブラウザ内でだけ閲覧済みになり、サイトの再生成ではリセットされない。タイムラインでは重複をまとめた記事を期間・出典・トピック・企業・タイトルで絞り込み、新しい順または注目度順に並べ替えられる。検索・絞り込み・並び順は URL で共有でき、企業別一覧は企業名のリンクだけを全社分表示し、記事はリンク先で読める。タイムラインは JavaScript が無効でも全件表示する。

載せる記事は `radar/digest.py` が選ぶ。期間内の項目のうち、関連度が条件（下の「読む価値」）を満たすものと、公式ブログ・事例（`ai_only` の付いた会社は条件が要る）を取り、linux.do、NodeSeek、GitHub Releases のリンクは除く。同じ話は1件にまとめる。期間は投稿時刻で測り、公式ブログ・HF のトレンド・UI/UX・事例は取得時刻で測る。

中国語の題名は `radar translate` が Cloudflare Workers AI で日本語に訳し（既定 `@cf/google/gemma-4-26b-a4b-it`、`RADAR_TRANSLATE_MODEL` で変更）、`translations` 表に一度だけ保存する。サイトは訳を既定で出し、各ページ上部の「表示」で原文に切り替えられる（選択はブラウザに残る）。訳すのは題名だけ。

### メーカーの製品ページ

メーカーの製品を各社の公式サイトから読み、分野ごとに並べる別のページ。全収集の回が2回とも作り直して Cloudflare Workers に出す。持ち主が許した人だけが開ける（Cloudflare Access）。手元では `radar field-news --out DIR`。

## GitHub Actions で動かす

`.github/workflows/radar.yml` が収集・判定し、サイトを Cloudflare Pages の `jev-radar` に出す。DB は Actions のキャッシュで次の回へ渡す。リポジトリは公開なので、DB は `STATE_KEY` で暗号化した `state.enc` としてだけ外に置く。

### 時刻

全収集（全ソース）は日本時間の 11:10 と 23:10 に始まり、`.github/workflows/radar-timer.yml` が予約する。毎時の回（速いソース）は GitHub の `schedule` が届けた分だけで、1日に数回。予約には、待ち時間を設定した環境 `radar-wait-<分>m` が要る（`radar-timer.yml` の冒頭）。全収集が抜けたときの代わりの実行と、遅れ・抜けの表示は [docs/specs/run-schedule.md](docs/specs/run-schedule.md)。

### 設定

1. secrets に `TYPESAFE_API_KEY`、`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID` を入れる。下の `STATE_KEY` と合わせた四つのどれかが欠けると、実行は `RADAR_NOT_CONFIGURED` で失敗する。
2. Git Bash で `./seed.sh` を一度走らせる。この PC の DB を暗号化して `seed` リリースに置き、鍵を `STATE_KEY` に入れる。鍵は表示も保存もしない。
3. 題名の翻訳には `CLOUDFLARE_AI_TOKEN`（Workers AI だけを使えるトークン）も入れる。無ければ訳さずに進む。

## ソース

| ソース | 方式 | 収集 |
|---|---|---|
| ~~`linuxdo`~~ | 新規収集・本文補完・記事掲載は停止。外部リンクのみ | 停止 |
| `theinformation` | トップページと出版社の Atom フィード。トップページはログインが要り、Actions では読めない | 毎時・日次 |
| `hf_trending` | HF のトレンド上位30モデルのうち作成30日以内（量子化版・アダプタは除く） | 日次 |
| `org_blogs` | 公式ブログ（`config/org_feeds.json`）。RSS、一覧ページ、サイトマップ（`sitemap`）、JS 描画、HF のモデル公開、1ページに見出しごとに並ぶ変更履歴（`sections`）、見出しで区切れない変更履歴をパターンで区切る `blocks`（年の省略された日付は上の「October, 2026」見出しか並び順から年を補う）のいずれかで読む。加えて `config/github_orgs.json` の GitHub アカウントで期間内に作られた新規リポジトリ（`gh` のログインで GraphQL、既読は `state/github_seen.json`）。名簿で `ai_only` の付いた会社（AI が本業でない大手のエンタープライズ・半導体企業）は、他のソースと同じ AI 関連度の判定を通った記事だけ届く | 日次 |
| `cases` | AI を実務に使った組織の事例（ZenML LLMOps Database、AWS ML ブログ、Google Cloud、InfoQ、各社の技術ブログ） | 日次 |
| ~~`news`~~ | Bloomberg Technology の新規収集を停止。既存記事は通常の掲載期間内で表示 | 停止 |
| ~~`ux_blogs`~~ | UI/UX の記事フィード。2026-10-07 に廃止（名簿は `config/feeds.json` に残る） | — |

arXiv・HF Papers・学術誌の収集は 2026-10-26 に廃止。YouTube は 2026-11-30 に廃止。

収集の重複は `UNIQUE(source, source_id)` が弾き、Jev は未判定の項目にしか走らない。

### ブラウザで読むソース

`radar/sources/browser.py` が持っているのは「どの URL を、何のために開くか」だけで、
ページの読み方は実行時に Jev が決める（`radar/ui_read.py`）。

1. 同じ形で繰り返されている要素を Jev に見せ、「1件の投稿にあたるのはどれか」を選ばせる
2. その中の本文・パーマリンク・日時を選ばせる
3. 選んだ結果は `state/ui_plans.json` に残し、取れなくなったらその場で聞き直す

確認画面（Cloudflare など）は解かない。例外は、自分が持っている期限切れの `cf_clearance` を
捨てて1回だけ開き直すことだけ。

手元で動かすときは、ブラウザ系のソースに `playwright install chromium` が要る。Playwright を上げたら入れ直す。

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

今は、これを呼ぶ定時の実行は無い。前回から6日経っていなければ何もしない。
順位表（Design Arena、Artificial Analysis、arena.ai、OpenRouter）と ChatGPT への質問から
名簿に無い組織を探す。もう一つの入口は、集めた記事に名前が繰り返し出てくる組織
（ChatGPT が今週の見出しから組織名を拾い、28日間のタイトルと本文で4件以上・2ソース以上に出てくるかを
現行ソースの記事で数える）。どの入口でも、その組織自身のサイトで180日以内の RSS か日付付きの記事一覧が読めたものだけを
`config/org_feeds.json` に足す（週10件まで）。外すときは `radar discover --remove <名前>`。

## 判定

### 読む価値（`radar/taxonomy.py`）

1項目につき1リクエストで1問。

- `relevance`：AI/ML の研究・エンジニアリングに実質的に関係するか

`relevance >= 0.30` がサイトに載る条件。並び順は `priority = relevance`。
以前の版（`v3`）の判定は聞き直さず、`noise <= 0.70` の条件も当てる。
質問を変えたら `VERSION` を上げる。

### 分類と補助判定は停止

分野分類、公式ブログの内容・SaaS 技術的新規性、事例の内容・分野、
agent・harness・tryout、投稿者の自動転載を Jev に質問しません。
過去の判定は記録として残しますが、収集・表示・配信の判断には使いません。
公式ブログは収集元の会社情報、事例は収集元、その他は「AIニュース（分野分類なし）」で扱います。
公式・事例の既存の読み価値フィルター免除は維持し、AI 限定の公式フィードには引き続き関連度の条件を適用します。

### 本文

linux.do は外部リンクのみ。スレッド一覧と本文の取得は実行しない。

### 重複

`radar/dedup.py` が論文 ID・正規化URL・正規化タイトルで同じ話を1つのクラスタに束ねる。Jev は使わない。
論文 ID は項目自身の URL からだけ読む（本文の引用から読むと、まとめ投稿が別々の論文を束ねてしまう）。

## 費用

Jev は入力 $0.042/MTok（出力は無料）。

2026-12-24 に Actions のログで読んだ値（12-21 から 12-24 まで）：全収集1回は $0.0001〜0.0022、1日の合計は $0.004 以下。各回の値は、実行ログの `judged=` で始まる行にある。

`radar cost` と `radar cost --waste` は、DB と一緒に持ち回る `state/` の記録（`--waste` は DB も）から数える。取り出したての checkout には無いので、内訳は出ない。

- `radar cost`：日別・段階別・ソース別・実行別の内訳
- `radar cost --waste`：払った分の行き先。「届いた」は ChatGPT・Gemini への送信を数えるので、サイトに載ったかは分からない

記録は2つ。`state/jev-events.jsonl` は古い行から削る。`state/jev-ledger.jsonl` は消さない。
後者には SDK の呼び出しそのものを包んで書く「請求」の行（呼び出した関数名つき）と、
項目 id つきの判定の行が入る。請求と判定の差が、項目に結び付かない呼び出しの額になる
（`radar/jev_ledger.py`）。

手で Jev を呼ぶ作業は、見積りを出して持ち主の了承を得てから行う。

## APIキー

手元で動かすときは、`radar/paths.py` が `.env`（このディレクトリ）と `../API.env` を読み、`JEV_API_KEY` を
SDK が見る `TYPESAFE_API_KEY` に写す。

## まだやっていないこと

- The Information の本文: 見出しだけなので深さが出ない

### 技術レーダー（engineering.html）

既存のAIニュースとは別ページ。利用者指定の組織・プロジェクトと先行追加したプロジェクトを分野に分けて表示する。定期公開時に `config/engineering_sources.json` の公式RSS・公式ニュース一覧などを確認（GitHub Releasesは収集せず、リポジトリは参照リンクのみ）し、Jevの判定やメール配信には送らない。

- 公開日は元サイトを採用する。公式一覧に日付がない場合は同一発行元の記事ページを最大7件だけ確認する。取得日を公開日の代わりにしない。古い記事、求人、開発版は対象外。
- 公式サイトしか確認できていないものは「参照のみ」。取得失敗を0件・更新なしとは扱わない。ニュース一覧の一部しか読めなかった場合は「一部取得」。
- 定期実行での再取得は、フィードとGitHubが4時間、HTMLニュース一覧が8時間を目安とする。負荷を抑えるため、1回に最大32件を最終確認の古い順に処理する。元の公開スケジュールは変更しない。`state/engineering.json` は既存の暗号化キャッシュに含まれ、取得失敗時も30日以内の前回確認済みリンクを残す。
