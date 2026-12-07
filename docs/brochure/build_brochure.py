#!/usr/bin/env python3
"""Build the CHUCK brochure (ja / en) as A4 HTML; render_brochure.cjs prints it to PDF.

Needs segno (pip install segno) and the Noto Sans CJK JP font. See docs/brochure/README.md.
Usage: python3 docs/brochure/build_brochure.py [repository URL for the QR code]
"""
import base64, sys, pathlib, segno, io

REPO = pathlib.Path(__file__).resolve().parents[2]
SHOTS = REPO / 'docs/manual/images'
OUT = REPO / 'dist/brochure'
OUT.mkdir(parents=True, exist_ok=True)

SITE_URL = 'https://168-110-7-225.sslip.io'
REPO_URL = sys.argv[1] if len(sys.argv) > 1 else 'https://github.com/UeEmon/CHUCK-public-'


def img(path):
    data = pathlib.Path(path).read_bytes()
    return 'data:image/png;base64,' + base64.b64encode(data).decode()


# Screens taken for the brochure itself; the rest come from the manual's screens.
ASSETS = REPO / 'docs/brochure/images'


def shot(lang, name):
    local = ASSETS / lang / name
    return img(local if local.exists() else SHOTS / lang / name)


def qr(url):
    q = segno.make(url, error='m')
    buf = io.BytesIO()
    q.save(buf, kind='png', scale=24, border=2, dark='#0b2540')
    return '<img class="qrimg" src="data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode() + '">'


