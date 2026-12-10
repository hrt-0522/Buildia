"""仕事 1 つにつき根のスパン 1 つ。評価の結果は、そのスパンの出来事 gen_ai.evaluation.result にする。"""

from opentelemetry.trace import Status, StatusCode, Tracer

EVALUATION_EVENT = "gen_ai.evaluation.result"


def count_words(tracer: Tracer, text: str) -> int:
    with tracer.start_as_current_span("job count_words") as span:
        try:
            words = len(text.split())
        except Exception as exc:
            span.set_status(Status(StatusCode.ERROR))
            span.set_attribute("error.type", type(exc).__qualname__)
            raise
        span.set_attribute("sample_product.words", words)
        span.add_event(
            EVALUATION_EVENT,
            {
                "gen_ai.evaluation.name": "not_empty",
                "gen_ai.evaluation.score.value": 1.0 if words else 0.0,
                "gen_ai.evaluation.score.label": "pass" if words else "fail",
            },
        )
        return words
