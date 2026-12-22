"""
AutoFish 0.4 - treo câu cá Blox Fruits (đọc màn hình + giả lập chuột, không inject vào game)

Chạy:       python autofish.py      (tự cài thư viện còn thiếu)
Phím nóng:  F6 / Ctrl+Alt+S = bắt đầu | F7 / Ctrl+Alt+X = dừng

Chu trình: giữ chuột thả cần (kiểm tra thanh sức mạnh) -> chờ chấm than -> bấm vào minigame
-> bấm bắt đầu -> giữ/thả chuột để ô bám theo cá -> (bắt được: bấm hiện + tắt bảng cá) -> lặp lại.
Mọi thứ nhận diện theo màu/hình trên màn hình, không phụ thuộc độ phân giải.
"""
__version__ = "0.4"

import ctypes
from collections import deque
import importlib.util
import json
import os
import queue
import random
import struct
import subprocess
import sys
import threading
import time
import zlib
from ctypes import wintypes

REQUIRED = {"mss": "mss", "numpy": "numpy", "keyboard": "keyboard", "pydirectinput": "pydirectinput"}


def ensure_deps():
    """Tự cài thư viện còn thiếu (để bấm đúp autofish.py là chạy được)."""
    if getattr(sys, "frozen", False):
        return
    missing = [pkg for mod, pkg in REQUIRED.items() if importlib.util.find_spec(mod) is None]
    if not missing:
        return
    print("Dang cai thu vien:", ", ".join(missing), "- co the mat 1-2 phut, dung tat cua so nay...", flush=True)
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *missing])
    except Exception as e:
        print("\nCai thu vien that bai:", e)
        print("Kiem tra mang roi chay lai, hoac go: pip install", " ".join(missing))
        input("Bam Enter de thoat...")
        sys.exit(1)
    importlib.invalidate_caches()


ensure_deps()
if os.environ.get("AUTOFISH_SELFTEST"):
    print("DEPS_OK")
    sys.exit(0)

import keyboard
import mss
import numpy as np
import pydirectinput

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # tránh lệch toạ độ khi Windows scale > 100%
except Exception:
    pass

pydirectinput.PAUSE = 0
pydirectinput.FAILSAFE = False
BASE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(BASE, "config.json")

DEFAULTS = {
    # --- điều khiển minigame
    "hold_moves": "increase",   # giữ chuột -> thanh chạy sang phải; thả ra -> chạy sang trái
    "latency": 0.05,            # giây: độ trễ ước tính từ lúc nhìn thấy đến lúc chuột có tác dụng
    "end_timeout": 0.5,         # giây thanh tiến trình biến mất trước khi kiểm tra lại
    "end_confirm": 0.6,         # xác nhận thêm để không kết thúc sớm vì một khung nhận diện lỗi
    "start_click_delay": [0.30, 0.45],   # từ lúc thanh minigame hiện đến lúc bấm bắt đầu câu
    "gray_retry_delay": 0.8,    # giây ô xám đứng yên liên tục thì bấm thử kích hoạt lại
    "gray_miss_time": 2.0,      # giây ô xám liên tục ngay trước khi minigame tắt => coi là câu hụt
    "catch_progress_min": 0.35, # tiến trình cuối thấp hơn mức này => cá thoát (hụt)
    # --- rương
    "chest_enabled": True,
    "chest_hold": 2.5,          # giữ ô trên rương bao nhiêu giây để thu
    "chest_travel_grace": 1.5,  # tối đa chờ di chuyển tới rương trước khi bỏ qua
    "chest_min_progress": 0.20, # không đuổi rương khi tiến trình câu đã quá thấp
    "chest_max_grabs": 4,
    "chest_same_frac": 0.03,    # hai lần thấy rương cách nhau dưới mức này là cùng một rương
    # --- thả câu
    "pre_cast_delay": 0.3,      # đợi trước khi giữ chuột thả câu
    "cast_hold": 1.0,           # giữ chuột thả câu (giây) rồi thả ra
    "cast_verify": True,        # kiểm tra thanh sức mạnh khi giữ chuột; không thấy => thả ra bấm lại
    "cast_attempts": 3,         # số lần thử thả câu tối đa mỗi lượt
    "cast_retry_gap": 0.5,      # nghỉ giữa các lần thử thả câu
    "cast_settle": [1.1, 1.4],  # chờ animation thả câu tan hết trước khi chụp nền chấm than
    "meter_min_frac": 0.08,     # thanh sức mạnh cao tối thiểu bao nhiêu % chiều cao cửa sổ
    # --- chờ cá cắn
    "wait_timeout": 90.0,       # chờ chấm than tối đa (giây) rồi thả câu lại
    "bite_enabled": True,
    "bite_threshold": 140,      # số pixel hồng/đỏ MỚI (đã giảm mẫu 2x2, chuẩn 1080p) để coi là cá cắn
    "bite_confirm": 2,          # số khung liên tiếp phải thấy chấm than trước khi bấm
    "bite_red_diff": 40,        # độ tăng 'đỏ hơn' so với nền
    "bite_min_r": 170,          # ngưỡng kênh R tối thiểu của chấm than hồng/đỏ
    "bite_rg_diff": 35,         # độ chênh R - G tối thiểu
    "bite_auto": True,          # tự hạ ngưỡng khi lỡ cá cắn, tự nâng lại khi bấm nhầm nhiều lần
    # --- bảng thông tin cá
    "after_game_delay": 0.5,    # sau khi minigame tắt, đợi rồi bấm hiện bảng cá
    "card_gap": 0.5,            # khoảng cách giữa bấm hiện bảng cá và bấm tắt
    "after_card_delay": 1.0,    # sau khi tắt bảng cá (hoặc câu hụt), đợi trước khi lặp lại
    # --- chung
    "click_pos": None,          # [x, y] tuyệt đối, chỉ để tương thích bản cũ
    "click_rel": None,          # [fx, fy] chỗ thả câu theo cửa sổ Roblox, bền khi đổi vị trí cửa sổ
    "focus_window": True,
    "move_mouse": True,
    "max_hours": 0,             # 0 = không giới hạn
    "stuck_minutes": 10,        # cảnh báo nếu chừng này phút không bắt được cá
    "stop_on_stuck": False,
    "safety_minutes": 20,       # dừng hẳn nếu chừng này phút game không phản hồi gì (0 = tắt)
    "diag_files": True,         # lưu ảnh chẩn đoán vào thư mục diag khi có sự cố
}


# ------------------------------------------------------------------ cấu hình, tiện ích
CFG_VERSION = 8
USER_KEYS = ("click_pos", "click_rel", "bite_enabled", "focus_window", "move_mouse",
             "max_hours", "stuck_minutes", "stop_on_stuck", "chest_enabled")


def load_cfg():
    cfg = dict(DEFAULTS)
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if int(saved.get("cfg_version", 0)) < 5:        # cấu hình quá cũ: chỉ giữ lựa chọn của người dùng
                saved = {k: v for k, v in saved.items() if k in USER_KEYS}
            cfg.update({k: v for k, v in saved.items() if k in DEFAULTS})
        except Exception:
            pass
    return cfg


def save_cfg(cfg):
    temp = CFG_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump({**cfg, "cfg_version": CFG_VERSION}, f, indent=2, ensure_ascii=False)
    os.replace(temp, CFG_FILE)


def save_log(lines, directory):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, time.strftime("autofish_%Y%m%d_%H%M%S.log"))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


LOG_DIR = os.path.join(BASE, "logs")
DIAG_DIR = os.path.join(BASE, "diag")


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def grab(sct, region):
    """Ảnh RGB (HxWx3)."""
    region = {k: int(v) for k, v in region.items()}
    return np.asarray(sct.grab(region))[:, :, 2::-1]


def save_png(path, arr):
    arr = np.ascontiguousarray(arr.astype(np.uint8))
    h, w, _ = arr.shape
    raw = b"".join(b"\x00" + arr[y].tobytes() for y in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def cursor_pos():
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def beep(freq=900, ms=300):
    try:
        import winsound
        winsound.Beep(freq, ms)
    except Exception:
        pass


def beep_async(freq=900, ms=150):
    threading.Thread(target=beep, args=(freq, ms), daemon=True).start()


def find_roblox():
    user32 = ctypes.windll.user32
    found = []
    proc_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if "roblox" in buf.value.strip().casefold():
                    found.append(hwnd)
        return True

    user32.EnumWindows(proc_t(cb), 0)
    return found[0] if found else None


def focus_window(hwnd):
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.5)
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)  # nhấn Alt để Windows cho phép đổi cửa sổ
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
    return user32.GetForegroundWindow() == hwnd


def client_rect(hwnd):
    """Vùng nội dung game (không tính viền cửa sổ) theo toạ độ màn hình."""
    user32 = ctypes.windll.user32
    rc = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return {"left": pt.x, "top": pt.y, "width": rc.right - rc.left, "height": rc.bottom - rc.top}


def point_in_rect(rect, x, y):
    return (rect["left"] <= x <= rect["left"] + rect["width"]
            and rect["top"] <= y <= rect["top"] + rect["height"])


def point_to_relative(rect, x, y):
    return [(x - rect["left"]) / rect["width"], (y - rect["top"]) / rect["height"]]


def point_from_relative(rect, rel):
    return [rect["left"] + float(rel[0]) * rect["width"],
            rect["top"] + float(rel[1]) * rect["height"]]