T = {
'ja': dict(
    lang='ja', font="'Noto Sans CJK JP', 'Noto Sans JP', sans-serif",
    provisional='仮称', beta='BETA ベータテスト中',
    expand='Coverage &amp; HF Usability Calculation Kit',
    kicker='HF電波伝搬予測・通信運用支援システム',
    headline='「届くかどうか」を、<br>運用の判断に。',
    lead='CHUCKは、実績あるVOACAP計算エンジンをそのまま使い、HF回線の伝搬予測を<b>通信運用の計画・判断</b>に直結させるWebアプリケーションです。周波数の選定、受信局の切替、送信電力、拠点配置、当日の宇宙天気まで、運用者が知りたい形で答えます。',
    pillars=[
        ('VOACAP完全互換', '同梱のVOACAPエンジン（voacapl）を改変せずに実行。VOACAP Online for Marine HFとの比較で2,160点すべてのREL・受信電力が一致。'),
        ('通信運用に主眼', '予測結果から24時間の運用周波数計画、受信局の切替、必要電力、拠点候補まで。打合せ用の報告書もワンクリックで印刷。'),
        ('どこでも動く', 'Dockerで起動するWebアプリ。地図とエンジンを同梱し、構築後はオフラインでも計算可能。画面は8言語に対応。'),
    ],
    name_note='「CHUCK」は仮称です。正式名称は決定次第お知らせします。',
    p2_title='VOACAPエンジン完全互換',
    p2_lead='計算の中身は、世界中の短波通信で使われてきたVOACAP（Voice of America Coverage Analysis Program）そのものです。CHUCKは公開されているエンジンをソースから構築して同梱し、入力カードと出力をそのまま扱います。独自の近似計算に置き換えていないため、既存のVOACAPの結果と同じ数値で議論できます。',
    val_title='検証結果',
    val_rows=[
        ('VOACAP Online for Marine HF', '10条件・2,160点', 'REL・受信電力の差 <b>すべて0</b>'),
        ('VOACAPエンジンの直接実行', '3経路・360点', '差 <b>0</b>'),
        ('計算方式', 'Method 30（既定）／21／22', 'CCIR係数・吸収モード選択可'),
    ],
    val_note='検証：東京から札幌・グアム・シンガポール・ホノルル・ロンドンの5経路、SSN・月・電波型式・電力・雑音を変えた条件（2026年10月）。VOACAP入力カード・生出力も保存・出力できます。',
    p2_features=[
        ('08-heatmap.png', '周波数×時刻の信頼度', '最大11周波数×24時間のREL・SNRをヒートマップで一覧。セルを選ぶと、その時刻の詳細と推奨周波数を表示。'),
        ('14-chart.png', 'Propagation Chart', 'UTC×周波数のREL／SNRと経路別MUFを1枚に。RX切替やSVG保存にも対応。'),
        ('11b-today.png', '今日の状況での確認', '月間予測に、今日の宇宙天気（フレア・地磁気嵐・オーロラ帯）で悪化しそうな時刻と周波数の印を重ねます。'),
    ],
    p3_title='予測を、運用計画へ。',
    p3_lead='「どの周波数を、いつ、どの局で、何Wで」。運用の現場で必要になる問いに、VOACAPの結果から直接答えます。',
    p3_features=[
        ('12-plan.png', '24時間の運用周波数計画', '目標RELを満たす時間を最大にしつつ、周波数の切替回数を最少にする計画を自動作成。CSV出力・印刷対応。'),
        ('18-diversity-heatmap.png', 'ダイバーシティー受信', '1つの送信を最大8か所の受信局で比較し、時間帯ごとに使う周波数と受信局を選択。'),
        ('21-mesh-matrix.png', '拠点間メッシュ', '最大8拠点・56経路の全方向のRELをマトリックスで表示。共通周波数の計画も作成。'),
        ('25-power.png', '必要な送信電力', '10 W〜10 kWの10段階で逆算し、時刻・周波数ごとに目標RELに届く最小電力を表示。'),
        ('15-coverage-map.png', 'カバー範囲', 'VOACAPのエリア計算で、信号強度・SNR・RELを地図に表示。最大3か所の送信所を重ねて空白域を確認。'),
        ('43-space-weather-now.png', '宇宙天気の実況・予報', 'NOAA・NICT等の公開データからR/S/G、Kp、D-RAP、距離別MUFをひと目で。'),
    ],
    p3_more_title='このほかにも',
    p3_more=['12か月予測（季節変化）', '拠点の候補（受信・中継地点の比較）', '船舶・航空機の位置（NMEA等）をTX/RXに反映', '保存条件を最新SSNで定時再計算し悪化を通知', '2件の予測の比較', '報告書の印刷（A4）', 'アンテナカタログとAI-OCR登録', '電波型式・占有帯域幅からの要求SNR換算'],
    p4_title='ベータテストにご参加ください',
    p4_lead='CHUCKは現在ベータテスト中です。試験運用サイトでそのままお試しいただけます。使い勝手や計算結果についてのご意見・不具合報告をお待ちしています。',
    qr_site='試験運用サイト', qr_repo='GitHubリポジトリ',
    qr_site_sub='ブラウザですぐに試せます', qr_repo_sub='ソースコード・操作要領・自分のPCでの起動方法',
    spec_title='主な仕様',
    specs=[
        ('計算エンジン', 'VOACAP（voacapl 0.7.7）同梱'),
        ('周波数', '2〜30 MHz、最大11周波数（0.001 MHz単位）'),
        ('構成', 'TX 1局＋RX 1〜8局／メッシュ最大8拠点'),
        ('出力', 'CSV・JSON・VOACAP入力カード・生出力・印刷用報告書'),
        ('動作環境', 'Docker（Windows／macOS／Linux）、最新のWebブラウザ'),
        ('画面言語', '日本語・英語・仏・西・伊・葡・独・韓'),
        ('ライセンス', 'MIT License（同梱ソフト・データは各ライセンス）'),
    ],
    notice_title='ご利用にあたって',
    notices=[
        '「CHUCK」は仮称であり、正式名称は未定です。',
        '本システムはベータ版です。機能・画面・URLは予告なく変更することがあります。',
        'VOACAPは月間統計モデルです。瞬時の電離圏変動や磁気嵐、地形、実機の設置条件を完全には反映しません。',
        '推奨周波数は入力した候補からの選択であり、周波数割当や運用許可を判定するものではありません。',
        '元のVOACAP Online（Marine）サイトの画面・JavaScript・サーバー処理は使用していません。',
    ],
    footer='CHUCK（仮称）ベータ版　2026年12月',
    mach='操作要領（PDF）は8言語で提供。アプリ画面上部からダウンロードできます。',
),
'en': dict(
    lang='en', font="'Noto Sans', 'Noto Sans CJK JP', sans-serif",
    provisional='working name', beta='BETA · now in beta testing',
    expand='Coverage &amp; HF Usability Calculation Kit',
    kicker='HF propagation prediction &amp; communications operations support',
    headline='From “will it get through?”<br>to an operational decision.',
    lead='CHUCK runs the proven VOACAP engine as-is and turns HF circuit predictions into <b>communications planning and operational decisions</b>: which frequency, which receive site, how much power, where to put a station, and what today’s space weather means.',
    pillars=[
        ('Fully VOACAP-compatible', 'Runs the bundled, unmodified VOACAP engine. All 2,160 test points matched VOACAP Online for Marine HF in REL and power.'),
        ('Built for operations', 'From prediction to a 24-hour frequency plan, receive-site switching, required power and site selection. Printable reports.'),
        ('Runs anywhere', 'A Docker web app with bundled maps and engine: works offline after setup. Interface in 8 languages.'),
    ],
    name_note='“CHUCK” is a working name. The final name will be announced once decided.',
    p2_title='Fully compatible with the VOACAP engine',
    p2_lead='Under the hood is VOACAP (Voice of America Coverage Analysis Program), the model HF communicators around the world have relied on for decades. CHUCK builds the public engine from source, bundles it and works with its input cards and output directly. Nothing is replaced with an in-house approximation, so results can be discussed with the same numbers as any other VOACAP run.',
    val_title='Validation',
    val_rows=[
        ('VOACAP Online for Marine HF', '10 cases · 2,160 points', 'REL and received power: <b>zero difference</b>'),
        ('Direct VOACAP engine run', '3 paths · 360 points', '<b>Zero</b> difference'),
        ('Methods', 'Method 30 (default) / 21 / 22', 'CCIR coefficients, selectable absorption mode'),
    ],
    val_note='Validated on five paths from Tokyo (Sapporo, Guam, Singapore, Honolulu, London), varying SSN, month, emission, power and noise (October 2026). VOACAP input cards and raw output can be saved and exported.',
    p2_features=[
        ('08-heatmap.png', 'Reliability by frequency and hour', 'REL and SNR for up to 11 frequencies over 24 hours in one heatmap. Select a cell for that hour’s details and the recommended frequency.'),
        ('14-chart.png', 'Propagation Chart', 'REL/SNR by UTC and frequency with MUF per path on a single chart. Switch RX and save as SVG.'),
        ('11b-today.png', 'Today’s conditions check', 'Overlays the monthly prediction with marks where today’s space weather (flares, geomagnetic storms, auroral zone) is likely to degrade the circuit.'),
    ],
    p3_title='From prediction to operating plan.',
    p3_lead='“Which frequency, when, at which station, with how many watts?” CHUCK answers the questions operators actually ask, straight from VOACAP results.',
    p3_features=[
        ('12-plan.png', '24-hour frequency plan', 'Builds a plan that maximises hours meeting the target REL while minimising frequency changes. Export to CSV or print.'),
        ('18-diversity-heatmap.png', 'Receive diversity', 'Compare one transmission at up to 8 receive sites and choose the frequency and site for each time block.'),
        ('21-mesh-matrix.png', 'Station mesh', 'REL in every direction among up to 8 stations (56 paths) as a matrix, with a common-frequency plan.'),
        ('25-power.png', 'Required transmit power', 'Steps through 10 W to 10 kW and shows the minimum power that reaches the target REL for each hour and frequency.'),
        ('15-coverage-map.png', 'Coverage', 'VOACAP area calculation of signal, SNR and REL on the map. Overlay up to 3 transmitter sites to find coverage gaps.'),
        ('43-space-weather-now.png', 'Space weather now &amp; forecast', 'R/S/G scales, Kp, D-RAP and MUF by distance from NOAA, NICT and other public sources at a glance.'),
    ],
    p3_more_title='And more',
    p3_more=['12-month prediction (seasonal change)', 'Site candidates (receive or relay)', 'Ship and aircraft positions (NMEA etc.) as TX/RX', 'Scheduled re-calculation with the latest SSN and alerts', 'Compare two predictions', 'Printable A4 reports', 'Antenna catalogue with AI-OCR import', 'Required SNR from emission class and bandwidth'],
    p4_title='Join the beta test',
    p4_lead='CHUCK is currently in beta testing. You can try it right away on the trial site. We welcome your feedback on usability and results, and reports of any problems.',
    qr_site='Trial site', qr_repo='GitHub repository',
    qr_site_sub='Try it in your browser', qr_repo_sub='Source code, manual and setup guide',
    spec_title='Key specifications',
    specs=[
        ('Engine', 'VOACAP (voacapl 0.7.7), bundled'),
        ('Frequencies', '2–30 MHz, up to 11 (0.001 MHz steps)'),
        ('Configuration', '1 TX + 1–8 RX / mesh of up to 8 stations'),
        ('Output', 'CSV, JSON, VOACAP input card, raw output, printable report'),
        ('Requirements', 'Docker (Windows / macOS / Linux) and a modern browser'),
        ('Languages', 'Japanese, English, French, Spanish, Italian, Portuguese, German, Korean'),
        ('License', 'MIT License (bundled software and data under their own licenses)'),
    ],
    notice_title='Please note',
    notices=[
        '“CHUCK” is a working name; the official name has not yet been decided.',
        'This is a beta version. Features, screens and URLs may change without notice.',
        'VOACAP is a monthly statistical model. It does not fully reflect short-term ionospheric changes, storms, terrain or actual installation conditions.',
        'Recommended frequencies are chosen from the candidates you enter; CHUCK does not judge frequency assignments or licensing.',
        'CHUCK does not use the interface, JavaScript or server code of the VOACAP Online (Marine) website.',
    ],
    footer='CHUCK (working name) · Beta · December 2026',
    mach='The operation manual (PDF) is available in 8 languages from the top of the app.',
),
}

