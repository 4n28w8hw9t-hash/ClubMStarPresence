"""Club MStar Presence - показывает в Discord, чем вы занимаетесь в Club MStar.

Читает лог игры (ничего не вмешивается в саму игру)
и умеет устанавливаться на компьютер друга в один клик (собранный .exe)."""
import base64
import configparser
import ctypes
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.parse
import asyncio

import psutil
from pypresence import Presence

# =====================  НАСТРОЙКИ  =====================
CLIENT_ID = os.environ.get("MSTAR_CLIENT_ID", "1565502617306538024")   # Developer Portal -> General Information

# Пути к игре определяются сами по запущенному процессу (...\Binaries\*.exe).
# Заполняйте, только если автоопределение не сработало.
GAME_DIR = ""        # папка игры (где лежат Binaries и NurienGame); лучше задавать в config.ini
LOG_PATH = ""        # например r"D:\MStar\NurienGame\Logs\Launch.log"

# Кнопка в статусе (оставьте пустым, если не нужна). Свою кнопку вы не видите, её видят другие.
BUTTON_LABEL = ""    # например "Наш сервер"
BUTTON_URL = ""      # например "https://discord.gg/xxxx"

# Что показывать на каждом экране игры
STATE_TEXT = {
    "LOGIN": "На экране входа",
    "MS_Mypage": "В примерочной",
    "MS_PetLounge": "В лаундже",
    "MS_WTRoom": "В комнате ожидания",
    "MS_Stage": "Танцует",
    "RESULT": "Смотрит результаты",
    "MS_Home": "Дома",
}

# Режимы игры из лога. Названия - как в самой игре (Binaries/table: PrjNMessageTable.tbl, modeExplanation).
# Пустое значение = не показывать. Свои названия можно вписать в config.ini, раздел [modes].
MODE_TEXT = {
    "FeROOM_GAMETYPE_TEAM_PLAY": "Dance Командный",
    "FeROOM_GAMETYPE_TEAM_PLAY_1": "Dance «Битва за звёзды»",
    "FeROOM_GAMETYPE_TEAM_PLAY_2": "Dance «Танцуй до упаду!»",
    "FeROOM_GAMETYPE_SINGLE_PLAY": "",
    "FeROOM_GAMETYPE_NEW_SINGLE_PLAY": "",
    "FeROOM_GAMETYPE_NO_STAR_PLAY": "Dance без звёзд",
    "FeROOM_GAMETYPE_COUPLE_PLAY": "Dance Парный",
    "FeROOM_GAMETYPE_JACKPOT_PLAY": "Dance Джекпот",
    "FeROOM_GAMETYPE_BUBBLE": "Bubble Классика",
    "FeROOM_GAMETYPE_BUBBLE_EASY": "Bubble Классика",
    "FeROOM_GAMETYPE_BUBBLE_ITEM": "Bubble Шаффл",
    "FeROOM_GAMETYPE_BUBBLE_TEAM": "Bubble Командный",
    "FeROOM_GAMETYPE_BUBBLE_COUPLE": "Bubble Парный",
    "FeROOM_GAMETYPE_BUBBLE_MEETING": "Bubble Розы",
    "FeROOM_GAMETYPE_BEATBATTLE_NORMAL": "Beat Классика",
    "FeROOM_GAMETYPE_BEATBATTLE_COUPLE": "Beat Парный",
    "FeROOM_GAMETYPE_CONSTELLATION": "Dance Созвездия",
    "FeROOM_GAMETYPE_DECISION": "Decision",
    "FeROOM_GAMETYPE_PET_RACING": "Гонки питомцев",
    "FeROOM_GAMETYPE_PET_PUZZLE": "Пазл питомцев",
    "FeROOM_GAMETYPE_TYPE_A": "Move Классика",
    "FeROOM_GAMETYPE_ALL": "",
}


ROOM_MAX = 6                                   # больше 6 человек в комнату не входит
MODE_ICON_URL = "https://mstar-presence.website.yandexcloud.net/icons/mode_round_{}.png"   # круглые значки режимов в цветах плашек из игры


def mode_icon(mode):
    """Маленький значок режима в углу картинки: dance / bubble / move или пусто."""
    m = mode or ""
    if "BUBBLE" in m:
        kind = "bubble"
    elif "TYPE_A" in m:
        kind = "move"
    elif any(k in m for k in ("BEATBATTLE", "DECISION", "PET_", "_ALL")):
        return ""
    elif m.startswith("FeROOM_GAMETYPE_"):
        kind = "dance"
    else:
        return ""
    return MODE_ICON_URL.format(kind)


def mode_name(mode):
    """Название режима по коду из лога (цифровой хвост вроде _1 игнорируем)."""
    if not mode:
        return ""
    if mode in MODE_TEXT:
        return MODE_TEXT[mode]
    base = re.sub(r"_\d+$", "", mode)
    return MODE_TEXT.get(base, "")


# Названия карт. Русские - из таблиц игры (Binaries/table: MUStageTable.tbl, PrjNLoungeInfo.tbl),
# остальные - догадки по именам файлов; поправьте под себя.
# Свои названия можно также вписать в maps.json - они главнее этих.
MAP_NAMES = {
    "bg_roomchar_summer": "Summer Room",
    "bg_lounge_cjytown": "Pet Town",
    "bg_roomwait_knyocean": "Ocean",
    "bg_roomwait_kdk3drooma": "3D Room",
    "bg_stage_knymoon": "Луна",
    "bg_stage_kdkstreeta": "Улица",
    "bg_stage_kdksimplec": "Подиум",
    "bg_stage_lsasimplea": "Танцпол",
    "bg_stage_kdksimpleb": "Неон",
    "bg_stage_kjredcircle": "Арена",
    "bg_stage_ldsblack": "Лайт",
    "bg_stage_lsasimpleb": "Мистик",
    "bg_stage_kdkroll": "Стар",
    "bg_stage_ldsstageE": "Кибер",
    "bg_stage_kdksimplebA": "Клубное пространство",
    "bg_stage_knyraceA": "Деревня",
    "bg_stage_knyraceB": "Город",
    "bg_stage_knyraceC": "Сад",
    "bg_stage_cjypetpuzzle": "Космос",
    "bg_stage_knyocean": "Ночной курорт",
    "bg_stage_knyoceanb": "Дневной курорт",
    "bg_stage_ljyseoul": "Ночной Сеул",
    "bg_stage_ljeraceD": "Звездный трек",
    "bg_stage_kjstar": "Снежная звезда",
    "bg_stage_kjst10": "Снежная звезда (2010)",
    "bg_stage_kdksimpl10": "Звёздная полоса M (2010)",
    "bg_stage_fashion08": "Показ мод (2008)",
    "bg_stage_kssaltnight": "Соляная пустыня (ночь)",
    "bg_lounge_kdkclan": "Зал клана",
    "bg_lounge_ljehtown": "Бульвар",
    "bg_lounge_knycircleA": "Грибная",
    "bg_lounge_ldsloungeaA": "Клуб Улей",
    "bg_lounge_kdkagencyaA": "Бар Purple",
    "bg_lounge_knyfishingA": "Райский остров",
    "bg_lounge_kddWpark": "M-Star Bay",
    "bg_lounge_cjywedding": "Свадебный зал",
    "bg_lounge_ldsloungea": "Клуб Улей",
    "bg_lounge_ldsloungeaC": "Клуб Улей",
    "bg_lounge_ldsloungeaD": "Клуб Улей",
    "bg_lounge_ldsloungeaE": "Клуб Улей",
}
# Песни по коду event-файла из лога (a4f_2303 и т.п.). Сверено с тем, что показывает сама игра.
# Остальные код добавляет в songs.json сам, название впишите туда вручную.
SONG_NAMES = {
    "a4f_2303": "Shouta Aoi Exercise - Shouta Aoi",
    "a4f_9015": "ЗНАК - Toxi$, Дора",
    "a4f_9037": "Fake ID - Kizaru & ICEGERGERT",
    "a4f_9005": "ГОРГОНА - Люся Чеботина",
    "a4f_9006": "В Сыктывкаре - 10AGE",
    "a4f_2263": "Shut Up!! - U-KISS",
    "a4k_9005": "Смотрю на красоту - Артур Пирожков",
    "a4f_9039": "Мало Тебя - Серебро",
    "a4f_9040": "Song #1 - Серебро",
    "a4k_9006": "Money - LISA",
    "a4f_9014": "The Black Crown - Contra Morse",
    "a4f_9017": "Alien Boy - Oliver Tree",
    "c_a3f_0773": "Party Hard (Feat. Kool) - Davis Redfield",
    "a1t_0239": "Thai Song #0239",
}
SONG_NAMES_LOWER = {k.lower(): v for k, v in SONG_NAMES.items()}
MAP_NAMES_LOWER = {k.lower(): v for k, v in MAP_NAMES.items()}
# ========================================================

# Картинки в статусе: ключи = имена файлов, загруженных в Developer Portal -> Rich Presence -> Art Assets
# (готовый набор лежит в папке icons). Свою картинку для конкретной сцены можно указать в maps.json (поле "icon").
SCREEN_ICONS = {
    "LOGIN": "logo",
    "MS_Mypage": "mypage",
    "MS_PetLounge": "lounge",
    "MS_WTRoom": "room",
    "MS_Stage": "stage",
    "RESULT": "results",
    "MS_Home": "home",
}


