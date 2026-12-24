# 아이온2 — 트리니엘 · 아리엘 내 캐릭터 정보 (aion2-dashboard)

`https://aion2-dashboard.rejoice.kr/` — 아이온2 **트리니엘**(serverId `2003`)·**아리엘**(serverId `1006`) 두 서버 **12캐릭터**의 정보 대시보드.

| 서버 | 캐릭터 |
| --- | --- |
| 트리니엘 (10명) | 징아 · 해나리 · 정단비 · 까스활명수 · 펜잘 · 알마겔 · 부루펜 · **장찡찡** · **낙센** · **암씨룽** |
| 아리엘 (2명) | **철학** · **꼬꼬밍** |

## 구조

| 경로 | 설명 |
| --- | --- |
| `index.html` | 정적 대시보드 (다크 게이밍 UI, 서버·직업 필터, 정렬, 상세 모달, 실시간 새로고침) |
| `data/characters.json` | 캐릭터 스냅샷 데이터 (공식 API 조회 + 아툴 스코어 보강). 캐릭터별 `skills` 배열(액티브·패시브·스티그마: id·이름·레벨·필요 레벨·아이콘·습득/장착 여부 + `desc`·`cooldown`·`mp`·`cast`·`range`·`weapon`·`properties`·`specs` 상세)을 포함합니다 |
| `data/skill_details.json` | 직업별 스킬 설명·쿨타임·정신력·시전·사거리·무기·특성·특화 스냅샷(한국 클라이언트 게임 데이터, Shugo.GG 한국 스킬 페이지에서 `scripts/fetch_skill_details.py`로 수집). `update_characters.py`가 같은 직업·분류·스킬명으로 `skills`에 붙입니다 |
| `data/atool_snapshot.json` | 아툴(aion2tool.com) 페이지에서 2026-12-23 직접 확인한 PVP 점수·랭킹·딜 스탯 육각형 (`"서버:닉네임"` 키, 기존 트리니엘 7명은 닉네임 키 호환) |
| `assets/*.jpg` | 공식 프로필 이미지 (512×512, 로컬 보관 → hotlink/CORS 차단 없음) |
| `assets/equipment/<id>.json` | 캐릭터별 착용 장비 상세 (기본 옵션·영혼 각인/조율·마석·신석·세트·각인율). 상세 모달에서 장비를 클릭할 때 온디맨드로 불러옵니다 |
| `scripts/update_characters.py` | 공식 API에서 최신 정보를 조회해 `data/characters.json`·이미지·장비 상세를 갱신하는 스크립트 |
| `scripts/fetch_skill_details.py` | Shugo.GG 한국 스킬 페이지(9개 직업)를 긁어 `data/skill_details.json` 스냅샷을 만드는 스크립트(패치로 설명이 바뀔 때만 실행) |
| `CNAME` | `aion2-dashboard.rejoice.kr` (유지) |

### 장비 클릭 상세(마석·조율)

- 상세 모달의 장비 격자·아르카나 칩이 버튼으로 바뀌어, 누르면 **아이템 상세 패널**이 열립니다(ESC/바깥 클릭/✕ 닫기).
- 표시 항목: 아이템명·등급색·강화/돌파·부위·템렙·아이콘, 기본 옵션(+돌파 옵션), **영혼 각인 · 조율** 옵션과 각인율(%), **마석 각인(장신구는 영석 각인)** 슬롯별 장착 상태(빈 슬롯 포함), **신석 각인**, 아르카나 **세트 효과**(착용 수·세트 아이템), 설명·외형·획득처, 공홈 갱신 시각.
- 공식 API에는 글자 그대로의 `조율` 필드는 없고, 조율로 바뀌는 대상인 **영혼 각인 옵션**(`subStats`·`subSkills`)·**각인율**(`soulBindRate`)·**추가 옵션**(`added: true`, 영혼 결속)이 내려옵니다. 패널에서는 이를 영혼 각인 · 조율 섹션으로 보여 줍니다.
- 상세 JSON은 워크플로의 `git add data/characters.json assets` 에 포함되도록 `assets/equipment/` 에 둡니다(워크플로 파일은 수정하지 않음). `data/characters.json` 의 각 캐릭터에 `equipment_detail` 경로가 들어 있습니다.

### 툴팁 · 영혼 각인 등급 · 스킬 표시

