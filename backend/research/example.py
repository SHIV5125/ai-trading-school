"""An example to copy: how to test an idea with the toolkit. The signal here is random, so it must fail.

Run from backend: python -m research.example --check   (checks only)
                  python -m research.example           (the result)
"""
import numpy as np

from research.toolkit import DAYS, FIRST, newest_known, test_signal, unusual

# 1. Get the information: one value per date. Real programs download it here, for example with toolkit.get(url).
random = np.random.default_rng(1)
values = {str(np.datetime64(FIRST + d, "D")): random.normal() for d in range(DAYS)}

# 2. Say when each value was public. This one is published one day later.
signal = unusual(newest_known(values, days_late=1))

# 3. Test one claim: an unusually high value is followed by rising prices on the next day.
test_signal("Random numbers", signal, ahead=1)
