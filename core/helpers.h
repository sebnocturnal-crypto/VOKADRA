/* Small pieces of _core.pyx that need plain C. */
#include <Python.h>

/* Integers of up to 30 bits, which is nearly all of them, can be read without asking Python. */
#if PY_VERSION_HEX >= 0x030C0000
#define vk_is_small(o) PyUnstable_Long_IsCompact((PyLongObject *)(o))
#define vk_small(o) PyUnstable_Long_CompactValue((PyLongObject *)(o))
#else
#define vk_is_small(o) (Py_SIZE(o) >= -1 && Py_SIZE(o) <= 1)
#define vk_small(o) ((Py_ssize_t)Py_SIZE(o) * (Py_ssize_t)((PyLongObject *)(o))->ob_digit[0])
#endif

/* How much of the C stack is in use. Every thread has its own. The stack grows toward lower addresses.
   `vk_top` is where VOKADRA was entered, and `vk_floor` is as far down as it may go. */
#ifdef _MSC_VER
#define VK_THREAD __declspec(thread)
#else
#define VK_THREAD _Thread_local
#endif
static VK_THREAD char *vk_top = 0;
static VK_THREAD char *vk_floor = 0;
#define VK_FIRST_STACK (400 * 1024)

static inline void vk_enter(void) {
    char here;
    if (!vk_floor) {
        vk_top = &here;
        vk_floor = vk_top - VK_FIRST_STACK;
    }
}

static inline void vk_use_stack(Py_ssize_t size) {
    char here;
    vk_top = &here;
    vk_floor = vk_top - size;
}

static inline int vk_stack_is_full(void) {
    char here;
    return &here < vk_floor;
}

/* Next time, leave this stack a little earlier. See `enter` in _core.pyx. */
static inline void vk_leave_earlier(void) {
    if (vk_top - vk_floor > 48 * 1024) vk_floor = vk_top - (vk_top - vk_floor) / 10 * 9;
}

/* Takes over the reference to `value`. */
static inline void vk_put(PyObject *list, Py_ssize_t slot, PyObject *value) {
    PyObject *old = PyList_GET_ITEM(list, slot);
    PyList_SET_ITEM(list, slot, value);
    Py_XDECREF(old);
}

/* Every call needs a frame, so a few used ones of each size are kept. Their places are all empty. */
#define VK_SIZES 16
#define VK_KEPT 24
static PyObject *vk_kept[VK_SIZES][VK_KEPT];
static int vk_kept_count[VK_SIZES];

static inline PyObject *vk_new_frame(Py_ssize_t size) {
    if (size < VK_SIZES && vk_kept_count[size]) return vk_kept[size][--vk_kept_count[size]];
    return PyList_New(size);
}

/* For a frame that the caller is about to let go of. */
static inline void vk_reuse_frame(PyObject *frame) {
    Py_ssize_t size = PyList_GET_SIZE(frame), i;
    if (Py_REFCNT(frame) != 1 || size >= VK_SIZES || vk_kept_count[size] == VK_KEPT) return;
    for (i = 0; i < size; i++) {
        PyObject *value = PyList_GET_ITEM(frame, i);
        PyList_SET_ITEM(frame, i, NULL);
        Py_XDECREF(value);
    }
    if (vk_kept_count[size] < VK_KEPT) {  /* letting go of a value can free other frames */
        Py_INCREF(frame);
        vk_kept[size][vk_kept_count[size]++] = frame;
    }
}

/* Called from pause with the GIL released. Merely releasing and at once
   retaking the GIL can starve the main thread for seconds: it wakes, loses
   the race to this spinning thread, and sleeps again, so a Ctrl-C meant for
   it is never delivered. Yielding widens the window, and every 256th pause
   (about every 1.28 million ticks) this thread sleeps for a millisecond,
   which guarantees the main thread a turn. */

#ifdef _WIN32
void __stdcall Sleep(unsigned long);
#else
#include <sched.h>
#include <time.h>
#endif
static inline void vk_yield(void) {
    static VK_THREAD int pauses;
    if (++pauses < 256) {
#ifdef _WIN32
        Sleep(0);
#else
        sched_yield();
#endif
        return;
    }
    pauses = 0;
#ifdef _WIN32
    Sleep(1);
#else
    {
        struct timespec nap = {0, 1000000};
        nanosleep(&nap, NULL);
    }
#endif
}