- **신의 스탯 칩 툴팁**(`정의[네자칸]`, `자유[바이젤]` 등)은 신의 스탯 효과만 보여 줍니다. 연동 데바니온 보드의 진행도·스탯 효과·스킬 효과는 데바니온 보드 행 hover 툴팁에서만 표시합니다.
- **날개**는 공식 API에 능력치가 없어 hover 툴팁을 붙이지 않고, 날개 이름·등급·강화 카드만 표시합니다.
- **마석·영석 각인**은 어두운 배경에서 선명하게 읽히도록 일반 등급색보다 밝은 색(`STONE_GRADE_COLORS`: 희귀 `#6ee787`, 전설 `#7dd3fc`, 유일 `#fde047`, 영웅 `#fb923c` 등)을 툴팁·상세 오버레이 양쪽에 적용합니다.
- **영혼 각인 · 조율 옵션의 S클래스**(노란색 `#fde047`)는 공식 API에 등급 필드가 없어, 아툴(aion2tool.com)의 `getSoulInscriptionTier(optionName)` 판정 규칙(옵션 이름 포함관계로 S/A/B 분류)을 그대로 옮겨 `index.html`의 `soulInscriptionTier()`로 판정합니다. 예: `무기 피해 증폭`, `전투 속도`, `피해 증폭`, `치명타 피해 증폭`, `위력`, `다단 히트 적중`, `정확`, `파괴[지켈]`·`지혜[루미엘]` 등 주신 스탯 → S.
- **스킬**은 공식 `/api/character/equipment` 응답의 `skill.skillList`에서 이름·레벨·분류·아이콘을 수집합니다(카테고리 `Active`→액티브, `Passive`→패시브, `Dp`→스티그마). 공식 응답에는 스킬 설명이 없어, 설명·쿨타임·정신력·시전·사거리·무기·특성·특화는 `data/skill_details.json`(Shugo.GG 한국 스킬 페이지 스냅샷, 한국 클라이언트 게임 데이터)에서 같은 직업·분류·스킬명으로 붙입니다. 스킬 카드에 마우스를 올리면 장비·데바니온과 같은 hover 툴팁으로 스킬 정보·특성·설명·특화(현재 스킬 레벨 기준 활성/비활성)를 보여 줍니다. 특화 표시는 캐릭터 스킬 레벨이 해금 레벨 이상이면 활성으로 칠합니다. 설명 수치는 게임 데이터 기본값이라 스킬 레벨별 수치 변화는 반영하지 않으며, 원본에 수치가 비어 있는 자리(`공격력이 %`)는 그대로 둡니다.
- **모바일(≤680px) 슬림 툴팁**: 장비·데바니온·신의 스탯·스킬 툴팁(`#hover-tip`)은 화면을 덮지 않는 하단 미니 시트(`left/right 8px`, `max-height: 42vh` 내부 스크롤, 11px 본문·13px 제목, 패딩 8px 10px)로 축소되고 우측 상단에 24px ✕ 닫기 버튼이 붙습니다. 터치 기기에서는 같은 툴팁을 카드 탭으로 열고, 같은 카드를 다시 탭하거나 바깥(툴팁 밖)을 탭하면 닫힙니다. 장비·아르카나 상세 오버레이(`.item-panel`)도 하단 시트(`max-height: 68vh` 내부 스크롤, 패딩 10px 12px, 본문 11px)로 줄여 위쪽 메인 화면이 남도록 했습니다. 데스크톱(>680px)은 기존과 동일합니다.

### 캐릭터 추가·멀티 서버 방법

`scripts/update_characters.py` 의 `SERVERS`(서버명·serverId·아툴 race)와 `CHARACTERS` 목록에 `{"id": "영문id", "name": "닉네임", "server": "서버명"}` 한 줄을 추가하고 `python3 scripts/update_characters.py` 를 실행하면 됩니다. 아툴 PVP·육각형 스냅샷은 `data/atool_snapshot.json` 에 `"서버:닉네임"` 키로 넣습니다.

## 데이터 출처

1. **아이온2 공식 캐릭터 정보실 API (우선 소스)**
   - 검색: `https://api-search.plaync.com/aion2/search/v2/character?keyword=…&serverId=2003` (아리엘은 `serverId=1006`)
   - 정보: `https://aion2.plaync.com/api/character/info?lang=ko&serverId=…&characterId=…`
   - 장비: `https://aion2.plaync.com/api/character/equipment?lang=ko&serverId=…&characterId=…`
   - 장비 상세: `https://aion2.plaync.com/api/character/equipment/item?lang=ko&serverId=…&characterId=…&id=…&enchantLevel=…&slotPos=…` (기본 옵션·영혼 각인·마석·신석·세트 등)
   - 이미지: 공식 프로필 이미지 URL → HTTP/1.1 리다이렉트 → CDN JPEG 저장