# Картинки сцен, лаунжей и домов из самой игры (NurienGame/Content/Packages/GUI/*.upk), лежат на сайте: icons/<карта>.jpg.
# Discord показывает картинку по ссылке, загружать её в Developer Portal не нужно.
GAME_ICON_URL = "https://mstar-presence.website.yandexcloud.net/icons/{}.jpg"
GAME_ICONS = frozenset("""
    bg_lounge_cjywedding bg_lounge_kddwpark bg_lounge_kdkagencya bg_lounge_kdkagencyaa bg_lounge_kdkclan
    bg_lounge_knycircle bg_lounge_knycirclea bg_lounge_knycircleh bg_lounge_knyfishinga bg_lounge_ldsloungea
    bg_lounge_ldsloungeaa bg_lounge_ldsloungeac bg_lounge_ldsloungead bg_lounge_ldsloungeae
    bg_lounge_ljefantasya bg_lounge_ljehtown bg_lounge_ljygrounda bg_stage_cjypetpuzzle bg_stage_kdkroll
    bg_stage_kdksimpleb bg_stage_kdksimpleba bg_stage_kdksimplec bg_stage_kdkstreeta bg_stage_kjredcircle
    bg_stage_kjstar bg_stage_knymoon bg_stage_knyocean bg_stage_knyoceanb bg_stage_knyracea bg_stage_knyraceb
    bg_stage_knyracec bg_stage_kssaltnight bg_stage_ldsblack bg_stage_ldsstagee bg_stage_ljeraced
    bg_stage_ljyseoul bg_stage_lsasimplea bg_stage_lsasimpleb ecs_f_a_cjygh_day ecs_f_a_cjygh_night
    ecs_f_a_cjyhoney_day ecs_f_a_cjyhoney_night ecs_f_a_cjyigloo_day ecs_f_a_cjyigloo_night
    ecs_f_a_cjylogcavin_day ecs_f_a_cjylogcavin_night ecs_f_a_kdcbasica_day ecs_f_a_kdcbasica_night
    ecs_f_a_kdczen_day ecs_f_a_kdczen_night ecs_f_a_kddcinema_day ecs_f_a_kddcinema_night ecs_f_a_kddgrove_day
    ecs_f_a_kddgrove_night ecs_f_a_kddlibrary_day ecs_f_a_kddlibrary_night ecs_f_a_kddskytemple_day
    ecs_f_a_kddskytemple_night ecs_f_a_kddwpark_day ecs_f_a_kddwpark_night ecs_f_a_kdkclbox_day
    ecs_f_a_kdkclbox_night ecs_f_a_knybasica_day ecs_f_a_knybasica_night ecs_f_a_knycontainer_day
    ecs_f_a_knyhalloweena_day ecs_f_a_knyhalloweena_night ecs_f_a_knyice_day ecs_f_a_knyice_night
    ecs_f_a_knyocean_day ecs_f_a_knyocean_night ecs_f_a_knyskya_day ecs_f_a_knyskya_night ecs_f_a_knyspa_day
    ecs_f_a_knyspa_night ecs_f_a_knytg_day ecs_f_a_knytg_night ecs_f_a_knytoy_day ecs_f_a_knytoy_night
    ecs_f_a_knytwin_day ecs_f_a_knytwin_night ecs_f_a_knyup_day ecs_f_a_knyup_night ecs_f_a_ksbearpark01_day
    ecs_f_a_kscampinghome_day ecs_f_a_kscampinghome_night ecs_f_a_kscastle_day ecs_f_a_kscastle_night
    ecs_f_a_kscruise_day ecs_f_a_kscruise_night ecs_f_a_ksfantasy_day ecs_f_a_ksfantasy_night
    ecs_f_a_ksgarden_day ecs_f_a_ksgarden_night ecs_f_a_kshomecafe_day ecs_f_a_kshomecafe_night
    ecs_f_a_ksledclub_day ecs_f_a_ksledclub_night ecs_f_a_ksmuseum_day ecs_f_a_ksmuseum_night
    ecs_f_a_kspenthouse_day ecs_f_a_kspenthouse_night ecs_f_a_kspenthousewin_day ecs_f_a_kspenthousewin_night
    ecs_f_a_kssaltdesert_day ecs_f_a_kssaltdesert_night ecs_f_a_ksshopmall_day ecs_f_a_ksshopmall_night
    ecs_f_a_ksspacecolony_day ecs_f_a_ksspacecolony_night ecs_f_a_kssummer_day ecs_f_a_kssummer_night
    ecs_f_a_kswedding01_day ecs_f_a_kswedding01_night ecs_f_a_kzhfarm_day ecs_f_a_kzhfarm_night
    ecs_f_a_kzhhut_day ecs_f_a_kzhhut_night ecs_f_a_kzhisland_day ecs_f_a_kzhisland_night ecs_f_a_kzhsanta_day
    ecs_f_a_kzhsanta_night ecs_f_a_ljycave_day ecs_f_a_ljycave_night ecs_f_a_ljyduplex_day
    ecs_f_a_ljyduplex_night ecs_f_a_ljyduplextr_day ecs_f_a_ljyduplextr_night ecs_f_a_ljyduplexw_day
    ecs_f_a_ljyduplexw_night ecs_f_a_ljyforest_day ecs_f_a_ljyforest_night ecs_f_a_ljygarden_day
    ecs_f_a_ljygarden_night ecs_f_a_ljygardenw_day ecs_f_a_ljygardenw_night ecs_f_a_ljyisland_day
    ecs_f_a_ljyisland_night ecs_f_a_ljypicnic_day ecs_f_a_ljypicnic_night ecs_f_a_ljypicnicw_day
    ecs_f_a_ljypicnicw_night ecs_f_a_ljyplay_day ecs_f_a_ljyplay_night ecs_f_a_ljypool_day
    ecs_f_a_ljypool_night ecs_f_a_ljypoolw_day ecs_f_a_ljypoolw_night ecs_f_a_ljyresort02_day
    ecs_f_a_ljyresort02_night ecs_f_a_ljyresort02w_day ecs_f_a_ljyresort02w_night ecs_f_a_ljyresort_day
    ecs_f_a_ljyresort_night ecs_f_a_lsacr_day ecs_f_a_lsacr_night ecs_f_a_lsacurve_day ecs_f_a_lsacurve_night
    ecs_f_a_lyjcute_day ecs_f_a_lyjcute_night
""".split())


def game_icon(key):
    """Ссылка на картинку карты из игры или пустая строка."""
    key = (key or "").lower()
    if key not in GAME_ICONS:
        m = re.fullmatch(r"(ecs_f_[a-z]_[a-z0-9]+)w(_day|_night)", key)     # дом для пар = тот же дом
        key = m.group(1) + m.group(2) if m else ""
    return GAME_ICON_URL.format(key) if key in GAME_ICONS else ""
ICONS_ON = True        # или icons = off в config.ini, если картинки ещё не загружены

ICON_B64 = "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"

APP_NAME = "ClubMStarPresence"
APP_VERSION = "1.8.5"          # при выпуске обновления увеличьте число и пересоберите .exe
# Обновления берутся только с нашего сайта. Пусто = проверка выключена.
# Сайт лежит в двух местах: Yandex (открывается и в России, и в Европе) и Cloudflare (запасной).
UPDATE_SITES = ("https://mstar-presence.website.yandexcloud.net/", "https://mstar-presence.pages.dev/")
UPDATE_FEED = UPDATE_SITES[0] + "version.json"   # версия и ссылка на новый .exe
UPDATE_FILES = UPDATE_SITES[0]
UPDATE_CHECK_MINUTES = 10      # как часто проверять новые версии
GAME_SITE = "https://launch.dance.vg/"                                       # сайт игры (кнопка «Скачать игру»)
APP_SITE = "https://mstar-presence.website.yandexcloud.net/"                                 # наш сайт (кнопка «Club MStar Presence»)
SITE_BUTTON = {"label": "Club MStar Presence", "url": APP_SITE}
DEFAULT_BUTTONS = [{"label": "Скачать игру", "url": GAME_SITE}, SITE_BUTTON]   # Discord показывает до двух кнопок
EXE_NAME = APP_NAME + ".exe"
OLD_STATS_SHORTCUT = "Статистика Club MStar.url"     # ярлык из старых версий, удаляем
OLD_STATS_FILES = ("history.csv", "people.json", "players.json", "stats.html", "online.json", "buffs.json",
                   "sessions.json", "screentime.json", "playtime.json", "accounts.json")   # статистика до 1.6.8
FROZEN = getattr(sys, "frozen", False)           # True, если это собранный .exe
INSTALL_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
BASE = INSTALL_DIR if FROZEN else os.path.dirname(os.path.abspath(__file__))
os.makedirs(BASE, exist_ok=True)

RATE_WINDOW, RATE_MAX = 20, 4   # Discord пропускает 5 обновлений статуса за 20 с; держим запас в одно

RE_CHANGE = re.compile(r"ControllerChange \S+ (MS_\w+)(?: (\w+))?")
RE_STARTMU = re.compile(r"StartMU\(PlayerCount:'(\d+)'\)")
RE_MAP = re.compile(r"OpenStreamMap MapName:'([^']+)'")
RE_END = re.compile(r"RecvGCGameEnd")
RE_READY = re.compile(r"FeGAME_READY_(ENABLED|DISABLED): User:'([^']*)'")
RE_ADDUSER = re.compile(r"ScriptLog: AddUser (.+?) MStarPawn_\w+")
RE_NICK = re.compile(r"AddPawn\w*\(NickName:'([^']+)'")
RE_REMOVED = re.compile(r"MultiplayPawnManager\.Removed: PawnIndex:'\d+' (.+?)\s*$")
RE_MUSIC = re.compile(r"MusicID:'(\d+)'(?:\s+SelectedMusic\.m_EvtFile:'(\w+)')?")
RE_PLAY = re.compile(r"_Stage:sEventPlay BeginState")                    # песня реально началась
RE_DIFF = re.compile(r"EventDifficultyClient \w+ Difficulty\s*=\s*(\d+)")
RE_TURNS = re.compile(r"m_MaxTurn = (\d+)")
RE_ROOMACK = re.compile(r"GCWaitingRoomCurrentAck User Count (\d+) \d+ FeROOM_CURRENT_SUCCESS (\d+)")
RE_CHANNEL = re.compile(r"ChannelID = (\d+)")
RE_OWNER = re.compile(r"m_WaitingRoomInfoDisplay\.m_Owner\.m_Name:'([^']*)'|ProcessHostChange\s*=\s*(\S.*)")


def client_id_ok():
    return CLIENT_ID.isdigit()


# ---------------------- config.ini (настройки без пересборки) ----------------------
CONFIG_PATH = os.path.join(BASE, "config.ini")
_DEFAULTS = {"client_id": CLIENT_ID, "game_folder": GAME_DIR, "log_path": LOG_PATH,
             "button_label": BUTTON_LABEL, "button_url": BUTTON_URL, "icons": "on"}
_config_mtime = None


def normalize_game_folder(path):
    """Приводит путь к корню игры: если указали ...\\Binaries, поднимается на уровень выше."""
    path = os.path.normpath((path or "").strip().strip('"'))
    if path in ("", "."):
        return ""
    if os.path.basename(path).lower() in ("binaries", "binariesx64"):
        path = os.path.dirname(path)
    return path


def is_game_folder(path):
    return bool(path) and os.path.isdir(os.path.join(path, "NurienGame"))


def _config_template():
    modes = "\n".join(f"{k} = {v}" for k, v in MODE_TEXT.items())
    return (
        "; Настройки Club MStar Presence.\n"
        "; Строки, начинающиеся с ; - комментарии. Пустое значение = использовать стандартное.\n"
        "; Сохраните файл - программа подхватит изменения сама, перезапуск не нужен.\n\n"
        "[main]\n"
        "; Папка игры (в ней лежат папки Binaries и NurienGame). Пример: D:\\MStar\n"
        "; Обычно выбирается при установке; изменить: значок в трее -> «Указать папку игры».\n"
        "game_folder =\n"
        "; Полный путь к Launch.log - только если лог лежит не в стандартном месте.\n"
        "log_path =\n"
        "; Кнопка под статусом (её видят другие). Нужны оба поля.\n"
        "button_label =\n"
        "button_url =\n"
        "; Картинки сцен в статусе: on или off (off - пока вы не загрузили картинки из папки icons).\n"
        "icons = on\n"
        "; Application ID из Developer Portal - обычно менять не нужно.\n"
        "client_id =\n\n"
        "[modes]\n"
        "; Режимы игры: слева код из лога, справа текст для статуса (пусто = не показывать).\n"
        f"{modes}\n")


def load_config():
    """Читает config.ini (при первом запуске создаёт). True, если файл изменился и настройки обновились."""
    global CLIENT_ID, GAME_DIR, LOG_PATH, BUTTON_LABEL, BUTTON_URL, ICONS_ON, _config_mtime
    if not os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8-sig") as f:
                f.write(_config_template())
        except OSError:
            return False
    try:
        mtime = os.path.getmtime(CONFIG_PATH)
    except OSError:
        return False
    if mtime == _config_mtime:
        return False
    _config_mtime = mtime
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str                         # коды режимов чувствительны к регистру
    try:
        cp.read(CONFIG_PATH, encoding="utf-8-sig")
    except (configparser.Error, OSError, UnicodeDecodeError) as e:
        print(f"config.ini с ошибкой, пока используются прошлые настройки: {e}")
        return False

    def get(key, alias=None):
        value = cp.get("main", key, fallback="").strip().strip('"')
        if not value and alias:
            value = cp.get("main", alias, fallback="").strip().strip('"')
        return value or _DEFAULTS[key]

    CLIENT_ID, LOG_PATH = get("client_id"), get("log_path")
    GAME_DIR = normalize_game_folder(get("game_folder", "game_dir"))
    BUTTON_LABEL, BUTTON_URL = get("button_label"), get("button_url")
    ICONS_ON = get("icons").lower() not in ("off", "0", "no", "false", "нет", "выкл")
    if cp.has_section("modes"):
        MODE_TEXT.update({k.strip(): v.strip() for k, v in cp.items("modes") if v.strip()})
    print("Настройки из config.ini загружены")
    return True