def classify_reel(last_prog, prog_max, inactive_tail, active_seen, duration,
                  timed_out, catch_progress_min, gray_miss_time):
    """Chỉ xác nhận bắt được khi tiến trình thật sự đầy; không đoán bừa khi đọc thiếu dữ liệu."""
    if timed_out or not active_seen or duration <= 3.0:
        return "incomplete"
    if last_prog is not None and last_prog >= 0.85:
        return "caught"
    low_progress = (last_prog is not None and prog_max >= 0.4
                    and last_prog < float(catch_progress_min))
    if low_progress or inactive_tail >= float(gray_miss_time):
        return "escaped"
    return "unknown"


def move_cursor(x, y):
    user32 = ctypes.windll.user32
    user32.SetCursorPos(int(x), int(y))
    user32.mouse_event(0x0001, 1, 0, 0, 0)    # nhích 1px để Roblox cập nhật vị trí chuột
    user32.mouse_event(0x0001, -1, 0, 0, 0)


def click(hold=None):
    pydirectinput.mouseDown()
    time.sleep(hold or random.uniform(0.04, 0.09))
    pydirectinput.mouseUp()


# ------------------------------------------------------------------ thị giác máy tính
def _rgb(img):
    return img[..., 0].astype(np.int16), img[..., 1].astype(np.int16), img[..., 2].astype(np.int16)


def track_mask(img):
    """Màu của thanh tiến trình: xanh lá (đầy/trống), vàng hoặc đỏ khi sắp hụt."""
    r, g, b = _rgb(img)
    green = (g > r + 10) & (g > b + 8) & (g > 30)
    yellow = (r > 150) & (g > 130) & (b < 100) & (r - b > 80)
    red = (r > 150) & (g < 90) & (b < 90)
    return green | yellow | red


def _teal(r, g, b):
    """Phần icon cá bị ô điều khiển (xanh lá, trong suốt) phủ lên => xanh ngọc."""
    return (g > 100) & (b > 100) & (r < 80) & (np.abs(g - b) < 70)


def fish_mask(img):
    """Ô icon cá: xanh dương (ngoài ô) hoặc xanh ngọc (đang nằm trong ô điều khiển)."""
    r, g, b = _rgb(img)
    blue = (b - r > 70) & (b > 110) & (b > g + 15) & (g > 40)
    return blue | _teal(r, g, b)


def chest_mask(img):
    """Ô rương vàng/cam trên thanh minigame; khác hẳn icon cá xanh và ô xám/xanh."""
    r, g, b = _rgb(img)
    return (r > 140) & (g > 90) & (b < 130) & (r - b > 60) & (g - b > 20)


def box_mask(img):
    """Ô điều khiển: xám lúc đầu, xanh lá khi đang chơi, xanh ngọc ở phần đè lên icon cá."""
    r, g, b = _rgb(img)
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    mean = (r + g + b) // 3
    gray = ((mx - mn) <= 18) & (mean >= 55) & (mean <= 240)
    green = (g > r + 60) & (g > b + 60) & (g > 90)
    return gray | green | _teal(r, g, b)


