"""Speed helpers shared by The Bharat Group, Steel and Tech apps.

* static files get ?v=<modified time> in their URL, so browsers can keep them for a year
  and still pick up a changed file immediately;
* text responses (HTML, CSS, JS, JSON, SVG) are gzip-compressed (3-5x smaller);
* a tiny in-process TTL cache for data that is read on every page but rarely changes.
"""
import gzip, os, time, threading

COMPRESSIBLE = ("text/html", "text/css", "text/plain", "text/xml", "application/javascript",
                "text/javascript", "application/json", "image/svg+xml", "application/xml")


def tune(app):
    """Static versioning + long cache headers for one Flask app (call once, before serving)."""
    mtimes = {}

    @app.url_defaults
    def _version_static(endpoint, values):
        if endpoint != "static" or "v" in values or "filename" not in values:
            return
        fn = values["filename"]
        v = mtimes.get(fn)
        if v is None:
            try:
                v = int(os.stat(os.path.join(app.static_folder, fn)).st_mtime)
            except OSError:
                v = 0
            if not app.debug:
                mtimes[fn] = v
        if v:
            values["v"] = v

    @app.after_request
    def _static_cache(resp):
        from flask import request
        if request.endpoint and request.endpoint.endswith("static") and resp.status_code in (200, 304):
            if request.args.get("v"):   # versioned URL: safe to keep for a year
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:                       # unversioned (CSS url(), database paths): one day
                resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp


class GzipMiddleware:
    """WSGI gzip for text responses. Wraps the whole mounted site, so Steel and Tech are covered too."""

    def __init__(self, app, min_size=600, level=6):
        self.app, self.min_size, self.level = app, min_size, level

    def __call__(self, environ, start_response):
        if "gzip" not in environ.get("HTTP_ACCEPT_ENCODING", "") or environ.get("REQUEST_METHOD") == "HEAD":
            return self.app(environ, start_response)
        cap = {}

        def sr(status, headers, exc_info=None):
            cap.update(status=status, headers=list(headers), exc=exc_info)
            return lambda data: None   # body is always collected from the returned iterable

        body = self.app(environ, sr)
        hdrs = cap["headers"]
        h = {k.lower(): v for k, v in hdrs}
        ctype = h.get("content-type", "").split(";")[0].strip().lower()
        ok = (cap["status"].startswith("200") and ctype in COMPRESSIBLE
              and "content-encoding" not in h and "content-range" not in h)
        if not ok:
            start_response(cap["status"], hdrs, cap["exc"])
            return body
        try:
            data = b"".join(body)
        finally:
            if hasattr(body, "close"):
                body.close()
        if len(data) < self.min_size:
            start_response(cap["status"], hdrs, cap["exc"])
            return [data]
        data = gzip.compress(data, self.level, mtime=0)
        hdrs = [(k, v) for k, v in hdrs if k.lower() not in ("content-length", "vary")]
        vary = h.get("vary")
        hdrs += [("Content-Encoding", "gzip"), ("Content-Length", str(len(data))),
                 ("Vary", (vary + ", " if vary else "") + "Accept-Encoding")]
        start_response(cap["status"], hdrs, cap["exc"])
        return [data]


_cache, _lock = {}, threading.Lock()


def cached(key, ttl, fn):
    """Return fn() but remember it for `ttl` seconds (per process)."""
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (now, val)
    return val


def forget(*prefixes):
    """Drop cached values (all of them, or those whose key starts with a prefix)."""
    with _lock:
        for k in [k for k in _cache if not prefixes or k.startswith(prefixes)]:
            _cache.pop(k, None)