def save_config_value(key, value):
    """Меняет одну строку в config.ini, не трогая комментарии и остальные настройки."""
    global _config_mtime
    load_config()                                   # создаёт файл, если его нет
    try:
        with open(CONFIG_PATH, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError:
        return False
    line = f"{key} = {value}"
    pattern = re.compile(rf"^{re.escape(key)}[ \t]*=.*$", re.M)
    if pattern.search(text):
        text = pattern.sub(lambda m: line, text, count=1)
    elif re.search(r"^\[main\]", text, re.M):
        text = re.sub(r"^\[main\][ \t]*$", lambda m: "[main]\n" + line, text, count=1, flags=re.M)
    else:
        text = "[main]\n" + line + "\n" + text
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8-sig") as f:
            f.write(text)
    except OSError as e:
        print(f"Не удалось записать config.ini: {e}")
        return False
    _config_mtime = None                            # заставляем перечитать файл
    load_config()
    return True


# ---------------------- названия карт и песен ----------------------
def norm_map(name):
    key = re.sub(r"\.umap$", "", name.lower())
    return re.sub(r"_(exlow|low|high)$", "", key)


MAP_KINDS = [
    ("bg_stage_", "Stage"), ("bg_lounge_", "Lounge"), ("bg_roomwait_", "Waiting Room"),
    ("bg_roomchar_", ""), ("bg_event_", "Event"), ("bg_mypage", "My Page"),
    ("ecs_", "Home"),
]
# Слова из имён карт (английский -> русский). Пустое значение = слово пропускается.
MAP_WORDS = {
    "ldslounge": "Клуб Улей",
    "town": "Town",
    "city": "City",
    "ocean": "Ocean",
    "black": "Black",
    "moon": "Moon",
    "star": "Star",
    "wedding": "Wedding",
    "fishing": "Fishing",
    "music": "Music",
    "park": "Park",
    "garden": "Garden",
    "summer": "Summer",
    "winter": "Winter",
    "spring": "Spring",
    "autumn": "Autumn",
    "fashion": "Fashion",
    "show": "Show",
    "race": "Race",
    "seoul": "Seoul",
    "taipei": "Taipei",
    "island": "Island",
    "street": "Street",
    "dome": "Dome",
    "circle": "Circle",
    "red": "Red",
    "fantasy": "Fantasy",
    "ground": "Ground",
    "agency": "Agency",
    "clan": "Clan",
    "dressroom": "Dressing Room",
    "dance": "Dance",
    "hal": "Hall",
    "glass": "Glass",
    "eclipse": "Eclipse",
    "vvip": "VIP",
    "rouge": "Rouge",
    "base": "Base",
    "simpl": "Simple",
    "small": "Small",
    "basic": "Basic",
    "puzzle": "Puzzle",
    "pet": "Pet",
    "tutorial": "Tutorial",
    "audience": "Audience",
    "roll": "Roll",
    "container": "Container",
    "play": "Play",
    "day": "Day",
    "night": "Night",
    "charview": "Character View",
    "stage": "",
    "room": "",
    "lounge": "",
    "dummy": "",
    "high": "",
    "low": "",
}


# Дома (ecs_f_a_<дом>_day/_night). Названия - из магазина игры (Binaries/table: PrjNBrandList.tbl).
# Дом с «w» на конце (ksmuseumw) - тот же дом для пар.
HOME_NAMES = {
    "cjygh": "Дом с верандой",
    "cjyhoney": "Дом с джакузи",
    "cjyigloo": "Дом Иглу",
    "cjylogcavin": "Домик на озере",
    "cjylogcabin": "Домик на озере",
    "cjylogcabin02": "Домик на озере",
    "kdcbasica": "Второй дом",
    "kdczen": "VIP-квартира в восточном стиле",
    "kddcinema": "Площадь Мега-Кино",
    "kddgrove": "Лавандовое дерево грёз",
    "kddlibrary": "Библиотека Стелла",
    "kddskytemple": "Небесный сад",
    "kddwpark": "M-Star Bay",
    "kdkclbox": "Тёплый дом",
    "knybasica": "Удобный однокомнатный",
    "knycontainer": "Дом из контейнеров",
    "knyhalloweena": "Сад ведьм",
    "knyice": "Пристанище Снежной Феи",
    "knyocean": "Дом «Морская фантазия»",
    "knyskya": "Домик в лесу",
    "knyspa": "Дом с горячим источником",
    "knytg": "Дом с террасой",
    "knytoy": "Дом «Зимняя сказка»",
    "knytwin": "Весенний дом с лофтом",
    "knyup": "Дом-лофт",
    "ksbearpark01": "Дом «Медвежий парк»",
    "kscampinghome": "Романтический кемпинг",
    "kscastle": "Замок «Королевский престиж»",
    "kscruise": "Королевский круиз",
    "ksfantasy": "Дом «Фантазия»",
    "ksgarden": "Королевский секретный сад",
    "kshomecafe": "Романтическое кафе",
    "kscafe": "Романтическое кафе",
    "ksledclub": "Дом «Neon Club»",
    "ksmuseum": "Музейный дом",
    "kspenthouse": "Королевский звёздный дворец",
    "kspenthousewin": "Дом Рождества",
    "kssaltdesert": "Дом в соляной пустыне",
    "ksshopmall": "Дом «Дворянский век»",
    "ksspacecolony": "Станция «Млечный путь»",
    "kssummer": "Райский курорт",
    "kswedding01": "Грандиозный М-дом",
    "kzhfarm": "Райский фермерский городок",
    "kzhhut": "Соломенная деревушка",
    "kzhisland": "Бунгало",
    "kzhsanta": "Мастерская Санты",
    "ljycave": "Таинственная пещера",
    "ljyduplex": "Дюплекс",
    "ljyduplextr": "Дюплекс",
    "ljyforest": "Дом «Новая весна»",
    "ljygarden": "Весенний цветочный сад",
    "ljyisland": "Дом «Остров любви»",
    "ljypicnic": "Домик для пикника",
    "ljyplay": "Добро пожаловать в цирк!",
    "ljypool": "Вилла с бассейном",
    "ljyresort": "Летняя вечеринка",
    "ljyresort02": "Go! Летняя вечеринка",
    "lsacr": "Дом в современном дизайне",
    "lsacurve": "Дом с широким обзором",
    "lsawoori": "Наш дом",
    "lyjcute": "Милый дом",
}


def home_name(key):
    m = re.fullmatch(r"ecs_f_[a-z]_([a-z0-9]+?)(?:_(?:day|night))?", (key or "").lower())
    if not m:
        return ""
    base = m.group(1)
    return HOME_NAMES.get(base) or (HOME_NAMES.get(base[:-1], "") if base.endswith("w") else "")


def auto_map_name(key):
    """Приблизительное название по имени карты: «Stage · Black», «Lounge · Town».
    Точные названия игра прячет в закрытых таблицах, поэтому любое можно заменить в maps.json."""
    kind, rest = "", key
    for prefix, label in MAP_KINDS:
        if key.startswith(prefix):
            kind, rest = label, key[len(prefix):]
            break
    rest = re.sub(r"^f_[a-z]_", "", rest)            # ecs_f_a_knycontainer_day -> knycontainer_day
    vocabulary = sorted(MAP_WORDS, key=len, reverse=True)
    words, i = [], 0
    while i < len(rest):
        for word in vocabulary:
            if rest.startswith(word, i):
                translated = MAP_WORDS[word]
                if translated and translated not in words:
                    words.append(translated)
                i += len(word)
                break
        else:
            i += 1
    text = " ".join(words) or rest.replace("_", " ")
    return f"{kind} · {text}" if kind else text


class NameStore:
    """JSON-файл с названиями: ключ -> {"name": ...}. Сломанный файл не роняет программу,
    новые ключи из лога добавляются сами (с пустым названием)."""
    fields = ("name",)

    def __init__(self, filename):
        self.filename = filename
        self.path = os.path.join(BASE, filename)
        self.data = {}
        self.mtime = None
        self.ok = True

    def _entry(self, value):
        if isinstance(value, str):                   # короткая запись "ключ": "Название"
            value = {"name": value}
        if not isinstance(value, dict):
            value = {}
        return {f: (value.get(f) if isinstance(value.get(f), str) else "") for f in self.fields}

    def _load(self):
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            return
        if mtime == self.mtime:
            return
        self.mtime = mtime
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raise ValueError("файл должен начинаться с { и заканчиваться }")
            self.data = {str(k).lower(): self._entry(v) for k, v in raw.items()}
            self.ok = True
        except (OSError, ValueError) as e:
            self.ok = False
            print(f"{self.filename} с ошибкой, пока используется прошлая версия: {e}")

    def get(self, key, field="name"):
        self._load()
        return self.data.get((key or "").lower(), {}).get(field, "")

    def remember(self, key):
        """Добавляет новый ключ с пустым названием. True, если ключ был новым."""
        key = (key or "").lower()
        self._load()
        if not key or key in self.data or not self.ok:   # сломанный файл не затираем
            return False
        self.data[key] = self._entry({})
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(dict(sorted(self.data.items())), f, ensure_ascii=False, indent=2)
            self.mtime = os.path.getmtime(self.path)
        except OSError:
            pass
        return True


class MapStore(NameStore):
    """maps.json: названия сцен и (по желанию) своя картинка "icon" для каждой."""
    fields = ("name", "icon")

    def __init__(self):
        super().__init__("maps.json")

    def name(self, key):
        return self.get(key) or MAP_NAMES_LOWER.get((key or "").lower()) or home_name(key) or auto_map_name(key)

    def icon(self, key):
        return self.get(key, "icon")


# ---------------------- таблицы игры (Binaries/table/*.tbl) ----------------------
# Таблицы - базы SQLite, зашифрованные SQLCipher 4 со стандартными настройками; пароль лежит в Nurien.exe.
_TBL_PASS = b"e50+IfVdNw7!>RUn@{c1@^T;Og#|5b"
_TBL_PAGE, _TBL_RESERVE = 4096, 80
_libcrypto = None


def _crypto():
    """libcrypto из самого Python (рядом с _hashlib) для AES; None, если не нашлась."""
    global _libcrypto
    if _libcrypto is None:
        _libcrypto = False
        try:
            import _hashlib
            dirs = [os.path.dirname(_hashlib.__file__ or "")]
        except (ImportError, AttributeError):
            dirs = []
        dirs += [getattr(sys, "_MEIPASS", ""), os.path.join(sys.base_prefix, "DLLs"), os.path.dirname(sys.executable)]
        for d in dirs:
            for dll in ("libcrypto-3-x64.dll", "libcrypto-3.dll"):
                path = os.path.join(d, dll) if d else ""
                if not path or not os.path.isfile(path):
                    continue
                try:
                    lib = ctypes.CDLL(path)
                    lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
                    lib.EVP_aes_256_cbc.restype = ctypes.c_void_p
                    lib.EVP_DecryptInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                                       ctypes.c_char_p, ctypes.c_char_p]
                    lib.EVP_DecryptUpdate.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int),
                                                      ctypes.c_char_p, ctypes.c_int]
                    lib.EVP_CIPHER_CTX_set_padding.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
                    _libcrypto = lib
                    return lib
                except (OSError, AttributeError):
                    continue
    return _libcrypto or None


