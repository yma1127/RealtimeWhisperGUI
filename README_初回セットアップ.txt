RealtimeWhisperGUI - 初回セットアップからEXE作成まで
=================================================

【位置付け】
このZIPは「現行版の再評価用」です。Windows実機の動作確認済み完成版ではありません。
特に以下の既知問題を修正していません。
- sounddevice 0.5.2 の sd.WasapiSettings(loopback=True) は非対応です。
  そのため「ループバック」「ミックス」は録音開始時にエラーとなり得ます。
- ミックス処理は時間同期した音声合成ではなく逐次追加です。
- モデルの選択変更と読み込み状態の同期には再評価が必要です。
これらを解消したと誤認しないでください。EXE化しても問題は解決しません。

【対応環境】
- Windows 10/11 64bit
- Python 3.10 または 3.11 64bit （新規セットアップ推奨）
- インターネット接続（初回pipパッケージ導入時のみ）
- Windows上でEXEをビルドしてください。

【モデル配置】
以下はEXEに同梱しません。利用PCの固定パスに配置してください。
C:\whisper\models\small\config.json
C:\whisper\models\medium\config.json
C:\whisper\models\large-v3\config.json
config.jsonだけでなく各モデルの重み・tokenizer等の一式が必要です。

【手順】
1. Python 3.10/3.11 (64bit) をインストール（Python Launcherも有効にする）。
2. ZIPを任意のフォルダに展開する（例 C:\RealtimeWhisperGUI）。
3. 01_SETUP.bat を実行。仮想環境 .venv を作成し依存関係をインストール。
4. 05_CHECK_ENV.bat を実行しライブラリとモデル配置を確認。
5. 02_RUN_PY.bat でPython版を起動し、マイクモードを試験。
6. 03_BUILD_EXE.bat でコンソールなしのEXEを作成。
   成果物: dist\RealtimeWhisperGUI.exe
7. エラー確認が必要な場合は 04_BUILD_DEBUG_EXE.bat を実行。
   成果物: dist\RealtimeWhisperGUI_Debug.exe

【注意】
- EXEビルドにはPyInstallerを利用します。
- ビルドは実行したWindows PCの環境に依存します。
- 別PCでの動作にはモデル配置のほか、OSやCPU、VC++ランタイム等の確認が必要です。
- オフライン文字起こしを目的とし、初回セットアップのpip取得には通信が必要です。
- 会社PCでの導入は社内ポリシーに従ってください。
