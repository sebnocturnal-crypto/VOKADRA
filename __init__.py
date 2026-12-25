"""The VOKADRA programming language."""

import sys

__version__ = "0.10.0"

# VOKADRA integers have no size limit, but Python refuses to convert very long
# ones to and from text unless told otherwise.
sys.set_int_max_str_digits(0)
