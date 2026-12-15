# RealtimeWhisperGUI 配布履歴

このコミットの配布版は **AudioRevision1** です。各版を配布順に1コミットずつ記録し、版名をタグ名に使用します。登録時のコミット日時は配布日を示しません。

## 原本ZIPの照合値

| 版名・タグ名 | 配布ZIP | バイト数 | SHA-256 |
|---|---|---:|---|
| `Setup_Build` | [RealtimeWhisperGUI_Setup_Build.zip](distributions/RealtimeWhisperGUI_Setup_Build.zip) | 10,965 | `ae8403e5897df75102beab87d2f9fa8c287c99cad54e7daee6bfa9beabdb9242` |
| `Setup_Build_Python312` | [RealtimeWhisperGUI_Setup_Build_Python312.zip](distributions/RealtimeWhisperGUI_Setup_Build_Python312.zip) | 10,732 | `87135906630ff5fffc51ae66b931c858f81ec21712f73c000a31666a58c5b7c1` |
| `AudioRevision1` | [RealtimeWhisperGUI_AudioRevision1.zip](distributions/RealtimeWhisperGUI_AudioRevision1.zip) | 12,224 | `b6c10f845f612fcc9b96d8aa4779262a105d8f296c5a2276ea4bbaeb9913bd79` |

## 各版の内容

### Setup_Build

初回セットアップ、環境確認、Python起動、通常版とデバッグ版のEXE作成用バッチを収録。音声取得には sounddevice 0.5.2 を使用。

### Setup_Build_Python312

Python 3.12 をセットアップの候補に追加。64ビット環境、依存関係、インポートを確認する処理を追加。変更は 01_SETUP.bat と配布READMEの2点。Python本体は初版と同一。

### AudioRevision1

音声取得を PyAudioWPatch（WASAPI）に変更。SciPy によるリサンプリング、デバイスの再取得、入力テストと再生、ミックス処理を実装。前版から8点が変化し、02_RUN_PY.bat の差分は改行のみ。

## ファイル名と照合方法

各ZIPに含まれるファイルは8点です。[MANIFEST.json](distributions/MANIFEST.json) には、版別にZIP内のパス、バイト数、SHA-256、Git Blob SHA-1、UTF-8のBOMと改行の情報を記録しています。ZIPの照合にはファイル全体のSHA-256を使用し、個別ファイルの照合には展開したバイト列を使用します。

Setup_Build の手順書名は、ZIPのUTF-8フラグが未設定ですが、ファイル名の生バイト列は `README_初回セットアップ.txt` のUTF-8表現です。展開ツールにより表示が異なる場合があります。

Setup_Build_Python312 では最上位フォルダ名が初版と同じ `RealtimeWhisperGUI_Setup_Build/` です。手順書は `README_σê¥σ¢₧πé╗πââπâêπéóπââπâù.txt` という名前でUTF-8フラグ付きで記録されています。文字化けして見える名前も含め、両版ともZIP内のファイル名のバイト列を保持しました。
