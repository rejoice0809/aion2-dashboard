# 아이온2 — 트리니엘 내 캐릭터 정보 (aion2-dashboard)

`https://aion2-dashboard.rejoice.kr/` — 아이온2 **트리니엘** 서버 7캐릭터(찡아·해나리·정단비·까스활명수·펜잘·알마겔·부루펜)의 정보 대시보드.

## 구조

| 경로 | 설명 |
| --- | --- |
| `index.html` | 정적 대시보드 (다크 게이밍 UI, 직업 필터·정렬, 상세 모달, 실시간 새로고침) |
| `data/characters.json` | 캐릭터 스냅샷 데이터 (공식 API 조회 + 아툴 스코어 보강) |
| `data/atool_snapshot.json` | 아툴(aion2tool.com) 페이지에서 2026-12-23 직접 확인한 PVP 점수·랭킹·딜 스탯 육각형 |
| `assets/*.jpg` | 공식 프로필 이미지 (512×512, 로컬 보관 → hotlink/CORS 차단 없음) |
| `scripts/update_characters.py` | 공식 API에서 최신 정보를 조회해 `data/characters.json`·이미지를 갱신하는 스크립트 |
| `CNAME` | `aion2-dashboard.rejoice.kr` (유지) |

## 데이터 출처

1. **아이온2 공식 캐릭터 정보실 API (우선 소스)**
   - 검색: `https://api-search.plaync.com/aion2/search/v2/character?keyword=…&serverId=2003`
   - 정보: `https://aion2.plaync.com/api/character/info?lang=ko&serverId=2003&characterId=…`
   - 장비: `https://aion2.plaync.com/api/character/equipment?lang=ko&serverId=2003&characterId=…`
   - 이미지: 공식 프로필 이미지 URL → HTTP/1.1 리다이렉트 → CDN JPEG 저장
2. **아툴(aion2tool.com) — 보조**
   - `POST https://www.aion2tool.com/api/character/search` → 전투력 서버 순위, 아툴 전투 점수(PVE)
   - 아툴 PVP 점수·등급·6축, 딜 스탯 육각형, 전투력 랭킹 퍼센트 → 2026-12-23 수동 확인 스냅샷(`data/atool_snapshot.json`)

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

- 7캐릭(트리니엘=서버 ID 2003)을 공식 검색 API로 찾아 정보·장비·이미지를 갱신합니다.
- `찡아`는 트리니엘 서버에서 정확 일치 캐릭터가 검색되지 않아 `status: "not_found"`로 기록되며(유사 닉네임 `찡찡아` 안내), 나중에 검색되기 시작하면 자동으로 `ok`로 바뀝니다.
- 아툴 보조 API가 실패하면 기존 `atool` 값을 유지합니다.
