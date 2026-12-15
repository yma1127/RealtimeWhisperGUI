import os
import time
import threading
import queue
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import pyaudiowpatch as pa
from scipy.signal import resample_poly
from math import gcd
from faster_whisper import WhisperModel

# ========================= ユーザー調整セクション =========================
SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "float32"
LOOPBACK_RATE = 48000
CHUNK_SECONDS = 5.0
OVERLAP_SECONDS = 0.5
WHISPER_PARAMS = dict(language="ja", beam_size=5, vad_filter=True,
                      condition_on_previous_text=False)
ENDING_PHRASES = [
    "です", "ます", "ました", "ございます", "あります", "ありません",
    "でしょう", "でしょうか", "だろう", "かもしれません", "かもしれませんね",
    "してください", "なさってください", "くださいませんか",
    "しましょう", "しませんか", "いただきます",
    # ←ここに追加。語尾はカンマ区切り。例: "お願いします", "承知しました",
]
MODEL_CHOICES = ("base", "small", "medium", "large-v3", "large-v3-turbo", "kotoba-whisper")
HARD_WRAP_WIDTH_DEFAULT = 100
# ========================================================================


def build_ending_regex(phrases):
    return re.compile(r"(" + "|".join(map(re.escape, phrases)) + r")(?!。)(?=$|[\s、，,])")


ENDING_PATTERN = build_ending_regex(ENDING_PHRASES)


def format_with_sentence_breaks(text):
    if not text:
        return ""
    text = ENDING_PATTERN.sub(r"\1。", text)
    return "\n".join(p.strip() + "。" for p in re.split(r"。+", text) if p.strip())


def hard_wrap(text, width):
    lines = []
    for line in text.splitlines():
        if not line:
            lines.append("")
            continue
        while len(line) > width:
            lines.append(line[:width])
            line = line[width:]
        lines.append(line)
    return "\n".join(lines)


def to_mono(data):
    return (data.mean(axis=1) if data.ndim == 2 else data).astype(np.float32, copy=False)


def enumerate_devices(audio):
    host = audio.get_host_api_info_by_type(pa.paWASAPI)
    devices = [audio.get_device_info_by_index(i) for i in range(audio.get_device_count())]
    inputs = [d for d in devices if d['hostApi'] == host['index'] and d['maxInputChannels'] > 0 and not d.get('isLoopbackDevice')]
    outputs = [d for d in devices if d['hostApi'] == host['index'] and d.get('isLoopbackDevice') and d['maxInputChannels'] > 0]
    default_out = None
    try:
        default_out = audio.get_default_wasapi_loopback()['index']
    except Exception:
        pass
    return inputs, outputs, host['defaultInputDevice'], default_out


