"""Teaches a small AI model from examples, and lets it answer. Needs PyTorch.

This runs as a program of its own, started by teach.py, because PyTorch is big and is
only installed for people who use teach(). It reads requests from standard input and
writes replies to standard output, one line of JSON each.

The model is Qwen2.5-0.5B-Instruct. It is never changed: teaching makes a small addition
(called a LoRA) for the upper half of its layers, and only that goes in the .brain file.
"""

import json
import math
import os
import queue
import random
import signal
import sys
import threading
import time

# Only replies may go to standard output, and PyTorch sometimes prints advice.
_output, sys.stdout = sys.stdout, sys.stderr

import torch
import torch.nn.functional as F
from safetensors import safe_open
from safetensors.torch import load_file, save_file
from tokenizers import Tokenizer

# Teaching
MAX_LINE_BYTES = 8 * 1024 * 1024  # keep in step with teach.MAX_LINE_BYTES
RANK = 8  # the size of the addition
STRENGTH = 2
SPEED = 1e-3
BATCH = 2
PLACES = 32
ROUNDS = 8  # at most this many times through the examples
LEARNED = 0.15  # stop when the average error is below this
CACHE = 400_000_000  # bytes to spend on remembering the work of the lower layers

# Answering
CALMER = 0.8  # use a little less of what was taught, which leaves more of what the model knew
CREATIVITY = 0.3
BOREDOM = 1.15  # makes words it has just used less likely, so it does not repeat itself forever
RECENT = 60
CHOICES = 40
LIKELY = 0.9
LONGEST_ANSWER = 600  # tokens, about 450 words
LONGEST_CHAT = 3000  # tokens. The oldest messages are left out after that.

START, END = "<|im_start|>", "<|im_end|>"


# The model

_buffer = torch.empty(0)


def _full(weights):
    """Weights at full precision. They are stored at half, which needs half the memory, but processors
    calculate much faster at full. The result is only good until the next call."""
    global _buffer
    if _buffer.numel() < weights.numel():
        _buffer = torch.empty(weights.numel())
    return _buffer[:weights.numel()].view(weights.shape).copy_(weights)


class _Multiply(torch.autograd.Function):
    """x @ weights.T for weights that are not being taught. In parts, to keep the buffer small."""

    PART = 8192

    @staticmethod
    def forward(context, x, weights):
        context.weights = weights
        return torch.cat([F.linear(x, _full(part)) for part in weights.split(_Multiply.PART)], -1)

    @staticmethod
    def backward(context, gradient):
        parts = zip(gradient.split(_Multiply.PART, -1), context.weights.split(_Multiply.PART), strict=True)
        return sum(piece @ _full(part) for piece, part in parts), None


def _multiply(x, weights):
    if len(x) == 1 and Layer.half_is_faster and not torch.is_grad_enabled():
        return torch.mv(weights, x[0].to(weights.dtype)).float()[None]
    return _Multiply.apply(x, weights)


class Layer:
    """One matrix of the model, plus what was taught."""

    half_is_faster = True

    def __init__(self, weights, bias=None):
        self.weights = weights
        self.bias = None if bias is None else bias.float()
        self.down = self.up = None

    def __call__(self, x):
        y = _multiply(x, self.weights)
        if self.bias is not None:
            y = y + self.bias
        if self.down is not None:
            y = y + (x @ self.down.T) @ self.up.T * STRENGTH
        return y


