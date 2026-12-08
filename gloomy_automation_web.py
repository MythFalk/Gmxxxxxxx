import asyncio
import json
import os
import re
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InputMediaPhoto,
    InputMediaVideo,
    InputMediaDocument,
    InputMediaAudio,
)
from telegram.error import RetryAfter, TimedOut, NetworkError
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

# BotFather မှ token အသစ်ကို ထည့်ပါ။
BOT_TOKEN = os.getenv("BOT_TOKEN", "9255845983:AAHsE8hx4NNvb1wRXYCMXXuM9rO27sZ_WTY").strip()

# Bot ကို အသုံးပြုခွင့်ရှိသော Telegram User ID များကို environment variable မှ သတ်မှတ်ရန်။
# ဥပမာ ADMIN_USER_IDS="123456789,987654321"
try:
    ADMIN_USER_IDS = {
        int(item.strip())
        for item in os.getenv(
            "ADMIN_USER_IDS",
            "6029486244,9157267689,7519707454"
        ).split(",")
        if item.strip()
    }
except ValueError:
    raise SystemExit("ADMIN_USER_IDS ထဲတွင် ဂဏန်း Telegram User ID များသာ ထည့်ပါ။")

def is_admin_user(user_id):
    return bool(user_id and user_id in ADMIN_USER_IDS)

async def myid_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user:
        await update.effective_message.reply_text(
            f"သင့် Telegram User ID: {update.effective_user.id}\\n"
            "ဒီ ID ကို ADMIN_USER_IDS environment variable ထဲ ထည့်ပါ။"
        )

# 1. မူရင်း Source Channel ID
SOURCE_CHANNEL_ID = -1004440694702

# 2. Target Channels နှစ်ခု (Index 0 = Basic/Pro Channel, Index 1 = Ultra Channel)
TARGET_CHANNELS = [
    -1003991446215,  # Basic, Pro User Channel
    -1003975979118,  # Ultra User Channel
]

# 4. ပြင်ဆင်ပြီးသား (Link ၂ ခု တွဲပြီးသား) Post တင်မည့် Channel ID
MODIFIED_POST_CHANNEL_ID = -1004366890369

OFFICIAL_V1_CHANNEL_ID = 0
OFFICIAL_V2_CHANNEL_ID = 0
OFFICIAL_V3_CHANNEL_ID = 0
GAME_CHANNEL_ID = 0
GAME_FILE_CHANNEL_ID = 0


# Channel IDs ကို Bot ထဲကနေ ပြင်နိုင်ရန် persistent config
CHANNEL_CONFIG_FILE = "channel_ids.json"
CHANNEL_CONFIG_KEYS = ("SOURCE_CHANNEL_ID", "BASIC_PRO_CHANNEL_ID", "ULTRA_CHANNEL_ID", "MODIFIED_POST_CHANNEL_ID", "OFFICIAL_V1_CHANNEL_ID", "OFFICIAL_V2_CHANNEL_ID", "OFFICIAL_V3_CHANNEL_ID", "GAME_CHANNEL_ID", "GAME_FILE_CHANNEL_ID")
CHANNEL_CONFIG_LABELS = {
    "SOURCE_CHANNEL_ID": "Source Channel ID",
    "BASIC_PRO_CHANNEL_ID": "Basic / Pro Channel ID",
    "ULTRA_CHANNEL_ID": "Ultra Channel ID",
    "MODIFIED_POST_CHANNEL_ID": "Code Channel ID",
    "OFFICIAL_V1_CHANNEL_ID": "Official Post V1 Channel ID",
    "OFFICIAL_V2_CHANNEL_ID": "Official Post V2 Channel ID",
    "OFFICIAL_V3_CHANNEL_ID": "Official Post V3 Channel ID",
    "GAME_CHANNEL_ID": "Game Channel ID",
    "GAME_FILE_CHANNEL_ID": "Game File Channel ID",
}

def load_channel_config():
    global SOURCE_CHANNEL_ID, TARGET_CHANNELS, MODIFIED_POST_CHANNEL_ID, OFFICIAL_V1_CHANNEL_ID, OFFICIAL_V2_CHANNEL_ID, OFFICIAL_V3_CHANNEL_ID, GAME_CHANNEL_ID, GAME_FILE_CHANNEL_ID
    defaults = {
        "SOURCE_CHANNEL_ID": SOURCE_CHANNEL_ID,
        "BASIC_PRO_CHANNEL_ID": TARGET_CHANNELS[0] if len(TARGET_CHANNELS) > 0 else 0,
        "ULTRA_CHANNEL_ID": TARGET_CHANNELS[1] if len(TARGET_CHANNELS) > 1 else 0,
        "MODIFIED_POST_CHANNEL_ID": MODIFIED_POST_CHANNEL_ID,
        "OFFICIAL_V1_CHANNEL_ID": OFFICIAL_V1_CHANNEL_ID,
        "OFFICIAL_V2_CHANNEL_ID": OFFICIAL_V2_CHANNEL_ID,
        "OFFICIAL_V3_CHANNEL_ID": OFFICIAL_V3_CHANNEL_ID,
        "GAME_CHANNEL_ID": GAME_CHANNEL_ID,
        "GAME_FILE_CHANNEL_ID": GAME_FILE_CHANNEL_ID,
    }
    try:
        if os.path.exists(CHANNEL_CONFIG_FILE):
            with open(CHANNEL_CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for key in CHANNEL_CONFIG_KEYS:
                    value = saved.get(key)
                    if isinstance(value, int) and value != 0:
                        defaults[key] = value
    except (OSError, ValueError, TypeError) as exc:
        print(f"[Channel config load warning] {exc}")
    SOURCE_CHANNEL_ID = defaults["SOURCE_CHANNEL_ID"]
    TARGET_CHANNELS = [defaults["BASIC_PRO_CHANNEL_ID"], defaults["ULTRA_CHANNEL_ID"]]
    MODIFIED_POST_CHANNEL_ID = defaults["MODIFIED_POST_CHANNEL_ID"]
    OFFICIAL_V1_CHANNEL_ID = defaults["OFFICIAL_V1_CHANNEL_ID"]
    OFFICIAL_V2_CHANNEL_ID = defaults["OFFICIAL_V2_CHANNEL_ID"]
    OFFICIAL_V3_CHANNEL_ID = defaults["OFFICIAL_V3_CHANNEL_ID"]
    GAME_CHANNEL_ID = defaults["GAME_CHANNEL_ID"]
    GAME_FILE_CHANNEL_ID = defaults["GAME_FILE_CHANNEL_ID"]

def save_channel_config():
    data = {
        "SOURCE_CHANNEL_ID": SOURCE_CHANNEL_ID,
        "BASIC_PRO_CHANNEL_ID": TARGET_CHANNELS[0],
        "ULTRA_CHANNEL_ID": TARGET_CHANNELS[1],
        "MODIFIED_POST_CHANNEL_ID": MODIFIED_POST_CHANNEL_ID,
        "OFFICIAL_V1_CHANNEL_ID": OFFICIAL_V1_CHANNEL_ID,
        "OFFICIAL_V2_CHANNEL_ID": OFFICIAL_V2_CHANNEL_ID,
        "OFFICIAL_V3_CHANNEL_ID": OFFICIAL_V3_CHANNEL_ID,
        "GAME_CHANNEL_ID": GAME_CHANNEL_ID,
        "GAME_FILE_CHANNEL_ID": GAME_FILE_CHANNEL_ID,
    }
    temp_path = CHANNEL_CONFIG_FILE + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp_path, CHANNEL_CONFIG_FILE)

load_channel_config()

# Batch Upload အတွက် Delay သတ်မှတ်ချက်များ (စက္ကန့်)
DELAY_BETWEEN_CHANNELS = 3.0
DELAY_BETWEEN_ALBUMS = 6.0
DELAY_BETWEEN_OF_VIDEOS = 3.5  # OF vd+full info တစ်ပုဒ်ချင်း ပို့ရာတွင် စောင့်မည့် စက္ကန့်

POST_INDEX_FILE = os.path.join("channel_posts_index.json")


# ==================== KEYBOARDS ====================

