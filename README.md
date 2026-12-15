# RealtimeWhisperGUI

Windows向けのリアルタイム文字起こしアプリです。ローカルに配置した音声認識モデルを使用します。

**採用版　AudioRevision2（2026年12月16日）**　[配布ZIPの原本](distributions/RealtimeWhisperGUI_AudioRevision2.zip) ・ [版履歴とSHA-256](VERSION_HISTORY.md)

## Windowsでの起動

1. Python 3.10、3.11、3.12 のいずれかの64ビット版と Python Launcher を用意します。初回の依存関係の取得にはネット接続が必要です。
2. 配布ZIPを展開し、`01_SETUP.bat` を実行します。
3. 使用するモデル一式を `C:\whisper\models` 以下のモデル名のフォルダに配置します。アプリの「参照」でも指定できます。モデルは同梱していません。
4. `05_CHECK_ENV.bat` で環境を確認し、`02_RUN_PY.bat` で起動します。入力デバイスを選び、音声テスト後に録音を開始してください。

環境確認バッチは各モデルの `config.json` の有無を調べます。実際の使用には重みファイルなどを含むモデル一式が必要です。詳細は[配布時の手順書](README.txt)を参照してください。

## 実機検証の範囲

2026年12月16日、利用者が **large-v3-turbo** と **kotoba-whisper** でそれぞれ文字起こしに成功したことを確認し、AudioRevision2 を採用。配布時の README.txt には当時の「評価候補」「追加モデル未検証」の記載が残っています。採用後の判断はこの記録を参照してください。

全音声デバイスとの互換性、マイクとループバックの同期精度、ミックス音声の欠落・エコー、EXEのビルドと実行、その他の既存機能の回帰は未検証です。

## 配布物と管理ファイル

リポジトリ直下の Python 本体、バッチ5点、配布時のテキスト形式の手順書、requirements.txt がこの版の配布ファイル8点です。ZIPの最上位フォルダだけを外し、各ファイルの名前と中身を保持しています。

`distributions/` には配布ZIPの原本と[照合用の一覧](distributions/MANIFEST.json)があります。GitHubが自動生成するソースアーカイブは構成が異なるため、配布時のSHA-256を確認する際は原本を使用してください。

README.md、VERSION_HISTORY.md、.gitignore、.gitattributes はリポジトリの管理用です。モデル、仮想環境、キャッシュ、認証情報、生成したEXEは含みません。
