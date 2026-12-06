"""A small demonstration login portal, not real authentication."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

VERSION = os.getenv('APP_VERSION', '1.0.0')
BROKEN = os.getenv('BROKEN_RELEASE', 'false').lower() == 'true'
FAIL_FLAG = Path('/tmp/medassist-failed')


def healthy():
    return not BROKEN and not FAIL_FLAG.exists()


def page(message='', logged_in=False):
    content = ('<h2>Welcome, Doctor</h2><p>Clinical system is operational.</p>'
               '<a href="/">Back to login</a>') if logged_in else '''
        <p>Hospital Staff Portal</p>
        <form method="post" action="/">
          <label>Username<input name="username" autocomplete="username" required></label>
          <label>Password<input name="password" type="password" autocomplete="current-password" required></label>
          <button>Sign in</button>
        </form>
        <small>Demo account: doctor / demo123</small>'''
    from html import escape
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>MedAssist</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef4f6;font:16px system-ui,sans-serif;color:#17343d}}
main{{width:min(92vw,390px);background:white;padding:34px;border-radius:16px;box-shadow:0 12px 40px #17343d18}}h1{{color:#087f8c;margin:0}}label{{display:block;margin-top:14px;font-size:14px}}input,button{{width:100%;padding:12px;border:1px solid #ccd8db;border-radius:7px;font:inherit;margin-top:5px}}button{{background:#087f8c;color:white;border:0;margin:18px 0;cursor:pointer}}small,footer{{color:#52666c}}footer{{border-top:1px solid #e5ecee;padding-top:16px;margin-top:24px;font-size:13px}}.error{{color:#ae2727}}a{{color:#087f8c}}
</style></head><body><main><h1>MedAssist</h1>{content}
<p class="error">{escape(message)}</p><footer>Application v{escape(VERSION)} &middot; Demo only</footer></main></body></html>'''


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, content_type='text/html; charset=utf-8'):
        if isinstance(body, dict):
            body = json.dumps(body)
            content_type = 'application/json'
        data = body.encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/health':
            self.reply(200 if healthy() else 503,
                       {'status': 'healthy' if healthy() else 'unhealthy', 'version': VERSION})
        elif path == '/version':
            self.reply(200, {'version': VERSION})
        elif path == '/':
            self.reply(200 if healthy() else 503,
                       page() if healthy() else 'Clinical service unavailable')
        else:
            self.reply(404, 'Not found')

    def do_POST(self):
        if urlsplit(self.path).path != '/':
            return self.reply(404, 'Not found')
        if not healthy():
            return self.reply(503, 'Clinical service unavailable')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 <= length <= 8192:
                return self.reply(400, 'Invalid request')
            fields = parse_qs(self.rfile.read(length).decode())
        except (ValueError, UnicodeError):
            return self.reply(400, 'Invalid request')
        if fields.get('username') == ['doctor'] and fields.get('password') == ['demo123']:
            self.reply(200, page(logged_in=True))
        else:
            self.reply(401, page('Invalid username or password'))


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', int(os.getenv('PORT', '8000'))), Handler).serve_forever()