class Model:
    def __init__(self, folder):
        with open(os.path.join(folder, "config.json"), encoding="utf-8") as file:
            config = json.load(file)
        self.tokenizer = Tokenizer.from_file(os.path.join(folder, "tokenizer.json"))
        self.ends = {self.tokenizer.token_to_id(END), self.tokenizer.token_to_id("<|endoftext|>")}
        weights = load_file(os.path.join(folder, "model.safetensors"))
        self.words = weights["model.embed_tokens.weight"]
        self.last_norm = weights["model.norm.weight"].float()
        self.precision = config["rms_norm_eps"]
        self.head_size = config["hidden_size"] // config["num_attention_heads"]
        self.turns = config["rope_theta"] ** -(torch.arange(0, self.head_size, 2) / self.head_size)
        self.blocks = []
        for number in range(config["num_hidden_layers"]):
            start = f"model.layers.{number}."
            block = {name: Layer(weights[f"{start}{part}.{name}_proj.weight"],
                                 weights.get(f"{start}{part}.{name}_proj.bias"))
                     for part, names in (("self_attn", "qkvo"), ("mlp", ("gate", "up", "down"))) for name in names}
            block["norm1"] = weights[start + "input_layernorm.weight"].float()
            block["norm2"] = weights[start + "post_attention_layernorm.weight"].float()
            self.blocks.append(block)
        self.half = len(self.blocks) // 2
        self.taught = None  # the .brain file in use
        self.forget()
        self._choose_precision()

    def _choose_precision(self):
        """Not all processors are quick at half precision, so try both."""
        weights, x = self.blocks[0]["up"].weights, torch.ones(1, self.words.shape[1])
        times = {}
        with torch.no_grad():
            for half in (True, False) * 3:
                Layer.half_is_faster = half
                began = time.perf_counter()
                _multiply(x, weights)
                times[half] = time.perf_counter() - began
        Layer.half_is_faster = times[True] < times[False]

    def run(self, x, first=0, last=None, memory=None):
        """Pass text through some of the blocks. `memory` holds earlier text, so it is only read once."""
        length = len(x)
        before = memory[first][0].shape[1] if memory and memory[first] else 0
        angles = torch.arange(before, before + length)[:, None] * self.turns
        cos, sin = angles.cos(), angles.sin()

        def turn(values):
            a, b = values.chunk(2, -1)
            return torch.cat((a * cos - b * sin, b * cos + a * sin), -1)

        for number, block in list(enumerate(self.blocks))[first:last]:
            y = self._norm(x, block["norm1"])
            q, k, v = (block[name](y).view(length, -1, self.head_size).transpose(0, 1) for name in "qkv")
            q, k = turn(q), turn(k)
            if memory is not None:
                if memory[number]:
                    k, v = torch.cat((memory[number][0], k), 1), torch.cat((memory[number][1], v), 1)
                memory[number] = k, v
            shared = len(q) // len(k)
            mask = None
            if length > 1 and before:
                mask = torch.ones(length, before + length, dtype=torch.bool).tril(before)
            y = F.scaled_dot_product_attention(q, k.repeat_interleave(shared, 0), v.repeat_interleave(shared, 0),
                                               attn_mask=mask, is_causal=length > 1 and not before)
            x = x + block["o"](y.transpose(0, 1).reshape(length, -1))
            y = self._norm(x, block["norm2"])
            x = x + block["down"](F.silu(block["gate"](y)) * block["up"](y))
        return x

    def _norm(self, x, weights):
        return F.rms_norm(x, weights.shape, weights, self.precision)

    def read(self, tokens):
        return F.embedding(torch.tensor(tokens), self.words).float()

    def scores(self, x):
        """How likely each word is to come next."""
        return _multiply(self._norm(x, self.last_norm), self.words)

    def encode(self, text):
        return self.tokenizer.encode(text, add_special_tokens=False).ids

    # What was taught

    def taught_layers(self):
        return {f"{number}.{name}": layer for number, block in enumerate(self.blocks) if number >= self.half
                for name, layer in block.items() if isinstance(layer, Layer)}

    def forget(self):
        self.taught = None
        self.read_so_far, self.memory = [], [None] * len(self.blocks)
        for layer in self.taught_layers().values():
            layer.down = layer.up = None

    def use(self, path):
        stamp = os.stat(path).st_mtime_ns
        if self.taught == (path, stamp):
            return
        self.forget()
        layers = self.taught_layers()
        with safe_open(path, "pt") as file:
            # Check every shape from the file's listing first, so a .brain made for a
            # different model is refused before any of it is loaded into memory.
            for name, layer in layers.items():
                down = file.get_slice(f"{name}.down").get_shape()
                up = file.get_slice(f"{name}.up").get_shape()
                if tuple(down) != (RANK, layer.weights.shape[1]) or tuple(up) != (layer.weights.shape[0], RANK):
                    raise ValueError("wrong shape")
            for name, layer in layers.items():
                layer.down = file.get_tensor(f"{name}.down").float()
                layer.up = file.get_tensor(f"{name}.up").float()
        self.taught = path, stamp


