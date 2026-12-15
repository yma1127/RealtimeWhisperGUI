import os
import time
import threading
import queue
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import sounddevice as sd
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


def list_devices(input_side):
    result = []
    try:
        apis = sd.query_hostapis()
        for index, info in enumerate(sd.query_devices()):
            key = "max_input_channels" if input_side else "max_output_channels"
            if info.get(key, 0) > 0:
                host = apis[info["hostapi"]]["name"]
                result.append((f'{index}: {info["name"]} [{host}]', index))
    except Exception:
        pass
    return result


def to_mono(data):
    return (data.mean(axis=1) if data.ndim == 2 else data).astype(np.float32, copy=False)


def downsample_48k_to_16k(data):
    # 現行版の簡易間引き。再評価時に品質確認が必要。
    return np.asarray(data, dtype=np.float32)[::3]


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
    """現行版を再現。mix は同期合成ではなく逐次追記（要再評価）。"""
    def __init__(self, audio_buf, mic_device, out_device, level_queue, mode):
        self.audio_buf = audio_buf
        self.mic_device = mic_device
        self.out_device = out_device
        self.level_queue = level_queue
        self.mode = mode
        self.stream_mic = None
        self.stream_loop = None
        self.loop_tmp = np.zeros(0, dtype=np.float32)
        self.lock = threading.Lock()
        self.running = threading.Event()
        self.mixer_thread = None

    def update_level(self, data):
        if data.size:
            rms = float(np.sqrt(np.mean(np.square(data)) + 1e-12))
            try:
                self.level_queue.put_nowait(min(100, int(rms * 500)))
            except queue.Full:
                pass

    def mic_cb(self, indata, frames, time_info, status):
        data = to_mono(indata)
        self.audio_buf.append(data)
        self.update_level(data)

    def loop_cb(self, indata, frames, time_info, status):
        with self.lock:
            self.loop_tmp = np.concatenate([self.loop_tmp, to_mono(indata)])
        if self.mode == "loop":
            self.flush_loop()

    def flush_loop(self):
        with self.lock:
            data = self.loop_tmp.copy()
            self.loop_tmp = np.zeros(0, dtype=np.float32)
        if data.size:
            converted = downsample_48k_to_16k(data)
            self.audio_buf.append(converted)
            self.update_level(converted)

    def mixer_loop(self):
        while self.running.is_set():
            time.sleep(0.05)
            self.flush_loop()

    def start(self):
        if self.mode in ("mic", "mix"):
            self.stream_mic = sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                                             dtype=DTYPE, callback=self.mic_cb,
                                             blocksize=0, device=self.mic_device)
            self.stream_mic.start()
        if self.mode in ("loop", "mix"):
            # 注意: sounddevice 0.5.2 の WasapiSettings に loopback 引数はない。
            # 以下は直近提示版の動作を再現した未修正箇所。
            settings = sd.WasapiSettings(loopback=True)
            self.stream_loop = sd.InputStream(samplerate=LOOPBACK_RATE, channels=2,
                                              dtype=DTYPE, callback=self.loop_cb,
                                              blocksize=0, device=self.out_device,
                                              extra_settings=settings)
            self.stream_loop.start()
        if self.mode == "mix":
            self.running.set()
            self.mixer_thread = threading.Thread(target=self.mixer_loop, daemon=True)
            self.mixer_thread.start()

    def stop(self):
        self.running.clear()
        if self.mixer_thread is not None:
            self.mixer_thread.join(timeout=0.5)
            self.mixer_thread = None
        for name in ("stream_mic", "stream_loop"):
            stream = getattr(self, name)
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
                setattr(self, name, None)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("リアルタイム文字起こし（Whisper / オフライン）")
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.is_recording = False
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
        ttk.Combobox(modelbar, textvariable=self.model_var, state="readonly", width=12,
                     values=["base", "small", "medium", "large-v3"]).pack(side="left", padx=6)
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
        ttk.Label(devices, text="マイク:").pack(side="left")
        self.device_box = ttk.Combobox(devices, state="readonly", width=35)
        self.device_box.pack(side="left", padx=5)
        ttk.Button(devices, text="再取得", command=self.refresh_devices).pack(side="left", padx=3)
        ttk.Label(devices, text="入力ソース:").pack(side="left", padx=(8, 2))
        for label, value in (("マイク", "mic"), ("ループバック", "loop"), ("ミックス", "mix")):
            ttk.Radiobutton(devices, text=label, value=value, variable=self.source_var).pack(side="left")
        ttk.Label(devices, text="ループバック対象:").pack(side="left", padx=(8, 2))
        self.out_device_box = ttk.Combobox(devices, state="readonly", width=35)
        self.out_device_box.pack(side="left", padx=5)
        ttk.Button(devices, text="再取得", command=self.refresh_devices).pack(side="left")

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
        for box, input_side in ((self.device_box, True), (self.out_device_box, False)):
            labels = [item[0] for item in list_devices(input_side)]
            previous = box.get()
            box["values"] = labels
            box.set(previous if previous in labels else (labels[0] if labels else ""))

    @staticmethod
    def selected_index(box):
        try:
            return int(box.get().split(":", 1)[0])
        except (ValueError, IndexError):
            return None

    def model_candidates(self, size):
        size = "large-v3" if size == "large" else size
        return [os.path.join(os.path.dirname(os.path.abspath(__file__)), size),
                os.path.join(os.getcwd(), size),
                os.path.join("C:\\whisper\\models", size)]

    def try_load_model(self, path):
        if not path or not os.path.isdir(path):
            return None
        try:
            return WhisperModel(path, device="cpu", compute_type="int8")
        except Exception:
            return None

    def load_model(self):
        wanted = self.model_var.get()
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
                self.model_loaded_size = size
                self.model_loaded_path = path
                self.model_fallback = origin
                self.model_status.config(text=f"モデル状態: {origin} | size={size} | path={path}")
                return
        self.model = None
        self.model_loaded_size = ""
        self.model_loaded_path = ""
        self.model_fallback = ""
        self.model_status.config(text="モデル状態: 読込失敗")

    def on_reload_model(self):
        if self.is_recording:
            messagebox.showwarning("注意", "録音を停止してから再読込してください。")
            return
        self.load_model()
        if self.model is None:
            messagebox.showerror("モデル", "モデルを読み込めませんでした。")

    def on_browse_model_dir(self):
        directory = filedialog.askdirectory(title="CTranslate2 モデルフォルダを選択")
        if directory:
            self.model_dir_var.set(directory)

    def on_start(self):
        if self.is_recording:
            return
        if self.model is None:
            self.load_model()
        if self.model is None:
            messagebox.showerror("モデル", "モデルが読み込めません。")
            return
        mode = self.source_var.get()
        mic_index = self.selected_index(self.device_box)
        out_index = self.selected_index(self.out_device_box)
        if mode in ("loop", "mix") and out_index is not None:
            info = sd.query_devices(out_index)
            host = sd.query_hostapis()[info["hostapi"]]["name"]
            if host != "Windows WASAPI":
                messagebox.showwarning("デバイス", "Windows WASAPI の出力デバイスを選択してください。")
                return
        self.audio_buf.clear()
        try:
            self.recorder = DualRecorder(self.audio_buf, mic_index, out_index, self.level_queue, mode)
            self.recorder.start()
        except Exception as exc:
            if self.recorder:
                self.recorder.stop()
            self.recorder = None
            if mode not in ("loop", "mix"):
                messagebox.showerror("録音開始失敗", str(exc))
                return
            messagebox.showwarning("ループバック初期化失敗", f"{exc}\nマイクのみで再試行します。")
            self.source_var.set("mic")
            try:
                self.recorder = DualRecorder(self.audio_buf, mic_index, None, self.level_queue, "mic")
                self.recorder.start()
            except Exception as mic_exc:
                if self.recorder:
                    self.recorder.stop()
                self.recorder = None
                messagebox.showerror("録音開始失敗", str(mic_exc))
                return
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
            self.worker = None
        self.btn_start.config(state="normal")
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
                value = self.level_queue.get_nowait()
                self.level_bar["value"] = value
                self.level_label.config(text=str(value))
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
        self.on_stop()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
