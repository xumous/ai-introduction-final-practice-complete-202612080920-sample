# -*- coding: utf-8 -*-
# ↑ UTF-8 编码：中文注释与中文异常信息需要统一编码。
"""
audio.py —— 纯 NumPy 的音频前端：WAV 解码、重采样、MFCC 特征与 DTW 距离。

为什么新增这个核心文件：
1. 平台 core 里没有音频算法；本项目的“语音识别演示”必须自己实现 MFCC 与 DTW；
2. 只用 NumPy + 标准库 wave，保证单文件 EXE 不引入 scipy/librosa 等大依赖，完全离线；
3. 训练脚本与运行时共用同一份实现，避免“训练用一种特征、推理用另一种特征”的经典错误。

处理链：
    WAV(任意采样率/声道) → 单声道 → 线性重采样到 16 kHz → 静音裁剪
    → 预加重 → 分帧加窗 → FFT 功率谱 → Mel 滤波器组 → 对数 → DCT-II
    → 13 维 MFCC → 一阶差分（共 26 维）→ 倒谱均值方差归一化(CMVN)
    → 与模板做 DTW 对齐，得到归一化距离。

知识点：
- Mel 刻度：人耳对低频更敏感，mel(f)=2595*log10(1+f/700) 把赫兹压到感知刻度；
- DCT：把对数 Mel 能量去相关，前若干维就是 MFCC；
- DTW：允许时间轴伸缩的动态规划对齐，适合语速不同的同一句话；
- CMVN：减去每条语音的均值、除以标准差，抵消录音音量/信道差异。
"""
from __future__ import annotations  # ↑ 延迟类型注解求值。

import math  # ↑ 对数和三角函数。
import wave  # ↑ Python 标准库 WAV 读写；只支持 PCM，正好满足离线、无第三方依赖的要求。

import numpy as np  # ↑ 所有信号处理都用 NumPy 向量化实现。

# ↓ 统一的目标采样率：16 kHz 足够覆盖 0–8 kHz 的语音频带，又能减小计算量。
TARGET_SR = 16000
# ↓ 默认帧长（秒）：25 ms 是语音处理的经典取值，兼顾时间分辨率与频率分辨率。
FRAME_SECONDS = 0.025
# ↓ 默认帧移（秒）：12.5 ms 让相邻帧有一半重叠，特征更平滑。
HOP_SECONDS = 0.0125
# ↓ Mel 滤波器数量：26 个三角形滤波器是小型 ASR 的常用配置。
N_MELS = 26
# ↓ 保留的倒谱系数数量：13 维（含第 0 维能量）。
N_MFCC = 13


