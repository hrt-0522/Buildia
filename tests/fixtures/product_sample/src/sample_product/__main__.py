"""python -m sample_product <文>：言葉を数えて出す。送り先があれば、記録を OTLP で送ってから終わる。"""

import sys

from sample_product import jobs, telemetry


def main(argv: list[str]) -> int:
    tracer_provider = telemetry.provider()
    try:
        print(jobs.count_words(tracer_provider.get_tracer("sample_product"), " ".join(argv)))
    finally:
        tracer_provider.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
