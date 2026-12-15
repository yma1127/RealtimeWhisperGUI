RealtimeWhisperGUI - Audio revision 2 (evaluation candidate)

1. Python 3.10/3.11/3.12 64bit を用意。既存の Python 3.12 を利用可能。
2. 01_SETUP.bat を実行（初回はライブラリ取得にネット接続が必要）。
3. 05_CHECK_ENV.bat で音声デバイス・モデル配置確認。
4. 02_RUN_PY.bat で起動。再取得を押し、マイク・ループバックを選択。
5. 各音声テストを実行。最大10秒、途中停止可能。取得音声を再生して確認。
   再生先は既定出力。音声テストはメモリのみ。音量は相対値。
6. 選択モードテストでミックスを確認後、録音開始で文字起こし。
7. 03_BUILD_EXE.bat で dist\RealtimeWhisperGUI.exe を作成。
   04_BUILD_DEBUG_EXE.bat はコンソールありの診断用。

モデルは C:\whisper\models\small / medium / large-v3 / large-v3-turbo / kotoba-whisper または参照指定。
config.json だけでなく model.bin 等の完全なモデル一式が必要。
実行時はローカルモデルのみ使用。モデルはZIPに含まない。
音声取得は PyAudioWPatch (WASAPI)。再取得時に PortAudio を再初期化。
ミックスはコールバック時刻を共通時間軸へ近似変換して加算。0.5秒の待ち時間あり。
実機での同期精度、音声欠落、エコー、デバイス互換性は未検証。
録音停止時の短い未処理チャンクの欠落、Shift_JIS選択時のCP932保存は旧版からの残課題。
構文検査、合成データでのリサンプルと時間軸合成を確認。Windows実機・EXE未検証。

Revision 2: モデル選択変更時は任意パスをクリアし、次回録音時に再読込。
任意パスのモデル種類は未検証と表示。smallへの代替読込は警告。
faster-whisper 1.1.0以上を要求。追加モデルの実機読込・認識は未検証。
