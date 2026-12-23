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


def build_character(cfg, prev, snapshot):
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
    for e in ((equip.get("equipment") or {}).get("equipmentList") or []):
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

    petwing = equip.get("petwing") or {}
    pet = petwing.get("pet") or {}
    wing = petwing.get("wing") or {}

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
                "name": wing.get("name"),
                "grade": wing.get("grade"),
                "enchant": wing.get("enchantLevel"),
                "icon": wing.get("icon"),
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
            "daevanion": [
                {
                    "name": b.get("name"),
                    "open": b.get("openNodeCount"),
                    "total": b.get("totalNodeCount"),
                    "percent": b.get("openPercent"),
                }
                for b in daevanion
            ],
            "stats": main_stats,
            "god_stats": god_stats,
            "gear": gear,
            "arcana": arcana,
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

    now = datetime.datetime.now(KST)
    characters = []
    for cfg in CHARACTERS:
        server_name = cfg.get("server") or DEFAULT_SERVER
        server = SERVER_BY_NAME.get(server_name) or SERVER_BY_NAME[DEFAULT_SERVER]
        print(f"[{server_name}] {cfg['name']} 조회 중…", flush=True)
        prev = prev_by_id.get(cfg["id"]) or prev_by_key.get(f"{server_name}:{cfg['name']}")
        try:
            entry = build_character(cfg, prev, snapshot)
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
            "schema": 3,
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
            ],
        },
        "characters": characters,
    }
    OUT_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"완료: {OUT_FILE} (등록 {len(ok)}/{len(characters)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
