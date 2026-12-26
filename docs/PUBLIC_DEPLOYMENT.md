# 公開版（誰でも使える版）

このリポジトリは CHUCK の本家（非公開）から分けた公開版です。本家の開発はそのまま続け、ここでは不特定の利用者に公開するための制限だけを加えます。

## 本家との違い

本家のファイルはできるだけ変更せず、公開用の差分は次の新しいファイルに閉じ込めています。本家の変更はそのまま取り込めます。

| ファイル | 内容 |
|---|---|
| `app/public_server.py` | 本家の `server.py` を包む起動口。管理者限定機能の遮断、計算回数の制限、古い結果の削除 |
| `app/static/public.js` | 利用者のプリセットと計算履歴をブラウザに保存する画面側の処理。`public_server.py` が `index.html` に差し込む |
| `compose.public.yaml` | 起動口と設定値を公開版に切り替える上書きファイル |
| `app/donations.py` | 寄付台帳とアンテナ資料の受付（GitHub Sponsors の Webhook の検証と記録） |
| `app/static/catalog.html`・`catalog.js` | アンテナ資料の受付ページ |
| `app/static/support-admin.html`・`support-admin.js` | 管理サイトの寄付・資料の管理画面 |
| `app/static/limits-admin.html`・`limits-admin.js` | 管理サイトの計算回数の上限の設定画面 |
| `app/analytics.py`・`app/static/analytics-admin.html`・`analytics-admin.js` | アクセス解析の集計と、管理サイトの表示画面 |
| `app/feedback.py`・`app/static/feedback.html`・`feedback.js` | 不具合の報告・機能の要望の受付と、GitHub Issues への登録 |
| `app/static/public-messages.js` | 公開版で追加した文言の翻訳（本家と同じ8言語） |
| `tests/test_public.py`・`tests/test_donations.py` | 公開版の試験 |

## 利用者と管理者でできること

