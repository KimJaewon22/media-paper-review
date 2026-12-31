"""모델, 추론 강도, 호출 상한을 한 곳에서 관리한다."""
from typing import NamedTuple

OPUS = "claude-opus-5-6"
SONNET = "claude-sonnet-5-6"


class Stage(NamedTuple):
    cli: str          # "claude" 또는 "codex"
    model: str        # codex는 비워 두면 Codex 기본 모델
    effort: str
    hard: str = ""    # 심사 단계만: 원고 분석이 어렵다고 표시한 곳이 있으면 이 강도


# 단계마다 어떤 CLI와 모델을 쓰는지 정하는 유일한 표. 한 줄만 고치면 그 단계가 바뀐다. 앱을 다시 켜야 적용된다.
# 원고 전문을 읽는 단계의 모델이 서로 다르면 캐시를 나눠 쓰지 못해 구독 한도를 더 빨리 쓴다.
STAGES = {
    # 통합 검토
    "base": Stage("claude", OPUS, "high"),              # 기본 심사: 전문과 코드 점검, 그림, 문헌을 받아 지적을 낸다
    "expert_methods": Stage("claude", OPUS, "high"),    # 방법·통계 전문가: 기본 심사가 빠뜨린 것만. 갈림길이 고를 때만
    "expert_theory": Stage("claude", OPUS, "high"),     # 이론·문헌 전문가: 위와 같다
    "unified.verify": Stage("claude", OPUS, "medium"),  # 검증: 판정, 중복, 우선순위, 총평을 한 번에
    # 빠른 검토(예전 방식)
    "quick.single": Stage("claude", OPUS, "high"),      # 단일 검토: 전문을 읽고 지적을 낸다
    "quick.verify": Stage("claude", OPUS, "medium"),    # 검증: 지적을 원고에 다시 대조한다
    # 정밀 검토(예전 방식)
    "analyze": Stage("claude", OPUS, "medium"),         # 원고 분석: 연구문제, 핵심 주장, 위험한 곳
    "review_theory": Stage("claude", OPUS, "medium", "high"),   # 이론 심사
    "review_methods": Stage("claude", OPUS, "medium", "high"),  # 방법 심사
    "review_media": Stage("claude", OPUS, "medium", "high"),    # 미디어 맥락 심사
    "verify": Stage("claude", OPUS, "medium"),          # 검증
    "recheck": Stage("claude", OPUS, "medium"),         # 재확인: 일부만 맞은 중대 지적
    "edit": Stage("claude", OPUS, "medium"),            # 편집: 병합, 순서, 총평
    # 선행연구 PDF를 넣었을 때만 1회. 원고 검토가 끝난 뒤에 돈다
    "compare_own": Stage("claude", OPUS, "medium"),
    # 공통
    "figures": Stage("claude", OPUS, "medium"),         # 그림 읽기
    "repair": Stage("claude", SONNET, "low"),           # 형식 수리: JSON 형식만 고친다
}
STAGE_LABELS = {"base": "기본 심사", "expert_methods": "방법·통계 전문가", "expert_theory": "이론·문헌 전문가",
                "single": "단일 검토", "analyze": "원고 분석", "review_theory": "이론 심사", "review_methods": "방법 심사",
                "review_media": "미디어 맥락 심사", "verify": "검증", "recheck": "재확인", "edit": "편집",
                "figures": "그림 읽기", "repair": "형식 수리",
                "compare_own": "선행연구 비교"}
CLI_LABELS = {"claude": "Claude", "codex": "Codex"}
PROVIDERS = {"claude": "Anthropic", "codex": "OpenAI"}
EFFORTS = {"claude": ("low", "medium", "high", "xhigh", "max"),       # claude --help (2.1.357)
           "codex": ("minimal", "low", "medium", "high", "xhigh")}    # Codex 공식 설정 예시
# 이미지를 첨부할 수 있다고 확인한 CLI. 그림 읽기에는 여기 있는 것만 적을 수 있다.
IMAGE_CLIS = ("claude", "codex")  # 같은 이미지를 읽는지 실제 호출로 1회씩 확인했다
QUICK_STAGES = ("quick.single", "quick.verify", "figures", "repair")
PRECISE_STAGES = ("analyze", "review_theory", "review_methods", "review_media", "verify", "recheck", "edit",
                  "figures", "repair")
