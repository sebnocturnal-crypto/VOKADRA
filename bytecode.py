"""Would a bytecode VM make VOKADRA faster? python benchmarks/bytecode.py

This runs `loop` and `fib` on three small VMs written in Python, to compare with run.py.
The programs are translated by hand. The VMs skip things a real one needs, such as error
messages, so they show the best a VM could do here.

- stack: the classic design, with one small step per instruction.
- register: bigger instructions that name their variables, so there are far fewer steps.
- register, full size: the same, but choosing between 40 instructions rather than 9. Python
  has no quick way to jump to the right one, so every instruction checks the ones before it.
"""

import time

def stack_vm(code, constants, functions, size):
    stack, frame, calls, position = [], [None] * size, [], 0
    push, pop = stack.append, stack.pop
    while True:
        op, arg = code[position]
        position += 1
        if op == 0:  # push a variable
            push(frame[arg])
        elif op == 1:  # push a constant
            push(constants[arg])
        elif op == 2:  # less than
            b, a = pop(), pop()
            if not ((type(a) is int or type(a) is float) and (type(b) is int or type(b) is float)):
                raise TypeError
            push(a < b)
        elif op == 3:  # jump if false
            if pop() is False:
                position = arg
        elif op == 4:  # add
            b, a = pop(), pop()
            if not ((type(a) is int or type(a) is float) and (type(b) is int or type(b) is float)):
                raise TypeError
            push(a + b)
        elif op == 5:  # subtract
            b, a = pop(), pop()
            if not ((type(a) is int or type(a) is float) and (type(b) is int or type(b) is float)):
                raise TypeError
            push(a - b)
        elif op == 6:  # store a variable
            frame[arg] = pop()
        elif op == 7:  # jump
            position = arg
        elif op == 8:  # push a function
            push(functions[arg])
        elif op == 9:  # call with one value
            value, function = pop(), pop()
            if len(calls) > 5000:
                raise RecursionError
            calls.append((code, position, frame))
            code, frame, position = function, [value], 0
        elif op == 10:  # return
            code, position, frame = calls.pop()
        else:  # stop
            return frame, stack


def register_vm(code, functions, frame, extra=False):
    """`extra` is whether to act as if there were 40 instructions."""
    calls, position = [], 0
    while True:
        op, a, b, c = code[position]
        position += 1
        if extra:
            # Half of the other instructions are checked first, as they would be on average.
            if op == 100: pass
            elif op == 101: pass
            elif op == 102: pass
            elif op == 103: pass
            elif op == 104: pass
            elif op == 105: pass
            elif op == 106: pass
            elif op == 107: pass
            elif op == 108: pass
            elif op == 109: pass
            elif op == 110: pass
            elif op == 111: pass
            elif op == 112: pass
            elif op == 113: pass
            elif op == 114: pass
        if op == 0:  # jump unless variable < number
            x = frame[a]
            if not (type(x) is int or type(x) is float):
                raise TypeError
            if not x < b:
                position = c
        elif op == 1:  # variable = variable + number
            x = frame[b]
            if not (type(x) is int or type(x) is float):
                raise TypeError
            frame[a] = x + c
        elif op == 2:  # variable = variable + variable
            x, y = frame[b], frame[c]
            if not ((type(x) is int or type(x) is float) and (type(y) is int or type(y) is float)):
                raise TypeError
            frame[a] = x + y
        elif op == 3:  # jump
            position = a
        elif op == 4:  # variable = variable - number
            x = frame[b]
            if not (type(x) is int or type(x) is float):
                raise TypeError
            frame[a] = x - c
        elif op == 5:  # variable = function(variable)
            if len(calls) > 5000:
                raise RecursionError
            calls.append((code, position, frame, a))
            code, frame, position = functions[b], [frame[c], None, None], 0
        elif op == 6:  # return variable
            value = frame[a]
            code, position, frame, a = calls.pop()
            frame[a] = value
        elif op == 7:  # return variable + variable
            x, y = frame[a], frame[b]
            if not ((type(x) is int or type(x) is float) and (type(y) is int or type(y) is float)):
                raise TypeError
            code, position, frame, a = calls.pop()
            frame[a] = x + y
        else:  # stop
            return frame


STACK_LOOP = [(1, 0), (6, 0), (1, 0), (6, 1), (0, 1), (1, 1), (2, 0), (3, 17), (0, 0), (0, 1), (4, 0), (6, 0),
              (0, 1), (1, 2), (4, 0), (6, 1), (7, 4), (11, 0)]
STACK_FIB = [(0, 0), (1, 0), (2, 0), (3, 6), (0, 0), (10, 0), (8, 0), (0, 0), (1, 1), (5, 0), (9, 1), (8, 0), (0, 0),
             (1, 0), (5, 0), (9, 1), (4, 0), (10, 0)]
LOOP = [(0, 1, 1000000, 4), (2, 0, 0, 1), (1, 1, 1, 1), (3, 0, 0, 0), (8, 0, 0, 0)]
FIB = [(0, 0, 2, 2), (6, 0, 0, 0), (4, 1, 0, 1), (5, 1, 0, 1), (4, 2, 0, 2), (5, 2, 0, 2), (7, 1, 2, 0)]


def show(name, work, expected):
    best = None
    for _ in range(5):
        began = time.perf_counter()
        result = work()
        took = time.perf_counter() - began
        best = took if best is None else min(best, took)
        assert result == expected
    print(f"{name:28} {best * 1000:7.0f} ms")


show("loop, stack", lambda: stack_vm(STACK_LOOP, [0, 1000000, 1], [], 2)[0][0], 499999500000)
show("loop, register", lambda: register_vm(LOOP, [], [0, 0])[0], 499999500000)
show("loop, register, full size", lambda: register_vm(LOOP, [], [0, 0], True)[0], 499999500000)
start = [(8, 0), (1, 2), (9, 1), (11, 0)]
show("fib,  stack", lambda: stack_vm(start, [2, 1, 27], [STACK_FIB], 1)[1][0], 196418)
start = [(5, 1, 0, 0), (8, 0, 0, 0)]
show("fib,  register", lambda: register_vm(start, [FIB], [27, None])[1], 196418)
show("fib,  register, full size", lambda: register_vm(start, [FIB], [27, None], True)[1], 196418)