CSS = r"""
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { font-family: %(font)s; color: #14243a; font-size: 9.6pt; line-height: 1.6;
  -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.page { width: 210mm; height: 297mm; position: relative; overflow: hidden; page-break-after: always; background: #fff; }
.page:last-child { page-break-after: auto; }
.navy { color: #0b2540; }
.teal { color: #0f9d8f; }
h2 { font-size: 20pt; margin: 0 0 3mm; color: #0b2540; line-height: 1.3; letter-spacing: .01em; }
h2 .bar { display:inline-block; width: 6mm; height: 1.6mm; background:#13c2a9; vertical-align: middle; margin-right: 3mm; border-radius: 1mm; }
h3 { font-size: 11.5pt; margin: 0 0 1mm; color: #0b2540; }
p { margin: 0 0 2mm; }
.shot { width: 100%%; display: block; border-radius: 2mm; border: .3mm solid #c9d4e2; background: #0e1726; }
.crop { overflow: hidden; border-radius: 2mm; border: .3mm solid #c9d4e2; background:#0e1726; }
.crop img { width: 100%%; display:block; }

/* cover */
.cover { background: linear-gradient(165deg, #071a2e 0%%, #0b2a4a 55%%, #0d3a5c 100%%); color: #e8f1fa; }
.cover .waves { position:absolute; inset:0; opacity:.18; }
.cover .inner { position: relative; padding: 16mm 16mm 0; }
.brand { display:flex; align-items:center; gap: 5mm; }
.brand img { width: 22mm; height: 22mm; border-radius: 4mm; }
.brand .name { font-family: 'Noto Sans', sans-serif; font-size: 40pt; font-weight: 800; letter-spacing: .06em; line-height: 1; color:#fff; }
.brand .prov { font-size: 11pt; font-weight: 500; color: #9fd8cf; margin-left: 2mm; letter-spacing: 0; vertical-align: 6pt; }
.brand .expand { font-family: 'Noto Sans', sans-serif; font-size: 9.5pt; color: #9bb3cc; letter-spacing: .04em; margin-top: 1.5mm; }
.beta { position:absolute; top: 16mm; right: 16mm; background:#f5b300; color:#1b1300; font-weight: 800; font-size: 10pt; padding: 1.6mm 4mm; border-radius: 10mm; letter-spacing:.04em; }
.kicker { margin-top: 12mm; font-size: 11pt; color: #13c2a9; font-weight: 700; letter-spacing: .05em; }
.headline { font-size: %(hsize)s; font-weight: 800; line-height: 1.3; margin: 2mm 0 5mm; color: #fff; }
.lead { font-size: 10.4pt; color: #cfdced; max-width: 175mm; line-height: 1.75; }
.lead b { color: #fff; }
.hero { position: absolute; left: 16mm; right: 16mm; top: 113mm; height: 124mm; overflow:hidden; border-radius: 2.5mm; box-shadow: 0 3mm 9mm rgba(0,0,0,.45); border: .4mm solid #2b4a6b; }
.hero img { width: 100%%; height:100%%; object-fit: cover; object-position: top; display:block; }
.pillars { position:absolute; left: 16mm; right: 16mm; bottom: 17mm; display: grid; grid-template-columns: repeat(3, 1fr); gap: 4mm; }
.pillar { background: rgba(255,255,255,.07); border: .3mm solid rgba(159,216,207,.35); border-radius: 2.5mm; padding: 3.5mm 4mm; }
.pillar h3 { color: #fff; font-size: 11.5pt; margin-bottom: 1.2mm; }
.pillar h3:before { content:''; display:inline-block; width:2.2mm; height:2.2mm; background:#13c2a9; border-radius:50%%; margin-right:2mm; vertical-align: middle; }
.pillar p { font-size: 8.4pt; color: #c3d3e4; margin: 0; line-height: 1.55; }
.cover .foot { position:absolute; left:16mm; right:16mm; bottom: 8mm; font-size: 8pt; color:#8fa7c0; display:flex; justify-content: space-between; }

/* inner pages */
.ip { padding: 15mm 16mm 0; }
.pfoot { position:absolute; left:16mm; right:16mm; bottom: 8mm; font-size: 7.6pt; color:#7a8ba0; display:flex; justify-content: space-between; border-top: .3mm solid #dfe6ee; padding-top: 2mm; }
.leadp { font-size: 10pt; color:#2c3e55; line-height: 1.75; }
.valbox { display:grid; grid-template-columns: 1fr; gap: 0; margin: 4mm 0 2mm; border-radius: 2.5mm; overflow:hidden; border: .3mm solid #b9e6df; }
.valhead { background: #0b2540; color:#fff; padding: 2.5mm 4mm; font-weight: 700; font-size: 10.5pt; display:flex; justify-content: space-between; align-items: center; }
.valhead .big { color:#13c2a9; font-size: 10pt; }
.valrow { display:grid; grid-template-columns: 1.25fr 1fr 1.25fr; padding: 2.2mm 4mm; border-top: .3mm solid #dcefeb; background:#f3fbf9; font-size: 9pt; }
.valrow b { color:#0a8a7b; }
.small { font-size: 7.8pt; color:#5d6f86; line-height: 1.55; }
.feat3 { display:grid; grid-template-columns: 1fr; gap: 4.5mm; margin-top: 5mm; }
.frow { display:grid; grid-template-columns: 92mm 1fr; gap: 5mm; align-items: center; }
.frow .crop { height: 49mm; }
.frow h3 { font-size: 12pt; }
.frow p { font-size: 9.2pt; color:#2c3e55; }
.num { display:inline-block; font-family:'Noto Sans',sans-serif; font-weight:800; color:#13c2a9; font-size: 9pt; letter-spacing:.05em; margin-bottom: .5mm; }

.grid6 { display:grid; grid-template-columns: 1fr 1fr; gap: 4mm 5mm; margin-top: 4mm; }
.card { border: .3mm solid #d6dfea; border-radius: 2.5mm; overflow: hidden; background:#fff; }
.card .crop { border: none; border-radius: 0; height: 37mm; }
.card .tx { padding: 2.4mm 3.5mm 3mm; }
.card h3 { font-size: 10.8pt; margin-bottom: .6mm; }
.card p { font-size: 8.3pt; color:#2c3e55; margin: 0; line-height: 1.5; }
.more { margin-top: 4mm; background:#f1f5fa; border-radius: 2.5mm; padding: 3mm 4mm; }
.more h3 { font-size: 10pt; margin-bottom: 1.5mm; }
.more ul { margin:0; padding:0; list-style:none; display:grid; grid-template-columns: 1fr 1fr; gap: .8mm 6mm; font-size: 8.4pt; }
.more li:before { content:'✓'; color:#0f9d8f; font-weight:700; margin-right: 1.8mm; }

/* back */
.qrwrap { display:grid; grid-template-columns: 1fr 1fr; gap: 6mm; margin-top: 6mm; }
.qrcard { border: .5mm solid #0b2540; border-radius: 3mm; padding: 5mm; text-align:center; }
.qrcard.site { border-color: #0f9d8f; background: #f1fbf9; }
.qrcard .lbl { font-size: 13pt; font-weight: 800; color:#0b2540; }
.qrcard .sub { font-size: 8.6pt; color:#4b5e75; margin-bottom: 3mm; min-height: 5mm; }
.qrcard .qrimg { width: 54mm; height: 54mm; image-rendering: pixelated; display:block; margin: 0 auto; }
.qrcard .url { font-family: 'Noto Sans Mono', 'DejaVu Sans Mono', monospace; font-size: 8.6pt; color:#0b2540; margin-top: 2.5mm; word-break: break-all; }
.tag { display:inline-block; background:#f5b300; color:#1b1300; font-weight:800; font-size:7.6pt; padding: .4mm 2.4mm; border-radius: 5mm; margin-left: 1.5mm; vertical-align: 2pt; }
.two { display:grid; grid-template-columns: 1.08fr 1fr; gap: 7mm; margin-top: 7mm; }
table.spec { width:100%%; border-collapse: collapse; font-size: 8.5pt; }
table.spec th { text-align:left; color:#0b2540; width: 25mm; vertical-align: top; padding: 1.5mm 2mm 1.5mm 0; border-bottom: .3mm solid #e1e8f0; white-space: nowrap; }
table.spec td { padding: 1.5mm 0; border-bottom: .3mm solid #e1e8f0; color:#2c3e55; }
.notice { background:#fff8e6; border-left: 1.4mm solid #f5b300; padding: 3mm 4mm; border-radius: 0 2mm 2mm 0; }
.notice ul { margin: 0; padding-left: 4.5mm; font-size: 8.3pt; color:#3d3322; line-height: 1.6; }
.notice li { margin-bottom: 1mm; }
.backband { position:absolute; left:0; right:0; bottom:0; height: 34mm; background: linear-gradient(165deg, #071a2e, #0d3a5c); color:#dce8f5; padding: 7mm 16mm; display:flex; align-items:center; gap: 5mm; }
.backband img { width: 16mm; height: 16mm; border-radius: 3mm; }
.backband .n { font-family:'Noto Sans',sans-serif; font-weight:800; font-size: 20pt; letter-spacing:.06em; color:#fff; line-height:1; }
.backband .e { font-size: 8.4pt; color:#9bb3cc; }
.backband .r { margin-left:auto; text-align:right; font-size: 8.2pt; color:#9bb3cc; }
"""

