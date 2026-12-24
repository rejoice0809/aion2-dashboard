#!/usr/bin/env python3
"""아이온2 '트리니엘 · 아리엘' 캐릭터 정보를 공식 캐릭터 정보실 API에서 조회해 data/characters.json 을 갱신한다.

동작
  1) 아이온2 공식 검색 API(api-search.plaync.com)로 서버별 캐릭터 ID 조회
     - 트리니엘 = 2003, 아리엘 = 1006 (CHARACTERS 항목의 server 로 구분)
  2) 공식 캐릭터 정보 API(aion2.plaync.com/api/character/info) + 장비 API(/api/character/equipment) 조회
  3) 공식 프로필 이미지를 내려받아 assets/<id>.jpg 로 저장
  4) (보조) 아툴(aion2tool.com) 검색 API로 전투력 서버순위·아툴 전투 점수를 보강 (서버·종족별 race 값 사용)
  5) data/atool_snapshot.json 에 수동 확인한 아툴 PVP 점수·랭킹 스냅샷을 합쳐 data/characters.json 저장
     - 스냅샷 키는 "서버:닉네임" 우선, 기존 트리니엘 항목은 닉네임만으로도 호환

공식 API는 Origin 헤더가 붙은 브라우저 교차 출처 요청을 403으로 거부한다.
따라서 GitHub Actions(서버측)에서 이 스크립트를 주기 실행해 JSON을 갱신하고,
페이지는 같은 출처의 data/characters.json 을 읽어 표시한다.
"""
import concurrent.futures
import datetime
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "assets"
OUT_FILE = DATA_DIR / "characters.json"
ATOOL_SNAPSHOT = DATA_DIR / "atool_snapshot.json"
# 클래스별 스킬 설명·쿨타임·특성·특화 스냅샷(scripts/fetch_skill_details.py 가 생성).
# 공식 API에 스킬 설명이 없어 Shugo.GG 한국 페이지에서 한 번 받아 둔 파일을 읽기만 한다.
SKILL_DETAILS_FILE = DATA_DIR / "skill_details.json"

KST = datetime.timezone(datetime.timedelta(hours=9))

# 서버 목록 (표시 순서 = 이 순서). atool_race 는 아툴 검색 API 의 race 파라미터(1=천족, 2=마족).
SERVERS = [
    {"name": "트리니엘", "id": 2003, "atool_race": 2},
    {"name": "아리엘", "id": 1006, "atool_race": 1},
]
SERVER_BY_NAME = {s["name"]: s for s in SERVERS}
DEFAULT_SERVER = "트리니엘"

SEARCH_URL = "https://api-search.plaync.com/aion2/search/v2/character"
INFO_URL = "https://aion2.plaync.com/api/character/info"
EQUIP_URL = "https://aion2.plaync.com/api/character/equipment"
ITEM_URL = "https://aion2.plaync.com/api/character/equipment/item"
DAEVANION_URL = "https://aion2.plaync.com/api/character/daevanion/detail"
# 장비별 상세(마석·영혼 각인·신석·세트 등)는 캐릭터별 파일로 분리한다.
# 워크플로가 `git add data/characters.json assets` 로 커밋하므로 assets/equipment/ 에 둔다.
DETAIL_DIR = ASSETS_DIR / "equipment"
ATOOL_SEARCH_URL = "https://www.aion2tool.com/api/character/search"
OFFICIAL_CHAR_BASE = "https://aion2.plaync.com/ko-kr/characters"
ATOOL_CHAR_BASE = "https://www.aion2tool.com/char/serverid={server_id}/"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)

# 화면 표시 순서 = 이 순서. server 를 생략하면 기본 서버(트리니엘).
# 같은 닉네임이 다른 서버에 있을 수 있으므로 스냅샷·DOM id 는 id / "서버:닉네임" 으로 구분한다.
CHARACTERS = [
    {"id": "jinga", "name": "징아", "server": "트리니엘"},
    {"id": "haenari", "name": "해나리", "server": "트리니엘"},
    {"id": "jeongdanbi", "name": "정단비", "server": "트리니엘"},
    {"id": "kkaseu", "name": "까스활명수", "server": "트리니엘"},
    {"id": "penzal", "name": "펜잘", "server": "트리니엘"},
    {"id": "almagel", "name": "알마겔", "server": "트리니엘"},
    {"id": "burupen", "name": "부루펜", "server": "트리니엘"},
    {"id": "jangjjingjjing", "name": "장찡찡", "server": "트리니엘"},
    {"id": "naksen", "name": "낙센", "server": "트리니엘"},
    {"id": "amssirung", "name": "암씨룽", "server": "트리니엘"},
    {"id": "cheolhak", "name": "철학", "server": "아리엘"},
    {"id": "kkokkoming", "name": "꼬꼬밍", "server": "아리엘"},
]