# Teaching

def _learn(model, x, reply, share):
    """Work out how each value should change to make this reply more likely. Returns the error."""
    ends = x.detach().requires_grad_()
    total = 0
    # Scores for every word there is take a lot of memory, so do a few places in the text at a time.
    for part, words in zip(ends.split(PLACES), torch.tensor(reply).split(PLACES), strict=True):
        error = F.cross_entropy(model.scores(part), words, reduction="sum") / len(reply)
        (error / share).backward()
        total += error.item()
    x.backward(ends.grad)
    return total


def teach(model, examples, path, about, report):
    """`examples` are [question, answer] pairs. Returns the average error after each round."""
    model.forget()
    chance = torch.Generator().manual_seed(1)
    order = random.Random(1)
    values = []
    for layer in model.taught_layers().values():
        outputs, inputs = layer.weights.shape
        layer.down = (torch.randn(RANK, inputs, generator=chance) / math.sqrt(3 * inputs)).requires_grad_()
        layer.up = torch.zeros(outputs, RANK).requires_grad_()
        values += layer.down, layer.up

    # Each example is learned as it was written, and as people type in a hurry. The second way comes after
    # another example, which teaches it to leave earlier answers behind.
    lessons = []
    short = [example for example in examples if len("".join(example)) < 300]
    for question, answer in examples:
        reply = model.encode(answer + END)
        hurried = question.lower().rstrip("?!. ").replace("'", "") or question
        earlier = zip(("user", "assistant"), order.choice(short) if short else (), strict=False)  # may be empty
        ways = ([{"role": "user", "content": question}],
                [*({"role": role, "content": text} for role, text in earlier), {"role": "user", "content": hurried}])
        lessons.append([(model.encode(prompt(way)), reply) for way in ways])

    # The lower half never changes, so its work on each example can be kept.
    kept, size = {}, 0

    def lower_half(question, reply):
        nonlocal size
        key = tuple(question + reply)
        if key in kept:
            return kept[key].float()
        with torch.no_grad():
            x = model.run(model.read((question + reply)[:-1]), 0, model.half)
        if size < CACHE:
            kept[key] = x.to(torch.bfloat16)
            size += x.numel() * 2
        return x

    optimizer = torch.optim.AdamW(values, lr=SPEED, weight_decay=0.01)
    steps = ROUNDS * math.ceil(len(lessons) / BATCH)
    step, errors = 0, []
    for number in range(ROUNDS):
        order.shuffle(lessons)
        total = 0
        for at in range(0, len(lessons), BATCH):
            batch = lessons[at:at + BATCH]
            for group in optimizer.param_groups:
                group["lr"] = SPEED * min(1, (step + 1) / 5) * (1 - 0.9 * step / steps)
            for ways in batch:
                question, reply = ways[number % len(ways)]
                x = model.run(lower_half(question, reply), model.half)
                total += _learn(model, x[len(question) - 1:], reply, len(batch))
            torch.nn.utils.clip_grad_norm_(values, 1.0)
            optimizer.step()
            optimizer.zero_grad()
            step += 1
            report(100 * step // steps)
        errors.append(total / len(lessons))
        if errors[-1] < LEARNED:
            break

    tensors = {}
    for name, layer in model.taught_layers().items():
        layer.down, layer.up = layer.down.detach(), layer.up.detach()
        tensors[name + ".down"], tensors[name + ".up"] = layer.down.half(), (layer.up * CALMER).half()
    temporary = path + ".new"
    try:
        save_file(tensors, temporary, about)
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)  # after a successful replace it is already gone; after a failure, tidy up
        except OSError:
            pass
    model.forget()
    return errors


# Answering

def prompt(messages):
    return "".join(f"{START}{m['role']}\n{m['content']}{END}\n" for m in messages) + f"{START}assistant\n"