def open_tbl(path):
    """Расшифровывает таблицу игры в память и открывает как sqlite3; None, если не вышло."""
    import hashlib
    import sqlite3
    lib = _crypto()
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    if not lib or not raw or len(raw) % _TBL_PAGE:
        return None
    key = hashlib.pbkdf2_hmac("sha512", _TBL_PASS, raw[:16], 256000, 32)
    ctx = lib.EVP_CIPHER_CTX_new()
    out = ctypes.create_string_buffer(_TBL_PAGE)
    n = ctypes.c_int()
    plain = bytearray()
    try:
        for pos in range(0, len(raw), _TBL_PAGE):
            page = raw[pos:pos + _TBL_PAGE]
            start = 16 if pos == 0 else 0
            iv = page[_TBL_PAGE - _TBL_RESERVE:_TBL_PAGE - _TBL_RESERVE + 16]
            data = page[start:_TBL_PAGE - _TBL_RESERVE]
            lib.EVP_DecryptInit_ex(ctx, lib.EVP_aes_256_cbc(), None, key, iv)
            lib.EVP_CIPHER_CTX_set_padding(ctx, 0)
            lib.EVP_DecryptUpdate(ctx, out, ctypes.byref(n), data, len(data))
            if pos == 0:
                plain += b"SQLite format 3\x00"
            plain += out.raw[:n.value] + bytes(_TBL_RESERVE)
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)
    if plain[21:24] != b"\x40\x20\x20":             # неверный пароль или другой формат
        return None
    try:
        con = sqlite3.connect(":memory:", check_same_thread=False)
        con.deserialize(bytes(plain))
        return con
    except (sqlite3.Error, AttributeError):
        return None


def table_path(name):
    """Путь к таблице игры Binaries/table/(Localization/RUS/)<name>.tbl или пустая строка."""
    base = normalize_game_folder(GAME_DIR) if GAME_DIR else ""
    if not base:
        return ""
    folder = os.path.join(base, "Binaries", "table")
    for path in (os.path.join(folder, "Localization", "RUS", name + ".tbl"), os.path.join(folder, name + ".tbl")):
        if os.path.isfile(path):
            return path
    return ""


def _stamp(path):
    try:
        return (path, os.path.getmtime(path)) if path else ("", 0)
    except OSError:
        return (path, 0)


class GameChannels:
    """Названия каналов из MstarServerList.tbl. Номер канала в логе: 20101 = сервер 2, канал 01, номер 01."""

    def __init__(self):
        self.channels, self.tried = {}, None

    def _load(self):
        path = table_path("MstarServerList")
        stamp = _stamp(path)
        if stamp == self.tried:
            return
        self.tried = stamp
        self.channels = {}
        con = open_tbl(path) if path else None
        if not con:
            return
        try:
            for cid, sid, name in con.execute("SELECT ChannelId, ServerId, ChannelName FROM ChannelList"):
                self.channels[(int(sid), int(cid))] = (name or "").strip()
        except Exception:
            pass
        finally:
            con.close()

    def name(self, channel_id):
        """«Общий 1» по 20101; пусто, если канал неизвестен."""
        try:
            n = int(channel_id)
        except (TypeError, ValueError):
            return ""
        self._load()
        server, cid, num = n // 10000, n // 100 % 100, n % 100
        name = self.channels.get((server, cid)) or ""
        return f"{name} {num}" if name and num else name


class GameMusic:
    """Песни из таблицы игры MstarMusicList.tbl: «Название - Исполнитель» по коду (a4f_2303) или MusicID."""

    def __init__(self):
        self.by_evt, self.by_id, self.tried = {}, {}, None
        self.info_evt, self.info_id = {}, {}        # код / MusicID -> (BPM, длина в секундах)
        self.id_by_evt, self.added = {}, {}         # код -> MusicID; MusicID -> дата добавления (202610192000)
        self.small_updates = set()                  # даты, когда добавили немного песен (а не перезалили весь список)
        self.events, self.events_tried = [], None   # (MusicID, начало, конец) песен ивента из PrjNEvent.tbl

    def _load(self):
        path = table_path("MstarMusicList")
        stamp = _stamp(path)
        if stamp == self.tried:
            return
        self.tried = stamp
        self.by_evt, self.by_id = {}, {}
        self.info_evt, self.info_id = {}, {}
        self.id_by_evt, self.added, self.small_updates = {}, {}, set()
        con = open_tbl(path) if path else None
        if not con:
            if path:
                print(f"Не удалось прочитать список песен игры: {path}")
            return
        try:
            for music_id, title, singer, evt in con.execute("SELECT ID, Title, Singer, evtFile FROM MusicList"):
                title, singer = (title or "").strip(), (singer or "").strip()
                if not title:
                    continue
                name = f"{title} - {singer}" if singer else title
                self.by_id[str(music_id)] = name
                if evt:
                    self.by_evt.setdefault(evt.strip().lower(), name)
        except Exception:
            pass
        try:
            for music_id, evt, tempo, length in con.execute("SELECT ID, evtFile, Tempo, Length FROM MusicList"):
                info = (_num(tempo), _num(length))
                if not any(info):
                    continue
                self.info_id[str(music_id)] = info
                if evt:
                    self.info_evt.setdefault(evt.strip().lower(), info)
        except Exception:
            pass
        try:
            per_date = {}
            for music_id, evt, date in con.execute("SELECT ID, evtFile, UpdateDate FROM MusicList"):
                if evt:
                    self.id_by_evt.setdefault(evt.strip().lower(), str(music_id))
                d = _num(date)
                if d:
                    self.added[str(music_id)] = d
                    per_date[d] = per_date.get(d, 0) + 1
            self.small_updates = {d for d, n in per_date.items() if n <= 40}
        except Exception:
            pass
        finally:
            con.close()
        if self.by_id:
            print(f"Список песен игры: {len(self.by_id)} шт. ({path})")

    def name(self, evt, music_id=None):
        self._load()
        return self.by_evt.get((evt or "").lower()) or self.by_id.get(str(music_id or "")) or ""

    def info(self, evt, music_id=None):
        """(BPM, длина песни в секундах); 0 - если неизвестно."""
        self._load()
        return self.info_evt.get((evt or "").lower()) or self.info_id.get(str(music_id or "")) or (0, 0)

    def _load_events(self):
        path = table_path("PrjNEvent")
        stamp = _stamp(path)
        if stamp == self.events_tried:
            return
        self.events_tried, self.events = stamp, []
        con = open_tbl(path) if path else None
        if not con:
            return
        try:
            self.events = [(str(m), _num(a), _num(b))
                           for m, a, b in con.execute("SELECT MusicID, MissionStart, MissionEnd FROM Music")]
        except Exception:
            pass
        finally:
            con.close()

    def badge(self, evt, music_id=None, now=None):
        """«Ивент», если песня сейчас в ивенте; «Новинка», если её добавили за последние 3 недели."""
        self._load()
        mid = str(music_id or "") or self.id_by_evt.get((evt or "").lower(), "")
        if not mid:
            return ""
        now = now or time.time()
        stamp = int(time.strftime("%Y%m%d%H%M", time.localtime(now)))
        self._load_events()
        if any(m == mid and a <= stamp < b for m, a, b in self.events):
            return "Ивент"
        added = self.added.get(mid, 0)
        if added in self.small_updates:
            fresh = int(time.strftime("%Y%m%d%H%M", time.localtime(now - 21 * 86400)))
            if fresh <= added <= stamp:
                return "Новинка"
        return ""


def _num(v):
    try:
        n = int(float(str(v).strip()))
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def _decode_text(chunk):
    for enc in ("utf-8", "cp949", "cp1252"):
        try:
            return chunk.decode(enc).strip()
        except UnicodeDecodeError:
            continue
    return ""


def parse_event_file(raw):
    """Читает файл песни e_<код>.upk из папки игры: (название, исполнитель, BPM) или None.
    Внутри записи вида [номер поля][0][длина][текст]: 2 - название, 3 - BPM, 7 - исполнитель."""
    base = raw.find(b"GE_DATA")
    if base < 0:
        return None

    def record(pos):
        if pos + 12 > len(raw):
            return None
        idx, zero, length = struct.unpack_from("<iii", raw, pos)
        if zero != 0 or not 0 <= length <= 200 or pos + 12 + length > len(raw):
            return None
        return idx, _decode_text(raw[pos + 12:pos + 12 + length]), pos + 12 + length

    for start in range(base, min(base + 300, len(raw) - 12)):
        first = record(start)
        if first and first[0] == 2 and first[1]:
            fields, pos = {}, start
            while True:
                rec = record(pos)
                if rec is None or rec[0] != len(fields) + 2:
                    break
                fields[rec[0]] = rec[1]
                pos = rec[2]
            if 3 in fields and re.fullmatch(r"\d+(?:[.,]\d+)?", fields[3]):
                return fields[2], fields.get(7, ""), fields[3]
    return None


_event_cache = {}


def event_song_name(evt):
    """«Название - Исполнитель» по коду песни из лога; пусто, если файл не найден."""
    evt = (evt or "").lower()
    if not evt or not GAME_DIR:
        return ""
    key = (GAME_DIR, evt)
    if key not in _event_cache:
        info = None
        path = os.path.join(normalize_game_folder(GAME_DIR), "NurienGame", "Content", "Music", f"e_{evt}.upk")
        try:
            with open(path, "rb") as f:
                info = parse_event_file(f.read())
        except OSError:
            pass
        _event_cache[key] = info
    info = _event_cache[key]
    if not info:
        return ""
    title, artist, _bpm = info
    # Если в файле название хранится знаками «?» (тайские, корейские буквы не сохранились), такую часть не показываем
    if _mostly_q(title):
        title = ""
    if _mostly_q(artist):
        artist = ""
    if title and artist:
        return f"{title} - {artist}"
    return title or artist or ""