UNIFIED_STAGES = ("base", "expert_methods", "expert_theory", "unified.verify", "figures", "repair")
MODE_STAGES = {"unified": UNIFIED_STAGES, "quick": QUICK_STAGES, "precise": PRECISE_STAGES}


def stage(mode: str, name: str, stages: dict | None = None) -> Stage:
    """"방식.이름" 줄(quick.verify, unified.verify)이 있으면 그 줄을 쓴다."""
    stages = STAGES if stages is None else stages
    return stages.get(f"{mode}.{name}") or stages[name]


def validate_stages(stages: dict | None = None) -> None:
    """표를 잘못 적으면 앱을 켤 때 바로 알린다."""
    required = QUICK_STAGES + PRECISE_STAGES + (
        (*UNIFIED_STAGES, "compare_own") if stages is None else ())  # 평가용 고정 표에는 없는 줄이다
    stages = STAGES if stages is None else stages
    problems = [f"{name}: 줄이 없습니다" for name in required if name not in stages]
    for name, row in stages.items():
        if row.cli not in EFFORTS:
            problems.append(f"{name}: 모르는 CLI '{row.cli}' (claude 또는 codex)")
            continue
        for effort in (row.effort, row.hard or row.effort):
            if effort not in EFFORTS[row.cli]:
                problems.append(f"{name}: {row.cli}에 없는 추론 강도 '{effort}' ({', '.join(EFFORTS[row.cli])})")
        if row.cli == "claude" and not row.model:
            problems.append(f"{name}: claude 단계는 모델 이름이 필요합니다")
        if name == "figures" and row.cli not in IMAGE_CLIS:
            problems.append(f"figures: {row.cli}는 그림을 읽는다고 확인하지 못했습니다 ({', '.join(IMAGE_CLIS)}만 가능)")
    if problems:
        raise ValueError("settings.py의 STAGES 표가 잘못되었습니다. " + "; ".join(dict.fromkeys(problems)))


def required_clis(mode: str, stages: dict | None = None, compare: bool = False) -> tuple[str, ...]:
    """이 검토 방식에서 로그인이 필요한 CLI. 표에 적힌 것만이다. compare는 선행연구를 넣었을 때다."""
    names = MODE_STAGES[mode] + (("compare_own",) if compare else ())
    return tuple(dict.fromkeys(stage(mode, n, stages).cli for n in names))


def providers(mode: str, stages: dict | None = None, compare: bool = False) -> list[str]:
    """원고(와 선행연구)가 실제로 가는 곳."""
    return sorted(PROVIDERS[c] for c in required_clis(mode, stages, compare))


TOTAL_CALL_CAP = 150  # 평가용 누계. 장부가 막는다.
APP_DAILY_CAP = 40  # 앱은 하루(이 PC의 자정 기준)로 따로 센다. claude와 codex를 함께 센다.
CALLS_PER_PAPER = 9  # 그림 읽기가 없으면 1회 적다
QUICK_CALLS_PER_PAPER = 4  # 그림 읽기 + 단일 호출 + 검증 + 형식 수리 1회
UNIFIED_MAIN_CALLS = 5  # 그림 읽기 + 기본 심사 + 전문가 2명 + 검증. 보통은 기본 심사와 검증 2회다
UNIFIED_REPAIRS = 2  # 형식 수리의 몫. 하나는 검증이 쓰도록 남긴다
UNIFIED_CALLS_PER_PAPER = UNIFIED_MAIN_CALLS + UNIFIED_REPAIRS  # 그림 읽기가 없으면 1회 적다
UNIFIED_EXPERTS = ("methods", "theory")  # 갈림길이 고를 수 있는 전문가. 측정한 뒤 끌 전문가를 여기서 뺀다
CALL_TIMEOUT = 900
MAX_OUTPUT_TOKENS = 48_000  # 추론 토큰도 이 한도에 포함된다
MAX_LIT_PER_CLAIM = 5
# 관련 문헌 재순위(rag/rerank.py). 켜는 기준은 docs/decisions/017-reranker.md. 앱을 다시 켜야 적용된다.
RERANK = False
RERANK_CANDIDATES = 30  # 하한과 원고 자신 제외를 거친 후보 중 다시 대조할 수
RERANK_MAX_LENGTH = 512  # 질의와 문헌을 합친 토큰 수. 넘으면 잘린다