2. **아툴(aion2tool.com) — 보조**
   - `POST https://www.aion2tool.com/api/character/search` → 전투력 서버 순위, 아툴 전투 점수(PVE). `race` 는 1=천족(아리엘), 2=마족(트리니엘)으로 공식 정보의 `raceId` 를 그대로 사용
   - 아툴 PVP 점수·등급·6축, 딜 스탯 육각형, 전투력 랭킹 퍼센트 → 2026-12-23 수동 확인 스냅샷(`data/atool_snapshot.json`)
   - 캐릭터 페이지 URL: `https://www.aion2tool.com/char/serverid=<serverId>/<닉네임>`
3. **스킬 상세(설명·쿨타임·특성·특화) — Shugo.GG 한국 스킬 페이지**
   - `https://shugo.gg/ko/skills/<class>` (gladiator·templar·assassin·ranger·sorcerer·elementalist·cleric·chanter·fighter) 9개 페이지를 `scripts/fetch_skill_details.py`로 한 번 긁어 `data/skill_details.json`에 저장
   - 공식 캐릭터 API(`/api/character/equipment`)의 `skill.skillList`에는 id·이름·분류·레벨·필요 레벨·아이콘·습득/장착 여부만 있고 스킬 설명이 없으며 공식 캐릭터 페이지 JS 번들에도 스킬 상세 엔드포인트가 없습니다. 아툴 API는 Cloudflare 403이라 서버측에서도 받지 못합니다
   - 30분 갱신 워크플로는 `data/skill_details.json` 파일을 읽기만 하므로 외부 사이트 상태와 무관하게 동작합니다

### 실시간 조회 / CORS 확인 결과

| 요청 주체 | 결과 |
| --- | --- |
| 브라우저(교차 출처 fetch, `Origin` 헤더 포함) → 공식 API | **403** (허용된 도메인만 CORS 허용 → 사이트에서 직접 호출 불가) |
| 브라우저 → 아툴 API | **403 Cloudflare challenge** ("Just a moment…") |
| 서버측 `curl`/Python (`Origin` 없음) → 공식 API | **200 JSON** (갱신 스크립트에서 사용) |
| 서버측 → 아툴 API | **200 JSON** (User-Agent·Referer 지정 시) |

따라서 브라우저에서 직접 실시간 조회는 불가능하고, **GitHub Actions(또는 서버측 스크립트)가 주기적으로 `data/characters.json`을 갱신**하는 구조를 씁니다.
페이지의 **🔄 실시간 새로고침** 버튼은 최신 `data/characters.json`을 다시 불러옵니다(갱신 실패 시 현재 데이터 유지).

> 더 즉시성이 필요한 경우: Cloudflare Worker 같은 프록시(예: `https://a2-proxy.<계정>.workers.dev/official?path=…`)를 두고 페이지의 `fetchData()` URL을 프록시로 바꾸면 브라우저 직접 실시간 조회도 가능합니다. (계정 생성·배포는 하지 않았습니다.)

## 자동 갱신 워크플로 활성화 (한 번만 해 주세요)

GitHub App(Pickle 연결)에 `workflows` 권한이 없어 `.github/workflows/update-characters.yml`을 저장소에 직접 올리지 못했습니다.
아래 방법 중 하나로 워크플로 파일을 추가하면 **30분마다**(`workflow_dispatch` 수동 실행 가능) 자동 갱신이 시작됩니다.

1. GitHub 웹에서 `rejoice0809/aion2-dashboard` → **Add file → Create new file** →
   파일명 `.github/workflows/update-characters.yml` → 아래 내용 붙여넣기 → Commit
2. 또는 Pickle GitHub 앱에 **Workflows** 권한을 추가한 뒤 말하면 Pickle이 커밋할 수 있습니다.

```yaml
name: Update AION2 Characters

on:
  schedule:
    - cron: "*/30 * * * *"
  workflow_dispatch: {}

permissions:
  contents: write

concurrency:
  group: update-characters
  cancel-in-progress: false

jobs:
  update:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - name: Fetch latest character data
        run: python scripts/update_characters.py
      - name: Commit if changed
        run: |
          git config user.name "aion2-bot"
          git config user.email "actions@users.noreply.github.com"
          git add data/characters.json assets
          git diff --cached --quiet || git commit -m "chore: update character data [skip ci]"
          git push
```

## 로컬 갱신

```bash
python3 scripts/update_characters.py
```

- 12캐릭(트리니엘 10명=서버 ID 2003, 아리엘 2명=서버 ID 1006)을 공식 검색 API로 찾아 정보·장비·이미지·장비 상세(4병렬 조회)를 갱신합니다. 전체 실행 시간 약 1분(로컬 측정 67초).
- 검색에서 정확 일치 캐릭터가 없으면 `status: "not_found"`로 기록되며, 나중에 검색되기 시작하면 자동으로 `ok`로 바뀝니다.
- 아툴 보조 API가 실패하면 기존 `atool` 값을 유지합니다.