def read_wav(path: str) -> tuple[np.ndarray, int]:
    """读取 PCM WAV，返回 (单声道 float32 波形[-1,1], 采样率)。

    支持位深：8/16/24/32 位整数 PCM；多声道会按声道求平均。
    为什么强调 PCM：wave 模块只能解析未压缩 PCM；MP3/AAC 需要额外解码器，
    离线单文件 EXE 不引入这些重型依赖，因此在接口层会给出明确的格式提示。
    """
    # ↓ 用 with 打开，保证文件句柄释放。
    try:
        # ↓ 'rb' 只读二进制。
        with wave.open(path, "rb") as wf:
            # ↓ 声道数。
            channels = wf.getnchannels()
            # ↓ 每个采样的字节数（1/2/3/4 对应 8/16/24/32 位）。
            sampwidth = wf.getsampwidth()
            # ↓ 采样率。
            frame_rate = wf.getframerate()
            # ↓ 帧数。
            n_frames = wf.getnframes()
            # ↓ 压缩类型；'NONE' 表示未压缩 PCM。
            comptype = wf.getcomptype()
            # ↓ 一次性读出所有帧。
            raw = wf.readframes(n_frames)
    except wave.Error as exc:
        # ↓ 把标准库的英文底层错误转换成用户能理解的提示。
        raise ValueError("This file is not an uncompressed PCM WAV. Please upload a 16-bit PCM WAV.") from exc
    except OSError as exc:
        # ↓ 文件不存在/被占用等 IO 错误。
        raise ValueError("The audio file could not be opened.") from exc
    # ↓ 非 PCM 直接拒绝（例如某些 ADPCM/浮点 WAV）。
    if comptype != "NONE":
        raise ValueError("Compressed WAV is not supported; please upload PCM WAV.")
    # ↓ 位深白名单。
    if sampwidth not in (1, 2, 3, 4):
        raise ValueError("Unsupported PCM bit depth.")
    # ↓ 8 位：无符号 0..255，需要减去 128 再归一化。
    if sampwidth == 1:
        # ↓ frombuffer 得到 uint8，再转 float32。
        data = np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
        # ↓ 中心化并归一化到 [-1,1]。
        data = (data - 128.0) / 128.0
    # ↓ 16 位：有符号小端。
    elif sampwidth == 2:
        # ↓ int16 直接转 float32。
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    # ↓ 24 位：标准库没有 int24，需要手工拼字节。
    elif sampwidth == 3:
        # ↓ 每 3 字节一组。
        buf = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        # ↓ 小端拼接：低字节 + 中字节<<8 + 高字节<<16。
        values = buf[:, 0] | (buf[:, 1] << 8) | (buf[:, 2] << 16)
        # ↓ 24 位有符号数：最高位为 1 时需要减去 2^24。
        values = np.where(values >= 0x800000, values - 0x1000000, values)
        # ↓ 归一化到 [-1,1]。
        data = values.astype(np.float32) / 8388608.0
    # ↓ 32 位：有符号小端。
    else:
        # ↓ int32 转 float32。
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    # ↓ 多声道：reshape 后按列求平均，得到单声道。
    if channels > 1:
        # ↓ 长度必须能被声道数整除，否则截断到整数帧。
        usable = (len(data) // channels) * channels
        # ↓ reshape 成 (帧, 声道)。
        data = data[:usable].reshape(-1, channels).mean(axis=1)
    # ↓ 采样率必须为正，否则特征无法计算。
    if frame_rate <= 0:
        raise ValueError("Invalid WAV sample rate.")
    # ↓ 返回连续内存的 float32 数组与采样率。
    return np.ascontiguousarray(data, dtype=np.float32), int(frame_rate)


def resample_linear(signal: np.ndarray, src_sr: int, dst_sr: int = TARGET_SR) -> np.ndarray:
    """线性插值重采样。

    知识点：线性插值把每个新采样点映射到原信号的两个相邻点之间按比例混合。
    它比不上多相滤波器，但对 16 kHz 语音前端足够，而且实现完全透明、可解释。
    """
    # ↓ 采样率相同则直接返回。
    if src_sr == dst_sr or len(signal) == 0:
        # ↓ 返回 float32 副本，避免调用方误改原数组。
        return signal.astype(np.float32, copy=True)
    # ↓ 新采样点数按比例计算，至少保留 1 个点。
    new_len = max(1, int(round(len(signal) * float(dst_sr) / float(src_sr))))
    # ↓ 原信号的时间坐标（以采样点为单位）。
    old_positions = np.linspace(0.0, len(signal) - 1.0, num=len(signal), dtype=np.float64)
    # ↓ 新信号的时间坐标。
    new_positions = np.linspace(0.0, len(signal) - 1.0, num=new_len, dtype=np.float64)
    # ↓ np.interp 做一维线性插值。
    return np.interp(new_positions, old_positions, signal).astype(np.float32)


def trim_silence(signal: np.ndarray, sr: int, frame: float = 0.02, hop: float = 0.01,
                 threshold_ratio: float = 0.03) -> np.ndarray:
    """按短时能量裁掉首尾静音，减少 DTW 对齐时的无效帧。

    为什么需要：合成音频与真实录音往往有开头/结尾的静音；
    静音帧的 MFCC 几乎相同，会稀释真正有判别力的语音段。
    """
    # ↓ 空信号直接返回。
    if len(signal) == 0:
        return signal
    # ↓ 帧长（采样点）。
    frame_len = max(1, int(round(frame * sr)))
    # ↓ 帧移（采样点）。
    hop_len = max(1, int(round(hop * sr)))
    # ↓ 信号太短则不裁。
    if len(signal) <= frame_len:
        return signal
    # ↓ 帧数。
    n_frames = 1 + (len(signal) - frame_len) // hop_len
    # ↓ 构造帧索引矩阵，利用 NumPy 广播一次性取帧。
    indices = np.arange(frame_len)[None, :] + hop_len * np.arange(n_frames)[:, None]
    # ↓ 取出所有帧。
    frames = signal[indices]
    # ↓ 每帧能量（均方值）。
    energy = np.mean(frames * frames, axis=1)
    # ↓ 门限：相对最大能量的比例，同时设置绝对下限防止全静音时门限为 0。
    threshold = max(float(energy.max()) * threshold_ratio, 1e-6)
    # ↓ 超过门限的帧编号。
    active = np.where(energy >= threshold)[0]
    # ↓ 全部低于门限：返回原信号，交给上层报错或继续处理。
    if len(active) == 0:
        return signal
    # ↓ 起始采样点：向前留一帧，避免切掉辅音起始。
    start = max(0, int(active[0]) * hop_len - hop_len)
    # ↓ 结束采样点：向后留一帧。
    end = min(len(signal), int(active[-1]) * hop_len + frame_len + hop_len)
    # ↓ 裁剪后太短（少于 0.2 秒）则保留原信号，避免把有效语音误删。
    if end - start < int(0.2 * sr):
        return signal
    # ↓ 返回裁剪结果。
    return signal[start:end]


def pre_emphasis(signal: np.ndarray, coefficient: float = 0.97) -> np.ndarray:
    """预加重：y[n] = x[n] - a*x[n-1]。

    知识点：语音高频能量通常比低频弱，预加重提升高频，
    让频谱更平坦，MFCC 对辅音（如 s/sh）更敏感。
    """
    # ↓ 空信号直接返回。
    if len(signal) == 0:
        return signal.astype(np.float32, copy=True)
    # ↓ 复制一份，避免修改调用方数组。
    out = signal.astype(np.float32, copy=True)
    # ↓ 从第 2 个采样点开始做一阶差分。
    out[1:] = signal[1:] - coefficient * signal[:-1]
    # ↓ 第 1 个点没有前驱，保持原值。
    return out


def frame_signal(signal: np.ndarray, frame_len: int, hop_len: int) -> np.ndarray:
    """把一维信号切成重叠帧，返回形状 [帧数, 帧长]。

    用广播索引而不是 Python 循环，速度更快，也避免创建大量临时列表。
    """
    # ↓ 帧长与帧移至少为 1。
    frame_len = max(1, int(frame_len))
    # ↓ 帧移至少为 1。
    hop_len = max(1, int(hop_len))
    # ↓ 信号比一帧还短：补零到一帧。
    if len(signal) < frame_len:
        # ↓ 补零。
        padded = np.pad(signal, (0, frame_len - len(signal)), mode="constant")
        # ↓ 返回单帧。
        return padded.reshape(1, frame_len)
    # ↓ 帧数。
    n_frames = 1 + (len(signal) - frame_len) // hop_len
    # ↓ 每帧的起始偏移。
    starts = hop_len * np.arange(n_frames)[:, None]
    # ↓ 帧内偏移。
    offsets = np.arange(frame_len)[None, :]
    # ↓ 广播得到索引矩阵。
    indices = starts + offsets
    # ↓ 高级索引一次性取帧。
    return signal[indices]


def power_spectrum(frames: np.ndarray) -> np.ndarray:
    """对每帧加 Hamming 窗、做实数 FFT，返回单边功率谱。

    Hamming 窗减少帧边界突变造成的频谱泄漏；
    功率谱 = |FFT|^2 / N，便于后续 Mel 滤波与对数压缩。
    """
    # ↓ 帧长。
    frame_len = frames.shape[1]
    # ↓ Hamming 窗：0.54 - 0.46*cos(2πn/(N-1))。
    window = np.hamming(frame_len).astype(np.float32)
    # ↓ 加窗。
    windowed = frames * window[None, :]
    # ↓ rfft 只计算 0..Nyquist 的正频率。
    spectrum = np.fft.rfft(windowed, axis=1)
    # ↓ 功率谱并做长度归一化。
    return (np.abs(spectrum) ** 2) / float(frame_len)


def mel_filterbank(sr: int, n_fft_bins: int, n_mels: int = N_MELS, fmin: float = 60.0,
                   fmax: float | None = None) -> np.ndarray:
    """构造 Mel 三角滤波器组，返回形状 [n_mels, n_fft_bins]。

    mel 刻度公式：m = 2595 * log10(1 + f/700)；
    在 mel 轴上等距取 n_mels+2 个点，相邻三点构成一个三角形滤波器。
    """
    # ↓ 默认最高频率为 Nyquist。
    if fmax is None:
        fmax = sr / 2.0
    # ↓ 频率上限不能超过 Nyquist。
    fmax = min(float(fmax), sr / 2.0)
    # ↓ 下限保护。
    fmin = max(0.0, min(float(fmin), fmax - 1.0))

    def hz_to_mel(freq: float) -> float:
        """赫兹转 Mel。"""
        # ↓ 标准公式。
        return 2595.0 * math.log10(1.0 + freq / 700.0)

    def mel_to_hz(mel: float) -> float:
        """Mel 转赫兹。"""
        # ↓ 标准公式的逆变换。
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    # ↓ Mel 轴上的等距点。
    mel_points = np.linspace(hz_to_mel(fmin), hz_to_mel(fmax), n_mels + 2)
    # ↓ 转回赫兹。
    hz_points = np.array([mel_to_hz(m) for m in mel_points], dtype=np.float64)
    # ↓ FFT 频点对应的频率。
    bin_freqs = np.linspace(0.0, sr / 2.0, n_fft_bins)
    # ↓ 初始化滤波器组。
    filters = np.zeros((n_mels, n_fft_bins), dtype=np.float32)
    # ↓ 逐个三角形。
    for i in range(n_mels):
        # ↓ 左端点、中心、右端点。
        left, center, right = hz_points[i], hz_points[i + 1], hz_points[i + 2]
        # ↓ 左斜坡：在 [left, center) 上从 0 线性升到 1。
        rising = (bin_freqs - left) / max(center - left, 1e-9)
        # ↓ 右斜坡：在 (center, right] 上从 1 线性降到 0。
        falling = (right - bin_freqs) / max(right - center, 1e-9)
        # ↓ 三角形取两者较小值并截断负值。
        filters[i] = np.maximum(0.0, np.minimum(rising, falling))
        # ↓ 防御：若滤波器太窄导致全 0，则给最近的一个频点赋 1，避免 log(0)。
        if filters[i].sum() <= 1e-12:
            # ↓ 最近频点。
            nearest = int(np.argmin(np.abs(bin_freqs - center)))
            # ↓ 赋值。
            filters[i, nearest] = 1.0
    # ↓ 返回。
    return filters


def dct_matrix(n_mels: int, n_mfcc: int) -> np.ndarray:
    """正交 DCT-II 矩阵，形状 [n_mfcc, n_mels]。

    知识点：DCT 把相邻的 Mel 能量去相关，前几维概括频谱包络，
    这就是“倒谱”名称的来源；正交归一化让不同长度的滤波器组结果量纲一致。
    """
    # ↓ 输出维度索引 k。
    k = np.arange(n_mfcc)[:, None]
    # ↓ 输入维度索引 n。
    n = np.arange(n_mels)[None, :]
    # ↓ DCT-II 余弦基。
    basis = np.cos(math.pi * k * (2.0 * n + 1.0) / (2.0 * n_mels))
    # ↓ 正交归一化系数。
    basis *= math.sqrt(2.0 / n_mels)
    # ↓ 第 0 维额外乘 1/sqrt(2)。
    basis[0, :] *= 1.0 / math.sqrt(2.0)
    # ↓ 返回 float32。
    return basis.astype(np.float32)


def delta_features(features: np.ndarray, width: int = 2) -> np.ndarray:
    """一阶差分（delta）特征：描述 MFCC 随时间的变化速度。

    公式：d[t] = Σ_{n=1..N} n*(c[t+n]-c[t-n]) / (2*Σ n^2)。
    使用 edge 填充，保证首尾帧也有定义。
    """
    # ↓ 空特征直接返回。
    if features.shape[0] == 0:
        return features
    # ↓ 宽度至少为 1。
    width = max(1, int(width))
    # ↓ 边界复制填充。
    padded = np.pad(features, ((width, width), (0, 0)), mode="edge")
    # ↓ 差分结果。
    out = np.zeros_like(features, dtype=np.float32)
    # ↓ 分母。
    denominator = 2.0 * sum(n * n for n in range(1, width + 1))
    # ↓ 逐帧累加。
    for t in range(features.shape[0]):
        # ↓ 当前帧在填充数组中的位置。
        center = t + width
        # ↓ 加权差分。
        acc = np.zeros(features.shape[1], dtype=np.float32)
        # ↓ 对每个邻域。
        for n in range(1, width + 1):
            # ↓ 后向减前向，乘以距离权重。
            acc += n * (padded[center + n] - padded[center - n])
        # ↓ 除以分母。
        out[t] = acc / denominator
    # ↓ 返回。
    return out


def compute_mfcc(signal: np.ndarray, sr: int, n_mfcc: int = N_MFCC, n_mels: int = N_MELS,
                 frame_seconds: float = FRAME_SECONDS, hop_seconds: float = HOP_SECONDS,
                 include_delta: bool = True, cmvn: bool = True) -> np.ndarray:
    """完整 MFCC 前端：预加重 → 分帧 → 功率谱 → Mel → 对数 → DCT → delta → CMVN。

    返回形状 [帧数, n_mfcc] 或 [帧数, 2*n_mfcc]（含 delta）。
    """
    # ↓ 空信号返回 0 帧特征。
    if len(signal) == 0:
        return np.zeros((0, n_mfcc * (2 if include_delta else 1)), dtype=np.float32)
    # ↓ 帧长（采样点）。
    frame_len = max(2, int(round(frame_seconds * sr)))
    # ↓ 帧移（采样点）。
    hop_len = max(1, int(round(hop_seconds * sr)))
    # ↓ 预加重。
    emphasized = pre_emphasis(signal)
    # ↓ 分帧。
    frames = frame_signal(emphasized, frame_len, hop_len)
    # ↓ 功率谱。
    power = power_spectrum(frames)
    # ↓ Mel 滤波器组，频点数为 rfft 的单边长度。
    filters = mel_filterbank(sr, power.shape[1], n_mels=n_mels)
    # ↓ Mel 能量：功率谱与滤波器组做矩阵乘法。
    mel_energy = power @ filters.T
    # ↓ 取对数；加 1e-10 防止 log(0)。
    log_mel = np.log(mel_energy + 1e-10)
    # ↓ DCT 矩阵。
    dct = dct_matrix(n_mels, n_mfcc)
    # ↓ 得到倒谱系数。
    coefficients = log_mel @ dct.T
    # ↓ 可选 delta。
    if include_delta:
        # ↓ 一阶差分。
        delta = delta_features(coefficients)
        # ↓ 拼接成 26 维。
        coefficients = np.concatenate([coefficients, delta], axis=1)
    # ↓ 可选 CMVN：逐维减均值、除标准差。
    if cmvn and coefficients.shape[0] > 0:
        # ↓ 均值。
        mean = coefficients.mean(axis=0, keepdims=True)
        # ↓ 标准差；加 1e-6 防止除零。
        std = coefficients.std(axis=0, keepdims=True) + 1e-6
        # ↓ 归一化。
        coefficients = (coefficients - mean) / std
    # ↓ 返回 float32。
    return coefficients.astype(np.float32)


def prepare_features(samples: np.ndarray, sr: int, target_sr: int = TARGET_SR, trim: bool = True) -> np.ndarray:
    """运行时与训练时共用的“波形 → 特征”入口：重采样、裁剪静音、算 MFCC。"""
    # ↓ 重采样到统一采样率。
    resampled = resample_linear(samples, sr, target_sr)
    # ↓ 可选静音裁剪。
    if trim:
        # ↓ 裁剪。
        resampled = trim_silence(resampled, target_sr)
    # ↓ 计算 MFCC。
    return compute_mfcc(resampled, target_sr)


def dtw_distance(a: np.ndarray, b: np.ndarray) -> float:
    """动态时间规整（DTW）距离，返回按路径长度归一化的平均帧代价。

    递推：
        D[i,j] = cost(i,j) + min(D[i-1,j], D[i,j-1], D[i-1,j-1])
    先用第 0 行累加初始化，再逐行用 NumPy 向量化求解：
        令 e[j]   = min(prev[j], prev[j-1])        （上一行及对角线来源）
            S[j]   = Σ_{t<=j} cost(i,t)           （本行代价前缀和）
        则 D[i,j] = S[j] + min_{k<=j}( e[k] - S[k-1] )
    这样每一行只需要几次向量运算，128 个模板也能在亚秒级完成匹配。
    """
    # ↓ 空特征无法对齐。
    if a.shape[0] == 0 or b.shape[0] == 0:
        return float("inf")
    # ↓ 维度必须一致。
    if a.shape[1] != b.shape[1]:
        raise ValueError("DTW feature dimensions do not match.")
    # ↓ 帧数。
    n, m = a.shape[0], b.shape[0]
    # ↓ 第 0 行：每帧与 b[0] 的欧氏距离并累加（只能从左到右移动）。
    costs0 = np.linalg.norm(b - a[0], axis=1)
    # ↓ 前缀和即第 0 行的累计代价。
    prev = np.cumsum(costs0).astype(np.float64)
    # ↓ 从第 1 行开始递推。
    for i in range(1, n):
        # ↓ 当前帧与所有模板帧的欧氏距离。
        costs = np.linalg.norm(b - a[i], axis=1).astype(np.float64)
        # ↓ e[j] = min(prev[j], prev[j-1])；j=0 时只有垂直来源。
        e = np.minimum(prev, np.concatenate(([np.inf], prev[:-1])))
        # ↓ 本行代价前缀和。
        s = np.cumsum(costs)
        # ↓ 候选起点：e[k] - S[k-1]，k=0 时减 0。
        mvals = e - np.concatenate(([0.0], s[:-1]))
        # ↓ 前缀最小值对应“从某个 k 一直向右走”的最优选择。
        mvals = np.minimum.accumulate(mvals)
        # ↓ 当前行累计代价。
        prev = s + mvals
    # ↓ 终点累计代价除以 (n+m)，得到与长度无关的平均帧代价。
    return float(prev[-1] / float(n + m))


def distance_to_confidence(distances: list[float], temperature: float = 0.08) -> list[float]:
    """把一组 DTW 距离转换成概率：距离越小概率越大。

    使用 softmax(-distance / T)：T 越小，最优模板越突出。
    这只是“模板之间的相对置信度”，不是校准后的真实识别概率，
    因此界面上必须同时展示距离与“短语级演示”的限制说明。
    """
    # ↓ 空输入。
    if not distances:
        return []
    # ↓ 过滤无穷大。
    finite = [d if np.isfinite(d) else 1e6 for d in distances]
    # ↓ 取最小距离作为基准，提升数值稳定性。
    base = min(finite)
    # ↓ 缩放后的负距离。
    scaled = [-(d - base) / max(1e-6, temperature) for d in finite]
    # ↓ 最大值。
    peak = max(scaled)
    # ↓ 指数化。
    exps = [math.exp(v - peak) for v in scaled]
    # ↓ 总和。
    total = sum(exps) or 1.0
    # ↓ 返回概率。
    return [v / total for v in exps]


def write_wav(path: str, signal: np.ndarray, sr: int) -> None:
    """把 float32 波形写成 16-bit 单声道 PCM WAV（供训练脚本生成示例音频）。

    为什么用 wave 而不是第三方库：标准库即可，打包体积为零。
    """
    # ↓ 夹到 [-1,1]，防止整数溢出造成爆音。
    clipped = np.clip(signal, -1.0, 1.0)
    # ↓ 转 16 位整数。
    pcm = (clipped * 32767.0).astype("<i2")
    # ↓ 打开文件写入。
    with wave.open(path, "wb") as wf:
        # ↓ 单声道。
        wf.setnchannels(1)
        # ↓ 16 位。
        wf.setsampwidth(2)
        # ↓ 采样率。
        wf.setframerate(int(sr))
        # ↓ 写入字节。
        wf.writeframes(pcm.tobytes())
