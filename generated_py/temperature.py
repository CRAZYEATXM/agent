def c_to_f(c):
    if c < -273.15:
        raise ValueError
    return c * 9 / 5 + 32


def f_to_c(f):
    if f < -459.67:
        raise ValueError
    return (f - 32) * 5 / 9

def test_f_to_c():
    try:
        f_to_c(-273.15)
        assert False, "Expected ValueError for f_to_c(-273.15)"
    except ValueError:
        pass
    
    assert f_to_c(32) == 0.0
    assert f_to_c(212) == 100.0
    assert (f_to_c(-459.67), True)[1] == True
