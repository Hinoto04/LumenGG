from django.contrib import sitemaps
from django.urls import reverse

from .models import QNA

class StaticSitemap(sitemaps.Sitemap):
    changefreq = "daily"
    priority = 0.8

    def items(self):
        return ['qna:index']

    def location(self, item):
        return reverse(item)

class QnaSitemap(sitemaps.Sitemap):
    changefreq = "daily"
    priority = 0.5

    def items(self):
        return QNA.objects.order_by('id')

    def location(self, item):
        return reverse("qna:detail", args=[item.id])

    def lastmod(self, item):
        # 이름은 created_at이지만 저장할 때마다 갱신되는 수정일이다.
        return item.created_at