SLOT_KO = {
    "MainHand": "주무기",
    "SubHand": "보조무기",
    "Torso": "상의",
    "Pants": "하의",
    "Helmet": "투구",
    "Shoulder": "견갑",
    "Gloves": "장갑",
    "Boots": "장화",
    "Cape": "망토",
    "Belt": "허리띠",
    "Necklace": "목걸이",
    "Earring1": "귀걸이 1",
    "Earring2": "귀걸이 2",
    "Ring1": "반지 1",
    "Ring2": "반지 2",
    "Bracelet1": "팔찌 1",
    "Bracelet2": "팔찌 2",
    "Brooch1": "브로치 1",
    "Brooch2": "브로치 2",
    "Seal1": "인장 1",
    "Seal2": "인장 2",
    "Rune1": "룬 1",
    "Rune2": "룬 2",
    "Amulet": "아뮬렛",
    "Pendant": "펜던트",
}


def slot_label(slot_pos_name: str) -> str:
    if not slot_pos_name:
        return ""
    if slot_pos_name.startswith("Arcana"):
        return "아르카나 " + slot_pos_name.replace("Arcana", "")
    return SLOT_KO.get(slot_pos_name, slot_pos_name)


def _request(url, data=None, headers=None, timeout=40):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def get_json(url, params=None, headers=None, timeout=40):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    status, body = _request(url, headers=headers, timeout=timeout)
    return json.loads(body.decode("utf-8"))


def post_json(url, payload, headers=None, timeout=60):
    body = json.dumps(payload).encode("utf-8")
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    status, raw = _request(url, data=body, headers=h, timeout=timeout)
    return json.loads(raw.decode("utf-8"))


def strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "")


def find_character(name: str, server_id: int):
    """공식 검색 API로 해당 서버의 정확 일치 캐릭터를 찾는다. 없으면 None."""
    data = get_json(
        SEARCH_URL,
        {"keyword": name, "serverId": server_id, "page": 1, "size": 40},
    )
    for item in data.get("list") or []:
        if (
            strip_tags(item.get("name", "")) == name
            and int(item.get("serverId") or 0) == server_id
        ):
            return item
    return None


def fetch_official(character_id: str, server_id: int):
    cid = urllib.parse.unquote(character_id)  # 검색 결과는 %3D 로 인코딩돼 있음
    info = get_json(INFO_URL, {"lang": "ko", "serverId": server_id, "characterId": cid})
    equip = get_json(EQUIP_URL, {"lang": "ko", "serverId": server_id, "characterId": cid})
    return info, equip


