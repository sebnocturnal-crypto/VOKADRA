"""Wheel tagging shim. Metadata lives in pyproject.toml.

The package ships a compiled core (_core.*.pyd/.so) as package data, so a
wheel is only valid for one platform/Python. Declaring a binary distribution
makes setuptools emit a platform tag instead of py3-none-any.
"""

from setuptools import setup
from setuptools.dist import Distribution


class BinaryDistribution(Distribution):
    def has_ext_modules(self):
        return True


setup(distclass=BinaryDistribution)