| 機能 | 利用者（公開サイト） | 管理者（管理サイト） |
|---|---|---|
| 伝搬予測・カバー範囲・ダイバーシティー計算 | 可（回数制限あり） | 可（制限なし） |
| 共通の地点プリセット | 閲覧のみ。「コピーして編集」で自分用の複製を作れる | 追加・編集・削除 |
| アンテナプリセット | 閲覧のみ。登録は管理者だけ。一部の装備のアンテナは表示しない | 追加・編集・削除（全件表示） |
| アンテナの利得表（実測・解析パターン） | 閲覧のみ。登録・削除は管理者だけ | 登録・削除 |
| 自分の地点プリセット | このブラウザに保存。JSONで書き出し・読み込み | — |
| 計算履歴 | このブラウザに保存した自分の分だけ | 全件 |
| AI設定・アンテナ資料のOCR取込み | 不可（サーバーのAPIキーを使うため） | 可 |
| 位置ゲートウェイ・移動局 | ゲートウェイ・受信一覧は不可。管理者が「公開版の利用者にも表示する」にした移動局だけ、共通の地点プリセットに表示し、送受信地点に選んで最新位置で計算できる（地図にも表示） | 可。機器からのTCP・UDP受信は局ごとの受信キーが必須（[TCP・UDPでのNMEA受信](POSITION_INTERFACE.md#tcpudpでのnmea受信)） |
| 公開データの連携ファイル・NOAAファイルの取り込み、連携ファイルのダウンロード | 不可 | CHUCKでは不可。取得用コンテナの管理画面（`https://data.<ドメイン>/`）で行う |

移動局を公開するには、管理サイトの「地点プリセットの登録・編集」で地点種別「受信している移動局」のプリセットを開き、「公開版の利用者にも表示する」にチェックを入れて保存します。既定は非公開で、受信して自動登録された移動局（試験用シミュレーターの局を含む）は公開されません。公開した局は、局名・種別・最新の緯度経度・針路・速力・船首方位・観測時刻がだれでも見られるようになります。公開版の位置一覧はゲートウェイへの問い合わせを5秒間キャッシュします。

はじめて公開サイトを開いた人には、「はじめての方へ」の案内（4つの手順）を自動で表示します。送信地点と受信地点を一覧から選ぶと、今月の条件で24時間の予測を計算し、結果の見方を説明します。メッシュはオフにし、受信地点は1つにして計算します。案内を最後まで進めるか「今はしない」を選ぶと、このブラウザでは自動で表示しません（ブラウザの localStorage に `chuck-guide-v1` を保存。クッキーは使いません）。案内を開く前に計算を始めていた場合も表示しません。画面上部の「はじめての方へ」ボタンでいつでも開けます。アクセス解析の機能別には、案内を開いた回数（`guide`）と、案内から計算した回数（`guide-calc`）を記録します。

計算結果はサーバーに保存され、推測できない128ビットのIDを知っている人だけが開けます。`CHUCK_RESULT_RETENTION_DAYS`（既定30日）を過ぎた結果と、`CHUCK_MAX_RESULTS`（既定2万件）を超えた古い結果は、新しい計算のたびに削除します。

## アンテナの追加依頼と寄付

アンテナプリセットは管理者が資料を確認して登録します。公開サイトのアンテナ画面には次を表示します。

- 登録は管理者のみであること
- 寄付をいただいた方のうち希望者に限り、カタログや仕様書を送れること（送付は任意で、寄付だけでもよいこと）
- 資料は登録を検討するが確約しないこと、寄付は登録の対価ではないこと

寄付は GitHub Sponsors で受け、GitHub からの Webhook で台帳に記録します。Stripe は日本の個人への寄付を禁止業種に挙げているため使いません。設定手順は [SPONSORS_SETUP.md](SPONSORS_SETUP.md) にまとめました。

| 変数 | 内容 |
|---|---|
| `CHUCK_DONATION_URL` | GitHub Sponsors のページ（例：`https://github.com/sponsors/UeEmon`）。未設定ならボタンなし |
| `CHUCK_CONTACT_URL` | 資料の送付先を外部フォームにする場合だけ設定。未設定なら組み込みの受付ページ |
| `GITHUB_SPONSORS_WEBHOOK_SECRET` | GitHub Sponsors の Webhook に設定した秘密の文字列（16文字以上）。未設定なら台帳・受付ページ・メーターは無効 |
| `CHUCK_MONTHLY_COST_USD` | 運営費の固定分（米ドル）。サーバーが `/api/admin/running-cost` で送る請求額を足したものが寄付メーターの目安。合計0で非表示 |

寄付者は受付ページで GitHub のユーザー名を入力し、希望すれば資料（PDF・PNG・JPEG・WebP、8MBまで、1ユーザー名5件まで）を送れます。送信には「登録が確約されないことを了承」のチェックが必須です。非公開のスポンサーを第三者に知られないよう、受付ページはスポンサーかどうかに関わらず同じ応答を返し、照合結果は管理画面だけに表示します。管理者は管理サイトの `/support-admin.html` でスポンサーと資料を確認し、登録したプリセットIDと状態（未処理・登録済み・見送り）を記録します。支援者一覧には GitHub で公開を選んだスポンサーだけを載せ、管理画面から非表示にできます。

## 不具合の報告・機能の要望（GitHub Issues 連携）

公開サイトの上部に「不具合・要望を送る」ボタンを出し、受付ページ `/feedback.html` で送られた内容をサーバーが GitHub Issues に登録します。利用者に GitHub のアカウントは不要です。GitHub のトークンはサーバーの環境変数にだけ置き、ブラウザには渡しません。2つの変数がそろうまでボタンは表示されず、受付も止まっています。

| 変数 | 内容 |
|---|---|
| `CHUCK_FEEDBACK_REPO` | 登録先のリポジトリ（`owner/name`）。例：`UeEmon/CHUCK-public-dev`。送信内容は利用者が書いたまま載るので、**非公開のリポジトリ**を推奨 |
| `CHUCK_FEEDBACK_GITHUB_TOKEN` | 上のリポジトリだけに **Issues: Read and write** を許した fine-grained personal access token |
| `CHUCK_FEEDBACK_DAILY_MAX` | サイト全体で1日に登録する件数の上限（既定30） |

トークンの作り方：GitHub の Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token。Repository access で登録先のリポジトリだけを選び、Permissions の Issues を Read and write にします（Metadata: Read は自動で付きます）。有効期限が切れると「GitHubに送れませんでした」と表示されるので、期限前に作り直して `.env` の値を差し替え、コンテナを再起動します。

登録される Issue：

- ラベルは種類に応じて `bug` または `enhancement` と、フォーム経由を示す `from-app`。ラベルを付けられないときはラベルなしで登録します
- 本文は内容・再現手順・期待する動作（要望では理由・使う場面）・表示言語・開いていたタブ。利用者が選んだ場合だけブラウザの User-Agent を添えます
- `@ユーザー名` は通知が飛ばないよう無効化します。送信者の IP アドレスなどは記録しません。返信は利用者に届きません

スパム対策：

- 受付ページを開くたびにサーバーが署名付きの受付票を発行し、開いてから4秒未満または6時間超の送信は受け付けません
- 人には見えない入力欄（ハニーポット）が埋まっていたら、成功と同じ応答を返して登録しません
- 1つの接続元から1時間に3件まで、サイト全体で1日 `CHUCK_FEEDBACK_DAILY_MAX` 件まで、URL は3件まで、24時間以内の同じ件名・内容は1件だけ
- 同一オリジンの画面からの送信だけを受け付けます

リポジトリには GitHub から直接書く人向けの Issue テンプレート（`.github/ISSUE_TEMPLATE/`）も置いています。

## 管理者の判定

管理者かどうかは、リバースプロキシが付ける `X-Chuck-Admin` ヘッダーの値が `CHUCK_ADMIN_SECRET`（32文字以上）と一致するかで判定します。値を設定しない、または32文字未満のときは、誰も管理者になりません。

公開サイトではこのヘッダーを必ず削除し、パスワードで保護した管理サイトでだけ付けます。Caddyの例：

```caddyfile
# 公開サイト：誰でも使える。管理者ヘッダーは利用者が送っても消す
{$CHUCK_DOMAIN} {
	reverse_proxy hf-propagation:8000 {
		header_up -X-Chuck-Admin
	}
}

# 管理サイト：パスワードを通った人だけに管理者ヘッダーを付ける
admin.{$CHUCK_DOMAIN} {
	basic_auth {
		{$CHUCK_USER} {$CHUCK_PASSWORD_HASH}
	}
	reverse_proxy hf-propagation:8000 {
		header_up X-Chuck-Admin {$CHUCK_ADMIN_SECRET}
	}
}
```

アプリの18082番は本家と同じく127.0.0.1にだけ公開し、外部からはリバースプロキシ経由でしか届かないようにします。

## 計算回数の制限

利用者ごと（`X-Forwarded-For` の先頭、なければ接続元IP）に、`CHUCK_RATE_WINDOW_SECONDS`（既定3600秒）あたり `CHUCK_RATE_BUDGET`（既定60）の枠を設けます。1回の消費量は地点間予測1、ダイバーシティー3、カバー範囲5です（カバー範囲は35回分のエンジン計算を行うため）。上限を超えると429を返します。CaddyはX-Forwarded-Forを接続元の値で置き換えるため、利用者が偽装しても無視されます。

管理サイトの画面上部にある「計算回数の上限」（`/limits-admin.html`）で、上限ポイント・時間枠・計算ごとの消費ポイントを変更できます。保存した値はデータベースに残り、再起動後も環境変数より優先されます。「既定値に戻す」で環境変数の値に戻ります。上限を0にすると公開サイトでの計算を止められます。

公開データ（連携ファイルのダウンロード・取り込みを含む）はCHUCKの管理画面では扱いません。取得用コンテナの管理画面（`https://data.<ドメイン>/`）で行います。CHUCKと取得用コンテナの接続状況は、CHUCKの画面の「外部データの取得時刻」に表示します。詳しくは[PUBLIC_DATA.md](PUBLIC_DATA.md)を参照してください。

同時に実行できる計算は本家と同じく1件で、実行中の要求は409になります。

## アクセス解析

管理サイトの画面上部にある「アクセス解析」（`/analytics-admin.html`）で、公開サイトのページビュー・ユニーク訪問者・計算の実行回数（上限で拒否した回数を含む）・機能（タブ）別・ページ別・国・地域別・表示言語別の件数と、表示言語の切り替え（切り替え前→切り替え後）を、日別の推移とともに確認できます。さらに、アクセスの経路（直接・検索エンジン・SNS・その他のサイトと、リンク元のドメイン名）、キャンペーン（URLの `?ref=` または `?utm_source=`）、曜日・時間帯、端末・ブラウザ・OS、新規と再訪、計算の入力エラー・中止・混雑・失敗・平均時間、前の同じ長さの期間との比較を表示し、集計をCSVで書き出せます（`/api/admin/analytics.csv?days=日数`）。期間は本日・7・30・90・365日から選べます。日付は日本時間です。

- 外部の解析サービスとCookieは使いません。サーバーのデータベースには日ごとの件数だけを保存します。
- ユニーク訪問者は、接続元IP（`X-Forwarded-For` の先頭）とUser-Agentを、日ごとに作り直す乱数と合わせたSHA-256で数えます。乱数はメモリにだけ置き保存しないため、ハッシュからIPには戻せず、別の日の訪問者とも結び付けられません。期間の訪問者数は日ごとの人数の合計です。
- 管理サイトからのアクセスは数えません。User-Agentが明らかにボットのページ表示は「ボット等」として別に数えます。計算はUser-Agentにかかわらず数えます。
- 表示言語と機能（タブ）は `public.js` が送ります。表示言語はアプリを開いたときに `/api/analytics/language` へ、機能は各タブをそのアプリの読み込みで初めて開いたとき（最初に表示されるタブと、計算の後や履歴から結果のタブに自動で切り替わったときを含む）に `/api/analytics/feature` へ送ります。言語メニューで表示言語を切り替えると、切り替え前と切り替え後の言語を `/api/analytics/language-switch` へ送ります（例：`ja>en`）。同一オリジンのみ、決まった値だけ、接続元ごとに1時間300回までです。
- 国・地域は、その日に初めて数えた訪問者の接続元IPから判定し、国・地域の記号ごとの件数だけを保存します。判定表は公開データ取得用コンテナが DB-IP の IP to Country Lite（CC BY 4.0）を月1回取得し、CHUCKが `GET /api/geoip` で受け取ってメモリ上で使います（6時間ごとに新しい版を確認）。表を読み込むまでと、プライベートIPなど判定できない訪問者は「不明」になります。DB-IPの出典表示とリンクはアクセス解析の画面と[外部データの出典](../DATA_LICENSES.md)に載せています。
- 経路はページを開いたときの `Referer` のドメイン名だけを保存し、検索語やURLの残りは保存しません。サイト内の移動は数えません。パンフレットのQRコードなどには `https://<ドメイン>/?ref=pamphlet` のように名前を付けると、キャンペーンとして数えます（英数字と `_ . -`、40文字まで）。
- 端末・ブラウザ・OSは、その日に初めて数えた訪問者のUser-Agentから大まかな分類（例：スマートフォン／Safari／iOS）だけを保存します。
- 新規と再訪は、`public.js` がブラウザの localStorage に最後に開いた日付だけを保存し、その日の最初の読み込みで `/api/analytics/visit` に送ります（IDは使いません）。
- 表示言語は画面の読み込み後に `public.js` が送るため、すぐに閉じた・JavaScriptが動かない・リンクのプレビューなどで届かなかったアプリの表示は「不明」として数え、表示言語の合計がアプリ（`/`）のページビューと一致するようにしています。他のページ（アンテナ資料の送付など）のページビューは表示言語に含みません。
- 計算の「実行回数」は上限を通ってサーバーが受け付けた回数で、結果が出なかったものも含みます。その内訳として、入力の誤り（400）は「入力エラー」、利用者が止めたものは「中止」、別の計算の実行中（409）は「混雑」、それ以外のエラーは「失敗」に数えます。上限で拒否した回数は実行回数に含みません。管理サイトから実行した計算は利用者の数字に含めず、「計算の利用回数」の「管理サイト」の列に別に数えます。
- 集計は `CHUCK_ANALYTICS_RETENTION_DAYS`（既定400日）を過ぎると削除します。

### レポート（日報・週報・月報）のメール送信

アクセス解析をPDFにまとめ、`CHUCK_REPORT_HOUR_UTC` 時（既定 0 時 = 00:00Z、日本時間9時）にメールで送ります。日付は日本時間です。

| レポート | 送る日 | 集計期間 |
| --- | --- | --- |
| 日報 | 毎日 | 前日 |
| 週報 | 毎週日曜日 | 前の日曜日〜土曜日の1週間 |
| 月報 | 毎月1日 | 前月 |

PDFには主な数値と前の期間との比較、推移のグラフ、経路・キャンペーン・機能・計算・ページ・国・地域・表示言語・端末などの表、曜日・時間帯の表が入ります。日報の表は当日と直近7日間、週報・月報の表は今期と前期（増減つき）です。週報と月報には「傾向の分析」として、前期比、1日平均と最も多かった日、平日と土日の差、最も多い時間帯、直近12週・12か月の傾向（最小二乗法の傾きで増加・横ばい・減少を判定）、リンク元・キャンペーン・機能・国・地域・表示言語・ページで増えた・減った・新しく現れた項目、計算の失敗率と上限による拒否、スマートフォン・タブレットと再訪の割合を文章でまとめ、メール本文にも載せます。月の長さが違うため、月報の前月比は1日平均で比べます。

| 環境変数 | 内容 |
| --- | --- |
| `CHUCK_REPORT_TO` | 送信先のメールアドレス（複数はカンマ区切り）。空なら送りません |
| `CHUCK_SMTP_HOST` / `CHUCK_SMTP_PORT` | SMTPサーバーとポート（既定587） |
| `CHUCK_SMTP_SECURITY` | `starttls`（既定）・`ssl`（ポート465など）・`none` |
| `CHUCK_SMTP_USER` / `CHUCK_SMTP_PASSWORD` | SMTP認証。Gmailなどはアプリパスワードを使います |
| `CHUCK_SMTP_FROM` | 差出人（既定は `CHUCK_SMTP_USER`） |
| `CHUCK_REPORT_HOUR_UTC` | 送信する時刻（UTCの時、0〜23） |
| `CHUCK_REPORT_SITE` | PDFのヘッダーに載せるサイト名（任意） |

- 送信済みのレポートはデータベース（`analytics_mail`）に記録し、同じレポートを二度送りません。失敗したときは30分ごとに5回まで再試行します。サーバーが送信時刻に止まっていた場合は、同じ日のうちに起動すれば送ります。
- 管理サイトの「アクセス解析」の下にある「レポートのメール送信」で、設定の状態と送信の履歴を確認し、日報（昨日）・週報（先週）・月報（先月）のPDFのダウンロード（`/api/admin/analytics-report.pdf?kind=daily|weekly|monthly&day=YYYY-MM-DD`、`day` は期間の最終日、月報はその月の任意の日）とテスト送信ができます。
- PDFの日本語は、PDFビューアーに標準で入っている日本語フォント（HeiseiKakuGo-W5）を指定し、フォントを埋め込んでいません。Adobe Acrobat・macOS・iOS・Chrome などで表示できます。

## 検索エンジン（Google検索など）

公開サイトはGoogle検索などに載るよう、次を返します（`app/seo.py`）。管理サイト（管理者ヘッダー付き）の応答には `X-Robots-Tag: noindex, nofollow` を付け、`robots.txt` は全体を拒否します。

- アプリの画面（`/`）に、説明文（`meta description`）、正規URL（`canonical`）、言語ごとのURLを示す `hreflang`、SNS共有用のOpen Graph、schema.orgの `WebApplication` の構造化データを加えます
- 言語ごとのURLは、日本語が `/`、ほかが `/?lang=en` のようになります。`?lang=` の付いたURLを開くと、その言語で表示します（保存はしません。画面で言語を選び直すと、アドレスもその言語に変わります）。検索結果には、検索した人の言語の版が出ます
- `/robots.txt` は `/api/` と管理用ページを除いてクロールを許可し、サイトマップの場所を示します
- `/sitemap.xml` は8言語のアプリ画面とデータのライセンスのページを載せます

| 環境変数 | 内容 |
| --- | --- |
| `CHUCK_SITE_URL` | 公開サイトのURL（例：`https://chuck.example.org`）。正規URL・サイトマップに使います。空ならリバースプロキシが渡す `Host` から `https://<Host>` とします |
| `CHUCK_GOOGLE_SITE_VERIFICATION` | Google Search Consoleの所有権確認（HTMLタグ）の `content` の値。設定するとアプリの画面に `<meta name="google-site-verification">` を入れます |
| `CHUCK_BING_SITE_VERIFICATION` | Bing Webmaster Toolsの所有権確認（`msvalidate.01`）の値 |

Google検索に早く載せるには、次の手順でSearch Consoleに登録します。

1. [Google Search Console](https://search.google.com/search-console) で「URLプレフィックス」に公開サイトのURL（末尾の `/` まで）を入力します
2. 確認方法で「HTMLタグ」を選び、表示された `content="..."` の値を `.env` の `CHUCK_GOOGLE_SITE_VERIFICATION` に設定して、`docker compose -f compose.yaml -f compose.public.yaml up -d` で反映してから「確認」を押します
3. 左のメニューの「サイトマップ」で `sitemap.xml` を送信します
4. 「URL検査」で `/` を検査し、「インデックス登録をリクエスト」を押します。載るまでは数日から数週間かかります

公開サイトは2026年12月に `https://168-110-7-225.sslip.io` から `https://chuck.ueemon.com` へ移します（次の節）。Search Consoleには新しいアドレスで登録します。

## ドメイン

| 用途 | アドレス |
| --- | --- |
| 公開サイト | `https://chuck.ueemon.com` |
| 管理サイト | `https://admin.chuck.ueemon.com` |
| 取得用コンテナの管理画面 | `https://data.chuck.ueemon.com` |
| 旧アドレス | `https://168-110-7-225.sslip.io`（新しいアドレスへ恒久的に転送） |

DNSには、サーバーのIPアドレス（`168.110.7.225`）を指すAレコードを2つ置きます。

| 種類 | 名前 | 値 |
| --- | --- | --- |
| A | `chuck` | `168.110.7.225` |
| A | `*.chuck` | `168.110.7.225` |

`*.chuck` で `admin.chuck`・`data.chuck` などのサブドメインがすべて同じサーバーに届きます。TLS証明書はCaddyがLet's Encryptから自動で取得するので、DNSが届いていて80番と443番が開いていれば、手作業はいりません。

サーバーでの切り替え：

1. `dig +short chuck.ueemon.com` と `dig +short admin.chuck.ueemon.com` が `168.110.7.225` を返すのを確かめます
2. Caddyfileの `168-110-7-225.sslip.io` を `chuck.ueemon.com` に置き換え（`CHUCK_DOMAIN` を使っているなら、その値を変えます）、旧アドレスを転送するブロックを足します。旧アドレスの証明書を取り直せるよう、転送のブロックは残しておきます。紙のパンフレットのQRコードや、検索エンジンが覚えた旧アドレスも新しいアドレスに届きます

    ```caddyfile
    168-110-7-225.sslip.io {
    	redir https://chuck.ueemon.com{uri} permanent
    }
    admin.168-110-7-225.sslip.io {
    	redir https://admin.chuck.ueemon.com{uri} permanent
    }
    data.168-110-7-225.sslip.io {
    	redir https://data.chuck.ueemon.com{uri} permanent
    }
    ```

    旧アドレスのサブドメインは、今のCaddyfileにあるものだけを書きます（ワイルドカードの `*.` はDNS認証が要るので使いません）。

3. `.env` に `CHUCK_SITE_URL=https://chuck.ueemon.com` を足し、`docker compose -f compose.yaml -f compose.public.yaml up -d` とCaddyの再読み込み（`caddy reload` など）を行います
4. 外部に登録したアドレスを新しいものに変えます：GitHub SponsorsのWebhookのPayload URL（`https://chuck.ueemon.com/api/sponsors/webhook`、[SPONSORS_SETUP.md](SPONSORS_SETUP.md)）、`CHUCK_CONTACT_URL` や `CHUCK_DONATION_URL` に旧アドレスを入れていればその値、外部のNMEA送信元やシリアルブリッジの `--host`（IPアドレスのままでも届きます）

## 起動

```sh
docker compose -f compose.yaml -f compose.public.yaml up -d --build
```

`.env` に `CHUCK_ADMIN_SECRET` を設定します（例：`openssl rand -hex 32`）。同じ値をリバースプロキシにも渡します。

公開データの取得用コンテナとのAPI連携用に、`.env` に `HF_PUBLIC_DATA_TOKEN`（32文字以上、例：`openssl rand -hex 24`）も設定します。未設定のときは起動（自動更新を含む）が止まります。2026-10-31の更新から必要です（[PUBLIC_DATA.md](PUBLIC_DATA.md)）。

## 本家の変更を取り込む

```sh
git remote add upstream https://github.com/UeEmon/VOCAP-COMPATIBILITY-.git  # 初回のみ
git fetch upstream
git merge upstream/main
python3 -m unittest discover -s tests
```

本家で `index.html` の `<script src="app.js"></script>` が変わった場合、`public_server.py` は500を返して差し込みの失敗を知らせます。そのときは差し込み位置を合わせてください。本家で `i18n-messages.js` の読み込みタグが変わった場合は公開版の翻訳が読み込まれず、追加した文言が日本語のままになります。本家で新しいAPIが増えた場合は、管理者限定にすべきかを確認し、`ADMIN_GET`／`ADMIN_POST` に追加します。

## 公開リポジトリへの同期

開発はこの非公開リポジトリ CHUCK-public-dev で行い、利用者が見る公開リポジトリ [UeEmon/CHUCK-public-](https://github.com/UeEmon/CHUCK-public-) には履歴を持たない写しを置きます。main が更新されると、`.github/workflows/publish.yml` が公開リポジトリへ main と同じ中身のコミットを1つ足します。Oracle Cloud の本番は公開リポジトリを5分おきに取り込むため、マージしてから数分で本番にも反映されます。

- 書き込みには公開リポジトリのデプロイキー（書き込み可）を使います。秘密鍵はこのリポジトリの Secret `PUBLIC_DEPLOY_KEY` にだけ置きます。
- 公開リポジトリに直接入った変更があると、上書きで消さないように同期を止めます。その変更をこのリポジトリに取り込めば、次の同期から再開します。
- 手動で同期し直すときは、Actions の Publish を Run workflow で実行します。

## PR での試験

main への PR では `.github/workflows/test.yml` が `python -m unittest discover -s tests` を実行します。main に入ると公開版と本番へそのまま写るので、マージ前にこの試験が通っていることを確かめてください。同梱エンジンのビルドや ffmpeg が要る試験はここでは飛ばされるため、それらに触る変更は手元でも試験を回してください。

## 本家への自動マージ

main が更新されると、`.github/workflows/upstream.yml` が本家 [UeEmon/VOCAP-COMPATIBILITY-](https://github.com/UeEmon/VOCAP-COMPATIBILITY-) の main へこのリポジトリの main を git merge します。開発版・公開版に入った機能は、これで本家にも入ります。本家だけの変更（海自の参考プリセットなど）はマージなので消えません。

- マージ後に本家で `python -m unittest discover -s tests` を実行し、通ったときだけ本家の main に push します。
- 衝突したときや試験が通らないときは本家の main を変えず、このリポジトリの main を本家の `sync/chuck-public-dev` ブランチに置いて失敗にします。本家でそのブランチを手で取り込めば、次のマージから再開します。
- 書き込みには本家のデプロイキー（書き込み可）を使います。秘密鍵はこのリポジトリの Secret `UPSTREAM_DEPLOY_KEY` にだけ置きます。
- 手動でマージし直すときは、Actions の Merge into upstream を Run workflow で実行します。