def answer(model, messages):
    """Yields the answer piece by piece."""
    rules = messages[:1] if messages[0]["role"] == "system" else []
    history = messages[len(rules):]
    tokens = model.encode(prompt(rules + history))
    while len(tokens) > LONGEST_CHAT and len(history) > 1:
        history = history[2:] if len(history) > 2 else history[-1:]
        tokens = model.encode(prompt(rules + history))
    if len(tokens) > LONGEST_CHAT:
        raise Problem("This message is too long for a taught AI.", "Send it in smaller parts.")

    # Skip the start of the chat if it was read for the last answer.
    same = 0
    while same < min(len(tokens) - 1, len(model.read_so_far)) and tokens[same] == model.read_so_far[same]:
        same += 1
    model.memory = [m and (m[0][:, :same], m[1][:, :same]) for m in model.memory] if same else [None] * len(model.blocks)
    model.read_so_far = tokens[:same]

    new, said, shown = tokens[same:], [], ""
    for _ in range(LONGEST_ANSWER):
        with torch.no_grad():
            x = model.run(model.read(new), memory=model.memory)
            scores = model.scores(x[-1:])[0]
        model.read_so_far += new
        if said:
            recent = torch.tensor(sorted(set(said[-RECENT:])))
            again = scores[recent]
            scores[recent] = torch.where(again > 0, again / BOREDOM, again * BOREDOM)
        best, which = (scores / CREATIVITY).topk(CHOICES)
        chances = best.softmax(-1)
        chances[chances.cumsum(0) - chances > LIKELY] = 0
        token = which[torch.multinomial(chances, 1)].item()
        if token in model.ends:
            break
        said.append(token)
        new = [token]
        text = model.tokenizer.decode(said)
        if not text.endswith("\ufffd"):  # half of a character, such as an emoji
            yield text[len(shown):]
            shown = text


class Problem(Exception):
    """Something to tell the user: a message and a hint."""


# Requests

def serve(folder, write):
    requests = queue.SimpleQueue()

    def listen():
        while True:
            line = sys.stdin.readline(MAX_LINE_BYTES + 2)
            if not line:
                break
            if len(line.encode("utf-8")) > MAX_LINE_BYTES + 1:
                os._exit(1)  # an oversized request: stopping tells VOKADRA, instead of hanging
            if not line.strip():
                continue
            try:
                requests.put(json.loads(line))
            except ValueError:
                os._exit(1)  # a request that cannot be read: stopping tells VOKADRA, instead of hanging silently
        os._exit(0)  # VOKADRA has ended

    threading.Thread(target=listen, daemon=True).start()
    model = None
    while True:
        request = requests.get()
        try:
            if model is None:
                model = Model(folder)
            if "examples" in request:
                last = -1

                def report(percent):
                    nonlocal last
                    if percent > last:
                        last = percent
                        write({"progress": percent})
                write({"errors": teach(model, request["examples"], request["file"], request["about"], report)})
            else:
                if request["file"]:
                    model.use(request["file"])
                else:
                    model.forget()
                for piece in answer(model, request["messages"]):
                    write({"piece": piece})
            write({"done": True})
        except Problem as problem:
            write({"problem": problem.args[0], "hint": problem.args[1]})
        except Exception as error:  # noqa: BLE001 - reported to the user, and the teacher carries on
            text = f"{type(error).__name__}: {error}"
            if isinstance(error, MemoryError) or "not enough memory" in text or "can't allocate" in text:
                write({"problem": "There is not enough free memory for the AI.",
                       "hint": "It needs about 2 GB. Close other programs, then try again."})
                model = None
            else:
                write({"problem": "The taught AI had a problem.", "hint": " ".join(text.split())[:300]})


def main():
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # VOKADRA handles Ctrl+C, then ends this program
    _output.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")

    def write(reply):
        line = json.dumps(reply) + "\n"
        if len(line.encode("utf-8")) > MAX_LINE_BYTES:
            line = json.dumps({"problem": "That reply was too large to send in one message."}) + "\n"
        _output.write(line)
        _output.flush()

    serve(sys.argv[1], write)


if __name__ == "__main__":
    main()
