from .language import get_language, language_options
from .seo import canonical_url, login_next


def language(request):
    current_language = get_language(request)
    return {
        'current_language': current_language,
        'language_options': language_options(current_language),
    }


def seo(request):
    return {
        'canonical_url': canonical_url(request),
        'login_next': login_next(request),
    }