def convert_audio(data, rate):
    divisor = gcd(rate, SAMPLE_RATE)
    return resample_poly(data, SAMPLE_RATE // divisor, rate // divisor).astype(np.float32)


class AudioBuffer:
    def __init__(self, sample_rate):
        self.sample_rate = sample_rate
        self.buf = np.zeros(0, dtype=np.float32)
        self.lock = threading.Lock()

    def append(self, data):
        with self.lock:
            self.buf = np.concatenate([self.buf, to_mono(data)])

    def take_chunk(self, seconds, overlap_seconds):
        with self.lock:
            needed = int(seconds * self.sample_rate)
            overlap = int(overlap_seconds * self.sample_rate)
            if self.buf.size < needed:
                return np.zeros(0, dtype=np.float32)
            chunk = self.buf[:needed].copy()
            self.buf = self.buf[needed - overlap:].copy()
            return chunk

    def size_seconds(self):
        with self.lock:
            return self.buf.size / self.sample_rate

    def clear(self):
        with self.lock:
            self.buf = np.zeros(0, dtype=np.float32)


class TranscriberThread(threading.Thread):
    def __init__(self, model, audio_buf, result_queue, wrap_enabled, wrap_width):
        super().__init__(daemon=True)
        self.model = model
        self.audio_buf = audio_buf
        self.result_queue = result_queue
        self.wrap_enabled = wrap_enabled
        self.wrap_width = wrap_width
        self.running = threading.Event()
        self.running.set()

    def stop(self):
        self.running.clear()

    def run(self):
        while self.running.is_set():
            if self.audio_buf.size_seconds() < CHUNK_SECONDS:
                time.sleep(0.05)
                continue
            chunk = self.audio_buf.take_chunk(CHUNK_SECONDS, OVERLAP_SECONDS)
            if not chunk.size:
                continue
            try:
                segments, _ = self.model.transcribe(np.asarray(chunk, dtype=np.float32), **WHISPER_PARAMS)
                text = " ".join(s.text.strip() for s in segments if s.text.strip())
                if text:
                    text = format_with_sentence_breaks(text)
                    if self.wrap_enabled:
                        text = hard_wrap(text, self.wrap_width)
                    self.result_queue.put(text)
            except Exception as exc:
                self.result_queue.put(f"[エラー] 推論中の例外: {exc}")


class DualRecorder:
    # Callback timestamps are mapped onto a shared monotonic clock.
    def __init__(self, audio_buf, mic_device, out_device, level_queue, mode, audio):
        self.audio_buf, self.level_queue, self.audio = audio_buf, level_queue, audio
        self.devices = {'mic': mic_device, 'loop': out_device}
        self.sources = ['mic', 'loop'] if mode == 'mix' else [mode]
        self.streams = []
        self.packets = queue.Queue()
        self.errors = queue.Queue()
        self.running = threading.Event()
        self.thread = None
        self.epoch = time.monotonic()
        self.cursor = 0
        self.pending = []

    def callback(self, source, rate, channels):
        def receive(raw, frames, info, status):
            try:
                now = time.monotonic()
                adc = info.get('input_buffer_adc_time', 0)
                current = info.get('current_time', 0)
                offset = adc - current if adc and current else -frames / rate
                if not -2 <= offset <= 0.1:
                    offset = -frames / rate
                start = round((now + offset - self.epoch) * SAMPLE_RATE)
                data = np.frombuffer(raw, dtype=np.float32).reshape(-1, channels)
                self.packets.put((source, start, rate, to_mono(data).copy()))
                if status:
                    self.errors.put(f'{source}: audio status {status}')
                return (None, pa.paContinue)
            except Exception as exc:
                self.errors.put(str(exc))
                return (None, pa.paAbort)
        return receive

    def start(self):
        try:
            for source in self.sources:
                index = self.devices[source]
                if index is None:
                    raise RuntimeError(f'{source}: デバイス未選択')
                d = self.audio.get_device_info_by_index(index)
                if d['maxInputChannels'] <= 0 or bool(d.get('isLoopbackDevice')) != (source == 'loop'):
                    raise RuntimeError(f'{source}: 入力種別が不正です')
                rate = int(d['defaultSampleRate'])
                channels = int(d['maxInputChannels'])
                try:
                    stream = self.audio.open(format=pa.paFloat32, channels=channels, rate=rate,
                        input=True, input_device_index=index, frames_per_buffer=max(128, rate//20),
                        stream_callback=self.callback(source, rate, channels), start=False)
                except Exception as exc:
                    raise RuntimeError(f'{source}: {d["name"]} / {rate}Hz / {channels}ch: {exc}') from exc
                self.streams.append(stream)
            self.epoch = time.monotonic()
            for stream in self.streams:
                stream.start_stream()
            self.running.set()
            self.thread = threading.Thread(target=self.mix_loop, daemon=True)
            self.thread.start()
        except Exception:
            self.stop()
            raise

    def drain(self):
        while True:
            try:
                source, start, rate, data = self.packets.get_nowait()
            except queue.Empty:
                break
            self.pending.append((source, start, convert_audio(data, rate)))

    def emit(self, end):
        if end <= self.cursor:
            return
        tracks = {source: np.zeros(end-self.cursor, dtype=np.float32) for source in self.sources}
        remaining = []
        for source, start, data in self.pending:
            left, right = max(start, self.cursor), min(start+len(data), end)
            if right > left:
                tracks[source][left-self.cursor:right-self.cursor] = data[left-start:right-start]
            if start+len(data) > end:
                remaining.append((source, start, data))
        self.pending = remaining
        mixed = np.clip(sum(tracks.values()), -1, 1)
        self.audio_buf.append(mixed)
        levels = {k: min(100, int(np.sqrt(np.mean(v*v))*500)) for k,v in tracks.items()}
        try:
            self.level_queue.put_nowait(levels)
        except queue.Full:
            pass
        self.cursor = end

    def mix_loop(self):
        try:
            while self.running.is_set():
                self.drain()
                self.emit(max(0, int((time.monotonic()-self.epoch-0.5)*SAMPLE_RATE)))
                time.sleep(0.05)
            self.drain()
            self.emit(max([self.cursor]+[start+len(data) for _,start,data in self.pending]))
        except Exception as exc:
            self.errors.put(str(exc))

    def stop(self):
        for stream in self.streams:
            try:
                stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self.streams.clear()
        self.running.clear()
        if self.thread:
            self.thread.join()
            self.thread = None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("リアルタイム文字起こし（Whisper / オフライン）")
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.is_recording = False
        self.audio = None
        self.testing = False
        self.test_audio = None
        self.test_timer = None
        self.playing = False
        self.model = None
        self.model_loaded_size = ""
        self.model_loaded_path = ""
        self.model_fallback = ""
        self.recorder = None
        self.audio_buf = AudioBuffer(SAMPLE_RATE)
        self.result_queue = queue.Queue()
        self.level_queue = queue.Queue(maxsize=4)
        self.worker = None
        self.model_var = tk.StringVar(value="small")
        self.model_dir_var = tk.StringVar(value="")
        self.loaded_request = None
        self.model_errors = []
        self.encoding_var = tk.StringVar(value="cp932")
        self.hard_wrap_var = tk.BooleanVar(value=True)
        self.hard_wrap_width_var = tk.IntVar(value=100)
        self.source_var = tk.StringVar(value="mic")
        self.build_widgets()
        self.set_normal_size()
        self.refresh_devices()
        self.after(50, self.poll_results)
        self.after(50, self.poll_level)

    def build_widgets(self):
        root = ttk.Frame(self, padding=8)
        root.pack(fill="both", expand=True)
        top = ttk.Frame(root)
        top.pack(fill="x", pady=(0, 6))
        self.btn_start = ttk.Button(top, text="録音開始", command=self.on_start)
        self.btn_start.pack(side="left", padx=4)
        self.btn_stop = ttk.Button(top, text="停止", command=self.on_stop, state="disabled")
        self.btn_stop.pack(side="left", padx=4)
        ttk.Button(top, text="コピー", command=self.on_copy).pack(side="left", padx=4)
        ttk.Button(top, text="TXT保存", command=self.on_save).pack(side="left", padx=4)

        modelbar = ttk.Frame(root)
        modelbar.pack(fill="x", pady=4)
        ttk.Label(modelbar, text="モデルサイズ:").pack(side="left")
        self.model_box = ttk.Combobox(modelbar, textvariable=self.model_var, state="readonly", width=20,
                     values=MODEL_CHOICES)
        self.model_box.pack(side="left", padx=6)
        self.model_box.bind("<<ComboboxSelected>>", self.on_model_selected)
        ttk.Label(modelbar, text="モデルフォルダ:").pack(side="left")
        ttk.Entry(modelbar, textvariable=self.model_dir_var, width=42).pack(side="left", padx=6)
        ttk.Button(modelbar, text="参照", command=self.on_browse_model_dir).pack(side="left", padx=4)
        ttk.Button(modelbar, text="モデル再読込", command=self.on_reload_model).pack(side="left", padx=4)

        opts = ttk.Frame(root)
        opts.pack(fill="x", pady=4)
        ttk.Label(opts, text="保存文字コード:").pack(side="left")
        ttk.Combobox(opts, textvariable=self.encoding_var, state="readonly", width=12,
                     values=["cp932", "shift_jis", "utf-8"]).pack(side="left", padx=6)
        ttk.Button(opts, text="通常", command=self.set_normal_size).pack(side="left", padx=3)
        ttk.Button(opts, text="最大化", command=self.set_maximize).pack(side="left", padx=3)
        ttk.Button(opts, text="最小化", command=self.iconify).pack(side="left", padx=3)
        ttk.Checkbutton(opts, text="100文字で強制改行", variable=self.hard_wrap_var).pack(side="left", padx=8)
        ttk.Label(opts, text="幅:").pack(side="left")
        ttk.Spinbox(opts, from_=40, to=200, width=5, textvariable=self.hard_wrap_width_var).pack(side="left")

        devices = ttk.Frame(root)
        devices.pack(fill="x", pady=4)
        self.device_controls = []
        for source, label in (("mic", "マイク:"), ("loop", "ループバック対象:")):
            row = ttk.Frame(devices)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label, width=19).pack(side="left")
            box = ttk.Combobox(row, state="readonly", width=65)
            box.pack(side="left", fill="x", expand=True, padx=5)
            setattr(self, "device_box" if source == "mic" else "out_device_box", box)
            refresh = ttk.Button(row, text="再取得", command=self.refresh_devices)
            refresh.pack(side="left")
            test = ttk.Button(row, text="音声テスト", command=lambda m=source: self.start_test(m))
            test.pack(side="left")
            self.device_controls.extend([box, refresh, test])
        row = ttk.Frame(devices)
        row.pack(fill="x")
        ttk.Label(row, text="入力ソース:").pack(side="left")
        for label, value in (("マイク", "mic"), ("ループバック", "loop"), ("ミックス", "mix")):
            radio = ttk.Radiobutton(row, text=label, value=value, variable=self.source_var)
            radio.pack(side="left")
            self.device_controls.append(radio)
        test = ttk.Button(row, text="選択モードテスト", command=lambda: self.start_test(self.source_var.get()))
        test.pack(side="left")
        self.device_controls.append(test)
        self.test_stop = ttk.Button(row, text="テスト停止", command=self.stop_test, state="disabled")
        self.test_stop.pack(side="left")
        self.test_play = ttk.Button(row, text="取得音声を再生", command=self.play_test, state="disabled")
        self.test_play.pack(side="left")
        self.audio_status = ttk.Label(devices, text="音声状態: 未確認")
        self.audio_status.pack(fill="x")

        bottom = ttk.Frame(root)
        bottom.pack(fill="both", expand=True, pady=4)
        textframe = ttk.Frame(bottom)
        textframe.pack(side="left", fill="both", expand=True)
        self.text = tk.Text(textframe, wrap="char", font=("Meiryo UI", 11))
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(textframe, orient="vertical", command=self.text.yview)
        scrollbar.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=scrollbar.set)
        meter = ttk.Frame(bottom)
        meter.pack(side="right", fill="y", padx=8)
        ttk.Label(meter, text="入力レベル").pack()
        self.level_bar = ttk.Progressbar(meter, orient="vertical", mode="determinate", length=180, maximum=100)
        self.level_bar.pack(pady=5)
        self.level_label = ttk.Label(meter, text="0")
        self.level_label.pack()
        self.model_status = ttk.Label(root, text="モデル状態: 未ロード")
        self.model_status.pack(fill="x", pady=4)
        ttk.Label(root, text="文字選択でコピー可 / F11 最大化 / F12 通常 / Ctrl+S 保存").pack(fill="x")
        self.bind_all("<F11>", lambda e: self.set_maximize())
        self.bind_all("<F12>", lambda e: self.set_normal_size())
        self.bind_all("<Control-s>", lambda e: self.on_save())

    def refresh_devices(self):
        if self.is_recording or self.testing or self.playing:
            return
        previous = [box.get().partition(': ')[2] for box in (self.device_box, self.out_device_box)]
        try:
            if self.audio is not None:
                self.audio.terminate()
            self.audio = None
            self.audio = pa.PyAudio()
            inputs, outputs, default_in, default_out = enumerate_devices(self.audio)
            for box, devices, default, old in zip((self.device_box,self.out_device_box), (inputs,outputs), (default_in,default_out), previous):
                labels = [f'{d["index"]}: {d["name"]} [WASAPI]' for d in devices]
                box['values'] = labels
                matches = [x for x in labels if x.partition(': ')[2] == old]
                defaults = [x for x in labels if x.startswith(f'{default}: ')]
                box.set(matches[0] if len(matches)==1 else (defaults or labels or [''])[0])
            self.audio_status.config(text=f'再取得完了: マイク {len(inputs)} / ループバック {len(outputs)}')
        except Exception as exc:
            for box in (self.device_box,self.out_device_box):
                box['values'] = []
                box.set('')
            self.audio_status.config(text=f'取得失敗: {exc}')

    @staticmethod
    def selected_index(box):
        try:
            return int(box.get().split(':',1)[0])
        except (ValueError, IndexError):
            return None

    def set_busy(self, busy):
        for widget in self.device_controls:
            widget.config(state='disabled' if busy else ('readonly' if isinstance(widget, ttk.Combobox) else 'normal'))
        self.btn_start.config(state='disabled' if busy else 'normal')
        self.test_play.config(state='normal' if not busy and self.test_audio is not None else 'disabled')

    def new_recorder(self, mode):
        if self.audio is None:
            raise RuntimeError('デバイス再取得を実行してください')
        self.audio_buf.clear()
        self.last_audio_error = ""
        while not self.level_queue.empty():
            self.level_queue.get_nowait()
        return DualRecorder(self.audio_buf, self.selected_index(self.device_box), self.selected_index(self.out_device_box), self.level_queue, mode, self.audio)

    def start_test(self, mode):
        if self.is_recording or self.testing or self.playing:
            return
        self.test_audio = None
        try:
            self.recorder = self.new_recorder(mode)
            self.recorder.start()
        except Exception as exc:
            self.recorder = None
            self.audio_status.config(text=f'テスト失敗: {exc}')
            messagebox.showerror('音声テスト', str(exc))
            return
        self.testing = True
        self.set_busy(True)
        self.test_stop.config(state='normal')
        self.audio_status.config(text='音声テスト中（最大10秒）: 発話またはPC音声を再生してください')
        self.test_timer = self.after(10000, self.stop_test)

    def stop_test(self):
        if not self.testing:
            return
        if self.test_timer:
            self.after_cancel(self.test_timer)
            self.test_timer = None
        self.recorder.stop()
        errors = [self.last_audio_error] if self.last_audio_error else []
        while not self.recorder.errors.empty():
            errors.append(self.recorder.errors.get_nowait())
        self.recorder = None
        self.testing = False
        with self.audio_buf.lock:
            data = self.audio_buf.buf.copy()
        self.test_audio = data if data.size else None
        peak = float(np.max(np.abs(data))) if data.size else 0
        self.audio_status.config(text=f'テスト終了: {len(data)/SAMPLE_RATE:.1f}秒 / peak={peak:.4f} / ' + ('音声信号あり' if peak > .001 else '音声信号なし') + (' / '+errors[-1] if errors else ''))
        self.test_stop.config(state='disabled')
        self.set_busy(False)

    def play_test(self):
        if self.test_audio is None or self.testing or self.is_recording or self.playing:
            return
        self.playing = True
        self.set_busy(True)
        data = self.test_audio.copy()
        def play():
            stream = None
            try:
                d = self.audio.get_default_output_device_info()
                rate = int(d['defaultSampleRate'])
                divisor = gcd(rate, SAMPLE_RATE)
                samples = resample_poly(data, rate//divisor, SAMPLE_RATE//divisor).astype(np.float32)
                channels = min(2, int(d['maxOutputChannels']))
                stream = self.audio.open(format=pa.paFloat32, channels=channels, rate=rate, output=True, output_device_index=d['index'])
                stream.write(np.repeat(samples[:,None], channels, axis=1).tobytes())
                result = '再生終了'
            except Exception as exc:
                result = f'再生失敗: {exc}'
            finally:
                if stream:
                    try:
                        stream.close()
                    except Exception as exc:
                        result = f'再生終了処理失敗: {exc}'
                self.play_result.put(result)
        self.play_result = queue.Queue()
        threading.Thread(target=play, daemon=True).start()
        self.audio_status.config(text='テスト音声再生中（既定スピーカー）')

    def on_model_selected(self, event=None):
        self.model_dir_var.set("")
        self.model_status.config(text="モデル状態: 選択変更（次回録音開始時に読込） | 使用中: " + (self.model_loaded_path or "未ロード"))

    def model_candidates(self, size):
        size = "large-v3" if size == "large" else size
        return [os.path.join(os.path.dirname(os.path.abspath(__file__)), size),
                os.path.join(os.getcwd(), size),
                os.path.join("C:\\whisper\\models", size)]

    def try_load_model(self, path):
        if not path or not os.path.isdir(path):
            return None
        try:
            return WhisperModel(path, device="cpu", compute_type="int8", local_files_only=True)
        except Exception as exc:
            self.model_errors.append(f"{path}: {exc}")
            return None

    def load_model(self):
        wanted = self.model_var.get()
        self.model_errors = []
        self.model = None
        self.loaded_request = None
        candidates = []
        if self.model_dir_var.get().strip():
            candidates.append((self.model_dir_var.get().strip(), "user", wanted))
        candidates.extend((p, "auto", wanted) for p in self.model_candidates(wanted))
        if wanted != "small":
            candidates.extend((p, "small", "small") for p in self.model_candidates("small"))
        for path, origin, size in candidates:
            model = self.try_load_model(path)
            if model is not None:
                self.model = model
                self.model_loaded_size = size if origin != "user" else "任意指定（種類未検証）"
                self.model_loaded_path = os.path.abspath(path)
                self.model_fallback = origin
                self.model_dir_var.set(self.model_loaded_path)
                if origin == "small":
                    self.model_var.set("small")
                    messagebox.showwarning("モデル", f"{wanted} の読込に失敗したため small を使用します。\n" + "\n".join(self.model_errors))
                self.loaded_request = (self.model_var.get(), self.model_dir_var.get().strip())
                self.model_status.config(text=f"モデル状態: {origin} | size={self.model_loaded_size} | path={self.model_loaded_path}")
                return
        self.model = None
        self.model_loaded_size = ""
        self.model_loaded_path = ""
        self.model_fallback = ""
        self.model_dir_var.set("")
        self.model_status.config(text="モデル状態: 読込失敗")

    def on_reload_model(self):
        if self.is_recording:
            messagebox.showwarning("注意", "録音を停止してから再読込してください。")
            return
        self.load_model()
        if self.model is None:
            messagebox.showerror("モデル", "モデルを読み込めませんでした。\n" + "\n".join(self.model_errors))

    def on_browse_model_dir(self):
        directory = filedialog.askdirectory(title="CTranslate2 モデルフォルダを選択")
        if directory:
            self.model_dir_var.set(directory)

    def on_start(self):
        if self.is_recording or self.testing or self.playing or (self.worker and self.worker.is_alive()):
            return
        if self.model is None or self.loaded_request != (self.model_var.get(), self.model_dir_var.get().strip()):
            self.load_model()
        if self.model is None:
            messagebox.showerror("モデル", "モデルが読み込めません。\n" + "\n".join(self.model_errors))
            return
        mode = self.source_var.get()
        try:
            self.recorder = self.new_recorder(mode)
            self.recorder.start()
        except Exception as exc:
            self.recorder = None
            messagebox.showerror('録音開始失敗', str(exc))
            return
        self.set_busy(True)
        self.is_recording = True
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.text.insert("end", "[情報] 録音開始\n")
        self.text.see("end")
        try:
            width = int(self.hard_wrap_width_var.get())
        except (ValueError, tk.TclError):
            width = 100
        self.worker = TranscriberThread(self.model, self.audio_buf, self.result_queue,
                                        bool(self.hard_wrap_var.get()), max(1, width))
        self.worker.start()

    def on_stop(self):
        if not self.is_recording:
            return
        self.is_recording = False
        if self.recorder:
            self.recorder.stop()
            self.recorder = None
        if self.worker:
            self.worker.stop()
            self.worker.join()
            self.worker = None
        self.set_busy(False)
        self.btn_stop.config(state="disabled")
        self.text.insert("end", "[情報] 停止しました\n")
        self.text.see("end")

    def poll_results(self):
        try:
            while True:
                text = self.result_queue.get_nowait()
                if text.strip():
                    self.text.insert("end", text.strip() + "\n")
                    self.text.see("end")
        except queue.Empty:
            pass
        self.after(50, self.poll_results)

    def poll_level(self):
        try:
            while True:
                levels = self.level_queue.get_nowait()
                value = max(levels.values(), default=0)
                self.level_bar['value'] = value
                self.level_label.config(text=str(value))
                if self.testing or self.is_recording:
                    self.audio_status.config(text=' / '.join(f'{k}: {v}' for k,v in levels.items()))
        except queue.Empty:
            pass
        if self.recorder and not self.recorder.errors.empty():
            error = self.recorder.errors.get_nowait()
            self.audio_status.config(text=f'音声取得警告: {error}')
            self.last_audio_error = error
        if self.playing:
            try:
                result = self.play_result.get_nowait()
                self.playing = False
                self.set_busy(False)
                self.audio_status.config(text=result)
            except queue.Empty:
                pass
        self.after(50, self.poll_level)

    def on_copy(self):
        try:
            content = self.text.get(tk.SEL_FIRST, tk.SEL_LAST)
        except tk.TclError:
            content = self.text.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(content)
        self.update()
        messagebox.showinfo("コピー", "クリップボードにコピーしました。")

    def on_save(self):
        content = self.text.get("1.0", "end").strip()
        if not content:
            messagebox.showwarning("保存", "保存する文字がありません。")
            return
        path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("TXT", "*.txt")],
                                            initialfile=time.strftime("transcript_%Y%m%d_%H%M%S.txt"))
        if not path:
            return
        # 現行版の仕様: shift_jis 選択時も CP932 として保存する。
        encoding = "utf-8" if self.encoding_var.get() == "utf-8" else "cp932"
        try:
            with open(path, "w", encoding=encoding) as file:
                file.write(content + "\n")
            messagebox.showinfo("保存", f"保存しました: {path}")
        except Exception as exc:
            messagebox.showerror("保存失敗", str(exc))

    def set_normal_size(self):
        self.state("normal")
        self.geometry("1060x520+100+100")

    def set_maximize(self):
        self.state("zoomed")

    def on_close(self):
        if self.playing:
            messagebox.showwarning("再生中", "再生終了後に閉じてください。")
            return
        self.stop_test()
        self.on_stop()
        if self.audio is not None:
            self.audio.terminate()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
