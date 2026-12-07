# 紹介パンフレット

CHUCK（仮称）の紹介パンフレットです。A4・4ページのPDFで、日本語版と英語版があります。
アプリ画面上部の「パンフレット（PDF）」から、日本語の画面では日本語版、それ以外の言語では英語版をダウンロードできます。

- [日本語版](../../app/static/brochure/CHUCK_Brochure_ja.pdf)
- [英語版](../../app/static/brochure/CHUCK_Brochure_en.pdf)

内容は、名称が仮称であること、ベータテスト中であること、VOACAPエンジンとの互換性（[検証記録](../VALIDATION.md)）、通信運用向けの機能、試験運用サイトとGitHubリポジトリのQRコード、主な仕様と注意事項です。

## 作り直す

本文は `build_brochure.py` の中にあります。画面図は操作要領の画面図（`docs/manual/images/<言語>/`）を使い、`images/<言語>/` に同じ名前の図があればそちらを使います。`images/` の「運用周波数の24時間計画」（12-plan.png）は、パンフレット用に撮り直したものです。

```sh
pip install segno            # QRコード
python3 docs/brochure/build_brochure.py https://github.com/UeEmon/CHUCK-public-
NODE_PATH=<Playwright package directory> node docs/brochure/render_brochure.cjs
```

HTMLとページの確認用画像は `dist/brochure/` に出ます。フォントは Noto Sans CJK JP を使います。
試験運用サイトのURLは `build_brochure.py` の `SITE_URL` です。URLや名称が変わったら作り直してください。
