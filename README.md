# War Spying Robot

Flask web app that combines your **person**, **fire/smoke** and **weapon** detectors.

* **Home** page, **Sign up / Log in**, and a **Dashboard** with *Person | Fire | Weapon* tabs
* Click a tab -> the camera opens in an OpenCV window (`cv2.imshow`) with live detection
* Every detection is saved (annotated photo) and the photo is sent to **Telegram**
* Press **Q** in the video window, or click **Stop** on the dashboard, to stop

## 1. Install (Windows / Linux / macOS)

```bash
cd war_spying_robot
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Python 3.9 - 3.12 is fine. The first Person run downloads the person model, so be online.

## 2. Telegram setup

1. Telegram -> **@BotFather** -> `/newbot` -> copy the **token**.
2. Send any message to your new bot, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the number in `"chat":{"id": ...}`.
3. Copy `.env.example` to `.env` and fill:

```
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=123456789
```

(Optional) set `ALERT_LATITUDE` / `ALERT_LONGITUDE` to also send a map pin with fire and weapon alerts.

## 3. Run

```bash
python app.py          # or double-click run.bat on Windows
```

Open <http://127.0.0.1:5000>, sign up, log in, and click a tab.
Use **Send test message** on the dashboard to check your Telegram settings.

> The app must run **on the computer that has the camera and screen** - `cv2.imshow` opens a
> window on that machine. It will not show video on a remote server / Docker.

## Project layout

```
app.py                  Flask app (pages, auth, dashboard API)
manager.py              starts/stops the detector process
config.py / database.py settings (from .env) and SQLite storage
detectors/
  run_detector.py       camera loop + cv2.imshow + alerts (one process per detector)
  person_detector.py    Ultralytics YOLO (your person.py model)
  yolov5_detector.py    YOLOv5 for fire_smoke.pt and weapon.pt
  common.py             Telegram, snapshots, robot hardware hook
weights/                fire_smoke.pt, weapon.pt
models/ utils/          YOLOv5 code from your project (small compatibility fixes)
templates/ static/      pages, CSS, JS
captures/               saved alert photos        logs/detector.log   detector output
instance/               database (war_spying_robot.db) - created on first run
```

## What I changed compared with your original scripts

| Original | Now |
|---|---|
| Bot token written inside `fire_detection.py` / `weapon_detection.py` | Read from `.env` only. **That old token was visible in your files - revoke it in @BotFather (`/revoke`) and use a new one.** |
| Alert on *every frame* (spam) | One photo per `ALERT_COOLDOWN` seconds (default 30) per detector, like your `person.py` |
| Fire alert depended on the last box in the frame | Alerts only when `Fire_Smoke_Detected` is found (`No_Fire_Detected` is ignored) |
| `telepot` (abandoned, breaks on new Python) | Plain `requests` calls to the Telegram API |
| `serial_test.Send("B")` / `Send("H")` | Kept: put your `serial_test.py` next to `app.py`; robot commands are throttled to 1/s (`HARDWARE_COOLDOWN`). Skipped silently if the file is missing |
| Global `pathlib.PosixPath = WindowsPath` hack | Applied only while loading the weights, then restored |
| YOLOv5 code on new PyTorch | `torch.load(..., weights_only=False)` (PyTorch >= 2.6 refuses these checkpoints otherwise), `pkg_resources` / `IPython` made optional, `np.float` fixed |

## Troubleshooting

* **State shows "Error"** - the message under the button comes from `logs/detector.log`.
* **Cannot open camera** - close Teams/Zoom/other apps using it, or type `1` / `2` in the *Camera* box.
  You can also enter an `rtsp://` or `http://` stream URL.
* **No video window** - make sure `opencv-python` (not `opencv-python-headless`) is installed:
  `pip uninstall opencv-python-headless` then `pip install opencv-python`.
* **Person model not found** - your ultralytics version may not know `yolo26n.pt`; the app automatically
  falls back to `yolo11n.pt` / `yolov8n.pt`, or set `PERSON_MODEL` in `.env`.
* Only one detector can use the camera at a time: clicking another tab stops the current one.
* To test with a video file instead of a camera, set `CAMERA_SOURCE=C:\path\video.mp4` in `.env`.