def redness(arr):
    """Độ 'đỏ hơn' của pixel: R trừ trung bình G,B (dùng để so khung hình nền)."""
    a = arr.astype(np.int16)
    return a[..., 0] - ((a[..., 1] + a[..., 2]) // 2)


def dilate_max(x, n=2):
    out = x.copy()
    for dy in range(-n, n + 1):
        out = np.maximum(out, np.roll(x, dy, axis=0))
    o2 = out.copy()
    for dx in range(-n, n + 1):
        o2 = np.maximum(o2, np.roll(out, dx, axis=1))
    return o2


def has_fish_card(img, thr=12.0):
    """Phát hiện bảng thông tin cá ('Species / Weight') đang mở giữa màn hình.

    Bảng là khung mờ cân đối hai bên tâm màn hình: có 2 cạnh dọc rõ ở khoảng 24% và 76% bề rộng.
    Tìm cạnh mạnh nhất trong dải rộng bên trái/phải (không gắn cứng vị trí) rồi kiểm tra đối xứng + bề rộng.
    """
    H, W = img.shape[:2]
    if H < 100 or W < 200:
        return False
    gray = img[int(H * 0.48):int(H * 0.61)].mean(axis=2)
    dx = np.abs(np.diff(gray, axis=1)).mean(axis=0)
    lo, hi = int(W * 0.16), int(W * 0.36)
    lo2, hi2 = int(W * 0.64), int(W * 0.84)
    xl = lo + int(np.argmax(dx[lo:hi]))
    xr = lo2 + int(np.argmax(dx[lo2:hi2]))
    sl, sr = float(dx[xl]), float(dx[xr])
    return (sl >= thr and sr >= thr
            and abs((xl + xr) / W - 1.0) <= 0.04          # đối xứng quanh giữa màn hình
            and 0.40 <= (xr - xl) / W <= 0.65             # bề rộng bảng
            and 0.3 <= sl / sr <= 3.3)                    # hai cạnh mạnh ngang nhau


def meter_score(img):
    """Thanh sức mạnh khi giữ chuột thả câu: thanh dọc xanh chanh cạnh nhân vật.
    Trả về số pixel xanh ở cột 'đông' nhất trong vùng giữa màn hình (thanh tiến trình ngang và thanh máu
    ở hai bên không làm điểm này tăng vì chúng thấp hoặc nằm ngoài vùng quét)."""
    H, W = img.shape[:2]
    crop = img[int(H * 0.08):int(H * 0.85), int(W * 0.20):int(W * 0.80)].astype(np.int16)
    r, g, b = crop[..., 0], crop[..., 1], crop[..., 2]
    m = (g > 200) & ((g - b) > 120) & ((g - r) > 40) & (r < 225)
    return int(m.sum(axis=0).max()) if m.any() else 0


def read_progress(region_img, geo):
    """Tiến trình câu (0..1): phần thanh xanh sáng / bề rộng thanh. None nếu không đọc được."""
    trk = region_img[geo["ty0"] - geo["by0"] + 1: geo["ty1"] - geo["by0"] - 1, :]
    if trk.size == 0:
        return None
    mask = track_mask(trk)
    if float(mask.mean()) < 0.35:
        return None
    lit = mask & (trk.max(axis=2) >= 100)
    return float((lit.mean(axis=0) >= 0.5).mean())


def new_red_pixels(region, base_red, diff=40, min_r=170, rg_diff=35):
    """Số pixel hồng/đỏ MỚI xuất hiện so với nền (chấm than cá cắn).
    Loại bỏ pixel cam/vàng (lửa cánh, tóc nhân vật có B thấp và G >> B) để tránh thu cần nhầm."""
    a = region.astype(np.int16)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    not_orange = (b >= 30) | (g < 75) | ((g - b) <= 35)
    new = ((redness(a) - base_red) >= diff) & (r >= min_r) & ((r - g) >= rg_diff) & not_orange
    return int(new.sum())


def longest_runs(mask):
    """Với mỗi hàng: độ dài và vị trí bắt đầu của đoạn True liên tục dài nhất."""
    h, w = mask.shape
    pad = np.zeros((h, w + 2), dtype=np.int8)
    pad[:, 1:-1] = mask
    d = np.diff(pad, axis=1)
    sr, sc = np.nonzero(d == 1)
    _, ec = np.nonzero(d == -1)
    best_len = np.zeros(h, dtype=int)
    best_start = np.zeros(h, dtype=int)
    if len(sr) == 0:
        return best_len, best_start
    lengths = ec - sc
    order = np.lexsort((lengths, sr))
    sr_o, sc_o, len_o = sr[order], sc[order], lengths[order]
    last = np.r_[sr_o[1:] != sr_o[:-1], True]
    best_len[sr_o[last]] = len_o[last]
    best_start[sr_o[last]] = sc_o[last]
    return best_len, best_start


def bridge_h(mask, gap):
    """Nối các khoảng trống ngang nhỏ (<= gap pixel, vd: chữ 'Safe Zone' đè lên thanh tiến trình)."""
    if gap <= 0:
        return mask
    h, w = mask.shape
    cs = np.zeros((h, w + 1), dtype=np.int32)
    cs[:, 1:] = np.cumsum(mask, axis=1)
    # mỗi pixel có ít nhất 1 pixel True bên trái trong vòng gap và 1 bên phải trong vòng gap
    left_idx = np.maximum(0, np.arange(w) - gap)
    cur_idx = np.arange(w) + 1
    right_idx = np.minimum(w, np.arange(w) + gap + 1)
    has_left = (cs[:, cur_idx] - cs[:, left_idx]) > 0
    has_right = (cs[:, right_idx] - cs[:, np.arange(w)]) > 0
    return mask | (has_left & has_right)


def find_minigame(img, step=2):
    """
    Tìm thanh minigame trong ảnh cửa sổ game. Trả về dict toạ độ (pixel của img) hoặc None.
    Nhận diện qua thanh tiến trình xanh lá/vàng/đỏ dài (cho phép chữ 'Safe Zone' cắt ngang) nằm dưới một khung tối.
    """
    H, W = img.shape[:2]
    y_off = int(H * 0.40)                      # thanh minigame nằm ở nửa dưới màn hình
    sub = img[y_off::step, ::step]
    h, w = sub.shape[:2]
    if w < 50 or h < 20:
        return None
    min_len = int(0.22 * w)
    max_len = int(0.85 * w)
    raw_tm = track_mask(sub)
    gap = max(6, int(0.025 * w))               # nối khe hở ~48px ở 1920px (khiên/chữ Safe Zone)
    bridged = bridge_h(raw_tm, gap)
    lens, starts = longest_runs(bridged)
    rows = np.where((lens >= min_len) & (lens <= max_len))[0]
    if len(rows) == 0:
        return None

    # gom các hàng liền nhau thành khối, lấy khối hợp lệ thấp nhất (gần đáy)
    groups, cur = [], [rows[0]]
    for y in rows[1:]:
        if y - cur[-1] <= 1:
            cur.append(y)
        else:
            groups.append(cur)
            cur = [y]
    groups.append(cur)

    smax = sub.max(axis=2).astype(np.int16)
    smin = sub.min(axis=2).astype(np.int16)
    dark = (smax >= 12) & (smax < 85) & ((smax - smin) <= 32)   # nền khung thanh: xám tối, trung tính
    for grp in reversed(groups):
        gh = len(grp)
        if gh < 3 or gh > 0.06 * w:
            continue
        glens = lens[grp]
        good = [y for y, ln in zip(grp, glens) if ln >= 0.8 * glens.max()]
        x0 = int(np.median(starts[good]))
        x1 = int(np.median(starts[good] + lens[good]))
        bar_w = x1 - x0
        if bar_w < min_len or bar_w > max_len:
            continue
        # thanh minigame nằm ở giữa màn hình, không dính mép phải/trái (tránh popup đè lên cỏ/thanh máu)
        cx_frac = ((x0 + x1) * 0.5) / w
        if cx_frac < 0.25 or cx_frac > 0.75:
            continue
        ty0, ty1 = grp[0], grp[-1] + 1
        # kiểm tra tỉ lệ pixel xanh/vàng/đỏ THẬT (chưa nối khe) đủ cao để tránh nhận nhầm
        if raw_tm[ty0:ty1, x0:x1].mean() < 0.40:
            continue
        # khung tối phía trên thanh tiến trình: đi ngược lên đến khi tỉ lệ pixel tối tụt mạnh
        limit = max(0, ty0 - int(0.16 * bar_w))
        fr = dark[limit:ty0, x0:x1].mean(axis=1) if ty0 > limit else np.array([])
        n = len(fr)
        # các đoạn hàng liên tiếp thuộc khung thanh; lấy đoạn đủ dày gần thanh tiến trình nhất
        good_fr = fr >= 0.35
        runs, start = [], None
        for k in range(n):
            if good_fr[k] and start is None:
                start = k
            elif not good_fr[k] and start is not None:
                runs.append((start, k))
                start = None
        if start is not None:
            runs.append((start, n))
        min_run = max(6, int(0.02 * bar_w))
        near = n - int(0.06 * bar_w)
        pick = [r for r in runs if r[1] - r[0] >= min_run and r[1] >= near]
        if not pick:
            continue
        r0, r1 = pick[-1]
        by0, by1 = limit + r0, limit + r1
        band_h = by1 - by0
        if band_h < 0.025 * bar_w or band_h > 0.16 * bar_w:
            continue
        return {
            "x0": int(x0 * step), "x1": int(x1 * step),
            "by0": int((by0 + y_off // step) * step), "by1": int((by1 + y_off // step) * step),
            "ty0": int((ty0 + y_off // step) * step), "ty1": int((ty1 + y_off // step) * step),
        }
    return None


def read_minigame(region_img, geo):
    """
    region_img: ảnh vùng từ by0 đến ty1, rộng x0..x1.
    Trả về (thanh_tiến_trình_còn, vị_trí_cá, vị_trí_ô, bề_rộng_ô, ô_đã_kích_hoạt) - toạ độ cột (pixel) trong vùng.
    """
    band_h = geo["by1"] - geo["by0"]
    track_part = region_img[geo["ty0"] - geo["by0"]:, :]
    present = track_mask(track_part).mean() >= 0.35 if track_part.size else False

    r0, r1 = int(band_h * 0.08), int(band_h * 0.88)
    inner = region_img[r0:r1, :]
    width = inner.shape[1]
    inset = int(0.02 * width)
    inner = inner[:, inset:width - inset]

    def centre(mask, frac, min_cols):
        cols = np.where(mask.mean(axis=0) >= frac)[0]
        if len(cols) < min_cols:
            return None, 0
        return (cols[0] + cols[-1]) / 2.0 + inset, int(cols[-1] - cols[0] + 1)

    fish, _ = centre(fish_mask(inner), 0.25, max(3, int(0.015 * width)))
    box, box_w = centre(box_mask(inner), 0.50, max(3, int(0.04 * width)))
    r, g, b = _rgb(inner)
    green = (g > r + 60) & (g > b + 60) & (g > 90)
    active = int((green.mean(axis=0) >= 0.5).sum()) >= max(3, int(0.02 * width))
    return present, fish, box, box_w, active


def read_chest(region_img, geo):
    """Trả về (tâm rương, bề rộng rương) trong vùng minigame, hoặc None."""
    band_h = geo["by1"] - geo["by0"]
    r0, r1 = int(band_h * 0.08), int(band_h * 0.88)
    inner = region_img[r0:r1, :]
    width = inner.shape[1]
    if width < 10:
        return None
    inset = int(0.02 * width)
    inner = inner[:, inset:width - inset]
    present = chest_mask(inner).mean(axis=0) >= 0.30
    present = bridge_h(present[np.newaxis, :], 4)[0]
    lens, starts = longest_runs(present[np.newaxis, :])
    min_cols = max(3, int(0.035 * inner.shape[1]))
    candidates = [(int(length), int(start)) for length, start in zip(lens, starts) if length >= min_cols]
    if not candidates:
        return None
    length, start = max(candidates)
    return start + length / 2.0 + inset, length


# ------------------------------------------------------------------ bộ điều khiển minigame
class AlphaBeta:
    """Bộ lọc vị trí + vận tốc: làm mượt nhiễu đo và dự đoán khi mất dấu vài khung hình."""

    def __init__(self, alpha=0.75, beta=0.35):
        self.x = None
        self.v = 0.0
        self.alpha, self.beta = alpha, beta

    def step(self, z, dt):
        if self.x is None:
            if z is not None:
                self.x, self.v = z, 0.0
            return
        self.x += self.v * dt
        if z is not None and dt > 0:
            r = z - self.x
            self.x += self.alpha * r
            self.v += self.beta * r / dt


class SmartController:
    """
    Điều khiển theo thời gian tối ưu cho hệ có quán tính: giữ chuột -> ô tăng tốc sang phải,
    thả chuột -> tăng tốc sang trái. Dựa vào vị trí và vận tốc của cá/ô (đã lọc) để biết lúc nào
    phải đổi trạng thái, nên không bị "vọt" khỏi cá dù cá chạy nhanh. Tự học gia tốc thật của ô.
    """

    def __init__(self, hold_moves, bar_w, latency=0.05):
        self.sgn = 1.0 if hold_moves == "increase" else -1.0
        self.W = float(bar_w)
        self.A0 = 1.45 * self.W            # gia tốc ban đầu (đo từ video: khoảng 1.45 bề rộng thanh / s^2)
        self.Ah = self.Ar = self.A0
        self.fish, self.box = AlphaBeta(), AlphaBeta()
        self.holding = False
        self.t = None
        self.same = 0
        self.prev_bv = 0.0
        self.lat = latency
        self.dz = max(2.0, 0.006 * self.W)

    def _blend(self, old, new):
        return min(2 * self.A0, max(0.5 * self.A0, 0.95 * old + 0.05 * new))

    def retarget(self):
        self.fish = AlphaBeta()

    def update(self, fish, box, t):
        if fish is not None and self.fish.x is not None and abs(fish - self.fish.x) > 0.25 * self.W:
            self.fish = AlphaBeta()
        if box is not None and self.box.x is not None and abs(box - self.box.x) > 0.25 * self.W:
            self.box = AlphaBeta()
        if self.t is None:
            self.fish.step(fish, 0.0)
            self.box.step(box, 0.0)
        else:
            dt = max(1e-3, t - self.t)
            self.fish.step(fish, dt)
            self.box.step(box, dt)
            if self.same >= 4 and box is not None:      # học gia tốc khi trạng thái giữ/nhả đã ổn định
                acc = self.sgn * (self.box.v - self.prev_bv) / dt
                if self.holding and acc > 0:
                    self.Ah = self._blend(self.Ah, acc)
                elif not self.holding and acc < 0:
                    self.Ar = self._blend(self.Ar, -acc)
            self.prev_bv = self.box.v
        max_v = 0.8 * self.W
        self.fish.v = max(-max_v, min(max_v, self.fish.v))
        self.box.v = max(-max_v, min(max_v, self.box.v))
        self.t = t
        if self.fish.x is None or self.box.x is None:
            return self.holding

        e = self.sgn * (self.fish.x - self.box.x)
        ev = self.sgn * (self.fish.v - self.box.v)
        u = self.Ah if self.holding else -self.Ar
        tau = self.lat                                   # bù độ trễ: nhìn về phía trước tau giây
        ep = e + ev * tau - 0.5 * u * tau * tau
        evp = ev - u * tau
        A = 0.5 * (self.Ah + self.Ar)
        s = ep + evp * abs(evp) / (2 * A)                # đường chuyển trạng thái tối ưu
        new = self.holding
        if s > self.dz:
            new = True
        elif s < -self.dz:
            new = False
        self.same = self.same + 1 if new == self.holding else 0
        self.holding = new
        return self.holding


# ------------------------------------------------------------------ bot
class FishBot(threading.Thread):
    def __init__(self, cfg, state, log):
        super().__init__(daemon=True)
        self.cfg, self.state, self.log = cfg, state, log
        self.stop_evt = threading.Event()
        self.rect = None
        self.bite_scale = 1.0                 # nhân với ngưỡng chấm than (tự điều chỉnh theo kết quả thực tế)
        self.last_response = time.time()
        self.last_response_label = "lúc bắt đầu"
        self.meter_seen = False               # đã từng thấy thanh sức mạnh chưa
        self.unverified = 0                   # số lượt liên tiếp thả cần mà không xác nhận được
        self.verify_off = False               # tự tắt kiểm tra thanh sức mạnh nếu nó không dùng được trên máy này
        self.safety_tripped = False
        self.false_clicks = 0                 # bấm chấm than liên tiếp nhưng không vào được minigame
        self.click_pos_warned = False

    def stop(self):
        self.stop_evt.set()

    def sleep(self, s):
        self.stop_evt.wait(s)

    def set(self, status):
        self.state["status"] = status

    def release(self):
        try:
            pydirectinput.mouseUp()
        except Exception:
            pass

    def stat(self, key, n=1):
        self.state[key] = self.state.get(key, 0) + n

    def note_response(self, label):
        """Ghi nhận game đã phản hồi thật (cá cắn, minigame hiện, bắt được cá) cho bộ canh chừng an toàn."""
        self.last_response = time.time()
        self.last_response_label = label

    def watchdog(self):
        """Dừng hẳn nếu quá lâu không có phản hồi xác nhận từ game (tránh bấm chuột mãi khi game đã treo/văng)."""
        minutes = float(self.cfg.get("safety_minutes", 0) or 0)
        if minutes > 0 and not self.stop_evt.is_set() and time.time() - self.last_response > minutes * 60:
            self.safety_tripped = True
            self.log(f"[AN TOÀN] {minutes:g} phút game không phản hồi (lần cuối: {self.last_response_label}) "
                     f"-> dừng và nhả chuột.")
            self.dump_diag("an_toan")
            beep_async(500, 900)
            self.stop_evt.set()
            return True
        return False

    def dump_diag(self, tag):
        """Lưu ảnh chụp cửa sổ game (thu nhỏ một nửa) vào thư mục diag để chẩn đoán sự cố. Giữ tối đa 30 ảnh."""
        if not self.cfg.get("diag_files", True) or not self.rect:
            return
        try:
            with mss.mss() as s2:
                img = grab(s2, self.rect)
            os.makedirs(DIAG_DIR, exist_ok=True)
            path = os.path.join(DIAG_DIR, time.strftime(f"{tag}_%Y%m%d_%H%M%S.png"))
            save_png(path, img[::2, ::2])
            files = sorted((os.path.join(DIAG_DIR, f) for f in os.listdir(DIAG_DIR) if f.endswith(".png")),
                           key=os.path.getmtime)
            for old in files[:-30]:
                os.remove(old)
            self.log(f"(đã lưu ảnh chẩn đoán: diag/{os.path.basename(path)})")
        except Exception:
            pass

    def summary(self):
        s = self.state
        return (f"Tổng kết: bắt {s.get('caught', 0)} | rương {s.get('chests', 0)} | thả cần {s.get('casts', 0)} "
                f"(thử lại {s.get('cast_retries', 0)}) | cá cắn {s.get('bites', 0)} | "
                f"cá thoát {s.get('escapes', 0)} | chờ quá lâu {s.get('timeouts', 0)} | "
                f"kết quả không rõ {s.get('unknown', 0)}")

    # ---------------------------------------------------------------- vòng đời
    def run(self):
        cfg = self.cfg
        self.state.update({"start": time.time(), "caught": 0, "chests": 0, "casts": 0, "bites": 0,
                           "escapes": 0, "timeouts": 0, "cast_retries": 0, "unknown": 0})
        self.last_response = time.time()
        last_progress = time.time()
        errors = 0
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)        # đồng hồ 1ms cho vòng điều khiển mượt
        except Exception:
            pass
        try:
            with mss.mss() as sct:
                admin = "có" if is_admin() else "KHÔNG (nếu Roblox chạy admin thì chuột/phím bị chặn -> dùng Chay_AutoFish_Admin.bat)"
                self.log(f"AutoFish {__version__} bắt đầu treo câu cá. Quyền admin: {admin}")
                while not self.stop_evt.is_set():
                    if cfg["max_hours"] and time.time() - self.state["start"] > cfg["max_hours"] * 3600:
                        self.log("Hết thời gian giới hạn, tự dừng.")
                        beep_async(600, 500)
                        break
                    if self.watchdog():
                        break
                    try:
                        if not self.ensure_window(sct):
                            if self.stop_evt.is_set():
                                break
                            self.set("Không thấy cửa sổ Roblox, đang chờ...")
                            self.sleep(5)
                            continue
                        if self.cycle(sct):
                            last_progress = time.time()
                        errors = 0
                    except Exception as e:                # một lượt lỗi không làm chết cả bot
                        errors += 1
                        self.log(f"LỖI lượt câu ({errors}/5): {e!r}")
                        self.release()
                        beep_async(400, 300)
                        if errors >= 5:
                            self.log("Quá nhiều lỗi liên tiếp, tự dừng.")
                            break
                        self.sleep(2)

                    if time.time() - last_progress > cfg["stuck_minutes"] * 60:
                        self.log(f"CẢNH BÁO: {cfg['stuck_minutes']} phút không bắt được cá. Kiểm tra game.")
                        beep_async(500, 800)
                        if cfg["stop_on_stuck"]:
                            break
                        last_progress = time.time()
        except Exception as e:
            self.log(f"LỖI: {e!r}")
            beep_async(400, 800)
        finally:
            self.release()
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass
            self.set("Đã dừng")
            self.log(self.summary())
            self.log("Đã dừng.")

    # ---------------------------------------------------------------- cửa sổ / chuột
    def _migrate_click_pos(self, rect):
        rel = self.cfg.get("click_rel")
        if rel:
            try:
                if len(rel) == 2 and all(0.0 <= float(v) <= 1.0 for v in rel):
                    return True
            except (TypeError, ValueError):
                pass
            if not self.click_pos_warned:
                self.click_pos_warned = True
                self.log("Tọa độ chỗ thả câu không hợp lệ. Hãy bấm 'Chọn chỗ thả câu' lại.")
            return False
        pos = self.cfg.get("click_pos")
        if not pos:
            return False
        candidates = [self.rect] if self.rect else []
        if rect not in candidates:
            candidates.append(rect)
        for candidate in candidates:
            if point_in_rect(candidate, pos[0], pos[1]):
                rel = point_to_relative(candidate, pos[0], pos[1])
                if 0.0 <= rel[0] <= 1.0 and 0.0 <= rel[1] <= 1.0:
                    self.cfg["click_rel"] = rel
                    save_cfg(self.cfg)
                    self.log(f"Đã chuyển chỗ thả câu sang tọa độ tương đối: {rel[0]:.3f}, {rel[1]:.3f}.")
                    return True
        if not self.click_pos_warned:
            self.click_pos_warned = True
            self.log("Chỗ thả câu cũ nằm ngoài cửa sổ Roblox. Hãy bấm 'Chọn chỗ thả câu' lại sau khi dừng bot.")
        return False

    def ensure_window(self, sct):
        hwnd = find_roblox()
        if not hwnd:
            return False
        if self.cfg["focus_window"] and not focus_window(hwnd):
            if not getattr(self, "focus_warned", False):
                self.focus_warned = True
                self.log("Windows chưa cho đưa Roblox lên trước. Hãy chạy Chay_AutoFish_Admin.bat.")
            return False
        self.focus_warned = False
        rect = client_rect(hwnd)
        if rect["width"] <= 200 or rect["height"] <= 200:
            self.log("Cửa sổ Roblox quá nhỏ hoặc đang thu nhỏ, đang chờ...")
            return False
        if not self._migrate_click_pos(rect):
            self.set("Cần chọn lại chỗ thả câu")
            self.stop_evt.set()
            return False
        if rect != self.rect:
            self.log(f"Cửa sổ Roblox: {rect['width']}x{rect['height']} tại ({rect['left']}, {rect['top']})")
        self.rect = rect
        return True

    def move_to_click_pos(self):
        if not self.cfg["move_mouse"]:
            return True
        if not self.rect or not self._migrate_click_pos(self.rect):
            return False
        rel = self.cfg.get("click_rel")
        if not rel or len(rel) != 2:
            return False
        x, y = point_from_relative(self.rect, rel)
        if not point_in_rect(self.rect, x, y):
            return False
        move_cursor(x, y)
        time.sleep(0.05)
        return True

    # ---------------------------------------------------------------- một lượt câu
    def cast_rod(self, sct):
        """Giữ chuột cast_hold giây rồi thả ra để quăng cần.

        Có kiểm tra thanh sức mạnh (thanh dọc xanh chanh cạnh nhân vật): nếu giữ chuột mà không thấy thanh nào
        thì lần bấm đã bị 'nuốt' (vd. để đóng bảng cá còn sót) -> thả ra rồi thử lại.
        Trả về True nếu đã thả được cần (hoặc không kiểm tra được), False nếu hết số lần thử.
        """
        c = self.cfg
        hold_s = max(0.2, float(c["cast_hold"]))
        verify = bool(c["cast_verify"]) and not self.verify_off
        attempts = max(1, int(c["cast_attempts"])) if verify else 1
        thr = max(20.0, float(c["meter_min_frac"]) * self.rect["height"])
        for attempt in range(1, attempts + 1):
            if self.stop_evt.is_set():
                return False
            if not self.move_to_click_pos():
                self.log("Không xác định được điểm bấm trong cửa sổ Roblox, dừng lượt thả câu.")
                return False
            if attempt == 1:
                where = f" tại tỷ lệ {tuple(round(v, 3) for v in c['click_rel'])}" if c.get("click_rel") else ""
                self.log(f"Thả câu{where} (giữ {hold_s:.2f}s rồi thả)")
            peak, charged = 0, False
            pydirectinput.mouseDown()
            t0 = time.perf_counter()
            try:
                if verify:
                    while not self.stop_evt.is_set() and time.perf_counter() - t0 < hold_s:
                        score = meter_score(grab(sct, self.rect))
                        peak = max(peak, score)
                        if score >= thr:
                            charged = True
                        self.sleep(0.02)
                else:
                    self.sleep(hold_s)
            finally:
                self.release()
            if not verify or charged:
                self.stat("casts")
                if charged:
                    self.meter_seen = True
                    self.unverified = 0
                if attempt > 1:
                    self.log(f"Đã thả được cần ở lần thử {attempt}.")
                return True
            self.stat("cast_retries")
            self.log(f"Giữ chuột nhưng không thấy thanh sức mạnh (cao nhất {peak}, cần {int(thr)}) "
                     f"-> lần bấm bị nuốt, thử lại ({attempt}/{attempts})")
            self.sleep(c["cast_retry_gap"])
        self.unverified += 1
        self.dump_diag("cast_khong_xac_nhan")
        if self.unverified >= 3:
            self.verify_off = True
            self.log("Đã 3 lượt liên tiếp không xác nhận được thanh sức mạnh -> tự tắt kiểm tra thả cần "
                     "để không bị kẹt (vẫn thả bình thường). Nếu cần bật lại hãy gửi ảnh trong thư mục diag.")
        return False

    def dismiss_open_card(self, sct, max_tries=4):
        """Đóng bảng cá bằng điểm giữa màn hình và xác nhận màn hình đã thật sự sạch."""
        for i in range(max_tries):
            if self.stop_evt.is_set():
                return False
            if not has_fish_card(grab(sct, self.rect)):
                self.sleep(0.1)
                if not has_fish_card(grab(sct, self.rect)):
                    return True
            cx = self.rect["left"] + self.rect["width"] // 2
            cy = self.rect["top"] + int(self.rect["height"] * 0.54)
            move_cursor(cx, cy)
            time.sleep(0.05)
            self.log(f"Bảng cá đang mở -> bấm tắt ({i + 1}/{max_tries})")
            click()
            self.sleep(0.4)
        return not has_fish_card(grab(sct, self.rect))

    def close_fish_card(self, sct):
        """Sau khi câu trúng: chỉ bấm tắt bảng sau khi đã thấy bảng, rồi xác nhận đã đóng."""
        c = self.cfg
        self.set("Xử lý bảng cá")
        self.sleep(c["after_game_delay"])
        if self.stop_evt.is_set():
            return False
        seen = has_fish_card(grab(sct, self.rect))
        if not seen:
            if not self.move_to_click_pos():
                return False
            click()                                       # bấm 1 lần: hiện bảng cá
            deadline = time.time() + max(0.5, float(c["card_gap"])) + 0.5
            while time.time() < deadline and not self.stop_evt.is_set():
                if has_fish_card(grab(sct, self.rect)):
                    seen = True
                    break
                self.sleep(0.1)
        if not seen:
            self.log("Không thấy bảng cá sau lần bấm đầu -> không bấm bừa lần thứ hai.")
            self.dump_diag("khong_thay_bang_ca")
            return False
        self.sleep(c["card_gap"])
        if self.stop_evt.is_set() or not self.move_to_click_pos():
            return False
        click()                                           # bấm 1 lần: tắt bảng cá
        self.sleep(0.35)
        if has_fish_card(grab(sct, self.rect)):
            self.log("Bảng cá chưa tắt hẳn -> tự bấm đóng lại...")
            return self.dismiss_open_card(sct, max_tries=4)
        self.sleep(0.1)
        if has_fish_card(grab(sct, self.rect)):
            return self.dismiss_open_card(sct, max_tries=4)
        return True

    def cycle(self, sct):
        """Một lượt thả câu -> bắt cá -> chỉ xử lý bảng cá khi kết quả thật sự là bắt được."""
        c = self.cfg
        if has_fish_card(grab(sct, self.rect)):
            self.log("Phát hiện bảng cá cũ còn mở -> tự đóng trước khi thả câu.")
            if not self.dismiss_open_card(sct, max_tries=4):
                self.log("Không đóng được bảng cá, bỏ qua lượt này để tránh bấm bị nuốt.")
                self.sleep(0.5)
                return False
            self.sleep(0.4)
        self.set("Thả câu")
        self.sleep(c["pre_cast_delay"])
        if self.stop_evt.is_set():
            return False
        if not self.cast_rod(sct):
            self.sleep(0.5)
            return False
        if self.stop_evt.is_set():
            return False

        self.sleep(random.uniform(*c["cast_settle"]))
        if has_fish_card(grab(sct, self.rect)):
            self.log("Bảng cá vừa bật lên (từ lượt trước) -> tự đóng rồi thả câu lại!")
            self.dismiss_open_card(sct, max_tries=4)
            self.sleep(0.5)
            return False
        base = self.take_baseline(sct)
        geo = self.wait_for_bite(sct, base)
        if geo is None:
            return False
        self.note_response("minigame xuất hiện")

        result = self.play(sct, geo)
        if self.stop_evt.is_set():
            return result == "caught"
        if result == "caught":
            card_ok = self.close_fish_card(sct)
            self.state["caught"] += 1
            self.note_response("bắt được cá")
            if not card_ok:
                self.log("Đã bắt được cá nhưng chưa xác nhận đóng bảng -> lượt sau sẽ kiểm tra lại.")
            self.log(f"Xong lượt #{self.state['caught']} -> đợi {c['after_card_delay']}s rồi thả câu lại")
            self.sleep(c["after_card_delay"])
            return True
        if result == "escaped":
            self.set("Câu hụt, chuẩn bị thả lại")
            self.log(f"Đã xác nhận cá thoát -> không bấm bảng cá, đợi {c['after_card_delay']}s rồi thả lại.")
        else:
            self.set("Kết quả chưa rõ, chuẩn bị thả lại")
            self.log(f"Không đủ dữ liệu để xác nhận bắt/hụt -> không bấm bảng cá, đợi {c['after_card_delay']}s rồi thả lại.")
        self.sleep(c["after_card_delay"])
        return False

    # ---------------------------------------------------------------- chấm than
    def red_region(self, img):
        H, W = img.shape[:2]
        return img[: int(H * 0.75), int(W * 0.10): int(W * 0.90)][::2, ::2]

    def bite_limit(self, region):
        """Ngưỡng pixel mới (chuẩn ở 1080p) quy đổi theo kích thước vùng quét."""
        return max(8, self.cfg["bite_threshold"] * region.shape[0] * region.shape[1] / 311040.0)

    def bite_count(self, region, base):
        c = self.cfg
        return new_red_pixels(
            region, base,
            diff=c.get("bite_red_diff", 40),
            min_r=c.get("bite_min_r", 170),
            rg_diff=c.get("bite_rg_diff", 35),
        )

    def take_baseline(self, sct):
        base = None
        for _ in range(5):
            if self.stop_evt.is_set():
                break
            red = redness(self.red_region(grab(sct, self.rect)))
            base = red if base is None else np.maximum(base, red)
            self.sleep(0.07)
        return dilate_max(base, 2) if base is not None else None

    def wait_for_bar(self, sct, timeout):
        end = time.time() + timeout
        while time.time() < end and not self.stop_evt.is_set():
            geo = find_minigame(grab(sct, self.rect))
            if geo:
                return geo
            self.sleep(0.03)
        return None

    def wait_for_bite(self, sct, base):
        """Chờ dấu chấm than đỏ/hồng -> bấm -> chờ thanh minigame hiện. Trả về hình học thanh hoặc None."""
        c = self.cfg
        start = last_report = time.time()
        last_click = 0.0
        consec = 0
        max_new = 0
        confirm_needed = max(1, int(c.get("bite_confirm", 2)))
        self.set("Chờ cá cắn")
        while not self.stop_evt.is_set():
            now = time.time()
            if now - start > c["wait_timeout"]:
                self.stat("timeouts")
                self.log("Chờ cá quá lâu, thả câu lại.")
                self.dump_diag("cho_ca_qua_lau")
                if c["bite_auto"] and self.bite_scale > 0.35:
                    self.bite_scale = max(0.35, self.bite_scale * 0.75)
                    self.log(f"Tự hạ ngưỡng chấm than còn {self.bite_scale:.0%} để nhạy hơn.")
                self.false_clicks = 0
                return None
            if self.watchdog():
                return None
            img = grab(sct, self.rect)
            geo = find_minigame(img)
            if geo:
                self.false_clicks = 0
                return geo
            if has_fish_card(img):
                self.log("Thấy bảng cá còn mở khi đang chờ cá -> tự bấm đóng rồi thả câu lại!")
                self.dismiss_open_card(sct, max_tries=4)
                return None
            if c["bite_enabled"] and base is not None and now - last_click > 1.0:
                region = self.red_region(img)
                n_new = self.bite_count(region, base)
                max_new = max(max_new, n_new)
                limit = self.bite_limit(region) * (self.bite_scale if c["bite_auto"] else 1.0)
                if now - last_report > 5:
                    self.log(f"Đang chờ cá cắn... (pixel hồng/đỏ mới: {n_new}, cao nhất: {max_new}, ngưỡng {int(limit)})")
                    last_report = now
                    max_new = 0
                consec = consec + 1 if n_new >= limit else 0
                if consec >= confirm_needed:
                    self.log(f"Cá cắn! (thấy chấm than: {n_new} >= {int(limit)}) -> bấm vào minigame")
                    self.stat("bites")
                    self.note_response("cá cắn")
                    self.sleep(random.uniform(0.04, 0.12))
                    if not self.move_to_click_pos():
                        self.log("Không bấm được vì chưa xác định được điểm trong cửa sổ game.")
                        return None
                    click()
                    last_click = time.time()
                    consec = 0
                    max_new = 0
                    geo = self.wait_for_bar(sct, 6.0)
                    if geo:
                        self.false_clicks = 0
                        return geo
                    self.false_clicks += 1
                    self.log("Chưa thấy thanh minigame sau khi bấm, tiếp tục chờ...")
                    self.dump_diag("khong_thay_thanh")
                    if c["bite_auto"] and self.false_clicks >= 2 and self.bite_scale < 1.0:
                        self.bite_scale = min(1.0, self.bite_scale * 1.2)
                        self.log(f"Bấm nhầm nhiều lần -> nâng ngưỡng lên {self.bite_scale:.0%}.")
                        self.false_clicks = 0
            self.sleep(0.02)
        return None

    # ---------------------------------------------------------------- minigame
    def play(self, sct, geo):
        c = self.cfg
        self.set("Đang chơi minigame")
        self.sleep(random.uniform(*c["start_click_delay"]))
        if self.stop_evt.is_set():
            return "incomplete"
        for _ in range(4):                                # làm mới hình học khi thanh đã hiện đầy đủ
            if self.stop_evt.is_set():
                return "incomplete"
            g2 = find_minigame(grab(sct, self.rect))
            if g2 and (g2["x1"] - g2["x0"]) >= (geo["x1"] - geo["x0"]):
                geo = g2
            self.sleep(0.05)
        width = geo["x1"] - geo["x0"]
        region = {"left": self.rect["left"] + geo["x0"], "top": self.rect["top"] + geo["by0"],
                  "width": width, "height": geo["ty1"] - geo["by0"]}
        ctrl = SmartController(c["hold_moves"], width, c["latency"])
        if self.stop_evt.is_set():
            return "incomplete"
        self.log(f"Vào minigame (thanh rộng {width}px), bấm bắt đầu câu.")
        click()

        started = t0 = last_present = last_box = last_active = time.perf_counter()
        retries = 0
        gray_retries = 0
        gray_since = None
        gray_start_box = None
        last_gray_click = 0.0
        active_seen = False
        holding = False
        timed_out = False
        escaped_early = False
        widths = []
        last_prog, prog_max = None, 0.0
        gray_retry_delay = float(c.get("gray_retry_delay", 0.8))
        gray_miss_time = float(c.get("gray_miss_time", 2.0))
        end_grace = float(c.get("end_timeout", 0.5)) + float(c.get("end_confirm", 0.6))
        chest_enabled = bool(c.get("chest_enabled", True))
        chest_hold = float(c.get("chest_hold", 2.5))
        chest_travel_grace = float(c.get("chest_travel_grace", 1.5))
        chest_min_progress = float(c.get("chest_min_progress", 0.20))
        chest_max_grabs = int(c.get("chest_max_grabs", 4))
        chest_same_frac = float(c.get("chest_same_frac", 0.03))
        chest_phase = None
        chest_target = None
        chest_phase_start = 0.0
        chest_done = []
        last_target_kind = "fish"
        last_target_seen = t0

        while not self.stop_evt.is_set():
            now = time.perf_counter()
            reg_img = grab(sct, region)
            present, fish, box, box_w, active = read_minigame(reg_img, geo)
            prog = read_progress(reg_img, geo)
            chest = read_chest(reg_img, geo) if chest_enabled else None
            if prog is not None:
                last_prog = prog
                prog_max = max(prog_max, prog)
            if present:
                last_present = now
            elif now - last_present > end_grace:
                break                                     # minigame đã tắt sau thời gian xác nhận
            if now - t0 > 180:
                self.log("Minigame kéo dài >180s, bỏ qua.")
                timed_out = True
                break
            if active:
                active_seen = True
                last_active = now
                gray_since = None
                gray_start_box = None
            elif not active_seen and now - started > 1.6 and retries < 3:
                retries += 1
                started = now
                self.log(f"Ô chưa kích hoạt, bấm lại để bắt đầu câu ({retries}/3)")
                click()

            if box is not None and box_w:                 # bỏ khung hình mà ô bị che/nhận diện lẫn
                widths.append(box_w)
                widths[:] = widths[-15:]
                ref = float(np.median(widths))
                if len(widths) >= 5 and abs(box_w - ref) > 0.15 * ref:
                    box = None
            if box is not None:
                last_box = now

            if active_seen and not active and box is not None:
                if gray_since is None:
                    gray_since = now
                    gray_start_box = box
                elif (now - gray_since >= gray_retry_delay
                      and abs(box - gray_start_box) < 0.04 * width
                      and box > 0.22 * width and box < 0.78 * width
                      and gray_retries < 2
                      and now - last_gray_click > 1.5):
                    gray_retries += 1
                    last_gray_click = now
                    if holding:
                        pydirectinput.mouseUp()
                        holding = False
                    self.log(f"Ô chuyển xám và đứng yên giữa thanh -> bấm thử lại ({gray_retries}/2)")
                    click()
                if (now - gray_since >= gray_miss_time and present
                        and abs(box - gray_start_box) < 0.08 * width):
                    self.log("Ô xám đứng yên liên tục trong khi cá vẫn chạy -> xác nhận câu hụt.")
                    escaped_early = True
                    break
            elif box is None:
                gray_since = None
                gray_start_box = None

            if chest_phase == "collect" and now - chest_phase_start >= chest_hold:
                chest_done.append(chest_target)
                self.stat("chests")
                self.log("Đã thu rương -> quay lại câu cá.")
                chest_phase = None
                chest_target = None
            if chest_phase is None and chest is not None and len(chest_done) < chest_max_grabs:
                chest_pos = chest[0]
                already_done = any(abs(chest_pos - done) < chest_same_frac * width for done in chest_done)
                progress_now = prog if prog is not None else last_prog
                if not already_done and progress_now is not None and progress_now >= chest_min_progress:
                    chest_target = chest_pos
                    chest_phase = "travel"
                    chest_phase_start = now
                    self.log(f"Phát hiện rương tại {chest_pos:.0f}px -> ưu tiên thu rương.")
            if chest_phase == "travel":
                if box is not None and abs(box - chest_target) <= max(0.03 * width, (box_w or 0) / 2.0):
                    chest_phase = "collect"
                    chest_phase_start = now
                    self.log("Đã đưa ô vào rương -> giữ để thu.")
                elif now - chest_phase_start > chest_travel_grace:
                    self.log("Không tới được rương đúng hạn -> bỏ qua và quay lại cá.")
                    chest_done.append(chest_target)
                    chest_phase = None
                    chest_target = None
            if chest_phase is not None:
                target = chest_target
                target_kind = "chest"
            else:
                target = fish
                target_kind = "fish"
            if target_kind != last_target_kind:
                ctrl.retarget()
                last_target_kind = target_kind
            if target is not None and box_w and width > box_w:
                half = box_w / 2.0
                target = min(max(target, half), width - half)
            if target is not None:
                last_target_seen = now
            if active_seen and target is not None:
                want = ctrl.update(target, box, now)
            elif active_seen and now - last_target_seen > 0.25:
                want = False
            else:
                want = holding
            if chest_phase is None and box is None and now - last_box > 0.5:
                want = False                              # mất dấu ô quá lâu: thả ra cho an toàn
            if want and not holding:
                pydirectinput.mouseDown()
                holding = True
            elif not want and holding:
                pydirectinput.mouseUp()
                holding = False
            time.sleep(0.002)
        if holding:
            pydirectinput.mouseUp()
        if self.stop_evt.is_set():
            return "incomplete"
        duration = time.perf_counter() - t0
        inactive_tail = (last_present - last_active) if active_seen else duration
        prog_txt = f"{last_prog:.0%}" if last_prog is not None else "?"
        if escaped_early:
            self.stat("escapes")
            self.dump_diag("ca_thoat")
            return "escaped"
        result = classify_reel(last_prog, prog_max, inactive_tail, active_seen, duration,
                               timed_out, c["catch_progress_min"], gray_miss_time)
        if result == "caught":
            self.log(f"Minigame xong sau {duration:.1f}s, tiến trình {prog_txt} -> bắt được cá.")
            return "caught"
        if result == "escaped":
            low_progress = (last_prog is not None and prog_max >= 0.4
                            and last_prog < float(c["catch_progress_min"]))
            why = f"tiến trình chỉ {prog_txt}" if low_progress else f"ô xám {inactive_tail:.1f}s trước khi tắt"
            self.log(f"Minigame kết thúc sau {duration:.1f}s ({why}) -> cá thoát.")
            self.stat("escapes")
            self.dump_diag("ca_thoat")
            return "escaped"
        if result == "incomplete":
            self.log(f"Minigame không hoàn thành (kéo dài {duration:.1f}s, tiến trình {prog_txt}).")
            return "incomplete"
        self.stat("unknown")
        self.log(f"Minigame xong sau {duration:.1f}s nhưng tiến trình {prog_txt} không đủ để kết luận. "
                 "Sẽ không bấm bảng cá.")
        self.dump_diag("ket_qua_khong_ro")
        return "unknown"


# ------------------------------------------------------------------ giao diện
def format_elapsed(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def run_gui():
    import tkinter as tk
    from tkinter import ttk, scrolledtext

    BG = "#0F172A"
    PANEL = "#1E293B"
    PANEL_2 = "#334155"
    TEXT = "#E2E8F0"
    MUTED = "#94A3B8"
    ACCENT = "#10B981"
    DANGER = "#EF4444"
    LOG_BG = "#020617"

    class App:
        def __init__(self):
            self.cfg = load_cfg()
            self.state = {"status": "Chưa chạy", "caught": 0, "start": None}
            self.logq = queue.Queue()
            self.log_lines = deque(maxlen=2000)
            self.bot = None
            self.busy = False
            self._elapsed = 0

            r = self.root = tk.Tk()
            r.title(f"AutoFish {__version__}")
            r.geometry("760x620")
            r.minsize(700, 560)
            r.configure(bg=BG)
            self._configure_style(ttk)
            self._build_ui(ttk)
            self._register_hotkeys()
            r.protocol("WM_DELETE_WINDOW", self.on_close)
            r.after(100, self.tick)
            self.log(f"AutoFish {__version__}. Quyền admin: {'có' if is_admin() else 'không'}"
                     + ("" if is_admin() else " (nếu F6/F7 không ăn hoặc chuột không có tác dụng trong game, hãy chạy Chay_AutoFish_Admin.bat)"))
            self.log("Trang bị cần câu trong game, đứng đối diện mặt nước.")
            self.log("Bấm 'Chọn chỗ thả câu' một lần, sau đó F6 (hoặc Ctrl+Alt+S) để chạy, F7 (hoặc Ctrl+Alt+X) để dừng.")
            self.log("Có tiếng bíp khi bắt đầu/dừng. Laptop: nếu F6/F7 không ăn, giữ phím Fn hoặc dùng Ctrl+Alt+S / Ctrl+Alt+X.")

        def _configure_style(self, ttk):
            style = ttk.Style(self.root)
            try:
                style.theme_use("clam")
            except tk.TclError:
                pass
            style.configure("AutoFish.TFrame", background=BG)
            style.configure("AutoFish.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
            style.configure("AutoFish.Title.TLabel", background=BG, foreground="#F8FAFC", font=("Segoe UI", 20, "bold"))
            style.configure("AutoFish.Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9))
            style.configure("AutoFish.TButton", background=PANEL_2, foreground=TEXT, font=("Segoe UI", 10), padding=7)
            style.map("AutoFish.TButton", background=[("active", "#475569")])
            style.configure("AutoFish.Accent.TButton", background=ACCENT, foreground="#052E16", font=("Segoe UI", 10, "bold"), padding=8)
            style.map("AutoFish.Accent.TButton", background=[("active", "#34D399")])
            style.configure("AutoFish.Danger.TButton", background=DANGER, foreground="white", font=("Segoe UI", 10, "bold"), padding=8)
            style.map("AutoFish.Danger.TButton", background=[("active", "#F87171")])
            style.configure("AutoFish.TCheckbutton", background=BG, foreground=TEXT, font=("Segoe UI", 9))
            style.configure("AutoFish.TEntry", fieldbackground=PANEL, foreground=TEXT, padding=4)
            style.configure("AutoFish.TNotebook", background=BG, borderwidth=0)
            style.configure("AutoFish.TNotebook.Tab", background=PANEL, foreground=TEXT, padding=(12, 6))
            style.map("AutoFish.TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", "#052E16")])

        def _build_ui(self, ttk):
            main = ttk.Frame(self.root, style="AutoFish.TFrame", padding=14)
            main.pack(fill="both", expand=True)

            header = ttk.Frame(main, style="AutoFish.TFrame")
            header.pack(fill="x")
            title_box = ttk.Frame(header, style="AutoFish.TFrame")
            title_box.pack(side="left")
            ttk.Label(title_box, text="AUTO FISH", style="AutoFish.Title.TLabel").pack(anchor="w")
            ttk.Label(title_box, text=f"Blox Fruits · v{__version__}", style="AutoFish.Muted.TLabel").pack(anchor="w")
            status_card = tk.Frame(header, bg=PANEL, padx=12, pady=6)
            status_card.pack(side="right")
            self.status = tk.StringVar(value="Chưa chạy")
            tk.Label(status_card, textvariable=self.status, bg=PANEL, fg=ACCENT,
                     font=("Segoe UI", 11, "bold")).pack()

            stats = ttk.Frame(main, style="AutoFish.TFrame")
            stats.pack(fill="x", pady=(12, 4))
            self.stat_vars = {}
            cards = (
                ("caught", "CÁ BẮT ĐƯỢC", "#34D399"),
                ("chests", "RƯƠNG", "#F59E0B"),
                ("casts", "THẢ CẦN", "#60A5FA"),
                ("bites", "CÁ CẮN", "#FBBF24"),
                ("escapes", "CÁ THOÁT", "#F87171"),
                ("time", "THỜI GIAN", "#C4B5FD"),
            )
            for column, (key, caption, color) in enumerate(cards):
                stats.columnconfigure(column, weight=1)
                card = tk.Frame(stats, bg=PANEL, padx=8, pady=8)
                card.grid(row=0, column=column, sticky="ew", padx=4)
                value = tk.StringVar(value="00:00:00" if key == "time" else "0")
                font = ("Segoe UI", 14 if key == "time" else 18, "bold")
                tk.Label(card, textvariable=value, bg=PANEL, fg=color, font=font).pack()
                tk.Label(card, text=caption, bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).pack()
                self.stat_vars[key] = value
            self.stats2 = tk.StringVar(value="")
            ttk.Label(main, textvariable=self.stats2, style="AutoFish.Muted.TLabel").pack(anchor="w", padx=4, pady=(0, 8))

            controls = ttk.Frame(main, style="AutoFish.TFrame")
            controls.pack(fill="x", pady=(0, 10))
            self.start_btn = ttk.Button(controls, text="Bắt đầu F6", command=self.start, style="AutoFish.Accent.TButton")
            self.start_btn.pack(side="left", padx=4)
            self.stop_btn = ttk.Button(controls, text="Dừng F7", command=self.stop, style="AutoFish.Danger.TButton")
            self.stop_btn.pack(side="left", padx=4)
            ttk.Button(controls, text="Chọn chỗ", command=self.pick_cast, style="AutoFish.TButton").pack(side="left", padx=4)
            ttk.Button(controls, text="Test", command=self.test_detect, style="AutoFish.TButton").pack(side="left", padx=4)
            ttk.Button(controls, text="Debug", command=self.debug_shot, style="AutoFish.TButton").pack(side="left", padx=4)
            ttk.Button(controls, text="Lưu log", command=self.open_logs, style="AutoFish.TButton").pack(side="left", padx=4)
            self.stop_btn.state(["disabled"])

            self.notebook = ttk.Notebook(main, style="AutoFish.TNotebook")
            self.notebook.pack(fill="both", expand=True)
            log_tab = ttk.Frame(self.notebook, style="AutoFish.TFrame", padding=8)
            settings_tab = ttk.Frame(self.notebook, style="AutoFish.TFrame", padding=10)
            self.notebook.add(log_tab, text="Nhật ký")
            self.notebook.add(settings_tab, text="Cài đặt")
            self.logbox = scrolledtext.ScrolledText(
                log_tab, height=12, wrap="word", state="disabled", bg=LOG_BG, fg="#D1FAE5",
                insertbackground="white", selectbackground=PANEL_2, font=("Consolas", 9),
                relief="flat", borderwidth=0,
            )
            self.logbox.pack(fill="both", expand=True)
            self._build_settings(settings_tab, ttk)

            footer = ttk.Frame(main, style="AutoFish.TFrame")
            footer.pack(fill="x", pady=(8, 0))
            ttk.Label(footer, text="F6 bắt đầu · F7 dừng · Ctrl+Alt+S/X nếu laptop không nhận phím",
                      style="AutoFish.Muted.TLabel").pack(side="left")
            ttk.Label(footer, text="logs/ · diag/", style="AutoFish.Muted.TLabel").pack(side="right")

        def _build_settings(self, parent, ttk):
            left = ttk.Frame(parent, style="AutoFish.TFrame")
            left.pack(side="left", fill="both", expand=True, padx=(0, 12))
            right = ttk.Frame(parent, style="AutoFish.TFrame")
            right.pack(side="left", fill="both", expand=True)
            self.vars = {}
            numbers = (
                ("Giới hạn giờ (0 = vô hạn)", "max_hours"),
                ("Cảnh báo kẹt (phút)", "stuck_minutes"),
                ("Ngưỡng chấm than", "bite_threshold"),
                ("Giữ chuột thả cần (s)", "cast_hold"),
                ("Dừng khi game treo (phút)", "safety_minutes"),
                ("Số lần thử thả cần", "cast_attempts"),
            )
            checks = (
                ("Tự bấm khi cá cắn", "bite_enabled"),
                ("Đưa Roblox lên trước", "focus_window"),
                ("Tự di chuột tới chỗ thả", "move_mouse"),
                ("Tự dừng khi kẹt", "stop_on_stuck"),
                ("Kiểm tra thanh sức mạnh", "cast_verify"),
                ("Tự chỉnh độ nhạy chấm than", "bite_auto"),
                ("Lưu ảnh chẩn đoán", "diag_files"),
            )
            for row, (label, key) in enumerate(numbers):
                self.add_num(left, label, key, row)
            for row, (label, key) in enumerate(checks):
                self.add_check(right, label, key, row)
            ttk.Label(parent, text="Thông số nâng cao: config.json", style="AutoFish.Muted.TLabel").pack(anchor="w", pady=(8, 0))

        def _register_hotkeys(self):
            self.cmdq = queue.Queue()
            for combo, cmd in (("f6", "start"), ("ctrl+alt+s", "start"), ("f7", "stop"), ("ctrl+alt+x", "stop")):
                try:
                    keyboard.add_hotkey(combo, lambda c=cmd: self.cmdq.put(c))
                except Exception as e:
                    self.log(f"Không đăng ký được phím {combo}: {e!r}")
            try:
                keyboard.on_press(lambda e: self.cmdq.put("key:" + str(e.name)) if e.name in ("f6", "f7", "f8") else None)
            except Exception as e:
                self.log(f"Không nghe được bàn phím: {e!r}")

        def add_num(self, parent, label, key, row):
            ttk.Label(parent, text=label, style="AutoFish.TLabel").grid(row=row, column=0, sticky="w", padx=6, pady=2)
            v = tk.StringVar(value=str(self.cfg[key]))
            ttk.Entry(parent, textvariable=v, width=8, style="AutoFish.TEntry").grid(row=row, column=1, padx=6)
            self.vars[key] = ("num", v)

        def add_check(self, parent, label, key, row):
            v = tk.BooleanVar(value=bool(self.cfg[key]))
            ttk.Checkbutton(parent, text=label, variable=v, style="AutoFish.TCheckbutton").grid(
                row=row, column=0, sticky="w", padx=6, pady=2)
            self.vars[key] = ("bool", v)

        def read_settings(self):
            for k, (kind, v) in self.vars.items():
                try:
                    if kind == "bool":
                        self.cfg[k] = bool(v.get())
                    else:
                        s = v.get().strip()
                        self.cfg[k] = float(s) if "." in s else int(s)
                except ValueError:
                    pass

        def log(self, msg):
            line = time.strftime("[%H:%M:%S] ") + msg
            self.log_lines.append(line)
            self.logq.put(line)

        def tick(self):
            while not self.cmdq.empty():
                cmd = self.cmdq.get()
                if cmd == "start":
                    self.start()
                elif cmd == "stop":
                    self.stop()
                elif cmd.startswith("key:"):
                    self.log(f"Đã nhận phím {cmd[4:].upper()}")
            while not self.logq.empty():
                self.logbox.configure(state="normal")
                self.logbox.insert("end", self.logq.get() + "\n")
                self.logbox.see("end")
                self.logbox.configure(state="disabled")
            self.status.set(self.state["status"])
            alive = self.bot and self.bot.is_alive()
            if alive and self.state["start"]:
                self._elapsed = int(time.time() - self.state["start"])
            st = self.state
            self.stat_vars["caught"].set(str(st.get("caught", 0)))
            self.stat_vars["chests"].set(str(st.get("chests", 0)))
            self.stat_vars["casts"].set(str(st.get("casts", 0)))
            self.stat_vars["bites"].set(str(st.get("bites", 0)))
            self.stat_vars["escapes"].set(str(st.get("escapes", 0)))
            self.stat_vars["time"].set(format_elapsed(self._elapsed))
            self.stats2.set(f"Thử lại {st.get('cast_retries', 0)} · Chờ quá lâu {st.get('timeouts', 0)} · Không rõ {st.get('unknown', 0)}")
            if alive:
                self.start_btn.state(["disabled"])
                self.stop_btn.state(["!disabled"])
            else:
                self.start_btn.state(["!disabled"])
                self.stop_btn.state(["disabled"])
            self.root.after(100, self.tick)

        def open_logs(self):
            try:
                path = save_log(self.log_lines, LOG_DIR)
                os.startfile(LOG_DIR)
                self.log(f"Đã lưu log: {path}")
            except Exception as e:
                self.log(f"Không lưu được log: {e!r}")

        def on_close(self):
            try:
                if self.bot and self.bot.is_alive():
                    self.bot.stop()
                    self.bot.join(timeout=2)
                self.read_settings()
                save_cfg(self.cfg)
            finally:
                try:
                    pydirectinput.mouseUp()
                except Exception:
                    pass
                self.root.destroy()

        def start(self):
            if (self.bot and self.bot.is_alive()) or self.busy:
                return
            self.read_settings()
            if not self.cfg.get("click_pos") and not self.cfg.get("click_rel"):
                self.log("Chưa chọn chỗ thả câu! Bấm 'Chọn chỗ thả câu' rồi rê chuột tới mặt nước trong game.")
                beep_async(300, 500)
                return
            save_cfg(self.cfg)
            self._elapsed = 0
            self.state["start"] = time.time()
            self.bot = FishBot(self.cfg, self.state, self.log)
            self.bot.start()
            beep_async(1000, 200)

        def stop(self):
            if self.bot and self.bot.is_alive():
                self.bot.stop()
                beep_async(600, 250)

        def pick_cast(self):
            if self.busy or (self.bot and self.bot.is_alive()):
                self.log("Hãy dừng bot trước.")
                return
            self.busy = True

            def work():
                try:
                    self.log("Trong 5 giây: chuyển sang game và rê chuột tới chỗ MẶT NƯỚC muốn thả câu, rồi giữ yên.")
                    for i in range(5, 0, -1):
                        self.state["status"] = f"Rê chuột tới mặt nước trong game... chọn sau {i}s"
                        beep_async(700, 120)
                        time.sleep(1)
                    x, y = cursor_pos()
                    self.cfg["click_pos"] = [x, y]
                    hwnd = find_roblox()
                    rect = client_rect(hwnd) if hwnd else None
                    if rect and point_in_rect(rect, x, y):
                        self.cfg["click_rel"] = point_to_relative(rect, x, y)
                        self.log(f"Đã lưu chỗ thả câu theo cửa sổ Roblox: "
                                 f"{self.cfg['click_rel'][0]:.3f}, {self.cfg['click_rel'][1]:.3f}.")
                    else:
                        self.cfg["click_rel"] = None
                        self.log("Không xác định được cửa sổ Roblox tại điểm vừa chọn; bot sẽ thử chuyển đổi khi chạy.")
                    save_cfg(self.cfg)
                    beep_async(1200, 350)
                    self.log("Bấm F6 (hoặc nút Bắt đầu) để chạy.")
                finally:
                    self.busy = False
                    self.state["status"] = "Chưa chạy"

            threading.Thread(target=work, daemon=True).start()

        def test_detect(self):
            if self.busy or (self.bot and self.bot.is_alive()):
                self.log("Hãy dừng bot trước.")
                return
            self.busy = True

            def work():
                try:
                    self.log("Test 20s: vào minigame/để cá cắn, xem log nhận diện bên dưới.")
                    with mss.mss() as sct:
                        hwnd = find_roblox()
                        if not hwnd:
                            self.log("Không thấy cửa sổ Roblox, dừng test.")
                            return
                        rect = client_rect(hwnd)
                        probe = FishBot(self.cfg, {}, self.log)
                        base = None
                        end = time.time() + 20
                        while time.time() < end:
                            img = grab(sct, rect)
                            geo = find_minigame(img)
                            if geo:
                                reg = img[geo["by0"]:geo["ty1"], geo["x0"]:geo["x1"]]
                                _present, fish, box, bw, act = read_minigame(reg, geo)
                                prog = read_progress(reg, geo)
                                chest = read_chest(reg, geo)
                                self.log(f"MINIGAME  thanh={geo['x1'] - geo['x0']}px  "
                                         f"cá={None if fish is None else round(fish)}  "
                                         f"rương={None if chest is None else round(chest[0])}  "
                                         f"ô={None if box is None else round(box)} (rộng {bw}, {'xanh' if act else 'xám'})  "
                                         f"tiến trình={'?' if prog is None else f'{prog:.0%}'}")
                            else:
                                region = probe.red_region(img)
                                if base is None:
                                    base = dilate_max(redness(region), 2)
                                    self.log("Đã lấy khung nền cho chấm than. Hãy thả câu và chờ cá cắn...")
                                else:
                                    n = probe.bite_count(region, base)
                                    ms = meter_score(img)
                                    self.log(f"Không thấy minigame | pixel hồng/đỏ mới: {n} "
                                             f"(ngưỡng ~{int(probe.bite_limit(region))}) | thanh sức mạnh: {ms} "
                                             f"(cần {int(self.cfg['meter_min_frac'] * img.shape[0])}) | "
                                             f"bảng cá: {'MỞ' if has_fish_card(img) else 'không'}")
                            time.sleep(0.4)
                except Exception as e:
                    self.log(f"Lỗi test: {e!r}")
                finally:
                    self.busy = False

            threading.Thread(target=work, daemon=True).start()

        def debug_shot(self):
            def work():
                try:
                    with mss.mss() as sct:
                        hwnd = find_roblox()
                        if not hwnd:
                            self.log("Không thấy cửa sổ Roblox, không chụp debug.")
                            return
                        rect = client_rect(hwnd)
                        path = os.path.join(BASE, "debug_window.png")
                        save_png(path, grab(sct, rect))
                        self.log(f"Đã lưu {path}")
                except Exception as e:
                    self.log(f"Lỗi chụp: {e!r}")

            threading.Thread(target=work, daemon=True).start()

    app = App()
    try:
        app.root.mainloop()
    finally:
        try:
            pydirectinput.mouseUp()
        except Exception:
            pass
    return app

if __name__ == "__main__":
    try:
        run_gui()
    except Exception:
        import traceback
        with open(os.path.join(BASE, "crash.log"), "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise
