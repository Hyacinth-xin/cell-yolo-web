"""单机模式下由同一个回环地址提供 Vue 页面和 API。"""
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.urls import re_path
from django.views.decorators.http import require_safe


def same_origin(get_response):
    """本地页面无跨域需求，拒绝其他网页发起的写操作。"""
    def middleware(request):
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('Origin')
            if (origin and origin != f'{request.scheme}://{request.get_host()}') or (
                    request.headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site')):
                return HttpResponseForbidden('请从本机应用页面操作。')
        return get_response(request)
    return middleware


def _asset(path):
    root = settings.FRONTEND_DIR
    if path in ('index.html', 'favicon.ico'):
        base = root
    elif path.startswith('assets/'):
        base = root / 'assets'
    else:
        raise ValueError(path)
    file = (root / path).resolve()
    file.relative_to(base)
    if not file.is_file() or not file.stat().st_size:
        raise FileNotFoundError(file)
    return file


class _Entrypoints(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'link'):
            value = dict(attrs).get('src' if tag == 'script' else 'href')
            if value:
                self.paths.append(urlsplit(value).path.lstrip('/'))


def check_frontend():
    """验证构建入口实际引用的文件，避免不完整的安装显示白屏。"""
    entries = _Entrypoints()
    entries.feed(_asset('index.html').read_text(encoding='utf-8'))
    entries.close()
    if not any(path.endswith('.js') for path in entries.paths):
        raise ValueError('前端入口缺少编译后的 JavaScript 文件')
    for path in entries.paths:
        _asset(path)


@require_safe
def frontend(request, path='index.html'):
    try:
        file = _asset(path)
        # 部分 Windows 注册表将 .js 识别为纯文本，浏览器将拒绝加载模块。
        mime = {'.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html'}
        response = FileResponse(file.open('rb'), content_type=mime.get(file.suffix))
    except (OSError, ValueError, RuntimeError):
        raise Http404
    if path == 'index.html':
        response['Cache-Control'] = 'no-cache'
    return response


urlpatterns = [
    re_path(r'^(?P<path>assets/.*|favicon\.ico|index\.html)$', frontend),
    # Vue history 路由刷新时返回入口页。未知接口和丢失的静态文件保留 404。
    re_path(r'^(?!(?:api|admin|assets|media|static|ws)(?:/|$))[^.]*$', frontend),
]
