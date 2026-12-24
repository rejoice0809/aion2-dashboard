#!/usr/bin/env python3
"""아이온2 클래스별 스킬 상세(설명·쿨타임·정신력·시전·사거리·무기·특성·특화)를 수집해
data/skill_details.json 으로 저장한다.

공식 캐릭터 API(/api/character/equipment)의 skill.skillList 에는 id·이름·분류·레벨·아이콘만
있고 스킬 설명이 없다. 그래서 한국 클라이언트 게임 데이터 기반으로 스킬 설명·특화를 정리한
Shugo.GG(https://shugo.gg/ko/skills/<class>)의 직업별 페이지를 한 번 긁어 스냅샷으로 둔다.

이 파일은 패치로 스킬 설명이 바뀌었을 때만 다시 만들면 된다
(30분 갱신 워크플로는 data/skill_details.json 을 읽기만 한다).
"""
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_FILE = ROOT / "data" / "skill_details.json"

BASE = "https://shugo.gg/ko/skills/"
# 직업(공식 className) → Shugo.GG 슬러그
CLASS_SLUGS = {
    "검성": "gladiator",
    "수호성": "templar",
    "살성": "assassin",
    "궁성": "ranger",
    "마도성": "sorcerer",
    "정령성": "elementalist",
    "치유성": "cleric",
    "호법성": "chanter",
    "권성": "fighter",
}
SECTION_TO_CATEGORY = {"패시브": "Passive", "액티브": "Active", "스티그마": "Stigma"}
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


def fetch(url: str) -> str:
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.read().decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise last


def clean(fragment: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", fragment))
    # 소스 페이지에 섞여 있는 태그성 표기(<Unique> 등)를 걷어낸다.
    text = re.sub(r"</?(?:Unique|unique)>", "", text)
    return text.strip()


def parse_dd(dd_html: str) -> dict:
    """<dd> 하나에서 설명·특성·특화를 나눈다.

    예) '레벨 1에 습득, 즉시, 사거리 4m, 대검<br>본문...<br><em>논타겟, 이동 가능</em><ul>특화...</ul>'
    """
    dd = dd_html

    specs = []
    m = re.search(r"<ul>(.*?)</ul>", dd, re.S)
    if m:
        for li in re.findall(r"<li>(.*?)</li>", m.group(1), re.S):
            txt = clean(li)
            if txt:
                specs.append(txt)
        dd = dd[: m.start()] + dd[m.end():]

    props = []
    m = re.search(r"<em>(.*?)</em>", dd, re.S)
    if m:
        props = [p.strip() for p in clean(m.group(1)).split(",") if p.strip()]
        # 게임 데이터 템플릿이 풀리지 않은 항목(예: 피해@{se_dmg:...})은 표시에서 뺀다.
        props = [p for p in props if "@" not in p and "{" not in p and "}" not in p]
        dd = dd[: m.start()] + dd[m.end():]

    text = re.sub(r"<br\s*/?>", "\n", dd)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    lines = [ln.strip() for ln in text.split("\n")]
    head = lines[0] if lines else ""
    tokens = [t.strip() for t in head.split(",") if t.strip()]

    detail = {
        "desc": "",
        "required_level": None,
        "cooldown": None,
        "mp": None,
        "cast": None,
        "range": None,
        "weapon": None,
        "properties": props,
        "specs": [],
    }
    if tokens:
        # 마지막 토큰은 무기 종류(대검·활·법서 등)
        if not re.match(r"^(레벨 \d+에 습득|\d+ MP|재사용 시간|즉시|시전 시간|사거리)", tokens[-1]):
            detail["weapon"] = tokens.pop()
        for t in tokens:
            mm = re.match(r"^레벨 (\d+)에 습득$", t)
            if mm:
                detail["required_level"] = int(mm.group(1))
                continue
            mm = re.match(r"^(\d+) MP$", t)
            if mm:
                detail["mp"] = int(mm.group(1))
                continue
            mm = re.match(r"^재사용 시간 ([\d.]+)초$", t)
            if mm:
                v = float(mm.group(1))
                detail["cooldown"] = int(v) if v.is_integer() else v
                continue
            if t == "즉시":
                detail["cast"] = "즉시"
                continue
            if t.startswith("시전 시간"):
                detail["cast"] = t
                continue
            if t.startswith("사거리"):
                detail["range"] = t.replace("사거리", "").strip()
                continue

    body_lines = [ln for ln in lines[1:] if ln]
    detail["desc"] = "\n".join(body_lines).strip()

    for raw in specs:
        mm = re.match(r"^특화,\s*스킬 레벨 (\d+)\s*:\s*(.+)$", raw)
        if mm:
            detail["specs"].append({"level": int(mm.group(1)), "text": mm.group(2).strip()})
        elif raw.startswith("특화"):
            detail["specs"].append({"level": None, "text": re.sub(r"^특화[,:]?\s*", "", raw).strip()})
    return detail


def parse_class(page: str):
    """직업 페이지에서 (분류, 이름) → 상세 를 뽑는다. 같은 이름이 분류마다 있을 수 있어 분류를 키에 포함."""
    out = {}
    cur = None
    for m in re.finditer(r"<h2>([^<]+)</h2>|<dt>(.*?)</dt><dd>(.*?)</dd>", page, re.S):
        if m.group(1):
            word = m.group(1).strip().split()[0]
            cur = SECTION_TO_CATEGORY.get(word)
            continue
        if not cur:
            continue
        name = clean(m.group(2))
        out[f"{cur}|{name}"] = {"category": cur, "name": name, **parse_dd(m.group(3))}
    return out


def main():
    jobs = {}
    total = 0
    for job, slug in CLASS_SLUGS.items():
        url = BASE + slug
        page = fetch(url)
        table = parse_class(page)
        if not table:
            print(f"[warn] {job}({slug}): 스킬을 찾지 못했습니다", file=sys.stderr)
        jobs[job] = table
        total += len(table)
        print(f"{job}: {len(table)}개 스킬 ({url})")

    doc = {
        "meta": {
            "source": "Shugo.GG 한국 스킬 페이지 (아이온2 한국 클라이언트 게임 데이터 기반)",
            "source_url": BASE,
            "scraped_at": time.strftime("%Y-%m-%d"),
            "note": "스킬 설명·수치는 게임 데이터의 기본값이며 캐릭터의 스킬 레벨에 따른 수치 변화는 반영하지 않습니다. key = 분류|스킬명",
            "count": total,
        },
        "jobs": jobs,
    }
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT_FILE)
    print(f"저장: {OUT_FILE.relative_to(ROOT)} ({OUT_FILE.stat().st_size:,} bytes, {total}개)")


if __name__ == "__main__":
    main()
