"""外からの採点（評価の実験。docs/evaluation.md、M15・#117）。

問題のセットを、比べる設定ごとにふだんの流れ（ランナー）で解かせ、マージしたあとの main を、役から隠した
受け入れテストで採点する。GitHub には触れず、手元の git（adapters.local_forge）で動かす。

層：ランナーの上に乗る（runner・adapters・core・roles を使う）。runner と server はこれを import しない。
作り物の回で役をこのプロセスの中で動かすため、agent（作り物の役の動かし方）も使う。
"""
