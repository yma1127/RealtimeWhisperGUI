# RealtimeWhisperGUI

Windows向けのリアルタイム文字起こしアプリです。ローカルに配置した音声認識モデルを使用します。

**履歴版　Setup_Build**　[配布ZIPの原本](distributions/RealtimeWhisperGUI_Setup_Build.zip) ・ [版履歴とSHA-256](VERSION_HISTORY.md)

初回セットアップ、環境確認、Python起動、通常版とデバッグ版のEXE作成用バッチを収録。音声取得には sounddevice 0.5.2 を使用。

この履歴版のセットアップ手順と制約は[配布時の手順書](README_初回セットアップ.txt)に記載しています。現在の採用状況は [main](https://github.com/yma1127/RealtimeWhisperGUI/tree/main) で確認できます。

## 配布物と管理ファイル

リポジトリ直下の Python 本体、バッチ5点、配布時のテキスト形式の手順書、requirements.txt がこの版の配布ファイル8点です。ZIPの最上位フォルダだけを外し、各ファイルの名前と中身を保持しています。

`distributions/` には配布ZIPの原本と[照合用の一覧](distributions/MANIFEST.json)があります。GitHubが自動生成するソースアーカイブは構成が異なるため、配布時のSHA-256を確認する際は原本を使用してください。

README.md、VERSION_HISTORY.md、.gitignore、.gitattributes はリポジトリの管理用です。モデル、仮想環境、キャッシュ、認証情報、生成したEXEは含みません。
