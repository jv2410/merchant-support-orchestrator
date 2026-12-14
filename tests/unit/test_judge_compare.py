"""Judge agreement: judge vs judge and judge vs human labels, computed offline."""

import json

from evals.judge_compare import against_humans, compare, stats


def _judge(tmp_path, name, grades):
    rows = [{"id": i, "correctness": c, "groundedness": g} for i, (c, g) in grades.items()]
    path = tmp_path / name
    path.write_text(json.dumps({"scenarios": rows}))
    return path


def test_stats_exact_within_one_and_mae():
    assert stats([(5, 5), (4, 5), (1, 5)]) == {"n": 3, "exact": 0.33, "within_1": 0.67, "mae": 1.67}


def test_compare_two_judges_scenario_by_scenario(tmp_path):
    a = _judge(tmp_path, "a.json", {"S01": (3, 5), "S02": (5, 1)})
    b = _judge(tmp_path, "b.json", {"S01": (2, 3), "S02": (5, 5)})
    result = compare(a, b)
    assert result["correctness"] == {"n": 2, "exact": 0.5, "within_1": 1.0, "mae": 0.5}
    assert result["groundedness"]["exact"] == 0.0
    assert result["scenarios"][1] == {
        "id": "S02",
        "correctness_a": 5,
        "groundedness_a": 1,
        "correctness_b": 5,
        "groundedness_b": 5,
    }


def test_against_humans_uses_only_labelled_rows(tmp_path):
    judge = _judge(tmp_path, "j.json", {"S01": (4, 5), "S02": (5, 5)})
    labels = {"S01": {"correctness": "4", "groundedness": "3"}}
    result = against_humans(judge, labels)
    assert result["correctness"] == {"n": 1, "exact": 1.0, "within_1": 1.0, "mae": 0.0}
    assert result["groundedness"]["mae"] == 2.0
