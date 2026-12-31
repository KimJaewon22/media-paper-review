"""저장된 평가 결과(results/)를 낼 때의 모델과 강도. settings.STAGES를 고쳐도 평가 스크립트는 바뀌지 않는다."""
from paper_agent.settings import OPUS, SONNET, Stage

PAPER_MODEL = OPUS
SINGLE_EFFORT = "high"  # 비교군 A
REPAIR_MODEL = SONNET
CALLS_PER_PAPER = 8
STAGES = {
    "quick.single": Stage("claude", OPUS, SINGLE_EFFORT),
    "quick.verify": Stage("claude", OPUS, "medium"),
    "analyze": Stage("claude", OPUS, "medium"),
    "review_theory": Stage("claude", OPUS, "medium", "high"),
    "review_methods": Stage("claude", OPUS, "medium", "high"),
    "review_media": Stage("claude", OPUS, "medium", "high"),
    "verify": Stage("claude", OPUS, "medium"),
    "recheck": Stage("claude", OPUS, "medium"),
    "edit": Stage("claude", OPUS, "medium"),
    "figures": Stage("claude", OPUS, "medium"),
    "repair": Stage("claude", REPAIR_MODEL, "low"),
}
