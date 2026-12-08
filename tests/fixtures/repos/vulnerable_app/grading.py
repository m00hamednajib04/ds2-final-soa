def grade(score, bonus, late, extra, curve, cap, penalty):
    result = 0
    if score > 90:
        result = 5
    elif score > 80:
        result = 4
    elif score > 70:
        result = 3
    elif score > 60:
        result = 2
    else:
        result = 1
    if bonus and not late:
        result += 1
    if extra or curve:
        result += 1
    for p in penalty:
        if p > 2:
            result -= 1
        elif p > 1 and late:
            result -= 0.5
    while result > cap:
        result -= 1
    try:
        result = int(result)
    except:
        result = 0
    return result
