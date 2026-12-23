"""Hinge Discover automation package.

Drives Hinge Discover on an adb-connected Android phone through accessibility
node dumps and label-based taps. Pure modules (location, openers, states) are
kept separate from the side-effecting adb layer (ui) and run loop (runner).
"""

__version__ = "0.1.0"
