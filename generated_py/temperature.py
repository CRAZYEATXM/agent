def c_to_f(c):
    if c < -273.15:
        raise ValueError
    return c * 9 / 5 + 32


def f_to_c(f):
    if f <= -459.67:
        raise ValueError
    return (f - 32) * 5 / 9
