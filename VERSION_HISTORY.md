# RealtimeWhisperGUI 配布履歴

このコミットの配布版は **Setup_Build** です。各版を配布順に1コミットずつ記録し、版名をタグ名に使用します。登録時のコミット日時は配布日を示しません。

## 原本ZIPの照合値

| 版名・タグ名 | 配布ZIP | バイト数 | SHA-256 |
|---|---|---:|---|
| `Setup_Build` | [RealtimeWhisperGUI_Setup_Build.zip](distributions/RealtimeWhisperGUI_Setup_Build.zip) | 10,965 | `ae8403e5897df75102beab87d2f9fa8c287c99cad54e7daee6bfa9beabdb9242` |

## 各版の内容

### Setup_Build

初回セットアップ、環境確認、Python起動、通常版とデバッグ版のEXE作成用バッチを収録。音声取得には sounddevice 0.5.2 を使用。

## ファイル名と照合方法

各ZIPに含まれるファイルは8点です。[MANIFEST.json](distributions/MANIFEST.json) には、版別にZIP内のパス、バイト数、SHA-256、Git Blob SHA-1、UTF-8のBOMと改行の情報を記録しています。ZIPの照合にはファイル全体のSHA-256を使用し、個別ファイルの照合には展開したバイト列を使用します。

Setup_Build の手順書名は、ZIPのUTF-8フラグが未設定ですが、ファイル名の生バイト列は `README_初回セットアップ.txt` のUTF-8表現です。展開ツールにより表示が異なる場合があります。
