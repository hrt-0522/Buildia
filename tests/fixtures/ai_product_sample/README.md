# ai_sample（作り物の AI のプロダクト）

Application Creator のテスト（`tests/runner/test_product_evals.py`）で、作り物の土台役が置くプロダクト。
文の気持ち（positive・negative・neutral）をモデルに分けさせる。モデルは作り物（`AI_SAMPLE_MODEL` が無ければ
`stub`。決まった答えを返す）。評価の問題のセットは `evals/suite.json`、採点は `evals/run.py`。