def download_image(image_url: str, out_base: Path):
    """프로필 이미지를 내려받는다. profileimg 는 HTTP/1.1 에서 302 → CDN JPEG 로 연결된다.

    profileimg·CDN(fizz-download)이 간헐적으로 502/400을 돌려주어 재시도가 필요하다.
    curl 이 있으면 curl(--http1.1, 재시도 포함)을, 없으면 urllib 을 쓴다.
    """
    last_exc = None
    for attempt in range(4):
        data = None
        ctype = ""
        try:
            if shutil.which("curl"):
                tmp = out_base.with_suffix(".download")
                cmd = [
                    "curl", "-fsSL", "--http1.1", "--max-time", "45",
                    "--retry", "2", "--retry-all-errors", "--retry-delay", "1",
                    "-A", UA,
                    "-H", "Accept: image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                    image_url,
                    "-o", str(tmp),
                    "-w", "%{content_type}",
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
                if res.returncode != 0 or not tmp.exists():
                    raise RuntimeError(f"curl rc={res.returncode} {res.stderr.strip()[:120]}")
                ctype = res.stdout.strip()
                data = tmp.read_bytes()
                tmp.unlink(missing_ok=True)
            else:
                req = urllib.request.Request(
                    image_url,
                    headers={"User-Agent": UA, "Accept": "image/*,*/*;q=0.8"},
                )
                with urllib.request.urlopen(req, timeout=40) as resp:
                    ctype = resp.headers.get("Content-Type", "")
                    data = resp.read()
            if data[:3] == b"\xff\xd8\xff":
                ext = ".jpg"
            elif data[:8] == b"\x89PNG\r\n\x1a\n":
                ext = ".png"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                ext = ".webp"
            else:
                raise ValueError("unexpected image content-type: %s" % ctype)
            path = out_base.with_suffix(ext)
            path.write_bytes(data)
            return path.name
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise last_exc


def fetch_item_detail(cid: str, server_id: int, item: dict):
    """착용 장비 1개의 공식 상세(/api/character/equipment/item)를 조회한다.

    장비 목록 API(/api/character/equipment)에는 id·이름·등급·강화·돌파만 들어 있고,
    기본 옵션·영혼 각인(조율)·마석·신석·세트 효과는 이 개별 상세 API가 준다.
    """
    params = {
        "lang": "ko",
        "serverId": server_id,
        "characterId": cid,
        "id": item.get("id"),
        "enchantLevel": item.get("enchantLevel") or 0,
        "slotPos": item.get("slotPos") or 0,
    }
    last_exc = None
    for attempt in range(3):
        try:
            return get_json(ITEM_URL, params, timeout=30)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(0.7 * (attempt + 1))
    raise last_exc


def trim_item_detail(d: dict, equip_row: dict) -> dict:
    """화면 표시에 쓰는 필드만 남겨 data 용량을 줄인다(원본 응답의 약 절반)."""
    def main_row(s):
        row = {"name": s.get("name"), "value": s.get("value")}
        if s.get("minValue") is not None:
            row["minValue"] = s.get("minValue")
        if s.get("extra") not in (None, "", "0", "0%"):
            row["extra"] = s.get("extra")
        if s.get("exceed"):
            row["exceed"] = True
        return row

    detail = {
        "id": d.get("id"),
        "name": d.get("name"),
        "grade": d.get("grade"),
        "gradeName": d.get("gradeName"),
        "icon": d.get("icon"),
        "level": d.get("level"),
        "levelValue": d.get("levelValue"),
        "category": d.get("categoryName"),
        "type": d.get("type"),
        "equipLevel": d.get("equipLevel"),
        "race": d.get("raceName"),
        "classes": d.get("classNames") or [],
        "enchant": equip_row.get("enchantLevel"),
        "exceed": equip_row.get("exceedLevel"),
        "maxEnchant": d.get("maxEnchantLevel"),
        "maxExceed": d.get("maxExceedEnchantLevel"),
        "enchantable": bool(d.get("enchantable")),
        "surpassable": bool(d.get("surpassable")),
        "tradable": bool(d.get("tradable")),
        "storable": bool(d.get("storable")),
        "soulBindRate": d.get("soulBindRate"),
        "magicSlots": d.get("magicStoneSlotCount") or 0,
        "godSlots": d.get("godStoneSlotCount") or 0,
        "subStatCount": d.get("subStatCount"),
        "subSkillMax": d.get("subSkillCountMax"),
        "mainStats": [main_row(s) for s in (d.get("mainStats") or [])],
        "surpassStats": [
            {"name": s.get("name"), "value": s.get("value")}
            for s in (d.get("surpassStats") or [])
        ],
        "subStats": [
            {"name": s.get("name"), "value": s.get("value"), "added": bool(s.get("added"))}
            for s in (d.get("subStats") or [])
        ],
        "subSkills": [
            {"name": s.get("name"), "level": s.get("level"), "added": bool(s.get("added"))}
            for s in (d.get("subSkills") or [])
        ],
        "magicStones": [
            {
                "name": s.get("name"), "value": s.get("value"),
                "grade": s.get("grade"), "slot": s.get("slotPos"),
            }
            for s in (d.get("magicStoneStat") or [])
        ],
        "godStones": [
            {
                "name": s.get("name"), "desc": s.get("desc"),
                "grade": s.get("grade"), "slot": s.get("slotPos"),
            }
            for s in (d.get("godStoneStat") or [])
        ],
    }
    if d.get("desc"):
        detail["desc"] = d.get("desc")
    if d.get("costumes"):
        detail["costumes"] = d.get("costumes")
    if d.get("sources"):
        detail["sources"] = d.get("sources")
    st = d.get("set") or {}
    if st and (st.get("bonuses") or st.get("items")):
        detail["set"] = {
            "id": st.get("id"),
            "name": st.get("name"),
            "equippedCount": st.get("equippedCount"),
            "bonuses": [
                {"degree": b.get("degree"), "descriptions": b.get("descriptions") or []}
                for b in (st.get("bonuses") or [])
            ],
            "items": [
                {
                    "id": i.get("id"), "name": i.get("name"),
                    "grade": i.get("grade"), "equipped": bool(i.get("equipped")),
                }
                for i in (st.get("items") or [])
            ],
        }
    return detail


SKILL_CATEGORY_LABELS = {"Active": "액티브", "Passive": "패시브", "Stigma": "스티그마"}
SKILL_DETAIL_FIELDS = ("desc", "cooldown", "mp", "cast", "range", "weapon", "properties", "specs")


def load_skill_details():
    """data/skill_details.json 의 jobs 테이블(직업 → '분류|스킬명' → 상세)을 읽는다. 없으면 {}."""
    if not SKILL_DETAILS_FILE.exists():
        return {}
    try:
        doc = json.loads(SKILL_DETAILS_FILE.read_text(encoding="utf-8"))
        return (doc or {}).get("jobs") or {}
    except Exception as exc:  # noqa: BLE001
        print(f"  [skills] {SKILL_DETAILS_FILE.name} 읽기 실패 ({exc}) — 설명 없이 진행", file=sys.stderr)
        return {}


def normalize_skills(equip: dict, job: str = None, skill_details: dict = None):
    """공식 /api/character/equipment 응답의 skill.skillList 를 화면용으로 정리한다.

    카테고리는 Active / Passive / Dp 이며, 공식 페이지 표기대로 Dp 를 Stigma(스티그마)로 정규화한다.
    공식 응답에는 스킬 설명이 없어 id·이름·분류·레벨·필요 레벨·아이콘·습득/장착 여부를 저장하고,
    data/skill_details.json 의 같은 직업·분류·스킬명 항목에서 설명·쿨타임·정신력·시전·사거리·
    무기·특성·특화를 붙인다.
    """
    raw = ((equip.get("skill") or {}).get("skillList") or [])
    table = (skill_details or {}).get(job) or {}
    out = []
    for s in raw:
        cat = s.get("category") or ""
        if cat == "Dp":
            cat = "Stigma"
        if cat not in SKILL_CATEGORY_LABELS:
            cat = "Active"
        row = {
            "id": s.get("id"),
            "name": s.get("name"),
            "category": cat,
            "level": s.get("skillLevel") or 0,
            "need_level": s.get("needLevel") or 0,
            "icon": s.get("icon"),
            "acquired": bool(s.get("acquired")),
            "equip": bool(s.get("equip") == 1),
        }
        d = table.get(f"{cat}|{s.get('name')}") or {}
        for key in SKILL_DETAIL_FIELDS:
            val = d.get(key)
            if val not in (None, "", [], {}):
                row[key] = val
        out.append(row)
    return out


def fetch_daevanion_detail(cid: str, server_id: int, board_id):
    """데바니온 보드 1개의 공식 상세(/api/character/daevanion/detail)를 조회한다.

    보드 목록 API(/api/character/info)는 보드 이름·개방 노드 수만 주고,
    실제 적용 중인 스탯/스킬 효과는 이 상세 API의 openStatEffectList·openSkillEffectList가 준다.
    """
    params = {
        "lang": "ko",
        "serverId": server_id,
        "characterId": cid,
        "boardId": board_id,
    }
    last_exc = None
    for attempt in range(3):
        try:
            return get_json(DAEVANION_URL, params, timeout=30)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(0.7 * (attempt + 1))
    raise last_exc


def trim_daevanion_detail(raw: dict, board: dict) -> dict:
    """화면 툴팁에 필요한 보드 진행도와 적용 중인 효과만 남긴다."""
    def effect_descs(key):
        out = []
        seen = set()
        for row in raw.get(key) or []:
            desc = (row.get("desc") or "").strip()
            if desc and desc not in seen:
                seen.add(desc)
                out.append(desc)
        return out

    nodes = raw.get("nodeList") or []
    open_nodes = sum(1 for n in nodes if n.get("open"))
    return {
        "id": board.get("id"),
        "name": board.get("name"),
        "icon": board.get("icon"),
        "boardOpen": board.get("open"),
        "open": open_nodes if nodes else board.get("openNodeCount"),
        "total": board.get("totalNodeCount"),
        "percent": board.get("openPercent"),
        "statEffects": effect_descs("openStatEffectList"),
        "skillEffects": effect_descs("openSkillEffectList"),
    }


def collect_daevanion_details(board_list, cid: str, server_id: int, prev_boards):
    """보드별 상세를 병렬 조회한다. 실패한 보드는 이전 상세/기본 진행도 정보를 유지."""
    prev_by_id = {b.get("id"): b for b in (prev_boards or []) if isinstance(b, dict)}
    boards, errors = [], []

    def one(board):
        board_id = board.get("id")
        prev = prev_by_id.get(board_id) or {}
        base = {
            "id": board_id,
            "name": board.get("name"),
            "icon": board.get("icon"),
            "boardOpen": board.get("open"),
            "open": board.get("openNodeCount"),
            "total": board.get("totalNodeCount"),
            "percent": board.get("openPercent"),
            "statEffects": prev.get("statEffects") or [],
            "skillEffects": prev.get("skillEffects") or [],
        }
        try:
            time.sleep(0.03)
            raw = fetch_daevanion_detail(cid, server_id, board_id)
            return trim_daevanion_detail(raw, board), None
        except Exception as exc:  # noqa: BLE001
            return base, (board.get("name"), str(exc))

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for detail, exc in pool.map(one, board_list):
            boards.append(detail)
            if exc:
                errors.append(exc)
    return boards, errors


def collect_equipment_details(equipment_list, cid: str, server_id: int, prev_slots: dict):
    """착용 장비 전체의 개별 상세를 4개씩 병렬 조회한다. 실패한 부위는 이전 상세를 유지."""
    slots, errors = {}, []

    def one(item):
        slot_code = item.get("slotPosName") or ""
        try:
            time.sleep(0.05)
            raw = fetch_item_detail(cid, server_id, item)
            return slot_code, trim_item_detail(raw, item), None
        except Exception as exc:  # noqa: BLE001
            return slot_code, None, exc

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for slot_code, detail, exc in pool.map(one, equipment_list):
            if detail is not None:
                slots[slot_code] = detail
            else:
                errors.append((slot_code, str(exc)))
                if slot_code in prev_slots:
                    slots[slot_code] = prev_slots[slot_code]
    return slots, errors


def fetch_atool(name: str, server_id: int, race: int):
    """아툴 검색 API(보조 소스). Cloudflare 뒤에 있어 실패할 수 있음 → None 반환.

    race: 1=천족, 2=마족 (공식 정보의 raceId 를 그대로 사용).
    """
    try:
        res = post_json(
            ATOOL_SEARCH_URL,
            {"race": race, "server_id": server_id, "keyword": name},
            headers={"Referer": "https://www.aion2tool.com/"},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"  [atool] {name}: 조회 실패 ({exc}) — 기존 값 유지", file=sys.stderr)
        return None
    if not res.get("success") or not isinstance(res.get("data"), dict):
        print(f"  [atool] {name}: 미등록/응답 없음", file=sys.stderr)
        return None
    d = res["data"]
    cs = d.get("combat_score")
    return {
        "updated_at": res.get("cache_timestamp"),
        "server_rank": d.get("server_rank"),
        "server_rank_percent": d.get("server_rank_percent"),
        "pve_score": int(cs) if isinstance(cs, (int, float)) and cs else None,
        "pve_score_updated_at": d.get("score_updated_at"),
        "in_game_combat_power": d.get("combat_power2"),
        "nc_combat_power": d.get("nc_combat_power"),
        "lumiel_points": d.get("lumiel_points"),
    }


def atool_base(server_id: int) -> str:
    return ATOOL_CHAR_BASE.format(server_id=server_id)


def snapshot_get(snapshot, section: str, server_name: str, name: str):
    """스냅샷 조회: "서버:닉네임" 키를 우선 보고, 기본 서버(트리니엘)는 기존 닉네임 키도 호환."""
    table = snapshot.get(section) or {}
    qualified = f"{server_name}:{name}"
    if qualified in table:
        return table[qualified]
    if server_name == DEFAULT_SERVER and name in table:
        return table[name]
    return None


def build_character(cfg, prev, snapshot, now=None, skill_details=None):
    now = now or datetime.datetime.now(KST)
    name = cfg["name"]
    server_name = cfg.get("server") or DEFAULT_SERVER
    server = SERVER_BY_NAME.get(server_name)
    if not server:
        raise ValueError(f"알 수 없는 서버: {server_name}")
    server_id = server["id"]

    entry = {
        "id": cfg["id"],
        "name": name,
        "status": "not_found",
        "server": server_name,
        "server_id": server_id,
        "official_url": None,
        "atool_url": atool_base(server_id) + urllib.parse.quote(name),
    }

    hit = find_character(name, server_id)
    if not hit:
        entry["status"] = "not_found"
        entry["note"] = (
            f"아이온2 공식 캐릭터 검색에서 '{server_name}' 서버에 이 닉네임의 캐릭터가 검색되지 않습니다."
        )
        nf = snapshot_get(snapshot, "not_found", server_name, name)
        if nf:
            entry["similar"] = nf.get("similar")
            if nf.get("note"):
                entry["note"] = nf["note"]
        return entry

    character_id = hit["characterId"]
    cid = urllib.parse.unquote(character_id)
    info, equip = fetch_official(character_id, server_id)
    profile = info.get("profile") or {}
    skills = normalize_skills(equip, profile.get("className"), skill_details)
    if not skills and prev and prev.get("skills"):
        skills = prev["skills"]
    stat_list = (info.get("stat") or {}).get("statList") or []
    title_info = info.get("title") or {}
    daevanion = ((info.get("daevanion") or {}).get("boardList") or [])

    item_level = None
    for s in stat_list:
        if s.get("type") == "ItemLevel":
            item_level = s.get("value")
            break

    main_stats, god_stats = [], []
    for s in stat_list:
        st = s.get("type")
        if st == "ItemLevel":
            continue
        row = {
            "name": s.get("name"),
            "type": st,
            "value": s.get("value"),
            "effects": s.get("statSecondList") or [],
        }
        (main_stats if st in ("STR", "DEX", "INT", "CON", "AGI", "WIS") else god_stats).append(row)

    gear, arcana = [], []
    equipment_list = (equip.get("equipment") or {}).get("equipmentList") or []
    for e in equipment_list:
        slot_pos = e.get("slotPosName") or ""
        row = {
            "slot": slot_label(slot_pos),
            "slot_code": slot_pos,
            "name": e.get("name"),
            "grade": e.get("grade"),
            "enchant": e.get("enchantLevel"),
            "exceed": e.get("exceedLevel"),
            "icon": e.get("icon"),
        }
        (arcana if slot_pos.startswith("Arcana") else gear).append(row)

    # 장비별 상세(기본 옵션·영혼 각인/조율·마석·신석·세트) 수집 → assets/equipment/<id>.json
    detail_path = DETAIL_DIR / f"{cfg['id']}.json"
    prev_slots = {}
    if detail_path.exists():
        try:
            prev_slots = (json.loads(detail_path.read_text(encoding="utf-8")) or {}).get("slots") or {}
        except Exception:  # noqa: BLE001
            prev_slots = {}
    detail_slots, detail_errors = collect_equipment_details(equipment_list, cid, server_id, prev_slots)
    if detail_slots:
        DETAIL_DIR.mkdir(parents=True, exist_ok=True)
        detail_doc = {
            "meta": {
                "schema": 1,
                "character_id": cfg["id"],
                "name": name,
                "server": server_name,
                "server_id": server_id,
                "updated_at": now.isoformat(timespec="seconds"),
                "updated_at_kst": now.strftime("%Y-%m-%d %H:%M KST"),
                "source": "AION2 공식 캐릭터 정보실 API /api/character/equipment/item",
                "item_count": len(detail_slots),
            },
            "slots": detail_slots,
        }
        tmp_path = detail_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(detail_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp_path.replace(detail_path)
    if detail_errors:
        print(f"  [detail] {name}: {len(detail_errors)}건 조회 실패 {detail_errors[:3]}", file=sys.stderr)

    daevanion_details, daevanion_errors = collect_daevanion_details(
        daevanion, cid, server_id, (prev or {}).get("daevanion") or []
    )
    if daevanion_errors:
        print(f"  [daevanion] {name}: {len(daevanion_errors)}건 조회 실패 {daevanion_errors[:3]}", file=sys.stderr)

    petwing = equip.get("petwing") or {}
    pet = petwing.get("pet") or {}
    wing = petwing.get("wing") or {}
    wing_skin = petwing.get("wingSkin") or {}

    title = {
        "name": profile.get("titleName"),
        "grade": profile.get("titleGrade"),
        "owned": title_info.get("ownedCount"),
        "total": title_info.get("totalCount"),
        "equipped": [
            {
                "name": t.get("name"),
                "grade": t.get("grade"),
                "category": t.get("equipCategory"),
                "stats": [x.get("desc") for x in (t.get("equipStatList") or []) if x.get("desc")],
            }
            for t in (title_info.get("titleList") or [])
        ],
    }

    remote_image = profile.get("profileImage")
    image_rel = None
    if remote_image:
        out_base = ASSETS_DIR / cfg["id"]
        prev_img = (prev or {}).get("image")
        prev_remote = (prev or {}).get("image_remote")
        if prev_img and prev_remote == remote_image and (ROOT / prev_img).exists():
            image_rel = prev_img
        else:
            try:
                fname = download_image(remote_image, out_base)
                image_rel = "assets/" + fname
            except Exception as exc:  # noqa: BLE001
                print(f"  [image] {name}: 다운로드 실패 ({exc})", file=sys.stderr)
                if prev_img and (ROOT / prev_img).exists():
                    image_rel = prev_img

    race_id = profile.get("raceId") or server.get("atool_race")
    atool = fetch_atool(name, server_id, race_id)
    prev_atool = (prev or {}).get("atool") or {}
    if atool is None:
        # 아툴 보조 조회 실패 시 기존 값 유지
        atool = {k: v for k, v in prev_atool.items() if k in (
            "updated_at", "server_rank", "server_rank_percent", "pve_score",
            "pve_score_updated_at", "in_game_combat_power", "nc_combat_power", "lumiel_points",
            "best_combat_power", "pvp", "combat_rank", "hexagon", "pvp_captured_at",
        )}
    snap = snapshot_get(snapshot, "characters", server_name, name) or {}
    if snap:
        atool["pvp"] = snap.get("pvp")
        atool["combat_rank"] = snap.get("combat_rank")
        atool["hexagon"] = snap.get("hexagon")
        atool["best_combat_power"] = snap.get("best_combat_power")
        atool["pvp_captured_at"] = snapshot.get("captured_at")
        # 아툴 검색 API 가 일부 서버(아리엘 등)의 서버 순위를 비워 줄 때는 페이지에서 확인한 전투력 랭킹으로 보완
        cr = snap.get("combat_rank") or {}
        if not atool.get("server_rank") and cr.get("server_rank"):
            atool["server_rank"] = cr.get("server_rank")
            atool["server_rank_percent"] = cr.get("server_percent")
    atool["page_url"] = atool_base(server_id) + urllib.parse.quote(name)

    entry.update(
        {
            "status": "ok",
            "character_id": cid,
            "race": profile.get("raceName"),
            "race_id": profile.get("raceId"),
            "job": profile.get("className"),
            "job_id": profile.get("pcId"),
            "level": profile.get("characterLevel"),
            "gender": profile.get("genderName"),
            "guild": profile.get("regionName") or None,
            "item_level": item_level,
            "combat_power": profile.get("combatPower"),
            "title": title,
            "wing": {
                "id": wing.get("id"),
                "name": wing.get("name"),
                "grade": wing.get("grade"),
                "enchant": wing.get("enchantLevel"),
                "icon": wing.get("icon"),
                "skin": {
                    "id": wing_skin.get("id"),
                    "name": wing_skin.get("name"),
                    "grade": wing_skin.get("grade"),
                    "enchant": wing_skin.get("enchantLevel"),
                    "icon": wing_skin.get("icon"),
                }
                if wing_skin
                else None,
            }
            if wing
            else None,
            "pet": {
                "name": pet.get("name"),
                "level": pet.get("level"),
                "icon": pet.get("icon"),
            }
            if pet
            else None,
            "daevanion": daevanion_details,
            "skills": skills,
            "stats": main_stats,
            "god_stats": god_stats,
            "gear": gear,
            "arcana": arcana,
            "equipment_detail": f"assets/equipment/{cfg['id']}.json" if detail_slots else None,
            "equipment_detail_count": len(detail_slots),
            "image": image_rel,
            "image_remote": remote_image,
            "official_url": f"{OFFICIAL_CHAR_BASE}/{server_id}/{urllib.parse.quote(cid, safe='')}",
            "atool": atool,
        }
    )
    return entry


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    prev_doc = {}
    if OUT_FILE.exists():
        try:
            prev_doc = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            prev_doc = {}
    prev_by_id = {c.get("id"): c for c in (prev_doc.get("characters") or [])}
    prev_by_key = {
        f"{c.get('server') or DEFAULT_SERVER}:{c.get('name')}": c
        for c in (prev_doc.get("characters") or [])
    }

    snapshot = {}
    if ATOOL_SNAPSHOT.exists():
        snapshot = json.loads(ATOOL_SNAPSHOT.read_text(encoding="utf-8"))
    skill_details = load_skill_details()
    if skill_details:
        total = sum(len(v) for v in skill_details.values())
        print(f"스킬 상세: {len(skill_details)}개 직업 · {total}개 스킬 ({SKILL_DETAILS_FILE.name})", flush=True)

    now = datetime.datetime.now(KST)
    characters = []
    for cfg in CHARACTERS:
        server_name = cfg.get("server") or DEFAULT_SERVER
        server = SERVER_BY_NAME.get(server_name) or SERVER_BY_NAME[DEFAULT_SERVER]
        print(f"[{server_name}] {cfg['name']} 조회 중…", flush=True)
        prev = prev_by_id.get(cfg["id"]) or prev_by_key.get(f"{server_name}:{cfg['name']}")
        try:
            entry = build_character(cfg, prev, snapshot, now, skill_details)
        except Exception as exc:  # noqa: BLE001
            print(f"  !! {cfg['name']} 실패: {exc}", file=sys.stderr)
            if prev:
                entry = dict(prev)
                entry["stale"] = True
            else:
                entry = {
                    "id": cfg["id"], "name": cfg["name"], "status": "error",
                    "server": server_name, "server_id": server["id"],
                }
        entry["updated_at"] = now.isoformat(timespec="seconds")
        characters.append(entry)
        time.sleep(0.4)  # 사이트에 부담을 주지 않기 위한 간격

    ok = [c for c in characters if c.get("status") == "ok"]
    server_summary = []
    for s in SERVERS:
        members = [c for c in characters if (c.get("server") or DEFAULT_SERVER) == s["name"]]
        server_summary.append({
            "name": s["name"],
            "id": s["id"],
            "count": len(members),
            "registered": len([c for c in members if c.get("status") == "ok"]),
        })
    servers_title = " · ".join(s["name"] for s in SERVERS)
    doc = {
        "meta": {
            "schema": 7,
            "title": f"{servers_title} · 내 캐릭터 정보",
            "server": servers_title,
            "servers": server_summary,
            "baseline_date": now.date().isoformat(),
            "updated_at": now.isoformat(timespec="seconds"),
            "updated_at_kst": now.strftime("%Y-%m-%d %H:%M KST"),
            "registered": len(ok),
            "requested": len(characters),
            "source_primary": "AION2 공식 캐릭터 정보실 API (api-search.plaync.com · aion2.plaync.com)",
            "source_secondary": "아툴 aion2tool.com (전투력 서버순위·아툴 전투 점수·PVP 스냅샷)",
            "atool_snapshot_date": snapshot.get("captured_at"),
            "notes": [
                "공식 API는 브라우저 교차 출처(Origin 헤더) 요청을 403으로 거부하므로, GitHub Actions가 서버측에서 주기 조회해 이 JSON을 갱신합니다.",
                "아툴 PVP 점수·딜 스탯 육각형·전투력 랭킹 퍼센트는 아툴 페이지에서 직접 확인한 2026-12-23 스냅샷(data/atool_snapshot.json)입니다.",
                "장비별 상세(기본 옵션·영혼 각인/조율·마석·신석·세트 효과)는 공식 /api/character/equipment/item 응답을 추려 assets/equipment/<id>.json 에 캐릭터별로 저장하며, 페이지에서 장비·아르카나에 마우스를 올리거나 클릭할 때 표시합니다.",
                "데바니온 보드별 적용 스탯·스킬 효과는 공식 /api/character/daevanion/detail 응답을 추려 data/characters.json 의 daevanion 에 저장합니다. 날개는 공식 /api/character/equipment 의 petwing(wing·wingSkin) 정보만 제공됩니다.",
                "스킬(액티브·패시브·스티그마)은 공식 /api/character/equipment 응답의 skill.skillList(Dp 카테고리는 Stigma로 정규화)에서 id·이름·분류·레벨·아이콘을 수집합니다. 공식 응답에는 스킬 설명이 없어, 설명·쿨타임·정신력·시전·사거리·무기·특성·특화는 data/skill_details.json(Shugo.GG 한국 스킬 페이지 스냅샷, scripts/fetch_skill_details.py)을 같은 직업·분류·스킬명으로 붙여 skills 에 저장하고 툴팁에 표시합니다.",
            ],
        },
        "characters": characters,
    }
    OUT_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"완료: {OUT_FILE} (등록 {len(ok)}/{len(characters)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