def _mostly_q(text):
    """True, если в тексте почти одни знаки «?» (потерянные буквы): показывать такое в Discord нельзя."""
    t = [c for c in (text or "") if c.isalnum() or c == "?"]
    return bool(t) and t.count("?") >= max(2, (len(t) + 1) // 2)


class SongStore(NameStore):
    """songs.json: названия песен. Игра пишет в лог только код песни (например a1d_0002)."""

    def __init__(self):
        super().__init__("songs.json")
        self.db = GameMusic()

    def name(self, evt, music_id=None):
        for key in (evt, music_id):            # свои названия из songs.json важнее
            found = self.get(key)
            if found and not _mostly_q(found):
                return found
        # Дальше: таблица игры MstarMusicList.tbl (по коду или MusicID) -> встроенные названия -> файл песни.
        # Файл песни - последний вариант: у c_-песен там часто чужое название («Lady Marmalade»).
        name = (self.db.name(evt, music_id) or SONG_NAMES_LOWER.get((evt or "").lower())
                or event_song_name(evt))
        return "" if _mostly_q(name) else name

    def info(self, evt, music_id=None):
        return self.db.info(evt, music_id)

    def badge(self, evt, music_id=None):
        try:
            return self.db.badge(evt, music_id)
        except Exception:
            return ""


# ---------------------- состояние игры по логу ----------------------
class Session:
    def __init__(self, start):
        self.reset(start)

    def reset(self, start):
        self.screen = "LOGIN"
        self.players = None
        self.map_key = None
        self.mode = None
        self.music_id = None
        self.evt = None
        self.since = start                      # когда начался текущий экран (время в комнате / в танце)
        self.dances = 0
        self.ready = {}                         # ник -> готов ли в комнате ожидания
        self.me = None                          # ваш ник (первый, кто появился в логе)
        self.here = set()                       # кто сейчас рядом на этом экране
        self.play_at = None                     # когда песня реально началась (после загрузки сцены)
        self.difficulty = 0                     # сложность песни (звёзды)
        self.turns = 0                          # тактов в песне
        self.room_count = 0                     # игроков в комнате по ответу сервера
        self.channel = None                     # номер канала (20101)
        self.owner = ""                         # хозяин комнаты ожидания

    def _set_screen(self, new, now, events):
        self.screen, self.since = new, now
        self.here = set()
        if new == "MS_WTRoom":
            self.ready = {}                      # при входе в комнату игра заново перечисляет, кто готов
        if new not in ("MS_Stage", "MS_WTRoom", "RESULT"):
            self.dances = 0                      # вышел из комнаты ожидания / со сцены: серия танцев закончилась
        if new == "MS_Stage":
            self.dances += 1
            self.play_at = None
            events.append(("dance", self.evt or self.music_id))
        if new == "MS_WTRoom":
            self.difficulty = self.turns = 0     # сложность и такты игра пишет при загрузке сцены, иногда до её смены
        if new not in ("MS_WTRoom", "MS_Stage", "RESULT"):
            self.owner, self.room_count = "", 0

    def my_name(self):
        return (ACCT.get("nick") or self.me or "").strip().casefold()

    def my_ready(self):
        """True / False, если игра сообщила вашу готовность; None, если неизвестно."""
        me = self.my_name()
        for who, val in self.ready.items():
            if who.strip().casefold() == me:
                return val
        return None

    def feed(self, line):
        """Разбирает одну строку лога, возвращает список событий."""
        events = []
        now = time.time()
        if "FeGAME_READY_" in line:
            m = RE_READY.search(line)
            if m:
                self.ready[m.group(2)] = (m.group(1) == "ENABLED")
        m = RE_MAP.search(line)
        if m:
            self.map_key = norm_map(m.group(1))
            events.append(("map", self.map_key))
        m = RE_MUSIC.search(line)
        if m:
            self.music_id = m.group(1)
            self.evt = (m.group(2) or "").lower() or None
        m = RE_STARTMU.search(line)
        if m:
            self.players = int(m.group(1))
        m = RE_CHANGE.search(line)
        if m:
            self.mode = m.group(2)
            new = m.group(1)
            if new != self.screen or new == "MS_Stage":   # повторная смена карты на том же экране таймер не сбрасывает
                self._set_screen(new, now, events)
            if self.mode:
                events.append(("mode", self.mode))
        if RE_END.search(line) and self.screen != "RESULT":
            self._set_screen("RESULT", now, events)
        if self.screen == "MS_Stage" and RE_PLAY.search(line):
            self.play_at = now
        m = RE_DIFF.search(line)
        if m:
            self.difficulty = int(m.group(1))
        m = RE_TURNS.search(line)
        if m:
            self.turns = int(m.group(1))
        m = RE_ROOMACK.search(line)
        if m:
            self.room_count, self.channel = int(m.group(1)), m.group(2)
        m = RE_CHANNEL.search(line)
        if m:
            self.channel = m.group(1)
        m = RE_OWNER.search(line)
        if m:
            self.owner = (m.group(1) or m.group(2) or "").strip()
        m = RE_ADDUSER.search(line) or RE_NICK.search(line)
        if m:
            name = m.group(1).strip()
            if self.me is None:
                self.me = name
            elif name != self.me and name not in self.here:
                self.here.add(name)
        m = RE_REMOVED.search(line)
        if m:
            self.here.discard(m.group(1).strip())
            self.room_count = 0                 # ответ сервера устарел, дальше считаем сами
        return events


def plural(n, forms):
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


# ---------------------- приватный режим ----------------------
PRIVACY_FILE = "privacy.json"
_privacy = {}


def privacy_load():
    data = _read_json(os.path.join(BASE, PRIVACY_FILE), {})
    _privacy.clear()
    if isinstance(data, dict):
        _privacy.update({k: bool(v) for k, v in data.items()})


def privacy_get(key):
    return bool(_privacy.get(key))


def privacy_set(key, value):
    _privacy[key] = bool(value)
    _write_json(os.path.join(BASE, PRIVACY_FILE), dict(_privacy))


SCREEN_KIND = {"MS_Home": "Home", "MS_Stage": "Stage", "MS_PetLounge": "Lounge",
               "MS_WTRoom": "Waiting Room", "MS_Mypage": "My Page"}


def short_place(place, screen):
    """«Home · Hall Night» на экране «Дома» -> «Hall Night»: тип места уже понятен из первой строки."""
    kind = SCREEN_KIND.get(screen)
    if not kind or not place:
        return place
    if place == kind:
        return ""
    if place.startswith(kind + " · "):
        return place[len(kind) + 3:]
    return place


CHANNELS = GameChannels()


def room_owner_text(st):
    """«своя комната» / «комната <ник>» / пусто."""
    if not st.owner:
        return ""
    if st.owner.casefold() == st.my_name():
        return "своя комната"
    return f"комната {st.owner}"


def build_payload(st, proc_start, maps, songs):
    full_place = maps.name(st.map_key) if st.map_key else ""
    place = short_place(full_place, st.screen)
    mode = mode_name(st.mode)
    details = STATE_TEXT.get(st.screen, "В игре")
    if st.screen == "MS_WTRoom":
        rd = st.my_ready()
        if rd is not None:
            details += " · Готов" if rd else " · Не готов"
    start = int(st.since)                       # таймер = время на текущем экране: в комнате, в танце и т.д.
    parts = []

    if st.screen in ("MS_Stage", "RESULT"):
        song = songs.name(st.evt, st.music_id)
        if song:
            details += f": {song}"

    party = None
    if st.screen == "MS_Stage":
        start = int(st.play_at or st.since)         # таймер вверх от старта песни (пока грузится - от загрузки)
        badge = songs.badge(st.evt, st.music_id)
        parts.append(badge)
        if st.players == 1:
            parts.append("Соло")
        elif st.players:
            party = st.players
        parts.append(mode)                       # место видно в подсказке к картинке
    elif st.screen == "RESULT":
        parts.append(mode)                       # место видно в подсказке к картинке
    elif st.screen == "MS_WTRoom":
        # вторая строка короткая (режим и счётчик), иначе Discord её обрезает; канал, хозяин и танцы - в подсказке
        parts.append(mode)
        party = max(len(st.here) + 1, st.room_count)
    else:
        parts.append(place)
        if st.dances:
            parts.append(f"танцев за сессию: {st.dances}")

    large = large_text = None
    if ICONS_ON:
        large = ((maps.icon(st.map_key) or game_icon(st.map_key)) if st.map_key else "") or SCREEN_ICONS.get(st.screen)
        large_text = full_place or STATE_TEXT.get(st.screen)
        if large_text and st.screen in ("MS_Stage", "RESULT"):
            extra = [("★" * st.difficulty if st.difficulty <= 5 else f"★{st.difficulty}") if st.difficulty else ""]
            large_text = " · ".join([large_text] + [e for e in extra if e])
        if large_text and st.screen == "MS_WTRoom":
            extra = [CHANNELS.name(st.channel), room_owner_text(st), f"танцев: {st.dances}" if st.dances else ""]
            large_text = " · ".join([large_text] + [e for e in extra if e])
    who = nick_level_text()
    if who and st.screen != "LOGIN":
        details = who                            # первая строка - ник и уровень (вместо комнаты, готовности и песни)
    small = small_text = None
    if ICONS_ON and large and st.screen in ("MS_Stage", "MS_WTRoom", "RESULT"):
        small = mode_icon(st.mode) or None
        if small:
            small_text = mode or small.rsplit("_", 1)[-1][:-4].capitalize()   # без названия режима: «Dance»

    state = " · ".join(p for p in parts if p) or None
    if st.screen in ("MS_Mypage", "MS_Home", "MS_PetLounge") and details == who:
        state = None                             # дом и лаундж - одной строкой (ник и уровень); название дома - в подсказке к картинке
    if party and not state:                      # без второй строки Discord не покажет счётчик игроков
        state = small_text or "В комнате"
    payload = {"details": details[:128], "state": state[:128] if state else None,
               "large_image": large, "large_text": large_text[:128] if large_text else None,
               "small_image": small, "small_text": small_text[:128] if small_text else None}
    payload["start"] = start
    if party and state:                          # Discord показывает «(2 из 6)» после второй строки
        payload["party_size"] = [party, max(party, ROOM_MAX)]
    return {k: v for k, v in payload.items() if v is not None}


# ---------------------- поиск игры и чтение лога ----------------------
def game_root_of(exe):
    """Корень игры: поднимаемся от exe вверх (до 5 уровней) и ищем папку, в которой лежит NurienGame."""
    d = os.path.dirname(exe)
    for _ in range(5):
        if not d:
            break
        try:
            if os.path.isdir(os.path.join(d, "NurienGame")):
                return d
        except Exception:
            pass
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def find_game():
    """Возвращает (процесс, корень игры) или (None, None).
    Сначала ищем по папке из настроек (если она верная), иначе находим игру по запущенному процессу сами."""
    base = normalize_game_folder(GAME_DIR) if GAME_DIR else ""
    prefix = os.path.normcase(base) + os.sep if base and is_game_folder(base) else None
    auto = None
    for p in psutil.process_iter(["exe"]):
        exe = p.info["exe"] or ""
        if not exe:
            continue
        if prefix and os.path.normcase(exe).startswith(prefix):
            return p, base
        if auto is None and os.path.normcase(exe).endswith(".exe"):
            low = os.path.normcase(exe)
            if "binaries" in low or "mstar" in low:
                root = game_root_of(exe)
                if root:
                    auto = (p, root)
    return auto if auto else (None, None)


def log_path_for(root):
    return LOG_PATH or os.path.join(root, "NurienGame", "Logs", "Launch.log")


class LogReader:
    def __init__(self):
        self.path = ""
        self.reset()

    def reset(self):
        self.pos = 0
        self.buf = b""

    def read_lines(self, not_older_than):
        """Возвращает (новые строки, начался_ли_новый_лог)."""
        try:
            if os.path.getmtime(self.path) < not_older_than:
                return [], False  # это ещё лог прошлого запуска
            size = os.path.getsize(self.path)
            restarted = size < self.pos
            if restarted:
                self.reset()
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
                self.pos = f.tell()
        except OSError:
            return [], False

        self.buf += data
        parts = self.buf.split(b"\n")
        self.buf = parts.pop()  # неполная последняя строка ждёт продолжения
        return [p.decode("utf-8", errors="replace") for p in parts], restarted


# ---------------------- ваш ник в игре ----------------------
ACCT = {"nick": ""}                          # ник из лога игры: по нему узнаём вашу готовность в комнате
ACCT_FILE = "account.json"                   # последний ник: показываем его сразу после запуска, пока лог ещё не прочитан


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        pass


# ---------------------- установка .exe в один клик (только Windows) ----------------------
def msgbox(text, flags=0x40):
    """0x40 - информация, 0x24 - вопрос Да/Нет, 0x10 - ошибка. Возвращает 6 при «Да»."""
    try:
        return ctypes.windll.user32.MessageBoxW(0, text, "Club MStar Presence", flags)
    except Exception:
        print(text)
        return 0


_mutex_handle = None


def acquire_single_instance():
    global _mutex_handle
    _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\ClubMStarPresenceMutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # 183 = уже запущено


def installed_exe_path():
    return os.path.join(INSTALL_DIR, EXE_NAME)


def other_instances():
    """Другие запущенные копии установленной программы (кроме нас и нашего загрузчика)."""
    mine = {os.getpid(), os.getppid()}
    target = os.path.normcase(installed_exe_path())
    found = []
    for p in psutil.process_iter(["exe"]):
        try:
            if p.pid not in mine and os.path.normcase(p.info["exe"] or "") == target:
                found.append(p)
        except psutil.Error:
            pass
    return found


def kill_others():
    procs = other_instances()
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=3)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(target):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{target}" --background')


def remove_autostart():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, APP_NAME)
    except OSError:
        pass


def desktop_dir():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])
    except Exception:
        return os.path.join(os.path.expanduser("~"), "Desktop")


APP_SHORTCUT = "Club MStar Presence.lnk"


def start_menu_dir():
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                        "Microsoft", "Windows", "Start Menu", "Programs")


def make_app_shortcut(folder, target):
    """Ярлык запуска программы (если она закрыта в трее - запускается заново, второй копии не будет)."""
    os.makedirs(folder, exist_ok=True)
    lnk = os.path.join(folder, APP_SHORTCUT)
    def q(v):
        return str(v).replace("'", "''")
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "$s.TargetPath='%s';$s.Arguments='--background';$s.WorkingDirectory='%s';"
          "$s.IconLocation='%s,0';$s.Description='Club MStar Presence';$s.Save()"
          % (q(lnk), q(target), q(os.path.dirname(target)), q(target)))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
                   creationflags=0x08000000, timeout=30, check=True)