WAVES = '''<svg class="waves" viewBox="0 0 210 297" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
<g fill="none" stroke="#13c2a9" stroke-width="0.35">
<path d="M-10 92 C 40 40, 90 40, 140 92 S 240 144, 260 92"/>
<path d="M-10 98 C 40 52, 90 52, 140 98 S 240 144, 260 98"/>
<path d="M-10 104 C 40 64, 90 64, 140 104 S 240 144, 260 104"/>
<path d="M30 297 Q 105 180 180 297"/><path d="M50 297 Q 105 200 160 297"/><path d="M70 297 Q 105 220 140 297"/>
</g></svg>'''


def crop_img(src, pos='top', fit='cover'):
    return f'<div class="crop"><img src="{src}" style="object-fit:{fit};object-position:{pos};height:100%;"></div>'


def build(lang):
    t = T[lang]
    sl = lang
    icon = img(REPO / 'docs/images/chuck-icon.png')
    css = CSS % dict(font=t['font'], hsize='27pt' if lang == 'ja' else '24pt')
    pg = lambda n: f'<div class="pfoot"><span>{t["footer"]}</span><span>{n} / 4</span></div>'

    pillars = ''.join(f'<div class="pillar"><h3>{h}</h3><p>{p}</p></div>' for h, p in t['pillars'])
    cover = f'''<section class="page cover">{WAVES}
<div class="beta">{t["beta"]}</div>
<div class="inner">
 <div class="brand"><img src="{icon}"><div><div class="name">CHUCK<span class="prov">（{t["provisional"]}）</span></div><div class="expand">{t["expand"]}</div></div></div>
 <div class="kicker">{t["kicker"]}</div>
 <div class="headline">{t["headline"]}</div>
 <div class="lead">{t["lead"]}</div>
</div>
<div class="hero"><img src="{shot(sl, "01-start.png")}"></div>
<div class="pillars">{pillars}</div>
<div class="foot"><span>{t["name_note"]}</span><span>1 / 4</span></div>
</section>'''
    if lang == 'en':
        cover = cover.replace('（', ' (').replace('）', ')')

    vrows = ''.join(f'<div class="valrow"><span>{a}</span><span>{b}</span><span>{c}</span></div>' for a, b, c in t['val_rows'])
    f2 = ''
    for i, (f, h, p) in enumerate(t['p2_features'], 1):
        f2 += f'<div class="frow">{crop_img(shot(sl, f))}<div><span class="num">0{i}</span><h3>{h}</h3><p>{p}</p></div></div>'
    p2 = f'''<section class="page"><div class="ip">
<h2><span class="bar"></span>{t["p2_title"]}</h2>
<p class="leadp">{t["p2_lead"]}</p>
<div class="valbox"><div class="valhead"><span>{t["val_title"]}</span><span class="big">VOACAP ✓</span></div>{vrows}</div>
<p class="small">{t["val_note"]}</p>
<div class="feat3">{f2}</div>
</div>{pg(2)}</section>'''

    cards = ''
    for f, h, p in t['p3_features']:
        cards += f'<div class="card">{crop_img(shot(sl, f), "left center" if f=="12-plan.png" else "top")}<div class="tx"><h3>{h}</h3><p>{p}</p></div></div>'
    more = ''.join(f'<li>{m}</li>' for m in t['p3_more'])
    p3 = f'''<section class="page"><div class="ip">
<h2><span class="bar"></span>{t["p3_title"]}</h2>
<p class="leadp">{t["p3_lead"]}</p>
<div class="grid6">{cards}</div>
<div class="more"><h3>{t["p3_more_title"]}</h3><ul>{more}</ul></div>
</div>{pg(3)}</section>'''

    specs = ''.join(f'<tr><th>{a}</th><td>{b}</td></tr>' for a, b in t['specs'])
    notices = ''.join(f'<li>{n}</li>' for n in t['notices'])
    p4 = f'''<section class="page"><div class="ip">
<h2><span class="bar"></span>{t["p4_title"]}</h2>
<p class="leadp">{t["p4_lead"]}</p>
<div class="qrwrap">
 <div class="qrcard site"><div class="lbl">{t["qr_site"]}<span class="tag">BETA</span></div><div class="sub">{t["qr_site_sub"]}</div>{qr(SITE_URL)}<div class="url">{SITE_URL}</div></div>
 <div class="qrcard"><div class="lbl">{t["qr_repo"]}</div><div class="sub">{t["qr_repo_sub"]}</div>{qr(REPO_URL)}<div class="url">{REPO_URL}</div></div>
</div>
<div class="two">
 <div><h3>{t["spec_title"]}</h3><table class="spec">{specs}</table><p class="small" style="margin-top:2mm">{t["mach"]}</p></div>
 <div><h3>{t["notice_title"]}</h3><div class="notice"><ul>{notices}</ul></div></div>
</div>
</div>
<div class="backband"><img src="{icon}"><div><div class="n">CHUCK</div><div class="e">{t["expand"]}</div></div><div class="r">{t["footer"]}<br>4 / 4</div></div>
</section>'''

    html = f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8"><title>CHUCK brochure ({lang})</title><style>{css}</style></head><body>{cover}{p2}{p3}{p4}</body></html>'
    (OUT / f'CHUCK_Brochure_{lang}.html').write_text(html, encoding='utf-8')


for l in ('ja', 'en'):
    build(l)
print('ok', REPO_URL)
