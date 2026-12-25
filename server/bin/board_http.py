"""One response helper for the board's app modules (Files, Secrets, Apps, Usage, Windows, Companion, sign-in, menu).

send(h, code, ctype, data, extra=None, gzip_ok=True): Content-Type, Content-Length, nosniff and Referrer-Policy by default
(a module's `extra` pairs override a default of the same name, so each module keeps its own Cache-Control and CSP), and gzip
when the client accepts it and the body is text over ~1 KB. Binary or streamed downloads pass gzip_ok=False."""
import gzip
import json as _json

MIN_GZIP = 1024
_TEXT = ("text/", "application/json", "application/javascript", "application/xml", "application/manifest+json", "image/svg+xml")


def _is_text(ctype):
    c = (ctype or "").lower()
    return c.startswith(_TEXT)


def _accepts_gzip(h):
    try:
        ae = h.headers.get("Accept-Encoding", "") or ""
    except AttributeError:
        return False
    for part in ae.split(","):
        name, _, params = part.strip().partition(";")
        if name.strip().lower() in ("gzip", "x-gzip"):
            q = params.replace(" ", "").lower()
            return q not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


def send(h, code, ctype, data, extra=None, gzip_ok=True):
    extra = list(extra or ())
    names = {k.lower() for k, _ in extra}
    import board_util
    data = board_util.fill(data) if _is_text(ctype) else data
    body = data
    use_gz = bool(gzip_ok) and _is_text(ctype) and len(data) > MIN_GZIP and "content-encoding" not in names and _accepts_gzip(h)
    if use_gz:
        body = gzip.compress(data, 6, mtime=0)
    h.send_response(code)
    h.send_header("Content-Type", ctype)
    h.send_header("Content-Length", str(len(body)))
    if "cache-control" not in names:
        h.send_header("Cache-Control", "no-store")
    if "x-content-type-options" not in names:
        h.send_header("X-Content-Type-Options", "nosniff")
    if "referrer-policy" not in names:
        h.send_header("Referrer-Policy", "no-referrer")
    if gzip_ok and _is_text(ctype):
        h.send_header("Vary", "Accept-Encoding")
    if use_gz:
        h.send_header("Content-Encoding", "gzip")
    for k, v in extra:
        h.send_header(k, v)
    h.end_headers()
    h.wfile.write(body)


def json(h, code, obj, extra=()):
    """A JSON answer: send() with json.dumps(obj) as the body."""
    send(h, code, "application/json", _json.dumps(obj).encode(), extra)


def redirect(h, code, location, cache="no-store"):
    """An empty redirect: Location, then Cache-Control (cache=None leaves it out, as the two 301s always did), then Content-Length 0."""
    h.send_response(code)
    h.send_header("Location", location)
    if cache:
        h.send_header("Cache-Control", cache)
    h.send_header("Content-Length", "0")
    h.end_headers()
