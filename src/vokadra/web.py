"""Internet access, and the fetch() built-in."""

import http
import http.client
import json
import queue
import socket
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .json_text import to_json
from .values import OperationError, need, to_source, to_text, type_name

MAX_BACKGROUND_QUEUE = 32  # pieces waiting for the main thread
MAX_DOWNLOAD = 10_000_000  # bytes
TIMEOUT = 30  # seconds of silence before giving up
OPTIONS = ("method", "headers", "query", "body")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")

ADDRESS_HINT = 'Use a full web address, like "https://example.com".'


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follows redirects, but never passes keys on to a different site."""

    def redirect_request(self, request, response, code, message, headers, address):
        following = super().redirect_request(request, response, code, message, headers, address)
        if following:
            _check_address(following.full_url)
            if _site(request.full_url)[0] == "https" and _site(following.full_url)[0] != "https":
                return None  # never follow a secure address down to plain http: urllib reports the redirect instead
            if _site(following.full_url) != _site(request.full_url):
                following.headers = {name: value for name, value in following.headers.items()
                                     if name in ("User-agent", "Range")}
        return following


class Web:
    def __init__(self):
        self.while_waiting = lambda: None  # called often while a request is under way
        self._opener = None

    def fetch(self, address, options=None):
        need("fetch", address, str)
        if options is None:
            options = {}
        need("fetch", options, dict)
        for name in options:
            if name not in OPTIONS:
                raise OperationError(f"fetch() has no option {to_source(name)}.",
                                     "The options are: " + ", ".join(OPTIONS))
        headers = dict(_text_table("headers", options.get("headers")))
        query = _text_table("query", options.get("query"))
        body = options.get("body")
        if type(body) in (dict, list):
            body = to_json(body)
            if not any(name.lower() == "content-type" for name in headers):
                headers["Content-Type"] = "application/json"
        elif body is not None and type(body) is not str:
            raise OperationError(f"The body for fetch() must be a string, dictionary or array, not {type_name(body)}.")
        method = options.get("method", "GET" if body is None else "POST")
        if method not in METHODS:
            raise OperationError(f"fetch() cannot use {to_source(method)} as its method.",
                                 "The methods are: " + ", ".join(METHODS))
        if query:
            address, _, fragment = address.partition("#")
            address += ("&" if "?" in address else "?") + urllib.parse.urlencode(query)

        def download():
            with self.open(address, method, headers, body, TIMEOUT) as response:
                yield read_text(response)

        for text in self.in_background(download):
            return text

    def open(self, address, method, headers, body, timeout):
        """Send a request and return the response, ready for reading. Raises OperationError."""
        address = _tidy(address)
        _check_address(address)
        if self._opener is None:
            self._opener = _opener()
        site = urllib.parse.urlsplit(address).hostname
        try:
            request = urllib.request.Request(
                address, None if body is None else body.encode("utf-8", "replace"),
                {"User-Agent": f"VOKADRA/{__version__}", **headers}, method=method)
            return self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            with error:
                raise ServerRefused(site, error.code, _start_of(error)) from None
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise explain(error, site) from None

    def in_background(self, work):
        """Run the generator function `work` on another thread, yielding what it yields.

        This keeps Ctrl+C and an open game window responding while the network is slow.
        """
        results = queue.Queue(maxsize=MAX_BACKGROUND_QUEUE)
        stopped = threading.Event()
        def put(item):
            # Backpressure: wait for room instead of piling pieces up
            # in memory, but give up once the consumer has stopped.
            while not stopped.is_set():
                try:
                    results.put(item, timeout=0.05)
                    return
                except queue.Full:
                    continue


        def run():
            try:
                for piece in work():
                    if stopped.is_set():
                        return
                    put((piece, None, False))
                put((None, None, True))
            except BaseException as error:  # noqa: BLE001 - carried back and re-raised for the program
                put((None, error, True))

        threading.Thread(target=run, daemon=True).start()
        try:
            while True:
                self.while_waiting()
                try:
                    piece, error, finished = results.get(timeout=0.015)
                except queue.Empty:
                    continue
                if error:
                    raise error
                if finished:
                    return
                yield piece
        finally:
            stopped.set()


class ServerRefused(OperationError):
    """The server answered with an error status such as 404."""

    def __init__(self, site, status, details):
        try:
            meaning = f"{status} {http.HTTPStatus(status).phrase}"
        except ValueError:
            meaning = str(status)
        super().__init__(f"{site} answered with an error: {meaning}.",
                         f"It said: {details}" if details else None, "VKR016")
        self.status = status
        self.details = details


def read_text(response):
    """Everything a response holds, as text."""
    site = urllib.parse.urlsplit(response.url).hostname
    try:
        data = response.read(MAX_DOWNLOAD + 1)
    except (OSError, http.client.HTTPException) as error:
        raise explain(error, site) from None
    if len(data) > MAX_DOWNLOAD:
        raise OperationError(f"This download is larger than the limit of {MAX_DOWNLOAD // 1_000_000} MB.", code="VKR016")
    if response.length:  # how much is still missing
        raise OperationError(f"The connection to {site} was lost partway through.", "Try again.", "VKR016")
    encoding = response.headers.get_content_charset() or "utf-8"
    try:
        return data.decode(encoding, "replace").removeprefix("\ufeff")
    except LookupError:
        return data.decode("utf-8", "replace").removeprefix("\ufeff")


def explain(error, site):
    """Turn one of Python's network errors into a VOKADRA one."""
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    hint = None
    if isinstance(error, socket.gaierror):
        message, hint = f"Could not find {site}.", "Check the address and your internet connection."
    elif isinstance(error, TimeoutError):
        message = f"{site} took too long to answer."
    elif isinstance(error, ConnectionRefusedError):
        message, hint = f"Could not connect to {site}.", "Nothing is answering at that address."
    elif isinstance(error, ssl.SSLError):
        message = f"Could not make a secure connection to {site}."
    elif isinstance(error, (ValueError, http.client.InvalidURL)):
        return OperationError("fetch() cannot send this address or these headers.", "Check them for unusual characters.")
    else:
        message, hint = f"The connection to {site} failed.", "Check your internet connection and try again."
    return OperationError(message, hint, "VKR016")