def get_main_keyboard():
    keyboard = [
        ["🎮 Game တင်မည်"],
        ["📢 Code channel သို့ Postတင်မည်"],
        ["📣 Official post တင်မည်"],
        ["📹 OF vd+full info စစ်မည်", "🚀 OF vd+full info တင်မည်"],
        ["📊 Photo / Videos စစ်မည်", "⏹️ စစ်ဆေးမှု ရပ်မည်"],
        ["🔗 Video Link Range"],
        ["⚙️ Channel ID ပြင်မည်"],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_channel_config_keyboard():
    # Admin က ပြင်ချင်တဲ့ setting တစ်ခုကို ကိုယ်တိုင်ရွေးချယ်ရန်။
    # Channel ID များကို အစဉ်လိုက် အလိုအလျောက် မတောင်းပါ။
    rows = [
        [CHANNEL_CONFIG_LABELS["SOURCE_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["BASIC_PRO_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["ULTRA_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["MODIFIED_POST_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["OFFICIAL_V1_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["OFFICIAL_V2_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["OFFICIAL_V3_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["GAME_CHANNEL_ID"]],
        [CHANNEL_CONFIG_LABELS["GAME_FILE_CHANNEL_ID"]],
        ["❌ ပယ်ဖျက်မည်"],
    ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, one_time_keyboard=False)



def get_confirm_keyboard():
    return ReplyKeyboardMarkup(
        [["✅ တင်မည်", "❌ မတင်ပါ"]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def get_ads_confirm_keyboard():
    return ReplyKeyboardMarkup(
        [["📤 ပို့မည်", "❌ မပို့ပါ"]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def get_cancel_keyboard():
    return ReplyKeyboardMarkup(
        [["❌ ပယ်ဖျက်မည်"]],
        resize_keyboard=True,
    )


# ==================== POST INDEX & LINK SEARCH HELPERS ====================

def load_post_index() -> dict:
    """Target Channel များတွင် တင်ခဲ့သော Post မှတ်တမ်းကို ဖတ်ယူရန်"""
    if os.path.exists(POST_INDEX_FILE):
        try:
            with open(POST_INDEX_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def save_post_index(index_data: dict):
    with open(POST_INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(index_data, f, ensure_ascii=False, indent=2)


def record_channel_post(
    channel_id: int,
    message_id: int,
    text: str,
    chat_username: str = None,
):
    """Target Channel သို့ ပို့လိုက်သော Post ၏ စာသားနှင့် Message ID ကို သိမ်းဆည်းရန်"""
    if not text or not message_id:
        return

    index_data = load_post_index()
    ch_key = str(channel_id)
    posts = index_data.setdefault(ch_key, [])

    for p in posts:
        if p.get("message_id") == message_id:
            p["text"] = text
            if chat_username:
                p["username"] = chat_username
            save_post_index(index_data)
            return

    posts.append({
        "message_id": message_id,
        "text": text,
        "username": chat_username or "",
    })

    if len(posts) > 5000:
        index_data[ch_key] = posts[-5000:]

    save_post_index(index_data)


def build_telegram_post_link(channel_id: int, message_id: int, username: str = "") -> str:
    """Channel ID နှင့် Message ID မှ Telegram Post Link တည်ဆောက်ပေးရန်"""
    if username:
        clean_uname = username.lstrip("@")
        return f"https://t.me/{clean_uname}/{message_id}"

    ch_str = str(channel_id)
    if ch_str.startswith("-100"):
        internal_id = ch_str[4:]
    elif ch_str.startswith("-"):
        internal_id = ch_str[1:]
    else:
        internal_id = ch_str

    return f"https://t.me/c/{internal_id}/{message_id}"


def extract_name_after_prefix(caption_text: str) -> str:
    """Caption ထဲရှိ 'Name - ' သို့မဟုတ် 'Name :' နောက်မှ စာသားကို ဆွဲထုတ်ပေးရန်"""
    if not caption_text:
        return ""

    for line in caption_text.splitlines():
        match = re.search(r"(?i)\bName\s*[-:：]\s*(.+)", line)
        if match:
            name_val = match.group(1).strip()
            if name_val:
                return name_val
    return ""


def find_latest_post_link_by_keyword(channel_id: int, keyword: str) -> str:
    """Target Channel ထဲတွင် keyword ပါဝင်သော နောက်ဆုံးတင်ခဲ့သည့် Post Link ကို ရှာပေးရန်"""
    if not keyword:
        return "ရှာမတွေ့ပါ (Name မပါဝင်ပါ)"

    index_data = load_post_index()
    posts = index_data.get(str(channel_id), [])
    kw_lower = keyword.lower().strip()

    matched_posts = [
        p for p in posts
        if kw_lower in (p.get("text") or "").lower()
    ]

    if not matched_posts:
        return "ရှာမတွေ့ပါ"

    latest = max(matched_posts, key=lambda x: x.get("message_id", 0))
    return build_telegram_post_link(
        channel_id=channel_id,
        message_id=latest["message_id"],
        username=latest.get("username", ""),
    )


def append_links_to_caption(
    orig_text: str,
    orig_entities: list,
    basic_pro_link: str,
    ultra_link: str,
):
    """မူရင်း Caption အောက်ဆုံးတွင် Basic/Pro နှင့် Ultra Link နှစ်ခုကို တွဲဆက်ပေးရန်"""
    footer = (
        f"\n\nBasic, Pro ဝယ်ထားသူများကြည့်ရန်\n{basic_pro_link}\n\n"
        f"Ultra ဝယ်ထားသူများကြည့်ရန်\n{ultra_link}"
    )
    new_caption = (orig_text or "") + footer
    preserved_entities = list(orig_entities or [])
    return new_caption, preserved_entities


def append_modified_link_to_ads_caption(
    ads_text: str,
    ads_entities: list,
    modified_post_link: str,
):
    """Official Ads ပုံ/ဗီဒီယို၏ Caption အောက်ဆုံးတွင် စောစောကတင်လိုက်သော Post Link ကို ထည့်ပေးရန်"""
    if ads_text:
        new_caption = f"{ads_text}\n\n{modified_post_link}"
    else:
        new_caption = modified_post_link

    preserved_entities = list(ads_entities or [])
    return new_caption, preserved_entities


# ==================== AUTO-CLEANUP & STATE HELPERS ====================

def track_msg(context: ContextTypes.DEFAULT_TYPE, message_id: int):
    if not message_id:
        return
    history = context.user_data.setdefault("HISTORY_MSG_IDS", [])
    if message_id not in history:
        history.append(message_id)


def track_protected_media_msg(context: ContextTypes.DEFAULT_TYPE, message_id: int):
    if not message_id:
        return
    protected = context.user_data.setdefault("PROTECTED_MEDIA_MSG_IDS", [])
    if message_id not in protected:
        protected.append(message_id)


async def send_and_track(message, context: ContextTypes.DEFAULT_TYPE, text: str, **kwargs):
    sent = await message.reply_text(text, **kwargs)
    track_msg(context, sent.message_id)
    return sent


async def clear_session_history(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    keep_ids: list = None,
    include_protected_media: bool = False,
):
    keep = set(keep_ids or [])
    msg_ids = list(context.user_data.get("HISTORY_MSG_IDS", []))

    if include_protected_media:
        msg_ids.extend(context.user_data.get("PROTECTED_MEDIA_MSG_IDS", []))
        context.user_data["PROTECTED_MEDIA_MSG_IDS"] = []

    to_delete = [mid for mid in set(msg_ids) if mid not in keep]

    for mid in sorted(to_delete):
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
        except RetryAfter as exc:
            await asyncio.sleep(int(exc.retry_after) + 1)
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            except Exception:
                pass
        except Exception:
            pass

    context.user_data["HISTORY_MSG_IDS"] = list(keep)


async def send_final_and_clean(
    message,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup=None,
    include_protected_media: bool = False,
):
    if reply_markup is None:
        reply_markup = get_main_keyboard()

    final_msg = await message.reply_text(text, reply_markup=reply_markup)
    await clear_session_history(
        context,
        chat_id=message.chat_id,
        keep_ids=[final_msg.message_id],
        include_protected_media=include_protected_media,
    )


def reset_active_flow_states(
    context: ContextTypes.DEFAULT_TYPE,
    clear_scan_data: bool = False,
    clear_of_vd_data: bool = False,
):

    # OF vd+full info Flow States
    context.user_data["AWAITING_OF_VD_INFO_TEXT"] = False
    if clear_of_vd_data:
        context.user_data["COLLECTING_OF_VD"] = False
        context.user_data["OF_VD_ITEMS"] = []

    # Modified Post Flow States
    context.user_data["CODE_POST_STATE"] = None
    context.user_data["CODE_POST_MSG_IDS"] = []
    context.user_data["CODE_POST_SOURCE_CHAT_ID"] = None
    context.user_data["CODE_POST_ORIG_CAPTION"] = ""
    context.user_data["CODE_POST_ORIG_ENTITIES"] = []
    context.user_data["CODE_POST_IS_TEXT"] = False
    context.user_data["CODE_POST_FINAL_CAPTION"] = ""
    context.user_data["CODE_POST_FINAL_ENTITIES"] = []
    context.user_data["MODIFIED_POST_LINK"] = ""
    context.user_data["CHANNEL_SETUP_STEP"] = None
    context.user_data["CHANNEL_SETUP_VALUES"] = {}
    context.user_data["GAME_POST_STATE"] = None
    context.user_data["GAME_MEDIA_ITEMS"] = []
    context.user_data["GAME_MEDIA_GROUPS"] = {}
    game_timer = context.user_data.pop("GAME_MEDIA_TIMER_TASK", None)
    if game_timer and not game_timer.done():
        game_timer.cancel()

    # Official V1/V2/V3 Post Flow States
    context.user_data["OFFICIAL_POST_STATE"] = None
    context.user_data["OFFICIAL_POST_VERSION"] = None
    context.user_data["OFFICIAL_POST_MSG_IDS"] = []
    context.user_data["OFFICIAL_POST_SOURCE_CHAT_ID"] = None
    context.user_data["OFFICIAL_POST_CAPTION"] = ""
    context.user_data["OFFICIAL_POST_LINK"] = ""
    context.user_data["OFFICIAL_POST_ADS_ITEMS"] = []
    context.user_data["OFFICIAL_POST_ADS_CAPTION"] = ""
    for task_key in ["OFFICIAL_POST_MEDIA_TIMER_TASK", "OFFICIAL_POST_ADS_TIMER_TASK"]:
        task = context.user_data.pop(task_key, None)
        if task and not task.done():
            task.cancel()

    # Official Ads Flow States
    context.user_data["ADS_MEDIA_ITEMS"] = []
    context.user_data["ADS_ORIG_CAPTION"] = ""
    context.user_data["ADS_ORIG_ENTITIES"] = []
    context.user_data["ADS_FINAL_CAPTION"] = ""
    context.user_data["ADS_FINAL_ENTITIES"] = []

    for task_key in ["CODE_MEDIA_TIMER_TASK", "ADS_MEDIA_TIMER_TASK"]:
        task = context.user_data.pop(task_key, None)
        if task and not task.done():
            task.cancel()

    if clear_scan_data:
        context.user_data["COUNTING_FILES"] = False
        context.user_data["AWAITING_UPLOAD_CONFIRM"] = False
        context.user_data["MP4_COUNT"] = 0
        context.user_data["NON_MP4_COUNT"] = 0
        context.user_data["SCAN_BATCHES"] = []
        context.user_data["SCAN_ALBUMS"] = {}
        context.user_data["SCAN_BATCH_TEXTS"] = {}


# ==================== MEDIA & VIDEO QUALITY AUTO-DETECTION HELPERS ====================

def detect_video_quality_label(width: int, height: int) -> str:
    """
    Video ၏ Width နှင့် Height ကို စစ်ဆေးပြီး
    2160p (4K), 1440p (2K), 1080p, 720p, 480p, 360p, 240p အလိုအလျောက် သတ်မှတ်ပေးရန်
    """
    if not width or not height:
        return ""

    # Portrait (ဒေါင်လိုက်) သို့မဟုတ် Landscape (အလျားလိုက်) နှစ်မျိုးလုံးအတွက် အနံအကျဉ်းဘက်ကို ယူတွက်မည်
    short_side = min(width, height)

    if short_side >= 2000:
        return "4K"
    if short_side >= 1300:
        return "2K"
    if short_side >= 950:
        return "1080p"
    if short_side >= 650:
        return "720p"
    if short_side >= 420:
        return "480p"
    if short_side >= 300:
        return "360p"
    return "240p"


def classify_media(message):
    if message.document:
        file_name = message.document.file_name or ""
        mime_type = message.document.mime_type or ""
        if file_name.lower().endswith(".mp4") or mime_type.lower() == "video/mp4":
            return "mp4"
        return "non_mp4"

    if message.video:
        video = message.video
        file_name = video.file_name or ""
        mime_type = video.mime_type or ""
        if file_name.lower().endswith(".mp4") or mime_type.lower() == "video/mp4":
            return "mp4"
        return "non_mp4"

    if (
        message.photo or message.animation or message.audio
        or message.voice or message.video_note or message.sticker
    ):
        return "non_mp4"

    return None


def extract_media_item(message):
    """Official Ads တင်ရန်အတွက် Media အမျိုးအစားနှင့် file_id ကို ဆွဲထုတ်ပေးရန်"""
    if message.photo:
        return {"type": "photo", "file_id": message.photo[-1].file_id}
    if message.video:
        return {"type": "video", "file_id": message.video.file_id}
    if message.animation:
        return {"type": "animation", "file_id": message.animation.file_id}
    if message.document:
        return {"type": "document", "file_id": message.document.file_id}
    if message.audio:
        return {"type": "audio", "file_id": message.audio.file_id}
    return None


def extract_of_video_item(message):
    """
    OF vd+full info အတွက် ပို့လိုက်သော Video ၏ message_id, file_id နှင့်အတူ
    Video Quality (360p, 720p, 1080p စသည်) ကိုပါ အလိုအလျောက် စစ်ဆေးမှတ်သားပေးရန်
    """
    if message.video:
        v = message.video
        auto_q = detect_video_quality_label(v.width, v.height)
        return {
            "msg_id": message.message_id,
            "type": "video",
            "file_id": v.file_id,
            "quality": auto_q or "720p",
        }

    if message.animation:
        a = message.animation
        auto_q = detect_video_quality_label(a.width, a.height)
        return {
            "msg_id": message.message_id,
            "type": "animation",
            "file_id": a.file_id,
            "quality": auto_q or "720p",
        }

    if message.document:
        doc = message.document
        fname = (doc.file_name or "").lower()
        mime = (doc.mime_type or "").lower()
        if fname.endswith((".mp4", ".mov", ".mkv", ".avi", ".webm")) or mime.startswith("video/"):
            # Document ဖိုင်နာမည်ထဲတွင် 1080p, 720p, 480p, 360p ပါလျှင် ဆွဲထုတ်မည်
            q_match = re.search(r"\b(2160p|1440p|1080p|720p|480p|360p|240p|4k|2k)\b", fname)
            detected_q = q_match.group(1) if q_match else ""
            if detected_q in ["4k", "2k"]:
                detected_q = detected_q.upper()
            return {
                "msg_id": message.message_id,
                "type": "document",
                "file_id": doc.file_id,
                "quality": detected_q,
            }
    return None


def parse_of_vd_info_text(raw_text: str):
    """
    '001,Choco' သို့မဟုတ် '001,Choco,360' ပုံစံ စာသားကို ခွဲထုတ်ပေးရန်။
    (Quality ကို Bot က Auto စစ်ပေးမည်ဖြစ်၍ Code နှင့် Name ၂ ခုတည်း ရိုက်ပို့လျှင်လည်း ရသည်)
    """
    parts = [p.strip() for p in raw_text.split(",") if p.strip()]
    if len(parts) < 2:
        return None, None, None

    raw_code, name_val = parts[0], parts[1]
    code_val = raw_code if raw_code.upper().startswith("GMX") else f"GMX{raw_code}"

    # User က Quality ကိုပါ တတိယနေရာတွင် ရိုက်ထည့်ပေးလိုက်ပါက မှတ်ထားပေးမည်
    manual_quality = None
    if len(parts) >= 3:
        raw_q = parts[2]
        if raw_q.upper() in ["4K", "2K"]:
            manual_quality = raw_q.upper()
        else:
            manual_quality = raw_q if raw_q.lower().endswith("p") else f"{raw_q}p"

    return code_val, name_val, manual_quality


def extract_forward_channel_info(message):
    """Forward ပို့လိုက်သော Post မှ မူရင်း Channel ID နှင့် Message ID ကို ဆွဲထုတ်ပေးရန်"""
    origin = getattr(message, "forward_origin", None)
    if origin and getattr(origin, "chat", None) and getattr(origin, "message_id", None):
        return origin.chat.id, origin.message_id

    fwd_chat = getattr(message, "forward_from_chat", None)
    fwd_msg_id = getattr(message, "forward_from_message_id", None)
    if fwd_chat and fwd_msg_id:
        return fwd_chat.id, fwd_msg_id

    return None, None


# ==================== CHANNEL COPY / UPLOAD FUNCTIONS ====================

async def safe_copy_batch_to_channel(
    bot,
    channel_id: int,
    from_chat_id: int,
    message_ids: list,
    caption_text: str = "",
) -> bool:
    max_retries = 4
    for attempt in range(max_retries):
        try:
            if len(message_ids) == 1:
                res = await bot.copy_message(
                    chat_id=channel_id,
                    from_chat_id=from_chat_id,
                    message_id=message_ids[0],
                )
                if caption_text and getattr(res, "message_id", None):
                    record_channel_post(channel_id, res.message_id, caption_text)
            else:
                res_list = await bot.copy_messages(
                    chat_id=channel_id,
                    from_chat_id=from_chat_id,
                    message_ids=message_ids,
                )
                if caption_text and res_list and len(res_list) > 0:
                    first_id = getattr(res_list[0], "message_id", None)
                    if first_id:
                        record_channel_post(channel_id, first_id, caption_text)
            return True

        except RetryAfter as exc:
            wait_sec = int(exc.retry_after) + 2
            print(f"[FloodWait] Channel {channel_id} အတွက် {wait_sec} စက္ကန့် စောင့်နေပါသည်...")
            await asyncio.sleep(wait_sec)

        except (TimedOut, NetworkError) as exc:
            print(f"[Network/Timeout] Channel {channel_id} (Attempt {attempt + 1}): {exc}")
            await asyncio.sleep(5)

        except Exception as exc:
            print(f"[Error] Album={message_ids} ကို Channel={channel_id} သို့ ပို့ရာတွင် မအောင်မြင်ပါ: {exc}")
            return False

    return False


# ==================== OF VD + FULL INFO UPLOAD TO SOURCE CHANNEL ====================

async def publish_of_videos_to_source_channel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    code_val: str,
    name_val: str,
    manual_quality: str = None,
):
    """
    စုဆောင်းထားသော Video များကို တစ်ပုဒ်ချင်းစီ ခွဲထုတ်ပြီး
    Auto စစ်ဆေးထားသော Video Quality နှင့် Video Number 1, 2, 3... အစဉ်လိုက် တပ်ကာ
    SOURCE_CHANNEL_ID သို့ ပြန်ပို့ပေးသော Function
    """
    message = update.message
    items = list(context.user_data.get("OF_VD_ITEMS", []))

    if not items:
        reset_active_flow_states(context, clear_of_vd_data=True)
        await send_final_and_clean(
            message,
            context,
            "⚠️ ပို့ရန် Video မရှိပါ။",
            include_protected_media=True,
        )
        return

    items.sort(key=lambda x: x["msg_id"])
    total_vds = len(items)

    status_msg = await send_and_track(
        message,
        context,
        f"🚀 စုစုပေါင်း Video ({total_vds}) ပုဒ်ကို Auto Quality နှင့် နံပါတ်စဉ်တပ်၍ Source Channel သို့ ပို့နေပါပြီ...",
    )

    success = 0
    failed = 0
    used_qualities = []

    for idx, item in enumerate(items, start=1):
        # Video တစ်ပုဒ်ချင်းစီ၏ Auto Quality ကို ဦးစားပေးသုံးမည် (မရှိမှသာ manual_quality သို့မဟုတ် 720p သုံးမည်)
        video_q = item.get("quality") or manual_quality or "720p"
        if video_q not in used_qualities:
            used_qualities.append(video_q)

        caption_text = (
            f"Code - {code_val}\n"
            f"Name - {name_val}\n"
            f"Video Number - {idx}\n"
            f"Video Quality - {video_q}"
        )

        m_type = item["type"]
        fid = item["file_id"]
        sent_ok = False

        for _ in range(4):
            try:
                if m_type == "video":
                    await context.bot.send_video(
                        chat_id=SOURCE_CHANNEL_ID,
                        video=fid,
                        caption=caption_text,
                    )
                elif m_type == "animation":
                    await context.bot.send_animation(
                        chat_id=SOURCE_CHANNEL_ID,
                        animation=fid,
                        caption=caption_text,
                    )
                else:
                    await context.bot.send_document(
                        chat_id=SOURCE_CHANNEL_ID,
                        document=fid,
                        caption=caption_text,
                    )
                sent_ok = True
                break
            except RetryAfter as exc:
                await asyncio.sleep(int(exc.retry_after) + 2)
            except (TimedOut, NetworkError):
                await asyncio.sleep(5)
            except Exception as exc:
                print(f"[OF VD Upload Error] Video #{idx}: {exc}")
                break

        if sent_ok:
            success += 1
        else:
            failed += 1

        if idx % 5 == 0 or idx == total_vds:
            try:
                await status_msg.edit_text(
                    f"🚀 Source Channel သို့ ပို့နေဆဲ... ({idx}/{total_vds} ပုဒ် ပြီးစီး)\n"
                    f"✅ အောင်မြင်: {success} | ❌ မအောင်မြင်: {failed}"
                )
            except Exception:
                pass

        if idx < total_vds:
            await asyncio.sleep(DELAY_BETWEEN_OF_VIDEOS)

    reset_active_flow_states(context, clear_of_vd_data=True)
    q_summary = ", ".join(used_qualities) if used_qualities else "Auto"

    await send_final_and_clean(
        message,
        context,
        f"✅ OF vd+full info ပို့ခြင်း အားလုံးပြီးပါပြီ။\n\n"
        f"🏷️ Code: {code_val}\n"
        f"👤 Name: {name_val}\n"
        f"🎞️ Auto Quality: {q_summary}\n"
        f"🎬 စုစုပေါင်း Video: {total_vds} ပုဒ် (1 မှ {total_vds} အထိ)\n"
        f"✅ အောင်မြင်: {success} | ❌ မအောင်မြင်: {failed}",
        include_protected_media=True,
    )


def validate_channel_id(raw_value: str):
    value = (raw_value or "").strip()
    if not re.fullmatch(r"-?\d+", value):
        return None
    parsed = int(value)
    return parsed if parsed != 0 else None


# ==================== STEP 1: MODIFIED POST TO CODE CHANNEL ====================

async def prompt_code_post_confirm_after_delay(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Forward ပို့လိုက်သော Post မှ 'Name - ' ကို ဖတ်၊ Link ၂ ခု ရှာပြီး Preview ပြပေးရန်"""
    try:
        await asyncio.sleep(2.0)
        if context.user_data.get("CODE_POST_STATE") != "AWAITING_POST":
            return

        msg_ids = sorted(set(context.user_data.get("CODE_POST_MSG_IDS", [])))
        if not msg_ids:
            return

        orig_caption = context.user_data.get("CODE_POST_ORIG_CAPTION", "")
        orig_entities = context.user_data.get("CODE_POST_ORIG_ENTITIES", [])

        extracted_name = extract_name_after_prefix(orig_caption)

        ch1_id = TARGET_CHANNELS[0] if len(TARGET_CHANNELS) > 0 else 0
        ch2_id = TARGET_CHANNELS[1] if len(TARGET_CHANNELS) > 1 else ch1_id

        basic_pro_link = find_latest_post_link_by_keyword(ch1_id, extracted_name)
        ultra_link = find_latest_post_link_by_keyword(ch2_id, extracted_name)

        new_caption, new_entities = append_links_to_caption(
            orig_text=orig_caption,
            orig_entities=orig_entities,
            basic_pro_link=basic_pro_link,
            ultra_link=ultra_link,
        )

        context.user_data["CODE_POST_FINAL_CAPTION"] = new_caption
        context.user_data["CODE_POST_FINAL_ENTITIES"] = new_entities
        context.user_data["CODE_POST_STATE"] = "AWAITING_CONFIRM"

        name_status = extracted_name if extracted_name else "❌ (Caption ထဲတွင် 'Name - ' ရှာမတွေ့ပါ)"

        preview_info = (
            f"🔍 ဖတ်ယူရရှိသော အချက်အလက်များ -\n"
            f"• Name: {name_status}\n"
            f"• Media အရေအတွက်: {len(msg_ids)} ခု\n\n"
            f"🔗 Basic, Pro Link:\n{basic_pro_link}\n\n"
            f"🔗 Ultra Link:\n{ultra_link}\n\n"
            f"📋 အထက်ပါ Link နှစ်ခုတွဲပြီးသား Post ကို ပြင်ဆင်ပြီး Channel သို့ တင်မလား?"
        )

        sent = await context.bot.send_message(
            chat_id=chat_id,
            text=preview_info,
            reply_markup=get_confirm_keyboard(),
        )
        track_msg(context, sent.message_id)

    except asyncio.CancelledError:
        pass
    except Exception as exc:
        print(f"[Error in prompt_code_post_confirm_after_delay]: {exc}")


async def publish_modified_post_and_ask_ads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    msg_ids = sorted(set(context.user_data.get("CODE_POST_MSG_IDS", [])))
    from_chat_id = context.user_data.get("CODE_POST_SOURCE_CHAT_ID", message.chat_id)
    final_caption = context.user_data.get("CODE_POST_FINAL_CAPTION", "")
    final_entities = context.user_data.get("CODE_POST_FINAL_ENTITIES", [])

    if not msg_ids:
        reset_active_flow_states(context)
        await send_final_and_clean(message, context, "⚠️ ပို့ရန် Post မရှိပါ။", include_protected_media=True)
        return

    if not TARGET_CHANNELS or len(TARGET_CHANNELS) < 2 or any(not x for x in TARGET_CHANNELS) or not MODIFIED_POST_CHANNEL_ID:
        await send_and_track(message, context, "❌ Code Channel အတွက် Channel ID များ မပြည့်စုံပါ။ ⚙️ Channel ID ပြင်မည် မှာ သတ်မှတ်ပါ။", reply_markup=get_cancel_keyboard())
        return

    if len(final_caption) > 1024:
        await send_and_track(message, context, f"❌ Caption သည် Telegram limit (1024 characters) ထက်ကျော်နေပါသည် ({len(final_caption)} characters)။ Caption ကိုတိုအောင်ပြင်ပြီး ပြန်စမ်းပါ။", reply_markup=get_cancel_keyboard())
        return

    status = await send_and_track(message, context, "⏳ Code Channel သို့ Post တင်နေပါသည်...")
    try:
        if len(msg_ids) == 1 and context.user_data.get("CODE_POST_IS_TEXT", False):
            sent = await context.bot.send_message(
                chat_id=MODIFIED_POST_CHANNEL_ID,
                text=final_caption,
                entities=final_entities or None,
                disable_web_page_preview=False,
            )
            posted_msg_id = sent.message_id
        elif len(msg_ids) == 1:
            res = await context.bot.copy_message(
                chat_id=MODIFIED_POST_CHANNEL_ID,
                from_chat_id=from_chat_id,
                message_id=msg_ids[0],
                caption=final_caption or None,
                caption_entities=final_entities or None,
            )
            posted_msg_id = res.message_id
        else:
            copied_msgs = await context.bot.copy_messages(
                chat_id=MODIFIED_POST_CHANNEL_ID,
                from_chat_id=from_chat_id,
                message_ids=msg_ids,
            )
            if not copied_msgs:
                raise RuntimeError("Telegram က copied message result မပြန်လာပါ။")
            posted_msg_id = copied_msgs[0].message_id
            if final_caption:
                await context.bot.edit_message_caption(
                    chat_id=MODIFIED_POST_CHANNEL_ID,
                    message_id=posted_msg_id,
                    caption=final_caption,
                    caption_entities=final_entities or None,
                )

        if not posted_msg_id:
            raise RuntimeError("တင်ပြီးသော Post ၏ Message ID မရရှိပါ။")

        try:
            chat_obj = await context.bot.get_chat(MODIFIED_POST_CHANNEL_ID)
            ch_username = chat_obj.username or ""
        except Exception:
            ch_username = ""

        modified_post_link = build_telegram_post_link(MODIFIED_POST_CHANNEL_ID, posted_msg_id, ch_username)
        context.user_data["MODIFIED_POST_LINK"] = modified_post_link
        context.user_data["CODE_POST_STATE"] = "AWAITING_ADS_MEDIA"
        context.user_data["ADS_MEDIA_ITEMS"] = []
        context.user_data["ADS_ORIG_CAPTION"] = ""
        context.user_data["ADS_ORIG_ENTITIES"] = []
        try:
            await status.delete()
        except Exception:
            pass

        await send_and_track(
            message, context,
            f"✅ ပြင်ဆင်ပြီးသား Post ကို Code Channel သို့ တင်ပြီးပါပြီ။\\n"
            f"🔗 Post Link:\\n{modified_post_link}\\n\\n"
            "📸 Official V1 / V2 / V3 သုံးခုလုံးသို့ Ads တင်ရန် Photo / Video / Album ပို့ပေးပါ။",
            reply_markup=get_cancel_keyboard(),
        )
    except Exception as exc:
        try:
            await status.edit_text(f"❌ Code Channel သို့ တင်မရပါ။\\n{str(exc)[:2500]}")
        except Exception:
            await send_and_track(message, context, f"❌ Code Channel သို့ တင်မရပါ။\\n{str(exc)[:2500]}", reply_markup=get_cancel_keyboard())
        context.user_data["CODE_POST_STATE"] = "AWAITING_CONFIRM"


# ==================== STEP 2: OFFICIAL ADS POST TO OFFICIAL CHANNEL ====================

async def prompt_ads_confirm_after_delay(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    try:
        await asyncio.sleep(2.0)
        if context.user_data.get("CODE_POST_STATE") != "AWAITING_ADS_MEDIA":
            return

        ads_items = context.user_data.get("ADS_MEDIA_ITEMS", [])
        if not ads_items:
            return

        modified_link = context.user_data.get("MODIFIED_POST_LINK", "")
        ads_orig_cap = context.user_data.get("ADS_ORIG_CAPTION", "")
        ads_orig_ents = context.user_data.get("ADS_ORIG_ENTITIES", [])

        final_ads_cap, final_ads_ents = append_modified_link_to_ads_caption(
            ads_text=ads_orig_cap,
            ads_entities=ads_orig_ents,
            modified_post_link=modified_link,
        )

        context.user_data["ADS_FINAL_CAPTION"] = final_ads_cap
        context.user_data["ADS_FINAL_ENTITIES"] = final_ads_ents
        context.user_data["CODE_POST_STATE"] = "AWAITING_ADS_CONFIRM"

        sent = await context.bot.send_message(
            chat_id=chat_id,
            text=(
                f"✅ Ads အတွက် Photo/Video ({len(ads_items)}) ခု လက်ခံရရှိပါပြီ။\n\n"
                f"📋 **အောက်ဆုံးတွင် ထည့်သွင်းမည့် Caption Link:**\n"
                f"{modified_link}\n\n"
                f"📢 Official V1 / V2 / V3 သုံးခုလုံးသို့ တင်ရန် **'📤 ပို့မည်'** ကို နှိပ်ပါ။"
            ),
            reply_markup=get_ads_confirm_keyboard(),
        )
        track_msg(context, sent.message_id)

    except asyncio.CancelledError:
        pass
    except Exception as exc:
        print(f"[Error in prompt_ads_confirm_after_delay]: {exc}")


async def publish_ads_to_official_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Code Channel flow ၏ Official Ads ကို V1, V2, V3 သုံးခုလုံးသို့ တင်ရန်။"""
    message = update.message
    ads_items = list(context.user_data.get("ADS_MEDIA_ITEMS", []))
    final_cap = context.user_data.get("ADS_FINAL_CAPTION", "")
    final_ents = context.user_data.get("ADS_FINAL_ENTITIES", [])

    if not ads_items:
        reset_active_flow_states(context)
        await send_final_and_clean(
            message,
            context,
            "⚠️ Official V1 / V2 / V3 သို့ တင်ရန် ပုံ/Video မရှိပါ။",
            include_protected_media=True,
        )
        return

    channel_ids = get_official_post_channel_ids()
    missing = [version for version in ("V1", "V2", "V3") if not channel_ids.get(version)]
    if missing:
        await send_final_and_clean(
            message,
            context,
            "❌ Official Channel ID များ မပြည့်စုံပါ။\n"
            f"မသတ်မှတ်ရသေးသော Channel: {', '.join(missing)}\n"
            "⚙️ Channel ID ပြင်မည် မှာ V1 / V2 / V3 သုံးခုလုံးကို သတ်မှတ်ပေးပါ။",
            include_protected_media=True,
        )
        return

    status = await send_and_track(
        message, context,
        "⏳ Official V1 / V2 / V3 သုံးခုလုံးသို့ Ads Post တင်နေပါသည်...",
    )
    successes, failures = [], []

    for version in ("V1", "V2", "V3"):
        channel_id = channel_ids[version]
        try:
            if len(ads_items) == 1:
                item = ads_items[0]
                m_type = item["type"]
                fid = item["file_id"]
                kwargs = {
                    "chat_id": channel_id,
                    "caption": final_cap,
                    "caption_entities": final_ents or None,
                }

                if m_type == "photo":
                    await context.bot.send_photo(photo=fid, **kwargs)
                elif m_type == "video":
                    await context.bot.send_video(video=fid, **kwargs)
                elif m_type == "animation":
                    await context.bot.send_animation(animation=fid, **kwargs)
                elif m_type == "audio":
                    await context.bot.send_audio(audio=fid, **kwargs)
                else:
                    await context.bot.send_document(document=fid, **kwargs)
            else:
                input_media = []
                for idx, item in enumerate(ads_items):
                    m_type = item["type"]
                    fid = item["file_id"]
                    cap = final_cap if idx == 0 else None
                    ents = (final_ents or None) if idx == 0 else None

                    if m_type == "photo":
                        input_media.append(InputMediaPhoto(media=fid, caption=cap, caption_entities=ents))
                    elif m_type == "video":
                        input_media.append(InputMediaVideo(media=fid, caption=cap, caption_entities=ents))
                    elif m_type == "audio":
                        input_media.append(InputMediaAudio(media=fid, caption=cap, caption_entities=ents))
                    else:
                        input_media.append(InputMediaDocument(media=fid, caption=cap, caption_entities=ents))

                await context.bot.send_media_group(chat_id=channel_id, media=input_media)

            successes.append(version)
        except Exception as exc:
            failures.append(f"{version}: {str(exc)[:500]}")

    try:
        await status.delete()
    except Exception:
        pass

    reset_active_flow_states(context)
    result = "✅ အောင်မြင်စွာ တင်ပြီးသော Channel: " + (", ".join(successes) if successes else "မရှိပါ")
    if failures:
        result += "\n❌ မအောင်မြင်သော Channel: " + " | ".join(failures)
    if len(successes) == 3:
        result += f"\n\n🎉 Ads Post ကို Official V1 / V2 / V3 သုံးခုလုံးသို့ တင်ပြီးပါပြီ (File: {len(ads_items)} ခု)။"
    else:
        result += f"\n\n⚠️ Ads Post ကို Channel {len(successes)}/3 ခုသို့သာ တင်နိုင်ခဲ့ပါသည်။"

    await send_final_and_clean(
        message,
        context,
        result,
        reply_markup=get_main_keyboard(),
        include_protected_media=True,
    )



# ==================== OFFICIAL V1 / V2 / V3 POST FLOW ====================

def get_official_post_channel_ids():
    return {
        "V1": OFFICIAL_V1_CHANNEL_ID,
        "V2": OFFICIAL_V2_CHANNEL_ID,
        "V3": OFFICIAL_V3_CHANNEL_ID,
    }


async def finish_official_original_collection(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Collect up to 10 messages, then publish the original post to the selected version."""
    await asyncio.sleep(2.0)
    if context.user_data.get("OFFICIAL_POST_STATE") != "COLLECTING_ORIGINAL":
        return

    msg_ids = sorted(set(context.user_data.get("OFFICIAL_POST_MSG_IDS", [])))
    if not msg_ids:
        return

    version = context.user_data.get("OFFICIAL_POST_VERSION")
    channel_id = get_official_post_channel_ids().get(version)
    if not channel_id:
        await context.bot.send_message(chat_id=chat_id, text=f"❌ {version} Channel ID မသတ်မှတ်ရသေးပါ။ ⚙️ Channel ID ပြင်မည် မှာ သတ်မှတ်ပါ။")
        context.user_data["OFFICIAL_POST_STATE"] = None
        return

    source_chat_id = context.user_data.get("OFFICIAL_POST_SOURCE_CHAT_ID")
    try:
        if len(msg_ids) == 1:
            posted = await context.bot.copy_message(
                chat_id=channel_id, from_chat_id=source_chat_id, message_id=msg_ids[0]
            )
            first_post_id = posted.message_id
        else:
            posted_list = await context.bot.copy_messages(
                chat_id=channel_id, from_chat_id=source_chat_id, message_ids=msg_ids
            )
            if not posted_list:
                raise RuntimeError("Original post ကို channel သို့ copy မလုပ်နိုင်ပါ။")
            first_post_id = posted_list[0].message_id

        try:
            chat = await context.bot.get_chat(channel_id)
            username = chat.username or ""
        except Exception:
            username = ""
        original_link = build_telegram_post_link(channel_id, first_post_id, username)
        context.user_data["OFFICIAL_POST_LINK"] = original_link
        context.user_data["OFFICIAL_POST_STATE"] = "COLLECTING_ADS"
        context.user_data["OFFICIAL_POST_ADS_ITEMS"] = []
        context.user_data["OFFICIAL_POST_ADS_CAPTION"] = ""

        await context.bot.send_message(
            chat_id=chat_id,
            text=(
                f"✅ မူရင်း Post ကို {version} Channel သို့ တင်ပြီးပါပြီ။\n"
                f"🔗 {version} Post Link: {original_link}\n\n"
                "📸 ကျန်တဲ့ Version နှစ်ခုအတွက် Ads Photo / Video / Album ကို ပို့ပေးပါ။\n"
                "အများဆုံး 10 files ပို့နိုင်ပါတယ်။ ပို့ပြီး 2 စက္ကန့်အကြာမှာ အလိုအလျောက် တင်ပါမယ်။"
            ),
            reply_markup=get_cancel_keyboard(),
        )
    except Exception as exc:
        context.user_data["OFFICIAL_POST_STATE"] = "COLLECTING_ORIGINAL"
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"❌ {version} Channel သို့ Original Post တင်မရပါ။\n{str(exc)[:1200]}",
            reply_markup=get_cancel_keyboard(),
        )


async def finish_official_ads_collection(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Publish the supplied Ads media to the two versions not selected for the original."""
    await asyncio.sleep(2.0)
    if context.user_data.get("OFFICIAL_POST_STATE") != "COLLECTING_ADS":
        return

    ads_items = list(context.user_data.get("OFFICIAL_POST_ADS_ITEMS", []))
    if not ads_items:
        return

    selected_version = context.user_data.get("OFFICIAL_POST_VERSION")
    link = context.user_data.get("OFFICIAL_POST_LINK", "")
    channel_ids = get_official_post_channel_ids()
    targets = [(v, cid) for v, cid in channel_ids.items() if v != selected_version]

    missing = [v for v, cid in targets if not cid]
    if missing:
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"❌ {', '.join(missing)} Channel ID များ မသတ်မှတ်ရသေးပါ။ ⚙️ Channel ID ပြင်ပြီးမှ ပြန်စမ်းပါ။",
            reply_markup=get_cancel_keyboard(),
        )
        return

    caption = context.user_data.get("OFFICIAL_POST_ADS_CAPTION", "")
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("ကြည့်ရန်", url=link)
    ]]) if link else None

    status = await context.bot.send_message(chat_id=chat_id, text="⏳ Ads Album ကို ကျန်တဲ့ Channel နှစ်ခုသို့ တင်နေပါပြီ...")
    successes, failures = [], []
    successes, failures = [], []
    for version, channel_id in targets:
        try:
            if len(ads_items) == 1:
                item = ads_items[0]
                kwargs = {"chat_id": channel_id, "reply_markup": keyboard}
                if caption:
                    kwargs["caption"] = caption
                if item["type"] == "photo":
                    await context.bot.send_photo(photo=item["file_id"], **kwargs)
                elif item["type"] == "video":
                    await context.bot.send_video(video=item["file_id"], **kwargs)
                elif item["type"] == "animation":
                    await context.bot.send_animation(animation=item["file_id"], **kwargs)
                else:
                    await context.bot.send_document(document=item["file_id"], **kwargs)
            else:
                media = []
                for i, item in enumerate(ads_items):
                    cap = caption if i == 0 else None
                    if item["type"] == "photo":
                        media.append(InputMediaPhoto(media=item["file_id"], caption=cap))
                    elif item["type"] == "video":
                        media.append(InputMediaVideo(media=item["file_id"], caption=cap))
                    else:
                        raise ValueError("Album ထဲတွင် Photo နှင့် Video ကိုသာ ထည့်ပါ။")
                await context.bot.send_media_group(chat_id=channel_id, media=media)
                # Telegram media-group albums cannot carry an inline keyboard.
                await context.bot.send_message(
                    chat_id=channel_id,
                    text="မူရင်း Post ကို ကြည့်ရန်",
                    reply_markup=keyboard,
                )
            successes.append(version)
        except Exception as exc:
            failures.append(f"{version}: {str(exc)[:300]}")
        await asyncio.sleep(1.5)

    try:
        await status.delete()
    except Exception:
        pass

    context.user_data["OFFICIAL_POST_STATE"] = None
    context.user_data["OFFICIAL_POST_VERSION"] = None
    context.user_data["OFFICIAL_POST_MSG_IDS"] = []
    context.user_data["OFFICIAL_POST_ADS_ITEMS"] = []
    context.user_data["OFFICIAL_POST_LINK"] = ""
    result = "✅ တင်ပြီးသော Channel: " + (", ".join(successes) if successes else "မရှိပါ")
    if failures:
        result += "\n❌ Error: " + " | ".join(failures)
    result += "\n\nAds ကို ကျန်တဲ့ Version နှစ်ခုသို့ ပို့ပြီးပါပြီ။"
    await context.bot.send_message(chat_id=chat_id, text=result, reply_markup=get_main_keyboard())



# ==================== BATCH UPLOAD HELPERS ====================

async def upload_scan_batches(update: Update, context: ContextTypes.DEFAULT_TYPE):
    batches = context.user_data.get("SCAN_BATCHES", [])
    if not batches:
        await send_final_and_clean(
            update.message,
            context,
            "ပို့ရန် Photo / Video မရှိပါ။",
            include_protected_media=True,
        )
        return

    total_batches = len(batches)
    total_channels = len(TARGET_CHANNELS)
    batch_texts = context.user_data.get("SCAN_BATCH_TEXTS", {})

    status_msg = await send_and_track(
        update.message,
        context,
        f"📤 စုစုပေါင်း Album/File အုပ်စု ({total_batches}) ခုကို Channel ({total_channels}) ခုသို့ စတင်ပို့နေပါပြီ...\n"
        f"⏳ Rate Limit မငြိစေရန် တစ်ခုနှင့်တစ်ခုကြား စောင့်ဆိုင်းပြီး ပို့ပေးပါမည်။",
    )

    success = 0
    failed = 0

    for idx, batch in enumerate(batches, start=1):
        message_ids = batch["message_ids"]
        from_chat_id = batch["chat_id"]
        cap_text = batch_texts.get(message_ids[0], "")

        for ch_idx, channel_id in enumerate(TARGET_CHANNELS):
            ok = await safe_copy_batch_to_channel(
                bot=context.bot,
                channel_id=channel_id,
                from_chat_id=from_chat_id,
                message_ids=message_ids,
                caption_text=cap_text,
            )
            if ok:
                success += 1
            else:
                failed += 1

            if ch_idx < total_channels - 1:
                await asyncio.sleep(DELAY_BETWEEN_CHANNELS)

        if idx % 5 == 0 or idx == total_batches:
            try:
                await status_msg.edit_text(
                    f"📤 ပို့နေဆဲ... ({idx}/{total_batches} အုပ်စု ပြီးစီး)\n"
                    f"✅ အောင်မြင်: {success} | ❌ မအောင်မြင်: {failed}"
                )
            except Exception:
                pass

        if idx < total_batches:
            await asyncio.sleep(DELAY_BETWEEN_ALBUMS)

    context.user_data["SCAN_BATCHES"] = []
    context.user_data["SCAN_ALBUMS"] = {}
    context.user_data["SCAN_BATCH_TEXTS"] = {}

    await send_final_and_clean(
        update.message,
        context,
        "✅ Batch Upload ပို့ခြင်း အားလုံးပြီးပါပြီ။\n\n"
        f"📦 စုစုပေါင်း Album/File အုပ်စု: {total_batches} ခု\n"
        f"📢 ပို့ခဲ့သော Channel အရေအတွက်: {total_channels} ခု\n"
        f"✅ အောင်မြင်သော ပို့မှု: {success}\n"
        f"❌ မအောင်မြင်သော ပို့မှု: {failed}",
        include_protected_media=True,
    )


# ==================== GAME POST FLOW ====================
def format_file_size(size_bytes: int) -> str:
    """Telegram မှရရှိသော byte အရွယ်အစားကို MB/GB ဖြင့် တိတိကျကျဖော်ပြရန်။"""
    if size_bytes < 1024 ** 3:
        return f"{size_bytes / (1024 ** 2):.2f} MB"
    return f"{size_bytes / (1024 ** 3):.2f} GB"


async def game_join_url(bot) -> str:
    """Game File Channel ID မှ Join URL ကို အလိုအလျောက် ရယူ/ဖန်တီးသည်။"""
    chat = await bot.get_chat(GAME_FILE_CHANNEL_ID)
    username = getattr(chat, "username", None)
    if username:
        return f"https://t.me/{username}"
    invite_link = getattr(chat, "invite_link", None)
    if invite_link:
        return invite_link
    invite = await bot.create_chat_invite_link(chat_id=GAME_FILE_CHANNEL_ID)
    return invite.invite_link


async def finish_game_media_collection(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    await asyncio.sleep(2.5)
    if context.user_data.get("GAME_POST_STATE") != "AWAITING_MEDIA":
        return
    context.user_data["GAME_POST_STATE"] = "AWAITING_FILE"
    await context.bot.send_message(
        chat_id=chat_id,
        text="✅ Game Photo / Video ကို လက်ခံပြီးပါပြီ။\n\n📦 အခု Game File ကို Document အနေနဲ့ ပို့ပေးပါ။",
        reply_markup=get_cancel_keyboard(),
    )


def get_game_media_file_id(message):
    if message.photo:
        return ("photo", message.photo[-1].file_id)
    if message.video:
        return ("video", message.video.file_id)
    if message.animation:
        return ("animation", message.animation.file_id)
    return None


async def publish_game_post(message, context: ContextTypes.DEFAULT_TYPE):
    global GAME_CHANNEL_ID, GAME_FILE_CHANNEL_ID
    doc = message.document or message.video or message.audio
    if not doc:
        await send_and_track(message, context, "⚠️ Game File ကို Document အနေနဲ့ ပို့ပေးပါ။", reply_markup=get_cancel_keyboard())
        return
    if not GAME_CHANNEL_ID or not GAME_FILE_CHANNEL_ID:
        await send_final_and_clean(message, context, "❌ Game Channel ID / Game File Channel ID မပြည့်စုံပါ။ ⚙️ Channel ID ပြင်မည် မှာ သတ်မှတ်ပါ။")
        return

    game_name = (context.user_data.get("GAME_NAME") or "Game").strip()
    version = context.user_data.get("GAME_VERSION", "-")
    graphic = context.user_data.get("GAME_GRAPHIC", "-")
    gameplay = context.user_data.get("GAME_GAMEPLAY", "-")
    file_size = getattr(doc, "file_size", None)
    if file_size is None:
        try:
            tg_file = await context.bot.get_file(doc.file_id)
            file_size = getattr(tg_file, "file_size", 0) or 0
        except Exception:
            file_size = 0

    status = await message.reply_text("⏳ Game File ကို Name နဲ့တွဲပြီး File Channel သို့ တင်နေပါပြီ...")
    try:
        # File size 20MB အောက်ဆို download/rename/re-upload လုပ်မည်။
        # Telegram Cloud Bot API download limit ကျော်လျှင် copy_message fallback သုံးပြီး caption မှာ Game Name ထည့်မည်။
        original_name = getattr(doc, "file_name", None) or ("game.mp4" if message.video else "game.bin")
        suffix = Path(original_name).suffix or ".bin"
        safe_name = re.sub(r'[\\/:*?"<>|]+', "_", game_name).strip(" ._") or "Game"
        file_msg_id = None
        file_chat = await context.bot.get_chat(GAME_FILE_CHANNEL_ID)
        if file_size and file_size > 20 * 1024 * 1024:
            copied = await context.bot.copy_message(
                chat_id=GAME_FILE_CHANNEL_ID,
                from_chat_id=message.chat_id,
                message_id=message.message_id,
                caption=game_name,
            )
            file_msg_id = copied.message_id
        else:
            try:
                with tempfile.TemporaryDirectory(prefix="gloomy_game_") as temp_dir:
                    downloaded = os.path.join(temp_dir, "downloaded" + suffix)
                    renamed = os.path.join(temp_dir, safe_name + suffix)
                    tg_file = await context.bot.get_file(doc.file_id)
                    await tg_file.download_to_drive(custom_path=downloaded)
                    os.replace(downloaded, renamed)
                    with open(renamed, "rb") as upload_file:
                        file_msg = await context.bot.send_document(
                            chat_id=GAME_FILE_CHANNEL_ID,
                            document=upload_file,
                            filename=safe_name + suffix,
                            caption=game_name,
                        )
                    file_msg_id = file_msg.message_id
            except Exception:
                copied = await context.bot.copy_message(
                    chat_id=GAME_FILE_CHANNEL_ID,
                    from_chat_id=message.chat_id,
                    message_id=message.message_id,
                    caption=game_name,
                )
                file_msg_id = copied.message_id

        file_link = build_telegram_post_link(GAME_FILE_CHANNEL_ID, file_msg_id, getattr(file_chat, "username", "") or "")
        file_size_text = format_file_size(file_size) if file_size else "Size မရရှိပါ"
        caption = (
            f"💾Name - {game_name}\n"
            f"📂File Size - {file_size_text}\n"
            f"🔎Version - {version}\n"
            f"🖥Graphic - {graphic}\n"
            f"🎮Game play - {gameplay}"
        )
        file_channel_join_url = await game_join_url(context.bot)
        buttons = InlineKeyboardMarkup([
            [InlineKeyboardButton("Channel အရင် Joinပါ", url=file_channel_join_url)],
            [InlineKeyboardButton("Game File Link", url=file_link)],
        ])
        media_items = context.user_data.get("GAME_MEDIA_ITEMS", [])
        if media_items:
            if len(media_items) == 1:
                kind, file_id = media_items[0]
                if kind == "photo":
                    await context.bot.send_photo(chat_id=GAME_CHANNEL_ID, photo=file_id, caption=caption, reply_markup=buttons)
                elif kind == "video":
                    await context.bot.send_video(chat_id=GAME_CHANNEL_ID, video=file_id, caption=caption, reply_markup=buttons)
                else:
                    await context.bot.send_animation(chat_id=GAME_CHANNEL_ID, animation=file_id, caption=caption, reply_markup=buttons)
            else:
                album = []
                for i, (kind, file_id) in enumerate(media_items[:10]):
                    cap = caption if i == 0 else None
                    if kind == "photo":
                        album.append(InputMediaPhoto(media=file_id, caption=cap))
                    elif kind == "video":
                        album.append(InputMediaVideo(media=file_id, caption=cap))
                sent_album = await context.bot.send_media_group(chat_id=GAME_CHANNEL_ID, media=album)
                await context.bot.send_message(chat_id=GAME_CHANNEL_ID, text="⬇️ Game File / Join Link", reply_markup=buttons)
        else:
            await context.bot.send_message(chat_id=GAME_CHANNEL_ID, text=caption, reply_markup=buttons)

        context.user_data["GAME_POST_STATE"] = None
        context.user_data["GAME_MEDIA_ITEMS"] = []
        await send_final_and_clean(message, context,
            "✅ Game Post ကို Game Channel သို့တင်ပြီး File ကို Game File Channel သို့တင်ပြီးပါပြီ။\n\n"
            f"🎮 Name: {game_name}\n📦 File Size: {file_size_text}\n"
            f"📁 File Channel: {file_link}")
    except Exception as exc:
        await status.edit_text(f"❌ Game တင်ရာတွင် Error ဖြစ်နေပါသည်။\n{str(exc)[:1200]}\n\nFile Channel မှာ Bot ကို Admin ပေးထားပါ။")


# ==================== COMMAND HANDLERS ====================

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    if not is_admin_user(update.effective_user.id if update.effective_user else None):
        await update.message.reply_text("⛔️ ဒီ Bot ကို အသုံးပြုခွင့် မရှိပါ။")
        return
    track_msg(context, update.message.message_id)
    reset_active_flow_states(context, clear_scan_data=True, clear_of_vd_data=True)

    await send_final_and_clean(
        update.message,
        context,
        "မင်္ဂလာပါ။ လုပ်ဆောင်လိုသည့် ခလုတ်ကို ရွေးချယ်ပါ။",
        reply_markup=get_main_keyboard(),
        include_protected_media=True,
    )


# ==================== MAIN PRIVATE MESSAGE HANDLER ====================

async def handle_private_messages(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.message
    if not message:
        return
    if not is_admin_user(update.effective_user.id if update.effective_user else None):
        await message.reply_text("⛔️ ဒီ Bot ကို အသုံးပြုခွင့် မရှိပါ။")
        return

    text = (message.text or "").strip()

    # -------------------- VIDEO LINK RANGE GENERATOR --------------------
    # Database မသုံးဘဲ user_data (RAM) ထဲတွင်သာ batch ကို ထိန်းသိမ်းသည်။
    if text == "🔗 Video Link Range":
        context.user_data["VIDEO_RANGE_ACTIVE"] = True
        context.user_data["VIDEO_RANGE_SOURCE_CHAT_ID"] = None
        context.user_data["VIDEO_RANGE_MESSAGE_IDS"] = []
        done_keyboard = ReplyKeyboardMarkup(
            [["✅ Done", "❌ ပယ်ဖျက်မည်"]], resize_keyboard=True
        )
        await message.reply_text(
            "📹 Private Channel မှ Video များကို ဒီ Bot ဆီ Forward လုပ်ပေးပါ။\n"
            "အားလုံးပို့ပြီးပါက ✅ Done ကိုနှိပ်ပါ။\n\n"
            "မှတ်ချက် - Channel တစ်ခုတည်းမှ Video များကိုသာ Batch တစ်ခုအဖြစ် လက်ခံပါမည်။",
            reply_markup=done_keyboard,
        )
        return

    if context.user_data.get("VIDEO_RANGE_ACTIVE", False):
        if text == "❌ ပယ်ဖျက်မည်":
            context.user_data["VIDEO_RANGE_ACTIVE"] = False
            context.user_data.pop("VIDEO_RANGE_SOURCE_CHAT_ID", None)
            context.user_data.pop("VIDEO_RANGE_MESSAGE_IDS", None)
            await message.reply_text("Video Link Range Batch ကို ပယ်ဖျက်ပြီးပါပြီ။", reply_markup=get_main_keyboard())
            return

        if text == "✅ Done":
            source_chat_id = context.user_data.get("VIDEO_RANGE_SOURCE_CHAT_ID")
            message_ids = context.user_data.get("VIDEO_RANGE_MESSAGE_IDS", [])
            context.user_data["VIDEO_RANGE_ACTIVE"] = False
            context.user_data.pop("VIDEO_RANGE_SOURCE_CHAT_ID", None)
            context.user_data.pop("VIDEO_RANGE_MESSAGE_IDS", None)

            if not source_chat_id or not message_ids:
                await message.reply_text("⚠️ Forward လုပ်ထားသော Video မတွေ့ပါ။", reply_markup=get_main_keyboard())
                return

            first_id, last_id = message_ids[0], message_ids[-1]
            raw_chat_id = str(source_chat_id)
            if raw_chat_id.startswith("-100"):
                internal_id = raw_chat_id[4:]
            else:
                await message.reply_text(
                    "❌ Private Channel ID ပုံစံကို မဖတ်နိုင်ပါ။ Channel မှ Forward ပြန်လုပ်ပါ။",
                    reply_markup=get_main_keyboard(),
                )
                return

            link = f"https://t.me/c/{internal_id}/{first_id}-{last_id}"
            await message.reply_text(
                f"✅ Video Link Range ပြီးပါပြီ။\n"
                f"🎬 Video အရေအတွက်: {len(message_ids)} ပုဒ်\n"
                f"🔗 Link:\n{link}",
                reply_markup=get_main_keyboard(),
                disable_web_page_preview=True,
            )
            return

        # Batch စုဆောင်းနေစဉ် Forward လုပ်ထားသော Video များကိုသာ လက်ခံသည်။
        fwd_chat_id, fwd_msg_id = extract_forward_channel_info(message)
        is_video = bool(message.video) or bool(
            message.document and (message.document.mime_type or "").startswith("video/")
        )
        if fwd_chat_id and fwd_msg_id and is_video:
            source_chat_id = context.user_data.get("VIDEO_RANGE_SOURCE_CHAT_ID")
            if source_chat_id is None:
                context.user_data["VIDEO_RANGE_SOURCE_CHAT_ID"] = fwd_chat_id
                source_chat_id = fwd_chat_id
            if fwd_chat_id != source_chat_id:
                await message.reply_text("⚠️ Channel မတူပါ။ ပထမ Video ပို့ခဲ့တဲ့ Channel တစ်ခုတည်းမှသာ ဆက် Forward လုပ်ပါ။")
                return
            ids = context.user_data.setdefault("VIDEO_RANGE_MESSAGE_IDS", [])
            if not ids or ids[-1] != fwd_msg_id:
                ids.append(fwd_msg_id)
            await message.reply_text(f"✅ Video လက်ခံပြီးပါပြီ။ စုစုပေါင်း: {len(ids)} ပုဒ်")
            return

        if text:
            await message.reply_text("📹 Channel ထဲမှ Video ကို Forward လုပ်ပါ။ ပြီးပါက ✅ Done ကိုနှိပ်ပါ။")
        return

    # -------------------- CHANNEL ID MANUAL SETUP --------------------
    setup_step = context.user_data.get("CHANNEL_SETUP_STEP")
    if setup_step == "WAIT_VALUE":
        key = context.user_data.get("CHANNEL_SETUP_KEY")
        if text == "❌ ပယ်ဖျက်မည်":
            context.user_data["CHANNEL_SETUP_STEP"] = None
            context.user_data.pop("CHANNEL_SETUP_KEY", None)
            await send_final_and_clean(message, context, "Channel ပြင်ဆင်မှု ပယ်ဖျက်လိုက်ပါပြီ။")
            return
        if key not in CHANNEL_CONFIG_KEYS:
            context.user_data["CHANNEL_SETUP_STEP"] = None
            context.user_data.pop("CHANNEL_SETUP_KEY", None)
            await send_final_and_clean(message, context, "❌ ပြင်ဆင်မည့် Channel မတွေ့ပါ။ ပြန်ရွေးပါ။")
            return
        channel_value = validate_channel_id(text)
        if channel_value is None:
            await send_and_track(message, context, "❌ Channel ID ပုံစံမမှန်ပါ။ `-1001234567890` ပုံစံနဲ့ ပြန်ပို့ပါ။", reply_markup=get_cancel_keyboard())
            return
        if key == "SOURCE_CHANNEL_ID": globals()[key] = channel_value
        elif key == "BASIC_PRO_CHANNEL_ID": TARGET_CHANNELS[0] = channel_value
        elif key == "ULTRA_CHANNEL_ID": TARGET_CHANNELS[1] = channel_value
        elif key in ("MODIFIED_POST_CHANNEL_ID", "OFFICIAL_V1_CHANNEL_ID", "OFFICIAL_V2_CHANNEL_ID", "OFFICIAL_V3_CHANNEL_ID", "GAME_CHANNEL_ID", "GAME_FILE_CHANNEL_ID"):
            globals()[key] = channel_value
        try:
            save_channel_config()
        except Exception as exc:
            await send_final_and_clean(message, context, f"❌ သိမ်းဆည်းရာတွင် Error: {str(exc)[:800]}")
            return
        # ရွေးချယ်ထားတဲ့ setting တစ်ခုတည်းကိုသာ သိမ်းပြီး setup ကိုပိတ်ပါ။
        context.user_data["CHANNEL_SETUP_STEP"] = None
        context.user_data.pop("CHANNEL_SETUP_KEY", None)
        await send_final_and_clean(
            message,
            context,
            f"✅ {CHANNEL_CONFIG_LABELS[key]} တစ်ခုတည်းကိုသာ ပြင်ဆင်သိမ်းဆည်းပြီးပါပြီ။\\n"
            "အခြား Channel ID များကို မပြောင်းထားပါ။\\n\\n"
            "နောက်ထပ်တစ်ခု ပြင်လိုပါက ⚙️ Channel ID ပြင်မည် ကို ထပ်နှိပ်ပြီး "
            "ပြင်ချင်သည့်အမည်ကို ကိုယ်တိုင်ရွေးပါ။",
            reply_markup=get_main_keyboard(),
        )
        return

    if setup_step == "SELECT":
        if text == "❌ ပယ်ဖျက်မည်":
            context.user_data["CHANNEL_SETUP_STEP"] = None
            context.user_data.pop("CHANNEL_SETUP_KEY", None)
            await send_final_and_clean(message, context, "Channel ပြင်ဆင်မှု ပိတ်လိုက်ပါပြီ။", reply_markup=get_main_keyboard())
            return
        selected_key = next((key for key, label in CHANNEL_CONFIG_LABELS.items() if text == label), None)
        if not selected_key:
            await send_and_track(message, context, "ပြင်ချင်တဲ့ Channel ကို အောက်က ခလုတ်တွေထဲက ရွေးပါ။", reply_markup=get_channel_config_keyboard())
            return
        context.user_data["CHANNEL_SETUP_KEY"] = selected_key
        context.user_data["CHANNEL_SETUP_STEP"] = "WAIT_VALUE"
        current_values = {
            "SOURCE_CHANNEL_ID": SOURCE_CHANNEL_ID,
            "BASIC_PRO_CHANNEL_ID": TARGET_CHANNELS[0],
            "ULTRA_CHANNEL_ID": TARGET_CHANNELS[1],
            "MODIFIED_POST_CHANNEL_ID": MODIFIED_POST_CHANNEL_ID,
                "OFFICIAL_V1_CHANNEL_ID": OFFICIAL_V1_CHANNEL_ID,
            "OFFICIAL_V2_CHANNEL_ID": OFFICIAL_V2_CHANNEL_ID,
            "OFFICIAL_V3_CHANNEL_ID": OFFICIAL_V3_CHANNEL_ID,
            "GAME_CHANNEL_ID": GAME_CHANNEL_ID,
            "GAME_FILE_CHANNEL_ID": GAME_FILE_CHANNEL_ID,
            }
        current = current_values.get(selected_key) or "မသတ်မှတ်ရသေးပါ"
        instruction = "Channel ID ကို ပို့ပါ။ ဥပမာ `-1001234567890`"
        await send_and_track(message, context, f"✏️ **{CHANNEL_CONFIG_LABELS[selected_key]}** ကို ပြင်ပါ။\nလက်ရှိတန်ဖိုး: `{current}`\n\n{instruction}", reply_markup=get_cancel_keyboard())
        return

    # -------------------- OFFICIAL V1/V2/V3 POST FLOW INPUT --------------------
    official_state = context.user_data.get("OFFICIAL_POST_STATE")
    if official_state in ("COLLECTING_ORIGINAL", "COLLECTING_ADS"):
        # Collect only supported photo/video media, including media-group albums.
        media_item = extract_media_item(message)
        if not media_item or media_item["type"] not in ("photo", "video"):
            await send_and_track(
                message, context,
                "⚠️ Photo / Video / Album ပို့ပေးပါ။ Album အများဆုံး 10 files ဖြစ်ရပါမယ်။",
                reply_markup=get_cancel_keyboard(),
            )
            return

        key = "OFFICIAL_POST_MSG_IDS" if official_state == "COLLECTING_ORIGINAL" else "OFFICIAL_POST_ADS_ITEMS"
        if official_state == "COLLECTING_ORIGINAL":
            ids = context.user_data.setdefault(key, [])
            if len(ids) >= 10:
                await send_and_track(message, context, "⚠️ အများဆုံး 10 files ပဲ လက်ခံနိုင်ပါတယ်။", reply_markup=get_cancel_keyboard())
                return
            ids.append(message.message_id)
            context.user_data["OFFICIAL_POST_SOURCE_CHAT_ID"] = message.chat_id
            cap = message.caption or ""
            if cap and not context.user_data.get("OFFICIAL_POST_CAPTION"):
                context.user_data["OFFICIAL_POST_CAPTION"] = cap
            timer_key = "OFFICIAL_POST_MEDIA_TIMER_TASK"
            task_func = finish_official_original_collection
        else:
            items = context.user_data.setdefault(key, [])
            if len(items) >= 10:
                await send_and_track(message, context, "⚠️ Ads Album အများဆုံး 10 files ပဲ လက်ခံနိုင်ပါတယ်။", reply_markup=get_cancel_keyboard())
                return
            items.append(media_item)
            cap = message.caption or ""
            if cap and not context.user_data.get("OFFICIAL_POST_ADS_CAPTION"):
                context.user_data["OFFICIAL_POST_ADS_CAPTION"] = cap
            timer_key = "OFFICIAL_POST_ADS_TIMER_TASK"
            task_func = finish_official_ads_collection

        old_task = context.user_data.pop(timer_key, None)
        if old_task and not old_task.done():
            old_task.cancel()
        context.user_data[timer_key] = asyncio.create_task(task_func(message.chat_id, context))
        track_protected_media_msg(context, message.message_id)
        return

    # -------------------- GAME POST FLOW --------------------
    game_state = context.user_data.get("GAME_POST_STATE")
    if game_state == "AWAITING_NAME":
        if not text:
            await send_and_track(message, context, "✍️ Game Name ကို စာသားနဲ့ ပို့ပေးပါ။", reply_markup=get_cancel_keyboard())
            return
        context.user_data["GAME_NAME"] = text
        context.user_data["GAME_POST_STATE"] = "AWAITING_DETAILS"
        await send_and_track(message, context, "Version, Graphic, Gameplay ကို comma နဲ့ခြားပြီး ပို့ပါ။\nဥပမာ - `0.2, 3D, Story`", reply_markup=get_cancel_keyboard())
        return
    if game_state == "AWAITING_DETAILS":
        parts = [part.strip() for part in text.split(",")] if text else []
        if len(parts) != 3 or not all(parts):
            await send_and_track(message, context, "❌ ပုံစံမှန်အောင် `Version, Graphic, Gameplay` အစဉ်လိုက် ပြန်ပို့ပါ။\nဥပမာ - `0.2, 3D, Story`", reply_markup=get_cancel_keyboard())
            return
        context.user_data["GAME_VERSION"], context.user_data["GAME_GRAPHIC"], context.user_data["GAME_GAMEPLAY"] = parts
        context.user_data["GAME_MEDIA_ITEMS"] = []
        context.user_data["GAME_POST_STATE"] = "AWAITING_MEDIA"
        await send_and_track(message, context, "🖼️ Game အတွက် Photo / Video / Album ကို ပို့ပေးပါ။\nAlbum ဆိုရင် ပုံတွေကို ဆက်တိုက်ပို့ပါ။ ပြီးရင် ၂.၅ စက္ကန့်အကြာမှာ File တောင်းပါမယ်။", reply_markup=get_cancel_keyboard())
        return
    if game_state == "AWAITING_MEDIA":
        media_info = get_game_media_file_id(message)
        if not media_info:
            await send_and_track(message, context, "⚠️ Photo, Video သို့မဟုတ် Album ပို့ပေးပါ။", reply_markup=get_cancel_keyboard())
            return
        items = context.user_data.setdefault("GAME_MEDIA_ITEMS", [])
        if len(items) < 10:
            items.append(media_info)
        old_task = context.user_data.pop("GAME_MEDIA_TIMER_TASK", None)
        if old_task and not old_task.done():
            old_task.cancel()
        task = asyncio.create_task(finish_game_media_collection(message.chat_id, context))
        context.user_data["GAME_MEDIA_TIMER_TASK"] = task
        return
    if game_state == "AWAITING_FILE":
        if not (message.document or message.video or message.audio):
            await send_and_track(message, context, "⚠️ Game File ကို Document အနေနဲ့ ပို့ပေးပါ။", reply_markup=get_cancel_keyboard())
            return
        await publish_game_post(message, context)
        return

    # -------------------- 1. COLLECTING "OF VD + FULL INFO" VIDEOS MODE --------------------
    if context.user_data.get("COLLECTING_OF_VD", False) and not text:
        vd_item = extract_of_video_item(message)
        if vd_item is None:
            track_msg(context, message.message_id)
            return

        track_protected_media_msg(context, message.message_id)
        of_list = context.user_data.setdefault("OF_VD_ITEMS", [])
        of_list.append(vd_item)
        return

    # -------------------- 2. SCANNING MEDIA MODE (BATCH UPLOAD) --------------------
    if context.user_data.get("COUNTING_FILES", False) and not text:
        category = classify_media(message)
        if category is None:
            track_msg(context, message.message_id)
            return

        track_protected_media_msg(context, message.message_id)

        if category == "mp4":
            context.user_data["MP4_COUNT"] = context.user_data.get("MP4_COUNT", 0) + 1
        else:
            context.user_data["NON_MP4_COUNT"] = (
                context.user_data.get("NON_MP4_COUNT", 0) + 1
            )

        fwd_chat_id, fwd_msg_id = extract_forward_channel_info(message)
        # Forward ကို Bot DM ထဲရှိ message အဖြစ် copy လုပ်မည်။
        # မူရင်း channel ကို bot က access မရသည့်အခါလည်း အလုပ်လုပ်စေရန်ဖြစ်သည်။
        source_chat_id = message.chat_id
        source_msg_id = message.message_id

        msg_caption = message.caption or message.text or ""
        if msg_caption:
            batch_texts = context.user_data.setdefault("SCAN_BATCH_TEXTS", {})
            batch_texts[source_msg_id] = msg_caption

        if message.media_group_id:
            albums = context.user_data.setdefault("SCAN_ALBUMS", {})
            group_id = message.media_group_id
            album = albums.setdefault(
                group_id, {"chat_id": source_chat_id, "message_ids": []}
            )
            album["message_ids"].append(source_msg_id)
            if msg_caption:
                first_id = min(album["message_ids"])
                context.user_data.setdefault("SCAN_BATCH_TEXTS", {})[first_id] = msg_caption
        else:
            context.user_data.setdefault("SCAN_BATCHES", []).append(
                {"chat_id": source_chat_id, "message_ids": [source_msg_id]}
            )
        return

    # -------------------- 3. CANCEL BUTTON --------------------
    if text == "❌ ပယ်ဖျက်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=False, clear_of_vd_data=True)
        await send_final_and_clean(
            message,
            context,
            "🏠 ပယ်ဖျက်ပြီး ပင်မမီနူးသို့ ပြန်ရောက်ပါပြီ။",
            reply_markup=get_main_keyboard(),
            include_protected_media=True,
        )
        return

    # -------------------- 4. CONFIRM BUTTONS (MODIFIED POST, OFFICIAL ADS, BATCH UPLOAD) --------------------
    if text == "✅ တင်မည်":
        track_msg(context, message.message_id)
        if context.user_data.get("CODE_POST_STATE") == "AWAITING_CONFIRM":
            await publish_modified_post_and_ask_ads(update, context)
            return

        if context.user_data.get("AWAITING_UPLOAD_CONFIRM", False):
            context.user_data["AWAITING_UPLOAD_CONFIRM"] = False
            await upload_scan_batches(update, context)
            return

        await send_final_and_clean(message, context, "⚠️ အတည်ပြုရန် ပို့စရာမရှိပါ။")
        return

    if text == "❌ မတင်ပါ":
        track_msg(context, message.message_id)
        if context.user_data.get("CODE_POST_STATE") == "AWAITING_CONFIRM":
            reset_active_flow_states(context, clear_scan_data=False)
            await send_final_and_clean(
                message,
                context,
                "❎ Post မတင်တော့ပါ။ ပို့ထားသော ပုံနှင့်စာများကို ဖယ်ရှားလိုက်ပါပြီ။",
                reply_markup=get_main_keyboard(),
                include_protected_media=True,
            )
            return

        if context.user_data.get("AWAITING_UPLOAD_CONFIRM", False):
            reset_active_flow_states(context, clear_scan_data=True)
            await send_final_and_clean(
                message,
                context,
                "❎ Channel သို့ မတင်တော့ပါ။ စုထားသော File များကို ဖယ်ရှားလိုက်ပါပြီ။",
                reply_markup=get_main_keyboard(),
                include_protected_media=True,
            )
            return

        await send_final_and_clean(message, context, "⚠️ ပယ်ဖျက်ရန် ပို့စရာမရှိပါ။")
        return

    if text == "📤 ပို့မည်":
        track_msg(context, message.message_id)
        if context.user_data.get("CODE_POST_STATE") == "AWAITING_ADS_CONFIRM":
            await publish_ads_to_official_channel(update, context)
            return

        await send_final_and_clean(message, context, "⚠️ Official သို့ ပို့ရန် အတည်ပြုစရာ မရှိပါ။")
        return

    if text == "❌ မပို့ပါ":
        track_msg(context, message.message_id)
        if context.user_data.get("CODE_POST_STATE") == "AWAITING_ADS_CONFIRM":
            reset_active_flow_states(context, clear_scan_data=False)
            await send_final_and_clean(
                message,
                context,
                "❎ Official V1 / V2 / V3 သို့ Ads မပို့တော့ပါ။",
                reply_markup=get_main_keyboard(),
                include_protected_media=True,
            )
            return

        await send_final_and_clean(message, context, "⚠️ ပယ်ဖျက်ရန် ပို့စရာမရှိပါ။")
        return

    # -------------------- 5. MAIN MENU BUTTONS --------------------

    if text == "⚙️ Channel ID ပြင်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=False, clear_of_vd_data=True)
        context.user_data["CHANNEL_SETUP_STEP"] = "SELECT"
        context.user_data.pop("CHANNEL_SETUP_KEY", None)
        await send_and_track(
            message, context,
            "⚙️ ပြင်ချင်တဲ့ Channel ကို အရင်ရွေးပါ။\nရွေးထားတဲ့ Channel တစ်ခုတည်းကိုသာ ပြင်ဆင်ပြီး ကျန်တဲ့ ID တွေ မပြောင်းပါဘူး။",
            reply_markup=get_channel_config_keyboard(),
        )
        return

    # OF vd+full info စစ်မည် / တင်မည် Buttons
    if text == "📹 OF vd+full info စစ်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=False, clear_of_vd_data=True)
        context.user_data["COLLECTING_OF_VD"] = True
        context.user_data["OF_VD_ITEMS"] = []

        await send_and_track(
            message,
            context,
            "📹 **OF vd+full info စစ်ဆေးမှု စတင်ပါပြီ။**\n\n"
            "အခုမှစပြီး Video သို့မဟုတ် Album ကြိုက်သလောက် ပို့ပေးနိုင်ပါသည် (Bot က တစ်ပုဒ်ချင်းစီ၏ Video Quality ကို Auto စစ်ဆေးပြီး မှတ်ထားပေးပါမည်)။\n\n"
            "ပို့ပြီးသွားပါက **'🚀 OF vd+full info တင်မည်'** ကို နှိပ်ပါ။",
            reply_markup=get_main_keyboard(),
        )
        return

    if text == "🚀 OF vd+full info တင်မည်":
        track_msg(context, message.message_id)
        if not context.user_data.get("COLLECTING_OF_VD", False) and not context.user_data.get("OF_VD_ITEMS"):
            await send_final_and_clean(
                message,
                context,
                "⚠️ '📹 OF vd+full info စစ်မည်' ကို အရင်နှိပ်ပြီး Video များ ပို့ပေးပါ။",
            )
            return

        context.user_data["COLLECTING_OF_VD"] = False
        await asyncio.sleep(1.5)

        of_items = context.user_data.get("OF_VD_ITEMS", [])
        if not of_items:
            reset_active_flow_states(context, clear_of_vd_data=True)
            await send_final_and_clean(
                message,
                context,
                "⚠️ လက်ခံရရှိထားသော Video တစ်ပုဒ်မှ မရှိသေးပါ။",
                include_protected_media=True,
            )
            return

        detected_qs = []
        for it in of_items:
            q = it.get("quality") or "Auto"
            if q not in detected_qs:
                detected_qs.append(q)
        q_preview = ", ".join(detected_qs)

        context.user_data["AWAITING_OF_VD_INFO_TEXT"] = True
        await send_and_track(
            message,
            context,
            f"✅ စုစုပေါင်း Video ({len(of_items)}) ပုဒ် မှတ်သားထားပြီးပါပြီ။\n"
            f"🎞️ Auto စစ်ဆေးတွေ့ရှိသော Quality: `{q_preview}`\n\n"
            "✍️ Caption အတွက် `Code,Name` ကို စာတစ်ကြောင်းတည်း ပို့ပေးပါ -\n"
            "ဥပမာ - `001,Choco`",
            reply_markup=get_cancel_keyboard(),
        )
        return

    if text == "🎮 Game တင်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=False)
        if not GAME_CHANNEL_ID or not GAME_FILE_CHANNEL_ID:
            await send_final_and_clean(message, context, "❌ Game Channel ID / Game File Channel ID မသတ်မှတ်ရသေးပါ။ ⚙️ Channel ID ပြင်မည် မှာ သတ်မှတ်ပါ။")
            return
        context.user_data["GAME_POST_STATE"] = "AWAITING_NAME"
        context.user_data["GAME_MEDIA_ITEMS"] = []
        await send_and_track(message, context, "🎮 Game Name ကို ပို့ပေးပါ။", reply_markup=get_cancel_keyboard())
        return

    if text == "📣 Official post တင်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=False, clear_of_vd_data=True)
        ids = get_official_post_channel_ids()
        missing = [v for v, cid in ids.items() if not cid]
        if missing:
            await send_final_and_clean(
                message, context,
                f"❌ {', '.join(missing)} Channel ID များ မသတ်မှတ်ရသေးပါ။ ⚙️ Channel ID ပြင်မည် မှာ V1 / V2 / V3 ကို တစ်ခုချင်းစီ ထည့်ပါ။"
            )
            return
        context.user_data["OFFICIAL_POST_STATE"] = "SELECT_VERSION"
        await send_and_track(
            message, context,
            "📣 မူရင်း Post ကို အရင်တင်မယ့် Version ကို ရွေးပါ။",
            reply_markup=ReplyKeyboardMarkup(
                [["V1", "V2", "V3"], ["❌ ပယ်ဖျက်မည်"]],
                resize_keyboard=True,
                one_time_keyboard=True,
            ),
        )
        return

    if context.user_data.get("OFFICIAL_POST_STATE") == "SELECT_VERSION":
        if text == "❌ ပယ်ဖျက်မည်":
            reset_active_flow_states(context, clear_scan_data=False, clear_of_vd_data=True)
            await send_final_and_clean(message, context, "🏠 Official Post တင်ခြင်းကို ပယ်ဖျက်ပြီးပါပြီ။", reply_markup=get_main_keyboard())
            return
        if text not in ("V1", "V2", "V3"):
            await send_and_track(message, context, "V1 / V2 / V3 ထဲမှ တစ်ခုရွေးပါ။", reply_markup=ReplyKeyboardMarkup([["V1", "V2", "V3"], ["❌ ပယ်ဖျက်မည်"]], resize_keyboard=True))
            return
        context.user_data["OFFICIAL_POST_VERSION"] = text
        context.user_data["OFFICIAL_POST_STATE"] = "COLLECTING_ORIGINAL"
        context.user_data["OFFICIAL_POST_MSG_IDS"] = []
        context.user_data["OFFICIAL_POST_CAPTION"] = ""
        await send_and_track(
            message, context,
            f"✅ {text} ကို ရွေးပြီးပါပြီ။\n\nအခု {text} Channel မှာ တင်မယ့် မူရင်း Photo / Video / Album ကို Caption အပါအဝင် ပို့ပေးပါ။\nအများဆုံး 10 files ဖြစ်ပါတယ်။",
            reply_markup=get_cancel_keyboard(),
        )
        return

    if text == "📢 Code channel သို့ Postတင်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=False)
        official_ids = get_official_post_channel_ids()
        missing_official = [name for name, channel_id in official_ids.items() if not channel_id]
        if (len(TARGET_CHANNELS) < 2 or any(not x for x in TARGET_CHANNELS)
                or not MODIFIED_POST_CHANNEL_ID or missing_official):
            missing_note = f"\nမသတ်မှတ်ရသေးသော Official Channel: {', '.join(missing_official)}" if missing_official else ""
            await send_final_and_clean(
                message, context,
                "❌ Code Post Flow အတွက် Channel ID များ မပြည့်စုံပါ။\n"
                "⚙️ Channel ID ပြင်မည် မှာ Basic/Pro, Ultra, Code Channel နှင့် Official V1/V2/V3 ID များကို စစ်ဆေးပါ."
                + missing_note,
            )
            return
        context.user_data["CODE_POST_STATE"] = "AWAITING_POST"
        context.user_data["CODE_POST_MSG_IDS"] = []
        context.user_data["CODE_POST_SOURCE_CHAT_ID"] = None
        context.user_data["CODE_POST_ORIG_CAPTION"] = ""
        context.user_data["CODE_POST_ORIG_ENTITIES"] = []
        context.user_data["CODE_POST_IS_TEXT"] = False

        await send_and_track(
            message,
            context,
            "📢 **Source Channel မှ Post ကို ဒီ Bot ဆီသို့ Forward ပို့ပေးပါ -**\n\n"
            "1️⃣ Post ထဲရှိ `Name - ...` နောက်မှ စာသားကို ဖတ်ပြီး Target Channel (၂) ခုမှ နောက်ဆုံး Link နှစ်ခုကို ဆွဲထုတ်ပါမည်။\n"
            "2️⃣ ပြင်ဆင်ပြီးသား Post ကို Code Channel သို့ ပို့ပြီး Link ကို Copy ယူထားပါမည်။\n"
            "3️⃣ ထို့နောက် Official V1 / V2 / V3 သုံးခုလုံးသို့ Ads တင်ရန် ပုံ/Video ဆက်တိုက် တောင်းပါမည်။",
            reply_markup=get_cancel_keyboard(),
        )
        return

    if text == "📊 Photo / Videos စစ်မည်":
        track_msg(context, message.message_id)
        reset_active_flow_states(context, clear_scan_data=True)
        context.user_data["COUNTING_FILES"] = True

        await send_and_track(
            message,
            context,
            "📊 Photo / Video စစ်ဆေးမှု စတင်ပါပြီ။\n\n"
            "အခုမှစပြီး Bot ဆီ ပို့လာတဲ့ Photo / Video တွေကို Count လုပ်ပြီး "
            "ပို့ရန်အတွက် ယာယီစုထားပါမယ်။\n\n"
            "ပြီးသွားရင် '⏹️ စစ်ဆေးမှု ရပ်မည်' ကိုနှိပ်ပါ။",
            reply_markup=get_main_keyboard(),
        )
        return

    if text == "⏹️ စစ်ဆေးမှု ရပ်မည်":
        track_msg(context, message.message_id)
        if not context.user_data.get("COUNTING_FILES", False):
            await send_final_and_clean(
                message,
                context,
                "⚠️ File စစ်ဆေးမှု မစတင်ရသေးပါ။",
            )
            return

        context.user_data["COUNTING_FILES"] = False
        await asyncio.sleep(2.0)

        albums = context.user_data.get("SCAN_ALBUMS", {})
        batches = context.user_data.setdefault("SCAN_BATCHES", [])

        for album in albums.values():
            ids = sorted(set(album["message_ids"]))
            if ids:
                batches.append({"chat_id": album["chat_id"], "message_ids": ids})
        context.user_data["SCAN_ALBUMS"] = {}

        batches.sort(key=lambda b: b["message_ids"][0])

        mp4 = context.user_data.get("MP4_COUNT", 0)
        non_mp4 = context.user_data.get("NON_MP4_COUNT", 0)
        total = mp4 + non_mp4

        if total == 0 or not batches:
            reset_active_flow_states(context, clear_scan_data=True)
            await send_final_and_clean(
                message,
                context,
                "⚠️ စစ်ဆေးထားသော Photo / Video တစ်ခုမှ မရှိသေးပါ။",
                include_protected_media=True,
            )
            return

        context.user_data["AWAITING_UPLOAD_CONFIRM"] = True

        await send_and_track(
            message,
            context,
            "✅ File စစ်ဆေးမှု ပြီးပါပြီ။\n\n"
            f"📁 စုစုပေါင်း File: {total} ခု\n"
            f"📄 Photos: {non_mp4} ပုံ\n"
            f"🎬 Videos: {mp4} ပုဒ်\n"
            f"📦 ပို့ရန် Album/File အုပ်စု: {len(batches)} ခု\n\n"
            f"ဒီ Album/File တွေကို Channel ({len(TARGET_CHANNELS)}) ခုသို့ တင်မလား?",
            reply_markup=get_confirm_keyboard(),
        )
        return

    # -------------------- 6. ACTIVE SUB-FLOW INPUT HANDLERS --------------------

    # (A.0) OF vd+full info အတွက် '001,Choco' (သို့မဟုတ် '001,Choco,360') စာသား လက်ခံပြီး Source Channel သို့ တစ်ပုဒ်ချင်း ပို့ခြင်း
    if context.user_data.get("AWAITING_OF_VD_INFO_TEXT", False) and text:
        track_msg(context, message.message_id)
        code_val, name_val, manual_quality = parse_of_vd_info_text(text)

        if not code_val:
            await send_and_track(
                message,
                context,
                "⚠️ ပုံစံမှားယွင်းနေပါသည်။ ကော်မာ (`,`) ခံ၍ `Code,Name` ပုံစံဖြင့် ပို့ပေးပါ -\n"
                "ဥပမာ - `001,Choco`",
                reply_markup=get_cancel_keyboard(),
            )
            return

        context.user_data["AWAITING_OF_VD_INFO_TEXT"] = False
        await publish_of_videos_to_source_channel(
            update, context, code_val, name_val, manual_quality
        )
        return

    # (A.1) ပထမအဆင့် - Forward ပို့လိုက်သော Source Channel Post ကို လက်ခံခြင်း
    if context.user_data.get("CODE_POST_STATE") == "AWAITING_POST":
        track_protected_media_msg(context, message.message_id)

        fwd_chat_id, fwd_msg_id = extract_forward_channel_info(message)

        if fwd_chat_id in TARGET_CHANNELS:
            cap = message.caption or message.text or ""
            record_channel_post(fwd_chat_id, fwd_msg_id, cap)

        source_chat_id = fwd_chat_id if fwd_chat_id else message.chat_id
        source_msg_id = fwd_msg_id if fwd_msg_id else message.message_id

        msg_cap = message.caption or message.text or ""
        msg_ents = message.caption_entities or message.entities or []
        if not context.user_data.get("CODE_POST_MSG_IDS"):
            context.user_data["CODE_POST_IS_TEXT"] = bool(
                message.text and not (
                    message.photo or message.video or message.animation
                    or message.document or message.audio
                )
            )
        if msg_cap and not context.user_data.get("CODE_POST_ORIG_CAPTION"):
            context.user_data["CODE_POST_ORIG_CAPTION"] = msg_cap
            context.user_data["CODE_POST_ORIG_ENTITIES"] = list(msg_ents)

        msg_ids = context.user_data.setdefault("CODE_POST_MSG_IDS", [])
        if len(msg_ids) >= 10:
            return

        msg_ids.append(source_msg_id)
        context.user_data["CODE_POST_SOURCE_CHAT_ID"] = source_chat_id

        old_task = context.user_data.pop("CODE_MEDIA_TIMER_TASK", None)
        if old_task and not old_task.done():
            old_task.cancel()

        task = asyncio.create_task(
            prompt_code_post_confirm_after_delay(message.chat_id, context)
        )
        context.user_data["CODE_MEDIA_TIMER_TASK"] = task
        return

    # (A.2) ဒုတိယအဆင့် - Official သို့ Ads တင်ရန် ပုံ/Video/Album လက်ခံခြင်း
    if context.user_data.get("CODE_POST_STATE") == "AWAITING_ADS_MEDIA":
        track_protected_media_msg(context, message.message_id)

        media_item = extract_media_item(message)
        if not media_item:
            await send_and_track(
                message,
                context,
                "⚠️ ကျေးဇူးပြု၍ Official V1 / V2 / V3 သို့ Ads တင်ရန် Photo သို့မဟုတ် Video ပို့ပေးပါ။",
                reply_markup=get_cancel_keyboard(),
            )
            return

        ads_items = context.user_data.setdefault("ADS_MEDIA_ITEMS", [])
        if len(ads_items) >= 10:
            return

        ads_items.append(media_item)

        ads_cap = message.caption or ""
        ads_ents = message.caption_entities or []
        if ads_cap and not context.user_data.get("ADS_ORIG_CAPTION"):
            context.user_data["ADS_ORIG_CAPTION"] = ads_cap
            context.user_data["ADS_ORIG_ENTITIES"] = list(ads_ents)

        old_task = context.user_data.pop("ADS_MEDIA_TIMER_TASK", None)
        if old_task and not old_task.done():
            old_task.cancel()

        task = asyncio.create_task(
            prompt_ads_confirm_after_delay(message.chat_id, context)
        )
        context.user_data["ADS_MEDIA_TIMER_TASK"] = task
        return

    # အကယ်၍ မည်သည့် Mode မှ မဖွင့်ထားဘဲ Target Channel ထဲမှ Post ကို Bot ဆီ Forward ပို့လိုက်ပါက Search Index ထဲ မှတ်ပေးမည်
    fwd_chat_id, fwd_msg_id = extract_forward_channel_info(message)
    if fwd_chat_id in TARGET_CHANNELS:
        track_msg(context, message.message_id)
        cap = message.caption or message.text or ""
        if cap:
            record_channel_post(fwd_chat_id, fwd_msg_id, cap)
            await send_final_and_clean(
                message,
                context,
                f"✅ Target Channel ({fwd_chat_id}) မှ Post (ID: {fwd_msg_id}) ကို Search Database ထဲသို့ မှတ်တမ်းတင်ပြီးပါပြီ။",
            )
            return

    track_msg(context, message.message_id)


# ==================== SOURCE & TARGET CHANNEL POST HANDLER ====================

async def handle_channel_post(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """Target Channel များတွင် တင်ထားသော Post များကို Search Index ထဲ မှတ်တမ်းတင်ရန်။"""
    post = update.channel_post or update.edited_channel_post
    if not post or post.chat.id not in TARGET_CHANNELS:
        return

    cap_text = post.caption or post.text or ""
    if cap_text:
        record_channel_post(
            channel_id=post.chat.id,
            message_id=post.message_id,
            text=cap_text,
            chat_username=post.chat.username or "",
        )


class HealthCheckHandler(BaseHTTPRequestHandler):
    """Render Web Service အတွက် lightweight HTTP health endpoint."""

    def do_GET(self):
        if self.path not in ("/", "/health"):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")
            return

        body = b"OK - Telegram bot process is running"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        if self.path not in ("/", "/health"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()

    def log_message(self, format, *args):
        # Health-check request များကြောင့် log များ မများစေရန်။
        return


def start_render_health_server():
    """Render က သတ်မှတ်ပေးသော PORT တွင် HTTP server ကို background thread ဖြင့်ဖွင့်ရန်."""
    port = int(os.getenv("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever,
        name="render-health-server",
        daemon=True,
    )
    thread.start()
    print(f"[HTTP] Render health server listening on 0.0.0.0:{port}")
    return server


if __name__ == "__main__":
    if not BOT_TOKEN:
        raise SystemExit(
            "BOT_TOKEN environment variable ထည့်ပါ (သို့) code ထဲတွင် Token အသစ်ထည့်ပါ။"
        )

    # Web Service အတွက် HTTP endpoint ကို Bot polling နှင့်အတူ run မည်။
    health_server = start_render_health_server()

    app = ApplicationBuilder().token(BOT_TOKEN).build()
    if not ADMIN_USER_IDS:
        print("[SECURITY] ADMIN_USER_IDS မသတ်မှတ်ရသေးပါ။ /myid ဖြင့် ID ယူပြီး environment variable ထဲ ထည့်ပါ။")

    app.add_handler(CommandHandler("myid", myid_command))
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & ~filters.COMMAND,
            handle_private_messages,
        )
    )
    app.add_handler(
        MessageHandler(filters.ChatType.CHANNEL, handle_channel_post)
    )

    print("Official V1/V2/V3 Poster, Game Uploader & Auto-Quality OF VD Bot is running...")
    app.run_polling()
