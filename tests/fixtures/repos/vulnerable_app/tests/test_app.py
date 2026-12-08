from grading import grade


def test_grade_passes():
    assert grade(95, False, False, False, False, 10, []) == 5


def test_grade_fails():
    assert grade(50, False, False, False, False, 10, []) == 3


def test_without_assert():
    grade(70, True, False, False, False, 10, [])