def error_text(text):
    """The useful part of a server's error page: its message, if it sent one as JSON."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return "" if text.lstrip().startswith("<") else " ".join(text.split())[:300]
    if type(data) is list and data:
        data = data[0]
    for key in ("error", "message", "reason", "detail"):
        if type(data) is dict and data.get(key) not in (None, True):
            data = data[key]
    return " ".join(str(data).split())[:300]


def _start_of(response):
    try:
        return error_text(response.read(20_000).decode("utf-8", "replace"))
    except (OSError, http.client.HTTPException):
        return ""


def _security():
    # Windows and macOS keep their own list of trusted sites, which this uses.
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def _check_address(address):
    try:
        parts = urllib.parse.urlsplit(address)
        port = parts.port  # reading .port raises ValueError for a port that is not a number, or out of range
    except ValueError:
        port, valid = None, False
    else:
        valid = parts.scheme in ("http", "https") and bool(parts.hostname) and (port is None or 1 <= port <= 65535)
    if not valid:
        raise OperationError(f"{to_source(address[:200])} is not a web address.", ADDRESS_HINT)


def _opener():
    # Only http and https are allowed, so FileHandler, FTPHandler and DataHandler are left out:
    # that way a redirect, or the URL opener, cannot turn into a local file read. The handlers are
    # added one by one (rather than taking build_opener's defaults and removing theirs afterwards,
    # which would leave the file handler registered for the "file" scheme).
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), urllib.request.HTTPHandler(),
                    urllib.request.HTTPSHandler(context=_security()), _Redirects(),
                    urllib.request.HTTPErrorProcessor(), urllib.request.HTTPBasicAuthHandler(),
                    urllib.request.HTTPDigestAuthHandler(), urllib.request.HTTPCookieProcessor(),
                    urllib.request.HTTPDefaultErrorHandler(), urllib.request.UnknownHandler()):
        opener.add_handler(handler)
    return opener


def _site(address):
    parts = urllib.parse.urlsplit(address)
    return parts.scheme, parts.hostname, parts.port


def _tidy(address):
    """Encode spaces and letters that addresses cannot contain directly."""
    address = address.strip()
    try:
        parts = urllib.parse.urlsplit(address)
        if parts.hostname and not parts.hostname.isascii():
            address = address.replace(parts.netloc, parts.netloc.encode("idna").decode("ascii"), 1)
    except ValueError:  # reported by _check_address
        pass
    return urllib.parse.quote(address, safe="%/:=&?~#+!$,;'@()*[]", errors="replace")


def _text_table(option, table):
    """Check a dictionary option. Returns (name, text) pairs."""
    if table is None:
        return []
    if type(table) is not dict:
        raise OperationError(f"The {option} for fetch() must be a dictionary, not {type_name(table)}.")
    for value in table.values():
        if type(value) not in (str, int, float, bool):
            raise OperationError(f"The {option} for fetch() cannot contain {type_name(value)}.")
    return [(name, to_text(value)) for name, value in table.items()]
