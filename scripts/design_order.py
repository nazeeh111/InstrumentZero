"""Find an order of the existing measurements before drawing any cases."""

from itertools import permutations

import numpy as np

from instrumentzero.arena import bracket
from instrumentzero.arena.kernel import TIMES, information


def design_score(order):
    # Scale drift (mm/min) and pulse amplitude (mm/N) by the midpoints
    # of the original signed test ranges. A small eigenvalue means there
    # is a combination of time and load history that is hard to see.
    scales = np.array([0.20, 0.18])
    eigenvalues = np.linalg.eigvalsh(information(order) * np.outer(scales, scales))
    return eigenvalues[:, 0]


def search():
    candidates = sorted(set(permutations(bracket.SCHEDULE[1:])))
    return max(
        (("zero", *order) for order in candidates), key=lambda order: round(min(design_score(order)), 10)
    )


if __name__ == "__main__":
    print("One-step then exponential time constants", TIMES)
    for schedule in (bracket.SCHEDULE, search()):
        print(schedule, design_score(schedule))
