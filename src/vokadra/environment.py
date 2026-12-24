"""How variables are stored while a program runs.

Variables live in frames, which are plain lists:

    [enclosing frame, call depth, value, value, ...]

The resolver decides ahead of time which slot each variable uses, so reading
one is a list lookup instead of a search by name. A function call gets a new
frame. So does each run of a block whose variables an inner function might
remember. Other blocks simply use slots in the frame they are already in.
"""

FIRST_SLOT = 2

# Marks a variable whose declaration has not run yet.
UNSET = object()