def remove_app_shortcuts():
    for folder in (desktop_dir(), start_menu_dir()):
        try:
            os.remove(os.path.join(folder, APP_SHORTCUT))
        except OSError:
            pass


def remove_old_stats_shortcut():
    """Статистики больше нет: убираем её ярлык с рабочего стола, оставшийся от старых версий."""
    try:
        os.remove(os.path.join(desktop_dir(), OLD_STATS_SHORTCUT))
    except OSError:
        pass
    for name in OLD_STATS_FILES:                 # и файлы статистики в папке программы - они больше не читаются
        try:
            os.remove(os.path.join(INSTALL_DIR, name))
        except OSError:
            pass


def spawn_background(target):
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_PROCESS_GROUP | NO_WINDOW
    subprocess.Popen([target, "--background"], creationflags=flags, close_fds=True)


def pick_folder(title, initial=None):
    """Окно выбора папки Windows. Возвращает путь или None, если нажали «Отмена»."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    options = {"parent": root, "title": title, "mustexist": True}
    if initial and os.path.isdir(initial):
        options["initialdir"] = initial
    try:
        path = filedialog.askdirectory(**options)
    finally:
        root.destroy()
    return path or None


def detect_game_folder():
    """Ищет папку игры: сначала по запущенному процессу, потом по привычным местам на дисках."""
    for p in psutil.process_iter(["exe"]):
        exe = p.info["exe"] or ""
        root = game_root_of(exe) if exe else None
        if root:
            return root
    try:
        drives = [d.mountpoint for d in psutil.disk_partitions(all=False) if "cdrom" not in (d.opts or "").lower()]
    except Exception:
        drives = []
    names = ["MStar", "Club MStar", "ClubMStar", os.path.join("Games", "MStar"),
             os.path.join("Games", "Club MStar"), os.path.join("Games", "ClubMStar")]
    for drive in drives:
        for name in names:
            candidate = os.path.join(drive, name)
            if is_game_folder(candidate):
                return os.path.normpath(candidate)
    return None


def choose_game_folder():
    """Диалоги выбора папки игры. Возвращает путь или None (если отказались / не нашли)."""
    try:
        found = detect_game_folder()
    except Exception:
        found = None
    if found and msgbox(f"Найдена игра Club MStar:\n\n{found}\n\nИспользовать эту папку?", 0x24) == 6:
        return found
    msgbox("Сейчас откроется окно выбора папки.\n\n"
           "Выберите папку игры - ту, где лежат папки Binaries и NurienGame (например D:\\MStar).")
    initial = found or GAME_DIR or None
    while True:
        try:
            path = pick_folder("Папка игры Club MStar", initial)
        except Exception as e:
            print(f"Не удалось открыть окно выбора папки: {e}")
            msgbox("Не удалось открыть окно выбора папки.\n\n"
                   "Укажите путь вручную: значок в трее -> «Настройки», строка game_folder.", 0x10)
            return None
        if not path:
            return None
        path = normalize_game_folder(path)
        if is_game_folder(path):
            return path
        if msgbox("В выбранной папке нет папки NurienGame, это не похоже на папку игры.\n\n"
                  "Выбрать другую?", 0x24) != 6:
            return None
        initial = path


def pick_folder_cli():
    """Запускается из трея (--pick-folder): выбрать папку игры и сохранить в config.ini."""
    chosen = choose_game_folder()
    if chosen and save_config_value("game_folder", chosen):
        msgbox(f"Папка игры сохранена:\n{chosen}\n\nПрограмма подхватит её сама, перезапуск не нужен.")


def game_nick(since=None):
    """Ваш ник в игре из Launch.log: игра пишет его в строке AddUser сразу после AddMyPawn (берём последний).
    since - время запуска игры: если лог старше, он остался от прошлого запуска и не подходит."""
    try:
        root = normalize_game_folder(GAME_DIR) if GAME_DIR else ""
        if not root:
            _p, root = find_game()
        if not root:
            return ""
        path = log_path_for(root)
        if since and os.path.getmtime(path) < since - 5:
            return ""
        with open(path, "rb") as f:
            data = f.read(12000000)
    except Exception:
        return ""
    found, armed = "", 0
    for raw in data.split(b"\n"):
        if b"AddMyPawn PawnLocation" in raw:
            armed = 4
            continue
        if armed:
            armed -= 1
            m = RE_ADDUSER.search(raw.decode("utf-8", errors="replace"))
            if m:
                name = m.group(1).strip()
                if 2 <= len(name) <= 24:
                    found = name
                armed = 0
    return found


# ---------------------- уровень из памяти игры ----------------------
# Игра не пишет уровень в лог, но держит в памяти запись: номер аккаунта (int64), ник (FString), уровень, опыт...
# Номер аккаунта берём из NurienUserConfig.ini (PrevUserGid). Память только читаем.
# Всю память просматриваем один раз (несколько секунд), дальше раз в 10 секунд перечитываем 48 байт по найденному адресу.
LEVEL = {"value": 0, "busy": False, "pid": None, "addrs": [], "polled": 0.0, "scanned": 0.0}
LEVEL_POLL = 10                                    # как часто перечитывать уровень по известному адресу, сек
LEVEL_RESCAN = 300                                 # не чаще, чем раз в 5 минут, искать запись заново


def account_gid():
    root = normalize_game_folder(GAME_DIR) if GAME_DIR else ""
    if not root:
        return 0
    try:
        with open(os.path.join(root, "NurienGame", "Config", "NurienUserConfig.ini"), encoding="utf-8", errors="replace") as f:
            m = re.search(r"^\s*PrevUserGid\s*=\s*(\d+)", f.read(), re.M)
        return int(m.group(1)) if m else 0
    except OSError:
        return 0


class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", ctypes.c_ulong), ("PartitionId", ctypes.c_ushort), ("RegionSize", ctypes.c_size_t),
                ("State", ctypes.c_ulong), ("Protect", ctypes.c_ulong), ("Type", ctypes.c_ulong)]


class GameMemory:
    """Чтение памяти процесса игры (только чтение)."""

    def __init__(self, pid):
        self.k32 = k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.VirtualQueryEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_MBI), ctypes.c_size_t]
        k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                          ctypes.POINTER(ctypes.c_size_t)]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.h = k32.OpenProcess(0x0410, False, pid)   # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.h:
            self.k32.CloseHandle(self.h)

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        if self.h and self.k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got)):
            return buf.raw[:got.value]
        return b""

    def regions(self):
        addr, mbi = 0, _MBI()
        while addr < 0x7FFFFFFF0000 and self.k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi),
                                                                ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            addr = base + size
            if mbi.State == 0x1000 and mbi.Protect & 0x66 and not mbi.Protect & 0x100 and mbi.Type != 0x1000000:
                yield base, size                         # только выделенная, читаемая, не охранная и не код

    def level_at(self, data, gid, want, psize):
        """Уровень из записи [gid int64][ник FString: указатель, длина, ёмкость][уровень][опыт]...[год];
        psize - размер указателя: 4 в 32-битной игре (Nurien.exe), 8 в 64-битной (Nurien_x64.exe). 0 - запись не та."""
        if len(data) < 80:
            return 0
        if struct.unpack_from("<Q", data, 0)[0] != gid:
            return 0
        ptr = struct.unpack_from("<I" if psize == 4 else "<Q", data, 8)[0]
        ln, ln2, lvl = struct.unpack_from("<3i", data, 8 + psize)
        if not (1 < ln <= ln2 < 40 and 1 <= lvl <= 999 and ptr):
            return 0
        tail = struct.unpack_from("<12i", data, 20 + psize)        # после уровня: опыт ... дата создания
        if not any(2000 <= y <= 2100 for y in tail):
            return 0
        name = self.read(ptr, ln * 2)[:-2].decode("utf-16-le", "replace")
        return lvl if name.strip().casefold() == want else 0

    def scan_level(self, gid, nick):
        """Ищет записи по всей памяти: (уровень, [адреса])."""
        want = nick.strip().casefold()
        pat = struct.pack("<II", gid & 0xFFFFFFFF, gid >> 32)
        found, chunk = {}, 16 * 1024 * 1024
        if not self.h:
            raise OSError(f"нет доступа к процессу игры (ошибка Windows {ctypes.get_last_error()})")
        for base, size in self.regions():
            for off in range(0, size, chunk):
                data = self.read(base + off, min(chunk + 96, size - off))
                i = data.find(pat)
                while i >= 0:
                    if i % 4 == 0:
                        for psize in (4, 8):
                            lvl = self.level_at(data[i:i + 80], gid, want, psize)
                            if lvl:
                                found.setdefault(lvl, []).append((base + off + i, psize))
                                break
                    i = data.find(pat, i + 1)
        if not found:
            return 0, []
        # копий записи несколько, и после повышения уровня часть остаётся со старым числом;
        # уровень не уменьшается, поэтому верный - самый большой. Следим за всеми копиями.
        return max(found), [a for addrs in found.values() for a in addrs]

    def poll_level(self, addrs, gid, nick):
        """Перечитывает уровень по всем известным адресам, берёт самый большой; 0, если записей там уже нет."""
        want = nick.strip().casefold()
        return max((self.level_at(self.read(a, 80), gid, want, psize) for a, psize in addrs), default=0)


LEVELS_FILE = "levels.json"                      # последний известный уровень по нику: показываем сразу после запуска


def cached_level(nick):
    try:
        return int(_read_json(os.path.join(BASE, LEVELS_FILE), {}).get(nick.strip().casefold(), 0))
    except (TypeError, ValueError, AttributeError):
        return 0


def _set_level(nick, lvl):
    if lvl != LEVEL["value"]:
        print(f"Уровень персонажа: {lvl}")
    LEVEL["value"] = lvl
    if lvl != cached_level(nick):
        data = _read_json(os.path.join(BASE, LEVELS_FILE), {})
        data = data if isinstance(data, dict) else {}
        data[nick.strip().casefold()] = lvl
        _write_json(os.path.join(BASE, LEVELS_FILE), data)


def game_process_pid(proc):
    """PID самой игры (Nurien.exe / Nurien_x64.exe): find_game может вернуть другой процесс из папки игры."""
    try:
        if proc.name().lower().startswith("nurien"):
            return proc.pid
    except psutil.Error:
        pass
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower().startswith("nurien"):
            return p.pid
    return None


def update_level(pid, nick):
    """Вызывается из главного цикла: дешёвая проверка по адресу, полный поиск - только если адреса нет."""
    if LEVEL["busy"] or os.name != "nt" or not (pid and nick):
        return
    now = time.time()
    if LEVEL["pid"] != pid:                      # игру перезапустили: старые адреса недействительны
        LEVEL.update(pid=pid, addrs=[], value=0, scanned=0.0)
    if LEVEL["addrs"]:
        if now - LEVEL["polled"] < LEVEL_POLL and now - LEVEL["scanned"] < LEVEL_RESCAN:
            return
        LEVEL["polled"] = now
        try:
            with GameMemory(pid) as mem:
                lvl = mem.poll_level(LEVEL["addrs"], account_gid(), nick)
        except Exception:
            lvl = 0
        if lvl:
            if lvl != LEVEL["value"]:
                _set_level(nick, lvl)
            if now - LEVEL["scanned"] < LEVEL_RESCAN:
                return                           # раз в 5 минут всё равно ищем заново: после нового уровня могла появиться новая копия
        else:
            LEVEL["addrs"] = []                  # запись переехала - поищем заново
    if now - LEVEL["scanned"] < LEVEL_RESCAN:
        return
    LEVEL["busy"], LEVEL["scanned"] = True, now

    def work():
        try:
            gid = account_gid()
            if not gid:
                print("Уровень: не найден номер аккаунта (PrevUserGid в NurienGame/Config/NurienUserConfig.ini)")
                return
            with GameMemory(pid) as mem:
                lvl, addrs = mem.scan_level(gid, nick)
            if lvl:
                LEVEL["addrs"], LEVEL["polled"] = addrs, time.time()
                _set_level(nick, lvl)
            else:
                print(f"Уровень: запись не найдена в памяти игры (процесс {pid}, аккаунт {gid}, ник {nick})")
        except Exception as e:
            print(f"Не удалось прочитать уровень: {e}")
        finally:
            LEVEL["busy"] = False

    threading.Thread(target=work, daemon=True).start()


def nick_level_text():
    if privacy_get("hide_nick"):
        return ""
    nick = (ACCT.get("nick") or "").strip()
    lvl = LEVEL["value"] or (cached_level(nick) if nick else 0)
    if nick and lvl:
        return f"{nick} lv.{lvl}"
    return nick


# ---------------------- обновление программы ----------------------
def _ver(text):
    """'v1.2.3' -> (1, 2, 3) для сравнения версий."""
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:4]) or (0,)


def _our_url(url):
    """Ссылка ведёт на один из наших сайтов."""
    return any(url.startswith(site) for site in UPDATE_SITES)


def _mirrors(url):
    """Тот же файл на всех наших сайтах, в порядке UPDATE_SITES (Yandex первым)."""
    for site in UPDATE_SITES:
        if url.startswith(site):
            return [s + url[len(site):] for s in UPDATE_SITES]
    return [url]


def _fetch_latest_feed():
    """Версия и ссылка из файла version.json: пробуем сайты по очереди."""
    err = None
    for site in UPDATE_SITES:
        try:
            req = urllib.request.Request(site + "version.json",
                                         headers={"User-Agent": APP_NAME, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=12) as r:
                data = json.load(r)
            tag, url = str(data.get("version", "")), str(data.get("url", ""))
            if not tag or not _our_url(url):
                raise ValueError("в version.json нет версии или ссылки")
            return tag, url, str(data.get("notes") or "").strip()
        except Exception as e:
            err = e
    raise err


def fetch_latest():
    """(версия, ссылка на .exe, описание) самой свежей версии из version.json на сайте."""
    tag, url, notes = _fetch_latest_feed()
    if not tag or not url:
        raise RuntimeError("нет данных о версии")
    return tag, url, notes


def download_update(url):
    """Скачивает новый .exe рядом с установленным. Берём только файл с нашего сайта."""
    if not _our_url(url):
        raise ValueError("ссылка не из наших источников")
    os.makedirs(INSTALL_DIR, exist_ok=True)
    part, final = os.path.join(INSTALL_DIR, "update.part"), os.path.join(INSTALL_DIR, "update.exe")
    err = None
    for src in _mirrors(url):                      # если один сайт недоступен, берём с другого
        try:
            req = urllib.request.Request(src, headers={"User-Agent": APP_NAME})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f)
            with open(part, "rb") as f:
                head = f.read(2)
            if head != b"MZ" or os.path.getsize(part) < 1_000_000:
                raise ValueError("скачанный файл не похож на программу")
            os.replace(part, final)
            return final
        except Exception as e:
            err = e
            try:
                os.remove(part)
            except OSError:
                pass
    raise err


def _update_state_path():
    return os.path.join(BASE, "update.json")


def _read_skipped():
    try:
        with open(_update_state_path(), encoding="utf-8") as f:
            return str(json.load(f).get("skipped", ""))
    except (OSError, ValueError, AttributeError):
        return ""


def _write_skipped(tag):
    try:
        with open(_update_state_path(), "w", encoding="utf-8") as f:
            json.dump({"skipped": tag}, f)
    except OSError:
        pass


def check_for_update(manual=False):
    """Проверяет обновление и, если человек согласен, запускает установку. True = программе нужно закрыться."""
    if not (FROZEN and UPDATE_FEED):
        if manual:
            msgbox("Проверка обновлений выключена в этой сборке.", 0x10)
        return False
    try:
        tag, url, notes = fetch_latest()
    except Exception as e:
        print(f"Не удалось проверить обновления: {e}")
        if manual:
            msgbox("Не удалось проверить обновления. Проверьте интернет и попробуйте позже.\n\n"
                   "Свежий установщик можно скачать вручную:\n"
                   f"{UPDATE_FILES}\n\n"
                   f"Причина: {str(e)[:180]}", 0x10)
        return False
    if _ver(tag) <= _ver(APP_VERSION):
        if manual:
            msgbox(f"У вас последняя версия ({APP_VERSION}).")
        return False
    if not url:
        return False
    auto = (not manual) and not privacy_get("no_auto_update")
    if auto:                                        # тихое обновление, пока игра закрыта
        try:
            proc, _root = find_game()
        except Exception:
            proc = None
        if proc is not None:
            return False                            # игра запущена: попробуем позже
        try:
            new_exe = download_update(url)
        except Exception as e:
            print(f"Не удалось скачать обновление: {e}")
            return False
        print(f"Обновление до {tag}: перезапуск")
        subprocess.Popen([new_exe, "--apply-update", str(os.getpid()), installed_exe_path()],
                         close_fds=True, creationflags=0x00000008 | 0x00000200)
        return True
    if not manual and _read_skipped() == tag:
        return False
    text = f"Доступна новая версия Club MStar Presence: {tag} (у вас {APP_VERSION})."
    if notes:
        text += "\n\nЧто нового:\n" + notes[:500]
    if msgbox(text + "\n\nОбновить сейчас? Программа перезапустится сама.", 0x24) != 6:
        _write_skipped(tag)
        return False
    try:
        new_exe = download_update(url)
    except Exception as e:
        print(f"Не удалось скачать обновление: {e}")
        msgbox("Не удалось скачать обновление. Попробуйте позже.", 0x10)
        return False
    subprocess.Popen([new_exe, "--apply-update", str(os.getpid()), installed_exe_path()],
                     close_fds=True, creationflags=0x00000008 | 0x00000200)
    return True


def apply_update_cli(pid, target):
    """Запускается из скачанного update.exe: ждёт, пока старая копия закроется, подменяет её и запускает."""
    for _ in range(60):
        if not psutil.pid_exists(pid):
            break
        time.sleep(0.5)
    for _ in range(40):
        try:
            shutil.copy2(sys.executable, target)
            break
        except OSError:
            time.sleep(0.5)
    else:
        return False
    spawn_background(target)
    return True


def install():
    os.makedirs(INSTALL_DIR, exist_ok=True)
    load_config()
    if not is_game_folder(GAME_DIR):               # при обновлении уже выбранную папку не трогаем
        try:
            found = detect_game_folder()               # ищем сами, без вопросов
        except Exception:
            found = None
        if found:
            save_config_value("game_folder", found)
    folder = GAME_DIR if is_game_folder(GAME_DIR) else ""
    target = installed_exe_path()
    kill_others()                                  # если уже стоит старая версия
    shutil.copy2(sys.executable, target)
    set_autostart(target)
    remove_old_stats_shortcut()
    made = []
    if msgbox("Добавить ярлык программы на рабочий стол?\n\n"
              "Он пригодится, если программа случайно закроется: двойной клик запустит её снова.", 0x24) == 6:
        try:
            make_app_shortcut(desktop_dir(), target)
            made.append("рабочий стол")
        except Exception as e:
            print(f"Не удалось создать ярлык на рабочем столе: {e}")
    if msgbox("Добавить программу в меню «Пуск»?", 0x24) == 6:
        try:
            make_app_shortcut(start_menu_dir(), target)
            made.append("меню «Пуск»")
        except Exception as e:
            print(f"Не удалось создать ярлык в меню Пуск: {e}")
    spawn_background(target)
    if folder:
        folder_line = f"Папка игры: {folder}\n\n"
    else:
        folder_line = ("Папку игры программа найдёт сама, когда вы запустите игру.\n"
                       "Если не получится, указать её можно в трее: «Указать папку игры».\n\n")
    msgbox("Готово!\n\n" + folder_line +
           "Программа будет сама запускаться вместе с Windows.\n" +
           (("Ярлык добавлен: " + ", ".join(made) + ".\n") if made else "") +
           "Статус в Discord появится, когда вы запустите игру (Discord должен быть открыт).\n\n"
           "Значок программы живёт в трее возле часов: там настройки и выход.\n"
           "Чтобы удалить программу, запустите этот файл ещё раз.")


def uninstall():
    kill_others()
    remove_autostart()
    remove_app_shortcuts()
    remove_old_stats_shortcut()
    target = installed_exe_path()
    subprocess.Popen(f'cmd /c ping -n 3 127.0.0.1 >nul & del /f /q "{target}"',
                     shell=True, creationflags=0x00000008 | 0x08000000, close_fds=True)
    msgbox("Программа удалена.\n\nНастройки остались в папке:\n" + INSTALL_DIR)


def setup_logging():
    """В .exe нет окна консоли, поэтому сообщения пишем в presence.log (для поиска проблем)."""
    path = os.path.join(BASE, "presence.log")
    try:
        if os.path.getsize(path) > 1_000_000:
            os.remove(path)
    except OSError:
        pass
    try:
        sys.stdout = sys.stderr = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        pass


# ---------------------- главный цикл ----------------------
def main(stop):
    asyncio.set_event_loop(asyncio.new_event_loop())   # pypresence работает в отдельном потоке
    threading.Thread(target=shots_worker, args=(stop,), daemon=True).start()   # большие скриншоты BMP -> PNG
    reader = LogReader()
    maps = MapStore()
    songs = SongStore()
    remove_old_stats_shortcut()
    acct_checked, acct_prev_screen, acct_try = False, "LOGIN", 0.0
    saved_nick = str(_read_json(os.path.join(BASE, ACCT_FILE), {}).get("nick") or "").strip()
    ACCT["nick"] = ACCT["nick"] or saved_nick    # без этого первый статус после запуска - «Дома / Дом Иглу» без ника
    rpc = None
    last_payload = None
    hidden = False
    privacy_load()
    sent_times = []                              # когда отправляли статус: не больше RATE_MAX за RATE_WINDOW секунд
    last_text = None
    level_screen = None
    game_pid = None
    warned = set()
    st = Session(time.time())

    while not stop.is_set():
        try:
            load_config()
            if GAME_DIR and GAME_DIR not in warned and not is_game_folder(GAME_DIR):
                warned.add(GAME_DIR)
                print(f"Папка игры из настроек не найдена: {GAME_DIR}")
            buttons = ([{"label": BUTTON_LABEL[:32], "url": BUTTON_URL}, SITE_BUTTON]   # своя кнопка вместо «Скачать игру»
                       if BUTTON_LABEL and BUTTON_URL else DEFAULT_BUTTONS)
            if privacy_get("hide_buttons"):
                buttons = None
            proc, root = find_game()
            now = time.time()
            if proc is not None and root and not is_game_folder(GAME_DIR):
                try:                                    # нашли игру сами: запоминаем папку
                    if save_config_value("game_folder", root):
                        print(f"Папка игры найдена автоматически: {root}")
                except Exception as e:
                    print(f"Не удалось сохранить папку игры: {e}")

            if proc is None:
                if game_pid is not None:
                    print("Игра закрыта")
                if rpc is not None:
                    try:
                        rpc.clear()
                        rpc.close()
                    except Exception:
                        pass
                    rpc = None
                game_pid = None
                reader.reset()
                stop.wait(3)
                continue


            if proc.pid != game_pid:  # игра только что запущена
                game_pid = proc.pid
                acct_checked, acct_prev_screen = False, "LOGIN"
                reader.reset()
                st.reset(proc.create_time())
                last_payload = None

            if st.screen != acct_prev_screen:           # вышли с экрана входа: могли зайти под другим аккаунтом
                if acct_prev_screen == "LOGIN":
                    acct_checked = False
                acct_prev_screen = st.screen
            if not acct_checked and st.screen != "LOGIN" and now - acct_try > 4:
                acct_try = now
                gn = game_nick(proc.create_time())
                if gn:
                    acct_checked = True
                    if gn != ACCT["nick"]:
                        ACCT["nick"] = gn
                        print(f"Аккаунт в игре: {gn}")
                    if gn != saved_nick:
                        saved_nick = gn
                        _write_json(os.path.join(BASE, ACCT_FILE), {"nick": gn})

            if st.screen == "RESULT" and level_screen != "RESULT":
                # уровень растёт после танца: через 5 секунд на экране результатов ищем запись заново,
                # а не ждём плановый поиск раз в 5 минут (он тяжёлый, поэтому не во время танца)
                LEVEL["scanned"] = now - LEVEL_RESCAN + 5
            level_screen = st.screen

            if acct_checked and ACCT["nick"] and st.screen != "LOGIN" and not privacy_get("hide_nick"):
                update_level(game_process_pid(proc), ACCT["nick"])    # уровень всегда актуален: перечитываем по известному адресу

            if rpc is None:
                try:
                    rpc = Presence(CLIENT_ID)
                    rpc.connect()
                    print("Подключено к Discord")
                except Exception as e:
                    print(f"Не удалось подключиться к Discord: {e}")
                    rpc = None
                    stop.wait(10)
                    continue

            lp = log_path_for(root)
            if lp != reader.path:                       # путь поменяли в config.ini
                reader.path = lp
                reader.reset()
            lines, restarted = reader.read_lines(proc.create_time() - 5)
            if restarted:
                st.reset(proc.create_time())
                last_payload = None
            if lines:
                for line in lines:
                    for ev in st.feed(line):
                        kind = ev[0]
                        if kind == "map":
                            maps.remember(ev[1])
                        elif kind == "mode":
                            if not mode_name(ev[1]) and ev[1] not in warned and "ALL" not in ev[1]:
                                warned.add(ev[1])
                                print(f"Новый режим игры: {ev[1]} (впишите его в config.ini, раздел [modes])")
                        elif kind == "dance":            # в songs.json - только песни без названия в игре
                            if not songs.name(ev[1]) and songs.remember(ev[1]):
                                print(f"Новая песня: {ev[1]} (впишите название в songs.json)")

            if privacy_get("hide_status"):
                if not hidden:
                    hidden = True
                    last_payload = None
                    try:
                        rpc.clear()
                    except Exception:
                        rpc = None
                stop.wait(1)
                continue
            hidden = False

            payload = build_payload(st, proc.create_time(), maps, songs)

            payload_key = repr((sorted(payload.items()), buttons))
            now = time.time()
            sent_times = [t for t in sent_times if now - t < RATE_WINDOW]
            if payload_key != last_payload and len(sent_times) < RATE_MAX:
                try:
                    rpc.update(buttons=buttons, **payload)
                    last_payload = payload_key
                    sent_times.append(now)
                    text = f"Статус: {payload.get('details')} / {payload.get('state')}"
                    if text != last_text:            # если поменялся только таймер, в лог не пишем
                        print(text)
                        last_text = text
                except Exception as e:
                    print(f"Ошибка обновления статуса: {e}")
                    rpc = None

            stop.wait(1)

        except Exception:
            import traceback
            err = traceback.format_exc()
            print(err)
            try:
                with open(os.path.join(BASE, "presence_error.log"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + err + "\n")
            except OSError:
                pass
            rpc = None
            stop.wait(5)

    # выход: убрать статус
    if rpc is not None:
        try:
            rpc.clear()
            rpc.close()
        except Exception:
            pass


def documents_dir():
    """Папка «Документы» (может быть перенесена в OneDrive или на другой диск)."""
    buf = ctypes.create_unicode_buffer(260)
    try:
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:   # CSIDL_PERSONAL
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def convert_highres_shots(root=None):
    """Большие скриншоты движка (TILEDSHOT) пишутся в BMP по ~23 МБ в Binaries\\NurienGame\\ScreenShots.
    Переводим их в PNG рядом с обычными скриншотами игры (Документы\\NurienGame\\ScreenShots), BMP удаляем
    только после того, как PNG записан и открылся с тем же размером. Возвращает число переведённых файлов."""
    root = normalize_game_folder(root or GAME_DIR or "")
    if not is_game_folder(root):
        return 0
    from PIL import Image
    out_dir = os.path.join(documents_dir(), "NurienGame", "ScreenShots")
    done = 0
    for b in ("Binaries", "BinariesX64"):
        src = os.path.join(root, b, "NurienGame", "ScreenShots")
        try:
            names = [n for n in os.listdir(src) if n.lower().startswith("highres_screenshot") and n.lower().endswith(".bmp")]
        except OSError:
            continue
        for n in sorted(names):
            path = os.path.join(src, n)
            try:
                st1 = os.stat(path)
                if time.time() - st1.st_mtime < 3:         # игра ещё может дописывать файл
                    continue
                with Image.open(path) as im:
                    im.load()
                    size = im.size
                    img = im.convert("RGB")
                os.makedirs(out_dir, exist_ok=True)
                stamp = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(st1.st_mtime))
                dst = os.path.join(out_dir, f"HighRes_ {stamp}.png")
                k = 2
                while os.path.exists(dst):
                    dst = os.path.join(out_dir, f"HighRes_ {stamp} ({k}).png")
                    k += 1
                tmp = dst + ".tmp"
                img.save(tmp, "PNG", optimize=False, compress_level=6)
                with Image.open(tmp) as chk:
                    ok = chk.size == size
                if not ok:
                    os.remove(tmp)
                    continue
                os.replace(tmp, dst)
                os.utime(dst, (st1.st_atime, st1.st_mtime))  # дата снимка, а не конвертации
                os.remove(path)
                done += 1
                print(f"Скриншот сохранён в PNG: {dst}")
            except Exception as e:
                print(f"Не удалось перевести {n} в PNG: {e}")
    return done


def shots_worker(stop):
    root = ""
    while not stop.is_set():
        try:
            if not is_game_folder(normalize_game_folder(GAME_DIR or "")):
                found = find_game()[1]                   # папка не задана в настройках - берём у запущенной игры
                root = found or root
            convert_highres_shots(root)
        except Exception as e:
            print(f"Ошибка конвертации скриншотов: {e}")
        stop.wait(5)


def run_app():
    """Фоновая работа: цикл статуса + значок в трее (если доступен pystray)."""
    stop = threading.Event()
    try:
        import pystray
        from PIL import Image
        image = Image.open(io.BytesIO(base64.b64decode(ICON_B64)))
    except Exception:
        main(stop)          # без трея: просто работаем
        return

    def on_folder(icon, item):
        try:
            os.startfile(BASE)
        except Exception:
            pass

    def advanced_menu():
        # расширенное меню включается файлом advanced.txt в папке данных (для автора)
        return os.path.exists(os.path.join(BASE, "advanced.txt"))

    def open_data_file(name):
        path = os.path.join(BASE, name)
        if not os.path.exists(path):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("{}")
            except OSError:
                return
        try:
            os.startfile(path)
        except Exception:
            pass

    def on_pick(icon, item):
        # окно выбора папки запускаем отдельным процессом: tkinter не любит чужие потоки
        cmd = [sys.executable, "--pick-folder"] if FROZEN else [sys.executable, os.path.abspath(__file__), "--pick-folder"]
        subprocess.Popen(cmd, close_fds=True)

    def privacy_toggle(key):
        def fn(icon, item):
            privacy_set(key, not privacy_get(key))
        return fn

    def on_settings(icon, item):
        load_config()                       # создаёт config.ini, если его ещё нет
        try:
            os.startfile(CONFIG_PATH)
        except Exception:
            pass

    def on_quit(icon, item):
        stop.set()
        icon.stop()

    def on_update(icon, item):
        def work():
            if check_for_update(manual=True):
                stop.set()
                icon.stop()
        threading.Thread(target=work, daemon=True).start()

    def updater(icon):
        if stop.wait(30):
            return
        while not stop.is_set():
            if check_for_update():
                stop.set()
                icon.stop()
                return
            if stop.wait(UPDATE_CHECK_MINUTES * 60):
                return

    icon = pystray.Icon(APP_NAME, image, "Club MStar Presence", pystray.Menu(
        pystray.MenuItem("Скрыть мой статус в Discord", privacy_toggle("hide_status"), checked=lambda item: privacy_get("hide_status")),
        pystray.MenuItem("Обновлять программу автоматически", privacy_toggle("no_auto_update"), checked=lambda item: not privacy_get("no_auto_update")),
        pystray.MenuItem("Не показывать кнопки в статусе", privacy_toggle("hide_buttons"), checked=lambda item: privacy_get("hide_buttons")),
        pystray.MenuItem("Не показывать ник и уровень", privacy_toggle("hide_nick"), checked=lambda item: privacy_get("hide_nick")),
        pystray.MenuItem("Указать папку игры…", on_pick),
        pystray.MenuItem("Настройки (config.ini)", on_settings, visible=lambda item: advanced_menu()),
        pystray.MenuItem("Названия песен (songs.json)", lambda icon, item: open_data_file("songs.json"), visible=lambda item: advanced_menu()),
        pystray.MenuItem("Названия сцен (maps.json)", lambda icon, item: open_data_file("maps.json"), visible=lambda item: advanced_menu()),
        pystray.MenuItem("Папка с данными", on_folder, visible=lambda item: advanced_menu()),
        pystray.MenuItem(f"Проверить обновления (версия {APP_VERSION})", on_update),
        pystray.MenuItem("Выход", on_quit)))
    try:
        os.remove(os.path.join(INSTALL_DIR, "update.exe"))        # остаток прошлого обновления
    except OSError:
        pass
    if UPDATE_FEED and FROZEN:
        threading.Thread(target=updater, args=(icon,), daemon=True).start()
    worker = threading.Thread(target=main, args=(stop,), daemon=True)
    worker.start()
    icon.run()              # блокирует, пока не нажмут «Выход»
    stop.set()
    worker.join(timeout=5)


def entry():
    args = sys.argv[1:]
    load_config()
    if "--apply-update" in args:
        i = args.index("--apply-update")
        try:
            apply_update_cli(int(args[i + 1]), args[i + 2])
        except (IndexError, ValueError):
            pass
        return
    if "--pick-folder" in args:
        pick_folder_cli()
        return
    if "--check" in args:                       # используется build.bat
        if not client_id_ok():
            print("В файле club_mstar_presence.py не вписан CLIENT_ID (Application ID из Developer Portal).")
            sys.exit(1)
        return
    if not client_id_ok():
        text = "Не указан CLIENT_ID (Application ID из Developer Portal) в club_mstar_presence.py."
        if FROZEN:
            msgbox(text, 0x10)
        else:
            print(text)
        sys.exit(1)
    if not FROZEN:               # обычный запуск: python club_mstar_presence.py
        print("Работает. Остановить: Ctrl+C")
        try:
            main(threading.Event())
        except KeyboardInterrupt:
            pass
        return

    setup_logging()
    if "--background" in args:   # запуск из автозагрузки / после установки
        if acquire_single_instance():
            run_app()
        return

    # Двойной клик по .exe
    installed = os.path.normcase(os.path.dirname(sys.executable)) == os.path.normcase(INSTALL_DIR)
    if installed:
        if msgbox("Club MStar Presence уже установлен и запускается вместе с Windows.\n\n"
                  "Удалить программу?", 0x24) == 6:
            uninstall()
        elif not other_instances():
            spawn_background(installed_exe_path())
        return
    install()


if __name__ == "__main__":
    entry()
