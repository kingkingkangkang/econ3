"""오늘의 경제 3 — 설정값.

여기 값만 바꾸면 매체·모델·시간 등을 조정할 수 있어요.
"""
import os

# ── 시간 ────────────────────────────────────────────────
TIMEZONE = "Asia/Seoul"
SEND_HOUR = 8          # 카톡 받는 시각 (한국시간)
SEND_MINUTE = 0
MAX_WAIT_MINUTES = 30  # 일찍 끝나면 08:00까지 기다리는 최대 시간
AUTO_RUN_HOURS = (7, 12)  # 자동 실행(예약·외부 요청)이 뉴스를 만들어도 되는 시간: 07:00~11:59 한국시간
#                           GitHub 예약이 몇 시간 늦게 시작돼 새벽·밤에 카톡이 가는 걸 막아요

# ── 모델 ────────────────────────────────────────────────
# 수집·본문 찾기는 저렴한 Haiku, 점수 매기기·요약 쓰기는 Sonnet
COLLECT_MODEL = os.getenv("COLLECT_MODEL", "claude-haiku-5-5")
SOURCE_MODEL = os.getenv("SOURCE_MODEL", "claude-haiku-5-5")
SCORE_MODEL = os.getenv("SCORE_MODEL", "claude-sonnet-5-5")
WRITE_MODEL = os.getenv("WRITE_MODEL", "claude-sonnet-5-5")

# USD / 100만 토큰 (2026-10 기준 공식 가격표). 비용 추정용.
PRICES = {
    "claude-haiku-5-5": {
        "in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125,
        "long_in": 0.50, "long_out": 2.50, "long_cache_read": 0.05,
        "long_cache_write": 0.625, "long_threshold": 100_000,
    },
    "claude-sonnet-5-5": {
        "in": 2.0, "out": 10.0, "cache_read": 0.10, "cache_write": 2.50,
    },
}
WEB_SEARCH_PRICE = 0.01  # 검색 1회당 USD

# ── 이슈 고르기용 매체 (제목·첫 문단 수집) ─────────────────
# WSJ, FT, The Economist, Barron's, Reuters, AP, The Guardian, BBC는 Anthropic의 자동 접근을
# 막아두어서 Claude API로 검색할 수 없어요 (2026-11 확인). Reuters·AP 기사는 Yahoo Finance에
# 함께 실리는 경우가 많아서 그쪽으로 읽을 수 있어요.
# 매체를 추가해도 막힌 곳이면 실행 중에 자동으로 빠져요.
OUTLETS = [
    # domain,              이름,               유료?
    ("bloomberg.com",      "Bloomberg",        True),
    ("asia.nikkei.com",    "Nikkei Asia",      True),
    ("cnn.com",            "CNN Business",     True),
    ("cnbc.com",           "CNBC",             False),
    ("finance.yahoo.com",  "Yahoo Finance",    False),
]
OUTLET_DOMAINS = [d for d, _, _ in OUTLETS]

# 1단계: 본문 전체를 읽을 수 있는 무료 매체 (코드가 직접 읽어요)
FULLTEXT_FREE_DOMAINS = ["finance.yahoo.com", "cnbc.com"]

# 2단계: 원래 발표 자료 (목록 페이지 주소는 web_fetch가 열 수 있게 프롬프트에 넣어요)
PRIMARY_SOURCES = [
    ("bls.gov",            "미국 노동통계국(BLS)", "물가(CPI·PPI), 고용보고서",
     "https://www.bls.gov/bls/newsrels.htm"),
    ("bea.gov",            "미국 경제분석국(BEA)", "GDP, 개인소득·소비(PCE)",
     "https://www.bea.gov/news/current-releases"),
    ("ustr.gov",           "미국 무역대표부(USTR)", "관세, 무역협상",
     "https://ustr.gov/about-us/policy-offices/press-office/press-releases"),
    ("federalreserve.gov", "연준(Fed)", "FOMC 성명서, 의사록",
     "https://www.federalreserve.gov/newsevents/pressreleases.htm"),
    ("businesswire.com",   "Business Wire", "기업 실적 보도자료",
     "https://www.businesswire.com/newsroom"),
]
PRIMARY_DOMAINS = [d for d, *_ in PRIMARY_SOURCES]

# 3단계 기사 링크: 사람이 무료로 볼 수 있는 매체 우선 (앞쪽일수록 우선)
HUMAN_FREE_LINK_DOMAINS = ["finance.yahoo.com", "cnbc.com"]

# ── 선정 규칙 ───────────────────────────────────────────
CATEGORIES = ["macro", "market", "corporate"]
CATEGORY_LABELS = {"macro": "거시·정책", "market": "시장", "corporate": "기업·산업"}
EVENT_RANK = {"decision": 0, "statement": 1, "analysis": 2}
# 점수표 (합계 100). prompts.py의 score_prompt 설명과 함께 바꿔요.
SCORE_WEIGHTS = {"impact": 40, "korea": 25, "novelty": 20, "followup": 15}
SCORE_LABELS = {"impact": "파급력", "korea": "한국 연관성", "novelty": "새로움", "followup": "후속성"}  # 동점일 때: 발표·결정 > 발언·전망 > 해설
WEAK_SCORE = 50          # 분야 최고점이 이보다 낮으면 다른 분야 차점으로 채워요
MAX_PER_CATEGORY = 2     # 한 분야 최대 개수
MAX_SOURCING_ATTEMPTS = 8  # 본문 찾기를 시도할 이슈 최대 개수 (비용 상한)
TIE_SCORE_GAP = 3        # 1등과 이 점수 이내면 '점수가 비슷한' 그룹: 발표·결정 > 발언·전망 > 분석 → 더 최근 → 점수 순
RECENT_MIN_HOURS = 6     # 둘 다 정확한 시각을 알 때, 이만큼 이상 차이 나야 '더 최근'으로 봐요
#                          날짜만 알면 이틀 이상 차이 날 때만 비교 (매체마다 날짜 기준 시간대가 달라서)
EVENT_KIND_KO = {"decision": "실제 발표·결정", "statement": "발언·전망", "analysis": "분석·해설"}
TIER3_MIN_OUTLETS = 3    # 3단계(특이사항) 허용 최소 매체 수

# ── 도구 한도 ───────────────────────────────────────────
# 후보 수집은 분야별로 나눠 검색해요 (한 번에 몰아서 하면 토큰이 크게 늘어요)
COLLECT_GROUPS = {
    "macro": "Federal Reserve / interest rates, inflation (CPI, PCE, PPI), jobs report, GDP, tariffs & trade, US-China",
    "market": "US stocks (S&P 500, Nasdaq, Dow), Treasury yields, dollar and FX (incl. Korean won, yen, yuan), oil & commodities, crypto",
    "corporate": "AI & semiconductors (Nvidia, TSMC, Samsung, SK hynix), big tech, major earnings, autos/EV/batteries",
}
COLLECT_SEARCHES_PER_GROUP = 3
SOURCE_MAX_SEARCHES = 2
FETCH_MAX_CONTENT_TOKENS = 7000   # (현재 미사용: 본문은 코드가 직접 읽어요)
MAX_PAUSE_CONTINUATIONS = 6

# ── 출력 ────────────────────────────────────────────────
DOCS_DIR = os.getenv("DOCS_DIR", "docs")
SITE_TITLE = "오늘의 경제 3"
KAKAO_TEXT_LIMIT = 200
