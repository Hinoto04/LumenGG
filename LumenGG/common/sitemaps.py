from django.contrib import sitemaps
from django.urls import reverse

class StaticSitemap(sitemaps.Sitemap):
    changefreq = "daily"
    priority = 0.8

    def items(self):
        return ['rules:index', 'rules:guide', 'rules:comprehensive', 'rules:tournament']

    def location(self, item):
        return reverse(item)
